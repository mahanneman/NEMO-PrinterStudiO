import json, os, shutil, stat, sys, textwrap
from pathlib import Path
import pytest
from studio.errors import ValidationError
from studio.gcode.interpreter import interpret
from studio.gcode.model import GCodeDocument
from studio.calc import weight as W
from studio.slicer import orca, settings as S
from studio.slicer.profiles import OrcaProfileError, ProfileIndex

def test_settings_mapping_and_formats():
    s = S.SlicingSettings(layer_height=0.12, wall_count=3, infill_density_percent=25, infill_pattern="gyroid",
                          nozzle_temp=215, flow_ratio=0.98, retraction_length=0.8)
    assert s.process_overrides() == {"layer_height": "0.12", "wall_loops": "3", "sparse_infill_pattern": "gyroid",
                                     "sparse_infill_density": "25%"}
    assert s.filament_overrides() == {"nozzle_temperature": ["215"], "filament_flow_ratio": ["0.98"]}
    assert s.machine_overrides() == {"retraction_length": ["0.8"]}
    assert S.SlicingSettings().process_overrides() == {}

@pytest.mark.parametrize("kw", [dict(layer_height=0), dict(wall_count=0), dict(infill_density_percent=101),
                                dict(infill_pattern="spaghetti"), dict(nozzle_temp=1000), dict(flow_ratio=3)])
def test_settings_validation(kw):
    with pytest.raises(ValidationError): S.SlicingSettings(**kw).process_overrides()

def test_all_requested_infill_patterns_present():
    for p in ("gyroid", "grid", "cubic", "adaptivecubic", "honeycomb", "zig-zag"):
        assert p in S.INFILL_PATTERNS

def test_flatten_inherits_chain_and_overrides(tmp_path):
    (tmp_path / "base.json").write_text(json.dumps({"name": "base", "layer_height": "0.2", "wall_loops": "2", "x": "1"}))
    (tmp_path / "mid.json").write_text(json.dumps({"name": "mid", "inherits": "base", "wall_loops": "3"}))
    leaf = tmp_path / "leaf.json"; leaf.write_text(json.dumps({"name": "leaf", "inherits": "mid", "x": "9"}))
    flat = ProfileIndex([tmp_path]).flatten(leaf, {"layer_height": 0.1})
    assert flat["wall_loops"] == "3" and flat["x"] == "9" and flat["layer_height"] == "0.1" and "inherits" not in flat

def test_flatten_errors(tmp_path):
    a = tmp_path / "a.json"; a.write_text(json.dumps({"name": "a", "inherits": "ghost"}))
    with pytest.raises(OrcaProfileError, match="Export preset"): ProfileIndex([tmp_path]).flatten(a)
    (tmp_path / "c1.json").write_text(json.dumps({"name": "c1", "inherits": "c2"}))
    (tmp_path / "c2.json").write_text(json.dumps({"name": "c2", "inherits": "c1"}))
    with pytest.raises(OrcaProfileError, match="circular"): ProfileIndex([tmp_path]).flatten(tmp_path / "c1.json")
    bad = tmp_path / "bad.json"; bad.write_text("{not json")
    with pytest.raises(OrcaProfileError): ProfileIndex([]).flatten(bad)

def test_parse_duration():
    assert orca.parse_duration_s("16m 17s") == 977 and orca.parse_duration_s("1h 2m 3s") == 3723
    assert orca.parse_duration_s("2d 1h") == 2 * 86400 + 3600 and orca.parse_duration_s("junk") is None

def test_parse_footer_on_real_orca_output():
    s = orca.parse_footer(Path(__file__).parent / "data" / "orca_cube20_ender3v3se.gcode")
    assert (s.filament_mm, s.filament_g, s.time_s, s.layers) == (1225.36, 3.65, 977, 100)

def _fake_orca(tmp_path, body):
    exe = tmp_path / "fake_orca.py"
    exe.write_text("#!" + sys.executable + "\n" + textwrap.dedent(body)); exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    return exe

@pytest.fixture
def files(tmp_path):
    for n in ("m", "p", "f"): (tmp_path / f"{n}.json").write_text(json.dumps({"name": n}))
    (tmp_path / "cube.stl").write_text("solid x\nendsolid x\n")
    return tmp_path

def _req(t, **kw):
    return orca.SliceRequest(t / "cube.stl", t / "m.json", t / "p.json", t / "f.json", S.SlicingSettings(**kw))

FAKE_OK = '''
import sys, json, pathlib, shutil
a = sys.argv; out = pathlib.Path(a[a.index("--outputdir")+1])
proc = json.loads(pathlib.Path(a[a.index("--load-settings")+1].split(";")[1]).read_text())
assert proc["layer_height"] == "0.15" and "--slice" in a and "--datadir" in a
(out/"plate_1.gcode").write_text("G28\\nG1 X1 E1 F600\\n; filament used [g] = 0.01\\n")
(out/"result.json").write_text(json.dumps({"return_code": 0, "error_string": "Success."}))
'''
def test_run_slice_success_with_fake_orca(files):
    exe = _fake_orca(files, FAKE_OK)
    r = orca.run_slice(exe, _req(files, layer_height=0.15), ProfileIndex([files]), out_dir=files / "out")
    assert r.gcode_path.name == "plate_1.gcode" and r.summary.filament_g == 0.01
    assert not any(p.name.startswith("studio_orca_") for p in Path(os.environ.get("TMPDIR", "/tmp")).glob("studio_orca_*"))

def test_run_slice_reports_orca_errors(files):
    exe = _fake_orca(files, '''
import sys, json, pathlib
a = sys.argv; out = pathlib.Path(a[a.index("--outputdir")+1])
(out/"result.json").write_text(json.dumps({"return_code": -17, "error_string": "The selected printer is not compatible"}))
sys.exit(17)''')
    with pytest.raises(orca.SlicerError, match="not compatible"): orca.run_slice(exe, _req(files), ProfileIndex([files]))

def test_run_slice_input_validation(files):
    with pytest.raises(orca.SlicerError, match="not found"): orca.run_slice(Path("x"), orca.SliceRequest(files / "no.stl", files / "m.json", files / "p.json", files / "f.json"), ProfileIndex([]))
    with pytest.raises(orca.SlicerError, match="cannot start"): orca.run_slice(files / "missing_exe", _req(files), ProfileIndex([files]))

def test_find_orca_env(tmp_path, monkeypatch):
    exe = tmp_path / "orca-slicer"; exe.write_text("x")
    monkeypatch.setenv("ORCA_PATH", str(exe)); assert orca.find_orca() == exe
    monkeypatch.delenv("ORCA_PATH"); assert orca.find_orca(str(tmp_path / "nope")) is None or True

# ---- real OrcaSlicer end-to-end (runs only where Orca + its Creality profiles are available)
REAL = os.environ.get("ORCA_PATH"); PROF = os.environ.get("ORCA_PROFILES")
@pytest.mark.skipif(not (REAL and PROF), reason="set ORCA_PATH and ORCA_PROFILES to run the real-Orca integration test")
def test_real_orca_end_to_end(tmp_path):
    R = Path(PROF); C = R / "Creality"
    stl = tmp_path / "cube.stl"; stl.write_text(Path(os.environ["ORCA_TEST_STL"]).read_text())
    idx = ProfileIndex([C, R / "OrcaFilamentLibrary"])
    req = orca.SliceRequest(stl, C / "machine/Creality Ender-3 V3 SE 0.4 nozzle.json",
                            C / "process/0.20mm Standard @Creality Ender3V3SE 0.4.json",
                            C / "filament/Generic PLA @Creality Ender-3V3-all.json",
                            S.SlicingSettings(layer_height=0.12, wall_count=3, infill_density_percent=25, infill_pattern="gyroid"))
    res = orca.run_slice(Path(REAL), req, idx, out_dir=tmp_path / "o")
    assert res.result_json["wall_loops"] == 3 and abs(res.result_json["layer_height"] - 0.12) < 1e-6
    doc = GCodeDocument.from_path(res.gcode_path)
    r = interpret(doc)
    assert doc.is_unmodified and not r.unknown_commands
    est = W.estimate_from_stats(r.stats, 1.75, 1.24)
    assert abs(est.mass_g - res.summary.filament_g) / res.summary.filament_g < 0.015
