"""The wake phrase "Hey Betaal", and the odd ways Whisper writes it."""
import unittest
from unittest.mock import patch

from jarvis import config, fastpath, interrupt, names, stt, wake


class Names(unittest.TestCase):
    # Real output of Whisper small.en for "Hey Betaal" in different voices
    CLEAR = ("Hey Betaal,", "Hebital,", "Hey, Bital.", "Habithal.", "Hey, Batal.", "Hey, BeTahl.", "Hey Jarvis,",
             "Hey, Vaytal,", "Hey, Vatal,", "Hey Vetaal,")
    ALIKE = ("Hey Bait, all.", "Hebei Tal.", "Hebit tall,", "Hey, Bey-Tall!", "Hebeit Hall.", "Hey, Beetle.", "Hey Battle!")

    def test_spellings_are_removed(self):
        for name in self.CLEAR + self.ALIKE:
            self.assertEqual(stt.clean(f"{name} open Notepad."), "open Notepad.", name)
            self.assertEqual(stt.clean(name), "", name)

    def test_only_made_up_words_count_as_being_called(self):
        """Being called skips the "Did you say ...?" question, so an ordinary word must never do it."""
        for name in self.CLEAR:
            self.assertTrue(stt._CALLED.match(name), name)
        for name in self.ALIKE:
            self.assertFalse(stt._CALLED.match(name), name)

    def test_ordinary_openings_are_left_alone(self):
        for text in ("Habitual", "Habitual users of this", "Habit all day", "Hey, battles", "Okay, vital signs",
                     "Okay vital signs", "Hey, beta version of Chrome", "Hey Beatles songs", "Hi, Bethel church",
                     "He beat all of them", "He bet all his money", "Hey, be tall and proud", "Hey, but all of them",
                     "Okay, battle royale", "Okay, beetle facts", "Hey, beta all right", "Hey Beth, all good?",
                     "Hey, beat all the levels", "Hey bay tall trees", "Okay, be tall", "Hey, vital", "Hey beta"):
            self.assertEqual(stt.clean(text), text)
            self.assertFalse(stt._CALLED.match(text), text)

    def test_ordinary_requests_keep_their_words(self):
        for text in ("Play Beatles on Spotify", "Battle royale videos", "Search for petal colours", "Hey better call Saul",
                     "He bought a lamp", "Habit tracker", "Beta version of Chrome", "Hibernate"):
            self.assertEqual(stt.clean(text), text)
            self.assertFalse(stt._CALLED.match(text), text)

    def test_commands_with_the_name(self):
        for text in ("Hey Betaal, volume up", "Volume up, Betaal", "Betaal volume up", "Hey Jarvis, volume up"):
            self.assertEqual(fastpath.normalize(text), "volume up")
        self.assertEqual(interrupt.control("Hey Betaal, stop."), "stop")
        self.assertIsNone(interrupt.control("Hey Betaal"))

    def test_own_voice_saying_either_name(self):
        self.assertTrue(names.mentioned("Say Hey Betaal to begin."))
        self.assertTrue(names.mentioned("Say Hey Jarvis to begin."))
        self.assertFalse(names.mentioned("The Beatles won the battle."))


class Model(unittest.TestCase):
    def test_both_phrases_load_and_ignore_silence(self):
        import numpy as np
        for name in names.PHRASES:
            with patch.object(config, "WAKE_WORD_MODEL", name):
                ear = wake.WakeWord()
            self.assertIn(name, next(iter(ear._model.models)))
            self.assertFalse(any(ear.feed(np.zeros(480, np.int16)) for _ in range(100)))


if __name__ == "__main__":
    unittest.main()
