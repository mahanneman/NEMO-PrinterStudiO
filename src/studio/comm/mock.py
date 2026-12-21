"""Simulated Marlin printer. Its motion state comes from the SHARED G-code interpreter, so the mock
can never disagree with the application about what a command means."""
from __future__ import annotations

import threading
from collections import deque
from typing import Optional

from ..gcode.interpreter import Interpreter, InterpreterConfig
from ..gcode.model import parse_line
from ..gcode.registry import COMMANDS
from .transport import Transport

CAPS = {"AUTOLEVEL": 1, "Z_PROBE": 1, "EEPROM": 1, "SDCARD": 0, "AUTOREPORT_TEMP": 1, "EMERGENCY_PARSER": 1, "ARCS": 1}


class MockMarlin(Transport):
    def __init__(self, config: Optional[InterpreterConfig] = None, ambient: float = 22.0):
        self.fw = Interpreter(config)
        self.hotend, self.bed, self.ambient = ambient, ambient, ambient
        self.halted = False
        self.received: list[str] = []
        self.silent_commands: set[str] = set()   # fault injection: never answer these
        self.error_commands: dict[str, str] = {}  # fault injection: answer with Error:<text> (then ok)
        self.endstops = {"x_min": False, "y_min": False, "z_min": False}
        self._out: deque[str] = deque()
        self._cv = threading.Condition()

    # -- Transport ------------------------------------------------------------------------
    def write_line(self, line: str) -> None:
        self.received.append(line.strip())
        for r in self._handle(line.strip()):
            self._emit(r)

    def read_line(self, timeout: float) -> Optional[str]:
        with self._cv:
            if not self._out:
                self._cv.wait(timeout)
            return self._out.popleft() if self._out else None

    def close(self) -> None:
        pass

    def _emit(self, line: str) -> None:
        with self._cv:
            self._out.append(line)
            self._cv.notify()

    # -- firmware behaviour ---------------------------------------------------------------
    def _handle(self, text: str) -> list[str]:
        ln = parse_line(text)
        cmd = ln.command
        if cmd == "M112":
            self.halted = True
            return ["Error:Printer halted. kill() called!", "!! Printer halted"]
        if self.halted:
            return []
        if cmd in self.silent_commands:
            return []
        out: list[str] = []
        if cmd in self.error_commands:
            out.append(f"Error:{self.error_commands[cmd]}")
        t = self.fw.state
        if cmd == "M105":
            self._ramp()
            out.append(f"ok T:{self.hotend:.2f} /{t.hotend_target or 0:.2f} B:{self.bed:.2f} /{t.bed_target or 0:.2f} @:0 B@:0")
            return out
        if cmd == "M114":
            out += [f"X:{t.logical('X'):.2f} Y:{t.logical('Y'):.2f} Z:{t.logical('Z'):.2f} E:{t.logical('E'):.2f} "
                    f"Count X:{int(t.machine['X'] * 80)} Y:{int(t.machine['Y'] * 80)} Z:{int(t.machine['Z'] * 400)}", "ok"]
            return out
        if cmd == "M115":
            out.append("FIRMWARE_NAME:Marlin 2.1.2.5 (Mock) SOURCE_CODE_URL:github.com/MarlinFirmware/Marlin "
                       "PROTOCOL_VERSION:1.0 MACHINE_TYPE:MockPrinter EXTRUDER_COUNT:1")
            out += [f"Cap:{k}:{v}" for k, v in CAPS.items()]
            out.append("ok")
            return out
        if cmd == "M119":
            out.append("Reporting endstop status")
            out += [f"{n}: {'TRIGGERED' if v else 'open'}" for n, v in self.endstops.items()]
            out.append("ok")
            return out
        self.fw.step(ln)
        if cmd in ("M109",):
            self.hotend = t.hotend_target if t.hotend_target is not None else self.hotend
        if cmd in ("M190",):
            self.bed = t.bed_target if t.bed_target is not None else self.bed
        if cmd == "M999":
            self.halted = False
        if cmd is not None and cmd not in COMMANDS:
            out.append(f'echo:Unknown command: "{cmd}"')
        out.append("ok")
        return out

    def _ramp(self) -> None:
        t = self.fw.state
        self.hotend += ((t.hotend_target or self.ambient) - self.hotend) * 0.5
        self.bed += ((t.bed_target or self.ambient) - self.bed) * 0.5
