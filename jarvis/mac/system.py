"""Volume, music, window size and place, lock and screenshots on a Mac. Used through jarvis/system.py."""
from __future__ import annotations

import ctypes
import datetime as dt
import os
import re
import struct
import subprocess
import time
from pathlib import Path

from ..arrange import SNAP, SNAP_WORDS, _squash, just_opened, snap_area
from ..policy import BROWSERS, Fail
from . import desktop


def _osascript(script: str, timeout: float = 10) -> str:
    done = subprocess.run(["/usr/bin/osascript", "-e", script], capture_output=True, text=True, timeout=timeout)
    if done.returncode:
        raise OSError(done.stderr.strip())
    return done.stdout.strip()


# ---------- volume ----------
def get_volume() -> tuple[int, bool]:
    said = _osascript("get volume settings")
    level = re.search(r"output volume:(\d+)", said)
    if not level:
        raise LookupError
    return int(level[1]), "output muted:true" in said


def set_volume(level: int | None = None, change: int | None = None, mute: bool | None = None) -> str:
    """level: 0-100; change: +/- percentage points; mute: True/False."""
    try:
        now, _ = get_volume()
    except LookupError:  # a monitor over HDMI, for example
        return Fail("This speaker's volume can't be changed from the Mac, only on the speaker or screen itself.")
    if level is not None or change is not None:
        target = max(0, min(100, int(level) if level is not None else now + int(change)))
        _osascript(f"set volume output volume {target}")
        if target > 0 and mute is None:
            _osascript("set volume without output muted")
    if mute is not None:
        _osascript(f"set volume {'with' if mute else 'without'} output muted")
    now, muted = get_volume()
    return f"Volume is {now}%{' and muted' if muted else ''}."


# ---------- music ----------
# These two answer exactly what they are doing. Everything else (YouTube in a browser, for example) only gets the
# play/pause key of the keyboard. That is a toggle, so Betaal first looks at whether anything is making sound.
PLAYERS = {"spotify": "com.spotify.client", "music": "com.apple.Music", "applemusic": "com.apple.Music",
           "itunes": "com.apple.Music"}
_SHORT = {"com.spotify.client": "spotify", "com.apple.Music": "music"}
_NAMES = {"com.spotify.client": "Spotify", "com.apple.Music": "Music"}
_VERBS = {"play": "play", "pause": "pause", "stop": "pause", "next": "next track", "previous": "previous track"}
_last = {"what": "", "action": "", "at": -1e9}  # what Betaal itself last paused or played


class _Denied(Exception):
    pass


def _tell(player: str, what: str) -> str:
    try:
        # Long enough for the user to answer "Betaal wants to control Spotify" the first time.
        return _osascript(f'tell application id "{player}" to {what}', timeout=60)
    except subprocess.TimeoutExpired:
        raise _Denied(player) from None
    except OSError as error:
        if "-1743" in str(error):
            raise _Denied(player) from None
        return ""


def _playing(player: str) -> bool:
    return _tell(player, "get player state as string") == "playing"


def _key(code: int) -> None:
    from AppKit import NSEvent
    from Quartz import CGEventPost, kCGHIDEventTap
    for state in (0xA, 0xB):  # down, up
        event = NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(
            14, (0, 0), state << 8, 0, 0, None, 8, (code << 16) | (state << 8), -1)
        CGEventPost(kCGHIDEventTap, event.CGEvent())
        time.sleep(0.02)


_PLAY_KEY, _NEXT_KEY, _PREVIOUS_KEY = 16, 17, 18


class _Address(ctypes.Structure):
    _fields_ = [("selector", ctypes.c_uint32), ("scope", ctypes.c_uint32), ("element", ctypes.c_uint32)]


def _four(code: str) -> int:
    return struct.unpack(">I", code.encode())[0]


def _property(audio, thing: int, code: str) -> bytes:
    address, size = _Address(_four(code), _four("glob"), 0), ctypes.c_uint32(0)
    if audio.AudioObjectGetPropertyDataSize(thing, ctypes.byref(address), 0, None, ctypes.byref(size)):
        return b""
    data = ctypes.create_string_buffer(size.value)
    if audio.AudioObjectGetPropertyData(thing, ctypes.byref(address), 0, None, ctypes.byref(size), data):
        return b""
    return data.raw[:size.value]


def sound_is_playing() -> bool:
    """Is any program other than Betaal playing sound right now? (macOS 14.2 or newer; before that, always no.)"""
    audio = ctypes.CDLL("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")
    listed = _property(audio, 1, "prs#")
    for (thing,) in struct.iter_unpack("I", listed):
        pid, running = _property(audio, thing, "ppid"), _property(audio, thing, "piro")
        if len(pid) == 4 and struct.unpack("i", pid)[0] != os.getpid() and any(running):
            return True
    return False


def _wait(check, seconds: float) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.4)
    return False


def _media_session(action: str, app: str = "") -> str:
    """One of: none, already, done, silent (play was pressed but nothing plays), refused; or a Fail that says what to
    allow. With app, only that app's player is used, waiting for it to start: 25 s if Betaal just opened it."""
    try:
        state = _control(action, app)
    except _Denied as denied:
        name = _NAMES[denied.args[0]]
        return Fail(f"I'm not allowed to control {name} yet: open System Settings, then Privacy & Security, then "
                    f"Automation, and turn on {name} under Betaal")
    return state


def _control(action: str, app: str) -> str:
    if app:
        player = PLAYERS.get(_squash(app))
        fresh = time.monotonic() - just_opened.get(_squash(app), -1e9) < 30
        if player:
            if not _wait(lambda: desktop.running_app(_SHORT[player]) is not None, 25 if fresh else 1):
                return "none"
            return _use_player(player, action, patient=fresh)
        if desktop.running_app(_squash(app)) is None:
            return "none"
        return _use_key(action)
    running = [p for p in _NAMES if desktop.running_app(_SHORT[p]) is not None]
    if action == "play" and _last["action"] in ("pause", "stop") and time.monotonic() - _last["at"] < 3600:
        # "Pause", then "play": the same thing again, not whichever player happens to be open.
        if _last["what"] in running:
            return _use_player(_last["what"], action)
        if _last["what"] == "key":
            return _use_key(action)
    if on := next((p for p in running if _playing(p)), None):
        return _use_player(on, action)
    if action == "play":
        if sound_is_playing():
            return "already"
        if running:
            return _use_player(running[0], action)
        return _use_key(action) if _browser_open() else "none"
    if sound_is_playing():
        return _use_key(action)
    if action in ("pause", "stop"):
        return "already" if running or _browser_open() else "none"
    return _use_player(running[0], action) if running else "none"


def _browser_open() -> bool:
    return any(desktop.running_app(exe) is not None for exe in BROWSERS)


def _remember(what: str, action: str) -> None:
    _last.update(what=what, action=action, at=time.monotonic())


def _use_player(player: str, action: str, patient: bool = False) -> str:
    if action in ("play", "pause", "stop") and _playing(player) == (action == "play"):
        return "already"
    _tell(player, _VERBS[action])
    _remember(player, action)
    if action != "play":
        return "done"
    # A player that is still starting may miss the first "play", so ask again now and then.
    for _ in range(6 if patient else 2):
        if _wait(lambda: _playing(player), 4 if patient else 2):
            return "done"
        _tell(player, "play")
    return "silent"


def _use_key(action: str) -> str:
    if not desktop.can_control():
        return Fail(desktop.NEED_ACCESS)
    if action in ("pause", "stop") and _last["what"] == "key" and _last["action"] in ("pause", "stop") \
            and time.monotonic() - _last["at"] < 15:
        return "already"  # a browser keeps its sound open for a few seconds after a pause; a second press would play
    _key({"next": _NEXT_KEY, "previous": _PREVIOUS_KEY}.get(action, _PLAY_KEY))
    _remember("key", action)
    if action == "play":
        return "done" if _wait(sound_is_playing, 4) else "silent"
    return "done"


# ---------- windows ----------
_before: dict = {}  # window number -> its place before "maximize", for "restore"


def _front() -> tuple[int, str]:
    hwnd = desktop.fg_hwnd()
    return hwnd, desktop.window_text(hwnd) if hwnd else ""


def _close_to(a: tuple | None, b: tuple, slack: int = 16) -> bool:
    return a is not None and all(abs(x - y) <= slack for x, y in zip(a, b))


def window_state(state: str) -> str:
    """state: minimize, maximize or restore. Acts on the window in front. Maximize fills the screen without going into
    the full screen mode, which would move the window to a desktop of its own."""
    key = state.lower().replace("minimise", "minimize").replace("maximise", "maximize").removesuffix("d")
    if key not in ("minimize", "maximize", "restore"):
        return Fail(f"Error: unknown window state '{state}'. Use minimize, maximize or restore.")
    if not desktop.can_control():
        return Fail(desktop.NEED_ACCESS)
    hwnd, title = _front()
    now = desktop.frame(hwnd) if hwnd else None
    if now is None:
        return Fail("No window is in front to change.")
    if key == "minimize":
        desktop.set_minimized(hwnd)
        time.sleep(0.6)
        worked = desktop.is_minimized(hwnd)
    else:
        goal = desktop.screen_of(now, work=True) if key == "maximize" else _before.get(hwnd)
        if goal is None:
            return Fail("I haven't maximized that window, so there's nothing to restore.")
        if key == "maximize" and not _close_to(now, goal):
            _before[hwnd] = now
        desktop.set_frame(hwnd, goal)
        time.sleep(0.3)
        after = desktop.frame(hwnd)
        worked = _close_to(after, goal) or (after is not None and after != now)
        if key == "restore" and worked:
            _before.pop(hwnd, None)
    return f"{key.capitalize()}d '{title}'." if worked else Fail(f"That window wouldn't {key}.")


def snap_window(position: str) -> str:
    """Move the window in front to part of its screen (left, right, top left, center...) or to the next screen."""
    position = SNAP_WORDS.get(position.lower().strip(), position.lower().strip())
    if position not in SNAP and position != "next screen":
        return Fail(f"Error: unknown position '{position}'. Use left, right, top, bottom, a corner, center or next screen.")
    if not desktop.can_control():
        return Fail(desktop.NEED_ACCESS)
    hwnd, title = _front()
    now = desktop.frame(hwnd) if hwnd else None
    if now is None:
        return Fail("No window is in front to move.")
    goal = snap_area(position, desktop.screen_of(now, work=True), now, sorted(desktop.screens(work=True)))
    if goal is None:
        return Fail("There's only one screen." if position == "next screen" else "I couldn't work out where to put it.")
    desktop.set_frame(hwnd, goal)
    time.sleep(0.3)
    after = desktop.frame(hwnd)
    # Some apps have a smallest size, and then macOS keeps the window on the screen: one matching side is enough.
    across = after and (abs(after[0] - goal[0]) <= 16 or abs(after[2] - goal[2]) <= 16)
    down = after and (abs(after[1] - goal[1]) <= 16 or abs(after[3] - goal[3]) <= 16)
    if not (across and down):
        return Fail(f"'{title}' didn't move. Some windows can't be moved, such as ones in full screen.")
    where = "to the next screen" if position == "next screen" else \
        "to the center" if position == "center" else f"to the {position}"
    return f"Moved '{title}' {where}."


# ---------- lock and screenshot ----------
def lock_screen() -> str:
    login = ctypes.CDLL("/System/Library/PrivateFrameworks/login.framework/Versions/Current/login")
    login.SACLockScreenImmediate()
    return "Locked the screen."


def save_screenshot() -> str:
    from . import permissions
    if not permissions.can_see_screen():
        permissions.ask_to_see_screen()
        return Fail("I need your permission for screenshots: open System Settings, then Privacy & Security, then "
                    "Screen & System Audio Recording, turn on Betaal, and open Betaal again")
    folder = Path.home() / "Pictures" / "Screenshots"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = f"Betaal {dt.datetime.now():%Y-%m-%d %H%M%S}"
    paths = [folder / f"{stamp}{f' screen {i + 1}' if i else ''}.png" for i in range(len(desktop.screens(False)) or 1)]
    subprocess.run(["/usr/sbin/screencapture", "-x", *map(str, paths)], timeout=20, check=False)
    if not paths[0].is_file():
        return Fail("The screenshot couldn't be saved.")
    return f"Saved a screenshot to {paths[0]}"
