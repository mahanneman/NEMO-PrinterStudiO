# Architecture (living document)

Layering (arrows = "may import"): GUI → services (comm, slicer, calibration) → gcode → core → constants/errors. Nothing lower imports higher.

| Concern | Single authoritative module |
|---|---|
| Unit constants/tolerances | `studio/constants.py` |
| Unit conversion | `core/units.py` |
| Cartesian/cylindrical, offsets, abs/rel, limits | `core/coords.py` |
| Distances, arc geometry | `core/motion.py` |
| G-code parse / lossless serialise / edit | `gcode/model.py` |
| Marlin command knowledge | `gcode/registry.py` |
| G-code semantics (modal state, moves, stats, diagnostics) | `gcode/interpreter.py` |
| Validation | `gcode/validate.py` (thin wrapper over interpreter) |
| Printer description & derived configs | `profiles/model.py` |
| Persistence | `profiles/store.py` |

Key design decisions
* **Lossless G-code**: each line stores raw text + EOL; unmodified documents re-serialise byte-identically (non-UTF-8 bytes preserved via surrogateescape). Edits are text-level on single lines/words and the line is re-parsed.
* **Machine-space moves**: interpreter emits moves in machine coordinates, so G92 never distorts previews.
* **Kinematics**: G-code space is Cartesian; CoreXY/Delta conversion is firmware's job. Profile records kinematics for UI/limits only.
* **Cylindrical input** is converted in `coords.py` before any G0/G1 is produced.
* Interpreter is streaming-capable (`iter_moves`) for large files.

## Communication layer (M3)
| Concern | Authoritative module |
|---|---|
| G-code text emission / number format | `gcode/emit.py` |
| Firmware reply parsing | `comm/protocol.py` |
| Command -> required capability | `comm/capabilities.py` |
| Pre-send safety rules | `comm/safety.py` |
| Queue, worker, state, E-stop | `comm/session.py` |
| Manual moves (Cartesian/cylindrical/jog) | `comm/manual.py` |
| Serial/mock links | `comm/transport.py`, `comm/mock.py` |
State is deliberately split: `commanded_position` (shared interpreter, queue order) / `firmware_position` (M114 estimate) / `measured_position` (always None). Mock printer reuses the shared interpreter so firmware simulation cannot diverge.
