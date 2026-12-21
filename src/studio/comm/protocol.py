"""Marlin response parsing (single implementation). Pure functions; no I/O."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

_TEMP = re.compile(r"(?<![A-Za-z@])(T\d?|B):\s*(-?\d+(?:\.\d+)?)(?:\s*/\s*(-?\d+(?:\.\d+)?))?")
_POS_AXIS = re.compile(r"\b([XYZE]):\s*(-?\d+(?:\.\d+)?)")
_ENDSTOP = re.compile(r"^\s*(\w+_(?:min|max)|z_probe|filament)\s*:\s*(open|TRIGGERED)\s*$", re.I | re.M)


class Kind(Enum):
    OK = "ok"
    ERROR = "error"
    HALT = "halt"
    RESEND = "resend"
    BUSY = "busy"
    INFO = "info"


@dataclass(frozen=True)
class Response:
    kind: Kind
    text: str
    number: Optional[int] = None


def classify(line: str) -> Response:
    t = line.strip()
    low = t.lower()
    if low.startswith("ok"):
        return Response(Kind.OK, t)
    if t.startswith("!!") or "printer halted" in low or "kill() called" in low:
        return Response(Kind.HALT, t)
    if low.startswith("error"):
        return Response(Kind.ERROR, t)
    m = re.match(r"(?:resend|rs):?\s*(\d+)", low)
    if m:
        return Response(Kind.RESEND, t, int(m.group(1)))
    if "busy:" in low:
        return Response(Kind.BUSY, t)
    return Response(Kind.INFO, t)


@dataclass(frozen=True)
class Temperature:
    actual: float
    target: Optional[float]


def parse_temperatures(text: str) -> dict[str, Temperature]:
    """Keys 'T'/'T0'.. for hotends and 'B' for bed. Values as reported by firmware sensors."""
    out: dict[str, Temperature] = {}
    for name, act, tgt in _TEMP.findall(text):
        out[name] = Temperature(float(act), float(tgt) if tgt else None)
    return out


def parse_position(text: str) -> Optional[dict[str, float]]:
    """M114 -> firmware's *estimate* of position (logical coords). Not a physical measurement."""
    head = text.split("Count")[0]
    found = {a: float(v) for a, v in _POS_AXIS.findall(head)}
    return found if {"X", "Y", "Z"} <= found.keys() else None


def parse_endstops(text: str) -> dict[str, bool]:
    """True = triggered."""
    return {n.lower(): s.upper() == "TRIGGERED" for n, s in _ENDSTOP.findall(text)}


@dataclass
class FirmwareInfo:
    name: str = ""
    version_text: str = ""
    machine_type: str = ""
    capabilities: dict[str, bool] = field(default_factory=dict)

    @property
    def is_marlin(self) -> bool:
        return "marlin" in self.name.lower()


def parse_m115(text: str) -> FirmwareInfo:
    info = FirmwareInfo()
    m = re.search(r"FIRMWARE_NAME:(.+?)(?=\s+[A-Z_]+:|$)", text, re.M)
    if m:
        info.version_text = m.group(1).strip()
        info.name = info.version_text
    m = re.search(r"MACHINE_TYPE:(.+?)(?=\s+[A-Z_]+:|$)", text, re.M)
    if m:
        info.machine_type = m.group(1).strip()
    for name, val in re.findall(r"^\s*Cap:([A-Z0-9_]+):([01])", text, re.M):
        info.capabilities[name] = val == "1"
    return info
