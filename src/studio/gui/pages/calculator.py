from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QMessageBox, QTabWidget, QVBoxLayout, QWidget

from ...constants import MM_PER_INCH
from ...calc import calibration as K, timing, weight as W
from ...calc.materials import DEFAULT_DIAMETER_MM, DENSITY_G_CM3
from ...core import coords
from ...core.units import AngleUnit, LengthUnit, length_from_mm, length_to_mm
from ...errors import StudioError
from ..context import AppContext
from ..widgets import Card, form, hbox, make_button, make_label, page_scaffold, spin


def _tab(*cards: Card) -> QWidget:
    w = QWidget(); l = QVBoxLayout(w)
    for c in cards:
        l.addWidget(c)
    l.addStretch(1)
    return w


class CalculatorPage:
    def __init__(self, ctx: AppContext):
        self.ctx = ctx
        self.widget, lay = page_scaffold("Calculators", "Final print weight & cost, calibration, flow and coordinate tools — one shared calculation core.")
        tabs = QTabWidget(); lay.addWidget(tabs, 1)
        tabs.addTab(self._weight_tab(), "Weight & cost")
        tabs.addTab(self._calib_tab(), "Calibration")
        tabs.addTab(self._flow_tab(), "Flow & speed")
        tabs.addTab(self._convert_tab(), "Coordinates & units")

    # ---------------------------------------------------------------- weight
    def _weight_tab(self) -> QWidget:
        c = Card("Final weight, length and cost")
        self.mat = QComboBox(); self.mat.addItems(DENSITY_G_CM3); self.mat.currentTextChanged.connect(lambda m: self.dens.setValue(DENSITY_G_CM3[m]))
        self.dia = spin(DEFAULT_DIAMETER_MM, 0.5, 5, 3, "mm", 0.05); self.dens = spin(1.24, 0.3, 5, 3, "g/cm³", 0.01)
        self.len = spin(1000, 0, 1e9, 1, "mm", 100)
        self.waste = spin(5, 0, 200, 1, "%"); self.purge = spin(0, 0, 1000, 2, "g")
        self.price = spin(20, 0, 1e5, 2, "per kg"); self.hours = spin(0, 0, 10000, 2, "h"); self.power = spin(120, 0, 5000, 0, "W")
        self.kwh = spin(0.0, 0, 100, 3, "per kWh")
        c.add_layout(form([("Material", self.mat), ("Filament diameter", self.dia), ("Density", self.dens), ("Filament length (net)", self.len),
                           ("Waste allowance (skirt/prime/failures)", self.waste), ("Extra purge / wipe", self.purge),
                           ("Spool price", self.price), ("Print time", self.hours), ("Printer power", self.power), ("Electricity price", self.kwh)]))
        self.w_out = make_label("")
        c.add_layout(hbox(make_button("Use loaded G-code", self._from_gcode), make_button("Calculate", self._calc_weight, "primary"), stretch_last=True))
        c.add(self.w_out)
        rev = Card("Reverse: length from weight")
        self.rev_g = spin(100, 0, 1e6, 2, "g"); self.rev_out = make_label("")
        rev.add_layout(form([("Weight", self.rev_g)]))
        rev.add_layout(hbox(make_button("Calculate length", self._calc_len), stretch_last=True)); rev.add(self.rev_out)
        return _tab(c, rev)

    def _from_gcode(self) -> None:
        r = self.ctx.result
        if not r:
            QMessageBox.information(self.widget, "G-code", "Open or slice a G-code file first."); return
        self.len.setValue(W.net_filament_mm(r.stats))
        lo, hi = timing.time_range_s(r.moves, 2500)
        self.hours.setValue((lo + hi) / 2 / 3600)
        self.w_out.setText("Loaded net filament length and mid-range print time from the G-code.")

    def _calc_weight(self) -> None:
        try:
            e = W.estimate(self.len.value(), self.dia.value(), self.dens.value(), self.price.value(), self.waste.value(),
                           self.purge.value(), self.hours.value() * 3600 or None, self.power.value(), self.kwh.value())
        except StudioError as exc:
            self.w_out.setText(f"⚠ {exc}"); return
        self.w_out.setText(f"Final weight: {e.mass_g:.2f} g      Volume: {e.volume_cm3:.3f} cm³\n"
                           f"Filament length incl. allowance: {e.length_with_allowance_mm/1000:.3f} m\n"
                           f"Material cost: {e.material_cost:.3f}   Energy cost: {e.energy_cost:.3f}   Total: {e.total_cost:.3f}")

    def _calc_len(self) -> None:
        try:
            L = W.filament_length_for_mass_mm(self.rev_g.value(), self.dia.value(), self.dens.value())
            self.rev_out.setText(f"{L/1000:.3f} m of filament")
        except StudioError as exc:
            self.rev_out.setText(f"⚠ {exc}")

    # ---------------------------------------------------------------- calibration
    def _calib_tab(self) -> QWidget:
        a = Card("Axis steps/mm  (new = old × commanded ÷ measured)")
        self.ax = QComboBox(); self.ax.addItems(["X", "Y", "Z"])
        self.ax.currentTextChanged.connect(self._load_old)
        self.a_old, self.a_cmd, self.a_meas = spin(80, 0, 1e5, 4), spin(100, 0, 1e5, 3, "mm"), spin(100, 0, 1e5, 3, "mm")
        a.add_layout(form([("Axis", self.ax), ("Current steps/mm", self.a_old), ("Commanded distance", self.a_cmd), ("Measured distance (ruler/caliper)", self.a_meas)]))
        self.a_out = make_label("")
        a.add_layout(hbox(make_button("Calculate", lambda: self._show(self._axis_prop, self.a_out), "primary"),
                          make_button("Apply to profile", lambda: self._apply(self._axis_prop)),
                          make_button("Send to printer…", lambda: self._send(self._axis_prop)), stretch_last=True)); a.add(self.a_out)
        e = Card("Extruder steps/mm  (mark filament, command an extrusion, measure what was actually fed)")
        self.e_old, self.e_req, self.e_meas = spin(93, 0, 1e5, 4), spin(100, 0, 1e5, 3, "mm"), spin(100, 0, 1e5, 3, "mm")
        e.add_layout(form([("Current E steps/mm", self.e_old), ("Requested extrusion", self.e_req), ("Actually extruded (measured)", self.e_meas)]))
        self.e_out = make_label("")
        e.add_layout(hbox(make_button("Calculate", lambda: self._show(self._e_prop, self.e_out), "primary"),
                          make_button("Apply to profile", lambda: self._apply(self._e_prop)),
                          make_button("Send to printer…", lambda: self._send(self._e_prop)), stretch_last=True)); e.add(self.e_out)
        e.add(make_label("Measured values must come from a physical measurement. Firmware-reported positions are not measurements. "
                         "Sending M92 changes RAM only; save to EEPROM (M500) separately and explicitly.", "muted"))
        self._load_old()
        return _tab(a, e)

    def _load_old(self) -> None:
        self.a_old.setValue(self.ctx.profile.steps_per_mm.get(self.ax.currentText(), 80.0))
        self.e_old.setValue(self.ctx.profile.steps_per_mm.get("E", 93.0))

    def _axis_prop(self) -> K.Proposal:
        return K.axis_steps(self.ax.currentText(), self.a_old.value(), self.a_cmd.value(), self.a_meas.value())

    def _e_prop(self) -> K.Proposal:
        return K.extruder_steps(self.e_old.value(), self.e_req.value(), self.e_meas.value())

    def _show(self, prop_fn, label) -> None:
        try:
            p = prop_fn()
        except StudioError as exc:
            label.setText(f"⚠ {exc}"); return
        label.setText(f"{p.parameter}: {p.old:.4f} → {p.new:.4f} {p.unit}     measurement error {p.error_percent:+.3f} %\n"
                      f"Preview command (not sent): {p.gcode}" + "".join(f"\n⚠ {w}" for w in p.warnings))

    def _apply(self, prop_fn) -> None:
        try:
            p = prop_fn()
        except StudioError as exc:
            QMessageBox.warning(self.widget, "Invalid", str(exc)); return
        axis = p.parameter.split()[0]
        self.ctx.profile.steps_per_mm[axis] = p.new
        self.ctx.set_profile(self.ctx.profile)
        QMessageBox.information(self.widget, "Profile updated", f"{p.parameter} saved in profile '{self.ctx.profile.name}'. The printer was not changed.")

    def _send(self, prop_fn) -> None:
        try:
            p = prop_fn()
        except StudioError as exc:
            QMessageBox.warning(self.widget, "Invalid", str(exc)); return
        if not self.ctx.connected:
            QMessageBox.information(self.widget, "Send", "Connect a printer first."); return
        if QMessageBox.question(self.widget, "Send to printer", f"Send '{p.gcode}'?\nThis changes the running firmware settings (RAM) until reset.") == QMessageBox.Yes:
            self.ctx.send(p.gcode, self.widget, confirmed=True)

    # ---------------------------------------------------------------- flow
    def _flow_tab(self) -> QWidget:
        f = Card("Flow calibration  (new flow % = old × expected wall ÷ measured wall)")
        self.f_old, self.f_exp, self.f_meas = spin(100, 10, 200, 2, "%"), spin(0.45, 0.05, 5, 3, "mm"), spin(0.45, 0.05, 5, 3, "mm")
        f.add_layout(form([("Current flow", self.f_old), ("Expected wall thickness", self.f_exp), ("Measured wall thickness", self.f_meas)]))
        self.f_out = make_label("")
        f.add_layout(hbox(make_button("Calculate", self._calc_flow, "primary"), stretch_last=True)); f.add(self.f_out)
        v = Card("Volumetric flow")
        self.v_speed, self.v_w, self.v_h, self.v_max = spin(60, 1, 2000, 1, "mm/s"), spin(0.42, 0.05, 3, 3, "mm"), spin(0.2, 0.04, 1.2, 3, "mm"), spin(15, 1, 100, 1, "mm³/s")
        v.add_layout(form([("Print speed", self.v_speed), ("Line width", self.v_w), ("Layer height", self.v_h), ("Hotend max flow", self.v_max)]))
        self.v_out = make_label("")
        v.add_layout(hbox(make_button("Calculate", self._calc_vol, "primary"), stretch_last=True)); v.add(self.v_out)
        return _tab(f, v)

    def _calc_flow(self) -> None:
        try:
            p = K.flow_percent(self.f_old.value(), self.f_exp.value(), self.f_meas.value())
            self.f_out.setText(f"New flow: {p.new:.2f} %    (command preview: {p.gcode})")
        except StudioError as exc:
            self.f_out.setText(f"⚠ {exc}")

    def _calc_vol(self) -> None:
        try:
            q = K.volumetric_flow_mm3_s(self.v_speed.value(), self.v_w.value(), self.v_h.value())
            vmax = K.max_speed_mm_s(self.v_max.value(), self.v_w.value(), self.v_h.value())
            self.v_out.setText(f"Flow at this speed: {q:.2f} mm³/s{'  ⚠ above hotend limit' if q > self.v_max.value() else ''}\nMax speed for {self.v_max.value():g} mm³/s: {vmax:.1f} mm/s")
        except StudioError as exc:
            self.v_out.setText(f"⚠ {exc}")

    # ---------------------------------------------------------------- converters
    def _convert_tab(self) -> QWidget:
        c = Card("Cartesian ⇄ cylindrical")
        self.cx, self.cy, self.cz = spin(10, -1e5, 1e5, 4, "mm"), spin(10, -1e5, 1e5, 4, "mm"), spin(0, -1e5, 1e5, 4, "mm")
        self.ox, self.oy = spin(0, -1e5, 1e5, 3, "mm"), spin(0, -1e5, 1e5, 3, "mm")
        self.unit = QComboBox(); self.unit.addItems(["degrees", "radians"])
        c.add_layout(form([("X", self.cx), ("Y", self.cy), ("Z", self.cz), ("Axis origin X", self.ox), ("Axis origin Y", self.oy), ("Angle unit", self.unit)]))
        self.c_out = make_label("")
        c.add_layout(hbox(make_button("Cartesian → cylindrical", self._to_cyl, "primary"), stretch_last=True)); c.add(self.c_out)
        c2 = Card("Cylindrical → Cartesian")
        self.r, self.th, self.zz = spin(14.142, 0, 1e5, 4, "mm"), spin(45, -3600, 3600, 4), spin(0, -1e5, 1e5, 4, "mm")
        c2.add_layout(form([("r", self.r), ("θ (unit above)", self.th), ("Z", self.zz)]))
        self.c2_out = make_label("")
        c2.add_layout(hbox(make_button("Cylindrical → Cartesian", self._to_cart, "primary"), stretch_last=True)); c2.add(self.c2_out)
        u = Card("Length units")
        self.mm_in = spin(MM_PER_INCH, -1e9, 1e9, 6, "mm"); self.u_out = make_label("")
        u.add_layout(form([("Length", self.mm_in)])); u.add_layout(hbox(make_button("Convert to inches", self._to_inch), stretch_last=True)); u.add(self.u_out)
        return _tab(c, c2, u)

    def _au(self) -> AngleUnit:
        return AngleUnit.DEGREES if self.unit.currentText() == "degrees" else AngleUnit.RADIANS

    def _to_cyl(self) -> None:
        try:
            r = coords.cartesian_to_cylindrical(coords.Cartesian(self.cx.value(), self.cy.value(), self.cz.value()), (self.ox.value(), self.oy.value()), self._au())
            self.c_out.setText(f"r = {r.r:.6f} mm     θ = {r.theta:.6f} {self.unit.currentText()}     z = {r.z:.4f} mm")
        except StudioError as exc:
            self.c_out.setText(f"⚠ {exc}")

    def _to_cart(self) -> None:
        try:
            p = coords.cylindrical_to_cartesian(coords.Cylindrical(self.r.value(), self.th.value(), self.zz.value(), self._au()), (self.ox.value(), self.oy.value()))
            self.c2_out.setText(f"X = {p.x:.6f}     Y = {p.y:.6f}     Z = {p.z:.4f} mm")
        except StudioError as exc:
            self.c2_out.setText(f"⚠ {exc}")

    def _to_inch(self) -> None:
        self.u_out.setText(f"{length_from_mm(self.mm_in.value(), LengthUnit.INCH):.8f} inch")
