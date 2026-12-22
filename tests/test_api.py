"""HTTP API against a real (audio-less) Hellrider process: the routes the
UI, the Stream Deck and the session routines depend on."""

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from conftest import spawn_app  # noqa: E402


@pytest.fixture(scope="module")
def app():
    a = spawn_app()
    yield a
    a.stop()


def call(app, method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(app.url + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if r.headers.get_content_type() == "application/json" else raw.decode())
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, raw.decode()


def wait_state(app, pred, seconds=3.0):
    import time
    end = time.time() + seconds
    while time.time() < end:
        _, s = call(app, "GET", "/api/state")
        if pred(s):
            return True
        time.sleep(0.05)
    return False


def test_state_and_settings_roundtrip(app):
    st, s = call(app, "GET", "/api/state")
    assert st == 200 and s["status"] == "setup_required" and s["bypass"] is True
    assert "routine" in s and "launcher" in s and s["music_tap"]["state"] == "off"
    st, r = call(app, "PUT", "/api/settings", {"crossfade_ms": 120, "discord": {"follow_user_id": "42"}})
    assert st == 200 and r["ok"] and not r["restarting"]
    st, cfg = call(app, "GET", "/api/settings")
    assert cfg["crossfade_ms"] == 120 and cfg["discord"]["follow_user_id"] == "42"
    assert cfg["discord"]["channel_id"] is None                    # untouched by the "that's me" pick
    st, r = call(app, "PUT", "/api/settings", {"discord": {"channel_id": "7", "bitrate_kbps": 128}})
    _, cfg = call(app, "GET", "/api/settings")
    assert cfg["discord"] == {**cfg["discord"], "channel_id": "7", "follow_user_id": "42", "bitrate_kbps": 128}


def test_voice_controls_and_playback_endpoints(app):
    # nothing is playing (no audio device): the per-copy routes are still well-formed no-ops
    assert call(app, "PUT", "/api/voice/1", {"gain_db": -6, "loop": True})[1] == {"ok": True}
    assert call(app, "POST", "/api/voice/1/stop", {"fade": 0})[1] == {"ok": True}
    assert call(app, "POST", "/api/voice/1/stop")[1] == {"ok": True}
    st, r = call(app, "POST", "/api/sound/nope/play", {})
    assert st == 404 and r["error"] == "unknown sound"
    assert call(app, "POST", "/api/preset/goblin/activate", {})[1] == {"ok": True}
    assert wait_state(app, lambda s: s["active_preset"] == "goblin")   # the switch runs on the DSP thread
    assert call(app, "GET", "/trigger/bypass")[1] == "OK"
    assert wait_state(app, lambda s: s["bypass"] is True)


def test_discord_and_music_when_offline(app):
    st, r = call(app, "POST", "/api/discord/join", {"channel_id": "1"})
    assert st == 409 and "not online" in r["error"]
    assert call(app, "POST", "/api/discord/leave")[1] == {"ok": True}
    st, r = call(app, "GET", "/api/music")
    # a bot nobody has told to join anything is parked: it never walks into a
    # voice channel by itself (it used to, on every PC boot)
    assert st == 200 and r["bot"]["status"] == "off" and r["bot"]["parked"] is True
    st, r = call(app, "POST", "/api/music/cmd", {"command": "playPause"})
    assert st == 409 and "still starting" in r["error"]
    st, r = call(app, "POST", "/api/music/cmd", {"command": "rm -rf"})
    assert st == 400
    assert call(app, "GET", "/api/music/search?q=")[1] == {"results": [], "error": ""}


def test_mixer_devices(app):
    st, r = call(app, "GET", "/api/mixer")
    assert st == 200 and "devices" in r and "device_error" in r and isinstance(r["rules"], dict)
    st, r = call(app, "PUT", "/api/mixer/device", {"volume": 50})
    assert st == 400 and "device id" in r["error"]
    # a device id that does not exist is accepted and reported by the worker, not by the request
    assert call(app, "PUT", "/api/mixer/device", {"id": "{nope}", "volume": 50})[1] == {"ok": True}
    assert call(app, "PUT", "/api/mixer/device", {"id": "{nope}", "default": True})[1] == {"ok": True}
    import time
    time.sleep(1.5)
    assert call(app, "GET", "/api/mixer")[1]["device_error"]


def test_routines_and_triggers(app):
    st, r = call(app, "GET", "/api/routines")
    assert st == 200 and "bot off" in r["end"] and "bot join" in r["start"]
    codes = [a[0] for a in r["actions"]]
    assert "bot on" in codes and "bot off" in codes and "close urls" in codes
    st, r = call(app, "POST", "/api/routines/run", {"name": "start", "text": "voice \"Goblin\"\nwait 0.1\npreview on"})
    assert st == 200 and r["ok"]
    assert wait_state(app, lambda s: not s["routine"]["running"] and s["active_preset"] == "goblin", 6.0)
    _, s = call(app, "GET", "/api/state")
    steps = {x["line"]: x["status"] for x in s["routine"]["steps"]}
    assert steps == {"voice Goblin": "ok", "wait 0.1": "ok", "preview on": "ok"}
    assert s["preview"]["on"] is True
    call(app, "GET", "/trigger/bypass"); call(app, "GET", "/trigger/preview/off")
    st, txt = call(app, "GET", "/api/trigger-map")
    assert "/trigger/session/start" in txt and "/trigger/session/end" in txt and "/trigger/music/toggle" in txt
    assert call(app, "GET", "/trigger/session/nope")[0] == 404


def test_logs_and_session_log(app):
    st, r = call(app, "GET", "/api/logs/tail?n=5")
    assert st == 200 and isinstance(r["lines"], list)
    st, txt = call(app, "GET", "/logs/hellrider.log?tail_kb=1")
    assert st == 200 and isinstance(txt, str)
    st, r = call(app, "GET", "/api/session?n=10")
    assert st == 200 and any(e["kind"] == "voice" for e in r["events"])
    st, r = call(app, "GET", "/api/launcher")
    assert st == 200 and "goxlr_running" in r


def test_hold_puts_a_voice_on_and_gives_the_old_one_back(app):
    """The deck's Voice (hold) key: press, release, and you are back where
    you were - not dry - because the DM was already in a voice."""
    assert call(app, "GET", "/trigger/preset/ogre")[1] == "OK"
    assert wait_state(app, lambda s: s["active_preset"] == "ogre")

    assert call(app, "GET", "/trigger/preset/goblin/hold/down")[1] == "OK"
    assert wait_state(app, lambda s: s["active_preset"] == "goblin")
    assert call(app, "GET", "/trigger/preset/goblin/hold/up")[1] == "OK"
    assert wait_state(app, lambda s: s["active_preset"] == "ogre")

    # held from dry: the release drops the voice entirely
    assert call(app, "GET", "/trigger/bypass")[1] == "OK"
    assert wait_state(app, lambda s: s["active_preset"] is None)
    assert call(app, "GET", "/trigger/preset/goblin/hold/down")[1] == "OK"
    assert wait_state(app, lambda s: s["active_preset"] == "goblin")
    assert call(app, "GET", "/trigger/preset/goblin/hold/up")[1] == "OK"
    assert wait_state(app, lambda s: s["active_preset"] is None)

    assert call(app, "GET", "/trigger/preset/nope/hold/down")[0] == 404


def test_deck_plugin_can_read_the_listings(app):
    """The deck's settings page is another origin; only these three answer
    it, and only for GET."""
    for path in ("/api/presets", "/api/sounds", "/api/scenes", "/trigger/sounds/stop-all"):
        with urllib.request.urlopen(app.url + path, timeout=10) as r:
            assert r.headers.get("Access-Control-Allow-Origin") == "*", path
    with urllib.request.urlopen(app.url + "/api/state", timeout=10) as r:
        assert r.headers.get("Access-Control-Allow-Origin") is None


def test_the_desk_toggles_and_the_knob(app):
    """One GET per deck key, and the answer is the new state so the key can
    light itself without asking again."""
    assert call(app, "GET", "/trigger/morph/toggle")[1] == "on"
    assert call(app, "GET", "/trigger/morph/toggle")[1] == "off"
    assert call(app, "GET", "/trigger/preview/toggle")[1] in ("on", "off")
    assert call(app, "GET", "/trigger/gate/on")[1] == "on"
    assert call(app, "GET", "/trigger/gate/toggle")[1] == "off"
    assert call(app, "GET", "/trigger/gate/sideways")[0] == 404

    assert call(app, "GET", "/trigger/volume/monitor_voice?to=0")[1] == "0"
    assert call(app, "GET", "/trigger/volume/monitor_voice?delta=-3")[1] == "-3"
    assert call(app, "GET", "/trigger/volume/monitor_voice?delta=-100")[1] == "-24"   # clamped
    assert call(app, "GET", "/trigger/volume/monitor_voice?to=0")[1] == "0"
    assert call(app, "GET", "/trigger/volume/monitor_voice")[0] == 400                # no ?delta/?to
    assert call(app, "GET", "/trigger/volume/nothing_like_it?delta=1")[0] == 404

    st = call(app, "GET", "/trigger/state")[1]
    assert st["edition"] == "full" and st["gate"] is False
    assert st["gains"]["monitor_voice"] == 0 and st["session"]["running"] is False


def test_a_fast_spin_on_a_knob_loses_no_detent(app):
    """Twenty detents in flight at once, the way a quick turn of a D200X
    knob arrives: each must count, and each must leave a trace in
    logs/dial.log - arrived, added to what, written."""
    import time
    from concurrent.futures import ThreadPoolExecutor

    assert call(app, "GET", "/trigger/volume/monitor_sounds?to=-10")[1] == "-10"

    def detent(i):
        return call(app, "GET", f"/trigger/volume/monitor_sounds?delta=0.5"
                                f"&seq={i}&n=1&pt={time.time() * 1000:.0f}")[0]

    with ThreadPoolExecutor(20) as pool:
        codes = list(pool.map(detent, range(20)))
    assert codes == [200] * 20
    assert call(app, "GET", "/trigger/state")[1]["gains"]["monitor_sounds"] == 0.0

    log = (app.data / "logs" / "dial.log").read_text(encoding="utf-8")
    assert log.count("recv   monitor_sounds") >= 21
    assert log.count("apply  monitor_sounds") >= 21
    assert log.count("write  monitor_sounds") >= 21
    assert "plugin +" in log                       # the plugin's own clock came along
    assert call(app, "GET", "/trigger/volume/monitor_sounds?to=0")[1] == "0"


def test_cover_art_is_served_for_whoever_draws_it(app):
    """A deck key paints the cover onto a canvas, so it has to come from
    Hellrider (cross-origin would taint it). No track paired here: 404, but
    still readable by the key."""
    st, _ = call(app, "GET", "/api/music/art")
    assert st == 404
    try:
        urllib.request.urlopen(app.url + "/api/music/art", timeout=5)
    except urllib.error.HTTPError as e:
        assert e.headers.get("Access-Control-Allow-Origin") == "*"


