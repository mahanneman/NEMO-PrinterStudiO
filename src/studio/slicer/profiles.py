"""Orca profile JSON handling: flatten `inherits` chains and apply overrides (single implementation)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable, Optional

from ..errors import StudioError


class OrcaProfileError(StudioError):
    pass


def _load(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise OrcaProfileError(f"cannot read profile {path}: {exc}") from exc


class ProfileIndex:
    """name -> file for every profile JSON below the given roots (Orca resources/profiles, <datadir>/system, user dirs)."""

    def __init__(self, roots: Iterable[Path]):
        self.by_name: dict[str, Path] = {}
        for root in roots:
            if not root.is_dir():
                continue
            for p in root.rglob("*.json"):
                try:
                    name = json.loads(p.read_text(encoding="utf-8")).get("name")
                except (OSError, ValueError, AttributeError):
                    continue
                if isinstance(name, str):
                    self.by_name.setdefault(name, p)

    def flatten(self, path: Path, overrides: Optional[dict[str, object]] = None) -> dict:
        chain, seen, cur = [], set(), _load(path)
        while True:
            chain.append(cur)
            parent = cur.get("inherits")
            if not parent:
                break
            if parent in seen:
                raise OrcaProfileError(f"circular inherits at {parent!r}")
            seen.add(parent)
            pp = self.by_name.get(parent)
            if pp is None:
                raise OrcaProfileError(
                    f"parent profile {parent!r} of {path.name} not found. Open the profile in OrcaSlicer and use "
                    f"'Export preset', or point the app at OrcaSlicer's profiles folder.")
            cur = _load(pp)
        flat: dict = {}
        for layer in reversed(chain):            # base first, most specific last
            flat.update(layer)
        flat.pop("inherits", None)
        flat["from"] = "User"
        for k, v in (overrides or {}).items():
            flat[k] = v if isinstance(v, (str, list)) else str(v)   # Orca stores scalars as strings
        return flat


def write_flat(profile: dict, dest: Path) -> Path:
    dest.write_text(json.dumps(profile, indent=1), encoding="utf-8")
    return dest
