"""The one gate every Betaal action passes through (instant commands, both AI brains, text mode).

For each action it decides: allowed, needs the user's yes, or blocked. A yes is tied to the exact windows that were
in the question, and those windows are checked again right before acting.
"""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from typing import Callable, NamedTuple, Optional

from . import intent
from .plat import MAC_WORDS

log = logging.getLogger("jarvis.policy")

APPROVAL_LIFETIME_S = 60.0
OBSERVE = {"list_windows", "read_screen", "take_screenshot", "wait", "current_time", "show_numbers", "show_grid",
           "grid_zoom"}
# These don't act on a window, so there's no target to check.
NO_TARGET = {"open_app", "open_url", "focus_window", "set_volume", "media_control", "lock_screen",
             "save_screenshot", "scroll", "run_command", "close_app_windows"}


class Win(NamedTuple):
    hwnd: int
    pid: int
    exe: str
    title: str

    def same_window(self, other: "Win | None") -> bool:
        return other is not None and (self.hwnd, self.pid, self.exe) == (other.hwnd, other.pid, other.exe)


class Fail(str):
    """A tool result saying the action did not happen."""


@dataclass
class Outcome:
    status: str  # ok, failed (nothing done), declined, cancelled, blocked, unknown (may have partly happened)
    message: str
    extra: object = None
    terminal: bool = False

    @property
    def ok(self) -> bool:
        return self.status == "ok"

    @property
    def ends_request(self) -> bool:
        return self.terminal or self.status in ("declined", "cancelled", "unknown")


@dataclass
class Request:
    """One thing the user asked for. Its stop signal is never reset; a new request gets a new one."""
    text: str = ""
    stopped: Callable[[], bool] = lambda: False
    start: Optional[Win] = None       # what was in front when the user asked
    target: Optional[Win] = None      # the window Betaal has verified and may act on
    selected_window: Optional[Win] = None  # exact choice from short-lived conversation context
    opened: set = field(default_factory=set)  # pages and apps already opened for this request
    approved: tuple = ()              # windows covered by the yes just given
    typed_in: dict = field(default_factory=dict)   # hwnd -> title, documents Betaal itself typed in
    address_bar: Optional[int] = None  # browser window whose address bar Betaal just opened
    done: list = field(default_factory=list)       # actions that changed something
    last_change_failed: bool = False

    def __post_init__(self) -> None:
        self.read_only = intent.is_read_only(self.text) or intent.is_withdrawn(self.text)
        self.named = intent.named_apps(self.text)


# ---------- keys ----------
ALIASES = {"return": "enter", "windows": "win", "control": "ctrl", "del": "delete", "escape": "esc",
           "pgup": "pageup", "pgdn": "pagedown", "page up": "pageup", "page down": "pagedown"}
GLOBAL_KEYS = {"win+d", "win+m", "win+e", "win+up", "win+down", "win+left", "win+right", "win+tab", "win", "alt+tab",
               "volumeup", "volumedown", "volumemute", "playpause", "play/pausemedia", "nexttrack", "previoustrack"}
SAFE_KEYS = {"up", "down", "left", "right", "home", "end", "pageup", "pagedown", "tab", "shift+tab", "esc",
             "ctrl+t", "ctrl+n", "ctrl+l", "ctrl+f", "ctrl+a", "ctrl+c", "ctrl+z", "ctrl+y", "ctrl+tab",
             "ctrl+shift+tab", "ctrl+shift+t", "ctrl+r", "f5", "f6", "f11", "alt+left", "alt+right", "alt+d", "ctrl+b", "ctrl+i",
             "ctrl+u", "ctrl++", "ctrl+-", "ctrl+0", "ctrl+home", "ctrl+end"} | {f"ctrl+{i}" for i in range(1, 10)}
ALWAYS_ASK_KEYS = {"alt+f4", "ctrl+w", "ctrl+f4", "ctrl+shift+w", "ctrl+q", "delete", "shift+delete", "ctrl+delete",
                   "ctrl+shift+delete", "ctrl+enter", "shift+enter", "alt+enter", "ctrl+s", "win+r", "win+l"}
ADDRESS_BAR_KEYS = {"ctrl+t", "ctrl+l", "f6", "alt+d"}
BROWSERS = {"chrome", "msedge", "firefox", "brave", "opera"}
if MAC_WORDS:
    BROWSERS |= {"safari", "arc"}
EDITORS = {"notepad", "winword", "wordpad"}  # Enter is just a new line here


def normal_keys(keys: str) -> str:
    t = re.sub(r"\s*\+\s*", "+", str(keys).lower().strip())
    return "+".join(ALIASES.get(p, p) for p in t.split("+")).replace(" ", "")


def enter_is_harmless(req: Request, win: Optional[Win]) -> bool:
    if win is None:
        return False
    if win.exe in EDITORS:
        return True
    if win.exe in BROWSERS and req.address_bar == win.hwnd:
        return True  # a search or address typed into the address bar Betaal opened
    return intent.asked_for_key(req.text, "enter")


# ---------- clicks ----------
_RISKY_NAME = re.compile(
    r"\b(send|submit|post|publish|share|reply|tweet|delete|remove|erase|clear|discard|don't save|reset|format|pay|buy|"
    r"order|purchase|checkout|check out|subscribe|unsubscribe|donate|transfer|confirm|approve|accept|agree|allow|ok|yes|"
    r"install|uninstall|sign out|log out|logout|shut down|restart|close|exit|quit|end|overwrite|replace|save|apply|"
    r"block|leave|call|book|place)\b", re.IGNORECASE)
_HARMLESS_TYPES = {"TabItem", "Edit", "ComboBox", "Document", "Text"}


def click_needs_yes(control: Optional[tuple[str, str]]) -> bool:
    """control is (type, name), or None if Windows can't say what is there."""
    if control is None:
        return True
    ctype, name = control
    if ctype in _HARMLESS_TYPES:
        return False
    return not name.strip() or bool(_RISKY_NAME.search(name))


# A model's guess after reading the screen is not a request for text entry.
# Require a writing or lookup instruction where a command can start: at the beginning, after a
# comma or "and", or after "in Notepad", "help me", "I want you to" and "open Notepad to". Hearing
# about typing ("someone said type hello") is not enough. This is a necessary condition only.
# Target checks and submission approval still apply.
_TEXT_ENTRY = re.compile(
    r"(?:^|[,.!?;:]\s*|\b(?:and|then)\s+|^(?:now|just|help me|(?:i want|i need|i'd like) you to)\s+|"
    r"^(?:in|on|into|inside|using)\s+(?:[\w+]+\s+){1,4}|^(?:open|launch|start|switch to|go to)\s+(?:[\w+]+\s+){1,4}to\s+)"
    r"(?:then\s+|now\s+|please\s+|help me\s+)*"
    r"(?:type|write|enter|paste|insert|dictate|compose|draft|send|search|look (?:up|for)|find|go to|put|add|"
    r"note|jot|fill|say|reply|respond|answer|message|google|replace|rename|make an?|visit)\b")


# ---------- the gate ----------
def perform(name: str, args: dict, confirm: Callable[[str], bool], fn: Optional[Callable] = None) -> Outcome:
    """Check, ask if needed, re-check, then do it. `fn` replaces the tool's function (used for screenshots)."""
    from . import tools
    req = tools.request
    outcome = _perform(tools, req, name, args, confirm, fn)
    if name not in OBSERVE:
        if outcome.ok:
            req.done.append(name)
        req.last_change_failed = not outcome.ok
    log.info("%s %s -> %s: %s", name, args, outcome.status, str(outcome.message)[:400])
    return outcome


def _perform(tools, req: Request, name: str, args: dict, confirm, fn) -> Outcome:
    if name not in tools.TOOLS:
        return Outcome("failed", f"Unknown tool {name}. Available: {', '.join(tools.TOOLS)}")
    if req.stopped():
        return Outcome("cancelled", "Stopped by the user.")
    missing = [k for k in tools.TOOLS[name][2]["required"] if args.get(k) in (None, "")]
    if missing:
        return Outcome("failed", f"Error: {name} needs {', '.join(missing)}.")
    from . import extras
    if name in extras.TOOLS and not extras.on():
        return Outcome("blocked", extras.off_reply("mouse grid" if "grid" in name else "show numbers"), terminal=True)
    if name == "type_text" and not _TEXT_ENTRY.search(intent.plain(req.text)):
        from .plain import TYPE_GUARD
        return Outcome("blocked", TYPE_GUARD, terminal=True)
    reason = _out_of_scope(tools, req, name, args)
    if reason:
        return Outcome("blocked", f"Error: not done. {reason}")

    target = None
    if name not in OBSERVE | NO_TARGET and not (name == "press_keys" and normal_keys(args["keys"]) in GLOBAL_KEYS):
        target, problem = tools.verified_target()
        if problem:
            return Outcome("failed", problem)
        if req.named and target.exe not in req.named:
            wanted = ", ".join(sorted(tools.APP_NAMES.get(e, e) for e in req.named))
            return Outcome("failed", f"Error: not done. The user asked for {wanted}, but "
                                     f"{tools.APP_NAMES.get(target.exe, target.exe)} is in front. Call focus_window first.")

    if name == "snap_window" and target is not None:
        # "Move Chrome to the left" must never move whatever happens to be in front.
        mentioned = intent.mentioned_apps(req.text)
        if mentioned and target.exe not in mentioned:
            wanted = ", ".join(sorted(tools.APP_NAMES.get(e, e) for e in mentioned))
            return Outcome("failed", f"Error: not moved. The user asked for {wanted}, but "
                                     f"{tools.APP_NAMES.get(target.exe, target.exe)} is in front. Call focus_window first.")

    if name in ("open_url", "open_app") and (name, str(args)) in req.opened:
        # Seen with a small model: the same page 23 times for one request.
        return Outcome("failed", "Error: not done. You already opened that for this request. Finish with your reply.")

    question, windows, problem = _question(tools, req, name, args, target)
    if problem:
        return Outcome("failed", problem)
    req.approved = ()
    if question:
        asked_at = time.monotonic()
        yes = confirm(question)
        if req.stopped():
            return Outcome("cancelled", "Stopped by the user.")
        if not yes:
            return Outcome("declined", "The user declined this action.")
        if time.monotonic() - asked_at > APPROVAL_LIFETIME_S:
            return Outcome("failed", "Error: not done. The yes came too late; ask the user again.")
        if target is not None:
            now = tools.snapshot()
            if not target.same_window(now) or now.title != target.title:
                return Outcome("cancelled", "The window changed while I was asking, so I didn't do it.")
        req.approved = tuple(windows)

    if req.stopped():
        return Outcome("cancelled", "Stopped by the user.")
    try:
        result = (fn or tools.TOOLS[name][0])(**args)
    except Exception as error:
        log.exception("%s failed", name)
        status = "failed" if name in OBSERVE else "unknown"
        return Outcome(status, f"Error: {type(error).__name__}: {error}")
    finally:
        req.approved = ()
    if isinstance(result, tuple):
        return Outcome("ok", result[1], result[0])
    if isinstance(result, Fail):
        return Outcome("cancelled" if req.stopped() else "failed", str(result))
    if name in ("open_url", "open_app"):
        req.opened.add((name, str(args)))
    return Outcome("ok", result if isinstance(result, list) else str(result))


def _out_of_scope(tools, req: Request, name: str, args: dict) -> str:
    """A question, or "don't ...", may only look. This holds whatever the model or the screen says."""
    if not req.read_only or name in OBSERVE or name == "scroll":
        return ""
    if name == "focus_window":
        exe = tools.APP_ALIASES.get(str(args["title_contains"]).lower(), str(args["title_contains"]).lower())
        if exe in req.named:
            return ""
    if name == "open_url" and _is_search_for(req.text, str(args["url"])):
        return ""
    return "The user asked a question or said not to act, so only looking is allowed. Answer from what you can see."


def _is_search_for(text: str, url: str) -> bool:
    """A web search made only of the user's own words is fine for answering a question."""
    from urllib.parse import parse_qs, urlsplit
    parts = urlsplit(url if "://" in url else "https://" + url)
    if parts.hostname not in {"www.google.com", "google.com", "www.bing.com", "duckduckgo.com"}:
        return False
    query = parse_qs(parts.query)
    words = re.findall(r"\w+", " ".join(query.get("q", [])).lower())
    return set(query) == {"q"} and bool(words) and set(words) <= set(re.findall(r"\w+", text.lower()))


def _question(tools, req: Request, name: str, args: dict, target: Optional[Win]):
    """Returns (question or None, windows the yes will cover, problem or None)."""
    where = f"{tools.APP_NAMES.get(target.exe, target.exe)} (“{target.title}”)" if target else ""
    if name == "run_command":
        return f"run this command: {args['command']}", (), None
    if name == "close_window":
        return f"close {where}", (target,), None
    if name == "close_app_windows":
        windows = tools.windows_of(args["app"])
        if req.selected_window is not None:
            if req.selected_window not in windows:
                return None, (), "The selected window changed. Nothing was closed."
            windows = [req.selected_window]
        if not windows:
            return None, (), f"Error: no open windows belong to '{args['app']}'. Nothing was closed."
        app, n = tools.APP_NAMES.get(windows[0].exe, args["app"]), len(windows)
        what = f"all {n} {app} windows" if n > 1 else f"the {app} window"
        what += " (" + ", ".join(f"“{w.title}”" for w in windows) + ")"
        return f"close {what}, with {'all their tabs' if n > 1 else 'all its tabs'}", windows, None
    if name == "press_keys":
        keys = normal_keys(args["keys"])
        if "," in keys:
            return None, (), "Error: not done. Press one shortcut at a time."
        if keys in GLOBAL_KEYS or keys in SAFE_KEYS:
            return None, (), None
        if keys == "enter" and enter_is_harmless(req, target):
            return None, (), None
        if keys not in ALWAYS_ASK_KEYS and keys != "enter" and intent.asked_for_key(req.text, keys):
            return None, (), None
        return f"press {args['keys']} in {where}" if target else f"press {args['keys']}", (target,), None
    if name == "type_text":
        submits = args.get("press_enter") or (re.search(r"[\r\n]", args["text"]) and target.exe not in EDITORS)
        if submits and not enter_is_harmless(req, target):
            return f"type “{args['text']}” and press Enter in {where}", (target,), None
        return None, (), None
    if name in ("click_element", "click_at"):
        control, problem = tools.control_for(name, args)
        if problem:
            return None, (), problem
        if click_needs_yes(control):
            what = f"“{control[1]}”" if control and control[1].strip() else "something I can't identify"
            return f"click {what} in {where}", (target,), None
        return None, (), None
    return None, (), None


# ---------- honest replies ----------
def false_claim(reply: str) -> bool:
    """The reply says something was done, but nothing was (or the last attempt failed)."""
    from . import tools
    req = tools.request
    return not req.read_only and intent.claims_success(reply) and (not req.done or req.last_change_failed)


CHECK_AGAIN = ("No tool result shows that this happened. Do it now with the tools, or say plainly that you "
               "haven't done it and why.")
from .plain import NOT_DONE  # noqa: E402  (words for people; see plain.py)
NOT_FINISHED = "I only got part of that done. The last step didn't work."


def honest_fallback() -> str:
    from . import tools
    return NOT_FINISHED if tools.request.done else NOT_DONE


def ending(outcome: Outcome) -> str:
    """What Betaal says when an outcome ends the request."""
    if outcome.status == "blocked":
        return outcome.message
    if outcome.status == "declined":
        return "Okay, I won't do that."
    if outcome.status == "cancelled":
        return "Stopped." if outcome.message.startswith("Stopped") else outcome.message
    return "Something went wrong partway, so I'm not sure it worked. Please check before asking me again."
