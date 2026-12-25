"""Betaal as a background app: tray icon, floating status pill and an Activity window. No console."""
import logging
import os
import sys

from PySide6.QtCore import QTimer
from PySide6.QtGui import QAction, QActionGroup
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import config, logs
from .plat import MAC, SYSTEM, open_path
from .ui_common import make_icon

log = logging.getLogger("jarvis.app")
INSTANCE_KEY = "BetaalVoiceAssistant-" + (os.environ.get("USERNAME") or os.environ.get("USER") or "user")


def _already_running(message: bytes = b"show") -> bool:
    """If another Betaal is running, pass it the message (show / cmd:<text>) and return True."""
    sock = QLocalSocket()
    sock.connectToServer(INSTANCE_KEY)
    if sock.waitForConnected(400):
        sock.write(message + b"\n")  # the newline marks a complete message
        sock.flush()
        sock.waitForBytesWritten(400)
        sock.disconnectFromServer()
        return True
    return False


class MessageBuffer:
    """Collects one newline-terminated message from a connection. Partial, oversized or extra ones are ignored."""
    LIMIT = 4096

    def __init__(self) -> None:
        self._data, self._closed = b"", False

    def feed(self, data: bytes) -> "str | None":
        if self._closed:
            return None
        self._data += data
        if b"\n" in self._data[:self.LIMIT + 1]:
            self._closed = True
            return self._data.split(b"\n", 1)[0].decode("utf-8", "replace")
        if len(self._data) > self.LIMIT:
            self._closed = True
        return None


class TrayApp:
    def __init__(self, app: QApplication) -> None:
        from .engine import Engine
        from .ui_activity import ActivityWindow
        from .ui_overlay import Overlay
        from .ui_settings import SettingsWindow

        self.app = app
        self.engine = Engine()
        from .session import SessionMonitor
        self.session = SessionMonitor(self.engine)
        app.aboutToQuit.connect(self.session.unregister)
        self.overlay = Overlay()
        self.activity = ActivityWindow()
        self.overlay.avoid = self.activity
        self.settings_window = SettingsWindow()
        self.settings_window.preview_requested.connect(self.engine.preview)
        self.settings_window.saved.connect(self._on_settings_saved)
        self.activity.settings_clicked.connect(self.show_settings)
        self.settings_window.guide_requested.connect(self.show_guide)
        self.guide = None
        self.models: list[str] = []
        self.current_model = config.OLLAMA_MODEL
        self.state = "starting"

        self.server = QLocalServer()
        self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)  # only this Windows user
        QLocalServer.removeServer(INSTANCE_KEY)
        self.server.listen(INSTANCE_KEY)
        self.server.newConnection.connect(self._on_second_instance)

        self.tray = QSystemTrayIcon(make_icon("starting"))
        self.tray.setToolTip("Betaal: starting…")
        self.tray.setContextMenu(self._build_menu())
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

        e = self.engine
        e.word_suggested.connect(self.settings_window.suggest_word)
        e.state.connect(self._on_state)
        e.level.connect(self.overlay.set_level)
        from .ui_numbers import Numbers
        self.numbers = Numbers()
        e.numbers.connect(self.numbers.show_marks)
        e.grid.connect(self.numbers.show_grid)
        e.level.connect(self.activity.orb.set_level)
        e.request_started.connect(self.activity.start_request)
        e.request_step.connect(self.activity.add_step)
        e.request_step_result.connect(self.activity.add_step_result)
        e.request_finished.connect(self.activity.finish_request)
        e.confirm_closed.connect(self.overlay.hide_confirm)
        e.confirm_closed.connect(self.activity.hide_confirm)
        e.failure.connect(self._on_failure)
        e.models_changed.connect(self._on_models)
        e.ready.connect(self._on_ready)
        e.wake_changed.connect(self._on_wake_changed)
        e.help_requested.connect(self.show_help)
        self.overlay.answered.connect(e.answer_confirm)
        self.overlay.stop_clicked.connect(e.stop_task)
        self.activity.answered.connect(e.answer_confirm)
        self.activity.submitted.connect(self._submit_from_window)
        self.activity.talk_clicked.connect(self._talk)
        self.activity.stop_clicked.connect(e.stop_task)

        self._hotkeys_ok = False
        self._register_hotkeys()
        e.start()

    # ----- tray -----
    def _build_menu(self) -> QMenu:
        menu = QMenu()
        menu.addAction("Talk", self._talk)
        menu.addAction("Stop current task", self.engine.stop_task)
        menu.addAction("Show activity", self.show_activity)
        menu.addAction("What can I say?", self.show_help)
        menu.addSeparator()
        self.wake_action = QAction(f"Listen for “{config.WAKE_PHRASE}”", menu, checkable=True)
        self.wake_action.setChecked(config.WAKE_WORD_ENABLED)
        self.wake_action.toggled.connect(self._toggle_wake)
        menu.addAction(self.wake_action)
        self.model_menu = menu.addMenu("Model")
        self.model_menu.addAction("(loading…)").setEnabled(False)
        self.model_menu.menuAction().setVisible(config.EXTRAS and config.AI)  # an extra (Settings, Advanced)
        self.model_group = QActionGroup(self.model_menu)
        self.model_group.setExclusive(True)
        menu.addSeparator()
        from . import install
        self.autostart = QAction("Start at login" if MAC else "Start with Windows", menu, checkable=True)
        try:
            self.autostart.setChecked(install.autostart_enabled())
        except Exception:
            pass
        self.autostart.toggled.connect(self._toggle_autostart)
        menu.addAction(self.autostart)
        menu.addAction("Settings…", self.show_settings)
        menu.addAction("Report a problem…", self.show_report)
        menu.addAction("Open log folder", lambda: open_path(logs.LOG_DIR))
        if MAC:
            menu.addAction("Permissions…", self.show_permissions)
        menu.addSeparator()
        menu.addAction("Quit Betaal", self.quit)
        return menu

    def _on_models(self, models: list, current: str) -> None:
        self.models, self.current_model = list(models), current
        self.model_menu.clear()
        for action in self.model_group.actions():
            self.model_group.removeAction(action)
        for name in models:
            action = QAction(name, self.model_menu, checkable=True)
            action.setChecked(name == current)
            action.triggered.connect(lambda _=False, n=name: self._switch_model(n))
            self.model_group.addAction(action)
            self.model_menu.addAction(action)
        self.model_menu.addSeparator()
        self.model_menu.addAction("Refresh list", self.engine.refresh_models)

    def _switch_model(self, name: str) -> None:
        if self.engine.busy:
            self.tray.showMessage("Betaal", "Busy with a task; try again when it's done.", make_icon("thinking"), 3000)
            self.engine.refresh_models()
            return
        self.engine.set_model(name)

    def _toggle_wake(self, enabled: bool) -> None:
        from . import settings
        settings.save({"JARVIS_WAKE_WORD": "1" if enabled else "0"})
        self.engine.set_wake(enabled)

    def _on_wake_changed(self, enabled: bool) -> None:
        self.wake_action.blockSignals(True)
        self.wake_action.setChecked(enabled)
        self.wake_action.blockSignals(False)

    def show_settings(self) -> None:
        from . import install
        try:
            autostart = install.autostart_enabled()
        except Exception:
            autostart = False
        self.settings_window.open(self.models, self.current_model, self.wake_action.isChecked(), autostart)
        if MAC:
            self._to_front(self.settings_window)

    def _on_settings_saved(self, changed: dict, needs_restart: bool, autostart: bool) -> None:
        from . import install
        if autostart != self.autostart.isChecked():
            self.autostart.setChecked(autostart)  # triggers _toggle_autostart
        if needs_restart:
            self.tray.showMessage("Betaal", "Restarting to apply your settings…", make_icon("starting"), 2500)
            QTimer.singleShot(300, self.restart)
            return
        if any(k.startswith("JARVIS_TTS_") for k in changed):
            config.TTS_NAME = changed.get("JARVIS_TTS_NAME", config.TTS_NAME)
            config.TTS_SPEED = float(changed.get("JARVIS_TTS_SPEED", config.TTS_SPEED))
            config.TTS_MODE = changed.get("JARVIS_TTS_MODE", config.TTS_MODE)
            if self.engine.voice:
                self.engine.voice.configure(config.TTS_NAME, config.TTS_SPEED, config.TTS_MODE)
        if "JARVIS_EXTRAS" in changed:
            config.EXTRAS = changed["JARVIS_EXTRAS"] == "1"
            self.model_menu.menuAction().setVisible(config.EXTRAS and config.AI)
            if not config.EXTRAS:  # numbers or a grid on screen now would still take clicks: clear them
                from . import tools
                tools.hide_numbers()
                self.numbers.show_marks([])
        if "JARVIS_PERSONAL_WORDS" in changed:
            config.PERSONAL_WORDS = changed["JARVIS_PERSONAL_WORDS"]
        if "JARVIS_FOLLOWUPS" in changed:
            config.FOLLOWUPS = self.engine.followups = changed["JARVIS_FOLLOWUPS"] == "1"
        if "JARVIS_WAKE_WORD" in changed or "JARVIS_WAKE_WORD_THRESHOLD" in changed:
            self.engine.set_wake(changed.get("JARVIS_WAKE_WORD", "1" if self.wake_action.isChecked() else "0") == "1",
                                 float(changed.get("JARVIS_WAKE_WORD_THRESHOLD", config.WAKE_WORD_THRESHOLD)))
        if changed.get("JARVIS_OLLAMA_MODEL") and changed["JARVIS_OLLAMA_MODEL"] != self.current_model:
            self.engine.set_model(changed["JARVIS_OLLAMA_MODEL"])
        del install

    def restart(self) -> None:
        """Start a fresh copy (it waits for this one to exit), then quit."""
        from PySide6.QtCore import QProcess
        if MAC:
            from .mac.install import app_path
            if app := app_path():  # through "open", so that the new copy keeps the app's permissions
                QProcess.startDetached("/usr/bin/open", ["-n", str(app), "--args", "--restarted"])
                self.quit()
                return
        args = sys.argv[1:] if getattr(sys, "frozen", False) else [os.path.abspath(sys.argv[0])]
        args = [a for a in args if a != "--restarted"] + ["--restarted"]
        QProcess.startDetached(sys.executable, args)
        self.quit()

    def _toggle_autostart(self, enabled: bool) -> None:
        from . import install
        try:
            install.set_autostart(enabled)
        except Exception as error:
            log.exception("autostart toggle failed")
            self.tray.showMessage("Betaal", f"Couldn't change starting with {SYSTEM}: {error}", make_icon("error"), 4000)

    def _on_tray_activated(self, reason) -> None:
        if MAC:
            return  # a click opens the menu there, as for every menu bar icon
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.show_activity()

    def show_activity(self) -> None:
        self.activity.showNormal()
        self._to_front(self.activity)

    @staticmethod
    def _to_front(window) -> None:
        window.raise_()
        window.activateWindow()
        if MAC:
            from .mac.window import come_forward
            come_forward()

    def _on_second_instance(self) -> None:
        conn = self.server.nextPendingConnection()
        if conn is None:
            return
        received = MessageBuffer()

        def read() -> None:
            message = received.feed(bytes(conn.readAll()))
            if message is not None:
                self._on_instance_message(message)
        conn.readyRead.connect(read)
        conn.disconnected.connect(conn.deleteLater)
        if conn.bytesAvailable():
            read()

    def _on_instance_message(self, message: str) -> None:
        if message.startswith("cmd:"):
            if config.SCRIPTED_COMMANDS:
                self.engine.submit_text(message[4:])
            else:
                log.warning("refused a command from another program (JARVIS_SCRIPTED_COMMANDS is off)")
                self.tray.showMessage("Betaal", "Another program tried to send Betaal a command. It was refused.",
                                      make_icon("error"), 5000)
        elif message == "quit":
            self.quit()
        elif self.engine.start_failed:
            self.restart()
        else:
            self.show_activity()

    # ----- hotkeys -----
    def _register_hotkeys(self) -> None:
        try:
            if MAC:
                from .mac import hotkeys
                hotkeys.add(config.TALK_HOTKEY, self.engine.talk)
                hotkeys.add(config.PANIC_HOTKEY, self.engine.stop_task)
                self._hotkeys_ok = True
                return
            import keyboard
            keyboard.add_hotkey(config.TALK_HOTKEY, self.engine.talk)
            keyboard.add_hotkey(config.PANIC_HOTKEY, self.engine.stop_task)
            self._hotkeys_ok = True
        except Exception as error:
            log.exception("hotkeys failed")
            self.activity.add_error(f"Hotkeys unavailable: {error}", "")

    def _talk(self) -> None:
        self.engine.talk()

    def _submit_from_window(self, text: str) -> None:
        # Step out of the way so Betaal acts on the app you were using, not on this window.
        if MAC:
            from .mac.window import step_back
            self.activity.hide()
            step_back()
        else:
            self.activity.showMinimized()
        sent_at = self.engine.generation  # so Stop during this short delay cancels the command
        QTimer.singleShot(350, lambda: self.engine.submit_text(text, sent_at))

    # ----- engine events -----
    def _on_state(self, state: str, title: str, detail: str) -> None:
        self.state = state
        self.tray.setIcon(make_icon(state))
        tip = f"Betaal: {title}" + (f"\n{detail}" if detail else "")
        self.tray.setToolTip(tip[:120])
        self.activity.set_status(state, title, detail)
        self.overlay.show_state(state, title, detail)

    def _on_ready(self, description: str) -> None:
        self.activity.set_subtitle(description)
        from .ui_welcome import should_show
        if should_show():
            self.show_guide()

    def show_help(self) -> None:
        from .ui_help import HelpCard
        if getattr(self, "help_card", None) is None:
            self.help_card = HelpCard()
        self.help_card.show()
        self._to_front(self.help_card)

    def show_report(self) -> None:
        from . import diagnostics
        from .ui_report import ReportDialog
        self.report = ReportDialog(diagnostics.report(self.engine))
        self.report.show()
        self._to_front(self.report)

    def show_permissions(self) -> None:
        from .mac.ui_permissions import PermissionsDialog
        self.permissions = PermissionsDialog()
        self.permissions.show()
        self._to_front(self.permissions)

    def show_guide(self) -> None:
        from . import audio
        from .ui_welcome import WelcomeGuide
        if self.guide is not None and self.guide.isVisible():
            self.guide.raise_()
            return
        self.settings_window.close()
        self.guide = WelcomeGuide(self.engine, audio.input_devices())
        self.guide.show()
        self._to_front(self.guide)

    def _on_failure(self, message: str, details: str) -> None:
        card = self.activity.latest_card()
        if card is not None and self.engine.busy:
            card.add_details(details)
        else:
            self.activity.add_error(message, details)
        self.tray.showMessage("Betaal", message[:200], make_icon("error"), 5000)

    def quit(self) -> None:
        log.info("quitting")
        self.overlay.hide()
        self.tray.hide()
        try:
            if MAC:
                from .mac import hotkeys
                hotkeys.remove_all()
            else:
                import keyboard
                keyboard.unhook_all()
        except Exception:
            pass
        self.engine.shutdown(wait=4.0)
        self.server.close()
        self.app.quit()


def _quiet_std_streams() -> None:
    """pythonw has no console; some libraries write to stdout/stderr anyway."""
    if sys.stdout is None or sys.stderr is None:
        sink = open(os.devnull, "w", encoding="utf-8")
        sys.stdout = sys.stdout or sink
        sys.stderr = sys.stderr or sink


def _ready_on_this_mac() -> bool:
    """Before anything else on a Mac: the app is in its place, and its permissions were asked for."""
    from .mac import install, ui_permissions
    if install.moved_aside():
        from PySide6.QtWidgets import QMessageBox
        from .mac.window import come_forward
        come_forward()
        QMessageBox.information(None, "Move Betaal first", "Drag Betaal into your Applications folder, then open it "
                                "from there. Otherwise macOS forgets the permissions you give it.")
        return False
    ui_permissions.ask_if_needed()
    return True


def main() -> int:
    _quiet_std_streams()
    def _log_unhandled(kind, value, tb):  # errors inside Qt handlers would otherwise vanish (no console)
        logging.getLogger("jarvis").error("unhandled error", exc_info=(kind, value, tb))
    sys.excepthook = _log_unhandled
    try:  # own taskbar identity and notification name instead of "Python"
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Betaal.VoiceAssistant")
    except Exception:
        pass
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    logs.setup(console=sys.stderr is not None and "pythonw" not in sys.executable.lower())
    app = QApplication(sys.argv)
    app.setApplicationName("Betaal")
    app.setQuitOnLastWindowClosed(False)
    if MAC:
        from .mac.window import dark_title_bars
        dark_title_bars()
    if sys.argv[1:] == ["--voice-self-test"]:
        from .package_check import smoke
        return smoke()
    command = None
    if "--quit" in sys.argv:
        return 0 if _already_running(b"quit") else 1
    if "--command" in sys.argv:
        i = sys.argv.index("--command")
        command = " ".join(sys.argv[i + 1:]).strip()
    if "--restarted" in sys.argv:  # wait for the old copy to finish quitting
        import time
        for _ in range(40):
            probe = QLocalSocket()
            probe.connectToServer(INSTANCE_KEY)
            if not probe.waitForConnected(150):
                break
            probe.abort()
            time.sleep(0.25)
    if _already_running(b"cmd:" + command.encode("utf-8") if command else b"show"):
        log.info("another instance is running; passed it %s", "a command" if command else "show")
        return 0
    if command:
        log.error("--command needs Betaal to be running already")
        return 1
    if not QSystemTrayIcon.isSystemTrayAvailable():
        log.error("no system tray available")
    app.setWindowIcon(make_icon("idle"))
    from . import edition, settings as saved_settings
    update = edition.switched(saved_settings.load(), config.EDITION)
    if update:  # first start of this edition: its own speech and voice defaults apply, everything else is kept
        saved_settings.save(update)
        log.info("edition is now %s", config.EDITION)
    if MAC and not _ready_on_this_mac():
        return 0
    from .ui_pc_check import ask_if_needed
    if not ask_if_needed():  # first start only: the PC check before the AI download
        log.info("stopped at the PC check")
        return 0
    tray = TrayApp(app)
    log.info("Betaal tray app started")
    code = app.exec()
    del tray
    # Skip Python's own tear-down. Audio, hotkey and worker threads can still touch Qt objects while it runs, which
    # sometimes crashed Betaal on quit, and Windows then kept its files open for a while (an update failed on that).
    logging.shutdown()
    for stream in (sys.stdout, sys.stderr):
        if stream is not None:
            stream.flush()
    os._exit(code)


if __name__ == "__main__":
    sys.exit(main())
