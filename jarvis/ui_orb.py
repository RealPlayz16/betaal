"""A cached iridescent surface, painted with Qt's raster backend."""
import math
from functools import lru_cache

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QTimer, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

from .ui_common import ACTIVE, color_for, motion_allowed


@lru_cache(maxsize=1)
def mercury():
    # Reflect a striped studio environment across a rippled spherical surface.
    # Only the finished RGBA pixels survive. No texture generation on animation ticks.
    n = 448
    axis = np.linspace(-1.01, 1.01, n, dtype=np.float32)
    x, y = np.meshgrid(axis, axis)
    radius = np.hypot(x, y)
    z = np.sqrt(np.maximum(0, 1 - radius**2))
    swirl = y*np.cos(3*z) + x*np.sin(3*z)
    field = .9*swirl*z + .21*np.sin(4*x+2*z) + .21*np.sin(3*y-2*x+3*z)
    stops = ["#060e39", "#3b55ca", "#aebfff", "#fffaff", "#82fff8", "#3769bd",
             "#16215c", "#070b24", "#203182", "#9970f9", "#ffd9fc", "#fffaff",
             "#989eff", "#473691", "#0b1036", "#0b123b", "#295eb0", "#63fff3", "#060e39"]
    colors = np.array([QColor(c).getRgb()[:3] for c in stops], dtype=np.float32)
    f = (field * 1.25 + .17) % 1 * (len(colors)-1)
    idx = f.astype(int)
    rgb = colors[idx] + (colors[idx+1]-colors[idx]) * (f-idx)[:, :, None]
    # Cool rim lighting and thin specular highlights along the folds.
    shine = np.exp(-((f - 10.9)/.13)**2) + .65*np.exp(-((f-3.2)/.16)**2)
    rim = np.exp(-((radius-.988)/.015)**2)
    rgb *= (.64 + .36*z - .09*x - .10*y)[:, :, None]
    highlights = 75*shine + 130*rim
    for center, intensity in [(13.1, 160), (5, 124), (9.7, 72), (16.3, 75)]:
        highlights += intensity * np.exp(-((f-center)/.13)**2)
    rgb += highlights[:, :, None]
    rgba = np.empty((n, n, 4), dtype=np.uint8)
    rgba[:, :, :3] = np.clip(rgb, 0, 255)
    rgba[:, :, 3] = 255*np.clip((1-radius)*n/2, 0, 1)
    return QImage(rgba.data, n, n, QImage.Format.Format_RGBA8888).copy()


class Orb(QWidget):
    def __init__(self, compact=False):
        super().__init__()
        self.compact = compact
        self.state, self.phase, self.level = "idle", 0., 0.
        self.texture = (mercury().scaledToWidth(144, Qt.TransformationMode.SmoothTransformation)
                        if compact else mercury())
        self.timer = QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self._tick)
        if compact:
            self.setFixedSize(60, 60)
        else:
            self.setMinimumHeight(102)
            self.setMaximumHeight(228)

    def set_state(self, state):
        self.state, self.level = state, 0.
        self.refresh_motion()
        self.update()

    def set_level(self, value):
        if self.state == "listening":
            self.level = max(0., min(1., value))

    def refresh_motion(self):
        if (self.state in ACTIVE and self.isVisible() and not self.window().isMinimized()
                and motion_allowed()):
            if not self.timer.isActive():
                self.timer.start()
        else:
            self.timer.stop()

    def showEvent(self, event):
        self.refresh_motion()

    def hideEvent(self, event):
        self.timer.stop()

    def _tick(self):
        self.refresh_motion()
        if self.timer.isActive():
            self.phase += .05
            self.update()

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.translate(self.width()/2, self.height()/2)
            color = color_for(self.state)
            t = self.phase
            amplitude = self.level if self.timer.isActive() else 0
            r = self.height() * (.42 if self.compact else .37) * (1 + .08*amplitude)
            extent = self.height()/2
            halo = QRadialGradient(0, 0, extent)
            for at, alpha in [(0, 90), (.74, 52), (.86, 18), (1, 0)]:
                color.setAlpha(alpha)
                halo.setColorAt(at, color)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(halo)
            p.drawEllipse(QPointF(), extent, extent)
            if not self.compact:
                self._waves(p, r, color, amplitude)
            p.rotate(-14 + 20*t + 5*math.sin(t*2))
            p.drawImage(QRectF(-r, -r, 2*r, 2*r), self.texture)
            if self.state in ("confirm", "listening", "error", "thinking"):
                color.setAlpha(42)
                p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Screen)
                p.setBrush(color)
                p.setPen(Qt.PenStyle.NoPen)
                p.drawEllipse(QPointF(), r*.99, r*.99)

    def _waves(self, p, r, color, amplitude):
        p.setBrush(Qt.BrushStyle.NoBrush)
        center = QPointF()
        for extra, alpha in ((7, 62), (15, 26)):
            color.setAlpha(alpha)
            p.setPen(QPen(color, 1))
            p.drawEllipse(center, r+extra, r+extra)
        # Two fading rows of rounded waveform bars, driven by real microphone level.
        start = r + 27
        count = max(1, int((self.width()/2 - start - 6)/5))
        for side in [-1, 1]:
            for i in range(count):
                u = i/count
                w = math.sin(i*.43 - self.phase*3 + side) ** 2
                h = 1 + (1-u)**1.2 * (4+10*w + 40*amplitude*w)
                color.setAlpha(int(165*(1-u)**.65))
                p.setPen(QPen(color, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                x = side * (start + 5*i)
                p.drawLine(QPointF(x, -h), QPointF(x, h))
