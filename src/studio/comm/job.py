"""Stream a G-code document through the session's single queue (pause / resume / cancel).

Preflight inspects the whole file with the shared interpreter + registry BEFORE anything moves:
  * interpreter ERRORS (limits, bad arcs, negative feed) -> job refused
  * permanent/dangerous commands (M500, M92, M206 ...)   -> refused unless allow_permanent
  * commands outside the registry                         -> need explicit acknowledgement
Comments are not transmitted; the command text itself is sent unmodified.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Callable, Optional

from ..gcode.interpreter import Severity, interpret
from ..gcode.model import GCodeDocument
from ..gcode.registry import PERMANENT_OR_DANGEROUS, is_known
from ..profiles.model import PrinterProfile
from .session import CommError, PrinterSession


@dataclass
class Preflight:
    command_count: int = 0
    errors: list[str] = field(default_factory=list)
    unknown: dict[str, int] = field(default_factory=dict)
    permanent: dict[str, int] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors


def preflight(doc: GCodeDocument, profile: PrinterProfile) -> Preflight:
    pf = Preflight()
    for ln in doc:
        c = ln.command
        if not c:
            continue
        pf.command_count += 1
        if c in PERMANENT_OR_DANGEROUS and c != "M112":
            pf.permanent[c] = pf.permanent.get(c, 0) + 1
        elif c == "M112":
            pf.errors.append(f"line {ln.index + 1}: M112 (emergency stop) inside a print file")
        elif not is_known(c):
            pf.unknown[c] = pf.unknown.get(c, 0) + 1
    res = interpret(doc, profile.interpreter_config(), keep_moves=False)
    pf.errors += [f"line {d.line_index + 1}: {d.message}" for d in res.diagnostics if d.severity is Severity.ERROR]
    return pf


class PrintJob:
    def __init__(self, session: PrinterSession, doc: GCodeDocument, allow_unknown: bool = False, allow_permanent: bool = False,
                 on_progress: Optional[Callable[[int, int], None]] = None, line_timeout_s: Optional[float] = None):
        self.s, self.doc = session, doc
        self.allow_unknown, self.allow_permanent = allow_unknown, allow_permanent
        self.on_progress = on_progress
        self.line_timeout_s = line_timeout_s
        self._run = threading.Event(); self._run.set()
        self._cancel = threading.Event()
        self.thread: Optional[threading.Thread] = None
        self.sent = 0
        self.total = sum(1 for l in doc if l.command)
        self.error: Optional[str] = None
        self.finished = threading.Event()

    def start(self, profile: PrinterProfile) -> None:
        pf = preflight(self.doc, profile)
        if not pf.ok:
            raise CommError("preflight failed: " + "; ".join(pf.errors[:5]))
        if pf.permanent and not self.allow_permanent:
            raise CommError(f"file contains settings-changing commands {sorted(pf.permanent)}; not allowed without explicit permission")
        if pf.unknown and not self.allow_unknown:
            raise CommError(f"file contains unknown commands {sorted(pf.unknown)}; acknowledge to proceed")
        self.thread = threading.Thread(target=self._loop, name="print-job", daemon=True)
        self.thread.start()

    def pause(self) -> None: self._run.clear()
    def resume(self) -> None: self._run.set()
    def cancel(self) -> None: self._cancel.set(); self._run.set()

    @property
    def paused(self) -> bool: return not self._run.is_set()

    def _loop(self) -> None:
        try:
            for ln in self.doc:
                if not ln.command:
                    continue
                self._run.wait()
                if self._cancel.is_set():
                    self.error = "cancelled"; return
                code = ln.raw.split(";", 1)[0].strip()
                self.s.submit(code, confirmed=True, timeout=self.line_timeout_s).result()
                self.sent += 1
                if self.on_progress:
                    self.on_progress(self.sent, self.total)
        except Exception as exc:
            self.error = str(exc)
        finally:
            self.finished.set()
