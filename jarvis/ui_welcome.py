"""The first-start guide: pick and check the microphone, try the wake word three times, then one real command.
It can be skipped at any step, and opened again from Settings. Nothing it hears is saved."""
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox, QDialog, QHBoxLayout, QProgressBar, QPushButton, QStackedWidget, QVBoxLayout, QWidget,
)

from . import config, settings
from .plat import MAC_WORDS, SYSTEM, TRAY
from .ui_common import ACCENT, BG, BORDER, MUTED, STYLE, SURFACE_2, TEXT, label, make_icon

EXTRA = f"""
QDialog#root {{ background: {BG}; }}
QComboBox {{ background: {SURFACE_2}; color: {TEXT}; border: 1px solid {BORDER}; border-radius: 10px; padding: 7px 10px; }}
QComboBox QAbstractItemView {{ background: {SURFACE_2}; color: {TEXT}; selection-background-color: {ACCENT};
                               selection-color: {BG}; }}
QProgressBar {{ background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 7px; height: 14px; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 6px; }}
"""
DEFAULT_MIC = f"{SYSTEM} default microphone"
TRIES = 3


class WelcomeGuide(QDialog):
    done = Signal(bool)  # True when finished, False when skipped

    def __init__(self, engine, microphones: list, parent=None) -> None:
        super().__init__(parent)
        self.engine = engine
        self.setWindowTitle("Welcome to Betaal")
        self.setWindowIcon(make_icon("idle"))
        self.setObjectName("root")
        self.setStyleSheet(STYLE + EXTRA)
        self.setFixedWidth(520)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
        self.heard, self.voice_request = 0, None
        phrase = config.WAKE_PHRASE

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 18)
        root.setSpacing(14)
        self.step = label("", 9, MUTED)
        root.addWidget(self.step)
        self.pages = QStackedWidget()
        root.addWidget(self.pages, 1)

        # 1. microphone
        page, lay = self._page("Which microphone should Betaal use?",
                               "Say a few words. The bar should move when you talk.")
        self.mic = QComboBox()
        self.mic.setAccessibleName("Microphone")
        self.mic.addItem(DEFAULT_MIC, "")
        for name in microphones:
            self.mic.addItem(name, name)
        i = self.mic.findData(config.MIC_DEVICE)
        self.mic.setCurrentIndex(max(0, i))
        self.mic.currentIndexChanged.connect(self._pick_mic)
        lay.addWidget(self.mic)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.bar.setAccessibleName("Microphone level")
        lay.addWidget(self.bar)
        self.mic_note = label("", 9.5, MUTED, wrap=True)
        lay.addWidget(self.mic_note)
        lay.addStretch(1)

        # 2. wake word
        page, lay = self._page(f"Now say \u201c{phrase}\u201d {TRIES} times",
                               "Pause for a second between each one. Talk normally, from where you usually sit.")
        if phrase == "Hey Betaal":
            lay.addWidget(label("Say it the Hindi way: \u201cBay-tahl\u201d.", 10, wrap=True))
        self.dots = label("\u25cb  " * TRIES, 26, ACCENT)
        self.dots.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.dots)
        self.wake_note = label("Listening\u2026", 10, MUTED, wrap=True)
        self.wake_note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.wake_note)
        lay.addStretch(1)
        self.stuck = QTimer(self, singleShot=True, interval=20000, timeout=self._wake_hint)

        # 3. one command
        page, lay = self._page("Try a real command",
                               f"Say \u201c{phrase}, what time is it?\u201d")
        self.result = label("Waiting for you\u2026", 11, MUTED, wrap=True)
        lay.addWidget(self.result)
        lay.addStretch(1)

        # 4. done
        page, lay = self._page("You're all set",
                               f"Say \u201c{phrase}\u201d, then what you want. A few to start with:")
        for example in ("open Safari" if MAC_WORDS else "open Notepad", "set the volume to 30", "open Spotify and play some music",
                        "remind me in 10 minutes to stretch"):
            lay.addWidget(label(f"\u2022  {example}", 10.5))
        lay.addWidget(label(f"Say \u201c{phrase}, what can I say?\u201d any time for more. You can open this guide "
                            "again from Settings.", 9.5, MUTED, wrap=True))
        lay.addStretch(1)

        buttons = QHBoxLayout()
        self.skip = QPushButton("Skip the guide")
        self.skip.setObjectName("ghost")
        self.skip.clicked.connect(lambda: self._close(False))
        self.next = QPushButton("Next")
        self.next.setObjectName("primary")
        self.next.setDefault(True)
        self.next.clicked.connect(self._next)
        buttons.addWidget(self.skip)
        buttons.addStretch(1)
        buttons.addWidget(self.next)
        for b in (self.skip, self.next):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
        root.addLayout(buttons)

        engine.idle_level.connect(self._level)
        engine.practice_woke.connect(self._woke)
        engine.request_started.connect(self._started)
        engine.request_finished.connect(self._finished)
        self._show(0)

    def _page(self, title: str, subtitle: str):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(label(title, 15, bold=True, wrap=True))
        lay.addWidget(label(subtitle, 10.5, MUTED, wrap=True))
        self.pages.addWidget(page)
        return page, lay

    def _show(self, index: int) -> None:
        self.pages.setCurrentIndex(index)
        self.step.setText(f"Step {index + 1} of {self.pages.count()}")
        self.engine.metering = index == 0
        self.engine.practice = index == 1
        self.next.setText("Finish" if index == self.pages.count() - 1 else "Next")
        self.skip.setVisible(index < self.pages.count() - 1)
        if index == 0:
            listening = getattr(self.engine, "wake_enabled", True) and getattr(self.engine, "mic", True)
            self.mic_note.setText("" if listening else
                                  "Betaal isn't listening right now. Turn on \u201cListen\u201d in "
                                  f"the {TRAY} menu first.")
        if index == 1:
            self.stuck.start()

    def _next(self) -> None:
        index = self.pages.currentIndex()
        if index == self.pages.count() - 1:
            self._close(True)
        else:
            self._show(index + 1)

    def _pick_mic(self) -> None:
        name = self.mic.currentData() or ""
        settings.save({"JARVIS_MIC_DEVICE": name or None})
        self.bar.setValue(0)
        self.engine.use_microphone(name)

    def _level(self, value: float) -> None:
        self.bar.setValue(int(min(1.0, value) * 100))

    def _woke(self) -> None:
        if self.pages.currentIndex() != 1 or self.heard >= TRIES:
            return
        self.heard += 1
        self.stuck.start()
        self.dots.setText("\u25cf  " * self.heard + "\u25cb  " * (TRIES - self.heard))
        self.wake_note.setText("Heard it! Once more." if self.heard < TRIES else
                               "Heard you every time. Click Next.")

    def _wake_hint(self) -> None:
        if self.pages.currentIndex() == 1 and self.heard < TRIES:
            self.wake_note.setText("Not hearing it yet. Try a little louder or closer, or click Next to go on. "
                                   "You can make Betaal more sensitive in Settings.")

    def _started(self, rid: int, text: str, source: str) -> None:
        if self.pages.currentIndex() == 2 and source == "voice":
            self.voice_request = rid

    def _finished(self, rid: int, reply: str, status: str) -> None:
        if self.pages.currentIndex() != 2 or rid != self.voice_request:
            return
        if status == "ok":
            self.result.setText(f"\u2713  It worked. Betaal said: \u201c{reply}\u201d")
            self.result.setStyleSheet(f"color: {ACCENT}; background: transparent;")
        else:
            self.result.setText("That one didn't work. Try again, a little slower, or click Next.")

    def _close(self, finished: bool) -> None:
        settings.save({"JARVIS_WELCOME_DONE": "1"})
        self.done.emit(finished)
        self.close()

    def closeEvent(self, event) -> None:
        if should_show():  # closed with the window's X counts as seen too: the guide opens once (Settings reopens it)
            settings.save({"JARVIS_WELCOME_DONE": "1"})
        self.engine.metering = self.engine.practice = False
        self.stuck.stop()
        for signal, slot in ((self.engine.idle_level, self._level), (self.engine.practice_woke, self._woke),
                             (self.engine.request_started, self._started),
                             (self.engine.request_finished, self._finished)):
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass
        super().closeEvent(event)


def should_show() -> bool:
    return settings.load().get("JARVIS_WELCOME_DONE") != "1"
