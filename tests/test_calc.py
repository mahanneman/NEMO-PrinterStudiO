import math, re
from pathlib import Path
import pytest
from studio.calc import calibration as K, timing, weight as W
from studio.errors import ValidationError
from studio.gcode.interpreter import interpret
from studio.gcode.model import GCodeDocument

DATA = Path(__file__).parent / "data" / "orca_cube20_ender3v3se.gcode"

def test_filament_reference_values():
    # 1 m of 1.75 mm: area = pi*0.875^2 = 2.405282 mm2 -> 2405.282 mm3
    assert W.filament_volume_mm3(1000, 1.75) == pytest.approx(2405.2819, rel=1e-6)
    assert W.filament_mass_g(1000, 1.75, 1.24) == pytest.approx(2.98254, rel=1e-5)
    assert W.filament_mass_g(1000, 2.85, 1.27) == pytest.approx(8.1022, rel=1e-4)

def test_mass_length_inverse():
    for d, rho, g in [(1.75, 1.24, 37.5), (2.85, 1.04, 1.0)]:
        L = W.filament_length_for_mass_mm(g, d, rho)
        assert W.filament_mass_g(L, d, rho) == pytest.approx(g, rel=1e-12)

def test_estimate_allowances_and_cost():
    e = W.estimate(1000, 1.75, 1.24, price_per_kg=20, waste_percent=10, extra_purge_g=1.0,
                   print_time_s=3600, power_w=150, price_per_kwh=0.2)
    mass = 2.98254 * 1.1 + 1.0
    assert e.mass_g == pytest.approx(mass, rel=1e-4)
    assert e.material_cost == pytest.approx(mass / 1000 * 20, rel=1e-4)
    assert e.energy_cost == pytest.approx(0.15 * 0.2) and e.total_cost == pytest.approx(e.material_cost + e.energy_cost)

@pytest.mark.parametrize("bad", [(-1, 1.75, 1.24), (10, 0, 1.24), (10, 1.75, 0), (float("nan"), 1.75, 1.24)])
def test_weight_rejects_invalid(bad):
    with pytest.raises(ValidationError): W.filament_mass_g(*bad)

def test_calibration_formulas_reference():
    p = K.axis_steps("x", 80.0, 100.0, 98.0)               # printed short -> more steps
    assert p.new == pytest.approx(81.632653, rel=1e-7) and p.error_percent == pytest.approx(-2.0)
    assert p.gcode == "M92 X81.63265"
    e = K.extruder_steps(93.0, 100.0, 96.5)
    assert e.new == pytest.approx(96.3730570, rel=1e-7) and e.gcode.startswith("M92 E96.37306")
    f = K.flow_percent(100.0, 0.45, 0.48)
    assert f.new == pytest.approx(93.75) and f.gcode == "M221 S93.75"

def test_calibration_validation():
    for args in [(80, 0, 98), (80, 100, 0), (80, 100, -5), (0, 100, 98), (80, 100, float("inf"))]:
        with pytest.raises(ValidationError): K.axis_steps("X", *args)
    with pytest.raises(ValidationError, match="re-check"): K.axis_steps("X", 80, 100, 40)   # +150%
    assert K.axis_steps("X", 80, 100, 40, allow_large=True).new == pytest.approx(200)
    with pytest.raises(ValidationError): K.axis_steps("E", 80, 100, 99)
    assert K.axis_steps("Y", 80, 100, 90).warnings   # >5% warns

def test_volumetric_flow():
    a = K.line_area_mm2(0.42, 0.2)
    assert a == pytest.approx(0.22 * 0.2 + math.pi * 0.01)
    assert K.volumetric_flow_mm3_s(100, 0.42, 0.2) == pytest.approx(100 * a)
    assert K.max_speed_mm_s(15, 0.42, 0.2) == pytest.approx(15 / a)

def test_time_range_math():
    from studio.gcode.model import GCodeDocument
    r = interpret(GCodeDocument.from_text("G28\nG1 X100 F6000\n"))
    lo, hi = timing.time_range_s(r.moves, 1000)   # v=100 mm/s, d=100
    assert lo == pytest.approx(1.0) and hi == pytest.approx(1.0 + 0.1)
    r = interpret(GCodeDocument.from_text("G28\nG1 X1 F6000\n"))   # too short to reach speed: 2*sqrt(d/a)
    assert timing.time_range_s(r.moves, 1000)[1] == pytest.approx(2 * math.sqrt(1 / 1000))
    assert timing.format_duration(3725) == "1h 02m 05s"

# ---- regression against a REAL OrcaSlicer 2.5.4 slice (20 mm cube, Ender-3 V3 SE, 0.20 mm, PLA)
@pytest.fixture(scope="module")
def orca():
    doc = GCodeDocument.from_path(DATA)
    txt = DATA.read_text()
    g = lambda k: float(re.search(rf"^; {re.escape(k)} = ([\d.]+)", txt, re.M).group(1))
    return doc, interpret(doc), dict(mm=g("filament used [mm]"), g=g("filament used [g]"), cm3=g("filament used [cm3]"))

def test_net_filament_matches_orca_within_half_percent(orca):
    doc, r, ref = orca
    net = W.net_filament_mm(r.stats)
    assert abs(net - ref["mm"]) / ref["mm"] < 0.005
    # the naive "sum of positive E" is ~19% too high: proves why net (minus retractions) is required
    assert (r.stats.filament_extruded_mm - ref["mm"]) / ref["mm"] > 0.15

def test_weight_matches_orca_within_one_percent(orca):
    doc, r, ref = orca
    est = W.estimate_from_stats(r.stats, 1.75, 1.24)
    assert abs(est.mass_g - ref["g"]) / ref["g"] < 0.01
    assert abs(est.volume_cm3 - ref["cm3"]) / ref["cm3"] < 0.01

def test_orca_file_is_clean_and_lossless(orca):
    doc, r, _ = orca
    assert doc.is_unmodified and not r.unknown_commands
    assert r.stats.bbox_max[2] == pytest.approx(20.0, abs=11)  # includes lift/priming; sanity only

def test_time_range_brackets_orca_estimate(orca):
    doc, r, _ = orca
    lo, hi = timing.time_range_s(r.moves, 2500)
    orca_s = 16 * 60 + 17
    assert lo < orca_s < hi, (lo, orca_s, hi)
