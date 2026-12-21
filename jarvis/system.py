"""Direct Windows controls: volume (Core Audio), media keys, window state, lock, screenshot, clock."""
from __future__ import annotations

import base64
import ctypes
import datetime as dt
import os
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
$s=(Await ($m::RequestAsync()) $m).GetCurrentSession()
if($null -eq $s){'none';exit}
$before=[string]$s.GetPlaybackInfo().PlaybackStatus
switch('ACTION'){
 'status'{"status $before";exit}
 'play'{if($before -eq 'Playing'){'already';exit};$ok=Await ($s.TryPlayAsync()) ([bool])}
 'pause'{if($before -ne 'Playing'){'already';exit};$ok=Await ($s.TryPauseAsync()) ([bool])}
 'stop'{if($before -ne 'Playing'){'already';exit};$ok=Await ($s.TryPauseAsync()) ([bool])}
 'next'{$ok=Await ($s.TrySkipNextAsync()) ([bool])}
 'previous'{$ok=Await ($s.TrySkipPreviousAsync()) ([bool])}
}
if($ok){'done'}else{'refused'}
"""


def _media_session(action: str) -> str:
    """One of: none, already, done, refused, "status Playing"."""
    encoded = base64.b64encode(_MEDIA_SCRIPT.replace("ACTION", action).encode("utf-16-le")).decode()
    out = subprocess.run(["powershell", "-NoProfile", "-EncodedCommand", encoded], capture_output=True, text=True,
                         timeout=12, creationflags=0x08000000).stdout.strip().splitlines()
    return out[-1].strip() if out else "refused"


def media_control(action: str) -> str:
    """action: play, pause, next, previous or stop. Works for Spotify, YouTube in the browser, etc."""
    key = action.lower().replace(" ", "_")
    key = {"prev": "previous", "previous_track": "previous", "next_track": "next", "skip": "next", "resume": "play"}.get(key, key)
    if key not in ("play", "pause", "next", "previous", "stop"):
        return Fail(f"Error: unknown media action '{action}'. Use play, pause, next, previous or stop.")
    state = _media_session(key)
    if state == "none":
        return Fail("Nothing is open that can play right now.")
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
