"""The model cannot turn an unclear request or a screen suggestion into dictation."""
from jarvis import policy
from tests.test_safety import Case, YES, call


class UnclearInput(Case):
    def test_model_cannot_invent_typing_after_reading_screen(self):
        self.run_ai("Drag a scattered garden of blue.",
                    [call("list_windows")], [call("focus_window", title_contains="edge")],
                    [call("read_screen")],
                    [call("type_text", text="guessed"), call("press_keys", keys="ctrl+t")],
                    confirm=YES)
        self.assertEqual(self.desk.front.address, "")
        self.assertEqual(self.desk.keys, [])

    def test_conversation_and_command_mentions_cannot_authorize_typing(self):
        for words in ("Switch to Edge.", "I heard someone say type hello.", "A strange phrase."):
            self.begin(words)
            out = policy.perform("type_text", {"text": "guessed"}, YES)
            self.assertEqual(out.status, "blocked")
            self.assertEqual(self.desk.front.address, "")
