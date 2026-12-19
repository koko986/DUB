"""Create a small Windows launcher; the model/runtime folders stay beside it."""
import io
from pathlib import Path
import struct
import subprocess
import sys

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt, QRectF
from PySide6.QtGui import QImage, QPainter, QColor, QPen, QPainterPath
from PySide6.QtWidgets import QApplication

root = Path(__file__).resolve().parent.parent
app = QApplication.instance() or QApplication([])
img = QImage(256, 256, QImage.Format.Format_ARGB32)
img.fill(Qt.GlobalColor.transparent)
p = QPainter(img); p.setRenderHint(QPainter.RenderHint.Antialiasing)
p.setBrush(QColor('#d2ef89')); p.setPen(Qt.PenStyle.NoPen)
p.drawRoundedRect(QRectF(8, 8, 240, 240), 58, 58)
path = QPainterPath()
path.moveTo(72, 65); path.lineTo(119, 65)
path.cubicTo(203, 65, 203, 191, 119, 191)
path.lineTo(72, 191); path.closeSubpath()
p.setBrush(QColor('#17200e')); p.drawPath(path)
p.setBrush(QColor('#d2ef89')); p.drawRoundedRect(QRectF(98, 90, 25, 76), 11, 11)
p.drawRoundedRect(QRectF(135, 105, 18, 46), 9, 9)
p.end()
assets = root / 'assets'; assets.mkdir(exist_ok=True)
img.save(str(assets / 'dub.png'))
data = QByteArray(); buffer = QBuffer(data); buffer.open(QIODevice.OpenModeFlag.WriteOnly)
img.save(buffer, 'PNG'); buffer.close(); png = bytes(data)
header = struct.pack('<HHH', 0, 1, 1) + struct.pack('<BBBBHHII', 0, 0, 0, 0, 1, 32, len(png), 22)
(assets / 'dub.ico').write_bytes(header + png)
compiler = Path('C:/Windows/Microsoft.NET/Framework64/v4.0.30319/csc.exe')
subprocess.run([str(compiler), '/nologo', '/target:winexe', '/reference:System.Windows.Forms.dll',
                '/win32icon:' + str(assets / 'dub.ico'), '/out:' + str(root / 'Dub.exe'),
                str(root / 'tools' / 'DubLauncher.cs')], check=True)
print('Built:', root / 'Dub.exe')
