"""Music tap mixing + ducking, without devices: feed the ring directly."""

import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import SR
from app.engine.music import MusicTap, clean, DUCK_HOLD_S

B = 256


def make_tap(**cfg):
    t = MusicTap(B, {"duck_db": -8.0,
                     "duck_threshold_db": -42.0, **cfg})
    t._cap = object()          # pretend the loopback stream is open
    return t


def feed(t, n, level=0.3):
    for _ in range(n):
        t.ring.write(np.full(B, level, dtype=np.float32))


def run(t, n_blocks, voice_level):
    """Returns the duck gain (dB) the bot applies after the last block; the
    voice feed itself never gets any music."""
    voice = np.full(B, voice_level, dtype=np.float32)
    out = np.zeros(B, dtype=np.float32)
    for _ in range(n_blocks):
        if t.ring.fill < 2:
            feed(t, 4)
        out[:] = voice
        t.mix_into(out, voice)
        assert np.array_equal(out, voice)
    return 20 * np.log10(max(1e-9, t.duck_gain))


def test_clean_defaults_and_clamps():
    c = clean({"gain_db": 99, "duck_db": 5, "device": "  Game ", "token": "old", "player": "desktop", "enabled": True, "route": "mic"})
    assert c["duck_db"] == 0.0 and c["device"] == "Game"
    assert not {"gain_db", "enabled", "route", "token", "player"} & set(c)       # v3.6: the bot is the only way to Discord


def test_the_tap_is_wanted_while_the_bot_streams_or_the_headphones_play():
    t = MusicTap(B, {})
    assert not t.wanted()
    t.stereo_on = True
    assert t.wanted()
    t.stereo_on = False
    t.configure({"monitor": True})
    assert t.wanted()


def test_music_passes_at_gain_when_nobody_speaks():
    t = make_tap()
    feed(t, 8)
    assert abs(run(t, 4, 0.0)) < 0.2            # 0 dB gain, no ducking


def test_ducks_under_voice_and_recovers(monkeypatch):
    t = make_tap()
    feed(t, 8)
    # 200 ms of speech at -20 dBFS -> music sits ~8 dB down
    g = run(t, int(0.2 * SR / B), 0.1)
    assert -8.6 < g < -7.4, g
    # silence: hold keeps it down for a while ...
    now = time.monotonic()
    monkeypatch.setattr(time, "monotonic", lambda: now + 0.1)
    g = run(t, 2, 0.0)
    assert g < -7.0
    # ... then it releases back to full within ~3 s
    monkeypatch.setattr(time, "monotonic", lambda: now + DUCK_HOLD_S + 0.05)
    g = run(t, int(3.0 * SR / B), 0.0)
    assert g > -0.3, g


def test_duck_can_be_disabled_and_silence_on_empty_ring():
    t = make_tap(duck_enabled=False)
    feed(t, 8)
    assert abs(run(t, 10, 0.1)) < 0.2
    t2 = make_tap()
    out = np.zeros(B, dtype=np.float32); voice = np.zeros(B, dtype=np.float32)
    t2.mix_into(out, voice)                     # empty ring: counts an underrun, adds nothing
    assert t2.ring.underruns == 1 and not out.any()


def test_a_closed_tap_is_inert():
    t = MusicTap(B, {})
    out = np.ones(B, dtype=np.float32)
    t.mix_into(out, out)
    assert np.all(out == 1.0) and t.state == "off"


# ---------------------------------------------------------------- stereo FIFO + bot source

def test_stereo_fifo_and_bot_source():
    from app.discordbot import _TapSource, clean as bclean, FRAME
    t = make_tap()
    t.stereo_on = True
    # capture callback path: 2-ch interleaved float32 blocks
    import numpy as np
    n = 0
    for k in range(40):                                   # 40*256 = 10240 frames
        blk = np.zeros((B, 2), dtype=np.float32); blk[:, 0] = 0.25; blk[:, 1] = -0.25
        t._cb_capture(blk.tobytes(), B, None, 0)
        n += B
    assert t._st_w == n and t.ring.fill > 0               # both the mono ring and the stereo FIFO fed

    class Bot:                                             # minimal stand-in
        tap = t
    src = _TapSource(Bot(), 10 ** (-6 / 20))
    pcm = src.read()
    assert len(pcm) == FRAME * 2 * 2                      # 20 ms, stereo, int16
    a = np.frombuffer(pcm, dtype=np.int16).reshape(-1, 2)
    assert abs(a[0, 0] / 32767 - 0.25 * 10 ** (-6 / 20)) < 0.01 and a[0, 1] < 0
    # drain the FIFO: silence + underrun once empty
    for _ in range(20):
        src.read()
    assert t.st_underruns >= 1 and not np.frombuffer(src.read(), dtype=np.int16).any()
    # the CABLE gets NO music, but the duck envelope still runs
    out = np.zeros(B, dtype=np.float32); voice = np.full(B, 0.1, dtype=np.float32)
    feed(t, 4); out[:] = voice
    for _ in range(int(0.2 * SR / B)):
        if t.ring.fill < 2: feed(t, 4)
        out[:] = voice; t.mix_into(out, voice)
    assert np.allclose(out, voice) and t.duck_gain < 0.5

    c = bclean({"token": " abc ", "gain_db": 99, "follow_user_id": 123, "bitrate_kbps": "9999"})
    assert c["token"] == "abc" and c["gain_db"] == 12.0 and c["follow_user_id"] == "123" and c["bitrate_kbps"] == 512
    assert bclean(None)["enabled"] is False


def test_source_volume_compensation_and_monitor_copy():
    t = make_tap(monitor=True, monitor_db=-6.0)
    # YouTube Music at 50 % -> loopback carries half amplitude; Discord copy is restored (+6 dB)
    t.set_source_volume(50, False)
    assert abs(20 * np.log10(t.comp) - 6.02) < 0.05
    t.set_source_volume(0, True); assert t.comp == 1.0          # muted: nothing to recover
    t.set_source_volume(5, False); assert 20 * np.log10(t.comp) <= 20.0 + 1e-6   # capped
    t.set_source_volume(50, False)
    t.stereo_on = True                                           # the bot streams it
    for _ in range(6):
        blk = np.full((B, 2), 0.15, dtype=np.float32)          # "half volume" material
        t._cb_capture(blk.tobytes(), B, None, 0)
    disc = np.zeros((B, 2), dtype=np.float32)
    assert t.stereo_read(disc)
    assert abs(disc.max() - 0.30) < 0.01                         # back to full scale for Discord
    mon = np.zeros(B, dtype=np.float32)
    t.mix_into_monitor(mon)
    assert abs(mon.max() - 0.30 * 10 ** (-6 / 20)) < 0.01        # headphones at its own -6 dB
    t.configure({**t.cfg, "monitor_mute": True})
    mon[:] = 0.0; t.mix_into_monitor(mon)
    assert not mon.any()                                         # muted for me only
    assert t.stereo_read(disc) and disc.max() > 0.25             # ... Discord unaffected
