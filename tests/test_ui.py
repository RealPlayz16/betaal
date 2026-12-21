"""The windows can't answer a question by accident, and stay light. Runs without showing anything."""
import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QRect, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from jarvis import ui_activity, ui_history, ui_overlay  # noqa: E402

app = QApplication.instance() or QApplication([])


class Activity(unittest.TestCase):
    def setUp(self):
        prefs = mock.Mock()
        prefs.value.return_value = True  # tour already seen; never touch the real preference
        with mock.patch.object(ui_activity, "QSettings", return_value=prefs):
            self.w = ui_activity.ActivityWindow()
        self.addCleanup(self.w.close)
        self.w.show()
        self.w.activateWindow()
        self.assertTrue(QTest.qWaitForWindowActive(self.w, 2000))
        self.w.set_status("ready", "Ready")
        self.w.input.setFocus()
        self.answers, self.other = [], []
        self.w.answered.connect(self.answers.append)
        for signal in (self.w.settings_clicked, self.w.talk_clicked, self.w.stop_clicked):
            signal.connect(lambda: self.other.append(1))

    def test_typing_when_a_question_appears_presses_nothing(self):
        QTest.keyClicks(self.w.input, "open note")
        self.w.set_status("confirm", "Confirm", "Should I close Chrome?")
        for key in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Y):
            QTest.keyClick(app.focusWidget(), key)
        self.assertEqual((self.answers, self.other), ([], []))
        self.w.set_status("thinking", "Thinking")
        self.assertIs(app.focusWidget(), self.w.input)
        self.assertEqual(self.w.input.text(), "open note")

    def test_talk_hotkey_leaves_no_letter(self):
        both = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier
        QTest.keyClick(self.w.input, Qt.Key.Key_J, both)
        QTest.keyClicks(self.w.input, "Jj")
        self.assertEqual(self.w.input.text(), "Jj")

    def test_yes_and_no_work_at_once(self):
        self.w.set_status("confirm", "Confirm", "Should I close Chrome?")
        QTest.mouseClick(self.w.decisions.yes, Qt.MouseButton.LeftButton)
        QTest.mouseClick(self.w.decisions.no, Qt.MouseButton.LeftButton)
        self.assertEqual(self.answers, [True, False])

    def test_history_is_bounded(self):
        for i in range(ui_history.MAX_CARDS + 15):
            self.w.start_request(i, f"command {i}", "typed")
        self.assertEqual(len(self.w.history.deck.items), ui_history.MAX_CARDS)
        self.assertEqual(len(self.w.cards), ui_history.MAX_CARDS)
        app.processEvents()
        self.w.add_step(0, "late step for a dropped card")  # must not crash
        self.w.finish_request(ui_history.MAX_CARDS + 14, "Done.", "ok")


class Pill(unittest.TestCase):
    def test_moves_aside_for_the_activity_window(self):
        pill, other = ui_overlay.Overlay(), QWidget()
        self.addCleanup(pill.close)
        self.addCleanup(other.close)
        area = QRect(0, 0, 1536, 912)
        pill.avoid = other
        pill.resize(448, 100)
        other.setGeometry(478, 60, 580, 800)
        centre = pill._place(area)
        other.show()
        self.assertTrue(other.frameGeometry().intersects(QRect(centre, pill.size())))
        self.assertFalse(other.frameGeometry().intersects(QRect(pill._place(area), pill.size())))

    def test_never_takes_focus_and_is_still_when_idle(self):
        pill = ui_overlay.Overlay()
        self.addCleanup(pill.close)
        self.assertTrue(pill.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus)
        self.assertTrue(pill.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating))
        for state in ("thinking", "ready"):
            pill.show_state(state, state, "")
        self.assertFalse(pill.indicator.timer.isActive())
        pill.show_state("confirm", "Confirm", "Should I?")
        self.assertTrue(pill.buttons.yes.isVisible() and pill.buttons.stop.isVisible())


if __name__ == "__main__":
    unittest.main()
