"""Printer profile: the single authoritative description of a machine. Pure data + validation."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from enum import Enum

from ..core.coords import AxisLimits
from ..errors import ProfileError
from ..gcode.interpreter import InterpreterConfig


class Kinematics(Enum):
    CARTESIAN = "cartesian"
    COREXY = "corexy"
    DELTA = "delta"


@dataclass
class PrinterProfile:
    name: str
    kinematics: Kinematics = Kinematics.CARTESIAN
    firmware: str = "marlin"
    baud_rate: int = 115200
    # Machine limits in mm (inclusive). For delta printers these describe the usable bounding box.
    axis_min: dict[str, float] = field(default_factory=lambda: {"X": 0.0, "Y": 0.0, "Z": 0.0})
    axis_max: dict[str, float] = field(default_factory=lambda: {"X": 220.0, "Y": 220.0, "Z": 250.0})
    home_position: dict[str, float] = field(default_factory=lambda: {"X": 0.0, "Y": 0.0, "Z": 0.0})
    steps_per_mm: dict[str, float] = field(default_factory=lambda: {"X": 80.0, "Y": 80.0, "Z": 400.0, "E": 93.0})
    max_hotend_temp: float = 275.0
    max_bed_temp: float = 120.0
    min_extrude_temp: float = 170.0
    notes: str = ""

    def validate(self) -> None:
        if not self.name.strip():
            raise ProfileError("profile name is empty")
        if self.firmware.lower() != "marlin":
            raise ProfileError("only Marlin firmware is supported")
        if self.baud_rate <= 0:
            raise ProfileError("baud rate must be positive")
        for a in ("X", "Y", "Z"):
            if a not in self.axis_min or a not in self.axis_max:
                raise ProfileError(f"axis {a} limits missing")
            if self.axis_min[a] >= self.axis_max[a]:
                raise ProfileError(f"axis {a}: minimum must be below maximum")
            h = self.home_position.get(a)
            if h is not None and not (self.axis_min[a] <= h <= self.axis_max[a]):
                raise ProfileError(f"axis {a}: home position {h} outside limits")
        for a, v in self.steps_per_mm.items():
            if not v > 0:
                raise ProfileError(f"steps/mm for {a} must be > 0")
        if not (0 < self.min_extrude_temp <= self.max_hotend_temp):
            raise ProfileError("temperature limits are inconsistent")

    # Derived views: other modules obtain these here instead of rebuilding them.
    def axis_limits(self) -> AxisLimits:
        return AxisLimits(dict(self.axis_min), dict(self.axis_max))

    def interpreter_config(self) -> InterpreterConfig:
        return InterpreterConfig(home_position=dict(self.home_position), limits=self.axis_limits(),
                                 min_extrude_temp=self.min_extrude_temp)

    def to_json(self) -> str:
        d = asdict(self)
        d["kinematics"] = self.kinematics.value
        return json.dumps(d, sort_keys=True)

    @classmethod
    def from_json(cls, text: str) -> "PrinterProfile":
        try:
            d = json.loads(text)
            d["kinematics"] = Kinematics(d.get("kinematics", "cartesian"))
            p = cls(**d)
        except (ValueError, TypeError, KeyError) as exc:
            raise ProfileError(f"invalid profile data: {exc}") from exc
        p.validate()
        return p
