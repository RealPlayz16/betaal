"""Spoken commands for memory, timers, reminders and routines. They are understood here, without the AI, so a
remembered note or a routine step can never become an instruction the AI follows.

handle() returns None when the words aren't one of these commands.
"""
from __future__ import annotations

import re
import time
from typing import Callable, Optional

from . import memory, names, reminders, routines
from .fastpath import Reply
from .reminders import CLOCK, DURATION


def _plain(text: str) -> str:
    """Tidied, with its capitals kept. Match on .lower() of it: the two line up letter for letter."""
    t = text.strip().replace("’", "'").replace("“", "").replace("”", "")
    t = re.sub(r"\b([ap])\.\s?m\b\.?", lambda m: m.group(1).lower() + "m", t, flags=re.I)
    t = re.sub(r"[\"!?]+|\.(?!\d)", " ", t)
    t = re.sub(r"\s+", " ", t).strip(" ,")
    t = names.PREFIX.sub("", t)  # "Hey Betaal," however speech recognition spelled it
    t = re.sub(r"^(?:okay,? |ok,? |please,? |can you |could you |would you )+", "", t, flags=re.I)
    return re.sub(r"(?:,? please| for me| thanks| thank you)+$", "", t, flags=re.I).strip(" ,")


def _cased(m: re.Match, group: str) -> str:
    """A group of a match made on the lowercase text, with the user's capitals."""
    return _said[m.start(group):m.end(group)] if m.group(group) is not None else None


_said = ""


# ---------- memory ----------
_REMEMBER = re.compile(r"(?:please )?(?:remember|note|keep in mind|don't forget)(?: that)? (?P<what>.+)")
_RECALL = re.compile(r"what do you (?:remember|know)(?: about me)?|what have you remembered|"
                     r"what(?:'s| is) in your memory|(?:list|tell me|show me) (?:what you remember|your memory|"
                     r"everything you remember)")
_FORGET_LAST = re.compile(r"forget (?:that|it|what i just said|the last thing(?: i said)?)")
_FORGET_ALL = re.compile(r"forget (?:everything|all of it|all that|it all|everything you remember|all my notes)|"
                         r"(?:clear|wipe|delete|erase) (?:your |my |all )*(?:memory|memories|notes)")
_FORGET = re.compile(r"forget (?:about |what i said about |that i |my )?(?P<what>.+)")
_PRIVATE = re.compile(r"(?:turn |switch |go )?(?:(?P<on>on|into)|(?P<off>off|out of))? ?(?:the )?private mode ?"
                      r"(?:(?P<on2>on)|(?P<off2>off))?|(?P<on3>go private)|(?P<off3>stop being private)")


def _memory(t: str, confirm) -> Optional[Reply]:
    m = _PRIVATE.fullmatch(t)
    if m and any(m.groupdict().values()):
        on = bool(m.group("on") or m.group("on2") or m.group("on3"))
        off = bool(m.group("off") or m.group("off2") or m.group("off3"))
        if on == off:
            return Reply.of("Private mode is on." if memory.private() else "Private mode is off.")
        memory.set_private(on)
        return Reply.of("Private mode is on. I won't remember anything new or use what I remember until you turn "
                        "it off." if on else "Private mode is off.")
    if _RECALL.fullmatch(t):
        if memory.private():
            return Reply.of("Private mode is on, so I'm not using what I remember. Say private mode off first.")
        found = memory.notes()
        if not found:
            return Reply.of("I'm not remembering anything yet. Say remember that, and then the thing.")
        said = "; ".join(n["text"].rstrip(".") for n in found[-5:])
        more = f" And {len(found) - 5} more in Settings, under Memory." if len(found) > 5 else ""
        return Reply.of(f"I remember {len(found)} thing{'s' * (len(found) != 1)}. {said}.{more}")
    if _FORGET_ALL.fullmatch(t):
        count = len(memory.notes())
        if not count:
            return Reply.of("There's nothing to forget.")
        if not confirm(f"forget all {count} thing{'s' * (count != 1)} I remember"):
            return Reply.of("Okay, I'm keeping them.", "declined")
        memory.forget_all()
        return Reply.of("Done. I've forgotten everything you asked me to remember.")
    if _FORGET_LAST.fullmatch(t):
        note = memory.latest()
        if note is None:
            return Reply.of("There's nothing to forget.")
        memory.remove(note["id"])
        return Reply.of(f"Forgotten: {note['text'].rstrip('.')}.")
    if (m := _FORGET.fullmatch(t)) and not re.match(r"(?:it|that|this)\b", m.group("what")):
        found = memory.matching(m.group("what"))
        if not found:
            return Reply.of("I don't remember anything about that.")
        if len(found) > 1 and not confirm(f"forget {len(found)} notes about {m.group('what')}"):
            return Reply.of("Okay, I'm keeping them.", "declined")
        for note in found:
            memory.remove(note["id"])
        return Reply.of(f"Forgotten: {'; '.join(n['text'].rstrip('.') for n in found)}.")
    m = _REMEMBER.fullmatch(t)
    if m and not re.match(r"(?:me |to remind)", m.group("what")):
        what = _cased(m, "what")
        if re.match(r"to ", what):
            what = "I need " + what  # "remember to buy milk" is a note, not a timed reminder
        try:
            note = memory.add(what)
        except ValueError as why:
            return Reply.of(str(why), "failed")
        return Reply.of(f"Got it. I'll remember: {note['text'].rstrip('.')}.")
    return None


# ---------- timers and reminders ----------
_TIMER = re.compile(rf"(?:set|start|make|put on)? ?(?:a |an |the )?(?:timer for (?P<a>{DURATION})|"
                    rf"(?P<b>{DURATION}) timer)(?: timer)?")
_TIMER2 = re.compile(rf"(?:time|count down) (?P<c>{DURATION})")
_REMIND = re.compile(rf"remind me (?:to |that |about )?(?P<what>.+?) (?:in (?P<in>{DURATION})|(?P<at>{CLOCK}))|"
                     rf"remind me (?:in (?P<in2>{DURATION})|(?P<at2>{CLOCK})) (?:to |that |about )?(?P<what2>.+)|"
                     rf"(?:set a )?reminder (?:for |at )?(?:(?P<at3>{CLOCK})|in (?P<in3>{DURATION})) (?:to |that |about |for )?(?P<what3>.+)")
_REMIND_NO_TIME = re.compile(r"remind me (?:to |that |about )?(?P<what>.+)")
_LIST = re.compile(r"(?:what|which|list|show|tell me)(?: are| do i have| about)? ?(?:all )?(?:my |the |any )?"
                   r"(?:timers?|reminders?|timers and reminders|reminders and timers)(?: do i have| are there| are set)?(?: set)?|"
                   r"how (?:long|much time)(?: is)? (?:left|is left|remains)(?: on (?:my |the )?timer)?|"
                   r"(?:do i have|are there) any (?:timers?|reminders?)(?: set)?")
_CANCEL = re.compile(r"(?:cancel|stop|delete|remove|clear|turn off)(?: the| my)? (?P<what>.+?)")
_CANCEL_ALL = re.compile(r"(?:cancel|delete|remove|clear)(?: all| every one of)?(?: of)? (?:the |my )?"
                         r"(?:timers and reminders|reminders and timers|all (?:my )?(?:timers|reminders)|"
                         r"timers|reminders)")


def _what(text: str) -> str:
    return re.sub(r"^(?:to |that |about )", "", text.strip(" ,")).rstrip(" .")


def _times(t: str, confirm, now: float) -> Optional[Reply]:
    m = _TIMER.fullmatch(t) or _TIMER2.fullmatch(t)
    if m:
        spoken = next(g for g in m.groups() if g)
        seconds = reminders.seconds_in(spoken)
        if seconds is None or seconds < 1:
            return Reply.of("How long should the timer be?", "failed")
        length = reminders.length_words(seconds)
        try:
            reminders.add("timer", now + seconds, length=length, now=now)
        except ValueError as why:
            return Reply.of(str(why), "failed")
        return Reply.of(f"Timer set for {spoken}.")
    m = _REMIND.fullmatch(t)
    if m:
        g = m.groupdict()
        what = _what(next((_cased(m, k) for k in ("what", "what2", "what3") if g[k]), ""))
        within, at = g["in"] or g["in2"] or g["in3"], g["at"] or g["at2"] or g["at3"]
        due = now + reminders.seconds_in(within) if within and reminders.seconds_in(within) else (
            reminders.at_time(at, now) if at else None)
        if due is None:
            return Reply.of("When should I remind you? For example, in 10 minutes or at 5 PM.", "failed")
        if not what:
            return Reply.of("What should I remind you about?", "failed")
        if (why := memory.secret_reason(what)) is not None:
            return Reply.of(f"I won't keep that in a reminder, because {why}.", "failed")
        try:
            reminders.add("reminder", due, text=what, now=now)
        except ValueError as why:
            return Reply.of(str(why), "failed")
        return Reply.of(f"Okay, I'll remind you to {what} " +
                        (f"in {reminders.left({'due': due}, now)}." if within else f"at {reminders.clock(due, now)}."))
    if (m := _REMIND_NO_TIME.fullmatch(t)) and not _LIST.fullmatch(t):
        return Reply.of("When should I remind you? Say it again with a time, like in 10 minutes or at 5 PM.", "failed")
    if _LIST.fullmatch(t):
        found = reminders.items()
        if not found:
            return Reply.of("You don't have any timers or reminders.")
        said = "; ".join(
            f"{reminders.name(i)}, {reminders.left(i, now)} left" if i["kind"] == "timer"
            else f"{reminders.name(i)} at {reminders.clock(i['due'], now)}" for i in found[:5])
        more = f" And {len(found) - 5} more." if len(found) > 5 else ""
        return Reply.of(f"You have {len(found)}: {said}.{more}")
    if _CANCEL_ALL.fullmatch(t):
        found = reminders.items()
        if not found:
            return Reply.of("You don't have any timers or reminders.")
        if t.endswith(("timers", "timer")) and "reminder" not in t:
            found = [i for i in found if i["kind"] == "timer"]
        elif "timer" not in t:
            found = [i for i in found if i["kind"] == "reminder"]
        if not found:
            return Reply.of("There aren't any of those.")
        if len(found) > 1 and not confirm(f"cancel {len(found)} timers and reminders"):
            return Reply.of("Okay, I'm keeping them.", "declined")
        for item in found:
            reminders.remove(item["id"])
        return Reply.of(f"Cancelled {len(found)}." if len(found) > 1 else f"Cancelled {reminders.name(found[0])}.")
    m = _CANCEL.fullmatch(t)
    if m and re.search(r"\b(?:timers?|reminders?|alarms?)\b", m.group("what")):
        what = m.group("what")
        found = reminders.items()
        kind = "timer" if re.search(r"\btimers?\b", what) else "reminder"
        words = set(re.findall(r"[a-z0-9]+", re.sub(r"\b(?:the|my|timers?|reminders?|to|for|about|alarms?)\b", " ", what)))
        candidates = [i for i in found if i["kind"] == kind]
        if words:
            candidates = [i for i in candidates if words <= set(re.findall(r"[a-z0-9]+", (
                i.get("text", "") + " " + i.get("length", "") + " " + i.get("length", "") + "s").lower()))]
        if not candidates:
            return Reply.of(f"I couldn't find that {kind}.", "failed")
        if len(candidates) > 1:
            listed = "; ".join(reminders.name(i) for i in candidates[:4])
            return Reply.of(f"Which one? You have {listed}.", "failed")
        reminders.remove(candidates[0]["id"])
        return Reply.of(f"Cancelled {reminders.name(candidates[0])}.")
    return None


# ---------- routines ----------
_CREATE = re.compile(r"(?:create|make|add|set up|save|new)(?: a| me a| my)?(?: new)? routine (?:called |named )?"
                     r"(?P<name>[^:]+?)(?::| that | to | with | which | where | it should | which should )(?P<steps>.+)")
_CREATE_NAMED = re.compile(r"(?:create|make|set up|save)(?: a| me a)?(?: new)? (?P<name>.+?) routine"
                           r"(?::| that | to | with )(?P<steps>.+)")
_DELETE = re.compile(r"(?:delete|remove|forget)(?: the| my)? (?P<name>.+?) routine|"
                     r"(?:delete|remove)(?: the| my)? routine (?:called )?(?P<name2>.+)")
_LIST_ROUTINES = re.compile(r"(?:what|which|list|show|tell me)(?: are)?(?: my| the| all)?(?: of)?(?: my)? routines"
                            r"(?: do i have| have i got)?|what routines do i have")
_SHOW = re.compile(r"what(?:'s| is| does)(?: in)? (?:my |the )?(?P<name>.+?) routine(?: do)?|"
                   r"(?:read|tell me|show me)(?: me)? (?:my |the )?(?P<name2>.+?) routine")
_ADD_STEP = re.compile(r"add (?P<step>.+?) to (?:my |the )?(?P<name>.+?) routine")
_RUN = re.compile(r"(?:start|run|do|begin|launch|play)\s+(?:my |the )?(?P<name>.+?)(?:\s+routine)?")


def _routines(t: str, confirm, on_event, stopped) -> Optional[Reply]:
    from . import extras
    if not extras.on():
        # Saved routines are kept, never run or changed while extras are off; their names get the reply instead.
        m = _RUN.fullmatch(t)
        if m and routines.find(m.group("name")):
            return Reply.of(extras.off_reply("routines"), "blocked")
        return None
    m = _CREATE.fullmatch(t) or _CREATE_NAMED.fullmatch(t)
    if m:
        name, steps = _cased(m, "name").strip(), routines.split_steps(_cased(m, "steps"))
        if (why := routines.problems(steps)) is not None:
            return Reply.of(f"I didn't save it. {why}", "failed")
        existing = routines.find(name)
        draft = {"name": name[:1].upper() + name[1:], "steps": steps}
        verb = "replace" if existing else "save"
        if not confirm(f"{verb} the routine {routines.read_back(draft)}"):
            return Reply.of("Okay, I didn't save it.", "declined")
        try:
            routine = routines.save(name, steps, replace=bool(existing))
        except ValueError as why:
            return Reply.of(str(why), "failed")
        return Reply.of(f"Saved. Say start {routine['name'].lower()} to run it.")
    if _LIST_ROUTINES.fullmatch(t):
        found = routines.all_routines()
        if not found:
            return Reply.of("You don't have any routines yet. Say create a routine called, then a name, a colon "
                            "and the steps, or add one in Settings.")
        return Reply.of(f"You have {len(found)}: {', '.join(r['name'] for r in found)}.")
    m = _ADD_STEP.fullmatch(t)
    if m and (routine := routines.find(m.group("name"))):
        steps = routine["steps"] + [routines.split_steps(_cased(m, "step"))[0]]
        if (why := routines.problems(steps)) is not None:
            return Reply.of(f"I didn't change it. {why}", "failed")
        if not confirm(f"change the routine to {routines.read_back({'name': routine['name'], 'steps': steps})}"):
            return Reply.of("Okay, I left it as it was.", "declined")
        routines.save(routine["name"], steps, replace=True)
        return Reply.of(f"Added to {routine['name']}.")
    m = _DELETE.fullmatch(t)
    if m and (routine := routines.find(m.group("name") or m.group("name2"))):
        if not confirm(f"delete the routine {routine['name']}"):
            return Reply.of("Okay, I kept it.", "declined")
        routines.delete(routine["name"])
        return Reply.of(f"Deleted the routine {routine['name']}.")
    m = _SHOW.fullmatch(t)
    if m and (routine := routines.find(m.group("name") or m.group("name2"))):
        return Reply.of(routines.read_back(routine))
    m = _RUN.fullmatch(t)
    if m and (routine := routines.find(m.group("name"))):
        return routines.run(routine, confirm, on_event, stopped)
    return None


_PERSONAL = re.compile(r"\b(?:remember|forget|remind|reminders?|memory|memories|notes?|private mode|go private|"
                       r"timers?|routines?)\b")


def is_personal(text: str) -> bool:
    """Words that may hold something private: never written to the log, even while debugging."""
    return bool(_PERSONAL.search(text.lower()))


def handle(text: str, confirm: Callable[[str], bool], on_event=None, stopped=lambda: False,
           now: float | None = None) -> Optional[Reply]:
    global _said
    said = _plain(text)
    t = said.lower()
    if not t or len(t) != len(said):
        return None
    _said = said
    now = time.time() if now is None else now
    for part in (lambda: _routines(t, confirm, on_event, stopped), lambda: _times(t, confirm, now),
                 lambda: _memory(t, confirm)):
        reply = part()
        if reply is not None:
            return reply
    return None
