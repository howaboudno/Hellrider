"""Freeverb (8 parallel combs + 4 series allpasses), mono, 48 kHz tunings.

The comb damping lowpass is per-sample recursive, so it runs through
scipy.lfilter (C speed). Delay-line feedback is safe to vectorise because
processing happens in 128-sample chunks, shorter than every line.
"""

import numpy as np
from scipy.signal import lfilter

from ..chain import Node

# 44.1 kHz Freeverb tunings scaled by 48/44.1
_COMBS = [1215, 1293, 1390, 1476, 1548, 1623, 1695, 1760]
_ALLPASS = [605, 480, 371, 245]
_CHUNK = 128
_WET_SCALE = 0.35


class ReverbNode(Node):
    TYPE = "reverb"
    LABEL = "Reverb"
    PARAMS = [
        {"name": "size", "label": "Size", "min": 0.0, "max": 1.0, "step": 0.01,
         "default": 0.5},
        {"name": "damping", "label": "Damping", "min": 0.0, "max": 1.0,
         "step": 0.01, "default": 0.5},
        {"name": "predelay_ms", "label": "Pre-delay", "min": 0.0, "max": 100.0,
         "step": 1.0, "unit": "ms", "default": 0.0},
        {"name": "mix", "label": "Mix", "min": 0.0, "max": 1.0, "step": 0.01,
         "default": 0.3},
    ]

    def _prepare(self):
        b = self.block
        self.cbuf = [np.zeros(L, dtype=np.float32) for L in _COMBS]
        self.cpos = [0] * len(_COMBS)
        self.czi = [np.zeros(1, dtype=np.float32) for _ in _COMBS]
        self.abuf = [np.zeros(L, dtype=np.float32) for L in _ALLPASS]
        self.apos = [0] * len(_ALLPASS)
        self.pd_len = int(0.100 * self.sr) + b + 4
        self.pd = np.zeros(self.pd_len, dtype=np.float32)
        self.pd_w = 0
        self.acc = np.zeros(_CHUNK, dtype=np.float32)
        self.tmp = np.zeros(_CHUNK, dtype=np.float32)
        self.tmp2 = np.zeros(_CHUNK, dtype=np.float32)
        self.lp_b = np.zeros(1, dtype=np.float32)
        self.lp_a = np.zeros(2, dtype=np.float32)
        self.lp_a[0] = 1.0
        self.wet = np.zeros(b, dtype=np.float32)
        self.pdin = np.zeros(b, dtype=np.float32)
        self.out = np.zeros(b, dtype=np.float32)

    def _predelay(self, x, d_samps):
        """Write x into the predelay line; read x delayed into self.pdin."""
        n, L = self.block, self.pd_len
        w = self.pd_w
        # write
        end = w + n
        if end <= L:
            self.pd[w:end] = x
        else:
            k = L - w
            self.pd[w:] = x[:k]
            self.pd[: end - L] = x[k:]
        # read at delay d
        r = (w - int(d_samps)) % L
        end = r + n
        if end <= L:
            self.pdin[:] = self.pd[r:end]
        else:
            k = L - r
            self.pdin[:k] = self.pd[r:]
            self.pdin[k:] = self.pd[: end - L]
        self.pd_w = (w + n) % L

    def _process(self, x):
        size = self.smooth["size"].step()
        damping = self.smooth["damping"].step()
        pre = self.smooth["predelay_ms"].step() * self.sr / 1000.0
        mix = self.smooth["mix"].step()

        fb = 0.70 + 0.28 * size
        dc = 0.5 * damping
        self.lp_b[0] = 1.0 - dc
        self.lp_a[1] = -dc

        self._predelay(x, pre)

        b = self.block
        for c0 in range(0, b, _CHUNK):
            n = min(_CHUNK, b - c0)
            xin = self.pdin[c0:c0 + n]
            acc = self.acc[:n]
            acc[:] = 0.0

            for ci, L in enumerate(_COMBS):
                buf, pos = self.cbuf[ci], self.cpos[ci]
                end = pos + n
                if end <= L:
                    rd = buf[pos:end]
                    acc += rd
                    filt, self.czi[ci] = lfilter(self.lp_b, self.lp_a, rd,
                                                 zi=self.czi[ci])
                    np.multiply(filt, fb, out=self.tmp[:n])
                    self.tmp[:n] += xin
                    buf[pos:end] = self.tmp[:n]
                else:
                    k = L - pos
                    self.tmp2[:k] = buf[pos:]
                    self.tmp2[k:n] = buf[: n - k]
                    rd = self.tmp2[:n]
                    acc += rd
                    filt, self.czi[ci] = lfilter(self.lp_b, self.lp_a, rd,
                                                 zi=self.czi[ci])
                    np.multiply(filt, fb, out=self.tmp[:n])
                    self.tmp[:n] += xin
                    buf[pos:] = self.tmp[:k]
                    buf[: n - k] = self.tmp[k:n]
                self.cpos[ci] = end % L

            acc *= 1.0 / len(_COMBS)

            for ai, L in enumerate(_ALLPASS):
                buf, pos = self.abuf[ai], self.apos[ai]
                end = pos + n
                if end <= L:
                    self.tmp2[:n] = buf[pos:end]          # bufout
                    np.multiply(self.tmp2[:n], 0.5, out=self.tmp[:n])
                    self.tmp[:n] += acc                    # new buffer value
                    buf[pos:end] = self.tmp[:n]
                else:
                    k = L - pos
                    self.tmp2[:k] = buf[pos:]
                    self.tmp2[k:n] = buf[: n - k]
                    np.multiply(self.tmp2[:n], 0.5, out=self.tmp[:n])
                    self.tmp[:n] += acc
                    buf[pos:] = self.tmp[:k]
                    buf[: n - k] = self.tmp[k:n]
                # output = bufout - input
                np.subtract(self.tmp2[:n], acc, out=acc)
                self.apos[ai] = end % L

            np.multiply(acc, _WET_SCALE, out=self.wet[c0:c0 + n])

        np.multiply(self.wet, mix, out=self.wet)
        np.multiply(x, 1.0 - mix, out=self.out)
        self.out += self.wet
        return self.out

    def _reset(self):
        for bufs in (self.cbuf, self.abuf):
            for bu in bufs:
                bu[:] = 0.0
        for zi in self.czi:
            zi[:] = 0.0
        self.pd[:] = 0.0
