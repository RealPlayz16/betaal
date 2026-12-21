"""Check the "Sorry, say that again?" filter on synthetic speech.

Clear commands (two Windows voices: clean, with background noise, muffled) must pass; reversed speech
(sounds like talking, but isn't words) and plain noise/hum should be caught. Reversed speech sometimes
decodes with fair confidence, so a few misses there are expected; accepted clear commands matter more.

    .venv\\Scripts\\python -m evals.speech_filter
"""
from __future__ import annotations

import difflib
import os
import re
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from jarvis import stt  # noqa: E402

PHRASES = ["Open Notepad and write hello", "Switch to Chrome", "Close all my Chrome tabs", "Turn the volume up",
           "What time is it", "Open Spotify and play some music", "Pause the music", "Go to YouTube"]


def tts_clips(folder: str) -> list[np.ndarray]:
    import pyttsx3
    engine = pyttsx3.init()
    voices = engine.getProperty("voices")
    paths = []
    for i, text in enumerate(PHRASES):
        for v, voice in enumerate(voices[:2]):
            engine.setProperty("voice", voice.id)
            p = os.path.join(folder, f"c{i}_{v}.wav")
            engine.save_to_file(text, p)
            paths.append(p)
    engine.runAndWait()
    out = []
    for p in paths:
        with wave.open(p) as w:
            a = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
            rate = w.getframerate()
        idx = np.arange(0, len(a), rate / 16000)  # resample to 16 kHz
        out.append(np.interp(idx, np.arange(len(a)), a).astype(np.float32))
    return out


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


def mumble(a: np.ndarray) -> np.ndarray:
    k = 60  # heavy low-pass: speech through a wall
    return np.convolve(a, np.ones(k) / k, mode="same") * 3


def main() -> int:
    rng = np.random.default_rng(1)
    with tempfile.TemporaryDirectory() as d:
        clips = tts_clips(d)
    t = stt.Transcriber(["Notepad", "Google Chrome", "Spotify", "YouTube"])
    cases = []
    for i, c in enumerate(clips):
        said = PHRASES[i // (len(clips) // len(PHRASES))]
        cases.append(("clear", "clean", c, said))
        cases.append(("clear", "noisy", c * 0.5 + rng.normal(0, 0.03, len(c)).astype(np.float32), said))
        if i % 2 == 0:
            cases.append(("unclear", "reversed", c[::-1].copy(), ""))
            cases.append(("clear", "muffled", mumble(c), said))  # Whisper still gets these right, so they should pass
    for _ in range(4):
        cases.append(("unclear", "noise", rng.normal(0, 0.05, 32000).astype(np.float32), ""))
        cases.append(("unclear", "hum", (0.05 * np.sin(np.arange(32000) * 2 * np.pi * 120 / 16000)).astype(np.float32), ""))

    ok = 0
    rows = []
    for want, kind, audio, said in cases:
        text = t.transcribe(audio)
        q = t.last_quality
        flagged = stt.is_unclear(text, q)
        good = flagged == (want == "unclear")
        if want == "clear":  # accepted isn't enough: the words must be right too
            good = good and difflib.SequenceMatcher(None, words(said), words(text)).ratio() >= 0.8
        ok += good
        rows.append((good, want, kind, q["avg_logprob"], q["no_speech_prob"], q["compression_ratio"], text[:50]))
    for r in sorted(rows, key=lambda r: (r[1], r[3])):
        print(f"{'ok  ' if r[0] else 'MISS'} {r[1]:8} {r[2]:9} logprob {r[3]:6.2f} nospeech {r[4]:.2f} "
              f"cr {r[5]:4.2f}  {r[6]!r}")
    clear = [r for r in rows if r[1] == "clear"]
    unclear = [r for r in rows if r[1] == "unclear"]
    print(f"\nClear commands accepted and understood: {sum(r[0] for r in clear)}/{len(clear)}; "
          f"unclear audio caught: {sum(r[0] for r in unclear)}/{len(unclear)}")
    return 0 if all(r[0] for r in clear) else 1


if __name__ == "__main__":
    raise SystemExit(main())
