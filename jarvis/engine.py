"""The background worker behind the tray app: listen -> transcribe -> act -> speak.

Everything slow (microphone, Whisper, the model, UI automation) runs on one worker thread.
The UI only calls the thread-safe methods below and listens to the Qt signals.
"""
import logging
import queue
import threading
import time
import traceback

import numpy as np
from PySide6.QtCore import QObject, Signal

from . import audio, config, fastpath, intent, logs, memory, personal, reminders
from . import stt as stt_mod
from .plat import MAC, keys_text
from .references import References
from .interrupt import Listener, control
from .tts import MODELS, Voice
from .approval import NO, Decision, parse_answer

if MAC:
    import subprocess
else:
    import winsound

log = logging.getLogger("jarvis.engine")

CONFIRM_TIMEOUT_S = 45.0
FOLLOWUP_S = 6.0          # time to start speaking
REMINDER_CHECK_S = 2.0  # how often to look for due timers and reminders
FOLLOWUP_SPEECH_S = 10.0  # and then to finish. Endless talk is a video, not a follow-up
ADMISSION_S = 12.0        # how long to wait for a yes to a request heard without "Hey Betaal"


def ending(text):
    return text.lower().replace("’", "'").strip(" \n.!?,") in {
        "that's all", "that is all", "thanks", "thank you", "never mind", "nevermind"
    }


def _chime_path() -> str:
    """A soft two-note chime, written once to the Betaal data folder."""
    import wave
    path = logs.LOG_DIR / "chime.wav"
    if not path.exists():
        rate = 22050
        parts = []
        for freq, dur in ((784, 0.09), (1175, 0.14)):
            t = np.arange(int(rate * dur)) / rate
            env = np.minimum(1, t / 0.01) * np.exp(-t * 18)
            parts.append(0.35 * env * np.sin(2 * np.pi * freq * t))
        pcm = (np.concatenate(parts) * 32767).astype(np.int16)
        logs.LOG_DIR.mkdir(parents=True, exist_ok=True)
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(pcm.tobytes())
    return str(path)


def _chime() -> None:
    try:
        if MAC:
            subprocess.Popen(["/usr/bin/afplay", _chime_path()])
            return
        winsound.PlaySound(_chime_path(), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
    except Exception:
        pass


class Engine(QObject):
    # state: starting, ready, listening, transcribing, thinking, acting, speaking, confirm, done, error, idle
    state = Signal(str, str, str)          # state, title, detail
    level = Signal(float)                  # microphone level while listening, 0..1
    request_started = Signal(int, str, str)  # id, text, source ("voice" / "typed")
    request_step = Signal(int, str)        # id, action label
    request_step_result = Signal(int, str)  # id, tool result
    request_finished = Signal(int, str, str)  # id, reply, status (ok / stopped / error)
    confirm_requested = Signal(str)        # question
    confirm_closed = Signal()
    failure = Signal(str, str)             # message, details
    models_changed = Signal(list, str)     # installed models, current
    start_failed = False  # opening the app again then starts it afresh
    wake_changed = Signal(bool)            # "Hey Betaal" listening on/off
    word_suggested = Signal(str)
    ready = Signal(str)                    # description of the brain
    numbers = Signal(list)                 # (number, left, top, right, bottom) on screen; empty hides them
    grid = Signal(list)                    # the mouse grid's 9 boxes, same shape
    idle_level = Signal(float)             # microphone level between requests, 0..1, only while the guide shows it
    practice_woke = Signal()
    help_requested = Signal()              # show the "What can I say?" card               # the wake word was heard during the guide's practice; nothing else happens

    def __init__(self) -> None:
        super().__init__()
        self._queue: "queue.Queue[tuple[str, object]]" = queue.Queue()
        self._lock = threading.Lock()
        self._muted = False
        self._heard_app = ("", 0., -1)
        self._last_retry = -100.
        self.refs = References()
        self.followups = config.FOLLOWUPS
        self.session_monitored = True
        self._suspended = set()
        self._reply_token = None
        self._resume = threading.Event()
        self._listener = None
        self._mic_lock = threading.Lock()
        self._retry_audio_at = None
        self._audio_pending = False
        self._audio_error = ""
        self._generation = 0                 # Stop raises it; work admitted under an older one never runs
        self._cancel = threading.Event()     # of the current request; set once, never cleared, replaced per request
        self._decision: Decision | None = None  # the yes/no question on screen, if any
        self._voice_pending = False
        self._quitting = threading.Event()
        self._busy = threading.Event()
        self._next_id = 1
        self._reminders_at = 0.0             # when to look for due timers and reminders next (monotonic)
        self._thread = threading.Thread(target=self._main, name="jarvis-engine", daemon=True)
        self.stt = self.voice = self.agent = self.mic = self.wake = None
        self.wake_enabled = config.WAKE_WORD_ENABLED
        self.alive = False

    # ---------- thread-safe API for the UI ----------
    def start(self) -> None:
        self._thread.start()

    @property
    def generation(self) -> int:
        return self._generation

    def talk(self) -> None:
        with self._lock:
            if self._busy.is_set() or self._voice_pending:
                return
            self._muted = False
            self._voice_pending = True
            self._queue.put(("voice", self._generation))

    # ----- the first-start guide -----
    metering = False   # send idle_level while waiting for the wake word
    practice = False   # wake word practice: count it, don't start listening for a command

    def use_microphone(self, name: str) -> None:
        """Switch to another microphone now (the guide's choice), on the engine's own thread."""
        config.MIC_DEVICE = name
        self.audio_changed()

    def submit_text(self, text: str, generation: int | None = None) -> None:
        """Pass the generation from when the user hit Send if there was a delay, so a Stop in between counts."""
        text = text.strip()
        if text:
            with self._lock:
                self._queue.put(("text", (text, self._generation if generation is None else generation)))

    def stop_task(self, *, expected=None, mute=False) -> None:
        with self._lock:
            if expected is not None and expected is not self._cancel:
                return
            if mute:
                self._muted = True
            self._resume.clear()
            self._generation += 1
            self._cancel.set()
            decision = self._decision
            if self.voice is not None:
                self.voice.stop()
        if decision is not None:
            decision.resolve(False)
        if mute and self.mic:
            try:
                with self._mic_lock:
                    if self.mic:
                        self.mic.pause()
            except Exception:
                self.audio_changed()
            self.state.emit("done", "Microphone muted", "Press Talk to resume.")

    def _interrupt(self, phrase, token):
        if not control(phrase) or token.is_set():
            return
        if phrase == "stop speaking":
            with self._lock:
                if token is self._cancel and self.voice:
                    self.voice.stop()
            return
        self.stop_task(expected=token, mute=phrase == "mute the microphone")
        if phrase == "go to sleep" and token.is_set() and not self._muted:
            self.set_wake(True)

    def session_event(self, reason, inactive):
        with self._lock:
            if inactive:
                self._suspended.add(reason)
            else:
                self._suspended.discard(reason)
            self._queue.put(("session", None))
        if inactive:
            self.stop_task()
        elif reason == "suspend":
            self.audio_changed()

    def audio_changed(self):
        # Safe from a notification or output thread. Only the engine opens devices.
        self.stop_task()
        with self._lock:
            if not self._audio_pending and not self._quitting.is_set():
                self._audio_pending = True
                self._queue.put(("audio", None))

    def _drop_mic(self):
        if self._listener:
            self._listener.arm(None)
        with self._mic_lock:
            old, self.mic = self.mic, None
            if old:
                try:
                    old.tap = None
                    old.stop()
                except Exception:
                    log.warning("Could not close disconnected input")

    def _offline(self, error, *, cancel_turn=True):
        if cancel_turn:
            self.stop_task()
        self._drop_mic()
        self._busy.clear()
        self._retry_audio_at = time.monotonic() + 5
        message = f"{error}. Retrying audio. Typed commands still work."
        if self._audio_error != message:
            self._audio_error = message
            self.failure.emit(message, "")
            self.state.emit("error", "Audio unavailable", message)

    def _connect_audio(self, refresh=True):
        self._drop_mic()
        if self._suspended or self._quitting.is_set():
            self._retry_audio_at = 0
            return
        try:
            if refresh:
                if isinstance(self.voice, Voice) and not self.voice.reset_output():
                    raise audio.AudioFault("Waiting for the speaker to disconnect")
                audio.refresh_devices()
            self.mic = audio.Microphone()
            self._init_interrupts()
            self._enable_wake(self.wake_enabled)
        except Exception as error:
            # Already between turns. Failed retries must not invalidate queued typed work.
            self._offline(error, cancel_turn=False)
            return
        self._retry_audio_at = None
        self._audio_error = ""
        if refresh:
            self.state.emit("done", "Microphone muted" if self._muted else "Audio ready",
                            "Press Talk to resume." if self._muted else "Ready for a new request.")

    def _wake_during_reply(self, token):
        with self._lock:
            if (token is self._cancel and token is self._reply_token and not token.is_set()
                    and not self._suspended and not self._muted and self._decision is None):
                if self.mic:
                    self.mic.flush()  # forget audio buffered while thinking, before playback stops
                self._resume.set()

    def _init_interrupts(self):
        self.mic.gate = lambda: self._suspended or self._muted or self.voice.blocked()
        if self._listener:
            self.mic.tap = self._listener.feed
            return
        try:
            from .wake import WakeWord
            self._listener = Listener(MODELS, self._interrupt, self.voice.reference, WakeWord())
            self._listener.on_wake = self._wake_during_reply
            self.mic.tap = self._listener.feed
        except Exception:
            log.exception("Interrupt recognizer unavailable")
            self.failure.emit("Voice Stop unavailable. Use the Stop button or shortcut.", "")

    def _arm(self, token):
        if not self._listener or not self.mic:
            return
        with self._mic_lock:
            if token is not None and not self._muted and not token.is_set():
                self._listener.arm(token)
                self.mic.start()
            else:
                self._listener.arm(None)
                if not self._listening_for_wake():
                    self.mic.pause()

    def _speak(self, text, cancel, question=False):
        if cancel.is_set():
            return False
        if isinstance(self.voice, Voice):
            ok = self.voice.say(text, question=question, cancel=cancel)
            return ok and (not question or self.voice.quiet())
        return self.voice.say(text) is not False

    def answer_confirm(self, yes: bool) -> None:
        """A click on Yes or No. Ignored if that question was already answered."""
        with self._lock:
            decision = self._decision
        if decision is not None:
            if decision.click(yes) and self.voice:
                self.voice.stop()

    def _admit(self, generation: int) -> "threading.Event | None":
        """Start a request: its own stop signal, or None if it was stopped before it began."""
        with self._lock:
            if self._suspended or self._audio_pending or generation != self._generation or self._quitting.is_set():
                return None
            self._cancel = threading.Event()
            return self._cancel

    def preview(self, name, speed):
        with self._lock:
            if not self.busy and self._decision is None:
                self._queue.put(("preview", (self._generation, name, speed)))

    def set_model(self, name: str) -> None:
        self._queue.put(("model", name))

    def set_wake(self, enabled: bool, threshold: float | None = None) -> None:
        if enabled:  # switching it on by hand also ends "mute the microphone"
            self._muted = False
        self._queue.put(("wake", (enabled, threshold)))

    def refresh_models(self) -> None:
        self._queue.put(("models", None))

    def shutdown(self, wait: float = 4.0) -> None:
        self._quitting.set()  # before anything else: queued requests must not start
        self.stop_task()
        self._queue.put(("quit", None))
        self._thread.join(timeout=wait)

    @property
    def busy(self) -> bool:
        return self._busy.is_set()

    # ---------- worker thread ----------
    def _main(self) -> None:
        try:
            import pythoncom
            pythoncom.CoInitialize()
        except Exception:
            pass
        try:
            self._startup()
        except Exception as error:
            log.exception("startup failed")
            self.start_failed = True
            from . import local_ai
            local_ai.stop_server()
            self.failure.emit(f"Betaal couldn't start: {error}", traceback.format_exc())
            self.state.emit("error", "Couldn't start", str(error))
            self._drain_until_quit()
            return
        try:
            self._loop()
        finally:
            self._cleanup()

    def _startup(self) -> None:
        self.state.emit("starting", "Starting Betaal", "Loading speech recognition…")
        from .stt import Transcriber
        from .tts import Voice
        from . import tools  # noqa: F401  (pywinauto must load on this COM thread)

        try:
            app_names = [n for n, _ in tools._get_start_apps()]
        except Exception:
            app_names = []
        self.state.emit("starting", "Starting Betaal", f"Loading speech recognition ({config.STT_MODEL})…")
        from . import local_ai
        speech = local_ai.speech_model(config.STT_MODEL, lambda done: self.state.emit(
            "starting", "Setting up Betaal (1 of 2)", f"Downloading speech recognition, only once · {done}"),
            self._quitting.is_set)
        if config.BUNDLED:
            local_ai.gpu_library(lambda done: self.state.emit(
                "starting", "Setting up Betaal (1 of 2)", f"Downloading speech recognition for your NVIDIA card · {done}"),
                self._quitting.is_set)
        self.stt = Transcriber(app_names, speech)
        log.info("Whisper %s on %s", config.STT_MODEL, self.stt.device)
        self.voice = Voice()
        self.voice.on_device_error = self.audio_changed
        self.voice.warm()
        if not config.AI:  # Betaal Small: instant commands only, no AI server or download
            from .edition import NoAI
            self.agent = NoAI()
            brain = config.EDITION_TITLE
        else:
            from .agent_ollama import OllamaAgent, ensure_ollama_running
            self.state.emit("starting", "Starting Betaal", "Starting the local AI…")
            if ensure_ollama_running():
                log.info("Ollama was not running; started it")
            if config.BUNDLED:
                client = OllamaAgent.connect()
                if config.OLLAMA_MODEL not in {m.model for m in client.list().models}:
                    local_ai.pull(client, config.OLLAMA_MODEL, lambda done: self.state.emit(
                        "starting", "Setting up Betaal (2 of 2)", f"Downloading the AI, only once · {done}"),
                        self._quitting.is_set)
            self.agent = OllamaAgent()
            self.state.emit("starting", "Starting Betaal", f"Loading {self.agent.model} onto the GPU…")
            self.agent.warm_up()
            brain = f"{self.agent.model}, local"
        self._emit_models()
        self._connect_audio(refresh=False)
        self.alive = True
        self.ready.emit(f"{brain} · speech on {self.stt.device}")
        how = (f"Say “{config.WAKE_PHRASE}” or press " if self.wake_enabled and self.wake else "Press ") + keys_text(config.TALK_HOTKEY)
        if self.mic:
            self.state.emit("ready", "Betaal is ready", f"{how} and speak.")

    def _emit_models(self) -> None:
        if hasattr(self.agent, "installed_models"):
            try:
                self.models_changed.emit(self.agent.installed_models(), self.agent.model)
            except Exception:
                log.exception("listing models failed")

    def _ring_due(self) -> None:
        """Say any timers and reminders that are due. Ones that came due while the PC was off or asleep are said
        as missed. Checked between requests, so a reminder never interrupts a question Betaal is asking."""
        self._reminders_at = time.monotonic() + REMINDER_CHECK_S
        try:
            due = reminders.take_due()
        except Exception:
            log.exception("reminder check failed")
            return
        if not due:
            return
        text = " ".join(reminders.announcement(item) for item in due)
        rid, self._next_id = self._next_id, self._next_id + 1
        self.request_started.emit(rid, "Missed reminder" if all(i.get("missed") for i in due) else "Reminder", "system")
        self.request_finished.emit(rid, text, "ok")
        self.state.emit("speaking", "Reminder", text)
        cancel = threading.Event()
        self._busy.set()
        try:
            self._arm(cancel)
            self._speak(text, cancel)
        finally:
            self._arm(None)
            self._busy.clear()
        self.state.emit("done", "Reminder", text)

    def _loop(self) -> None:
        while not self._quitting.is_set():
            if time.monotonic() >= self._reminders_at:
                self._ring_due()
            if (not self._suspended and self._retry_audio_at is not None
                    and time.monotonic() >= self._retry_audio_at and not self._audio_pending):
                self._connect_audio()
            try:
                kind, arg = self._queue.get(timeout=0.005 if self._listening_for_wake() else 0.25)
            except queue.Empty:
                if self._audio_pending or not self._listening_for_wake():
                    continue
                generation = self._generation
                try:
                    frame = self.mic.read_frame(timeout=0.05)
                    if frame is not None and self.metering:
                        self._meter(frame)
                    if (frame is None or self._audio_pending or not self._listening_for_wake()
                            or not self.wake.feed(frame)):
                        continue
                    if self.practice:
                        log.info("wake word heard (practice)")
                        self.practice_woke.emit()
                        self.wake.reset()
                        continue
                except Exception as error:
                    self._offline(error)
                    continue
                kind, arg = "heard", generation
            if kind == "quit" or self._quitting.is_set():
                return
            try:
                if kind == "audio":
                    with self._lock:
                        self._audio_pending = False
                    self._connect_audio()
                elif kind in ("voice", "heard"):
                    if kind == "heard":
                        log.info("wake word heard")
                    self._handle_voice(int(arg), after_wake=kind == "heard")
                    self._rearm_wake()
                elif kind == "text":
                    text, generation = arg
                    cancel = self._admit(generation)
                    if cancel is None:
                        log.info("a typed request was stopped before it started")
                        continue
                    self._run_request(text, "typed", cancel)
                    self._rearm_wake()
                elif kind == "preview":
                    generation, name, speed = arg
                    cancel = self._admit(generation)
                    if cancel is not None:
                        self._busy.set()
                        try:
                            self._arm(cancel)
                            self.voice.say("Ready when you are.", preview=(name, speed, "Normal"), cancel=cancel)
                        finally:
                            self._arm(None)
                            self._busy.clear()
                            self._rearm_wake()
                elif kind == "session":
                    if self.mic and not self._audio_pending:
                        if self._suspended:
                            self.mic.pause()
                        else:
                            self.mic.flush()
                            self._rearm_wake()
                elif kind == "wake":
                    enabled, threshold = arg
                    self._enable_wake(bool(enabled))
                    if threshold is not None and self.wake:
                        self.wake.threshold = float(threshold)
                elif kind == "model":
                    self.state.emit("starting", "Switching model", f"Loading {arg}…")
                    self.agent.set_model(str(arg))
                    self.agent.warm_up()
                    from . import settings
                    settings.save({"JARVIS_OLLAMA_MODEL": self.agent.model})
                    self._emit_models()
                    self.ready.emit(f"{self.agent.model}, local · speech on {self.stt.device}")
                    self.state.emit("done", "Model switched", f"Now using {self.agent.model}.")
                elif kind == "models":
                    self._emit_models()
            except (audio.AudioFault, audio.sd.PortAudioError) as error:
                self._offline(error)
            except Exception as error:
                log.exception("%s failed", kind)
                self.failure.emit(f"{type(error).__name__}: {error}", traceback.format_exc())
                self.state.emit("error", "Something went wrong", str(error))

    def _drain_until_quit(self) -> None:
        while True:
            kind, _ = self._queue.get()
            if kind == "quit":
                return

    def _cleanup(self) -> None:
        self.alive = False
        if self._listener:
            self._listener.close()
        if isinstance(self.voice, Voice):
            self.voice.close()
        try:
            if self.mic:
                self.mic.stop()
        except Exception:
            pass
        from . import local_ai
        local_ai.stop_server()

    # ---------- listening ----------
    # ---------- wake word ----------
    _metered_at = 0.0

    def _meter(self, frame) -> None:
        now = time.monotonic()
        if now - self._metered_at > 0.05:
            self._metered_at = now
            rms = float(np.sqrt(np.mean((frame.astype(np.float32) / 32768) ** 2)))
            self.idle_level.emit(min(1.0, rms * 12))

    def _listening_for_wake(self) -> bool:
        # Session eligibility. The queue separately gates reads during a device reset.
        return bool(not self._suspended and self.wake_enabled and self.wake and self.mic and not self._muted
                    and not (isinstance(self.voice, Voice) and self.voice.blocked()))

    def _enable_wake(self, enabled: bool) -> None:
        if self.mic is None:
            self.wake_enabled = enabled
            self.wake_changed.emit(enabled)
            return
        if enabled and self.wake is None:
            from .wake import WakeWord
            self.wake = WakeWord()
        self.wake_enabled = enabled
        if enabled and not self._muted and not self._suspended:
            self.mic.start()
            self.wake.reset()
        else:
            self.mic.pause()
        log.info("wake word %s", "on" if enabled else "off")
        self.wake_changed.emit(enabled)

    def _rearm_wake(self) -> None:
        """Forget audio heard while busy (including Betaal's own voice) before listening for the wake word again."""
        if isinstance(self.voice, Voice):
            self.voice.quiet()
        if self._muted:  # say so last, or "Stopped" would hide it
            self.state.emit("done", "Microphone muted", "Press Talk to resume.")
        if not self._audio_pending and self._listening_for_wake():
            self.mic.start()
            self.mic.flush()
            self.wake.reset()

    def _record(self, should_stop, flush: bool = True, after_name: bool = False) -> "object | None":
        if self.mic is None or self._muted:
            return None
        with self._mic_lock:
            if self._muted or should_stop():
                return None
            self.mic.start()
        last = [0.0]

        def on_level(rms: float) -> None:
            now = time.monotonic()
            if now - last[0] > 0.05:
                last[0] = now
                self.level.emit(min(1.0, rms * 12))
        try:
            kwargs = {}
            if hasattr(self.mic, "continuation"):
                kwargs["after_name"] = after_name
                kwargs["adaptive"] = self._decision is None and bool(self._listener or self.wake_enabled)
            return self.mic.record_utterance(should_stop=should_stop, on_level=on_level, flush=flush, **kwargs)
        except OSError as error:
            raise audio.AudioFault(str(error)) from error
        finally:
            if not self._listening_for_wake() and not self._listener:
                self.mic.pause()
            elif not getattr(self.mic, "provisional", False) and not getattr(self.mic, "tail", False):
                self.mic.flush()

    def _transcribe_command(self, audio, stopped):
        result = self.stt.transcribe(audio)
        if getattr(self.mic, "provisional", False) is True and not stopped():
            short = result.lower().strip(" .?!") in {"volume up", "volume down", "what time is it", "go back"}
            if not (short or control(result) or ending(result)):
                full = self.mic.continuation(audio, stopped)
                if full is None or stopped():
                    return ""
                if full is not audio:
                    result = self.stt.transcribe(full)
        return result

    def _handle_voice(self, generation: int, after_wake: bool = False, again: bool = False) -> None:
        cancel = self._admit(generation)
        self._voice_pending = False
        if cancel is None:
            return
        if self.mic is None:
            self.state.emit("error", "No microphone", "Type your command in the Activity window instead.")
            return
        self._busy.set()
        try:
            self.state.emit("listening", "Listening…", "Go ahead" if after_wake else "Speak now")
            if not again:
                _chime()
            # After "Hey Betaal" keep what's already buffered, so "Hey Betaal, open Notepad" works in one breath.
            text = None
            audio = self._record(cancel.is_set, flush=not after_wake, after_name=after_wake)
            if getattr(self.mic, "tail", False) is True and not cancel.is_set():
                # Most likely the end of "Hey Betaal" and then a pause. Keep listening for the request.
                text = self.stt.transcribe(audio)
                if not (control(text) or fastpath.match(text)):
                    log.info("only the name so far, still listening")
                    text = None
                    audio = self._record(cancel.is_set, flush=False)
            if cancel.is_set():
                self.state.emit("done", "Stopped", "The task was cancelled.")
                return
            if audio is None:
                self.state.emit("done", "Didn't catch that", "Press the hotkey and try again.")
                return
            self._arm(cancel)
            self.state.emit("transcribing", "Got it", "…")
            if text is None:
                text = self._transcribe_command(audio, cancel.is_set)
            quality = getattr(self.stt, "last_quality", {})
            log.info("heard %r %s", text, quality)
            if isinstance(audio, np.ndarray) and quality:  # numbers only, so a bad microphone shows in the log
                log.info(logs.HEARING, len(audio) / 16000, float(np.sqrt(np.mean(audio ** 2))),
                         float(quality["avg_logprob"]))
            if cancel.is_set():  # Stop pressed while Whisper was working
                self.state.emit("done", "Stopped", "The task was cancelled.")
                return
            if not text:
                self.state.emit("done", "Didn't catch that", "Press the hotkey and try again.")
                return
            if quality and stt_mod.is_unclear(text, quality):
                log.info("unclear speech, asking again instead of acting")
                self.state.emit("speaking", "Sorry, say that again?", f"I heard “{text}”")
                if time.monotonic() - self._last_retry > 15:
                    self._last_retry = time.monotonic()
                    self._speak("Sorry, say that again?", cancel)
                    if not again and not cancel.is_set():  # it just asked, so it must also listen
                        self._arm(None)
                        return self._handle_voice(generation, again=True)
                self.state.emit("done", "Didn't catch that", f"I heard “{text}”. Say “{config.WAKE_PHRASE}” and try again.")
                return
            self._last_retry = -100.
            if phrase := control(text):
                self._interrupt(phrase, cancel)
                if not self._muted:
                    self.state.emit("done", "Okay", f"Say “{config.WAKE_PHRASE}” when you need me." if self.wake_enabled else "")
                return
            self._conversation(text, "voice", cancel)
        finally:
            self._arm(None)
            self._busy.clear()

    # ---------- acting ----------
    def _run_request(self, text: str, source: str, cancel: threading.Event) -> None:
        self._busy.set()
        try:
            if self.wake_enabled:  # hands-free is off: a typed request must not open the microphone
                self._arm(cancel)
            self._conversation(text, source, cancel)
        finally:
            self._arm(None)
            self._busy.clear()

    def _conversation(self, text, source, cancel):
        history = []
        passive = False
        while not cancel.is_set():
            if ending(text):
                self.refs.clear()
                self.state.emit("idle", "Ready", "")
                return
            original = text
            if source == "voice":
                try:
                    words = stt_mod.parse_words(config.PERSONAL_WORDS)
                except ValueError:
                    words = {}
                text = stt_mod.command_words(text, words)
            if passive and (self.refs.answers(text, self.generation) or fastpath.match(text) == [("current_time", {})]):
                passive = False  # picks a window Betaal just asked about, or only asks the time
            chat = passive and intent.is_chat(text, bool(history)) and hasattr(self.agent, "chat_followup")
            if passive and not chat:
                # Nobody said "Hey Betaal", so this could be the TV. Check first, unless the action asks by itself.
                plan = fastpath.match(text)
                asks = bool(plan) and (plan[0][0] in ("close_app_windows", "close_window") or plan[0][1].get("keys") == "ctrl+w")
                if not (plan or intent.sounds_like_a_command(text)) or not (asks or self._confirm(text, cancel, admission=True)):
                    self.state.emit("idle", "Ready", "")
                    return
            if cancel.is_set():
                return
            if source == "voice":
                before, when, generation = self._heard_app
                if generation == self.generation and time.monotonic() - when < 30:
                    if hint := stt_mod.suggestion(before, original):
                        self.word_suggested.emit(hint)
                self._heard_app = (original if stt_mod.app_phrase(original) else "", time.monotonic(), self.generation)
            else:
                self._heard_app = ("", 0., -1)
            self._resume.clear()
            result = self._request_body(text, source, cancel, history if chat else None)
            if (not result or self._muted or self._suspended or not self.mic
                    or not self.wake_enabled or not self.session_monitored):
                return
            reply, played = result
            if isinstance(self.voice, Voice) and not self.voice.quiet():
                return
            explicit = self._resume.is_set()
            if not explicit and (not self.followups or not played):
                return
            if cancel.is_set() or not self._queue.empty():
                return
            if chat or intent.is_chat(text):
                history = (history + [{"role": "user", "content": text},
                                      {"role": "assistant", "content": str(reply)}])[-6:]
            else:
                history = []
            while True:
                self._arm(None)
                self.state.emit("listening", "Listening…", "Speak now" if explicit else "Follow-up · 6 seconds")
                # record_utterance gives up by itself after 6 seconds without speech
                deadline = time.monotonic() + (config.MAX_UTTERANCE_S if explicit else FOLLOWUP_SPEECH_S) + FOLLOWUP_S
                def closed():
                    return (cancel.is_set() or self._muted or self._suspended or not self._queue.empty()
                            or (not explicit and not self.followups))
                audio = self._record(lambda: closed() or time.monotonic() >= deadline, flush=not explicit)
                if closed() or audio is None or time.monotonic() >= deadline:
                    self.state.emit("idle", "Ready", "")
                    return
                self._arm(cancel)
                self.state.emit("transcribing", "Got it", "…")
                text = self._transcribe_command(audio, closed)
                quality = getattr(self.stt, "last_quality", {})
                # The wake word isn't listened for here, so saying it in the recording counts the same.
                called = getattr(self.stt, "called", False) is True
                if closed() or (not text and not called) or (quality and stt_mod.is_unclear(text, quality)):
                    self.state.emit("idle", "Ready", "")
                    return
                if called:
                    explicit = True
                    if not text:  # only the name: now wait for the request
                        continue
                break
            if ending(text):
                self.refs.clear()
                self.state.emit("idle", "Ready", "")
                return
            if parse_answer(text) is True or text.lower().strip(" .!?") == "no":
                self.state.emit("idle", "Ready", "")
                return
            if phrase := control(text):
                self._interrupt(phrase, cancel)
                self.state.emit("idle", "Ready", "")
                return
            source, passive = "voice", not explicit

    def _request_body(self, text, source, cancel, chat_history=None):
        rid, self._next_id = self._next_id, self._next_id + 1
        self.request_started.emit(rid, text, source)
        private = memory.private() or personal.is_personal(text)
        log.info("request %d (%s): %s", rid, source, "(private)" if private else text)
        self.state.emit("thinking", "Thinking…", f"“{text}”")

        def on_event(kind: str, data: dict) -> None:
            if kind == "thinking" and data.get("step", 0) > 0:
                self.state.emit("thinking", "Thinking…", f"“{text}”")
            elif kind == "tool":
                self.request_step.emit(rid, ("⚡ " if data.get("fast") else "") + data["label"])
                self.state.emit("acting", data["label"] + "…", f"“{text}”")
            elif kind == "tool_result":
                self.request_step_result.emit(rid, data["result"])
            elif kind == "numbers":
                self.numbers.emit(list(data["marks"]))
            elif kind == "grid":
                self.grid.emit(list(data["cells"]))
            elif kind == "help":
                self.help_requested.emit()

        try:
            if chat_history is not None:
                reply = self.agent.chat_followup(text, chat_history, cancel.is_set)
            else:
                reply = self.refs.handle(text, self.agent, confirm=lambda action: self._confirm(action, cancel),
                                         stopped=cancel.is_set, on_event=on_event, generation=self.generation)
            status = reply.status
            if cancel.is_set():
                status, reply = "stopped", "Stopped."
        except (audio.AudioFault, audio.sd.PortAudioError) as error:
            self._offline(error)
            status, reply = "stopped", "Audio disconnected."
        except Exception as error:
            log.exception("request %d failed", rid)
            from .plain import CRASHED
            status, reply = "error", CRASHED  # the details go to the Activity window and the log
            self.failure.emit(f"{type(error).__name__}: {error}", traceback.format_exc())
        log.info("request %d -> %s: %s", rid, status, "(private)" if private else reply)
        # The windows know three endings; anything that didn't work is shown as an error.
        shown = {"ok": "ok", "declined": "ok", "stopped": "stopped"}.get(status, "error")
        self.request_finished.emit(rid, str(reply), shown)
        if status == "error":
            self.state.emit("error", "Something went wrong", reply)
            self._speak("Something went wrong. The details are in the activity window.", cancel)
        elif status == "stopped":
            self.state.emit("done", "Stopped", "The task was cancelled.")
        else:
            self.state.emit("speaking", "Betaal", reply)
            self._reply_token = cancel
            try:
                played = self._speak(reply, cancel)
            finally:
                self._reply_token = None
            if not cancel.is_set():
                self.state.emit("done", "Betaal", reply)
                if status == "ok":
                    return reply, played

    def _confirm(self, action: str, cancel: threading.Event, admission=False) -> bool:
        question = f"Did you say: {action.strip().rstrip('.!?')}?" if admission else f"Should I {action}?"
        decision = Decision()
        with self._lock:
            if cancel.is_set():
                return False
            self._decision = decision
        deadline = time.monotonic() + CONFIRM_TIMEOUT_S
        self.confirm_requested.emit(question)
        self.state.emit("confirm", "Say yes or no" if self.mic and not self._muted else "Confirm", question)
        try:
            played = self._speak(question, cancel, question=True)
            deadline = time.monotonic() + (ADMISSION_S if admission else CONFIRM_TIMEOUT_S)
            # Listen until there is an answer, also when replies are silent. A cough or an unclear word is not one.
            while (not decision.answered() and not self._muted and self.mic is not None
                   and not cancel.is_set() and time.monotonic() < deadline):
                if self.voice.blocked() if isinstance(self.voice, Voice) else not played:
                    decision.wait(.03)  # its own voice must never answer
                    continue
                audio = self._record(lambda: decision.answered() or cancel.is_set() or time.monotonic() > deadline)
                if audio is None:
                    decision.wait(min(.03, max(0., deadline - time.monotonic())))
                    continue
                if not decision.answered() and not cancel.is_set() and time.monotonic() < deadline:
                    heard = self.stt.transcribe(audio)
                    quality = getattr(self.stt, "last_quality", {})
                    answer = parse_answer(heard)
                    if quality and stt_mod.is_unclear(heard, quality) and heard.lower().strip(" .,!?") not in NO:
                        answer = None
                    log.info("confirmation heard: %r %s -> %s", heard, quality, answer)
                    if control(heard) and answer is not None and not decision.answered():
                        self._interrupt(control(heard), cancel)
                    if answer is not None and time.monotonic() <= deadline:
                        decision.resolve(answer)  # no effect if you clicked while Whisper was working
            if not decision.answered():  # no microphone: wait for a click (or Stop)
                decision.wait(max(0.0, deadline - time.monotonic()))
            decision.resolve(False)  # too late now
        finally:
            with self._lock:
                self._decision = None
            self.confirm_closed.emit()
        approved = decision.approved and not cancel.is_set()
        self.state.emit("acting" if approved else "thinking", "Approved" if approved else "Declined", question)
        return approved
