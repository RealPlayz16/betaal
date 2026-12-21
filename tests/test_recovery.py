"""No hardware. Simulate failures with a worker queue and raw PCM."""
import threading
import unittest
from unittest.mock import Mock, patch

import numpy as np

from jarvis import audio, config, tts
from tests.test_safety import EngineCase


class Recovery(EngineCase):
    def test_unplug_during_idle_does_not_end_worker(self):
        e = self.e
        e.wake_enabled, e.wake, e.mic = True, Mock(), Mock()
        old = e.mic

        def unplug(**kwargs):
            e._queue.put(("quit", None))
            raise OSError("unplugged")
        old.read_frame.side_effect = unplug
        e._loop()
        self.assertIsNone(e.mic)
        self.assertTrue(e.wake_enabled)
        old.stop.assert_called_once()
        e.submit_text("volume up")
        self.drain()
        self.assertEqual(len(self.desk.system), 1)

    def test_retries_while_offline_do_not_cancel_typed_work(self):
        e = self.e
        e.mic = None
        e._retry_audio_at = 0
        e.submit_text("volume up")
        with patch.object(audio, "refresh_devices"), patch.object(audio, "Microphone", side_effect=OSError("missing")):
            self.drain()
        self.assertEqual(len(self.desk.system), 1)

    def test_unplug_during_command_discards_partial_audio(self):
        e = self.e
        e.mic, e.stt = Mock(), Mock()
        e.mic.record_utterance.side_effect = audio.AudioFault("removed")
        e.talk()
        self.drain()
        e.stt.transcribe.assert_not_called()
        self.assertIsNone(e.mic)
        self.assertFalse(e.busy)
        self.assertEqual(self.desk.system, [])

    def test_device_change_cancels_question_and_drops_old_requests(self):
        e = self.e
        e.mic, e.wake, e.wake_enabled = Mock(), Mock(), True
        e.submit_text("volume up")
        e.confirm_requested.connect(lambda _: e.audio_changed())
        self.assertFalse(e._confirm("close this", e._cancel))
        with patch.object(audio, "refresh_devices") as refresh, patch.object(audio, "Microphone") as mic, \
                patch.object(e, "_init_interrupts"):
            self.drain()
            refresh.assert_called_once()
            self.assertIs(e.mic, mic.return_value)
            e.mic.start.assert_called_once()
        self.assertEqual(self.desk.system, [])

    def test_retry_after_missing_input_and_sleep_respects_mute(self):
        e = self.e
        e.mic, e._muted, e.wake_enabled, e.wake = Mock(), True, True, Mock()
        new = Mock()
        with patch.object(audio, "refresh_devices"), patch.object(e, "_init_interrupts"), \
                patch.object(audio, "Microphone", side_effect=[OSError("missing"), new]):
            e.session_event("suspend", True)
            e.session_event("suspend", False)
            self.drain()
            self.assertIsNone(e.mic)
            e._retry_audio_at = 0
            self.drain()
            self.assertIs(e.mic, new)
            new.start.assert_not_called()
            self.assertTrue(e._muted)


class Devices(unittest.TestCase):
    def test_missing_or_duplicate_name_never_opens_default(self):
        device = dict(max_input_channels=1, hostapi=0, name="USB Mic")
        with patch.object(audio.sd, "query_hostapis", return_value=[dict(name="MME")]), \
                patch.object(audio.sd, "query_devices", return_value=[device, device]), \
                patch.object(audio.sd, "InputStream") as start:
            for name in ("Mic", "USB Mic", "Another"):
                with patch.object(config, "MIC_DEVICE", name), self.assertRaisesRegex(OSError, name):
                    audio.Microphone()
            start.assert_not_called()
            self.assertIsNone(audio.find_device(""))

    def test_stall_with_active_driver(self):
        with patch.object(audio.sd, "InputStream"), patch.object(audio.time, "monotonic", return_value=1):
            mic = audio.Microphone()
            mic.start()
        with patch.object(audio.time, "monotonic", return_value=5), self.assertRaises(OSError):
            mic.read_frame(.001)

    def test_output_error_does_not_replay_and_next_job_reopens(self):
        broken, new = Mock(), Mock()
        broken.write.side_effect = tts.sd.PortAudioError("lost")
        broken.close.side_effect = OSError("gone")
        render = Mock(side_effect=lambda *args: iter([np.zeros(480, dtype=np.int16)]))
        with patch.object(tts.sd, "RawOutputStream", side_effect=[broken, new]):
            v = tts.Voice(render=render)
            v.configure("pocket", 1, "Normal")
            try:
                self.assertFalse(v.say("Old."))
                self.assertTrue(v.say("New."))
                self.assertTrue(v.reset_output())
                new.close.assert_called_once()
            finally:
                v.close()
        self.assertEqual(render.call_count, 2)
        broken.write.assert_called_once()
        new.write.assert_called_once()

    def test_pitch_duration_and_first_block(self):
        from jarvis.stretch import stretch
        for hz in (110, 180, 227):
            tone = np.sin(2*np.pi*hz*np.arange(24000)/24000).astype("f")
            for speed in (.8, .95, 1., 1.2):
                source = iter(np.array_split(tone, [1920*i for i in range(1, 13)]))
                out = stretch(source, speed)
                first = next(out)
                self.assertEqual(source.__length_hint__(), 12)
                pcm = np.concatenate([first, *out])
                self.assertEqual(len(pcm), round(len(tone)/speed))
                peak = np.argmax(abs(np.fft.rfft(pcm*np.hanning(len(pcm)), 96000))) / 4
                self.assertAlmostEqual(peak, hz, delta=1)
