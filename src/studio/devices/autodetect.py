"""Find the working baud rate by asking for M115 at each candidate rate."""
from __future__ import annotations

import time
from typing import Callable, Optional, Sequence

from ..comm.protocol import parse_m115
from ..comm.transport import Transport, TransportError

COMMON_BAUDS = (115200, 250000, 57600, 230400, 500000, 1000000)


def probe(transport: Transport, window_s: float = 3.0, boot_quiet_s: float = 0.0) -> bool:
    """True if a Marlin answers M115 on this transport."""
    if boot_quiet_s > 0:
        quiet_since = time.monotonic()
        while time.monotonic() - quiet_since < boot_quiet_s:
            if transport.read_line(0.1):
                quiet_since = time.monotonic()
    transport.write_line("M115")
    deadline, text = time.monotonic() + window_s, []
    while time.monotonic() < deadline:
        line = transport.read_line(0.1)
        if line is None:
            continue
        text.append(line)
        if line.strip().lower().startswith("ok"):
            break
    return parse_m115("\n".join(text)).is_marlin


def detect_baud(port: str, factory: Callable[[str, int], Transport], bauds: Sequence[int] = COMMON_BAUDS,
                window_s: float = 3.0, boot_quiet_s: float = 1.5) -> Optional[int]:
    for b in bauds:
        try:
            t = factory(port, b)
        except TransportError:
            continue
        try:
            if probe(t, window_s, boot_quiet_s):
                return b
        finally:
            t.close()
    return None
