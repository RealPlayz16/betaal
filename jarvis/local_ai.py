"""The AI server that ships with Betaal, and the one-time download of its models. After that nothing needs the internet."""
import logging
import hashlib
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

from . import config, settings

log = logging.getLogger("jarvis.local_ai")
ROOT = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1]
MODELS = settings.DIR / "models"
SPEECH = settings.DIR / "speech"
# NVIDIA's maths library for speech recognition on the graphics card. It's big, so PCs with an NVIDIA card
# download it once from the Python package index instead of everyone getting it in the installer.
GPU = settings.DIR / "cuda"
GPU_DLLS = ("cublas64_12.dll", "cublasLt64_12.dll")
GPU_WHEEL = ("https://files.pythonhosted.org/packages/20/e2/fc9a0e985249d873150276d5afb02e39a66817fedbf1a385724393e505ed/"
             "nvidia_cublas_cu12-12.9.2.10-py3-none-win_amd64.whl",
             "623f43027d40d44ceadf0043f002bd25cf353e8f13ce90b9a87057019f560661", 553_162_896)
SPEECH_REPOS = {"small.en": ("Systran/faster-whisper-small.en", 0.5),
                "large-v3-turbo": ("mobiuslabsgmbh/faster-whisper-large-v3-turbo", 1.6)}
FILES = ["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"]
_job = None


def models_dir(home: Path = None) -> Path:
    """Reuse the model if this PC's own Ollama already has it. Otherwise keep it in Betaal's folder."""
    name, _, tag = config.OLLAMA_MODEL.partition(":")
    theirs = Path(os.environ.get("OLLAMA_MODELS") or (home or Path.home()) / ".ollama" / "models")
    if (theirs / "manifests" / "registry.ollama.ai" / "library" / name / (tag or "latest")).is_file():
        return theirs
    return MODELS


def has_model(home: Path = None) -> bool:
    """Whether the AI is already downloaded, here or in this PC's own Ollama. Reads files only."""
    name, _, tag = config.OLLAMA_MODEL.partition(":")
    return (models_dir(home) / "manifests" / "registry.ollama.ai" / "library" / name / (tag or "latest")).is_file()


def start_server():
    """Runs only on this PC, and Windows ends it together with Betaal, even after a crash."""
    global _job
    import win32api
    import win32con
    import win32job
    folder = models_dir()
    folder.mkdir(parents=True, exist_ok=True)
    keep = ("SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "TEMP", "TMP", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "PROGRAMDATA",
            "PROGRAMFILES", "PROGRAMFILES(X86)", "HOMEDRIVE", "HOMEPATH", "USERNAME", "COMSPEC", "NUMBER_OF_PROCESSORS",
            "PROCESSOR_ARCHITECTURE", "PATHEXT", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY")
    env = {k: v for k, v in os.environ.items() if k.upper() in keep}
    system = os.environ.get("SYSTEMROOT", r"C:\Windows")
    env.update(PATH=rf"{system}\System32;{system}", OLLAMA_HOST=config.OLLAMA_HOST.removeprefix("http://"),
               OLLAMA_MODELS=str(folder), OLLAMA_VULKAN="1", OLLAMA_NO_CLOUD="1", OLLAMA_NOPRUNE="1",
               OLLAMA_FLASH_ATTENTION="1", OLLAMA_KV_CACHE_TYPE="q8_0", OLLAMA_MAX_LOADED_MODELS="1")
    if getattr(sys, "frozen", False):  # don't let it load DLLs from the app folder
        import ctypes
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    process = subprocess.Popen([str(config.BUNDLED_OLLAMA), "serve"], env=env, creationflags=0x08000000,
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    _job = win32job.CreateJobObject(None, "")
    limits = win32job.QueryInformationJobObject(_job, win32job.JobObjectExtendedLimitInformation)
    limits["BasicLimitInformation"]["LimitFlags"] = win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    win32job.SetInformationJobObject(_job, win32job.JobObjectExtendedLimitInformation, limits)
    handle = win32api.OpenProcess(win32con.PROCESS_SET_QUOTA | win32con.PROCESS_TERMINATE, False, process.pid)
    win32job.AssignProcessToJobObject(_job, handle)
    return process


def stop_server():
    global _job
    job, _job = _job, None
    if job:
        job.Close()


def need_space(gigabytes: float, folder: Path):
    folder.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(folder).free / 1e9
    if free < gigabytes + 1:
        raise RuntimeError(f"Not enough disk space. Free up {gigabytes + 1 - free:.0f} GB more, then open Betaal again")


def percent(done: int, total: int) -> str:
    return f"{done / 1e9:.1f} of {total / 1e9:.1f} GB" if total else "starting…"


def pull(client, model: str, tell, stopped) -> None:
    """Downloads continue where they left off."""
    need_space(3.4, models_dir())
    sizes, last = {}, 0.
    least = 3_330_000_000 if model == "qwen3-vl:4b-instruct" else 0  # the parts are announced one by one
    try:
        for part in client.pull(model, stream=True):
            if stopped():
                raise RuntimeError("The download was stopped. It continues the next time you open Betaal")
            if part.digest and part.total:
                sizes[part.digest] = (part.completed or 0, part.total)
            if time.monotonic() - last > .5:
                last = time.monotonic()
                tell(percent(sum(d for d, _ in sizes.values()), max(least, sum(t for _, t in sizes.values()))))
    except RuntimeError:
        raise
    except Exception as error:
        log.exception("AI download failed")
        raise RuntimeError("The AI download was interrupted. Check your internet, then open Betaal again. "
                           "It continues where it stopped") from error


def speech_model(name: str, tell, stopped) -> str:
    """A folder with the speech model, downloaded the first time."""
    if name not in SPEECH_REPOS:
        return name
    repo, size = SPEECH_REPOS[name]
    folder = SPEECH / name
    if (folder / "complete").is_file():
        return str(folder)
    from huggingface_hub import snapshot_download
    try:  # this PC may already have it
        return snapshot_download(repo, allow_patterns=FILES, local_files_only=True)
    except Exception:
        pass
    need_space(size, folder)
    problem = []

    def fetch():
        try:
            snapshot_download(repo, allow_patterns=FILES, local_dir=folder)
        except Exception as error:
            problem.append(error)
    worker = threading.Thread(target=fetch, daemon=True)
    worker.start()
    while worker.is_alive():
        if stopped():
            raise RuntimeError("The download was stopped")
        done = 0
        for file in folder.rglob("*"):
            try:
                done += file.stat().st_size if file.is_file() else 0
            except OSError:
                pass  # renamed while we looked
        tell(percent(min(done, int(size * 1e9)), int(size * 1e9)))
        worker.join(.7)
    if problem:
        log.error("speech download failed", exc_info=problem[0])
        raise RuntimeError("The speech download was interrupted. Check your internet, then open Betaal again") from problem[0]
    (folder / "complete").write_text("ok", encoding="ascii")
    return str(folder)


def use_gpu_library(folder: Path = None) -> bool:
    folder = folder or GPU
    if not (folder / "complete").is_file():
        return False
    os.add_dll_directory(str(folder))  # CTranslate2 loads cuBLAS only when it first uses the graphics card
    os.environ["PATH"] = str(folder) + os.pathsep + os.environ.get("PATH", "")
    return True


def has_nvidia() -> bool:
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        return False


def gpu_library(tell, stopped, folder: Path = None, wheel=GPU_WHEEL) -> bool:
    """Gets cuBLAS the first time on a PC with an NVIDIA card. Without it speech recognition runs on the processor,
    so a failed download isn't fatal: Betaal starts and tries again next time."""
    folder = folder or GPU
    if use_gpu_library(folder):
        return True
    if config.STT_DEVICE == "cpu" or not has_nvidia():
        return False
    url, sha256, size = wheel
    part = folder / "cublas.whl.part"
    try:
        need_space(size * 2.4 / 1e9, folder)
        done = part.stat().st_size if part.exists() else 0
        if done < size:
            request = urllib.request.Request(url, headers={"Range": f"bytes={done}-"} if done else {})
            with urllib.request.urlopen(request, timeout=30) as response, open(part, "ab" if done else "wb") as out:
                if done and response.status != 206:  # the server sent it all again
                    out.truncate(0)
                    done = 0
                last = 0.
                while block := response.read(1 << 20):
                    if stopped():
                        raise InterruptedError
                    out.write(block)
                    done += len(block)
                    if time.monotonic() - last > .5:
                        last = time.monotonic()
                        tell(percent(done, size))
        digest = hashlib.sha256()
        with open(part, "rb") as f:
            while block := f.read(1 << 22):
                digest.update(block)
        if digest.hexdigest() != sha256:
            part.unlink()
            raise ValueError("the download was damaged")
        with zipfile.ZipFile(part) as wheel_file:
            for name in GPU_DLLS:
                with wheel_file.open(f"nvidia/cublas/bin/{name}") as src, open(folder / name, "wb") as dst:
                    shutil.copyfileobj(src, dst, 1 << 22)
        part.unlink()
        (folder / "complete").write_text("ok", encoding="ascii")
    except InterruptedError:
        raise RuntimeError("The download was stopped. It continues the next time you open Betaal") from None
    except Exception:
        log.exception("graphics card library download failed; speech recognition uses the processor for now")
        return False
    return use_gpu_library(folder)
