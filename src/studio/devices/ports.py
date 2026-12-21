"""Serial port discovery + USB chip / driver diagnostics (Windows driver problems are the #1 support issue).

Windows only lists a COM port when a driver is bound. A board with a missing driver therefore shows
up as a PnP device in an error state; `parse_pnp_json` + `pnp_problem_devices` find those and
`driver_advice` names the driver to install. Nothing here installs drivers silently.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass
from typing import Optional

# (vid, pid or None for any) -> (chip, driver name, download page, needs_driver_on_win10+)
_CH340 = ("CH340/CH341 USB-serial", "WCH CH341SER", "https://www.wch-ic.com/downloads/CH341SER_EXE.html", True)
_CP210 = ("CP210x USB-serial", "Silicon Labs CP210x VCP", "https://www.silabs.com/developer-tools/usb-to-uart-bridge-vcp-drivers", True)
_FTDI = ("FTDI FT232", "FTDI VCP", "https://ftdichip.com/drivers/vcp-drivers/", False)
_NATIVE = ("USB CDC-ACM (native)", "Windows built-in usbser", "", False)
KNOWN_CHIPS: dict[tuple[int, Optional[int]], tuple[str, str, str, bool]] = {
    (0x1A86, 0x7523): _CH340, (0x1A86, 0x7522): _CH340, (0x1A86, 0x5523): _CH340, (0x1A86, 0x55D4): _CH340,
    (0x10C4, 0xEA60): _CP210, (0x10C4, 0xEA70): _CP210,
    (0x0403, 0x6001): _FTDI, (0x0403, 0x6015): _FTDI, (0x0403, 0x6010): _FTDI,
    (0x2341, None): ("Arduino", "Windows built-in usbser (Arduino driver for older boards)", "https://www.arduino.cc/en/software", False),
    (0x2E8A, None): ("Raspberry Pi RP2040/RP2350", *_NATIVE[1:]),
    (0x0483, 0x5740): ("STM32 virtual COM port", *_NATIVE[1:]),
    (0x1D50, None): ("OpenMoko-range device (Marlin native USB)", *_NATIVE[1:]),
    (0x2C99, None): ("Prusa", *_NATIVE[1:]),
}


@dataclass(frozen=True)
class PortInfo:
    device: str
    description: str
    vid: Optional[int]
    pid: Optional[int]
    chip: str
    driver: str


def identify_chip(vid: Optional[int], pid: Optional[int]) -> Optional[tuple[str, str, str, bool]]:
    if vid is None:
        return None
    return KNOWN_CHIPS.get((vid, pid)) or KNOWN_CHIPS.get((vid, None))


def list_ports() -> list[PortInfo]:
    from ..comm.transport import enumerate_serial_ports
    out = []
    for dev, desc, vid, pid in enumerate_serial_ports():
        info = identify_chip(vid, pid)
        out.append(PortInfo(dev, desc, vid, pid, info[0] if info else "", info[1] if info else ""))
    return out


def driver_advice(vid: Optional[int], pid: Optional[int]) -> str:
    info = identify_chip(vid, pid)
    if info is None:
        return "Unknown USB device: check the board's documentation for its USB-serial chip and driver."
    chip, driver, url, needs = info
    if needs:
        return f"{chip}: install the '{driver}' driver from {url}, replug the printer, then press Refresh."
    return f"{chip}: uses {driver}; no separate download is normally required. Try another USB cable/port."


@dataclass(frozen=True)
class ProblemDevice:
    name: str
    status: str
    vid: Optional[int]
    pid: Optional[int]
    advice: str


_VIDPID = re.compile(r"VID_([0-9A-F]{4})&PID_([0-9A-F]{4})", re.I)


def parse_pnp_json(text: str) -> list[ProblemDevice]:
    """Parse `Get-PnpDevice | ConvertTo-Json`; only USB devices in an error state or of a known printer chip are kept."""
    if not text.strip():
        return []
    data = json.loads(text)
    if isinstance(data, dict):  # PowerShell emits a bare object for a single result
        data = [data]
    out = []
    for d in data:
        m = _VIDPID.search(d.get("InstanceId") or "")
        if not m:
            continue
        vid, pid = int(m.group(1), 16), int(m.group(2), 16)
        status = str(d.get("Status") or "")
        if status.lower() != "ok" and (identify_chip(vid, pid) is not None or status.lower() == "error"):
            out.append(ProblemDevice(d.get("FriendlyName") or "Unknown device", status, vid, pid, driver_advice(vid, pid)))
    return out


def pnp_problem_devices(timeout: float = 15.0) -> list[ProblemDevice]:
    """Windows only; returns [] elsewhere or on any failure (diagnostics must never crash the app)."""
    if os.name != "nt":
        return []
    cmd = ["powershell", "-NoProfile", "-NonInteractive", "-Command",
           "Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -like 'USB\\*' } | "
           "Select-Object FriendlyName,InstanceId,Status | ConvertTo-Json"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, creationflags=0x08000000)
        return parse_pnp_json(r.stdout)
    except Exception:
        return []
