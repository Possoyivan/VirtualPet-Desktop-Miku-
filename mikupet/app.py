"""Controlador: une física, cerebro, sprites, ventanas, menú y vigilante de ventanas."""
from __future__ import annotations

import json
import math
import random
import time
from collections import deque

from PySide6.QtCore import QObject, QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QCursor, QGuiApplication, QIcon, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from .brain import HELD, Brain, Ctx
from .paths import resource
from .physics import Body, Bounds, estimate_velocity
from .reactions import ReactionEngine
from .settings import Settings, config_dir
from .sprites import SpriteSet
from .ui import BubbleWindow, LeekWindow, PetWindow
from .watcher import WindowWatcher

TICK_MS = 16
WALK_SPEED = 55.0        # px/s a escala 1.0


def _load_json(*candidates):
    for p in candidates:
        try:
            return json.loads(p.read_text("utf-8"))
        except (OSError, ValueError):
            continue
    return {}


class Leek:
    def __init__(self, x: float, y: float, scale: float):
        pix = QPixmap(str(resource("assets", "objects", "leek.png")))
        size = max(16, int(34 * scale))
        pix = pix.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.window = LeekWindow(pix)
        self.body = Body(x, y, pix.width(), pix.height())
        self.window.show()

    def sync(self) -> None:
        self.window.move(round(self.body.x - self.body.w / 2), round(self.body.y - self.body.h))


class PetController(QObject):
    def __init__(self, settings: Settings, start_watcher: bool = True):
        super().__init__()
        self.settings = settings
        self.rng = random.Random()
        self.dialogue = _load_json(resource("config", "dialogue.json"))
        self.engine = ReactionEngine(_load_json(config_dir() / "reactions.json",
                                                resource("config", "reactions.json")), self.rng)
        self.char_dir = resource("assets", "characters", "miku")

        self.sprites = SpriteSet(self.char_dir, settings["scale"])
        self.body = Body()
        self.brain = Brain(self.dialogue, self.sprites.anim_lengths(), self.rng)
        self.pet = PetWindow(self.sprites.canvas)
        self.bubble = BubbleWindow()
        self.leek: Leek | None = None
        self._apply_scale_to_body()
        self._apply_settings_to_brain()

        self._anim_serial = -1
        self._anim_t0 = 0.0
        self._frame_key = None
        self._samples: deque = deque(maxlen=16)
        self._grab_off = (0.0, 0.0)
        self._cursor = QCursor.pos()
        self._cursor_speed = 0.0
        self._last_cursor_move = time.monotonic()
        self._last = time.monotonic()
        self.hidden = False             # oculta por el usuario
        self._fullscreen_hidden = False  # oculta porque hay una app a pantalla completa

        self.pet.grabbed.connect(self._on_grab)
        self.pet.dragged.connect(self._on_drag)
        self.pet.released.connect(self._on_release)
        self.pet.poked.connect(self._on_poke)
        self.pet.menu_requested.connect(self._show_menu)

        self._build_menu()
        self._build_tray()

        self.watcher = WindowWatcher()
        self.watcher.event.connect(self._on_window_event)
        self.watcher.fullscreen_changed.connect(self._on_fullscreen)
        if start_watcher:
            self.watcher.start()
        QApplication.instance().aboutToQuit.connect(self._shutdown)

        # Entrada: aparece cayendo desde arriba
        b = self._bounds()
        self.body.x = (b.left + b.right) / 2
        self.body.y = b.top + self.body.h + 20
        self.brain.drop_in()
        self.pet.show()

        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.setInterval(TICK_MS)
        self.timer.timeout.connect(self.tick)
        self.timer.start()

    # ------------------------------------------------------------ ajustes
    def _apply_scale_to_body(self) -> None:
        s = self.settings["scale"]
        self.body.w, self.body.h = 64 * s, 63 * s     # parte "visible" del sprite

    def _apply_settings_to_brain(self) -> None:
        s = self.settings
        self.brain.walk_speed = WALK_SPEED * s["scale"]
        self.brain.sleep_after = float(s["sleep_after"])
        self.brain.sleep_enabled = bool(s["sleep"])
        self.brain.play_with_cursor = bool(s["play_with_cursor"])

    def set_scale(self, scale: float) -> None:
        self.settings["scale"] = scale
        self.settings.save()
        self.sprites = SpriteSet(self.char_dir, scale)
        self.brain.anim_len = self.sprites.anim_lengths()
        self.pet.set_canvas(self.sprites.canvas)
        self._frame_key = None
        self._apply_scale_to_body()
        self._apply_settings_to_brain()

    # ------------------------------------------------------------- entorno
    def _bounds(self) -> Bounds:
        screens = QGuiApplication.screens()
        geos = [s.availableGeometry() for s in screens]
        left, right = min(g.left() for g in geos), max(g.right() + 1 for g in geos)
        top = min(g.top() for g in geos)
        scr = QGuiApplication.screenAt(QPoint(int(self.body.x), int(self.body.y) - 5)) \
            or QGuiApplication.primaryScreen()
        return Bounds(left, right, top, scr.availableGeometry().bottom() + 1)

    def _user_idle(self, now: float) -> float:
        v = self.watcher.idle_seconds
        return v if v is not None else now - self._last_cursor_move   # plan B: solo cursor

    # --------------------------------------------------------- interacción
    def _on_grab(self, press) -> None:
        self.brain.grab()
        self._grab_off = (press.x() - self.body.x, press.y() - self.body.y)
        self._samples.clear()
        self.body.vx = self.body.vy = self.body.walk_vx = 0.0
        self.body.grounded, self.body.impact = False, 0.0
        self._last_cursor_move = time.monotonic()

    def _on_drag(self, g) -> None:
        if self.brain.state != HELD:
            return
        now = time.monotonic()
        b = self._bounds()
        self.body.x = g.x() - self._grab_off[0]
        self.body.y = min(g.y() - self._grab_off[1], b.floor)
        self._samples.append((now, self.body.x, self.body.y))
        self.body.vx, self.body.vy = estimate_velocity(self._samples)
        self._last_cursor_move = now

    def _on_release(self) -> None:
        if self.brain.state != HELD:
            return
        now = time.monotonic()
        self._samples.append((now, self.body.x, self.body.y))
        self.body.vx, self.body.vy = estimate_velocity(self._samples)
        b = self._bounds()
        speed = math.hypot(self.body.vx, self.body.vy)
        self.body.grounded = self.body.y >= b.floor - 0.5 and speed < 150
        self.brain.release(self.body)

    def _on_poke(self) -> None:
        self._last_cursor_move = time.monotonic()
        self.brain.poke()

    def _on_window_event(self, kind: str, info) -> None:
        if not self.settings["reactions"] or self._hidden_any():
            return
        action = self.engine.handle(kind, info)
        if action:
            self.brain.react(action["play"], action["say"], action["duration"])

    def _on_fullscreen(self, full: bool) -> None:
        if self.settings["hide_on_fullscreen"]:
            self._fullscreen_hidden = full
            self._refresh_visibility()

    # ---------------------------------------------------------- visibilidad
    def _hidden_any(self) -> bool:
        return self.hidden or self._fullscreen_hidden

    def _refresh_visibility(self) -> None:
        if self._hidden_any():
            self.pet.hide()
            self.bubble.hide()
            if self.leek:
                self.leek.window.hide()
        else:
            self.pet.show()
            if self.leek:
                self.leek.window.show()
            self._last = time.monotonic()

    def toggle_hidden(self) -> None:
        self.hidden = not self.hidden
        self._refresh_visibility()

    # --------------------------------------------------------------- puerro
    def give_leek(self) -> None:
        if self.leek:
            return
        b = self._bounds()
        side = self.rng.choice((-1, 1))
        x = max(b.left + 40, min(b.right - 40, self.body.x + side * self.rng.uniform(180, 320)))
        self.leek = Leek(x, b.top + 40, self.settings["scale"])
        self.brain.neglect = 0.0

    def _remove_leek(self) -> None:
        if self.leek:
            self.leek.window.close()
            self.leek = None

    # ----------------------------------------------------------------- menú
    def _build_menu(self) -> None:
        m = self.menu = QMenu()
        m.addAction("🥬 Darle un puerro", self.give_leek)
        m.addAction("🎤 Cantar", self.brain.sing)
        self.act_sleep = m.addAction("😴 Dormir", self.brain.toggle_sleep)
        m.addSeparator()
        self._toggle(m, "💬 Globos de texto", "muted", invert=True)
        self._toggle(m, "🖱️ Jugar con el cursor", "play_with_cursor", self._apply_settings_to_brain)
        self._toggle(m, "🪟 Reaccionar a programas", "reactions")
        sub = m.addMenu("📏 Tamaño")
        group = QActionGroup(sub)
        for s in (1.0, 1.5, 2.0, 3.0):
            a = sub.addAction(f"x{s:g}")
            a.setCheckable(True)
            a.setChecked(abs(self.settings["scale"] - s) < 0.01)
            group.addAction(a)
            a.triggered.connect(lambda _=False, v=s: self.set_scale(v))
        m.addSeparator()
        self.act_hide = m.addAction("🙈 Ocultar", self.toggle_hidden)
        m.addAction("❌ Salir", QApplication.quit)
        m.aboutToShow.connect(self._refresh_menu)

    def _toggle(self, menu, text, key, after=None, invert=False) -> QAction:
        a = menu.addAction(text)
        a.setCheckable(True)
        a.setChecked(not self.settings[key] if invert else bool(self.settings[key]))

        def changed(on):
            self.settings[key] = (not on) if invert else bool(on)
            self.settings.save()
            if after:
                after()
        a.toggled.connect(changed)
        return a

    def _refresh_menu(self) -> None:
        self.act_sleep.setText("☀️ Despertar" if self.brain.state == "sleep" else "😴 Dormir")
        self.act_hide.setText("👀 Mostrar" if self.hidden else "🙈 Ocultar")

    def _show_menu(self, pos: QPoint) -> None:
        self.menu.exec(pos)

    def _build_tray(self) -> None:
        icon = QIcon(str(resource("assets", "icons", "miku.ico")))
        if icon.isNull():
            icon = QIcon(self.sprites.anims["idle"].frames[0])
        self.tray = QSystemTrayIcon(icon, self)
        self.tray.setToolTip("MikuPet")
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(
            lambda reason: self.toggle_hidden() if reason == QSystemTrayIcon.Trigger else None)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()

    def _shutdown(self) -> None:
        self.settings.save()
        self.watcher.stop()

    # ------------------------------------------------------------------ tick
    def tick(self) -> None:
        now = time.monotonic()
        dt = min(now - self._last, 0.05)
        self._last = now
        if self._hidden_any() or dt <= 0:
            return

        bounds = self._bounds()
        cur = QCursor.pos()
        moved = math.hypot(cur.x() - self._cursor.x(), cur.y() - self._cursor.y())
        self._cursor_speed = 0.8 * self._cursor_speed + 0.2 * (moved / dt)
        if moved > 0:
            self._last_cursor_move = now
        self._cursor = cur

        brain, body = self.brain, self.body
        if brain.state != HELD:
            body.walk_vx = brain.walk_vx if body.grounded else 0.0
            body.step(dt, bounds)
        else:
            body.x = max(bounds.left + body.w / 2, min(body.x, bounds.right - body.w / 2))

        leek_info = None
        if self.leek:
            self.leek.body.step(dt, bounds)
            self.leek.sync()
            leek_info = (self.leek.body.x, self.leek.body.grounded)

        brain.update(dt, Ctx(body, bounds, (cur.x(), cur.y()), self._cursor_speed,
                             self._user_idle(now), leek_info))
        for ev in brain.events:
            if ev[0] == "eat_leek":
                self._remove_leek()
        brain.events.clear()

        self._draw(now)

    def _draw(self, now: float) -> None:
        brain = self.brain
        if brain.anim_serial != self._anim_serial:
            self._anim_serial, self._anim_t0 = brain.anim_serial, now
        anim = self.sprites.anims[brain.anim]
        i = anim.index_at(now - self._anim_t0)
        pix = anim.frames[i]
        cw, ch = self.sprites.canvas.width(), self.sprites.canvas.height()
        origin = QPoint((cw - pix.width()) // 2, ch - pix.height())

        key = (brain.anim, i, self.settings["scale"])
        if key != self._frame_key:
            self._frame_key = key
            self.pet.set_frame(pix, origin, anim.regions[i])
        self.pet.move(round(self.body.x - cw / 2), round(self.body.y - ch))

        text = brain.bubble
        if text and not self.settings["muted"]:
            self.bubble.set_text(text)
            top = self.pet.y() + origin.y() + anim.tops[i]
            scr = QGuiApplication.screenAt(QPoint(int(self.body.x), int(self.body.y) - 5)) \
                or QGuiApplication.primaryScreen()
            self.bubble.place(self.body.x, top - 2, scr.availableGeometry())
            if not self.bubble.isVisible():
                self.bubble.show()
        elif self.bubble.isVisible():
            self.bubble.hide()
