"""Typical filament densities (g/cm3). Spool-specific values vary +/-5%: users may override."""
from __future__ import annotations

DENSITY_G_CM3: dict[str, float] = {
    "PLA": 1.24, "PLA+": 1.24, "PETG": 1.27, "ABS": 1.04, "ASA": 1.07, "TPU": 1.21,
    "PA (Nylon)": 1.14, "PC": 1.20, "PVA": 1.23, "HIPS": 1.04, "PP": 0.90,
    "PLA-CF": 1.30, "PETG-CF": 1.30, "PA-CF": 1.20, "Wood PLA": 1.15,
}
DEFAULT_DIAMETER_MM = 1.75
