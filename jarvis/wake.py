"""Optional "Hey Betaal" (or "Hey Jarvis") wake word with openWakeWord."""
from pathlib import Path

import numpy as np

from . import config

CHUNK = 1280  # 80 ms at 16 kHz, what openWakeWord expects
OWN = Path(__file__).with_name("wakewords")  # models trained for Betaal; others come with openWakeWord


class WakeWord:
    def __init__(self) -> None:
        import openwakeword
        from openwakeword.model import Model

        own = OWN / f"{config.WAKE_WORD_MODEL}.onnx"
        try:  # one-time download of the small model files; skipped when they're already there
            openwakeword.utils.download_models(["hey_jarvis"])
        except Exception:
            pass
        self._model = Model(wakeword_models=[str(own) if own.exists() else "hey_jarvis"], inference_framework="onnx")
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
