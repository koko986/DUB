from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sys
import time
import uuid

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont, QFontDatabase, QIcon
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QFrame, QVBoxLayout,
    QHBoxLayout, QGridLayout, QStackedWidget, QSplitter, QComboBox, QLineEdit,
    QDoubleSpinBox, QSpinBox, QTableWidget, QTableWidgetItem, QHeaderView,
    QAbstractItemView, QTabWidget, QFileDialog, QMessageBox, QDialog, QDialogButtonBox,
    QPlainTextEdit, QTextBrowser, QCheckBox, QSlider, QProgressBar, QListWidget,
    QListWidgetItem, QScrollArea, QButtonGroup)

from ..core import ROOT, MODEL, FONT_DIR, VOICES, Cue, DubError, atomic_json, voice_for
from ..pipeline import Project
from ..models import voice_sample_path
from ..youtube import youtube_url, looks_like_link, EVENT_PREFIX
from .data import timecode, save_cues, assign_voices, diagnostic_context, codex_command, codex_prompt, CodexEvents
from .jobs import Job
from .theme import stylesheet
from .widgets import label, button, card, FileInput, BlurCanvas, VideoSurface

DISPLAY = {'shoon': 'Shoon', 'thazin': 'Thazin', 'ko-banyar': 'Ko Banyar', 'htet-myat': 'Htet Myat'}


def voice_combo():
    w = QComboBox()
    for key in VOICES:
        w.addItem(DISPLAY[key], key)
    return w


def seconds_input(value=0, maximum=864000):
    w = QDoubleSpinBox()
    w.setDecimals(3)
    w.setRange(0, maximum)
    w.setSuffix(' s')
    w.setValue(value)
    return w


class CueDialog(QDialog):
    def __init__(self, cue, parent):
        super().__init__(parent)
        self.setWindowTitle(f'Edit cue {cue.number}')
        self.resize(540, 350)
        layout = QVBoxLayout(self)
        layout.addWidget(label('Edit this subtitle', 'section'))
        layout.addWidget(label('Your edits change the project copy. The imported file is kept unchanged.', 'muted', True))
        row = QHBoxLayout()
        self.start, self.end = seconds_input(cue.start), seconds_input(cue.end)
        row.addWidget(label('Start')); row.addWidget(self.start)
        row.addWidget(label('End')); row.addWidget(self.end)
        layout.addLayout(row)
        self.text = QPlainTextEdit(cue.text)
        self.text.setFont(QFont('Noto Sans Myanmar', 12))
        layout.addWidget(self.text)
        controls = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        controls.accepted.connect(self.accept)
        controls.rejected.connect(self.reject)
        layout.addWidget(controls)


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('Dub')
        self.setWindowIcon(QIcon(str(ROOT / 'assets' / 'dub.ico')))
        self.resize(1360, 900)
        self.setMinimumSize(1080, 740)
        self.project = None
        self.job = None
        self.jobs = []
        self.job_kind = ''
        self.job_callback = None
        self.dirty = False
        self.cues_dirty = False
        self.loading = False
        self.media_start = 0
        self.codex_events = CodexEvents()
        self.settings_path = ROOT / '.cache' / 'dub-ui.json'
        try:
            self.settings = json.loads(self.settings_path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            self.settings = {'recent': []}
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.audio.setVolume(.7)
        self.player.setAudioOutput(self.audio)
        self.sample_player = QMediaPlayer(self)
        self.sample_audio = QAudioOutput(self)
        self.sample_audio.setVolume(.7)
        self.sample_player.setAudioOutput(self.sample_audio)
        self.build()
        self.player.positionChanged.connect(self.position_changed)
        self.player.durationChanged.connect(lambda d: self.seek.setRange(0, d))
        self.player.playbackStateChanged.connect(lambda state: self.play.setText('Pause' if state == QMediaPlayer.PlaybackState.PlayingState else 'Play'))
        self.player.errorOccurred.connect(lambda *a: self.status.setText('Playback unavailable. Use “Open in player” to watch this file.'))
        self.elapsed_timer = QTimer(self)
        self.elapsed_timer.timeout.connect(self.tick)
        self.elapsed_timer.start(1000)
        self.refresh_recent()
        self.nav_to(0)

    def build(self):
        base = QWidget(); base.setObjectName('workspace')
        self.setCentralWidget(base)
        outer = QHBoxLayout(base); outer.setContentsMargins(0, 0, 0, 0); outer.setSpacing(0)
        sidebar = QFrame(); sidebar.setObjectName('sidebar'); sidebar.setFixedWidth(202)
        rail = QVBoxLayout(sidebar); rail.setContentsMargins(20, 28, 18, 20); rail.setSpacing(8)
        rail.addWidget(label('dub.', 'brand'))
        rail.addWidget(label('YOUR LOCAL DUBBING STUDIO', 'muted', True))
        rail.addSpacing(34)
        rail.addWidget(label('WORKSPACE', 'eyebrow'))
        self.nav = []
        group = QButtonGroup(self); group.setExclusive(True)
        for i, text in enumerate(('New project', 'Studio', 'Exports', 'Ask Codex')):
            b = button(text, lambda checked=False, index=i: self.nav_to(index))
            b.setObjectName('nav'); b.setCheckable(True)
            group.addButton(b); rail.addWidget(b); self.nav.append(b)
        rail.addStretch()
        rail.addWidget(label('LOCAL BY DEFAULT', 'eyebrow'))
        rail.addWidget(label('Voice, subtitles and video stay on this computer.', 'muted', True))
        rail.addSpacing(12)
        rail.addWidget(label('Exports use no Codex', 'pill'))
        rail.addSpacing(14)
        rail.addWidget(button('Open guide', lambda: self.open_path(ROOT / 'README.md')))
        outer.addWidget(sidebar)
        content = QVBoxLayout(); content.setContentsMargins(0, 0, 0, 0); content.setSpacing(0)
        self.pages = QStackedWidget()
        self.pages.addWidget(self.new_page())
        self.pages.addWidget(self.studio_page())
        self.pages.addWidget(self.exports_page())
        self.pages.addWidget(self.codex_page())
        content.addWidget(self.pages, 1)
        bar = QFrame(); bar.setObjectName('jobbar')
        bl = QVBoxLayout(bar); bl.setContentsMargins(26, 12, 26, 12); bl.setSpacing(8)
        row = QHBoxLayout()
        self.status = label('Ready when you are.', 'muted')
        self.status.setWordWrap(True)
        self.elapsed = label('', 'muted')
        self.cancel = button('Stop', self.cancel_job); self.cancel.setEnabled(False)
        self.details = button('Details', lambda: self.log.setVisible(not self.log.isVisible()))
        row.addWidget(self.status, 1); row.addWidget(self.elapsed); row.addWidget(self.details); row.addWidget(self.cancel)
        bl.addLayout(row)
        self.progress = QProgressBar(); self.progress.setRange(0, 1); self.progress.setValue(0)
        self.progress.setTextVisible(False); self.progress.setMaximumHeight(5)
        bl.addWidget(self.progress)
        self.log = QPlainTextEdit(); self.log.setReadOnly(True); self.log.setMaximumHeight(125)
        self.log.setMaximumBlockCount(600); self.log.hide(); bl.addWidget(self.log)
        content.addWidget(bar)
        outer.addLayout(content, 1)

    def page_layout(self, title, subtitle):
        page = QWidget(); layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 26, 28, 20); layout.setSpacing(12)
        layout.addWidget(label(title, 'title'))
        layout.addWidget(label(subtitle, 'muted', True))
        return page, layout

    def new_page(self):
        page, layout = self.page_layout('Give your video a new voice.', 'Burmese narration and subtitles, timed to your video. No cloud rendering.')
        body = QHBoxLayout(); body.setSpacing(20)
        import_card, form = card('Start with your video', 'Paste a YouTube link, drop a video file, or browse your computer.')
        form.setSpacing(10)
        self.video_input = FileInput('Paste a YouTube link or choose a video…')
        self.srt_input = FileInput('Choose a translated .srt file…')
        for text, field, filters in [('VIDEO FILE OR YOUTUBE LINK', self.video_input, 'Video files (*.mp4 *.mkv *.mov *.webm *.avi);;All files (*)'),
                                     ('TRANSLATED SUBTITLES', self.srt_input, 'SubRip subtitles (*.srt)')]:
            form.addWidget(label(text, 'eyebrow'))
            row = QHBoxLayout(); row.addWidget(field, 1)
            row.addWidget(button('Browse', lambda checked=False, f=field, filt=filters: self.pick_file(f, filt)))
            form.addLayout(row)
            if field is self.video_input:
                options = QHBoxLayout()
                self.youtube_quality = QComboBox()
                for title, value in [('Up to 1080p', '1080'), ('Up to 720p', '720'), ('Best available', 'best')]:
                    self.youtube_quality.addItem(title, value)
                options.addWidget(self.youtube_quality)
                self.youtube_button = button('Download video', self.download_youtube)
                options.addWidget(self.youtube_button)
                form.addLayout(options)
        self.project_name = QLineEdit(); self.project_name.setPlaceholderText('e.g. Travel story · Burmese')
        form.addWidget(label('PROJECT NAME', 'eyebrow')); form.addWidget(self.project_name)
        self.new_voice = voice_combo()
        form.addWidget(label('NARRATOR', 'eyebrow')); form.addWidget(self.new_voice)
        form.addWidget(label('You can assign different voices to individual cues later.', 'muted', True))
        form.addSpacing(4)
        form.addWidget(button('Create project', self.create_project, True))
        form.addWidget(button('Open an existing project', self.open_project_dialog))
        body.addWidget(import_card, 3)
        right = QVBoxLayout(); right.setSpacing(16)
        flow, fl = card('A simple path to your dub')
        for title, text in [('01  Import', 'Bring your video and translated, timed SRT.'),
                            ('02  Review', 'Choose a voice, listen to a preview and cover old captions.'),
                            ('03  Export', 'Save your dubbed video, narration and subtitle files.')]:
            fl.addWidget(label(title, 'section')); fl.addWidget(label(text, 'muted', True))
        right.addWidget(flow)
        recent, rl = card('Recent projects')
        self.recent = QListWidget(); self.recent.setMinimumHeight(135)
        self.recent.itemActivated.connect(lambda item: self.load_project(Path(item.data(Qt.ItemDataRole.UserRole))))
        self.recent.itemDoubleClicked.connect(lambda item: self.load_project(Path(item.data(Qt.ItemDataRole.UserRole))))
        rl.addWidget(self.recent)
        rl.addWidget(button('Open selected', self.open_recent))
        right.addWidget(recent, 1)
        body.addLayout(right, 2)
        layout.addLayout(body, 1)
        layout.addWidget(label('Local AI still needs a listening check: names, pronunciation and background separation can be imperfect.', 'muted', True))
        return page

    def studio_page(self):
        page, layout = self.page_layout('Studio', 'Import / Preview / Review / Export')
        header = QHBoxLayout()
        self.project_title = label('No project open', 'section')
        self.project_meta = label('', 'muted')
        header.addWidget(self.project_title); header.addWidget(self.project_meta, 1)
        self.save_button = button('Save changes', self.save_project)
        self.preview_button = button('Generate preview', self.generate_preview)
        self.export_button = button('Export video', self.export_video, True)
        header.addWidget(self.save_button); header.addWidget(self.preview_button); header.addWidget(self.export_button)
        layout.addLayout(header)
        split = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget(); ll = QVBoxLayout(left); ll.setContentsMargins(0, 0, 14, 0); ll.setSpacing(8)
        self.media_choice = QComboBox(); self.media_choice.currentIndexChanged.connect(self.media_changed)
        media_bar = QHBoxLayout(); media_bar.addWidget(self.media_choice, 1)
        media_bar.addWidget(button('Open player', self.open_current_media))
        media_bar.addWidget(button('Video', lambda: self.video_stack.setCurrentIndex(0)))
        self.expand_video = button('Larger video', self.toggle_video_size)
        media_bar.addWidget(self.expand_video)
        ll.addLayout(media_bar)
        self.video_stack = QStackedWidget()
        self.video_widget = VideoSurface()
        self.video_sink = QVideoSink(self)
        self.video_sink.videoFrameChanged.connect(self.video_widget.set_frame)
        self.player.setVideoSink(self.video_sink)
        self.canvas = BlurCanvas(); self.canvas.selected.connect(self.blur_selected)
        self.video_stack.addWidget(self.video_widget); self.video_stack.addWidget(self.canvas)
        ll.addWidget(self.video_stack, 1)
        player_row = QHBoxLayout()
        self.play = button('Play', self.toggle_play)
        self.seek = QSlider(Qt.Orientation.Horizontal); self.seek.sliderMoved.connect(self.player.setPosition)
        self.time_label = label('00:00 / 00:00', 'muted')
        player_row.addWidget(self.play); player_row.addWidget(self.seek, 1); player_row.addWidget(self.time_label)
        ll.addLayout(player_row)
        split.addWidget(left)
        self.tabs = QTabWidget(); self.tabs.setMinimumWidth(315); self.tabs.setMaximumWidth(440)
        for content, title in [(self.voice_tab(), 'Voice'), (self.subtitle_tab(), 'Subtitles'), (self.blur_tab(), 'Blur')]:
            scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setWidget(content)
            self.tabs.addTab(scroll, title)
        split.addWidget(self.tabs); split.setSizes([760, 335])
        layout.addWidget(split, 5)
        tablebar = QHBoxLayout()
        tablebar.addWidget(label('Subtitle cues', 'section'))
        self.filter_errors = QCheckBox('Only issues'); self.filter_errors.toggled.connect(self.populate_cues)
        tablebar.addStretch(); tablebar.addWidget(self.filter_errors)
        tablebar.addWidget(button('Edit selected cue', self.edit_cue))
        layout.addLayout(tablebar)
        self.table = QTableWidget(0, 6)
        self.table.setMinimumHeight(165)
        self.table.setMaximumHeight(230)
        self.table.setHorizontalHeaderLabels(['CUE', 'START', 'END', 'SUBTITLE', 'VOICE', 'LAST RUN'])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True); self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        for i, width in [(0, 48), (1, 94), (2, 94), (4, 95), (5, 110)]:
            self.table.setColumnWidth(i, width)
        self.table.itemSelectionChanged.connect(self.cue_selection_changed)
        self.table.cellDoubleClicked.connect(lambda *a: self.edit_cue())
        layout.addWidget(self.table, 2)
        self.cue_detail = label('Select a cue to inspect its timing or assign a voice.', 'muted', True)
        layout.addWidget(self.cue_detail)
        return page

    def voice_tab(self):
        w = QWidget(); l = QVBoxLayout(w); l.setSpacing(12)
        l.addWidget(label('Default narrator', 'section'))
        self.default_voice = voice_combo(); self.default_voice.currentIndexChanged.connect(self.changed)
        l.addWidget(self.default_voice)
        self.voice_status = label('', 'muted', True); l.addWidget(self.voice_status)
        l.addWidget(button('Preview this voice', self.preview_voice))
        l.addWidget(button('Stop voice sample', self.sample_player.stop))
        l.addWidget(button('Download this voice', self.download_voice))
        l.addWidget(button('Download all four voices', self.download_all_voices))
        l.addWidget(button('Generate all narration', self.generate_narration))
        l.addWidget(label('Preview generates only the selected excerpt. Generate all narration checks every cue and caches the speech for export.', 'muted', True))
        l.addWidget(label('Multiple speakers', 'section'))
        l.addWidget(label('Select cue rows below, then choose their voice.', 'muted', True))
        self.selected_voice = voice_combo(); l.addWidget(self.selected_voice)
        l.addWidget(button('Preview selected speaker', lambda: self.preview_voice(voice=self.selected_voice.currentData())))
        l.addWidget(button('Assign to selected cues', self.assign_selected))
        l.addWidget(button('Use one voice for all cues', self.clear_voices))
        l.addStretch()
        self.timing_label = label('Timing stays fixed. Speech may speed up by up to 15%; lines that still do not fit are flagged.', 'muted', True)
        l.addWidget(self.timing_label)
        return w

    def subtitle_tab(self):
        w = QWidget(); l = QVBoxLayout(w); l.setSpacing(10)
        l.addWidget(label('Burmese subtitles', 'section'))
        l.addWidget(label('Noto Sans Myanmar · white text · dark outline', 'muted', True))
        self.font_size = QSpinBox(); self.font_size.setRange(0, 200); self.font_size.setSpecialValueText('Automatic')
        self.bottom_margin = QSpinBox(); self.bottom_margin.setRange(-1, 500); self.bottom_margin.setSpecialValueText('Automatic')
        for title, control in [('Font size', self.font_size), ('Bottom margin', self.bottom_margin)]:
            l.addWidget(label(title)); l.addWidget(control); control.valueChanged.connect(self.changed)
        l.addWidget(label('Font size uses source-video pixels. Choose Automatic for readable text at the original resolution.', 'muted', True))
        l.addWidget(button('Use automatic subtitle size', lambda: self.font_size.setValue(0)))
        l.addWidget(label('Preview range', 'section'))
        self.preview_start = seconds_input(); self.preview_length = seconds_input(30, 60); self.preview_length.setMinimum(1)
        for title, control in [('Start at', self.preview_start), ('Length (up to 60 seconds)', self.preview_length)]:
            l.addWidget(label(title)); l.addWidget(control); control.valueChanged.connect(self.changed)
        l.addStretch()
        return w

    def blur_tab(self):
        w = QWidget(); l = QVBoxLayout(w); l.setSpacing(10)
        l.addWidget(label('Cover existing captions', 'section'))
        l.addWidget(label('Pause at a useful frame, then drag over the old captions. The selected location is blurred throughout the whole video. Generate preview to see the result.', 'muted', True))
        l.addWidget(button('Select area on this frame', self.capture_blur))
        self.blur_list = QListWidget(); self.blur_list.setMaximumHeight(120)
        self.blur_list.currentRowChanged.connect(self.blur_row_changed); l.addWidget(self.blur_list)
        self.blur_start, self.blur_end = seconds_input(), seconds_input()
        l.addWidget(label('Visible from')); l.addWidget(self.blur_start)
        l.addWidget(label('Until')); l.addWidget(self.blur_end)
        l.addWidget(button('Update time range', self.update_blur))
        l.addWidget(button('Apply selected area to whole video', self.blur_whole_video))
        l.addWidget(button('Remove selected region', self.remove_blur))
        l.addStretch()
        return w

    def exports_page(self):
        page, layout = self.page_layout('Ready for the final cut.', 'Review the voice and background before exporting your full video.')
        c, l = card('Background audio', 'Listen to both preview versions. Keep the separated music/effects only if the result sounds good.')
        row = QHBoxLayout()
        row.addWidget(button('Play narration only', lambda: self.show_media('narration-only.mp4')))
        row.addWidget(button('Play with background', lambda: self.show_media('with-background.mp4')))
        l.addLayout(row)
        self.background_label = label('No project open.', 'muted', True); l.addWidget(self.background_label)
        row = QHBoxLayout()
        row.addWidget(button('Keep separated background', lambda: self.choose_background('keep')))
        row.addWidget(button('Use narration only', lambda: self.choose_background('omit')))
        l.addLayout(row)
        self.background_gain = QSpinBox(); self.background_gain.setRange(-60, 0); self.background_gain.setValue(-12); self.background_gain.setSuffix(' dB')
        self.background_gain.valueChanged.connect(self.changed)
        gainrow = QHBoxLayout(); gainrow.addWidget(label('Background level')); gainrow.addWidget(self.background_gain)
        l.addLayout(gainrow); layout.addWidget(c)
        out, ol = card('Your files')
        self.outputs = QListWidget(); self.outputs.itemDoubleClicked.connect(lambda item: self.open_path(Path(item.data(Qt.ItemDataRole.UserRole))))
        ol.addWidget(self.outputs)
        row = QHBoxLayout()
        row.addWidget(button('Open output folder', self.open_outputs))
        row.addWidget(button('Export / resume', self.export_video, True))
        ol.addLayout(row); layout.addWidget(out, 1)
        layout.addWidget(label('If a line cannot fit, open Studio → Only issues. Edit the cue yourself or try another voice; Dub never cuts words to force a fit.', 'muted', True))
        return page

    def codex_page(self):
        page, layout = self.page_layout('A little help, only when you need it.', 'Optional troubleshooting through your existing Codex sign-in.')
        row = QHBoxLayout()
        self.codex_status = label('Connection not checked', 'pill'); row.addWidget(self.codex_status)
        row.addStretch(); row.addWidget(button('Check connection', self.check_codex))
        row.addWidget(button('Sign in', self.sign_in))
        layout.addLayout(row)
        notice, nl = card('Know what uses AI')
        nl.addWidget(label('Dubbing and exports: local models, no Codex calls.\nAsk Codex: sends your question and the displayed diagnostic summary online and uses your Codex allowance. Connecting does not remove limits.', 'muted', True))
        layout.addWidget(notice)
        self.share_context = QCheckBox('Include technical project summary (no video, audio or subtitle text)')
        self.share_context.setChecked(True); self.share_context.toggled.connect(self.refresh_context)
        layout.addWidget(self.share_context)
        self.context_view = QPlainTextEdit(); self.context_view.setReadOnly(True); self.context_view.setMaximumHeight(125)
        layout.addWidget(self.context_view)
        self.question = QPlainTextEdit(); self.question.setPlaceholderText('e.g. Why does cue 12 exceed its time slot, and what can I change?'); self.question.setMaximumHeight(90)
        layout.addWidget(self.question)
        row = QHBoxLayout()
        self.codex_send = button('Ask Codex', self.ask_codex, True); row.addWidget(self.codex_send)
        self.usage_label = label('No requests made in this session.', 'muted'); row.addWidget(self.usage_label, 1)
        layout.addLayout(row)
        self.answer = QTextBrowser(); self.answer.setOpenExternalLinks(False)
        self.answer.setPlaceholderText('Answers will appear here. Nothing is applied to your project automatically.')
        layout.addWidget(self.answer, 1)
        self.refresh_context()
        return page

    def nav_to(self, index):
        if index in (1, 2) and self.project is None:
            self.status.setText('Create or open a project first.')
            index = 0
        self.pages.setCurrentIndex(index); self.nav[index].setChecked(True)
        if index == 3:
            self.refresh_context()

    def pick_file(self, field, filters):
        path, _ = QFileDialog.getOpenFileName(self, 'Choose file', str(ROOT / 'projects'), filters)
        if path:
            field.setText(path)
            if field is self.video_input and not self.project_name.text():
                self.project_name.setText(Path(path).stem)

    def open_path(self, path):
        if Path(path).exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).resolve())))
        else:
            self.error('That file is not available yet.')

    def error(self, text):
        QMessageBox.warning(self, 'Dub', str(text))

    def active(self):
        return self.job is not None and self.job.isRunning()

    def require_project(self):
        if not self.project:
            self.error('Create or open a project first.'); return False
        return True

    def create_project(self):
        if self.active():
            return
        video, srt = self.video_input.text().strip(), self.srt_input.text().strip()
        if looks_like_link(video):
            if not Path(srt).is_file():
                self.error('Choose your translated SRT, then create the project. To download only, click Download video.'); return
            self.download_youtube(create_after=True)
            return
        if not Path(video).is_file() or not Path(srt).is_file():
            self.error('Choose an existing video and translated SRT.'); return
        name = re.sub(r'[^\w -]', '', self.project_name.text().strip(), flags=re.UNICODE).strip().replace(' ', '-')[:80] or 'Untitled'
        folder = ROOT / 'projects' / name
        if folder.exists():
            folder = folder.with_name(name + '-' + time.strftime('%Y%m%d-%H%M%S'))
        self.start_cli(['prepare', '--video', video, '--srt', srt, '--project', str(folder), '--voice', self.new_voice.currentData()],
                       'Creating your project', lambda: self.load_project(folder))

    def download_youtube(self, checked=False, create_after=False):
        if self.active():
            return
        try:
            url, _ = youtube_url(self.video_input.text())
        except (DubError, ValueError) as e:
            self.error(e); return
        result = ROOT / '.cache' / f'youtube-import-{uuid.uuid4().hex}.json'
        def ready():
            try:
                metadata = json.loads(result.read_text(encoding='utf-8'))
                if not Path(metadata['path']).is_file():
                    raise DubError('Downloaded video is missing; retry the download.')
                self.video_input.setText(metadata['path'])
                if not self.project_name.text().strip():
                    self.project_name.setText(metadata['title'])
                result.unlink(missing_ok=True)
                self.status.setText('Video downloaded and selected. Choose your translated SRT to create the project.')
                if create_after:
                    self.create_project()
            except (OSError, ValueError, KeyError, DubError) as e:
                self.error(e)
        self.start_job([sys.executable, ROOT / 'dub.py', 'youtube', url, '--quality', self.youtube_quality.currentData(),
                        '--result', result], 'Downloading your YouTube video', callback=ready, kind='youtube')

    def open_project_dialog(self):
        if self.active() or not self.check_unsaved():
            return
        path = QFileDialog.getExistingDirectory(self, 'Open project folder', str(ROOT / 'projects'))
        if path:
            self.load_project(Path(path))

    def open_recent(self):
        item = self.recent.currentItem()
        if item:
            self.load_project(Path(item.data(Qt.ItemDataRole.UserRole)))

    def refresh_recent(self):
        self.recent.clear()
        paths = self.settings.get('recent', [])
        demo = ROOT / 'projects' / 'demo-generated' / 'project'
        if demo.exists() and str(demo) not in paths:
            paths = [*paths, str(demo)]
        for value in paths[:8]:
            path = Path(value)
            if (path / 'project.json').exists():
                item = QListWidgetItem('Demo · Burmese' if path == demo else path.name)
                item.setData(Qt.ItemDataRole.UserRole, str(path)); item.setToolTip(str(path)); self.recent.addItem(item)

    def check_unsaved(self):
        if not self.dirty:
            return True
        choice = QMessageBox.question(self, 'Unsaved changes', 'Save your project changes?',
                                      QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel)
        if choice == QMessageBox.StandardButton.Save:
            return self.save_project()
        return choice == QMessageBox.StandardButton.Discard

    def load_project(self, path):
        if self.active() or not self.check_unsaved():
            return
        try:
            project = Project(path)
            self.player.stop()
            self.project = project
            self.loading = True
            c = project.config
            self.default_voice.setCurrentIndex(self.default_voice.findData(c['voice']))
            self.font_size.setValue(c['subtitles'].get('font_size') or 0)
            margin = c['subtitles'].get('margin_bottom')
            self.bottom_margin.setValue(-1 if margin is None else margin)
            self.preview_start.setMaximum(max(0, project.info['duration']-.001))
            self.preview_start.setValue(c['preview']['start'])
            self.preview_length.setValue(c['preview']['duration'])
            self.background_gain.setValue(c['background']['gain_db'])
            self.project_title.setText('Demo · Burmese' if project.root.parent.name == 'demo-generated' else project.root.name)
            self.project_meta.setText(f"{project.info['width']} × {project.info['height']}  ·  {self.clock(project.info['duration']*1000)}  ·  {len(project.cues)} cues")
            self.loading = False; self.dirty = False; self.cues_dirty = False
            self.settings['recent'] = [str(project.root), *[p for p in self.settings.get('recent', []) if p != str(project.root)]][:8]
            atomic_json(self.settings_path, self.settings)
            self.refresh_recent(); self.refresh_project(); self.nav_to(1)
            self.status.setText('Project open. Generate a preview before exporting.')
        except Exception as e:
            self.loading = False; self.error(e)

    def changed(self, *args):
        if self.loading or not self.project:
            return
        self.dirty = True
        self.save_button.setText('Save changes •')
        self.update_voice_status()

    def save_project(self):
        if not self.require_project() or self.active():
            return False
        try:
            c = self.project.config
            c['voice'] = self.default_voice.currentData()
            c['subtitles']['font_size'] = self.font_size.value() or None
            c['subtitles']['margin_bottom'] = None if self.bottom_margin.value() == -1 else self.bottom_margin.value()
            c['preview'] = {'start': self.preview_start.value(), 'duration': self.preview_length.value()}
            c['background']['gain_db'] = self.background_gain.value()
            self.project.validate()
            if self.cues_dirty:
                save_cues(self.project.srt, self.project.cues, self.project.info['duration'])
            self.project.save()
            self.dirty = False; self.cues_dirty = False; self.save_button.setText('Save changes')
            self.populate_cues(); self.refresh_context()
            self.status.setText('Changes saved. Regenerate the preview to see and hear them.')
            return True
        except Exception as e:
            self.error(e); return False

    def update_voice_status(self):
        voice = self.default_voice.currentData()
        installed = (MODEL / 'onnx' / voice / 'decoder.onnx').exists()
        self.voice_status.setText('Installed · runs locally on CPU' if installed else 'Download needed before using this voice.')
        limit = self.project.config.get('timing', {}).get('max_speed', 1.15) if self.project else 1.15
        self.timing_label.setText(f'Timing stays fixed. This project allows up to {round((limit-1)*100)}% speed-up; lines that still do not fit are flagged.')

    def refresh_project(self):
        if not self.project:
            return
        self.populate_cues(); self.refresh_blurs(); self.update_voice_status(); self.refresh_media(); self.refresh_outputs(); self.refresh_context()
        self.save_button.setText('Save changes •' if self.dirty else 'Save changes')
        decision = self.project.config['background']['decision']
        self.background_label.setText({'pending': 'Not decided yet — compare the two previews.', 'keep': 'Selected: retain the separated background.', 'omit': 'Selected: Burmese narration only.'}[decision])

    def reports(self):
        try:
            data = json.loads((self.project.output / 'timing-report.json').read_text(encoding='utf-8'))
            return {c['cue']: c for c in data.get('cues', [])}
        except (ValueError, OSError):
            return {}

    def populate_cues(self, *args):
        if not self.project:
            return
        report = self.reports()
        cues = [c for c in self.project.cues if not self.filter_errors.isChecked() or report.get(c.number, {}).get('status') == 'error']
        self.table.setRowCount(len(cues))
        self.table.setUpdatesEnabled(False)
        for row, cue in enumerate(cues):
            result = report.get(cue.number, {})
            status = 'Needs review' if result.get('status') == 'error' else ('Ready' if result else 'Not generated')
            values = [str(cue.number), timecode(cue.start)[3:], timecode(cue.end)[3:], cue.text.replace('\n', ' / '), DISPLAY[voice_for(cue, self.project.config)], status]
            for col, text in enumerate(values):
                item = QTableWidgetItem(text); item.setData(Qt.ItemDataRole.UserRole, cue.number)
                item.setToolTip(result.get('error', cue.text))
                if col == 3:
                    item.setFont(QFont('Noto Sans Myanmar', 10))
                if col == 5:
                    item.setForeground(QColor('#ff9b93' if status == 'Needs review' else '#d2ef89' if status == 'Ready' else '#9aa4af'))
                self.table.setItem(row, col, item)
            self.table.setRowHeight(row, 44)
        self.table.setUpdatesEnabled(True)

    def selected_numbers(self):
        return [int(self.table.item(i.row(), 0).text()) for i in self.table.selectionModel().selectedRows()]

    def cue_selection_changed(self):
        if not self.project:
            return
        selected = self.selected_numbers()
        if not selected:
            return
        result = self.reports().get(selected[0], {})
        self.cue_detail.setText(result.get('error') or f'{len(selected)} cue(s) selected. Voice changes apply only to these cues.')
        if len(selected) == 1:
            cue = next(c for c in self.project.cues if c.number == selected[0])
            relative = cue.start - self.media_start
            if relative >= 0:
                self.player.setPosition(round(relative*1000))

    def assign_selected(self):
        if not self.require_project() or self.active():
            return
        numbers = self.selected_numbers()
        if not numbers:
            self.error('Select one or more cue rows first.'); return
        self.project.config['voice'] = self.default_voice.currentData()
        assign_voices(self.project.cues, self.project.config, numbers, self.selected_voice.currentData())
        self.changed(); self.populate_cues()

    def clear_voices(self):
        if self.require_project() and not self.active():
            self.project.config['voice_overrides'] = []
            self.changed(); self.populate_cues()

    def edit_cue(self):
        if not self.require_project() or self.active():
            return
        selected = self.selected_numbers()
        if len(selected) != 1:
            self.error('Select exactly one cue to edit.'); return
        index = next(i for i, c in enumerate(self.project.cues) if c.number == selected[0])
        cue = self.project.cues[index]
        dialog = CueDialog(cue, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            edited = Cue(cue.number, dialog.start.value(), dialog.end.value(), dialog.text.toPlainText())
            if edited.end <= edited.start or not edited.text.strip():
                self.error('Enter subtitle text and an end time after the start.'); return
            self.project.cues[index] = edited
            self.cues_dirty = True; self.changed(); self.populate_cues()

    def refresh_media(self):
        current = self.media_choice.currentData()
        self.media_choice.blockSignals(True); self.media_choice.clear()
        self.media_choice.addItem('Original video', str(self.project.video))
        for title, path in [('Preview · narration only', self.project.output / 'preview' / 'narration-only.mp4'),
                            ('Preview · with background', self.project.output / 'preview' / 'with-background.mp4'),
                            ('Final export', self.project.output / 'dubbed.mp4')]:
            if path.exists():
                self.media_choice.addItem(title, str(path))
        found = self.media_choice.findData(current)
        self.media_choice.setCurrentIndex(max(0, found)); self.media_choice.blockSignals(False)
        self.media_changed()

    def media_changed(self, *args):
        value = self.media_choice.currentData()
        if not value or not self.project:
            return
        self.sample_player.stop()
        self.player.stop(); self.video_widget.clear(); self.video_stack.setCurrentIndex(0)
        self.video_widget.display_ratio = self.project.info.get('display_ratio')
        self.media_start = self.project.config['preview']['start'] if Path(value).parent.name == 'preview' else 0
        self.player.setSource(QUrl.fromLocalFile(value))

    def toggle_video_size(self):
        expanded = self.expand_video.text() == 'Larger video'
        self.table.setVisible(not expanded)
        self.tabs.setVisible(not expanded)
        self.cue_detail.setVisible(not expanded)
        self.expand_video.setText('Show controls' if expanded else 'Larger video')

    def toggle_play(self):
        self.sample_player.stop()
        self.video_stack.setCurrentIndex(0)
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    @staticmethod
    def clock(ms):
        seconds = max(0, int(ms // 1000))
        return f'{seconds // 3600:02}:{seconds // 60 % 60:02}:{seconds % 60:02}' if seconds >= 3600 else f'{seconds // 60:02}:{seconds % 60:02}'

    def position_changed(self, ms):
        if not self.seek.isSliderDown():
            self.seek.setValue(ms)
        self.time_label.setText(f'{self.clock(ms)} / {self.clock(self.player.duration())}')

    def open_current_media(self):
        value = self.media_choice.currentData()
        if value:
            self.open_path(Path(value))

    def show_media(self, filename):
        if not self.require_project():
            return
        if self.dirty:
            self.generate_preview()
            return
        path = str(self.project.output / 'preview' / filename)
        index = self.media_choice.findData(path)
        if index < 0:
            self.error('Generate a preview first. Background separation must succeed for the background version.'); return
        self.nav_to(1)
        self.media_choice.blockSignals(True); self.media_choice.setCurrentIndex(index); self.media_choice.blockSignals(False)
        # Reload even when the selected path is unchanged after regeneration.
        self.player.setSource(QUrl())
        self.media_changed(); self.player.play()
        self.status.setText('Playing rendered preview: narration, subtitles and saved blur regions.')

    def refresh_outputs(self):
        self.outputs.clear()
        for name, title in [('dubbed.mp4', 'Dubbed video'), ('narration.wav', 'Burmese narration'), ('subtitles.srt', 'Subtitles · SRT'),
                            ('subtitles.ass', 'Styled subtitles · ASS'), ('timing-report.json', 'Timing report')]:
            path = self.project.output / name
            if path.exists():
                item = QListWidgetItem(f'{title}     ·     {path.stat().st_size / 1024 / 1024:.1f} MB')
                item.setData(Qt.ItemDataRole.UserRole, str(path)); self.outputs.addItem(item)
        if self.outputs.count() == 0:
            item = QListWidgetItem('Your exported files will appear here.'); item.setFlags(Qt.ItemFlag.NoItemFlags); self.outputs.addItem(item)

    def open_outputs(self):
        if self.require_project():
            self.open_path(self.project.output)

    def capture_blur(self):
        if not self.require_project() or not self.save_project():
            return
        self.player.pause()
        at = min(self.project.info['duration'] - .05, self.media_start + self.player.position()/1000)
        at = max(0, round(at, 3))
        path = self.project.output / 'frames' / f'frame-{at:.3f}.png'
        def ready():
            self.canvas.load(path); self.video_stack.setCurrentIndex(1)
            self.status.setText('Drag over the old subtitles. This location will be blurred for the whole video.')
        self.start_cli(['frames', str(self.project.root), '--times', str(at)], 'Preparing a frame for blur', ready)

    def blur_selected(self, region):
        if not self.project or self.active():
            return
        region.update(start=0.0, end=self.project.info['duration'])
        self.project.config['blur_regions'].append(region)
        self.refresh_blurs(); self.blur_list.setCurrentRow(self.blur_list.count()-1); self.changed()
        self.status.setText('Blur area added for the whole video. Click Generate preview to see it with narration and subtitles.')

    def blur_whole_video(self):
        row = self.blur_list.currentRow()
        if self.project and row >= 0 and not self.active():
            self.project.config['blur_regions'][row].update(start=0.0, end=self.project.info['duration'])
            self.refresh_blurs(); self.blur_list.setCurrentRow(row); self.changed()

    def refresh_blurs(self):
        self.blur_list.clear()
        for i, r in enumerate(self.project.config['blur_regions']):
            self.blur_list.addItem(f"Area {i+1} · {r['width']}×{r['height']} · {r['start']:.1f}–{r['end']:.1f}s")

    def blur_row_changed(self, row):
        if self.project and 0 <= row < len(self.project.config['blur_regions']):
            r = self.project.config['blur_regions'][row]
            self.blur_start.setValue(r['start']); self.blur_end.setValue(r['end'])

    def update_blur(self):
        row = self.blur_list.currentRow()
        if self.project and row >= 0 and not self.active():
            if not 0 <= self.blur_start.value() < self.blur_end.value() <= self.project.info['duration']:
                self.error('The blur range must start before it ends, inside the video.'); return
            self.project.config['blur_regions'][row].update(start=self.blur_start.value(), end=self.blur_end.value())
            self.refresh_blurs(); self.blur_list.setCurrentRow(row); self.changed()

    def remove_blur(self):
        row = self.blur_list.currentRow()
        if self.project and row >= 0 and not self.active():
            self.project.config['blur_regions'].pop(row); self.refresh_blurs(); self.changed()

    def download_voice(self):
        self.start_cli(['download', '--voices', self.default_voice.currentData()], 'Downloading a local voice', self.update_voice_status)

    def download_all_voices(self):
        self.start_cli(['download', '--voices', *VOICES], 'Downloading all four local voices', self.update_voice_status)

    def preview_voice(self, checked=False, voice=None):
        if self.active():
            return
        voice = voice or self.default_voice.currentData()
        def play_sample():
            self.player.pause()
            self.sample_player.setSource(QUrl.fromLocalFile(str(voice_sample_path(voice))))
            self.sample_player.play()
            self.status.setText(f'Playing {DISPLAY[voice]} voice sample · generated locally')
        self.start_cli(['voice-sample', '--voice', voice], f'Preparing {DISPLAY[voice]} voice sample', play_sample)

    def generate_narration(self):
        if self.save_project():
            self.start_cli(['narration', str(self.project.root)], 'Generating all narration')

    def generate_preview(self):
        if self.save_project():
            # Release the file before FFmpeg replaces it (especially on Windows).
            self.player.stop(); self.player.setSource(QUrl()); self.video_widget.clear()
            self.start_cli(['preview', str(self.project.root)], 'Generating your preview', lambda: self.show_media('narration-only.mp4'))

    def choose_background(self, decision):
        if self.save_project():
            self.start_cli(['background', str(self.project.root), '--decision', decision], 'Saving the background choice')

    def export_video(self):
        if not self.save_project():
            return
        if self.project.info['has_audio'] and self.project.config['background']['decision'] == 'pending':
            self.nav_to(2)
            self.status.setText('Choose whether to keep the separated background before exporting.')
            return
        self.player.stop(); self.player.setSource(QUrl())
        self.start_cli(['resume', str(self.project.root)], 'Exporting your dubbed video', lambda: self.nav_to(2))

    def start_cli(self, args, title, callback=None):
        return self.start_job([sys.executable, ROOT / 'dub.py', *args], title, callback=callback)

    def start_job(self, command, title, callback=None, input_text=None, kind='pipeline', cwd=ROOT):
        if self.active():
            self.status.setText('Let the current task finish, or stop it first.'); return False
        self.player.pause()
        self.sample_player.stop()
        self.job_kind = kind; self.job_title = title; self.job_started = time.monotonic(); self.job_callback = callback
        self.log.clear(); self.status.setText(title); self.progress.setRange(0, 0); self.cancel.setEnabled(True)
        for control in (self.save_button, self.preview_button, self.export_button, self.codex_send):
            control.setEnabled(False)
        if kind == 'youtube':
            self.video_input.setEnabled(False); self.youtube_button.setEnabled(False); self.youtube_quality.setEnabled(False)
        job = Job(command, cwd, input_text, self)
        self.job = job; self.jobs.append(job)
        job.line.connect(self.job_line)
        job.completed.connect(lambda code, stopped, job=job: QTimer.singleShot(0, lambda: self.job_done(job, code, stopped)))
        job.start()
        return True

    def job_line(self, line):
        if self.job_kind == 'youtube' and line.startswith(EVENT_PREFIX):
            try:
                event = json.loads(line[len(EVENT_PREFIX):])
                percent = event.get('percent')
                if event['phase'] == 'downloading' and percent is not None:
                    self.progress.setRange(0, 100); self.progress.setValue(round(percent))
                    self.status.setText(f'Downloading video / audio · {percent:.0f}%')
                else:
                    self.progress.setRange(0, 0)
                    self.status.setText(event.get('message') or 'Download complete.')
            except (ValueError, KeyError, TypeError):
                pass
            return
        if self.job_kind == 'codex':
            self.codex_events.feed(line)
            if self.codex_events.messages:
                self.answer.setPlainText('\n\n'.join(self.codex_events.messages))
            return
        self.log.appendPlainText(line)
        if self.job_kind == 'auth' and 'Logged in' in line:
            self.codex_status.setText('Connected · ' + ('ChatGPT account' if 'ChatGPT' in line else 'API account'))
        if any(word in line for word in ('Generating cue', 'Rendering ', 'Separating ', 'Reusing ')):
            self.status.setText(line[:180])

    def job_done(self, job, code, stopped):
        if job.isRunning():
            QTimer.singleShot(30, lambda: self.job_done(job, code, stopped)); return
        if self.job is not job:
            return
        self.job = None
        self.jobs = [j for j in self.jobs if j.isRunning()]
        job.deleteLater()
        self.progress.setRange(0, 1); self.progress.setValue(1 if code == 0 else 0); self.cancel.setEnabled(False)
        for control in (self.save_button, self.preview_button, self.export_button, self.codex_send):
            control.setEnabled(True)
        self.video_input.setEnabled(True); self.youtube_button.setEnabled(True); self.youtube_quality.setEnabled(True)
        self.elapsed.setText('')
        if self.job_kind == 'codex':
            usage = self.codex_events.usage
            if usage:
                self.usage_label.setText(f"Last request: {usage.get('input_tokens', 0):,} input / {usage.get('output_tokens', 0):,} output tokens · not remaining quota")
            if self.codex_events.error or (code != 0 and not self.codex_events.messages):
                self.answer.setPlainText(self.codex_events.error or 'Codex could not complete the request. Check sign-in, connection and available usage.')
            self.status.setText('Codex request stopped.' if stopped else 'Codex response ready.' if code == 0 else 'Codex request failed; your local workflow is unaffected.')
            return
        if self.job_kind == 'auth':
            if code != 0:
                self.codex_status.setText('Not connected · sign in to Codex')
            self.status.setText('Connection check finished. No model request was made.')
            return
        if self.project:
            try:
                if not self.dirty:
                    self.project = Project(self.project.root)
                self.refresh_project()
            except Exception as e:
                self.log.appendPlainText(str(e))
        if stopped:
            self.status.setText('Download stopped. Paste the same link and retry to resume available partial files.' if self.job_kind == 'youtube'
                                else 'Stopped. Completed speech is saved; Export / resume will reuse it.')
        elif code:
            self.status.setText('Download failed. Check Details, retry the link, or browse a local file.' if self.job_kind == 'youtube'
                                else 'Task needs attention. Check cue issues and Details. Completed speech is cached.')
            self.log.show()
            if self.project and self.job_kind == 'pipeline':
                errors = [r for r in self.reports().values() if r.get('status') == 'error']
                if errors:
                    self.filter_errors.setChecked(True)
                    self.status.setText(f"{len(errors)} cue(s) need attention. Cue {errors[0]['cue']}: {errors[0]['error']}")
        else:
            self.status.setText('Done. Your files are ready to review.')
            if self.job_callback:
                callback, self.job_callback = self.job_callback, None
                callback()

    def tick(self):
        if self.active():
            self.elapsed.setText(self.clock((time.monotonic() - self.job_started)*1000))

    def cancel_job(self):
        if self.active():
            self.job.cancel(); self.cancel.setEnabled(False); self.status.setText('Stopping the current task…')

    def refresh_context(self, *args):
        if not hasattr(self, 'context_view'):
            return
        self.context = diagnostic_context(self.project) if self.share_context.isChecked() else {'app': 'Dub'}
        self.context_view.setPlainText(json.dumps(self.context, ensure_ascii=False, indent=2))

    def check_codex(self):
        try:
            executable = codex_command()[0]
            self.start_job([executable, 'login', 'status'], 'Checking Codex connection', kind='auth')
        except DubError as e:
            self.codex_status.setText('Codex CLI not found'); self.error(e)

    def sign_in(self):
        try:
            executable = codex_command()[0]
            self.start_job([executable, 'login'], 'Sign in in your browser', kind='auth')
            self.log.show()
        except DubError as e:
            self.error(e)

    def ask_codex(self):
        question = self.question.toPlainText().strip()
        if not question:
            self.error('Enter a question first.'); return
        try:
            command = codex_command()
            self.refresh_context(); self.codex_events = CodexEvents(); self.answer.setPlainText('Waiting for Codex…')
            folder = ROOT / '.cache' / 'codex-help'
            folder.mkdir(parents=True, exist_ok=True)
            self.start_job(command, 'Asking Codex · uses your account allowance', kind='codex',
                           cwd=folder, input_text=codex_prompt(question, self.context))
        except DubError as e:
            self.error(e)

    def closeEvent(self, event):
        if self.active():
            answer = QMessageBox.question(self, 'Task is running', 'Stop the current task and close Dub?', QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore(); return
            self.job.cancel()
            event.ignore()
            QTimer.singleShot(300, self.close_when_idle)
            return
        if not self.check_unsaved():
            event.ignore(); return
        self.player.stop()
        event.accept()

    def close_when_idle(self):
        if self.active():
            QTimer.singleShot(300, self.close_when_idle)
        else:
            self.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--project')
    parser.add_argument('--screenshot', help=argparse.SUPPRESS)
    args = parser.parse_args()
    app = QApplication(sys.argv[:1])
    app.setApplicationName('Dub'); app.setOrganizationName('Dub')
    app.setStyle('Fusion'); app.setStyleSheet(stylesheet())
    font = FONT_DIR / 'NotoSansMyanmar-Regular.ttf'
    if font.exists():
        QFontDatabase.addApplicationFont(str(font))
    window = Window()
    if args.project:
        window.load_project(Path(args.project))
    window.show()
    if args.screenshot:
        def capture():
            window.grab().save(args.screenshot)
            app.quit()
        QTimer.singleShot(2500, capture)
    sys.exit(app.exec())
