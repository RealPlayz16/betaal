# PyInstaller build for the Betaal desktop app (one folder, no console).
#   .venv\Scripts\pyinstaller Betaal.spec --noconfirm
# Output: dist\Betaal\Betaal.exe   (install it with install.ps1)
import glob
import os

from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable,
                                                VarFileInfo, VarStruct, VSVersionInfo)
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

SITE = os.path.join(".venv", "Lib", "site-packages")

binaries = []
binaries += collect_dynamic_libs("ctranslate2")
binaries += collect_dynamic_libs("onnxruntime")
binaries += collect_dynamic_libs("vosk")

datas = []
datas += collect_data_files("faster_whisper")          # Silero VAD model it ships
datas += collect_data_files("openwakeword")            # "Hey Jarvis" + feature models
datas += [("jarvis/wakewords", "jarvis/wakewords")]    # "Hey Betaal"
datas += collect_data_files("_sounddevice_data")       # PortAudio DLL
datas += [("assets/betaal.ico", ".")]

hiddenimports = (
    collect_submodules("pyttsx3.drivers")
    + collect_submodules("pywinauto")
    + ["comtypes.stream", "win32com.client", "pythoncom", "webrtcvad", "httpx", "ollama"]
)

a = Analysis(
    ["Betaal.pyw"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "matplotlib", "torch", "tensorflow", "av", "IPython", "pytest",
              "PySide6.QtWebEngineCore", "PySide6.QtQuick", "PySide6.QtQml", "PySide6.Qt3DCore"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Betaal",
    icon="assets/betaal.ico",
    console=False,
    version=VSVersionInfo(
        ffi=FixedFileInfo(filevers=(1, 1, 0, 0), prodvers=(1, 1, 0, 0)),
        kids=[StringFileInfo([StringTable("040904B0", [
            StringStruct("CompanyName", "Ishaan"), StringStruct("FileDescription", "Betaal"),
            StringStruct("ProductName", "Betaal"), StringStruct("ProductVersion", "1.2.0"),
            StringStruct("FileVersion", "1.2.0"), StringStruct("LegalCopyright", "© 2026 Ishaan")])]),
            VarFileInfo([VarStruct("Translation", [1033, 1200])])]),
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Betaal", upx=False)
