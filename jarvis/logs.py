"""Logging to %LOCALAPPDATA%\\Betaal\\betaal.log (rotating), plus the console when there is one."""
import copy
import logging
import os
import sys
import time
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Betaal"
LOG_FILE = LOG_DIR / "betaal.log"


_debug_until = 0.0
# Messages with nothing from the user in them. Anything else is hidden.
FIXED = {"wake word heard", "startup failed", "microphone unavailable", "listing models failed",
         "Ollama was not running; started it", "unclear speech, asking again instead of acting",
         "a typed request was stopped before it started", "Interrupt recognizer unavailable",
         "Interrupt listener failed", "Voice unavailable, using Windows speech", "Speech output failed"}
FIXED.add("only the name so far, still listening")
HEARING = "speech %.1f s, level %.3f, confidence %.2f"  # numbers only, never the words


def debug_for(seconds: float = 600) -> None:
    global _debug_until
    _debug_until = time.monotonic() + max(0, min(seconds, 600))


def debugging() -> bool:
    return time.monotonic() < _debug_until


class PrivateFormatter(logging.Formatter):
    def format(self, record):
        # Even exception chains and messages from third-party libraries may contain input. Our own fixed
        # sentences can't, so they stay, and so does where an error happened: without those, no fault is traceable.
        if not debugging():
            fixed = (record.name or "").startswith("jarvis") and not record.args and record.msg in FIXED
            if record.msg == HEARING and all(isinstance(a, float) for a in record.args):
                fixed, record = True, logging.makeLogRecord({**record.__dict__, "msg": record.getMessage(), "args": ()})
            text = record.msg if fixed else f"{record.funcName} (details hidden)"
            if record.exc_info and record.exc_info[0]:
                kind, _, tb = record.exc_info
                where = [f"{Path(f.filename).name}:{f.lineno}" for f in traceback.extract_tb(tb)[-4:]]
                text += f" [{kind.__name__} at {' > '.join(where)}]"
            record = copy.copy(record)
            record.msg, record.args = text, ()
            record.exc_info = record.exc_text = record.stack_info = None
        return super().format(record)


def setup(console: bool = True, level: int = logging.INFO) -> Path:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    root.setLevel(level)
    for handler in list(root.handlers):
        root.removeHandler(handler)
    file_handler = RotatingFileHandler(LOG_FILE, maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    file_handler.setFormatter(PrivateFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root.addHandler(file_handler)
    if console and sys.stderr is not None:
        stream = logging.StreamHandler(sys.stderr)
        stream.setLevel(logging.WARNING)
        stream.setFormatter(PrivateFormatter("%(levelname)s %(name)s: %(message)s"))
        root.addHandler(stream)
    for noisy in ("httpx", "httpcore", "comtypes", "faster_whisper", "huggingface_hub"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    return LOG_FILE
