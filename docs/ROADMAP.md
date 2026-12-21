# Roadmap
- [x] M0 Audit — `docs/AUDIT.md`
- [x] M1 Core architecture — profile model, SQLite store, settings, logging, Qt main window, navigation, shared design system (`gui/theme.py`, `gui/widgets.py`).
- [x] M2 Coordinate & G-code foundation — 52 passing tests (coords, arcs, lossless round-trip, modal interpreter, validation, architecture guards). Remaining: G53/M206/volumetric-E, G2/G3 in other planes, firmware-retract (G10/G11) modelling.
- [x] M3 Marlin communication (headless): single command queue/worker, safety policy, M115 capabilities, response parsing, mock Marlin built on the shared interpreter, manual control (Cartesian/cylindrical/jog/temps/fan), E-stop. **Not yet: Qt UI wiring, terminal widget, auto temperature polling, print streaming from file, real-hardware validation.**
- [x] M4 OrcaSlicer integration — CLI wrapper verified against a real OrcaSlicer 2.5.4 slice; profile flattening, settings mapping, footer parsing, preview. Remaining: 3D view, plate arrangement/multi-object, 3MF project settings.
- [~] M5 Calibration — formulas + GUI (steps/mm, E steps, flow, volumetric) done and tested. **Not yet: guided measurement wizard, PID/backlash/repeatability procedures, calibration history table.**
- [ ] M6 Engineering lab & reports (pen-plotter mode, thermal/motion tests, CSV/PDF reports) — not started
- [~] M7 Windows release — PyInstaller + GitHub Actions workflow written; Linux build of the same config verified; **Windows build not yet executed by me**.
