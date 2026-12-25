"""Non-activating status pill. Confirmation and interruption never wait for an animation."""
import ctypes
from ctypes.wintypes import MSG

from PySide6.QtCore import QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPen, QTextOption
from PySide6.QtWidgets import QHBoxLayout, QTextEdit, QVBoxLayout, QWidget

from .plat import MAC
from .ui_common import ACTIVE, STYLE, TEXT, Roll, button, color_for, ui_font
from .ui_orb import Orb


class Message(QTextEdit):
    """Plain text with a bounded, wheel-scrollable area even for unbroken paths."""
    def __init__(self):
        super().__init__()
        self.setReadOnly(True)
        self.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet(f"background:transparent; color:{TEXT}; border:none; padding:0")
        self.setFont(ui_font(10.5))
        self.document().setDocumentMargin(0)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.setAccessibleName("Request details")

    def display(self, text, width, limit):
        self.setPlainText(text)
        self.document().setTextWidth(width - 12)
        self.setFixedHeight(min(limit, int(self.document().size().height()) + 4))
        self.verticalScrollBar().setValue(0)
        self.setVisible(bool(text))


class Decisions(QWidget):
    answered = Signal(bool)
    stop_clicked = Signal()

    def __init__(self):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.stop = button("Stop", "stop", "danger", color="#ffa2ab")
        self.no = button("No")
        self.yes = button("Yes", kind="primary")
        self.no.setMinimumWidth(78)
        self.yes.setMinimumWidth(78)
        row.addWidget(self.stop)
        row.addStretch()
        row.addWidget(self.no)
        row.addWidget(self.yes)
        self.yes.clicked.connect(lambda: self.answered.emit(True))
        self.no.clicked.connect(lambda: self.answered.emit(False))
        self.stop.clicked.connect(self.stop_clicked.emit)


class Overlay(QWidget):
    answered = Signal(bool)
    stop_clicked = Signal()

    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setWindowTitle("Betaal")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)
        self.setStyleSheet(STYLE)
        self.state = "idle"
        self.avoid = None  # a window the pill shouldn't cover
        self.indicator = Orb(compact=True)
        self.title = Roll(10, centered=False)
        self.detail = Message()
        self.buttons = Decisions()
        self.buttons.answered.connect(self.answered)
        self.buttons.stop_clicked.connect(self.stop_clicked)
        self.stop = button("Stop", "stop", "danger", color="#ffa2ab")
        self.stop.clicked.connect(self.stop_clicked.emit)
        content = QVBoxLayout()
        content.setSpacing(2)
        content.addWidget(self.title)
        content.addWidget(self.detail)
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(self.indicator)
        row.addLayout(content, 1)
        row.addWidget(self.stop)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 18, 12)
        layout.setSpacing(10)
        layout.addLayout(row)
        layout.addWidget(self.buttons)
        for widget in [self, *self.findChildren(QWidget)]:
            widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.detail.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide)

    def show_state(self, state: str, title: str, detail: str) -> None:
        self._hide_timer.stop()
        self.state = state
        area = self.screen().availableGeometry()
        width = min(488 if state == "confirm" else 448, area.width() - 16)
        self.setFixedWidth(width)
        self.indicator.set_state(state)
        self.title.set_status(title, state, color_for(state).name())
        self.buttons.setVisible(state == "confirm")
        self.stop.setVisible(state in ACTIVE and state != "starting")
        space = width - 104 - (self.stop.sizeHint().width() + 12 if not self.stop.isHidden() else 0)
        self.detail.display(detail, space, max(60, area.height() // 3))
        self.layout().activate()
        self.adjustSize()
        self.move(self._place(area))
        self.update()
        self.show()
        if state not in ACTIVE and state != "confirm":
            self._hide_timer.start(6500 if state == "error" else 4000)

    def _place(self, area):
        """Bottom centre, or a bottom corner if that would cover the open Activity window's buttons."""
        y = area.bottom() - self.height() - 24
        spots = [QPoint(x, y) for x in (area.center().x() - self.width()//2,
                                        area.right() - self.width() - 8, area.left() + 8)]
        if self.avoid is not None and self.avoid.isVisible() and not self.avoid.isMinimized():
            busy = self.avoid.frameGeometry()
            return next((s for s in spots if not busy.intersects(QRect(s, self.size()))), spots[0])
        return spots[0]

    def set_level(self, level):
        self.indicator.set_level(level)

    def hide_confirm(self):
        if self.state == "confirm":
            self.buttons.hide()

    def nativeEvent(self, event_type, message):
        # MA_NOACTIVATE delivers the mouse event without giving Betaal keyboard focus.
        if event_type == b"windows_generic_MSG" and MSG.from_address(int(message)).message == 0x0021:
            return True, 3
        return super().nativeEvent(event_type, message)

    def showEvent(self, event):
        # Set WS_EX_NOACTIVATE before Windows shows the native tool window.
        if QGuiApplication.platformName() == "windows":
            user32 = ctypes.windll.user32
            hwnd = ctypes.c_void_p(int(self.winId()))
            style = user32.GetWindowLongW(hwnd, -20)
            user32.SetWindowLongW(hwnd, -20, style | 0x08000000 | 0x80)
        super().showEvent(event)
        if MAC and QGuiApplication.platformName() == "cocoa":
            from .mac.window import float_everywhere
            float_everywhere(self)

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(QPen(color_for(self.state).darker(190), 1))
            p.setBrush(QColor("#111623"))
            p.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 24, 24)
