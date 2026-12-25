"""app/shell/player.js in a real browser, on the stand-in for YouTube Music
(tests/fake_ytm). The real site: tests/setup/try_player.py, on GitHub."""

import functools
import http.server
import json
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_ui import BROWSER, cdp  # noqa: E402,F401

pytestmark = pytest.mark.skipif(BROWSER is None, reason="no Chromium browser installed")
ROOT = Path(__file__).resolve().parent.parent
SCRIPT = (ROOT / "app" / "shell" / "player.js").read_text(encoding="utf-8")
SITE = (ROOT / "tests" / "fake_ytm" / "index.html").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    """An empty page of its own: Hellrider's pages forbid scripts put into them."""
    folder = tmp_path_factory.mktemp("site")
    (folder / "index.html").write_text("<!doctype html><meta charset=utf-8><body></body>")
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(folder)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def run(cdp, site, body, signed_in=True):
    """`body`: async code with go(cmd, data) -> the reply, and now() -> the last state."""
    html = SITE[SITE.index("<ytmusic-app>"):SITE.index("<script>")]
    code = SITE[SITE.index("<script>") + 8:SITE.rindex("</script>")]
    cdp.inside.add(site + "/")
    return cdp.run(site + "/", """(async () => {
      localStorage.setItem('fakeSignedIn', %s ? '1' : '0'); localStorage.setItem('fakeSeconds', '20');
      document.body.innerHTML = %s; window.__hellriderTest = true;
      const said = []; let hear;
      window.chrome = window.chrome || {};
      window.chrome.webview = { postMessage: m => said.push(JSON.parse(m)), addEventListener: (_, f) => { hear = f; } };
      const realCookie = document.cookie; document.cookie = 'SAPISID=' + (%s ? 'fake/1' : '; max-age=0') + '; path=/';
      %s
      %s
      const rest = ms => new Promise(r => setTimeout(r, ms));
      let n = 0;
      const go = async (cmd, data) => { const id = ++n; hear({ data: JSON.stringify({ id, cmd, data }) }); for (let i = 0; i < 100; i++) { const r = said.find(x => x.reply === id); if (r) { await rest(300); return r; } await rest(20); } throw new Error('no answer to ' + cmd); };
      const now = () => [...said].reverse().find(x => x.state).state;
      const titles = () => now().player.queue.items.map(x => x.title.split(' ')[0]);
      await rest(400);
      %s
    })()""" % (json.dumps(signed_in), json.dumps(html), json.dumps(signed_in), code, SCRIPT, body))


def test_plays_and_every_button(cdp, site):  # noqa: F811
    out = run(cdp, site, """
      const ready = said.filter(x => x.ready).length, empty = now().video;
      await go('setVolume', 0);
      await go('changeVideo', { playlistId: 'VLPLown' });
      for (let i = 0; i < 100 && now().player.trackState === 2; i++) await new Promise(r => setTimeout(r, 50));   // still loading
      const a = now(); await go('pause'); const paused = now().player.trackState;
      await go('play'); for (let i = 0; i < 100 && now().player.trackState === 2; i++) await new Promise(r => setTimeout(r, 50));
      const playing = now().player.trackState;
      await go('next'); const second = now().video.title; await go('previous'); const first = now().video.title;
      await go('queueAdd', { videoId: 's4', index: 1 }); const added = titles();
      await go('queueRemove', 1); const removed = titles();
      await go('playQueueIndex', 2); const third = now().video.title;
      await go('repeatMode', 1); await go('shuffle'); await go('setVolume', 30); await go('mute'); await go('seekTo', 5);
      const b = now().player;
      return { ready, empty, a, paused, playing, second, first, added, removed, third, b };""")
    assert out["ready"] == 1 and out["empty"] is None
    a = out["a"]
    assert a["video"]["id"] == "s1" and a["video"]["author"] == "Band A" and a["video"]["album"] == "The album"
    assert a["video"]["artists"] == [{"name": "Band A", "id": "UCband"}] and a["video"]["albumId"] == "MPREb1"
    assert a["playlistId"] == "PLown" and a["signedIn"] is True and a["player"]["trackState"] == 1
    assert (out["paused"], out["playing"]) == (0, 1)
    assert (out["second"], out["first"], out["third"]) == ("Second song", "First song", "Third song")
    assert out["added"] == ["First", "Fourth", "Second", "Third"] and out["removed"] == ["First", "Second", "Third"]
    q = out["b"]["queue"]
    assert q["repeatMode"] == 1 and q["shuffleEnabled"] and q["selectedItemIndex"] == 2
    assert out["b"]["volume"] == 30 and out["b"]["muted"] and 4.5 < out["b"]["videoProgress"] < 8


def test_the_queue_in_another_order_and_as_a_playlist(cdp, site):  # noqa: F811
    out = run(cdp, site, """
      await go('setVolume', 0); await go('changeVideo', { playlistId: 'PLown' });
      const up = await go('queueMove', { from: 2, to: 1, videoId: 's3' }), a = titles(); await go('queueMove', { from: 0, to: 2, videoId: 's1' }); const b = titles(), at = now().player.queue.selectedItemIndex;
      const old = await go('queueMove', { from: 0, to: 1, videoId: 's1' });
      const st = document.querySelector('ytmusic-app').getState().queue; st.automixItems = [{ playlistPanelVideoRenderer: { videoId: 's4', title: { runs: [{ text: 'Fourth song' }] } } }]; await rest(700);
      const own = now().player.queue.own, all = titles(); const joined = await go('queueMove', { from: 3, to: 1, videoId: 's4' }), c = titles(), after = now().player.queue.own;
      const saved = (await go('queueSave', { title: 'Tonight' })).value, inside = (await go('tracks', { playlistId: 'PLnew' })).value.tracks.map(t => t.videoId);
      const how = __fake.calls.find(x => x[0] === 'playlist/create')[1];
      __fake.still = true; const stuck = await go('queueMove', { from: 0, to: 1, videoId: 's3' });
      return { up: up.ok, a, b, at, old, own, all, joined, c, saved, inside, how, stuck, after };""")
    assert out["up"] and out["a"] == ["First", "Third", "Second"] and out["b"] == ["Third", "Second", "First"] and out["at"] == 2      # it plays on
    assert not out["old"]["ok"] and "changed" in out["old"]["error"]
    assert out["own"] == 3 and out["all"][3] == "Fourth" and out["joined"]["ok"] and out["c"] == ["Third", "Fourth", "Second", "First"] and out["after"] == 4, out
    assert out["saved"] == {"id": "PLnew", "songs": 4} and out["inside"] == ["s3", "s4", "s2", "s1"]
    assert out["how"]["privacyStatus"] == "PRIVATE" and out["how"]["title"] == "Tonight"
    assert not out["stuck"]["ok"] and "YouTube Music has changed" in out["stuck"]["error"]


def test_the_eq_sits_behind_the_sound(cdp, site):  # noqa: F811
    out = run(cdp, site, """
      const none = now().eq, off = await go('eq', { gains: Array(10).fill(0), pre: 1 }), still = now().eq;
      await go('changeVideo', { videoId: 's1' });
      const gains = [6, 0, 0, 0, 0, 0, 0, 0, 0, -6], t0 = Date.now() / 1000;
      const on = await go('eq', { gains, pre: .5 }), told = now().eq, wrong = await go('eq', { gains: [99], pre: 1 });
      await rest(1500); const before = now().player.videoProgress; await rest(1000);
      await go('eq', { gains: Array(10).fill(0), pre: 1 });
      return { none, off: off.ok, still, on, said: told, late: told && told.start - t0, wrong: wrong.ok, runs: now().player.videoProgress > before, back: now().eq };""")
    assert out["none"] is None and out["off"] and out["still"] is None       # no EQ, nothing in the way
    assert out["on"]["ok"], out["on"]
    assert out["said"]["to"] == [[6, 0, 0, 0, 0, 0, 0, 0, 0, -6], 0.5] and out["said"]["from"] == [[0] * 10, 1] and -0.1 < out["late"] < 0.6
    assert not out["wrong"] and out["runs"]
    assert out["back"]["to"] == [[0] * 10, 1] and out["back"]["from"][1] == 0.5


def test_likes_and_playlists_with_the_sign_in(cdp, site):  # noqa: F811
    out = run(cdp, site, """
      await go('setVolume', 0); await go('changeVideo', { videoId: 's1' });
      const before = now().video.likeStatus; await go('toggleLike'); const liked = now().video.likeStatus; await go('toggleLike'); const back = now().video.likeStatus;
      await go('rate', { videoId: 's3', like: true });
      const which = (await go('liked', { ids: ['s1', 's2', 's3'] })).value;
      const made = (await go('playlistCreate', { title: 'New' })).value; await go('playlistAdd', { playlistId: made.id, videoId: 's2' });
      const inside = (await go('tracks', { playlistId: 'PLnew' })).value.tracks, own = (await go('tracks', { playlistId: 'PLown' })).value.tracks;
      return { before, liked, back, which, made, inside, own, signed: __fake.calls.filter(c => c[0].startsWith('like/')).every(c => c[2]) };""")
    assert (out["before"], out["liked"], out["back"]) == (1, 2, 1)
    assert out["which"] == {"s1": False, "s2": False, "s3": True} and out["signed"]
    assert out["made"] == {"id": "PLnew"} and [t["videoId"] for t in out["inside"]] == ["s2"]
    assert [t["title"] for t in out["own"]] == ["First song", "Second song", "Third song", "Fourth song"]


def test_says_what_it_cannot_do(cdp, site):  # noqa: F811
    out = run(cdp, site, """
      const like = await go('toggleLike'); await go('setVolume', 0); await go('changeVideo', { videoId: 's1' });
      const like2 = await go('toggleLike'), odd = await go('constructor'), bad = await go('playQueueIndex', 99);
      __fake.broken = 'music/get_queue'; const down = await go('queueAdd', { videoId: 's2', index: 1 });
      let mic = ''; try { await navigator.mediaDevices.getUserMedia({ audio: true }); } catch (e) { mic = e.name; }
      await go('output', 'No such device'); const out = now().output;
      return { like, like2, odd, bad, down, mic, out, check: (await go('check')).value };""", signed_in=False)
    assert not out["like"]["ok"] and "Sign in" in out["like2"]["error"]
    assert "does not know" in out["odd"]["error"] and "not in the queue" in out["bad"]["error"] and "500" in out["down"]["error"]
    assert out["mic"] == "NotAllowedError" and out["out"]["state"] == "missing"
    assert out["check"]["The player answers"] and not out["check"]["Signed in"]
