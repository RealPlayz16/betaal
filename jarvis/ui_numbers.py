"""Numbers drawn over the buttons and links of the window in front, for "show numbers" and "click 5".

One transparent window per screen. Clicks go straight through them, and they never take focus or appear in
Alt+Tab, so Betaal's checks of which window is in front are unaffected."""
from PySide6.QtCore import QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget

from .plat import MAC
from .ui_common import ui_font

SHOW_FOR_MS = 45_000  # the numbers are only valid while the window is unchanged, at most this long


class _Layer(QWidget):
    def __init__(self, screen):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool | Qt.WindowType.WindowTransparentForInput
                         | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)
        self.setScreen(screen)
        self.setGeometry(screen.geometry())
        self.badges: list[tuple[int, QPoint]] = []
        self.cells: list[tuple[int, QRect]] = []

    def showEvent(self, event):
        super().showEvent(event)
        if MAC and QGuiApplication.platformName() == "cocoa":
            from .mac.window import float_everywhere
            float_everywhere(self)

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setFont(ui_font(9, QFont.Weight.Bold))
            for number, box in self.cells:
                p.setPen(QPen(QColor(255, 209, 102, 220), 2))
                p.setBrush(QColor(11, 15, 25, 40))
                p.drawRect(box)
                badge = QRect(box.center().x() - 16, box.center().y() - 14, 32, 28)
                p.setPen(QPen(QColor("#0b0f19"), 1))
                p.setBrush(QColor("#ffd166"))
                p.drawRoundedRect(badge, 8, 8)
                p.drawText(badge, Qt.AlignmentFlag.AlignCenter, str(number))
            for number, at in self.badges:
                text = str(number)
                box = QRect(at.x(), at.y(), 10 + 8 * len(text), 20)
                p.setPen(QPen(QColor("#0b0f19"), 1))
                p.setBrush(QColor("#ffd166"))
                p.drawRoundedRect(box, 6, 6)
                p.setPen(QColor("#0b0f19"))
                p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)


def _ratio(screen) -> float:
    """Physical pixels per point. A Mac gives every position in points already."""
    return 1.0 if MAC else screen.devicePixelRatio()


def to_logical(screen, x: int, y: int) -> QPoint:
    """UI Automation gives physical pixels. Qt keeps each screen's top-left and scales the rest by its DPI."""
    origin, ratio = screen.geometry().topLeft(), _ratio(screen)
    return QPoint(origin.x() + round((x - origin.x()) / ratio), origin.y() + round((y - origin.y()) / ratio))


class Numbers:
    def __init__(self):
        self.layers: list[_Layer] = []
        self.timer = QTimer()
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(lambda: self.show_marks([]))

    def show_grid(self, cells: list) -> None:
        self.show_marks([])
        if not cells:
            return
        for screen in QGuiApplication.screens():
            layer = _Layer(screen)
            native = screen.geometry()
            ratio = _ratio(screen)
            physical = QRect(native.x(), native.y(), round(native.width() * ratio), round(native.height() * ratio))
            for number, left, top, right, bottom in cells:
                if physical.contains((left + right) // 2, (top + bottom) // 2):
                    a, b = to_logical(screen, left, top), to_logical(screen, right, bottom)
                    layer.cells.append((number, QRect(a, b).translated(-native.topLeft()).adjusted(1, 1, -1, -1)))
            if layer.cells:
                layer.show()
                self.layers.append(layer)
        self.timer.start(SHOW_FOR_MS)

    def show_marks(self, marks: list) -> None:
        for layer in self.layers:
            layer.hide()
            layer.deleteLater()
        self.layers = []
        self.timer.stop()
        if not marks:
            return
        for screen in QGuiApplication.screens():
            layer = _Layer(screen)
            native = screen.geometry()
            ratio = _ratio(screen)
            physical = QRect(native.x(), native.y(), round(native.width() * ratio), round(native.height() * ratio))
            for number, left, top, *_ in marks:
                if physical.contains(left, top):
                    layer.badges.append((number, to_logical(screen, left, top) - native.topLeft()))
            if layer.badges:
                layer.show()
                self.layers.append(layer)
        self.timer.start(SHOW_FOR_MS)
