"""Print-time RANGE from interpreted moves.

lower = sum(length / feed)                      (infinite acceleration: can never be exceeded)
upper = each move accelerates from rest and stops at its end (trapezoid), no junction speed
The slicer's own estimate (look-ahead, jerk, real firmware limits) normally lies between them.
"""
from __future__ import annotations

import math
from typing import Iterable

from ..errors import ValidationError
from ..gcode.interpreter import Move


def time_range_s(moves: Iterable[Move], accel_mm_s2: float) -> tuple[float, float]:
    if not (accel_mm_s2 > 0 and math.isfinite(accel_mm_s2)):
        raise ValidationError("acceleration must be positive")
    lo = hi = 0.0
    for m in moves:
        d, v = m.length, m.feed_mm_min / 60.0
        if d <= 0 or v <= 0:
            continue
        lo += d / v
        hi += d / v + v / accel_mm_s2 if d >= v * v / accel_mm_s2 else 2.0 * math.sqrt(d / accel_mm_s2)
    return lo, hi


def format_duration(seconds: float) -> str:
    s = int(round(seconds))
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    return f"{h}h {m:02d}m {s:02d}s" if h else f"{m}m {s:02d}s"
