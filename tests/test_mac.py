"""What is different on a Mac: app names, shortcuts, permissions, music and wording. The safety checks themselves are
the shared ones, tested by the other files. Runs only on a Mac:

    python -m unittest tests.test_mac                                      this file
    BETAAL_TEST_WINDOWS_WORDS=1 python -m unittest discover -s tests -t .   all the shared tests"""
import re
import unittest
from pathlib import Path
from unittest import mock

from jarvis.plat import MAC_WORDS

if not MAC_WORDS:
    raise unittest.SkipTest("the Mac's own words are off")

from evals import fakedesk
from jarvis import config, diagnostics, edition, fastpath, help as help_card, plain, policy, router, system, tools
from jarvis.mac import apps, desktop, hotkeys, system as mac_system

YES, NO = (lambda q: True), (lambda q: False)


class MacCase(unittest.TestCase):
    def setUp(self):
        self.desk = fakedesk.install(fakedesk.mac_desk())
        self.addCleanup(fakedesk.uninstall)
        self.asked = []

    def say(self, text, confirm=NO):
        def ask(question):
            self.asked.append(question)
            return confirm(question)
        return router.handle(text, edition.NoAI(), ask)


class Commands(MacCase):
    def test_every_command_on_the_help_card_works(self):
        for text, _ in help_card.commands():
            if text.startswith("Remind me"):
                continue  # personal.py, the same on every computer
            self.assertTrue(fastpath.match(text), text)

    def test_windows_names_find_the_mac_app(self):
        for said, app in (("open notepad", "TextEdit"), ("open file explorer", "Finder"), ("open settings", "System Settings"),
                          ("open VS Code", "Visual Studio Code"), ("open notes", "Notes")):
            self.assertEqual(fastpath.match(said), [("open_app", {"name": app})], said)

    def test_opening_and_switching(self):
        self.assertEqual(self.say("Open Calculator"), "Opened Calculator.")
        self.assertEqual(self.desk.front.exe, "calculator")
        self.assertEqual(self.say("Switch to Chrome"), "Switched to Google Chrome.")
        self.assertEqual(self.desk.front.exe, "chrome")

    def test_a_new_safari_tab_and_a_search(self):
        said = self.say("Open a new Safari tab and search for cat videos")
        self.assertEqual((said, said.status), ("Opened a new tab. Searched for cat videos.", "ok"))
        self.assertEqual(self.desk.searched, [("safari", "cat videos")])
        self.assertEqual(self.asked, [])

    def test_reopen_and_close_a_tab(self):
        self.assertEqual(self.say("reopen the tab I just closed in Safari"), "Reopened your last closed tab.")
        self.say("close this tab")
        self.assertIn("Safari", self.asked[0])
        self.assertEqual(self.desk.closed_tabs, [])  # the answer was no

    def test_closing_asks_and_then_quits_the_empty_app(self):
        self.say("close Spotify")
        self.assertTrue(self.desk.of("spotify"))
        self.say("close Spotify", YES)
        self.assertFalse(self.desk.of("spotify"))
        self.assertIn(("quit_if_empty", "spotify"), self.desk.system)
        self.assertEqual(len(self.asked), 2)

    def test_search_in_another_browser_than_the_default_is_left_alone(self):
        with mock.patch.object(tools, "default_browser", return_value="safari"):
            self.assertTrue(fastpath.match("search for cats in safari"))
            self.assertFalse(fastpath.match("search for cats in chrome"))

    def test_mac_words(self):
        self.assertEqual(fastpath.match("lock my mac"), [("lock_screen", {})])
        self.assertEqual(fastpath.match("mute my mac"), [("set_volume", {"mute": True})])
        self.assertIsNone(fastpath.match("search for invoices on my mac"))

    def test_questions_say_there_is_no_ai_on_the_mac(self):
        said = self.say("What's the capital of Australia?")
        self.assertIn("Betaal for Mac", said)
        self.assertNotIn("Medium", said)


class NewTab(unittest.TestCase):
    def sent(self, exe, focus):
        with mock.patch.multiple(desktop, send_keys=mock.DEFAULT, fg_hwnd=lambda: 7, window_exe=lambda _: exe,
                                 focused_control=lambda: focus) as fakes, mock.patch.object(tools, "_sleep"):
            tools._send_keys("ctrl+t")
        return [call.args[0] for call in fakes["send_keys"].call_args_list]

    def test_the_cursor_goes_to_the_address_bar_when_the_browser_forgets(self):
        self.assertEqual(self.sent("safari", ("Pane", False)), ["ctrl+t", "ctrl+l"])
        self.assertEqual(self.sent("safari", ("Edit", False)), ["ctrl+t"])
        self.assertEqual(self.sent("terminal", ("Pane", False)), ["ctrl+t"])


class Permissions(MacCase):
    def test_without_accessibility_nothing_is_pressed_moved_or_closed(self):
        with mock.patch.object(tools, "_not_allowed", return_value=desktop.NEED_ACCESS):
            for text in ("open a new Safari tab and search for cats", "close this tab", "close Spotify",
                         "snap this window to the left", "minimize this window", "close this window"):
                said = self.say(text, YES)
                self.assertIn("Accessibility", said, text)
                self.assertNotEqual(said.status, "ok", text)
        self.assertEqual((self.desk.keys, self.desk.closed, self.desk.snapped), ([], [], []))

    def test_apps_still_open_without_it(self):
        with mock.patch.object(tools, "_not_allowed", return_value=desktop.NEED_ACCESS):
            self.assertEqual(self.say("open Notes"), "Opened Notes.")

    def test_an_app_without_a_window_is_opened_again(self):
        for w in self.desk.of("spotify"):
            self.desk.windows.remove(w)
        with mock.patch.object(tools, "_running_without_window", lambda app: app == "Spotify"):
            self.assertEqual(self.say("switch to Spotify"), "Switched to Spotify.")
        self.assertEqual(self.desk.launches, ["Spotify"])


class Tables(unittest.TestCase):
    def test_short_names(self):
        self.assertEqual(apps.short_name("com.google.Chrome", "Google Chrome"), "chrome")
        self.assertEqual(apps.short_name("", "Google Chrome"), "chrome")
        self.assertEqual(apps.short_name("com.example.x", "My App 2"), "myapp2")
        self.assertTrue(set(apps.ALIASES.values()) <= set(apps.NAMES))
        self.assertTrue(set(apps.CLEAR_NAMES.values()) <= set(apps.NAMES))

    def test_every_shortcut_the_commands_use_has_a_mac_key(self):
        source = Path(fastpath.__file__).read_text(encoding="utf-8")
        used = set(re.findall(r'"keys": "([^"]+)"', source)) | {"enter"}
        self.assertTrue(used >= {"ctrl+t", "ctrl+w", "ctrl+shift+t"})
        self.assertTrue(used <= set(desktop.KEYS), used - set(desktop.KEYS))

    def test_talk_and_stop_shortcuts(self):
        self.assertEqual(hotkeys.parse(config.TALK_HOTKEY), (38, 0x1800))
        self.assertEqual(hotkeys.parse(config.PANIC_HOTKEY), (51, 0x1800))
        for bad in ("j", "ctrl+alt+nothing", "ctrl+", ""):
            with self.assertRaises(ValueError):
                hotkeys.parse(bad)

    def test_wording(self):
        self.assertEqual(config.EDITION_TITLE, "Betaal Small for Mac")
        self.assertFalse(config.AI)
        self.assertNotIn("Windows", plain.say("Error: 'Chrome' is open, but Windows didn't let it come to the front."))
        self.assertIn("Accessibility", plain.say(desktop.NEED_ACCESS))
        self.assertTrue(str(config._settings.DIR).endswith("Library/Application Support/Betaal"))

    def test_the_report_names_no_user(self):
        with mock.patch.dict("os.environ", {"USER": "testuser"}):
            self.assertNotIn("testuser", diagnostics.scrub("x testuser /Users/testuser/Library"))


class Music(unittest.TestCase):
    """Exact answers from Spotify and Music; the play/pause key only when it can't do the opposite."""

    def setUp(self):
        self.running, self.state, self.sound, self.keys, self.told = {"spotify"}, "paused", False, [], []
        mac_system._last.update(what="", action="", at=-1e9)
        mac_system.just_opened.clear()

        def tell(player, what):
            self.told.append((player, what))
            if what.startswith("get"):
                return self.state
            self.state = {"play": "playing", "pause": "paused"}.get(what, self.state)
            return ""

        def key(code):
            self.keys.append(code)
            self.sound = not self.sound
        now = [0.0]
        clock = mock.Mock(monotonic=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))
        self.now = now
        for name, value in {"_tell": tell, "_key": key, "sound_is_playing": lambda: self.sound, "time": clock}.items():
            self.enterContext(mock.patch.object(mac_system, name, value))
        self.enterContext(mock.patch.object(desktop, "running_app", lambda exe: object() if exe in self.running else None))
        self.enterContext(mock.patch.object(desktop, "can_control", lambda: True))

    def test_play_and_pause_spotify(self):
        self.assertEqual(system.media_control("play", app="Spotify"), "Playing.")
        self.assertEqual(system.media_control("play", app="Spotify"), "It's already playing.")
        self.assertEqual(system.media_control("pause"), "Paused.")
        self.assertEqual(system.media_control("pause"), "It's already paused.")
        self.assertEqual(self.keys, [])

    def test_spotify_isnt_started_or_claimed(self):
        self.running.clear()
        self.assertIsInstance(system.media_control("play", app="Spotify"), policy.Fail)
        self.assertEqual(self.told, [])  # asking an app that isn't running would start it

    def test_play_that_stays_silent_is_not_a_success(self):
        with mock.patch.object(mac_system, "_tell", lambda player, what: "paused"):
            self.assertIn("nothing started playing", system.media_control("play", app="Spotify"))

    def test_youtube_pause_never_starts_it(self):
        self.running = {"chrome"}
        self.assertEqual(system.media_control("pause"), "It's already paused.")
        self.assertEqual(self.keys, [])
        self.sound = True
        self.assertEqual(system.media_control("pause"), "Paused.")
        self.sound = True  # the browser lets go of the speaker a few seconds later
        self.assertEqual(system.media_control("pause"), "It's already paused.")
        self.assertEqual(self.keys, [16])
        self.sound = False
        self.assertEqual(system.media_control("play"), "Playing.")
        self.assertEqual(self.keys, [16, 16])

    def test_nothing_open(self):
        self.running = set()
        self.assertIsInstance(system.media_control("play"), policy.Fail)
        self.assertEqual(self.keys, [])

    def test_a_refused_permission_is_explained(self):
        def tell(player, what):
            raise mac_system._Denied(player)
        with mock.patch.object(mac_system, "_tell", tell):
            said = system.media_control("play", app="Spotify")
        self.assertIsInstance(said, policy.Fail)
        self.assertIn("Automation", plain.say(said))


if __name__ == "__main__":
    unittest.main()
