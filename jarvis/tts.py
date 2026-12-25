"""One playback owner. The disposable child only receives text and returns 24 kHz mono PCM."""
import base64
from dataclasses import dataclass, field
import json
import logging
import os
from pathlib import Path
import queue
import re
import subprocess
import sys
import threading
import time

import numpy as np
import sounddevice as sd

from . import config
from .plat import MAC, MAC_WORDS, SYSTEM_VOICE
from .spoken import numbers

FROZEN = getattr(sys, "frozen", False)
ROOT = Path(sys.executable).parent if FROZEN else Path(__file__).resolve().parents[1]
if FROZEN and MAC:  # inside Betaal.app, the files that come with it are in a folder of their own
    ROOT = Path(sys._MEIPASS)
MODELS = ROOT / "models"
NAMES = {"pocket": "Pocket · Stuart", "sapi": "Windows · SAPI"}
if config.EDITION == "small":  # Betaal Small leaves the voice engine out of the installer
    NAMES = {"sapi": "Windows · SAPI"}
if MAC_WORDS:
    NAMES = {"say": "The voice of this Mac"}
MODES = ("Brief", "Normal", "Silent")
RATE = 24000
TAIL = 0.35
log = logging.getLogger(__name__)


def for_speech(text):
    # A location can contain spaces. Prefer dropping the rest of the clause to leaking it.
    text = re.sub(r'(?i)(?:\b[a-z][\w+.-]*://|\bwww\.|\b[\w.-]+\.[a-z]{2,}/)[^\s”"]+',
                  "the link", text)
    text = re.sub(r'(?i)(?:\b[a-z]:[\\/]|\\\\|(?<![^\s“"(])~?[\\/](?=[\w.-]+[\\/])|~[\\/]|\b[\w.%-]+\\(?=\w))[^”"\n]*',
                  "the location on screen", text)
    # A lone slash is usually a date, "24/7" or "and/or". Only a file name makes it a path.
    text = re.sub(r"(?i)(?:[\w.%-]+/)+[\w%-]+\.[a-z]\w{0,4}\b", "the location on screen", text)
    return numbers(text).strip()


def decode(line):
    data = base64.b64decode(line.strip(), validate=True)
    if not data:
        raise ValueError
    return np.frombuffer(data, dtype="<i2")


def sapi(text, speed):
    import pythoncom
    from win32com.client import Dispatch
    pythoncom.CoInitialize()
    try:
        voice = Dispatch("SAPI.SpVoice")
        stream = Dispatch("SAPI.SpMemoryStream")
        stream.Format.Type = 26  # SAFT24kHz16BitMono
        voice.AudioOutputStream = stream
        voice.Rate = max(-8, min(8, round((speed * config.TTS_RATE - 180) / 20)))
        voice.Speak(text, 16)  # SPF_IS_NOT_XML; never interpret markup
        return np.frombuffer(bytes(stream.GetData()), dtype="<i2")
    finally:
        pythoncom.CoUninitialize()


def system_voice(text, speed):
    """The voice that comes with the computer: always there, and used when another voice fails."""
    if MAC:
        from .mac.voice import say
        return say(text, speed)
    return sapi(text, speed)


class Renderer:
    process = None
    discard = False

    def close(self):
        self.discard = False
        p, self.process = self.process, None
        if p:
            if p.poll() is None:
                p.kill()
            p.wait(timeout=3)
            p.stdin.close()
            p.stdout.close()

    def start(self):
        command = ([ROOT / "VoiceWorker/VoiceWorker.exe"] if FROZEN else
                   [ROOT / ".venv/voice/Scripts/python.exe", ROOT / "jarvis/voice_worker.py"])
        self.process = p = subprocess.Popen([*command, MODELS], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW,
            env={k: v for k, v in os.environ.items() if not k.startswith(("_PYI_", "PYTHONPATH"))})
        self.lines = lines = queue.Queue()

        def read():
            try:
                for line in p.stdout:
                    lines.put(line)
            finally:
                lines.put(b"")
        threading.Thread(target=read, daemon=True).start()

    def __call__(self, name, text, speed, stopped):
        if name == SYSTEM_VOICE:
            yield system_voice(text, speed)
            return
        # Never reuse a partial reply. Retain a warm child only if its end marker arrives.
        if self.discard:
            until = time.monotonic() + 1
            while self.discard:
                if stopped.is_set():
                    return
                try:
                    line = self.lines.get(timeout=.02)
                except queue.Empty:
                    line = None
                if line is not None and line.strip() == b".":
                    self.discard = False
                elif line == b"" or time.monotonic() > until:
                    self.close()
        if self.process is None:
            self.start()
        complete = False
        try:
            self.process.stdin.write((json.dumps([name, text, speed]) + "\n").encode())
            self.process.stdin.flush()
            deadline = time.monotonic() + 45
            while not stopped.is_set():
                if time.monotonic() > deadline:
                    raise TimeoutError
                try:
                    line = self.lines.get(timeout=0.02)
                except queue.Empty:
                    continue
                if not line:
                    raise BrokenPipeError
                if line.strip() == b".":
                    complete = True
                    return
                yield decode(line)
        finally:
            if not complete:
                if stopped.is_set():
                    self.discard = True
                else:
                    self.close()


class Output:
    """Keep the endpoint inactive between sentences. Drain before allowing a yes."""
    stream = None

    def close(self):
        if self.stream is not None:
            old, self.stream = self.stream, None
            old.close()

    def __call__(self, chunks, stopped):
        started = False
        try:
            for samples in chunks:
                if stopped.is_set():
                    break
                if self.stream is None:
                    self.stream = sd.RawOutputStream(samplerate=RATE, channels=1, dtype="int16",
                                                     latency="low", blocksize=480)
                if not started:
                    self.stream.start()
                    started = True
                for i in range(0, len(samples), 480):
                    if stopped.is_set():
                        break
                    self.stream.write(samples[i:i + 480].tobytes())
            if not started and not stopped.is_set():
                raise ValueError("no audio")
            if started:
                if stopped.is_set():
                    self.stream.abort()
                else:
                    self.stream.stop()
        except Exception:
            try:
                self.close()
            except Exception:
                log.warning("Could not close disconnected output")
            raise


@dataclass
class Job:
    text: str
    name: str
    speed: float
    warm: bool = False
    stopped: threading.Event = field(default_factory=threading.Event)
    done: threading.Event = field(default_factory=threading.Event)
    played: bool = False


class Voice:
    def __init__(self, render=None, sink=None):
        self.on_device_error = None
        self.render = render or Renderer()
        self.sink = sink or Output()
        self._lock = threading.Lock()
        self._queue = queue.Queue()
        self._pending = []
        self._tail = 0.
        self._reference = ""
        self.configure(config.TTS_NAME, config.TTS_SPEED, config.TTS_MODE)
        self._thread = threading.Thread(target=self._run, daemon=True, name="voice-output")
        self._thread.start()

    def configure(self, name, speed, mode):
        self.settings = (name if name in NAMES else next(iter(NAMES)), max(.8, min(1.2, float(speed))),
                         mode if mode in MODES else "Normal")

    def blocked(self):
        return bool(self._pending) or time.monotonic() < self._tail

    def reference(self):
        return self._reference if self.blocked() else ""

    def quiet(self, timeout=3):
        until = time.monotonic() + timeout
        while self.blocked():
            if time.monotonic() >= until:
                return False
            time.sleep(.01)
        return True

    def warm(self):
        name, speed, mode = self.settings
        if mode != "Silent" and name != SYSTEM_VOICE:
            self._queue.put(Job("Ready.", name, speed, warm=True))

    def say(self, text, wait=True, *, question=False, preview=None, cancel=None):
        name, speed, mode = preview or self.settings
        if not text or mode == "Silent":
            return False
        text = for_speech(str(text))
        if mode == "Brief" and not question:
            text = re.split(r"(?<=[.!?])\s+", text, 1)[0]
        job = Job(text, name, speed)
        with self._lock:
            if cancel and cancel.is_set():
                return False
            self._pending.append(job)
            self._queue.put(job)
        if not wait:
            return True
        if not job.done.wait(60 + len(text) / 8):  # long replies take minutes; this is only for a hang
            job.stopped.set()
            return False
        return job.played and not job.stopped.is_set()

    def stop(self):
        with self._lock:
            for job in self._pending:
                job.stopped.set()

    def close(self):
        self.stop()
        self._queue.put(None)
        self._thread.join(2)

    def reset_output(self):
        # Drain in order on the playback thread, including any warmup. A hung
        # driver must not let the engine tear down PortAudio under a writer.
        self.stop()
        closed = threading.Event()
        self._queue.put(closed)
        return closed.wait(2)

    def _chunks(self, job):
        sent = False
        for sentence in re.split(r"(?<=[.!?])\s+", job.text):
            if job.stopped.is_set():
                return
            for name in dict.fromkeys((job.name, SYSTEM_VOICE)):
                try:
                    produced = False
                    for chunk in self.render(name, sentence, job.speed, job.stopped):
                        if job.stopped.is_set():
                            return
                        produced = sent = True
                        yield chunk
                    if not produced:
                        raise ValueError("empty voice output")
                    break
                except Exception:
                    if sent or name == SYSTEM_VOICE or job.stopped.is_set():
                        raise
                    log.warning("Voice unavailable, using the system voice")
        job.played = sent

    def _run(self):
        while (job := self._queue.get()) is not None:
            if isinstance(job, threading.Event):
                try:
                    if isinstance(self.sink, Output):
                        self.sink.close()
                except Exception:
                    log.warning("Output close failed")
                finally:
                    job.set()
                continue
            try:
                if job.warm:
                    for _ in self.render(job.name, job.text, job.speed, job.stopped):
                        pass
                elif not job.stopped.is_set():
                    self._reference = job.text
                    self.sink(self._chunks(job), job.stopped)
            except Exception as error:
                job.played = False
                log.warning("Speech output failed")
                if isinstance(error, sd.PortAudioError) and self.on_device_error:
                    self.on_device_error()
            finally:
                if not job.warm:
                    with self._lock:
                        self._tail = time.monotonic() + TAIL
                        self._pending.remove(job)
                job.done.set()
        if isinstance(self.sink, Output):
            self.sink.close()
        if isinstance(self.render, Renderer):
            self.render.close()
