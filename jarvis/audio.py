"""One always-open microphone stream, shared by the wake word and the recorder."""
import queue
import threading
import time

import numpy as np
import sounddevice as sd
import webrtcvad

from . import config

SAMPLE_RATE = 16_000
FRAME_MS = 30
FRAME_SAMPLES = SAMPLE_RATE * FRAME_MS // 1000  # 480
NAME_FRAMES = 12  # speech this early after the wake word (360 ms) belongs to the name or is said in one breath
TAIL_FRAMES = 22  # and this little of it (660 ms) is no request, unless it's a known short one


# PortAudio snapshots the endpoint list at initialization. Only refresh on the
# engine thread after capture and the playback owner have closed both streams.
_devices = threading.Lock()


class AudioFault(OSError):
    pass


def refresh_devices():
    with _devices:
        if sd._initialized:
            sd._terminate()
        sd._initialize()


def _inputs():
    apis = sd.query_hostapis()
    mme = next((i for i, a in enumerate(apis) if "MME" in a["name"]), None)
    for i, d in enumerate(sd.query_devices()):
        if d["max_input_channels"] and (mme is None or d["hostapi"] == mme):
            name = d["name"].strip()
            if "Sound Mapper" not in name:
                yield i, name


def input_devices() -> list[str]:
    with _devices:
        try:
            return list(dict.fromkeys(name for _, name in _inputs()))
        except Exception:
            return []


def find_device(name: str):
    if not name:
        return None
    with _devices:
        matches = [i for i, label in _inputs() if label.casefold() == name.casefold()]
    if len(matches) != 1:
        raise AudioFault(f"Selected microphone unavailable or ambiguous: {name}")
    return matches[0]


class Microphone:
    def __init__(self) -> None:
        self._frames: "queue.Queue[np.ndarray]" = queue.Queue(maxsize=2000)
        self.tap = self.gate = None
        self._paused = False
        self._last_frame = time.monotonic()
        self.provisional = self.tail = False
        self.device = find_device(config.MIC_DEVICE)
        self._stream = sd.InputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype="int16", device=self.device,
            blocksize=FRAME_SAMPLES, callback=self._on_audio,
        )
        self._vad = webrtcvad.Vad(config.VAD_AGGRESSIVENESS)

    def _on_audio(self, indata, frames, time_info, status) -> None:
        try:
            self._last_frame = time.monotonic()
            frame = indata[:, 0].copy()
            if self.tap:
                self.tap(frame)
            if not self.gate or not self.gate():
                self._frames.put_nowait(frame)
        except queue.Full:
            pass  # drop audio rather than block the audio thread

    def start(self) -> None:
        self._paused = False
        if not self._stream.active:
            self._last_frame = time.monotonic()
            self._stream.start()

    def pause(self) -> None:
        """Stop capturing (Windows' mic-in-use indicator goes off) but keep the stream for a quick resume."""
        self._paused = True
        if self._stream.active:
            self._stream.stop()
        self.flush()

    def stop(self) -> None:
        try:
            if self._stream.active:
                self._stream.abort()
        finally:
            self._stream.close()

    def flush(self) -> None:
        """Drop buffered audio (e.g. Betaal's own voice) before listening."""
        while not self._frames.empty():
            try:
                self._frames.get_nowait()
            except queue.Empty:
                break

    def read_frame(self, timeout: float = 1.0) -> np.ndarray | None:
        try:
            return self._frames.get(timeout=timeout)
        except queue.Empty:
            if self._paused:
                return None
            if not self._stream.active or time.monotonic() - self._last_frame > 2:
                raise AudioFault("Microphone stopped delivering audio")
            return None

    def record_utterance(self, should_stop=lambda: False, on_level=None, flush=True, adaptive=True,
                         after_name=False) -> np.ndarray | None:
        """Record from the first speech until a pause. Returns float32 audio, or None.
        flush=False keeps audio already buffered, e.g. a command said right after "Hey Betaal".
        after_name: a short sound right at the start is marked as `tail`. It is probably the end of "Betaal"."""
        if flush:
            self.flush()
        voiced: list[np.ndarray] = []
        preroll: list[np.ndarray] = []
        self.provisional = self.tail = False
        spoken = heard = 0
        silence_needed = config.END_SILENCE_MS // FRAME_MS
        silent = 0
        started = False
        begin = time.monotonic()
        while not should_stop():
            frame = self.read_frame()
            elapsed = time.monotonic() - begin
            if frame is None or len(frame) != FRAME_SAMPLES:  # a stalled microphone must still time out
                if elapsed > (config.MAX_UTTERANCE_S if started else config.NO_SPEECH_TIMEOUT_S):
                    break
                continue
            if on_level is not None:
                on_level(float(np.sqrt(np.mean((frame.astype(np.float32) / 32768.0) ** 2))))
            is_speech = self._vad.is_speech(frame.tobytes(), SAMPLE_RATE)
            heard += 1
            spoken += is_speech
            if not started:
                at_once = heard <= NAME_FRAMES
                preroll = (preroll + [frame])[-10:]  # keep 300 ms before speech starts
                if is_speech:
                    started = True
                    voiced.extend(preroll)
                elif elapsed > config.NO_SPEECH_TIMEOUT_S:
                    return None
                continue
            voiced.append(frame)
            silent = 0 if is_speech else silent + 1
            if silent >= silence_needed or elapsed > config.MAX_UTTERANCE_S:
                break
            if adaptive and silent >= 17 and len(voiced) - silent <= 48:
                self.provisional = True
                break
        self.tail = bool(after_name and voiced and at_once and spoken <= TAIL_FRAMES)
        if not voiced:
            return None
        return np.concatenate(voiced).astype(np.float32) / 32768.0

    def continuation(self, first, stopped):
        """After a provisional pause, keep the old end rule for anything except a complete short command."""
        self.provisional = False
        silent, continued, extra = 17, False, []
        while not stopped() and silent < config.END_SILENCE_MS // FRAME_MS:
            frame = self.read_frame(timeout=.15)
            if frame is None or len(frame) != FRAME_SAMPLES:
                return None  # uncertain input must not dispatch the partial command
            extra.append(frame)
            if self._vad.is_speech(frame.tobytes(), SAMPLE_RATE):
                continued = True
                silent = 0
            else:
                silent += 1
            if len(first) + len(extra)*FRAME_SAMPLES > config.MAX_UTTERANCE_S*SAMPLE_RATE:
                return None
        if not continued:
            return first
        return np.concatenate((first, np.concatenate(extra).astype(np.float32) / 32768.0))
