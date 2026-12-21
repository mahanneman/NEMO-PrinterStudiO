"""Automated guards for the single-source-of-truth rules (spec sections 2.1-2.3, 10)."""
import re
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "studio"
def py(): return [p for p in SRC.rglob("*.py")]
def text(p): return re.sub(r"#.*|\"\"\"[\s\S]*?\"\"\"", "", p.read_text(encoding="utf-8"))  # strip comments/docstrings

def test_inch_factor_defined_once():
    offenders = [p.name for p in py() if "25.4" in text(p) and p.name != "constants.py"]
    assert offenders == []

def test_trig_conversions_only_in_core():
    allowed = {"coords.py", "motion.py", "units.py"}
    offenders = [p.name for p in py() if re.search(r"math\.(atan2|radians|degrees)", text(p)) and p.name not in allowed]
    assert offenders == []

def test_gcode_word_parsing_only_in_model():
    # model.py parses G-code; protocol.py parses firmware replies; ports.py parses Windows PnP ids; orca.py parses Orca footer comments (different grammars).
    offenders = [p.name for p in py() if "re.compile" in text(p) and p.name not in {"model.py", "protocol.py", "ports.py", "orca.py"}]
    assert offenders == [], "G-code must be parsed only by gcode/model.py, replies only by comm/protocol.py"

def test_gui_and_serial_imports_are_confined():
    for p in py():
        src = p.read_text(encoding="utf-8")
        in_gui = "gui" in p.relative_to(SRC).parts
        if not in_gui:   # (the __main__ entry point is the one allowed bridge into gui)
            # Qt is confined to studio/gui; engineering packages stay GUI-free and headless-testable
            assert not re.search(r"^\s*(import|from)\s+(PySide6|PyQt\d?|wx)\b", src, re.M), p
            assert p.name == "__main__.py" or not re.search(r"^\s*from\s+\.+gui\b|^\s*import\s+studio\.gui", src, re.M), p
        if p.name != "transport.py":
            assert not re.search(r"^\s*(import|from)\s+serial\b", src, re.M), p        # pyserial only in transport

def test_every_printer_command_goes_through_session_queue():
    # nothing except the session/transport/mock may touch a transport
    offenders = [p.name for p in py() if "write_line(" in text(p) and p.name not in {"session.py", "transport.py", "mock.py", "autodetect.py"}]  # autodetect probes a raw link before any session exists
    assert offenders == []

def test_relative_absolute_logic_defined_once():
    defs = [p.name for p in py() if re.search(r"def\s+resolve_axis_target", text(p))]
    assert defs == ["coords.py"]
    # no module outside the interpreter tracks G90/G91 itself
    offenders = [p.name for p in py() if re.search(r"[\"']G9[01][\"']", text(p)) and p.name not in {"interpreter.py", "manual.py", "registry.py"}]
    assert offenders == []
