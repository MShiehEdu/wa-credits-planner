"""Filesystem paths that work both in dev and inside a frozen PyInstaller build.

When PyInstaller freezes the app, bundled data files (config/, assets/) are unpacked
under ``sys._MEIPASS`` instead of living next to the source. Anything the app only
READS goes through ``resource_path``; anything it WRITES (ui prefs) goes to a per-user
directory via ``user_data_dir`` -- the bundle folder may be read-only / under Program Files.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

_FROZEN = bool(getattr(sys, "frozen", False))
# Dev: this file is wa-credits-planner/app/paths.py -> project root is two levels up.
_DEV_BASE = Path(__file__).resolve().parent.parent
_BUNDLE_BASE = Path(getattr(sys, "_MEIPASS", _DEV_BASE))


def resource_path(rel: str) -> Path:
    """Absolute path to a read-only bundled resource, e.g. resource_path("assets/foo.docx")."""
    base = _BUNDLE_BASE if _FROZEN else _DEV_BASE
    return base / rel


def user_data_dir() -> Path:
    """Writable per-user dir (created if missing). Frozen: %APPDATA%/WACreditsPlanner.
    Dev: the project's config/ folder, so ui_prefs.json stays where it always has."""
    if _FROZEN:
        root = Path(os.environ.get("APPDATA") or Path.home())
        d = root / "WACreditsPlanner"
    else:
        d = _DEV_BASE / "config"
    d.mkdir(parents=True, exist_ok=True)
    return d
