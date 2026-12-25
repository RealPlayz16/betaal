"""Hidden Windows message recipient for session and power transitions. On a Mac: mac/session.py."""
import ctypes
import logging
from ctypes import wintypes

from PySide6.QtCore import Signal, Qt
from PySide6.QtWidgets import QWidget

from .plat import MAC


def transition(message, code):
    if message == 0x02B1:  # WM_WTSSESSION_CHANGE
        return {7: ("lock", True), 8: ("lock", False)}.get(code)
    if message == 0x0218:  # WM_POWERBROADCAST
        if code == 4:
            return "suspend", True
        if code in (7, 18):
            return "suspend", False


class SessionMonitor(QWidget):
    changed = Signal()

    def __init__(self, engine):
        super().__init__()
        self.engine = engine
        self.handle = wintypes.HWND(int(self.winId()))
        self.registered = ctypes.windll.wtsapi32.WTSRegisterSessionNotification(self.handle, 0)
        engine.session_monitored = bool(self.registered)
        self.changed.connect(engine.audio_changed, Qt.ConnectionType.QueuedConnection)
        self.endpoints = None
        try:
            from .endpoints import Monitor
            self.endpoints = Monitor(self.changed.emit)
        except Exception:
            logging.exception("Default audio notifications unavailable")

    def unregister(self):
        if self.endpoints:
            try:
                self.endpoints.close()
            except Exception:
                logging.exception("Endpoint unregister failed")
            self.endpoints = None
        if self.registered:
            ctypes.windll.wtsapi32.WTSUnRegisterSessionNotification(self.handle)
            self.registered = False

    def nativeEvent(self, kind, message):
        msg = wintypes.MSG.from_address(int(message))
        if msg.message == 0x219 and msg.wParam == 7 and self.endpoints is None:
            self.changed.emit()  # WM_DEVICECHANGE fallback on hardware changes
        event = transition(msg.message, msg.wParam)
        if event:
            self.engine.session_event(*event)
        return super().nativeEvent(kind, message)


if MAC:
    from .mac.session import SessionMonitor  # noqa: F401,F811
