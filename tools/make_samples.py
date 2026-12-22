"""Generate synthetic speech-like dry voice samples (D34).

No real recordings are shipped; these are formant-synthesised vowel
sequences with pitch contour, jitter, breath noise and inter-syllable
pauses — enough spectral and temporal structure to exercise every node
(including gates and the formant warp) without hardware in the loop.
"""

import sys
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import lfilter

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import SR  # noqa: E402
from app import paths  # noqa: E402

VOWELS = {
    "a": [(730, 90, 1.0), (1090, 110, 0.5), (2440, 140, 0.25)],
    "e": [(530, 80, 1.0), (1840, 120, 0.45), (2480, 150, 0.22)],
    "i": [(270, 70, 1.0), (2290, 130, 0.35), (3010, 160, 0.2)],
    "o": [(570, 80, 1.0), (840, 100, 0.55), (2410, 150, 0.2)],
    "u": [(300, 70, 1.0), (870, 100, 0.5), (2240, 150, 0.18)],
}


def _resonator(f, bw):
    r = np.exp(-np.pi * bw / SR)
    theta = 2 * np.pi * f / SR
    a = [1.0, -2 * r * np.cos(theta), r * r]
    b = [(1 - r * r) * np.sin(theta)]
    return b, a


def synth_voice(f0_base: float, seconds: float, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = int(seconds * SR)
    t = np.arange(n) / SR

    # F0 contour: slow drift + vibrato + jitter
    f0 = f0_base * (1.0 + 0.06 * np.sin(2 * np.pi * 0.35 * t)
                    + 0.02 * np.sin(2 * np.pi * 5.2 * t))
    f0 *= 1.0 + 0.01 * lfilter([1], [1, -0.995], rng.standard_normal(n))[:n] * 0.05

    # glottal-ish pulse train: sum of decaying harmonics via sawtooth + LP tilt
    phase = np.cumsum(f0) / SR
    exc = np.zeros(n)
    for h in range(1, 25):
        exc += np.sin(2 * np.pi * h * phase) / (h ** 1.2)
    exc += 0.02 * rng.standard_normal(n)  # breath

    # syllables: vowel sequence with raised-cosine envelopes and gaps
    order = list(VOWELS.keys())
    syll = 0.28
    gap = 0.10
    out = np.zeros(n)
    pos = 0.15
    k = 0
    while pos + syll < seconds:
        v = VOWELS[order[k % len(order)]]
        i0, i1 = int(pos * SR), int((pos + syll) * SR)
        seg = exc[i0:i1]
        shaped = np.zeros_like(seg)
        for f, bw, g in v:
            b, a = _resonator(f, bw)
            shaped += g * lfilter(b, a, seg)
        env = 0.5 - 0.5 * np.cos(2 * np.pi * np.linspace(0, 1, len(seg)))
        out[i0:i1] += shaped * env
        pos += syll + gap * (0.6 + 0.8 * rng.random())
        k += 1

    out /= np.max(np.abs(out)) + 1e-9
    out *= 0.5  # ~ -6 dBFS peak
    return out.astype(np.float32)


SAMPLES = [
    ("voice_dry.wav", 112.0, 11),
    ("voice_mid.wav", 150.0, 23),
    ("voice_high.wav", 208.0, 37),
]


def ensure_samples(seconds: float = 10.0) -> list[Path]:
    paths.ensure_dirs()
    out = []
    for name, f0, seed in SAMPLES:
        p = paths.SAMPLES / name
        if not p.exists():
            sf.write(p, synth_voice(f0, seconds, seed), SR, subtype="FLOAT")
            print(f"generated {p}")
        out.append(p)
    return out


if __name__ == "__main__":
    ensure_samples()
    print("done")
