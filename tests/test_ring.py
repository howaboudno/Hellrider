"""Unit tests for the drift-correcting ring buffer (D27/D28)."""

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.engine.ring import BlockRing


def _blk(v, n=256):
    return np.full(n, v, dtype=np.float32)


def test_basic_rw():
    r = BlockRing("t", 256)
    out = np.zeros(256, dtype=np.float32)
    assert not r.read_into(out)          # empty -> silence + underrun
    assert r.underruns == 1
    assert np.all(out == 0)
    r.write(_blk(0.5))
    assert r.read_into(out)
    assert np.allclose(out, 0.5)


def test_drop_lowest_rms():
    r = BlockRing("t", 256)
    for v in (0.5, 0.01, 0.6, 0.7):      # 0.01 block is the quietest
        r.write(_blk(v))
    r.request_drop()
    out = np.zeros(256, dtype=np.float32)
    seen = []
    for _ in range(3):
        r.read_into(out)
        seen.append(float(out[0]))
    assert r.drops == 1
    assert 0.01 not in [round(v, 3) for v in seen]
    assert [round(v, 1) for v in seen] == [0.5, 0.6, 0.7]


def test_dup_crossfade_continuous():
    r = BlockRing("t", 256)
    ramp = np.linspace(-0.5, 0.5, 256, dtype=np.float32)
    r.write(ramp)
    r.write(_blk(0.9))
    r.request_dup()
    out1 = np.zeros(256, dtype=np.float32)
    out2 = np.zeros(256, dtype=np.float32)
    out3 = np.zeros(256, dtype=np.float32)
    r.read_into(out1)                     # original ramp
    r.read_into(out2)                     # crossfaded duplicate
    r.read_into(out3)                     # next real block
    assert r.dups == 1
    assert np.allclose(out1, ramp)
    # dup starts near the ramp's end value and lands back on its own tail
    assert abs(out2[0] - ramp[-64]) < 0.02
    assert np.allclose(out2[64:], ramp[64:])
    assert np.allclose(out3, 0.9)


def test_overflow_counts():
    r = BlockRing("t", 256, capacity_blocks=4)
    for _ in range(6):
        r.write(_blk(0.1))
    assert r.overflows == 2
