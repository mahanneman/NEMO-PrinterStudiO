"""Application paths and logging setup (single place)."""
from __future__ import annotations

import logging
import logging.handlers
import os
from pathlib import Path

APP_NAME = "UnifiedPrinterStudio"


def data_dir() -> Path:
    base = os.environ.get("STUDIO_DATA_DIR")
    if base:
        p = Path(base)
    elif os.name == "nt":
        p = Path(os.environ.get("APPDATA", Path.home())) / APP_NAME
    else:
        p = Path.home() / ".local" / "share" / APP_NAME
    p.mkdir(parents=True, exist_ok=True)
    return p


def setup_logging(level: int = logging.INFO) -> logging.Logger:
    log = logging.getLogger("studio")
    if log.handlers:
        return log
    log.setLevel(level)
    h = logging.handlers.RotatingFileHandler(data_dir() / "studio.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    log.addHandler(h)
    return log
