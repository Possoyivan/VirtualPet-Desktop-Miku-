"""Reglas de reacción a ventanas/pestañas (config/reactions.json). Sin Qt."""
from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from typing import Optional

ALL_EVENTS = ("open", "focus", "title")


def norm_process(name: str) -> str:
    name = (name or "").lower()
    return name[:-4] if name.endswith(".exe") else name


@dataclass
class Rule:
    id: str
    process: list = field(default_factory=list)
    title: list = field(default_factory=list)
    on: tuple = ALL_EVENTS
    say: list = field(default_factory=list)
    play: str = "surprise"
    duration: Optional[float] = None
    cooldown: float = 60.0
    chance: float = 1.0

    @classmethod
    def from_dict(cls, d: dict) -> "Rule":
        return cls(
            id=d["id"],
            process=[norm_process(p) for p in d.get("process", [])],
            title=[t.lower() for t in d.get("title", [])],
            on=tuple(d.get("on", ALL_EVENTS)),
            say=list(d.get("say", [])),
            play=d.get("play", "surprise"),
            duration=d.get("duration"),
            cooldown=float(d.get("cooldown", 60)),
            chance=float(d.get("chance", 1.0)),
        )

    def matches(self, info) -> bool:
        if not (self.process or self.title):
            return False
        if self.process and norm_process(info.process) not in self.process:
            return False
        if self.title and not any(t in info.title.lower() for t in self.title):
            return False
        return True


class ReactionEngine:
    def __init__(self, config: dict, rng: random.Random | None = None, clock=time.monotonic):
        self.min_gap = float(config.get("min_gap", 6.0))
        self.rules = [Rule.from_dict(r) for r in config.get("rules", [])]
        d = config.get("default")
        self.default = Rule.from_dict({"id": "_default", **d}) if d else None
        self.rng, self.clock = rng or random.Random(), clock
        self._last_rule: dict[str, float] = {}
        self._last_any = -1e9

    def handle(self, event: str, info) -> Optional[dict]:
        """Devuelve {'rule','play','say','duration'} o None si no toca reaccionar."""
        now = self.clock()
        if now - self._last_any < self.min_gap:
            return None
        for rule in self.rules:
            if event in rule.on and rule.matches(info):
                return self._fire(rule, now)       # la primera que encaje manda
        if event == "open" and self.default:
            return self._fire(self.default, now)
        return None

    def _fire(self, rule: Rule, now: float) -> Optional[dict]:
        if now - self._last_rule.get(rule.id, -1e9) < rule.cooldown:
            return None
        if self.rng.random() > rule.chance:
            return None
        self._last_rule[rule.id] = self._last_any = now
        return {
            "rule": rule.id,
            "play": rule.play,
            "say": self.rng.choice(rule.say) if rule.say else None,
            "duration": rule.duration,
        }
