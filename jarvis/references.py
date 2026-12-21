"""Short-lived, worker-local references. Window text is only a label and identity check."""
import re
import time

from . import fastpath, intent, policy, router
from .fastpath import Reply

TTL = 30
ORDINALS = {"first": 0, "second": 1, "third": 2, "fourth": 3}
CHOICE = re.compile(r"(?:the )?(first|second|third|fourth)(?: one| window)?|"
                    r"(?:number |window |option )?(one|two|three|four|[1-4])")
NUMBERS = {"one": 0, "two": 1, "three": 2, "four": 3}
OTHER = {"the other one", "the other window", "i meant the other window", "i meant the other one"}


class References:
    def __init__(self):
        self.clear()

    def clear(self):
        self.until = 0
        self.last = self.previous = self.generation = None
        self.choices = ()
        self.kind = ""

    def missing(self):
        self.clear()
        return Reply.of("Which app or window do you mean?", "blocked")

    def answers(self, text, generation):
        """Only picks one of the windows Betaal has just asked about."""
        t = text.strip().lower().rstrip(".!").strip()
        return bool(self.generation == generation and time.monotonic() < self.until
                    and self.kind.startswith("choose_") and CHOICE.fullmatch(t))

    def handle(self, text, agent, confirm, stopped, on_event, generation):
        from . import tools
        if self.generation != generation or time.monotonic() >= self.until:
            self.clear()
        self.generation = generation
        t = text.strip().lower().rstrip(".!").strip()
        if stopped():
            return Reply.of("Stopped.", "cancelled")
        if intent.is_read_only(text) or intent.is_withdrawn(text):
            self.clear()
            return router.handle(text, agent, confirm, stopped, on_event)

        choice = CHOICE.fullmatch(t)
        volume = re.fullmatch(r"(?:actually,? )?make it (\d{1,3})(?: ?%| percent)?", t)
        correction = re.fullmatch(r"(?:no,?|actually,?|i meant) ([\w +.-]+)", t)
        target = None
        close = False
        if choice or t in OTHER:
            if choice:
                word = choice[1] or choice[2]
                i = int(word) - 1 if word.isdigit() else {**ORDINALS, **NUMBERS}[word]
                if i >= len(self.choices):
                    return self.missing()
                target = self.choices[i]
            elif len(self.choices) == 2 and self.last in self.choices:
                target = next(w for w in self.choices if w != self.last)
            else:
                return self.missing()
            close = self.kind == "choose_close"
        # Without a remembered window or setting, the sentence means what it always did.
        elif t in ("close it", "close that window") and self.last:
            if tools.snapshot() != self.last:
                return self.missing()
            target, close = self.last, True
        elif t == "go back" and self.previous and self.last:
            if tools.snapshot() != self.last:
                return self.missing()
            target = self.previous
        elif volume and self.kind == "set_volume":
            if int(volume[1]) > 100:
                return self.missing()
            text = f"set volume to {int(volume[1])}"
        elif correction and (app := tools.resolve_app(correction[1])):
            if self.kind not in ("open_app", "focus_window", "choose_focus"):
                return self.missing()
            if self.last and self.last in tools.windows_of(app):
                return self.missing()
            text = ("open " if self.kind == "open_app" else "switch to ") + app
        elif re.match(r"(?:send|type|paste|write|close)\b", t) and self.kind.startswith("choose_"):
            return self.missing()

        if target is None:
            plan = fastpath.match(text)
            name, args = plan[0] if plan else ("", {})
            if name == "focus_window" or (name == "close_app_windows" and not re.search(r"\b(all|every)\b", t)):
                app = args.get("title_contains") or args["app"]
                found = tuple(tools.windows_of(app))
                if len(found) > 1:
                    self.last = self.previous = None
                    self.choices = found[:4]
                    self.kind = "choose_focus" if name == "focus_window" else "choose_close"
                    self.until = time.monotonic() + TTL
                    labels = " or ".join(f"{i}: {w.title}" for i, w in enumerate(self.choices, 1))
                    return Reply.of(f"Which window, {labels}?", "ok")
                if found:
                    target, close = found[0], name == "close_app_windows"

        if target is not None:
            if not target.pid or tools.snapshot(target.hwnd) != target:
                return self.missing()
            req = tools.begin_request(text, stopped)
            req.selected_window = target
            name = "close_app_windows" if close else "focus_window"
            args = {"app": target.exe} if close else {"title_contains": target.exe}
            on_event("tool", {"name": name, "args": args, "label": tools.label(name, args), "fast": True})
            outcome = policy.perform(name, args, confirm)
            on_event("tool_result", {"name": name, "status": outcome.status, "result": outcome.message})
            reply = Reply.of(outcome.message, outcome.status)
        else:
            self.choices = ()
            reply = router.handle(text, agent, confirm, stopped, on_event)
            req = tools.request

        if stopped() or reply.status != "ok" or name not in ("open_app", "focus_window", "set_volume"):
            self.clear()
        else:
            self.until = time.monotonic() + TTL
            self.kind = name
            self.last = self.previous = None
            if name != "set_volume" and req.target and req.target == tools.snapshot():
                self.last, self.previous = req.target, req.start
        return reply
