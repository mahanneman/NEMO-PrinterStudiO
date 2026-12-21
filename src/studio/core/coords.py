"""Central coordinate engine: the ONLY place coordinate transformations live.

All values are millimetres / radians internally. Angles crossing the API boundary
always carry an explicit AngleUnit. Pure functions, no GUI or I/O dependencies.

Terminology
-----------
machine coordinates : position relative to the firmware's machine origin (after homing).
work/logical coords : what G-code addresses; machine = logical - g92_offset (see apply_work_offset).
Cartesian vs cylindrical : cylindrical (r, theta, z) is converted to Cartesian here before any
                           Marlin G0/G1 is generated. Marlin never receives cylindrical input.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Mapping

from ..errors import CoordinateError
from .units import AngleUnit, angle_from_rad, angle_to_rad


@dataclass(frozen=True)
class Cartesian:
    x: float
    y: float
    z: float = 0.0

    def as_tuple(self) -> tuple[float, float, float]:
        return (self.x, self.y, self.z)


@dataclass(frozen=True)
class Cylindrical:
    """r >= 0 (mm); theta in `angle_unit`; z (mm). Axis is parallel to Z through `origin`."""
    r: float
    theta: float
    z: float = 0.0
    angle_unit: AngleUnit = AngleUnit.DEGREES


def _check_finite(*values: float) -> None:
    for v in values:
        if not math.isfinite(v):
            raise CoordinateError(f"Non-finite coordinate value: {v!r}")


def cylindrical_to_cartesian(c: Cylindrical, origin: tuple[float, float] = (0.0, 0.0)) -> Cartesian:
    """x = ox + r cos(theta), y = oy + r sin(theta), z = z. Theta measured CCW from +X."""
    _check_finite(c.r, c.theta, c.z, *origin)
    if c.r < 0:
        raise CoordinateError(f"Cylindrical radius must be >= 0, got {c.r}")
    th = angle_to_rad(c.theta, c.angle_unit)
    return Cartesian(origin[0] + c.r * math.cos(th), origin[1] + c.r * math.sin(th), c.z)


def cartesian_to_cylindrical(
    p: Cartesian,
    origin: tuple[float, float] = (0.0, 0.0),
    angle_unit: AngleUnit = AngleUnit.DEGREES,
) -> Cylindrical:
    """Inverse of cylindrical_to_cartesian. theta is normalised to [0, 2*pi) / [0, 360).

    At r == 0 the angle is undefined; it is returned as 0 (documented convention).
    """
    _check_finite(p.x, p.y, p.z, *origin)
    dx, dy = p.x - origin[0], p.y - origin[1]
    r = math.hypot(dx, dy)
    theta = 0.0 if r == 0.0 else math.atan2(dy, dx)
    if theta < 0.0:
        theta += 2.0 * math.pi
    if theta >= 2.0 * math.pi:  # guard against -1e-17 + 2*pi rounding up to exactly 2*pi
        theta = 0.0
    return Cylindrical(r, angle_from_rad(theta, angle_unit), p.z, angle_unit)


# --- offsets (G92 / work offsets) -------------------------------------------------------------

def logical_to_machine(logical: float, offset: float) -> float:
    """machine = logical - offset, where offset is the G92-style shift (logical = machine + offset)."""
    return logical - offset


def machine_to_logical(machine: float, offset: float) -> float:
    return machine + offset


def offset_after_set_position(machine: float, new_logical: float) -> float:
    """G92 semantics: declare the current machine position to be `new_logical`.

    Returns the new offset such that machine_to_logical(machine, offset) == new_logical.
    """
    return new_logical - machine


# --- absolute / relative interpretation -------------------------------------------------------

def resolve_axis_target(current: float, value: float, relative: bool) -> float:
    """Interpret one axis word: absolute -> value; relative -> current + value. Both logical."""
    _check_finite(current, value)
    return current + value if relative else value


# --- limits ------------------------------------------------------------------------------------

@dataclass(frozen=True)
class AxisLimits:
    """Inclusive per-axis machine limits in mm. Missing axes are unconstrained."""
    minimum: Mapping[str, float] = field(default_factory=dict)
    maximum: Mapping[str, float] = field(default_factory=dict)

    def violations(self, position: Mapping[str, float], tol: float = 1e-9) -> list[str]:
        """Return human-readable violations for axes present in `position` (machine coordinates)."""
        out: list[str] = []
        for axis, v in position.items():
            lo, hi = self.minimum.get(axis), self.maximum.get(axis)
            if lo is not None and v < lo - tol:
                out.append(f"{axis}={v:.6g} below minimum {lo:.6g}")
            if hi is not None and v > hi + tol:
                out.append(f"{axis}={v:.6g} above maximum {hi:.6g}")
        return out


def require_within_limits(position: Mapping[str, float], limits: AxisLimits) -> None:
    v = limits.violations(position)
    if v:
        raise CoordinateError("; ".join(v))
