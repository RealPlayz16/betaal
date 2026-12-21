"""Multi-turn acceptance tests on the fake desktop. No live input, output or desktop calls."""
import time
from unittest.mock import Mock, patch

from tests.test_safety import EngineCase, FakeSTT


class Followups(EngineCase):
    def setUp(self):
        super().setUp()
        self.e.wake_enabled = True
        self.e.wake = Mock()
        self.e.followups = True
        self.e.voice.say = Mock(return_value=True)
        self.states = []
        self.e.state.connect(lambda state, title, detail: self.states.append((state, title)))

    def turns(self, *lines):
        clips = iter(lines)
        self.e.mic.record_utterance = Mock(side_effect=lambda **kw: next(clips, None))
        self.e.stt = Mock(last_quality={}, transcribe=lambda audio: audio)
        self.e._handle_voice(self.e.generation)

    def test_silence_returns_to_idle(self):
        self.turns("Volume up.")
        self.assertEqual(len(self.desk.system), 1)
        self.assertEqual(self.e.mic.record_utterance.call_count, 2)
        self.assertIn(("listening", "Listening…"), self.states)
        self.assertFalse(self.e.busy)

    def test_endings_are_quiet(self):
        for ending in ("That's all.", "Thanks!", "Never mind."):
            self.e.voice.say.reset_mock()
            self.turns("Volume up.", ending, "Volume down.")
            self.assertEqual(self.e.voice.say.call_count, 1)
            self.assertEqual(self.e.mic.record_utterance.call_count, 2)
        self.assertEqual(len(self.desk.system), 3)

    def test_passive_question_has_no_tools(self):
        from jarvis.fastpath import Reply
        self.e.agent.chat_followup = Mock(return_value=Reply.of("Blue.", "ok"))
        self.turns("Volume up.", "Why is the sky blue?", "Thanks.")
        self.e.agent.chat_followup.assert_called_once()
        self.assertEqual(len(self.desk.system), 1)

    def test_background_movie_needs_a_plain_yes_to_act(self):
        # A film that says a command and then a plain "yes" would pass: the price of not needing a click.
        for line in ("I know what you did.", "Yes, but he never came back.", "Open the door!"):
            with patch("jarvis.engine.ADMISSION_S", .05):
                self.turns("Volume up.", "Open Notepad.", line)
        self.assertEqual(self.desk.launches, [])
        self.assertTrue(any(s == "confirm" for s, _ in self.states))

    def test_standalone_yes_is_inert(self):
        self.turns("Volume up.", "Yes.", "Open Notepad.")
        self.assertEqual((self.desk.launches, len(self.desk.system)), ([], 1))
        self.assertEqual(self.e.mic.record_utterance.call_count, 2)

    def test_disabled_setting_and_interrupted_speech(self):
        self.e.followups = False
        self.turns("Volume up.", "Volume down.")
        self.assertEqual(self.e.mic.record_utterance.call_count, 1)
        self.e.followups = True
        self.e.voice.say.return_value = False
        self.turns("Volume up.", "Volume down.")
        self.assertEqual(self.e.mic.record_utterance.call_count, 1)

    def test_explicit_barge_in_carries_one_request(self):
        def interrupt(*args, **kwargs):
            self.e._wake_during_reply(self.e._cancel)
            self.e.voice.say.side_effect = None
            return False
        self.e.voice.say.side_effect = interrupt
        self.turns("Volume up.", "Volume down.", "Thanks.")
        self.assertEqual(len(self.desk.system), 2)
        self.assertEqual(self.e.mic.record_utterance.call_count, 3)

    def test_lock_sleep_stop_and_mute_drop_capture(self):
        for event in ("lock", "suspend", "stop", "mute"):
            def close(**kw):
                if event in ("lock", "suspend"):
                    self.e.session_event(event, True)
                else:
                    self.e.stop_task(mute=event == "mute")
                return "Volume down."
            self.e.mic.record_utterance = Mock()
            self.e.stt = FakeSTT("Volume up.")
            self.e.mic.record_utterance.side_effect = lambda **kw: (
                b"start" if self.e.mic.record_utterance.call_count == 1 else close(**kw))
            self.e._handle_voice(self.e.generation)
            self.assertTrue(self.e._cancel.is_set())
            if event in ("lock", "suspend"):
                self.assertFalse(self.e._listening_for_wake())
                self.e.session_event(event, False)
                with patch("jarvis.audio.refresh_devices"), patch("jarvis.audio.Microphone") as mic, \
                        patch.object(self.e, "_init_interrupts"):
                    self.drain()  # process both queued session events before the next trial
                    if event == "suspend":
                        self.assertIs(self.e.mic, mic.return_value)
                        mic.return_value.start.assert_called_once()
        self.assertEqual(len(self.desk.system), 4)

    def test_answer_after_initial_silence(self):
        self.e.mic.record_utterance = Mock(side_effect=[None, b"yes"])
        self.e.stt = FakeSTT("Yes.")
        with patch("jarvis.engine.CONFIRM_TIMEOUT_S", .3):
            self.assertTrue(self.e._confirm("close the editor", self.e._cancel))

    def test_yes_after_expiry_is_ignored(self):
        self.e.stt = FakeSTT("Yes.", during=lambda: time.sleep(.03))
        with patch("jarvis.engine.CONFIRM_TIMEOUT_S", .01):
            self.assertFalse(self.e._confirm("close the editor", self.e._cancel))

    def spoken_yes(self, *answers):
        """A request heard without "Hey Jarvis", answered by voice only."""
        from jarvis import engine
        questions = []
        self.e.confirm_requested.connect(questions.append)
        with patch.object(engine, "CONFIRM_TIMEOUT_S", .2), patch.object(engine, "ADMISSION_S", .2):
            self.turns("Volume up.", *answers)
        return questions

    def test_followup_action_needs_only_a_spoken_yes(self):
        self.assertEqual(self.spoken_yes("Volume down.", "Yes."), ["Did you say: Volume down?"])
        self.assertEqual(len(self.desk.system), 2)

    def test_followup_action_without_a_yes_does_nothing(self):
        for answers in (("Volume down.", "No."), ("Volume down.", "Yes but wait."), ("Volume down.",)):
            before = len(self.desk.system)
            self.spoken_yes(*answers)
            self.assertEqual(len(self.desk.system), before + 1, answers)  # only the first request

    def test_followup_close_is_asked_once_and_by_name(self):
        questions = self.spoken_yes("Close Spotify.", "Yes.")
        self.assertEqual(len(questions), 1)
        self.assertIn("Spotify", questions[0])
        self.assertEqual([w.exe for w in self.desk.closed], ["spotify"])

    def test_followup_close_without_an_answer_stays_open(self):
        self.spoken_yes("Close Spotify.")
        self.assertFalse(self.desk.closed)


class References(EngineCase):
    def turn(self, text, yes=True):
        self.e._confirm = Mock(return_value=yes)
        self.e._run_request(text, "typed", self.e._admit(self.e.generation))

    def test_second_then_other_then_go_back(self):
        before = self.desk.front
        first, second = self.desk.of("chrome")
        self.turn("Switch to Chrome.")
        self.assertIs(self.desk.front, before)
        self.turn("The second one.")
        self.assertIs(self.desk.front, second)
        self.turn("I meant the other window.")
        self.assertIs(self.desk.front, first)
        self.turn("Go back.")
        self.assertIs(self.desk.front, second)

    def test_stale_it_never_closes_replacement(self):
        self.turn("Switch to Spotify.")
        self.desk.front.pid += 1
        self.turn("Close it.")
        self.assertFalse(self.desk.closed)
        self.e._confirm.assert_not_called()

    def test_close_it_names_the_verified_target(self):
        self.turn("Switch to Spotify.")
        target = self.desk.front
        self.turn("Close it.")
        self.assertEqual(self.desk.closed, [target])
        self.assertIn("Spotify", self.e._confirm.call_args.args[0])

    def test_close_choice_only_after_confirmation(self):
        self.turn("Close Chrome.")
        self.assertFalse(self.desk.closed)
        second = self.desk.of("chrome")[1]
        self.turn("The second one.")
        self.assertEqual(self.desk.closed, [second])
        self.assertIn("YouTube", self.e._confirm.call_args.args[0])

    def test_volume_correction_is_absolute_once(self):
        self.turn("Set the volume to 50.")
        self.turn("Actually, make it 30.")
        self.assertEqual([s[1] for s in self.desk.system], [50, 30])

    def test_app_correction_does_not_replay_first_action(self):
        self.turn("Switch to Spotify.")
        self.turn("No, Edge.")
        self.assertEqual(self.desk.front.exe, "msedge")
        self.assertFalse(self.desk.launches)

    def test_no_side_effect_if_identity_changes_during_choice(self):
        self.turn("Switch to Chrome.")
        before = self.desk.front
        self.desk.of("chrome")[1].tabs[0] = "Changed"
        self.turn("The second one.")
        self.assertIs(self.desk.front, before)

    def test_stop_retires_window_context(self):
        self.turn("Switch to Spotify.")
        self.e.stop_task()
        self.turn("Close it.")
        self.assertFalse(self.desk.closed)
        self.e._confirm.assert_not_called()
