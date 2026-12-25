"""Start Betaal at login, with a small file in the user's own LaunchAgents folder."""
import plistlib
import sys
from pathlib import Path

LABEL = "io.github.realplayz16.betaal"
AGENT = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def app_path() -> Path | None:
    """Betaal.app, or None when running from source."""
    if not getattr(sys, "frozen", False):
        return None
    return next((p for p in Path(sys.executable).resolve().parents if p.suffix == ".app"), None)


def moved_aside() -> bool:
    """macOS runs a downloaded app from a hidden copy until it is moved to a folder. Permissions given to that copy
    are lost, so Betaal asks to be moved first."""
    app = app_path()
    return app is not None and ("/AppTranslocation/" in str(app) or str(app).startswith("/Volumes/"))


def autostart_enabled() -> bool:
    return AGENT.is_file()


def set_autostart(enabled: bool) -> None:
    if not enabled:
        AGENT.unlink(missing_ok=True)
        return
    app = app_path()
    if app is None:
        raise RuntimeError("only the installed app can start at login")
    AGENT.parent.mkdir(parents=True, exist_ok=True)
    with open(AGENT, "wb") as out:  # through "open", so that macOS sees the app itself and its permissions
        plistlib.dump({"Label": LABEL, "ProgramArguments": ["/usr/bin/open", "-a", str(app)], "RunAtLoad": True}, out)
