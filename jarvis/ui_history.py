"""Request cards with a compact stack and a scrollable, newest-first history."""
import time

from PySide6.QtCore import QAbstractAnimation, QRect, Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from .ui_common import ACCENT, MUTED, TEXT, button, color_for, icon, label, motion_allowed, transition


MAX_CARDS = 60  # Betaal runs for weeks; older cards are dropped (the log file keeps everything)


class RequestCard(QFrame):
    changed = Signal()

    def __init__(self, text, source):
        super().__init__()
        self.setObjectName("card")
        self.started = time.monotonic()
        self.lines = []
        self.expanded = False
        self.source = source
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(16, 13, 12, 14)
        self._layout.setSpacing(7)
        head = QHBoxLayout()
        head.setSpacing(12)
        glyph, tint, fill = {
            "voice": ("mic", ACCENT, "#193342"),
            "typed": ("keyboard", "#c2b0ff", "#2a2744"),
            "system": ("alert", "#ffa2ab", "#392334"),
        }[source]
        badge = label()
        badge.setPixmap(icon(glyph, tint, 20).pixmap(20, 20))
        badge.setFixedSize(36, 36)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setStyleSheet(f"background:{fill}; border-radius:11px;")
        badge.setAccessibleName(source)
        head.addWidget(badge)
        meta = QVBoxLayout()
        meta.setSpacing(2)
        title = label(text, 11, TEXT, True, True)
        title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        meta.addWidget(title)
        self.reply = label("", 9.5, MUTED, wrap=True)
        self.reply.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        meta.addWidget(self.reply)
        head.addLayout(meta, 1)
        self.stamp = label(time.strftime("%H:%M"), 9, MUTED)
        head.addWidget(self.stamp)
        self.toggle = button("", "down", "ghost", "Show details", MUTED)
        self.toggle.setFixedWidth(36)
        self.toggle.clicked.connect(self._toggle)
        head.addWidget(self.toggle)
        self._layout.addLayout(head)
        self.details = label("", 9.5, MUTED, wrap=True)
        self.details.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.details.setStyleSheet(f"background:#0e121e; border-radius:9px; color:{MUTED}; padding:10px;")
        self.details.hide()
        self._layout.addWidget(self.details)
        self.reply.setText("Working…")

    def add_step(self, text):
        self.lines.append(text)
        self.reply.setText(text)
        self._refresh()

    def add_result(self, result):
        self.add_details(result[:800])

    def add_details(self, text):
        if text:
            self.lines.append(text)
        self._refresh()

    def finish(self, reply, status):
        elapsed = time.monotonic() - self.started
        self.lines.insert(0, f"{self.source.capitalize()}  ·  {status.capitalize()}  ·  {elapsed:.1f} s")
        self.reply.setText(reply)
        self.reply.setVisible(bool(reply))
        if status in ("error", "stopped"):
            self.reply.setStyleSheet(f"color:{color_for(status).name()};")
        self._refresh()

    def _refresh(self):
        self._measured_width = None
        if self.expanded:
            self.details.setText("\n".join(self.lines))
        self.changed.emit()

    def _toggle(self):
        self.expanded = not self.expanded
        self.details.setVisible(self.expanded)
        self.toggle.setIcon(icon("up" if self.expanded else "down", MUTED))
        hint = "Hide details" if self.expanded else "Show details"
        self.toggle.setAccessibleName(hint)
        self.toggle.setToolTip(hint)
        self._refresh()

    def height_for(self, width):
        if getattr(self, "_measured_width", None) != width:
            self._layout.invalidate()
            self._height = max(self._layout.minimumSize().height(), self._layout.heightForWidth(width))
            self._measured_width = width
        return self._height


class Deck(QWidget):
    """FLIP: capture visible card bounds, compute final layout, then play the inverse offsets out."""
    def __init__(self):
        super().__init__()
        self.setObjectName("listHost")
        self.items = []
        self.stacked = False
        self.moves = []
        self.motion = transition(self, self._play, 210)

    def insert(self, card):
        card.setParent(self)
        self.items.insert(0, card)
        card.changed.connect(self.reflow)
        dropped, self.items = self.items[MAX_CARDS:], self.items[:MAX_CARDS]
        self.motion.stop()
        self.moves.clear()  # an animation may still hold a dropped card
        for old in dropped:
            old.changed.disconnect(self.reflow)
            old.hide()
            old.deleteLater()
        self.reflow()
        return dropped

    def resizeEvent(self, event):
        if event.size().width() != event.oldSize().width():
            # A scrollbar can appear/disappear while folding. Retarget the
            # in-flight transition instead of jumping to its final position.
            self.reflow(animate=self.motion.state() == QAbstractAnimation.State.Running)

    def reflow(self, animate=True):
        self.motion.stop()
        self.moves.clear()
        animate = animate and self.isVisible() and motion_allowed()
        width = self.width()
        top, height = 0, 0
        visible = self.items[:3] if self.stacked else self.items
        for i, card in enumerate(visible):
            inset = i * 12 if self.stacked else 0
            h = card.height_for(width - inset*2)
            if self.stacked and i:
                # Behind the top card expose only the rounded base, never an active control.
                end = QRect(inset, height + i*9 - h, width - inset*2, h)
            else:
                end = QRect(0, top, width, h)
                top += h + 9
                height = top - 9
            start = card.geometry() if not card.isHidden() else end.translated(0, -14)
            card.setVisible(True)
            card.setEnabled(not self.stacked or i == 0)
            in_view = end.top()+self.y() < self.parentWidget().height() and end.bottom()+self.y() >= 0
            if animate and in_view and start != end:
                self.moves.append((card, start, end))
            else:
                card.setGeometry(end)
        for card in self.items[len(visible):]:
            card.hide()
        for card in reversed(visible[:3]):
            card.raise_()
        self.setMinimumHeight(height + (9*(len(visible)-1) if self.stacked and visible else 0))
        if self.moves:
            self._play(0)
            self.motion.start()

    def _play(self, progress):
        for card, start, end in self.moves:
            inverse = 1-progress
            rect = QRect(end)
            rect.moveTopLeft(end.topLeft() + (start.topLeft() - end.topLeft()) * inverse)
            rect.setWidth(end.width() + round((start.width() - end.width()) * inverse))
            card.setGeometry(rect)


class History(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(9)
        row = QHBoxLayout()
        row.addWidget(label("Activity", 13, TEXT, True))
        self.count = label("0", 9, MUTED, True)
        self.count.setStyleSheet("background:#20283b; color:#b7c5e5; padding:2px 7px; border-radius:9px")
        row.addWidget(self.count, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addStretch()
        self.toggle = button("Stack", "stack", "ghost", color=MUTED)
        self.toggle.clicked.connect(self._switch)
        row.addWidget(self.toggle)
        layout.addLayout(row)
        self.deck = Deck()
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidget(self.deck)
        self.scroll.setStyleSheet("QScrollBar:vertical {margin-left:5px; width:10px;}"
                                  "QScrollBar::handle:vertical {border-radius:2px;}")
        self.scroll.setAccessibleName("Request history")
        layout.addWidget(self.scroll)

    def _switch(self):
        self.deck.stacked = not self.deck.stacked
        self.toggle.setText("Show all" if self.deck.stacked else "Stack")
        self.toggle.setIcon(icon("list" if self.deck.stacked else "stack", MUTED))
        self.toggle.setAccessibleName(self.toggle.text())
        self.scroll.verticalScrollBar().setValue(0)
        self.deck.reflow()

    def insert(self, card):
        self.scroll.verticalScrollBar().setValue(0)
        dropped = self.deck.insert(card)
        self.count.setText(str(len(self.deck.items)))
        self.toggle.setVisible(len(self.deck.items) > 1)
        return dropped
