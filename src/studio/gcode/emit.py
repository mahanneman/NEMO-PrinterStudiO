"""The ONLY place G-code text is generated for sending (number formatting, move lines).

Formatting rule: up to 5 decimals (0.01 micrometre in mm), trailing zeros stripped, no rounding
beyond that. Callers pass values already in the firmware's active unit.
"""
from __future__ import annotations

import math
from typing import Mapping, Optional

from ..errors import ValidationError

DECIMALS = 5


def fmt_number(v: float) -> str:
    if not math.isfinite(v):
        raise ValidationError(f"cannot emit non-finite number {v!r}")
    s = f"{v:.{DECIMALS}f}".rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


def move_line(words: Mapping[str, float], feed: Optional[float] = None, rapid: bool = False) -> str:
    """e.g. move_line({'X': 10, 'Y': 5.5}, 3000) -> 'G1 X10 Y5.5 F3000'."""
    if not words:
        raise ValidationError("move without axis words")
    parts = ["G0" if rapid else "G1"] + [f"{a.upper()}{fmt_number(v)}" for a, v in words.items()]
    if feed is not None:
        if feed <= 0:
            raise ValidationError("feedrate must be positive")
        parts.append(f"F{fmt_number(feed)}")
    return " ".join(parts)


def word_line(command: str, **words: Optional[float]) -> str:
    """e.g. word_line('M104', S=200) -> 'M104 S200'; None values are omitted."""
    return " ".join([command] + [f"{k}{fmt_number(v)}" for k, v in words.items() if v is not None])
