from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QLineEdit, QMessageBox, QWidget)

from ...calc import weight
from ...config import data_dir
from ...slicer import orca
from ...slicer.profiles import ProfileIndex
from ...slicer.settings import INFILL_PATTERNS, SlicingSettings
from ..context import AppContext
from ..tasks import run_async
from ..widgets import Card, LogView, hbox, make_button, make_label, page_scaffold, spin

# (settings attribute, label, spin kwargs) — numeric overrides; "use profile" when unchecked
FIELDS = [
    ("layer_height", "Layer height (mm)", dict(value=0.2, lo=0.04, hi=1.2, decimals=3, step=0.02)),
    ("wall_count", "Wall loops", dict(value=3, lo=1, hi=20, decimals=0, step=1)),
    ("top_layers", "Top layers", dict(value=5, lo=0, hi=100, decimals=0, step=1)),
    ("bottom_layers", "Bottom layers", dict(value=4, lo=0, hi=100, decimals=0, step=1)),
    ("infill_density_percent", "Infill density (%)", dict(value=15, lo=0, hi=100, decimals=0, step=5)),
    ("infill_angle", "Infill angle (°)", dict(value=45, lo=-360, hi=360, decimals=0, step=5)),
    ("outer_wall_speed", "Outer wall speed (mm/s)", dict(value=60, lo=1, hi=1000, decimals=0, step=5)),
    ("inner_wall_speed", "Inner wall speed (mm/s)", dict(value=100, lo=1, hi=1000, decimals=0, step=5)),
    ("infill_speed", "Infill speed (mm/s)", dict(value=120, lo=1, hi=1000, decimals=0, step=5)),
    ("travel_speed", "Travel speed (mm/s)", dict(value=200, lo=1, hi=1000, decimals=0, step=10)),
    ("acceleration", "Acceleration (mm/s²)", dict(value=2500, lo=100, hi=50000, decimals=0, step=100)),
    ("nozzle_temp", "Nozzle temp (°C)", dict(value=210, lo=150, hi=400, decimals=0, step=5)),
    ("bed_temp", "Bed temp (°C)", dict(value=60, lo=0, hi=150, decimals=0, step=5)),
    ("flow_ratio", "Flow ratio", dict(value=1.0, lo=0.5, hi=1.5, decimals=3, step=0.01)),
    ("retraction_length", "Retraction length (mm)", dict(value=0.8, lo=0, hi=20, decimals=2, step=0.1)),
]


class FilePick(QWidget):
    def __init__(self, label: str, flt: str, key: str, ctx: AppContext, directory: bool = False):
        super().__init__()
        self.ctx, self.key, self.flt, self.label, self.directory = ctx, key, flt, label, directory
        self.edit = QLineEdit(ctx.settings.get(key, "") or ""); self.edit.setPlaceholderText(label)
        lay = QHBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(make_label(label)); lay.itemAt(0).widget().setMinimumWidth(130)
        lay.addWidget(self.edit, 1); lay.addWidget(make_button("Browse…", self.browse))
        self.edit.editingFinished.connect(lambda: ctx.settings.set(key, self.edit.text()))

    def browse(self) -> None:
        if self.directory:
            p = QFileDialog.getExistingDirectory(self, self.label, self.edit.text())
        else:
            p, _ = QFileDialog.getOpenFileName(self, self.label, self.edit.text(), self.flt)
        if p:
            self.edit.setText(p); self.ctx.settings.set(self.key, p)

    def path(self) -> Optional[Path]:
        return Path(self.edit.text()) if self.edit.text().strip() else None


class SlicerPage:
    def __init__(self, ctx: AppContext):
        self.ctx = ctx
        self.widget, lay = page_scaffold("Slicer (OrcaSlicer)", "Slices with the real OrcaSlicer engine and loads the G-code into the shared G-code engine.")
        setup = Card("Files")
        self.exe = FilePick("OrcaSlicer program", "Programs (*.exe orca-slicer*);;All (*)", "orca_exe", ctx)
        if not self.exe.edit.text():
            f = orca.find_orca()
            if f:
                self.exe.edit.setText(str(f)); ctx.settings.set("orca_exe", str(f))
        self.model = FilePick("3D model", "Models (*.stl *.3mf *.obj *.step *.stp);;All (*)", "last_model", ctx)
        self.machine = FilePick("Machine profile (.json)", "Profile (*.json)", "orca_machine", ctx)
        self.process = FilePick("Process profile (.json)", "Profile (*.json)", "orca_process", ctx)
        self.filament = FilePick("Filament profile (.json)", "Profile (*.json)", "orca_filament", ctx)
        self.extra = FilePick("Profile library folder", "", "orca_profiles_dir", ctx, directory=True)
        for w in (self.exe, self.model, self.machine, self.process, self.filament, self.extra):
            setup.add(w)
        setup.add(make_label("Profiles can be exported from OrcaSlicer ('Export preset') or taken from its profiles folder. "
                             "'Profile library folder' is only needed when a profile inherits from another one.", "muted"))
        lay.addWidget(setup)

        st = Card("Settings (tick a box to override the profile value)")
        grid = QGridLayout(); grid.setHorizontalSpacing(18)
        self.fields: dict[str, tuple[QCheckBox, object]] = {}
        for i, (attr, label, kw) in enumerate(FIELDS):
            cb = QCheckBox(label); sp = spin(kw["value"], kw["lo"], kw["hi"], kw["decimals"], step=kw["step"]); sp.setEnabled(False)
            cb.toggled.connect(sp.setEnabled); self.fields[attr] = (cb, sp)
            grid.addWidget(cb, i // 3, (i % 3) * 2); grid.addWidget(sp, i // 3, (i % 3) * 2 + 1)
        r = len(FIELDS) // 3 + 1
        self.pat_cb = QCheckBox("Infill pattern"); self.pat = QComboBox(); self.pat.addItems(INFILL_PATTERNS); self.pat.setEnabled(False)
        self.pat_cb.toggled.connect(self.pat.setEnabled)
        grid.addWidget(self.pat_cb, r, 0); grid.addWidget(self.pat, r, 1)
        st.add_layout(grid); lay.addWidget(st)

        self.slice_btn = make_button("Slice", self.slice, "primary")
        self.out = LogView(); self.out.setMaximumHeight(130)
        lay.addLayout(hbox(self.slice_btn, stretch_last=True)); lay.addWidget(self.out)
        lay.addStretch(1)

    def settings(self) -> SlicingSettings:
        kw = {a: (sp.value() if a not in ("wall_count", "top_layers", "bottom_layers") else int(sp.value()))
              for a, (cb, sp) in self.fields.items() if cb.isChecked()}
        if self.pat_cb.isChecked():
            kw["infill_pattern"] = self.pat.currentText()
        return SlicingSettings(**kw)

    def slice(self) -> None:
        exe, model, m, p, f = (w.path() for w in (self.exe, self.model, self.machine, self.process, self.filament))
        if not all((exe, model, m, p, f)):
            QMessageBox.information(self.widget, "Slice", "Choose OrcaSlicer, a model and the three profiles first."); return
        roots = orca.default_profile_roots(exe)
        if self.extra.path():
            roots.append(self.extra.path())
        roots += [m.parent, p.parent, f.parent]
        req = orca.SliceRequest(model, m, p, f, self.settings())
        outdir = data_dir() / "slices" / model.stem
        self.slice_btn.setEnabled(False); self.out.log("Slicing… (can take a minute)")
        run_async(lambda: orca.run_slice(exe, req, ProfileIndex(roots), out_dir=outdir), self._done)

    def _done(self, res: Optional[orca.SliceResult], exc) -> None:
        self.slice_btn.setEnabled(True)
        if exc:
            self.out.log(f"FAILED: {exc}"); QMessageBox.warning(self.widget, "Slicing failed", str(exc)); return
        self.ctx.load_gcode(res.gcode_path)
        s, st = res.summary, self.ctx.result.stats
        self.out.log(f"OK → {res.gcode_path}")
        if s.filament_g:
            self.out.log(f"OrcaSlicer reports: {s.filament_mm} mm, {s.filament_g} g, {s.time_s or 0:.0f} s, {s.layers} layers")
        self.out.log(f"Loaded into G-code engine: net filament {weight.net_filament_mm(st):.1f} mm. Open the G-code page to preview.")
