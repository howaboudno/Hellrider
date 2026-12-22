"""Crossfade mixer: no clicks, no level dip, re-activation mid-fade is smooth.

Drives Engine._process_block directly (no audio devices, no threads).
"""

import copy
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import SR, storage
from app.engine.engine import Engine

BLOCK = 256


def make_engine():
    s = copy.deepcopy(storage.DEFAULT_SETTINGS)
    s["block_size"] = BLOCK
    e = Engine(s)
    e.b_ring.cap  # exists
    return e


def steady_tone(seconds=1.5, f=140.0):
    t = np.arange(int(seconds * SR)) / SR
    x = np.zeros(len(t), dtype=np.float32)
    for h in range(1, 12):
        x += (np.sin(2 * np.pi * h * f * t) / h).astype(np.float32)
    return (0.3 * x / np.max(np.abs(x))).astype(np.float32)


def run(e, x, events):
    """events: {block_index: callable}. Returns broadcast output."""
    out = np.zeros(len(x), dtype=np.float32)
    blk = np.zeros(BLOCK, dtype=np.float32)
    n = len(x) // BLOCK
    for i in range(n):
        if i in events:
            events[i]()
            while e._cmd:
                e._handle_cmd(e._cmd.pop(0))
        e._process_block(x[i * BLOCK:(i + 1) * BLOCK])
        e.b_ring.read_into(blk)
        out[i * BLOCK:(i + 1) * BLOCK] = blk
    return out


def rms_track(y, win=BLOCK):
    n = len(y) // win
    return np.sqrt(np.mean(y[: n * win].reshape(n, win) ** 2, axis=1) + 1e-12)


def test_fade_is_click_free_and_equal_power():
    e = make_engine()
    x = steady_tone()
    fade_ms = 300
    start = 40
    y = run(e, x, {start: lambda: e.activate_preset("mortal", fade=fade_ms)})
    # continuity: the largest sample-to-sample jump during the fade must not
    # exceed what the raw tone already does (a click would be far larger)
    d_in = np.max(np.abs(np.diff(x)))
    seg = y[start * BLOCK: (start + int(fade_ms * SR / 1000 / BLOCK) + 2) * BLOCK]
    assert np.max(np.abs(np.diff(seg))) < 2.5 * d_in
    # level: dry and the shifted copy are a semitone apart, so they beat
    # during the overlap (expected, mild). A broken mixer would dip to zero or
    # double; a working one stays within a few dB of steady the whole way.
    lvl = rms_track(y)
    nfade = int(fade_ms * SR / 1000 / BLOCK)
    dry_lvl = np.median(lvl[10:start - 2])
    voice_lvl = np.median(lvl[start + nfade + 10: start + nfade + 40])
    lo, hi = min(dry_lvl, voice_lvl), max(dry_lvl, voice_lvl)
    fade_lvls = lvl[start + 1: start + nfade]
    assert np.min(fade_lvls) > lo * 10 ** (-6 / 20), (
        f"dip to {20*np.log10(np.min(fade_lvls)/lo):.1f} dB during fade")
    assert np.max(fade_lvls) < hi * 10 ** (3.5 / 20), (
        f"bump to {20*np.log10(np.max(fade_lvls)/hi):.1f} dB during fade")
    assert e.active_id == "mortal" and not e._fading and e._cur_g >= 1.0


def test_instant_switch_still_works():
    e = make_engine()
    x = steady_tone(0.6)
    y = run(e, x, {20: lambda: e.activate_preset("goblin", fade=0)})
    assert e.active_id == "goblin" and not e._fading
    assert np.all(np.isfinite(y)) and np.max(np.abs(y)) > 0.01


def test_reactivate_during_fade_out_fades_back_up():
    e = make_engine()
    x = steady_tone(2.0)
    ev = {10: lambda: e.activate_preset("mortal", fade=0),
          60: lambda: e.bypass(fade=800),
          75: lambda: e.activate_preset("mortal", fade=800)}   # mid fade-out
    y = run(e, x, ev)
    assert e.active_id == "mortal"
    # the voice never fully left: no fading entries for it should have
    # survived, and cur gain climbed back to 1
    assert not any(f[0] == "mortal" for f in e._fading)
    assert e._cur_g >= 1.0
    lvl = rms_track(y)
    assert np.min(lvl[62:120]) > np.median(lvl[20:50]) * 10 ** (-6 / 20)


def test_intensity_scales_pitch():
    e = make_engine()
    x = steady_tone(1.2)
    e.activate_preset("goblin", fade=0)
    run(e, x[: 10 * BLOCK], {})
    assert e.set_intensity("goblin", 0.0) == 0.0
    ch = e.chains["goblin"]
    spec = next(n for n in ch.nodes if n.TYPE == "spectral")
    assert spec.smooth["intensity"].target == 0.0
    # hidden param is not part of the saved chain definition
    assert "intensity" not in spec.get_params()
    assert "intensity" in spec.get_params(include_hidden=True)
    assert e.presets.intensity["goblin"] == 0.0
    e.set_intensity("goblin", 1.3)
    assert e.presets.intensity["goblin"] == 1.3
    e.set_intensity("goblin", 1.0)
    assert "goblin" not in e.presets.intensity  # 1.0 is the default -> not stored


def test_undo_restores_custom_preset():
    e = make_engine()
    new = e.save_preset_as("goblin", "Goblin Chief")
    pid = new["id"]
    assert pid in e.chains
    token = e.delete_preset(pid)
    while e._cmd:
        e._handle_cmd(e._cmd.pop(0))
    assert pid not in e.chains and token
    assert e.undo(token) == "Goblin Chief"
    while e._cmd:
        e._handle_cmd(e._cmd.pop(0))
    assert pid in e.chains and e.presets.effective(pid)["name"] == "Goblin Chief"
    # clean up the scratch custom so the user's data isn't polluted
    e.delete_preset(pid)
    for t in list(e.trash):
        e.trash.pop(t)
    e.presets.save()
