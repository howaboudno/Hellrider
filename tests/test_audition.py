"""Test line recording + audition: records raw mic blocks, renders a voice
offline, plays it on the MONITOR pool only (never broadcast)."""

import copy
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import SR, paths, storage
from app.engine.engine import Engine

BLOCK = 512      # 2 s of tail is NOT a whole number of 512-blocks: the bug the user hit


def make_engine():
    s = copy.deepcopy(storage.DEFAULT_SETTINGS)
    s["block_size"] = BLOCK
    return Engine(s)


def tone(seconds, f=150.0, amp=0.2):
    t = np.arange(int(seconds * SR)) / SR
    return (amp * np.sin(2 * np.pi * f * t)).astype(np.float32)


def test_record_then_audition_monitor_only(monkeypatch):
    e = make_engine()
    e.streams.input = object()                 # "mic is running"
    e.streams.monitor = object()               # "headphones are running"
    paths.SAMPLE_WAV.unlink(missing_ok=True)
    assert e.record_sample(1.0)
    x = tone(1.6)
    fake = [time.monotonic()]
    # feed blocks; simulate 1.2 s of wall time passing across them
    n = len(x) // BLOCK
    for i in range(n):
        monkeypatch.setattr(time, "monotonic", lambda i=i: fake[0] + 1.2 * i / n + 0.001)
        e._process_block(x[i * BLOCK:(i + 1) * BLOCK])
    monkeypatch.undo()
    # recording ended once the deadline passed: the sample exists and was saved
    assert e.sample is not None and 0.8 * SR < len(e.sample) <= 1.2 * SR + SR // 5
    assert paths.SAMPLE_WAV.exists()
    assert abs(float(np.max(np.abs(e.sample))) - 10 ** (-3 / 20)) < 0.01   # -3 dBFS

    # dry audition -> monitor pool only
    assert e.audition(None) is None
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and not any(e.pool_m.active):
        time.sleep(0.02)
    assert any(e.pool_m.active) and not any(e.pool_b.active)
    assert e.pool_m.sound_id[[i for i, a in enumerate(e.pool_m.active) if a][0]] == Engine.AUDITION_ID

    # voice audition renders a different signal (goblin is pitched up)
    e.pool_m.stop_all()
    assert e.audition("goblin") is None
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline and not any(a and not f for a, f in zip(e.pool_m.active, e.pool_m.fading)):
        time.sleep(0.05)
    slot = [i for i, (a, f) in enumerate(zip(e.pool_m.active, e.pool_m.fading)) if a and not f][0]
    rendered = e.pool_m.arr[slot]
    rendered = rendered[:, 0] if rendered.ndim == 2 else rendered       # sounds are stereo, the test line is not
    assert len(rendered) >= len(e.sample)
    assert np.max(np.abs(rendered)) <= 0.985 + 1e-6
    assert not np.allclose(rendered[:len(e.sample)], e.sample, atol=0.05)
    assert not any(e.pool_b.active)

    # errors are reported, not raised
    assert e.audition("no-such-voice") == "unknown preset"
    e.streams.monitor = None
    assert "Headphones" in e.audition(None)
    paths.SAMPLE_WAV.unlink(missing_ok=True)
