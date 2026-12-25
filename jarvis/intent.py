"""What the user's own words allow. Pure text logic, so it can't be influenced by what's on screen."""
from __future__ import annotations

import re

from . import names
from .plat import MAC_WORDS

ACTION_VERBS = (r"open|close|quit|exit|switch|go to|go back|type|write|enter|click|search|play|pause|stop|minimi[sz]e|"
                r"maximi[sz]e|start|launch|run|scroll|turn|set|mute|unmute|press|hit|select|copy|paste|save|send|submit|"
                r"delete|remove|move|create|make|lock|take|put|bring|focus|refresh|reload|reopen|skip|shut|restart")
_FILLER = re.compile(rf"^(?:(?:{names.NAME}|okay|ok|please|can you|could you|would you|will you)\b[\s,]*)+")
_NEGATED = re.compile(r"^(?:please )?(?:don't|dont|do not|never|you shouldn't|i don't want you to)\b")
_ALWAYS_QUESTION = re.compile(r"^(?:how|why|explain)\b")
_QUESTION = re.compile(
    r"^(?:what|what's|whats|which|who|who's|whose|when|where|where's|is|are|am|was|were|does|did|has|"
    r"do (?:i|you|we|they)|have (?:i|you|we|they)|describe|read|tell me|summari[sz]e|list|count)\b")
_CORRECTION = re.compile(r"[,.?!]\s*(?:no|never ?mind|cancel(?: that| it)?|forget it|wait,? no|stop|actually (?:no|cancel))\W*$")
_QUOTED = re.compile(r"^\s*[\"“'‘].+[\"”'’]\s*[.!?]?\s*$", re.DOTALL)


def plain(text: str) -> str:
    return _FILLER.sub("", re.sub(r"\s+", " ", text.lower().replace("’", "'")).strip()).strip()


def is_withdrawn(text: str) -> bool:
    """"Open Calculator? No." - the user took it back."""
    return bool(_CORRECTION.search(plain(text)))


def is_read_only(text: str) -> bool:
    """True if the user asked a question, said not to do something, or only quoted a command.
    Such requests may look at the screen but never change anything."""
    t = plain(text)
    if _QUOTED.match(text) or _NEGATED.match(t):
        return True
    if not (_QUESTION.match(t) or _ALWAYS_QUESTION.match(t)):
        return False
    splitter = r"[.?!;]+\s*|\bthen\b" if _ALWAYS_QUESTION.match(t) else r"[.?!;,]+\s*|\bthen\b|\band\b"
    clauses = [c.strip() for c in re.split(splitter, t) if c.strip()]
    return not any(re.match(rf"(?:please |also |and )*(?:{ACTION_VERBS})\b", c) for c in clauses[1:])


# Words that point at this computer, or at something only a tool can tell.
_PC = re.compile(
    r"\b(?:screen|desktop|windows?|tabs?|apps?|applications?|programs?|browser|taskbar|clipboard|cursor|mouse|keyboard|"
    r"files?|folders?|documents?|downloads?|screenshots?|settings?|volume|brightness|battery|wi-?fi|bluetooth|computer|pc|mac|macbook|dock|"
    r"laptop|website|page|emails?|inbox|messages?|notifications?|selected|highlighted|open|opened|running|installed|"
    r"now playing|(?:what's|what is|is anything) playing|what time|the time|the date|today|tonight|tomorrow|"
    r"what day|my|did you|have you|were you|you just)\b")
_POINTING = re.compile(r"\b(?:this|that|these|those|it|here|there)\b")
_SMALL_TALK = re.compile(r"^(?:give me|hi|hello|good (?:morning|afternoon|evening)|thanks|thank you|let's (?:talk|chat)|"
                         r"i(?:'m| am) (?:bored|sad|happy|tired)|who are you|what can you do)\b")

_TALE = re.compile(r"^tell me (?:a|an|another|some)(?: \w+){0,3} (?:jokes?|story|stories|poems?|facts?|riddles?)\b")


_ALSO = re.compile(r"^(?:(?:and|but|so|well|then)\b[\s,]*)+")
_MORE = re.compile(r"^(?:(?:what|how) about\b|give me (?:an?|another|one|some|more)\b|(?:an?other|one more)\b|"
                   r"tell me more\b|go on$|continue$|really$)")


def is_chat(text: str, chatting: bool = False) -> bool:
    """A question or a chat that has nothing to do with this computer, so it is answered without any tools.
    When unsure, False: the normal route can look at the screen. `chatting`: the last turn was one too, so
    "how does it work?" means the topic and not the screen."""
    t = plain(text)
    if chatting:
        t = _ALSO.sub("", t)
    if is_withdrawn(text) or _QUOTED.match(text) or _NEGATED.match(t):
        return False
    if re.search(rf"[.?!;,]\s*(?:please |also |and |then )*(?:{ACTION_VERBS})\b|\b(?:and|then) (?:{ACTION_VERBS})\b", t):
        return False
    if _TALE.match(t):
        return True
    if _PC.search(t) or named_apps(t) or any(re.search(rf"\b{re.escape(app)}\b", t) for app in _APP_WORDS):
        return False
    if not chatting and _POINTING.search(t) and not _SMALL_TALK.match(t):
        return False
    if chatting and _MORE.match(t.rstrip(" .!?")):
        return True
    return is_read_only(t) or bool(_SMALL_TALK.match(t))


def sounds_like_a_command(text: str) -> bool:
    """Worth a question on screen, unlike talk that was not meant for Jarvis."""
    return bool(re.match(rf"(?:{ACTION_VERBS})\b", plain(text))) or is_read_only(text)


# Spoken names that clearly mean an app, and its .exe. Everyday words ("word", "code", "google") need more context.
_APP_WORDS = {
    "google chrome": "chrome", "chrome": "chrome", "microsoft edge": "msedge", "edge": "msedge", "firefox": "firefox",
    "brave": "brave", "notepad": "notepad", "vs code": "code", "vscode": "code", "visual studio code": "code",
    "spotify": "spotify", "discord": "discord", "whatsapp": "whatsapp", "microsoft word": "winword",
    "excel": "excel", "powerpoint": "powerpnt", "outlook": "outlook", "file explorer": "explorer",
}
if MAC_WORDS:
    from .mac.apps import CLEAR_NAMES
    _APP_WORDS.update(CLEAR_NAMES)
_APP_TARGET = re.compile(
    r"\b(?:in|into|inside|on|to|using|with|open|launch|start|new|close|quit|focus)\s+(?:the |a |my |all |new )*(" +
    "|".join(sorted(map(re.escape, _APP_WORDS), key=len, reverse=True)) + r")\b(?!\+)")


def named_apps(text: str) -> set[str]:
    """Programs the user told Jarvis to act in ("type hi in VS Code" -> {"code"})."""
    return {_APP_WORDS[m] for m in _APP_TARGET.findall(plain(text))}


def mentioned_apps(text: str) -> set[str]:
    """Every known program the request mentions, however it's phrased ("move Chrome to the left" -> {"chrome"})."""
    t = plain(text)
    return {exe for word, exe in _APP_WORDS.items() if re.search(rf"\b{re.escape(word)}\b(?!\+)", t)}


def asked_for_key(text: str, keys: str) -> bool:
    """The user literally said "press enter"."""
    spoken = re.escape(keys.lower().replace(" ", "")).replace(r"\+", r"[\s+]*(?:plus )?")
    return bool(re.search(rf"\b(?:press|hit|push)\s+(?:the )?{spoken}\b", plain(text)))


_CLAIM = re.compile(
    r"\b(?:done|opened|closed|switched|typed|wrote|written|sent|searched|clicked|pressed|played|playing|paused|muted|"
    r"unmuted|saved|deleted|minimi[sz]ed|maximi[sz]ed|locked|reopened|refreshed|submitted|copied|pasted|started)\b")
_DENIAL = re.compile(r"\b(?:not|n't|didn't|couldn't|can't|cannot|unable|failed|wasn't|isn't|haven't|no)\b|\?\s*$")


def claims_success(reply: str) -> bool:
    r = reply.lower().replace("’", "'")
    return bool(_CLAIM.search(r)) and not _DENIAL.search(r)
