"""Screen lock, sleep and changes of microphone or speaker, passed on to the engine. The Mac's side of session.py."""
from __future__ import annotations

import ctypes
import logging
import struct

import objc
from AppKit import NSWorkspace
from Foundation import NSDistributedNotificationCenter, NSObject
from PySide6.QtCore import QObject, Qt, Signal

log = logging.getLogger("jarvis.mac")


class _Address(ctypes.Structure):
    _fields_ = [("selector", ctypes.c_uint32), ("scope", ctypes.c_uint32), ("element", ctypes.c_uint32)]


_Listener = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p)
# The list of devices, the default microphone and the default speaker.
_WATCHED = [_Address(struct.unpack(">I", code)[0], struct.unpack(">I", b"glob")[0], 0)
            for code in (b"dev#", b"dIn ", b"dOut")]


class _Observer(NSObject):
    def initWithEngine_(self, engine):
        self = objc.super(_Observer, self).init()
        if self is not None:
            self.engine = engine
        return self

    def locked_(self, _note):
        self.engine.session_event("lock", True)

    def unlocked_(self, _note):
        self.engine.session_event("lock", False)

    def slept_(self, _note):
        self.engine.session_event("suspend", True)

    def woke_(self, _note):
        self.engine.session_event("suspend", False)


class SessionMonitor(QObject):
    changed = Signal()

    def __init__(self, engine):
        super().__init__()
        self.engine = engine
        engine.session_monitored = True
        self.changed.connect(engine.audio_changed, Qt.ConnectionType.QueuedConnection)
        self._observer = _Observer.alloc().initWithEngine_(engine)
        self._screen = NSDistributedNotificationCenter.defaultCenter()
        for name, selector in (("com.apple.screenIsLocked", "locked:"), ("com.apple.screenIsUnlocked", "unlocked:")):
            self._screen.addObserver_selector_name_object_(self._observer, selector, name, None)
        self._power = NSWorkspace.sharedWorkspace().notificationCenter()
        for name, selector in (("NSWorkspaceWillSleepNotification", "slept:"), ("NSWorkspaceDidWakeNotification", "woke:")):
            self._power.addObserver_selector_name_object_(self._observer, selector, name, None)

        def notify(*_):  # on a thread of the audio system: only pass it on
            self.changed.emit()
            return 0
        self._listener, self._audio = _Listener(notify), None
        try:
            self._audio = ctypes.CDLL("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")
            for address in _WATCHED:
                self._audio.AudioObjectAddPropertyListener(1, ctypes.byref(address), self._listener, None)
        except Exception:
            log.exception("Default audio notifications unavailable")

    def unregister(self):
        self._screen.removeObserver_(self._observer)
        self._power.removeObserver_(self._observer)
        if self._audio is not None:
            for address in _WATCHED:
                self._audio.AudioObjectRemovePropertyListener(1, ctypes.byref(address), self._listener, None)
            self._audio = None
