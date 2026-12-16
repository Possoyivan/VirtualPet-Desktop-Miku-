"""Rutas a recursos (funciona también empaquetado con PyInstaller)."""
import sys
from pathlib import Path


def resource(*parts: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base.joinpath(*parts)
