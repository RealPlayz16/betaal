"""Direct Windows controls: volume (Core Audio), media keys, window state, lock, screenshot, clock."""
from __future__ import annotations

import base64
import ctypes
import datetime as dt
import os
import re
import subprocess
import time
from ctypes import HRESULT, POINTER, c_float, c_uint, c_void_p
from ctypes.wintypes import BOOL, DWORD
from pathlib import Path

import comtypes
from comtypes import COMMETHOD, GUID, IUnknown

from .policy import Fail

_user32 = ctypes.windll.user32


class IAudioEndpointVolume(IUnknown):
    _iid_ = GUID("{5CDF2C82-841E-4546-9722-0CF74078229A}")
    _methods_ = [
        COMMETHOD([], HRESULT, "RegisterControlChangeNotify", (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "UnregisterControlChangeNotify", (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "GetChannelCount", (["out"], POINTER(c_uint))),
        COMMETHOD([], HRESULT, "SetMasterVolumeLevel", (["in"], c_float), (["in"], POINTER(GUID))),
        COMMETHOD([], HRESULT, "SetMasterVolumeLevelScalar", (["in"], c_float), (["in"], POINTER(GUID))),
        COMMETHOD([], HRESULT, "GetMasterVolumeLevel", (["out"], POINTER(c_float))),
        COMMETHOD([], HRESULT, "GetMasterVolumeLevelScalar", (["out"], POINTER(c_float))),
        COMMETHOD([], HRESULT, "SetChannelVolumeLevel", (["in"], c_uint), (["in"], c_float), (["in"], POINTER(GUID))),
        COMMETHOD([], HRESULT, "SetChannelVolumeLevelScalar", (["in"], c_uint), (["in"], c_float),
                  (["in"], POINTER(GUID))),
        COMMETHOD([], HRESULT, "GetChannelVolumeLevel", (["in"], c_uint), (["out"], POINTER(c_float))),
        COMMETHOD([], HRESULT, "GetChannelVolumeLevelScalar", (["in"], c_uint), (["out"], POINTER(c_float))),
        COMMETHOD([], HRESULT, "SetMute", (["in"], BOOL), (["in"], POINTER(GUID))),
        COMMETHOD([], HRESULT, "GetMute", (["out"], POINTER(BOOL))),
    ]


class IMMDevice(IUnknown):
    _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
    _methods_ = [
        COMMETHOD([], HRESULT, "Activate", (["in"], POINTER(GUID)), (["in"], DWORD), (["in"], c_void_p),
                  (["out"], POINTER(POINTER(IUnknown)))),
    ]


class IMMDeviceEnumerator(IUnknown):
    _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
    _methods_ = [
        COMMETHOD([], HRESULT, "EnumAudioEndpoints", (["in"], DWORD), (["in"], DWORD), (["out"], POINTER(c_void_p))),
        COMMETHOD([], HRESULT, "GetDefaultAudioEndpoint", (["in"], DWORD), (["in"], DWORD),
                  (["out"], POINTER(POINTER(IMMDevice)))),
    ]


_CLSID_ENUMERATOR = GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}")


def _endpoint() -> IAudioEndpointVolume:
    try:
        comtypes.CoInitialize()
    except OSError:
        pass
    enum = comtypes.CoCreateInstance(_CLSID_ENUMERATOR, IMMDeviceEnumerator, comtypes.CLSCTX_ALL)
    device = enum.GetDefaultAudioEndpoint(0, 1)  # render, multimedia
    unk = device.Activate(ctypes.byref(IAudioEndpointVolume._iid_), comtypes.CLSCTX_ALL, None)
    return unk.QueryInterface(IAudioEndpointVolume)


def get_volume() -> tuple[int, bool]:
    ep = _endpoint()
    return round(ep.GetMasterVolumeLevelScalar() * 100), bool(ep.GetMute())


def set_volume(level: int | None = None, change: int | None = None, mute: bool | None = None) -> str:
    """level: 0-100; change: +/- percentage points; mute: True/False."""
    ep = _endpoint()
    now = round(ep.GetMasterVolumeLevelScalar() * 100)
    if level is not None or change is not None:
        target = int(level) if level is not None else now + int(change)
        target = max(0, min(100, target))
        ep.SetMasterVolumeLevelScalar(target / 100, None)
        if target > 0 and mute is None:
            ep.SetMute(False, None)
    if mute is not None:
        ep.SetMute(bool(mute), None)
    vol, muted = get_volume()
    return f"Volume is {vol}%{' and muted' if muted else ''}."


# Ask Windows' media session for an exact state. The media key is only a toggle, so "pause" could start playback.
_MEDIA_SCRIPT = """
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$as=([System.WindowsRuntimeSystemExtensions].GetMethods()|?{$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'})[0]
function Await($op,$type){$t=$as.MakeGenericMethod($type).Invoke($null,@($op));if(-not $t.Wait(4000)){throw 'timeout'};$t.Result}
$m=[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media.Control,ContentType=WindowsRuntime]
$mgr=Await ($m::RequestAsync()) $m
$s=$null
for($i=0;$i -lt WAITS;$i++){
 if('APP'){$s=$mgr.GetSessions()|?{($_.SourceAppUserModelId -replace '[^a-zA-Z0-9]','') -like '*APP*'}|select -First 1}else{$s=$mgr.GetCurrentSession()}
 if($null -ne $s){break};Start-Sleep -Milliseconds 500
}
if($null -eq $s){'none';exit}
$before=[string]$s.GetPlaybackInfo().PlaybackStatus
switch('ACTION'){
 'status'{"status $before";exit}
 'play'{if($before -eq 'Playing'){'already';exit};$ok=Await ($s.TryPlayAsync()) ([bool])
  if($ok){for($i=0;$i -lt 10;$i++){Start-Sleep -Milliseconds 400;if([string]$s.GetPlaybackInfo().PlaybackStatus -eq 'Playing'){'done';exit}};'silent';exit}}
 'pause'{if($before -ne 'Playing'){'already';exit};$ok=Await ($s.TryPauseAsync()) ([bool])}
 'stop'{if($before -ne 'Playing'){'already';exit};$ok=Await ($s.TryPauseAsync()) ([bool])}
 'next'{$ok=Await ($s.TrySkipNextAsync()) ([bool])}
 'previous'{$ok=Await ($s.TrySkipPreviousAsync()) ([bool])}
}
if($ok){'done'}else{'refused'}
"""


def _squash(app: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (app or "").lower())


# When an app was started (by name, squashed), so play can wait longer for a player that is still loading.
just_opened: dict[str, float] = {}


def _media_session(action: str, app: str = "") -> str:
    """One of: none, already, done, silent (play was accepted but nothing plays), refused, "status Playing".
    With app, only that app's player is used, waiting for it to appear: up to 8 s, or 25 s if Betaal started the
    app in the last half minute (Spotify can take that long the first time)."""
    fresh = app and time.monotonic() - just_opened.get(_squash(app), -1e9) < 30
    waits = "50" if fresh else "16" if app else "1"
    script = _MEDIA_SCRIPT.replace("ACTION", action).replace("APP", _squash(app)).replace("WAITS", waits)
    encoded = base64.b64encode(script.encode("utf-16-le")).decode()
    out = subprocess.run(["powershell", "-NoProfile", "-EncodedCommand", encoded], capture_output=True, text=True,
                         timeout=45, creationflags=0x08000000).stdout.strip().splitlines()
    return out[-1].strip() if out else "refused"


def media_control(action: str, app: str = "") -> str:
    """action: play, pause, next, previous or stop. Works for Spotify, YouTube in the browser, etc.
    app: only control that app's player. Play only counts once Windows reports that something is playing."""
    key = action.lower().replace(" ", "_")
    key = {"prev": "previous", "previous_track": "previous", "next_track": "next", "skip": "next", "resume": "play"}.get(key, key)
    if key not in ("play", "pause", "next", "previous", "stop"):
        return Fail(f"Error: unknown media action '{action}'. Use play, pause, next, previous or stop.")
    state = _media_session(key, app) if app else _media_session(key)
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


def window_state(state: str) -> str:
    """state: minimize, maximize or restore. Acts on the window in front."""
    key = state.lower().replace("minimise", "minimize").replace("maximise", "maximize").removesuffix("d")
    show = {"minimize": 6, "maximize": 3, "restore": 9}.get(key)
    if show is None:
        return Fail(f"Error: unknown window state '{state}'. Use minimize, maximize or restore.")
    hwnd = _user32.GetForegroundWindow()
    buf = ctypes.create_unicode_buffer(512)
    _user32.GetWindowTextW(hwnd, buf, 512)
    if not hwnd or not buf.value or buf.value == "Program Manager":
        return Fail("No window is in front to change.")
    _user32.ShowWindow(hwnd, show)
    time.sleep(0.3)
    worked = {"minimize": _user32.IsIconic(hwnd), "maximize": _user32.IsZoomed(hwnd),
              "restore": not _user32.IsIconic(hwnd) and not _user32.IsZoomed(hwnd)}[key]
    return f"{key.capitalize()}d '{buf.value}'." if worked else Fail(f"That window wouldn't {key}.")


def lock_screen() -> str:
    _user32.LockWorkStation()
    return "Locked the screen."


def save_screenshot() -> str:
    from PIL import ImageGrab
    folder = Path(os.path.expanduser("~")) / "Pictures" / "Screenshots"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"Betaal {dt.datetime.now():%Y-%m-%d %H%M%S}.png"
    ImageGrab.grab(all_screens=True).save(path)
    return f"Saved a screenshot to {path}"


def current_time() -> str:
    now = dt.datetime.now()
    return f"It's {now:%I:%M %p} on {now:%A, %d %B}.".replace(" 0", " ", 1)


# ---------- arranging windows ----------
# Part of the screen as (left, top, width, height), in fractions of the monitor's work area (without the taskbar).
SNAP = {"left": (0, 0, .5, 1), "right": (.5, 0, .5, 1), "top": (0, 0, 1, .5), "bottom": (0, .5, 1, .5),
        "top left": (0, 0, .5, .5), "top right": (.5, 0, .5, .5), "bottom left": (0, .5, .5, .5),
        "bottom right": (.5, .5, .5, .5), "center": (.15, .1, .7, .8)}
SNAP_WORDS = {"upper left": "top left", "upper right": "top right", "lower left": "bottom left",
              "lower right": "bottom right", "middle": "center", "centre": "center", "left half": "left",
              "right half": "right", "top half": "top", "bottom half": "bottom", "other screen": "next screen",
              "other monitor": "next screen", "next monitor": "next screen", "second screen": "next screen",
              "second monitor": "next screen", "other display": "next screen", "next display": "next screen"}


def snap_area(position: str, work: tuple, window: tuple, monitors: list) -> tuple | None:
    """Where the window should go, as (left, top, right, bottom); None if it can't. Pure, so it's easy to test.
    work: the current monitor's work area; window: the window's current rectangle; monitors: all work areas."""
    position = SNAP_WORDS.get(position, position)
    if position == "next screen":
        if len(monitors) < 2:
            return None
        nxt = monitors[(monitors.index(work) + 1) % len(monitors)] if work in monitors else monitors[0]
        fx = (window[0] - work[0]) / max(1, work[2] - work[0])
        fy = (window[1] - work[1]) / max(1, work[3] - work[1])
        w = min(window[2] - window[0], nxt[2] - nxt[0])
        h = min(window[3] - window[1], nxt[3] - nxt[1])
        left = min(nxt[0] + round(fx * (nxt[2] - nxt[0])), nxt[2] - w)
        top = min(nxt[1] + round(fy * (nxt[3] - nxt[1])), nxt[3] - h)
        return left, top, left + w, top + h
    if position not in SNAP:
        return None
    fx, fy, fw, fh = SNAP[position]
    width, height = work[2] - work[0], work[3] - work[1]
    left, top = work[0] + round(fx * width), work[1] + round(fy * height)
    return left, top, left + round(fw * width), top + round(fh * height)


class _RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", DWORD), ("rcMonitor", _RECT), ("rcWork", _RECT), ("dwFlags", DWORD)]


def _work_areas() -> list[tuple]:
    areas = []

    @ctypes.WINFUNCTYPE(BOOL, c_void_p, c_void_p, POINTER(_RECT), c_void_p)
    def each(monitor, _dc, _rect, _data):
        info = _MONITORINFO(cbSize=ctypes.sizeof(_MONITORINFO))
        if _user32.GetMonitorInfoW(c_void_p(monitor), ctypes.byref(info)):
            r = info.rcWork
            areas.append((r.left, r.top, r.right, r.bottom))
        return True
    _user32.EnumDisplayMonitors(None, None, each, None)
    return sorted(areas)


def _frame(hwnd) -> tuple:
    """The visible frame. Windows 10 and 11 add invisible resize borders around GetWindowRect."""
    r = _RECT()
    if ctypes.windll.dwmapi.DwmGetWindowAttribute(c_void_p(hwnd), 9, ctypes.byref(r), ctypes.sizeof(r)) != 0:
        _user32.GetWindowRect(c_void_p(hwnd), ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def snap_window(position: str) -> str:
    """Move the window in front to part of its screen (left, right, top left, center...) or to the next screen."""
    position = SNAP_WORDS.get(position.lower().strip(), position.lower().strip())
    if position not in SNAP and position != "next screen":
        return Fail(f"Error: unknown position '{position}'. Use left, right, top, bottom, a corner, center or next screen.")
    hwnd = _user32.GetForegroundWindow()
    buf = ctypes.create_unicode_buffer(512)
    _user32.GetWindowTextW(hwnd, buf, 512)
    if not hwnd or not buf.value or buf.value == "Program Manager":
        return Fail("No window is in front to move.")
    if _user32.IsZoomed(hwnd) or _user32.IsIconic(hwnd):
        _user32.ShowWindow(hwnd, 9)  # restore first, or Windows ignores the new size
        time.sleep(0.2)
    frame = _frame(hwnd)
    monitor = _user32.MonitorFromWindow(c_void_p(hwnd), 2)
    info = _MONITORINFO(cbSize=ctypes.sizeof(_MONITORINFO))
    _user32.GetMonitorInfoW(c_void_p(monitor), ctypes.byref(info))
    work = (info.rcWork.left, info.rcWork.top, info.rcWork.right, info.rcWork.bottom)
    goal = snap_area(position, work, frame, _work_areas())
    if goal is None:
        return Fail("There's only one screen." if position == "next screen" else "I couldn't work out where to put it.")
    outer = _RECT()
    _user32.GetWindowRect(c_void_p(hwnd), ctypes.byref(outer))
    border = (frame[0] - outer.left, frame[1] - outer.top, outer.right - frame[2], outer.bottom - frame[3])
    _user32.SetWindowPos(c_void_p(hwnd), None, goal[0] - border[0], goal[1] - border[1],
                         goal[2] - goal[0] + border[0] + border[2], goal[3] - goal[1] + border[1] + border[3],
                         0x0014)  # SWP_NOZORDER | SWP_NOACTIVATE
    time.sleep(0.25)
    now = _frame(hwnd)
    # Some apps have a minimum size, so only the position is checked strictly.
    if abs(now[0] - goal[0]) > 16 or abs(now[1] - goal[1]) > 16:
        return Fail(f"'{buf.value}' didn't move. Some windows can't be moved, such as ones run as administrator.")
    where = "to the next screen" if position == "next screen" else \
        "to the center" if position == "center" else f"to the {position}"
    return f"Moved '{buf.value}' {where}."

