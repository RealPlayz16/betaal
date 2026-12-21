"""Smoke path for an unpacked build. Never start hotkeys, a mic or action routing."""
from pathlib import Path
import sys
import threading


def verify(root: Path):
    from . import tts
    from .interrupt import Listener
    for relative in ("VoiceWorker/VoiceWorker.exe", "models/pocket/model.safetensors",
                     "models/vosk-model-small-en-us-0.15/am/final.mdl"):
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
    if "torch" in sys.modules:
        raise RuntimeError("Unexpected torch import in desktop app")


def smoke():
    from .ui_settings import SettingsWindow
    from .ui_overlay import Overlay
    from .tts import ROOT
    settings, pill = SettingsWindow(), Overlay()
    verify(ROOT)
    settings.close()
    pill.close()
    return 0
