import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from jarvis import app, config, local_ai


def part(digest="", completed=0, total=0):
    return types.SimpleNamespace(digest=digest, completed=completed, total=total)


class FirstStart(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.enterContext(mock.patch.object(local_ai, "MODELS", self.home / "ours"))
        self.enterContext(mock.patch.dict("os.environ"))
        local_ai.os.environ.pop("OLLAMA_MODELS", None)

    def test_an_existing_ollama_model_is_reused(self):
        self.assertEqual(local_ai.models_dir(self.home), self.home / "ours")
        name, tag = config.OLLAMA_MODEL.split(":")
        theirs = self.home / ".ollama/models"
        manifest = theirs / "manifests/registry.ollama.ai/library" / name / tag
        manifest.parent.mkdir(parents=True)
        manifest.write_text("{}")
        self.assertEqual(local_ai.models_dir(self.home), theirs)

    def pull(self, parts, stopped=lambda: False, free=99e9):
        shown = []
        client = types.SimpleNamespace(pull=lambda *a, **k: parts)
        with mock.patch.object(local_ai, "models_dir", return_value=self.home), \
                mock.patch.object(local_ai.shutil, "disk_usage", return_value=types.SimpleNamespace(free=free)):
            local_ai.pull(client, "qwen3-vl:4b-instruct", shown.append, stopped)
        return shown

    def test_progress_uses_the_whole_size_from_the_start(self):
        self.assertEqual(self.pull(iter([part("a", 1e9, 2.5e9)])), ["1.0 of 3.3 GB"])

    def test_a_full_disk_is_explained_before_downloading(self):
        with self.assertRaisesRegex(RuntimeError, "disk space"):
            self.pull(iter(()), free=2e9)

    def test_a_lost_connection_is_explained(self):
        def broken():
            yield part("a", 1, 10)
            raise ConnectionError("gone")
        with self.assertLogs("jarvis.local_ai"), self.assertRaisesRegex(RuntimeError, "Check your internet"):
            self.pull(broken())

    def test_quitting_stops_the_download(self):
        with self.assertRaisesRegex(RuntimeError, "stopped"):
            self.pull(iter([part("a", 1, 10)] * 3), stopped=lambda: True)

    def test_opening_again_after_a_failed_start_tries_again(self):
        for failed, called in ((True, "restart"), (False, "show_activity")):
            tray = mock.Mock()
            tray.engine.start_failed = failed
            app.TrayApp._on_instance_message(tray, "show")
            getattr(tray, called).assert_called_once_with()
            self.assertEqual(tray.restart.called, failed)


if __name__ == "__main__":
    unittest.main()
