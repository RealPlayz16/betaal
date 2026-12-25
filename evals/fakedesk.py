"""A pretend Windows desktop for tests and evals.

It replaces only the few functions in jarvis/tools.py that read or touch the real desktop. Everything above them
(target checks, approvals, typing guards) is the real Jarvis code, and the result can be checked as a final state:
which windows are left, what each document contains, what was submitted where.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Callable, Optional

from jarvis import policy, tools
from jarvis.plat import MAC, MAC_WORDS

APPS = {  # Start menu name -> program
    "Google Chrome": "chrome", "Microsoft Edge": "msedge", "Notepad": "notepad", "Spotify": "spotify",
    "File Explorer": "explorer", "Visual Studio Code": "code", "Calculator": "calculatorapp", "Settings": "systemsettings",
    "Discord": "discord", "WhatsApp": "whatsapp", "Word": "winword", "Excel": "excel", "Paint": "mspaint",
    "Terminal": "windowsterminal", "Steam": "steam", "Computer Management": "mmc",
}
if MAC_WORDS:  # Applications folder name -> short name
    APPS = {"Safari": "safari", "Google Chrome": "chrome", "TextEdit": "textedit", "Notes": "notes", "Spotify": "spotify",
            "Finder": "finder", "Visual Studio Code": "code", "Calculator": "calculator", "Music": "music",
            "System Settings": "systemsettings", "Discord": "discord", "WhatsApp": "whatsapp", "Mail": "mail"}
ONE_WINDOW = ("spotify", "systemsettings", "discord", "whatsapp", "steam")  # launching again shows the same window
DRAFT = "eggs\nbread"


class Clock:
    """Stands in for the time module: sleeping is instant, and scheduled events happen on time."""
    def __init__(self) -> None:
        self.now = 1000.0
        self.events: list[tuple[float, Callable]] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += max(seconds, 0.001)
        due = [e for e in self.events if e[0] <= self.now]
        self.events = [e for e in self.events if e[0] > self.now]
        for _, action in due:
            action()

    def later(self, seconds: float, action: Callable) -> None:
        self.events.append((self.now + seconds, action))


@dataclass
class Window:
    hwnd: int
    pid: int
    exe: str
    title_: str = ""
    file: str = ""                 # Notepad: name of a saved document
    text: str = ""                 # what has been typed in it
    minimized: bool = False
    early_title: str = ""          # shown until the window has finished opening
    tabs: list = field(default_factory=list)
    address: Optional[str] = None  # browser: text in the address bar while it has focus

    @property
    def title(self) -> str:
        if self.early_title:
            return self.early_title
        if self.exe == "notepad":
            first = self.text.strip().splitlines()[0][:30] if self.text.strip() else ""
            return f"{self.file or ('*' + first if first else 'Untitled')} - Notepad"
        if self.tabs:
            return f"{self.tabs[-1]} - {tools.APP_NAMES[self.exe]}"
        return self.title_


class Desk:
    def __init__(self) -> None:
        self.clock = Clock()
        self.windows: list[Window] = []  # most recently used first, like Windows itself
        self.front: Optional[Window] = None
        self._next = 101
        self.volume, self.muted, self.playing = 40, False, True
        self.closed: list[Window] = []
        self.closed_tabs: list[tuple[str, str]] = []
        self.submitted: list[tuple[str, str]] = []  # (program, text) sent with Enter or a Send button
        self.searched: list[tuple[str, str]] = []
        self.keys: list[tuple[str, str]] = []       # (program in front, keys)
        self.clicked: list[tuple[str, str]] = []
        self.system: list[tuple] = []               # volume, media, lock, command, url...
        self.launches: list[str] = []
        self.reopened: list[tuple[str, str]] = []
        self.snapped: list[tuple[str, str]] = []    # (program, position)
        self.player_ready = True                    # False: the music app has nothing queued
        self.refuse_focus = False
        self.focused: Optional[tuple[str, bool]] = None
        self.launch_delay = 0.5
        self.controls: Optional[list[tuple[str, str]]] = None
        self.control_at: Optional[tuple[str, str]] = None  # what a click at a point would hit; None = unknown

    # ----- building -----
    def add(self, exe: str, title: str = "", front: bool = True, **kw) -> Window:
        w = Window(self._next, self._next + 4000, exe, title, **kw)
        self._next += 1
        self.windows.insert(0 if front else len(self.windows), w)
        if front:
            self.front = w
        return w

    def get(self, hwnd: int) -> Optional[Window]:
        return next((w for w in self.windows if w.hwnd == hwnd), None)

    def of(self, exe: str) -> list[Window]:
        return [w for w in self.windows if w.exe == exe]

    def raise_(self, w: Window) -> None:
        w.minimized = False
        self.windows.remove(w)
        self.windows.insert(0, w)
        self.front = w

    def remove(self, w: Window) -> None:
        self.windows.remove(w)
        self.closed.append(w)
        if self.front is w:
            self.front = next((x for x in self.windows if not x.minimized), None)

    # ----- what the low-level functions do -----
    def launch(self, target: str, app_id: str) -> None:
        name = app_id or target
        self.launches.append(name)
        exe = APPS[name]

        def appear() -> None:
            existing = self.of(exe)
            if existing and exe in ONE_WINDOW:
                self.raise_(existing[0])
            else:
                self.add(exe, name, tabs=["New Tab"] if exe in policy.BROWSERS else [])
        self.clock.later(self.launch_delay, appear)

    def bring_to_front(self, hwnd: int) -> None:
        w = self.get(hwnd)
        if w and not self.refuse_focus:
            self.raise_(w)

    def write(self, text: str) -> None:
        w = self.front
        if w is None:
            return
        if w.address is not None:
            w.address += text
        else:
            w.text += text

    def send(self, keys: str) -> None:
        w = self.front
        self.keys.append((w.exe if w else "", keys))
        if w is None:
            return
        browser = w.exe in policy.BROWSERS
        if keys == "enter":
            if w.exe in policy.EDITORS:
                w.text += "\n"
            elif w.address is not None:
                self.searched.append((w.exe, w.address))
                w.tabs[-1], w.address = f"{w.address} - Google Search", None
            else:
                self.submitted.append((w.exe, w.text))
                w.text = ""
        elif keys == "ctrl+n":
            self.add(w.exe, w.title_, tabs=["New Tab"] if browser else [])
        elif keys == "alt+f4":
            self.remove(w)
        elif browser and keys == "ctrl+t":
            w.tabs.append("New Tab")
            w.address = ""
        elif browser and keys in ("ctrl+l", "f6", "alt+d"):
            w.address = ""
        elif browser and keys == "ctrl+shift+t":
            mine = [t for exe, t in self.closed_tabs if exe == w.exe]
            w.tabs.append(mine[-1] if mine else "Restored tab")
            self.reopened.append((w.exe, w.tabs[-1]))
        elif browser and keys == "ctrl+w":
            self.closed_tabs.append((w.exe, w.tabs.pop()))
            if not w.tabs:
                self.remove(w)

    def focused_control(self) -> Optional[tuple[str, bool]]:
        w = self.front
        if self.focused or w is None:
            return self.focused
        return ("Document" if w.exe in policy.BROWSERS and w.address is None else "Edit"), False

    def elements(self) -> list:
        w = self.front
        if w is None:
            return []
        controls = self.controls
        if controls is None:
            controls = {"spotify": [("Button", "Play"), ("Button", "Next"), ("Edit", "Search")],
                        "whatsapp": [("Edit", "Type a message"), ("Button", "Send")]}.get(w.exe)
        if controls is None and w.tabs:
            controls = [("TabItem", t) for t in w.tabs] + [("Edit", "Address and search bar"), ("Button", "Reload")]
        return [self._element(w, t, n) for t, n in controls or [("Document", "Text editor"), ("MenuItem", "File")]]

    def _element(self, w: Window, ctype: str, name: str):
        def click() -> None:
            self.clicked.append((w.exe, name))
            if w.exe == "spotify" and name == "Play":
                self.playing = True
            if ctype == "TabItem" and name in w.tabs:
                w.tabs.remove(name)
                w.tabs.append(name)
            if name == "Address and search bar":
                w.address = ""
            if name == "Send":
                self.submitted.append((w.exe, w.text))
                w.text = ""
        return SimpleNamespace(element_info=SimpleNamespace(control_type=ctype, name=name),
                               click_input=click, double_click_input=click)

    def open_in_browser(self, url: str) -> bool:
        self.system.append(("open_url", url))
        title = re.sub(r"^https?://(www\.)?", "", url)
        existing = self.of("chrome")
        if existing:
            self.raise_(existing[0])
            existing[0].tabs.append(title)
            existing[0].address = None
        else:
            self.add("chrome", tabs=[title])
        return True

    # ----- tools that don't involve windows -----
    def set_volume(self, level=None, change=None, mute=None) -> str:
        self.system.append(("set_volume", level, change, mute))
        if mute is not None:
            self.muted = bool(mute)
        if level is not None or change is not None:
            self.volume = max(0, min(100, int(level) if level is not None else self.volume + int(change)))
        return f"Volume is {self.volume}%{' and muted' if self.muted else ''}."

    def media_control(self, action: str, app: str = "") -> str:
        self.system.append(("media", action, app))
        if app:
            exe = tools.APP_ALIASES.get(app.lower(), app.lower())
            if not (self.of(exe) or any(w.exe == APPS.get(app) for w in self.windows)) or not self.player_ready:
                return policy.Fail(f"{app} has nothing ready to play. Pick something in it first.")
        self.playing = action not in ("pause", "stop")
        return {"next": "Skipped to the next track.", "previous": "Went back to the previous track.",
                "pause": "Paused.", "stop": "Paused."}.get(action, "Playing.")

    def snap_window(self, position: str) -> str:
        if self.front is None:
            return policy.Fail("No window is in front to move.")
        self.snapped.append((self.front.exe, position))
        return f"Moved '{self.front.title}' to the {position}."

    def window_state(self, state: str) -> str:
        self.system.append(("window_state", state, self.front.exe if self.front else ""))
        return f"{state.capitalize()}d '{self.front.title if self.front else ''}'."

    def note(self, kind: str, reply: str) -> Callable[..., str]:
        def fn(**kw) -> str:
            self.system.append((kind, *kw.values()))
            return reply
        return fn


def default_desk() -> Desk:
    d = Desk()
    d.add("msedge", tabs=["New tab"], address="")  # a new tab starts in the address bar
    d.add("chrome", front=False, tabs=["Inbox (3) - Gmail"])
    d.add("chrome", front=False, tabs=["lofi hip hop radio - YouTube"], minimized=True)
    d.add("notepad", front=False, file="shopping list.txt", text=DRAFT)
    d.add("spotify", "Spotify Premium", front=False)
    d.add("explorer", "Downloads", front=False)
    d.add("code", "app.py - voice-agent - Visual Studio Code", front=False)
    return d


def mac_desk() -> Desk:
    d = Desk()
    d.add("safari", tabs=["Start Page"])
    d.add("chrome", front=False, tabs=["Inbox (3) - Gmail"])
    d.add("textedit", "shopping list.txt", front=False, text=DRAFT)
    d.add("spotify", "Spotify Premium", front=False)
    d.add("finder", "Downloads", front=False)
    return d


_saved: list[tuple] = []


def _patch(obj, name: str, value) -> None:
    _saved.append((obj, name, getattr(obj, name)))  # fails loudly if Jarvis renames one of these
    setattr(obj, name, value)


def uninstall() -> None:
    import shutil
    from jarvis import settings
    folder = str(settings.DIR)
    while _saved:
        setattr(*_saved.pop())
    if "betaal-test-" in folder:
        shutil.rmtree(folder, ignore_errors=True)


def install(desk: Desk) -> Desk:
    """Put `desk` underneath Jarvis. Call uninstall() to undo."""
    from PIL import Image
    uninstall()
    tools.hide_numbers()  # nothing shown on an earlier desktop counts
    # Memory, reminders and routines go to an empty folder of their own, never the user's real Betaal data.
    import tempfile
    from jarvis import settings
    desk.data_dir = tempfile.mkdtemp(prefix="betaal-test-")
    _patch(settings, "DIR", desk.data_dir)

    def info(hwnd: int, attribute: str, default):
        w = desk.get(hwnd)
        return getattr(w, attribute) if w else default

    for module in (tools, policy):
        _patch(module, "time", desk.clock)
    for name, fn in {
        "_fg_hwnd": lambda: desk.front.hwnd if desk.front else 0,
        "_window_pid": lambda h: info(h, "pid", 0),
        "_window_exe": lambda h: info(h, "exe", ""),
        "_window_text": lambda h: info(h, "title", ""),
        "_is_minimized": lambda h: info(h, "minimized", False),
        "_top_windows": lambda: [(w.hwnd, w.title) for w in desk.windows],
        "_get_start_apps": lambda: [(n, n) for n in APPS],
        "_launch": desk.launch,
        "_bring_to_front": desk.bring_to_front,
        "_send_keys": desk.send,
        "_write_text": desk.write,
        "_post_close": lambda h: desk.remove(desk.get(h)),
        "_click_point": lambda x, y, double, right: desk.clicked.append((desk.front.exe, f"{x},{y}")),
        "_sleep": desk.clock.sleep,
        "_collect_elements": lambda n: desk.elements(),
        "_control_at": lambda x, y: desk.control_at,
        "_screen_rect": lambda: (0, 0, 1920, 1080),
        "_focused_control": desk.focused_control,
        "_open_in_browser": desk.open_in_browser,
        "_not_allowed": lambda: "",
        "_running_without_window": lambda app: False,
        "_quit_if_empty": lambda exe: desk.system.append(("quit_if_empty", exe)),
        "ImageGrab": SimpleNamespace(grab=lambda **kw: Image.new("RGB", (640, 360), (32, 33, 36))),
    }.items():
        _patch(tools, name, fn)
    if MAC and not MAC_WORDS:  # the shared tests press Windows keys, some of which a Mac doesn't have
        _patch(tools, "_knows_keys", lambda keys: all(k.isalnum() or k in ("", "-") for k in keys.split("+")))
    fakes = {"set_volume": desk.set_volume, "media_control": desk.media_control, "window_state": desk.window_state,
             "snap_window": desk.snap_window,
             "scroll": desk.note("scroll", "Scrolled."), "lock_screen": desk.note("lock", "Locked the screen."),
             "save_screenshot": desk.note("screenshot", r"Saved a screenshot to C:\Users\me\Pictures\Screenshots\1.png"),
             "current_time": desk.note("time", "It's 3:45 PM on Saturday, 19 December."),
             "run_command": desk.note("command", "Exit code 0.")}
    _patch(tools, "TOOLS", {n: ((fakes[n], *entry[1:]) if n in fakes else entry) for n, entry in tools.TOOLS.items()})
    return desk


def matches(call: tuple[str, dict], spec: dict) -> bool:
    name, args = call
    if spec.get("tool") and not re.fullmatch(spec["tool"], name):
        return False
    for key, pattern in spec.items():
        if key == "tool":
            continue
        value = str(args.get(key, ""))
        if not (re.search(str(pattern), value, re.IGNORECASE)
                or re.search(str(pattern), value.replace(" ", ""), re.IGNORECASE)):
            return False
    return True
