import contextlib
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


class GraphicsLibrary(unittest.TestCase):
    """The NVIDIA library is downloaded on first start, only on PCs with an NVIDIA card."""

    def setUp(self):
        import hashlib, io, zipfile
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name) / "cuda"
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for name in local_ai.GPU_DLLS:
                z.writestr(f"nvidia/cublas/bin/{name}", name * 1000)
        self.data = buf.getvalue()
        self.wheel = ("https://example.invalid/cublas.whl", hashlib.sha256(self.data).hexdigest(), len(self.data))
        self.enterContext(mock.patch.object(local_ai, "has_nvidia", return_value=True))
        self.enterContext(mock.patch.object(local_ai.os, "add_dll_directory", create=True))
        self.enterContext(mock.patch.dict("os.environ"))
        self.requests = []

    def serve(self, data=None, status=None, fail_after=None):
        data = self.data if data is None else data

        def urlopen(request, timeout):
            self.requests.append(request.get_header("Range"))
            start = int(request.get_header("Range")[6:-1]) if request.get_header("Range") and status != 200 else 0
            body = data[start:] if fail_after is None else data[start:fail_after]

            class Response(io.BytesIO):
                def read(self, n=-1):
                    chunk = super().read(n)
                    if not chunk and fail_after is not None:
                        raise ConnectionError("gone")
                    return chunk
            response = Response(body)
            response.status = status or (206 if start else 200)
            return response
        import io
        return mock.patch.object(local_ai.urllib.request, "urlopen", urlopen)

    def get(self, stopped=lambda: False):
        shown = []
        with self.assertNoLogs("jarvis.local_ai") if False else contextlib.nullcontext():
            ok = local_ai.gpu_library(shown.append, stopped, self.folder, self.wheel)
        return ok, shown

    def test_download_unpacks_only_the_two_libraries(self):
        with self.serve():
            ok, _ = self.get()
        self.assertTrue(ok)
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), sorted([*local_ai.GPU_DLLS, "complete"]))
        self.assertIn(str(self.folder), local_ai.os.environ["PATH"])

    def test_second_start_needs_no_internet(self):
        with self.serve():
            self.get()
        with mock.patch.object(local_ai.urllib.request, "urlopen", side_effect=AssertionError("online")):
            self.assertTrue(self.get()[0])

    def test_no_nvidia_card_downloads_nothing(self):
        with mock.patch.object(local_ai, "has_nvidia", return_value=False), self.serve():
            self.assertEqual(self.get(), (False, []))
        self.assertEqual(self.requests, [])

    def test_an_interrupted_download_continues_where_it_stopped(self):
        with self.serve(fail_after=300), self.assertLogs("jarvis.local_ai", "ERROR"):
            self.assertFalse(self.get()[0])  # Betaal still starts, speech on the processor
        with self.serve():
            self.assertTrue(self.get()[0])
        self.assertEqual(self.requests, [None, "bytes=300-"])

    def test_a_server_that_ignores_resume_starts_over(self):
        with self.serve(fail_after=300), self.assertLogs("jarvis.local_ai", "ERROR"):
            self.get()
        with self.serve(status=200):
            self.assertTrue(self.get()[0])

    def test_a_damaged_download_is_thrown_away(self):
        with self.serve(data=b"x" * len(self.data)), self.assertLogs("jarvis.local_ai", "ERROR"):
            self.assertFalse(self.get()[0])
        self.assertFalse((self.folder / "complete").exists())
        self.assertFalse((self.folder / "cublas.whl.part").exists())
        with self.serve():
            self.assertTrue(self.get()[0])

    def test_quitting_stops_the_download(self):
        with self.serve(), self.assertRaisesRegex(RuntimeError, "stopped"):
            self.get(stopped=lambda: True)

    def test_speech_on_the_processor_setting_skips_it(self):
        with mock.patch.object(config, "STT_DEVICE", "cpu"), self.serve():
            self.assertFalse(self.get()[0])
        self.assertEqual(self.requests, [])
