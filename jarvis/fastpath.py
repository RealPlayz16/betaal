"""Instant handling of common, simple commands without the AI model.

Each pattern turns a sentence into one tool call. Anything not matched with confidence returns None,
and the request goes to the AI as before. Risky actions (closing) still ask the user first.
"""
from __future__ import annotations

import logging
import re
from typing import Callable, Optional
from urllib.parse import quote_plus, unquote_plus

from . import intent, names, policy, tools
from .plat import MAC_WORDS

log = logging.getLogger(__name__)

EventFn = Callable[[str, dict], None]

_FILLER = re.compile(rf"^(?:{names.NAME}|okay|ok|please|can you|could you|would you|will you|i want you to|"
                     r"go ahead and|just|now)\b[\s,]*", re.IGNORECASE)
_TRAIL = re.compile(rf"[\s,]*\b(?:please|for me|right now|now|{names.LAST}|thanks|thank you)$", re.IGNORECASE)
_MULTI = re.compile(r"\b(?:and|then|after that|also)\b|,", re.IGNORECASE)
NUM_WORDS = {"zero": 0, "ten": 10, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
             "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100, "a hundred": 100, "one hundred": 100,
             "half": 50, "max": 100, "maximum": 100, "full": 100, "twenty five": 25, "seventy five": 75}


def normalize(text: str) -> str:
    t = text.strip().lower()
    t = re.sub(r"[“”\"!?.]+", " ", t).replace("’", "'")
    t = re.sub(r"\s+", " ", t).strip(" ,")
    for _ in range(3):
        t = _FILLER.sub("", t).strip(" ,")
        t = _TRAIL.sub("", t).strip(" ,")
    return t


def _num(s: str) -> Optional[int]:
    s = s.strip()
    if s.isdigit():
        return int(s)
    return NUM_WORDS.get(s)


# (pattern, function returning a list of (tool, args) or None). Order matters.
def _volume(t: str):
    m = re.fullmatch(r"(?:set |change |put |turn )?(?:the )?(?:volume|sound)(?: level)? (?:to |at )?"
                     r"(\d{1,3}|[a-z ]+?)(?: ?%| percent)?", t)
    if m and _num(m.group(1)) is not None and 0 <= _num(m.group(1)) <= 100:
        return [("set_volume", {"level": _num(m.group(1))})]
    m = re.fullmatch(r"(?:turn|crank|bring|put)? ?(?:the |it )?(?:volume|sound|it|music)? ?(up|down)"
                     r"(?: the (?:volume|sound))?(?: (a bit|a little|a lot|more))?", t)
    if m and re.search(r"volume|sound|turn|crank|it up|it down", t):
        step = 25 if m.group(2) in ("a lot",) else 10
        return [("set_volume", {"change": step if m.group(1) == "up" else -step})]
    m = re.fullmatch(r"(increase|raise|decrease|lower|reduce) (?:the )?(?:volume|sound)(?: by (\d{1,3})(?: ?%| percent)?)?", t)
    if m:
        step = int(m.group(2)) if m.group(2) else 10
        return [("set_volume", {"change": step if m.group(1) in ("increase", "raise") else -step})]
    if re.fullmatch(r"(?:make it |a bit |a little )?(louder|quieter|softer)(?: please)?", t):
        return [("set_volume", {"change": 10 if "louder" in t else -10})]
    if re.fullmatch(r"(?:mute|silence)(?: the| my)?(?: sound| volume| audio| speakers| computer| pc| mac)?", t):
        return [("set_volume", {"mute": True})]
    if re.fullmatch(r"unmute(?: the| my)?(?: sound| volume| audio| speakers| computer| pc| mac)?|turn (?:the )?sound (?:back )?on", t):
        return [("set_volume", {"mute": False})]
    return None


def _media(t: str):
    thing = r"(?: the| this| my| some)?(?: music| song| track| video| playback| spotify| youtube| audio)?"
    if re.fullmatch(r"pause" + thing, t):
        return [("media_control", {"action": "pause"})]
    if re.fullmatch(r"(?:resume|unpause|play)" + thing + r"(?: playing)?", t) or t in ("play music", "continue playing"):
        return [("media_control", {"action": "play"})]
    if re.fullmatch(r"stop(?: the| this| my)? (?:music|song|track|video|playback|spotify|youtube|audio)|stop playing", t):
        return [("media_control", {"action": "stop"})]
    if re.fullmatch(r"(?:next|skip)(?: to the next)?" + thing + r"|skip(?: this)?(?: one)?|play the next" + thing, t):
        return [("media_control", {"action": "next"})]
    if re.fullmatch(r"(?:previous|last|go back)(?: a| to the previous| one)?" + thing +
                    r"|play the (?:previous|last)" + thing + r"|go back a (?:song|track)", t) and t != "go back":
        return [("media_control", {"action": "previous"})]
    return None


def _system(t: str):
    if re.fullmatch(r"lock(?: the| my)?(?: computer| pc| mac| screen| laptop| windows| workstation)?", t):
        return [("lock_screen", {})]
    m = re.fullmatch(r"(minimi[sz]e|maximi[sz]e|restore)(?: the| this| that| my)?(?: current)?(?: window| app)?", t)
    if m:
        state = {"minimis": "minimize", "maximis": "maximize"}.get(m.group(1)[:7], m.group(1)[:8].rstrip("e") + "e")
        state = "minimize" if state.startswith("minim") else "maximize" if state.startswith("maxim") else "restore"
        return [("window_state", {"state": state})]
    if re.fullmatch(r"(?:take|save|grab|capture)(?: a| me a)? (?:screenshot|screen shot|screen ?grab|picture of the screen)"
                    r"(?: and save it)?|screenshot|capture the screen|save (?:a )?screenshot", t):
        return [("save_screenshot", {})]
    if re.fullmatch(r"what(?:'s| is) the (?:time|date)(?: now| right now)?|what time is it(?: now)?|"
                    r"tell me the (?:time|date)|what day is it(?: today)?|what's today's date|what is today's date", t):
        return [("current_time", {})]
    return None


def _apps(t: str):
    m = re.fullmatch(r"(?:open|go to|load|search)(?: up| on)?(?: the| my)? (.+?)(?: website| site| page)?", t)
    if m and m.group(1) in WEBSITE_URLS:
        return [("open_url", {"url": WEBSITE_URLS[m.group(1)]})]
    m = re.fullmatch(r"(?:open|launch|start|run|fire up|load)(?: up)?(?: the| my)? (.+?)(?: app| application| program)?", t)
    if m:
        app = tools.resolve_app(m.group(1))
        return [("open_app", {"name": app})] if app else None
    m = re.fullmatch(r"(?:switch|go|change|jump|flip|move)(?: back| over)? to(?: the| my)? (.+?)(?: window| app)?"
                     r"|(?:bring up|show me|show|focus on|focus)(?: the| my)? (.+?)(?: window| app)?", t)
    if m:
        name = m.group(1) or m.group(2)
        app = tools.resolve_app(name)
        return [("focus_window", {"title_contains": app})] if app else None
    m = re.fullmatch(r"(?:close|quit|exit|kill)( all| every)?(?: of)?(?: the| my)? (.+?)"
                     r"(?: (tabs?|windows?|app|application))?(?: that are open| that's open| which are open)?", t)
    if m:
        if m.group(3) in ("tab", "window") and not m.group(1):
            return None  # "close the Chrome tab" means one tab, never the whole app
        app = tools.resolve_app(m.group(2))
        return [("close_app_windows", {"app": app})] if app else None
    return None


WEBSITE_URLS = {
    "youtube": "https://www.youtube.com", "gmail": "https://mail.google.com", "my email": "https://mail.google.com",
    "google": "https://www.google.com", "github": "https://github.com", "google maps": "https://maps.google.com",
    "maps": "https://maps.google.com", "google drive": "https://drive.google.com", "drive": "https://drive.google.com",
    "reddit": "https://www.reddit.com", "netflix": "https://www.netflix.com", "wikipedia": "https://www.wikipedia.org",
    "chatgpt": "https://chatgpt.com", "linkedin": "https://www.linkedin.com", "instagram": "https://www.instagram.com",
    "amazon": "https://www.amazon.in", "twitter": "https://x.com",
}

SEARCH_URLS = {
    "youtube": "https://www.youtube.com/results?search_query=", "google": "https://www.google.com/search?q=",
    "wikipedia": "https://en.wikipedia.org/w/index.php?search=", "amazon": "https://www.amazon.in/s?k=",
    "github": "https://github.com/search?q=", "reddit": "https://www.reddit.com/search/?q=",
    "google maps": "https://www.google.com/maps/search/", "maps": "https://www.google.com/maps/search/",
}
SITE_NAMES = {"youtube": "YouTube", "google": "Google", "wikipedia": "Wikipedia", "amazon": "Amazon", "github": "GitHub",
              "reddit": "Reddit", "google maps": "Google Maps", "maps": "Google Maps"}
_SITE = "(" + "|".join(sorted(SEARCH_URLS, key=len, reverse=True)) + ")"
_FIND = r"(?:search|look|find|browse)(?: up)?"
_SEARCHES = [re.compile(p) for p in (
    rf"(?:open|go to|launch)(?: up)? {_SITE}[ ,]+(?:(?:and|then)[ ,]+)*{_FIND}(?: for)? (?P<q>.+)",
    rf"{_FIND} (?:on |in |up )?{_SITE} (?:for|to find) (?P<q>.+)",
    rf"(?:{_FIND}(?: for)?|play) (?P<q>.+?) (?:on|in|using|from) {_SITE}",
    rf"on {_SITE}[ ,]+(?:{_FIND}(?: for)?|play) (?P<q>.+)",
    rf"{_SITE} search(?: for)? (?P<q>.+)")]
_BARE_SEARCH = re.compile(r"(?:search|look up|google)(?: (?:the web|the internet|online))?(?: for)? (?P<q>.+)")
# "search YouTube for cats and play the first one" is more than a search, "cats and dogs" is not.
_THEN_MORE = re.compile(rf"(?:\b(?:and|then)\b|,)[ ,]*(?:then )?(?:{intent.ACTION_VERBS})\b")
_NOT_A_QUERY = re.compile(r"(?:it|that|this|them|something|anything|here|there)")


def _site_in_front() -> str:
    """The searchable site showing in the browser now, so "search for cats" on YouTube means YouTube."""
    win = tools.snapshot()
    if win and win.exe in tools.BROWSERS:
        for site in ("youtube", "wikipedia", "reddit", "github"):
            if re.search(rf"(?:^| [-–—] ){site}(?: [-–—] | and \d+ more |$)", win.title.lower()):
                return site
    return "google"


def _search(text: str):
    """(site, what to look for), or None when the request isn't just one web search."""
    said = re.sub(r"\byou tube\b", "youtube", text, flags=re.IGNORECASE)
    # "Open YouTube. Search for cats." is one request; any other second sentence is not.
    said = re.sub(r"(?i)\b(open (?:up )?" + _SITE + r")[.!]\s+(?=(?:and |then )?(?:search|look|find)\b)", r"\1 ", said)
    said = names.PREFIX.sub("", said.strip())
    if re.search(r"[.?!]\s+\S", said):
        return None
    t = normalize(said)
    site = None
    for pattern in _SEARCHES:
        if m := pattern.fullmatch(t):
            site, query = m.group(1) if m.re.groupindex["q"] != 1 else m.group(2), m["q"]
            break
    else:
        m = _BARE_SEARCH.fullmatch(t)
        if not m:
            return None
        query = m["q"]
        if m[0].startswith("google ") and query in ("chrome", "maps", "drive", "docs", "sheets", "slides", "photos", "play", "earth"):
            return None  # the name of an app
        if m := re.fullmatch(r"(.+?) (?:on|in|with|using) (?:google )?(chrome|edge|microsoft edge|firefox|brave" + ("|safari|arc" if MAC_WORDS else "") + ")", query):
            if tools.APP_ALIASES.get(m[2], m[2]) != tools.default_browser():
                return None  # the link would open in the other browser
            query = m[1]
        place = re.search(r"\b(?:on|in|with|using) (?:the |my )?([\w ]+)$", query)
        if place and (tools.resolve_app(place[1]) or place[1] in tools.WEBSITES or
                      re.search(r"\b(?:files?|folders?|computer|pc|mac|macbook|laptop|page|tab|window|settings|documents?|downloads|browser|bar)\b", place[1])):
            return None  # not a web search, or a place this can't search
        if re.match(r"(?:my|this|the) (?:files?|folders?|computer|pc|mac|macbook|laptop|page|tab|window|settings|documents?|downloads)\b", query):
            return None
    query = query.strip(" ,'")
    if not query or len(query) > 120 or _NOT_A_QUERY.fullmatch(query) or query in WEBSITE_URLS or _THEN_MORE.search(query):
        return None
    return site or _site_in_front(), query


MATCHERS = (_volume, _media, _system, _apps)


# ---------- Stage 3: browsers, music apps, arranging windows, numbers ----------
BROWSER_WORDS = {"google chrome": "chrome", "chrome": "chrome", "microsoft edge": "msedge", "edge": "msedge",
                 "firefox": "firefox", "brave": "brave"}
if MAC_WORDS:
    BROWSER_WORDS.update({"safari": "safari", "arc": "arc"})
_B = "(?:" + "|".join(sorted(BROWSER_WORDS, key=len, reverse=True)) + ")"
_REOPEN = re.compile(rf"(?:re ?open|bring back|restore|open again|get back)(?: the| my| that)?(?: last| previous)?"
                     rf"(?: closed)? tab(?: (?:that |which )?i (?:just )?closed)?(?: again)?(?: (?:in|on) (?P<b>{_B}))?"
                     rf"|undo(?: the)? clos(?:e|ed|ing)(?: the)?(?: last)? tab(?: (?:in|on) (?P<b2>{_B}))?")
_SEARCH_WORDS = r"(?:search|look up|google)(?: (?:the web|online))?(?: for)?"
_NEW_TAB = [re.compile(p) for p in (
    rf"(?:open|start|make|create)(?: up)? a new (?:(?P<b>{_B}) )?(?:browser )?tab(?: (?:in|on) (?P<b2>{_B}))?"
    rf"(?:,? (?:and|then)|,)+ {_SEARCH_WORDS} (?P<q>.+)",
    rf"{_SEARCH_WORDS} (?P<q>.+?) (?:in|on) a new (?:(?P<b>{_B}) )?(?:browser )?tab(?: (?:in|on) (?P<b2>{_B}))?",
)]
_MUSIC = r"(?:some |my |a |the )?(?:music|songs?|tunes|something|playlist|tracks?)"
_PLAY_IN = [re.compile(p) for p in (
    rf"(?:open|start|launch|fire up)(?: up)? (?P<app>[a-z0-9 ]+?)(?:,? (?:and|then)|,)+ (?:play|put on|start)(?: {_MUSIC})?(?: on it| in it)?",
    rf"(?:play|put on|start) {_MUSIC} (?:on|in|from|with|using) (?P<app>[a-z0-9 ]+?)",
    rf"play (?P<app>spotify)",
)]
_POS = (r"(?P<pos>top left|top right|bottom left|bottom right|upper left|upper right|lower left|lower right|"
        r"left|right|top|bottom|middle|center|centre)")
_SNAP = [re.compile(p) for p in (
    rf"(?:snap|move|put|dock|push|send|place|throw)(?: the| this| my)?(?: (?P<app>[a-z0-9 ]+?))?(?: window| app)? "
    rf"(?:to|on|onto|into|in)(?: the)? {_POS}(?: half| side| corner| part)?(?: of the (?:screen|monitor|display))?",
    rf"(?:move|send|put|throw|drag)(?: the| this| my)?(?: (?P<app>[a-z0-9 ]+?))?(?: window| app)? "
    rf"(?:to|on|onto)(?: the| my)? (?P<pos>(?:other|next|second) (?:screen|monitor|display))",
    rf"(?:center|centre)(?: the| this| my)?(?: (?P<app>[a-z0-9 ]+?))?(?: window| app)?",
)]
_THIS = {"", "this", "it", "that", "current", "this window", "the window", "window", "the current"}
_SHOW_NUMBERS = re.compile(r"(?:show|display|give me|put|turn on)(?: me)?(?: the)? (?:numbers|number labels|labels)"
                           r"(?: on (?:the )?(?:screen|buttons|links|everything|it|this))?|number (?:the )?(?:buttons|links|"
                           r"everything|the screen)|what can i click")
_HIDE_NUMBERS = re.compile(r"(?:hide|clear|remove|turn off|close)(?: the)? (?:numbers|number labels|labels|mouse grid|grid)"
                           r"|stop showing (?:the )?(?:numbers|grid)")
_SHOW_GRID = re.compile(r"(?:show|display|open|turn on|bring up)(?: me)?(?: the| a)? (?:mouse )?grid|mouse grid")
_GRID_CLICK = re.compile(r"(?P<kind>double |right )?click(?: on)?(?: number| box)?(?: (?P<n>\d|[a-z]+))?")
_GRID_ZOOM = re.compile(r"(?:zoom(?: in)?(?: to| on| into)?|go(?: to)?|number|box) (?P<n>\d|[a-z]+)|(?P<n2>\d|[a-z]+)")
SMALL_NUMBERS = {w: i for i, w in enumerate(("zero one two three four five six seven eight nine ten eleven twelve "
                                              "thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty").split())}
SMALL_NUMBERS.update({"to": 2, "too": 2, "for": 4, "won": 1, "ate": 8})
_CLICK_NUMBER = re.compile(r"(?:click|press|tap|choose|select|pick|open)(?: on)?(?: number| item| link| button)? "
                           r"(?P<n>\d{1,3}|[a-z]+)|(?:number) (?P<n2>\d{1,3}|[a-z]+)")


def _cell(word: str) -> Optional[int]:
    n = int(word) if word and word.isdigit() else SMALL_NUMBERS.get(word or "")
    return n if n and 1 <= n <= 9 else None


def _browser_steps(named: str = "") -> Optional[list]:
    """Bring the named browser (or the one in use) to the front, or open it."""
    exe = BROWSER_WORDS.get(named or "")
    if not exe:
        front = tools.snapshot()
        if front and front.exe in policy.BROWSERS:
            return []
        windows = [tools.snapshot(h) for h, _ in tools._top_windows()]
        exe = next((w.exe for w in windows if w and w.exe in policy.BROWSERS), "") or tools.default_browser() or "chrome"
    front = tools.snapshot()
    if front and front.exe == exe:
        return []
    name = tools.APP_NAMES.get(exe, exe)
    return [("focus_window", {"title_contains": name})] if tools.windows_of(exe) else [("open_app", {"name": name})]


def _stage3(t: str) -> Optional[list]:
    m = _REOPEN.fullmatch(t)
    if m:
        return _browser_steps(m.group("b") or m.group("b2")) + [("press_keys", {"keys": "ctrl+shift+t"})]
    for pattern in _NEW_TAB:
        m = pattern.fullmatch(t)
        if m and not _NOT_A_QUERY.fullmatch(m.group("q")):
            return _browser_steps(m.group("b") or m.group("b2")) + [
                ("press_keys", {"keys": "ctrl+t"}), ("type_text", {"text": m.group("q"), "press_enter": True})]
    for pattern in _PLAY_IN:
        m = pattern.fullmatch(t)
        if m:
            app = tools.resolve_app(m.group("app"))
            if not app or tools.APP_ALIASES.get(app.lower(), app.lower()) in policy.BROWSERS:
                return None  # "play music on YouTube" is a website: the AI handles it
            exe = tools.APP_ALIASES.get(app.lower(), app.lower())
            show = ("focus_window", {"title_contains": app}) if tools.windows_of(app) or tools.windows_of(exe) \
                else ("open_app", {"name": app})
            return [show, ("media_control", {"action": "play", "app": app})]
    for pattern in _SNAP:
        m = pattern.fullmatch(t)
        if m:
            pos = m.groupdict().get("pos") or "center"
            name = (m.group("app") or "").strip()
            if name in _THIS:
                return [("snap_window", {"position": pos})]
            app = tools.resolve_app(name)
            return [("focus_window", {"title_contains": app}), ("snap_window", {"position": pos})] if app else None
    if _SHOW_GRID.fullmatch(t):
        return [("show_grid", {})]
    if tools.grid_showing():
        m = _GRID_CLICK.fullmatch(t)
        if m:
            n = _cell(m.group("n")) if m.group("n") else None
            if m.group("n") and not n:
                return None
            x, y = tools.grid_point(n)
            kind = (m.group("kind") or "").strip()
            return [("_use_grid", {}), ("click_at", {"x": x, "y": y, "double": kind == "double", "right": kind == "right"}),
                    ("_hide_numbers", {})]
        m = _GRID_ZOOM.fullmatch(t)
        if m and _cell(m.group("n") or m.group("n2")):
            return [("grid_zoom", {"cell": _cell(m.group("n") or m.group("n2"))})]
    if _SHOW_NUMBERS.fullmatch(t):
        return [("show_numbers", {})]
    if _HIDE_NUMBERS.fullmatch(t):
        return [("_hide_numbers", {})]
    m = _CLICK_NUMBER.fullmatch(t)
    if m and tools.numbers_showing():
        word = m.group("n") or m.group("n2")
        n = int(word) if word.isdigit() else SMALL_NUMBERS.get(word)
        if n:
            return [("_use_numbers", {}), ("click_element", {"index": n - 1}), ("_hide_numbers", {})]
    return None


CLOSING = {"close_window", "close_app_windows"}
_SPLIT = re.compile(r"\s*(?:,\s*)?\b(?:and then|and also|then|and|after that|also)\b\s*|\s*,\s*")


def _single(t: str) -> Optional[list]:
    if re.fullmatch(r"close (?:this|the|the current) window", t):
        return [("close_window", {})]
    if re.fullmatch(r"close (?:this|the|the current) tab", t):
        return [("press_keys", {"keys": "ctrl+w"})]
    for matcher in (_stage3, *MATCHERS):
        plan = matcher(t)
        if plan:
            return plan
    return None


def _chain(t: str) -> Optional[list]:
    """Two to four simple commands in a row, e.g. "open Notepad and set the volume to 20". All of them must be
    understood, or the whole request goes to the AI."""
    parts = [p.strip(" ,") for p in _SPLIT.split(t) if p and p.strip(" ,")]
    if not 2 <= len(parts) <= 4:
        return None
    plan = []
    for part in parts:
        steps = _single(part)
        if not steps or any(n.startswith("_") or n in CLOSING or (n, a.get("keys")) == ("press_keys", "ctrl+w")
                            for n, a in steps):
            return None  # closing something stays a request of its own
        plan += steps
    return plan


STOP_WORDS = {"stop", "cancel", "never mind", "nevermind", "stop it", "forget it", "abort", "nothing", "no"}


def match(text: str) -> Optional[list[tuple[str, dict]]]:
    t = normalize(text)
    if t in STOP_WORDS or intent.is_withdrawn(text):
        return [("_stop", {})]
    from . import help as help_card
    if help_card.asked(t):
        return [("_help", {})]
    if intent.is_read_only(text):  # questions, "don't ...", quoted commands
        plan = _system(t)
        return plan if plan and plan[0][0] in policy.OBSERVE and not text.strip().startswith(('"', "“", "'", "‘")) else None
    if plan := _stage3(t):  # before searches: "search for cats in a new Chrome tab"
        return plan
    if found := _search(text):
        return [("open_url", {"url": SEARCH_URLS[found[0]] + quote_plus(found[1])})]
    if re.search(r"[.?!]\s+\S", names.PREFIX.sub("", text.strip())):
        return None  # more than one sentence
    t = re.sub(r"(screenshot|screen ?grab) and save it$", r"\1", t)
    if not t or len(t) > 90:
        return None  # long requests go to the AI
    if _MULTI.search(t):
        return _chain(t)  # several simple commands, or the AI
    return _single(t) if len(t) <= 60 else None


def _reply(name: str, args: dict, outcome: policy.Outcome) -> str:
    if outcome.ends_request:
        return policy.ending(outcome)
    if not outcome.ok:
        if name == "focus_window" and "no open window" in outcome.message:
            return f"{args['title_contains']} isn't open right now. Say open {args['title_contains']} to start it."
        if name == "close_app_windows" and "no open windows" in outcome.message:
            if tools._running_without_window(args["app"]):
                return f"{args['app']} has no window on this desktop. Say switch to {args['app']} first."
            return f"{args['app']} isn't open."
        from .plain import say
        return say(outcome.message)
    if name == "press_keys":
        return {"ctrl+w": "Closed the tab.", "ctrl+shift+t": "Reopened your last closed tab.",
                "ctrl+t": "Opened a new tab."}.get(policy.normal_keys(args["keys"]), f"Pressed {args['keys']}.")
    if name == "type_text":
        return f"Searched for {args['text']}." if args.get("press_enter") else f"Typed {args['text']}."
    if name == "media_control" and args.get("app") and outcome.message == "Playing.":
        return f"Playing music in {args['app']}."
    if name == "open_app":
        return f"Opened {args['name']}."
    if name == "focus_window":
        return f"Switched to {args['title_contains']}."
    if name == "open_url":
        for site, start in SEARCH_URLS.items():
            if args["url"].startswith(start):
                return f"Here's what {SITE_NAMES[site]} has for {unquote_plus(args['url'][len(start):])}."
        return f"Opening {args['url'].split('//')[-1].removeprefix('www.')}."
    if name == "snap_window":
        return outcome.message.replace("Moved '", "Moved “").replace("' to", "” to") if outcome.message else "Done."
    return outcome.message


def _summary(done: list) -> str:
    """One sentence per step that changed something. Getting a window to the front is only worth saying alone."""
    said = [text for name, text in done if name not in ("focus_window", "open_app") or len(done) == 1]
    if not said:
        said = [text for _, text in done]
    if len(done) > 1 and done[0][0] == "open_app":
        said.insert(0, done[0][1])
    return " ".join(said)


class Reply(str):
    """What to say, plus how it went: ok, failed, declined, cancelled, blocked or unknown."""
    status = "ok"

    @classmethod
    def of(cls, text: str, status: str = "ok") -> "Reply":
        reply = cls(text)
        reply.status = status
        return reply


def try_handle(text: str, confirm: Callable[[str], bool], on_event: Optional[EventFn] = None,
               stopped: Callable[[], bool] = lambda: False) -> Optional[Reply]:
    """Run the command if it's a simple one, or a few simple ones in a row. None means only "no match": once an
    action was tried, it is never handed to the AI, which could do it a second time. Each step is checked before the
    next one starts, and the reply says exactly which steps worked."""
    plan = match(text)
    if not plan:
        return None
    emit = on_event or (lambda kind, data: None)
    tools.begin_request(text, stopped)
    if plan[0][0] == "_stop":
        return Reply.of("Okay.")
    if plan[0][0] == "_help":
        from . import help as help_card
        emit("help", {})
        return Reply.of(help_card.spoken())
    done = []
    for name, args in plan:
        if name == "_use_grid":
            if not tools.use_grid():
                return Reply.of("The grid is out of date. Say show grid again.", "failed")
            continue
        if name == "_use_numbers":
            if not tools.use_numbers():
                return Reply.of("The numbers are out of date. Say show numbers again.", "failed")
            continue
        if name == "_hide_numbers":
            tools.hide_numbers()
            emit("numbers", {"marks": []})
            if not done:
                return Reply.of("Okay, numbers hidden.")
            continue
        emit("tool", {"name": name, "args": args, "label": tools.label(name, args), "fast": True})
        outcome = policy.perform(name, args, confirm)
        emit("tool_result", {"name": name, "result": outcome.message, "status": outcome.status})
        if name == "show_numbers" and outcome.ok:
            emit("numbers", {"marks": outcome.extra or []})
        if name in ("show_grid", "grid_zoom") and outcome.ok:
            emit("grid", {"cells": outcome.extra or []})
        if not outcome.ok:
            failed = _reply(name, args, outcome)
            if not done:
                return Reply.of(failed, outcome.status)
            # Honest partial result: what worked, then what didn't. Nothing after it is tried.
            return Reply.of(f"{_summary(done)} But the next step didn't work. {failed}",
                            outcome.status if outcome.ends_request else "failed")
        done.append((name, _reply(name, args, outcome)))
    return Reply.of(_summary(done))
