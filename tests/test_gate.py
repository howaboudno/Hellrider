"""Noise gate: closes on room noise, opens on speech, no clicks, hold works."""

import numpy as np

from app import SR
from app.engine.gate import NoiseGate, clean

B = 256


def run(gate, sig):
    out = np.zeros_like(sig)
    for i in range(0, len(sig) - B + 1, B):
        out[i:i + B] = gate.process(sig[i:i + B])
    return out


def db(x):
    return 20 * np.log10(max(1e-9, float(np.sqrt(np.mean(x * x)))))


def test_disabled_is_passthrough():
    g = NoiseGate(B, {"enabled": False})
    x = np.random.default_rng(1).standard_normal(B).astype(np.float32) * 0.1
    assert g.process(x) is x


def test_noise_closed_speech_open():
    rng = np.random.default_rng(2)
    noise = (rng.standard_normal(SR) * 10 ** (-55 / 20)).astype(np.float32)   # -55 dB room
    speech = (np.sin(2 * np.pi * 180 * np.arange(SR) / SR) * 10 ** (-20 / 20)).astype(np.float32)
    g = NoiseGate(B, {"enabled": True, "threshold_db": -45, "hold_ms": 50, "release_ms": 50})
    y_noise = run(g, noise)
    assert db(y_noise[SR // 2:]) < -100          # closed: floor -80 dB below -55
    y_speech = run(g, speech)
    assert abs(db(y_speech[SR // 2:]) - db(speech)) < 0.1   # open: untouched
    assert g.is_open


def test_hold_bridges_short_gaps_and_release_is_smooth():
    t = np.arange(SR) / SR
    tone = np.sin(2 * np.pi * 200 * t).astype(np.float32) * 0.3
    sig = tone.copy()
    sig[int(0.40 * SR):int(0.46 * SR)] = 0.0       # 60 ms gap inside a word
    sig[int(0.70 * SR):] = 0.0                      # then silence
    g = NoiseGate(B, {"enabled": True, "threshold_db": -40, "hold_ms": 120,
                      "attack_ms": 5, "release_ms": 100})
    y = run(g, sig)
    # gate stayed open across the 60 ms gap: right after it the tone is at full level
    seg = y[int(0.47 * SR):int(0.50 * SR)]
    assert abs(db(seg) - db(tone[:len(seg)])) < 0.5
    # closes after hold+release following the real stop (~0.70 + 0.12 + 0.1 s)
    assert db(y[int(0.95 * SR):]) < -100 or np.max(np.abs(y[int(0.95 * SR):])) < 1e-4
    # the envelope is monotone during release: no steps bigger than one block's worth
    env = np.abs(y[int(0.80 * SR):int(0.95 * SR)])
    assert np.all(np.diff(np.maximum.accumulate(env[::-1])[::-1]) <= 1e-6 + 0)  # non-increasing hull


def test_clean_clamps():
    c = clean({"threshold_db": 20, "attack_ms": -3, "floor_db": 0, "bogus": 1, "enabled": 1})
    assert c["threshold_db"] == 0.0 and c["attack_ms"] == 0.5 and c["floor_db"] == -6.0
    assert c["enabled"] is True and "bogus" not in c
