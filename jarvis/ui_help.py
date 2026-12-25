""""What can I say?": a small card with ten commands that work every time."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QFrame, QGridLayout, QPushButton, QVBoxLayout

from . import config
from .help import commands
from .ui_common import ACCENT, BG, BORDER, MUTED, STYLE, SURFACE, label, make_icon


class HelpCard(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("What can I say?")
        self.setWindowIcon(make_icon("idle"))
        self.setObjectName("root")
        self.setStyleSheet(STYLE + f"QDialog#root {{ background: {BG}; }} QFrame#list {{ background: {SURFACE}; "
                                   f"border: 1px solid {BORDER}; border-radius: 14px; }}")
        self.setFixedWidth(600)
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 18)
        root.setSpacing(12)
        root.addWidget(label("What can I say?", 16, bold=True))
        root.addWidget(label(f"Say \u201c{config.WAKE_PHRASE}\u201d first, then one of these. They are the most reliable ones.",
                             10, MUTED, wrap=True))
        box = QFrame()
        box.setObjectName("list")
        grid = QGridLayout(box)
        grid.setContentsMargins(16, 12, 16, 12)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)
        for row, (say, note) in enumerate(commands()):
            phrase = label(f"\u201c{say}\u201d", 10.5, ACCENT, bold=True, wrap=True)
            phrase.setFixedWidth(300)
            phrase.setMinimumHeight(phrase.heightForWidth(300))
            grid.addWidget(phrase, row, 0, Qt.AlignmentFlag.AlignTop)
            detail = label(note, 9.5, MUTED, wrap=True)
            detail.setFixedWidth(210)
            detail.setMinimumHeight(detail.heightForWidth(210))
            grid.addWidget(detail, row, 1, Qt.AlignmentFlag.AlignTop)
        root.addWidget(box)
        root.addWidget(label(("You can also ask questions, like \u201cwhat's the capital of Australia?\u201d. "
                              if config.AI else "") + "Betaal asks "
                             "before closing anything, and \u201cstop\u201d always stops it.", 9.5, MUTED, wrap=True))
        close = QPushButton("Got it")
        close.setObjectName("primary")
        close.setDefault(True)
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.clicked.connect(self.close)
        root.addWidget(close, 0, Qt.AlignmentFlag.AlignRight)
