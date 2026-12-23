"""The EQ: the presets (app/equalizer.py), the filters and taking them out of the
listeners' copy (app/engine/eq.py), and that a browser's filters are the same ones."""

import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import equalizer as E  # noqa: E402
from app.engine import eq  # noqa: E402
from test_ui import BROWSER, app_url, cdp  # noqa: E402,F401

HARD = [12, -12, 12, -12, 12, -12, 12, -12, 12, -12]


class Player:
    def __init__(self):
        self.told = []

    def set_eq(self, order):
        self.told.append(order)


@pytest.fixture
def own(tmp_path):
    return E.Equalizer(tmp_path / "eq.json", Player())


def filtered(x, gains, pre):
    from scipy.signal import sosfilt
    s = eq.sections(gains)
    return sosfilt(s / s[:, 3:4], x, axis=0) * pre


def noise(n):
    return np.random.default_rng(1).uniform(-0.9, 0.9, (n, 2))


@pytest.mark.parametrize("gains", [HARD, *(g for _, _, g in E.STANDARD)])
def test_the_listeners_get_the_song_as_it_was(gains):
    pre, x = eq.headroom(gains), noise(48000)
    y = filtered(x, gains, pre).astype(np.float32)
    u = eq.Undo()
    u.follow({"start": 0.0, "ramp": 0.0, "from": [[0] * 10, 1], "to": [gains, pre]})
    back = np.concatenate([u.hear(y[i:i + 480], now=100.0) for i in range(0, len(y), 480)])
    assert np.abs(back - x)[480:].max() < 1e-4                 # 80 dB under the song (the first piece slides in)


@pytest.mark.parametrize("gains", [HARD, [12] * 10, *(g for _, _, g in E.STANDARD)])
def test_nothing_comes_out_louder_than_it_went_in(gains):
    f = np.geomspace(20, 20000, 5000)
    z = np.exp(-2j * np.pi * f / 48000)[:, None] ** np.arange(3)
    s = eq.sections(gains)
    out = np.abs(np.prod((z @ s[:, :3].T) / (z @ s[:, 3:].T), axis=1)) * eq.headroom(gains)
    assert out.max() < 1.003
    assert eq.headroom([0] * 10) == 1.0 and eq.headroom([-6] * 10) == 1.0


def test_the_presets_are_clearly_different():
    f = np.geomspace(40, 16000, 200)
    z = np.exp(-2j * np.pi * f / 48000)[:, None] ** np.arange(3)
    def curve(g):
        s = eq.sections(g)
        c = 20 * np.log10(np.abs(np.prod((z @ s[:, :3].T) / (z @ s[:, 3:].T), axis=1)))
        return c - c.mean()                                    # the tone, not the volume
    curves = [curve(g) for _, _, g in E.STANDARD] + [curve([0] * 10)]
    for i, a in enumerate(curves):
        for b in curves[i + 1:]:
            assert np.abs(a - b).max() > 4


def test_a_change_slides_in_for_both_at_once():
    """The page's side as it does it (tenths of a second of bands on their way), the
    recording's side by the clock: the listeners' copy stays within 1 dB."""
    gains = [8, 7, 5, 2, 0, 0, 0, 0, 0, 0]
    pre, block, t0 = eq.headroom(gains), 480, 1000.0
    x = 0.5 * np.sin(2 * np.pi * 62.5 * np.arange(48000 * 2) / 48000)[:, None].repeat(2, 1)
    from scipy.signal import sosfilt
    u, zi, out = eq.Undo(), np.zeros((10, 2, 2)), []
    u.follow({"start": t0 + 0.3, "ramp": 1.0, "from": [[0] * 10, 1], "to": [gains, pre]})
    for i in range(0, len(x), block):
        k = min(1.0, max(0.0, (i / 48000 - 0.3)))
        s = eq.sections([g * k for g in gains])
        y, zi = sosfilt(s / s[:, 3:4], x[i:i + block], axis=0, zi=zi)
        arrives = t0 + (i + block) / 48000 + 0.06              # 20 ms off from what eq.py reckons with
        out.append(u.hear((y * (1 + (pre - 1) * k)).astype(np.float32), now=arrives))
    peaks = np.abs(np.concatenate(out)).reshape(-1, 1920, 2).max(axis=1)[2:, 0]
    assert 0.5 * 10 ** (-1 / 20) < peaks.min() and peaks.max() < 0.5 * 10 ** (1 / 20)


def test_off_is_out_of_the_way():
    x = noise(480).astype(np.float32)
    u = eq.Undo()
    assert u.hear(x) is x
    u.follow({"start": 0.0, "ramp": 0.0, "from": [[0] * 10, 1], "to": [HARD, eq.headroom(HARD)]})
    assert u.hear(x) is not x
    u.follow(None)
    u.hear(x)
    assert u.hear(x) is x


def test_presets_are_chosen_made_changed_and_kept(own, tmp_path):
    assert not own.on and own.player.told[-1] == {"gains": [0.0] * 10, "pre": 1.0}
    own.choose(on=True, preset="treble")
    assert own.player.told[-1]["gains"][-1] == 8.0 and own.player.told[-1]["pre"] < 0.5
    mine = own.add("  My   headphones ", [3] * 10)
    assert mine["name"] == "My headphones" and own.preset == mine["id"]
    own.listen([1] * 10)
    assert own.player.told[-1]["gains"] == [1.0] * 10 and json.loads((tmp_path / "eq.json").read_text())["own"][0]["gains"] == [3.0] * 10
    own.listen(None)
    assert own.player.told[-1]["gains"] == [3.0] * 10
    own.change(mine["id"], name="Headphones", gains=[99] * 10)
    again = E.Equalizer(tmp_path / "eq.json", Player())        # after a restart
    assert again.on and again.snapshot()["presets"][-1] == {"id": again.preset, "name": "Headphones", "gains": [12.0] * 10, "own": True}
    assert again.player.told[-1]["gains"] == [12.0] * 10
    again.delete(again.preset)
    assert not again.on and again.player.told[-1]["gains"] == [0.0] * 10 and again.own == []


def test_what_is_refused(own):
    for f in (lambda: own.delete("bass"), lambda: own.change("bass", name="X"), lambda: own.add("", [0] * 10), lambda: own.add("Bass", [0] * 10),
              lambda: own.add("X", [0] * 9), lambda: own.add("X", [float("nan")] * 10), lambda: own.add("X", ["1"] * 10), lambda: own.choose(preset="nope")):
        with pytest.raises(ValueError):
            f()
    assert own.own == []


def test_a_damaged_file_does_not_stop_it(tmp_path):
    (tmp_path / "eq.json").write_text(json.dumps({"on": True, "preset": "gone", "own": [{"name": "A"}, 3, {"name": "B", "gains": [1] * 10}]}))
    e = E.Equalizer(tmp_path / "eq.json", Player())
    assert [p["name"] for p in e.own] == ["B"] and e.preset == "bass"


@pytest.mark.skipif(BROWSER is None, reason="no Chromium browser installed")
def test_the_browser_filters_the_same_way(cdp, app_url):  # noqa: F811
    """The very lines of shell/player.js that make the filters, on noise, against engine/eq.py."""
    js = (Path(E.__file__).parent / "shell" / "player.js").read_text(encoding="utf-8")
    assert "const BANDS = [%s], EQ_Q = %s" % (", ".join(f"{b:g}" for b in eq.BANDS), eq.Q) in js
    x, pre = noise(4800).astype(np.float32), eq.headroom(HARD)
    out = cdp.run(app_url + "/", """(async () => {
      const x = new Float32Array(%s), ctx = new OfflineAudioContext(1, x.length, 48000), buf = ctx.createBuffer(1, x.length, 48000); buf.copyToChannel(x, 0);
      const src = new AudioBufferSourceNode(ctx, { buffer: buf }), gain = new GainNode(ctx, { gain: %s });
      const bands = %s.map((f, i) => new BiquadFilterNode(ctx, { type: "peaking", frequency: f, Q: %s, gain: %s[i] }));
      [src, gain, ...bands].reduce((a, b) => (a.connect(b), b)).connect(ctx.destination); src.start();
      return [...(await ctx.startRendering()).getChannelData(0)];
    })()""" % (json.dumps([round(float(v), 7) for v in x[:, 0]]), pre, json.dumps(eq.BANDS), eq.Q, json.dumps(HARD)))
    assert np.abs(np.array(out) - filtered(x[:, :1], HARD, pre)[:, 0]).max() < 1e-4


def test_the_addresses(app_url):  # noqa: F811
    import urllib.error
    import urllib.request

    def ask(method, path, body=None):
        r = urllib.request.Request(app_url + path, None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json"}, method=method)
        try:
            with urllib.request.urlopen(r, timeout=10) as f:
                return f.status, json.load(f)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)
    d = ask("POST", "/api/eq/preset", {"name": "Test EQ", "gains": [1] * 10})[1]
    pid = d["preset"]
    assert d["on"] and d["presets"][-1]["name"] == "Test EQ"
    assert ask("PUT", f"/api/eq/preset/{pid}", {"name": "Other"})[1]["presets"][-1]["name"] == "Other"
    assert ask("DELETE", "/api/eq/preset/bass")[0] == 400 and ask("PUT", "/api/eq", {"listen": "loud"})[0] == 400
    assert ask("DELETE", f"/api/eq/preset/{pid}")[1]["on"] is False
