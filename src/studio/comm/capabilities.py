"""Maps commands to the M115 capability that must be present. Unknown mapping => no restriction."""
from __future__ import annotations

from typing import Optional

from .protocol import FirmwareInfo

COMMAND_CAPABILITY = {
    "G29": "AUTOLEVEL", "G30": "Z_PROBE", "M500": "EEPROM", "M501": "EEPROM", "M502": "EEPROM",
    "M503": "EEPROM", "M20": "SDCARD", "M21": "SDCARD", "M23": "SDCARD", "M24": "SDCARD",
    "M155": "AUTOREPORT_TEMP", "M154": "AUTOREPORT_POS", "G2": "ARCS", "G3": "ARCS",
}


class CapabilityRegistry:
    def __init__(self) -> None:
        self.info: Optional[FirmwareInfo] = None

    def update(self, info: FirmwareInfo) -> None:
        self.info = info

    def supports(self, command: str) -> Optional[bool]:
        """True/False if the firmware reported the needed capability, None if not verifiable."""
        cap = COMMAND_CAPABILITY.get(command)
        if cap is None or self.info is None or not self.info.capabilities:
            return None
        if cap not in self.info.capabilities:
            return None  # firmware did not mention it: cannot conclude
        return self.info.capabilities[cap]
