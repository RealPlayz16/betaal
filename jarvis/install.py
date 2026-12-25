"""Desktop shortcut and the optional Start-with-Windows shortcut. On a Mac: start at login, in mac/install.py.

    .venv\\Scripts\\python -m jarvis.install            create the desktop shortcut
    .venv\\Scripts\\python -m jarvis.install --remove   remove the desktop shortcut and autostart
"""
import os
import sys
from pathlib import Path

from .plat import MAC

FROZEN = getattr(sys, "frozen", False)
if FROZEN:  # the packaged app: Betaal.exe in its install folder
    ROOT = Path(sys.executable).resolve().parent
    ICON = ROOT / "betaal.ico"
else:
    ROOT = Path(__file__).resolve().parent.parent      # the jarvis project folder
    ICON = ROOT / "assets" / "betaal.ico"
LAUNCHER = ROOT / "Betaal.pyw"
PYTHONW = ROOT / ".venv" / "Scripts" / "pythonw.exe"
EXE = Path(sys.executable).resolve() if FROZEN else None


def _shell():
    import win32com.client
    return win32com.client.Dispatch("WScript.Shell")


def desktop_dir() -> Path:
    return Path(_shell().SpecialFolders("Desktop"))


def startup_dir() -> Path:
    return Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def start_menu_dir() -> Path:
    return Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs"


def ensure_icon() -> Path:
    """Write assets/betaal.ico from the code-drawn icon (needs a Qt GUI application)."""
    if ICON.exists():
        return ICON
    from PIL import Image
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtWidgets import QApplication

    from .ui_common import make_icon

    app = QApplication.instance() or QApplication(sys.argv[:1])  # noqa: F841
    pixmap = make_icon("idle", 256).pixmap(256, 256)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    pixmap.save(buffer, "PNG")
    import io
    image = Image.open(io.BytesIO(bytes(buffer.data())))
    ICON.parent.mkdir(exist_ok=True)
    image.save(ICON, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return ICON


def _make_shortcut(path: Path) -> Path:
    link = _shell().CreateShortcut(str(path))
    if FROZEN:
        link.TargetPath = str(EXE)
        link.Arguments = ""
    else:
        link.TargetPath = str(PYTHONW)
        link.Arguments = f'"{LAUNCHER}"'
    link.WorkingDirectory = str(ROOT)
    link.Description = "Betaal voice assistant"
    link.IconLocation = str(ensure_icon())
    link.Save()
    return path


def create_desktop_shortcut() -> Path:
    return _make_shortcut(desktop_dir() / "Betaal.lnk")


def create_start_menu_shortcut() -> Path:
    return _make_shortcut(start_menu_dir() / "Betaal.lnk")


def autostart_enabled() -> bool:
    return (startup_dir() / "Betaal.lnk").exists()


def set_autostart(enabled: bool) -> None:
    path = startup_dir() / "Betaal.lnk"
    if enabled:
        _make_shortcut(path)
    elif path.exists():
        path.unlink()


if MAC:
    from .mac.install import autostart_enabled, set_autostart  # noqa: F401,F811


if __name__ == "__main__":
    if "--remove" in sys.argv:
        for p in (desktop_dir() / "Betaal.lnk", start_menu_dir() / "Betaal.lnk"):
            if p.exists():
                p.unlink()
        set_autostart(False)
        print("Removed the Betaal shortcuts.")
    else:
        print("Desktop shortcut:", create_desktop_shortcut())
        print("Start menu shortcut:", create_start_menu_shortcut())
