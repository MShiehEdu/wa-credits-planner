"""Persisted UI preferences (theme + font size). Stored in config/ui_prefs.json."""
from __future__ import annotations

import json

from ..paths import user_data_dir

_PATH = user_data_dir() / "ui_prefs.json"
_DEFAULTS = {"dark": True, "font_pt": 14}


def load_prefs() -> dict:
    try:
        with open(_PATH, encoding="utf-8") as fh:
            data = json.load(fh)
        return {**_DEFAULTS, **data}
    except (FileNotFoundError, ValueError):
        return dict(_DEFAULTS)


def save_prefs(prefs: dict) -> None:
    with open(_PATH, "w", encoding="utf-8") as fh:
        json.dump(prefs, fh, indent=2)
