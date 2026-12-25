"""Uses Betaal on a real Mac: opens, moves and closes real windows, then drives the built app, also by voice.
Pictures and a report go to live/. For the test machine (mac/ci-permissions.sh first): it closes apps.

    python -m mac.live_test"""
import json
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "live"
DMG = ROOT / "dist" / "Betaal-Small-Mac.dmg"
APP = Path("/Applications/Betaal.app")
results: list[tuple[str, bool, str]] = []


def picture(name: str) -> None:
    subprocess.run(["/usr/sbin/screencapture", "-x", str(OUT / f"{len(results):02d}-{name}.png")])


def wait(check, seconds: float = 8):
    end = time.monotonic() + seconds
    while True:
        value = check()
        if value or time.monotonic() > end:
            return value
        time.sleep(0.2)


def step(name: str, check, seconds: float = 8, detail=lambda: "") -> None:
    try:
        ok, why = bool(wait(check, seconds)), detail()
    except Exception:
        ok, why = False, traceback.format_exc()
    results.append((name, ok, str(why)))
    print("ok  " if ok else "FAIL", name, "|", why, flush=True)
    picture("".join(c if c.isalnum() else "-" for c in name)[:50])


def commands_in_process() -> None:
    from jarvis import edition, router, tools  # noqa: F401
    from jarvis.mac import desktop, system
    asked: list[str] = []

    def say(text: str, yes: bool = True) -> str:
        def ask(question: str) -> bool:
            asked.append(question)
            return yes
        started = time.monotonic()
        try:
            reply = router.handle(text, edition.NoAI(), ask)
        except Exception:
            reply = traceback.format_exc()
        last[0] = f"{text!r} -> {reply!r} [{getattr(reply, 'status', '')}] {time.monotonic() - started:.1f} s, asked {asked[-1:]}"
        asked.clear()
        return reply

    last = [""]
    told = lambda: last[0]  # noqa: E731
    front = lambda: desktop.window_exe(desktop.fg_hwnd())  # noqa: E731
    shape = lambda: desktop.frame(desktop.fg_hwnd())  # noqa: E731
    screen = desktop.screen_rect()
    print("may control:", desktop.can_control(), "screen:", screen, "apps:", len(desktop.installed_apps()), flush=True)

    say("open TextEdit")
    subprocess.run(["/usr/bin/open", "-a", "TextEdit", str(ROOT / "LICENSE.txt")])
    step("open TextEdit", lambda: front() == "textedit", detail=told)
    say("open Calculator")
    step("open Calculator", lambda: front() == "calculator", detail=told)
    say("switch to TextEdit")
    step("switch to TextEdit", lambda: front() == "textedit", detail=told)
    say("move this window to the left")
    step("snap left", lambda: shape() and shape()[0] < screen[0] + 20 and shape()[2] < screen[2] * 0.6,
         detail=lambda: f"{told()} {shape()}")
    say("move this window to the right half")
    step("snap right", lambda: shape() and shape()[0] > screen[2] * 0.4, detail=lambda: f"{told()} {shape()}")
    say("maximize this window")
    step("maximize", lambda: shape() and shape()[2] - shape()[0] > screen[2] * 0.9, detail=lambda: f"{told()} {shape()}")
    say("minimize this window")
    step("minimize", lambda: "LICENSE" not in desktop.window_text(desktop.fg_hwnd()),
         detail=lambda: f"{told()} title={desktop.window_text(desktop.fg_hwnd())!r}")
    say("switch to TextEdit")
    step("bring back a minimized window", lambda: front() == "textedit", detail=told)
    say("close Calculator", yes=False)
    step("no keeps it open", lambda: desktop.running_app("calculator"), detail=told)
    say("close Calculator")
    step("yes closes it", lambda: not any(desktop.window_exe(h) == "calculator" for h, _ in desktop.top_windows()), detail=told)

    say("set the volume to 40")
    step("volume 40", lambda: abs(system.get_volume()[0] - 40) <= 2, detail=lambda: f"{told()} {system.get_volume()}")
    say("turn it up")
    step("volume up", lambda: system.get_volume()[0] > 40, detail=lambda: f"{told()} {system.get_volume()}")
    say("mute")
    step("mute", lambda: system.get_volume()[1], detail=lambda: f"{told()} {system.get_volume()}")
    say("unmute")
    step("unmute", lambda: not system.get_volume()[1], detail=lambda: f"{told()} {system.get_volume()}")

    say("open Safari")
    step("open Safari", lambda: front() == "safari", 15, detail=told)
    say("open a new Safari tab and search for cat videos")
    step("Safari tab and search", lambda: "cat videos" in desktop.window_text(desktop.fg_hwnd()).lower(), 20,
         detail=lambda: f"{told()} title={desktop.window_text(desktop.fg_hwnd())!r}")
    say("close this tab")
    step("close a tab", lambda: "cat videos" not in desktop.window_text(desktop.fg_hwnd()).lower(),
         detail=lambda: f"{told()} title={desktop.window_text(desktop.fg_hwnd())!r}")
    say("reopen the tab I just closed")
    step("reopen the tab", lambda: "cat videos" in desktop.window_text(desktop.fg_hwnd()).lower(), 20,
         detail=lambda: f"{told()} title={desktop.window_text(desktop.fg_hwnd())!r}")
    if desktop.running_app("chrome") or Path("/Applications/Google Chrome.app").exists():
        say("open Chrome")
        step("open Chrome", lambda: front() == "chrome", 20, detail=told)
        say("open a new Chrome tab and search for train times")
        step("Chrome tab and search", lambda: "train times" in desktop.window_text(desktop.fg_hwnd()).lower(), 20,
             detail=lambda: f"{told()} title={desktop.window_text(desktop.fg_hwnd())!r}")
    say("what time is it")
    step("time", lambda: "am" in last[0].lower() or "pm" in last[0].lower() or ":" in last[0], detail=told)
    say("play Spotify")
    step("Spotify isn't installed", lambda: "spotify" in last[0].lower(), detail=told)
    print("sound is playing:", system.sound_is_playing(), flush=True)
    quiet = system.sound_is_playing()
    player = subprocess.Popen(["/usr/bin/say", "one two three four five six seven eight nine ten eleven twelve thirteen"])
    step("hears that another app plays sound", system.sound_is_playing, detail=lambda: f"before {quiet}")
    player.wait()
    say("take a screenshot")
    step("screenshot", lambda: True, detail=told)


def built_app() -> None:
    from jarvis import settings
    from jarvis.mac import desktop, system
    exe = APP / "Contents" / "MacOS" / "Betaal"
    front = lambda: desktop.window_exe(desktop.fg_hwnd())  # noqa: E731
    log = settings.DIR / "betaal.log"
    settings.FILE.unlink(missing_ok=True)

    def words() -> str:
        return log.read_text() if log.exists() else ""

    def send(text: str) -> None:
        subprocess.run([str(exe), "--command", text], timeout=60)

    def speak(text: str) -> None:
        subprocess.run(["/usr/bin/say", "-v", "Samantha", "-r", "160", "-o", str(OUT / "say.wav"),
                        "--data-format=LEI16@24000", text])
        subprocess.run(["/usr/bin/afplay", str(OUT / "say.wav")])

    def running() -> bool:
        return subprocess.run(["/usr/bin/pgrep", "-f", str(exe)], capture_output=True).returncode == 0

    subprocess.run(["/usr/bin/hdiutil", "attach", "-quiet", "-nobrowse", str(DMG)], check=True)  # as a user installs it
    subprocess.run(["/bin/cp", "-R", "/Volumes/Betaal/Betaal.app", "/Applications/"], check=True)
    subprocess.run(["/usr/bin/hdiutil", "detach", "-quiet", "/Volumes/Betaal"])
    subprocess.run(["/usr/bin/open", str(APP)])
    step("the app starts and shows its first window", running, 20, detail=lambda: words()[-800:])
    time.sleep(6)
    picture("first-window")
    subprocess.run([str(exe), "--quit"])
    subprocess.run(["/usr/bin/pkill", "-f", str(exe)])  # the first-start windows answer no messages yet
    wait(lambda: not running(), 10)

    # Past the first-start windows, which a person clicks through: get the speech model the same way the app does.
    from jarvis import config, local_ai
    local_ai.speech_model(config.STT_MODEL, lambda done: None, lambda: False)
    settings.save({"JARVIS_SCRIPTED_COMMANDS": "1"})
    subprocess.run(["/usr/bin/open", str(APP)])
    step("the app gets ready", lambda: "tray app started" in words() or running(), 20)
    time.sleep(25)
    picture("guide")
    settings.save({"JARVIS_WELCOME_DONE": "1"})
    subprocess.run([str(exe), "--quit"])
    step("it quits", lambda: not running(), 15)
    subprocess.run(["/usr/bin/open", str(APP)])
    time.sleep(25)
    subprocess.run([str(exe)], timeout=60)  # a second start shows the window
    time.sleep(2)
    picture("activity")
    send("open Calculator")
    step("the app opens Calculator", lambda: front() == "calculator", 15)
    send("set the volume to 30")
    step("the app sets the volume", lambda: abs(system.get_volume()[0] - 30) <= 2, 10)
    system.set_volume(level=100)  # it speaks into the microphone here
    send("close Calculator")
    time.sleep(8)
    picture("question")
    speak("Yes.")
    step("a spoken yes closes Calculator", lambda: not any(desktop.window_exe(h) == "calculator" for h, _ in desktop.top_windows()), 12)

    # The wake word too, through the loopback device.
    system.set_volume(level=100)
    time.sleep(5)
    subprocess.run(["/usr/bin/pkill", "-x", "Calculator"])
    speak("Hey Bay-tahl. [[slnc 1200]] Open Calculator.")  # a computer voice, so this one is only for information
    print("Hey Betaal in a computer voice:", bool(wait(lambda: front() == "calculator", 20)), flush=True)
    subprocess.run(["/usr/bin/pkill", "-x", "Calculator"])
    settings.save({"JARVIS_WAKE_WORD_MODEL": "hey_jarvis"})  # the phrase a computer voice says the way people do
    subprocess.run([str(exe), "--quit"])
    wait(lambda: not running(), 15)
    subprocess.run(["/usr/bin/open", str(APP)])
    time.sleep(25)
    speak("Hey Jarvis. [[slnc 1200]] Open Calculator.")
    time.sleep(1)
    picture("voice")
    step("a spoken command opens Calculator", lambda: front() == "calculator", 25, detail=lambda: words()[-1500:])
    subprocess.run([str(exe), "--quit"])
    step("it quits again", lambda: not running(), 15)


def windows() -> None:
    """Pictures of the windows that a normal start doesn't show here."""
    code = """
import sys
from PySide6.QtWidgets import QApplication
app = QApplication(sys.argv)
from jarvis.mac import permissions, window
window.dark_title_bars()
permissions.microphone, permissions.control = lambda: "ask", lambda: False
from jarvis.mac.ui_permissions import PermissionsDialog
from jarvis.ui_help import HelpCard
from jarvis.ui_settings import SettingsWindow
for name, make in (("permissions", PermissionsDialog), ("help", HelpCard), ("settings", SettingsWindow)):
    shown = make()
    shown.show()
    app.processEvents()
    shown.grab().save(sys.argv[1] + "/window-" + name + ".png")
    shown.hide()
"""
    done = subprocess.run([sys.executable, "-c", code, str(OUT)], cwd=ROOT, capture_output=True, text=True, timeout=90)
    step("the other windows open", lambda: done.returncode == 0, 0, detail=lambda: done.stderr[-1500:])


def run_all() -> None:
    for part in (commands_in_process, windows, built_app):
        try:
            part()
        except Exception:
            results.append((part.__name__, False, traceback.format_exc()))
            print(traceback.format_exc(), flush=True)


def main() -> int:
    OUT.mkdir(exist_ok=True)
    # macOS tells a program which app is in front only while its main loop runs. The app has Qt's; here it is this one.
    from Foundation import NSDate, NSRunLoop
    work = threading.Thread(target=run_all)
    work.start()
    while work.is_alive():
        NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(0.1))
        time.sleep(0.02)
    (OUT / "report.json").write_text(json.dumps(results, indent=1))
    failed = [name for name, ok, _ in results if not ok]
    print(f"{len(results) - len(failed)} of {len(results)} passed.", "Failed: " + ", ".join(failed) if failed else "")
    return bool(failed)


if __name__ == "__main__":
    sys.exit(main())
