"""Instant handling of common, simple commands without the AI model.

Each pattern turns a sentence into one tool call. Anything not matched with confidence returns None,
and the request goes to the AI as before. Risky actions (closing) still ask the user first.
"""
from __future__ import annotations

import logging
import re
from typing import Callable, Optional
from urllib.parse import quote_plus, unquote_plus

from . import intent, policy, tools

log = logging.getLogger(__name__)

EventFn = Callable[[str, dict], None]

_FILLER = re.compile(r"^(?:hey jarvis|jarvis|okay|ok|please|can you|could you|would you|will you|i want you to|"
                     r"go ahead and|just|now)\b[\s,]*", re.IGNORECASE)
_TRAIL = re.compile(r"[\s,]*\b(?:please|for me|right now|now|jarvis|thanks|thank you)$", re.IGNORECASE)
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
    if re.fullmatch(r"(?:mute|silence)(?: the| my)?(?: sound| volume| audio| speakers| computer| pc)?", t):
        return [("set_volume", {"mute": True})]
    if re.fullmatch(r"unmute(?: the| my)?(?: sound| volume| audio| speakers| computer| pc)?|turn (?:the )?sound (?:back )?on", t):
        return [("set_volume", {"mute": False})]
    return None


def _media(t: str):
    thing = r"(?: the| this| my)?(?: music| song| track| video| playback| spotify| youtube| audio)?"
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
    if re.fullmatch(r"lock(?: the| my)?(?: computer| pc| screen| laptop| windows| workstation)?", t):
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
    said = re.sub(r"^\W*(?:hey )?jarvis\W+", "", said.strip(), flags=re.IGNORECASE)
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
        if m := re.fullmatch(r"(.+?) (?:on|in|with|using) (?:google )?(chrome|edge|microsoft edge|firefox|brave)", query):
            if tools.APP_ALIASES.get(m[2], m[2]) != tools.default_browser():
                return None  # the link would open in the other browser
            query = m[1]
        place = re.search(r"\b(?:on|in|with|using) (?:the |my )?([\w ]+)$", query)
        if place and (tools.resolve_app(place[1]) or place[1] in tools.WEBSITES or
                      re.search(r"\b(?:files?|folders?|computer|pc|laptop|page|tab|window|settings|documents?|downloads|browser|bar)\b", place[1])):
            return None  # not a web search, or a place this can't search
        if re.match(r"(?:my|this|the) (?:files?|folders?|computer|pc|laptop|page|tab|window|settings|documents?|downloads)\b", query):
            return None
    query = query.strip(" ,'")
    if not query or len(query) > 120 or _NOT_A_QUERY.fullmatch(query) or query in WEBSITE_URLS or _THEN_MORE.search(query):
        return None
    return site or _site_in_front(), query


MATCHERS = (_volume, _media, _system, _apps)


STOP_WORDS = {"stop", "cancel", "never mind", "nevermind", "stop it", "forget it", "abort", "nothing", "no"}


def match(text: str) -> Optional[list[tuple[str, dict]]]:
    t = normalize(text)
    if t in STOP_WORDS or intent.is_withdrawn(text):
        return [("_stop", {})]
    if intent.is_read_only(text):  # questions, "don't ...", quoted commands
        plan = _system(t)
        return plan if plan and plan[0][0] in policy.OBSERVE and not text.strip().startswith(('"', "“", "'", "‘")) else None
    if re.fullmatch(r"close (?:this|the|the current) window", t):
        return [("close_window", {})]
    if re.fullmatch(r"close (?:this|the|the current) tab", t):
        return [("press_keys", {"keys": "ctrl+w"})]
    if found := _search(text):
        return [("open_url", {"url": SEARCH_URLS[found[0]] + quote_plus(found[1])})]
    if re.search(r"[.?!]\s+\S", re.sub(r"^\W*(?:hey )?jarvis\W+", "", text.strip(), flags=re.IGNORECASE)):
        return None  # more than one sentence
    t = re.sub(r"(screenshot|screen ?grab) and save it$", r"\1", t)
    if not t or len(t) > 60 or _MULTI.search(t):
        return None  # long or multi-step requests go to the AI
    for matcher in MATCHERS:
        plan = matcher(t)
        if plan:
            return plan
    return None


def _reply(name: str, args: dict, outcome: policy.Outcome) -> str:
    if outcome.ends_request:
        return policy.ending(outcome)
    if not outcome.ok:
        if name == "focus_window" and "no open window" in outcome.message:
            return f"{args['title_contains']} isn't open right now. Say open {args['title_contains']} to start it."
        if name == "close_app_windows" and "no open windows" in outcome.message:
            return f"{args['app']} isn't open."
        return outcome.message.removeprefix("Error: ").split(". ")[0].rstrip(".").capitalize() + "."
    if name == "press_keys":
        return "Closed the tab."
    if name == "open_app":
        return f"Opened {args['name']}."
    if name == "focus_window":
        return f"Switched to {args['title_contains']}."
    if name == "open_url":
        for site, start in SEARCH_URLS.items():
            if args["url"].startswith(start):
                return f"Here's what {SITE_NAMES[site]} has for {unquote_plus(args['url'][len(start):])}."
        return f"Opening {args['url'].split('//')[-1].removeprefix('www.')}."
    return outcome.message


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
    """Run the command if it's a simple one. None means only "no match": once an action was tried, it is never
    handed to the AI, which could do it a second time."""
    plan = match(text)
    if not plan:
        return None
    emit = on_event or (lambda kind, data: None)
    tools.begin_request(text, stopped)
    name, args = plan[0]
    if name == "_stop":
        return Reply.of("Okay.")
    emit("tool", {"name": name, "args": args, "label": tools.label(name, args), "fast": True})
    outcome = policy.perform(name, args, confirm)
    emit("tool_result", {"name": name, "result": outcome.message, "status": outcome.status})
    return Reply.of(_reply(name, args, outcome), outcome.status)
