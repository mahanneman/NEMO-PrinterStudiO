"""Application entry point: `python -m studio` or the built executable."""
from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    from PySide6.QtWidgets import QApplication, QMessageBox
    from . import theme_boot  # noqa: F401  (sets HiDPI policy before QApplication exists)
    from .context import AppContext
    from .main_window import MainWindow
    from .theme import stylesheet

    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName("UnifiedPrinterStudio")
    app.setStyleSheet(stylesheet())
    try:
        ctx = AppContext(":memory:" if "--selftest" in (argv if argv is not None else sys.argv) else None)
        win = MainWindow(ctx)
    except Exception as exc:  # last-resort message instead of a silent crash on a user's PC
        QMessageBox.critical(None, "Startup error", f"{type(exc).__name__}: {exc}")
        return 1
    win.show()
    if "--selftest" in (argv if argv is not None else sys.argv):
        return _selftest(app, ctx, win)
    return app.exec()


def _selftest(app, ctx, win) -> int:
    """CI smoke test of the packaged exe: builds every page, drives the simulator, exits 0 on success."""
    import time
    try:
        ctx.connect_mock()
        ctx.manual.home("").result(10)
        ctx.manual.move_to(10, 10, 5).result(10)
        end = time.time() + 0.5
        while time.time() < end:
            app.processEvents()
        assert ctx.session.state.commanded_position["X"] == 10
        ctx.disconnect_printer()
        print("SELFTEST OK")
        return 0
    except Exception as exc:
        print(f"SELFTEST FAILED: {exc!r}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
