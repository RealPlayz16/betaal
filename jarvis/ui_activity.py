"""Betaal Activity. All commands and decisions go back to the existing engine signals."""
from PySide6.QtCore import QAbstractAnimation, QEvent, QPointF, QRectF, QSettings, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QKeySequence, QPainter, QPen, QLinearGradient, QRadialGradient
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLineEdit, QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from . import config
from .plat import keys_text
from .ui_common import (ACCENT, BG, MUTED, STYLE, TEXT, Roll, button, color_for,
                        icon, label, make_icon, motion_allowed, transition, ui_font)
from .ui_history import History, RequestCard
from .ui_orb import Orb
from .ui_overlay import Decisions, Message


class CommandInput(QLineEdit):
    """Windows also sends Ctrl+Alt+J as a typed letter; the Talk and Stop hotkeys must not leave one behind."""
    def keyPressEvent(self, event):
        if QKeySequence(event.keyCombination()) in (QKeySequence(config.TALK_HOTKEY), QKeySequence(config.PANIC_HOTKEY)):
            event.accept()
        else:
            super().keyPressEvent(event)


class TalkButton(QPushButton):
    """Move the painted face towards the pointer, keeping the actual hit area fixed."""
    def __init__(self):
        super().__init__("Talk")
        self.setFont(ui_font(11, QFont.Weight.DemiBold))
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(116, 54)
        self.shift = self.release_from = QPointF()
        self.snap = transition(self, self._return, 130)
        self.setToolTip("Talk  ·  " + keys_text(config.TALK_HOTKEY))

    def mouseMoveEvent(self, event):
        self.snap.stop()
        self.shift = (event.position() - self.rect().center()) * .065 if motion_allowed() else QPointF()
        self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self.release_from = self.shift
        if motion_allowed() and not self.shift.isNull():
            self.snap.start()
        else:
            self._return(1)
        super().leaveEvent(event)

    def _return(self, progress):
        self.shift = self.release_from * (1-progress)
        self.update()

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.translate(self.shift)
            gradient = QLinearGradient(0, 0, 110, 36)
            gradient.setColorAt(0, QColor("#baf9ff" if self.underMouse() else "#82ebed"))
            gradient.setColorAt(1, QColor("#acbcff"))
            p.setBrush(gradient if not self.isDown() else QColor("#85bdda"))
            p.setPen(QPen(QColor("white"), 2) if self.hasFocus() else Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(5, 4, 106, 46), 15, 15)
            icon("mic", BG, 21).paint(p, 24, 16, 21, 21)
            p.setPen(QColor(BG))
            p.drawText(52, 4, 56, 46, Qt.AlignmentFlag.AlignVCenter, "Talk")


class Tour(QFrame):
    """Only the tour translates wheel gestures into page transitions."""
    closed = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("card")
        self.pages = [
            ("Speak or type", f"Choose Talk or press {keys_text(config.TALK_HOTKEY)} to speak. "
             "You can also type a command below and press Enter."),
            ("Review a request", "Check the action and its target before choosing Yes. "
             "Choose No to decline or Stop to cancel the task."),
            ("Stay in control", f"Press {keys_text(config.PANIC_HOTKEY)} to stop a task. "
             "Expand an activity card to review its steps and result."),
        ]
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 14, 20, 14)
        top = QHBoxLayout()
        self.index = label("", 9, ACCENT, True)
        top.addWidget(self.index)
        top.addStretch()
        skip = button("Skip tour", kind="ghost")
        skip.clicked.connect(self.closed.emit)
        top.addWidget(skip)
        layout.addLayout(top)
        self.body = QWidget()
        column = QVBoxLayout(self.body)
        column.setContentsMargins(0, 0, 0, 0)
        self.title = label("", 14, TEXT, True)
        self.description = label("", 10.5, MUTED, wrap=True)
        column.addWidget(self.title)
        column.addWidget(self.description)
        layout.addWidget(self.body)
        footer = QHBoxLayout()
        self.back = button("Back", kind="ghost")
        self.next = button("Next", kind="primary")
        self.back.clicked.connect(lambda: self.go(self.page-1))
        self.next.clicked.connect(lambda: self.go(self.page+1))
        footer.addWidget(self.back)
        footer.addStretch()
        footer.addWidget(self.next)
        layout.addLayout(footer)
        self.slide = transition(self, self._slide)
        self.page = 0
        self.go(0)

    def go(self, page):
        if page >= len(self.pages):
            self.closed.emit()
            return
        if page < 0:
            return
        self.direction = 1 if page > self.page else -1
        self.page = page
        self.index.setText(f"QUICK TOUR    {page+1} / {len(self.pages)}")
        title, detail = self.pages[page]
        self.title.setText(title)
        self.description.setText(detail)
        self.back.setVisible(page != 0)
        self.next.setText("Finish" if page == len(self.pages)-1 else "Next")
        self.next.setAccessibleName(self.next.text())
        if self.slide.state() == QAbstractAnimation.State.Running:
            self.slide.stop()
            self._slide(1)
        self.layout().activate()
        self.home = self.body.pos()
        if self.isVisible() and motion_allowed():
            self.slide.start()

    def wheelEvent(self, event):
        if self.slide.state() != QAbstractAnimation.State.Running and event.angleDelta().y():
            self.go(min(len(self.pages)-1, self.page + (-1 if event.angleDelta().y() > 0 else 1)))
        event.accept()

    def _slide(self, progress):
        self.body.move(self.home.x(), self.home.y()+round(12*self.direction*(1-progress)))


class ActivityWindow(QWidget):
    submitted = Signal(str)
    settings_clicked = Signal()
    talk_clicked = Signal()
    stop_clicked = Signal()
    answered = Signal(bool)

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Betaal")
        self.setWindowIcon(make_icon())
        self.setObjectName("root")
        self.setStyleSheet(STYLE)
        self.resize(580, 764)
        self.setMinimumSize(428, 540)
        self.cards: dict[int, RequestCard] = {}
        self.prefs = QSettings("Betaal", "Activity")
        self.state = "starting"
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 16, 24, 20)
        root.setSpacing(14)
        header = QHBoxLayout()
        mark = label()
        mark.setPixmap(make_icon(size=27).pixmap(27, 27))
        header.addWidget(mark)
        header.addSpacing(3)
        header.addWidget(label("Betaal", 16, TEXT, True))
        header.addStretch()
        self.help = button("Quick tour", "help", "ghost", color=MUTED)
        self.help.clicked.connect(self._tour)
        header.addWidget(self.help)
        gear = button("", "settings", "ghost", "Settings", MUTED)
        gear.setIconSize(QSize(21, 21))
        gear.clicked.connect(self.settings_clicked.emit)
        header.addWidget(gear)
        root.addLayout(header)

        hero = QVBoxLayout()
        hero.setSpacing(3)
        self.orb = Orb()
        hero.addWidget(self.orb, 1)
        self.status = Roll(20)
        hero.addWidget(self.status)
        self.subtitle = label("", 10, MUTED)
        self.subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.subtitle.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.brain = "Loading speech recognition…"
        hero.addWidget(self.subtitle)
        root.addLayout(hero, 5)
        root.addSpacing(1)

        self.panels = QStackedWidget()
        self.panels.setMinimumHeight(75)
        self.history = History()
        self.panels.addWidget(self.history)
        self.empty = QFrame()
        self.empty.setObjectName("card")
        layout = QVBoxLayout(self.empty)
        layout.setContentsMargins(18, 12, 18, 12)
        layout.addWidget(label("Try a command", 12, TEXT, True))
        for example in ("What time is it?", "Open Notepad", "Set volume to 30%"):
            item = button(example, kind="ghost")
            item.setStyleSheet("text-align:left")
            item.clicked.connect(lambda checked=False, s=example: self._fill(s))
            layout.addWidget(item)
        self.panels.addWidget(self.empty)
        self.panels.setCurrentWidget(self.empty)
        self.tour = Tour()
        self.tour.closed.connect(self._dismiss)
        self.panels.addWidget(self.tour)
        if not self.prefs.value("tourComplete", False, type=bool):
            self.panels.setCurrentWidget(self.tour)
        root.addWidget(self.panels, 5)
        self.confirm = QFrame()
        self.confirm.setObjectName("card")
        box = QVBoxLayout(self.confirm)
        box.setContentsMargins(18, 14, 18, 16)
        self.question = Message()
        self.decisions = Decisions()
        self.decisions.answered.connect(self.answered)
        self.decisions.stop_clicked.connect(self.stop_clicked)
        box.addWidget(self.question, 1)
        box.addWidget(self.decisions)
        box.setSpacing(14)
        self.confirm.hide()
        root.addWidget(self.confirm)

        self.composer = QWidget()
        composer = QHBoxLayout(self.composer)
        composer.setContentsMargins(0, 0, 0, 0)
        composer.setSpacing(6)
        entry = QFrame()
        entry.setObjectName("card")
        line = QHBoxLayout(entry)
        line.setContentsMargins(4, 5, 7, 5)
        self.input = CommandInput()
        self.input.setAccessibleName("Typed command")
        self.input.setPlaceholderText("Type a command…")
        self.input.setFont(ui_font(10.5))
        self.input.setStyleSheet("QLineEdit {background:transparent; border:none; padding:0 8px;}"
                                 "QLineEdit:focus {border-bottom:1px solid #86e5f4; border-radius:0;}")
        self.input.returnPressed.connect(self._submit)
        send = button("", "send", "", "Send command", ACCENT)
        send.setFixedWidth(38)
        send.clicked.connect(self._submit)
        line.addWidget(self.input, 1)
        line.addWidget(send)
        self.talk = TalkButton()
        self.talk.clicked.connect(self.talk_clicked.emit)
        self.stop = button("Stop", "stop", "danger", color="#ffa2ab")
        self.stop.setFixedHeight(46)
        self.stop.setToolTip("Stop  ·  " + keys_text(config.PANIC_HOTKEY))
        self.stop.clicked.connect(self.stop_clicked.emit)
        composer.addWidget(entry, 1)
        composer.addWidget(self.talk)
        composer.addWidget(self.stop)
        root.addWidget(self.composer)
        self.set_status("starting", "Starting")
        self.input.setFocus()

    def _tour(self):
        self.tour.go(0)
        self.panels.setCurrentWidget(self.tour)

    def _dismiss(self):
        self.prefs.setValue("tourComplete", True)
        self._show_history()

    def _show_history(self):
        if self.state != "confirm":
            self.panels.setCurrentWidget(self.history if self.history.deck.items else self.empty)

    def _fill(self, text):
        self.input.setText(text)
        self.input.setFocus()

    def _submit(self):
        text = self.input.text().strip()
        if text:
            self.input.clear()
            self.submitted.emit(text)

    def set_status(self, state, title, detail=""):
        self.state = state
        names = {"starting": "Starting", "ready": "Ready", "done": "Ready", "idle": "Ready",
                 "listening": "Listening", "transcribing": "Transcribing", "thinking": "Thinking",
                 "acting": "Working", "confirm": "Confirm action", "speaking": "Speaking", "error": "Something went wrong"}
        self.status.set_status(names.get(state, title), state, TEXT if state in ("idle", "ready", "done")
                               else color_for(state).name())
        self.orb.set_state(state)
        self.setWindowIcon(make_icon(state))
        if state == "confirm":
            self.help.setEnabled(False)
            self.panels.setVisible(self.height() >= 660)
            self.composer.hide()
            self.question.display(detail, self.width()-90, 124)
            self.confirm.show()
            self.question.setFocus()  # reads no keys: half-typed text must not press any button
        else:
            self.hide_confirm()
        captions = {"listening": detail, "error": detail or title, "acting": title,
                    "confirm": "Say yes or no, or choose below.", "starting": detail,
                    "transcribing": "Converting speech to text…"}
        self._caption(captions.get(state) or self.brain)

    def hide_confirm(self):
        if not self.confirm.isHidden():
            self.confirm.hide()
            self.panels.show()
            self.help.setEnabled(True)
            self.composer.show()
            self.input.setFocus()

    def _caption(self, text):
        self.subtitle.setToolTip(text)
        self.subtitle.setText(self.subtitle.fontMetrics().elidedText(
            text, Qt.TextElideMode.ElideRight, self.width()-54))

    def resizeEvent(self, event):
        if not self.confirm.isHidden():
            self.panels.setVisible(self.height() >= 660)
        self._caption(self.subtitle.toolTip())
        self.input.setPlaceholderText("Type a command…" if self.width() >= 460 else "Command…")

    def changeEvent(self, event):
        if event.type() == QEvent.Type.WindowStateChange:
            self.orb.refresh_motion()
        super().changeEvent(event)

    def paintEvent(self, event):
        with QPainter(self) as p:
            glow = QRadialGradient(self.width()/2, 170, 330)
            glow.setColorAt(0, QColor("#1b2342"))
            glow.setColorAt(1, QColor(BG))
            p.fillRect(self.rect(), glow)

    def set_subtitle(self, text):
        self.brain = text
        if self.state in ("idle", "ready", "done"):
            self._caption(text)

    def start_request(self, rid, text, source):
        card = RequestCard(text, source)
        self.cards[rid] = card
        for old in self.history.insert(card):
            self.cards = {i: c for i, c in self.cards.items() if c is not old}
        self._show_history()

    def add_step(self, rid, label):
        if rid in self.cards:
            self.cards[rid].add_step(label)

    def add_step_result(self, rid, result):
        if rid in self.cards:
            self.cards[rid].add_result(result)

    def finish_request(self, rid, reply, status):
        if rid in self.cards:
            self.cards[rid].finish(reply, status)

    def add_error(self, message, details):
        card = RequestCard(message, "system")
        card.finish("", "error")
        card.add_details(details.strip())
        self.history.insert(card)
        self._show_history()

    def latest_card(self):
        return self.cards[max(self.cards)] if self.cards else None
