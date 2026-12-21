import logging
import queue
import threading
import time
import unittest
from unittest.mock import Mock, patch

import numpy as np

from jarvis import logs, tts


class Privacy(unittest.TestCase):
    def test_handler_privacy_and_expiry(self):
        record = logging.makeLogRecord(dict(msg="heard %s", args=("SECRET",),
                                            exc_text="SECRET", stack_info="SECRET"))
        formatter = logs.PrivateFormatter("%(message)s")
        with patch("jarvis.logs.time.monotonic", return_value=10) as now:
            self.assertNotIn("SECRET", formatter.format(record))
            logs.debug_for(1)
            self.assertIn("SECRET", formatter.format(record))
            now.return_value = 12
            self.assertNotIn("SECRET", formatter.format(record))
            logs.debug_for(0)


    def test_faults_stay_traceable_without_their_content(self):
        import sys
        formatter = logs.PrivateFormatter("%(message)s")
        try:
            raise ValueError("SECRET")
        except ValueError:
            info = sys.exc_info()
        line = formatter.format(logging.makeLogRecord(dict(name="jarvis.engine", msg="startup failed", exc_info=info)))
        self.assertIn("startup failed [ValueError at test_voice.py:", line)
        self.assertNotIn("SECRET", line)
        self.assertNotIn("SECRET", formatter.format(logging.makeLogRecord(dict(name="jarvis.engine", msg="SECRET"))))


class Playback(unittest.TestCase):
    def voice(self, render, sink):
        v = tts.Voice(render=render, sink=sink)
        v.configure("pocket", 1.0, "Normal")
        self.addCleanup(v.close)
        return v

    def test_first_sentence_brief_and_questions(self):
        spoken = []
        def synth(name, text, speed, stopped):
            spoken.append(text)
            yield np.ones(5, np.int16)
        def play(chunks, stopped):
            for chunk in chunks:
                spoken.append("played")
        v = self.voice(synth, play)
        self.assertTrue(v.say("One. Two."))
        self.assertEqual(spoken, ["One.", "played", "Two.", "played"])
        v.configure("pocket", 1.1, "Brief")
        v.say("First. Extra.")
        v.say("Should I close Dr. Example Notes?", question=True)
        self.assertNotIn("Extra.", spoken)
        self.assertIn("Example Notes?", " ".join(spoken))
        v.configure("pocket", 1, "Silent")
        self.assertFalse(v.say("Should I close Maps?", question=True))
        self.assertNotIn("Should I close Maps?", spoken)

    def test_no_literal_locations(self):
        for value in [r"C:\Private folder\secrets.txt", "https://host/secret?a=1",
                      r"\\server\share\secret", "/home/user/secret", "www.site.test/secret"]:
            self.assertNotIn("secret", tts.for_speech("Opened " + value).lower())

    def test_dates_and_slashes_are_not_locations(self):
        for value in ("Your exam is on 21/12/2026 at 9 AM.", "The shop is open 24/7 and closes on Sunday.",
                      "Should I close Chrome (“TCP/IP guide”), with all its tabs?", "It runs at 50 km/h today."):
            self.assertNotIn("location", tts.for_speech(value))
        self.assertNotIn("secret", tts.for_speech("Saved src/app/secret.py now"))

    def test_numbers_are_spoken_as_words(self):
        for value, said in {
            "It's 9:56 AM.": "It's nine fifty-six A M.", "10:05 am": "ten oh five A M", "12:00": "twelve o'clock",
            "18:30": "eighteen thirty", "at 1 PM": "at one P M", "21/12/2026": "twenty-one December twenty twenty-six",
            "2026-12-21": "twenty-one December twenty twenty-six", "15%": "fifteen percent",
            "₹2,300": "two thousand three hundred rupees", "₹1,25,000": "one lakh twenty-five thousand rupees",
            "$4.50": "four dollars and fifty cents", "23.5": "twenty-three point five",
            "3.12.11": "three point twelve point eleven", "10,000": "ten thousand", "1998": "nineteen ninety-eight",
            "0042": "zero zero four two", "-5": "minus five", "21st": "21st", "25:99": "twenty-five:ninety-nine",
        }.items():
            self.assertEqual(tts.for_speech(value), said, value)

    def test_crash_and_missing_model_fall_back_once(self):
        for error in (BrokenPipeError, FileNotFoundError):
            def synth(name, *args):
                if name != "sapi":
                    raise error
                yield 42
            heard = []
            v = self.voice(synth, lambda chunks, stop: heard.extend(chunks))
            self.assertTrue(v.say("Ready."))
            self.assertEqual(heard, [42])

    def test_never_repeat_partial_output(self):
        def synth(*args):
            yield 42
            raise BrokenPipeError
        heard = []
        v = self.voice(synth, lambda chunks, stop: heard.extend(chunks))
        self.assertFalse(v.say("Ready."))
        self.assertEqual(heard, [42])

    def test_stop_drains_queue_and_discards_late_audio(self):
        started, release = threading.Event(), threading.Event()
        def synth(name, text, *args):
            started.set()
            release.wait(2)
            yield text
        heard = []
        v = self.voice(synth, lambda chunks, stop: heard.extend(chunks))
        v.say("Old.", wait=False)
        self.assertTrue(started.wait(1))
        v.say("Queued.", wait=False)
        v.stop()
        release.set()
        self.assertTrue(v.say("Retry."))
        self.assertEqual(heard, ["Retry."])

    def test_stop_during_output_closes_gate_until_tail(self):
        started = threading.Event()
        def sink(chunks, stopped):
            next(iter(chunks))
            started.set()
            stopped.wait(1)
        v = self.voice(lambda *a: iter([1]), sink)
        v.say("Old.", wait=False)
        self.assertTrue(started.wait(1))
        self.assertTrue(v.blocked())
        v.stop()
        self.assertTrue(v.blocked())
        self.assertTrue(v.quiet(timeout=1))

    def test_worker_protocol(self):
        with self.assertRaises(ValueError):
            tts.decode(b"not a pcm frame")


class InterruptTests(unittest.TestCase):
    def test_fanout_without_competing_readers(self):
        from jarvis.audio import Microphone
        with patch("jarvis.audio.sd.InputStream"):
            mic = Microphone()
        tapped = []
        mic.tap = tapped.append
        frame = np.ones((480, 1), np.int16)
        mic._on_audio(frame, 480, None, None)
        self.assertIs(mic.read_frame(.01), tapped[0])
        mic.gate = lambda: True
        mic._on_audio(frame, 480, None, None)
        self.assertIsNone(mic.read_frame(.01))
        self.assertEqual(len(tapped), 2)

    def test_exact_controls_only(self):
        from jarvis.interrupt import control
        for text in ("stop", "stop speaking", "never mind", "go to sleep", "mute the microphone"):
            self.assertEqual(control(text.title() + "."), text)
        for text in ("Jarvis, stop.", "Hey Jarvis, stop!", "Stop it.", "Stop, stop!"):
            self.assertEqual(control(text), "stop")
        for text in ("yes", "hey jarvis", "don't stop", "we need to stop", "stop this", "no"):
            self.assertIsNone(control(text))

    def test_echo_and_soft_barge_in(self):
        from jarvis.interrupt import accepted
        self.assertFalse(accepted("stop", 1., .2, "Please STOP."))
        self.assertFalse(accepted("stop", 1., .005, "Ready."))
        self.assertFalse(accepted("stop", .35, .2, "Ready."))
        self.assertTrue(accepted("stop", 1., .2, "Ready."))
        self.assertFalse(accepted("yes", 1., .2, "Ready."))


    def listen(self, reference, wake_at=None, words=()):
        """Runs the listener loop on scripted frames: (loud?, what Vosk reports when the phrase ends)."""
        import sys
        from jarvis.interrupt import Listener
        heard, feeds = [], iter(range(1000))
        ear = Listener.__new__(Listener)
        ear.model, ear.turn = None, (threading.Event(), object())
        ear.dispatch = lambda phrase, token: heard.append(phrase)
        ear.wake = Mock()
        ear.wake.feed = lambda data: next(feeds) == wake_at
        rec = Mock()
        rec.AcceptWaveform.return_value = False
        rec.FinalResult.return_value = ('{"text": "%s", "result": [{"conf": 1.0}]}' % " ".join(words))
        ear.frames = queue.Queue()
        for level in [6000] * 10 + [10] * 12:
            ear.frames.put((ear.turn, np.full(480, level, np.int16), reference))
        ear.frames.put(None)
        with patch.dict(sys.modules, vosk=Mock(KaldiRecognizer=Mock(return_value=rec))):
            ear._run()
        return heard

    def test_command_ends_after_a_short_pause(self):
        self.assertEqual(self.listen("", words=["stop"]), ["stop"])
        self.assertEqual(self.listen("", words=["[unk]", "stop"]), [])

    def test_hey_jarvis_silences_speech_but_cancels_nothing(self):
        self.assertEqual(self.listen("Ready.", wake_at=5), ["stop speaking"])
        self.assertEqual(self.listen("", wake_at=5), [])  # not speaking: nothing to silence
        self.assertEqual(self.listen("Say Hey Jarvis to begin.", wake_at=5), [])  # its own voice


class Preferences(unittest.TestCase):
    def test_settings_offer_voice_preview_and_expiring_debug(self):
        from jarvis.ui_settings import SettingsWindow
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])
        with patch("jarvis.audio.input_devices", return_value=[]):
            panel = SettingsWindow()
        panel.voice.setCurrentIndex(panel.voice.findData("pocket"))
        panel.mode.setCurrentText("Brief")
        panel.speed.setValue(110)
        seen = []
        panel.preview_requested.connect(lambda *args: seen.append(args))
        panel.preview.click()
        self.assertEqual(seen, [("pocket", 1.1)])
        self.assertEqual(panel._values()["JARVIS_TTS_MODE"], "Brief")
        self.assertNotIn("DEBUG", str(panel._values()))
        self.assertIsNotNone(app)
        panel.close()

    def test_preview_never_overlaps_confirmation(self):
        from jarvis.engine import Engine
        e = Engine()
        e._busy.set()
        e.preview("pocket", 1.)
        self.assertTrue(e._queue.empty())


class OutputLifetime(unittest.TestCase):
    def test_reuse_inactive_endpoint_and_abort_on_stop(self):
        stopped = threading.Event()
        with patch("jarvis.tts.sd.RawOutputStream") as stream:
            output = tts.Output()
            samples = np.ones(480, np.int16)
            output(iter([samples]), stopped)
            stream.return_value.stop.assert_called_once()
            stream.return_value.write.side_effect = lambda data: stopped.set()
            output(iter([samples]), stopped)
            stream.assert_called_once()
            stream.return_value.abort.assert_called_once()
            output.close()
            stream.return_value.close.assert_called_once()

    def test_discard_cancelled_worker_frames_before_retry(self):
        r = tts.Renderer()
        r.process = Mock()
        r.lines = queue.Queue()
        for line in [b"AQA=", b"AgA=", b".", b"AwA=", b"."]:
            r.lines.put(line)
        stop = threading.Event()
        first = r("pocket", "first", 1, stop)
        self.assertEqual(next(first)[0], 1)
        stop.set()
        first.close()
        self.assertEqual(next(r("pocket", "retry", 1, threading.Event()))[0], 3)


class Package(unittest.TestCase):
    def test_distribution_must_include_new_parts(self):
        from jarvis.package_check import verify
        from tempfile import TemporaryDirectory
        from pathlib import Path
        with TemporaryDirectory() as folder, self.assertRaises(FileNotFoundError):
            verify(Path(folder))

    def test_cpu_default(self):
        from jarvis import config
        self.assertEqual(config.TTS_NAME, "pocket")
        self.assertEqual(tts.NAMES[config.TTS_NAME], "Pocket · Stuart")
