"""Prueba de humo con Qt sin pantalla real:  QT_QPA_PLATFORM=offscreen python tests/smoke_offscreen.py"""
import os, sys, tempfile, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QApplication
from mikupet.app import PetController
from mikupet.backends import WindowInfo
from mikupet.settings import Settings

OUT = sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp()
app = QApplication([])
s = Settings(path=__import__("pathlib").Path(OUT) / "s.json")
c = PetController(s, start_watcher=False)

def run(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents(); c.tick(); time.sleep(0.016)

def snap(name):
    c.pet.grab().save(f"{OUT}/{name}.png")
    if c.bubble.isVisible(): c.bubble.grab().save(f"{OUT}/{name}_bubble.png")

run(2.0); print("tras caer:", c.brain.state, c.brain.anim, "grounded", c.body.grounded)
assert c.body.grounded
snap("idle")

# clic -> sorpresa
c._on_poke(); run(0.3); print("poke:", c.brain.state, c.brain.anim, repr(c.brain.bubble)); snap("poke")

# arrastre + lanzamiento
c._on_grab(QPointF(c.body.x, c.body.y - 30))
for i in range(10):
    c._on_drag(QPointF(c.body.x + 40 + i * 2, c.body.y - 30 - 25)); run(0.016)
run(0.05); print("held:", c.brain.state, c.brain.anim); snap("held")
c._on_release(); print("thrown v=", round(c.body.vx), round(c.body.vy), c.brain.state)
run(3.0); print("tras lanzar:", c.brain.state, "grounded", c.body.grounded)

# reacción a ventana
c._on_window_event("open", WindowInfo(1, "main.py - Visual Studio Code", "Code.exe", 5)); run(0.2)
print("reacción editor:", c.brain.state, c.brain.anim, repr(c.brain.bubble)); snap("rest")

# puerro
c.brain._enter("idle", "idle", 5); c.give_leek(); run(8.0)
print("puerro:", c.brain.state, "leek vivo:", c.leek is not None)

# dormir
c.brain.toggle_sleep(); run(0.3); print("sleep:", c.brain.state, c.brain.anim); snap("sleep")
c.menu.aboutToShow.emit(); print("menu ok:", c.act_sleep.text())
c.set_scale(2.0); run(0.3); print("escala 2:", c.sprites.canvas)
print("anims:", sorted(c.sprites.anims)); print("OK ->", OUT)
