from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QInputDialog, QLineEdit, QMessageBox

from ...errors import StudioError
from ...profiles.model import Kinematics, PrinterProfile
from ..context import AppContext
from ..widgets import Card, form, hbox, make_button, make_label, page_scaffold, spin


class ProfilePage:
    def __init__(self, ctx: AppContext):
        self.ctx = ctx
        self.widget, lay = page_scaffold("Printer profile", "One profile feeds limits, validation, manual control, calibration and G-code analysis everywhere.")
        top = Card("Profile")
        self.combo = QComboBox(); self.combo.currentTextChanged.connect(self._select)
        top.add_layout(hbox(self.combo, make_button("New…", self._new), make_button("Delete", self._delete), stretch_last=True))
        lay.addWidget(top)
        c = Card("Machine")
        self.kin = QComboBox(); self.kin.addItems([k.value for k in Kinematics])
        self.baud = spin(115200, 1200, 4000000, 0)
        c.add_layout(form([("Kinematics (info only: firmware does the transform)", self.kin), ("Baud rate", self.baud)]))
        self.lim = {a: (spin(0, -2000, 2000, 2, "mm"), spin(220, -2000, 2000, 2, "mm"), spin(0, -2000, 2000, 2, "mm")) for a in "XYZ"}
        for a, (lo, hi, home) in self.lim.items():
            c.add_layout(form([(f"{a} min / max / home", hbox(lo, hi, home))]))
        self.steps = {a: spin(80, 0.01, 1e5, 4, "steps/mm") for a in "XYZE"}
        c.add_layout(form([(f"{a} steps/mm", w) for a, w in self.steps.items()]))
        self.t_hot, self.t_bed, self.t_min = spin(275, 50, 500, 0, "°C"), spin(120, 0, 200, 0, "°C"), spin(170, 0, 300, 0, "°C")
        c.add_layout(form([("Max hotend temperature", self.t_hot), ("Max bed temperature", self.t_bed), ("Min extrusion temperature", self.t_min)]))
        lay.addWidget(c)
        lay.addLayout(hbox(make_button("Save profile", self._save, "primary"), stretch_last=True)); lay.addStretch(1)
        ctx.profile_changed.connect(self._fill)
        self._reload_names()

    def _reload_names(self) -> None:
        self.combo.blockSignals(True); self.combo.clear(); self.combo.addItems(self.ctx.profiles.names())
        self.combo.setCurrentText(self.ctx.profile.name); self.combo.blockSignals(False); self._fill()

    def _select(self, name: str) -> None:
        if name and name != self.ctx.profile.name:
            self.ctx.set_profile(self.ctx.profiles.load(name))

    def _fill(self) -> None:
        p = self.ctx.profile
        self.kin.setCurrentText(p.kinematics.value); self.baud.setValue(p.baud_rate)
        for a, (lo, hi, home) in self.lim.items():
            lo.setValue(p.axis_min[a]); hi.setValue(p.axis_max[a]); home.setValue(p.home_position.get(a, 0.0))
        for a, w in self.steps.items():
            w.setValue(p.steps_per_mm.get(a, 80.0))
        self.t_hot.setValue(p.max_hotend_temp); self.t_bed.setValue(p.max_bed_temp); self.t_min.setValue(p.min_extrude_temp)

    def _collect(self, name: str) -> PrinterProfile:
        return PrinterProfile(
            name=name, kinematics=Kinematics(self.kin.currentText()), baud_rate=int(self.baud.value()),
            axis_min={a: w[0].value() for a, w in self.lim.items()}, axis_max={a: w[1].value() for a, w in self.lim.items()},
            home_position={a: w[2].value() for a, w in self.lim.items()}, steps_per_mm={a: w.value() for a, w in self.steps.items()},
            max_hotend_temp=self.t_hot.value(), max_bed_temp=self.t_bed.value(), min_extrude_temp=self.t_min.value())

    def _save(self) -> None:
        try:
            self.ctx.set_profile(self._collect(self.ctx.profile.name))
            QMessageBox.information(self.widget, "Saved", "Profile saved. Reconnect to apply new limits to an open session.")
        except StudioError as exc:
            QMessageBox.warning(self.widget, "Invalid profile", str(exc))

    def _new(self) -> None:
        name, ok = QInputDialog.getText(self.widget, "New profile", "Name:")
        if ok and name.strip():
            try:
                self.ctx.set_profile(self._collect(name.strip())); self._reload_names()
            except StudioError as exc:
                QMessageBox.warning(self.widget, "Invalid profile", str(exc))

    def _delete(self) -> None:
        names = self.ctx.profiles.names()
        if len(names) < 2:
            QMessageBox.information(self.widget, "Delete", "At least one profile must remain."); return
        self.ctx.profiles.delete(self.ctx.profile.name)
        self.ctx.set_profile(self.ctx.profiles.load(self.ctx.profiles.names()[0])); self._reload_names()
