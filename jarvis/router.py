"""The one way a request is carried out: instant commands first, then the AI. Used by the app, text mode and evals."""
from __future__ import annotations

from typing import Callable, Optional

from . import config, extras, fastpath, personal
from .fastpath import EventFn, Reply


def handle(text: str, agent, confirm: Callable[[str], bool], stopped: Callable[[], bool] = lambda: False,
           on_event: Optional[EventFn] = None, fast: Optional[bool] = None) -> Reply:
    if stopped():
        return Reply.of("Stopped.", "cancelled")
    if not extras.on() and (feature := extras.asked_for(text)):
        return Reply.of(extras.off_reply(feature), "blocked")
    # Memory, timers, reminders and routines are always understood here, never by the AI.
    reply = personal.handle(text, confirm, on_event, stopped)
    if reply is not None:
        return reply
    if config.FAST_PATH if fast is None else fast:
        reply = fastpath.try_handle(text, confirm, on_event, stopped)
        if reply is not None:
            return reply
    return agent.run(text, confirm=confirm, stopped=stopped, on_event=on_event)
