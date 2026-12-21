import math, random
import pytest
from studio.constants import ROUNDTRIP_TOL_MM, ANGLE_TOL_RAD
from studio.core import coords as C, motion as M
from studio.core.units import AngleUnit, LengthUnit, length_to_mm, length_from_mm, angle_to_rad
from studio.errors import CoordinateError

def test_known_cylindrical_to_cartesian():
    p = C.cylindrical_to_cartesian(C.Cylindrical(10, 90, 5, AngleUnit.DEGREES))
    assert p.x == pytest.approx(0, abs=1e-12) and p.y == pytest.approx(10) and p.z == 5
    p = C.cylindrical_to_cartesian(C.Cylindrical(2, math.pi, 0, AngleUnit.RADIANS))
    assert p.x == pytest.approx(-2) and p.y == pytest.approx(0, abs=1e-12)

def test_degrees_vs_radians_are_distinct():
    a = C.cylindrical_to_cartesian(C.Cylindrical(1, 1, 0, AngleUnit.DEGREES))
    b = C.cylindrical_to_cartesian(C.Cylindrical(1, 1, 0, AngleUnit.RADIANS))
    assert abs(a.x - b.x) > 0.4

def test_origin_offset():
    p = C.cylindrical_to_cartesian(C.Cylindrical(5, 0), origin=(110, 110))
    assert (p.x, p.y) == (115.0, 110.0)

def test_zero_radius_angle_convention():
    c = C.cartesian_to_cylindrical(C.Cartesian(0, 0, 3))
    assert c.r == 0 and c.theta == 0 and c.z == 3

@pytest.mark.parametrize("deg", [0, 45, 90, 180, 270, 359.999999])
def test_angle_boundaries_roundtrip(deg):
    c = C.Cylindrical(7.5, deg, -2, AngleUnit.DEGREES)
    back = C.cartesian_to_cylindrical(C.cylindrical_to_cartesian(c))
    assert back.r == pytest.approx(7.5, abs=ROUNDTRIP_TOL_MM)
    assert math.isclose(angle_to_rad(back.theta, AngleUnit.DEGREES), angle_to_rad(deg, AngleUnit.DEGREES), abs_tol=1e-9)

def test_cartesian_roundtrip_random_all_quadrants():
    rnd = random.Random(1234)
    for _ in range(5000):
        p = C.Cartesian(rnd.uniform(-300, 300), rnd.uniform(-300, 300), rnd.uniform(-10, 300))
        o = (rnd.uniform(-50, 50), rnd.uniform(-50, 50))
        for unit in AngleUnit:
            q = C.cylindrical_to_cartesian(C.cartesian_to_cylindrical(p, o, unit), o)
            assert math.dist(p.as_tuple(), q.as_tuple()) < ROUNDTRIP_TOL_MM * 10

def test_theta_range_normalised():
    for x, y in [(1, -1), (-1, -1), (-1, 1e-18), (1, -1e-300)]:
        t = C.cartesian_to_cylindrical(C.Cartesian(x, y), angle_unit=AngleUnit.RADIANS).theta
        assert 0 <= t < 2 * math.pi

def test_invalid_inputs():
    with pytest.raises(CoordinateError): C.cylindrical_to_cartesian(C.Cylindrical(-1, 0))
    with pytest.raises(CoordinateError): C.cylindrical_to_cartesian(C.Cylindrical(1, float("nan")))
    with pytest.raises(CoordinateError): C.cartesian_to_cylindrical(C.Cartesian(float("inf"), 0))

def test_units_exact():
    assert length_to_mm(1, LengthUnit.INCH) == 25.4
    assert length_from_mm(25.4, LengthUnit.INCH) == pytest.approx(1.0, abs=1e-15)
    assert length_to_mm(3.3, LengthUnit.MM) == 3.3

def test_offsets_and_g92_semantics():
    off = C.offset_after_set_position(machine=50.0, new_logical=0.0)
    assert C.machine_to_logical(50.0, off) == 0.0
    assert C.logical_to_machine(10.0, off) == 60.0

def test_absolute_relative():
    assert C.resolve_axis_target(5, 2, False) == 2
    assert C.resolve_axis_target(5, 2, True) == 7
    assert C.resolve_axis_target(5, -2, True) == 3

def test_limits():
    lim = C.AxisLimits({"X": 0, "Y": 0}, {"X": 200, "Y": 200})
    assert lim.violations({"X": 100, "Y": 200}) == []
    assert len(lim.violations({"X": -0.1, "Y": 201})) == 2
    with pytest.raises(CoordinateError): C.require_within_limits({"X": 300}, lim)

# --- arcs
def test_arc_ij_quarter_ccw():
    a = M.arc_from_center_offsets((1, 0, 0), (0, 1, 0), -1, 0, clockwise=False)
    assert a.radius == pytest.approx(1) and a.sweep == pytest.approx(math.pi / 2)
    assert a.length == pytest.approx(math.pi / 2)

def test_arc_ij_quarter_cw_is_three_quarters_ccw_complement():
    a = M.arc_from_center_offsets((1, 0, 0), (0, 1, 0), -1, 0, clockwise=True)
    assert a.sweep == pytest.approx(-3 * math.pi / 2)

def test_arc_full_circle_when_start_equals_end():
    a = M.arc_from_center_offsets((5, 0, 0), (5, 0, 0), -5, 0, clockwise=False)
    assert a.sweep == pytest.approx(2 * math.pi)

def test_arc_r_matches_ij():
    ij = M.arc_from_center_offsets((1, 0, 0), (0, 1, 0), -1, 0, False)
    r = M.arc_from_radius((1, 0, 0), (0, 1, 0), 1.0, False)
    assert r.center == pytest.approx(ij.center, abs=1e-12) and r.sweep == pytest.approx(ij.sweep)
    big = M.arc_from_radius((1, 0, 0), (0, 1, 0), -1.0, False)  # negative R -> major arc
    assert abs(big.sweep) == pytest.approx(3 * math.pi / 2)

def test_arc_tessellation_accuracy_and_endpoints():
    a = M.arc_from_center_offsets((10, 0, 0), (0, 10, 2), -10, 0, False)
    pts = a.points(0.005)
    assert pts[0] == a.start and pts[-1] == a.end
    assert all(abs(math.hypot(p[0], p[1]) - 10) < 1e-9 for p in pts)
    mid = [((p[0] + q[0]) / 2, (p[1] + q[1]) / 2) for p, q in zip(pts, pts[1:])]
    assert all(10 - math.hypot(*m) <= 0.005 + 1e-9 for m in mid)
    assert a.length == pytest.approx(math.hypot(10 * math.pi / 2, 2))

def test_arc_errors():
    with pytest.raises(CoordinateError): M.arc_from_center_offsets((0, 0, 0), (1, 0, 0), 0, 0, True)
    with pytest.raises(CoordinateError): M.arc_from_center_offsets((1, 0, 0), (5, 0, 0), -1, 0, True)
    with pytest.raises(CoordinateError): M.arc_from_radius((0, 0, 0), (10, 0, 0), 1, True)
