"""Smoke path for an unpacked build. Never start hotkeys, a mic or action routing."""
from pathlib import Path
import sys
import threading


def verify(root: Path):
    from . import config, tts
    from .interrupt import Listener
    from .plat import MAC
    if (root / "edition.txt").is_file() and config.EDITION != (root / "edition.txt").read_text().strip():
        raise RuntimeError("edition.txt was not read")
    parts = ["models/vosk-model-small-en-us-0.15/am/final.mdl"]
    if config.EDITION != "small":
        parts += ["VoiceWorker/VoiceWorker.exe", "models/pocket/model.safetensors", "ollama/ollama.exe"]
    if MAC:  # everything that talks to macOS loads from the build too
        from .mac import apps, desktop, hotkeys, install, permissions, session, system, ui_permissions, window  # noqa: F401
        desktop.top_windows(), system.get_volume(), system.sound_is_playing(), permissions.microphone()
    for relative in parts:
        if not (root / relative).is_file():
            raise FileNotFoundError(relative)
    listener = Listener(root / "models", lambda *_: None, lambda: "")
    listener.close()
    render = tts.Renderer()
    try:
        for name in tts.NAMES:
            if not sum(len(c) for c in render(name, "Ready.", 1, threading.Event())):
                raise RuntimeError("Empty speech")
    finally:
        render.close()
    wake_words()
    if "torch" in sys.modules:
        raise RuntimeError("Unexpected torch import in desktop app")


def wake_words():
    """Both wake phrases load from the build, each its own model, and stay quiet on silence."""
    import numpy as np
    from . import config, wake
    before = config.WAKE_WORD_MODEL
    try:
        for name in ("hey_betaal", "hey_jarvis"):
            config.WAKE_WORD_MODEL = name
            detector = wake.WakeWord()
            if list(detector._model.models) != [name]:
                raise RuntimeError(f"Wake word {name} loaded {list(detector._model.models)}")
            if any(detector.feed(np.zeros(480, np.int16)) for _ in range(20)):
                raise RuntimeError(f"Wake word {name} fired on silence")
    finally:
        config.WAKE_WORD_MODEL = before


def smoke():
    from .ui_settings import SettingsWindow
    from .ui_overlay import Overlay
    from .tts import ROOT
    settings, pill = SettingsWindow(), Overlay()
    verify(ROOT)
    settings.close()
    pill.close()
    return 0
