"""Which computer this is, and the words for it. Everything that differs on a Mac hangs off these few names; the code
that talks to macOS itself is in jarvis/mac."""
import os
import sys
from pathlib import Path

MAC = sys.platform == "darwin"
# The shared safety tests use Windows app names (Notepad, File Explorer). They set this so that they also run on a Mac;
# tests/test_mac.py checks the Mac names.
MAC_WORDS = MAC and os.environ.get("BETAAL_TEST_WINDOWS_WORDS") != "1"

COMPUTER = "Mac" if MAC_WORDS else "PC"
SYSTEM = "macOS" if MAC_WORDS else "Windows"
TRAY = "menu bar" if MAC_WORDS else "tray"
SYSTEM_VOICE = "say" if MAC_WORDS else "sapi"  # see tts.py


def data_dir() -> Path:
    """Settings, notes, the log and the speech model."""
    if MAC:
        return Path.home() / "Library" / "Application Support" / "Betaal"
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Betaal"


def keys_text(keys: str) -> str:
    """A shortcut the way this computer's keyboard names it: Ctrl+Alt+J, or Control+Option+J on a Mac."""
    if not MAC_WORDS:
        return keys.title()
    names = {"ctrl": "Control", "alt": "Option", "win": "Command", "cmd": "Command", "backspace": "Delete"}
    return "+".join(names.get(k.strip().lower(), k.strip().title()) for k in keys.split("+"))


def open_path(path) -> None:
    """Open a folder or file the way a double-click would."""
    if MAC:
        import subprocess
        subprocess.Popen(["/usr/bin/open", str(path)])
    else:
        os.startfile(path)
