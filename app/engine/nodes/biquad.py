"""RBJ cookbook biquad processed with scipy.sosfilt (C loop, float32)."""

import math

import numpy as np
from scipy.signal import sosfilt


class Biquad:
    __slots__ = ("sos", "zi")

    def __init__(self):
        self.sos = np.zeros((1, 6), dtype=np.float32)
        self.sos[0, 0] = 1.0
        self.sos[0, 3] = 1.0
        self.zi = np.zeros((1, 2), dtype=np.float32)

    def set(self, kind: str, sr: int, freq: float, q: float, gain_db: float = 0.0) -> None:
        freq = min(max(freq, 10.0), sr * 0.47)
        q = max(q, 0.05)
        w0 = 2.0 * math.pi * freq / sr
        cw, sw = math.cos(w0), math.sin(w0)
        alpha = sw / (2.0 * q)

        if kind == "lpf":
            b0 = (1 - cw) / 2; b1 = 1 - cw; b2 = (1 - cw) / 2
            a0 = 1 + alpha;    a1 = -2 * cw; a2 = 1 - alpha
        elif kind == "hpf":
            b0 = (1 + cw) / 2; b1 = -(1 + cw); b2 = (1 + cw) / 2
            a0 = 1 + alpha;    a1 = -2 * cw;   a2 = 1 - alpha
        elif kind == "peak":
            A = 10.0 ** (gain_db / 40.0)
            b0 = 1 + alpha * A; b1 = -2 * cw; b2 = 1 - alpha * A
            a0 = 1 + alpha / A; a1 = -2 * cw; a2 = 1 - alpha / A
        else:
            raise ValueError(kind)

        s = self.sos[0]
        s[0] = b0 / a0; s[1] = b1 / a0; s[2] = b2 / a0
        s[3] = 1.0;     s[4] = a1 / a0; s[5] = a2 / a0

    def process(self, x: np.ndarray) -> np.ndarray:
        y, self.zi = sosfilt(self.sos, x, zi=self.zi)
        return y

    def reset(self) -> None:
        self.zi[:] = 0.0


class OnePole:
    """One-pole lowpass y[n] = b*x[n] + a*y[n-1], via scipy lfilter."""

    __slots__ = ("b", "a", "zi")

    def __init__(self):
        self.b = np.zeros(1, dtype=np.float32)
        self.a = np.zeros(2, dtype=np.float32)
        self.a[0] = 1.0
        self.zi = np.zeros(1, dtype=np.float32)

    def set_cutoff(self, sr: int, freq: float) -> None:
        freq = min(max(freq, 5.0), sr * 0.47)
        c = math.exp(-2.0 * math.pi * freq / sr)
        self.b[0] = 1.0 - c
        self.a[1] = -c

    def set_time_constant(self, sr: int, seconds: float) -> None:
        c = math.exp(-1.0 / (sr * max(seconds, 1e-5)))
        self.b[0] = 1.0 - c
        self.a[1] = -c

    def process(self, x: np.ndarray) -> np.ndarray:
        from scipy.signal import lfilter
        y, self.zi = lfilter(self.b, self.a, x, zi=self.zi)
        return y

    def reset(self) -> None:
        self.zi[:] = 0.0
