"""One yes/no question to the user. The first answer is final; later ones are ignored."""
from __future__ import annotations

import re
import threading
import time
from typing import Optional

_YES = {"yes", "yeah", "yep", "yup", "sure", "ok", "okay", "go ahead", "do it", "confirm", "please do", "affirmative",
        "yes please", "yes do it", "yes go ahead", "yeah sure", "yeah go ahead", "yeah do it", "sure go ahead",
        "okay go ahead", "ok go ahead", "yes yes", "yes jarvis", "yes i do", "yes you should", "of course", "yes i did", "yes that's right",
        "that's right", "correct", "yes close it", "yes you can"}
NO = {"no", "nope", "nah", "no thanks", "don't"}  # refusing is safe, so these count even when barely heard
CLICK_GUARD_S = 0.4  # a double click on one question must not answer the next


def parse_answer(heard: str) -> Optional[bool]:
    """True only for a plain yes. Anything else that was said ("yes but wait") counts as no; silence is None."""
    t = re.sub(r"[^a-z' ]+", " ", heard.lower().replace("’", "'"))
    t = re.sub(r"\s+", " ", t).strip()
    if not t or t == "yet":  # how a short "yeah" is often heard: not a yes, but not a refusal either
        return None
    return t in _YES


class Decision:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._done = threading.Event()
        self._value: Optional[bool] = None
        self.opened = time.monotonic()

    def resolve(self, value: bool) -> bool:
        """Returns False if it was already answered."""
        with self._lock:
            if self._done.is_set():
                return False
            self._value = bool(value)
            self._done.set()
            return True

    def click(self, value: bool) -> bool:
        if value and time.monotonic() - self.opened < CLICK_GUARD_S:
            return False
        return self.resolve(value)

    def answered(self) -> bool:
        return self._done.is_set()

    def wait(self, timeout: float) -> bool:
        return self._done.wait(timeout)

    @property
    def approved(self) -> bool:
        return self._value is True
