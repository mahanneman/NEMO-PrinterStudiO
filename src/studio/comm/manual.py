"""Manual control. Builds commands via the shared coordinate engine and emitter; sends via the session."""
from __future__ import annotations

from concurrent.futures import Future
from typing import Optional

from ..core import coords
from ..core.units import LengthUnit, length_from_mm
from ..errors import ValidationError
from ..gcode import emit
from .session import CommandResult, PrinterSession


class ManualControl:
    def __init__(self, session: PrinterSession):
        self.s = session

    def _unit_value(self, mm: float) -> float:
        return length_from_mm(mm, self.s.commanded.state.unit)

    def _ensure_absolute(self) -> None:
        rel = self.s.commanded.state.relative
        if any(rel.values()):
            self.s.submit("G90")  # Marlin: also makes E absolute; manual control is not used during prints

    def home(self, axes: str = "") -> "Future[CommandResult]":
        return self.s.submit("G28" + ("".join(f" {a}" for a in axes.upper()) if axes else ""))

    def move_to(self, x: Optional[float] = None, y: Optional[float] = None, z: Optional[float] = None,
                feed_mm_min: float = 3000.0) -> "Future[CommandResult]":
        words = {a: self._unit_value(v) for a, v in (("X", x), ("Y", y), ("Z", z)) if v is not None}
        self._ensure_absolute()
        return self.s.submit(emit.move_line(words, self._unit_value(feed_mm_min)))

    def move_to_cylindrical(self, c: coords.Cylindrical, origin: tuple[float, float] = (0.0, 0.0),
                            feed_mm_min: float = 3000.0) -> "Future[CommandResult]":
        p = coords.cylindrical_to_cartesian(c, origin)  # conversion happens ONLY in the coordinate engine
        return self.move_to(p.x, p.y, p.z, feed_mm_min)

    def jog(self, axis: str, distance_mm: float, feed_mm_min: float = 3000.0) -> "Future[CommandResult]":
        axis = axis.upper()
        if axis not in ("X", "Y", "Z", "E"):
            raise ValidationError(f"unknown axis {axis}")
        cur = self.s.commanded.state.logical(axis)
        target = coords.resolve_axis_target(cur, distance_mm, relative=True)
        self._ensure_absolute()
        return self.s.submit(emit.move_line({axis: self._unit_value(target)}, self._unit_value(feed_mm_min)))

    def set_hotend(self, celsius: float, wait: bool = False):
        return self.s.submit(emit.word_line("M109" if wait else "M104", S=celsius))

    def set_bed(self, celsius: float, wait: bool = False):
        return self.s.submit(emit.word_line("M190" if wait else "M140", S=celsius))

    def set_fan(self, speed_0_255: int):
        return self.s.submit("M107" if speed_0_255 <= 0 else emit.word_line("M106", S=min(255, speed_0_255)))

    def poll(self) -> None:
        for c in ("M105", "M114", "M119"):
            self.s.submit(c).result(timeout=10)
