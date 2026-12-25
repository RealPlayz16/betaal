"""Where a window goes on the screen, and which player was just started. Pure, and the same on every computer."""
from __future__ import annotations

import re


def _squash(app: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (app or "").lower())


# When an app was started (by name, squashed), so play can wait longer for a player that is still loading.
just_opened: dict[str, float] = {}

# ---------- arranging windows ----------
# Part of the screen as (left, top, width, height), in fractions of the monitor's work area (without the taskbar).
SNAP = {"left": (0, 0, .5, 1), "right": (.5, 0, .5, 1), "top": (0, 0, 1, .5), "bottom": (0, .5, 1, .5),
        "top left": (0, 0, .5, .5), "top right": (.5, 0, .5, .5), "bottom left": (0, .5, .5, .5),
        "bottom right": (.5, .5, .5, .5), "center": (.15, .1, .7, .8)}
SNAP_WORDS = {"upper left": "top left", "upper right": "top right", "lower left": "bottom left",
              "lower right": "bottom right", "middle": "center", "centre": "center", "left half": "left",
              "right half": "right", "top half": "top", "bottom half": "bottom", "other screen": "next screen",
              "other monitor": "next screen", "next monitor": "next screen", "second screen": "next screen",
              "second monitor": "next screen", "other display": "next screen", "next display": "next screen"}


def snap_area(position: str, work: tuple, window: tuple, monitors: list) -> tuple | None:
    """Where the window should go, as (left, top, right, bottom); None if it can't. Pure, so it's easy to test.
    work: the current monitor's work area; window: the window's current rectangle; monitors: all work areas."""
    position = SNAP_WORDS.get(position, position)
    if position == "next screen":
        if len(monitors) < 2:
            return None
        nxt = monitors[(monitors.index(work) + 1) % len(monitors)] if work in monitors else monitors[0]
        fx = (window[0] - work[0]) / max(1, work[2] - work[0])
        fy = (window[1] - work[1]) / max(1, work[3] - work[1])
        w = min(window[2] - window[0], nxt[2] - nxt[0])
        h = min(window[3] - window[1], nxt[3] - nxt[1])
        left = min(nxt[0] + round(fx * (nxt[2] - nxt[0])), nxt[2] - w)
        top = min(nxt[1] + round(fy * (nxt[3] - nxt[1])), nxt[3] - h)
        return left, top, left + w, top + h
    if position not in SNAP:
        return None
    fx, fy, fw, fh = SNAP[position]
    width, height = work[2] - work[0], work[3] - work[1]
    left, top = work[0] + round(fx * width), work[1] + round(fy * height)
    return left, top, left + round(fw * width), top + round(fh * height)
