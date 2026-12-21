"""Calibration formulas: the ONE implementation. Pure; they never talk to the printer.

New steps/mm = old * commanded / measured      (linear axes and extruder share scale_steps)
New flow %   = old * expected wall / measured wall
Results are PROPOSALS with explicit validation; applying them needs user confirmation (comm layer).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from ..errors import ValidationError
from ..gcode import emit

MAX_PLAUSIBLE_CHANGE = 0.5   # |new/old - 1| above this is rejected unless allow_large=True


@dataclass(frozen=True)
class Proposal:
    parameter: str
    unit: str
    old: float
    new: float
    commanded: float
    measured: float
    error_percent: float          # (measured - commanded) / commanded * 100
    warnings: tuple[str, ...] = field(default=())
    gcode: str = ""               # preview only; never sent automatically


def _check(name: str, v: float) -> None:
    if not (math.isfinite(v) and v > 0):
        raise ValidationError(f"{name} must be a positive finite number, got {v!r}")


def scale_steps(old: float, commanded: float, measured: float, allow_large: bool = False) -> tuple[float, float, list[str]]:
    for n, v in (("old value", old), ("commanded", commanded), ("measured", measured)):
        _check(n, v)
    new = old * commanded / measured
    change = new / old - 1.0
    warns: list[str] = []
    if abs(change) > MAX_PLAUSIBLE_CHANGE and not allow_large:
        raise ValidationError(f"measured value implies a {change:+.0%} change; re-check the measurement (or confirm explicitly)")
    if abs(change) > 0.05:
        warns.append(f"large correction ({change:+.1%}); verify mechanics/measurement first")
    return new, (measured - commanded) / commanded * 100.0, warns


def axis_steps(axis: str, old_steps_per_mm: float, commanded_mm: float, measured_mm: float, allow_large: bool = False) -> Proposal:
    axis = axis.upper()
    if axis not in ("X", "Y", "Z"):
        raise ValidationError(f"unknown axis {axis}")
    new, err, w = scale_steps(old_steps_per_mm, commanded_mm, measured_mm, allow_large)
    return Proposal(f"{axis} steps/mm", "steps/mm", old_steps_per_mm, new, commanded_mm, measured_mm, err, tuple(w),
                    emit.word_line("M92", **{axis: new}))


def extruder_steps(old_e_steps: float, requested_mm: float, measured_extruded_mm: float, allow_large: bool = False) -> Proposal:
    """measured_extruded_mm = requested - (remaining distance from a mark on the filament)."""
    new, err, w = scale_steps(old_e_steps, requested_mm, measured_extruded_mm, allow_large)
    return Proposal("E steps/mm", "steps/mm", old_e_steps, new, requested_mm, measured_extruded_mm, err, tuple(w),
                    emit.word_line("M92", E=new))


def flow_percent(old_flow_percent: float, expected_wall_mm: float, measured_wall_mm: float, allow_large: bool = False) -> Proposal:
    new, err, w = scale_steps(old_flow_percent, expected_wall_mm, measured_wall_mm, allow_large)
    return Proposal("flow", "%", old_flow_percent, new, expected_wall_mm, measured_wall_mm, err, tuple(w),
                    emit.word_line("M221", S=new))


def line_area_mm2(width_mm: float, layer_height_mm: float) -> float:
    """Extrusion cross-section with rounded edges: (w-h)*h + pi*(h/2)^2 (same model as Slic3r/Orca)."""
    _check("line width", width_mm); _check("layer height", layer_height_mm)
    return (width_mm - layer_height_mm) * layer_height_mm + math.pi * (layer_height_mm / 2.0) ** 2


def volumetric_flow_mm3_s(speed_mm_s: float, width_mm: float, layer_height_mm: float) -> float:
    _check("speed", speed_mm_s)
    return speed_mm_s * line_area_mm2(width_mm, layer_height_mm)


def max_speed_mm_s(max_flow_mm3_s: float, width_mm: float, layer_height_mm: float) -> float:
    _check("max flow", max_flow_mm3_s)
    return max_flow_mm3_s / line_area_mm2(width_mm, layer_height_mm)
