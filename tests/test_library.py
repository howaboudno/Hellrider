"""Soundboard import pipeline (auto-trim, loudness match, peaks, manual trim,
soft delete/undo) and scene store. Runs against the scratch data folder."""

import io
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import SR
from app.engine import soundboard as sb
from app.engine.scenes import SceneStore


def wav_bytes(x: np.ndarray, sr: int = SR) -> bytes:
    buf = io.BytesIO()
    sf.write(buf, x, sr, format="WAV", subtype="PCM_16")
    return buf.getvalue()


def burst(seconds=1.0, lead=0.5, tail=0.8, level=0.05, sr=SR):
    """`lead` s of silence, a tone burst, `tail` s of silence."""
    t = np.arange(int(seconds * sr)) / sr
    env = np.ones(len(t))                      # sharp attack, natural decay
    a = int(0.005 * sr)
    env[:a] = np.linspace(0, 1, a)
    env[len(t) // 2:] = np.linspace(1, 0, len(t) - len(t) // 2)
    tone = level * np.sin(2 * np.pi * 330 * t) * env
    return np.concatenate([np.zeros(int(lead * sr)), tone, np.zeros(int(tail * sr))]).astype(np.float32)


def test_import_trims_and_matches_loudness():
    lib = sb.SoundLibrary()
    quiet = lib.import_bytes("quiet door.wav", wav_bytes(burst(level=0.02)))
    loud = lib.import_bytes("LOUD crash.wav", wav_bytes(burst(level=0.6, sr=44100), sr=44100))
    # leading silence removed (0.5 s minus the 10 ms pre-roll)
    assert 0.45 <= quiet["trim_start"] <= 0.5
    assert quiet["duration"] < 1.3            # was 2.3 s with silence
    # both now sit at the same loudness (+-1 dB) despite a 30 dB input gap
    assert abs(quiet["lufs"] - loud["lufs"]) < 1.0
    assert abs(quiet["lufs"] - sb.TARGET_LUFS) < 1.5
    # nothing exceeds -1 dBFS
    for sid in (quiet["id"], loud["id"]):
        assert np.max(np.abs(lib.arrays[sid])) <= sb.PEAK_CEILING + 1e-3
    assert len(quiet["peaks"]) == sb.PEAK_BINS and max(quiet["peaks"]) > 0.2
    assert quiet["auto_trim"] is True


def test_manual_trim_and_retrim():
    lib = sb.SoundLibrary()
    m = lib.import_bytes("clip.wav", wav_bytes(burst()))
    sid = m["id"]
    m = lib.update(sid, {"trim": [0.6, 1.2]})
    assert m["trim_start"] == 0.6 and m["trim_end"] == 1.2
    assert abs(m["duration"] - 0.6) < 0.02
    assert "auto_trim" not in m
    m = lib.update(sid, {"retrim": True})
    assert m["auto_trim"] is True and m["trim_start"] < 0.6


def test_soft_delete_undo_and_purge():
    lib = sb.SoundLibrary()
    m = lib.import_bytes("gone.wav", wav_bytes(burst()))
    sid = m["id"]
    npy = sb.paths.SOUNDS_DIR / f"{sid}.npy"
    snap = lib.delete(sid)
    assert sid not in lib.meta and npy.exists()        # files kept for undo
    lib.restore(snap)
    assert sid in lib.meta and lib.arrays[sid] is not None
    snap = lib.delete(sid)
    lib.purge(snap)
    assert not npy.exists()


def test_reorder_and_category_rename():
    lib = sb.SoundLibrary()
    ids = [lib.import_bytes(f"s{i}.wav", wav_bytes(burst(0.3, 0.05, 0.05)))["id"] for i in range(3)]
    lib.move(ids[2], before=ids[0])
    assert lib.order[:3] == [ids[2], ids[0], ids[1]] or lib.order.index(ids[2]) < lib.order.index(ids[0])
    for sid in ids:
        lib.update(sid, {"category": "Doors"})
    assert lib.rename_category("Doors", "Dungeon") == 3
    assert all(lib.meta[s]["category"] == "Dungeon" for s in ids)


def test_scenes_roundtrip():
    st = SceneStore()
    sc = st.create({"name": "Dragon lair", "preset": "dragon", "sounds": ["roar"], "fade_ms": 800,
                    "color": "crimson", "icon": "flame"})
    assert sc["id"] == "dragon-lair" and sc["fade_ms"] == 800
    st.update(sc["id"], {"fade_ms": 9000, "color": "not-a-colour"})
    got = SceneStore().get(sc["id"])
    assert got["fade_ms"] == 1500 and got["color"] == "magenta"
    st.forget_sound("roar")
    assert SceneStore().get(sc["id"])["sounds"] == []
    snap = st.delete(sc["id"])
    assert st.get(sc["id"]) is None
    st.restore(snap)
    assert st.get(sc["id"])["name"] == "Dragon lair"


# ---------------------------------------------------------------- pool: loop / fade / live gain

def test_pool_loop_fade_and_gain():
    from app.engine.soundboard import VoicePool, FADE_S
    B = 256
    pool = VoicePool(B)
    arr = np.ones(1000, dtype=np.float32) * 0.5            # not a multiple of B
    pool.trigger("amb", arr, 1.0, 7, loop=True)
    out = np.zeros((B, 2), dtype=np.float32)
    total = 0
    for _ in range(40):                                     # 40*256 = 10240 samples > 10 loops
        out[:] = 0.0
        pool.mix_into(out, 1.0)
        assert np.all(out == np.float32(0.5))               # seamless across the wrap
        total += B
    assert pool.active[0] and pool.playing()[0]["loop"] is True
    pool.set_voice_gain(7, 0.25)
    out[:] = 0.0; pool.mix_into(out, 1.0)
    assert np.allclose(out, 0.125)
    # custom 0.5 s fade on a looping clip: still audible after 0.1 s, gone by ~0.6 s
    pool.stop_voice(7, fade_s=0.5)
    blocks_100ms = int(0.1 * SR / B)
    for _ in range(blocks_100ms):
        out[:] = 0.0; pool.mix_into(out, 1.0)
    assert pool.active[0] and out.max() > 0.05
    for _ in range(int(0.6 * SR / B)):
        out[:] = 0.0; pool.mix_into(out, 1.0)
    assert not pool.active[0]
    # default stop is the 20 ms anti-click fade
    pool.trigger("hit", arr, 1.0, 8)
    pool.stop_voice(8)
    for _ in range(int(FADE_S * SR / B) + 2):
        out[:] = 0.0; pool.mix_into(out, 1.0)
    assert not pool.active[0]


def test_a_clip_with_two_channels_keeps_them(data, monkeypatch):
    """Left only left, right only right, one loudness for both; an old clip gets its second side back."""
    import io
    import time
    import soundfile as sf
    from app.engine import soundboard as SB
    t = np.arange(SR) / SR
    two = np.stack([0.5 * np.sin(2 * np.pi * 440 * t), np.zeros(SR)], axis=1)
    f = io.BytesIO(); sf.write(f, two, SR, format="WAV")
    lib = SB.SoundLibrary()
    m = lib.import_bytes("Left.wav", f.getvalue())
    x = lib.arrays[m["id"]]
    assert x.shape[1] == 2 and m["channels"] == 2 and x[:, 0].max() > 0.3 and not x[:, 1].any()
    f = io.BytesIO(); sf.write(f, np.stack([two[:, 0]] * 2, axis=1), SR, format="WAV")
    same = lib.import_bytes("Same.wav", f.getvalue())
    assert lib.arrays[same["id"]].ndim == 1 and same["channels"] == 1       # both sides alike: one is enough
    pool, out = SB.VoicePool(256), np.zeros((256, 2), dtype=np.float32)
    pool.trigger("l", x, 1.0, 1, start=1000); pool.mix_into(out, 1.0)
    assert out[:, 0].any() and not out[:, 1].any()
    # as 4.5 left it: one channel, and no word about it
    np.save(SB.paths.SOUNDS_DIR / f"{m['id']}.npy", x.mean(axis=1))
    del m["channels"]; lib.save()
    monkeypatch.setattr(SB, "STEREO_AFTER", 0.05)
    again = SB.SoundLibrary()
    end = time.time() + 5
    while again.meta[m["id"]].get("channels") != 2 and time.time() < end:
        time.sleep(0.02)
    assert again.arrays[m["id"]].shape == x.shape and np.allclose(again.arrays[m["id"]], x, atol=1e-6)
