"""What Betaal says when it can't do something. The tools speak to the AI in precise terms ("Error: not typing. Keyboard
focus is on a button..."); people hear a plain sentence with one useful next step instead. This only changes words:
the checks behind them, and whether anything happened, stay exactly as they were."""
import re

from .plat import MAC_WORDS, SYSTEM, TRAY

HELP = "Say \u201cwhat can I say?\u201d to hear what I can do."
TYPE_GUARD = ("I didn't type anything, because I only type when you say what to type. "
              "Try \u201ctype hello in Notepad\u201d or \u201csearch for cat videos\u201d.")
NOT_DONE = "I can't do that yet, so nothing was changed. " + HELP
LOST = "I can't do that one yet. Try asking in a shorter way, like \u201copen Notepad\u201d."
CRASHED = "Something went wrong on my side, so I stopped. If it keeps happening, use Report a problem in the " + TRAY + " menu."

_APPS = "Applications folder" if MAC_WORDS else "Start menu"
_BROWSERS = "Safari or Chrome" if MAC_WORDS else "Chrome or Edge"
_RULES = [
    (r"no installed app matches '(?P<x>[^']+)'",
     "I can't find an app called {x}. Check its name in the " + _APPS + ", or say \u201csearch for {x}\u201d."),
    (r"started '(?P<x>[^']+)', but its window didn't appear",
     "{x} is taking a while to open. Give it a moment, then say \u201cswitch to {x}\u201d."),
    (r"'(?P<x>[^']+)' is open, but Windows didn't let it come to the front",
     SYSTEM + " wouldn't let me bring {x} to the front. Click it once, then ask again."),
    (r"Windows didn't let '(?P<x>[^']*)' come to the front",
     SYSTEM + " wouldn't let me bring that window to the front. Click it once, then ask again."),
    (r"the browser didn't accept",
     "The browser didn't open that page. Check that " + _BROWSERS + " works, then ask again."),
    (r"asked \d+ (?P<x>.+?) window\(s\) to close, but \d+ stayed open",
     "Some {x} windows stayed open. They may be asking you to save."),
    (r"already has the user's text",
     "I didn't type, because that window already has your text in it. Open a new document first, then ask again."),
    (r"password box", "I never type into password boxes. Please type it yourself."),
    (r"Focus is on the web page|Keyboard focus is on a",
     "I didn't type, because no text box is selected. Click the box first, then ask again."),
    (r"isn't a key Windows knows", "I don't know that key. Try a key like Enter, Escape or Tab."),
    (r"unknown position",
     "I can move windows to the left, right, top, bottom, a corner, the center or the next screen."),
    (r"unknown media action", "I can play, pause, skip to the next track or go back one."),
    (r"unknown window state", "I can minimize, maximize or restore a window."),
    (r"Those windows were already gone or had changed",
     "Those windows had already closed or changed, so I left them alone."),
]


def say(message: str) -> str:
    """The sentence for people. Messages already written for people pass through, minus any "Error:" prefix."""
    text = str(message or "")
    for pattern, reply in _RULES:
        m = re.search(pattern, text)
        if m:
            return reply.format(**{k: v.strip() for k, v in m.groupdict().items()})
    text = re.sub(r"^Error:\s*(?:not \w+\.\s*)?", "", text)
    first = text.split(". ")[0].rstrip(".")
    return (first[:1].upper() + first[1:] + ".") if first else NOT_DONE
