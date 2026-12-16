"""Cerebro de la mascota: máquina de estados con "personalidad" (sin Qt).

El cerebro decide QUÉ animación toca y a qué velocidad camina. La física y el
dibujo los hace la interfaz. Se comunica con el exterior por atributos:
    anim, anim_serial, walk_vx, bubble, events
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Optional

from .physics import Body, Bounds

IDLE, WALK, REST, SLEEP, REACT = "idle", "walk", "rest", "sleep", "react"
HELD, AIR, CHASE, FETCH, EAT = "held", "air", "chase", "fetch", "eat"
CALM = (IDLE, WALK, REST)


@dataclass
class Ctx:
    """Lo que el cerebro necesita saber del mundo en cada tick."""
    body: Body
    bounds: Bounds
    cursor: tuple = (0.0, 0.0)
    cursor_speed: float = 0.0
    user_idle: float = 0.0          # segundos sin tocar teclado/ratón
    leek: Optional[tuple] = None    # (x, ya_aterrizó)


class Brain:
    def __init__(self, dialogue: dict, anim_len: dict, rng: random.Random | None = None,
                 walk_speed: float = 55.0, sleep_after: float = 120.0):
        self.dialogue = dialogue
        self.anim_len = anim_len
        self.rng = rng or random.Random()
        self.walk_speed = walk_speed
        self.sleep_after = sleep_after
        self.sleep_enabled = True
        self.play_with_cursor = True

        self.state = IDLE
        self.anim = "idle"
        self.anim_serial = 0
        self.facing = 1
        self.walk_vx = 0.0
        self.t_state = 0.0
        self.state_dur = 4.0

        self.clock = 0.0
        self.neglect = 0.0          # segundos desde la última interacción contigo
        self.tease = 0.0
        self.chase_cooldown = 0.0
        self.talk_in = self.rng.uniform(40, 100)
        self.pokes: list[float] = []
        self.forced_sleep = False
        self.nap_left: Optional[float] = None

        self.bubble: Optional[str] = None
        self.bubble_left = 0.0
        self.events: list[tuple] = []

    # ------------------------------------------------------------ utilidades
    def _len(self, name: str) -> float:
        return max(0.5, self.anim_len.get(name, 1.0))

    def _set_anim(self, name: str) -> None:
        if name != self.anim:
            self.anim = name
            self.anim_serial += 1

    def _enter(self, state: str, anim: str, dur: float = 1e9) -> None:
        self.state, self.t_state, self.state_dur = state, 0.0, dur
        self.walk_vx = 0.0
        self.anim = anim
        self.anim_serial += 1

    def _set_walk(self, direction: int, mult: float = 1.0) -> None:
        self.facing = direction
        self.walk_vx = direction * self.walk_speed * mult
        self._set_anim("walk_right" if direction > 0 else "walk_left")

    def _face_from_velocity(self, vx: float) -> None:
        if abs(vx) > 40:
            self.facing = 1 if vx > 0 else -1

    def say(self, text: str, secs: float = 3.8) -> None:
        self.bubble, self.bubble_left = text, secs

    def say_cat(self, cat: str, secs: float = 3.8, prob: float = 1.0) -> None:
        lines = self.dialogue.get(cat) or []
        if lines and self.rng.random() <= prob:
            self.say(self.rng.choice(lines), secs)

    # ------------------------------------------------- eventos desde fuera
    def drop_in(self) -> None:
        """Entrada al arrancar: cae desde arriba."""
        self._enter(AIR, "dragging_right")

    def grab(self) -> None:
        self.neglect = 0.0
        self.forced_sleep, self.nap_left = False, None
        self._enter(HELD, "dragging_right")
        self.say_cat("grab", prob=0.5)

    def release(self, body: Body) -> None:
        speed = math.hypot(body.vx, body.vy)
        if body.grounded and speed < 150:
            self._enter(IDLE, "idle", self.rng.uniform(1.5, 3))
        else:
            body.grounded = False
            self._enter(AIR, self.anim)
            if speed > 1300:
                self.say_cat("throw", secs=2.5)

    def poke(self) -> None:
        """Un clic sin arrastrar."""
        self.neglect = 0.0
        if self.state == SLEEP:
            self._wake()
            return
        if self.state in (HELD, AIR, EAT):
            return
        self.pokes = [t for t in self.pokes if self.clock - t < 4.0] + [self.clock]
        if len(self.pokes) >= 5:
            self.pokes.clear()
            self.say_cat("poke_many")
            self._enter(WALK, "walk_right", 6.0)
            self._set_walk(self.rng.choice((-1, 1)), 1.7)
            return
        play = "surprise" if len(self.pokes) == 1 or self.rng.random() < 0.5 else "sneeze"
        self._enter(REACT, play, self._len(play))
        self.say_cat("poke")

    def react(self, play: str = "none", say: Optional[str] = None,
              duration: Optional[float] = None) -> None:
        """Reacción a un evento del sistema (ventana abierta, pestaña, etc.)."""
        if say:
            self.say(say)
        if self.state in (HELD, AIR, EAT, FETCH) or play == "none":
            return
        if play in ("surprise", "sneeze"):
            self.forced_sleep, self.nap_left = False, None
            self._enter(REACT, play, self._len(play))
        elif play == "rest":
            self.forced_sleep, self.nap_left = False, None
            self._enter(REST, "rest", duration or 25.0)
        elif play == "sleep":
            self._go_sleep(nap=duration or 45.0)
        elif play == "sing":
            self._enter(REACT, "idle", duration or 6.0)

    def toggle_sleep(self) -> None:
        if self.state == SLEEP:
            self._wake()
        elif self.state in CALM:
            self._go_sleep(forced=True)

    def sing(self) -> None:
        self.neglect = 0.0
        self.react("sing", self.rng.choice(self.dialogue.get("sing") or ["La la la~ ♪"]), 6.0)

    # --------------------------------------------------------------- estados
    def _go_sleep(self, forced: bool = False, nap: Optional[float] = None) -> None:
        self.forced_sleep, self.nap_left = forced, nap
        self._enter(SLEEP, "sleep")
        self.say_cat("sleep", secs=3.0)

    def _wake(self) -> None:
        self.forced_sleep, self.nap_left = False, None
        self._enter(REACT, "surprise", self._len("surprise"))
        self.say_cat("wake")

    def _weights(self):
        n = self.neglect
        if n < 20:
            return (("idle", 0.60), ("walk", 0.25), ("rest", 0.15))
        if n < 90:
            return (("idle", 0.30), ("walk", 0.55), ("rest", 0.15))
        return (("idle", 0.15), ("walk", 0.70), ("rest", 0.15))   # ignorada: a pasear

    def _pick_next(self, ctx: Ctx) -> None:
        names, weights = zip(*self._weights())
        choice = self.rng.choices(names, weights)[0]
        if choice == "walk":
            b, body = ctx.bounds, ctx.body
            if body.x - b.left < 160:
                d = 1
            elif b.right - body.x < 160:
                d = -1
            else:
                d = self.rng.choice((-1, 1))
            self._enter(WALK, "walk_right", self.rng.uniform(4, 10))
            self._set_walk(d)
        elif choice == "rest":
            self._enter(REST, "rest", self.rng.uniform(6, 14))
        else:
            self._enter(IDLE, "idle", self.rng.uniform(2.5, 6))

    # ---------------------------------------------------------------- update
    def update(self, dt: float, ctx: Ctx) -> None:
        self.clock += dt
        self.t_state += dt
        self.neglect += dt
        self.chase_cooldown = max(0.0, self.chase_cooldown - dt)
        if self.bubble_left > 0:
            self.bubble_left -= dt
            if self.bubble_left <= 0:
                self.bubble = None
        getattr(self, "_u_" + self.state)(dt, ctx)

    def _u_calm(self, dt: float, ctx: Ctx) -> None:
        if ctx.leek and ctx.leek[1]:
            self._enter(FETCH, "walk_right")
            self.say_cat("leek_found", secs=2.5)
            return
        if self.sleep_enabled and ctx.user_idle >= self.sleep_after:
            self._go_sleep()
            return
        self._tease(dt, ctx)
        if self.state == CHASE:
            return
        self.talk_in -= dt
        if self.talk_in <= 0:
            self.talk_in = self.rng.uniform(45, 110)
            self.say_cat("idle", secs=4.5)
        if self.state == WALK:
            half, b, body = ctx.body.w / 2, ctx.bounds, ctx.body
            if self.walk_vx > 0 and body.x >= b.right - half - 2:
                self._set_walk(-1, abs(self.walk_vx) / self.walk_speed)
            elif self.walk_vx < 0 and body.x <= b.left + half + 2:
                self._set_walk(1, abs(self.walk_vx) / self.walk_speed)
        if self.t_state >= self.state_dur:
            self._pick_next(ctx)

    _u_idle = _u_walk = _u_rest = _u_calm

    def _tease(self, dt: float, ctx: Ctx) -> None:
        """Si agitas el cursor cerca de ella, se pone a perseguirlo."""
        if not self.play_with_cursor:
            return
        cx, cy = ctx.cursor
        bx, by = ctx.body.x, ctx.body.y - ctx.body.h / 2
        near = 30 < abs(cx - bx) < 320 and abs(cy - by) < 260
        if near and ctx.cursor_speed > 250 and self.chase_cooldown <= 0:
            self.tease += dt
        else:
            self.tease = max(0.0, self.tease - dt * 0.5)
        if self.tease > 1.3:
            self.tease = 0.0
            self._enter(CHASE, "walk_right")
            self.say_cat("chase_start", secs=2.5, prob=0.6)

    def _u_chase(self, dt: float, ctx: Ctx) -> None:
        dx = ctx.cursor[0] - ctx.body.x
        if abs(dx) < 16:
            self.chase_cooldown = 8.0
            self.neglect = 0.0
            self._enter(REACT, "surprise", self._len("surprise"))
            self.say_cat("chase_catch", secs=2.5)
        elif self.t_state > 12 or abs(dx) > 700:
            self.chase_cooldown = 8.0
            self._enter(IDLE, "idle", 2.0)
            self.say_cat("chase_giveup", secs=2.5, prob=0.7)
        else:
            self._set_walk(1 if dx > 0 else -1, 1.9)

    def _u_fetch(self, dt: float, ctx: Ctx) -> None:
        if not ctx.leek:
            self._enter(IDLE, "idle", 2.0)
            return
        dx = ctx.leek[0] - ctx.body.x
        if abs(dx) < 10:
            self.events.append(("eat_leek",))
            self.neglect = 0.0
            self._enter(EAT, "eat", self._len("eat"))
            self.say_cat("eat", secs=2.0)
        else:
            self._set_walk(1 if dx > 0 else -1, 1.6)

    def _u_eat(self, dt: float, ctx: Ctx) -> None:
        if self.t_state >= self.state_dur:
            self._enter(IDLE, "idle", self.rng.uniform(2, 4))
            self.say_cat("eat_done")

    def _u_react(self, dt: float, ctx: Ctx) -> None:
        if self.t_state >= self.state_dur:
            self._enter(IDLE, "idle", self.rng.uniform(1.5, 3))

    def _u_sleep(self, dt: float, ctx: Ctx) -> None:
        if ctx.leek and ctx.leek[1]:
            self._wake()
            return
        if self.nap_left is not None:
            self.nap_left -= dt
            if self.nap_left <= 0:
                self._wake()
        elif not self.forced_sleep and ctx.user_idle < 1.5:
            self._wake()

    def _u_held(self, dt: float, ctx: Ctx) -> None:
        self._face_from_velocity(ctx.body.vx)
        self._set_anim("dragging_right" if self.facing > 0 else "dragging_left")

    def _u_air(self, dt: float, ctx: Ctx) -> None:
        self._face_from_velocity(ctx.body.vx)
        self._set_anim("dragging_right" if self.facing > 0 else "dragging_left")
        if ctx.body.grounded:
            impact, ctx.body.impact = ctx.body.impact, 0.0
            if impact > 1100:
                self._enter(REACT, "surprise", self._len("surprise"))
                self.say_cat("land_hard")
            else:
                self._enter(IDLE, "idle", self.rng.uniform(1.5, 3))
                self.say_cat("land", prob=0.4)
