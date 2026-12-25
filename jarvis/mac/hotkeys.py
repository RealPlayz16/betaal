"""The Talk and Stop shortcuts, working in every app. Uses the system's own hot key service, which only ever reports
these exact shortcuts, so it needs no permission and Betaal never sees other typing."""
from __future__ import annotations

import ctypes
import logging
import struct
import threading

log = logging.getLogger("jarvis.mac")

_carbon = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")
_MODIFIERS = {"ctrl": 1 << 12, "control": 1 << 12, "alt": 1 << 11, "option": 1 << 11, "shift": 1 << 9,
              "cmd": 1 << 8, "command": 1 << 8, "win": 1 << 8}
_KEYS = {
    "a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8, "v": 9, "b": 11, "q": 12, "w": 13, "e": 14,
    "r": 15, "y": 16, "t": 17, "1": 18, "2": 19, "3": 20, "4": 21, "6": 22, "5": 23, "9": 25, "7": 26, "8": 28, "0": 29,
    "o": 31, "u": 32, "i": 34, "p": 35, "l": 37, "j": 38, "k": 40, "n": 45, "m": 46, "enter": 36, "return": 36,
    "tab": 48, "space": 49, "backspace": 51, "delete": 51, "esc": 53, "escape": 53, "left": 123, "right": 124,
    "down": 125, "up": 126, "f1": 122, "f2": 120, "f3": 99, "f4": 118, "f5": 96, "f6": 97, "f7": 98, "f8": 100,
    "f9": 101, "f10": 109, "f11": 103, "f12": 111,
}


class _EventType(ctypes.Structure):
    _fields_ = [("kind", ctypes.c_uint32), ("number", ctypes.c_uint32)]


class _HotKeyID(ctypes.Structure):
    _fields_ = [("signature", ctypes.c_uint32), ("id", ctypes.c_uint32)]


_Handler = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
_carbon.GetApplicationEventTarget.restype = ctypes.c_void_p
_carbon.InstallEventHandler.argtypes = [ctypes.c_void_p, _Handler, ctypes.c_ulong, ctypes.POINTER(_EventType),
                                        ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
_carbon.RegisterEventHotKey.argtypes = [ctypes.c_uint32, ctypes.c_uint32, _HotKeyID, ctypes.c_void_p, ctypes.c_uint32,
                                        ctypes.POINTER(ctypes.c_void_p)]
_carbon.UnregisterEventHotKey.argtypes = [ctypes.c_void_p]
_carbon.GetEventParameter.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
                                      ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p]


def _four(code: str) -> int:
    return struct.unpack(">I", code.encode())[0]


def parse(keys: str) -> tuple[int, int]:
    """(key code, modifiers). ValueError for something this Mac has no key for, or a key without a modifier."""
    *modifiers, key = [part.strip().lower() for part in keys.split("+")]
    if key not in _KEYS or not modifiers or any(m not in _MODIFIERS for m in modifiers):
        raise ValueError(f"“{keys}” isn't a shortcut Betaal can use. Try one like ctrl+alt+j")
    mask = 0
    for m in modifiers:
        mask |= _MODIFIERS[m]
    return _KEYS[key], mask


_actions: dict = {}
_registered: list = []
_installed = None


@_Handler
def _pressed(_call, event, _data) -> int:
    try:
        which = _HotKeyID()
        _carbon.GetEventParameter(event, _four("----"), _four("hkid"), None, ctypes.sizeof(which), None,
                                  ctypes.byref(which))
        action = _actions.get(which.id)
        if action:  # not on the thread that draws the windows: Stop may wait a moment for the sound to end
            threading.Thread(target=action, daemon=True).start()
    except Exception:
        log.exception("hotkey failed")
    return 0


def add(keys: str, action) -> None:
    """Call on the main thread."""
    global _installed
    code, modifiers = parse(keys)
    target = _carbon.GetApplicationEventTarget()
    if _installed is None:
        kind = _EventType(_four("keyb"), 5)  # hot key pressed
        _installed = ctypes.c_void_p()
        _carbon.InstallEventHandler(target, _pressed, 1, ctypes.byref(kind), None, ctypes.byref(_installed))
    number, ref = len(_actions) + 1, ctypes.c_void_p()
    error = _carbon.RegisterEventHotKey(code, modifiers, _HotKeyID(_four("BTAL"), number), target, 0, ctypes.byref(ref))
    if error:
        raise OSError(f"Another app already uses {keys}")
    _actions[number] = action
    _registered.append(ref)


def remove_all() -> None:
    while _registered:
        _carbon.UnregisterEventHotKey(_registered.pop())
    _actions.clear()
