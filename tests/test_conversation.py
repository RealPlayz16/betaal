import threading
import time
import unittest
from unittest.mock import Mock, patch

from jarvis import engine, intent, policy, stt
from jarvis.fastpath import Reply
from jarvis.references import References
from tests.test_safety import EngineCase


class SessionTests(unittest.TestCase):
    def test_windows_notifications(self):
        from jarvis.session import transition
        self.assertEqual(transition(0x02B1, 7), ("lock", True))
        self.assertEqual(transition(0x02B1, 8), ("lock", False))
        self.assertEqual(transition(0x0218, 4), ("suspend", True))
        self.assertEqual(transition(0x0218, 18), ("suspend", False))
        self.assertIsNone(transition(0x0218, 10))

    def test_suspended_cannot_rearm_until_unlocked(self):
        e = engine.Engine()
        e.voice = Mock()
        e.mic = Mock()
        e.wake_enabled = True
        e.wake = Mock()
        e.session_event("lock", True)
        e.session_event("suspend", True)
        e.session_event("suspend", False)
        self.assertFalse(e._listening_for_wake())
        self.assertIsNone(e._admit(e.generation))
        e.session_event("lock", False)
        self.assertTrue(e._listening_for_wake())

    def test_barge_in_only_current_final_reply(self):
        e = engine.Engine()
        e.voice = Mock()
        e._wake_during_reply(e._cancel)
        self.assertFalse(e._resume.is_set())
        e._reply_token = e._cancel
        e._wake_during_reply(threading.Event())
        self.assertFalse(e._resume.is_set())
        e._wake_during_reply(e._cancel)
        self.assertTrue(e._resume.is_set())
        e.stop_task()
        self.assertFalse(e._resume.is_set())

    def test_chat_isolated_from_tool_history(self):
        from jarvis.agent_ollama import OllamaAgent
        a = OllamaAgent.__new__(OllamaAgent)
        a.messages = [{"role": "user", "content": "PRIVATE"}]
        a._chat = Mock()
        a._chat.return_value.message.content = "Fine."
        reply = a.chat_followup("What next?", [], lambda: False)
        self.assertEqual(str(reply), "Fine.")
        self.assertNotIn("PRIVATE", str(a._chat.call_args))
        self.assertNotIn("tools", a._chat.call_args.kwargs)
        self.assertEqual(len(a.messages), 1)

    def test_busy_wake_cannot_reuse_audio_from_thinking(self):
        e = engine.Engine()
        e.mic, e.voice = Mock(), Mock()
        e._reply_token = e._cancel
        e._wake_during_reply(e._cancel)
        e.mic.flush.assert_called_once()

    def test_missing_notifications_prevent_passive_listening(self):
        e = engine.Engine()
        e.session_monitored = False
        e.wake_enabled = e.followups = True
        e.mic = Mock()
        e._request_body = Mock(return_value=("Ready.", True))
        e._conversation("Volume up.", "voice", e._cancel)
        e.mic.record_utterance.assert_not_called()


class ReferenceSafety(EngineCase):
    def turn(self, text):
        self.e._run_request(text, "typed", self.e._admit(self.e.generation))

    def test_signoff_retires_target(self):
        self.e._confirm = Mock(return_value=True)
        for line in ("Switch to Spotify.", "Thanks.", "Close it."):
            self.turn(line)
        self.assertFalse(self.desk.closed)

    def test_title_change_during_confirmation(self):
        def change(*args):
            self.desk.front.title_ = "Different playback"
            return True
        self.e._confirm = change
        self.turn("Switch to Spotify.")
        self.turn("Close it.")
        self.assertFalse(self.desk.closed)

    def test_expired_choice(self):
        before = self.desk.front
        self.turn("Switch to Chrome.")
        self.e.refs.until = 0
        self.turn("The second one.")
        self.assertIs(self.desk.front, before)

    def test_ambiguous_dictation_does_not_reach_model(self):
        self.e.agent.run = Mock()
        self.turn("Switch to Chrome.")
        self.turn("Type hello.")
        self.e.agent.run.assert_not_called()


class ReviewedFollowups(EngineCase):
    """Found in review: what people actually say in the six seconds after a reply."""
    def setUp(self):
        super().setUp()
        self.e.wake_enabled = self.e.followups = True
        self.e.wake = Mock()
        self.e.voice.say = Mock(return_value=True)
        self.cards = []
        self.e.confirm_requested.connect(self.cards.append)
        for name in ("FOLLOWUP_S", "CONFIRM_TIMEOUT_S"):
            patcher = patch.object(engine, name, .05)
            patcher.start()
            self.addCleanup(patcher.stop)

    def turns(self, *lines):
        clips = iter(lines)
        self.e.mic.record_utterance = Mock(side_effect=lambda **kw: next(clips, None))
        ear = self.e.stt = Mock(last_quality={}, called=False)

        def transcribe(clip):  # like the real one: the name is removed and only remembered
            ear.called = bool(stt._CALLED.match(clip))
            return stt.clean(clip)
        ear.transcribe = transcribe
        self.e.agent.chat_followup = Mock(return_value=Reply.of("Fine.", "ok"))
        self.e._handle_voice(self.e.generation)

    def test_name_makes_it_a_request(self):
        self.turns("Volume up.", "Hey Jarvis, volume down.")
        self.assertEqual((len(self.desk.system), self.cards), (2, []))

    def test_name_alone_keeps_listening(self):
        self.turns("Volume up.", "Hey Jarvis.", "Volume down.")
        self.assertEqual((len(self.desk.system), self.cards), (2, []))

    def test_without_the_name_it_still_needs_a_click(self):
        self.turns("Volume up.", "Volume down.")
        self.assertEqual((len(self.desk.system), len(self.cards)), (1, 1))

    def test_talk_in_the_room_is_ignored_quietly(self):
        self.turns("Volume up.", "Breaking news tonight from London.")
        self.assertEqual((len(self.desk.system), self.cards), (1, []))

    def test_own_question_can_be_answered(self):
        second = self.desk.of("chrome")[1]
        self.turns("Switch to Chrome.", "Number two.")
        self.assertIs(self.desk.front, second)
        self.assertEqual(self.cards, [])

    def test_answered_close_choice_still_asks(self):
        self.turns("Close Chrome.", "The second one.")
        self.assertFalse(self.desk.closed)
        self.assertEqual(len(self.cards), 1)

    def test_topic_carries_over(self):
        self.turns("Volume up.", "Why is the sky blue?", "And what about Mars?", "Tell me more.")
        self.assertEqual((self.e.agent.chat_followup.call_count, self.cards), (3, []))

    def test_speech_may_outlast_the_window(self):
        def record(**kw):
            if self.e.mic.record_utterance.call_count == 1:
                return "Volume up."
            if self.e.mic.record_utterance.call_count == 2:
                time.sleep(.1)
                return None if kw["should_stop"]() else "Why is the sky blue?"
        self.turns()
        self.e.mic.record_utterance = Mock(side_effect=record)
        self.e._handle_voice(self.e.generation)
        self.e.agent.chat_followup.assert_called_once()

    def test_endless_talk_is_dropped(self):
        with patch.object(engine, "FOLLOWUP_SPEECH_S", 0):
            self.turns()
            self.e.mic.record_utterance = Mock(side_effect=lambda **kw: (
                "Volume up." if self.e.mic.record_utterance.call_count == 1 else (time.sleep(.1), "Why?")[1]))
            self.e._handle_voice(self.e.generation)
        self.e.agent.chat_followup.assert_not_called()

    def test_a_cough_does_not_end_the_question(self):
        clips = iter(["", "Yes."])
        self.e.mic.record_utterance = Mock(side_effect=lambda **kw: next(clips, None))
        self.e.stt = Mock(last_quality={}, transcribe=lambda clip: clip)
        with patch.object(engine, "CONFIRM_TIMEOUT_S", 1):
            self.assertTrue(self.e._confirm("close the editor", self.e._cancel))


class SpokenConfirmation(EngineCase):
    def ask(self, *heard, spoken=True, talking=False):
        clips = iter(heard)
        self.e.voice = Mock(spec=engine.Voice)
        self.e.voice.say.return_value = spoken
        self.e.voice.blocked.return_value = talking
        self.e.mic.record_utterance = Mock(side_effect=lambda **kw: next(clips, None))
        self.e.stt = Mock(last_quality={}, transcribe=lambda clip: clip)
        with patch.object(engine, "CONFIRM_TIMEOUT_S", .3):
            return self.e._confirm("close the editor", self.e._cancel)

    def test_it_listens_when_replies_are_silent(self):
        self.assertTrue(self.ask("Yes.", spoken=False))
        self.assertFalse(self.ask("No.", spoken=False))

    def test_its_own_voice_cannot_answer(self):
        self.assertFalse(self.ask("Yes.", spoken=False, talking=True))
        self.e.mic.record_utterance.assert_not_called()

    def test_many_unclear_sounds_do_not_end_the_listening(self):
        self.assertTrue(self.ask("", "", "", "", "", "Yes."))

    def test_yeah_heard_as_yet_keeps_listening(self):
        self.assertTrue(self.ask("Yet.", "Yes."))
        self.assertFalse(self.ask("Yet."))

    def test_a_faint_no_counts_and_a_faint_yes_does_not(self):
        with patch.object(engine.stt_mod, "is_unclear", return_value=True), patch.object(engine, "CONFIRM_TIMEOUT_S", .2):
            self.e.stt = Mock(last_quality={"avg_logprob": -2.0}, transcribe=lambda clip: clip)
            for clip, listens_again in (("Nope.", False), ("Yes.", True)):
                clips = iter([clip])
                self.e.mic.record_utterance = Mock(side_effect=lambda **kw: next(clips, None))
                self.assertFalse(self.e._confirm("close it", self.e._cancel))
                self.assertEqual(self.e.mic.record_utterance.call_count > 1, listens_again)

    def test_everyday_answers(self):
        for heard, yes in (("Yes, close it.", True), ("Correct.", True), ("No.", False), ("Yes but wait.", False)):
            self.assertEqual(self.ask(heard), yes, heard)


class ReviewedReferences(EngineCase):
    """Ordinary sentences must reach the normal route when there is nothing to refer to."""
    def test_ordinary_sentences_are_not_swallowed(self):
        for line in ("Type it was a great day.", "Type it's raining.", "Write there are ten apples.",
                     "Paste it into Notepad.", "Actually, open Notepad.", "Close it.", "Go back.", "Make it 30."):
            with patch("jarvis.router.handle", return_value=Reply.of("ok", "ok")) as route:
                References().handle(line, None, lambda q: False, lambda: False, lambda *a: None, 1)
            route.assert_called_once()

    def test_closed_app_gets_a_helpful_answer(self):
        self.desk.windows = [w for w in self.desk.windows if w.exe != "spotify"]
        reply = References().handle("Switch to Spotify.", None, lambda q: False, lambda: False, lambda *a: None, 1)
        self.assertIn("isn't open", reply)

    def test_group_close_survives_a_changing_title(self):
        chrome = self.desk.of("chrome")
        def yes(question):
            chrome[0].tabs[0] = "(1) New message"
            return True
        References().handle("Close all Chrome windows.", None, yes, lambda: False, lambda *a: None, 1)
        self.assertEqual(len(self.desk.closed), len(chrome))


class TypingGuard(unittest.TestCase):
    def test_everyday_phrasing_may_type(self):
        for line in ("In Notepad, type hello", "In Notepad type hello", "Open Notepad to write hello",
                     "I want you to type hello", "Now type hello", "Make a note that says buy milk",
                     "Put hello in Notepad", "Jot down buy milk", "Google cats", "Reply saying thanks",
                     "Help me write an email", "Open Chrome and look for cats", "Fill in my name"):
            self.assertTrue(policy._TEXT_ENTRY.search(intent.plain(line)), line)

    def test_nonsense_may_not(self):
        for line in ("I heard someone say type hello", "He said write it down", "Open Edge", "Switch to Edge",
                     "Blah the green of seven", "Purple elephant window", "Close this window", "Volume up"):
            self.assertFalse(policy._TEXT_ENTRY.search(intent.plain(line)), line)
