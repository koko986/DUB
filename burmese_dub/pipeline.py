from __future__ import annotations

import json
import math
import os
from pathlib import Path
import shutil
import sys
import time
import wave
import re
import subprocess

from .core import (ROOT, MODEL, REVISION, FONT_DIR, RATE, VOICES, DubError,
                   digest, file_hash, atomic_json, run, ffmpeg, probe, video_info,
                   read_srt, validate_cues, voice_for, spoken_text, wav_info,
                   trim_boundaries, fitted_audio, assemble_pcm, write_ass)
from .models import NaraEngine, environment


def prepare(video, srt, project, voice):
    project = Path(project).resolve()
    if (project / 'project.json').exists():
        raise DubError('Project already exists; refusing to overwrite its configuration.')
    video, srt = Path(video).resolve(), Path(srt).resolve()
    info = video_info(video)
    cues = read_srt(srt)
    errors = validate_cues(cues, info['duration'])
    if errors:
        raise DubError(json.dumps(errors, ensure_ascii=False, indent=2))
    project.mkdir(parents=True, exist_ok=True)
    dest = project / 'source.srt'
    if srt != dest:
        dest.write_text(srt.read_text(encoding='utf-8-sig'), encoding='utf-8')
    config = {
        'version': 1, 'video': str(video), 'srt': 'source.srt', 'voice': voice,
        'voice_overrides': [], 'tts': {'threads': 4, 'normalize_numbers': True},
        'subtitles': {'font_size': None, 'margin_bottom': None},
        'blur_regions': [],
        'background': {'decision': 'pending', 'gain_db': -12, 'accepted_preview': None},
        'preview': {'start': max(0, cues[0].start - 1), 'duration': 30},
    }
    atomic_json(project / 'project.json', config)
    print(f'Project prepared: {project / "project.json"}')
    return project


class Project:
    def __init__(self, path):
        self.root = Path(path).resolve()
        self.config = json.loads((self.root / 'project.json').read_text(encoding='utf-8-sig'))
        if self.config.get('version') != 1:
            raise DubError('Unsupported project configuration version.')
        self.video = self.resolve(self.config['video'])
        self.srt = self.resolve(self.config['srt'])
        self.info = video_info(self.video)
        self.cues = read_srt(self.srt)
        self.cache = self.root / '.cache'
        self.output = self.root / 'output'
        self.cache.mkdir(exist_ok=True)
        self.output.mkdir(exist_ok=True)

    def resolve(self, value):
        p = Path(value)
        return p if p.is_absolute() else self.root / p

    def save(self):
        atomic_json(self.root / 'project.json', self.config)

    def validate(self):
        errors = validate_cues(self.cues, self.info['duration'])
        try:
            if self.config['voice'] not in VOICES:
                raise DubError('Invalid default voice.')
            for override in self.config.get('voice_overrides', []):
                if int(override['from']) > int(override['to']) or override['voice'] not in VOICES:
                    raise DubError('Invalid voice override range.')
            for c in self.cues:
                voice_for(c, self.config)
            if not 1 <= int(self.config['tts']['threads']) <= 64:
                raise DubError('TTS threads must be between 1 and 64.')
            max_speed = float(self.config.get('timing', {}).get('max_speed', 1.15))
            if not math.isfinite(max_speed) or not 1 <= max_speed <= 2.00:
                raise DubError('Speech speed limit must be between 1.00x and 2.00x.')
            for region in self.config['blur_regions']:
                x, y, w, h = [int(region[k]) for k in ('x', 'y', 'width', 'height')]
                if min(x, y) < 0 or min(w, h) < 4 or x + w > self.info['width'] or y + h > self.info['height']:
                    raise DubError('Blur rectangle lies outside the displayed video or is too small.')
                if not 0 <= float(region['start']) < float(region['end']) <= self.info['duration'] + .001:
                    raise DubError('Invalid blur time range.')
            if self.config['background']['decision'] not in ('pending', 'keep', 'omit'):
                raise DubError('Invalid background decision.')
            gain = float(self.config['background']['gain_db'])
            if not math.isfinite(gain) or not -60 <= gain <= 0:
                raise DubError('Background gain must be between -60 and 0 dB.')
            for name in ('font_size', 'margin_bottom'):
                value = self.config['subtitles'].get(name)
                if value is not None and (not isinstance(value, int) or value < (1 if name == 'font_size' else 0)):
                    raise DubError(f'Subtitle {name} must be a positive integer (margin may be zero).')
        except (KeyError, ValueError, TypeError, DubError) as e:
            errors.append({'error': str(e)})
        atomic_json(self.output / 'validation.json', {'errors': errors})
        if errors:
            raise DubError('Project validation failed. See output/validation.json\n' + json.dumps(errors, ensure_ascii=False))

    def source_key(self):
        # Hash once per command. Full content hashing catches replaced media reliably.
        if not hasattr(self, '_source_key'):
            self._source_key = file_hash(self.video)
        return self._source_key

    def synthesize(self, cues, engine=None):
        engine = engine or NaraEngine(**self.config['tts'])
        max_speed = float(self.config.get('timing', {}).get('max_speed', 1.15))
        clips, reports, errors = [], [], []
        for cue in cues:
            voice = voice_for(cue, self.config)
            key = digest({'text': spoken_text(cue.text), 'voice': voice, 'revision': REVISION,
                          'settings': self.config['tts'], 'adapter': 1})
            raw = self.cache / f'{key}.raw.wav'
            trimmed = self.cache / f'{key}.trim.wav'
            record = {'cue': cue.number, 'voice': voice, 'start': cue.start, 'end': cue.end}
            try:
                cached = raw.exists()
                if cached:
                    try:
                        wav_info(raw)
                    except (EOFError, ValueError, OSError, wave.Error, DubError):
                        cached = False
                if not cached:
                    print(f'Generating cue {cue.number} ({voice})...', flush=True)
                    temp = raw.with_suffix('.tmp.wav')
                    engine.synthesize(spoken_text(cue.text), voice, temp)
                    wav_info(temp)
                    os.replace(temp, raw)
                # Trimming is deterministic and cheap; repairing it never invokes TTS.
                temp = trimmed.with_suffix('.tmp.wav')
                trim_boundaries(raw, temp)
                os.replace(temp, trimmed)
                fitkey = digest({'speech': key, 'slot': cue.end - cue.start, 'max_speed': max_speed, 'fitter': 2})
                fitted = self.cache / f'{fitkey}.fit.wav'
                if fitted.exists() and wav_info(fitted) <= round((cue.end - cue.start) * RATE):
                    path = fitted
                    speed = wav_info(trimmed) / max(1, wav_info(fitted))
                else:
                    path, speed = fitted_audio(trimmed, fitted, cue.end - cue.start, max_speed=max_speed)
                clips.append((cue, path))
                record.update(status='ready', reused_tts=cached, speed=round(speed, 5),
                              speech_seconds=wav_info(path) / RATE)
            except Exception as e:
                record.update(status='error', error=str(e))
                errors.append(record)
            reports.append(record)
            atomic_json(self.output / 'timing-report.json', {'complete': False, 'cues': reports})
        atomic_json(self.output / 'timing-report.json', {'complete': True, 'cues': reports, 'errors': errors})
        if errors:
            details = '\n'.join(f"Cue {r['cue']}: {r['error']}" for r in errors[:12])
            raise DubError(f'{len(errors)} cue(s) could not fit or synthesize.\n{details}\nSee output/timing-report.json. Preview/export was not replaced; resolve these cues and retry.')
        return clips

    def narration(self, clips, folder, start, duration):
        target = folder / 'narration.wav'
        key = digest({'start': start, 'duration': duration,
                      'clips': [(c.number, c.start, str(p), file_hash(p)) for c, p in clips]})
        if self.cached(target, key):
            return target
        pcm = folder / 'timeline.tmp.pcm'
        temp = folder / 'narration.tmp.wav'
        assemble_pcm(clips, pcm, start, duration)
        ffmpeg(['-f', 's16le', '-ar', str(RATE), '-ac', '1', '-i', pcm,
                '-c:a', 'pcm_s16le', '-rf64', 'auto', temp])
        os.replace(temp, target)
        pcm.unlink()
        self.mark(target, key)
        return target

    def cached(self, path, key):
        meta = path.with_suffix(path.suffix + '.json')
        if not path.exists() or not meta.exists():
            return False
        try:
            data = json.loads(meta.read_text())
            return data['key'] == key and data['sha256'] == file_hash(path)
        except (ValueError, KeyError):
            return False

    def mark(self, path, key):
        atomic_json(path.with_suffix(path.suffix + '.json'), {'key': key, 'sha256': file_hash(path)})

    def separation(self, start, duration):
        start, duration = float(start), float(duration)
        if not self.info['has_audio']:
            raise DubError('The video has no original audio track.')
        environment()
        # Downloads are confined to explicit setup; rendering must remain offline.
        checkpoints = ROOT / 'models' / 'torch' / 'hub' / 'checkpoints'
        if not list(checkpoints.glob('955717e8-*.th')):
            raise DubError('Separation model is not installed. Run dub.ps1 setup -Separation.')
        key = digest({'source': self.source_key(), 'start': start, 'duration': duration,
                      'model': 'htdemucs', 'version': '4.0.1', 'segment': 5})
        folder = self.cache / f'separation-{key}'
        folder.mkdir(exist_ok=True)
        result = folder / 'background.wav'
        if self.cached(result, key):
            return result, key
        import importlib.util
        if not importlib.util.find_spec('demucs'):
            raise DubError('Demucs is not installed. Run dub.ps1 setup -Separation.')
        source = folder / 'input.wav'
        ffmpeg(['-ss', str(start), '-i', self.video, '-t', str(duration), '-map', '0:a:0',
                '-vn', '-ac', '2', '-ar', '44100', '-c:a', 'pcm_s16le', source])
        import torch
        device = 'cuda' if torch.cuda.is_available() else 'cpu'
        args = [sys.executable, '-m', 'demucs', '-n', 'htdemucs', '--two-stems', 'vocals',
                '--segment', '5', '--shifts', '0', '--overlap', '0.25', '--float32', '-j', '1',
                '-o', folder / 'stems']
        print(f'Separating {duration:.1f}s on {device}...', flush=True)
        try:
            run([*args, '-d', device, source])
        except DubError as e:
            if device != 'cuda' or not any(s in str(e).lower() for s in ('out of memory', 'cuda error', 'cublas')):
                raise
            print('GPU memory unavailable; retrying on CPU.', flush=True)
            run([*args, '-d', 'cpu', source])
        generated = folder / 'stems' / 'htdemucs' / 'input' / 'no_vocals.wav'
        os.replace(generated, result)
        self.mark(result, key)
        return result, key

    def full_background(self):
        # Five-minute disk chunks bound host RAM even for multi-hour videos.
        # Overlap is cropped at the midpoint; fades bridge independent model edges.
        key = digest({'source': self.source_key(), 'full': True, 'separator': 1})
        target = self.cache / 'background-full.wav'
        if self.cached(target, key):
            return target
        duration = self.info['duration']
        parts = []
        for index, begin in enumerate(range(0, math.ceil(duration), 300)):
            length = min(300, duration - begin)
            context_start = max(0, begin - 2)
            context_end = min(duration, begin + length + 2)
            separated, _ = self.separation(context_start, context_end - context_start)
            part = self.cache / f'background-part-{index}.wav'
            ffmpeg(['-ss', str(begin - context_start), '-i', separated, '-t', str(length),
                    '-af', f'afade=t=in:d=0.01,afade=t=out:st={max(0,length-.01)}:d=0.01',
                    '-ar', '48000', '-ac', '2', '-c:a', 'pcm_s16le', part])
            parts.append(part)
        concat = self.cache / 'background-concat.txt'
        # Only generated safe filenames are placed in the concat document.
        concat.write_text(''.join(f"file '{p.name}'\n" for p in parts), encoding='utf-8')
        temporary = self.cache / 'background-full.tmp.wav'
        ffmpeg(['-f', 'concat', '-safe', '1', '-i', concat.name, '-c:a', 'pcm_s16le',
                '-rf64', 'auto', temporary.name], cwd=self.cache)
        os.replace(temporary, target)
        self.mark(target, key)
        return target

    def mix(self, narration, background, folder):
        target = folder / ('mixed.wav' if background else 'narration-mix.wav')
        key = digest({'narration': file_hash(narration),
                      'background': file_hash(background) if background else None,
                      'gain_db': self.config['background']['gain_db'], 'mixer': 2})
        if self.cached(target, key):
            return target
        inputs = ['-i', narration]
        if background:
            inputs += ['-i', background]
            gain = float(self.config['background']['gain_db'])
            filters = (f'[0:a]asplit=2[voice][control];[1:a]volume={gain}dB[bed];'
                       '[bed][control]sidechaincompress=threshold=0.02:ratio=6:attack=20:release=250[duck];'
                       '[voice][duck]amix=inputs=2:duration=first:normalize=0,'
                       'alimiter=limit=0.89:level=false:latency=true[out]')
        else:
            filters = '[0:a]alimiter=limit=0.89:level=false:latency=true[out]'
        temp = target.with_suffix('.tmp.wav')
        ffmpeg([*inputs, '-filter_complex', filters, '-map', '[out]', '-ar', '48000', '-ac', '2',
                '-c:a', 'pcm_s16le', '-rf64', 'auto', temp])
        os.replace(temp, target)
        self.mark(target, key)
        return target

    def render_video(self, audio, folder, filename, start, duration):
        target = folder / filename
        fonts = folder / 'fonts'
        fonts.mkdir(exist_ok=True)
        font = FONT_DIR / 'NotoSansMyanmar-Regular.ttf'
        if not font.exists():
            raise DubError('Burmese font is missing. Run dub.ps1 setup.')
        shutil.copy2(font, fonts / font.name)
        if (FONT_DIR / 'OFL.txt').exists():
            shutil.copy2(FONT_DIR / 'OFL.txt', fonts / 'OFL.txt')
        write_ass(folder / 'subtitles.ass', self.cues, self.info, self.config, start, duration)
        key = digest({'source': self.source_key(), 'audio': file_hash(audio),
                      'ass': file_hash(folder / 'subtitles.ass'), 'font': file_hash(font),
                      'blur': self.config['blur_regions'], 'start': start, 'duration': duration, 'renderer': 2})
        if self.cached(target, key):
            print(f'Reusing {target.name}', flush=True)
            return target
        filters = [f'[0:{self.info["video_index"]}]setpts=PTS-STARTPTS[v0]']
        last = 'v0'
        for i, region in enumerate(self.config['blur_regions']):
            a = max(0, float(region['start']) - start)
            b = min(duration, float(region['end']) - start)
            if b <= a:
                continue
            x, y, w, h = [int(region[k]) for k in ('x', 'y', 'width', 'height')]
            radius = min(12, (min(w, h) - 1) // 2)
            next_label = f'blurred{i}'
            filters.extend([f'[{last}]split=2[base{i}][crop{i}]',
                            f'[crop{i}]crop={w}:{h}:{x}:{y},boxblur=luma_radius={radius}:luma_power=2:chroma_radius=0[patch{i}]',
                            f"[base{i}][patch{i}]overlay={x}:{y}:enable='gte(t,{a})*lt(t,{b})'[{next_label}]"])
            last = next_label
        filters.append(f'[{last}]subtitles=filename=subtitles.ass:fontsdir=fonts:wrap_unicode=1:shaping=complex[outv]')
        graph = folder / 'render.ffgraph'
        graph.write_text(';\n'.join(filters), encoding='utf-8')
        temp = target.with_suffix('.tmp.mp4')
        # yuv444p preserves odd source dimensions; common even dimensions use yuv420p.
        pixel = 'yuv420p' if self.info['width'] % 2 == self.info['height'] % 2 == 0 else 'yuv444p'
        print(f'Rendering {filename} ({duration:.1f}s)...', flush=True)
        ffmpeg(['-ss', str(start), '-i', self.video, '-i', audio,
                '-filter_complex', ';'.join(filters), '-map', '[outv]', '-map', '1:a:0',
                '-map_metadata', '-1', '-map_chapters', '-1', '-t', str(duration),
                '-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-pix_fmt', pixel,
                '-fps_mode', 'vfr', '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', temp], cwd=folder)
        os.replace(temp, target)
        self.mark(target, key)
        return target

    def verify(self, video, expected):
        info = video_info(video)
        data = probe(video)
        errors = []
        n, d = map(int, self.info['frame_rate'].split('/'))
        tolerance = max(.1, 2 * d / n) if n else .1
        if abs(info['duration'] - expected) > tolerance:
            errors.append('Output video duration differs from expected duration.')
        if (info['width'], info['height']) != (self.info['width'], self.info['height']):
            errors.append('Output dimensions differ from source display dimensions.')
        if (abs(expected - self.info['duration']) < .001 and self.info['frame_count']
                and info['frame_count'] != self.info['frame_count']):
            errors.append('Full output frame count differs from source.')
        streams = data['streams']
        audio = [s for s in streams if s['codec_type'] == 'audio']
        if len(audio) != 1 or audio[0].get('codec_name') != 'aac':
            errors.append('Expected exactly one AAC audio stream.')
        elif abs(float(audio[0].get('duration', expected)) - expected) > tolerance:
            errors.append('Output audio duration differs from expected duration.')
        if any(s['codec_type'] == 'subtitle' for s in streams):
            errors.append('Unexpected embedded subtitle track.')
        measurement = subprocess.run(['ffmpeg', '-hide_banner', '-nostdin', '-nostats', '-i', str(video),
                                     '-vn', '-af', 'volumedetect', '-f', 'null', '-'],
                                    capture_output=True, encoding='utf-8', errors='replace')
        peaks = re.findall(r'max_volume:\s*([-\d.]+) dB', measurement.stderr)
        peak = float(peaks[-1]) if peaks else None
        if measurement.returncode or peak is None:
            errors.append('Could not decode and measure output audio.')
        elif peak >= 0:
            errors.append('Decoded output audio reaches clipping level.')
        atomic_json(video.with_suffix('.checks.json'), {'passed': not errors, 'errors': errors,
                    'expected_seconds': expected, 'actual_seconds': info['duration'],
                    'decoded_peak_dbfs': peak,
                    'frame_count': info['frame_count'],
                    'note': 'Pronunciation, blur coverage, and separation quality require preview review.'})
        if errors:
            raise DubError('; '.join(errors))

    def preview(self, start=None, duration=None, engine=None):
        self.validate()
        start = float(self.config['preview']['start'] if start is None else start)
        duration = min(float(self.config['preview']['duration'] if duration is None else duration), self.info['duration'] - start)
        if start < 0 or duration <= 0 or duration > 60:
            raise DubError('Preview must start inside the video and last at most 60 seconds.')
        self.config['preview'] = {'start': start, 'duration': duration}
        self.save()
        cues = [c for c in self.cues if c.end > start and c.start < start + duration]
        if not cues:
            raise DubError('No subtitle cues in this preview interval.')
        folder = self.output / 'preview'
        folder.mkdir(exist_ok=True)
        clips = self.synthesize(cues, engine)
        narration = self.narration(clips, folder, start, duration)
        clean = self.mix(narration, None, folder)
        video = self.render_video(clean, folder, 'narration-only.mp4', start, duration)
        self.verify(video, duration)
        status = {'source': self.source_key(), 'start': start, 'duration': duration, 'available': False}
        if self.info['has_audio']:
            try:
                background, key = self.separation(start, duration)
                mixed = self.mix(narration, background, folder)
                video = self.render_video(mixed, folder, 'with-background.mp4', start, duration)
                self.verify(video, duration)
                status.update(available=True, separation_key=key)
            except (DubError, ImportError) as e:
                status['error'] = str(e)
                print(f'Background preview unavailable: {e}', flush=True)
        atomic_json(folder / 'background-review.json', status)
        print(f'Preview ready: {folder}\nChoose: dub.ps1 background "{self.root}" --decision keep|omit')

    def background_decision(self, decision):
        accepted = None
        if decision == 'keep':
            review = self.output / 'preview' / 'background-review.json'
            if not review.exists():
                raise DubError('Generate and listen to the separation preview before choosing keep.')
            data = json.loads(review.read_text())
            if not data['available'] or data['source'] != self.source_key():
                raise DubError('There is no successful separation preview for this source.')
            accepted = data['separation_key']
        self.config['background'].update(decision=decision, accepted_preview=accepted)
        self.save()
        print(f'Background decision saved: {decision}')

    def render(self, engine=None):
        self.validate()
        decision = self.config['background']['decision']
        if self.info['has_audio'] and decision == 'pending':
            raise DubError('Review the preview, then run background --decision keep or --decision omit.')
        if decision == 'keep':
            review = self.output / 'preview' / 'background-review.json'
            data = json.loads(review.read_text()) if review.exists() else {}
            if (not data.get('available') or data.get('source') != self.source_key()
                    or data.get('separation_key') != self.config['background']['accepted_preview']):
                raise DubError('Background approval is stale. Generate and review a new preview.')
        atomic_json(self.root / 'state.json', {'status': 'running', 'started': time.time()})
        clips = self.synthesize(self.cues, engine)
        narration = self.narration(clips, self.output, 0, self.info['duration'])
        background = self.full_background() if decision == 'keep' else None
        mixed = self.mix(narration, background, self.output)
        final = self.render_video(mixed, self.output, 'dubbed.mp4', 0, self.info['duration'])
        self.verify(final, self.info['duration'])
        (self.output / 'subtitles.srt').write_text(self.srt.read_text(encoding='utf-8-sig'), encoding='utf-8')
        atomic_json(self.root / 'state.json', {'status': 'complete', 'output': str(final), 'finished': time.time()})
        print(f'Finished: {final}')
        return final

    def frames(self, times):
        folder = self.output / 'frames'
        folder.mkdir(exist_ok=True)
        for t in times:
            if not 0 <= t < self.info['duration']:
                raise DubError('Frame time is outside the video.')
            target = folder / f'frame-{t:.3f}.png'
            ffmpeg(['-ss', str(t), '-i', self.video, '-frames:v', '1', target])
            print(target)
