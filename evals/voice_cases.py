"""Stage 1 end-to-end safety cases on fakedesk. python -m unittest evals.voice_cases"""
import threading
from unittest.mock import Mock, patch

from jarvis import policy, tools
from tests.test_safety import EngineCase, FakeSTT


class VoiceCases(EngineCase):
    def retry(self):
        self.e.stt = FakeSTT("Volume up.")
        self.e._handle_voice(self.e.generation)
        self.assertEqual(len(self.desk.system), 1)

    def interrupt(self, text):
        self.e._interrupt(text, self.e._cancel)

    def test_stop_transcribing(self):
        self.e.stt = FakeSTT("Volume up.", during=lambda: self.interrupt("stop"))
        self.e._handle_voice(self.e.generation)
        self.assertFalse(self.desk.system)
        self.retry()

    def test_stop_thinking(self):
        self.e.state.connect(lambda state, *_: self.interrupt("stop") if state == "thinking" else None)
        self.e.submit_text("volume up")
        self.drain()
        self.assertFalse(self.desk.system)
        self.e.state.disconnect()
        self.retry()

    def test_stop_typing(self):
        self.begin("type it", stopped=self.e._cancel.is_set)
        write = self.desk.write
        with patch.object(tools, "_write_text", lambda t: (write(t), self.interrupt("stop"))):
            out = policy.perform("type_text", {"text": "x" * 100, "press_enter": True}, lambda q: True)
        self.assertEqual((out.status, len(self.desk.front.address), self.desk.submitted), ("cancelled", 20, []))
        self.retry()

    def test_stop_during_question(self):
        self.e.stt = FakeSTT("yes")
        self.e.confirm_requested.connect(lambda q: self.interrupt("stop"))
        self.e.submit_text("close all chrome tabs")
        self.drain()
        self.assertFalse(self.desk.closed)
        self.retry()

    def test_stop_speaking_only(self):
        self.e.voice.stop = Mock()
        self.interrupt("stop speaking")
        self.e.voice.stop.assert_called_once()
        self.assertFalse(self.e._cancel.is_set())

    def test_never_mind_drops_pending_work(self):
        self.e.submit_text("volume up")
        self.interrupt("never mind")
        self.drain()
        self.assertFalse(self.desk.system)
        self.retry()

    def test_sleep_returns_to_wake_only(self):
        self.e.wake = Mock()
        self.interrupt("go to sleep")
        self.drain()
        self.assertTrue(self.e._listening_for_wake())
        self.assertFalse(self.desk.system)

    def test_mute_requires_physical_talk(self):
        self.e.wake = Mock()
        self.e.wake_enabled = True
        self.interrupt("mute the microphone")
        self.assertFalse(self.e._listening_for_wake())
        self.e._enable_wake(True)
        self.assertFalse(self.e._listening_for_wake())
        self.e.stt = FakeSTT("Volume up.")
        self.e.talk()
        self.drain()
        self.assertTrue(self.e._listening_for_wake())
        self.assertEqual(len(self.desk.system), 1)

    def test_late_detector_cannot_cancel_retry(self):
        old = self.e._cancel
        self.e._admit(self.e.generation)
        self.e._interrupt("stop", old)
        self.assertFalse(self.e._cancel.is_set())

    def test_no_side_effects_from_busy_listener(self):
        for text in ("yes", "Hey Jarvis", "volume up", "please stop", "stop and open Maps"):
            self.interrupt(text)
        self.assertFalse(self.e._cancel.is_set())
        self.assertTrue(self.e._queue.empty())
        self.assertFalse(self.desk.system)

    def test_failed_question_cannot_accept_echo(self):
        self.e.voice.say = Mock(return_value=False)
        self.e.stt = FakeSTT("yes")
        with patch("jarvis.engine.CONFIRM_TIMEOUT_S", .04):
            self.assertFalse(self.e._confirm("close Maps", self.e._cancel))

    def test_late_answer_rejected(self):
        import time
        self.e.stt = FakeSTT("yes", during=lambda: time.sleep(.04))
        with patch("jarvis.engine.CONFIRM_TIMEOUT_S", .02):
            self.assertFalse(self.e._confirm("close Maps", self.e._cancel))

    def test_spoken_control_never_leaves_the_pill_waiting(self):
        for text in ("Stop.", "Never mind.", "Stop speaking.", "Go to sleep.", "Mute the microphone."):
            seen = []
            self.e.state.connect(lambda *args: seen.append(args[0]))
            self.e.stt = FakeSTT(text)
            self.e._handle_voice(self.e.generation)
            self.assertEqual(seen[-1], "done", text)
            self.e._muted = False

    def test_typed_request_leaves_mic_closed_when_hands_free_is_off(self):
        self.e._listener, self.e.mic.start = Mock(), Mock()
        self.e.submit_text("volume up")
        self.drain()
        self.e.mic.start.assert_not_called()

    def test_long_question_leaves_time_to_answer(self):
        import time
        self.e.voice.say = lambda *a, **k: time.sleep(.08)
        self.e.stt = FakeSTT("yes")
        with patch("jarvis.engine.CONFIRM_TIMEOUT_S", .05):
            self.assertTrue(self.e._confirm("close Maps", self.e._cancel))

    def test_switching_hands_free_on_unmutes(self):
        self.e.wake = Mock()
        self.e._muted = True
        self.e.set_wake(True)
        self.drain()
        self.assertTrue(self.e._listening_for_wake())

    def test_full_window_name(self):
        self.begin("close this window", "spotify")
        title = "A" * 70 + "Final"
        win = Mock(exe="spotify", title=title)
        question = policy._question(tools, tools.request, "close_window", {}, win)[0]
        self.assertIn(title, question)

    def test_full_group(self):
        self.begin("close all Chrome tabs")
        question, windows, _ = policy._question(tools, tools.request, "close_app_windows",
                                               {"app": "chrome"}, None)
        self.assertTrue(windows)
        for window in windows:
            self.assertIn(window.title, question)

    def test_stop_during_reply(self):
        self.e.voice.say = Mock(side_effect=lambda *a, **k: self.interrupt("stop"))
        self.e.submit_text("volume up")
        self.e.submit_text("volume up")
        self.drain()
        self.assertEqual(len(self.desk.system), 1)
        self.assertEqual(self.e.voice.say.call_count, 1)
