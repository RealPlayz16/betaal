""""Report a problem": a short text about this PC and Betaal that people can read before they share it. It holds
versions, the graphics card, timings and where errors happened. It never holds what was said or typed, notes,
reminders, the Windows user name or folder paths. Betaal sends nothing: the user copies it or opens GitHub."""
from __future__ import annotations

import os
import platform
import re
from pathlib import Path

from .plat import MAC, SYSTEM

ISSUES = "https://github.com/RealPlayz16/betaal/issues/new"
_LINE = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d),\d+ (INFO|WARNING|ERROR|CRITICAL) ([\w.]+): (.*)$")
_HIDDEN = re.compile(r"^\w+ \(details hidden\)(?: \[\w+ at [\w.]+:\d+(?: > [\w.]+:\d+)*\])?$")
_HEARD = re.compile(r"^speech \d+\.\d s, level \d\.\d{3}, confidence -?\d+\.\d\d$")


def _safe_lines(text: str, fixed: set) -> tuple[list, list, int]:
    """Error lines and hearing numbers from the log, keeping only shapes that can't hold anyone's words."""
    problems, hearing, dropped = [], [], 0
    for raw in text.splitlines():
        m = _LINE.match(raw)
        if not m:
            dropped += bool(raw.strip())
            continue
        when, level, name, message = m.groups()
        base = re.sub(r" \[\w+ at [\w.]+:\d+(?: > [\w.]+:\d+)*\]$", "", message)
        if not name.startswith("jarvis"):
            dropped += 1
            continue
        if _HEARD.match(message):
            hearing.append(f"{when[11:]} {message}")
        elif level != "INFO" and (_HIDDEN.match(message) or base in fixed):
            problems.append(f"{when[11:]} {level} {name}: {message}")
        elif not (_HIDDEN.match(message) or base in fixed):
            dropped += 1
    return problems, hearing, dropped


def scrub(text: str) -> str:
    """A last guard: no user name and no folder paths, whatever got this far."""
    user = os.environ.get("USERNAME") or os.environ.get("USER", "")
    text = re.sub(r"[A-Za-z]:\\[^\s\]\[>]*", "<path>", text)
    text = re.sub(r"(?:/[\w.-]+){2,}", "<path>", text)
    if len(user) >= 2:
        text = re.sub(re.escape(user), "<user>", text, flags=re.I)
    return text


def _system() -> str:
    if MAC:
        return f"macOS {platform.mac_ver()[0]} on {platform.machine()}"
    return f"{SYSTEM} {platform.release()} (build {platform.version()})"


def report(engine=None, log_file: Path | None = None) -> str:
    from . import __version__, config, logs, pc_check
    lines = ["Betaal problem report", "",
             f"{config.EDITION_TITLE} {__version__}, {_system()}"]
    try:
        gpus = pc_check.graphics_cards()
        lines.append("Graphics: " + (", ".join(f"{n} {gb:.0f} GB" for n, gb in gpus) or "none found"))
        lines.append(f"Memory: {pc_check.memory_gb():.0f} GB")
    except Exception:
        lines.append("Graphics: couldn't read")
    stt = getattr(engine, "stt", None)
    lines.append(f"AI: {config.OLLAMA_MODEL}, leaves the graphics card after {config.OLLAMA_KEEP_ALIVE}"
                 if config.AI else "AI: none (Betaal Small)")
    lines.append(f"Speech: {config.STT_MODEL} on {getattr(stt, 'device', 'not loaded yet')}")
    lines.append(f"Wake phrase: {config.WAKE_PHRASE}, "
                 f"{'on' if getattr(engine, 'wake_enabled', config.WAKE_WORD_ENABLED) else 'off'}, "
                 f"sensitivity {config.WAKE_WORD_THRESHOLD}")
    try:
        text = (log_file or logs.LOG_DIR / "betaal.log").read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    if MAC:
        from .mac import permissions
        lines.append(f"Permissions: microphone {permissions.microphone()}, accessibility "
                     f"{'yes' if permissions.control() else 'no'}, screen {'yes' if permissions.can_see_screen() else 'no'}")
    problems, hearing, dropped = _safe_lines(text[-400_000:], set(getattr(logs, "FIXED", ())))
    lines += ["", "Recent problems (where they happened, never what was said):"]
    lines += problems[-15:] or ["none"]
    lines += ["", "Recent speech timings (length, loudness, how sure; never the words):"]
    lines += hearing[-10:] or ["none"]
    lines += ["", f"({dropped} other log lines left out.)", "",
              "What happened? Please write it here, in your own words:", ""]
    return scrub("\n".join(lines))
