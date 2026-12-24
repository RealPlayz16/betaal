"""The first-prototype additions: PC check, first-start guide, "What can I say?", plain failure replies, AI idle
time, the problem report and the "Show extra features" switch. Everything runs off-screen with temporary folders; no microphone, sound or network."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from jarvis import pc_check  # noqa: E402
from jarvis.pc_check import Facts  # noqa: E402

SHOTS = Path(__file__).resolve().parents[3] / "prototype-screens"


def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def shoot(widget, name):
    """Saves a picture of a window for the report, outside the repository."""
    if os.environ.get("BETAAL_SHOTS"):
        widget.resize(widget.width(), max(widget.sizeHint().height(), widget.minimumSizeHint().height()))
        widget.show()
        app().processEvents()
        SHOTS.mkdir(exist_ok=True)
        widget.grab().save(str(SHOTS / f"{name}.png"))
        widget.hide()


class PcCheckTest(unittest.TestCase):
    def test_good_nvidia_pc(self):
        v = pc_check.judge(Facts([("NVIDIA GeForce RTX 5060 Laptop GPU", 8.0)], 16, 400, ["Microphone Array"]))
        self.assertEqual((v.level, v.can_continue), ("good", True))
        self.assertAlmostEqual(v.download_gb, 5.2)  # AI, speech and NVIDIA's library

    def test_slow_pcs_say_so_honestly(self):
        for gpus, ram in (([("Intel(R) UHD Graphics", 0.5)], 16), ([], 16), ([("NVIDIA GeForce GTX 1650", 4.0)], 16),
                          ([("AMD Radeon RX 6700 XT", 12.0)], 16), ([("NVIDIA GeForce RTX 4070", 12.0)], 4)):
            with self.subTest(gpus=gpus, ram=ram):
                v = pc_check.judge(Facts(gpus, ram, 100, ["Mic"]))
                self.assertEqual((v.level, v.can_continue), ("slow", True))
        v = pc_check.judge(Facts([("Intel(R) UHD Graphics", 0.5)], 16, 100, ["Mic"]))
        self.assertTrue(any("10 to 20 seconds" in i.detail for i in v.items))
        self.assertEqual(v.recommended, "small")  # and it says Betaal Small suits this PC better
        self.assertEqual(v.items[0].title, "Best for this PC: Betaal Small")
        self.assertAlmostEqual(v.download_gb, 3.9)  # no NVIDIA library without an NVIDIA card

    def test_not_enough_disk_stops(self):
        v = pc_check.judge(Facts([("NVIDIA GeForce RTX 5060 Laptop GPU", 8.0)], 16, 3.0, ["Mic"]))
        self.assertEqual((v.level, v.can_continue), ("stop", False))
        self.assertTrue(any(i.level == "stop" and "Free up 3 GB" in i.detail for i in v.items))

    def test_no_microphone_is_a_note_not_a_stop(self):
        v = pc_check.judge(Facts([("NVIDIA GeForce RTX 5060 Laptop GPU", 8.0)], 16, 400, []))
        self.assertTrue(v.can_continue)
        self.assertTrue(any(i.level == "warn" and "type commands" in i.detail for i in v.items))

    def test_unreadable_disk_does_not_block(self):
        v = pc_check.judge(Facts([("NVIDIA GeForce RTX 5060 Laptop GPU", 8.0)], 16, None, ["Mic"]))
        self.assertTrue(v.can_continue)

    def test_reads_this_pc_without_changing_anything(self):
        with tempfile.TemporaryDirectory() as folder:
            f = pc_check.facts(Path(folder) / "not-made-yet")
            self.assertFalse((Path(folder) / "not-made-yet").exists())
        self.assertGreater(f.free_gb, 0)
        self.assertGreater(f.ram_gb, 0)

    def test_only_asks_before_the_first_download(self):
        app()
        import sys
        from jarvis import config, local_ai, ui_pc_check
        installed = mock.patch.object(sys, "frozen", True, create=True)  # only the installed app checks
        installed.start()
        self.addCleanup(installed.stop)
        with tempfile.TemporaryDirectory() as home, mock.patch.object(local_ai, "MODELS", Path(home) / "m"), \
                mock.patch.dict(os.environ, {"OLLAMA_MODELS": str(Path(home) / "theirs")}):  # not this PC's Ollama
            self.assertFalse(local_ai.has_model(Path(home)))
            with mock.patch.object(config, "BUNDLED", True), \
                    mock.patch.object(ui_pc_check.PcCheckDialog, "exec", return_value=0) as shown:
                self.assertFalse(ui_pc_check.ask_if_needed())  # "Not now" stops Betaal
                self.assertEqual(shown.call_count, 1)
            manifest = Path(home) / "m" / "manifests" / "registry.ollama.ai" / "library" / "qwen3-vl" / "4b-instruct"
            manifest.parent.mkdir(parents=True)
            manifest.write_text("{}")
            with mock.patch.object(config, "OLLAMA_MODEL", "qwen3-vl:4b-instruct"), \
                    mock.patch.object(config, "BUNDLED", True), \
                    mock.patch.object(ui_pc_check.PcCheckDialog, "exec") as shown:
                self.assertTrue(local_ai.has_model(Path(home)))
                self.assertTrue(ui_pc_check.ask_if_needed())
                shown.assert_not_called()
        installed.stop()
        with mock.patch.object(config, "BUNDLED", True), mock.patch.object(ui_pc_check.PcCheckDialog, "exec") as shown:
            self.assertTrue(ui_pc_check.ask_if_needed())  # running from source: no download, no check
            shown.assert_not_called()

    def test_window(self):
        app()
        from jarvis.ui_pc_check import PcCheckDialog
        good = PcCheckDialog(pc_check.judge(Facts([("NVIDIA GeForce RTX 5060 Laptop GPU", 8.0)], 16, 412,
                                                  ["Microphone Array (Intel Smart Sound)"])))
        self.assertTrue(good.go.isEnabled())
        shoot(good, "1-pc-check-good")
        slow = PcCheckDialog(pc_check.judge(Facts([("Intel(R) UHD Graphics", 0.5)], 8, 120, [])))
        shoot(slow, "1-pc-check-slow")
        full = PcCheckDialog(pc_check.judge(Facts([("NVIDIA GeForce RTX 3060", 12.0)], 16, 2.0, ["Mic"])))
        self.assertFalse(hasattr(full, "go"))
        self.assertEqual(full.stop.text(), "Close Betaal")
        shoot(full, "1-pc-check-no-space")


if __name__ == "__main__":
    unittest.main()


class FakeEngine:
    """Only the signals and switches the guide uses. No microphone is opened."""

    def __init__(self):
        from PySide6.QtCore import QObject, Signal

        class Signals(QObject):
            idle_level = Signal(float)
            practice_woke = Signal()
            request_started = Signal(int, str, str)
            request_finished = Signal(int, str, str)
        self.s = Signals()
        for name in ("idle_level", "practice_woke", "request_started", "request_finished"):
            setattr(self, name, getattr(self.s, name))
        self.metering = self.practice = False
        self.wake_enabled, self.mic = True, object()
        self.switched = []

    def use_microphone(self, name):
        self.switched.append(name)


class TempData(unittest.TestCase):
    """Settings go to a temporary folder, never the real Betaal data folder."""

    def setUp(self):
        from jarvis import settings
        self.tmp = tempfile.TemporaryDirectory()
        folder = Path(self.tmp.name)
        self.patches = [mock.patch.object(settings, "DIR", folder),
                        mock.patch.object(settings, "FILE", folder / "settings.json")]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()


class WelcomeGuideTest(TempData):
    def test_closing_with_the_x_counts_as_seen(self):
        app()
        from jarvis import ui_welcome
        engine = FakeEngine()
        guide = ui_welcome.WelcomeGuide(engine, ["Microphone Array"])
        guide.show()
        guide.close()  # the window's X, not Skip or Finish
        self.assertFalse(ui_welcome.should_show())
        self.assertEqual((engine.metering, engine.practice), (False, False))

    def test_walkthrough(self):
        app()
        from jarvis import settings, ui_welcome
        engine = FakeEngine()
        self.assertTrue(ui_welcome.should_show())
        guide = ui_welcome.WelcomeGuide(engine, ["Microphone Array (Intel Smart Sound)", "Headset"])
        # 1. microphone: the bar follows the level, and a new choice is saved and used at once
        self.assertTrue(engine.metering)
        engine.idle_level.emit(0.42)
        self.assertEqual(guide.bar.value(), 42)
        shoot(guide, "2-guide-1-microphone")
        guide.mic.setCurrentIndex(2)
        self.assertEqual(engine.switched, ["Headset"])
        self.assertEqual(settings.load()["JARVIS_MIC_DEVICE"], "Headset")
        guide.mic.setCurrentIndex(0)
        self.assertNotIn("JARVIS_MIC_DEVICE", settings.load())  # back to the Windows default
        # 2. wake word practice: counted, and nothing else happens
        guide._next()
        self.assertEqual((engine.metering, engine.practice), (False, True))
        engine.practice_woke.emit()
        engine.practice_woke.emit()
        shoot(guide, "2-guide-2-wake-word")
        engine.practice_woke.emit()
        engine.practice_woke.emit()  # a fourth doesn't count
        self.assertEqual(guide.heard, 3)
        self.assertIn("every time", guide.wake_note.text())
        # 3. one command: only a spoken request counts
        guide._next()
        self.assertFalse(engine.practice)
        engine.request_started.emit(1, "what time is it", "typed")
        engine.request_finished.emit(1, "It's 4:30 PM.", "ok")
        self.assertIn("Waiting", guide.result.text())
        engine.request_started.emit(2, "what time is it", "voice")
        engine.request_finished.emit(2, "It's 4:31 PM on Wednesday, 23 December.", "ok")
        self.assertIn("It worked", guide.result.text())
        shoot(guide, "2-guide-3-command")
        guide._next()
        shoot(guide, "2-guide-4-done")
        finished = []
        guide.done.connect(finished.append)
        guide._next()
        self.assertEqual(finished, [True])
        self.assertFalse(ui_welcome.should_show())
        self.assertEqual((engine.metering, engine.practice), (False, False))

    def test_skip_is_remembered_and_stops_practice(self):
        app()
        from jarvis import ui_welcome
        engine = FakeEngine()
        guide = ui_welcome.WelcomeGuide(engine, [])
        guide._next()
        self.assertTrue(engine.practice)
        guide.skip.click()
        self.assertFalse(engine.practice)
        self.assertFalse(ui_welcome.should_show())

    def test_settings_can_open_it_again(self):
        app()
        from jarvis.ui_settings import SettingsWindow
        from PySide6.QtWidgets import QPushButton
        window = SettingsWindow()
        asked = []
        window.guide_requested.connect(lambda: asked.append(1))
        [b for b in window.findChildren(QPushButton) if b.text() == "Open the first-start guide"][0].click()
        self.assertEqual(asked, [1])


class EnginePracticeTest(unittest.TestCase):
    def test_practice_wake_does_not_start_a_request(self):
        """The engine's own loop: during practice a wake is only reported, and the mic level is sent while metering."""
        import numpy as np
        from jarvis import engine as engine_mod
        e = engine_mod.Engine.__new__(engine_mod.Engine)
        engine_mod.Engine.__init__(e)
        woke, levels, handled = [], [], []
        e.practice_woke.connect(lambda: woke.append(1))
        e.idle_level.connect(levels.append)
        frames = [np.full(480, 3000, np.int16), None]

        class Mic:
            def read_frame(self, timeout):
                if frames:
                    return frames.pop(0)
                e._quitting.set()

        class Wake:
            def feed(self, frame):
                return True

            def reset(self):
                pass
        e.mic, e.wake, e.wake_enabled = Mic(), Wake(), True
        e.metering = e.practice = True
        e._reminders_at = float("inf")
        e._handle_voice = lambda *a, **k: handled.append(1)
        with mock.patch.object(e, "_listening_for_wake", return_value=True):
            e._loop()
        self.assertEqual((woke, handled), ([1], []))
        self.assertEqual(len(levels), 1)
        self.assertGreater(levels[0], 0)


class HelpTest(TempData):
    def test_every_listed_command_is_instant(self):
        """Each is handled without the AI: by the instant commands, or by timers and reminders (temporary folder)."""
        from evals import fakedesk
        from jarvis import fastpath, help as help_card, personal
        fakedesk.install(fakedesk.default_desk())
        self.assertEqual(len(help_card.COMMANDS), 10)
        for say, _ in help_card.COMMANDS:
            with self.subTest(say):
                plan = fastpath.match(say)
                if plan:
                    self.assertNotEqual(plan[0][0], "_help")
                else:
                    reply = personal.handle(say, lambda q: True)
                    self.assertIsNotNone(reply)
                    self.assertEqual(reply.status, "ok")

    def test_asking_shows_the_card_and_says_a_short_answer(self):
        from evals import fakedesk
        from jarvis import fastpath, help as help_card
        fakedesk.install(fakedesk.default_desk())
        for text in ("What can I say?", "what can you do", "Help.", "Hey Betaal, what can I say?", "show me the commands"):
            with self.subTest(text):
                events = []
                reply = fastpath.try_handle(text, lambda q: False, lambda kind, data: events.append(kind))
                self.assertEqual((str(reply), reply.status), (help_card.spoken(), "ok"))
                self.assertEqual(events, ["help"])
        for text in ("help me write an email to Sam", "what can you do about the noise", "open help"):
            with self.subTest(text):
                self.assertNotEqual((fastpath.match(text) or [("",)])[0][0], "_help")

    def test_card(self):
        app()
        from jarvis.ui_help import HelpCard
        card = HelpCard()
        shoot(card, "3-what-can-i-say")


class PlainRepliesTest(unittest.TestCase):
    def test_internal_messages_become_plain_sentences_with_a_next_step(self):
        from jarvis.plain import say
        cases = {
            "Error: no installed app matches 'Fotoshop'. For a website use open_url.":
                "I can't find an app called Fotoshop.",
            "Error: not typing. This is a password box; the user must fill it in.": "never type into password boxes",
            "Error: not typing. Keyboard focus is on a button, not a text box. Click the text box first.":
                "no text box is selected",
            "Error: not typing. 'notes.txt - Notepad' already has the user's text. Press ctrl+n for a new document first.":
                "Open a new document first",
            "Error: asked 2 Notepad window(s) to close, but 1 stayed open. It may be asking to save.":
                "Some Notepad windows stayed open",
            "Error: unknown position 'sideways'. Use left, right, top, bottom, a corner, center or next screen.":
                "the next screen",
            "Spotify has nothing ready to play. Pick something in it first.": "Spotify has nothing ready to play.",
        }
        for message, expected in cases.items():
            with self.subTest(message):
                said = say(message)
                self.assertIn(expected, said)
                for jargon in ("Error", "open_url", "ctrl+n", "focus_window", "the user"):
                    self.assertNotIn(jargon, said)

    def test_the_typing_guard_still_refuses_and_ends_the_request(self):
        """Only the words changed: the same request is still blocked, and nothing is typed."""
        from evals import fakedesk
        from jarvis import plain, policy, tools
        desk = fakedesk.install(fakedesk.default_desk())
        tools.begin_request("Open a new Chrome tab and such for cat videos.", lambda: False)
        outcome = policy.perform("type_text", {"text": "cat videos", "press_enter": True}, lambda q: True)
        self.assertEqual((outcome.status, outcome.terminal, outcome.message), ("blocked", True, plain.TYPE_GUARD))
        self.assertFalse(getattr(desk, "typed", None))
        self.assertEqual(policy.ending(outcome), plain.TYPE_GUARD)
        self.assertNotIn("Please say what to type and where", plain.TYPE_GUARD)

    def test_failures_people_hear_have_no_internal_words(self):
        from jarvis import plain, policy
        for text in (plain.NOT_DONE, plain.LOST, plain.CRASHED, plain.TYPE_GUARD, policy.NOT_DONE):
            self.assertNotIn("Error", text)
        self.assertIn("what can I say", policy.NOT_DONE)


class IdleTimeTest(unittest.TestCase):
    def test_ai_leaves_the_graphics_card_after_ten_minutes_and_it_can_be_changed(self):
        import importlib
        from jarvis import config
        before = dict(vars(config))
        self.addCleanup(lambda: vars(config).update(before))  # put every setting back as it was
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("JARVIS_KEEP_ALIVE", None)
            with mock.patch.object(config._settings, "load", return_value={}):
                self.assertEqual(importlib.reload(config).OLLAMA_KEEP_ALIVE, "10m")
            with mock.patch.object(config._settings, "load", return_value={"JARVIS_KEEP_ALIVE": "2m"}):
                self.assertEqual(importlib.reload(config).OLLAMA_KEEP_ALIVE, "2m")  # settings.json can change it

    def test_every_ai_call_uses_it(self):
        from jarvis import agent_ollama
        src = Path(agent_ollama.__file__).read_text(encoding="utf-8")
        self.assertEqual(src.count("keep_alive=config.OLLAMA_KEEP_ALIVE"), src.count("keep_alive="))


class ReportTest(unittest.TestCase):
    LOG = "\n".join([
        "2026-12-23 15:01:30,227 INFO jarvis.engine: wake word heard",
        "2026-12-23 15:01:36,006 INFO jarvis.engine: speech 2.3 s, level 0.114, confidence -0.04",
        # what a debug-mode period can write: words, a path and the user name must never reach the report
        "2026-12-23 15:01:37,000 INFO jarvis.engine: request 4 (voice): remind me to call Priya about the loan",
        "2026-12-23 15:01:38,000 INFO jarvis.memory: saved note: my PIN is 4321",
        r"2026-12-23 15:01:39,000 WARNING jarvis.tools: typed into C:\Users\testuser\Documents\diary.txt",
        "2026-12-23 15:01:40,000 ERROR jarvis.engine: _request_body (details hidden) "
        "[KeyError at engine.py:812 > agent_ollama.py:240]",
        "2026-12-23 15:01:41,000 ERROR jarvis.engine: startup failed [OSError at engine.py:360]",
        "2026-12-23 15:01:42,000 WARNING httpx: HTTP Request: POST http://127.0.0.1:11535/api/chat",
        "Traceback (most recent call last):",
        r'  File "C:\Users\testuser\AppData\Local\Programs\Betaal\_internal\jarvis\engine.py", line 812',
    ])
    SECRETS = ("Priya", "loan", "PIN", "4321", "diary", "testuser", "Documents", "Traceback", "api/chat")

    def test_report_holds_only_safe_lines(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, {"USERNAME": "testuser"}):
            log = Path(folder) / "betaal.log"
            log.write_text(self.LOG, encoding="utf-8")
            from jarvis import diagnostics
            text = diagnostics.report(None, log)
        for secret in self.SECRETS:
            self.assertNotIn(secret, text)
        self.assertIn("KeyError at engine.py:812", text)
        self.assertIn("startup failed [OSError at engine.py:360]", text)
        self.assertIn("speech 2.3 s, level 0.114, confidence -0.04", text)
        self.assertIn("Betaal Medium 1.2", text)
        self.assertIn("Graphics:", text)

    def test_scrub_is_a_last_guard(self):
        from jarvis.diagnostics import scrub
        with mock.patch.dict(os.environ, {"USERNAME": "testuser"}):
            self.assertEqual(scrub(r"at C:\Users\testuser\x.txt by TestUser"), "at <path> by <user>")

    def test_window_shows_first_and_sends_nothing(self):
        app()
        from PySide6.QtGui import QGuiApplication
        from jarvis import diagnostics, ui_report
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, {"USERNAME": "testuser"}):
            log = Path(folder) / "betaal.log"
            log.write_text(self.LOG, encoding="utf-8")
            text = diagnostics.report(None, log)
        with mock.patch.object(ui_report.QDesktopServices, "openUrl") as opened:
            window = ui_report.ReportDialog(text)
            self.assertEqual(window.text.toPlainText(), text)  # shown in full before anything else
            opened.assert_not_called()
            shoot(window, "6-report-a-problem")
            window.copy.click()
            self.assertEqual(QGuiApplication.clipboard().text(), text)
            window.github.click()
            url = opened.call_args[0][0].toString()
            self.assertEqual(url, diagnostics.ISSUES)  # the page only: nothing of the report in the link


class ExtrasSwitchTest(TempData):
    """Settings, Advanced, "Show extra features", in both states."""
    EXTRA_ASKS = ["Show numbers.", "Show me the grid.", "Create a routine called morning: open Notepad.",
                  "What are my routines?", "Delete the morning routine.", "Switch to a different AI model."]

    def setUp(self):
        from evals import fakedesk
        fakedesk.install(fakedesk.default_desk())  # a pretend desktop, so nothing real is touched
        self.addCleanup(fakedesk.uninstall)
        super().setUp()  # then all saved data goes to this test's own temporary folder

    def say(self, text, extras, confirm=lambda _: False):
        from jarvis import config, router
        agent = mock.Mock()
        agent.run.return_value = "AI"
        with mock.patch.object(config, "EXTRAS", extras):
            reply = router.handle(text, agent, confirm, fast=True)
        return reply, agent

    def test_off_hides_them_and_says_how_to_turn_them_on(self):
        for text in self.EXTRA_ASKS:
            with self.subTest(text=text):
                reply, agent = self.say(text, False, confirm=lambda _: self.fail("nothing to confirm"))
                self.assertEqual(reply.status, "blocked")
                self.assertIn("turn on Show extra features", reply)
                agent.run.assert_not_called()

    def test_on_they_work_as_before(self):
        asked = []
        reply, _ = self.say("Create a routine called morning: open Notepad.", True, lambda q: asked.append(q) or False)
        self.assertEqual(reply.status, "declined")  # still asks first, as before
        self.assertTrue(asked)
        for text in self.EXTRA_ASKS:
            with self.subTest(text=text):
                reply, _ = self.say(text, True)
                self.assertNotIn("Show extra features", str(reply))

    def test_saved_routines_are_kept_while_off(self):
        from jarvis import routines
        routines.save("morning", ["Open Notepad"])
        before = routines.all_routines()
        reply, _ = self.say("Start my morning routine.", False, confirm=lambda _: self.fail("must not run"))
        self.assertEqual(reply.status, "blocked")
        reply, _ = self.say("start morning", False, confirm=lambda _: self.fail("must not run"))
        self.assertEqual(reply.status, "blocked")
        self.assertEqual(routines.all_routines(), before)
        reply, _ = self.say("Delete the morning routine.", False)
        self.assertEqual(routines.all_routines(), before)
        reply, _ = self.say("What are my routines?", True)
        self.assertIn("Morning", reply)  # back as soon as the switch is on

    def test_the_ai_gets_no_grid_or_numbers_while_off(self):
        from jarvis import config, policy, tools
        names = lambda: {t["function"]["name"] for t in tools.ollama_tool_definitions()}
        with mock.patch.object(config, "EXTRAS", True):
            self.assertTrue({"show_grid", "grid_zoom", "show_numbers"} <= names())
        with mock.patch.object(config, "EXTRAS", False):
            self.assertFalse({"show_grid", "grid_zoom", "show_numbers"} & names())
            for name in ("show_grid", "show_numbers"):
                outcome = policy.perform(name, {}, lambda _: self.fail("no question"))
                self.assertEqual(outcome.status, "blocked")

    def test_safety_and_basics_do_not_change(self):
        from jarvis import config, fastpath, personal
        for extras in (True, False):
            with self.subTest(extras=extras), mock.patch.object(config, "EXTRAS", extras):
                self.assertEqual(fastpath.match("stop"), [("_stop", {})])
                self.assertEqual(fastpath.match("mute"), [("set_volume", {"mute": True})])
                asked = []
                reply = fastpath.try_handle("Close all my Chrome tabs.", lambda q: asked.append(q) or False)
                self.assertEqual((reply.status, len(asked)), ("declined", 1))  # still asks every time
                asked = []
                reply = personal.handle("Remind me in 10 minutes to stretch.", lambda q: asked.append(q) or True)
                self.assertIsNotNone(reply)
                self.assertNotIn("extra feature", reply)

    def test_what_can_i_say_follows_the_switch(self):
        from jarvis import config, fastpath, help as help_card
        for extras in (True, False):
            with self.subTest(extras=extras), mock.patch.object(config, "EXTRAS", extras):
                said = [say for say, _ in help_card.commands()]
                self.assertEqual(len(said), 10)
                self.assertEqual("Show numbers" in said, extras)
                self.assertEqual("click by voice" in help_card.spoken(), extras)
                for say in said:
                    if not say.startswith("Remind"):
                        self.assertIsNotNone(fastpath.match(say.lower()), say)

    def test_settings_advanced_section(self):
        app()
        from jarvis import config, routines, ui_settings
        routines.save("morning", ["Open Notepad"])
        from jarvis import logs
        with mock.patch.object(config, "EXTRAS", True), mock.patch("jarvis.audio.input_devices", return_value=[]), \
                mock.patch.object(logs, "_debug_until", 0.0):  # saving resets the private-log timer: put it back
            window = ui_settings.SettingsWindow()
            window.open(["qwen3-vl:4b-instruct"], "qwen3-vl:4b-instruct", True, False)
            self.assertTrue(window.model_card.isVisibleTo(window))
            self.assertTrue(window.routines_card.isVisibleTo(window))
            self.assertEqual(window._values()["JARVIS_EXTRAS"], "1")
            shoot(window.extras.parentWidget(), "7-settings-advanced")
            window.extras.setChecked(False)
            self.assertFalse(window.model_card.isVisibleTo(window))
            self.assertFalse(window.routines_card.isVisibleTo(window))
            self.assertEqual(window._values()["JARVIS_EXTRAS"], "0")
            # the moved settings live in Advanced, next to the switch
            advanced = window.extras.parentWidget()
            for widget in (window.sensitivity, window.words, window.speed, window.debug):
                self.assertIs(widget.parentWidget(), advanced)
            saved = []
            window.saved.connect(lambda changed, *_: saved.append(changed))
            window._save()
            window.close()
        self.assertEqual(saved[0], {"JARVIS_EXTRAS": "0"})
        self.assertEqual([r["name"] for r in routines.all_routines()], ["Morning"])


class ExtrasDefaultTest(unittest.TestCase):
    def test_extras_are_off_unless_turned_on(self):
        import importlib
        from jarvis import config
        before = dict(vars(config))
        self.addCleanup(lambda: vars(config).update(before))
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("JARVIS_EXTRAS", None)
            with mock.patch.object(config._settings, "load", return_value={}):
                self.assertFalse(importlib.reload(config).EXTRAS)
            with mock.patch.object(config._settings, "load", return_value={"JARVIS_EXTRAS": "1"}):
                self.assertTrue(importlib.reload(config).EXTRAS)


class EditionTest(TempData):
    """Small and Medium: one codebase, different defaults; data stays when moving between them."""

    def test_which_edition(self):
        from jarvis import edition
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(edition, "_app_folder", return_value=Path(folder)):
            with mock.patch.dict(os.environ, {"JARVIS_EDITION": ""}):
                self.assertEqual(edition.current(), "medium")
            with mock.patch.dict(os.environ, {"JARVIS_EDITION": "small"}):
                self.assertEqual(edition.current(), "small")
                (Path(folder) / "edition.txt").write_text("medium", encoding="ascii")
                self.assertEqual(edition.current(), "medium")  # the installer's file wins
                (Path(folder) / "edition.txt").write_text("large", encoding="ascii")
                self.assertEqual(edition.current(), "medium")  # an edition that doesn't exist (any more)

    def defaults(self, name, saved=None):
        import importlib
        from jarvis import config, edition
        before = dict(vars(config))
        self.addCleanup(lambda: vars(config).update(before))
        keep = {k: os.environ.pop(k) for k in ("JARVIS_STT_MODEL", "JARVIS_STT_DEVICE", "JARVIS_TTS_NAME",
                                                "JARVIS_EDITION") if k in os.environ}
        self.addCleanup(os.environ.update, keep)
        with mock.patch.object(edition, "current", return_value=name), \
                mock.patch.object(config._settings, "load", return_value=dict(saved or {})):
            c = importlib.reload(config)
            return c.EDITION, c.AI, c.STT_MODEL, c.STT_DEVICE, c.TTS_NAME

    def test_edition_defaults(self):
        self.assertEqual(self.defaults("small"), ("small", False, "small.en", "cpu", "sapi"))
        self.assertEqual(self.defaults("medium"), ("medium", True, "small.en", "auto", "pocket"))

    def test_moving_between_editions_keeps_data(self):
        from jarvis import edition, memory, reminders, settings
        saved = {"JARVIS_STT_MODEL": "large-v3-turbo", "JARVIS_TTS_NAME": "pocket", "JARVIS_MIC_DEVICE": "Headset",
                 "JARVIS_WAKE_WORD_THRESHOLD": "0.4", "JARVIS_WELCOME_DONE": "1"}
        # an older Medium user's own choices stay
        self.assertEqual(self.defaults("medium", saved)[2:], ("large-v3-turbo", "auto", "pocket"))
        # the same user installs Small: its processor speech and Windows voice apply, every other setting stays
        self.assertEqual(self.defaults("small", saved)[2:], ("small.en", "cpu", "sapi"))
        settings.save(saved)
        memory_file = Path(settings.DIR) / "memory.json"
        memory_file.write_text('{"notes": ["kept"]}', encoding="utf-8")
        update = edition.switched(settings.load(), "small")
        settings.save(update)
        after = settings.load()
        self.assertNotIn("JARVIS_STT_MODEL", after)
        self.assertEqual({k: after[k] for k in ("JARVIS_MIC_DEVICE", "JARVIS_WAKE_WORD_THRESHOLD", "JARVIS_WELCOME_DONE")},
                         {"JARVIS_MIC_DEVICE": "Headset", "JARVIS_WAKE_WORD_THRESHOLD": "0.4", "JARVIS_WELCOME_DONE": "1"})
        self.assertEqual(memory_file.read_text(encoding="utf-8"), '{"notes": ["kept"]}')
        self.assertEqual(edition.switched(after, "small"), {})  # only once
        self.assertEqual(self.defaults("medium", after)[2:], ("small.en", "auto", "pocket"))  # and back to Medium
        self.assertEqual(edition.switched({}, "medium"), {"JARVIS_EDITION_SEEN": "medium"})

    def test_small_answers_what_it_cannot_do_and_never_acts(self):
        from evals import fakedesk
        from jarvis import config, edition, router
        fakedesk.install(fakedesk.default_desk())
        self.addCleanup(fakedesk.uninstall)
        agent = edition.NoAI()
        with mock.patch.object(config, "AI", False):
            for text in ("What's the capital of Australia?", "Write an email to my boss in Notepad.",
                         "Summarise this page."):
                reply = router.handle(text, agent, lambda _: self.fail("nothing to confirm"), fast=True)
                self.assertEqual((str(reply), reply.status), (edition.NEEDS_MEDIUM, "blocked"))
            self.assertEqual(router.handle("Open Notepad.", agent, lambda _: True, fast=True).status, "ok")
            asked = []
            reply = router.handle("Close all my Chrome tabs.", agent, lambda q: asked.append(q) or False, fast=True)
            self.assertEqual((reply.status, len(asked)), ("declined", 1))  # confirmations are the same

    def test_pc_check_recommends(self):
        good = Facts([("NVIDIA GeForce RTX 5060 Laptop GPU", 8.0)], 16, 400, ["Mic"])
        mid = Facts([("NVIDIA GeForce RTX 3060", 6.0)], 16, 400, ["Mic"])
        weak = Facts([("Intel(R) UHD Graphics", 0.5)], 16, 400, ["Mic"])
        self.assertEqual([pc_check.recommend(f) for f in (good, mid, weak)], ["medium", "medium", "small"])
        v = pc_check.judge(weak, "small")
        self.assertEqual((v.level, v.can_continue, v.download_gb), ("good", True, 0.5))
        v = pc_check.judge(good, "small")
        self.assertEqual(v.items[0].title, "Best for this PC: Betaal Medium")
        self.assertEqual(pc_check.judge(good, "medium").items[0].title[:8], "Graphics")  # no advice when it fits
        self.assertEqual(pc_check.judge(Facts([], 16, 1.0, []), "small").can_continue, False)

    def test_small_needs_no_voice_engine(self):
        import importlib
        from jarvis import config, tts
        self.addCleanup(importlib.reload, tts)
        with mock.patch.object(config, "EDITION", "small"):
            importlib.reload(tts)
            self.assertEqual(list(tts.NAMES), ["sapi"])
            voice = tts.Voice.__new__(tts.Voice)
            voice.configure("pocket", 1, "Normal")  # a Medium setting falls back to the Windows voice
            self.assertEqual(voice.settings[0], "sapi")
