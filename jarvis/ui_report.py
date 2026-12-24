""""Report a problem": shows the exact text first. Copying it, or opening GitHub's new-issue page, happens only when
the user clicks. Betaal itself sends nothing."""
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QDialog, QHBoxLayout, QPlainTextEdit, QPushButton, QVBoxLayout

from . import diagnostics
from .ui_common import BG, BORDER, MUTED, STYLE, SURFACE_2, TEXT, label, make_icon, ui_font


class ReportDialog(QDialog):
    def __init__(self, text: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Report a problem")
        self.setWindowIcon(make_icon("idle"))
        self.setObjectName("root")
        self.setStyleSheet(STYLE + f"QDialog#root {{ background: {BG}; }} QPlainTextEdit {{ background: {SURFACE_2}; "
                                   f"color: {TEXT}; border: 1px solid {BORDER}; border-radius: 10px; padding: 8px; }}")
        self.resize(640, 560)
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 16)
        root.setSpacing(10)
        root.addWidget(label("Report a problem", 16, bold=True))
        root.addWidget(label("This is everything the report contains. It has no recordings, nothing you said or "
                             "typed, no notes, and no user name or folders. Betaal doesn't send it: you copy it, "
                             "or open GitHub and paste it there. You can edit it first.", 10, MUTED, wrap=True))
        self.text = QPlainTextEdit(text)
        self.text.setFont(ui_font(9))
        self.text.setAccessibleName("Report text")
        root.addWidget(self.text, 1)
        self.note = label("", 9.5, MUTED, wrap=True)
        root.addWidget(self.note)
        buttons = QHBoxLayout()
        close = QPushButton("Close")
        close.clicked.connect(self.close)
        self.copy = QPushButton("Copy")
        self.copy.clicked.connect(self._copy)
        self.github = QPushButton("Copy and open GitHub")
        self.github.setObjectName("primary")
        self.github.clicked.connect(self._github)
        buttons.addWidget(close)
        buttons.addStretch(1)
        buttons.addWidget(self.copy)
        buttons.addWidget(self.github)
        for b in (close, self.copy, self.github):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
        root.addLayout(buttons)

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText(diagnostics.scrub(self.text.toPlainText()))
        self.note.setText("Copied.")

    def _github(self) -> None:
        self._copy()
        # Only the page address: the report goes in by pasting, never inside the link.
        QDesktopServices.openUrl(QUrl(diagnostics.ISSUES))
        self.note.setText("Copied. On the GitHub page, sign in if asked, then paste it into the box.")
