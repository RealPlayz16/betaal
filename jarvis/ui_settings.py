"""Settings window, styled like the Activity window. Saves to %LOCALAPPDATA%\\Betaal\\settings.json."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QScrollArea, QSlider,
    QVBoxLayout, QWidget,
)

from . import __author__, __version__, config, logs, names, settings
from .plat import COMPUTER, MAC, SYSTEM
from .tts import MODES, NAMES
from .ui_common import ACCENT, BG, BORDER, MUTED, STYLE, SURFACE_2, TEXT, make_icon, ui_font

EXTRA = f"""
QComboBox {{ background: {SURFACE_2}; color: {TEXT}; border: 1px solid {BORDER}; border-radius: 10px;
             padding: 7px 10px; min-width: 220px; }}
QComboBox:hover {{ border-color: #3B4250; }}
QComboBox QAbstractItemView {{ background: {SURFACE_2}; color: {TEXT}; selection-background-color: {ACCENT}; selection-color:{BG};
                               border: 1px solid {BORDER}; }}
QCheckBox {{ color: {TEXT}; spacing: 10px; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 5px; border: 1px solid #4A5160; background: {SURFACE_2}; }}
QCheckBox::indicator:checked {{ background: {BG}; border: 5px solid {ACCENT}; width:10px; height:10px; }}
QSlider::groove:horizontal {{ height: 4px; background: {BORDER}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: white; width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; }}
"""

SPEECH_MODELS = [
    ("large-v3-turbo", "Try this if it mishears you · 1.6 GB download"),
    ("distil-large-v3.5", "Very good, English only · ~0.8 GB"),
    ("small.en", "Standard · 0.5 GB download"),
    ("base.en", "Lightest, for CPU-only use"),
]

RESTART_KEYS = {"JARVIS_STT_MODEL", "JARVIS_MIC_DEVICE", "JARVIS_TALK_HOTKEY", "JARVIS_PANIC_HOTKEY",
                "JARVIS_WAKE_WORD_MODEL"}


def _section(title: str, subtitle: str = "") -> tuple[QFrame, QVBoxLayout]:
    card = QFrame()
    card.setObjectName("card")
    lay = QVBoxLayout(card)
    lay.setContentsMargins(16, 14, 16, 16)
    lay.setSpacing(10)
    head = QLabel(title)
    head.setFont(ui_font(11.5, QFont.Weight.DemiBold))
    lay.addWidget(head)
    if subtitle:
        sub = QLabel(subtitle)
        sub.setWordWrap(True)
        sub.setFont(ui_font(9))
        sub.setStyleSheet(f"color: {MUTED};")
        lay.addWidget(sub)
    return card, lay


def _row(label: str, widget: QWidget) -> QHBoxLayout:
    row = QHBoxLayout()
    text = QLabel(label)
    text.setBuddy(widget)
    widget.setAccessibleName(label)
    text.setFont(ui_font(10))
    row.addWidget(text)
    row.addStretch(1)
    row.addWidget(widget)
    return row


def _muted(text: str) -> QLabel:
    hint = QLabel(text)
    hint.setWordWrap(True)
    hint.setFont(ui_font(8.5))
    hint.setStyleSheet(f"color: {MUTED};")
    return hint


class SettingsWindow(QWidget):
    # changed values (JARVIS_* keys), whether a restart is needed, autostart on/off
    saved = Signal(dict, bool, bool)
    preview_requested = Signal(str, float)
    guide_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Betaal Settings")
        self.setWindowIcon(make_icon("idle"))
        self.setObjectName("root")
        self.setStyleSheet(STYLE + EXTRA)
        self.resize(590, 730)
        self.setMinimumSize(480, 480)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 22, 18)
        root.setSpacing(12)
        heading = QHBoxLayout()
        brand = QLabel()
        brand.setPixmap(make_icon(size=27).pixmap(27, 27))
        heading.addWidget(brand)
        title = QLabel("Settings")
        title.setFont(ui_font(17, QFont.Weight.DemiBold))
        heading.addWidget(title, 1)
        root.addLayout(heading)

        body = QWidget()
        body.setObjectName("listHost")
        col = QVBoxLayout(body)
        col.setContentsMargins(0, 0, 6, 0)
        col.setSpacing(12)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(body)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        root.addWidget(scroll, 1)

        # --- wake word ---
        card, lay = _section("Voice trigger", f"Betaal listens for “{config.WAKE_PHRASE}” on this {COMPUTER} only. "
                                              "Audio is checked in memory and never saved or sent anywhere.")
        self.wake = QCheckBox(f"Listen for “{config.WAKE_PHRASE}”")
        self.wake.setFont(ui_font(10))
        lay.addWidget(self.wake)
        self.phrase = QComboBox()
        self.phrase.setAccessibleName("Wake phrase")
        for name, text in names.PHRASES.items():
            self.phrase.addItem(text, name)
        lay.addLayout(_row("Wake phrase", self.phrase))
        self.followups = QCheckBox("Listen for follow-ups for 6 seconds after a reply")
        self.followups.setToolTip("Hands-free mode only. Desktop requests without a wake need a click.")
        lay.addWidget(self.followups)
        col.addWidget(card)

        # --- speech ---
        card, lay = _section("Speech recognition")
        self.speech = QComboBox()
        for name, desc in SPEECH_MODELS:
            self.speech.addItem(f"{name}  —  {desc}", name)
        self.speech.setMinimumWidth(270)
        lay.addLayout(_row("Model", self.speech))
        self.mic = QComboBox()
        lay.addLayout(_row("Microphone", self.mic))
        col.addWidget(card)

        # --- brain (an extra feature) ---
        card, lay = _section("AI model", f"Runs on this {COMPUTER}. Nothing is sent anywhere.")
        self.model = QComboBox()
        lay.addLayout(_row("Model", self.model))
        self.model_card = card
        col.addWidget(card)

        # --- voice + hotkeys ---
        card, lay = _section("Voice and shortcuts")
        self.voice = QComboBox()
        for key, label in NAMES.items():
            self.voice.addItem(label, key)
        self.mode = QComboBox()
        self.mode.addItems(MODES)
        for title, widget in (("Voice", self.voice), ("Replies", self.mode)):
            widget.setAccessibleName(title)
            lay.addLayout(_row(title, widget))
        self.preview = QPushButton("Preview voice aloud")
        self.preview.clicked.connect(lambda: self.preview_requested.emit(
            self.voice.currentData(), self.speed.value() / 100))
        lay.addWidget(self.preview)
        self.talk_key = QLineEdit()
        self.talk_key.setFixedWidth(220)
        self.stop_key = QLineEdit()
        self.stop_key.setFixedWidth(220)
        lay.addLayout(_row("Talk shortcut", self.talk_key))
        lay.addLayout(_row("Stop shortcut", self.stop_key))
        col.addWidget(card)

        # --- memory, timers and reminders, routines: saved as soon as they change ---
        from .ui_personal import MemorySection, RemindersSection, RoutinesSection
        self.personal = [MemorySection(_section), RemindersSection(_section), RoutinesSection(_section)]
        for part in self.personal:
            col.addWidget(part.card)
        self.routines_card = self.personal[2].card  # an extra feature

        # --- startup ---
        card, lay = _section("Startup")
        self.autostart = QCheckBox("Start Betaal when I log in" if MAC else "Start Betaal when I sign in to Windows")
        self.autostart.setFont(ui_font(10))
        lay.addWidget(self.autostart)
        guide = QPushButton("Open the first-start guide")
        guide.setFont(ui_font(10))
        guide.setCursor(Qt.CursorShape.PointingHandCursor)
        guide.clicked.connect(self.guide_requested)
        lay.addWidget(guide, 0, Qt.AlignmentFlag.AlignLeft)
        col.addWidget(card)

        # --- advanced ---
        card, lay = _section("Advanced", "Most people never need these.")
        self.extras = QCheckBox("Show extra features")
        self.extras.setFont(ui_font(10))
        self.extras.setAccessibleName("Show extra features")
        lay.addWidget(self.extras)
        lay.addWidget(_muted("The mouse grid, show numbers, routines and choosing the AI model. Turning this off "
                             "hides them; saved routines are kept."))
        self.extras.toggled.connect(self._show_extras)
        self.sensitivity = QSlider(Qt.Orientation.Horizontal)
        self.sensitivity.setRange(0, 100)
        self.sensitivity.setFixedWidth(220)
        lay.addLayout(_row("Wake sensitivity", self.sensitivity))
        lay.addWidget(_muted("Higher sensitivity picks up quieter speech. Lower it to reduce false triggers."))
        self.words = QPlainTextEdit()
        self.words.setAccessibleName("Personal app words")
        self.words.setPlaceholderText("One per line, for example Crow = Chrome")
        self.words.setFixedHeight(74)
        lay.addWidget(QLabel("Personal app words · voice commands only"))
        lay.addWidget(self.words)
        self.hint = QPushButton()
        self.hint.hide()
        self.hint.clicked.connect(self._add_hint)
        lay.addWidget(self.hint)
        self.speed = QSlider(Qt.Horizontal)
        self.speed.setRange(80, 120)
        self.speed.setTickInterval(10)
        self.speed.setAccessibleName("Voice speed")
        lay.addLayout(_row("Voice speed · 80–120%", self.speed))
        self.debug = QCheckBox("Log private details for 10 minutes (includes speech and screen text)")
        lay.addWidget(self.debug)
        col.addWidget(card)
        about = QLabel(f"{config.EDITION_TITLE} {__version__} · Made by {__author__}")
        about.setAlignment(Qt.AlignmentFlag.AlignCenter)
        about.setFont(ui_font(9))
        about.setStyleSheet(f"color: {MUTED};")
        col.addWidget(about)
        col.addStretch(1)

        buttons = QHBoxLayout()
        self.note = QLabel("")
        self.note.setFont(ui_font(9))
        self.note.setStyleSheet(f"color: {MUTED};")
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.close)
        save = QPushButton("Save changes")
        save.setObjectName("primary")
        save.clicked.connect(self._save)
        for b in (cancel, save):
            b.setFont(ui_font(10))
            b.setCursor(Qt.CursorShape.PointingHandCursor)
        buttons.addWidget(self.note, 1)
        buttons.addWidget(cancel)
        buttons.addWidget(save)
        root.addLayout(buttons)

    # threshold 0.8 (strict) .. 0.2 (sensitive)  <->  slider 0..100
    @staticmethod
    def _to_slider(threshold: float) -> int:
        return int(round((0.8 - threshold) / 0.6 * 100))

    @staticmethod
    def _to_threshold(value: int) -> float:
        return round(0.8 - value / 100 * 0.6, 2)

    def open(self, models: list[str], current_model: str, wake_on: bool, autostart_on: bool) -> None:
        self.wake.setChecked(wake_on)
        self.extras.setChecked(config.EXTRAS)
        self._show_extras(config.EXTRAS)
        self.phrase.setCurrentIndex(max(0, self.phrase.findData(config.WAKE_WORD_MODEL)))
        self.followups.setChecked(config.FOLLOWUPS)
        self.words.setPlainText(config.PERSONAL_WORDS)
        self.sensitivity.setValue(self._to_slider(config.WAKE_WORD_THRESHOLD))
        i = self.speech.findData(config.STT_MODEL)
        if i < 0:
            self.speech.addItem(config.STT_MODEL, config.STT_MODEL)
            i = self.speech.count() - 1
        self.speech.setCurrentIndex(i)
        from .audio import input_devices
        self.mic.clear()
        self.mic.addItem(f"{SYSTEM} default", "")
        for name in input_devices():
            self.mic.addItem(name, name)
        i = self.mic.findData(config.MIC_DEVICE)
        if i < 0:
            self.mic.addItem(f"Unavailable — {config.MIC_DEVICE}", config.MIC_DEVICE)
            i = self.mic.count() - 1
        self.mic.setCurrentIndex(i)
        self.model.clear()
        for m in models or [current_model]:
            self.model.addItem(m, m)
        self.model.setCurrentIndex(max(0, self.model.findData(current_model)))
        self.voice.setCurrentIndex(max(0, self.voice.findData(config.TTS_NAME)))
        self.speed.setValue(round(config.TTS_SPEED * 100))
        self.mode.setCurrentText(config.TTS_MODE)
        self.debug.setChecked(logs.debugging())
        self.talk_key.setText(config.TALK_HOTKEY)
        self.stop_key.setText(config.PANIC_HOTKEY)
        self.autostart.setChecked(autostart_on)
        for part in self.personal:
            part.refresh()
        self.note.setText("")
        self._initial = self._values()
        self._initial_autostart = autostart_on
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _show_extras(self, on: bool) -> None:
        self.model_card.setVisible(on and config.AI)  # Betaal Small has no AI to pick
        self.routines_card.setVisible(on)

    def suggest_word(self, line):
        self.hint.setText("Add suggested spelling · " + line)
        self.hint.setProperty("rule", line)
        self.hint.show()

    def _add_hint(self):
        self.words.appendPlainText(self.hint.property("rule"))
        self.hint.hide()

    def _values(self) -> dict:
        return {
            "JARVIS_EXTRAS": "1" if self.extras.isChecked() else "0",
            "JARVIS_PERSONAL_WORDS": self.words.toPlainText().strip(),
            "JARVIS_FOLLOWUPS": "1" if self.followups.isChecked() else "0",
            "JARVIS_WAKE_WORD": "1" if self.wake.isChecked() else "0",
            "JARVIS_WAKE_WORD_MODEL": self.phrase.currentData(),
            "JARVIS_WAKE_WORD_THRESHOLD": str(self._to_threshold(self.sensitivity.value())),
            "JARVIS_STT_MODEL": self.speech.currentData(),
            "JARVIS_MIC_DEVICE": self.mic.currentData() or "",
            "JARVIS_OLLAMA_MODEL": self.model.currentData() or "",
            "JARVIS_VOICE": "1" if self.mode.currentText() != "Silent" else "0",
            "JARVIS_TTS_MODE": self.mode.currentText(),
            "JARVIS_TTS_NAME": self.voice.currentData(),
            "JARVIS_TTS_SPEED": str(self.speed.value() / 100),
            "JARVIS_TALK_HOTKEY": self.talk_key.text().strip().lower() or "ctrl+alt+j",
            "JARVIS_PANIC_HOTKEY": self.stop_key.text().strip().lower() or "ctrl+alt+backspace",
        }

    def _save(self) -> None:
        values = self._values()
        changed = {k: v for k, v in values.items() if v != self._initial.get(k)}
        from .stt import parse_words
        try:
            parse_words(values["JARVIS_PERSONAL_WORDS"])
        except ValueError as error:
            self.note.setText(str(error))
            return
        settings.save(values)
        if not self.debug.isChecked():
            logs.debug_for(0)
        elif not logs.debugging():
            logs.debug_for()
        needs_restart = bool(RESTART_KEYS & changed.keys())
        self.saved.emit(changed, needs_restart, self.autostart.isChecked())
        self.close()
