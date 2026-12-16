"""Carga de sprites (formato JSON de LibreSprite/Aseprite) y animaciones derivadas."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QBitmap, QImage, QPainter, QPixmap, QRegion, QTransform


@dataclass
class Animation:
    frames: list      # QPixmap ya escalados
    regions: list     # QRegion (píxeles no transparentes) por frame
    tops: list        # y del píxel visible más alto de cada frame
    fps: float
    loop: int         # -1 = infinito, N = N veces y se queda en el último frame

    def index_at(self, elapsed: float) -> int:
        n = len(self.frames)
        i = int(max(0.0, elapsed) * self.fps)
        if self.loop > 0 and i >= n * self.loop:
            return n - 1
        return i % n

    def duration(self) -> float:
        return 0.0 if self.loop < 0 else len(self.frames) / self.fps * self.loop


def _slice(sheet: QImage, meta: dict) -> list:
    frames = meta["frames"]
    items = frames.values() if isinstance(frames, dict) else frames
    out = []
    for f in items:
        r = f["frame"]
        out.append(sheet.copy(r["x"], r["y"], r["w"], r["h"]))
    return out


def _shift(img: QImage, dx: int, dy: int) -> QImage:
    out = QImage(img.size(), QImage.Format_ARGB32)
    out.fill(0)
    p = QPainter(out)
    p.drawImage(dx, dy, img)
    p.end()
    return out


class SpriteSet:
    def __init__(self, char_dir: Path, scale: float):
        self.scale = scale
        cfg = json.loads((char_dir / "character.json").read_text("utf-8"))
        base: dict[str, list] = {}
        specs: dict[str, tuple] = {}
        for name, a in cfg["animations"].items():
            sheet = QImage(str(char_dir / a["file"])).convertToFormat(QImage.Format_ARGB32)
            meta = json.loads((char_dir / a["metadata"]).read_text("utf-8"))
            base[name] = _slice(sheet, meta)
            specs[name] = (float(a.get("fps", 9)), int(a.get("loop", -1)))

        # --- animaciones derivadas (no existen como sprite propio) ---
        d = {}
        d["dragging_right"] = (base["dragging"], *specs["dragging"])
        d["dragging_left"] = ([im.mirrored(True, False) for im in base["dragging"]], *specs["dragging"])
        idle = base["idle"]
        if len(idle) > 13:   # frames 12/13 = ojos cerrados / entornados
            d["rest"] = ([idle[i] for i in (13, 12, 12, 13)], 2.5, -1)
            lying = idle[12].transformed(QTransform().rotate(90))   # tumbada de lado, exacto
            d["sleep"] = ([lying, _shift(lying, 0, 1)], 1.2, -1)
        else:
            d["rest"], d["sleep"] = (idle[:2], 2.5, -1), (idle[:2], 1.2, -1)

        raw = {n: (fr, *specs[n]) for n, fr in base.items() if n != "dragging"}
        raw.update(d)

        self.anims: dict[str, Animation] = {}
        mw = mh = 0
        for name, (imgs, fps, loop) in raw.items():
            frames, regions, tops = [], [], []
            for im in imgs:
                s = im.scaled(max(1, round(im.width() * scale)), max(1, round(im.height() * scale)),
                              Qt.IgnoreAspectRatio, Qt.FastTransformation)   # vecino más cercano
                reg = QRegion(QBitmap.fromImage(s.createAlphaMask()))
                frames.append(QPixmap.fromImage(s))
                regions.append(reg)
                tops.append(reg.boundingRect().top() if not reg.isEmpty() else 0)
                mw, mh = max(mw, s.width()), max(mh, s.height())
            self.anims[name] = Animation(frames, regions, tops, fps, loop)
        self.canvas = QSize(mw, mh)

    def anim_lengths(self) -> dict:
        return {n: a.duration() for n, a in self.anims.items() if a.loop > 0}
