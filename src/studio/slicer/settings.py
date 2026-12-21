"""Everyday slicing settings -> Orca profile keys (the ONLY mapping; verified against OrcaSlicer 2.5.4).

Orca stores process keys as scalar strings, filament/machine per-extruder keys as 1-element lists.
"""
from __future__ import annotations

from dataclasses import dataclass, fields
from typing import Optional

from ..errors import ValidationError

# Infill patterns available in OrcaSlicer 2.5.4 (sparse_infill_pattern enum values).
INFILL_PATTERNS = (
    "gyroid", "grid", "cubic", "adaptivecubic", "honeycomb", "zig-zag", "rectilinear", "line", "triangles",
    "quartercubic", "supportcubic", "lightning", "3dhoneycomb", "crosshatch", "tpmsd", "tpmsfk",
    "concentric", "hilbertcurve", "archimedeanchords", "octagramspiral", "alignedrectilinear",
    "crosszag", "lockedzag")

_PROCESS = {"layer_height": "layer_height", "wall_count": "wall_loops", "top_layers": "top_shell_layers",
            "bottom_layers": "bottom_shell_layers", "infill_pattern": "sparse_infill_pattern",
            "infill_angle": "infill_direction", "outer_wall_speed": "outer_wall_speed",
            "inner_wall_speed": "inner_wall_speed", "infill_speed": "sparse_infill_speed",
            "travel_speed": "travel_speed", "acceleration": "default_acceleration"}
_FILAMENT = {"nozzle_temp": "nozzle_temperature", "first_layer_nozzle_temp": "nozzle_temperature_initial_layer",
             "bed_temp": "hot_plate_temp", "flow_ratio": "filament_flow_ratio", "density": "filament_density",
             "diameter": "filament_diameter", "cost_per_kg": "filament_cost"}
_MACHINE = {"retraction_length": "retraction_length", "retraction_speed": "retraction_speed"}


@dataclass
class SlicingSettings:
    """None = keep the base profile's value."""
    layer_height: Optional[float] = None
    wall_count: Optional[int] = None
    top_layers: Optional[int] = None
    bottom_layers: Optional[int] = None
    infill_density_percent: Optional[float] = None
    infill_pattern: Optional[str] = None
    infill_angle: Optional[float] = None
    outer_wall_speed: Optional[float] = None
    inner_wall_speed: Optional[float] = None
    infill_speed: Optional[float] = None
    travel_speed: Optional[float] = None
    acceleration: Optional[float] = None
    nozzle_temp: Optional[float] = None
    first_layer_nozzle_temp: Optional[float] = None
    bed_temp: Optional[float] = None
    flow_ratio: Optional[float] = None
    density: Optional[float] = None
    diameter: Optional[float] = None
    cost_per_kg: Optional[float] = None
    retraction_length: Optional[float] = None
    retraction_speed: Optional[float] = None

    def validate(self) -> None:
        def rng(name: str, lo: float, hi: float) -> None:
            v = getattr(self, name)
            if v is not None and not (lo <= v <= hi):
                raise ValidationError(f"{name} must be within {lo:g}..{hi:g}, got {v:g}")
        rng("layer_height", 0.04, 1.2); rng("wall_count", 1, 20); rng("top_layers", 0, 100); rng("bottom_layers", 0, 100)
        rng("infill_density_percent", 0, 100); rng("infill_angle", -360, 360); rng("flow_ratio", 0.5, 1.5)
        rng("nozzle_temp", 150, 400); rng("first_layer_nozzle_temp", 150, 400); rng("bed_temp", 0, 150)
        rng("retraction_length", 0, 20); rng("diameter", 1.0, 3.5); rng("density", 0.5, 3.0)
        for n in ("outer_wall_speed", "inner_wall_speed", "infill_speed", "travel_speed", "acceleration", "retraction_speed"):
            rng(n, 1, 100000)
        if self.infill_pattern is not None and self.infill_pattern not in INFILL_PATTERNS:
            raise ValidationError(f"unknown infill pattern {self.infill_pattern!r}")

    @staticmethod
    def _fmt(v) -> str:
        return f"{v:g}" if isinstance(v, float) else str(v)

    def process_overrides(self) -> dict:
        self.validate()
        out = {k: self._fmt(getattr(self, a)) for a, k in _PROCESS.items() if getattr(self, a) is not None}
        if self.infill_density_percent is not None:
            out["sparse_infill_density"] = f"{self.infill_density_percent:g}%"
        return out

    def filament_overrides(self) -> dict:
        self.validate()
        return {k: [self._fmt(getattr(self, a))] for a, k in _FILAMENT.items() if getattr(self, a) is not None}

    def machine_overrides(self) -> dict:
        self.validate()
        return {k: [self._fmt(getattr(self, a))] for a, k in _MACHINE.items() if getattr(self, a) is not None}
