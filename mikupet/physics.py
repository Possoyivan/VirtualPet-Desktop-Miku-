"""Física 2D mínima para la mascota (sin dependencias de Qt)."""
from __future__ import annotations

import math
from dataclasses import dataclass

GRAVITY = 2600.0          # px/s²
AIR_DRAG = 0.25           # pérdida de velocidad horizontal en el aire (1/s)
FLOOR_BOUNCE = 0.42       # rebote contra el suelo
WALL_BOUNCE = 0.55        # rebote contra las paredes
MIN_BOUNCE_SPEED = 260.0  # por debajo de esto, no rebota: aterriza
FLOOR_FRICTION = 7.0      # rozamiento al deslizar por el suelo (1/s)
MAX_THROW_SPEED = 3200.0  # límite de velocidad al lanzarla


@dataclass
class Bounds:
    """Zona por la que puede moverse (coordenadas de pantalla)."""
    left: float
    right: float
    top: float
    floor: float


class Body:
    """Cuerpo con origen en los pies: x = centro, y = suelo bajo los pies."""

    def __init__(self, x: float = 0.0, y: float = 0.0, w: float = 64.0, h: float = 100.0):
        self.x, self.y = x, y
        self.vx = self.vy = 0.0
        self.walk_vx = 0.0     # velocidad "andando" (la fija el cerebro)
        self.w, self.h = w, h
        self.grounded = False
        self.impact = 0.0      # mayor velocidad de impacto desde el último aterrizaje

    def step(self, dt: float, b: Bounds) -> list[str]:
        """Avanza dt segundos. Devuelve eventos: 'wall', 'bounce', 'land'."""
        events: list[str] = []
        half = self.w / 2

        if self.grounded:
            self.y = b.floor
            self.vy = 0.0
            self.x += (self.vx + self.walk_vx) * dt
            self.vx *= math.exp(-FLOOR_FRICTION * dt)
            if abs(self.vx) < 12:
                self.vx = 0.0
        else:
            self.vy += GRAVITY * dt
            self.vx *= max(0.0, 1.0 - AIR_DRAG * dt)
            self.x += self.vx * dt
            self.y += self.vy * dt

        lo, hi = b.left + half, b.right - half
        if self.x < lo:
            self.x = lo
            if self.vx < 0:
                self.vx = -self.vx * WALL_BOUNCE
            events.append("wall")
        elif self.x > hi:
            self.x = hi
            if self.vx > 0:
                self.vx = -self.vx * WALL_BOUNCE
            events.append("wall")

        if self.y - self.h < b.top:
            self.y = b.top + self.h
            if self.vy < 0:
                self.vy = -self.vy * 0.3

        if not self.grounded and self.y >= b.floor:
            self.y = b.floor
            speed = self.vy
            self.impact = max(self.impact, speed)
            if speed > MIN_BOUNCE_SPEED:
                self.vy = -speed * FLOOR_BOUNCE
                self.vx *= 0.8
                events.append("bounce")
            else:
                self.vy = 0.0
                self.grounded = True
                events.append("land")
        return events


def estimate_velocity(samples, window: float = 0.12) -> tuple[float, float]:
    """Velocidad del cursor a partir de muestras (t, x, y) de los últimos ~120 ms."""
    if len(samples) < 2:
        return 0.0, 0.0
    t1, x1, y1 = samples[-1]
    first = None
    for s in reversed(samples):
        if t1 - s[0] <= window:
            first = s
        else:
            break
    if first is None or first is samples[-1]:
        return 0.0, 0.0
    dt = t1 - first[0]
    if dt < 0.015:
        return 0.0, 0.0
    vx, vy = (x1 - first[1]) / dt, (y1 - first[2]) / dt
    speed = math.hypot(vx, vy)
    if speed > MAX_THROW_SPEED:
        k = MAX_THROW_SPEED / speed
        vx, vy = vx * k, vy * k
    return vx, vy
