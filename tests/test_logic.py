import random
import unittest

from mikupet import brain as B
from mikupet.backends import WindowInfo, compute_events, parse_xprop
from mikupet.physics import Body, Bounds, estimate_velocity
from mikupet.reactions import ReactionEngine

BOUNDS = Bounds(0, 1000, 0, 800)
DIALOGUE = {k: [k] for k in ("idle", "poke", "poke_many", "wake", "sleep", "land", "land_hard",
                             "leek_found", "eat", "eat_done", "chase_catch", "chase_start", "grab", "throw")}
LENS = {"surprise": 1.0, "sneeze": 1.1, "eat": 2.4}


def make_brain(seed=1, **kw):
    return B.Brain(DIALOGUE, LENS, random.Random(seed), walk_speed=50, **kw)


def ctx(body, **kw):
    return B.Ctx(body, BOUNDS, **kw)


class PhysicsTests(unittest.TestCase):
    def test_falls_and_lands(self):
        b = Body(500, 100)
        events = []
        for _ in range(600):
            events += b.step(1 / 60, BOUNDS)
        self.assertTrue(b.grounded)
        self.assertEqual(b.y, BOUNDS.floor)
        self.assertIn("land", events)
        self.assertGreater(b.impact, 0)

    def test_wall_bounce(self):
        b = Body(500, 300)
        b.vx = 3000
        for _ in range(120):
            b.step(1 / 60, BOUNDS)
        self.assertLessEqual(b.x, BOUNDS.right - b.w / 2)

    def test_estimate_velocity(self):
        samples = [(0.00, 0, 0), (0.05, 50, 0), (0.10, 100, 0)]
        vx, vy = estimate_velocity(samples)
        self.assertAlmostEqual(vx, 1000, delta=1)
        self.assertEqual(vy, 0)
        self.assertEqual(estimate_velocity([(0, 0, 0), (1.0, 500, 0)]), (0.0, 0.0))  # muestra vieja


class BrainTests(unittest.TestCase):
    def grounded(self):
        body = Body(500, 800)
        body.grounded = True
        return body

    def test_sleeps_when_user_idle_and_wakes(self):
        br, body = make_brain(sleep_after=60), self.grounded()
        br.update(0.1, ctx(body, user_idle=61))
        self.assertEqual(br.state, B.SLEEP)
        self.assertEqual(br.anim, "sleep")
        br.update(0.1, ctx(body, user_idle=0))
        self.assertEqual(br.state, B.REACT)
        self.assertEqual(br.anim, "surprise")

    def test_ignored_pet_wanders(self):
        br, body = make_brain(3), self.grounded()
        br.neglect = 200
        walks = 0
        for _ in range(60):
            br._pick_next(ctx(body))
            walks += br.state == B.WALK
        self.assertGreater(walks, 25)

    def test_walk_turns_at_wall(self):
        br, body = make_brain(), self.grounded()
        body.x = BOUNDS.right - body.w / 2
        br._enter(B.WALK, "walk_right", 10)
        br._set_walk(1)
        br.update(0.1, ctx(body))
        self.assertLess(br.walk_vx, 0)
        self.assertEqual(br.anim, "walk_left")

    def test_pokes_escalate(self):
        br, body = make_brain(), self.grounded()
        br.poke()
        self.assertEqual(br.anim, "surprise")
        for _ in range(4):
            br.poke()
        self.assertEqual(br.state, B.WALK)   # se harta y se va

    def test_react_rest_and_nap(self):
        br = make_brain()
        br.react("rest", "hola", 30)
        self.assertEqual((br.state, br.bubble), (B.REST, "hola"))
        br.react("sleep", None, 5)
        self.assertEqual(br.state, B.SLEEP)
        body = self.grounded()
        br.update(6, ctx(body, user_idle=0))
        self.assertEqual(br.state, B.REACT)

    def test_leek_fetch_and_eat(self):
        br, body = make_brain(), self.grounded()
        br.update(0.1, ctx(body, leek=(700, True)))
        self.assertEqual(br.state, B.FETCH)
        for _ in range(400):
            body.x += br.walk_vx * 0.05
            br.update(0.05, ctx(body, leek=(700, True)))
            if br.state == B.EAT:
                break
        self.assertEqual(br.state, B.EAT)
        self.assertIn(("eat_leek",), br.events)

    def test_chase_catches_cursor(self):
        br, body = make_brain(), self.grounded()
        for _ in range(40):
            body.x += br.walk_vx * 0.05
            br.update(0.05, ctx(body, cursor=(body.x + 150, 700), cursor_speed=600))
            if br.state == B.CHASE:
                break
        self.assertEqual(br.state, B.CHASE)
        for _ in range(200):
            body.x += br.walk_vx * 0.05
            br.update(0.05, ctx(body, cursor=(800, 700), cursor_speed=0))
            if br.state != B.CHASE:
                break
        self.assertEqual(br.anim, "surprise")

    def test_throw_lands_hard(self):
        br, body = make_brain(), Body(500, 300)
        br.grab()
        body.vx, body.vy = 200, 100
        br.release(body)
        self.assertEqual(br.state, B.AIR)
        for _ in range(600):
            body.step(1 / 60, BOUNDS)
            br.update(1 / 60, ctx(body))
            if br.state != B.AIR:
                break
        self.assertNotEqual(br.state, B.AIR)


class ReactionTests(unittest.TestCase):
    CFG = {"min_gap": 5, "default": {"play": "surprise", "chance": 1.0, "cooldown": 1, "say": ["x"]},
           "rules": [
               {"id": "yt", "title": ["YouTube"], "play": "sing", "cooldown": 60, "say": ["♪"]},
               {"id": "ed", "process": ["Code"], "play": "rest", "duration": 30, "say": ["code"]},
           ]}

    def setUp(self):
        self.t = [0.0]
        self.eng = ReactionEngine(self.CFG, random.Random(0), clock=lambda: self.t[0])

    def test_match_title_and_process(self):
        r = self.eng.handle("title", WindowInfo(1, "Gatos - YouTube - Firefox", "firefox.exe"))
        self.assertEqual(r["rule"], "yt")
        self.t[0] = 10
        r = self.eng.handle("open", WindowInfo(2, "main.py", "Code.exe"))
        self.assertEqual((r["rule"], r["play"], r["duration"]), ("ed", "rest", 30))

    def test_cooldown_and_gap(self):
        info = WindowInfo(1, "YouTube", "chrome")
        self.assertIsNotNone(self.eng.handle("focus", info))
        self.t[0] = 2
        self.assertIsNone(self.eng.handle("focus", info))     # min_gap
        self.t[0] = 20
        self.assertIsNone(self.eng.handle("focus", info))     # cooldown de la regla

    def test_default_only_on_open(self):
        info = WindowInfo(3, "Algo", "desconocido")
        self.assertIsNone(self.eng.handle("title", info))
        self.assertEqual(self.eng.handle("open", info)["rule"], "_default")


class WatcherLogicTests(unittest.TestCase):
    def test_events(self):
        a, b = WindowInfo(1, "A", "a", 10), WindowInfo(2, "B", "b", 11)
        ev, known, fg = compute_events(None, None, {1: a}, a, 99)
        self.assertEqual(ev, [])                                  # primera foto: sin eventos
        ev, known, fg = compute_events(known, fg, {1: a, 2: b}, b, 99)
        self.assertEqual([e[0] for e in ev], ["open"])            # open sin 'focus' duplicado
        b2 = WindowInfo(2, "B otra pestaña", "b", 11)
        ev, known, fg = compute_events(known, fg, {1: a, 2: b2}, b2, 99)
        self.assertEqual([e[0] for e in ev], ["title"])
        ev, known, fg = compute_events(known, fg, {1: a, 2: b2}, a, 99)
        self.assertEqual([e[0] for e in ev], ["focus"])

    def test_ignores_own_windows(self):
        me = WindowInfo(5, "MikuPet", "python", 99)
        ev, _, _ = compute_events(set(), None, {5: me}, me, 99)
        self.assertEqual(ev, [])

    def test_parse_xprop(self):
        out = ('_NET_WM_NAME(UTF8_STRING) = "Hola - Firefox"\nWM_CLASS(STRING) = "Navigator", "firefox"\n'
               '_NET_WM_PID(CARDINAL) = 4242\n_NET_WM_STATE(ATOM) = _NET_WM_STATE_FULLSCREEN\n'
               '_NET_WM_WINDOW_TYPE(ATOM) = _NET_WM_WINDOW_TYPE_NORMAL\n')
        p = parse_xprop(out)
        self.assertEqual((p["title"], p["wm_class"][1], p["pid"], p["fullscreen"]),
                         ("Hola - Firefox", "firefox", 4242, True))


if __name__ == "__main__":
    unittest.main()
