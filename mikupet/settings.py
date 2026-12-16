"""Ajustes persistentes en JSON (carpeta de configuración del usuario)."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

DEFAULTS = {
    "scale": 1.5,
    "muted": False,
    "play_with_cursor": True,
    "reactions": True,
    "sleep": True,
    "sleep_after": 120,
    "hide_on_fullscreen": True,
}


def config_dir() -> Path:
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("APPDATA", Path.home()))
        return base / "MikuPet"
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "mikupet"


class Settings(dict):
    def __init__(self, path: Path | None = None):
        super().__init__(DEFAULTS)
        self.path = path or config_dir() / "settings.json"
        try:
            self.update({k: v for k, v in json.loads(self.path.read_text("utf-8")).items()
                         if k in DEFAULTS})
        except (OSError, ValueError):
            pass

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(dict(self), indent=2), "utf-8")
        except OSError:
            pass
