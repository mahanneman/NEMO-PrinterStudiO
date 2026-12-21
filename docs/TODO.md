# TODO (priority order)
1. **Run the Windows build** (GitHub Actions or build_windows.bat) and test on a real Windows PC + real Marlin printer (serial timing, DTR reset, drivers).
2. Calibration wizard UI with guided measurement steps + calibration history table (schema v2); PID (M303), backlash, repeatability.
3. Engineering lab: pen-plotter mode (safe Z, offsets), motion/thermal tests, CSV/PDF reports.
4. Slicer: 3MF projects, multiple objects/arrange, read profiles straight from an installed Orca, G-code header/filament weight comparison in UI.
5. Interpreter gaps: G53, M206, M200 volumetric, G10/G11, M220/M221, non-XY arcs, per-layer stats. Optional 3D preview (OpenGL deliberately avoided for driver safety).
6. Line numbers/checksums + resend handling for noisy serial links.
