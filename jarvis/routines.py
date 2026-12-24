"""Routines: a named list of ordinary commands ("open VS Code", "snap it to the left"), kept in
%LOCALAPPDATA%\\Betaal\\routines.json.

A routine runs its steps one at a time as if the user had said each one, so every step goes through the instant
commands and policy.perform with the usual questions: closing or sending still asks, every time. It stops at the
first step that doesn't work and says how far it got.
"""
from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path

from . import settings

MAX_ROUTINES = 30
MAX_STEPS = 10
_lock = threading.Lock()


def _file() -> Path:
    return Path(settings.DIR) / "routines.json"


def _load() -> dict:
    try:
        data = json.loads(_file().read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("routines"), list):
            return data
    except (OSError, ValueError):
        pass
    return {"routines": []}


def _save(data: dict) -> None:
    path = _file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def key(name: str) -> str:
    """'My Coding Setup routine' -> 'coding setup'."""
    words = re.findall(r"[a-z0-9']+", name.lower())
    while words and words[0] in ("my", "the", "a"):
        words.pop(0)
    while words and words[-1] in ("routine", "routines", "please"):
        words.pop()
    return " ".join(words)


def all_routines() -> list[dict]:
    with _lock:
        return list(_load()["routines"])


def find(name: str) -> dict | None:
    wanted = key(name)
    return next((r for r in all_routines() if key(r["name"]) == wanted), None) if wanted else None


def split_steps(text: str) -> list[str]:
    parts = re.split(r"\s*(?:,|;|\n|\bthen\b|\band then\b|\bafter that\b|\bnext\b)\s*", text, flags=re.I)
    steps = []
    for part in parts:
        part = re.sub(r"^(?:and|also|first|finally|lastly)\s+", "", part.strip(" .!?"), flags=re.I).strip(" .!?")
        if part:
            steps.append(part[:1].upper() + part[1:])
    return steps


def problems(steps: list[str]) -> str | None:
    """Why these steps can't make a routine, as a sentence to say; None if they can."""
    from . import fastpath
    if not steps:
        return "A routine needs at least one step."
    if len(steps) > MAX_STEPS:
        return f"A routine can have up to {MAX_STEPS} steps."
    for number, step in enumerate(steps, 1):
        if is_routine_command(step):
            return f"Step {number}, “{step}”, runs a routine. Routines can't start other routines."
        plan = fastpath.match(step)
        if not plan or all(name.startswith("_") for name, _ in plan):
            return (f"I don't know how to do step {number}, “{step}”, by myself. Routines can use instant "
                    "commands such as open an app, snap a window, set the volume, or search a site.")
    return None


def save(name: str, steps: list[str], replace: bool = False) -> dict:
    name = re.sub(r"\s+", " ", name).strip(" .!?:")
    if not key(name):
        raise ValueError("A routine needs a name.")
    if (why := problems(steps)) is not None:
        raise ValueError(why)
    with _lock:
        data = _load()
        existing = [r for r in data["routines"] if key(r["name"]) == key(name)]
        if existing and not replace:
            raise ValueError(f"You already have a routine called {existing[0]['name']}.")
        if not existing and len(data["routines"]) >= MAX_ROUTINES:
            raise ValueError("You have too many routines. Delete one first.")
        routine = {"name": name[:1].upper() + name[1:], "steps": list(steps)}
        data["routines"] = [r for r in data["routines"] if key(r["name"]) != key(name)] + [routine]
        _save(data)
        return routine


def delete(name: str) -> bool:
    with _lock:
        data = _load()
        kept = [r for r in data["routines"] if key(r["name"]) != key(name)]
        if len(kept) == len(data["routines"]):
            return False
        data["routines"] = kept
        _save(data)
        return True


_RUN = re.compile(r"(?:start|run|do|begin|launch|play)\s+(?:my |the )?(?P<name>.+?)(?:\s+routine)?")


def is_routine_command(text: str) -> bool:
    t = text.lower().strip(" .!?")
    if re.search(r"\broutines?\b", t):
        return True
    m = _RUN.fullmatch(t)
    return bool(m and find(m.group("name")))


def read_back(routine: dict) -> str:
    steps = "; ".join(f"{n}, {s.rstrip('.')}" for n, s in enumerate(routine["steps"], 1))
    return f"{routine['name']}: {steps}."


def run(routine: dict, confirm, on_event=None, stopped=lambda: False):
    """Each step as its own request, in order. Stops at the first one that isn't done."""
    from . import fastpath
    from .fastpath import Reply
    done = []
    for number, step in enumerate(routine["steps"], 1):
        if stopped():
            return Reply.of(_progress(routine, done) + " Then you stopped it.", "cancelled")
        if on_event:
            on_event("tool", {"name": "routine_step", "args": {}, "label": f"Step {number}: {step}", "fast": True})
        reply = fastpath.try_handle(step, confirm, on_event, stopped)
        if reply is None:  # the command isn't understood any more
            return Reply.of(f"{_progress(routine, done)} Step {number}, “{step}”, isn't a command I can do by "
                            "myself any more, so I stopped there.", "failed")
        if reply.status != "ok":
            why = {"declined": "you said no", "cancelled": "it was stopped"}.get(reply.status, str(reply).rstrip("."))
            return Reply.of(f"{_progress(routine, done)} Step {number}, “{step}”, didn't happen: {why}. "
                            "I stopped there.", "declined" if reply.status == "declined" else "failed")
        done.append(step)
    return Reply.of(f"Done: {routine['name']}, all {len(done)} step{'s' * (len(done) != 1)}.", "ok")


def _progress(routine: dict, done: list[str]) -> str:
    if not done:
        return f"{routine['name']}: nothing was done."
    return f"{routine['name']}: I did {len(done)} of {len(routine['steps'])} steps."
