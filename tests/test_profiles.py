import pytest
from studio.errors import ProfileError
from studio.profiles.model import PrinterProfile, Kinematics
from studio.profiles.store import Database, ProfileStore, SettingsStore
from studio.gcode.model import GCodeDocument
from studio.gcode.validate import validate

def test_profile_roundtrip_store(tmp_path):
    db = Database(tmp_path / "t.db"); st = ProfileStore(db)
    p = PrinterProfile("Ender", kinematics=Kinematics.COREXY)
    st.save(p)
    assert st.names() == ["Ender"] and st.load("Ender") == p
    p.steps_per_mm["E"] = 400.0; st.save(p)
    assert st.load("Ender").steps_per_mm["E"] == 400.0
    st.delete("Ender"); assert st.names() == []
    with pytest.raises(ProfileError): st.load("Ender")

def test_profile_validation():
    for bad in (dict(name=" "), dict(name="x", firmware="klipper"), dict(name="x", baud_rate=0),
                dict(name="x", axis_max={"X": -1, "Y": 10, "Z": 10}), dict(name="x", steps_per_mm={"X": 0})):
        with pytest.raises(ProfileError): PrinterProfile(**bad).validate()

def test_settings_and_persistence(tmp_path):
    path = tmp_path / "s.db"
    SettingsStore(Database(path)).set("orca_path", "C:/Orca/orca-slicer.exe")
    assert SettingsStore(Database(path)).get("orca_path") == "C:/Orca/orca-slicer.exe"
    assert SettingsStore(Database(path)).get("missing", "d") == "d"

def test_profile_drives_interpreter_single_source():
    p = PrinterProfile("P", axis_max={"X": 100, "Y": 100, "Z": 100})
    rep = validate(GCodeDocument.from_text("G28\nG1 X150\n"), p.interpreter_config())
    assert not rep.ok

def test_newer_schema_rejected(tmp_path):
    import sqlite3
    path = tmp_path / "n.db"; c = sqlite3.connect(path); c.execute("PRAGMA user_version=99"); c.commit(); c.close()
    with pytest.raises(ProfileError): Database(path)
