"""Cheap time-domain pitch layer (§5.2 detune_layer).

Granular dual-tap shifter: two delay taps sweep through a 40 ms grain window
at rate (1-ratio), 180 degrees apart, crossfaded with sin^2 windows that sum
to unity. Adds the shifted layer UNDER the dry voice at level_db — it is an
additive body layer, not a wet/dry replacement.
"""

import numpy as np

from ..chain import Node
from .basic import db_to_lin

_GRAIN = 1920  # 40 ms at 48 kHz


class DetuneLayerNode(Node):
    TYPE = "detune_layer"
    LABEL = "Detune layer"
    PARAMS = [
        {"name": "semitones", "label": "Pitch", "min": -24.0, "max": 24.0,
         "step": 1.0, "unit": "st", "default": -12.0},
        {"name": "level_db", "label": "Level", "min": -36.0, "max": 0.0,
         "step": 0.5, "unit": "dB", "default": -12.0},
        {"name": "delay_ms", "label": "Pre-delay", "min": 0.0, "max": 60.0,
         "step": 1.0, "unit": "ms", "default": 10.0},
    ]

    def _prepare(self):
        b = self.block
        need = _GRAIN + int(0.060 * self.sr) + b + 4
        self.L = 1 << (need - 1).bit_length()
        self.dl = np.zeros(self.L, dtype=np.float32)
        self.wp = self.L
        self.i_arr = np.arange(b, dtype=np.float32)
        self.ph = np.zeros(b, dtype=np.float32)
        self.g = np.zeros(b, dtype=np.float32)
        self.d = np.zeros(b, dtype=np.float32)
        self.rp = np.zeros(b, dtype=np.float32)
        self.fl = np.zeros(b, dtype=np.float32)
        self.frac = np.zeros(b, dtype=np.float32)
        self.idx = np.zeros(b, dtype=np.int64)
        self.tapa = np.zeros(b, dtype=np.float32)
        self.tapb = np.zeros(b, dtype=np.float32)
        self.layer = np.zeros(b, dtype=np.float32)
        self.out = np.zeros(b, dtype=np.float32)
        self._p = 0.0

    def _write(self, x):
        w = self.wp % self.L
        end = w + self.block
        if end <= self.L:
            self.dl[w:end] = x
        else:
            k = self.L - w
            self.dl[w:] = x[:k]
            self.dl[: end - self.L] = x[k:]
        self.wp += self.block

    def _tap_into(self, acc, base_wp, offset, base_delay):
        """One grain tap at phasor offset; windowed and accumulated into acc."""
        np.multiply(self.i_arr, self._inc, out=self.ph)
        self.ph += self._p + offset
        np.mod(self.ph, 1.0, out=self.ph)
        # gain window: sin^2(pi * phase); the two taps sum to 1
        np.multiply(self.ph, np.pi, out=self.g)
        np.sin(self.g, out=self.g)
        np.multiply(self.g, self.g, out=self.g)
        # delay: phase * grain + base
        np.multiply(self.ph, float(_GRAIN), out=self.d)
        self.d += base_delay
        np.subtract(self.i_arr, self.d, out=self.rp)
        self.rp += float(base_wp)
        np.floor(self.rp, out=self.fl)
        np.subtract(self.rp, self.fl, out=self.frac)
        np.copyto(self.idx, self.fl, casting="unsafe")
        np.take(self.dl, self.idx, out=self.tapa, mode="wrap")
        self.idx += 1
        np.take(self.dl, self.idx, out=self.tapb, mode="wrap")
        np.subtract(self.tapb, self.tapa, out=self.tapb)
        np.multiply(self.tapb, self.frac, out=self.tapb)
        self.tapa += self.tapb
        np.multiply(self.tapa, self.g, out=self.tapa)
        acc += self.tapa

    def _process(self, x):
        semis = self.smooth["semitones"].step()
        lvl = db_to_lin(self.smooth["level_db"].step())
        base_delay = self.smooth["delay_ms"].step() * self.sr / 1000.0 + 2.0

        ratio = 2.0 ** (semis / 12.0)
        self._inc = (1.0 - ratio) / _GRAIN  # phasor increment per sample

        base_wp = self.wp
        self._write(x)

        self.layer[:] = 0.0
        self._tap_into(self.layer, base_wp, 0.0, base_delay)
        self._tap_into(self.layer, base_wp, 0.5, base_delay)
        self._p = (self._p + self._inc * self.block) % 1.0

        np.multiply(self.layer, lvl, out=self.layer)
        np.add(x, self.layer, out=self.out)
        return self.out

    def _reset(self):
        self.dl[:] = 0.0
        self._p = 0.0
