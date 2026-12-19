import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtCore import Qt, QPoint
from PySide6.QtGui import QImage, QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from burmese_dub.core import Cue, DubError, read_srt, voice_for
from burmese_dub.desktop.data import assign_voices, save_cues, diagnostic_context, CodexEvents, codex_prompt
from burmese_dub.desktop.widgets import BlurCanvas, VideoSurface
from burmese_dub.desktop.jobs import Job
from burmese_dub.desktop.app import Window
from burmese_dub.desktop.theme import stylesheet
import sys


class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyleSheet(stylesheet())

    def test_assign_overrides_replaces_conflicts(self):
        cues = [Cue(i, i*2, i*2+1, 'စာ') for i in range(1, 7)]
        config = {'voice': 'shoon', 'voice_overrides': [{'from': 2, 'to': 5, 'voice': 'thazin'}]}
        assign_voices(cues, config, [3, 4], 'ko-banyar')
        self.assertEqual([voice_for(c, config) for c in cues], ['shoon', 'thazin', 'ko-banyar', 'ko-banyar', 'thazin', 'shoon'])
        assign_voices(cues, config, [2, 3, 4, 5], 'shoon')
        self.assertEqual(config['voice_overrides'], [])

    def test_cue_edits_preserve_original_and_reject_overlap(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'source.srt'
            original = '1\n00:00:01,000 --> 00:00:02,000\nမင်္ဂလာပါ။\n'
            path.write_text(original, encoding='utf-8')
            save_cues(path, [Cue(1, 1, 3, 'ကျေးဇူးပါ။')], 5)
            self.assertEqual(path.with_suffix('.original.srt').read_text(encoding='utf-8'), original)
            self.assertEqual(read_srt(path)[0].end, 3)
            before = path.read_bytes()
            with self.assertRaises(DubError):
                save_cues(path, [Cue(1, 1, 3, 'a'), Cue(2, 2, 4, 'b')], 5)
            self.assertEqual(path.read_bytes(), before)

    def test_diagnostics_exclude_media_paths_and_script(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'timing-report.json').write_text(json.dumps({'cues': [{'cue': 1, 'status': 'error', 'error': 'Private script in C:\\Private\\secret.srt'}]}))
            project = SimpleNamespace(output=root, info={'duration': 20, 'width': 640, 'height': 360},
                cues=[Cue(1, 1, 2, 'Private script')], config={'voice': 'shoon', 'background': {'decision': 'omit'}})
            context = json.dumps(diagnostic_context(project))
            self.assertNotIn('Private', context)
            self.assertNotIn('secret.srt', context)

    def test_codex_events_only_expose_public_answers_and_usage(self):
        events = CodexEvents()
        for value in [{'type': 'item.completed', 'item': {'type': 'reasoning', 'text': 'not user-facing'}},
                      {'type': 'item.completed', 'item': {'type': 'command_execution', 'aggregated_output': 'not an answer'}},
                      {'type': 'item.completed', 'item': {'type': 'agent_message', 'text': 'Try another voice.'}},
                      {'type': 'turn.completed', 'usage': {'input_tokens': 25, 'output_tokens': 6}}]:
            events.feed(json.dumps(value))
        self.assertEqual(events.messages, ['Try another voice.'])
        self.assertEqual(events.usage['input_tokens'], 25)

    def test_blur_drag_maps_letterboxed_pixels(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'frame.png'
            image = QImage(640, 360, QImage.Format.Format_RGB32); image.fill(QColor('black')); image.save(str(path))
            canvas = BlurCanvas(); canvas.resize(800, 600); canvas.load(path); canvas.show()
            self.app.processEvents()
            picked = []
            canvas.selected.connect(picked.append)
            # 640x360 scales to 800x450, with 75px letterboxing above.
            QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=QPoint(100, 175))
            QTest.mouseMove(canvas, QPoint(500, 375))
            QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=QPoint(500, 375))
            self.assertEqual(picked, [{'x': 80, 'y': 80, 'width': 320, 'height': 160}])
            canvas.close()

    def test_background_job_keeps_ui_responsive(self):
        lines, completed = [], []
        job = Job([sys.executable, '-c', "print('ready', flush=True)"], Path.cwd())
        job.line.connect(lines.append); job.completed.connect(lambda code, stopped: completed.append((code, stopped)))
        job.start()
        deadline = time.monotonic() + 15
        while (job.isRunning() or not completed) and time.monotonic() < deadline:
            self.app.processEvents(); QTest.qWait(20)
        job.wait(1000)
        self.assertIn('ready', lines)
        self.assertEqual(completed, [(0, False)])

    def test_video_preserves_display_ratio_without_cropping(self):
        surface = VideoSurface(); surface.resize(800, 600)
        surface.frame = QImage(720, 576, QImage.Format.Format_RGB32)
        surface.display_ratio = 16/9
        area = surface.image_rect()
        self.assertAlmostEqual(area.width(), 800)
        self.assertAlmostEqual(area.height(), 450)
        self.assertAlmostEqual(area.top(), 75)
        surface.display_ratio = 9/16
        area = surface.image_rect()
        self.assertAlmostEqual(area.height(), 600)
        self.assertAlmostEqual(area.width(), 337.5)

    def test_voice_sample_uses_selected_voice_without_project(self):
        window = Window()
        window.default_voice.setCurrentIndex(window.default_voice.findData('ko-banyar'))
        with patch.object(window, 'start_cli') as start:
            window.preview_voice()
        self.assertEqual(start.call_args.args[0], ['voice-sample', '--voice', 'ko-banyar'])
        window.close()

    def test_blur_selection_defaults_to_entire_video(self):
        window = Window()
        window.project = SimpleNamespace(info={'duration': 6438.7323}, config={'blur_regions': []})
        with patch.object(window, 'changed'):
            window.blur_selected({'x': 20, 'y': 30, 'width': 100, 'height': 50})
        region = window.project.config['blur_regions'][0]
        self.assertEqual((region['start'], region['end']), (0, 6438.7323))
        self.assertEqual((region['x'], region['y']), (20, 30))
        window.project = None; window.close()

    def test_regenerated_preview_reloads_even_when_already_selected(self):
        window = Window()
        with tempfile.TemporaryDirectory() as folder:
            window.project = SimpleNamespace(output=Path(folder))
            path = str(Path(folder) / 'preview' / 'narration-only.mp4')
            window.media_choice.blockSignals(True)
            window.media_choice.addItem('Preview', path)
            window.media_choice.setCurrentIndex(0)
            window.media_choice.blockSignals(False)
            with patch.object(window, 'media_changed') as changed:
                window.show_media('narration-only.mp4')
            changed.assert_called_once()
        window.project = None; window.close()

    def test_window_opens_without_automatic_ai_requests(self):
        window = Window()
        window.show(); self.app.processEvents()
        self.assertEqual(window.windowTitle(), 'Dub')
        self.assertIsNone(window.job)
        window.nav_to(3)
        self.assertIn('No project', window.context_view.toPlainText())
        self.assertIsNone(window.job)
        window.close()

    def test_youtube_download_populates_video_and_title(self):
        window = Window()
        window.video_input.setText('https://youtu.be/BaW_jenozKc')
        with tempfile.TemporaryDirectory() as folder:
            video = Path(folder) / 'video.mp4'; video.write_bytes(b'fixture')
            with patch.object(window, 'start_job', return_value=True) as start:
                window.download_youtube()
            args, kwargs = start.call_args
            command = args[0]
            self.assertIn('youtube', command)
            self.assertEqual(command[command.index('--quality')+1], '1080')
            result = Path(command[command.index('--result')+1])
            result.parent.mkdir(exist_ok=True)
            result.write_text(json.dumps({'path': str(video), 'title': 'Downloaded title'}), encoding='utf-8')
            kwargs['callback']()
            self.assertEqual(window.video_input.text(), str(video))
            self.assertEqual(window.project_name.text(), 'Downloaded title')
            self.assertFalse(result.exists())
        window.close()

    def test_create_project_downloads_pasted_link_first(self):
        window = Window()
        with tempfile.TemporaryDirectory() as folder:
            srt = Path(folder) / 'translated.srt'; srt.write_text('test')
            window.video_input.setText('https://youtu.be/BaW_jenozKc')
            window.srt_input.setText(str(srt))
            with patch.object(window, 'download_youtube') as download:
                window.create_project()
            download.assert_called_once_with(create_after=True)
        window.close()

    def test_cancel_stops_child_tree(self):
        lines, completed = [], []
        code = "import subprocess,sys,time; subprocess.Popen([sys.executable,'-c','import time; time.sleep(30)']); print('started',flush=True); time.sleep(30)"
        job = Job([sys.executable, '-c', code], Path.cwd())
        job.line.connect(lines.append); job.completed.connect(lambda code, stopped: completed.append((code, stopped)))
        job.start()
        deadline = time.monotonic() + 10
        while 'started' not in lines and time.monotonic() < deadline:
            self.app.processEvents(); QTest.qWait(20)
        job.cancel()
        deadline = time.monotonic() + 10
        while (job.isRunning() or not completed) and time.monotonic() < deadline:
            self.app.processEvents(); QTest.qWait(20)
        job.wait(1000)
        self.assertFalse(job.isRunning(), 'Cancellation left a child holding the output pipe open')
        self.assertTrue(completed[-1][1])


if __name__ == '__main__':
    unittest.main()
