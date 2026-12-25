"""Settings sections for memory, timers, reminders and routines. Changes here are saved straight away."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout,
)

from . import memory, reminders, routines
from .plat import COMPUTER
from .ui_common import MUTED, ui_font


def _button(text: str, slot, primary: bool = False) -> QPushButton:
    b = QPushButton(text)
    b.setFont(ui_font(9.5))
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if primary:
        b.setObjectName("primary")
    b.clicked.connect(slot)
    return b


def _note(text: str) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setFont(ui_font(9))
    label.setStyleSheet(f"color: {MUTED};")
    return label


def _clear(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().deleteLater()
        elif item.layout():
            _clear(item.layout())


def _sure(parent, question: str) -> bool:
    return QMessageBox.question(parent, "Betaal", question) == QMessageBox.StandardButton.Yes


class MemorySection:
    def __init__(self, section) -> None:
        card, self.lay = section("Memory", "Betaal only remembers what you ask it to (“remember that…”), keeps it "
                                           f"on this {COMPUTER}, and uses it only to answer questions. Passwords, codes and "
                                           "card or account numbers are never kept.")
        self.card = card
        self.private = QCheckBox("Private mode: don't remember anything new or use what's remembered")
        self.private.setFont(ui_font(10))
        self.private.toggled.connect(self._private)
        self.lay.addWidget(self.private)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(6)
        self.lay.addLayout(self.rows)
        add = QHBoxLayout()
        self.new = QLineEdit()
        self.new.setPlaceholderText("Something to remember, e.g. I like my coffee black")
        self.new.setAccessibleName("New note")
        self.new.returnPressed.connect(self._add)
        add.addWidget(self.new, 1)
        add.addWidget(_button("Add", self._add))
        self.lay.addLayout(add)
        self.status = _note("")
        self.lay.addWidget(self.status)
        self.lay.addWidget(_button("Forget everything", self._forget_all), 0, Qt.AlignmentFlag.AlignLeft)

    def refresh(self) -> None:
        self.private.blockSignals(True)
        self.private.setChecked(memory.private())
        self.private.blockSignals(False)
        _clear(self.rows)
        found = memory.notes()
        if not found:
            self.rows.addWidget(_note("Nothing remembered yet."))
        for note in found:
            row = QHBoxLayout()
            edit = QLineEdit(note["text"])
            edit.setAccessibleName("Note")
            edit.editingFinished.connect(lambda n=note, e=edit: self._edit(n, e))
            row.addWidget(edit, 1)
            row.addWidget(_button("Delete", lambda _=False, n=note: self._delete(n)))
            self.rows.addLayout(row)

    def _private(self, on: bool) -> None:
        memory.set_private(on)
        self.status.setText("Private mode is on." if on else "Private mode is off.")

    def _add(self) -> None:
        try:
            memory.add(self.new.text())
        except ValueError as why:
            self.status.setText(str(why))
            return
        self.new.clear()
        self.status.setText("Saved.")
        self.refresh()

    def _edit(self, note: dict, edit: QLineEdit) -> None:
        if edit.text().strip() == note["text"]:
            return
        try:
            memory.edit(note["id"], edit.text())
            self.status.setText("Saved.")
        except ValueError as why:
            self.status.setText(str(why))
            edit.setText(note["text"])

    def _delete(self, note: dict) -> None:
        memory.remove(note["id"])
        self.status.setText("Deleted.")
        self.refresh()

    def _forget_all(self) -> None:
        count = len(memory.notes())
        if count and _sure(self.card, f"Forget all {count} things Betaal remembers? This can't be undone."):
            memory.forget_all()
            self.status.setText("Everything is forgotten.")
            self.refresh()


class RemindersSection:
    def __init__(self, section) -> None:
        card, self.lay = section("Timers and reminders", "Say “set a timer for 10 minutes” or “remind me at 5 PM "
                                                         "to call mom”. They're kept if Betaal or the " + COMPUTER + " restarts.")
        self.card = card
        self.rows = QVBoxLayout()
        self.rows.setSpacing(6)
        self.lay.addLayout(self.rows)

    def refresh(self) -> None:
        _clear(self.rows)
        found = reminders.items()
        if not found:
            self.rows.addWidget(_note("None set."))
        for item in found:
            row = QHBoxLayout()
            what = reminders.name(item)
            label = QLabel(f"{what[4:5].upper()}{what[5:]} · {reminders.clock(item['due'])}")
            label.setFont(ui_font(10))
            label.setWordWrap(True)
            row.addWidget(label, 1)
            row.addWidget(_button("Cancel", lambda _=False, i=item: self._cancel(i)))
            self.rows.addLayout(row)

    def _cancel(self, item: dict) -> None:
        reminders.remove(item["id"])
        self.refresh()


class RoutinesSection:
    def __init__(self, section) -> None:
        card, self.lay = section("Routines", "Say “start” and the routine's name. Each step is an ordinary command, "
                                             "one per line. Closing or sending still asks every time.")
        self.card = card
        self.rows = QVBoxLayout()
        self.rows.setSpacing(10)
        self.lay.addLayout(self.rows)
        self.status = _note("")
        self.lay.addWidget(self.status)
        self.lay.addWidget(_button("New routine", self._new), 0, Qt.AlignmentFlag.AlignLeft)

    def refresh(self) -> None:
        _clear(self.rows)
        found = routines.all_routines()
        if not found:
            self.rows.addWidget(_note("No routines yet."))
        for routine in found:
            self._editor(routine["name"], routine["steps"], existing=True)

    def _editor(self, name: str, steps: list[str], existing: bool) -> None:
        box = QFrame()
        col = QVBoxLayout(box)
        col.setContentsMargins(0, 0, 0, 0)
        title = QLineEdit(name)
        title.setPlaceholderText("Name, e.g. coding setup")
        title.setAccessibleName("Routine name")
        title.setFont(ui_font(10, QFont.Weight.DemiBold))
        col.addWidget(title)
        body = QPlainTextEdit("\n".join(steps))
        body.setPlaceholderText("Open VS Code\nOpen Chrome\nSnap it to the right")
        body.setAccessibleName("Routine steps, one per line")
        body.setFixedHeight(96)
        col.addWidget(body)
        row = QHBoxLayout()
        row.addStretch(1)
        if existing:
            row.addWidget(_button("Delete", lambda _=False: self._delete(name)))
        row.addWidget(_button("Save routine", lambda _=False: self._save(name if existing else None, title, body), True))
        col.addLayout(row)
        self.rows.addWidget(box)

    def _new(self) -> None:
        self._editor("", [], existing=False)

    def _save(self, old_name, title: QLineEdit, body: QPlainTextEdit) -> None:
        steps = [s.strip() for s in body.toPlainText().splitlines() if s.strip()]
        name = title.text().strip()
        try:
            if old_name and routines.key(old_name) != routines.key(name) and routines.find(name):
                raise ValueError(f"You already have a routine called {name}.")
            routines.save(name, steps, replace=bool(old_name) and routines.key(old_name) == routines.key(name))
            if old_name and routines.key(old_name) != routines.key(name):
                routines.delete(old_name)
        except ValueError as why:
            self.status.setText(str(why))
            return
        self.status.setText(f"Saved {name}.")
        self.refresh()

    def _delete(self, name: str) -> None:
        if _sure(self.card, f"Delete the routine {name}?"):
            routines.delete(name)
            self.status.setText(f"Deleted {name}.")
            self.refresh()
