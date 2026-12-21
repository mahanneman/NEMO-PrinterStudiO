# Integration notes
* OrcaSlicer: external process only (AGPL). Planned contract: `orca-slicer --slice 0 --load-settings "machine.json;process.json" --load-filaments filament.json --outputdir <dir> model.stl`, output G-code → `GCodeDocument.from_path`. Flags to be verified on the installed version (M4).
* Printrun: reference for serial protocol only; `printcore` NOT embedded (it brings its own G-code parser).
* Every G-code consumer (preview, validator, stats, sender) must call `studio.gcode.interpreter`. Every coordinate conversion must call `studio.core.coords`.
