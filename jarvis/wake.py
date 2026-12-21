"""Optional "Hey Jarvis" wake word with openWakeWord."""
import numpy as np

from . import config

CHUNK = 1280  # 80 ms at 16 kHz, what openWakeWord expects


class WakeWord:
    def __init__(self) -> None:
        import openwakeword
        from openwakeword.model import Model

        try:  # one-time download of the small model files; skipped when they're already there
            openwakeword.utils.download_models([config.WAKE_WORD_MODEL])
        except Exception:
            pass
        self._model = Model(wakeword_models=[config.WAKE_WORD_MODEL], inference_framework="onnx")
        self._buffer = np.zeros(0, dtype=np.int16)
        self.threshold = config.WAKE_WORD_THRESHOLD

    def reset(self) -> None:
        self._model.reset()
        self._buffer = np.zeros(0, dtype=np.int16)

    def feed(self, frame: np.ndarray) -> bool:
        """Feed 16 kHz int16 audio; returns True when the wake word is heard."""
        self._buffer = np.concatenate([self._buffer, frame])
        heard = False
        while len(self._buffer) >= CHUNK:
            chunk, self._buffer = self._buffer[:CHUNK], self._buffer[CHUNK:]
            scores = self._model.predict(chunk)
            if max(scores.values(), default=0) >= self.threshold:
                heard = True
        if heard:
            self._model.reset()
            self._buffer = np.zeros(0, dtype=np.int16)
        return heard
