"""Filament length / volume / mass / cost. Units: mm, mm3, cm3, g, currency per kg, W, kWh.

Formulae
  volume_mm3 = pi * (d/2)^2 * length_mm            mass_g = volume_mm3 / 1000 * density_g_cm3
  net filament length = sum(positive E moves) - sum(retractions)   (re-primes after retractions
  must not be counted twice; verified against OrcaSlicer's own totals in tests)
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

from ..errors import ValidationError
from ..gcode.interpreter import Stats


def _pos(name: str, v: float) -> None:
    if not (math.isfinite(v) and v > 0):
        raise ValidationError(f"{name} must be a positive number, got {v!r}")


def filament_volume_mm3(length_mm: float, diameter_mm: float) -> float:
    if length_mm < 0 or not math.isfinite(length_mm):
        raise ValidationError("filament length must be >= 0")
    _pos("filament diameter", diameter_mm)
    return math.pi * (diameter_mm / 2.0) ** 2 * length_mm


def filament_mass_g(length_mm: float, diameter_mm: float, density_g_cm3: float) -> float:
    _pos("density", density_g_cm3)
    return filament_volume_mm3(length_mm, diameter_mm) / 1000.0 * density_g_cm3


def filament_length_for_mass_mm(mass_g: float, diameter_mm: float, density_g_cm3: float) -> float:
    if mass_g < 0 or not math.isfinite(mass_g):
        raise ValidationError("mass must be >= 0")
    _pos("density", density_g_cm3)
    _pos("filament diameter", diameter_mm)
    return mass_g / density_g_cm3 * 1000.0 / (math.pi * (diameter_mm / 2.0) ** 2)


def net_filament_mm(stats: Stats) -> float:
    return stats.filament_extruded_mm - stats.filament_retracted_mm


@dataclass(frozen=True)
class WeightEstimate:
    net_length_mm: float
    length_with_allowance_mm: float
    volume_cm3: float
    mass_g: float
    material_cost: float
    energy_cost: float
    total_cost: float


def estimate(net_length_mm: float, diameter_mm: float, density_g_cm3: float,
             price_per_kg: float = 0.0, waste_percent: float = 0.0, extra_purge_g: float = 0.0,
             print_time_s: Optional[float] = None, power_w: float = 0.0, price_per_kwh: float = 0.0) -> WeightEstimate:
    """Final weight = model filament * (1 + waste%) + purge. Waste covers skirt/prime/failed starts."""
    if waste_percent < 0 or extra_purge_g < 0 or price_per_kg < 0 or power_w < 0 or price_per_kwh < 0:
        raise ValidationError("allowances, prices and power must be >= 0")
    length = net_length_mm * (1.0 + waste_percent / 100.0)
    mass = filament_mass_g(length, diameter_mm, density_g_cm3) + extra_purge_g
    vol_cm3 = mass / density_g_cm3
    mat = mass / 1000.0 * price_per_kg
    energy = (power_w / 1000.0) * (print_time_s / 3600.0) * price_per_kwh if print_time_s else 0.0
    return WeightEstimate(net_length_mm, length, vol_cm3, mass, mat, energy, mat + energy)


def estimate_from_stats(stats: Stats, diameter_mm: float, density_g_cm3: float, **kw) -> WeightEstimate:
    return estimate(net_filament_mm(stats), diameter_mm, density_g_cm3, **kw)
