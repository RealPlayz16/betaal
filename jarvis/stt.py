"""Speech-to-text with faster-whisper. The model is loaded once and kept warm."""
import os
import sys
import types
from pathlib import Path


def _add_nvidia_dll_dirs() -> None:
    """Let CTranslate2 find cuBLAS/cuDNN from the nvidia-*-cu12 pip wheels (no CUDA toolkit needed)."""
    if sys.platform != "win32":
        return
    if getattr(sys, "frozen", False):  # packaged Jarvis.exe: the DLLs sit next to it under _internal
        root = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) / "nvidia"
    else:
        root = Path(sys.prefix) / "Lib" / "site-packages" / "nvidia"
    for sub in ("cublas", "cudnn", "cuda_nvrtc"):
        bin_dir = root / sub / "bin"
        if bin_dir.is_dir():
            os.add_dll_directory(str(bin_dir))
            os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ.get("PATH", "")


_add_nvidia_dll_dirs()

# faster-whisper imports PyAV to read audio and video files. Betaal only passes it samples from the microphone,
# and PyAV would bring FFmpeg with GPL codecs, so an empty module stands in for it.
sys.modules.setdefault("av", types.ModuleType("av"))

import numpy as np  # noqa: E402
from faster_whisper import WhisperModel  # noqa: E402

from . import config


import re

_WAKE_PREFIX = re.compile(r"^\s*(hey|hi|okay|ok)?[\s,.!]*jarvis[\s,.!?]*", re.IGNORECASE)
COMMON_APPS = ["Notepad", "Chrome", "Spotify", "Visual Studio Code", "File Explorer", "Settings", "YouTube",
               "GitHub", "WhatsApp", "Discord", "Microsoft Edge", "Word", "Excel", "PowerPoint", "Calculator"]


def build_prompt(extra_names: list[str] | None = None) -> str:
    """A short hint for Whisper with the words it's likely to hear: app names and command verbs."""
    names, seen = [], set()
    for n in COMMON_APPS + list(extra_names or []):
        key = n.lower()
        if key not in seen and len(n) <= 28 and len(n.split()) <= 3 and not any(c in n for c in "()[]{}_\\/"):
            seen.add(key)
            names.append(n)
    return ("Voice commands for Jarvis, a Windows assistant. Open, switch to, close, type, search, play. "
            "Apps: " + ", ".join(names[:45]) + ".")


_CALLED = re.compile(r"^\W*(?:hey|hi|okay|ok)\W+jarvis\b", re.IGNORECASE)


def clean(text: str) -> str:
    """Drop a leading "Hey Jarvis," that slipped into the recording."""
    return _WAKE_PREFIX.sub("", text, count=1).strip()


def quality(segments) -> dict:
    """How sure Whisper was: average log-probability per token and the chance it was not speech."""
    if not segments:
        return {"avg_logprob": -9.0, "no_speech_prob": 1.0, "compression_ratio": 0.0}
    weights = [max(1, len(s.tokens)) for s in segments]
    total = sum(weights)
    return {
        "avg_logprob": round(sum(s.avg_logprob * w for s, w in zip(segments, weights)) / total, 3),
        "no_speech_prob": round(max(s.no_speech_prob for s in segments), 3),
        "compression_ratio": round(max(s.compression_ratio for s in segments), 2),
    }


# Things Whisper "hears" in noise or silence (learned from video subtitles).
_PHANTOMS = re.compile(r"thanks? (?:you )?for watching|for more information,? visit|subtitles? by|"
                       r"please subscribe|^(?:you|bye|\W*)$", re.IGNORECASE)


def is_unclear(text: str, q: dict) -> bool:
    """True when the transcript is probably a mishearing, so Jarvis should ask again rather than act."""
    if not re.search(r"[a-z]{2}", text, re.IGNORECASE) or _PHANTOMS.search(text.strip(" .")):
        return True
    if q["avg_logprob"] < config.STT_MIN_LOGPROB:
        return True
    if q["no_speech_prob"] > 0.6 and q["avg_logprob"] < -0.5:
        return True  # mostly noise, and the words it found are shaky
    return q["compression_ratio"] > 2.6  # repeated phrases: a typical hallucination


class Transcriber:
    called = False  # the last recording began with "Hey Jarvis"; clean() removes the words
    last_quality: dict = {"avg_logprob": 0.0, "no_speech_prob": 0.0, "compression_ratio": 1.0}

    def __init__(self, app_names: list[str] | None = None, model: str | None = None) -> None:
        self.model, self.device = self._load(model or config.STT_MODEL)
        self.prompt = build_prompt(app_names)

    @staticmethod
    def _load(name):
        devices = ["cuda", "cpu"] if config.STT_DEVICE == "auto" else [config.STT_DEVICE]
        last_error = None
        for device in devices:
            try:
                compute = config.STT_GPU_COMPUTE if device == "cuda" else "int8"
                try:  # fully offline once the model is cached; download only the first time
                    model = WhisperModel(name, device=device, compute_type=compute, local_files_only=True)
                except Exception:
                    model = WhisperModel(name, device=device, compute_type=compute)
                # Run once on silence: catches GPUs the CUDA build can't actually use at load time,
                # not on your first command.
                list(model.transcribe(np.zeros(16_000, dtype=np.float32), language="en")[0])
                return model, device
            except Exception as error:  # no CUDA, missing cuDNN, etc.
                last_error = error
        raise RuntimeError(f"Could not load Whisper model {config.STT_MODEL}: {last_error}")

    def transcribe(self, audio: np.ndarray) -> str:
        # A little silence on both ends helps Whisper with words cut right at the edge of the recording.
        audio = np.pad(audio.astype(np.float32), (4800, 4800))
        segments, _ = self.model.transcribe(
            audio, language="en", beam_size=1, condition_on_previous_text=False,
            initial_prompt=self.prompt, without_timestamps=True,
        )
        segments = list(segments)
        raw = " ".join(s.text.strip() for s in segments).strip()
        self.called = bool(_CALLED.match(raw))
        text = clean(raw)
        self.last_quality = quality(segments)
        return text


# Whole command slots only. Neither dictation, corrections nor approvals pass through these rules.
_APP_COMMAND = re.compile(r"(open|switch to|launch|focus|close) ([\w -]+)([.!]?)", re.I)
_NAMES = {s.casefold() for s in (*COMMON_APPS, "Google Chrome", "Edge", "VS Code", "Firefox")}
_RESERVED = {"stop", "stop speaking", "yes", "no", "go to sleep", "never mind", "mute the microphone"}


def parse_words(raw):
    result = {}
    for line in raw.splitlines():
        if not line.strip():
            continue
        source, _, target = (part.strip() for part in line.partition("="))
        source = source.casefold()
        if (not re.fullmatch(r"[\w -]{2,42}", source) or source in _RESERVED or source in result
                or target.casefold() not in _NAMES or re.search(r"\b(and|then|type|write|send|say)\b", source)):
            raise ValueError("Use a unique phrase = known app, e.g. Crow = Chrome")
        result[source] = target
    return result


MISHEARD = {"crow": "Chrome", "this cord": "Discord"}  # what Whisper makes of these names. No such apps exist.


def command_words(text, words):
    match = _APP_COMMAND.fullmatch(text)
    if match and (target := {**MISHEARD, **words}.get(match[2].casefold())):
        return f"{match[1]} {target}{match[3]}"
    return text


def app_phrase(text):
    return bool(_APP_COMMAND.fullmatch(text)) and len(text) <= 52


def suggestion(previous, correction):
    before = _APP_COMMAND.fullmatch(previous)
    after = re.fullmatch(r"(?:no,?|actually,?|i meant) ([\w -]+)[.!]?", correction, re.I)
    if before and after and before[2].casefold() not in _NAMES:
        line = f"{before[2]} = {after[1]}"
        try:
            parse_words(line)
        except ValueError:
            return None
        return line
