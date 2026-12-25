"""Betaal comes in two sizes, both from this one codebase. The installer puts edition.txt next to Betaal.exe; when
running from source, JARVIS_EDITION chooses (default medium).

  small   No AI: instant commands, timers, reminders, notes and confirmations. Speech on the processor and the
          Windows voice. For PCs without an NVIDIA card. Questions and other requests get a reply that they need Medium.
  medium  Today's Betaal: the local AI (qwen3-vl 4B), small.en speech and the Stuart voice.

A "large" edition with the large-v3-turbo speech model was tried and left out: on the speech check it understood
35/40 clear commands against 38/40 for small.en, with a bigger download. An unknown edition.txt means medium.
Only the edition's defaults differ: every safety check, confirmation and test is the same in both."""
import os
import sys
from pathlib import Path

from .plat import MAC, MAC_WORDS

NAMES = ("small", "medium")
TITLES = {"small": "Betaal Small", "medium": "Betaal Medium"}
# What each edition starts with. A saved choice in settings.json wins, except across an edition change (see below).
DEFAULTS = {
    "small": {"JARVIS_STT_MODEL": "small.en", "JARVIS_STT_DEVICE": "cpu", "JARVIS_TTS_NAME": "say" if MAC_WORDS else "sapi"},
    "medium": {"JARVIS_STT_MODEL": "small.en", "JARVIS_STT_DEVICE": "auto", "JARVIS_TTS_NAME": "pocket"},
}
# Choices that belong to an edition. When Betaal moves to another edition, these go back to the new edition's
# defaults; notes, reminders, routines and every other setting stay as they are.
OWN_KEYS = ("JARVIS_STT_MODEL", "JARVIS_STT_DEVICE", "JARVIS_TTS_NAME")
NEEDS_MEDIUM = ("That needs Betaal Medium, which has the local AI. This is Betaal Small: it does instant commands, "
                "like open Notepad, set the volume to 30, or remind me in 10 minutes. Say what can I say for the list.")


if MAC_WORDS:  # a Mac has only this size so far
    TITLES["small"] = "Betaal Small for Mac"
    NEEDS_MEDIUM = ("That needs the local AI, which Betaal for Mac doesn't have yet. It does instant commands, like "
                    "open Safari, set the volume to 30, or remind me in 10 minutes. Say what can I say for the list.")


def _app_folder() -> Path:
    return Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1]


def current() -> str:
    if MAC and MAC_WORDS:
        return "small"
    try:
        name = (_app_folder() / "edition.txt").read_text(encoding="ascii").strip().lower()
    except OSError:
        name = os.environ.get("JARVIS_EDITION", "medium").strip().lower()
    return name if name in NAMES else "medium"


def switched(saved: dict, name: str) -> dict:
    """The settings to save at start: after an edition change, the edition's own choices are dropped and everything
    else is kept. config.py applies the same rule in memory. Returns {} when nothing changes."""
    if saved.get("JARVIS_EDITION_SEEN", "medium") == name:
        return {} if "JARVIS_EDITION_SEEN" in saved else {"JARVIS_EDITION_SEEN": name}
    update = {key: None for key in OWN_KEYS if key in saved}
    update["JARVIS_EDITION_SEEN"] = name
    return update


class NoAI:
    """Betaal Small's stand-in for the AI: anything the instant commands don't cover gets the same clear reply,
    and nothing is ever done."""
    model = "none"

    def warm_up(self) -> None:
        pass

    def run(self, request, confirm=None, stopped=None, on_event=None):
        from .fastpath import Reply
        return Reply.of(NEEDS_MEDIUM, "blocked")
