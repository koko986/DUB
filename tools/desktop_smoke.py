"""Exercise the real desktop and take review screenshots without AI requests."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import sys
from pathlib import Path
import time
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QFontDatabase
from PySide6.QtTest import QTest
from burmese_dub.core import ROOT, FONT_DIR
from burmese_dub.desktop.app import Window
from burmese_dub.desktop.theme import stylesheet

app = QApplication([]); app.setStyle('Fusion'); app.setStyleSheet(stylesheet())
QFontDatabase.addApplicationFont(str(FONT_DIR / 'NotoSansMyanmar-Regular.ttf'))
window = Window(); window.show(); QTest.qWait(300)
folder = ROOT / 'assets' / 'screenshots'; folder.mkdir(exist_ok=True)
window.grab().save(str(folder / 'dub-home.png'))
window.load_project(ROOT / 'projects' / 'demo-generated' / 'project')
assert window.table.rowCount() == 3
window.show_media('narration-only.mp4'); QTest.qWait(3000); window.player.pause()
window.grab().save(str(folder / 'dub-studio.png'))
window.start_cli(['check', str(window.project.root)], 'Checking the desktop job connection')
deadline = time.monotonic() + 30
while window.job is not None and time.monotonic() < deadline:
    app.processEvents(); QTest.qWait(30)
assert window.job is None, 'Desktop job did not complete'
assert 'valid' in window.log.toPlainText(), window.log.toPlainText()
window.nav_to(3); window.check_codex()
deadline = time.monotonic() + 30
while window.job is not None and time.monotonic() < deadline:
    app.processEvents(); QTest.qWait(30)
assert window.job is None, 'Connection check did not complete'
assert 'Connected' in window.codex_status.text(), window.log.toPlainText()
window.grab().save(str(folder / 'dub-codex.png'))
window.close(); app.processEvents()
print('Desktop smoke passed: project, playback, background job, saved Codex sign-in. No inference requested.')
