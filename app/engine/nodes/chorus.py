"""Multi-voice chorus: LFO-modulated fractional delay taps."""

import numpy as np

from ..chain import Node

_BASE_MS = 15.0


class ChorusNode(Node):
    TYPE = "chorus"
    LABEL = "Chorus"
    PARAMS = [
        {"name": "rate_hz", "label": "Rate", "min": 0.05, "max": 5.0, "step": 0.01,
         "unit": "Hz", "default": 0.8},
        {"name": "depth_ms", "label": "Depth", "min": 0.5, "max": 25.0, "step": 0.1,
         "unit": "ms", "default": 8.0},
        {"name": "voices", "label": "Voices", "min": 1.0, "max": 4.0, "step": 1.0,
         "default": 2.0},
        {"name": "mix", "label": "Mix", "min": 0.0, "max": 1.0, "step": 0.01,
         "default": 0.5},
    ]

    def _prepare(self):
        b = self.block
        need = int(self.sr * (_BASE_MS + 25.0) / 1000.0) + b + 4
        self.L = 1 << (need - 1).bit_length()
        self.dl = np.zeros(self.L, dtype=np.float32)
        self.wp = self.L  # absolute write counter (starts past zero: no negatives)
        self.t = np.arange(b, dtype=np.float32) / self.sr
        self.i_arr = np.arange(b, dtype=np.float32)
        self.ph = np.zeros(b, dtype=np.float32)
        self.d = np.zeros(b, dtype=np.float32)
        self.rp = np.zeros(b, dtype=np.float32)
        self.fl = np.zeros(b, dtype=np.float32)
        self.frac = np.zeros(b, dtype=np.float32)
        self.idx = np.zeros(b, dtype=np.int64)
        self.tapa = np.zeros(b, dtype=np.float32)
        self.tapb = np.zeros(b, dtype=np.float32)
        self.wet = np.zeros(b, dtype=np.float32)
        self.out = np.zeros(b, dtype=np.float32)
        self.phases = [0.0, 0.25, 0.5, 0.75]
        self._phase = 0.0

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

    def _tap(self, base_wp):
        """Fractional read of self.rp (absolute positions) into self.tapa."""
        np.floor(self.rp, out=self.fl)
        np.subtract(self.rp, self.fl, out=self.frac)
        np.copyto(self.idx, self.fl, casting="unsafe")
        np.take(self.dl, self.idx, out=self.tapa, mode="wrap")
        self.idx += 1
        np.take(self.dl, self.idx, out=self.tapb, mode="wrap")
        np.subtract(self.tapb, self.tapa, out=self.tapb)
        np.multiply(self.tapb, self.frac, out=self.tapb)
        self.tapa += self.tapb

    def _process(self, x):
        f = self.smooth["rate_hz"].step()
        depth = self.smooth["depth_ms"].step() * self.sr / 1000.0
        nv = int(round(self.smooth["voices"].step()))
        nv = max(1, min(4, nv))
        mix = self.smooth["mix"].step()

        base_wp = self.wp  # abs index of x[0] once written
        self._write(x)
        base = _BASE_MS * self.sr / 1000.0

        self.wet[:] = 0.0
        for v in range(nv):
            np.multiply(self.t, f, out=self.ph)
            self.ph += self._phase + self.phases[v]
            np.multiply(self.ph, 2.0 * np.pi, out=self.ph)
            np.sin(self.ph, out=self.ph)
            self.ph += 1.0
            np.multiply(self.ph, 0.5 * depth, out=self.d)
            self.d += base
            np.subtract(self.i_arr, self.d, out=self.rp)
            self.rp += float(base_wp)
            self._tap(base_wp)
            self.wet += self.tapa
        self._phase = (self._phase + f * self.block / self.sr) % 1.0

        self.wet *= 1.0 / (nv ** 0.5)  # power-preserving for decorrelated taps
        np.multiply(self.wet, mix, out=self.wet)
        np.multiply(x, 1.0 - mix, out=self.out)
        self.out += self.wet
        return self.out

    def _reset(self):
        self.dl[:] = 0.0
        self._phase = 0.0
