from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QMessageBox, QPlainTextEdit

from ...devices import ports as dev
from ..context import AppContext
from ..tasks import run_async
from ..widgets import Card, LogView, StatusPill, form, hbox, make_button, make_label, page_scaffold

BAUDS = ["115200", "250000", "57600", "230400", "500000", "1000000"]


class ConnectionPage:
    def __init__(self, ctx: AppContext):
        self.ctx = ctx
        self.widget, lay = page_scaffold("Connection", "Marlin printers over USB serial (COM port), or the built-in simulator.")
        card = Card("Printer port")
        self.port = QComboBox(); self.baud = QComboBox(); self.baud.addItems(BAUDS); self.baud.setEditable(True)
        self.pill = StatusPill(); self.pill.set_state("Disconnected")
        card.add_layout(form([("Port", self.port), ("Baud rate", self.baud)]))
        self.connect_btn = make_button("Connect", self._connect, "primary")
        self.sim_btn = make_button("Connect simulator", self._sim, tooltip="Mock Marlin printer: safe, no hardware")
        card.add_layout(hbox(self.connect_btn, self.sim_btn, make_button("Disconnect", ctx.disconnect_printer),
                             make_button("Refresh ports", self.refresh), self.pill, stretch_last=True))
        lay.addWidget(card)
        diag = Card("Driver & device diagnostics")
        diag.add(make_label("Windows shows a COM port only when a driver is installed. This scan looks for USB serial chips "
                            "(CH340, CP210x, FTDI…) and tells you which driver is missing. Nothing is installed automatically.", "muted"))
        self.diag_out = LogView(); self.diag_out.setMinimumHeight(130)
        diag.add(self.diag_out)
        diag.add_layout(hbox(make_button("Scan for driver problems", self.scan_drivers), stretch_last=True))
        lay.addWidget(diag, 1)
        ctx.connection_changed.connect(self._conn_changed)
        self.refresh()

    def refresh(self) -> None:
        self.port.clear()
        found = dev.list_ports()
        for p in found:
            chip = f" – {p.chip}" if p.chip else ""
            self.port.addItem(f"{p.device}{chip}  ({p.description})", p.device)
        self.diag_out.clear()
        if not found:
            self.diag_out.log("No serial ports found. Check the USB cable (use a data cable), then press 'Scan for driver problems'.")
        for p in found:
            self.diag_out.log(f"{p.device}: {p.description}" + (f"  [{p.chip}]" if p.chip else ""))

    def scan_drivers(self) -> None:
        self.diag_out.log("Scanning…")
        def done(res, exc):
            if exc or res is None:
                self.diag_out.log(f"Scan failed: {exc}"); return
            if not res:
                self.diag_out.log("No problem devices found. If your printer is not listed above, try another USB port/cable.")
            for d in res:
                self.diag_out.log(f"⚠ {d.name} ({d.status}): {d.advice}")
        run_async(dev.pnp_problem_devices, done)

    def _busy(self, on: bool, text: str = "") -> None:
        self.connect_btn.setEnabled(not on); self.sim_btn.setEnabled(not on)
        self.pill.set_state(text or "Disconnected", "warn" if on else "muted")

    def _connect(self) -> None:
        port = self.port.currentData()
        if not port:
            QMessageBox.information(self.widget, "No port", "No serial port selected. Press 'Refresh ports'."); return
        baud = int(self.baud.currentText() or 115200)
        self._busy(True, "Connecting…")
        run_async(lambda: self.ctx.connect_serial(port, baud), self._done)

    def _sim(self) -> None:
        self._busy(True, "Connecting…")
        run_async(self.ctx.connect_mock, self._done)

    def _done(self, _res, exc) -> None:
        self._busy(False)
        if exc:
            QMessageBox.warning(self.widget, "Connection failed",
                                f"{exc}\n\nTips: verify the baud rate (250000 is common on older boards), close other programs "
                                f"using the port (Pronterface, Cura, OrcaSlicer), and run the driver scan.")
        else:
            self._conn_changed(True)

    def _conn_changed(self, ok: bool) -> None:
        self.pill.set_state("Connected" if ok else "Disconnected", "ok" if ok else "muted")
