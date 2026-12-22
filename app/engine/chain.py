"""Node base class, parameter smoothing, and chain assembly (§5.1).

Threading contract (D29): the control thread only ever writes `Smooth.target`
(a single float assignment, atomic under the GIL). The DSP thread ramps the
working value toward the target inside process(). No locks, no reallocation.
"""

import math

import numpy as np

SMOOTH_SECONDS = 0.032


class Smooth:
    __slots__ = ("target", "value", "alpha")

    def __init__(self, value: float):
        self.target = float(value)
        self.value = float(value)
        self.alpha = 1.0

    def set_alpha(self, sr: int, block: int) -> None:
        self.alpha = 1.0 - math.exp(-block / (sr * SMOOTH_SECONDS))

    def step(self) -> float:
        self.value += self.alpha * (self.target - self.value)
        return self.value

    def snap(self) -> float:
        """Jump straight to the target (used by reset() so a newly activated
        preset starts at its set values instead of ramping from stale ones)."""
        self.value = self.target
        return self.value


class Node:
    TYPE = "node"
    LABEL = "Node"
    # Each entry: {name,label,min,max,step,unit,curve} or {name,label,options}
    PARAMS: list[dict] = []
    # Params whose change requires re-running prepare() (buffer geometry etc.)
    STRUCTURAL: frozenset = frozenset()

    def __init__(self, **params):
        self.sr = 0
        self.block = 0
        self._needs_prepare = False
        self.smooth: dict[str, Smooth] = {}
        self.enums: dict[str, str] = {}
        for p in self.PARAMS:
            name = p["name"]
            if "options" in p:
                self.enums[name] = str(params.get(name, p["options"][0]))
            else:
                v = float(params.get(name, p.get("default", p["min"])))
                self.smooth[name] = Smooth(v)

    # -- lifecycle ---------------------------------------------------------
    def prepare(self, sr: int, block: int) -> None:
        self.sr = sr
        self.block = block
        for s in self.smooth.values():
            s.set_alpha(sr, block)
        self._needs_prepare = False
        self._prepare()

    def _prepare(self) -> None:  # override: allocate every buffer here (D25)
        pass

    def process(self, x: np.ndarray) -> np.ndarray:
        if self._needs_prepare:  # rare, structural param changed (logged by engine)
            self.prepare(self.sr, self.block)
        return self._process(x)

    def _process(self, x: np.ndarray) -> np.ndarray:  # override
        return x

    def reset(self) -> None:
        """Clear audio state (delay lines, phases, envelopes) — never params."""
        for s in self.smooth.values():
            s.snap()
        self._reset()

    def _reset(self) -> None:  # override
        pass

    # -- control -----------------------------------------------------------
    def set_param(self, name: str, value) -> None:
        if name in self.enums:
            self.enums[name] = str(value)
            if name in self.STRUCTURAL:
                self._needs_prepare = True
            return
        s = self.smooth.get(name)
        if s is None:
            raise KeyError(f"{self.TYPE}: unknown param {name!r}")
        p = next(p for p in self.PARAMS if p["name"] == name)
        s.target = float(np.clip(float(value), p["min"], p["max"]))
        if name in self.STRUCTURAL:
            self._needs_prepare = True

    def get_params(self, include_hidden: bool = False) -> dict:
        hidden = {p["name"] for p in self.PARAMS if p.get("hidden")}
        out = {n: s.target for n, s in self.smooth.items()
               if include_hidden or n not in hidden}
        out.update(self.enums)
        return out

    def has_param(self, name: str) -> bool:
        return name in self.smooth or name in self.enums

    def describe(self) -> dict:
        vals = self.get_params()
        return {
            "type": self.TYPE,
            "label": self.LABEL,
            "params": [
                {**p, "value": vals[p["name"]]}
                for p in self.PARAMS
                if not p.get("hidden")
            ],
        }


class Chain:
    """Ordered node list; the final limiter is appended by the builder and is
    not user-removable (D30). Exceptions are caught one level up, at the
    engine boundary (D19)."""

    def __init__(self, preset_id: str, nodes: list[Node]):
        self.preset_id = preset_id
        self.nodes = nodes

    def prepare(self, sr: int, block: int) -> None:
        for n in self.nodes:
            n.prepare(sr, block)

    def process(self, x: np.ndarray) -> np.ndarray:
        y = x
        for n in self.nodes:
            y = n.process(y)
        return y

    def reset(self) -> None:
        for n in self.nodes:
            n.reset()

    def set_param(self, node_index: int, name: str, value) -> None:
        self.nodes[node_index].set_param(name, value)

    def set_intensity(self, value: float, snap: bool = False) -> bool:
        """Scale pitch/formant of the spectral stage (if the chain has one)."""
        hit = False
        for n in self.nodes:
            if n.TYPE == "spectral":
                n.set_param("intensity", value)
                if snap:
                    n.smooth["intensity"].snap()
                hit = True
        return hit

    def has_spectral(self) -> bool:
        return any(n.TYPE == "spectral" for n in self.nodes)

    def describe(self) -> list[dict]:
        return [n.describe() for n in self.nodes]
