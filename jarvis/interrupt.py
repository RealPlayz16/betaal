"""Busy-only, local, fixed-vocabulary control listener. Never an action or approval source."""
import json
import logging
import queue
import re
import threading

import numpy as np

from . import names

CONTROLS = ("stop", "stop speaking", "never mind", "go to sleep", "mute the microphone")


ALIASES = {"stop it": "stop", "stop stop": "stop"}
SPOKEN = [name + phrase for name in ("", "jarvis ", "hey jarvis ") for phrase in (*CONTROLS, *ALIASES)]
PAUSE = 11  # frames (330 ms) of quiet that end a command; Vosk alone waits up to a second


def control(text):
    phrase = " ".join(re.sub(r"[.!?,]", " ", text.lower()).split())
    phrase = names.PREFIX.sub("", phrase)
    phrase = ALIASES.get(phrase, phrase)
    return phrase if phrase in CONTROLS else None


def accepted(phrase, confidence, rms, reference):
    if not control(phrase):
        return False
    if reference:
        # Conservative on speakers: require strong near speech and reject lexical echoes
        # even if a loud speaker would pass both thresholds.
        words = re.findall(r"[a-z]+", reference.lower())
        if set(phrase.split()).intersection(words) - {"the", "to"}:
            return False
        return rms >= .025 and confidence >= .94
    return confidence >= .82


class Listener:
    """Two ears while Betaal is busy. Vosk hears the control phrases, but only when nobody else is talking,
    so it is deaf while Betaal's own voice comes out of the speakers. The wake word does get through that:
    "Hey Betaal" silences the speech (it cancels nothing), and then "stop" can be heard."""

    def __init__(self, models, dispatch, reference, wake=None):
        import vosk
        vosk.SetLogLevel(-1)
        self.model = vosk.Model(str(models / "vosk-model-small-en-us-0.15"))
        self.dispatch = dispatch
        self.reference = reference
        self.wake = wake
        self.on_wake = None
        self.frames = queue.Queue(40)
        self.turn = None
        self.thread = threading.Thread(target=self._run, daemon=True, name="voice-interrupt")
        self.thread.start()

    def arm(self, token):
        self.turn = None if token is None else (token, object())

    def feed(self, frame):
        turn = self.turn
        if turn is not None:
            try:
                self.frames.put_nowait((turn, frame, self.reference()))
            except queue.Full:
                # Discard the entire broken utterance rather than losing a negation.
                if turn is self.turn:
                    self.arm(turn[0])

    def close(self):
        self.arm(None)
        self.frames.put(None)
        self.thread.join(1)

    def _run(self):
        from vosk import KaldiRecognizer
        active = None
        loud, still = 0., 0
        while (item := self.frames.get()) is not None:
            turn, data, reference = item
            if turn is not self.turn or turn[0].is_set():
                continue
            try:
                if active is not turn:
                    recognizer = KaldiRecognizer(self.model, 16000, json.dumps([*SPOKEN, "[unk]"]))
                    recognizer.SetWords(True)
                    active = turn
                    peak, recent = 0., ""
                    loud, still = 0., 0
                    if self.wake:
                        self.wake.reset()
                if self.wake and self.wake.feed(data) and not names.mentioned(reference or recent):
                    if reference and turn is self.turn:
                        if callback := getattr(self, "on_wake", None):
                            callback(turn[0])
                        self.dispatch("stop speaking", turn[0])
                    recognizer.Reset()  # what follows is a fresh command
                    peak, recent, loud, still = 0., "", 0., 0
                    continue
                rms = float(np.sqrt(np.mean((data.astype(np.float32) / 32768.) ** 2)))
                peak = max(peak, rms)
                recent = reference or recent
                loud = max(loud, rms)
                still = still + 1 if loud >= .01 and rms < loud * .15 else 0
                if recognizer.AcceptWaveform(data.tobytes()):
                    result = json.loads(recognizer.Result())
                elif still >= PAUSE:
                    result = json.loads(recognizer.FinalResult())
                else:
                    continue
                loud, still = 0., 0
                phrase = control(result.get("text", ""))
                confidence = min((w["conf"] for w in result.get("result", [])), default=0)
                if phrase and accepted(phrase, confidence, peak, recent) and turn is self.turn:
                    self.dispatch(phrase, turn[0])
                peak, recent = 0., ""
            except Exception:
                logging.getLogger(__name__).exception("Interrupt listener failed")
                active = None
