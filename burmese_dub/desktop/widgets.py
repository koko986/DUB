from PySide6.QtCore import Qt, QRectF, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QWidget, QLineEdit, QLabel, QVBoxLayout, QFrame, QPushButton, QSizePolicy


def label(text, role=None, wrap=False):
    w = QLabel(text)
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setWordWrap(wrap)
    w.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
    if role:
        w.setObjectName(role)
    return w


def button(text, callback=None, primary=False):
    w = QPushButton(text)
    w.setCursor(Qt.CursorShape.PointingHandCursor)
    if primary:
        w.setObjectName('primary')
    if callback:
        w.clicked.connect(callback)
    return w


def card(title=None, subtitle=None):
    w = QFrame()
    w.setObjectName('card')
    layout = QVBoxLayout(w)
    layout.setContentsMargins(22, 20, 22, 20)
    layout.setSpacing(14)
    if title:
        layout.addWidget(label(title, 'section'))
    if subtitle:
        layout.addWidget(label(subtitle, 'muted', True))
    return w, layout


class FileInput(QLineEdit):
    def __init__(self, placeholder):
        super().__init__()
        self.setPlaceholderText(placeholder)
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and event.mimeData().urls()[0].isLocalFile():
            event.acceptProposedAction()

    def dropEvent(self, event):
        self.setText(event.mimeData().urls()[0].toLocalFile())
        event.acceptProposedAction()


class BlurCanvas(QWidget):
    selected = Signal(dict)

    def __init__(self):
        super().__init__()
        self.pixmap = QPixmap()
        self.origin = None
        self.selection = QRectF()
        self.setMinimumHeight(200)
        self.setCursor(Qt.CursorShape.CrossCursor)

    def load(self, path):
        self.pixmap = QPixmap(str(path))
        self.selection = QRectF()
        self.update()

    def image_rect(self):
        if self.pixmap.isNull():
            return QRectF()
        size = self.pixmap.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
        return QRectF((self.width()-size.width())/2, (self.height()-size.height())/2, size.width(), size.height())

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor('#080a0c'))
        area = self.image_rect()
        if not area.isEmpty():
            p.drawPixmap(area.toRect(), self.pixmap)
        if not self.selection.isEmpty():
            p.fillRect(self.selection, QColor(210, 239, 137, 50))
            p.setPen(QPen(QColor('#d2ef89'), 2))
            p.drawRect(self.selection)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.image_rect().contains(event.position()):
            self.origin = event.position()
            self.selection = QRectF(self.origin, self.origin)

    def mouseMoveEvent(self, event):
        if self.origin is not None:
            self.selection = QRectF(self.origin, event.position()).normalized().intersected(self.image_rect())
            self.update()

    def mouseReleaseEvent(self, event):
        if self.origin is None:
            return
        self.mouseMoveEvent(event)
        self.origin = None
        area, selection = self.image_rect(), self.selection
        if selection.width() < 4 or selection.height() < 4 or area.isEmpty():
            return
        sx, sy = self.pixmap.width()/area.width(), self.pixmap.height()/area.height()
        x = round((selection.left()-area.left())*sx)
        y = round((selection.top()-area.top())*sy)
        width = min(round(selection.width()*sx), self.pixmap.width()-x)
        height = min(round(selection.height()*sy), self.pixmap.height()-y)
        if min(width, height) >= 4:
            self.selected.emit({'x': x, 'y': y, 'width': width, 'height': height})


class VideoSurface(QWidget):
    """A raster video surface that also works on low-VRAM and remote desktops."""
    def __init__(self):
        super().__init__()
        self.frame = None
        self.display_ratio = None
        self.setMinimumSize(340, 240)

    def set_frame(self, frame):
        if frame.isValid():
            self.frame = frame.toImage()
            self.update()

    def clear(self):
        self.frame = None
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor('#080a0c'))
        if self.frame is not None and not self.frame.isNull():
            area = self.image_rect()
            p.drawImage(area, self.frame)
        else:
            p.setPen(QColor('#9aa4af'))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, 'Press Play to preview your video')

    def image_rect(self):
        if self.frame is None or self.frame.isNull():
            return QRectF()
        ratio = self.display_ratio or self.frame.width() / self.frame.height()
        width = min(self.width(), self.height() * ratio)
        height = width / ratio
        return QRectF((self.width()-width)/2, (self.height()-height)/2, width, height)
