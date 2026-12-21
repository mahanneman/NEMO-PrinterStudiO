# Testing
Run: `pip install pytest && pytest` (from repo root; `pyproject.toml` sets `pythonpath=src`).
Current: **127 tests (126 + 1 real-Orca test that runs when ORCA_PATH/ORCA_PROFILES/ORCA_TEST_STL are set).**
* `test_coords.py` — known values, deg/rad distinction, boundary angles, 5000-point random round-trips (<1e-8 mm), offsets/G92, limits, arc geometry vs analytic results, error paths.
* `test_gcode.py` — byte-exact round-trip (CRLF/CR/odd bytes/fuzz 2000 cases/200k-line file), comment & unknown preservation, targeted edits, Marlin modal semantics (G90/G91/M82/M83, G92, G28, G20), arcs, stats, validation diagnostics, preview/validation sharing one interpretation.
* `test_profiles.py` — profile validation, SQLite round-trip, schema-version guard, profile→interpreter config.
* `test_architecture.py` — guards: 25.4 only in constants, trig only in core, G-code regex only in model, no GUI/serial in core.
Tolerances: `constants.py`. Results are never rounded to pass tests.
Known limits: no real-hardware or real-Orca tests yet; numerical references are analytic (not from a physical machine).
* `test_comm.py` — response classification, temperature/position/endstop/M115 parsing, number emission, session vs mock: homing gate, limit blocking, cylindrical moves via coordinate engine, jog, relative-mode normalisation, temp limits, confirmation of dangerous/unknown commands, capability gate, firmware error vs ack, timeout, emergency stop (bypasses queue, cancels pending, blocks further commands), 20-thread concurrent submit, pyserial loopback.
* `test_calc.py` — filament/mass/cost formulas, calibration formulas, validation; **regression against a real OrcaSlicer 2.5.4 G-code** (net filament within 0.5 %, weight within 1 %, time range brackets Orca's estimate).
* `test_devices.py` — USB chip/driver identification, PnP JSON parsing, baud autodetect, connect retries after board reset.
* `test_slicer.py` — settings mapping/validation, profile flattening, fake-Orca process tests, **real Orca end-to-end** (env-gated).
* `test_gui.py` — offscreen Qt: all pages build, simulator connect/home/cylindrical move, safety messages, E-stop, G-code load/preview/validation, calculator vs Orca numbers, profile edits, preflight, full real file streamed to the mock printer, pause/cancel.
Run real-Orca test: `ORCA_PATH=... ORCA_PROFILES=<Orca repo>/resources/profiles ORCA_TEST_STL=cube.stl pytest`.
Not covered: real printers, Windows GUI rendering, real Windows drivers, 3MF slicing.
