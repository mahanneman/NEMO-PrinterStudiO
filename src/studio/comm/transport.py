"""Byte-level link to a printer. Real (pyserial) and mock transports share this interface."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional

from ..errors import StudioError


class TransportError(StudioError):
    pass


class Transport(ABC):
    @abstractmethod
    def write_line(self, line: str) -> None: ...
    @abstractmethod
    def read_line(self, timeout: float) -> Optional[str]: ...
    @abstractmethod
    def close(self) -> None: ...


class SerialTransport(Transport):
    def __init__(self, port: str, baud: int, timeout: float = 0.1):
        try:
            import serial
        except ImportError as exc:  # pragma: no cover
            raise TransportError("pyserial is not installed") from exc
        try:
            self._ser = serial.serial_for_url(port, baudrate=baud, timeout=timeout)
        except Exception as exc:
            raise TransportError(f"cannot open {port}: {exc}") from exc

    def write_line(self, line: str) -> None:
        try:
            self._ser.write((line.strip() + "\n").encode("ascii", errors="replace"))
            self._ser.flush()
        except Exception as exc:
            raise TransportError(f"write failed: {exc}") from exc

    def read_line(self, timeout: float) -> Optional[str]:
        self._ser.timeout = timeout
        try:
            raw = self._ser.readline()
        except Exception as exc:
            raise TransportError(f"read failed: {exc}") from exc
        return raw.decode("ascii", errors="replace").rstrip("\r\n") if raw else None

    def close(self) -> None:
        self._ser.close()


def enumerate_serial_ports() -> list[tuple[str, str, Optional[int], Optional[int]]]:
    """The only pyserial port enumeration: (device, description, vid, pid)."""
    try:
        from serial.tools import list_ports
    except ImportError:  # pragma: no cover
        return []
    return [(p.device, p.description or "", p.vid, p.pid) for p in sorted(list_ports.comports(), key=lambda p: p.device)]
