"""The Lite edition (what a friend installs): the voice changer, the
soundboard and the Windows mixer, with the rest switched off - and the full
edition unchanged beside it."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from conftest import spawn_app  # noqa: E402
from test_api import call  # noqa: E402


@pytest.fixture(scope="module")
def lite():
    a = spawn_app("--lite")
    yield a
    a.stop()


def test_lite_state_says_so_and_leaves_the_extras_out(lite):
    st, s = call(lite, "GET", "/api/state")
    assert st == 200 and s["edition"] == "lite"
    assert "routine" not in s and "launcher" not in s and s["goxlr"] is None
    # the engine, the soundboard and the mixer are all there
    assert s["status"] == "setup_required" and s["bypass"] is True and "music_tap" in s
    assert call(lite, "GET", "/api/presets")[1]["presets"]
    assert call(lite, "GET", "/api/mixer")[0] == 200


def test_lite_answers_instead_of_crashing_on_the_missing_parts(lite):
    st, r = call(lite, "GET", "/api/routines")
    assert st == 200 and r["start"] == "" and "Lite" in r["error"]
    assert call(lite, "PUT", "/api/routines", {"start": "x"})[0] == 503
    assert call(lite, "POST", "/api/routines/run", {"name": "start"})[0] == 503
    assert call(lite, "GET", "/trigger/session/start")[0] == 404
    st, r = call(lite, "GET", "/api/music")
    assert st == 200 and r["ytm"] is None and r["bot"] is None
    assert call(lite, "POST", "/api/music/play-item", {"videoId": "x"})[0] == 503
    assert call(lite, "GET", "/api/launcher")[1] == {}
    st, txt = call(lite, "GET", "/api/trigger-map")
    assert "/trigger/bypass" in txt and "/trigger/preset/goblin" in txt      # voices still listed
    assert "/trigger/session/" not in txt and "/trigger/music/" not in txt   # these do not exist here

    # the deck keys that need a part Lite does not have say so instead of
    # half-working; the ones that only need the engine still do
    assert call(lite, "GET", "/trigger/bot/toggle")[0] == 404
    assert call(lite, "GET", "/trigger/volume/music?delta=1")[0] == 404
    assert call(lite, "GET", "/trigger/morph/toggle")[1] in ("on", "off")
    assert call(lite, "GET", "/trigger/volume/monitor_voice?to=-3")[1] == "-3"
    st, deck = call(lite, "GET", "/trigger/state")
    assert st == 200 and deck["edition"] == "lite"
    assert deck["music"] is None and deck["bot"] is None


def test_lite_voice_and_soundboard_still_work(lite):
    assert call(lite, "POST", "/api/preset/goblin/activate", {})[1] == {"ok": True}
    import time
    for _ in range(40):
        _, s = call(lite, "GET", "/api/state")
        if s["active_preset"] == "goblin":
            break
        time.sleep(0.05)
    assert s["active_preset"] == "goblin"
    assert call(lite, "GET", "/trigger/bypass")[1] == "OK"
    r = call(lite, "POST", "/api/scenes", {"name": "Lite scene", "preset": "devil"})[1]
    assert r["ok"] and call(lite, "GET", "/api/scenes")[1]["scenes"][0]["name"] == "Lite scene"


def test_full_edition_still_has_everything(app):
    """The same build without --lite: nothing was taken away."""
    st, s = call(app, "GET", "/api/state")
    assert s["edition"] == "full" and "routine" in s and "launcher" in s
    assert call(app, "GET", "/api/routines")[1]["start"].startswith("# Start")
    txt = call(app, "GET", "/api/trigger-map")[1]
    assert "/trigger/session/start" in txt and "/trigger/music/toggle" in txt


@pytest.fixture(scope="module")
def app():
    a = spawn_app()
    yield a
    a.stop()
