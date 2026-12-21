"""Run blocking work (connect, slice) off the GUI thread and deliver the result back on it."""
from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal


class _Signals(QObject):
    done = Signal(object, object)   # (result, exception)


class _Job(QRunnable):
    def __init__(self, fn: Callable[[], Any], sig: _Signals):
        super().__init__(); self.fn, self.sig = fn, sig

    def run(self) -> None:
        try:
            self.sig.done.emit(self.fn(), None)
        except Exception as exc:  # delivered to the GUI thread, never swallowed
            self.sig.done.emit(None, exc)


_keep: set = set()


def run_async(fn: Callable[[], Any], on_done: Callable[[Any, Exception | None], None]) -> None:
    sig = _Signals(); _keep.add(sig)
    def finish(res, exc):
        _keep.discard(sig); on_done(res, exc)
    sig.done.connect(finish)
    QThreadPool.globalInstance().start(_Job(fn, sig))
