from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QFileDialog, QHBoxLayout, QMessageBox, QProgressBar, QSlider, QTableWidget,
                               QTableWidgetItem, QVBoxLayout)

from ...calc import timing, weight
from ...comm.job import PrintJob, preflight
from ...core.coords import AxisLimits
from ..context import AppContext
from ..preview import ToolpathView
from ..widgets import Card, form, hbox, make_button, make_label, page_scaffold


class GCodePage:
    def __init__(self, ctx: AppContext):
        self.ctx = ctx
        self.job: PrintJob | None = None
        self.widget, lay = page_scaffold("G-code", "Open, validate, preview and send. Files are never altered unless you edit them.")
        bar = hbox(make_button("Open…", self.open, "primary"), make_button("Save copy…", self.save),
                   make_button("Send to printer", self.send, tooltip="Streams the file through the safety-checked queue"),
                   make_button("Pause/Resume", self.pause), make_button("Cancel print", self.cancel, "danger"), stretch_last=True)
        lay.addLayout(bar)
        self.file_lbl = make_label("No file loaded", "muted"); lay.addWidget(self.file_lbl)
        self.progress = QProgressBar(); self.progress.setVisible(False); lay.addWidget(self.progress)
        body = QHBoxLayout(); body.setSpacing(14); lay.addLayout(body, 1)
        left = QVBoxLayout(); body.addLayout(left, 4)
        pv = Card("Toolpath"); self.view = ToolpathView(); pv.add(self.view)
        self.slider = QSlider(Qt.Horizontal); self.slider.valueChanged.connect(self.view.set_layer); pv.add(self.slider)
        self.travel = QCheckBox("Show travel moves"); self.travel.toggled.connect(lambda v: (setattr(self.view, "show_travel", v), self.view.update()))
        pv.add(self.travel); left.addWidget(pv, 1)
        right = QVBoxLayout(); body.addLayout(right, 3)
        self.stats = Card("Statistics"); self.stats_lbl = make_label("—"); self.stats.add(self.stats_lbl); right.addWidget(self.stats)
        dc = Card("Validation"); self.table = QTableWidget(0, 3); self.table.setHorizontalHeaderLabels(["Line", "Severity", "Message"])
        self.table.horizontalHeader().setStretchLastSection(True); self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers); dc.add(self.table); right.addWidget(dc, 1)
        ctx.job_progress.connect(lambda a, _b: self.progress.setValue(a))
        ctx.gcode_changed.connect(self.refresh); ctx.profile_changed.connect(self._bed)
        self._bed()

    def _bed(self) -> None:
        p = self.ctx.profile
        self.view.set_bed(p.axis_min["X"], p.axis_min["Y"], p.axis_max["X"], p.axis_max["Y"])

    def open(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self.widget, "Open G-code", "", "G-code (*.gcode *.gco *.g *.nc *.txt);;All files (*)")
        if path:
            self.load(Path(path))

    def load(self, path: Path) -> None:
        try:
            self.ctx.load_gcode(path)
        except Exception as exc:
            QMessageBox.warning(self.widget, "Cannot open file", str(exc))

    def save(self) -> None:
        if not self.ctx.doc:
            return
        path, _ = QFileDialog.getSaveFileName(self.widget, "Save G-code copy", "", "G-code (*.gcode)")
        if path:
            self.ctx.doc.write(path)
            QMessageBox.information(self.widget, "Saved", "Saved byte-for-byte" if self.ctx.doc.is_unmodified else "Saved (document has edits)")

    def refresh(self) -> None:
        r, doc = self.ctx.result, self.ctx.doc
        if not r or not doc:
            return
        self.file_lbl.setText(f"{self.ctx.doc_path}  —  {len(doc):,} lines, {doc.original_size/1024:.0f} KB"
                              f"  —  {'unmodified' if doc.is_unmodified else 'EDITED'}")
        self.view.set_moves(r.moves)
        self.slider.setRange(0, max(0, len(self.view.zs) - 1)); self.slider.setValue(max(0, len(self.view.zs) - 1))
        s = r.stats
        lo, hi = timing.time_range_s(r.moves, 2500)
        net = weight.net_filament_mm(s)
        bb = lambda v: "—" if v is None else f"{v[0]:.1f}, {v[1]:.1f}, {v[2]:.1f}"
        self.stats_lbl.setText(f"Moves: {s.move_count:,}      Layers: {len(self.view.zs)}\n"
                               f"Bounding box min: {bb(s.bbox_min)}  max: {bb(s.bbox_max)} mm\n"
                               f"Net filament: {net:.1f} mm   (extruded {s.filament_extruded_mm:.1f}, retracted {s.filament_retracted_mm:.1f})\n"
                               f"Print time range: {timing.format_duration(lo)} – {timing.format_duration(hi)} (slicer estimate is usually inside)\n"
                               f"Unknown commands (kept unchanged): {sum(r.unknown_commands.values())}")
        self.table.setRowCount(0)
        for d in r.diagnostics:
            i = self.table.rowCount(); self.table.insertRow(i)
            for c, v in enumerate((str(d.line_index + 1), d.severity.value, f"{d.code}: {d.message}")):
                self.table.setItem(i, c, QTableWidgetItem(v))

    # -- printing --------------------------------------------------------------------------------
    def send(self) -> None:
        c = self.ctx
        if not (c.session and c.doc):
            QMessageBox.information(self.widget, "Send", "Connect a printer (or the simulator) and open a G-code file first."); return
        if self.job and not self.job.finished.is_set():
            QMessageBox.information(self.widget, "Send", "A job is already running."); return
        pf = preflight(c.doc, c.profile)
        if not pf.ok:
            QMessageBox.critical(self.widget, "Preflight failed", "\n".join(pf.errors[:12])); return
        if pf.permanent:
            QMessageBox.critical(self.widget, "Blocked", f"This file changes printer settings: {sorted(pf.permanent)}.\nRemove those lines first."); return
        msg = f"Send {pf.command_count:,} commands to the printer?\n\nMake sure the bed is clear and the printer is homed/ready."
        if pf.unknown:
            msg += f"\n\nNot in the command registry (sent unchanged): {', '.join(sorted(pf.unknown))}"
        if QMessageBox.question(self.widget, "Start print", msg) != QMessageBox.Yes:
            return
        self.progress.setVisible(True); self.progress.setRange(0, pf.command_count)
        self.job = PrintJob(c.session, c.doc, allow_unknown=bool(pf.unknown),
                            on_progress=lambda a, b: c.job_progress.emit(a, b))
        try:
            self.job.start(c.profile)
        except Exception as exc:
            QMessageBox.critical(self.widget, "Cannot start", str(exc))

    def pause(self) -> None:
        if self.job:
            self.job.resume() if self.job.paused else self.job.pause()

    def cancel(self) -> None:
        if self.job:
            self.job.cancel()
            self.ctx.terminal.emit("! print cancelled by user (queue drained; heaters stay as set — turn them off)")
