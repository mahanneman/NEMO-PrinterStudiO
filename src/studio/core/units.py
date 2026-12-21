"""Unit handling. Internal canonical units: millimetres, radians, mm/min, degrees Celsius."""
from __future__ import annotations

import math
from enum import Enum

from ..constants import MM_PER_INCH
from ..errors import ValidationError


class LengthUnit(Enum):
    MM = "mm"
    INCH = "inch"


class AngleUnit(Enum):
    DEGREES = "deg"
    RADIANS = "rad"


def length_to_mm(value: float, unit: LengthUnit) -> float:
    """Convert a length in `unit` to millimetres."""
    if unit is LengthUnit.MM:
        return value
    if unit is LengthUnit.INCH:
        return value * MM_PER_INCH
    raise ValidationError(f"Unknown length unit: {unit!r}")


def length_from_mm(value_mm: float, unit: LengthUnit) -> float:
    """Convert millimetres to `unit`."""
    if unit is LengthUnit.MM:
        return value_mm
    if unit is LengthUnit.INCH:
        return value_mm / MM_PER_INCH
    raise ValidationError(f"Unknown length unit: {unit!r}")


def angle_to_rad(value: float, unit: AngleUnit) -> float:
    """Convert an angle in `unit` to radians. The unit is always explicit."""
    if unit is AngleUnit.RADIANS:
        return value
    if unit is AngleUnit.DEGREES:
        return math.radians(value)
    raise ValidationError(f"Unknown angle unit: {unit!r}")


def angle_from_rad(value_rad: float, unit: AngleUnit) -> float:
    if unit is AngleUnit.RADIANS:
        return value_rad
    if unit is AngleUnit.DEGREES:
        return math.degrees(value_rad)
    raise ValidationError(f"Unknown angle unit: {unit!r}")
