"""The PC check window, shown once before the AI download: what Betaal found, an honest verdict, and the choice to
continue or stop. Nothing is downloaded until the user picks Continue."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QPushButton, QVBoxLayout

from . import pc_check
from .plat import COMPUTER
from .ui_common import ACCENT, BG, BORDER, MUTED, STYLE, SURFACE, label, make_icon

MARK = {"ok": ("\u2713", ACCENT), "warn": ("!", "#ffcd8a"), "stop": ("\u2715", "#ff939e")}
HEAD_COLOR = {"good": ACCENT, "slow": "#ffcd8a", "stop": "#ff939e"}


class PcCheckDialog(QDialog):
    def __init__(self, verdict: pc_check.Verdict, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Betaal: checking this {COMPUTER}")
        self.setWindowIcon(make_icon("idle"))
        self.setObjectName("root")
        self.setStyleSheet(STYLE + f"QDialog#root {{ background: {BG}; }} QFrame#item {{ background: {SURFACE}; border: 1px solid {BORDER}; "
                                   "border-radius: 12px; }")
        self.setFixedWidth(580)  # a fixed width lets the wrapped lines get their full height
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(12)
        root.addWidget(label("Before Betaal downloads what it needs", 10, MUTED))
        root.addWidget(label(verdict.headline, 17, HEAD_COLOR[verdict.level], bold=True, wrap=True))
        root.addWidget(label(verdict.summary, 10.5, wrap=True))
        for item in verdict.items:
            frame = QFrame()
            frame.setObjectName("item")
            row = QHBoxLayout(frame)
            row.setContentsMargins(14, 10, 14, 10)
            mark, color = MARK[item.level]
            sign = label(mark, 14, color, bold=True)
            sign.setFixedWidth(22)
            sign.setAccessibleName({"ok": "Fine", "warn": "Note", "stop": "Problem"}[item.level])
            row.addWidget(sign, 0, Qt.AlignmentFlag.AlignTop)
            col = QVBoxLayout()
            col.setSpacing(2)
            for text in (label(item.title, 10.5, bold=True, wrap=True), label(item.detail, 9.5, MUTED, wrap=True)):
                text.setFixedWidth(470)  # wrapped text inside a card only gets its full height at a known width
                text.setMinimumHeight(text.heightForWidth(470))
                col.addWidget(text)
            row.addLayout(col, 1)
            root.addWidget(frame)
        root.addWidget(label("Nothing has been downloaded yet. After the download, Betaal works offline and what you "
                             f"say stays on this {COMPUTER}.", 9, MUTED, wrap=True))
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.stop = QPushButton("Close Betaal" if not verdict.can_continue else "Not now")
        self.stop.clicked.connect(self.reject)
        buttons.addWidget(self.stop)
        if verdict.can_continue:
            self.go = QPushButton(f"Continue and download ({verdict.download_gb:.1f} GB)")
            self.go.setObjectName("primary")
            self.go.setDefault(True)
            self.go.clicked.connect(self.accept)
            buttons.addWidget(self.go)
        for b in self.findChildren(QPushButton):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
        root.addLayout(buttons)


def needed() -> bool:
    """Only the installed app, and only before its first download: the AI for Medium, the speech model
    for Small."""
    import sys
    from . import config, local_ai
    if not getattr(sys, "frozen", False):
        return False
    if config.AI:
        return config.BUNDLED and not local_ai.has_model()
    return not (local_ai.SPEECH / config.STT_MODEL / "complete").is_file()


def ask_if_needed() -> bool:
    """True to go on starting Betaal."""
    from . import config, settings
    if not needed():
        return True
    verdict = pc_check.judge(pc_check.facts(settings.DIR), config.EDITION)
    return PcCheckDialog(verdict).exec() == QDialog.DialogCode.Accepted and verdict.can_continue
