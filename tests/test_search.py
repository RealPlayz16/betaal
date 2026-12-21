import unittest
from unittest.mock import patch

from jarvis import fastpath, policy, tools
from jarvis.tools import Win


class WebSearch(unittest.TestCase):
    def setUp(self):
        for name, value in (("snapshot", lambda *a: None), ("default_browser", lambda: "chrome"),
                            ("_get_start_apps", lambda: [("Spotify", ""), ("File Explorer", ""), ("Google Chrome", "")])):
            self.enterContext(patch.object(tools, name, value))

    def url(self, text):
        plan = fastpath.match(text)
        return plan[0][1].get("url") if plan else None

    def test_youtube_search_goes_straight_to_the_results(self):
        for text in ("Search YouTube for lo-fi music.", "Search for lo-fi music on YouTube", "Play lo-fi music on YouTube.",
                     "Open YouTube and search for lo-fi music.", "Open YouTube. Search for lo-fi music.",
                     "Hey Jarvis, can you search You Tube for lo-fi music?"):
            self.assertEqual(self.url(text), "https://www.youtube.com/results?search_query=lo-fi+music", text)

    def test_other_places(self):
        for text, url in (("Search for cats and dogs", "https://www.google.com/search?q=cats+and+dogs"),
                          ("Search for cats in Chrome", "https://www.google.com/search?q=cats"),
                          ("Look up Mumbai on Wikipedia", "https://en.wikipedia.org/w/index.php?search=mumbai"),
                          ("Search YouTube", "https://www.youtube.com")):
            self.assertEqual(self.url(text), url, text)

    def test_the_site_in_front_is_searched(self):
        for title, site in (("lofi - YouTube - Google Chrome", "youtube.com"), ("YouTube is down - News - Google Chrome", "google.com")):
            with patch.object(tools, "snapshot", lambda *a: Win(1, 5, "chrome", title)):
                self.assertIn(site, self.url("Search for lo-fi music"))

    def test_more_than_a_search_is_left_to_the_ai(self):
        for text in ("Search YouTube for cats and play the first one", "Search for cats. Close Notepad.", "Search for it",
                     "Search this page for prices", "Search for songs in Spotify", "Search for cats in Firefox",
                     "Don't search YouTube for cats", "Search my computer for photos", "Google Maps",
                     "Open a new Chrome tab and search for cat videos."):
            self.assertIsNone(self.url(text), text)

    def test_the_words_cannot_change_the_address(self):
        self.assertEqual(self.url("Search YouTube for a&b=c #d"), "https://www.youtube.com/results?search_query=a%26b%3Dc+%23d")

    def test_reply(self):
        args = {"url": "https://www.youtube.com/results?search_query=lo-fi+music"}
        self.assertEqual(fastpath._reply("open_url", args, policy.Outcome("ok", "")), "Here's what YouTube has for lo-fi music.")


if __name__ == "__main__":
    unittest.main()
