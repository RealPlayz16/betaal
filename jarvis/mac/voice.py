"""The Mac's own voice, as 24 kHz samples for tts.py to play. Runs on this Mac and needs no internet."""
import os
import re
import subprocess
import tempfile
import wave

import numpy as np

from .. import config


def say(text: str, speed: float):
    """The voice picked in System Settings. The text goes in through a pipe, so nothing in it can act as an option."""
    text = re.sub(r"\[\[|\]\]", " ", text)  # "[[...]]" would be read as an instruction to the voice
    rate = max(90, min(360, round(speed * config.TTS_RATE)))
    handle, path = tempfile.mkstemp(suffix=".wav", prefix="betaal-")
    os.close(handle)
    try:
        subprocess.run(["/usr/bin/say", "-r", str(rate), "--file-format=WAVE", "--data-format=LEI16@24000", "-o", path,
                        "-f", "-"], input=text.encode("utf-8"), timeout=30, check=True, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
        with wave.open(path) as sound:
            return np.frombuffer(sound.readframes(sound.getnframes()), dtype="<i2")
    finally:
        os.unlink(path)
