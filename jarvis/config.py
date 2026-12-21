"""All settings. Order of precedence: environment variable, then the Settings window
(%LOCALAPPDATA%\\Betaal\\settings.json), then the default here."""
import os
import sys
from pathlib import Path

from . import settings as _settings

_saved = _settings.load()


def _env(name: str, default: str) -> str:
    if name in os.environ:
        return os.environ[name]
    value = _saved.get(name)
    return default if value is None else str(value)


def _flag(name: str, default: bool = False) -> bool:
    return _env(name, "1" if default else "0").strip().lower() in {"1", "true", "yes", "on"}


# Hotkeys (syntax of the `keyboard` package)
TALK_HOTKEY = _env("JARVIS_TALK_HOTKEY", "ctrl+alt+j")
PANIC_HOTKEY = _env("JARVIS_PANIC_HOTKEY", "ctrl+alt+backspace")

# Wake word ("Hey Jarvis", openWakeWord on the CPU). Audio is checked in memory and never stored or sent.
PERSONAL_WORDS = _env("JARVIS_PERSONAL_WORDS", "")
FOLLOWUPS = _flag("JARVIS_FOLLOWUPS", True)
WAKE_WORD_ENABLED = _flag("JARVIS_WAKE_WORD", True)
WAKE_WORD_MODEL = _env("JARVIS_WAKE_WORD_MODEL", "hey_jarvis")
WAKE_WORD_THRESHOLD = float(_env("JARVIS_WAKE_WORD_THRESHOLD", "0.5"))

# Speech-to-text (faster-whisper). "auto" tries the GPU first and falls back to the CPU.
# Handle simple commands (open/switch/close app, volume, media, lock...) instantly, without the AI model.
FAST_PATH = _env("JARVIS_FAST_PATH", "1") not in ("0", "false", "False")
# Let other programs send commands with "Betaal.exe --command ...". Off: any program you run could control Betaal.
SCRIPTED_COMMANDS = _env("JARVIS_SCRIPTED_COMMANDS", "0") in ("1", "true", "True")
# Transcripts less certain than this (Whisper avg log-probability) get "Sorry, say that again?"
STT_MIN_LOGPROB = float(_env("JARVIS_STT_MIN_LOGPROB", "-0.8"))
# small.en: a 0.5 GB download. On evals/speech_filter.py it gets 37/40 clear commands (large-v3-turbo: 35/40)
# but catches less garbled audio (10/16, turbo 13/16). Turbo is 1.6 GB and can be picked in Settings.
STT_MODEL = _env("JARVIS_STT_MODEL", "small.en")
STT_DEVICE = _env("JARVIS_STT_DEVICE", "auto")
STT_GPU_COMPUTE = _env("JARVIS_STT_GPU_COMPUTE", "int8_float16")  # ~half the VRAM of float16, same accuracy in practice

# Microphone: "" = Windows default input, otherwise an exact, unique device name
MIC_DEVICE = _env("JARVIS_MIC_DEVICE", "")

# Microphone endpointing
VAD_AGGRESSIVENESS = int(_env("JARVIS_VAD_AGGRESSIVENESS", "2"))  # 0..3
END_SILENCE_MS = int(_env("JARVIS_END_SILENCE_MS", "800"))
NO_SPEECH_TIMEOUT_S = float(_env("JARVIS_NO_SPEECH_TIMEOUT_S", "6"))
MAX_UTTERANCE_S = float(_env("JARVIS_MAX_UTTERANCE_S", "20"))

# Local model via Ollama. Default sized for an 8 GB GPU shared with games/other apps:
# qwen3-vl:4b (~3.3 GB) = tools + vision + trained for GUI agent work. qwen3-vl:8b if you can spare ~7 GB.
# The "-instruct" tag answers directly; the plain tag is the "thinking" variant, which can spend
# minutes reasoning before each step on a 4B model.
OLLAMA_MODEL = _env("JARVIS_OLLAMA_MODEL", "qwen3-vl:4b-instruct")
OLLAMA_FALLBACK_MODELS = ["qwen3-vl:4b-instruct", "qwen3-vl:4b", "qwen3-vl:8b-instruct", "qwen3-vl:8b"]
# The packaged app brings its own small Ollama and runs it on its own port, apart from any Ollama on this PC.
BUNDLED_OLLAMA = Path(sys.executable).parent / "ollama" / "ollama.exe"
BUNDLED = getattr(sys, "frozen", False) and BUNDLED_OLLAMA.is_file()
OLLAMA_HOST = "http://127.0.0.1:11535" if BUNDLED else _env("OLLAMA_HOST", "http://127.0.0.1:11434")
OLLAMA_TIMEOUT_S = float(_env("JARVIS_OLLAMA_TIMEOUT_S", "90"))   # one model step; never hang forever
OLLAMA_NUM_PREDICT = int(_env("JARVIS_NUM_PREDICT", "1024"))      # cap per step, stops runaway generation
OLLAMA_NUM_CTX = int(_env("JARVIS_NUM_CTX", "12288"))  # Ollama's default is too small for screen dumps; more = more VRAM
OLLAMA_KEEP_ALIVE = _env("JARVIS_KEEP_ALIVE", "10m")    # unload after 10 idle minutes to give the GPU back
OLLAMA_THINK = _flag("JARVIS_THINK")                    # thinking is slower; enable for harder tasks

# How the model gives click coordinates on screenshots: "pixels" or "norm1000" (0-1000 grid).
# Qwen3-VL is trained on a 0-1000 grid.
_default_coords = "norm1000" if "qwen3" in OLLAMA_MODEL else "pixels"
COORDINATES = _env("JARVIS_COORDINATES", _default_coords)
# Longest screenshot edge sent to the model. Local models are faster with smaller images.
SCREENSHOT_MAX_EDGE = int(_env("JARVIS_SCREENSHOT_MAX_EDGE", "1280"))

MAX_AGENT_STEPS = int(_env("JARVIS_MAX_STEPS", "25"))
CONVERSATION_IDLE_RESET_S = float(_env("JARVIS_IDLE_RESET_S", "120"))  # forget the conversation after 2 idle minutes

# Voice output
TTS_RATE = int(_env("JARVIS_TTS_RATE", "190"))
TTS_ENABLED = _flag("JARVIS_VOICE", True)
TTS_NAME = _env("JARVIS_TTS_NAME", "pocket")
TTS_MODE = _env("JARVIS_TTS_MODE", "Normal") if TTS_ENABLED else "Silent"
TTS_SPEED = float(_env("JARVIS_TTS_SPEED", "1"))
