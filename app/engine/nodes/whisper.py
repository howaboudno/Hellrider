"""Whisperize: STFT with randomised phase (§5.2).

`amount` crossfades a latency-matched dry path against the fully
phase-randomised signal. Random phases come from a pregenerated pool of unit
phasors, so the audio thread never touches an RNG.
"""

import numpy as np

from ..chain import Node

_N = 1024
_HOP = 256
_POOL = 64


class WhisperizeNode(Node):
    TYPE = "whisperize"
    LABEL = "Whisperize"
    PARAMS = [
        {"name": "amount", "label": "Amount", "min": 0.0, "max": 1.0,
         "step": 0.01, "default": 0.7},
    ]

    def _prepare(self):
        b = self.block
        self.win = (0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(_N) / _N)).astype(np.float32)
        # exact OLA normalisation for win^2 at 75% overlap
        acc = np.zeros(_HOP)
        for k in range(_N // _HOP):
            acc += (self.win[k * _HOP:(k + 1) * _HOP] ** 2)
        self.ola_norm = float(np.mean(acc))

        self.in_buf = np.zeros(_N, dtype=np.float32)      # sliding window
        self.in_pend = 0
        self.frame = np.zeros(_N, dtype=np.float32)
        self.ola = np.zeros(_N + b + _HOP, dtype=np.float32)
        self.out_fifo = np.zeros(8192, dtype=np.float32)
        self.of_r = 0
        self.of_w = _N - _HOP  # prime with latency worth of silence
        self.dry_dl = np.zeros(_N - _HOP + b, dtype=np.float32)
        self.dry_out = np.zeros(b, dtype=np.float32)
        self.wet_out = np.zeros(b, dtype=np.float32)
        self.out = np.zeros(b, dtype=np.float32)

        rng = np.random.default_rng(977)
        ph = rng.uniform(0.0, 2.0 * np.pi, size=(_POOL, _N // 2 + 1))
        self.pool = np.exp(1j * ph).astype(np.complex64)
        self.pool_i = 0
        self.hold = np.zeros(_N, dtype=np.float32)  # pending input accumulator
        self.hold_n = 0

    def _do_frame(self):
        np.multiply(self.in_buf, self.win, out=self.frame)
        X = np.fft.rfft(self.frame)
        mag = np.abs(X)
        Y = mag.astype(np.complex64) * self.pool[self.pool_i]
        self.pool_i = (self.pool_i + 1) % _POOL
        y = np.fft.irfft(Y).astype(np.float32)
        y *= self.win
        y *= 1.0 / self.ola_norm
        # overlap-add
        self.ola[:_N - _HOP] = self.ola[_HOP:_N]
        self.ola[_N - _HOP:_N] = 0.0
        self.ola[:_N] += y
        # emit hop
        w = self.of_w % len(self.out_fifo)
        end = w + _HOP
        if end <= len(self.out_fifo):
            self.out_fifo[w:end] = self.ola[:_HOP]
        else:
            k = len(self.out_fifo) - w
            self.out_fifo[w:] = self.ola[:k]
            self.out_fifo[: end - len(self.out_fifo)] = self.ola[k:_HOP]
        self.of_w += _HOP

    def _process(self, x):
        amount = self.smooth["amount"].step()
        b = self.block
        # dry latency-match (N-HOP samples)
        lat = _N - _HOP
        self.dry_dl[lat:lat + b] = x
        self.dry_out[:] = self.dry_dl[:b]
        self.dry_dl[:lat] = self.dry_dl[b:lat + b]

        # feed STFT
        done = 0
        while done < b:
            take = min(_HOP - self.hold_n, b - done)
            self.hold[self.hold_n:self.hold_n + take] = x[done:done + take]
            self.hold_n += take
            done += take
            if self.hold_n == _HOP:
                self.in_buf[:_N - _HOP] = self.in_buf[_HOP:]
                self.in_buf[_N - _HOP:] = self.hold[:_HOP]
                self.hold_n = 0
                self._do_frame()

        # pull block from fifo
        L = len(self.out_fifo)
        r = self.of_r % L
        end = r + b
        if end <= L:
            self.wet_out[:] = self.out_fifo[r:end]
        else:
            k = L - r
            self.wet_out[:k] = self.out_fifo[r:]
            self.wet_out[k:] = self.out_fifo[: end - L]
        self.of_r += b

        # +6 dB makeup: random-phase OLA sums incoherently and reads quiet
        np.multiply(self.wet_out, 2.0 * amount, out=self.wet_out)
        np.multiply(self.dry_out, 1.0 - amount, out=self.out)
        self.out += self.wet_out
        return self.out

    def _reset(self):
        self.in_buf[:] = 0.0
        self.ola[:] = 0.0
        self.out_fifo[:] = 0.0
        self.of_r = 0
        self.of_w = _N - _HOP
        self.dry_dl[:] = 0.0
        self.hold_n = 0
