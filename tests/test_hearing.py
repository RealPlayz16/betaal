import unittest
from types import SimpleNamespace
from unittest.mock import patch, Mock

import numpy as np

from jarvis import audio, config, stt
from tests.test_safety import EngineCase, FakeSTT


class Hearing(EngineCase):
    def test_command_dictionary_never_changes_dictation(self):
        words = stt.parse_words("Crow = Chrome\nthis cord = Discord")
        self.assertEqual(stt.command_words("Switch to Crow.", words), "Switch to Chrome.")
        self.assertEqual(stt.command_words("Open this cord.", words), "Open Discord.")
        for text in ("Type Crow", "Open Notepad and write Crow", "Search for this cord",
                     "Don't open Crow", "Open Crow and send the message", "Yes", "Crow"):
            self.assertEqual(stt.command_words(text, words), text)

    def test_invalid_entry_is_not_executable(self):
        for rule in ("Crow = open Chrome and delete", "Stop = Chrome", "yes = Chrome",
                     "Crow=Chrome\ncrow=Spotify", "Crow"):
            with self.assertRaises(ValueError):
                stt.parse_words(rule)

    def test_only_offer_words_after_a_correction(self):
        self.assertIsNone(stt.suggestion("Switch to Crow.", "Chrome"))
        self.assertIsNone(stt.suggestion("Type Crow.", "I meant Chrome."))
        self.assertEqual(stt.suggestion("Switch to Crow.", "No, Chrome."), "Crow = Chrome")

    def test_voice_command_uses_personal_word(self):
        self.e.stt = FakeSTT("Switch to this cord.")
        self.desk.add("discord", "Discord", front=False)
        with patch.object(config, "PERSONAL_WORDS", "this cord = Discord"):
            self.e._handle_voice(self.e.generation)
        self.assertEqual(self.desk.front.exe, "discord")

    def test_repeated_unclear_does_not_repeat_audio_prompt(self):
        self.e.stt = FakeSTT("Open Notepad.", logprob=-1.2)
        self.e.voice.say = Mock()
        for _ in range(2):
            self.e._handle_voice(self.e.generation)
        self.assertEqual(self.e.voice.say.call_count, 1)
        self.assertFalse(self.desk.launches)


class Timing(unittest.TestCase):
    def test_shorter_pause_retains_longer_dictation(self):
        with patch.object(audio.sd, "InputStream"):
            mic = audio.Microphone()
        frame = np.ones(480, np.int16)
        mic.read_frame = Mock(return_value=frame)
        for n, expected in [(22, 17), (75, 26)]:
            mic._vad = Mock()
            mic._vad.is_speech.side_effect = [True]*n + [False]*40
            out = mic.record_utterance()
            self.assertEqual(len(out)//480, n+expected)

    def test_never_shorten_confirmation_or_split_long_command(self):
        with patch.object(audio.sd, "InputStream"):
            mic = audio.Microphone()
        frame = np.ones(480, np.int16)
        mic.read_frame = Mock(return_value=frame)
        mic._vad = Mock()
        mic._vad.is_speech.side_effect = [True]*18 + [False]*20 + [True]*40 + [False]*40
        first = mic.record_utterance()
        self.assertEqual(len(first)//480, 35)
        whole = mic.continuation(first, lambda: False)
        self.assertEqual(len(whole)//480, 104)
        mic._vad.is_speech.side_effect = [True]*18 + [False]*40
        self.assertEqual(len(mic.record_utterance(adaptive=False))//480, 44)


class PauseAfterTheName(unittest.TestCase):
    """People say "Hey Jarvis", wait for the chime, and only then ask."""
    def record(self, *pattern, **kw):
        from jarvis import audio
        mic = audio.Microphone.__new__(audio.Microphone)
        frames = iter([np.full(480, bool(on), np.int16) for on, n in pattern for _ in range(n)])
        mic._vad = SimpleNamespace(is_speech=lambda data, rate: bool(data[0]))
        mic.read_frame = lambda timeout=.5: next(frames)
        mic.flush = lambda: None
        mic.record_utterance(flush=False, **kw)
        return mic.tail

    def test_only_an_early_short_sound_is_the_name(self):
        self.assertTrue(self.record((1, 8), (0, 40), after_name=True))
        self.assertFalse(self.record((1, 8), (0, 40)))                       # not after the wake word
        self.assertFalse(self.record((0, 20), (1, 8), (0, 40), after_name=True))  # "Hey Jarvis ... stop"
        self.assertFalse(self.record((1, 40), (0, 40), after_name=True))     # said in one breath


class KeepsListening(EngineCase):
    def hear(self, lines, tail=False, quality=None):
        clips = iter(lines)
        self.e.voice.say = Mock(return_value=True)
        self.e.mic = Mock(provisional=False)

        def record(**kw):
            self.e.mic.tail = tail and kw["after_name"]
            return next(clips, None)
        self.e.mic.record_utterance = Mock(side_effect=record)
        self.e.stt = Mock(called=False, last_quality={"avg_logprob": -.1, "no_speech_prob": 0., "compression_ratio": 1.})
        self.e.stt.transcribe = lambda clip: clip
        self.e._handle_voice(self.e.generation, after_wake=True)

    def test_request_after_a_pause(self):
        self.hear(["Thank you.", "Volume up."], tail=True)
        self.assertEqual(len(self.desk.system), 1)

    def test_short_command_in_one_breath(self):
        self.hear(["Volume up."], tail=True)
        self.assertEqual(len(self.desk.system), 1)

    def test_listens_after_asking_again_but_only_once(self):
        self.hear(["...", "Volume up."])
        self.assertEqual(len(self.desk.system), 1)
        self.hear(["...", "...", "Volume up."])
        self.assertEqual(len(self.desk.system), 1)

    def test_misheard_names(self):
        self.assertEqual(stt.command_words("Switch to Crow.", {}), "Switch to Chrome.")
        self.assertEqual(stt.command_words("Type crow.", {}), "Type crow.")

    def test_misheard_words_in_longer_commands(self):
        # Ishaan's real-voice test, 23 Dec: "Open a new Chrome tab and search for cat videos" opened the tab, then
        # the AI's typing was refused ("Please say what to type and where"), and "Open Spotify and play some music"
        # only opened Spotify. Whisper wrote "Spatifi" for Spotify 7 times out of 18 in our own recordings.
        from evals import fakedesk
        from jarvis import fastpath
        fakedesk.install(fakedesk.default_desk())
        fixed = {
            "Open a new Chrome tab and such for cat videos.": "Open a new Chrome tab and search for cat videos.",
            "Open a new Chrome tab and surge for cat videos.": "Open a new Chrome tab and search for cat videos.",
            "Open a new crome tab and search for cat videos.": "Open a new Chrome tab and search for cat videos.",
            "Such for cat videos on YouTube.": "Search for cat videos on YouTube.",
            "Open Spatifi and play some music.": "Open Spotify and play some music.",
            "Open Spatifi, and play some music.": "Open Spotify, and play some music.",
            "Switch to Spotifi and pause the music.": "Switch to Spotify and pause the music.",
        }
        for heard, meant in fixed.items():
            with self.subTest(heard):
                self.assertEqual(stt.command_words(heard, {}), meant)
                self.assertTrue(fastpath.match(meant))
        for text in ("I've been waiting for such for a long time.", "Sort for me the files by date.",
                     "Open Notepad and type such for now.", "Open Notepad and sort for nothing.", "Type: such for cats.",
                     "Type crome tab", "Search for church services near me in Chrome.", "Open Spatifi and type Spatifi.",
                     "Write about the crome window"):
            with self.subTest(text):
                out = stt.command_words(text, {})
                self.assertEqual(out.split(" and type")[-1], text.split(" and type")[-1])
                if " and type" not in text:
                    self.assertEqual(out, text)

    def test_log_has_numbers_and_no_words(self):
        import logging
        from jarvis import logs
        def line(*args):
            return logs.PrivateFormatter("%(message)s").format(
                logging.LogRecord("jarvis.engine", 20, "x", 1, logs.HEARING, args, None, "_handle_voice"))
        self.assertEqual(line(1.5, .02, -.3), "speech 1.5 s, level 0.020, confidence -0.30")
        self.assertIn("details hidden", line("my secret", .02, -.3))
