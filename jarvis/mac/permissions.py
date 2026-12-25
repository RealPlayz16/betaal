"""What the user has allowed Betaal to do, and the places in System Settings to change it."""
from __future__ import annotations

import subprocess

from ApplicationServices import AXIsProcessTrusted, AXIsProcessTrustedWithOptions
from AVFoundation import AVCaptureDevice, AVMediaTypeAudio
from Quartz import CGPreflightScreenCaptureAccess, CGRequestScreenCaptureAccess

_PANE = "x-apple.systempreferences:com.apple.preference.security?Privacy_"


def microphone() -> str:
    """ask (never asked), yes or no"""
    return {0: "ask", 3: "yes"}.get(int(AVCaptureDevice.authorizationStatusForMediaType_(AVMediaTypeAudio)), "no")


def ask_for_microphone() -> None:
    if microphone() == "ask":  # macOS shows its own question; the answer is read again later
        AVCaptureDevice.requestAccessForMediaType_completionHandler_(AVMediaTypeAudio, lambda _granted: None)
    else:
        open_settings("Microphone")


def control() -> bool:
    return bool(AXIsProcessTrusted())


def ask_for_control() -> None:
    AXIsProcessTrustedWithOptions({"AXTrustedCheckOptionPrompt": True})  # puts Betaal in the list
    open_settings("Accessibility")


def can_see_screen() -> bool:
    return bool(CGPreflightScreenCaptureAccess())


def ask_to_see_screen() -> None:
    CGRequestScreenCaptureAccess()


def open_settings(pane: str) -> None:
    subprocess.Popen(["/usr/bin/open", _PANE + pane])
