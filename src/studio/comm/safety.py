"""Pre-send safety policy. Every command, from every module, passes through check()."""
from __future__ import annotations

import copy
from dataclasses import dataclass

from ..constants import LINEAR_AXES
from ..errors import StudioError
from ..gcode.interpreter import Interpreter, Severity
from ..gcode.model import GCodeLine
from ..gcode.registry import PERMANENT_OR_DANGEROUS, is_known
from ..profiles.model import PrinterProfile
from .capabilities import CapabilityRegistry

_MOTION = ("G0", "G1", "G2", "G3")
ALWAYS_ALLOWED = frozenset({"M112"})  # emergency stop must never be blocked


class SafetyError(StudioError):
    """Command refused before reaching the printer."""


@dataclass
class SafetyPolicy:
    profile: PrinterProfile
    caps: CapabilityRegistry
    allow_unhomed_motion: bool = False

    def check(self, line: GCodeLine, commanded: Interpreter, confirmed: bool = False) -> None:
        cmd = line.command
        if cmd in ALWAYS_ALLOWED:
            return
        if cmd is None:
            raise SafetyError("empty or comment-only line is not a command")
        if line.warnings:
            raise SafetyError(f"malformed command: {'; '.join(line.warnings)}")
        if not is_known(cmd) and not confirmed:
            raise SafetyError(f"{cmd} is not in the command registry; confirmation required")
        if cmd in PERMANENT_OR_DANGEROUS and not confirmed:
            raise SafetyError(f"{cmd} changes firmware state/settings permanently or is dangerous; explicit confirmation required")
        if self.caps.supports(cmd) is False:
            raise SafetyError(f"{cmd} is not supported by this firmware build (M115 capability missing)")
        p = self.profile
        if cmd in ("M104", "M109", "M140", "M190"):
            s = line.get("S") if line.get("S") is not None else line.get("R")
            if s is not None:
                limit = p.max_hotend_temp if cmd in ("M104", "M109") else p.max_bed_temp
                if s < 0 or s > limit:
                    raise SafetyError(f"{cmd} S{s:g} outside 0..{limit:g} C")
        if cmd in _MOTION:
            axes = [a for a in LINEAR_AXES if line.has(a)]
            missing = [a for a in axes if a not in commanded.state.homed]
            if missing and not self.allow_unhomed_motion:
                raise SafetyError(f"axes {''.join(missing)} not homed")
            trial = copy.deepcopy(commanded)
            before = len(trial.diagnostics)
            trial.step(line)
            bad = [d for d in trial.diagnostics[before:] if d.severity is Severity.ERROR]
            if bad:
                raise SafetyError("; ".join(d.message for d in bad))
