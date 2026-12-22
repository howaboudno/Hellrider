"""Feedback delay with in-loop damping filter.

Feedback correctness: the delay line is processed in chunks no longer than
the delay time, so every read only touches samples written in previous
chunks. Delay time is smoothed slowly (250 ms) with fractional reads — moving
the time slider glides tape-style instead of clicking.
"""

import math

import numpy as np

from ..chain import Node
from .biquad import OnePole


class DelayNode(Node):
    TYPE = "delay"
    LABEL = "Delay"
    PARAMS = [
        {"name": "time_ms", "label": "Time", "min": 1.0, "max": 1200.0,
         "step": 1.0, "unit": "ms", "curve": "log", "default": 300.0},
        {"name": "feedback", "label": "Feedback", "min": 0.0, "max": 0.95,
         "step": 0.01, "default": 0.35},
        {"name": "mix", "label": "Mix", "min": 0.0, "max": 1.0, "step": 0.01,
         "default": 0.3},
        {"name": "filter_hz", "label": "Damping", "min": 200.0, "max": 12000.0,
         "step": 10.0, "unit": "Hz", "curve": "log", "default": 4000.0},
    ]

    def _prepare(self):
        b = self.block
        self.L = 65536  # 1.37 s at 48 kHz
        self.dl = np.zeros(self.L, dtype=np.float32)
        self.wp = self.L
        self.i_arr = np.arange(b, dtype=np.float32)
        self.rp = np.zeros(b, dtype=np.float32)
        self.fl = np.zeros(b, dtype=np.float32)
        self.frac = np.zeros(b, dtype=np.float32)
        self.idx = np.zeros(b, dtype=np.int64)
        self.tapa = np.zeros(b, dtype=np.float32)
        self.tapb = np.zeros(b, dtype=np.float32)
        self.wet = np.zeros(b, dtype=np.float32)
        self.wchunk = np.zeros(b, dtype=np.float32)
        self.out = np.zeros(b, dtype=np.float32)
        self.lp = OnePole()
        self._fc = -1.0
        self._time_cur = self.smooth["time_ms"].value
        self._alpha_slow = 1.0 - math.exp(-b / (self.sr * 0.25))

    def _write_at(self, wp, data, n):
        w = wp % self.L
        end = w + n
        if end <= self.L:
            self.dl[w:end] = data[:n]
        else:
            k = self.L - w
            self.dl[w:] = data[:k]
            self.dl[: end - self.L] = data[k:n]

    def _process(self, x):
        self._time_cur += self._alpha_slow * (self.smooth["time_ms"].target - self._time_cur)
        self.smooth["time_ms"].value = self._time_cur
        fb = self.smooth["feedback"].step()
        mix = self.smooth["mix"].step()
        fc = self.smooth["filter_hz"].step()
        if abs(fc - self._fc) > 1.0:
            self.lp.set_cutoff(self.sr, fc)
            self._fc = fc

        d = max(self._time_cur * self.sr / 1000.0, 40.0)
        b = self.block
        done = 0
        while done < b:
            chunk = min(b - done, max(16, int(d) - 2))
            i0, i1 = done, done + chunk
            # read wet at (write position of sample i) - d
            np.add(self.i_arr[:chunk], float(self.wp + done), out=self.rp[:chunk])
            self.rp[:chunk] -= d
            np.floor(self.rp[:chunk], out=self.fl[:chunk])
            np.subtract(self.rp[:chunk], self.fl[:chunk], out=self.frac[:chunk])
            np.copyto(self.idx[:chunk], self.fl[:chunk], casting="unsafe")
            np.take(self.dl, self.idx[:chunk], out=self.tapa[:chunk], mode="wrap")
            self.idx[:chunk] += 1
            np.take(self.dl, self.idx[:chunk], out=self.tapb[:chunk], mode="wrap")
            np.subtract(self.tapb[:chunk], self.tapa[:chunk], out=self.tapb[:chunk])
            np.multiply(self.tapb[:chunk], self.frac[:chunk], out=self.tapb[:chunk])
            self.tapa[:chunk] += self.tapb[:chunk]

            filt = self.lp.process(self.tapa[:chunk])
            self.wet[i0:i1] = filt
            np.multiply(filt, fb, out=self.wchunk[:chunk])
            self.wchunk[:chunk] += x[i0:i1]
            self._write_at(self.wp + done, self.wchunk, chunk)
            done += chunk
        self.wp += b

        np.multiply(self.wet, mix, out=self.wet)
        np.multiply(x, 1.0 - mix, out=self.out)
        self.out += self.wet
        return self.out

    def _reset(self):
        self.dl[:] = 0.0
        self.lp.reset()
        self._time_cur = self.smooth["time_ms"].value
