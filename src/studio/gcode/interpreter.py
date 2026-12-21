"""The ONE G-code interpreter. Preview, validation, statistics and analysis all consume its output.

Assumptions (Marlin 2.x semantics, documented here once):
  * G-code coordinates are Cartesian "logical" coordinates. CoreXY/Delta kinematics are handled by
    the firmware; this interpreter never applies kinematic transforms.
  * G90/G91 set relative mode for X, Y, Z *and* E; M82/M83 afterwards override E only (order matters).
  * G20 scales X/Y/Z/E (E too when volumetric mode is off) and I/J/R/F. Internal units are mm.
  * G92 changes the logical<->machine offset without motion. G28 resets the offset of homed axes
    and places them at the profile's home position.
  * Moves are stored in MACHINE coordinates (offset removed) so G92 never distorts geometry.
  * Commanded positions are not measured positions; nothing here claims physical accuracy.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Iterator, Mapping, Optional

from ..constants import ALL_AXES, DEFAULT_MIN_EXTRUDE_TEMP_C, LINEAR_AXES
from ..core import coords, motion
from ..core.units import LengthUnit, length_to_mm
from ..errors import CoordinateError
from .model import GCodeDocument, GCodeLine
from .registry import is_known


class Severity(Enum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


@dataclass(frozen=True)
class Diagnostic:
    severity: Severity
    code: str
    line_index: int
    message: str


@dataclass(frozen=True)
class InterpreterConfig:
    home_position: Mapping[str, float] = field(default_factory=lambda: {"X": 0.0, "Y": 0.0, "Z": 0.0})
    limits: Optional[coords.AxisLimits] = None
    min_extrude_temp: float = DEFAULT_MIN_EXTRUDE_TEMP_C
    arc_chord_tol: float = 0.01
    max_diagnostics_per_code: int = 200


@dataclass(frozen=True, slots=True)
class Move:
    line_index: int
    command: str                       # G0, G1, G2, G3
    start: motion.Vec3                 # machine mm
    end: motion.Vec3
    e_delta: float                     # filament mm (signed); 0 if no E word
    feed_mm_min: float                 # 0.0 when no F has been seen yet
    arc: Optional[motion.Arc] = None

    @property
    def length(self) -> float:
        return self.arc.length if self.arc else motion.distance(self.start, self.end)

    @property
    def is_extruding(self) -> bool:
        return self.e_delta > 0.0

    def polyline(self, chord_tol: float = 0.01) -> list[motion.Vec3]:
        return self.arc.points(chord_tol) if self.arc else [self.start, self.end]


@dataclass
class ModalState:
    machine: dict[str, float] = field(default_factory=lambda: {a: 0.0 for a in ALL_AXES})
    offset: dict[str, float] = field(default_factory=lambda: {a: 0.0 for a in ALL_AXES})  # logical = machine + offset
    relative: dict[str, bool] = field(default_factory=lambda: {a: False for a in ALL_AXES})
    unit: LengthUnit = LengthUnit.MM
    plane: str = "G17"
    feed_mm_min: float = 0.0
    homed: set[str] = field(default_factory=set)
    hotend_target: Optional[float] = None
    bed_target: Optional[float] = None

    def logical(self, axis: str) -> float:
        return coords.machine_to_logical(self.machine[axis], self.offset[axis])


@dataclass
class Stats:
    move_count: int = 0
    print_length_mm: float = 0.0     # path length of extruding moves
    travel_length_mm: float = 0.0
    filament_extruded_mm: float = 0.0  # sum of positive E deltas
    filament_retracted_mm: float = 0.0
    naive_time_s: float = 0.0        # length / feed, no acceleration model: a lower bound only
    bbox_min: Optional[list[float]] = None
    bbox_max: Optional[list[float]] = None

    def _grow(self, pts: list[motion.Vec3]) -> None:
        for p in pts:
            if self.bbox_min is None:
                self.bbox_min, self.bbox_max = list(p), list(p)
                continue
            for i in range(3):
                self.bbox_min[i] = min(self.bbox_min[i], p[i])
                self.bbox_max[i] = max(self.bbox_max[i], p[i])


@dataclass
class InterpretationResult:
    moves: list[Move]
    diagnostics: list[Diagnostic]
    final_state: ModalState
    stats: Stats
    unknown_commands: dict[str, int]


class Interpreter:
    def __init__(self, config: Optional[InterpreterConfig] = None):
        self.config = config or InterpreterConfig()
        self.state = ModalState()
        self.stats = Stats()
        self.diagnostics: list[Diagnostic] = []
        self.unknown: dict[str, int] = {}
        self._code_counts: dict[str, int] = {}
        self._warned_once: set[str] = set()

    # -- helpers -------------------------------------------------------------------------
    def _diag(self, sev: Severity, code: str, line: GCodeLine, msg: str) -> None:
        n = self._code_counts.get(code, 0) + 1
        self._code_counts[code] = n
        if n <= self.config.max_diagnostics_per_code:
            self.diagnostics.append(Diagnostic(sev, code, line.index, msg))
        elif n == self.config.max_diagnostics_per_code + 1:
            self.diagnostics.append(Diagnostic(Severity.INFO, code, line.index, "further diagnostics of this kind suppressed"))

    def _mm(self, value: float) -> float:
        return length_to_mm(value, self.state.unit)

    def _target(self, line: GCodeLine, axis: str) -> Optional[float]:
        """Logical target (mm) for `axis` from this line's words, or None if the axis is absent."""
        v = line.get(axis)
        if v is None:
            return None
        return coords.resolve_axis_target(self.state.logical(axis), self._mm(v), self.state.relative[axis])

    # -- main entry ----------------------------------------------------------------------
    def step(self, line: GCodeLine) -> Optional[Move]:
        cmd = line.command
        for w in line.warnings:
            self._diag(Severity.WARNING, "PARSE", line, w)
        if cmd is None:
            return None
        if not is_known(cmd):
            if cmd not in self.unknown:
                self._diag(Severity.INFO, "UNKNOWN_COMMAND", line, f"{cmd} is not in the command registry (preserved unchanged)")
            self.unknown[cmd] = self.unknown.get(cmd, 0) + 1
            return None
        st = self.state
        if cmd in ("G0", "G1", "G2", "G3"):
            return self._motion(line, cmd)
        if cmd == "G20":
            st.unit = LengthUnit.INCH
        elif cmd == "G21":
            st.unit = LengthUnit.MM
        elif cmd in ("G17", "G18", "G19"):
            st.plane = cmd
        elif cmd == "G90":
            st.relative = {a: False for a in ALL_AXES}
        elif cmd == "G91":
            st.relative = {a: True for a in ALL_AXES}
        elif cmd == "M82":
            st.relative["E"] = False
        elif cmd == "M83":
            st.relative["E"] = True
        elif cmd == "G92":
            for a in ALL_AXES:
                v = line.get(a)
                if v is not None:
                    st.offset[a] = coords.offset_after_set_position(st.machine[a], self._mm(v))
        elif cmd == "G28":
            self._home(line)
        elif cmd in ("M104", "M109"):
            s = line.get("S")
            if s is None and cmd == "M109":
                s = line.get("R")
            if s is not None:
                st.hotend_target = s
        elif cmd in ("M140", "M190"):
            s = line.get("S")
            if s is None and cmd == "M190":
                s = line.get("R")
            if s is not None:
                st.bed_target = s
        return None

    def _home(self, line: GCodeLine) -> None:
        axes = [a for a in LINEAR_AXES if line.has(a)] or list(LINEAR_AXES)
        for a in axes:
            self.state.machine[a] = float(self.config.home_position.get(a, 0.0))
            self.state.offset[a] = 0.0
            self.state.homed.add(a)

    def _motion(self, line: GCodeLine, cmd: str) -> Optional[Move]:
        st, cfg = self.state, self.config
        f = line.get("F")
        if f is not None:
            if f < 0:
                self._diag(Severity.ERROR, "NEGATIVE_FEED", line, f"negative feedrate F{f:g}")
            else:
                st.feed_mm_min = self._mm(f)
        start_m = {a: st.machine[a] for a in ALL_AXES}
        tgt_l = {a: self._target(line, a) for a in ALL_AXES}
        if not any(v is not None for v in tgt_l.values()):
            if cmd in ("G2", "G3"):
                self._diag(Severity.WARNING, "ARC_NO_TARGET", line, f"{cmd} without axis words")
            return None
        if not st.homed and "MOVE_BEFORE_HOMING" not in self._warned_once and any(tgt_l[a] is not None for a in LINEAR_AXES):
            self._warned_once.add("MOVE_BEFORE_HOMING")
            self._diag(Severity.WARNING, "MOVE_BEFORE_HOMING", line,
                       "motion before any G28; positions are relative to an unknown origin")
        end_m = dict(start_m)
        for a, v in tgt_l.items():
            if v is not None:
                end_m[a] = coords.logical_to_machine(v, st.offset[a])
        s3 = (start_m["X"], start_m["Y"], start_m["Z"])
        e3 = (end_m["X"], end_m["Y"], end_m["Z"])
        e_delta = end_m["E"] - start_m["E"]
        arc = None
        if cmd in ("G2", "G3"):
            arc = self._arc(line, cmd, s3, e3)
            if arc is None:
                cmd_out = "G1"  # fallback linear move (diagnostic already emitted)
            else:
                cmd_out = cmd
        else:
            cmd_out = cmd
        if e_delta > 0 and st.hotend_target is not None and st.hotend_target < cfg.min_extrude_temp \
                and "COLD_EXTRUSION" not in self._warned_once:
            self._warned_once.add("COLD_EXTRUSION")
            self._diag(Severity.WARNING, "COLD_EXTRUSION", line,
                       f"extrusion with hotend target {st.hotend_target:g} C < {cfg.min_extrude_temp:g} C")
        move = Move(line.index, cmd_out, s3, e3, e_delta, st.feed_mm_min, arc)
        for a in ALL_AXES:
            st.machine[a] = end_m[a]
        self._account(move, line)
        return move

    def _arc(self, line: GCodeLine, cmd: str, s3, e3) -> Optional[motion.Arc]:
        if self.state.plane != "G17":
            self._diag(Severity.WARNING, "ARC_PLANE", line, f"{cmd} in plane {self.state.plane} is unsupported; treated as linear")
            return None
        cw = cmd == "G2"
        try:
            r = line.get("R")
            if r is not None:
                return motion.arc_from_radius(s3, e3, self._mm(r), cw)
            i, j = line.get("I"), line.get("J")
            if i is None and j is None:
                raise CoordinateError(f"{cmd} needs I/J or R")
            return motion.arc_from_center_offsets(s3, e3, self._mm(i or 0.0), self._mm(j or 0.0), cw)
        except CoordinateError as exc:
            self._diag(Severity.ERROR, "ARC_INVALID", line, str(exc))
            return None

    def _account(self, mv: Move, line: GCodeLine) -> None:
        s, cfg = self.stats, self.config
        s.move_count += 1
        length = mv.length
        if mv.e_delta > 0:
            s.filament_extruded_mm += mv.e_delta
            if length > 0:
                s.print_length_mm += length
        elif mv.e_delta < 0:
            s.filament_retracted_mm += -mv.e_delta
        if mv.e_delta <= 0:
            s.travel_length_mm += length
        if mv.feed_mm_min > 0:
            s.naive_time_s += length / (mv.feed_mm_min / 60.0)
        pts = mv.polyline(cfg.arc_chord_tol)
        s._grow(pts)
        if cfg.limits is not None:
            for p in pts:
                v = cfg.limits.violations({"X": p[0], "Y": p[1], "Z": p[2]})
                if v:
                    self._diag(Severity.ERROR, "LIMIT_EXCEEDED", line, "; ".join(v))
                    break


def iter_moves(doc: GCodeDocument, config: Optional[InterpreterConfig] = None) -> Iterator[Move]:
    """Streaming interpretation for very large files (diagnostics are discarded)."""
    it = Interpreter(config)
    for line in doc:
        mv = it.step(line)
        if mv is not None:
            yield mv


def interpret(doc: GCodeDocument, config: Optional[InterpreterConfig] = None, keep_moves: bool = True) -> InterpretationResult:
    it = Interpreter(config)
    moves: list[Move] = []
    for line in doc:
        mv = it.step(line)
        if mv is not None and keep_moves:
            moves.append(mv)
    return InterpretationResult(moves, it.diagnostics, it.state, it.stats, it.unknown)
