"""Shared UI palette, line icons, accessible buttons and motion policy."""
import ctypes
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QEasingCurve, QVariantAnimation
from PySide6.QtGui import QPainterPath, QColor, QFont, QIcon, QPainter, QPen, QPixmap, QLinearGradient
from PySide6.QtWidgets import QLabel, QPushButton, QWidget

from .plat import MAC

BG, SURFACE, SURFACE_2 = "#0b0e17", "#151a28", "#202638"
BORDER, TEXT, MUTED, ACCENT = "#2a3145", "#f5f7ff", "#a4aec6", "#86e5f4"
STATE_COLORS = {
    "starting": "#b2b9d3", "ready": ACCENT, "idle": ACCENT, "done": ACCENT,
    "listening": "#66f1da", "transcribing": "#78dfff", "thinking": "#bda5ff",
    "acting": "#aab8ff", "confirm": "#ffcd8a", "speaking": "#8aceff", "error": "#ff939e",
    "stopped": MUTED,
}
ACTIVE = {"starting", "listening", "transcribing", "thinking", "acting", "speaking"}


def motion_allowed() -> bool:
    """SPI_GETCLIENTAREAANIMATION. Re-read it so changes take effect without a restart."""
    if MAC:
        from .mac.window import motion_allowed as allowed
        return allowed()
    enabled = ctypes.c_int()
    return bool(ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0)
                and enabled.value)


def transition(parent, update, duration=180):
    animation = QVariantAnimation(parent)
    animation.setDuration(duration)
    animation.setEasingCurve(QEasingCurve.Type.OutCubic)
    animation.setStartValue(0.)
    animation.setEndValue(1.)
    animation.valueChanged.connect(update)
    return animation


def color_for(state: str) -> QColor:
    return QColor(STATE_COLORS.get(state, ACCENT))


def ui_font(size: float, weight=QFont.Weight.Normal) -> QFont:
    if MAC:  # a point is a pixel on a Mac and 1.33 pixels on Windows, and the windows are laid out in pixels
        font = QFont()
        font.setPointSizeF(size * 1.3)
        font.setWeight(weight)
        return font
    font = QFont(["Segoe UI Variable Text", "Segoe UI"])
    font.setPointSizeF(size)
    font.setWeight(weight)
    return font


def label(text="", size=10, color=TEXT, bold=False, wrap=False):
    item = QLabel()
    item.setTextFormat(Qt.TextFormat.PlainText)
    item.setText(text)
    item.setFont(ui_font(size, QFont.Weight.DemiBold if bold else QFont.Weight.Normal))
    item.setStyleSheet(f"background: transparent; color: {color}; border: none")
    item.setWordWrap(wrap)
    item.setMinimumWidth(0)
    return item


@lru_cache(maxsize=96)
def icon(name, color=TEXT, size=18):
    """Draw at double density so the small controls stay sharp on scaled displays."""
    pix = QPixmap(size * 2, size * 2)
    pix.fill(Qt.GlobalColor.transparent)
    with QPainter(pix) as p:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(size / 12, size / 12)
        ink = QColor(color)
        p.setPen(QPen(ink, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        if name == "mic":
            p.drawRoundedRect(QRectF(9, 2, 6, 13), 3, 3)
            p.drawArc(QRectF(5, 5, 14, 14), 180*16, 180*16)
            p.drawLine(12, 19, 12, 22)
        elif name == "keyboard":
            p.drawRoundedRect(QRectF(1.5, 5, 21, 14), 3, 3)
            for x in (5, 8.5, 12, 15.5, 19):
                for y in (9, 12):
                    p.drawPoint(QPointF(x, y))
            p.drawLine(8, 15, 16, 15)
        elif name == "settings":
            p.drawEllipse(QPointF(12, 12), 3, 3)
            p.translate(12, 12)
            for _ in range(6):
                p.drawPolyline([QPointF(-4, -6.93), QPointF(-2.8, -7.5), QPointF(-2, -10),
                                QPointF(2, -10), QPointF(2.8, -7.5), QPointF(4, -6.93)])
                p.rotate(60)
        elif name == "stop":
            p.setBrush(ink)
            p.drawRoundedRect(QRectF(5, 5, 14, 14), 2, 2)
        elif name == "mark":
            # Betaal hangs upside down from his tree: tail up, head down.
            grad = QLinearGradient(0, 24, 24, 0)
            grad.setColorAt(0, ink)
            grad.setColorAt(1, QColor("#c9a2ff"))
            ghost = QPainterPath(QPointF(3, 13))
            ghost.lineTo(3, 2)
            for x in (6, 12, 18):
                ghost.quadTo(QPointF(x - 1.5, 6.5), QPointF(x, 4.5) if x < 18 else QPointF(18, 5.5))
                ghost.quadTo(QPointF(x + 1.5, 1.5), QPointF(x + 3, 2.5) if x < 18 else QPointF(21, 2))
            ghost.lineTo(21, 13)
            ghost.arcTo(QRectF(3, 4, 18, 18), 0, -180)
            for x in (8.6, 15.4):
                ghost.addEllipse(QPointF(x, 14.6), 1.75, 2.3)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(grad)
            p.drawPath(ghost)
        elif name == "list":
            for y in [6, 12, 18]:
                p.drawLine(4, y, 20, y)
        elif name == "stack":
            p.drawRoundedRect(QRectF(3, 4, 18, 10), 2, 2)
            p.drawLine(5, 17, 19, 17)
            p.drawLine(8, 20, 16, 20)
        elif name == "help":
            p.drawEllipse(QPointF(12, 12), 9, 9)
            p.drawArc(QRectF(9, 7, 6, 6), 0, 180*16)
            p.drawPolyline([QPointF(15, 10), QPointF(12, 13), QPointF(12, 14)])
            p.drawPoint(12, 17)
        elif name == "alert":
            p.drawEllipse(QPointF(12, 12), 9, 9)
            p.drawLine(12, 7, 12, 13)
            p.drawPoint(12, 17)
        elif name == "send":
            p.drawLine(12, 20, 12, 4)
            p.drawPolyline([QPointF(5, 11), QPointF(12, 4), QPointF(19, 11)])
        elif name in ("up", "down"):
            y = 3 if name == "up" else -3
            p.drawPolyline([QPointF(6, 12+y), QPointF(12, 12-y), QPointF(18, 12+y)])
    pix.setDevicePixelRatio(2)
    return QIcon(pix)


def make_icon(state="idle", size=64):
    return icon("mark", color_for(state).name(), size)


def button(text, glyph="", kind="", hint="", color=TEXT):
    item = QPushButton(text)
    item.setObjectName(kind)
    item.setFont(ui_font(10, QFont.Weight.DemiBold))
    item.setCursor(Qt.CursorShape.PointingHandCursor)
    item.setAccessibleName(hint or text)
    if hint:
        item.setToolTip(hint)
    if glyph:
        item.setIcon(icon(glyph, color))
        item.setIconSize(QSize(18, 18))
    item.setMinimumHeight(36)
    return item


STYLE = f"""
QWidget#root {{background: {BG};}}
QLabel {{color: {TEXT};}}
QFrame#card {{background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 16px;}}
QScrollArea, QWidget#listHost {{border:none; background:transparent;}}
QScrollBar:vertical {{background:transparent; width:8px;}}
QScrollBar::handle:vertical {{background:#424e68; border-radius:4px; min-height:24px;}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{height:0;}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{background:transparent;}}
QPushButton, QLineEdit {{background:{SURFACE_2}; border:1px solid {BORDER}; color:{TEXT};
    border-radius:11px; padding:0 12px; min-height:36px;}}
QLineEdit {{selection-background-color:#42639f; selection-color:white;}}
QPushButton#ghost {{background:transparent; border-color:transparent; color:{MUTED}; padding:0 7px;}}
QPushButton:hover, QPushButton#ghost:hover {{background:#2b344b; color:white;}}
QPushButton#primary {{background:{ACCENT}; border-color:{ACCENT}; color:#091724;}}
QPushButton#primary:hover {{background:#b1f6ff;}}
QPushButton#danger {{color:#ffa2ab; background:#2c1e2b; border-color:#593040;}}
QPushButton#danger:hover {{background:#492634;}}
QPushButton:checked {{background:#2b344b;}}
QPushButton:pressed {{background:#384460;}}
QPushButton:disabled {{color:#8590a6; background:#191e2c;}}
QPushButton:focus, QPushButton#ghost:focus, QPushButton#danger:focus, QLineEdit:focus,
QComboBox:focus, QCheckBox:focus {{border:1px solid {ACCENT};}}
QPushButton#primary:focus {{border:2px solid white;}}
"""


class Roll(QWidget):
    """One finite vertical roll when a short status changes."""
    def __init__(self, size=19, centered=True):
        super().__init__()
        self.setFont(ui_font(size, QFont.Weight.DemiBold))
        self.setFixedHeight(self.fontMetrics().height() + 4)
        self.align = Qt.AlignmentFlag.AlignCenter if centered else Qt.AlignmentFlag.AlignVCenter
        self.text = self.previous = ""
        self.ink = QColor(TEXT)
        self.offset = 0
        self.animation = transition(self, self._step)

    def _step(self, value):
        self.offset = round((1-value) * self.height())
        self.update()

    def set_status(self, text, state, color=TEXT):
        self.animation.stop()
        self.previous, self.text = self.text, text
        self.setAccessibleName(text)
        self.ink = QColor(color)
        self._step(1.)
        if (self.previous and self.previous != text and self.isVisible()
                and state in ACTIVE and motion_allowed()):
            self.animation.start()
            self._step(0.)

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setPen(self.ink)
            for text, dy in [(self.previous, self.offset-self.height()), (self.text, self.offset)]:
                if dy + self.height() > 0:
                    shown = self.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, self.width())
                    p.drawText(self.rect().translated(0, dy), self.align, shown)
