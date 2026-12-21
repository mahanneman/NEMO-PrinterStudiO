
"""OrcaSlicer integration: external process only (AGPL), driven through its documented CLI.

Verified against OrcaSlicer 2.5.4: success is judged from the return code AND <outdir>/result.json
(on Windows the GUI-subsystem exe may print nothing to stdout), output is <outdir>/plate_N.gcode.
Orca runs with a private, throw-away --datadir so the user's own Orca settings are never touched.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from ..errors import StudioError
from .profiles import ProfileIndex, write_flat
from .settings import SlicingSettings


class SlicerError(StudioError):
    pass


def find_orca(configured: Optional[str] = None) -> Optional[Path]:
    cands: list[Path] = []
    if configured:
        cands.append(Path(configured))
    if os.environ.get("ORCA_PATH"):
        cands.append(Path(os.environ["ORCA_PATH"]))
    for env in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)", "LOCALAPPDATA"):
        base = os.environ.get(env)
        if base:
            root = Path(base) / ("Programs" if env == "LOCALAPPDATA" else "")
            cands += [
                root / "OrcaSlicer" / "orca-slicer.exe",
                root / "OrcaSlicer" / "OrcaSlicer.exe",
            ]
    for name in ("orca-slicer", "OrcaSlicer", "orca-slicer.exe"):
        w = shutil.which(name)
        if w:
            cands.append(Path(w))
    return next((c for c in cands if c.is_file()), None)


def default_profile_roots(orca_exe: Optional[Path]) -> list[Path]:
    roots: list[Path] = []
    if orca_exe:
        roots += [
            orca_exe.parent / "resources" / "profiles",
            orca_exe.parent.parent / "resources" / "profiles",
        ]
    appdata = os.environ.get("APPDATA")
    if appdata:
        roots += [
            Path(appdata) / "OrcaSlicer" / "system",
            Path(appdata) / "OrcaSlicer" / "user",
        ]
    return roots


_TIME = re.compile(r"(?:(\d+)d\s*)?(?:(\d+)h\s*)?(?:(\d+)m\s*)?(?:(\d+)s)?")


def parse_duration_s(text: str) -> Optional[float]:
    m = _TIME.fullmatch(text.strip())
    if not m or not any(m.groups()):
        return None
    d, h, mi, s = (int(x) if x else 0 for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


@dataclass
class OrcaSummary:
    """Numbers OrcaSlicer itself wrote into the G-code footer (reference values, not ours)."""
    filament_mm: Optional[float] = None
    filament_cm3: Optional[float] = None
    filament_g: Optional[float] = None
    cost: Optional[float] = None
    time_s: Optional[float] = None
    layers: Optional[int] = None


def parse_footer(gcode_path: Path, tail_bytes: int = 200_000) -> OrcaSummary:
    with open(gcode_path, "rb") as f:
        f.seek(0, os.SEEK_END)
        f.seek(max(0, f.tell() - tail_bytes))
        text = f.read().decode("utf-8", errors="replace")

    num = lambda key: (
        lambda m: float(m.group(1)) if m else None
    )(re.search(rf"^; {re.escape(key)} = ([\d.]+)", text, re.M))

    t = re.search(
        r"^; estimated printing time \(normal mode\) = (.+)$",
        text,
        re.M,
    )
    layers = num("total layers count")

    return OrcaSummary(
        num("filament used [mm]"),
        num("filament used [cm3]"),
        num("filament used [g]"),
        num("filament cost"),
        parse_duration_s(t.group(1)) if t else None,
        int(layers) if layers is not None else None,
    )


@dataclass
class SliceRequest:
    model: Path
    machine_profile: Path
    process_profile: Path
    filament_profile: Path
    settings: SlicingSettings = field(default_factory=SlicingSettings)


@dataclass
class SliceResult:
    gcode_path: Path
    result_json: dict
    summary: OrcaSummary
    output_dir: Path
    log: str


def run_slice(
    orca_exe: Path,
    req: SliceRequest,
    index: ProfileIndex,
    out_dir: Optional[Path] = None,
    timeout_s: float = 1800.0,
    env: Optional[dict] = None,
) -> SliceResult:
    for p in (
        req.model,
        req.machine_profile,
        req.process_profile,
        req.filament_profile,
    ):
        if not Path(p).is_file():
            raise SlicerError(f"file not found: {p}")
        if ";" in str(p):
            raise SlicerError(
                f"path contains ';' which Orca's CLI cannot accept: {p}"
            )

    work = Path(tempfile.mkdtemp(prefix="studio_orca_"))
    out = Path(out_dir) if out_dir else work / "out"
    out.mkdir(parents=True, exist_ok=True)

    try:
        m = write_flat(
            index.flatten(req.machine_profile, req.settings.machine_overrides()),
            work / "machine.json",
        )
        p = write_flat(
            index.flatten(req.process_profile, req.settings.process_overrides()),
            work / "process.json",
        )
        f = write_flat(
            index.flatten(req.filament_profile, req.settings.filament_overrides()),
            work / "filament.json",
        )

        (work / "dd").mkdir()

        # Python fake executables are used by tests; real Orca binaries run directly.
        launcher = (
            [sys.executable, str(orca_exe)]
            if Path(orca_exe).suffix.lower() == ".py"
            else [str(orca_exe)]
        )

        cmd = launcher + [
            "--datadir",
            str(work / "dd"),
            "--slice",
            "0",
            "--export-statistics",
            "--load-settings",
            f"{m};{p}",
            "--load-filaments",
            str(f),
            "--outputdir",
            str(out),
            str(req.model),
        ]

        flags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW

        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout_s,
                env=env,
                creationflags=flags,
            )
        except subprocess.TimeoutExpired as exc:
            raise SlicerError(
                f"OrcaSlicer timed out after {timeout_s:g}s"
            ) from exc
        except OSError as exc:
            raise SlicerError(f"cannot start OrcaSlicer: {exc}") from exc

        log = (proc.stdout or "") + (proc.stderr or "")
        rj_path = out / "result.json"
        rj = (
            json.loads(rj_path.read_text(encoding="utf-8"))
            if rj_path.is_file()
            else {}
        )

        code = rj.get("return_code", proc.returncode)

        if proc.returncode != 0 or code != 0:
            raise SlicerError(
                f"OrcaSlicer failed (exit {proc.returncode}, code {code}): "
                f"{rj.get('error_string') or log[-300:]}"
            )

        gcodes = sorted(out.glob("plate_*.gcode"))

        if not gcodes:
            raise SlicerError(
                "OrcaSlicer reported success but produced no G-code"
            )

        return SliceResult(
            gcodes[0],
            rj,
            parse_footer(gcodes[0]),
            out,
            log,
        )

    finally:
        shutil.rmtree(work, ignore_errors=True)
