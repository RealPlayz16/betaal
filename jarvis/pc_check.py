"""Before the one-time AI download: can this PC run Betaal well? Reads the graphics card, memory, free disk space
and microphones, and gives an honest verdict in plain English. Nothing is downloaded or changed here.

The speeds quoted come from our own measurements on an RTX 5060 Laptop (8 GB): about 0.4 to 1.7 s per AI answer on
the graphics card, and about 11 to 12 s with the AI on the processor."""
from __future__ import annotations

import ctypes
import logging
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from .plat import COMPUTER, MAC, MAC_WORDS

log = logging.getLogger("jarvis.pc_check")

AI_GB = 3.4          # the AI model
SPEECH_GB = 0.5      # speech recognition
NVIDIA_EXTRA_GB = 1.3  # NVIDIA's maths library, only on PCs with an NVIDIA card
SPARE_GB = 1.0
GOOD_VRAM_GB = 6.0   # the AI takes about 3.9 GB on the graphics card, speech another ~1 GB
LOW_VRAM_GB = 4.0
MIN_RAM_GB = 8.0


@dataclass
class Facts:
    gpus: list = field(default_factory=list)   # (name, memory in GB), best first
    ram_gb: float = 0.0
    free_gb: float | None = None   # None: couldn't be read
    microphones: list = field(default_factory=list)


@dataclass
class Item:
    level: str   # ok, warn, stop
    title: str
    detail: str


@dataclass
class Verdict:
    level: str   # good, slow, stop
    headline: str
    summary: str
    items: list
    can_continue: bool
    download_gb: float
    recommended: str = "medium"   # the edition that suits this PC best: small or medium


def recommend(facts: Facts) -> str:
    """Medium with a graphics card that runs the AI well (6 GB or more), else Small."""
    gpu, vram = facts.gpus[0] if facts.gpus else ("", 0.0)
    if MAC_WORDS:
        return "small"  # the only size for a Mac so far
    nvidia = "nvidia" in gpu.lower()
    amd_or_arc = any(w in gpu.lower() for w in ("radeon rx", "arc a", "arc b"))
    if (nvidia or amd_or_arc) and vram >= GOOD_VRAM_GB:
        return "medium"
    return "small"


def need_gb(facts: Facts, edition: str = "medium") -> float:
    nvidia = bool(facts.gpus) and "nvidia" in facts.gpus[0][0].lower()
    if edition == "small":  # speech only, on the processor
        return SPEECH_GB
    return AI_GB + SPEECH_GB + (NVIDIA_EXTRA_GB if nvidia else 0)


def judge(facts: Facts, edition: str = "medium") -> Verdict:
    """Pure: the same facts always give the same verdict, so it's easy to test."""
    verdict = (_judge_small if edition == "small" else _judge)(facts, edition)
    verdict.recommended = recommend(facts)
    if verdict.recommended != edition and verdict.can_continue:
        verdict.items.insert(0, Item("warn",
                                     f"Best for this PC: Betaal {verdict.recommended.title()}", _WHY[verdict.recommended]))
    return verdict


_WHY = {"small": "This PC has no graphics card the AI can use well, so questions would be slow. Betaal Small does "
                 "the instant commands without the AI, and needs no AI download. Your notes and settings move with you.",
        "medium": "This PC can run the local AI on its graphics card, so Betaal Medium can also answer questions and "
                  "do longer tasks. Your notes and settings move with you."}


def _judge_small(facts: Facts, edition: str) -> Verdict:
    """Betaal Small needs no AI: only room for the speech model and, ideally, a microphone."""
    download = need_gb(facts, "small")
    room = facts.free_gb is None or facts.free_gb >= download + SPARE_GB
    items = [Item("ok", f"Processor: {facts.gpus[0][0]}", "Speech recognition runs on it.")] if MAC_WORDS and facts.gpus else \
        [Item("ok", "Graphics card: not needed", "Betaal Small runs on the processor.")]
    if facts.free_gb is not None:
        items.append(Item("ok" if room else "stop", f"Free disk space: {facts.free_gb:.0f} GB",
                          f"Enough for the {download:.1f} GB download." if room else
                          f"Betaal needs {download + SPARE_GB:.0f} GB. Free up "
                          f"{download + SPARE_GB - facts.free_gb:.0f} GB more, then open Betaal again."))
    items.append(Item("ok", "Microphone: found", facts.microphones[0]) if facts.microphones else
                 Item("warn", "Microphone: none found",
                      "Plug one in to talk to Betaal. You can still type commands without one."))
    if not room:
        return Verdict("stop", "Not enough disk space", f"Betaal can't download its speech model on this {COMPUTER} yet.",
                       items, False, download)
    return Verdict("good", f"This {COMPUTER} will run Betaal Small well",
                   f"Betaal downloads its speech recognition once ({download:.1f} GB). After that it works offline.",
                   items, True, download)


def _judge(facts: Facts, edition: str) -> Verdict:
    items = []
    download = need_gb(facts, edition)
    gpu, vram = facts.gpus[0] if facts.gpus else ("", 0.0)
    nvidia, amd_or_arc = "nvidia" in gpu.lower(), any(w in gpu.lower() for w in ("radeon rx", "arc a", "arc b"))

    if nvidia and vram >= GOOD_VRAM_GB:
        speed = "good"
        items.append(Item("ok", f"Graphics card: {gpu}, {vram:.0f} GB",
                          "Good. Answers usually take about a second."))
    elif nvidia and vram >= LOW_VRAM_GB:
        speed = "slow"
        items.append(Item("warn", f"Graphics card: {gpu}, {vram:.0f} GB",
                          "It works, but the AI only just fits. Some answers may take a few seconds."))
    elif amd_or_arc and vram >= GOOD_VRAM_GB:
        speed = "slow"
        items.append(Item("warn", f"Graphics card: {gpu}, {vram:.0f} GB",
                          "It should work, but we have only tested NVIDIA cards. Answers may be slower."))
    else:
        speed = "slow"
        what = (f"{gpu}, {vram:.0f} GB" if vram >= 1 else f"{gpu} (shares the main memory)") if gpu else "none found"
        items.append(Item("warn", f"Graphics card: {what}",
                          "The AI will run on the processor. Simple commands like \u201copen Notepad\u201d stay instant, "
                          "but questions can take 10 to 20 seconds."))

    if facts.ram_gb and facts.ram_gb < MIN_RAM_GB:
        speed = "slow"
        items.append(Item("warn", f"Memory: {facts.ram_gb:.0f} GB",
                          "Less than 8 GB. Betaal may make other apps slower while it thinks."))
    elif facts.ram_gb:
        items.append(Item("ok", f"Memory: {facts.ram_gb:.0f} GB", "Enough."))

    if facts.free_gb is None:
        room = True
        items.append(Item("warn", "Free disk space: couldn't check", f"Betaal needs about {download + SPARE_GB:.0f} GB."))
    else:
        room = facts.free_gb >= download + SPARE_GB
    if facts.free_gb is not None:
        items.append(Item("ok" if room else "stop", f"Free disk space: {facts.free_gb:.0f} GB",
                          f"Enough for the {download:.1f} GB download." if room else
                          f"Betaal needs {download + SPARE_GB:.0f} GB. Free up "
                          f"{download + SPARE_GB - facts.free_gb:.0f} GB more, then open Betaal again."))

    if facts.microphones:
        items.append(Item("ok", "Microphone: found", facts.microphones[0]))
    else:
        items.append(Item("warn", "Microphone: none found",
                          "Plug one in to talk to Betaal. You can still type commands without one."))

    if not room:
        return Verdict("stop", "Not enough disk space", "Betaal can't download its AI on this PC yet.", items,
                       False, download)
    if speed == "good":
        return Verdict("good", "This PC will run Betaal well",
                       f"Betaal will download its AI once ({download:.1f} GB). After that it works offline.",
                       items, True, download)
    return Verdict("slow", "Betaal will work, but slower on this PC",
                   f"Simple commands stay fast. Questions to the AI will be slower. The download is {download:.1f} GB, "
                   "once.", items, True, download)


# ---------- reading the PC ----------
def graphics_cards() -> list:
    """Every display adapter with its own memory, from the registry (64-bit sizes, unlike WMI's 4 GB cap)."""
    if MAC:
        return [(_sysctl("machdep.cpu.brand_string"), 0.0)]  # the graphics are part of the processor
    import winreg
    found = {}
    key = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    try:
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key)
    except OSError:
        return []
    with root:
        for i in range(winreg.QueryInfoKey(root)[0]):
            try:
                with winreg.OpenKey(root, winreg.EnumKey(root, i)) as sub:
                    name = winreg.QueryValueEx(sub, "DriverDesc")[0]
                    try:
                        size = winreg.QueryValueEx(sub, "HardwareInformation.qwMemorySize")[0]
                    except OSError:
                        size = winreg.QueryValueEx(sub, "HardwareInformation.MemorySize")[0]
                    if isinstance(size, bytes):
                        size = int.from_bytes(size, "little")
                    found[name] = max(found.get(name, 0), int(size) / 2 ** 30)
            except (OSError, ValueError):
                continue
    return sorted(found.items(), key=lambda kv: (-("nvidia" in kv[0].lower()), -kv[1]))


def _sysctl(name: str) -> str:
    import subprocess
    return subprocess.run(["/usr/sbin/sysctl", "-n", name], capture_output=True, text=True, timeout=5).stdout.strip()


def memory_gb() -> float:
    if MAC:
        return round(int(_sysctl("hw.memsize")) / 2 ** 30)
    class Status(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    status = Status()
    status.dwLength = ctypes.sizeof(Status)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    return round(status.ullTotalPhys / 2 ** 30)


def facts(folder: Path) -> Facts:
    result = Facts()
    for step in ("gpus", "ram_gb", "free_gb", "microphones"):
        try:
            if step == "gpus":
                result.gpus = graphics_cards()
            elif step == "ram_gb":
                result.ram_gb = memory_gb()
            elif step == "free_gb":
                probe = folder
                while not probe.exists() and probe.parent != probe:
                    probe = probe.parent
                result.free_gb = shutil.disk_usage(probe).free / 1e9
            else:
                from . import audio
                result.microphones = audio.input_devices()
                if MAC and result.microphones:  # name the one it will use
                    import sounddevice
                    used = sounddevice.query_devices(kind="input")["name"].strip()
                    result.microphones.sort(key=lambda name: name != used)
        except Exception:
            log.exception("PC check: couldn't read %s", step)
    return result
