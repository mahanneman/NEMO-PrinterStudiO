"""Motion geometry: distances, vectors and G2/G3 arc math (single implementation)."""
from __future__ import annotations

import math
from dataclasses import dataclass

from ..constants import ARC_CHORD_TOL_MM
from ..errors import CoordinateError

Vec3 = tuple[float, float, float]


def distance(a: Vec3, b: Vec3) -> float:
    return math.dist(a, b)


def vector(a: Vec3, b: Vec3) -> Vec3:
    return (b[0] - a[0], b[1] - a[1], b[2] - a[2])


@dataclass(frozen=True)
class Arc:
    """Helical arc in the XY plane (G17). `sweep` is signed: negative = clockwise (G2)."""
    start: Vec3
    end: Vec3
    center: tuple[float, float]
    radius: float
    start_angle: float  # rad
    sweep: float        # rad, signed, |sweep| in (0, 2*pi]

    @property
    def length(self) -> float:
        planar = self.radius * abs(self.sweep)
        return math.hypot(planar, self.end[2] - self.start[2])

    def points(self, chord_tol: float = ARC_CHORD_TOL_MM) -> list[Vec3]:
        """Tessellate so the chord deviation is <= chord_tol. Endpoints are exact."""
        if self.radius <= chord_tol:
            n = 1
        else:
            step = 2.0 * math.acos(max(-1.0, 1.0 - chord_tol / self.radius))
            n = max(1, math.ceil(abs(self.sweep) / step))
        pts = [self.start]
        for i in range(1, n):
            t = i / n
            a = self.start_angle + self.sweep * t
            pts.append((self.center[0] + self.radius * math.cos(a),
                        self.center[1] + self.radius * math.sin(a),
                        self.start[2] + (self.end[2] - self.start[2]) * t))
        pts.append(self.end)
        return pts


def arc_from_center_offsets(start: Vec3, end: Vec3, i: float, j: float, clockwise: bool,
                            radius_tol: float = 0.05) -> Arc:
    """G2/G3 with I,J (centre offset from start). Start == end gives a full circle (Marlin rule).

    Marlin does not require start/end radii to match exactly; we reject a mismatch larger than
    radius_tol mm so malformed arcs are reported instead of silently reshaped.
    """
    cx, cy = start[0] + i, start[1] + j
    r_start = math.hypot(start[0] - cx, start[1] - cy)
    r_end = math.hypot(end[0] - cx, end[1] - cy)
    if r_start == 0.0:
        raise CoordinateError("Arc has zero radius (I and J are both 0)")
    if abs(r_start - r_end) > radius_tol:
        raise CoordinateError(f"Arc endpoints are not equidistant from centre ({r_start:.4f} vs {r_end:.4f} mm)")
    a0 = math.atan2(start[1] - cy, start[0] - cx)
    a1 = math.atan2(end[1] - cy, end[0] - cx)
    if clockwise:
        sweep = a0 - a1
        if sweep <= 0.0:
            sweep += 2.0 * math.pi
        sweep = -sweep
    else:
        sweep = a1 - a0
        if sweep <= 0.0:
            sweep += 2.0 * math.pi
    return Arc(start, end, (cx, cy), r_start, a0, sweep)


def arc_from_radius(start: Vec3, end: Vec3, r: float, clockwise: bool) -> Arc:
    """G2/G3 with R. Positive R selects the minor arc, negative R the major arc (Marlin/NIST)."""
    dx, dy = end[0] - start[0], end[1] - start[1]
    d = math.hypot(dx, dy)
    if d == 0.0:
        raise CoordinateError("R-form arc requires distinct start and end points")
    rad = abs(r)
    if d > 2.0 * rad + 1e-9:
        raise CoordinateError(f"Arc radius {rad} too small for chord {d:.6g}")
    h = math.sqrt(max(0.0, rad * rad - (d / 2.0) ** 2))
    nx, ny = -dy / d, dx / d  # left normal of the chord
    side = -1.0 if clockwise else 1.0
    if r < 0:
        side = -side
    cx = start[0] + dx / 2.0 + side * h * nx
    cy = start[1] + dy / 2.0 + side * h * ny
    return arc_from_center_offsets(start, end, cx - start[0], cy - start[1], clockwise)
