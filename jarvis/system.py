"""Computer controls: volume, media keys, window state, lock, screenshot, clock. What is the same on Windows and on a
Mac is here; system_windows.py and mac/system.py do the actual work."""
from __future__ import annotations

import datetime as dt
import subprocess  # noqa: F401  (tests replace system.subprocess.run)
import time

from .arrange import SNAP, SNAP_WORDS, _squash, just_opened, snap_area  # noqa: F401
from .plat import MAC
from .policy import Fail

if MAC:
    from .mac.system import (_media_session, get_volume, lock_screen, save_screenshot, set_volume,  # noqa: F401
                             snap_window, window_state)
else:
    from .system_windows import (_MONITORINFO, _media_session, get_volume, lock_screen, save_screenshot,  # noqa: F401
                                 set_volume, snap_window, window_state)


def media_control(action: str, app: str = "") -> str:
    """action: play, pause, next, previous or stop. Works for Spotify, YouTube in the browser, etc.
    app: only control that app's player. Play only counts once Windows reports that something is playing."""
    key = action.lower().replace(" ", "_")
    key = {"prev": "previous", "previous_track": "previous", "next_track": "next", "skip": "next", "resume": "play"}.get(key, key)
    if key not in ("play", "pause", "next", "previous", "stop"):
        return Fail(f"Error: unknown media action '{action}'. Use play, pause, next, previous or stop.")
    state = _media_session(key, app) if app else _media_session(key)
    if isinstance(state, Fail):
        return state
    if state == "none":
        if app:
            return Fail(f"{app} has nothing ready to play. Pick something in it first.")
        return Fail("Nothing is open that can play right now.")
    if state == "silent":
        return Fail(f"I pressed play{' in ' + app if app else ''}, but nothing started playing.")
    if state == "already":
        return "It's already playing." if key == "play" else "It's already paused."
    if state != "done":
        return Fail("The player didn't accept that.")
    return {"play": "Playing.", "pause": "Paused.", "stop": "Paused.", "next": "Skipped to the next track.",
            "previous": "Went back to the previous track."}[key]


def current_time() -> str:
    now = dt.datetime.now()
    return f"It's {now:%I:%M %p} on {now:%A, %d %B}.".replace(" 0", " ", 1)
