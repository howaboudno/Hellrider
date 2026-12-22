"""Noise gate on the microphone, before the voice chain.

Discord's own gate has to sit at minimum once music is mixed into the same
feed (it would cut soft passages), so typing, coughs and room noise are
gated here instead. Detection is per block (2.7-21 ms) with hysteresis;
the gain envelope is smoothed per sample so word endings are not chopped.

    open  when block RMS >= threshold
    close when block RMS <  threshold - HYSTERESIS_DB, after `hold_ms`
    gain  ramps with `attack_ms` (open) / `release_ms` (close) time constants
    floor is the closed gain (`floor_db`; -80 = effectively muted)
"""

import math

import numpy as np

from .. import SR

HYSTERESIS_DB = 6.0
DEFAULTS = {"enabled": False, "threshold_db": -45.0, "attack_ms": 5.0,
            "hold_ms": 120.0, "release_ms": 150.0, "floor_db": -80.0}
LIMITS = {"threshold_db": (-80.0, 0.0), "attack_ms": (0.5, 100.0),
          "hold_ms": (0.0, 1000.0), "release_ms": (10.0, 2000.0),
          "floor_db": (-80.0, -6.0)}


def clean(cfg: dict | None) -> dict:
    """Validated gate settings (unknown keys dropped, values clamped)."""
    out = dict(DEFAULTS)
    if isinstance(cfg, dict):
        if "enabled" in cfg:
            out["enabled"] = bool(cfg["enabled"])
        for k, (lo, hi) in LIMITS.items():
            if k in cfg:
                try:
                    out[k] = float(min(hi, max(lo, float(cfg[k]))))
                except (TypeError, ValueError):
                    pass
    return out


class NoiseGate:
    def __init__(self, block: int, cfg: dict | None = None):
        self.block = block
        self.out = np.zeros(block, dtype=np.float32)
        self._env = np.zeros(block, dtype=np.float32)
        self._n = np.arange(1, block + 1, dtype=np.float64)
        self.gain = 1.0          # current envelope value (end of last block)
        self.is_open = True
        self._hold_left = 0.0    # seconds of hold remaining
        self.level_db = -100.0   # last block RMS, for the UI
        self.configure(cfg)

    def configure(self, cfg: dict | None) -> None:
        c = clean(cfg)
        self.enabled = c["enabled"]
        self.threshold_db = c["threshold_db"]
        self.hold_s = c["hold_ms"] / 1000.0
        self.floor = 10.0 ** (c["floor_db"] / 20.0)
        # per-sample one-pole coefficients and their powers over one block
        ca = math.exp(-1.0 / (c["attack_ms"] / 1000.0 * SR))
        cr = math.exp(-1.0 / (c["release_ms"] / 1000.0 * SR))
        self._pow_a = np.power(ca, self._n).astype(np.float32)
        self._pow_r = np.power(cr, self._n).astype(np.float32)
        self.cfg = c

    def process(self, x: np.ndarray) -> np.ndarray:
        """Returns the gated block (a reused buffer) — or `x` itself when the
        gate is disabled or fully open, so the dry path stays free."""
        n = len(x)
        e = float(np.dot(x, x)) / max(1, n)
        self.level_db = 10.0 * math.log10(e) if e > 1e-12 else -120.0
        if not self.enabled:
            self.is_open = True
            self.gain = 1.0
            return x
        block_s = n / SR
        if self.level_db >= self.threshold_db:
            self.is_open = True
            self._hold_left = self.hold_s
        elif self.is_open and self.level_db < self.threshold_db - HYSTERESIS_DB:
            self._hold_left -= block_s
            if self._hold_left <= 0.0:
                self.is_open = False
        target = 1.0 if self.is_open else self.floor
        g0 = self.gain
        if abs(g0 - target) < 1e-4:
            self.gain = target
            if target >= 1.0:
                return x
            np.multiply(x, target, out=self.out)
            return self.out
        powers = self._pow_a if target > g0 else self._pow_r
        # g[k] = target + (g0 - target) * c^(k+1)   (exact one-pole response)
        env = self._env
        np.multiply(powers, (g0 - target), out=env)
        env += target
        self.gain = float(env[-1])
        np.multiply(x, env, out=self.out)
        return self.out

    def snapshot(self) -> dict:
        return {"enabled": self.enabled, "open": self.is_open,
                "gain_db": round(20.0 * math.log10(max(self.gain, 1e-6)), 1),
                "level_db": round(self.level_db, 1),
                "threshold_db": self.threshold_db}
