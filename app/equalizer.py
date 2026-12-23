"""Settings > Music > EQ: the presets, which one is on, and telling the player.

Only the user hears it; engine/eq.py says how the listeners do not. Kept in
data/eq.json: {"on", "preset", "own": [{"id", "name", "gains"}]}.
"""

import logging
import re
import threading

from . import storage
from .engine import eq

log = logging.getLogger("eq")

STANDARD = [
    # id, name, dB at 31 62 125 250 500 1k 2k 4k 8k 16k Hz
    ("bass", "Bass", [8, 7, 5, 2, 0, 0, 0, 0, 0, 0]),
    ("less-bass", "Less bass", [-10, -8, -6, -3, -1, 0, 0, 0, 0, 0]),
    ("vocals", "Vocals", [-6, -4, -2, 0, 3, 5, 5, 3, 0, -2]),
    ("treble", "Treble", [0, 0, 0, 0, 0, 0, 2, 5, 7, 8]),
    ("soft-treble", "Softer treble", [0, 0, 0, 0, 0, 0, -2, -5, -8, -10]),
    ("rock", "Rock", [6, 5, 2, -1, -3, -2, 1, 4, 5, 5]),
    ("speech", "Speech", [-12, -10, -6, -1, 2, 4, 5, 3, -3, -8]),
]
MAX_OWN = 50


class Equalizer:
    def __init__(self, path, player):
        self.path = path
        self.player = player                   # player.Player: set_eq(order)
        self.on_change = lambda: None
        self._lock = threading.Lock()
        self._trying = None                    # the bands in the open editor, not saved
        d = storage.load_json(path, {})
        d = d if isinstance(d, dict) else {}
        self.on, self.preset, self.own = bool(d.get("on")), str(d.get("preset") or ""), []
        for p in d.get("own") or []:
            try:
                self.own.append({"id": self._id(str(p["name"])), "name": self._name(p["name"]), "gains": eq.clean(p["gains"])})
                if p.get("id") == d.get("preset"):
                    self.preset = self.own[-1]["id"]
            except (KeyError, TypeError, ValueError) as e:
                log.warning("an EQ preset was left out: %s", e)
        if self._find(self.preset) is None:
            self.preset = STANDARD[0][0]
        self._tell()

    # ------------------------------------------------------------ the presets

    def presets(self) -> list[dict]:
        return [{"id": i, "name": n, "gains": g, "own": False} for i, n, g in STANDARD] + [{**p, "own": True} for p in self.own]

    def _find(self, preset: str) -> dict | None:
        return next((p for p in self.presets() if p["id"] == preset), None)

    def _own(self, preset: str) -> dict:
        got = next((p for p in self.own if p["id"] == preset), None)
        if got is None:
            raise ValueError("a standard preset stays as it is" if self._find(preset) else "that preset is not there any more")
        return got

    def _name(self, name, besides: str = "") -> str:
        name = " ".join(str(name or "").split())[:40]
        if not name:
            raise ValueError("give it a name")
        if any(p["name"].lower() == name.lower() and p["id"] != besides for p in self.presets()):
            raise ValueError(f"there is already a preset called {name}")
        return name

    def _id(self, name: str) -> str:
        base = "own-" + (re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "eq")
        i, n = base, 1
        while self._find(i):
            n += 1
            i = f"{base}-{n}"
        return i

    # ------------------------------------------------------------ changes

    def snapshot(self) -> dict:
        return {"on": self.on, "preset": self.preset, "presets": self.presets(), "bands": list(eq.BANDS), "limit": eq.LIMIT}

    def choose(self, on=None, preset=None) -> None:
        with self._lock:
            if preset is not None:
                if self._find(str(preset)) is None:
                    raise ValueError("that preset is not there any more")
                self.preset, self._trying = str(preset), None
            if on is not None:
                self.on = bool(on)
            self._saved()

    def listen(self, gains) -> None:
        """What the open editor shows, to hear it; None = back to the preset."""
        with self._lock:
            self._trying = None if gains is None else eq.clean(gains)
            self._tell()

    def add(self, name, gains) -> dict:
        with self._lock:
            if len(self.own) >= MAX_OWN:
                raise ValueError(f"{MAX_OWN} presets of your own is the most")
            p = {"id": self._id(str(name)), "name": self._name(name), "gains": eq.clean(gains)}
            self.own.append(p)
            self.on, self.preset = True, p["id"]
            self._saved()
            return p

    def change(self, preset: str, name=None, gains=None) -> dict:
        with self._lock:
            p = self._own(preset)
            new = {"id": p["id"], "name": p["name"] if name is None else self._name(name, besides=preset),
                   "gains": p["gains"] if gains is None else eq.clean(gains)}
            p.update(new)
            self._saved()
            return p

    def delete(self, preset: str) -> dict:
        with self._lock:
            p = self._own(preset)
            self.own.remove(p)
            if self.preset == preset:
                self.preset, self.on = STANDARD[0][0], False      # not suddenly another sound
            self._saved()
            return p

    def _saved(self) -> None:
        self._trying = None
        storage.atomic_write_json(self.path, {"on": self.on, "preset": self.preset, "own": self.own})
        self._tell()
        self.on_change()

    def _tell(self) -> None:
        gains = self._trying or (self._find(self.preset)["gains"] if self.on else None)
        gains = [float(g) for g in gains or eq.FLAT]
        self.player.set_eq({"gains": gains, "pre": eq.headroom(gains)})
