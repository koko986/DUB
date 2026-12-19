import array
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import wave

from burmese_dub.core import (RATE, FONT_DIR, Cue, DubError, read_srt, validate_cues,
    voice_for, write_wav, wav_info, trim_boundaries, fitted_audio, assemble_pcm,
    ffmpeg, write_ass, video_info)
from burmese_dub.pipeline import Project, prepare

ARTIFACTS = Path(__file__).parent / 'artifacts'
ARTIFACTS.mkdir(exist_ok=True)


def tone(path, duration=.5, silence=0):
    samples = array.array('h', [0] * round(silence * RATE))
    samples.extend(round(4000 * math.sin(2 * math.pi * 220 * i / RATE)) for i in range(round(duration * RATE)))
    samples.extend([0] * round(silence * RATE))
    write_wav(path, samples.tobytes())


class FakeEngine:
    def __init__(self, fail_once=False):
        self.calls = []
        self.fail_once = fail_once

    def synthesize(self, text, voice, output):
        self.calls.append((text, voice))
        if self.fail_once and len(self.calls) == 2:
            self.fail_once = False
            raise DubError('Simulated interruption')
        tone(output, .5, .1)


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=ARTIFACTS)
        self.root = Path(self.temp.name).resolve()

    def tearDown(self):
        self.temp.cleanup()

    def fixture(self):
        video = self.root / 'source.mp4'
        ffmpeg(['-f', 'lavfi', '-i', 'testsrc2=size=320x240:rate=25:duration=4',
                '-f', 'lavfi', '-i', 'sine=frequency=440:duration=4',
                '-c:v', 'libx264', '-c:a', 'aac', '-shortest', video])
        srt = self.root / 'source.srt'
        srt.write_text('1\n00:00:00,200 --> 00:00:01,500\nမင်္ဂလာပါ။\n\n2\n00:00:02,000 --> 00:00:03,800\nHello 123.\n', encoding='utf-8')
        prepare(video, srt, self.root / 'project', 'shoon')
        return Project(self.root / 'project')

    def test_srt_validation(self):
        path = self.root / 'bad.srt'
        path.write_text('1\n00:60:00,000 --> 00:00:02,000\ntext', encoding='utf-8')
        with self.assertRaises(DubError):
            read_srt(path)
        errors = validate_cues([Cue(1, 1, 3, 'a'), Cue(2, 2, 5, 'b'), Cue(3, 6, 6, 'c')], 4)
        self.assertTrue(any('overlap' in e['error'] for e in errors))
        self.assertTrue(any('beyond' in e['error'] for e in errors))
        self.assertTrue(any('follow' in e['error'] for e in errors))

    def test_voice_ranges(self):
        config = {'voice': 'shoon', 'voice_overrides': [{'from': 4, 'to': 7, 'voice': 'thazin'}]}
        self.assertEqual(voice_for(Cue(5, 0, 1, 'x'), config), 'thazin')
        self.assertEqual(voice_for(Cue(8, 0, 1, 'x'), config), 'shoon')
        config['voice_overrides'].append({'from': 5, 'to': 9, 'voice': 'ko-banyar'})
        with self.assertRaises(DubError):
            voice_for(Cue(5, 0, 1, 'x'), config)

    def test_trim_and_fit_without_truncation(self):
        raw, trimmed = self.root / 'raw.wav', self.root / 'trim.wav'
        tone(raw, 1, .5)
        trim_boundaries(raw, trimmed)
        self.assertAlmostEqual(wav_info(trimmed) / RATE, 1.12, delta=.02)
        fitted, speed = fitted_audio(trimmed, self.root / 'fit.wav', 1.05)
        self.assertLessEqual(speed, 1.15)
        self.assertLessEqual(wav_info(fitted), round(1.05 * RATE))
        with self.assertRaises(DubError):
            fitted_audio(trimmed, self.root / 'too-fast.wav', .8)
        self.assertFalse((self.root / 'too-fast.wav').exists())

    def test_project_speed_limit_reuses_speech_but_not_fitted_audio(self):
        project = self.fixture()
        engine = FakeEngine()
        def longer_speech(text, voice, output):
            engine.calls.append((text, voice))
            tone(output, 1.53)
        engine.synthesize = longer_speech
        project.config['timing'] = {'max_speed': 1.20}
        project.validate()
        project.synthesize(project.cues, engine)
        self.assertEqual(len(engine.calls), 2)
        # Returning to the default limit must reject the longer cue, even cached.
        project.config.pop('timing')
        with self.assertRaisesRegex(DubError, 'limit is 1.15x'):
            project.synthesize(project.cues, engine)
        self.assertEqual(len(engine.calls), 2)
        project.config['timing'] = {'max_speed': 2.01}
        with self.assertRaises(DubError):
            project.validate()

    def test_double_speed_limit_only_accelerates_when_needed(self):
        source = self.root / 'speech.wav'
        tone(source, 1.7)
        fitted, speed = fitted_audio(source, self.root / 'fast.wav', 1, max_speed=2.0)
        self.assertGreater(speed, 1.6)
        self.assertLessEqual(speed, 2.0)
        self.assertLessEqual(wav_info(fitted), RATE)
        natural, speed = fitted_audio(source, self.root / 'natural.wav', 3, max_speed=2.0)
        self.assertEqual(natural, source)
        self.assertEqual(speed, 1.0)

    def test_long_timeline_absolute_positions(self):
        audio = self.root / 'clip.wav'
        tone(audio, .1)
        end = 3600.137
        pcm = self.root / 'hour.pcm'
        assemble_pcm([(Cue(1, 0.123, .4, 'a'), audio), (Cue(2, 3599.777, 3600, 'b'), audio)], pcm, 0, end)
        self.assertEqual(pcm.stat().st_size, round(end * RATE) * 2)
        with pcm.open('rb') as f:
            f.seek(round(3599.777 * RATE) * 2)
            expected = audio.read_bytes()[44:44+1000]
            self.assertEqual(f.read(1000), expected)

    def test_resume_reuses_completed_cues_and_visual_changes(self):
        project = self.fixture()
        engine = FakeEngine(fail_once=True)
        with self.assertRaises(DubError):
            project.synthesize(project.cues, engine)
        self.assertEqual(len(engine.calls), 2)
        project.synthesize(project.cues, engine)
        self.assertEqual(len(engine.calls), 3)
        project.config['subtitles']['font_size'] = 20
        project.synthesize(project.cues, engine)
        self.assertEqual(len(engine.calls), 3)
        project.config['voice_overrides'] = [{'from': 2, 'to': 2, 'voice': 'thazin'}]
        project.synthesize(project.cues, engine)
        self.assertEqual(len(engine.calls), 4)

    def test_background_requires_successful_review(self):
        project = self.fixture()
        with self.assertRaises(DubError):
            project.background_decision('keep')
        with self.assertRaises(DubError):
            project.render(FakeEngine())
        project.background_decision('omit')
        self.assertEqual(project.config['background']['decision'], 'omit')

    def test_truncated_cached_audio_is_regenerated(self):
        project = self.fixture()
        engine = FakeEngine()
        project.synthesize(project.cues, engine)
        raw = next(project.cache.glob('*.raw.wav'))
        raw.write_bytes(raw.read_bytes()[:100])
        project.synthesize(project.cues, engine)
        self.assertEqual(len(engine.calls), 3)

    @unittest.skipUnless((FONT_DIR / 'NotoSansMyanmar-Regular.ttf').exists(), 'Run setup to install the Burmese font')
    def test_preview_offset_and_background_choice(self):
        project = self.fixture()
        bed = self.root / 'bed.wav'
        tone(bed, 2)
        with patch.object(project, 'separation', return_value=(bed, 'test-separation')):
            project.preview(start=1, duration=2, engine=FakeEngine())
        preview = project.output / 'preview'
        self.assertTrue((preview / 'with-background.mp4').exists())
        self.assertAlmostEqual(video_info(preview / 'narration-only.mp4')['duration'], 2, delta=.1)
        project.background_decision('keep')
        self.assertEqual(project.config['background']['accepted_preview'], 'test-separation')
        project._source_key = 'changed source'
        with self.assertRaises(DubError):
            project.render(FakeEngine())

    @unittest.skipUnless((FONT_DIR / 'NotoSansMyanmar-Regular.ttf').exists(), 'Run setup to install the Burmese font')
    def test_render_blur_subtitles_and_streams(self):
        project = self.fixture()
        project.config['blur_regions'] = [{'x': 20, 'y': 180, 'width': 280, 'height': 40, 'start': 0, 'end': 4}]
        project.background_decision('omit')
        engine = FakeEngine()
        result = project.render(engine)
        self.assertEqual(len(engine.calls), 2)
        self.assertAlmostEqual(video_info(result)['duration'], 4, delta=.1)
        self.assertTrue(json.loads(result.with_suffix('.checks.json').read_text())['passed'])
        self.assertEqual((project.output / 'subtitles.srt').read_text(encoding='utf-8'), project.srt.read_text(encoding='utf-8'))
        original_mtime = result.stat().st_mtime_ns
        project.render(engine)
        self.assertEqual(result.stat().st_mtime_ns, original_mtime)
        self.assertEqual(len(engine.calls), 2)


if __name__ == '__main__':
    unittest.main()
