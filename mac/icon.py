"""Draws the app icon: the ghost on a dark rounded square, in the sizes iconutil wants."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from jarvis.ui_common import ACCENT, icon  # noqa: E402

app = QApplication(sys.argv[:1])
folder = Path(sys.argv[1])
folder.mkdir(parents=True, exist_ok=True)
for size in (16, 32, 128, 256, 512):
    for scale in (1, 2):
        px = size * scale
        image = QPixmap(px, px)
        image.fill(Qt.GlobalColor.transparent)
        with QPainter(image) as p:
            p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
            edge = px * 0.1  # the margin of every Mac icon
            box = QRectF(edge, edge, px - 2 * edge, px - 2 * edge)
            shade = QLinearGradient(box.topLeft(), box.bottomLeft())
            shade.setColorAt(0, QColor("#26304a"))
            shade.setColorAt(1, QColor("#0b0e17"))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(shade)
            p.drawRoundedRect(box, box.width() * 0.225, box.width() * 0.225)
            ghost = icon("mark", ACCENT, max(8, px // 2)).pixmap(max(8, px // 2))
            inner = px * 0.5
            p.drawPixmap(QRectF((px - inner) / 2, (px - inner) / 2, inner, inner), ghost, QRectF(ghost.rect()))
        image.save(str(folder / f"icon_{size}x{size}{'@2x' if scale == 2 else ''}.png"))
