# Milestone 0 — Repository & Environment Audit

Audit date: 2026-12-19. Snapshots: OrcaSlicer `1d4914fc` (2026-12-19), PrusaSlicer `e45e1e9` (2026-12-16), Printrun `ecd260f` (2026-08-05).

## Environment
Sandbox: Linux x86_64, Python 3.12, git 2.43, 1 core / 3 GB RAM. **Windows is the target but not available here**: the `.exe` build,
Qt GUI visual checks, real serial hardware and the Orca binary run must be done on a Windows machine (see TODO.md).

## Licences (decision-relevant)
| Project | Licence | Consequence |
|---|---|---|
| OrcaSlicer | AGPL-3.0 | Use only as a **separate process** (CLI). Do not link or copy source. |
| PrusaSlicer | AGPL-3.0 | Reference only (profiles, algorithm ideas). No code copied. |
| Printrun | GPL-3.0 | Code may be reused; resulting app must be GPL-3.0-or-later. |
Project licence chosen: **GPL-3.0-or-later** (AGPL-compatible, satisfies Printrun reuse). Running Orca as a subprocess keeps it an "aggregate", not a derivative.

## Reusable components
* **OrcaSlicer CLI** (`src/OrcaSlicer.cpp`): `--slice`, `--load-settings`, `--load-filaments`, `--outputdir`, `--export-3mf`. Stable enough for integration.
  Config keys are defined in `src/libslic3r/PrintConfig.cpp`; `sparse_infill_pattern` has 23 values (rectilinear, alignedrectilinear, zigzag,
  crosszag, lockedzag, line, grid, triangles, cubic, adaptivecubic, quartercubic, supportcubic, lightning, honeycomb, 3dhoneycomb, crosshatch,
  tpmsd, tpmsfk, gyroid, concentric, hilbertcurve, archimedeanchords, octagramspiral) — **all requested patterns exist**.
  `resources/profiles/` ships 149 vendor profile directories usable as import sources.
* **Printrun**: GUI is wxPython (not reusable with PySide6). `printcore.py` (893 lines) has useful serial protocol logic
  (line numbering, checksum, resend, online detection) **but imports `printrun.gcoder` (its own G-code parser, with Cython extension) and
  `printrun.utils`**.
  **Decision:** do not embed `printcore`. That would introduce a second G-code engine, violating Single Source of Truth. Milestone 3 writes
  a thin PySide-independent pyserial sender (single command queue) modelled on printcore's protocol behaviour; any copied logic carries GPL attribution.
* **PrusaSlicer**: reference only.

## Risks
1. Orca CLI behaviour/flags change between releases → pin tested version, detect via `--help`, integration tests skip when binary absent.
2. Real-hardware behaviour (Marlin builds differ) → capability registry driven by `M115`; everything verified against a mock first.
3. Windows packaging (PySide6 + PyInstaller) cannot be validated in this sandbox.
4. E-axis semantics under G20, G90/G91 vs M82/M83 are firmware-version dependent → documented in `interpreter.py`, tested, to be confirmed against target Marlin build.
5. 3D toolpath view performance for multi-million-move files → streaming `iter_moves` exists; renderer will decimate.

## Dependency map
`constants → errors → core.units → core.coords/core.motion → gcode.model(registry) → gcode.interpreter → gcode.validate`
`profiles.model (uses core.coords, gcode.interpreter.InterpreterConfig) → profiles.store (sqlite)`
GUI, communication, slicer, calibration will depend on these and never the reverse (enforced by `tests/test_architecture.py`).
