"""Betaal's own windows on a Mac. It lives in the menu bar without a Dock icon, so macOS needs some help with which
window is in front."""
from __future__ import annotations

import objc
from AppKit import NSAppearance, NSApplication, NSWorkspace
from PySide6.QtCore import QTimer


def _native(widget):
    view = objc.objc_object(c_void_p=int(widget.winId()))
    return view.window()


def float_everywhere(widget) -> None:
    """Show the status pill (or the numbers) on every desktop and over full screen apps, without ever taking focus."""
    window = _native(widget)
    if window is None:
        return
    window.setLevel_(25)  # just above the menu bar and other floating windows
    window.setCollectionBehavior_(1 << 0 | 1 << 4 | 1 << 8)  # all desktops, stays put, over full screen apps
    window.setHidesOnDeactivate_(False)


def dark_title_bars() -> None:
    """Betaal's windows are always dark, so their title bars are too."""
    NSApplication.sharedApplication().setAppearance_(NSAppearance.appearanceNamed_("NSAppearanceNameDarkAqua"))


def come_forward() -> None:
    NSApplication.sharedApplication().activateIgnoringOtherApps_(True)


def step_back() -> None:
    """Hand the keyboard back to the app the user was in, but keep the status pill visible."""
    app = NSApplication.sharedApplication()
    app.hide_(None)
    QTimer.singleShot(120, app.unhideWithoutActivation)


def motion_allowed() -> bool:
    return not NSWorkspace.sharedWorkspace().accessibilityDisplayShouldReduceMotion()
