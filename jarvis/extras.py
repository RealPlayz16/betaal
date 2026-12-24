""""Show extra features" (Settings, Advanced), off by default. When it is off, the mouse grid, show numbers, routines and the AI model
picker are hidden everywhere, and asking for one gets a reply that says how to turn them back on. Nothing saved is
deleted: routines stay in their file and come back when the switch is turned on. Confirmations, Stop, mute and
reminders don't depend on this switch."""
import re

from . import config

TOOLS = {"show_grid", "grid_zoom", "show_numbers"}  # the AI doesn't get these while extras are off
_HOW = "To use it, open Settings, go to Advanced and turn on Show extra features."
_ASKS = [
    ("mouse grid", re.compile(r"\b(?:show|open|use|start|bring up)(?: me)?(?: the| a)?(?: mouse)? grid\b|\bmouse grid\b|"
                              r"\bgrid (?:mode|zoom)\b")),
    ("show numbers", re.compile(r"\b(?:show|put|add|display)(?: me)?(?: the)? numbers\b|\bclick (?:by )?numbers?\b")),
    # Only requests about Betaal's routines: "type my morning routine" or "what's a good routine" are not.
    ("routines", re.compile(r"^(?:please )?(?:(?:create|make|add|set up|save|new|delete|remove|forget|list|show|start|"
                            r"run|edit|change|rename)\b.*\broutines?\b|(?:what|which)(?: are)?(?: all)?(?: of)? "
                            r"(?:my|the|your) routines\b)")),
    ("AI model picker", re.compile(r"\b(?:switch|change|swap|pick|choose|select|use)(?: to)?(?: (?:a|the|your|another|"
                                   r"different|a different))? (?:ai |language )?(?:model|brain)s?\b")),
]


def on() -> bool:
    return config.EXTRAS


def off_reply(feature: str) -> str:
    return f"{feature[:1].upper() + feature[1:]} is an extra feature, and extra features are turned off. {_HOW}"


def asked_for(text: str):
    """The extra feature a request asks for, or None."""
    t = text.lower()
    for feature, pattern in _ASKS:
        if pattern.search(t):
            return feature
    return None
