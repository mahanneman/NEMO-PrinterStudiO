"""Printer session: ONE command queue, ONE worker, ONE place response handling happens.

State vocabulary kept strictly separate:
  commanded_position : what we have queued (from the shared interpreter) - an intention
  firmware_position  : last M114 reply - firmware's own estimate, NOT a physical measurement
  measured_position  : always None; only an external measurement can provide it
  last_acked         : last command the firmware answered 'ok' to
"""
from __future__ import annotations

import copy
import logging
import queue
import threading
import time
from concurrent.futures import Future
from dataclasses import dataclass, field
from typing import Optional

from ..errors import StudioError
from ..gcode.interpreter import Interpreter
from ..gcode.model import parse_line
from ..profiles.model import PrinterProfile
from . import protocol
from .capabilities import CapabilityRegistry
from .protocol import Kind
from .safety import SafetyError, SafetyPolicy
from .transport import Transport, TransportError

log = logging.getLogger("studio.comm")
LONG_COMMANDS = {"G28": 300.0, "G29": 600.0, "M109": 600.0, "M190": 600.0, "M303": 900.0, "G33": 600.0}
DEFAULT_TIMEOUT_S = 10.0


class CommError(StudioError):
    pass


@dataclass
class CommandResult:
    command: str
    sent: bool = False
    acked: bool = False
    responses: list[str] = field(default_factory=list)
    error: Optional[str] = None


@dataclass
class PrinterState:
    connected: bool = False
    halted: bool = False
    commanded_position: dict[str, float] = field(default_factory=dict)
    firmware_position: Optional[dict[str, float]] = None
    firmware_position_time: Optional[float] = None
    measured_position: None = None   # deliberately never populated by the session
    temperatures: dict[str, protocol.Temperature] = field(default_factory=dict)
    endstops: dict[str, bool] = field(default_factory=dict)
    last_acked: Optional[str] = None
    homed: frozenset = frozenset()


class PrinterSession:
    def __init__(self, profile: PrinterProfile, transport: Transport, allow_unhomed_motion: bool = False):
        profile.validate()
        self.profile, self.transport = profile, transport
        self.caps = CapabilityRegistry()
        self.policy = SafetyPolicy(profile, self.caps, allow_unhomed_motion)
        self._commanded = Interpreter(profile.interpreter_config())
        self._q: "queue.Queue[tuple[str, CommandResult, Future, float] | None]" = queue.Queue()
        self._lock = threading.RLock()       # guards state + commanded interpreter
        self._write_lock = threading.Lock()  # serialises transport writes (incl. emergency stop)
        self._state = PrinterState()
        self._running = False
        self._thread: Optional[threading.Thread] = None

    # -- lifecycle ----------------------------------------------------------------------
    def connect(self, boot_quiet_s: float = 0.0, retries: int = 3, m115_timeout_s: float = 6.0) -> protocol.FirmwareInfo:
        """Opening a serial port resets many boards (DTR): wait until the board is quiet, then ask M115, retrying."""
        if boot_quiet_s > 0:
            quiet_since = time.monotonic()
            while time.monotonic() - quiet_since < boot_quiet_s:
                if self.transport.read_line(0.1):
                    quiet_since = time.monotonic()
        self._running = True
        self._thread = threading.Thread(target=self._worker, name="printer-worker", daemon=True)
        self._thread.start()
        with self._lock:
            self._state.connected = True
        res = CommandResult("M115")
        for attempt in range(max(1, retries)):
            try:
                res = self.submit("M115", timeout=m115_timeout_s).result(timeout=m115_timeout_s + 5)
                break
            except CommError as exc:
                log.warning("M115 attempt %d failed: %s", attempt + 1, exc)
        info = self.caps.info
        if info is None or not info.is_marlin:
            self.close()
            raise CommError(f"device did not identify as Marlin (got: {res.responses[:2]})")
        return info

    def close(self) -> None:
        self._running = False
        self._q.put(None)
        if self._thread:
            self._thread.join(timeout=3)
        self.transport.close()
        with self._lock:
            self._state.connected = False

    @property
    def state(self) -> PrinterState:
        with self._lock:
            st = copy.copy(self._state)
            st.commanded_position = {a: self._commanded.state.logical(a) for a in ("X", "Y", "Z", "E")}
            st.homed = frozenset(self._commanded.state.homed)
            return st

    @property
    def commanded(self) -> Interpreter:
        """Read-only use: modal state for building commands (ManualControl)."""
        return self._commanded

    # -- submission ---------------------------------------------------------------------
    def submit(self, command: str, confirmed: bool = False, timeout: Optional[float] = None) -> "Future[CommandResult]":
        line = parse_line(command.strip(), "")
        with self._lock:
            if not self._state.connected:
                raise CommError("not connected")
            if self._state.halted and line.command != "M999":
                raise SafetyError("printer is halted (M112); send M999 to restart after resolving the cause")
            self.policy.check(line, self._commanded, confirmed)   # raises SafetyError
            self._commanded.step(line)                            # queue-order commanded state
            fut: Future = Future()
            res = CommandResult(command.strip())
            self._q.put((command.strip(), res, fut, timeout or LONG_COMMANDS.get(line.command or "", DEFAULT_TIMEOUT_S)))
        return fut

    def emergency_stop(self) -> None:
        """Bypass the queue: write M112 immediately, cancel everything pending."""
        with self._write_lock:
            try:
                self.transport.write_line("M112")
            except TransportError as exc:
                log.error("emergency stop write failed: %s", exc)
        with self._lock:
            self._state.halted = True
            self._commanded.state.homed.clear()
        self._drain_queue("emergency stop")

    def _drain_queue(self, why: str) -> None:
        while True:
            try:
                item = self._q.get_nowait()
            except queue.Empty:
                return
            if item is not None:
                item[2].set_exception(CommError(f"cancelled: {why}"))

    # -- worker -------------------------------------------------------------------------
    def _worker(self) -> None:
        while self._running:
            try:
                item = self._q.get(timeout=0.05)
            except queue.Empty:
                self._read_unsolicited()
                continue
            if item is None:
                break
            cmd, res, fut, timeout = item
            try:
                self._execute(cmd, res, timeout)
                fut.set_result(res)
            except Exception as exc:  # report to the waiting caller, keep worker alive
                res.error = res.error or str(exc)
                fut.set_exception(exc if isinstance(exc, StudioError) else CommError(str(exc)))

    def _read_unsolicited(self) -> None:
        try:
            line = self.transport.read_line(0.01)
        except TransportError:
            return
        if line:
            self._ingest(line, None)

    def _execute(self, cmd: str, res: CommandResult, timeout: float) -> None:
        with self._write_lock:
            self.transport.write_line(cmd)
        res.sent = True
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            line = self.transport.read_line(0.05)
            if line is None:
                continue
            res.responses.append(line)
            r = protocol.classify(line)
            if r.kind is Kind.BUSY:
                deadline = time.monotonic() + timeout  # firmware is alive and working
            elif r.kind is Kind.HALT:
                with self._lock:
                    self._state.halted = True
                    self._commanded.state.homed.clear()
                self._drain_queue("printer halted")
                res.error = r.text
                raise CommError(f"printer halted: {r.text}")
            elif r.kind is Kind.ERROR:
                res.error = r.text
            elif r.kind is Kind.OK:
                res.acked = True
                self._ingest("\n".join(res.responses), cmd)
                with self._lock:
                    self._state.last_acked = cmd
                return
        raise CommError(f"timeout after {timeout:g}s waiting for ok to {cmd!r}")

    def _ingest(self, text: str, cmd: Optional[str]) -> None:
        """The single place firmware replies update application state."""
        verb = parse_line(cmd, "").command if cmd else None
        with self._lock:
            temps = protocol.parse_temperatures(text) if ("T:" in text or "T0:" in text) else {}
            if temps:
                self._state.temperatures.update(temps)
            if verb == "M114":
                pos = protocol.parse_position(text)
                if pos:
                    self._state.firmware_position, self._state.firmware_position_time = pos, time.time()
            elif verb == "M115":
                self.caps.update(protocol.parse_m115(text))
            elif verb == "M119":
                self._state.endstops = protocol.parse_endstops(text)
