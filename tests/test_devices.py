import json, time
import pytest
from studio.comm.mock import MockMarlin
from studio.comm.session import CommError, PrinterSession
from studio.comm.transport import TransportError
from studio.devices import autodetect, ports
from studio.profiles.model import PrinterProfile

def test_identify_chips_and_advice():
    assert ports.identify_chip(0x1A86, 0x7523)[0].startswith("CH340")
    assert ports.identify_chip(0x2341, 0x0043)[0] == "Arduino"        # vendor-wide match
    assert ports.identify_chip(0x9999, 1) is None and ports.identify_chip(None, None) is None
    assert "wch-ic.com" in ports.driver_advice(0x1A86, 0x7523)
    assert "silabs.com" in ports.driver_advice(0x10C4, 0xEA60)
    assert "no separate download" in ports.driver_advice(0x2E8A, 0x000A)
    assert "Unknown USB device" in ports.driver_advice(1, 2)

def test_parse_pnp_json_finds_missing_driver():
    sample = json.dumps([
        {"FriendlyName": "USB Serial", "InstanceId": "USB\\VID_1A86&PID_7523\\5&2A", "Status": "Error"},
        {"FriendlyName": "Keyboard", "InstanceId": "USB\\VID_046D&PID_C31C\\6&1", "Status": "OK"},
        {"FriendlyName": "Weird", "InstanceId": "USB\\VID_AAAA&PID_0001\\7", "Status": "Error"},
        {"FriendlyName": "No ids", "InstanceId": "ROOT\\X", "Status": "Error"}])
    r = ports.parse_pnp_json(sample)
    assert [d.vid for d in r] == [0x1A86, 0xAAAA] and "CH341SER" in r[0].advice
    single = json.dumps({"FriendlyName": "x", "InstanceId": "USB\\VID_10C4&PID_EA60\\1", "Status": "Unknown"})
    assert len(ports.parse_pnp_json(single)) == 1
    assert ports.parse_pnp_json("") == []
    assert ports.pnp_problem_devices() == []      # non-Windows: harmless

def test_list_ports_never_raises():
    assert isinstance(ports.list_ports(), list)

class BaudFake(MockMarlin):
    """Only answers when opened at the right baud, like a real board."""
    def __init__(self, ok): super().__init__(); self.ok = ok
    def write_line(self, line):
        if self.ok: super().write_line(line)

def test_autodetect_baud():
    def factory(port, baud):
        if port == "BAD": raise TransportError("nope")
        return BaudFake(baud == 250000)
    assert autodetect.detect_baud("COM3", factory, window_s=0.3, boot_quiet_s=0) == 250000
    assert autodetect.detect_baud("COM3", lambda p, b: BaudFake(False), (115200, 57600), window_s=0.2, boot_quiet_s=0) is None
    assert autodetect.detect_baud("BAD", factory, window_s=0.2, boot_quiet_s=0) is None

def test_connect_retries_after_boot_garbage_and_missed_m115():
    prof = PrinterProfile("T")
    class Flaky(MockMarlin):
        n = 0
        def _handle(self, text):
            if text == "M115":
                Flaky.n += 1
                if Flaky.n == 1: return []          # first M115 lost during board reset
            return super()._handle(text)
    m = Flaky(prof.interpreter_config())
    m._emit("start"); m._emit("echo: Marlin booting")   # boot chatter present when port opens
    s = PrinterSession(prof, m)
    info = s.connect(boot_quiet_s=0.3, retries=3, m115_timeout_s=0.5)
    assert info.is_marlin and Flaky.n == 2
    s.close()

def test_connect_fails_cleanly_when_no_answer():
    prof = PrinterProfile("T")
    m = MockMarlin(prof.interpreter_config()); m.silent_commands.add("M115")
    s = PrinterSession(prof, m)
    with pytest.raises(CommError): s.connect(retries=2, m115_timeout_s=0.3)
