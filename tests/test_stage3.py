"""Stage 3: browsers, music in a named app, arranging windows, numbers, and several commands in a row.
No real desktop, microphone or AI model."""
import unittest
from types import SimpleNamespace as NS
from unittest import mock

from jarvis import fastpath, router, system, tools
from jarvis.plat import MAC
from tests.test_safety import NO, YES, Case


class Plans(Case):
    def plan(self, text):
        return fastpath.match(text)

    def test_misheard_discord(self):
        for said in ("Open this cord.", "Open dis cord", "Open disc cord"):
            self.assertEqual(self.plan(said), [("open_app", {"name": "Discord"})], said)

    def test_reopen_a_closed_tab_in_the_named_browser(self):
        self.assertEqual(self.plan("Reopen the tab I just closed in Chrome."),
                         [("focus_window", {"title_contains": "Google Chrome"}), ("press_keys", {"keys": "ctrl+shift+t"})])
        self.assertEqual(self.plan("bring back the last tab"), [("press_keys", {"keys": "ctrl+shift+t"})])  # Edge in front

    def test_a_new_tab_search_uses_the_named_browser(self):
        self.assertEqual(self.plan("Open a new Chrome tab and search for cat videos."),
                         [("focus_window", {"title_contains": "Google Chrome"}), ("press_keys", {"keys": "ctrl+t"}),
                          ("type_text", {"text": "cat videos", "press_enter": True})])

    def test_a_closed_browser_is_opened_not_swapped(self):
        for w in self.desk.of("chrome"):
            self.desk.windows.remove(w)
        self.assertEqual(self.plan("search for maps in a new chrome tab")[0], ("open_app", {"name": "Google Chrome"}))

    def test_music_in_a_named_app(self):
        self.assertEqual(self.plan("Open Spotify and play some music."),
                         [("focus_window", {"title_contains": "Spotify"}), ("media_control", {"action": "play", "app": "Spotify"})])
        self.assertNotIn("media_control", str(self.plan("play some music on youtube")))  # a website search
        self.assertIsNone(self.plan("play music on chrome"))

    def test_snapping(self):
        self.assertEqual(self.plan("snap this window to the left"), [("snap_window", {"position": "left"})])
        self.assertEqual(self.plan("move notepad to the bottom right corner"),
                         [("focus_window", {"title_contains": "Notepad"}), ("snap_window", {"position": "bottom right"})])
        self.assertEqual(self.plan("put it on the other screen"), [("snap_window", {"position": "other screen"})])
        self.assertIsNone(self.plan("move the meeting to the left"))  # not an app: the AI decides

    def test_click_a_number_only_while_numbers_show(self):
        self.assertIsNone(self.plan("click 3"))
        with mock.patch.object(tools, "numbers_showing", return_value=True):
            self.assertEqual(self.plan("click 3")[1], ("click_element", {"index": 2}))
            self.assertEqual(self.plan("click number five")[1], ("click_element", {"index": 4}))

    def test_chains_need_every_part_understood(self):
        self.assertEqual(self.plan("set the volume to 30 and pause the music"),
                         [("set_volume", {"level": 30}), ("media_control", {"action": "pause"})])
        self.assertIsNone(self.plan("open notepad and write a poem"))
        self.assertIsNone(self.plan("open notepad, mute, pause, lock the screen and maximize"))  # more than four

    def test_closing_is_never_part_of_a_chain(self):
        for said in ("open chrome and close edge", "mute and close this tab", "pause and close this window"):
            self.assertIsNone(self.plan(said), said)


class Running(Case):
    def test_partial_result_names_what_worked_and_stops(self):
        reply = router.handle("Mute the sound and switch to Discord and lock the screen", None, NO, fast=True)
        self.assertTrue(self.desk.muted)
        self.assertIn("didn't work", reply)
        self.assertIn("isn't open", reply)
        self.assertNotIn("lock", [s[0] for s in self.desk.system])  # nothing after the failure
        self.assertEqual(reply.status, "failed")

    def test_music_counts_only_if_it_plays(self):
        self.desk.playing, self.desk.player_ready = False, False
        reply = router.handle("play music on spotify", None, NO, fast=True)
        self.assertNotEqual(reply.status, "ok")
        self.assertFalse(self.desk.playing)
        self.desk.player_ready = True
        reply = router.handle("play music on spotify", None, NO, fast=True)
        self.assertEqual((reply.status, str(reply)), ("ok", "Playing music in Spotify."))

    def test_new_tab_search_lands_in_chrome_not_edge(self):
        router.handle("Open a new Chrome tab and search for cat videos.", None, NO, fast=True)
        self.assertTrue(any("cat videos" in t for w in self.desk.of("chrome") for t in w.tabs))
        self.assertFalse(any("cat" in t for w in self.desk.of("msedge") for t in w.tabs))
        self.assertEqual(self.desk.submitted, [])

    def test_snapping_acts_on_the_named_window(self):
        reply = router.handle("move notepad to the right", None, NO, fast=True)
        self.assertEqual(self.desk.snapped, [("notepad", "right")])
        self.assertEqual(self.desk.of("notepad")[0].text, "eggs\nbread")
        self.assertIn("right", reply)

    def test_clicking_a_numbered_send_button_still_asks(self):
        self.desk.raise_(self.desk.add("whatsapp", "WhatsApp"))
        events = []
        router.handle("show numbers", None, NO, on_event=lambda k, d: events.append(k), fast=True)
        self.assertIn("numbers", events)
        send = next(i for i, e in enumerate(self.desk.elements()) if e.element_info.name == "Send") + 1
        reply = router.handle(f"click {send}", None, self.ask(False), fast=True)
        self.assertEqual(len(self.asked), 1)
        self.assertIn("Send", self.asked[0])
        self.assertEqual(self.desk.submitted, [])
        self.assertEqual(reply.status, "declined")

    def test_the_ai_still_cannot_use_an_old_reading(self):
        router.handle("show numbers", None, NO, fast=True)
        tools.begin_request("click the second thing")
        self.assertIsInstance(tools.click_element(index=1), tools.Fail)

    def test_numbers_go_stale_when_the_window_changes(self):
        router.handle("show numbers", None, NO, fast=True)
        self.desk.raise_(self.desk.of("notepad")[0])
        self.assertFalse(tools.numbers_showing())


class AiPath(Case):
    def test_moving_the_wrong_window_is_refused(self):
        from tests.test_safety import call
        reply = self.run_ai("move chrome to the right", [call("snap_window", position="right")], "Done.")
        self.assertEqual(self.desk.snapped, [])  # Edge was in front and stays where it is
        self.assertNotEqual(reply.status, "ok")

    def test_the_ai_can_show_numbers(self):
        from tests.test_safety import call
        events = []
        self.run_ai("show numbers", [call("show_numbers")], "Say click and a number.",
                    on_event=lambda kind, data: events.append(kind))
        self.assertIn("numbers", events)


class Arranging(unittest.TestCase):
    work = (0, 0, 1920, 1040)

    def test_halves_and_corners(self):
        self.assertEqual(system.snap_area("left", self.work, (5, 5, 50, 50), [self.work]), (0, 0, 960, 1040))
        self.assertEqual(system.snap_area("lower right", self.work, (0, 0, 1, 1), [self.work]), (960, 520, 1920, 1040))

    def test_other_screen(self):
        second = (1920, 0, 3200, 1000)
        self.assertIsNone(system.snap_area("next screen", self.work, (100, 100, 900, 700), [self.work]))
        left, top, right, bottom = system.snap_area("other monitor", self.work, (100, 100, 900, 700), [self.work, second])
        self.assertTrue(second[0] <= left and right <= second[2] and second[1] <= top and bottom <= second[3])

    @unittest.skipIf(MAC, "Windows' own media controls; the Mac's are in test_mac.py")
    def test_only_one_app_s_player_is_used(self):
        with mock.patch.object(system.subprocess, "run", return_value=NS(stdout="done\n")) as run:
            self.assertEqual(system.media_control("play", app="Spotify"), "Playing.")
        import base64
        script = base64.b64decode(run.call_args[0][0][-1]).decode("utf-16-le")
        self.assertIn("-like '*spotify*'", script)
        with mock.patch.object(system.subprocess, "run", return_value=NS(stdout="silent\n")):
            self.assertIsInstance(system.media_control("play", app="Spotify"), system.Fail)


if __name__ == "__main__":
    unittest.main()


class Grid(Case):
    def setUp(self):
        super().setUp()
        self.events = []

    def say(self, text, confirm=NO):
        return router.handle(text, None, confirm, on_event=lambda k, d: self.events.append((k, d)), fast=True)

    def test_zoom_then_click_the_middle_of_a_box(self):
        self.desk.control_at = ("Button", "Play")
        self.say("show grid")
        self.assertEqual(self.events[-1][0], "grid")
        self.say("5")  # the middle box: 640..1280 x 360..720
        self.assertEqual(self.events[-1][1]["cells"][0][1:], (640, 360, 853, 480))
        reply = self.say("click 9")
        self.assertEqual(self.desk.clicked[-1][1], "1173,660")
        self.assertEqual(reply.status, "ok")
        self.assertFalse(tools.grid_showing())  # one click, then it's gone

    def test_numbers_alone_mean_nothing_without_the_grid(self):
        self.assertIsNone(fastpath.match("5"))
        self.assertIsNone(fastpath.match("click"))

    def test_a_grid_click_on_send_still_asks(self):
        self.desk.control_at = ("Button", "Send")
        self.say("show the grid")
        reply = self.say("click 3", self.ask(False))
        self.assertEqual(len(self.asked), 1)
        self.assertIn("Send", self.asked[0])
        self.assertEqual(self.desk.clicked, [])
        self.assertEqual(reply.status, "declined")

    def test_an_unknown_spot_asks_first(self):
        self.desk.control_at = None
        self.say("mouse grid")
        self.say("click 1", self.ask(False))
        self.assertIn("can't identify", self.asked[0])

    def test_the_grid_goes_stale_when_the_window_changes(self):
        self.say("show grid")
        self.desk.raise_(self.desk.of("notepad")[0])
        self.assertFalse(tools.grid_showing())
        self.assertIsNone(fastpath.match("click 5"))

    def test_grid_stops_shrinking(self):
        self.say("show grid")
        for _ in range(4):
            self.say("zoom into 5")
        self.assertIn("can't get any smaller", str(self.say("5")))


@unittest.skipIf(MAC, "Windows' own media controls; the Mac's are in test_mac.py")
class JustOpenedPlayerTest(unittest.TestCase):
    """Ishaan's test, 23 Dec: "Open Spotify and play some music" opened Spotify but nothing played. A cold Spotify
    start can take longer than the 8 s Betaal waited for its player to show up in Windows' media controls."""

    def _waits(self, app):
        from unittest import mock
        from jarvis import system
        seen = {}
        def run(cmd, **kw):
            import base64
            seen["script"] = base64.b64decode(cmd[-1]).decode("utf-16-le")
            seen["timeout"] = kw["timeout"]
            return mock.Mock(stdout="none\n")
        with mock.patch.object(system.subprocess, "run", run):
            said = system.media_control("play", app) if app else system.media_control("play")
            self.assertIn("nothing", str(said).lower())  # honest: never "Playing." when nothing plays
        import re
        return int(re.search(r"\$i -lt (\d+);\$i\+\+\)\{\n if", seen["script"])[1]), seen["timeout"]

    def test_waits_longer_for_an_app_betaal_just_started(self):
        from jarvis import system
        system.just_opened.clear()
        self.assertEqual(self._waits("Spotify")[0], 16)      # 8 s: it was already open
        system.just_opened["spotify"] = system.time.monotonic()
        waits, timeout = self._waits("Spotify")
        self.assertEqual(waits, 50)                          # 25 s right after Betaal started it
        self.assertGreater(timeout, 25 + 8)                  # and the script isn't cut off first
        system.just_opened["spotify"] = system.time.monotonic() - 31
        self.assertEqual(self._waits("Spotify")[0], 16)
        self.assertEqual(self._waits("")[0], 1)              # no app named: the player in front, no waiting
        system.just_opened.clear()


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
