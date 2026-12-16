"""Hilo que vigila las ventanas del sistema y avisa a la mascota por señales Qt."""
from __future__ import annotations

import os

from PySide6.QtCore import QThread, Signal

from .backends import Backend, compute_events, make_backend


class WindowWatcher(QThread):
    event = Signal(str, object)          # ("open" | "focus" | "title", WindowInfo)
    fullscreen_changed = Signal(bool)

    def __init__(self, backend: Backend | None = None, interval: float = 1.0):
        super().__init__()
        self.backend = backend or make_backend()
        self.interval = interval
        self.idle_seconds: float | None = None   # lo lee la interfaz
        self._stop = False

    def stop(self) -> None:
        self._stop = True
        self.wait(3000)

    def run(self) -> None:
        known, last_fg, last_full = None, None, False
        own = os.getpid()
        while not self._stop:
            try:
                wins, fg = self.backend.windows(), self.backend.foreground()
                events, known, last_fg = compute_events(known, last_fg, wins, fg, own)
                for kind, info in events:
                    self.event.emit(kind, info)
                full = bool(fg and fg.pid != own and fg.fullscreen)
                if full != last_full:
                    last_full = full
                    self.fullscreen_changed.emit(full)
                self.idle_seconds = self.backend.idle_seconds()
            except Exception:
                pass                      # nunca tumbar a la mascota por un fallo de lectura
            self.msleep(int(self.interval * 1000))
