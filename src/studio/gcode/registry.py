"""Central Marlin command registry (Milestone 2 subset; extended with capability data in M3).

A command being listed here means "this application understands its semantics or at least
recognises it". Unlisted commands are NEVER dropped: they are preserved and reported as unknown.
Presence in the registry does not imply any particular firmware build supports the command.
"""
from __future__ import annotations

from typing import NamedTuple


class CommandInfo(NamedTuple):
    category: str
    description: str
    string_args: bool = False  # rest of line is free text, not G-code words


_C = CommandInfo
COMMANDS: dict[str, CommandInfo] = {
    "G0": _C("motion", "Rapid linear move"), "G1": _C("motion", "Linear move"),
    "G2": _C("motion", "Clockwise arc"), "G3": _C("motion", "Counter-clockwise arc"),
    "G4": _C("misc", "Dwell"), "G10": _C("extruder", "Firmware retract"),
    "G11": _C("extruder", "Firmware recover"), "G12": _C("misc", "Clean nozzle"),
    "G17": _C("modal", "XY plane select"), "G18": _C("modal", "ZX plane select"),
    "G19": _C("modal", "YZ plane select"), "G20": _C("modal", "Inch units"),
    "G21": _C("modal", "Millimetre units"), "G26": _C("calibration", "Mesh validation pattern"),
    "G28": _C("motion", "Home axes"), "G29": _C("calibration", "Bed levelling"),
    "G30": _C("calibration", "Single Z probe"), "G31": _C("calibration", "Dock sled"),
    "G32": _C("calibration", "Undock sled"), "G33": _C("calibration", "Delta calibration"),
    "G53": _C("modal", "Move in machine coordinates"), "G90": _C("modal", "Absolute positioning"),
    "G91": _C("modal", "Relative positioning"), "G92": _C("modal", "Set position"),
    "M0": _C("misc", "Unconditional stop"), "M1": _C("misc", "Unconditional stop"),
    "M17": _C("stepper", "Enable steppers"), "M18": _C("stepper", "Disable steppers"),
    "M20": _C("sd", "List SD card"), "M21": _C("sd", "Init SD card"), "M22": _C("sd", "Release SD card"),
    "M23": _C("sd", "Select SD file", True), "M24": _C("sd", "Start/resume SD print"),
    "M25": _C("sd", "Pause SD print"), "M27": _C("sd", "Report SD status"),
    "M28": _C("sd", "Start SD write", True), "M29": _C("sd", "Stop SD write"),
    "M30": _C("sd", "Delete SD file", True), "M32": _C("sd", "Select and start", True),
    "M73": _C("misc", "Print progress"), "M82": _C("modal", "E absolute"), "M83": _C("modal", "E relative"),
    "M84": _C("stepper", "Disable steppers"), "M92": _C("config", "Set steps per unit"),
    "M104": _C("thermal", "Set hotend temperature"), "M105": _C("thermal", "Report temperatures"),
    "M106": _C("thermal", "Fan on / speed"), "M107": _C("thermal", "Fan off"),
    "M109": _C("thermal", "Set hotend temperature and wait"), "M110": _C("comm", "Set line number"),
    "M112": _C("safety", "Emergency stop"), "M114": _C("report", "Report firmware position"),
    "M115": _C("report", "Firmware info / capabilities"), "M117": _C("misc", "LCD message", True),
    "M118": _C("misc", "Host echo", True), "M119": _C("report", "Endstop states"),
    "M140": _C("thermal", "Set bed temperature"), "M190": _C("thermal", "Set bed temperature and wait"),
    "M200": _C("config", "Filament diameter / volumetric"), "M201": _C("config", "Max acceleration"),
    "M203": _C("config", "Max feedrate"), "M204": _C("config", "Acceleration"),
    "M205": _C("config", "Advanced settings (jerk)"), "M206": _C("config", "Home offset"),
    "M207": _C("config", "Retract settings"), "M208": _C("config", "Recover settings"),
    "M209": _C("config", "Auto retract"), "M220": _C("config", "Feedrate percentage"),
    "M221": _C("config", "Flow percentage"), "M290": _C("config", "Babystep"),
    "M300": _C("misc", "Beep"), "M301": _C("config", "Hotend PID"), "M303": _C("calibration", "PID autotune"),
    "M304": _C("config", "Bed PID"), "M400": _C("sync", "Finish moves"), "M401": _C("calibration", "Deploy probe"),
    "M402": _C("calibration", "Stow probe"), "M413": _C("misc", "Power-loss recovery"),
    "M420": _C("calibration", "Bed levelling state"), "M500": _C("config", "Save settings to EEPROM"),
    "M501": _C("config", "Restore settings"), "M502": _C("config", "Factory reset settings"),
    "M503": _C("report", "Report settings"), "M504": _C("config", "Validate EEPROM"),
    "M524": _C("sd", "Abort SD print"), "M600": _C("misc", "Filament change"),
    "M851": _C("config", "Probe offset"), "M900": _C("config", "Linear advance"),
    "M999": _C("safety", "Restart after stop"),
}
for _t in range(0, 8):
    COMMANDS[f"T{_t}"] = _C("tool", "Select tool")

# Commands that change printer state permanently or are dangerous; the safety layer (M3) keys off this.
PERMANENT_OR_DANGEROUS = frozenset({"M500", "M502", "M504", "M112", "M999", "M206", "M92", "M851", "M301", "M304"})

STRING_ARG_COMMANDS = frozenset(k for k, v in COMMANDS.items() if v.string_args)


def is_known(command: str) -> bool:
    return command in COMMANDS
