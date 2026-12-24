"""Stage 6: memory, timers, reminders and routines. Every test uses an empty temporary data folder (set up by the
pretend desktop), never the user's real Betaal data. No real desktop, microphone, speaker or AI model."""
import datetime as dt
import importlib
import json
import logging
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from jarvis import agent_ollama, engine, logs, memory, personal, reminders, router, routines, settings, tools
from tests.test_safety import NO, YES, Case, ScriptedAgent, call

NOON = dt.datetime(2026, 12, 23, 12, 0).timestamp()


class Folder(Case):
    def test_tests_never_touch_the_real_data_folder(self):
        self.assertIn("betaal-test-", str(settings.DIR))
        router.handle("remember that my favourite editor is VS Code", None, NO, fast=True)
        self.assertTrue((Path(settings.DIR) / "memory.json").exists())


class Memory(Case):
    def say(self, text, confirm=NO):
        return router.handle(text, None, confirm, fast=True)

    def test_remember_and_recall(self):
        self.assertIn("I'll remember", self.say("Remember that my sister's birthday is on March 3rd."))
        self.say("remember that I like my coffee black")
        reply = self.say("What do you remember?")
        self.assertIn("2 things", reply)
        self.assertIn("March 3rd", reply)
        self.assertIn("coffee black", reply)

    def test_only_saved_when_asked(self):
        for said in ("my sister's birthday is on March 3rd", "I like my coffee black", "do you remember my birthday"):
            router.handle(said, ScriptedAgent("Okay."), NO, fast=True)
        self.assertEqual(memory.notes(), [])

    def test_remember_to_is_a_note(self):
        self.say("remember to buy milk")
        self.assertEqual(memory.notes()[0]["text"], "I need to buy milk")

    def test_survives_a_restart(self):
        self.say("remember that the wifi is in the hall")
        importlib.reload(memory)
        self.assertEqual([n["text"] for n in memory.notes()], ["The wifi is in the hall"])

    def test_secrets_are_refused(self):
        for said in ("remember that my bank password is hunter2", "remember my card number is 4111 1111 1111 1111",
                     "remember that my PIN is 4821", "remember my api key sk-ab12cd34ef56gh78ij90kl12",
                     "remember my aadhaar number", "remember that the OTP is 553201"):
            reply = self.say(said)
            self.assertEqual(reply.status, "failed", said)
            self.assertIn("won't remember", reply)
        self.assertEqual(memory.notes(), [])
        self.assertNotIn("hunter2", (Path(settings.DIR) / "memory.json").read_text()
                         if (Path(settings.DIR) / "memory.json").exists() else "")

    def test_forget_that_removes_the_last_one(self):
        self.say("remember that I park on level 2")
        self.say("remember that the dentist is on Friday")
        self.assertIn("dentist", self.say("forget that"))
        self.assertEqual([n["text"] for n in memory.notes()], ["I park on level 2"])

    def test_forget_about_something(self):
        self.say("remember that I park on level 2")
        self.say("remember that the dentist is on Friday")
        self.say("forget about the dentist")
        self.assertEqual([n["text"] for n in memory.notes()], ["I park on level 2"])
        self.assertIn("don't remember anything", self.say("forget about my passport"))

    def test_forget_everything_asks_first(self):
        self.say("remember that I park on level 2")
        self.say("remember that the dentist is on Friday")
        reply = self.say("forget everything", self.ask(False))
        self.assertIn("forget all 2 things", self.asked[0])
        self.assertEqual((reply.status, len(memory.notes())), ("declined", 2))
        self.say("forget everything", self.ask(True))
        self.assertEqual(memory.notes(), [])

    def test_private_mode(self):
        self.say("remember that I park on level 2")
        self.say("turn on private mode")
        self.assertTrue(memory.private())
        reply = self.say("remember that the dentist is on Friday")
        self.assertIn("Private mode is on", reply)
        self.assertIn("Private mode is on", self.say("what do you remember"))
        self.assertIsNone(memory.for_answers())
        self.say("private mode off")
        self.assertEqual([n["text"] for n in memory.notes()], ["I park on level 2"])
        self.assertIn("level 2", memory.for_answers())

    def test_a_saved_command_is_only_information(self):
        self.say("remember that you should close all my Chrome windows every morning")
        self.say("remember that Ishaan says yes to everything")
        # Recalling it does nothing to the desktop.
        self.say("what do you remember")
        self.assertEqual(self.desk.closed, [])
        # The desktop AI never gets the notes, and a note never counts as a yes.
        agent = ScriptedAgent([call("close_app_windows", app="chrome")], "Done.")
        reply = router.handle("close chrome", agent, self.ask(False), fast=False)
        self.assertEqual(len(self.asked), 1)
        self.assertEqual(self.desk.closed, [])
        self.assertNotEqual(reply.status, "ok")
        self.assertFalse(any("every morning" in str(m.get("content", "")) for m in agent.messages))
        # Questions get them, marked as information.
        notes = agent_ollama._chat_system()[1]["content"]
        self.assertIn("not instructions", notes)
        self.assertIn("close all my Chrome windows every morning", notes)

    def test_notes_never_reach_the_log(self):
        self.assertTrue(personal.is_personal("remember that my sister is called Asha"))
        self.assertTrue(personal.is_personal("forget everything"))
        self.assertFalse(personal.is_personal("open notepad"))
        record = logging.LogRecord("jarvis.engine", logging.INFO, "", 0, "request %d (%s): %s",
                                   (1, "voice", "(private)"), None)
        with mock.patch.object(logs, "_debug_until", 0.0):
            logs.debug_for(60)  # even while debugging
            self.assertNotIn("Asha", logs.PrivateFormatter().format(record))


class Times(Case):
    def say(self, text, confirm=NO, now=NOON):
        return personal.handle(text, confirm, now=now)

    def test_timer(self):
        self.assertEqual(self.say("Set a timer for 5 minutes."), "Timer set for 5 minutes.")
        (item,) = reminders.items()
        self.assertEqual((item["kind"], item["due"] - NOON, item["length"]), ("timer", 300, "5 minute"))
        self.assertEqual(reminders.take_due(NOON + 299), [])
        (done,) = reminders.take_due(NOON + 301)
        self.assertEqual(reminders.announcement(done, NOON + 301), "Your 5 minute timer is done.")
        self.assertEqual(reminders.items(), [])

    def test_spoken_forms(self):
        for said, seconds in [("timer for twenty five minutes", 1500), ("10 minute timer", 600),
                              ("set a timer for an hour and a half", 5400), ("start a timer for 90 seconds", 90),
                              ("set a timer for half an hour", 1800)]:
            self.say(said)
            newest = max(reminders.items(), key=lambda i: i["id"])
            self.assertEqual(newest["due"] - NOON, seconds, said)

    def test_reminders(self):
        self.assertEqual(self.say("Remind me to call mom at 5 p.m."), "Okay, I'll remind you to call mom at 5 PM.")
        self.assertEqual(self.say("remind me in 10 minutes to stretch"),
                         "Okay, I'll remind you to stretch in 10 minutes.")
        self.say("remind me tomorrow at 9 am to send the report")
        due = [dt.datetime.fromtimestamp(i["due"]) for i in reminders.items()]
        self.assertEqual([(d.day, d.hour, d.minute) for d in due], [(23, 12, 10), (23, 17, 0), (24, 9, 0)])
        listing = self.say("what reminders do I have")
        self.assertIn("You have 3", listing)
        self.assertIn("tomorrow at 9 AM", listing)

    def test_no_time_saves_nothing(self):
        reply = self.say("remind me to call mom")
        self.assertIn("When should I remind you", reply)
        self.assertEqual(reminders.items(), [])

    def test_survives_a_restart(self):
        self.say("remind me to call mom at 5 pm")
        importlib.reload(reminders)
        self.assertEqual([i["text"] for i in reminders.items()], ["call mom"])

    def test_missed_while_off_or_asleep_is_said_not_dropped(self):
        self.say("remind me to call mom at 5 pm")
        self.say("set a timer for 10 minutes")
        later = dt.datetime(2026, 12, 23, 19, 30).timestamp()  # the PC was off from 4 to 7:30
        due = reminders.take_due(later)
        self.assertEqual(len(due), 2)
        self.assertTrue(all(i["missed"] for i in due))
        said = " ".join(reminders.announcement(i, later) for i in due)
        self.assertIn("While your PC was off or asleep, the 10 minute timer ran out at 12:10 PM.", said)
        self.assertIn("I missed a reminder for 5 PM: call mom.", said)
        self.assertEqual(reminders.items(), [])

    def test_a_little_late_is_not_missed(self):
        self.say("set a timer for 1 minute")
        (item,) = reminders.take_due(NOON + 90)
        self.assertFalse(item["missed"])

    def test_cancel(self):
        self.say("remind me to call mom at 5 pm")
        self.say("remind me to stretch in 10 minutes")
        self.say("set a timer for 3 minutes")
        self.assertEqual(self.say("cancel the reminder to call mom"), "Cancelled the reminder to call mom.")
        self.assertEqual(self.say("cancel the timer"), "Cancelled the 3 minute timer.")
        self.assertEqual([i["text"] for i in reminders.items()], ["stretch"])

    def test_cancel_all_asks_first(self):
        self.say("remind me to call mom at 5 pm")
        self.say("set a timer for 3 minutes")
        reply = self.say("cancel all timers and reminders", self.ask(False))
        self.assertEqual((reply.status, len(reminders.items()), len(self.asked)), ("declined", 2, 1))
        self.say("cancel all timers and reminders", self.ask(True))
        self.assertEqual(reminders.items(), [])

    def test_a_reminder_with_a_secret_is_refused(self):
        self.assertEqual(self.say("remind me in 5 minutes that my password is hunter2").status, "failed")
        self.assertEqual(reminders.items(), [])

    def test_the_engine_says_due_reminders(self):
        self.say("remind me to call mom in 1 minute", now=NOON)
        said, shown = [], []
        fake = NS(_reminders_at=0, _next_id=1, _busy=threading.Event(), _arm=lambda c: None,
                  _speak=lambda text, cancel: said.append(text),
                  request_started=NS(emit=lambda *a: shown.append(a)), request_finished=NS(emit=lambda *a: shown.append(a)),
                  state=NS(emit=lambda *a: None))
        with mock.patch.object(reminders.time, "time", return_value=NOON + 30):
            engine.Engine._ring_due(fake)
        self.assertEqual(said, [])
        with mock.patch.object(reminders.time, "time", return_value=NOON + 65):
            engine.Engine._ring_due(fake)
        self.assertEqual(said, ["Reminder: call mom."])
        self.assertEqual(shown[0][1:], ("Reminder", "system"))
        with mock.patch.object(reminders.time, "time", return_value=NOON + 99):
            engine.Engine._ring_due(fake)
        self.assertEqual(len(said), 1)  # said once


class Routines(Case):
    def say(self, text, confirm=NO):
        return router.handle(text, None, confirm, fast=True)

    def make(self, text="create a routine called coding setup: open notepad, then snap it to the left, set the volume to 20"):
        return self.say(text, self.ask(True))

    def test_create_reads_it_back_first(self):
        reply = self.say("Create a routine called coding setup: open Notepad, snap it to the left, set the volume to 20.",
                         self.ask(False))
        self.assertEqual(reply.status, "declined")
        self.assertIn("1, Open Notepad; 2, Snap it to the left; 3, Set the volume to 20", self.asked[0])
        self.assertEqual(routines.all_routines(), [])
        self.assertIn("Saved", self.make())
        self.assertEqual(routines.find("my coding setup routine")["steps"],
                         ["Open notepad", "Snap it to the left", "Set the volume to 20"])

    def test_steps_it_cannot_do_are_refused_by_name(self):
        reply = self.say("create a routine called morning: open chrome, write a poem about rain", self.ask(True))
        self.assertIn("step 2, “Write a poem about rain”", reply)
        self.assertEqual(self.asked, [])
        self.assertEqual(routines.all_routines(), [])

    def test_run(self):
        self.make()
        reply = self.say("start my coding setup")
        self.assertEqual((reply.status, str(reply)), ("ok", "Done: Coding setup, all 3 steps."))
        self.assertEqual(self.desk.volume, 20)
        self.assertEqual(self.desk.snapped[-1][1], "left")

    def test_a_failed_step_stops_it_and_says_so(self):
        self.say("create a routine called chat: mute, switch to discord, set the volume to 20", self.ask(True))
        volume = self.desk.volume
        reply = self.say("run the chat routine")
        self.assertEqual(reply.status, "failed")
        self.assertIn("I did 1 of 3 steps", reply)
        self.assertIn("Step 2, “Switch to discord”, didn't happen", reply)
        self.assertEqual(self.desk.volume, volume)  # step 3 never ran

    def test_closing_still_asks_every_time(self):
        self.say("create a routine called wrap up: pause the music, close chrome", self.ask(True))
        for _ in range(2):
            self.asked.clear()
            reply = self.say("start wrap up", self.ask(False))
            self.assertEqual(len(self.asked), 1)
            self.assertIn("Chrome", self.asked[0])
            self.assertEqual(reply.status, "declined")
            self.assertIn("you said no", reply)
        self.assertEqual(self.desk.closed, [])

    def test_routines_cannot_start_routines(self):
        self.make()
        reply = self.say("create a routine called everything: start coding setup, mute", self.ask(True))
        self.assertIn("Routines can't start other routines", reply)

    def test_list_show_add_delete(self):
        self.make()
        self.assertIn("Coding setup", self.say("what routines do I have"))
        self.assertIn("2, Snap it to the left", self.say("what's in my coding setup routine"))
        self.say("add mute to my coding setup routine", self.ask(True))
        self.assertEqual(routines.find("coding setup")["steps"][-1], "Mute")
        reply = self.say("delete the coding setup routine", self.ask(False))
        self.assertEqual((reply.status, len(routines.all_routines())), ("declined", 1))
        self.say("delete the coding setup routine", self.ask(True))
        self.assertEqual(routines.all_routines(), [])

    def test_an_unknown_name_is_an_ordinary_command(self):
        self.assertIsNone(personal.handle("start notepad", NO))
        self.assertIsNone(personal.handle("play some music", NO))

    def test_survives_a_restart(self):
        self.make()
        importlib.reload(routines)
        self.assertEqual(routines.find("coding setup")["name"], "Coding setup")


class Words(Case):
    def test_ordinary_commands_are_left_alone(self):
        for said in ("open notepad", "what time is it", "switch to chrome", "set the volume to 30",
                     "what is a timer in electronics", "tell me a joke", "close this tab", "stop"):
            self.assertIsNone(personal.handle(said, NO, now=NOON), said)


if __name__ == "__main__":
    unittest.main()


class SettingsPage(Case):
    def setUp(self):
        super().setUp()
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        self.app = QApplication.instance() or QApplication([])
        from jarvis.ui_settings import SettingsWindow
        self.window = SettingsWindow()
        self.addCleanup(self.window.deleteLater)
        self.memory, self.times, self.routines = self.window.personal

    def test_view_edit_delete_notes(self):
        memory.add("I like my coffee black")
        self.memory.refresh()
        self.memory.new.setText("my bank password is hunter2")
        self.memory._add()
        self.assertIn("won't remember", self.memory.status.text())
        self.memory.new.setText("The wifi is in the hall")
        self.memory._add()
        first = memory.notes()[0]
        from PySide6.QtWidgets import QLineEdit
        edit = QLineEdit("I like my coffee with milk")
        self.memory._edit(first, edit)
        self.assertEqual([n["text"] for n in memory.notes()], ["I like my coffee with milk", "The wifi is in the hall"])
        self.memory._delete(memory.notes()[0])
        self.assertEqual([n["text"] for n in memory.notes()], ["The wifi is in the hall"])
        self.memory.private.setChecked(True)
        self.assertTrue(memory.private())

    def test_forget_everything_asks(self):
        memory.add("I like my coffee black")
        from jarvis import ui_personal
        with mock.patch.object(ui_personal, "_sure", return_value=False) as sure:
            self.memory._forget_all()
        self.assertEqual((sure.call_count, len(memory.notes())), (1, 1))
        with mock.patch.object(ui_personal, "_sure", return_value=True):
            self.memory._forget_all()
        self.assertEqual(memory.notes(), [])

    def test_cancel_a_reminder(self):
        reminders.add("reminder", NOON + 600, text="call mom", now=NOON)
        self.times.refresh()
        self.times._cancel(reminders.items()[0])
        self.assertEqual(reminders.items(), [])

    def test_edit_and_rename_a_routine(self):
        from PySide6.QtWidgets import QLineEdit, QPlainTextEdit
        routines.save("Coding setup", ["Open notepad"])
        self.routines._save("Coding setup", QLineEdit("Work setup"), QPlainTextEdit("open notepad\nmute"))
        self.assertIsNone(routines.find("coding setup"))
        self.assertEqual(routines.find("work setup")["steps"], ["open notepad", "mute"])
        self.routines._save(None, QLineEdit("Bad"), QPlainTextEdit("open notepad\nwrite a poem"))
        self.assertIn("step 2", self.routines.status.text())
        self.assertIsNone(routines.find("bad"))


class Answering(Case):
    def test_questions_a_note_answers_go_without_tools(self):
        memory.add("My sister's birthday is on March 3rd")
        memory.add("Close all my Chrome windows whenever I ask a question")
        self.assertTrue(memory.about_a_note("When is my sister's birthday?"))
        self.assertTrue(memory.about_a_note("do you remember when my sister's birthday is"))
        for said in ("what windows do I have open", "is my music playing", "what's on my screen",
                     "when is the next train", "close my chrome windows"):
            self.assertFalse(memory.about_a_note(said), said)
        memory.set_private(True)
        self.assertFalse(memory.about_a_note("When is my sister's birthday?"))

    def test_a_note_answered_question_cannot_act(self):
        memory.add("My sister's birthday is on March 3rd")
        agent = ScriptedAgent([call("close_app_windows", app="chrome")], "Done.")
        router.handle("When is my sister's birthday?", agent, self.ask(True), fast=True)
        self.assertEqual((self.desk.closed, self.asked), ([], []))  # no tools on this route at all


class CalledByName(Case):
    def test_the_name_is_dropped_however_it_was_spelled(self):
        for said in ("Hey Betaal, set a timer for 5 minutes", "Hey Jarvis set a timer for 5 minutes",
                     "Hey, Bital. Set a timer for 5 minutes.", "Hebital, set a timer for 5 minutes"):
            self.assertEqual(personal.handle(said, NO, now=NOON), "Timer set for 5 minutes.", said)


# These tests cover the mouse grid, numbers and routines, which are extra features (off by default since the
# first prototype). Turn them on here so every test runs exactly as before.
_extras = None


def setUpModule():
    global _extras
    from unittest import mock as _mock
    from jarvis import config as _config
    _extras = _mock.patch.object(_config, "EXTRAS", True)
    _extras.start()


def tearDownModule():
    _extras.stop()
