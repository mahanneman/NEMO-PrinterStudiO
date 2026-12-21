from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QGridLayout, QHBoxLayout, QLineEdit, QSlider, QTabWidget, QVBoxLayout, QWidget
from PySide6.QtCore import Qt

from ...core.coords import Cylindrical
from ...core.units import AngleUnit
from ...errors import StudioError
from ..charts import LineChart
from ..context import AppContext
from ..widgets import Card, LogView, form, hbox, make_button, make_label, page_scaffold, spin

STEPS = ["0.1", "1", "10", "50", "100"]


class ControlPage:
    def __init__(self, ctx: AppContext):
        self.ctx = ctx
        self.widget, lay = page_scaffold("Printer control", "Every button below sends through the same safety-checked command queue.")
        cols = QHBoxLayout(); cols.setSpacing(14); lay.addLayout(cols, 1)
        left, right = QVBoxLayout(), QVBoxLayout(); cols.addLayout(left, 5); cols.addLayout(right, 6)

        # --- jog / home
        jog = Card("Manual movement")
        self.step = QComboBox(); self.step.addItems(STEPS); self.step.setCurrentText("10")
        self.feed = spin(3000, 10, 30000, 0, "mm/min", 100)
        jog.add_layout(form([("Step (mm)", self.step), ("Feedrate", self.feed)]))
        g = QGridLayout(); g.setSpacing(6)
        for text, ax, sign, r, c in (("Y+", "Y", 1, 0, 1), ("X−", "X", -1, 1, 0), ("X+", "X", 1, 1, 2), ("Y−", "Y", -1, 2, 1),
                                     ("Z+", "Z", 1, 0, 4), ("Z−", "Z", -1, 2, 4)):
            g.addWidget(make_button(text, lambda a=ax, s=sign: self._jog(a, s)), r, c)
        g.addWidget(make_button("Home XY", lambda: self._home("XY")), 1, 1)
        g.addWidget(make_button("Home Z", lambda: self._home("Z")), 1, 4)
        jog.add_layout(g)
        jog.add_layout(hbox(make_button("Home all", lambda: self._home(""), "primary"),
                            make_button("Extrude", lambda: self._jog("E", 1)), make_button("Retract", lambda: self._jog("E", -1)),
                            make_button("Motors off", lambda: self.ctx.send("M84", self.widget)), stretch_last=True))
        left.addWidget(jog)

        # --- go to position (Cartesian / cylindrical)
        goto = Card("Go to position")
        tabs = QTabWidget()
        cw = QWidget(); cl = QVBoxLayout(cw)
        self.x, self.y, self.z = spin(0, -1000, 1000, 3, "mm"), spin(0, -1000, 1000, 3, "mm"), spin(10, -1000, 1000, 3, "mm")
        cl.addLayout(form([("X", self.x), ("Y", self.y), ("Z", self.z)]))
        cl.addLayout(hbox(make_button("Go (Cartesian)", self._go_cart, "primary"), stretch_last=True))
        tabs.addTab(cw, "Cartesian")
        yw = QWidget(); yl = QVBoxLayout(yw)
        self.r, self.theta, self.cz = spin(50, 0, 2000, 3, "mm"), spin(0, -3600, 3600, 3, "°"), spin(10, -1000, 1000, 3, "mm")
        self.ox, self.oy = spin(110, -1000, 1000, 3, "mm"), spin(110, -1000, 1000, 3, "mm")
        yl.addLayout(form([("r", self.r), ("θ (degrees)", self.theta), ("Z", self.cz), ("Axis origin X", self.ox), ("Axis origin Y", self.oy)]))
        self.cyl_out = make_label("", "muted"); yl.addWidget(self.cyl_out)
        yl.addLayout(hbox(make_button("Go (Cylindrical)", self._go_cyl, "primary"), stretch_last=True))
        tabs.addTab(yw, "Cylindrical")
        goto.add(tabs)
        left.addWidget(goto)

        # --- temperatures
        th = Card("Temperature & fan")
        self.hot, self.bed = spin(200, 0, 400, 0, "°C"), spin(60, 0, 150, 0, "°C")
        th.add_layout(form([("Hotend", self.hot), ("Bed", self.bed)]))
        th.add_layout(hbox(make_button("Set hotend", lambda: self._call(lambda m: m.set_hotend(self.hot.value()))),
                           make_button("Set bed", lambda: self._call(lambda m: m.set_bed(self.bed.value()))),
                           make_button("All heaters off", self._heaters_off), stretch_last=True))
        self.fan = QSlider(Qt.Horizontal); self.fan.setRange(0, 255)
        self.fan.sliderReleased.connect(lambda: self._call(lambda m: m.set_fan(self.fan.value())))
        th.add_layout(form([("Fan (0–255)", self.fan)]))
        left.addWidget(th); left.addStretch(1)

        # --- right: state, chart, terminal
        st = Card("Position & state")
        self.state_lbl = make_label("Not connected"); st.add(self.state_lbl)
        right.addWidget(st)
        self.chart = LineChart({"Hotend": "#f87171", "Hotend target": "#7f1d1d", "Bed": "#60a5fa", "Bed target": "#1e3a8a"})
        tc = Card("Temperatures"); tc.add(self.chart); right.addWidget(tc)
        term = Card("Terminal")
        self.log = LogView(); term.add(self.log)
        self.cmd = QLineEdit(); self.cmd.setPlaceholderText("Type G-code, e.g. M105 — Enter to send")
        self.cmd.returnPressed.connect(self._send_cmd)
        term.add(self.cmd); right.addWidget(term, 1)

        ctx.terminal.connect(self.log.log)
        ctx.state_updated.connect(self.refresh_state)
        ctx.connection_changed.connect(lambda _c: self.refresh_state())
        self.theta.valueChanged.connect(self._preview_cyl)
        for w in (self.r, self.cz, self.ox, self.oy):
            w.valueChanged.connect(self._preview_cyl)
        self._preview_cyl()

    # -- actions (all go through ManualControl / AppContext.send) -------------------------------
    def _call(self, fn) -> None:
        if not self.ctx.manual:
            self.ctx.terminal.emit("! not connected"); return
        try:
            fut = fn(self.ctx.manual)
            fut.add_done_callback(lambda f: self.ctx._done("manual", f))
        except StudioError as exc:
            self.ctx.terminal.emit(f"! blocked: {exc}")

    def _jog(self, axis: str, sign: int) -> None:
        self._call(lambda m: m.jog(axis, sign * float(self.step.currentText()), self.feed.value()))

    def _home(self, axes: str) -> None:
        self._call(lambda m: m.home(axes))

    def _go_cart(self) -> None:
        self._call(lambda m: m.move_to(self.x.value(), self.y.value(), self.z.value(), self.feed.value()))

    def _cyl(self) -> Cylindrical:
        return Cylindrical(self.r.value(), self.theta.value(), self.cz.value(), AngleUnit.DEGREES)

    def _go_cyl(self) -> None:
        self._call(lambda m: m.move_to_cylindrical(self._cyl(), (self.ox.value(), self.oy.value()), self.feed.value()))

    def _preview_cyl(self) -> None:
        from ...core.coords import cylindrical_to_cartesian
        try:
            p = cylindrical_to_cartesian(self._cyl(), (self.ox.value(), self.oy.value()))
            self.cyl_out.setText(f"→ Cartesian  X {p.x:.4f}   Y {p.y:.4f}   Z {p.z:.4f} mm")
        except StudioError as exc:
            self.cyl_out.setText(str(exc))

    def _heaters_off(self) -> None:
        self._call(lambda m: m.set_hotend(0)); self._call(lambda m: m.set_bed(0))

    def _send_cmd(self) -> None:
        text = self.cmd.text().strip()
        if text:
            self.ctx.send(text, self.widget); self.cmd.clear()

    def refresh_state(self) -> None:
        if not self.ctx.session:
            self.state_lbl.setText("Not connected"); return
        s = self.ctx.session.state
        f = lambda d: "—" if not d else "   ".join(f"{a} {d[a]:.2f}" for a in ("X", "Y", "Z", "E") if a in d)
        t = s.temperatures
        tt = lambda k: f"{t[k].actual:.1f} / {t[k].target or 0:.0f} °C" if k in t else "—"
        self.state_lbl.setText(
            f"Commanded (queued):   {f(s.commanded_position)}\n"
            f"Firmware reported (M114, an estimate):   {f(s.firmware_position)}\n"
            f"Physically measured:   not available — requires an external measurement\n"
            f"Homed axes: {''.join(sorted(s.homed)) or 'none'}      Hotend {tt('T')}      Bed {tt('B')}"
            + ("\n⚠ PRINTER HALTED" if s.halted else ""))
        if "T" in t and "B" in t:
            self.chart.add({"Hotend": t["T"].actual, "Hotend target": t["T"].target or 0, "Bed": t["B"].actual, "Bed target": t["B"].target or 0})
