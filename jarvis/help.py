""""What can I say?": ten commands our tests show work every time, as a card and a short spoken answer.
tests/test_prototype.py checks that each one is still an instant command."""
import re

from . import config
from .plat import MAC_WORDS

# (what to say, what it does). Each one is handled instantly, without the AI.
COMMANDS = [
    ("Open Notepad", "Opens any app by name"),
    ("Switch to Chrome", "Brings an open app to the front"),
    ("Open a new Chrome tab and search for cat videos", "Searches the web"),
    ("Set the volume to 30", "Also: mute, unmute, volume up"),
    ("Open Spotify and play some music", "Also: pause the music, next song"),
    ("Snap this window to the left", "Also: right, top, or move Chrome to the right"),
    ("Take a screenshot", "Saved in Pictures, Screenshots"),
    ("What time is it", "Also: what's the date"),
    ("Remind me in 10 minutes to stretch", "Also: set a timer for 5 minutes"),
    ("Show numbers", "Then say click and a number to click by voice"),
]
if MAC_WORDS:
    COMMANDS[0] = ("Open Notes", "Opens any app by name")
    COMMANDS[2] = ("Open a new Safari tab and search for cat videos", "Searches the web")
SPOKEN = ("You can open and switch apps, search the web, change the volume, play music, move windows, take "
          "screenshots, set timers and reminders, and click by voice. I've put a list on the screen.")
# While extra features are off, "Show numbers" makes way for another instant command.
PLAIN_SWAP = ("Minimize this window", "Also: maximize, or close this tab")
SPOKEN_PLAIN = ("You can open and switch apps, search the web, change the volume, play music, move windows, take "
                "screenshots, and set timers and reminders. I've put a list on the screen.")


def commands() -> list:
    return list(COMMANDS) if config.EXTRAS else [PLAIN_SWAP if say == "Show numbers" else (say, note)
                                                 for say, note in COMMANDS]


def spoken() -> str:
    return SPOKEN if config.EXTRAS else SPOKEN_PLAIN


_ASKED = re.compile(r"(?:what can (?:i|you) (?:say|do|ask)(?: you)?|what (?:commands|things) can i (?:say|use)|"
                    r"what do you do|help|show (?:me )?(?:the )?commands|list (?:the |your )?commands)")


def asked(normalized: str) -> bool:
    return bool(_ASKED.fullmatch(normalized))
