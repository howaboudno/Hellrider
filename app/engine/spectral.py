"""STFT phase vocoder with combined pitch + formant shift (§5.3, D32).

One 1024/256 Hann STFT per chain (D31). Pitch shifting is done as D32
describes it: phase-vocoder TIME-STRETCH by 1/ratio (synthesis hop != analysis
hop; bins never move, so closely spaced voice harmonics cannot smear into
each other) followed by resampling by ratio back to true time. The synthesis
hop is quantised to an integer, so the realised ratio (256/Hs) is within ~2
cents of the request — inaudible, and it makes the stretch/resample balance
exact per block.

Formant handling per D32: the spectral envelope is extracted from the INPUT
frame by cepstral liftering (40 quefrency bins), the excitation = mag/env,
and a pre-warped envelope env(f * r / F) is applied before resampling, so
after the resample the envelope sits at env(f / F): formants move by
2^(formant/12) independent of pitch.

Loose identity phase locking (Laroche-Dolson) keeps harmonic lobes vertically
coherent — this is what separates "creature" from "drainpipe robot".

Algorithmic latency: N - hop = 768 samples = 16 ms (D33), constant for every
block size (input is re-chunked to hop internally; the output FIFO is primed
with exactly one latency's worth of silence).
"""

import numpy as np

from .chain import Node

N = 1024
HOP = 256
LATENCY = N - HOP  # 768 samples = 16 ms
_LIFTER = 40
_EPS = 1e-9
_FIFO = 32768


class SpectralNode(Node):
    TYPE = "spectral"
    LABEL = "Pitch / Formant"
    PARAMS = [
        {"name": "pitch_semitones", "label": "Pitch", "min": -24.0, "max": 24.0,
         "step": 0.5, "unit": "st", "default": 0.0},
        {"name": "formant_semitones", "label": "Formant", "min": -12.0,
         "max": 12.0, "step": 0.5, "unit": "st", "default": 0.0},
        {"name": "mix", "label": "Mix", "min": 0.0, "max": 1.0, "step": 0.01,
         "default": 1.0},
        # Row-level "how much of this character": scales pitch AND formant
        # together. Hidden from the node editor; driven by the engine.
        {"name": "intensity", "label": "Intensity", "min": 0.0, "max": 1.5,
         "step": 0.05, "default": 1.0, "hidden": True},
    ]

    def _prepare(self):
        b = self.block
        n = np.arange(N)
        self.win = (0.5 - 0.5 * np.cos(2.0 * np.pi * n / N)).astype(np.float64)
        self.win2 = self.win * self.win

        self.bins = np.arange(N // 2 + 1, dtype=np.float64)
        self.omega = 2.0 * np.pi * self.bins * HOP / N  # nominal rad/hop

        self.in_buf = np.zeros(N, dtype=np.float32)
        self.hold = np.zeros(HOP, dtype=np.float32)
        self.hold_n = 0
        self.frame = np.zeros(N, dtype=np.float64)

        # overlap-add accumulators for the STRETCHED stream (+ window power)
        self.ola = np.zeros(2 * N, dtype=np.float64)
        self.norm = np.zeros(2 * N, dtype=np.float64)

        # stretched-domain FIFO, consumed with a fractional-step reader
        self.st = np.zeros(_FIFO, dtype=np.float32)
        self.st_w = 0          # absolute write count (int)
        self.st_r = 0.0        # absolute read position (float)

        self.dry_dl = np.zeros(LATENCY + b, dtype=np.float32)
        self.dry_out = np.zeros(b, dtype=np.float32)
        self.wet_out = np.zeros(b, dtype=np.float32)
        self.out = np.zeros(b, dtype=np.float32)

        self.phi_prev = np.zeros(N // 2 + 1, dtype=np.float64)
        self.psi = np.zeros(N // 2 + 1, dtype=np.float64)
        self._first = True
        self._reset_streams()

    def _reset_streams(self):
        self.st[:] = 0.0
        self.st_w = LATENCY
        self.st_r = 0.0
        self.ola[:] = 0.0
        self.norm[:] = 0.0

    # ------------------------------------------------------------- frame DSP

    def _do_frame(self, Hs: int, rr: float, F: float):
        np.multiply(self.in_buf, self.win, out=self.frame)
        X = np.fft.rfft(self.frame)
        mag = np.abs(X)
        phi = np.angle(X)

        # spectral envelope by cepstral liftering of the INPUT frame (D32)
        logm = np.log(mag + _EPS)
        ceps = np.fft.irfft(logm)
        ceps[_LIFTER + 1: N - _LIFTER] = 0.0
        env = np.exp(np.fft.rfft(ceps).real)
        exc = mag / env

        # pre-warped envelope: after resampling by rr this lands at env(f/F)
        warp = rr / F
        if abs(warp - 1.0) > 1e-6:
            env_p = np.interp(self.bins * warp, self.bins, env,
                              right=float(env[-1]))
        else:
            env_p = env
        mag_out = exc * env_p

        # phase advance -> true frequency, accumulated at the synthesis hop
        if self._first:
            self.phi_prev[:] = phi
            self.psi[:] = phi
            self._first = False
        d = phi - self.phi_prev - self.omega
        d -= 2.0 * np.pi * np.round(d / (2.0 * np.pi))
        adv = self.omega + d                       # rad per analysis hop
        self.phi_prev[:] = phi
        self.psi += adv * (Hs / HOP)               # time-stretch phase update
        np.mod(self.psi + np.pi, 2.0 * np.pi, out=self.psi)
        self.psi -= np.pi

        # loose identity phase locking around magnitude peaks
        m1 = mag[1:-1]
        peak_mask = np.zeros(len(mag), dtype=bool)
        peak_mask[1:-1] = (m1 > mag[:-2]) & (m1 >= mag[2:]) & (m1 > 1e-7)
        peaks = np.flatnonzero(peak_mask)
        if len(peaks) >= 2:
            mids = (peaks[:-1] + peaks[1:]) / 2.0
            region = np.searchsorted(mids, self.bins)
            p = peaks[region]
            psi_out = self.psi[p] + phi - phi[p]
        else:
            psi_out = self.psi

        y = np.fft.irfft(mag_out * np.exp(1j * psi_out))
        y *= self.win

        # overlap-add stretched frame + window power, then emit Hs samples
        self.ola[:N] += y
        self.norm[:N] += self.win2
        seg = self.ola[:Hs] / np.maximum(self.norm[:Hs], 1e-3)

        L = _FIFO
        w = self.st_w % L
        end = w + Hs
        if end <= L:
            self.st[w:end] = seg
        else:
            k = L - w
            self.st[w:] = seg[:k]
            self.st[: end - L] = seg[k:]
        self.st_w += Hs

        self.ola[:-Hs] = self.ola[Hs:]
        self.ola[-Hs:] = 0.0
        self.norm[:-Hs] = self.norm[Hs:]
        self.norm[-Hs:] = 0.0

    # ------------------------------------------------------------- block I/O

    def _process(self, x):
        b = self.block
        k = self.smooth["intensity"].step()
        semis = self.smooth["pitch_semitones"].step() * k
        form = self.smooth["formant_semitones"].step() * k
        mix = self.smooth["mix"].step()

        r = 2.0 ** (semis / 12.0)
        Hs = int(round(HOP * r))       # stretch by r, then read back at step r
        Hs = max(64, min(704, Hs))     # clamp: keeps OLA overlap sane
        rr = Hs / HOP                  # realised ratio (<= 2 cents off)
        F = 2.0 ** (form / 12.0)

        # latency-matched dry path
        self.dry_dl[LATENCY:LATENCY + b] = x
        self.dry_out[:] = self.dry_dl[:b]
        self.dry_dl[:LATENCY] = self.dry_dl[b:LATENCY + b]

        done = 0
        while done < b:
            take = min(HOP - self.hold_n, b - done)
            self.hold[self.hold_n:self.hold_n + take] = x[done:done + take]
            self.hold_n += take
            done += take
            if self.hold_n == HOP:
                self.in_buf[: N - HOP] = self.in_buf[HOP:]
                self.in_buf[N - HOP:] = self.hold
                self.hold_n = 0
                self._do_frame(Hs, rr, F)

        # resample the stretched stream back to true time: step = Hs/HOP
        step = Hs / HOP
        avail = self.st_w - self.st_r
        need = step * b + 2.0
        if avail < need:               # start-up cushion only
            self.st_r = max(0.0, self.st_w - need)
        pos = self.st_r + step * np.arange(b)
        i0 = np.floor(pos).astype(np.int64)
        frac = (pos - i0).astype(np.float32)
        a = np.take(self.st, i0 % _FIFO, mode="wrap")
        c = np.take(self.st, (i0 + 1) % _FIFO, mode="wrap")
        self.wet_out[:] = a + (c - a) * frac
        self.st_r += step * b

        np.multiply(self.wet_out, mix, out=self.wet_out)
        np.multiply(self.dry_out, 1.0 - mix, out=self.out)
        self.out += self.wet_out
        return self.out

    def _reset(self):
        self.in_buf[:] = 0.0
        self.hold_n = 0
        self.dry_dl[:] = 0.0
        self.phi_prev[:] = 0.0
        self.psi[:] = 0.0
        self._first = True
        self._reset_streams()
