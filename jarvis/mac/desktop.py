"""Windows, apps, keys and clicks on a Mac: the counterparts of the few functions in tools.py that touch the real desktop.

Titles, focus, closing and clicking go through the Accessibility interface, which the user has to allow once. Without
it, apps can still be opened and brought to the front, and everything else says which permission is missing.
All positions are in points with the origin at the top left of the main screen, as Accessibility gives them."""
from __future__ import annotations

import ctypes
import logging
import os
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import objc
from AppKit import NSRunningApplication, NSScreen, NSWorkspace
from ApplicationServices import (
    AXIsProcessTrusted, AXUIElementCopyAttributeValue, AXUIElementCopyElementAtPosition, AXUIElementCreateApplication,
    AXUIElementCreateSystemWide, AXUIElementPerformAction, AXUIElementSetAttributeValue,
    AXUIElementSetMessagingTimeout, AXValueCreate, AXValueGetValue, kAXValueCGPointType, kAXValueCGSizeType,
)
from Foundation import NSURL
from Quartz import (
    CGEventCreateKeyboardEvent, CGEventCreateMouseEvent, CGEventKeyboardSetUnicodeString, CGEventPost, CGEventSetFlags,
    CGEventSetIntegerValueField, CGWindowListCopyWindowInfo, kCGEventFlagMaskCommand, kCGEventFlagMaskShift,
    kCGEventLeftMouseDown, kCGEventLeftMouseUp, kCGEventMouseMoved, kCGEventRightMouseDown, kCGEventRightMouseUp,
    kCGHIDEventTap, kCGMouseButtonLeft, kCGMouseButtonRight, kCGMouseEventClickState, kCGNullWindowID,
    kCGWindowListExcludeDesktopElements, kCGWindowListOptionIncludingWindow, kCGWindowListOptionOnScreenOnly,
)

from . import apps

log = logging.getLogger("jarvis.mac")

NEED_ACCESS = ("I need your permission for that: open System Settings, then Privacy & Security, then Accessibility, "
               "and turn on Betaal")
AX_TIMEOUT_S = 1.0  # an app that hangs must not hang Betaal


def can_control() -> bool:
    return bool(AXIsProcessTrusted())


# ----- Accessibility helpers -----
def _get(element, attribute: str):
    if element is None:
        return None
    error, value = AXUIElementCopyAttributeValue(element, attribute, None)
    return value if error == 0 else None


def _set(element, attribute: str, value) -> bool:
    return element is not None and AXUIElementSetAttributeValue(element, attribute, value) == 0


def _press(element, action: str = "AXPress") -> bool:
    return element is not None and AXUIElementPerformAction(element, action) == 0


def _app(pid: int):
    element = AXUIElementCreateApplication(pid)
    AXUIElementSetMessagingTimeout(element, AX_TIMEOUT_S)
    return element


_ax = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
_ax._AXUIElementGetWindow.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
_ax._AXUIElementGetWindow.restype = ctypes.c_int32


def _window_id(element) -> int:
    """The window server's number for a window. The same number is used by CGWindowList."""
    number = ctypes.c_uint32(0)
    if element is None or _ax._AXUIElementGetWindow(objc.pyobjc_id(element), ctypes.byref(number)) != 0:
        return 0
    return int(number.value)


# ----- windows -----
_elements: dict = {}  # window number -> Accessibility element


def _listed(option: int, window: int = kCGNullWindowID) -> list:
    """The window server's list, front to back. It needs no permission, but has no titles."""
    return list(CGWindowListCopyWindowInfo(option, window) or [])


def _on_screen() -> list[tuple[int, int]]:
    """(window number, pid) of normal windows, front to back."""
    found = []
    for info in _listed(kCGWindowListOptionOnScreenOnly | kCGWindowListExcludeDesktopElements):
        bounds = info.get("kCGWindowBounds") or {}
        if info.get("kCGWindowLayer") == 0 and bounds.get("Width", 0) > 60 and bounds.get("Height", 0) > 60 \
                and info.get("kCGWindowAlpha", 1) > 0:
            found.append((int(info["kCGWindowNumber"]), int(info["kCGWindowOwnerPID"])))
    return found


def _app_windows_ax(pid: int) -> list[int]:
    """An app's real windows on this desktop, including minimized ones."""
    found = []
    for element in _get(_app(pid), "AXWindows") or []:
        number = _window_id(element)
        subrole = _get(element, "AXSubrole")
        if number and (subrole == "AXStandardWindow" or (subrole == "AXDialog" and _get(element, "AXTitle"))):
            _elements[number] = element
            found.append(number)
    return found


def _running(pid: int):
    return NSRunningApplication.runningApplicationWithProcessIdentifier_(pid) if pid else None


def _bundle_name(app) -> str:
    url = app.bundleURL() if app is not None else None
    return Path(str(url.path())).stem if url is not None else str(app.localizedName() or "") if app is not None else ""


def fg_hwnd() -> int:
    """The window in front, or 0. On a Mac the app in front may have no window at all."""
    with objc.autorelease_pool():
        front = NSWorkspace.sharedWorkspace().frontmostApplication()
        pid = int(front.processIdentifier()) if front is not None else 0
        if not pid:
            return 0
        if can_control() and pid != os.getpid():
            app = _app(pid)
            for attribute in ("AXFocusedWindow", "AXMainWindow"):
                element = _get(app, attribute)
                number = _window_id(element)
                if number:
                    _elements[number] = element
                    return number
        return next((number for number, owner in _on_screen() if owner == pid), 0)


def window_pid(hwnd: int) -> int:
    """0 once the window is gone."""
    with objc.autorelease_pool():
        for info in _listed(kCGWindowListOptionIncludingWindow, hwnd):
            if int(info["kCGWindowNumber"]) == hwnd:
                return int(info["kCGWindowOwnerPID"])
        _elements.pop(hwnd, None)
        return 0


def window_exe(hwnd: int) -> str:
    with objc.autorelease_pool():
        app = _running(window_pid(hwnd))
        return apps.short_name(str(app.bundleIdentifier() or ""), _bundle_name(app)) if app is not None else ""


def _element(hwnd: int):
    if hwnd not in _elements and can_control():
        pid = window_pid(hwnd)
        if pid and pid != os.getpid():
            _app_windows_ax(pid)
    return _elements.get(hwnd)


def window_text(hwnd: int) -> str:
    """The title. The app's name when the window has none, or when Betaal may not read titles."""
    with objc.autorelease_pool():
        title = str(_get(_element(hwnd), "AXTitle") or "").strip()
        return title or _bundle_name(_running(window_pid(hwnd)))


def is_minimized(hwnd: int) -> bool:
    with objc.autorelease_pool():
        return bool(_get(_element(hwnd), "AXMinimized"))


def top_windows() -> list[tuple[int, str]]:
    """What Mission Control would show plus minimized windows, front to back, without Betaal's own."""
    with objc.autorelease_pool():
        me = os.getpid()
        order = [number for number, pid in _on_screen() if pid != me]
        if not can_control():
            regular = {int(a.processIdentifier()) for a in _regular_apps()}
            return [(n, window_text(n)) for n, pid in _on_screen() if pid in regular and pid != me]
        found = [n for a in _regular_apps() if int(a.processIdentifier()) != me
                 for n in _app_windows_ax(int(a.processIdentifier()))]
        found.sort(key=lambda n: order.index(n) if n in order else len(order))
        return [(n, window_text(n)) for n in found]


def _regular_apps() -> list:
    """Apps with a Dock icon."""
    return [a for a in NSWorkspace.sharedWorkspace().runningApplications() if a.activationPolicy() == 0]


def running_app(exe: str):
    """The running app with this short name, or None."""
    with objc.autorelease_pool():
        return next((a for a in _regular_apps()
                     if apps.short_name(str(a.bundleIdentifier() or ""), _bundle_name(a)) == exe), None)


def bring_to_front(hwnd: int) -> None:
    with objc.autorelease_pool():
        pid = window_pid(hwnd)
        app = _running(pid)
        if app is None:
            return
        element = _element(hwnd)
        if element is not None:
            if _get(element, "AXMinimized"):
                _set(element, "AXMinimized", False)
            _set(element, "AXMain", True)
            _press(element, "AXRaise")
            _set(_app(pid), "AXFrontmost", True)
            for _ in range(4):
                if fg_hwnd() == hwnd:
                    return
                time.sleep(0.1)
        # macOS may ignore one app activating another; opening it again, as a click in the Dock does, always works.
        if app.bundleURL() is not None:
            launch("", str(app.bundleURL().path()))
            if element is not None:
                time.sleep(0.2)
                _press(element, "AXRaise")


def post_close(hwnd: int) -> None:
    """Like clicking the window's red button, so an app can still ask about unsaved work."""
    with objc.autorelease_pool():
        _press(_get(_element(hwnd), "AXCloseButton"))


def quit_if_empty(exe: str) -> bool:
    """After all of an app's windows were closed: quit it too, as closing the last window does on Windows. Never
    when it might still have a window somewhere, such as on another desktop, and never Finder."""
    with objc.autorelease_pool():
        app = running_app(exe)
        if app is None or exe == "finder" or not can_control():
            return False
        pid = int(app.processIdentifier())
        if _app_windows_ax(pid):
            return False
        for info in _listed(kCGWindowListExcludeDesktopElements):  # every desktop, not only this one
            bounds = info.get("kCGWindowBounds") or {}
            if (int(info["kCGWindowOwnerPID"]) == pid and info.get("kCGWindowLayer") == 0
                    and bounds.get("Width", 0) > 200 and bounds.get("Height", 0) > 200 and info.get("kCGWindowAlpha", 1) > 0):
                return False
        return bool(app.terminate())


# ----- frames, for moving windows -----
def frame(hwnd: int) -> tuple | None:
    """(left, top, right, bottom)"""
    with objc.autorelease_pool():
        return _rect(_element(hwnd))


def _rect(element) -> tuple | None:
    position, size = _get(element, "AXPosition"), _get(element, "AXSize")
    if position is None or size is None:
        return None
    ok1, p = AXValueGetValue(position, kAXValueCGPointType, None)
    ok2, s = AXValueGetValue(size, kAXValueCGSizeType, None)
    return (round(p.x), round(p.y), round(p.x + s.width), round(p.y + s.height)) if ok1 and ok2 else None


def set_frame(hwnd: int, goal: tuple) -> None:
    with objc.autorelease_pool():
        element = _element(hwnd)
        # With this on, Chrome animates every move and ends up in the wrong place. Only "show numbers" turns it on.
        _set(_app(window_pid(hwnd)), "AXEnhancedUserInterface", False)
        size = AXValueCreate(kAXValueCGSizeType, (goal[2] - goal[0], goal[3] - goal[1]))
        position = AXValueCreate(kAXValueCGPointType, (goal[0], goal[1]))
        # Size, place, size: on another screen the first size may be cut to the screen the window is still on.
        _set(element, "AXSize", size)
        _set(element, "AXPosition", position)
        _set(element, "AXSize", size)


def set_minimized(hwnd: int) -> bool:
    with objc.autorelease_pool():
        return _set(_element(hwnd), "AXMinimized", True)


def screens(work: bool) -> list[tuple]:
    """Every screen as (left, top, right, bottom); work: without the menu bar and the Dock."""
    with objc.autorelease_pool():
        every = list(NSScreen.screens())
        height = every[0].frame().size.height if every else 0  # Cocoa counts from the bottom of the main screen
        areas = []
        for screen in every:
            r = screen.visibleFrame() if work else screen.frame()
            top = height - (r.origin.y + r.size.height)
            areas.append((round(r.origin.x), round(top), round(r.origin.x + r.size.width), round(top + r.size.height)))
        return areas


def screen_of(rect: tuple | None, work: bool) -> tuple:
    """The screen that holds most of this rectangle."""
    whole, areas = screens(False), screens(work)

    def shared(s):
        if rect is None:
            return 0
        return max(0, min(rect[2], s[2]) - max(rect[0], s[0])) * max(0, min(rect[3], s[3]) - max(rect[1], s[1]))
    return areas[max(range(len(whole)), key=lambda i: shared(whole[i]))]


def screen_rect() -> tuple:
    """The whole screen the window in front is on."""
    return screen_of(frame(fg_hwnd()), work=False)


# ----- apps -----
def installed_apps() -> list[tuple[str, str]]:
    """(name, path) of every app in the Applications folders."""
    found = {"Finder": "/System/Library/CoreServices/Finder.app"}
    for folder in ("/System/Applications", "/System/Applications/Utilities", "/System/Cryptexes/App/System/Applications",
                   "/Applications", "/Applications/Utilities", str(Path.home() / "Applications")):
        for path in sorted(Path(folder).glob("*.app")) + sorted(Path(folder).glob("*/*.app")):
            if path.stem != "Betaal":
                found[path.stem] = str(path)
    return list(found.items())


def launch(target: str, app_id: str) -> None:
    """app_id is the app's path. Like a click in the Dock: starts it, or brings it forward on its own desktop."""
    subprocess.run(["/usr/bin/open", app_id or target], timeout=20, check=True, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL)


def open_in_browser(url: str) -> bool:
    return subprocess.run(["/usr/bin/open", url], timeout=20, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL).returncode == 0


def default_browser() -> str:
    with objc.autorelease_pool():
        app = NSWorkspace.sharedWorkspace().URLForApplicationToOpenURL_(NSURL.URLWithString_("https://example.com"))
        if app is None:
            return ""
        from .. import policy
        exe = apps.short_name("", Path(str(app.path())).stem)
        return exe if exe in policy.BROWSERS else ""


# ----- keys -----
# The rest of Betaal names shortcuts the Windows way; here they become what does the same thing on a Mac.
_CMD, _SHIFT = kCGEventFlagMaskCommand, kCGEventFlagMaskShift
KEYS = {
    "enter": (36, 0), "tab": (48, 0), "esc": (53, 0), "backspace": (51, 0), "delete": (117, 0), "space": (49, 0),
    "left": (123, 0), "right": (124, 0), "down": (125, 0), "up": (126, 0), "home": (115, 0), "end": (119, 0),
    "pageup": (116, 0), "pagedown": (121, 0), "shift+tab": (48, _SHIFT),
    "ctrl+t": (17, _CMD), "ctrl+w": (13, _CMD), "ctrl+n": (45, _CMD), "ctrl+l": (37, _CMD), "ctrl+f": (3, _CMD),
    "ctrl+r": (15, _CMD), "ctrl+a": (0, _CMD), "ctrl+c": (8, _CMD), "ctrl+v": (9, _CMD), "ctrl+z": (6, _CMD),
    "ctrl+s": (1, _CMD), "ctrl+y": (6, _CMD | _SHIFT), "ctrl+shift+t": (17, _CMD | _SHIFT), "f5": (15, _CMD),
}


def knows_keys(keys: str) -> bool:
    return keys in KEYS


def send_keys(keys: str) -> None:
    code, flags = KEYS[keys]
    with objc.autorelease_pool():
        for down in (True, False):
            event = CGEventCreateKeyboardEvent(None, code, down)
            CGEventSetFlags(event, flags)  # exactly these, whatever the user is holding down
            CGEventPost(kCGHIDEventTap, event)
            time.sleep(0.01)


def write_text(text: str) -> None:
    with objc.autorelease_pool():
        for char in text:
            if char in "\r\n":
                send_keys("enter")
                continue
            for down in (True, False):
                event = CGEventCreateKeyboardEvent(None, 0, down)
                CGEventSetFlags(event, 0)
                CGEventKeyboardSetUnicodeString(event, len(char.encode("utf-16-le")) // 2, char)
                CGEventPost(kCGHIDEventTap, event)
            time.sleep(0.008)


# ----- clicks and what is under them -----
def click_point(x: int, y: int, double: bool, right: bool) -> None:
    down, up, button = ((kCGEventRightMouseDown, kCGEventRightMouseUp, kCGMouseButtonRight) if right else
                        (kCGEventLeftMouseDown, kCGEventLeftMouseUp, kCGMouseButtonLeft))
    with objc.autorelease_pool():
        CGEventPost(kCGHIDEventTap, CGEventCreateMouseEvent(None, kCGEventMouseMoved, (x, y), button))
        time.sleep(0.05)
        for count in range(1, 3 if double else 2):
            for kind in (down, up):
                event = CGEventCreateMouseEvent(None, kind, (x, y), button)
                CGEventSetIntegerValueField(event, kCGMouseEventClickState, count)
                CGEventPost(kCGHIDEventTap, event)
                time.sleep(0.02)


# Accessibility roles in the words policy.py knows. A plain group is a "Pane": nothing to type in, and a click on one
# without a name is asked about first.
ROLES = {
    "AXButton": "Button", "AXDisclosureTriangle": "Button", "AXLink": "Hyperlink", "AXTextField": "Edit",
    "AXTextArea": "Edit", "AXSearchField": "Edit", "AXComboBox": "ComboBox", "AXPopUpButton": "SplitButton",
    "AXMenuButton": "SplitButton", "AXMenuItem": "MenuItem", "AXMenuBarItem": "MenuItem", "AXCheckBox": "CheckBox",
    "AXSwitch": "CheckBox", "AXRadioButton": "RadioButton", "AXStaticText": "Text", "AXWebArea": "Document",
    "AXImage": "Image", "AXRow": "ListItem", "AXCell": "DataItem", "AXSlider": "Slider", "AXScrollBar": "ScrollBar",
    "AXToolbar": "ToolBar", "AXGroup": "Pane", "AXWindow": "Pane", "AXScrollArea": "Pane",
}
CLICKABLE = {"Button", "Edit", "Hyperlink", "MenuItem", "TabItem", "ListItem", "CheckBox", "RadioButton", "ComboBox",
             "SplitButton"}


def _kind(element) -> str:
    role = str(_get(element, "AXRole") or "")
    if _get(element, "AXSubrole") == "AXTabButton":
        return "TabItem"
    return ROLES.get(role, role.removeprefix("AX"))


def _name(element) -> str:
    for attribute in ("AXTitle", "AXDescription", "AXValue", "AXHelp"):
        value = _get(element, attribute)
        if isinstance(value, str) and value.strip():
            return value.strip()[:200]
    return ""


def control_at(x: int, y: int) -> tuple[str, str] | None:
    """(type, name) of what a click there would hit. Text inside a button or link counts as that button or link."""
    with objc.autorelease_pool():
        system = AXUIElementCreateSystemWide()
        AXUIElementSetMessagingTimeout(system, AX_TIMEOUT_S)
        error, element = AXUIElementCopyElementAtPosition(system, x, y, None)
        if error != 0 or element is None:
            return None
        kind, name, parent = _kind(element), _name(element), element
        for _ in range(4):
            if _kind(parent) in CLICKABLE:
                return _kind(parent), _name(parent) or name
            parent = _get(parent, "AXParent")
            if parent is None:
                break
        return kind, name


def focused_control() -> tuple[str, bool] | None:
    """(control type, is it a password box) of whatever has keyboard focus, or None if unknown."""
    with objc.autorelease_pool():
        front = NSWorkspace.sharedWorkspace().frontmostApplication()
        element = _get(_app(int(front.processIdentifier())), "AXFocusedUIElement") if front is not None else None
        if element is None:
            return None
        return _kind(element), _get(element, "AXSubrole") == "AXSecureTextField"


class _Rect(tuple):
    left, top, right, bottom = (property(lambda self, i=i: self[i]) for i in range(4))

    def width(self) -> int:
        return self.right - self.left

    def height(self) -> int:
        return self.bottom - self.top


class Control:
    """One button, link or box, with the few names tools.py uses."""

    def __init__(self, element, kind: str, name: str, rect: tuple) -> None:
        self._element = element
        self.element_info = SimpleNamespace(control_type=kind, name=name, rectangle=_Rect(rect))

    def _click(self, double: bool) -> None:
        r = _rect(self._element) or self.element_info.rectangle
        click_point((r[0] + r[2]) // 2, (r[1] + r[3]) // 2, double, False)

    def click_input(self) -> None:
        if self.element_info.control_type == "Edit" or not _press(self._element):
            self._click(False)

    def double_click_input(self) -> None:
        self._click(True)


def collect_elements(max_elements: int) -> list:
    """What can be clicked in the window in front, top to bottom as the app lists it."""
    with objc.autorelease_pool():
        hwnd = fg_hwnd()
        root = _element(hwnd)
        area = _rect(root)
        if area is None:
            return []
        app = _app(window_pid(hwnd))
        # Chrome and apps built on it only describe their pages after being asked.
        asked = _set(app, "AXManualAccessibility", True)
        if window_exe(hwnd) in ("chrome", "msedge", "brave", "arc", "opera"):
            asked = _set(app, "AXEnhancedUserInterface", True) or asked
        if asked:
            time.sleep(0.6)
        found, queue, deadline = [], [(root, 0)], time.monotonic() + 3.0
        while queue and len(found) < max_elements and time.monotonic() < deadline:
            element, depth = queue.pop(0)
            kind = _kind(element)
            if depth and kind in CLICKABLE:
                rect, name = _rect(element), _name(element)
                if rect and (name or kind == "Edit") and rect[2] - rect[0] > 3 and rect[3] - rect[1] > 3 \
                        and rect[0] < area[2] and rect[2] > area[0] and rect[1] < area[3] and rect[3] > area[1]:
                    found.append(Control(element, kind, name, rect))
                    if kind != "ListItem":
                        continue  # a button's own picture and text aren't separate things to click
            if depth < 30:
                queue.extend((child, depth + 1) for child in _get(element, "AXChildren") or [])
        return found
