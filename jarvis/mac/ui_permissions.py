"""The window that asks for the two permissions Betaal needs on a Mac, shown at the start until both are given."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QPushButton, QVBoxLayout

from .. import settings
from ..ui_common import ACCENT, BG, BORDER, MUTED, STYLE, SURFACE, label, make_icon
from . import permissions

DONE = "JARVIS_MAC_PERMISSIONS_SEEN"


class PermissionsDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Betaal: permissions")
        self.setWindowIcon(make_icon("idle"))
        self.setObjectName("root")
        self.setStyleSheet(STYLE + f"QDialog#root {{ background: {BG}; }} QFrame#item {{ background: {SURFACE}; "
                                   f"border: 1px solid {BORDER}; border-radius: 12px; }}")
        self.setFixedWidth(580)
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(12)
        root.addWidget(label("Two permissions, once", 17, bold=True))
        root.addWidget(label("macOS asks you before an app may listen or control other apps. Everything Betaal hears "
                             "stays on this Mac.", 10.5, MUTED, wrap=True))
        self.rows = [
            self._row(root, "Microphone", "To hear “Hey Betaal” and your commands.",
                      lambda: permissions.microphone() == "yes", permissions.ask_for_microphone),
            self._row(root, "Accessibility", "To switch, move and close windows and to search in a browser tab. In the "
                      "list that opens, turn on the switch next to Betaal.", permissions.control,
                      permissions.ask_for_control),
        ]
        root.addWidget(label("Betaal may ask for two more when you first use them: controlling Spotify or Music, and "
                             "screenshots.", 9.5, MUTED, wrap=True))
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.go = QPushButton()
        self.go.setObjectName("primary")
        self.go.setCursor(Qt.CursorShape.PointingHandCursor)
        self.go.clicked.connect(self.accept)
        buttons.addWidget(self.go)
        root.addLayout(buttons)
        self.timer = QTimer(self, interval=700, timeout=self.refresh)
        self.timer.start()
        self.refresh()

    def _row(self, root, title, why, given, ask):
        frame = QFrame()
        frame.setObjectName("item")
        row = QHBoxLayout(frame)
        row.setContentsMargins(14, 12, 14, 12)
        sign = label("", 14, ACCENT, bold=True)
        sign.setFixedWidth(22)
        row.addWidget(sign, 0, Qt.AlignmentFlag.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(2)
        for text in (label(title, 10.5, bold=True), label(why, 9.5, MUTED, wrap=True)):
            text.setFixedWidth(350)
            text.setMinimumHeight(text.heightForWidth(350) if text.wordWrap() else 0)
            col.addWidget(text)
        row.addLayout(col, 1)
        allow = QPushButton("Allow…")
        allow.setAccessibleName(f"Allow {title}")
        allow.setCursor(Qt.CursorShape.PointingHandCursor)
        allow.clicked.connect(ask)
        row.addWidget(allow)
        root.addWidget(frame)
        return sign, allow, given

    def refresh(self) -> None:
        missing = 0
        for sign, allow, given in self.rows:
            ok = given()
            missing += not ok
            sign.setText("✓" if ok else "○")
            allow.setText("Allowed" if ok else "Allow…")
            allow.setEnabled(not ok)
        self.go.setText("Go on without" if missing else "Continue")

    def done(self, result: int) -> None:
        self.timer.stop()
        settings.save({DONE: "1"})
        super().done(result)


def ask_if_needed() -> None:
    """At the start: until both are given or the window was seen once, and always while the microphone is missing."""
    seen = settings.load().get(DONE) == "1"
    if permissions.microphone() != "yes" or (not permissions.control() and not seen):
        from .window import come_forward
        dialog = PermissionsDialog()
        dialog.show()
        dialog.raise_()
        come_forward()
        dialog.exec()
