"""Channel vocoder: band-pass filterbank + envelope followers (§5.2).

Implementation: overlap-save FFT filterbank. Each band is a 257-tap
linear-phase FIR; carrier and modulator are each filtered through ALL bands
with one rfft(512) + one broadcast multiply + one batched irfft per block.
Envelope followers run as a single batched lfilter across bands. No
per-band Python loop, ~5 C calls per block regardless of band count.
Group delay is a fixed ~2.7 ms (128 samples), well inside the latency budget.
"""

import math

import numpy as np
from scipy.signal import firwin, lfilter

from ..chain import Node

_F_LO = 80.0
_F_HI = 7800.0
_TAPS = 257


class VocoderNode(Node):
    TYPE = "vocoder"
    LABEL = "Vocoder"
    PARAMS = [
        {"name": "carrier", "label": "Carrier",
         "options": ["saw", "square", "noise", "pulse"]},
        {"name": "carrier_hz", "label": "Pitch", "min": 40.0, "max": 500.0,
         "step": 1.0, "unit": "Hz", "curve": "log", "default": 110.0},
        {"name": "bands", "label": "Bands", "min": 8.0, "max": 24.0, "step": 1.0,
         "default": 16.0},
        {"name": "mix", "label": "Mix", "min": 0.0, "max": 1.0, "step": 0.01,
         "default": 1.0},
    ]
    STRUCTURAL = frozenset({"bands"})

    def _prepare(self):
        b = self.block
        self.nfft = 1 << (b + _TAPS - 1 - 1).bit_length()  # >= b + taps - 1
        self.nb = max(8, min(24, int(round(self.smooth["bands"].target))))
        edges = np.geomspace(_F_LO, _F_HI, self.nb + 1)
        H = np.zeros((self.nb, self.nfft // 2 + 1), dtype=np.complex128)
        for i in range(self.nb):
            k = firwin(_TAPS, [edges[i], edges[i + 1]], pass_zero=False, fs=self.sr)
            H[i] = np.fft.rfft(k, self.nfft)
        self.H = H.astype(np.complex64)

        hist = _TAPS - 1
        self.hist = hist
        self.seg_m = np.zeros(self.nfft, dtype=np.float32)  # modulator input segment
        self.seg_c = np.zeros(self.nfft, dtype=np.float32)  # carrier input segment
        self.hist_m = np.zeros(hist, dtype=np.float32)
        self.hist_c = np.zeros(hist, dtype=np.float32)
        self.bands_m = np.zeros((self.nb, b), dtype=np.float32)
        self.bands_c = np.zeros((self.nb, b), dtype=np.float32)
        self.envs = np.zeros((self.nb, b), dtype=np.float32)

        c = math.exp(-1.0 / (self.sr * 0.015))
        self.env_b = np.array([1.0 - c], dtype=np.float32)
        self.env_a = np.array([1.0, -c], dtype=np.float32)
        self.env_zi = np.zeros((self.nb, 1), dtype=np.float32)

        self.ph = np.zeros(b, dtype=np.float32)
        self.i_arr = np.arange(b, dtype=np.float32)
        self.carr = np.zeros(b, dtype=np.float32)
        self.bools = np.zeros(b, dtype=bool)
        self.acc = np.zeros(b, dtype=np.float32)
        self.out = np.zeros(b, dtype=np.float32)
        rng = np.random.default_rng(1387)
        self.noise = rng.standard_normal(2 * self.sr).astype(np.float32) * 0.5
        self.noise_pos = 0
        self._phase = 0.0

    def _carrier(self, kind, f):
        b = self.block
        if kind == "noise":
            p = self.noise_pos
            end = p + b
            if end <= len(self.noise):
                self.carr[:] = self.noise[p:end]
            else:
                k = len(self.noise) - p
                self.carr[:k] = self.noise[p:]
                self.carr[k:] = self.noise[: end - len(self.noise)]
            self.noise_pos = end % len(self.noise)
            return
        np.multiply(self.i_arr, f / self.sr, out=self.ph)
        self.ph += self._phase
        np.mod(self.ph, 1.0, out=self.ph)
        self._phase = (self._phase + f * b / self.sr) % 1.0
        if kind in ("square", "pulse"):
            duty = 0.5 if kind == "square" else 0.2
            np.less(self.ph, duty, out=self.bools)
            np.copyto(self.carr, self.bools)
            np.multiply(self.carr, 2.0, out=self.carr)
            self.carr -= 1.0
        else:  # saw
            np.multiply(self.ph, 2.0, out=self.carr)
            self.carr -= 1.0
        self.carr *= 0.5

    def _filter_bank(self, seg, hist, x, out):
        """Overlap-save: filter x through all bands at once into out (nb, b)."""
        b = self.block
        seg[: self.hist] = hist
        seg[self.hist:self.hist + b] = x
        if self.hist + b < self.nfft:
            seg[self.hist + b:] = 0.0
        hist[:] = seg[b:b + self.hist]
        S = np.fft.rfft(seg[: self.hist + b], self.nfft)
        Y = self.H * S.astype(np.complex64)
        y = np.fft.irfft(Y, self.nfft, axis=-1)
        out[:] = y[:, self.hist:self.hist + b]

    def _process(self, x):
        f = self.smooth["carrier_hz"].step()
        mix = self.smooth["mix"].step()
        self._carrier(self.enums["carrier"], f)

        self._filter_bank(self.seg_m, self.hist_m, x, self.bands_m)
        self._filter_bank(self.seg_c, self.hist_c, self.carr, self.bands_c)

        np.abs(self.bands_m, out=self.envs)
        env, self.env_zi = lfilter(self.env_b, self.env_a, self.envs,
                                   zi=self.env_zi, axis=-1)
        np.multiply(self.bands_c, env, out=self.bands_m)  # reuse as product buf
        np.sum(self.bands_m, axis=0, out=self.acc)

        makeup = 85.0 / math.sqrt(self.nb)
        np.multiply(self.acc, makeup * mix, out=self.acc)
        np.multiply(x, 1.0 - mix, out=self.out)
        self.out += self.acc
        return self.out

    def _reset(self):
        self.hist_m[:] = 0.0
        self.hist_c[:] = 0.0
        self.env_zi[:] = 0.0
        self._phase = 0.0
        self.noise_pos = 0
