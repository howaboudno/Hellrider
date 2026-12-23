"""The music on its way to the bot: the reserve between two clocks, two channels,
the ducking and the user's own level undone. Without Windows: the recording's
sound is handed in directly (proctap.py is tried by tests/setup/try_tap.py)."""

import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import SR
from app.engine.music import DUCK_HOLD_S, TARGET, MusicTap, clean

B = 256
FRAME = 960


def wave(start, n):
    """Left 440 Hz, right 660 Hz, from sample `start` on."""
    t = np.arange(start, start + n) / SR
    return np.stack([0.3 * np.sin(2 * np.pi * 440 * t), 0.3 * np.sin(2 * np.pi * 660 * t)], axis=1).astype(np.float32)


def make(**cfg):
    t = MusicTap(B, cfg)
    t.stereo_on = True
    return t


def speak(t, n_blocks, level):
    voice = np.full(B, level, dtype=np.float32)
    for _ in range(n_blocks):
        t.duck(voice)
    assert np.all(voice == np.float32(level))                 # nothing is ever added to the voice
    return 20 * np.log10(max(1e-9, t.duck_gain))


def test_clean_defaults_and_clamps():
    c = clean({"duck_db": 5, "duck_threshold_db": "nan", "device": "Game", "monitor": True, "level": 4, "duck_enabled": 0})
    assert c == {"duck_enabled": False, "duck_db": 0.0, "duck_threshold_db": -42.0}      # no other device, no mono, no monitor


def test_wanted_while_the_bot_streams():
    t = MusicTap(B)
    assert not t.wanted() and not t.alive()
    t.stereo_on = True
    assert t.wanted()
    assert not t.start() and t.state == "missing" and "starting" in t.error      # no player yet


def test_follows_a_player_that_was_started_again():
    class Tap:
        alive, pid = True, 7

        def close(self):
            self.alive = False
    t = make()
    t._tap, t.pid_of = Tap(), lambda: 7
    assert t.alive()
    t.pid_of = lambda: 8
    assert not t.alive()


def test_ducks_under_voice_and_recovers(monkeypatch):
    t = make(duck_db=-8.0)
    assert abs(speak(t, 4, 0.0)) < 0.2
    g = speak(t, int(0.2 * SR / B), 0.1)                      # 200 ms of speech at -20 dBFS
    assert -8.6 < g < -7.4, g
    now = time.monotonic()
    monkeypatch.setattr(time, "monotonic", lambda: now + 0.1)
    assert speak(t, 2, 0.0) < -7.0                            # held for a while
    monkeypatch.setattr(time, "monotonic", lambda: now + DUCK_HOLD_S + 0.05)
    assert speak(t, int(3.0 * SR / B), 0.0) > -0.3
    assert abs(speak(make(duck_enabled=False), 40, 0.1)) < 0.2


def pull(t, frames, feed=480, drift=0, start=0):
    """The recording hands over 10 ms at a time (`drift` frames more or fewer a
    second), the bot takes 20 ms at a time. -> all the bot got"""
    out, got, at, owed = np.zeros((FRAME, 2), dtype=np.float32), [], start, 0.0
    for _ in range(frames):
        owed += FRAME + drift * FRAME / SR
        while owed >= feed:
            t.hear(wave(at, feed)); at += feed; owed -= feed
        t.stereo_read(out)
        got.append(out.copy())
    return np.concatenate(got)


def jumps(x):
    """The largest step from one sample to the next."""
    return float(np.abs(np.diff(x, axis=0)).max())


def test_two_channels_unchanged():
    x = pull(make(), 100)
    x = x[len(x) // 2:]
    t = np.arange(len(x)) / SR
    size = lambda ch, hz: 2 * abs(np.mean(x[:, ch] * np.exp(-2j * np.pi * hz * t)))
    assert abs(size(0, 440) - 0.3) < 0.001 and abs(size(1, 660) - 0.3) < 0.001
    assert size(0, 660) < 1e-3 and size(1, 440) < 1e-3        # left only left, right only right


def test_an_hour_of_drift_without_a_click():
    """0.05 % apart is far more than two real clocks; ten minutes of it is hours of theirs."""
    limit = jumps(wave(0, SR)) * 1.35
    for drift in (24, -24):
        t = make()
        x = pull(t, 50 * 120, drift=drift)
        assert t.underruns == 0 and t.drops == 0 and 5 <= t.slips <= 20, (t.slips, t.underruns)
        assert jumps(x) < limit
        assert np.abs(x[SR:]).max() < 0.31
        quiet = np.abs(x[SR:]).reshape(-1, 240, 2).max(axis=(1, 2))
        assert quiet.min() > 0.2                              # and no gap


def test_a_stop_and_a_start_fade_instead_of_clicking():
    t = make()
    out = np.zeros((FRAME, 2), dtype=np.float32)
    assert not t.stereo_read(out) and not out.any()           # nothing yet, and nothing wrong
    assert t.underruns == 0
    x = pull(t, 20)
    left = []
    while t.stereo_read(out):
        left.append(out.copy())
    assert t.underruns == 1 and not t.stereo_read(out) and not out.any()
    whole = np.concatenate([x, *left, out])
    assert jumps(whole) < jumps(wave(0, SR)) * 1.2
    t.hear(wave(0, TARGET))
    assert not t.stereo_read(out)                             # first a reserve again
    t.hear(wave(TARGET, FRAME))
    assert t.stereo_read(out) and out.any()


def test_a_bot_that_stood_still_catches_up():
    t = make()
    for i in range(80):
        t.hear(wave(i * 480, 480))                            # 0.8 s waits
    out = np.zeros((FRAME, 2), dtype=np.float32)
    t.stereo_read(out)
    for i in range(80, 150):
        t.hear(wave(i * 480, 480))
    t.stereo_read(out); t.stereo_read(out)
    assert t._w - t._r <= TARGET + 2 * FRAME
    for i in range(400):
        t.hear(wave(i * 480, 480))                            # nobody reads at all: it stops, it does not grow
    assert t.drops and t._w - t._r <= t._cap


def test_the_users_own_level_is_undone(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(time, "monotonic", lambda: now[0])
    t = make()
    heard = []
    monkeypatch.setattr(t, "_w", 0)

    def play(level, n=20):
        for _ in range(n):
            before = t._w
            t.hear(np.full((480, 2), 0.3 * level, dtype=np.float32))
            heard.append(np.abs(t._buf[(before % t._cap):(before % t._cap) + 480]).max())
            t._r = t._w
            now[0] += 0.01
        return heard[-1]
    assert abs(play(1.0) - 0.3) < 1e-4
    t.undo_level(0.02)                                        # asked for, and 100 ms later in the sound
    play(1.0, 10)
    assert abs(play(0.02, 30) - 0.3) < 1e-3
    t.undo_level(1e-4)                                        # muted for the user
    play(0.02, 10)
    assert abs(play(1e-4, 30) - 0.3) < 1e-3
    t.undo_level(1.0)
    play(1e-4, 10)
    assert abs(play(1.0, 30) - 0.3) < 1e-3
    assert max(heard) < 0.31                                  # it may dip on the way, and never blasts


def test_the_bots_source():
    from app.discordbot import _TapSource, clean as bclean
    t = make()
    for i in range(20):
        t.hear(np.tile(np.array([[0.25, -0.25]], dtype=np.float32), (480, 1)))

    class Bot:
        tap = t
    src = _TapSource(Bot(), 10 ** (-6 / 20))
    src.read()
    pcm = src.read()
    assert len(pcm) == FRAME * 2 * 2                          # 20 ms, stereo, int16
    a = np.frombuffer(pcm, dtype=np.int16).reshape(-1, 2)
    assert abs(a[0, 0] / 32767 - 0.25 * 10 ** (-6 / 20)) < 0.01 and a[0, 1] == -a[0, 0]
    c = bclean({"token": " abc ", "gain_db": 99, "follow_user_id": 123, "bitrate_kbps": "9999"})
    assert c["token"] == "abc" and c["gain_db"] == 12.0 and c["follow_user_id"] == "123" and c["bitrate_kbps"] == 512
    assert bclean(None)["enabled"] is False


def test_no_setting_offers_mono_or_music_through_hellrider():
    root = Path(__file__).resolve().parent.parent
    ui = (root / "static" / "app.js").read_text(encoding="utf-8") + (root / "static" / "music.js").read_text(encoding="utf-8")
    assert "plays the music in my headphones" not in ui and "monitor_db" not in ui
    from app import storage
    assert not {"monitor", "mono", "device"} & set(storage.DEFAULT_SETTINGS["music"])
    s = {"music": {"device": "Game", "monitor": True, "level": 5}, "goxlr": {"sync_volume": True, "native": True}}
    storage.drop_old(s)
    assert s == {"music": {"level": 5}, "goxlr": {"native": True}}
