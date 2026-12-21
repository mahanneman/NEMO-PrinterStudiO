import math, time
import pytest
from studio.comm import protocol as P
from studio.comm.manual import ManualControl
from studio.comm.mock import MockMarlin
from studio.comm.safety import SafetyError
from studio.comm.session import CommError, PrinterSession
from studio.comm.transport import SerialTransport, TransportError, enumerate_serial_ports
from studio.core.coords import Cylindrical
from studio.core.units import AngleUnit
from studio.gcode import emit
from studio.profiles.model import PrinterProfile

PROFILE = PrinterProfile("T", axis_max={"X": 200, "Y": 200, "Z": 200})

@pytest.fixture
def rig():
    mock = MockMarlin(PROFILE.interpreter_config())
    s = PrinterSession(PROFILE, mock)
    info = s.connect()
    yield s, mock, ManualControl(s), info
    s.close()

# ---- protocol
def test_classify():
    assert P.classify("ok").kind is P.Kind.OK
    assert P.classify("ok T:21 /0").kind is P.Kind.OK
    assert P.classify("Error:Printer halted. kill() called!").kind is P.Kind.HALT
    assert P.classify("Error:checksum mismatch").kind is P.Kind.ERROR
    assert P.classify("Resend: 12").number == 12
    assert P.classify("echo:busy: processing").kind is P.Kind.BUSY
    assert P.classify("echo:hello").kind is P.Kind.INFO

def test_parse_temperatures():
    t = P.parse_temperatures("ok T:210.50 /215.00 B:60.1 /60.0 @:127 B@:0")
    assert t["T"] == P.Temperature(210.5, 215.0) and t["B"] == P.Temperature(60.1, 60.0)
    assert P.parse_temperatures("T0:20.0 /0.0 T1:21 /0")["T1"].actual == 21
    assert P.parse_temperatures("nothing here") == {}

def test_parse_position_ignores_step_counts():
    pos = P.parse_position("X:10.00 Y:-2.50 Z:0.30 E:1.20 Count X:800 Y:-200 Z:120")
    assert pos == {"X": 10.0, "Y": -2.5, "Z": 0.3, "E": 1.2}
    assert P.parse_position("garbage") is None

def test_parse_m115_and_endstops():
    info = P.parse_m115("FIRMWARE_NAME:Marlin 2.1.2 (Github) SOURCE_CODE_URL:x MACHINE_TYPE:Ender\nCap:EEPROM:1\nCap:SDCARD:0")
    assert info.is_marlin and info.machine_type == "Ender" and info.capabilities == {"EEPROM": True, "SDCARD": False}
    assert not P.parse_m115("FIRMWARE_NAME:Klipper").is_marlin
    assert P.parse_endstops("x_min: open\ny_min: TRIGGERED\nz_probe: open") == {"x_min": False, "y_min": True, "z_probe": False}

def test_emit_number_formatting():
    assert emit.fmt_number(10) == "10" and emit.fmt_number(-0.0) == "0" and emit.fmt_number(1.230000001) == "1.23"
    assert emit.move_line({"X": 1.5, "Y": 2}, 3000) == "G1 X1.5 Y2 F3000"
    with pytest.raises(Exception): emit.fmt_number(float("nan"))

# ---- session against mock
def test_connect_identifies_marlin_and_caps(rig):
    s, mock, m, info = rig
    assert info.is_marlin and s.caps.supports("G29") is True and s.caps.supports("M20") is False

def test_non_marlin_rejected():
    class Fake(MockMarlin):
        def _handle(self, text): return ["FIRMWARE_NAME:Klipper", "ok"] if text == "M115" else ["ok"]
    with pytest.raises(CommError): PrinterSession(PROFILE, Fake()).connect()

def test_move_before_homing_blocked_then_allowed(rig):
    s, mock, m, _ = rig
    with pytest.raises(SafetyError, match="not homed"): m.move_to(x=10)
    assert "G1 X10" not in " ".join(mock.received)
    m.home().result(5)
    m.move_to(x=10, y=20, z=5).result(5)
    m.poll()
    st = s.state
    assert st.commanded_position["X"] == 10 and st.firmware_position["Y"] == 20
    assert st.measured_position is None and st.last_acked == "M119"

def test_limits_blocked(rig):
    s, mock, m, _ = rig
    m.home().result(5)
    with pytest.raises(SafetyError, match="above maximum"): m.move_to(x=250)
    with pytest.raises(SafetyError): m.jog("Z", -5)
    assert not any(r.startswith("G1 X250") for r in mock.received)

def test_cylindrical_goes_through_coordinate_engine(rig):
    s, mock, m, _ = rig
    m.home().result(5)
    m.move_to_cylindrical(Cylindrical(50, 90, 10, AngleUnit.DEGREES), origin=(100, 100), feed_mm_min=1200).result(5)
    m.poll()
    fp = s.state.firmware_position
    assert fp["X"] == pytest.approx(100, abs=0.01) and fp["Y"] == pytest.approx(150, abs=0.01) and fp["Z"] == 10
    assert any(r.startswith("G1 X100 Y150 Z10 F1200") for r in mock.received)

def test_jog_relative_to_commanded(rig):
    s, mock, m, _ = rig
    m.home().result(5)
    m.move_to(x=50, y=50, z=5).result(5)
    m.jog("X", -10).result(5); m.jog("X", -10).result(5)
    assert s.state.commanded_position["X"] == 30
    assert mock.fw.state.logical("X") == 30   # firmware (mock) agrees with the shared interpreter

def test_manual_normalises_relative_mode(rig):
    s, mock, m, _ = rig
    m.home().result(5)
    s.submit("G91").result(5)
    m.move_to(x=40).result(5)
    assert mock.fw.state.logical("X") == 40  # absolute interpretation, not 0+40 relative surprise

def test_temperature_limits_and_polling(rig):
    s, mock, m, _ = rig
    with pytest.raises(SafetyError): m.set_hotend(400)
    with pytest.raises(SafetyError): m.set_bed(-5)
    m.set_hotend(200).result(5); m.set_bed(60).result(5)
    m.poll()
    t = s.state.temperatures
    assert t["T"].target == 200 and t["B"].target == 60 and t["T"].actual > 22

def test_dangerous_and_unknown_need_confirmation(rig):
    s, mock, m, _ = rig
    for c in ("M500", "M92 X80", "M206 Z1"):
        with pytest.raises(SafetyError, match="confirmation"): s.submit(c)
    with pytest.raises(SafetyError, match="registry"): s.submit("M9999")
    s.submit("M500", confirmed=True).result(5)
    assert "M500" in mock.received

def test_malformed_and_empty_rejected(rig):
    s, *_ = rig
    for c in ("", "; just a comment", "G1 X1 @@"):
        with pytest.raises(SafetyError): s.submit(c)

def test_capability_gate(rig):
    s, mock, m, _ = rig
    with pytest.raises(SafetyError, match="not supported"): s.submit("M20")

def test_firmware_error_reported_but_acked(rig):
    s, mock, m, _ = rig
    mock.error_commands["M105"] = "Heater fault test"
    r = s.submit("M105").result(5)
    assert r.acked and r.error == "Error:Heater fault test"

def test_timeout_when_no_ok(rig):
    s, mock, m, _ = rig
    mock.silent_commands.add("M105")
    with pytest.raises(CommError, match="timeout"): s.submit("M105", timeout=0.3).result(5)
    assert s.state.last_acked == "M115"   # not acked => not recorded as acked

def test_emergency_stop_bypasses_queue_and_blocks_further_commands(rig):
    s, mock, m, _ = rig
    mock.silent_commands.add("M105")
    slow = s.submit("M105", timeout=2.0)
    queued = [s.submit("M114") for _ in range(3)]
    time.sleep(0.1)
    s.emergency_stop()
    assert mock.received.count("M112") == 1 and mock.halted
    for f in queued:
        with pytest.raises(CommError): f.result(5)
    with pytest.raises(SafetyError, match="halted"): s.submit("G28")
    assert s.state.halted and not s.state.homed
    with pytest.raises(Exception): slow.result(5)

def test_serialized_single_queue_under_concurrent_submitters(rig):
    import threading
    s, mock, m, _ = rig
    futs = []
    def work(i): futs.append(s.submit(f"M117 msg{i}"))
    ts = [threading.Thread(target=work, args=(i,)) for i in range(20)]
    [t.start() for t in ts]; [t.join() for t in ts]
    [f.result(5) for f in futs]
    sent = [r for r in mock.received if r.startswith("M117")]
    assert len(sent) == 20 and len(set(sent)) == 20

def test_serial_transport_loopback():
    t = SerialTransport("loop://", 115200)
    t.write_line("M105"); assert t.read_line(1.0) == "M105"; t.close()
    with pytest.raises(TransportError): SerialTransport("/dev/definitely-not-a-port", 115200)
    assert isinstance(enumerate_serial_ports(), list)
