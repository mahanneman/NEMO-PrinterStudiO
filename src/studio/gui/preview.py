"""Top-down toolpath preview drawn from the SHARED interpreter's moves (same data validation uses)."""
from __future__ import annotations

from typing import Optional, Sequence

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QWheelEvent
from PySide6.QtWidgets import QWidget

from ..gcode.interpreter import Move
from . import theme

Seg = tuple[float, float, float, float, int]   # x0,y0,x1,y1, kind (0 travel, 1 print, 2 retract)


def build_layers(moves: Sequence[Move], chord_tol: float = 0.05) -> tuple[list[float], list[list[Seg]]]:
    """Group moves by the Z they END at. Returns (sorted z list, segments per layer)."""
    by_z: dict[float, list[Seg]] = {}
    for m in moves:
        z = round(m.end[2], 4)
        kind = 1 if m.is_extruding else (2 if m.e_delta < 0 and m.length == 0 else 0)
        pts = m.polyline(chord_tol)
        out = by_z.setdefault(z, [])
        for a, b in zip(pts, pts[1:]):
            out.append((a[0], a[1], b[0], b[1], kind))
    zs = sorted(by_z)
    return zs, [by_z[z] for z in zs]


class ToolpathView(QWidget):
    def __init__(self):
        super().__init__()
        self.zs: list[float] = []
        self.layers: list[list[Seg]] = []
        self.layer = 0
        self.show_travel = False
        self.show_below = True
        self.bed = (0.0, 0.0, 220.0, 220.0)   # x0,y0,x1,y1
        self.zoom, self.pan = 1.0, QPointF(0, 0)
        self._drag: Optional[QPointF] = None
        self.setMinimumSize(420, 360)

    def set_moves(self, moves: Sequence[Move]) -> None:
        self.zs, self.layers = build_layers(moves)
        self.layer = max(0, len(self.zs) - 1)
        self.update()

    def set_bed(self, x0: float, y0: float, x1: float, y1: float) -> None:
        self.bed = (x0, y0, x1, y1); self.update()

    def set_layer(self, i: int) -> None:
        self.layer = max(0, min(i, len(self.zs) - 1)); self.update()

    def _map(self):
        x0, y0, x1, y1 = self.bed
        w, h = self.width() - 20, self.height() - 20
        s = min(w / (x1 - x0), h / (y1 - y0)) * self.zoom
        ox = 10 + (w - (x1 - x0) * s) / 2 + self.pan.x(); oy = 10 + (h - (y1 - y0) * s) / 2 + self.pan.y()
        return lambda x, y: QPointF(ox + (x - x0) * s, oy + (y1 - y) * s), s   # Y axis up like the bed

    def paintEvent(self, _e) -> None:
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(theme.PALETTE["input"]))
        to, s = self._map()
        x0, y0, x1, y1 = self.bed
        tl, br = to(x0, y1), to(x1, y0)
        p.fillRect(QRectF(tl, br), QColor(theme.LAYER_COLORS["bed"]))
        p.setPen(QPen(QColor(theme.LAYER_COLORS["limit"]), 1)); p.drawRect(QRectF(tl, br))
        if not self.layers:
            p.setPen(QColor(theme.PALETTE["muted"])); p.drawText(self.rect(), Qt.AlignCenter, "No G-code loaded"); return
        colors = [QColor(theme.LAYER_COLORS["travel"]), QColor(theme.LAYER_COLORS["print"]), QColor(theme.LAYER_COLORS["retract"])]
        if self.show_below and self.layer > 0:
            dim = QColor(theme.LAYER_COLORS["print"]); dim.setAlpha(45); p.setPen(QPen(dim, 1))
            for seg in self.layers[self.layer - 1]:
                if seg[4] == 1:
                    p.drawLine(to(seg[0], seg[1]), to(seg[2], seg[3]))
        for kind in (0, 1):
            if kind == 0 and not self.show_travel:
                continue
            p.setPen(QPen(colors[kind], max(1.0, 0.4 * s) if kind else 1))
            for seg in self.layers[self.layer]:
                if seg[4] == kind:
                    p.drawLine(to(seg[0], seg[1]), to(seg[2], seg[3]))
        p.setPen(QColor(theme.PALETTE["muted"]))
        p.drawText(12, 20, f"Layer {self.layer + 1}/{len(self.zs)}   Z = {self.zs[self.layer]:.2f} mm")

    def wheelEvent(self, e: QWheelEvent) -> None:
        self.zoom = max(0.2, min(40.0, self.zoom * (1.15 if e.angleDelta().y() > 0 else 1 / 1.15))); self.update()

    def mousePressEvent(self, e) -> None:
        self._drag = e.position()

    def mouseMoveEvent(self, e) -> None:
        if self._drag is not None:
            self.pan += e.position() - self._drag; self._drag = e.position(); self.update()

    def mouseReleaseEvent(self, _e) -> None:
        self._drag = None

    def mouseDoubleClickEvent(self, _e) -> None:
        self.zoom, self.pan = 1.0, QPointF(0, 0); self.update()
