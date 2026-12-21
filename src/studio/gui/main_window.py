from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (QButtonGroup, QHBoxLayout, QLabel, QMainWindow, QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from .. import __version__
from .context import AppContext
from .pages.calculator import CalculatorPage
from .pages.connection import ConnectionPage
from .pages.control import ControlPage
from .pages.gcode import GCodePage
from .pages.profile import ProfilePage
from .pages.slicer import SlicerPage
from .widgets import StatusPill, make_button


class MainWindow(QMainWindow):
    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        self.setWindowTitle(f"Unified Printer Studio {__version__}")
        self.resize(1320, 820)
        root = QWidget(); self.setCentralWidget(root)
        outer = QHBoxLayout(root); outer.setContentsMargins(0, 0, 0, 0); outer.setSpacing(0)

        side = QWidget(); side.setObjectName("sidebar"); side.setFixedWidth(210)
        sl = QVBoxLayout(side); sl.setContentsMargins(12, 16, 12, 12); sl.setSpacing(4)
        brand = QLabel("Printer Studio"); brand.setObjectName("title"); sl.addWidget(brand); sl.addSpacing(10)
        self.stack = QStackedWidget()
        self.group = QButtonGroup(self); self.group.setExclusive(True)
        self.pages = {}
        for key, label, cls in (("connection", "Connection", ConnectionPage), ("control", "Control", ControlPage),
                                ("gcode", "G-code", GCodePage), ("slicer", "Slicer", SlicerPage),
                                ("calc", "Calculators", CalculatorPage), ("profile", "Printer profile", ProfilePage)):
            page = cls(ctx); self.pages[key] = page; idx = self.stack.addWidget(page.widget)
            b = QPushButton(label); b.setObjectName("nav"); b.setCheckable(True); b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, i=idx: self.stack.setCurrentIndex(i))
            self.group.addButton(b); sl.addWidget(b)
            if idx == 0:
                b.setChecked(True)
        sl.addStretch(1)
        self.pill = StatusPill(); self.pill.set_state("Disconnected"); sl.addWidget(self.pill)
        # Emergency stop: ONE shared button, always visible.
        self.estop = make_button("EMERGENCY STOP", self._estop, "danger", "Sends M112 immediately, bypassing the queue")
        self.estop.setMinimumHeight(48); sl.addWidget(self.estop)
        outer.addWidget(side); outer.addWidget(self.stack, 1)

        act = QAction("Open G-code…", self); act.setShortcut(QKeySequence.Open)
        act.triggered.connect(lambda: (self.stack.setCurrentIndex(2), self.pages["gcode"].open())); self.addAction(act)
        stop = QAction("Emergency stop", self); stop.setShortcut("Ctrl+Shift+Space"); stop.triggered.connect(self._estop); self.addAction(stop)
        ctx.connection_changed.connect(self._conn); ctx.state_updated.connect(self._state)
        self.statusBar().showMessage("Ready")

    def _estop(self) -> None:
        self.ctx.emergency_stop()

    def _conn(self, ok: bool) -> None:
        self.pill.set_state("Connected" if ok else "Disconnected", "ok" if ok else "muted")
        self.statusBar().showMessage("Printer connected" if ok else "Disconnected")

    def _state(self) -> None:
        if self.ctx.session and self.ctx.session.state.halted:
            self.pill.set_state("HALTED", "danger")

    def closeEvent(self, e) -> None:
        self.ctx.disconnect_printer(); super().closeEvent(e)
