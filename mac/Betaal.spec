# PyInstaller build of Betaal Small for Mac (Apple silicon). Run by mac/build.sh.
import os
import re

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

ROOT = os.path.dirname(SPECPATH)
VERSION = re.search(r'__version__ = "([^"]+)"', open(os.path.join(ROOT, "jarvis", "__init__.py"), encoding="utf-8").read())[1]


def here(*parts):
    return os.path.join(ROOT, *parts)


datas = collect_data_files("faster_whisper") + collect_data_files("openwakeword")
datas += collect_data_files("vosk", includes=["*.dyld"])  # its library has an ending PyInstaller doesn't look for
datas += [(here("jarvis", "wakewords"), "jarvis/wakewords"), (here("build", "licenses"), "licenses"),
          (here("models", "vosk-model-small-en-us-0.15"), "models/vosk-model-small-en-us-0.15"),
          (here("LICENSE.txt"), "."), (here("THIRD-PARTY.md"), ".")]

a = Analysis(
    [here("Betaal.pyw")],
    pathex=[ROOT],
    binaries=collect_dynamic_libs("ctranslate2") + collect_dynamic_libs("onnxruntime") +
    collect_dynamic_libs("_sounddevice_data"),
    datas=datas,
    hiddenimports=["webrtcvad", "sounddevice"],
    excludes=["tkinter", "matplotlib", "torch", "tensorflow", "av", "IPython", "pytest", "jarvis.agent_ollama", "ollama",
              "PySide6.QtWebEngineCore", "PySide6.QtQuick", "PySide6.QtQml", "PySide6.Qt3DCore"],
)
exe = EXE(PYZ(a.pure), a.scripts, [], exclude_binaries=True, name="Betaal", console=False, target_arch="arm64", upx=False)
app = BUNDLE(
    COLLECT(exe, a.binaries, a.datas, name="Betaal", upx=False),
    name="Betaal.app",
    icon=here("build", "betaal.icns"),
    bundle_identifier="io.github.realplayz16.betaal",
    version=VERSION,
    info_plist={
        "LSUIElement": True,  # a menu bar app: no Dock icon
        "LSMinimumSystemVersion": "14.0",
        "LSMultipleInstancesProhibited": False,
        "NSHighResolutionCapable": True,
        "NSHumanReadableCopyright": "© 2026 Ishaan",
        "NSMicrophoneUsageDescription": "Betaal listens for “Hey Betaal” and your commands. What it hears stays on this Mac.",
        "NSAppleEventsUsageDescription": "Betaal plays and pauses your music when you ask it to.",
    },
)
