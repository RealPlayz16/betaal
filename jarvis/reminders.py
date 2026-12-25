"""Timers and reminders, kept in %LOCALAPPDATA%\\Betaal\\reminders.json so they survive a restart or sleep.

Times are wall-clock (time.time()), so a PC that slept through a reminder still finds it due on waking. A reminder
that comes up much later than its time was missed: it's announced as missed, never dropped silently.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import threading
import time
from pathlib import Path

from .plat import COMPUTER
from . import settings

LATE_AFTER_S = 120          # later than this, Betaal says it missed it (PC off or asleep)
MAX_ITEMS = 50
MAX_AHEAD_S = 366 * 86400
_lock = threading.Lock()


def _file() -> Path:
    return Path(settings.DIR) / "reminders.json"


def _load() -> dict:
    try:
        data = json.loads(_file().read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("items"), list):
            return data
    except (OSError, ValueError):
        pass
    return {"items": [], "next_id": 1}


def _save(data: dict) -> None:
    path = _file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def items() -> list[dict]:
    with _lock:
        return sorted(_load()["items"], key=lambda i: i["due"])


def add(kind: str, due: float, text: str = "", length: str = "", now: float | None = None) -> dict:
    now = time.time() if now is None else now
    if due <= now:
        raise ValueError("That time has already passed.")
    if due - now > MAX_AHEAD_S:
        raise ValueError("I can only set reminders up to a year ahead.")
    with _lock:
        data = _load()
        if len(data["items"]) >= MAX_ITEMS:
            raise ValueError("You have too many timers and reminders. Cancel some first.")
        item = {"id": data.get("next_id", 1), "kind": kind, "text": text, "length": length,
                "due": due, "created": now}
        data["next_id"] = item["id"] + 1
        data["items"].append(item)
        _save(data)
        return item


def remove(item_id: int) -> bool:
    with _lock:
        data = _load()
        kept = [i for i in data["items"] if i["id"] != item_id]
        if len(kept) == len(data["items"]):
            return False
        data["items"] = kept
        _save(data)
        return True


def take_due(now: float | None = None) -> list[dict]:
    """Remove and return everything that is due; each gets "missed" if it's well past its time."""
    now = time.time() if now is None else now
    with _lock:
        data = _load()
        due = [i for i in data["items"] if i["due"] <= now]
        if not due:
            return []
        data["items"] = [i for i in data["items"] if i["due"] > now]
        _save(data)
    for item in due:
        item["missed"] = now - item["due"] > LATE_AFTER_S
    return sorted(due, key=lambda i: i["due"])


def next_due() -> float | None:
    found = items()
    return found[0]["due"] if found else None


# ---------- words ----------
def name(item: dict) -> str:
    if item["kind"] == "timer":
        return f"the {item['length']} timer" if item.get("length") else "the timer"
    return f"the reminder to {item['text']}" if item.get("text") else "the reminder"


def clock(when: float, now: float | None = None) -> str:
    """'5:30 PM', 'tomorrow at 9 AM' or 'Friday at 9 AM'."""
    now_d = dt.datetime.fromtimestamp(time.time() if now is None else now)
    d = dt.datetime.fromtimestamp(when)
    hour = d.strftime("%I").lstrip("0")
    t = f"{hour}:{d.strftime('%M %p')}" if d.minute else f"{hour} {d.strftime('%p')}"
    days = (d.date() - now_d.date()).days
    if days == 0:
        return t
    if days == 1:
        return f"tomorrow at {t}"
    if days == -1:
        return f"yesterday at {t}"
    if 1 < days < 7:
        return f"{d.strftime('%A')} at {t}"
    return f"{d.strftime('%B')} {d.day} at {t}"


def left(item: dict, now: float | None = None) -> str:
    seconds = max(0, round(item["due"] - (time.time() if now is None else now)))
    if seconds < 60:
        return f"{seconds} second{'s' * (seconds != 1)}"
    minutes = round(seconds / 60)
    if minutes < 60:
        return f"{minutes} minute{'s' * (minutes != 1)}"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} hour{'s' * (hours != 1)}" + (f" {minutes} minute{'s' * (minutes != 1)}" if minutes else "")


def announcement(item: dict, now: float | None = None) -> str:
    if item.get("missed"):
        when = clock(item["due"], now)
        if item["kind"] == "timer":
            return f"While your {COMPUTER} was off or asleep, {name(item)} ran out at {when}."
        return f"While your {COMPUTER} was off or asleep, I missed a reminder for {when}: {item['text']}."
    if item["kind"] == "timer":
        return f"Your {item['length']} timer is done." if item.get("length") else "Your timer is done."
    return f"Reminder: {item['text']}."


# ---------- understanding spoken times ----------
_UNITS = {"second": 1, "sec": 1, "minute": 60, "min": 60, "hour": 3600, "hr": 3600, "day": 86400}
_ONES = {"zero": 0, "one": 1, "a": 1, "an": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
         "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
         "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60}
NUMBER = r"(?:\d+(?:\.\d+)?|(?:twenty|thirty|forty|fifty|sixty)(?:[ -](?:one|two|three|four|five|six|seven|eight|nine))?|" \
         r"zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|" \
         r"seventeen|eighteen|nineteen|an?|half an?|a half)"
DURATION = (rf"(?:{NUMBER}\s+(?:seconds?|secs?|minutes?|mins?|hours?|hrs?|days?)(?:\s+and a half)?"
            rf"(?:,?\s*(?:and\s+)?{NUMBER}\s+(?:seconds?|secs?|minutes?|mins?|hours?|hrs?))*"
            rf"|half an? hour|(?:a |one )?quarter of an hour|an? hour and a half)")
CLOCK = (r"(?:(?:tomorrow|today|tonight)\s+)?(?:at\s+)?(?:\d{1,2}(?::\d{2})?\s*(?:a\.?m\.?|p\.?m\.?|o'?clock)|"
         r"\d{1,2}:\d{2}|noon|midnight)(?:\s+(?:tomorrow|today|tonight))?|(?:tomorrow|tonight)(?: (?:morning|evening))?")


def number(word: str) -> float | None:
    word = word.strip().lower()
    if re.fullmatch(r"\d+(?:\.\d+)?", word):
        return float(word)
    if word in ("half a", "half an", "a half"):
        return 0.5
    if word in _ONES:
        return float(_ONES[word])
    parts = re.split(r"[ -]", word)
    if parts[0] in _TENS:
        return float(_TENS[parts[0]] + (_ONES.get(parts[1], 0) if len(parts) > 1 else 0))
    return None


def seconds_in(text: str) -> float | None:
    """'5 minutes' -> 300, 'an hour and a half' -> 5400, 'half an hour' -> 1800."""
    t = text.lower()
    if re.fullmatch(r"half an? hour", t):
        return 1800
    if re.fullmatch(r"(?:a |one )?quarter of an hour", t):
        return 900
    if re.fullmatch(r"an? hour and a half", t):
        return 5400
    total = 0.0
    found = False
    for amount, unit, half in re.findall(rf"({NUMBER})\s+(second|sec|minute|min|hour|hr|day)s?(\s+and a half)?", t):
        value = number(amount)
        if value is None:
            return None
        total += (value + (0.5 if half else 0)) * _UNITS[unit]
        found = True
    return total if found and total > 0 else None


def length_words(seconds: float) -> str:
    """300 -> '5 minute', for 'your 5 minute timer'."""
    if seconds % 3600 == 0:
        n, unit = int(seconds // 3600), "hour"
    elif seconds % 60 == 0:
        n, unit = int(seconds // 60), "minute"
    else:
        n, unit = int(round(seconds)), "second"
    return f"{n} {unit}"


def at_time(text: str, now: float | None = None) -> float | None:
    """'5 pm', 'at 5:30 pm tomorrow', 'noon', '17:00', 'tomorrow morning' -> the next such moment."""
    t = re.sub(r"[.]", "", text.lower())
    now_d = dt.datetime.fromtimestamp(time.time() if now is None else now)
    tomorrow, evening = "tomorrow" in t, bool(re.search(r"tonight|evening", t))
    rest = re.sub(r"\b(?:at|today|tomorrow|tonight|in the|morning|evening)\b", " ", t).strip()
    if not rest:
        if not (tomorrow or evening):
            return None
        hour, minute, part = (19 if evening else 9), 0, "set"
    elif rest in ("noon", "midnight"):
        hour, minute, part = (12 if rest == "noon" else 0), 0, "set"
    else:
        m = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm|o'?clock)?", rest)
        if not m:
            return None
        hour, minute, part = int(m.group(1)), int(m.group(2) or 0), m.group(3) or ""
        if hour > 23 or minute > 59 or (part in ("am", "pm") and not 1 <= hour <= 12):
            return None
        if part == "pm" and hour != 12:
            hour += 12
        elif part == "am" and hour == 12:
            hour = 0
        elif part in ("am", "pm"):
            pass
        elif hour < 12 and (evening or "afternoon" in t):
            hour += 12
        elif hour <= 12 and not tomorrow:
            # No am or pm: the next time the clock shows it.
            first = now_d.replace(hour=hour % 12, minute=minute, second=0, microsecond=0)
            for candidate in (first, first + dt.timedelta(hours=12), first + dt.timedelta(hours=24)):
                if candidate > now_d:
                    return candidate.timestamp()
        elif hour < 7 and tomorrow:
            hour += 12  # "tomorrow at 5" is an afternoon
    when = now_d.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if tomorrow:
        when += dt.timedelta(days=1)
    elif when <= now_d:
        when += dt.timedelta(days=1)
    return when.timestamp()
