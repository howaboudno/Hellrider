"""Time-domain nodes: gain, filters, gate, ring mod, bitcrush, distortion,
tremolo, stutter, and the always-last limiter (§5.2).

All buffers are allocated in _prepare(); the steady-state path uses `out=`
numpy ops and small C-level scipy calls only (see D25 note in README-dev).
"""

import math

import numpy as np
from scipy.ndimage import maximum_filter1d

from ..chain import Node
from .biquad import Biquad, OnePole


def db_to_lin(db: float) -> float:
    return 10.0 ** (db / 20.0)


class GainNode(Node):
    TYPE = "gain"
    LABEL = "Gain"
    PARAMS = [
        {"name": "db", "label": "Gain", "min": -24.0, "max": 24.0, "step": 0.1,
         "unit": "dB", "default": 0.0},
    ]

    def _prepare(self):
        self.out = np.zeros(self.block, dtype=np.float32)
        self.ramp = np.linspace(0.0, 1.0, self.block, dtype=np.float32)
        self.tmp = np.zeros(self.block, dtype=np.float32)
        self._last = db_to_lin(self.smooth["db"].value)

    def _process(self, x):
        g = db_to_lin(self.smooth["db"].step())
        np.multiply(self.ramp, g - self._last, out=self.tmp)
        self.tmp += self._last
        np.multiply(x, self.tmp, out=self.out)
        self._last = g
        return self.out

    def _reset(self):
        self._last = db_to_lin(self.smooth["db"].value)


class _BiquadNode(Node):
    KIND = ""

    def _prepare(self):
        self.bq = Biquad()
        self._last_f = -1.0
        self._last_q = -1.0
        self._last_g = 1e9

    def _coeffs(self, f, q, g=0.0):
        if (abs(f - self._last_f) > 0.001 * max(self._last_f, 1.0)
                or abs(q - self._last_q) > 1e-4 or abs(g - self._last_g) > 1e-3):
            self.bq.set(self.KIND, self.sr, f, q, g)
            self._last_f, self._last_q, self._last_g = f, q, g

    def _reset(self):
        self.bq.reset()
        # force coefficient refresh at snapped values
        self._last_f = -1.0


class HpfNode(_BiquadNode):
    TYPE = "hpf"
    LABEL = "High-pass"
    KIND = "hpf"
    PARAMS = [
        {"name": "freq", "label": "Frequency", "min": 20.0, "max": 2000.0,
         "step": 1.0, "unit": "Hz", "curve": "log", "default": 100.0},
        {"name": "q", "label": "Q", "min": 0.3, "max": 4.0, "step": 0.01,
         "default": 0.707},
    ]

    def _process(self, x):
        self._coeffs(self.smooth["freq"].step(), self.smooth["q"].step())
        return self.bq.process(x)


class LpfNode(_BiquadNode):
    TYPE = "lpf"
    LABEL = "Low-pass"
    KIND = "lpf"
    PARAMS = [
        {"name": "freq", "label": "Frequency", "min": 200.0, "max": 18000.0,
         "step": 1.0, "unit": "Hz", "curve": "log", "default": 8000.0},
        {"name": "q", "label": "Q", "min": 0.3, "max": 4.0, "step": 0.01,
         "default": 0.707},
    ]

    def _process(self, x):
        self._coeffs(self.smooth["freq"].step(), self.smooth["q"].step())
        return self.bq.process(x)


class PeakNode(_BiquadNode):
    TYPE = "peak"
    LABEL = "Peak EQ"
    KIND = "peak"
    PARAMS = [
        {"name": "freq", "label": "Frequency", "min": 50.0, "max": 12000.0,
         "step": 1.0, "unit": "Hz", "curve": "log", "default": 1000.0},
        {"name": "gain_db", "label": "Gain", "min": -18.0, "max": 18.0,
         "step": 0.1, "unit": "dB", "default": 0.0},
        {"name": "q", "label": "Q", "min": 0.2, "max": 8.0, "step": 0.01,
         "default": 1.0},
    ]

    def _process(self, x):
        self._coeffs(self.smooth["freq"].step(), self.smooth["q"].step(),
                     self.smooth["gain_db"].step())
        return self.bq.process(x)


class BandpassNode(Node):
    TYPE = "bandpass"
    LABEL = "Band-pass"
    PARAMS = [
        {"name": "low", "label": "Low cut", "min": 20.0, "max": 4000.0,
         "step": 1.0, "unit": "Hz", "curve": "log", "default": 300.0},
        {"name": "high", "label": "High cut", "min": 500.0, "max": 18000.0,
         "step": 1.0, "unit": "Hz", "curve": "log", "default": 4000.0},
    ]

    def _prepare(self):
        self.hp = Biquad()
        self.lp = Biquad()
        self._lf = -1.0
        self._hf = -1.0

    def _process(self, x):
        lo = self.smooth["low"].step()
        hi = max(self.smooth["high"].step(), lo * 1.1)
        if abs(lo - self._lf) > 0.001 * max(self._lf, 1.0):
            self.hp.set("hpf", self.sr, lo, 0.707)
            self._lf = lo
        if abs(hi - self._hf) > 0.001 * max(self._hf, 1.0):
            self.lp.set("lpf", self.sr, hi, 0.707)
            self._hf = hi
        return self.lp.process(self.hp.process(x))

    def _reset(self):
        self.hp.reset()
        self.lp.reset()
        self._lf = self._hf = -1.0


class NoiseGateNode(Node):
    TYPE = "noise_gate"
    LABEL = "Noise gate"
    PARAMS = [
        {"name": "threshold_db", "label": "Threshold", "min": -80.0, "max": -10.0,
         "step": 0.5, "unit": "dB", "default": -45.0},
        {"name": "attack_ms", "label": "Attack", "min": 0.1, "max": 50.0,
         "step": 0.1, "unit": "ms", "default": 2.0},
        {"name": "release_ms", "label": "Release", "min": 5.0, "max": 1000.0,
         "step": 1.0, "unit": "ms", "default": 120.0},
    ]
    GROUP = 8  # envelope runs at sr/8; python loop is ~32 iterations per block

    def _prepare(self):
        g = self.GROUP
        self.ng = self.block // g
        self.sq = np.zeros(self.block, dtype=np.float32)
        self.grp = np.zeros(self.ng, dtype=np.float32)
        self.gains_grp = np.zeros(self.ng, dtype=np.float32)
        self.gains = np.zeros(self.block, dtype=np.float32)
        self.out = np.zeros(self.block, dtype=np.float32)
        self._env = 0.0
        self._gdur = g / self.sr

    def _process(self, x):
        thr = self.smooth["threshold_db"].step()
        att = self.smooth["attack_ms"].step() / 1000.0
        rel = self.smooth["release_ms"].step() / 1000.0
        a_att = 1.0 - math.exp(-self._gdur / max(att, 1e-4))
        a_rel = 1.0 - math.exp(-self._gdur / max(rel, 1e-3))

        np.multiply(x, x, out=self.sq)
        np.mean(self.sq.reshape(self.ng, self.GROUP), axis=1, out=self.grp)

        env = self._env
        thr_lo = thr - 12.0  # 12 dB soft knee below threshold
        gg = self.gains_grp
        grp = self.grp
        for i in range(self.ng):
            e = grp[i]
            if e > env:
                env += a_att * (e - env)
            else:
                env += a_rel * (e - env)
            lvl = 10.0 * math.log10(env + 1e-12)
            if lvl >= thr:
                gg[i] = 1.0
            elif lvl <= thr_lo:
                gg[i] = 0.0
            else:
                t = (lvl - thr_lo) / 12.0
                gg[i] = t * t * (3.0 - 2.0 * t)  # smoothstep
        self._env = env

        self.gains.reshape(self.ng, self.GROUP)[:] = gg[:, None]
        np.multiply(x, self.gains, out=self.out)
        return self.out

    def _reset(self):
        self._env = 0.0


class RingModNode(Node):
    TYPE = "ring_mod"
    LABEL = "Ring mod"
    PARAMS = [
        {"name": "freq", "label": "Frequency", "min": 20.0, "max": 3000.0,
         "step": 1.0, "unit": "Hz", "curve": "log", "default": 200.0},
        {"name": "mix", "label": "Mix", "min": 0.0, "max": 1.0, "step": 0.01,
         "default": 0.5},
    ]

    def _prepare(self):
        self.t = np.arange(self.block, dtype=np.float32) / self.sr
        self.carr = np.zeros(self.block, dtype=np.float32)
        self.out = np.zeros(self.block, dtype=np.float32)
        self.tmp = np.zeros(self.block, dtype=np.float32)
        self._phase = 0.0

    def _process(self, x):
        f = self.smooth["freq"].step()
        mix = self.smooth["mix"].step()
        np.multiply(self.t, f, out=self.carr)
        self.carr += self._phase
        np.multiply(self.carr, 2.0 * np.pi, out=self.carr)
        np.sin(self.carr, out=self.carr)
        self._phase = (self._phase + f * self.block / self.sr) % 1.0

        np.multiply(x, self.carr, out=self.tmp)      # wet
        np.multiply(self.tmp, mix, out=self.tmp)
        np.multiply(x, 1.0 - mix, out=self.out)
        self.out += self.tmp
        return self.out

    def _reset(self):
        self._phase = 0.0


class BitcrushNode(Node):
    TYPE = "bitcrush"
    LABEL = "Bitcrush"
    PARAMS = [
        {"name": "bits", "label": "Bits", "min": 2.0, "max": 16.0, "step": 1.0,
         "default": 8.0},
        {"name": "downsample", "label": "Downsample", "min": 1.0, "max": 32.0,
         "step": 1.0, "unit": "x", "default": 1.0},
        {"name": "mix", "label": "Mix", "min": 0.0, "max": 1.0, "step": 0.01,
         "default": 1.0},
    ]

    def _prepare(self):
        self.i_arr = np.arange(self.block, dtype=np.int64)
        self.idx = np.zeros(self.block, dtype=np.int64)
        self.wet = np.zeros(self.block, dtype=np.float32)
        self.out = np.zeros(self.block, dtype=np.float32)
        self.mask = np.zeros(self.block, dtype=bool)
        self._phase = 0
        self._carry = 0.0

    def _process(self, x):
        bits = int(round(self.smooth["bits"].step()))
        ds = int(round(self.smooth["downsample"].step()))
        mix = self.smooth["mix"].step()

        if ds <= 1:
            np.copyto(self.wet, x)
        else:
            # sample-and-hold: each output takes the most recent "kept" sample
            np.add(self.i_arr, self._phase, out=self.idx)
            np.mod(self.idx, ds, out=self.idx)
            np.subtract(self.i_arr, self.idx, out=self.idx)
            np.less(self.idx, 0, out=self.mask)
            np.clip(self.idx, 0, None, out=self.idx)
            np.take(x, self.idx, out=self.wet)
            self.wet[self.mask] = self._carry
            self._phase = (self._phase + self.block) % ds
            # carry = last held sample of this block
            last_keep = self.block - 1 - ((self.block - 1 + self._phase - self.block) % ds)
            self._carry = float(x[max(0, min(self.block - 1, last_keep))])

        q = float(2 ** (bits - 1))
        np.multiply(self.wet, q, out=self.wet)
        np.round(self.wet, out=self.wet)
        np.divide(self.wet, q, out=self.wet)

        np.multiply(self.wet, mix, out=self.wet)
        np.multiply(x, 1.0 - mix, out=self.out)
        self.out += self.wet
        return self.out

    def _reset(self):
        self._phase = 0
        self._carry = 0.0


class DistortionNode(Node):
    TYPE = "distortion"
    LABEL = "Distortion"
    PARAMS = [
        {"name": "drive", "label": "Drive", "min": 0.0, "max": 40.0, "step": 0.1,
         "unit": "dB", "default": 10.0},
        {"name": "type", "label": "Shape", "options": ["tanh", "hard", "fold"]},
        {"name": "tone", "label": "Tone", "min": 0.0, "max": 1.0, "step": 0.01,
         "default": 0.6},
        {"name": "mix", "label": "Mix", "min": 0.0, "max": 1.0, "step": 0.01,
         "default": 0.5},
    ]

    def _prepare(self):
        self.pre = np.zeros(self.block, dtype=np.float32)
        self.out = np.zeros(self.block, dtype=np.float32)
        self.lp = OnePole()
        self._tone = -1.0

    def _process(self, x):
        drive = self.smooth["drive"].step()
        tone = self.smooth["tone"].step()
        mix = self.smooth["mix"].step()
        g = db_to_lin(drive)

        np.multiply(x, g, out=self.pre)
        kind = self.enums["type"]
        if kind == "hard":
            np.clip(self.pre, -1.0, 1.0, out=self.pre)
        elif kind == "fold":
            # triangle fold: identity on [-1,1], reflects beyond
            np.add(self.pre, 1.0, out=self.pre)
            np.mod(self.pre, 4.0, out=self.pre)
            np.subtract(self.pre, 2.0, out=self.pre)
            np.abs(self.pre, out=self.pre)
            np.subtract(self.pre, 1.0, out=self.pre)
            np.negative(self.pre, out=self.pre)
        else:
            np.tanh(self.pre, out=self.pre)

        # loudness compensation so mix blends stay sane at high drive
        makeup = 1.0 / max(1.0, g) ** 0.55
        np.multiply(self.pre, makeup, out=self.pre)

        if abs(tone - self._tone) > 1e-3:
            fc = 500.0 * (12000.0 / 500.0) ** tone
            self.lp.set_cutoff(self.sr, fc)
            self._tone = tone
        wet = self.lp.process(self.pre)

        np.multiply(wet, mix, out=self.pre)
        np.multiply(x, 1.0 - mix, out=self.out)
        self.out += self.pre
        return self.out

    def _reset(self):
        self.lp.reset()
        self._tone = -1.0


class TremoloNode(Node):
    TYPE = "tremolo"
    LABEL = "Tremolo"
    PARAMS = [
        {"name": "rate_hz", "label": "Rate", "min": 0.1, "max": 20.0, "step": 0.1,
         "unit": "Hz", "default": 5.0},
        {"name": "depth", "label": "Depth", "min": 0.0, "max": 1.0, "step": 0.01,
         "default": 0.5},
        {"name": "shape", "label": "Shape", "options": ["sine", "square"]},
    ]

    def _prepare(self):
        self.t = np.arange(self.block, dtype=np.float32) / self.sr
        self.lfo = np.zeros(self.block, dtype=np.float32)
        self.gate_b = np.zeros(self.block, dtype=bool)
        self.out = np.zeros(self.block, dtype=np.float32)
        self.sm = OnePole()
        self.sm.set_time_constant(self.sr, 0.003)
        self._phase = 0.0

    def _process(self, x):
        f = self.smooth["rate_hz"].step()
        depth = self.smooth["depth"].step()

        np.multiply(self.t, f, out=self.lfo)
        self.lfo += self._phase
        self._phase = (self._phase + f * self.block / self.sr) % 1.0

        if self.enums["shape"] == "square":
            # g = 1 while "on", 1-depth while "off", 3 ms smoothed edges
            np.mod(self.lfo, 1.0, out=self.lfo)
            np.less(self.lfo, 0.5, out=self.gate_b)
            np.copyto(self.lfo, self.gate_b)
            sm = self.sm.process(self.lfo)
            np.multiply(sm, depth, out=self.lfo)
            self.lfo += (1.0 - depth)
        else:
            np.multiply(self.lfo, 2.0 * np.pi, out=self.lfo)
            np.sin(self.lfo, out=self.lfo)
            self.lfo += 1.0
            np.multiply(self.lfo, 0.5 * depth, out=self.lfo)   # 0..depth
            np.subtract(1.0, self.lfo, out=self.lfo)           # 1-depth..1

        np.multiply(x, self.lfo, out=self.out)
        return self.out

    def _reset(self):
        self._phase = 0.0
        self.sm.reset()


class StutterNode(Node):
    TYPE = "stutter"
    LABEL = "Stutter"
    PARAMS = [
        {"name": "rate_hz", "label": "Rate", "min": 1.0, "max": 50.0, "step": 0.5,
         "unit": "Hz", "default": 12.0},
        {"name": "duty", "label": "Duty", "min": 0.05, "max": 0.95, "step": 0.01,
         "default": 0.5},
        {"name": "mix", "label": "Mix", "min": 0.0, "max": 1.0, "step": 0.01,
         "default": 1.0},
    ]

    def _prepare(self):
        self.t = np.arange(self.block, dtype=np.float32) / self.sr
        self.ph = np.zeros(self.block, dtype=np.float32)
        self.gate_b = np.zeros(self.block, dtype=bool)
        self.gate = np.zeros(self.block, dtype=np.float32)
        self.out = np.zeros(self.block, dtype=np.float32)
        self.sm = OnePole()
        self.sm.set_time_constant(self.sr, 0.0015)
        self._phase = 0.0

    def _process(self, x):
        f = self.smooth["rate_hz"].step()
        duty = self.smooth["duty"].step()
        mix = self.smooth["mix"].step()

        np.multiply(self.t, f, out=self.ph)
        self.ph += self._phase
        np.mod(self.ph, 1.0, out=self.ph)
        self._phase = (self._phase + f * self.block / self.sr) % 1.0

        np.less(self.ph, duty, out=self.gate_b)
        np.copyto(self.gate, self.gate_b)
        g = self.sm.process(self.gate)

        np.multiply(g, mix, out=self.gate)
        self.gate += (1.0 - mix)
        np.multiply(x, self.gate, out=self.out)
        return self.out

    def _reset(self):
        self._phase = 0.0
        self.sm.reset()


class LimiterNode(Node):
    """Lookahead peak limiter, fixed −1 dBFS ceiling, always last (D30)."""

    TYPE = "limiter"
    LABEL = "Limiter"
    PARAMS = [
        {"name": "ceiling_db", "label": "Ceiling", "min": -1.0, "max": -1.0,
         "step": 0.0, "unit": "dB", "default": -1.0, "fixed": True},
        {"name": "release_ms", "label": "Release", "min": 20.0, "max": 500.0,
         "step": 1.0, "unit": "ms", "default": 120.0},
    ]
    LOOKAHEAD = 64
    GROUP = 8

    def _prepare(self):
        la, b = self.LOOKAHEAD, self.block
        self.ng = b // self.GROUP
        self.seg = np.zeros(la + b, dtype=np.float32)     # |x| with history
        self.mf = np.zeros(la + b, dtype=np.float32)
        self.hist_abs = np.zeros(la, dtype=np.float32)
        self.dcat = np.zeros(la + b, dtype=np.float32)    # delayed signal
        self.dtail = np.zeros(la, dtype=np.float32)
        self.env = np.zeros(b, dtype=np.float32)
        self.gt = np.zeros(b, dtype=np.float32)
        self.gmin = np.zeros(self.ng, dtype=np.float32)
        self.gains = np.zeros(b, dtype=np.float32)
        self.out = np.zeros(b, dtype=np.float32)
        self._gs = 1.0
        self._ceil = db_to_lin(-1.0)

    def _process(self, x):
        la, b = self.LOOKAHEAD, self.block
        rel = self.smooth["release_ms"].step() / 1000.0
        a_rel = 1.0 - math.exp(-(self.GROUP / self.sr) / max(rel, 0.005))

        # forward-looking peak envelope
        self.seg[:la] = self.hist_abs
        np.abs(x, out=self.seg[la:])
        self.hist_abs[:] = self.seg[b:]
        maximum_filter1d(self.seg, size=la + 1, output=self.mf,
                         mode="nearest", origin=la // 2)
        self.env[:] = self.mf[:b]

        # instant-attack gain target
        np.maximum(self.env, self._ceil, out=self.env)
        np.divide(self._ceil, self.env, out=self.gt)

        # release smoothing at group rate (recursive, ~32 iterations)
        np.min(self.gt.reshape(self.ng, self.GROUP), axis=1, out=self.gmin)
        gs = self._gs
        gm = self.gmin
        for i in range(self.ng):
            t = gm[i]
            if t < gs:
                gs = t
            else:
                gs += a_rel * (t - gs)
            gm[i] = gs
        self._gs = gs
        self.gains.reshape(self.ng, self.GROUP)[:] = gm[:, None]

        # apply to the 64-sample-delayed signal
        self.dcat[:la] = self.dtail
        self.dcat[la:] = x
        self.dtail[:] = self.dcat[b:]
        np.multiply(self.dcat[:b], self.gains, out=self.out)
        np.clip(self.out, -self._ceil, self._ceil, out=self.out)
        return self.out

    def _reset(self):
        self.hist_abs[:] = 0.0
        self.dtail[:] = 0.0
        self._gs = 1.0
