import time
from pathlib import Path
import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox
from studio.comm.job import PrintJob, preflight
from studio.comm.session import CommError
from studio.gcode.model import GCodeDocument
from studio.gui.context import AppContext
from studio.gui.main_window import MainWindow
from studio.gui.theme import stylesheet
from studio.profiles.model import PrinterProfile

DATA = Path(__file__).parent / "data" / "orca_cube20_ender3v3se.gcode"

@pytest.fixture(scope="session")
def app():
    a = QApplication.instance() or QApplication([]); a.setStyleSheet(stylesheet()); return a

@pytest.fixture
def win(app, tmp_path, monkeypatch):
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: None)
    ctx = AppContext(tmp_path / "gui.db")
    ctx.profile.axis_min.update({"X": -5.0, "Y": -5.0}); ctx.set_profile(ctx.profile)   # Orca prime line sits at X=-2.4
    w = MainWindow(ctx); w.show()
    yield w
    ctx.disconnect_printer()

def pump(app, secs=0.3):
    end = time.time() + secs
    while time.time() < end: app.processEvents(); time.sleep(0.01)

def wait(app, cond, secs=10):
    end = time.time() + secs
    while time.time() < end:
        app.processEvents()
        if cond(): return True
        time.sleep(0.01)
    return False

def test_window_builds_all_pages(win):
    assert set(win.pages) == {"connection", "control", "gcode", "slicer", "calc", "profile"} and win.stack.count() == 6

def test_simulator_connect_home_move_cylindrical_and_state_labels(win, app):
    ctx, ctrl = win.ctx, win.pages["control"]
    ctx.connect_mock(); assert ctx.connected
    ctrl._home(""); assert wait(app, lambda: ctx.session.state.homed == frozenset("XYZ"))
    ctrl.r.setValue(50); ctrl.theta.setValue(90); ctrl.cz.setValue(10); ctrl.ox.setValue(100); ctrl.oy.setValue(100)
    assert "Y 150.0000" in ctrl.cyl_out.text()
    ctrl._go_cyl()
    assert wait(app, lambda: ctx.session.state.commanded_position["Y"] == pytest.approx(150, abs=1e-6))
    ctx.send("M114"); assert wait(app, lambda: ctx.session.state.firmware_position and ctx.session.state.firmware_position["Y"] == pytest.approx(150, abs=0.01))
    ctrl.refresh_state()
    t = ctrl.state_lbl.text()
    assert "not available" in t and "Commanded" in t and "Firmware reported" in t

def test_move_blocked_before_home_reports_in_terminal(win, app):
    ctx, ctrl = win.ctx, win.pages["control"]; ctx.connect_mock()
    ctrl.x.setValue(20); ctrl._go_cart(); pump(app)
    assert "not homed" in ctrl.log.toPlainText()

def test_terminal_unknown_command_needs_confirmation_then_sends(win, app):
    ctx = win.ctx; ctx.connect_mock()
    ctx.send("M9999"); assert wait(app, lambda: "M9999" in "".join(ctx.session.transport.received))   # question() patched to Yes

def test_estop_button_halts_and_blocks(win, app):
    ctx = win.ctx; ctx.connect_mock(); ctx.send("M105"); pump(app)
    win.estop.click(); pump(app)
    assert ctx.session.state.halted and "M112" in ctx.session.transport.received
    ctx.send("G28"); pump(app); assert "halted" in win.pages["control"].log.toPlainText()

def test_load_orca_gcode_preview_stats_and_validation_table(win, app):
    ctx, gp = win.ctx, win.pages["gcode"]
    gp.load(DATA)
    assert ctx.doc.is_unmodified and ctx.result.stats.move_count > 10000
    assert len(gp.view.zs) >= 100 and gp.slider.maximum() == len(gp.view.zs) - 1
    assert "Net filament: 1220" in gp.stats_lbl.text() and "Print time range" in gp.stats_lbl.text()
    assert gp.table.rowCount() == 0                      # clean file, no diagnostics with a suitable profile
    gp.slider.setValue(10); gp.view.show_travel = True
    pix = gp.view.grab(); assert not pix.isNull()      # painting a layer does not crash

def test_profile_change_revalidates_loaded_gcode(win, app):
    ctx, gp = win.ctx, win.pages["gcode"]; gp.load(DATA)
    p = ctx.profile; p.axis_min["X"] = 0.0; ctx.set_profile(p)
    assert gp.table.rowCount() > 0 and "LIMIT_EXCEEDED" in gp.table.item(0, 2).text()

def test_weight_calculator_matches_orca_numbers(win, app):
    ctx, cp = win.ctx, win.pages["calc"]
    win.pages["gcode"].load(DATA)
    cp._from_gcode(); cp.waste.setValue(0); cp.purge.setValue(0); cp.price.setValue(0); cp._calc_weight()
    txt = cp.w_out.text()
    mass = float(txt.split("Final weight:")[1].split("g")[0])
    assert mass == pytest.approx(3.65, rel=0.01)          # OrcaSlicer reports 3.65 g for this file
    cp.rev_g.setValue(100); cp._calc_len(); assert "m of filament" in cp.rev_out.text()

def test_calibration_tab_valid_and_invalid_input(win, app):
    cp = win.pages["calc"]
    cp.a_old.setValue(80); cp.a_cmd.setValue(100); cp.a_meas.setValue(98); cp._show(cp._axis_prop, cp.a_out)
    assert "81.6327" in cp.a_out.text() and "M92 X81.63265" in cp.a_out.text()
    cp.a_meas.setValue(0.0); cp._show(cp._axis_prop, cp.a_out); assert "⚠" in cp.a_out.text()
    cp.a_meas.setValue(98); cp._apply(cp._axis_prop)
    assert win.ctx.profile.steps_per_mm["X"] == pytest.approx(81.632653, rel=1e-6)   # shared profile updated

def test_converters(win):
    cp = win.pages["calc"]
    cp.cx.setValue(10); cp.cy.setValue(10); cp.ox.setValue(0); cp.oy.setValue(0); cp._to_cyl()
    assert "r = 14.142136" in cp.c_out.text() and "45.000000 degrees" in cp.c_out.text()
    cp.r.setValue(10); cp.th.setValue(180); cp.zz.setValue(0); cp._to_cart(); assert "X = -10.000000" in cp.c2_out.text()
    cp._to_inch(); assert "1.00000000 inch" in cp.u_out.text()

def test_profile_page_roundtrip(win, app):
    pp = win.pages["profile"]; pp.t_hot.setValue(260); pp._save()
    assert win.ctx.profiles.load(win.ctx.profile.name).max_hotend_temp == 260

# ---- whole real Orca file streamed to the simulated printer
def test_preflight_on_real_orca_file():
    doc = GCodeDocument.from_path(DATA)
    ok = PrinterProfile("p", axis_min={"X": -5, "Y": -5, "Z": 0}, axis_max={"X": 220, "Y": 220, "Z": 250})
    pf = preflight(doc, ok); assert pf.ok and not pf.permanent and not pf.unknown and pf.command_count > 12000
    tight = PrinterProfile("t", axis_max={"X": 220, "Y": 220, "Z": 250})
    assert not preflight(doc, tight).ok

def test_preflight_blocks_permanent_unknown_and_estop():
    prof = PrinterProfile("p")
    doc = GCodeDocument.from_text("G28\nM500\nQ9\nM9999\nM112\n")
    pf = preflight(doc, prof); assert "M500" in pf.permanent and "M9999" in pf.unknown and any("M112" in e for e in pf.errors)

def test_print_job_streams_real_file_to_mock_and_can_cancel(win, app):
    ctx = win.ctx; ctx.connect_mock(); doc = GCodeDocument.from_path(DATA)
    job = PrintJob(ctx.session, doc); job.start(ctx.profile)
    assert job.finished.wait(120) and job.error is None and job.sent == job.total
    fw = ctx.session.transport.fw
    assert fw.stats.move_count > 10000                        # mock firmware executed the same moves
    assert fw.stats.filament_extruded_mm - fw.stats.filament_retracted_mm == pytest.approx(1220.16, abs=0.5)

def test_job_refuses_when_preflight_fails(win):
    ctx = win.ctx; ctx.connect_mock()
    with pytest.raises(CommError, match="permission"): PrintJob(ctx.session, GCodeDocument.from_text("G28\nM500\n")).start(ctx.profile)
    with pytest.raises(CommError, match="unknown"): PrintJob(ctx.session, GCodeDocument.from_text("G28\nM9999\n")).start(ctx.profile)

def test_job_pause_and_cancel(win, app):
    ctx = win.ctx; ctx.connect_mock()
    doc = GCodeDocument.from_text("G28\n" + "".join(f"G1 X{i % 100} F6000\n" for i in range(3000)))
    job = PrintJob(ctx.session, doc); job.start(ctx.profile); time.sleep(0.05)
    job.pause(); time.sleep(0.2); n = job.sent; time.sleep(0.2); assert job.sent == n and job.paused
    job.resume(); time.sleep(0.05); job.cancel()
    assert job.finished.wait(10) and job.error == "cancelled" and job.sent < job.total
