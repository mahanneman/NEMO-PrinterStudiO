"""Application context: the single owner of shared state (profile, session, loaded G-code, settings)."""
from __future__ import annotations

import logging
from concurrent.futures import Future
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QMessageBox, QWidget

from ..comm.manual import ManualControl
from ..comm.mock import MockMarlin
from ..comm.safety import SafetyError
from ..comm.session import CommandResult, CommError, PrinterSession
from ..comm.transport import SerialTransport, Transport
from ..config import data_dir, setup_logging
from ..gcode.interpreter import InterpretationResult, interpret
from ..gcode.model import GCodeDocument
from ..profiles.model import PrinterProfile
from ..profiles.store import Database, ProfileStore, SettingsStore

log = logging.getLogger("studio.gui")
DEFAULT_PROFILE = "Default printer"


class AppContext(QObject):
    profile_changed = Signal()
    connection_changed = Signal(bool)
    state_updated = Signal()
    gcode_changed = Signal()
    job_progress = Signal(int, int)
    terminal = Signal(str)          # lines for the terminal log (sent/received/errors)

    def __init__(self, db_path: Optional[Path | str] = None):
        super().__init__()
        setup_logging() if db_path is None else None
        self.db = Database(db_path if db_path is not None else data_dir() / "studio.db")
        self.profiles, self.settings = ProfileStore(self.db), SettingsStore(self.db)
        if not self.profiles.names():
            self.profiles.save(PrinterProfile(DEFAULT_PROFILE))
        self.profile = self.profiles.load(self.settings.get("active_profile", DEFAULT_PROFILE) if self.settings.get("active_profile", DEFAULT_PROFILE) in self.profiles.names() else self.profiles.names()[0])
        self.session: Optional[PrinterSession] = None
        self.manual: Optional[ManualControl] = None
        self.doc: Optional[GCodeDocument] = None
        self.doc_path: Optional[Path] = None
        self.result: Optional[InterpretationResult] = None
        self._poll_pending = False
        self._poll_n = 0
        self.timer = QTimer(self); self.timer.setInterval(1000); self.timer.timeout.connect(self._poll)

    # -- profile ----------------------------------------------------------------------------
    def set_profile(self, profile: PrinterProfile) -> None:
        self.profiles.save(profile)
        self.profile = profile
        self.settings.set("active_profile", profile.name)
        self.profile_changed.emit()
        if self.doc:
            self.analyse()

    # -- G-code -----------------------------------------------------------------------------
    def load_gcode(self, path: Path) -> None:
        self.doc, self.doc_path = GCodeDocument.from_path(path), Path(path)
        self.analyse()

    def analyse(self) -> None:
        assert self.doc is not None
        self.result = interpret(self.doc, self.profile.interpreter_config())
        self.gcode_changed.emit()

    # -- connection -------------------------------------------------------------------------
    def connect_printer(self, transport: Transport, boot_quiet_s: float = 0.0) -> None:
        self.disconnect_printer()
        s = PrinterSession(self.profile, transport)
        s.connect(boot_quiet_s=boot_quiet_s)       # raises CommError if no Marlin answers
        self.session, self.manual = s, ManualControl(s)
        self.timer.start()
        self.connection_changed.emit(True)

    def connect_serial(self, port: str, baud: int) -> None:
        self.connect_printer(SerialTransport(port, baud), boot_quiet_s=1.5)

    def connect_mock(self) -> None:
        self.connect_printer(MockMarlin(self.profile.interpreter_config()))

    def disconnect_printer(self) -> None:
        self.timer.stop()
        if self.session:
            self.session.close()
        self.session = self.manual = None
        self.connection_changed.emit(False)

    @property
    def connected(self) -> bool:
        return self.session is not None and self.session.state.connected

    # -- the ONE place commands are dispatched from the UI -----------------------------------------
    def send(self, command: str, parent: Optional[QWidget] = None, confirmed: bool = False) -> Optional["Future[CommandResult]"]:
        if not self.session:
            self.terminal.emit("! not connected"); return None
        try:
            fut = self.session.submit(command, confirmed=confirmed)
        except SafetyError as exc:
            if not confirmed and "confirmation required" in str(exc):
                if self._ask(parent, f"{exc}\n\nSend '{command}' anyway?"):
                    return self.send(command, parent, True)
                self.terminal.emit(f"! cancelled: {command}")
            else:
                self.terminal.emit(f"! blocked: {exc}")
            return None
        except CommError as exc:
            self.terminal.emit(f"! {exc}"); return None
        self.terminal.emit(f">> {command}")
        fut.add_done_callback(lambda f, c=command: self._done(c, f))
        return fut

    def _done(self, cmd: str, fut: Future) -> None:
        try:
            res = fut.result()
            for line in res.responses:
                self.terminal.emit(f"<< {line}")
        except Exception as exc:
            self.terminal.emit(f"! {cmd}: {exc}")
        self.state_updated.emit()

    def emergency_stop(self) -> None:
        if self.session:
            self.session.emergency_stop()
            self.terminal.emit("!! EMERGENCY STOP (M112) sent; restart the printer / send M999 after resolving the cause")
            self.state_updated.emit()

    @staticmethod
    def _ask(parent: Optional[QWidget], text: str) -> bool:
        return QMessageBox.question(parent, "Confirm", text) == QMessageBox.Yes

    def _poll(self) -> None:
        if not self.session or self._poll_pending or self.session.state.halted:
            return
        self._poll_n += 1
        cmd = "M114" if self._poll_n % 3 == 0 else "M105"
        try:
            fut = self.session.submit(cmd)
        except Exception:
            return
        self._poll_pending = True
        fut.add_done_callback(lambda f: (setattr(self, "_poll_pending", False), self.state_updated.emit()))
