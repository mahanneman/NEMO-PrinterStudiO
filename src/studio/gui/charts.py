"""Minimal QPainter line chart (no external plotting/OpenGL dependency)."""
from __future__ import annotations

from collections import deque

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from . import theme


class LineChart(QWidget):
    def __init__(self, series: dict[str, str], max_points: int = 300, y_label: str = "°C"):
        super().__init__()
        self.colors = series
        self.data = {k: deque(maxlen=max_points) for k in series}
        self.y_label = y_label
        self.setMinimumHeight(180)

    def add(self, values: dict[str, float]) -> None:
        for k, v in values.items():
            if k in self.data:
                self.data[k].append(v)
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(46, 10, -10, -22)
        p.fillRect(self.rect(), QColor(theme.PALETTE["input"]))
        allv = [v for d in self.data.values() for v in d]
        hi = max(50.0, max(allv, default=0) * 1.1); lo = 0.0
        p.setPen(QPen(QColor(theme.PALETTE["border"]), 1))
        for i in range(5):
            y = r.top() + r.height() * i / 4
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            p.setPen(QColor(theme.PALETTE["muted"]))
            p.drawText(QRectF(0, y - 8, 42, 16), Qt.AlignRight | Qt.AlignVCenter, f"{hi - (hi - lo) * i / 4:.0f}")
            p.setPen(QPen(QColor(theme.PALETTE["border"]), 1))
        x = 50.0
        for name, col in self.colors.items():
            p.setPen(QColor(col)); p.drawText(QPointF(r.left() + (x - 50), self.height() - 6), f"■ {name}"); x += 90
            pts = list(self.data[name])
            if len(pts) < 2:
                continue
            p.setPen(QPen(QColor(col), 2))
            n = self.data[name].maxlen
            poly = [QPointF(r.left() + r.width() * (i + n - len(pts)) / (n - 1), r.bottom() - r.height() * (v - lo) / (hi - lo))
                    for i, v in enumerate(pts)]
            for a, b in zip(poly, poly[1:]):
                p.drawLine(a, b)
