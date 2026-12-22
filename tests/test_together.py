"""Everything that touches the music, at once: a whole Hellrider with its own
player on the stand-in for YouTube Music, a GoXLR (the Utility's side of the
socket), the deck's web addresses, scenes, routines, settings, and the
player's crash in the middle of it."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import psutil
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from conftest import ROOT, free_port, wait_port  # noqa: E402

GOXLR_PORT = 14564
STATUS = {"mixers": {"S1": {"hardware": {"device_type": "Mini"},
                            "fader_status": {"A": {"channel": "Mic", "mute_state": "Unmuted"}, "C": {"channel": "Music", "mute_state": "Unmuted"}},
                            "levels": {"volumes": {"Mic": 106, "Music": 204}}, "mic_status": {"noise_gate": {"threshold": -40}},
                            "profile_name": "P", "mic_profile_name": "M"}}}


class FakeGoXLR:
    """The GoXLR Utility's websocket: a status, then patches as a hand moves the fader."""

    def __init__(self):
        self.loop, self.clients = asyncio.new_event_loop(), set()
        self.up = threading.Event()
        threading.Thread(target=self.loop.run_until_complete, args=(self._serve(),), daemon=True).start()
        assert self.up.wait(5)

    async def _serve(self):
        import websockets
        from websockets.exceptions import ConnectionClosed

        async def client(ws):
            self.clients.add(ws)
            try:
                async for raw in ws:
                    m = json.loads(raw)
                    await ws.send(json.dumps({"id": m["id"], "data": {"Status": STATUS} if m["data"] == "GetStatus" else "Ok"}))
            except ConnectionClosed:
                pass
            finally:
                self.clients.discard(ws)
        self.server = await websockets.serve(client, "127.0.0.1", GOXLR_PORT)
        self.up.set()
        await self.server.wait_closed()

    def patch(self, path, value):
        async def send():
            for ws in list(self.clients):
                await ws.send(json.dumps({"id": 0, "data": {"Patch": [{"op": "replace", "path": "/mixers/S1/" + path, "value": value}]}}))
        asyncio.run_coroutine_threadsafe(send(), self.loop).result(5)

    def stop(self):
        self.loop.call_soon_threadsafe(self.server.close)


class App:
    def __init__(self, settings=None, wait=True, **env):
        self.port = free_port()
        self.data = Path(tempfile.mkdtemp(prefix="hellrider-together-"))
        shutil.copy(ROOT / "data" / "presets_builtin.json", self.data / "presets_builtin.json")
        (self.data / "settings.json").write_text(json.dumps(settings or {}))
        (self.data / "playlists_followed.json").write_text("[]")
        self.start(wait, **env)

    def start(self, wait=True, **env):
        self.proc = subprocess.Popen([sys.executable, str(ROOT / "tests" / "app_with_player.py"), "--no-tray", "--no-audio",
                                      "--port", str(self.port), "--data", str(self.data)], cwd=ROOT,
                                     env={**os.environ, "HELLRIDER_NO_AUDIO": "1", **env}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.url = f"http://127.0.0.1:{self.port}"
        assert wait_port(self.port), "app did not start"
        if wait:
            assert self.until(lambda y: y["connected"], 60), self.music()

    def ask(self, path, body=None, method=None):
        r = urllib.request.Request(self.url + path, None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json"},
                                   method=method or ("GET" if body is None else "POST"))
        try:
            with urllib.request.urlopen(r, timeout=30) as f:
                raw, code = f.read().decode(), f.status
        except urllib.error.HTTPError as e:
            raw, code = e.read().decode(), e.code
        try:
            return code, json.loads(raw)
        except ValueError:
            return code, raw

    def music(self):
        return self.ask("/api/music")[1]["ytm"]

    def until(self, f, seconds=10.0):
        end = time.time() + seconds
        while time.time() < end:
            y = self.music()
            try:
                if f(y):
                    return y
            except (KeyError, TypeError):
                pass
            time.sleep(0.1)
        return None

    def log(self):
        f = next(iter(self.data.rglob("hellrider.log")), None)
        return "\n".join(f.read_text(encoding="utf-8", errors="replace").splitlines()[-40:]) if f else "no log"

    def plays(self, song, seconds=10.0):
        return self.until(lambda y: y["player"]["playing"] and y["track"]["id"] == song, seconds)

    def stop(self, wipe=True):
        kids = psutil.Process(self.proc.pid).children(recursive=True) if self.proc.poll() is None else []
        self.proc.kill()
        self.proc.wait(5)
        for k in kids:
            try:
                k.kill()
            except psutil.Error:
                pass
        psutil.wait_procs(kids, 5)
        if wipe:
            shutil.rmtree(self.data, ignore_errors=True)


@pytest.fixture(scope="module")
def goxlr():
    g = FakeGoXLR()
    yield g
    g.stop()


@pytest.fixture(scope="module")
def app(goxlr):
    a = App()
    yield a
    a.stop()


def test_the_deck_plays_pauses_and_skips(app):
    assert app.ask("/trigger/playlist/PLown") == (200, "OK")
    y = app.plays("s1")
    assert y and y["playlistId"] == "PLown" and y["source"] == "builtin"
    app.ask("/trigger/playlist/VLPLown")                    # again: the next song
    assert app.plays("s2")
    app.ask("/trigger/music/toggle")
    assert app.until(lambda y: not y["player"]["playing"])
    app.ask("/trigger/music/toggle")
    assert app.plays("s2")
    app.ask("/trigger/music/previous")
    assert app.plays("s1")


def from_the_top(app):
    app.ask("/api/music/play-item", {"videoId": "s1", "playlistId": "PLown"})
    assert app.until(lambda y: y["player"]["playing"] and y["track"]["id"] == "s1" and y["playlistId"] == "PLown")


def test_volume_from_the_deck_the_page_and_the_goxlr(app, goxlr):
    from_the_top(app)
    assert app.ask("/trigger/volume/music?to=40")[0] == 200
    assert app.until(lambda y: y["player"]["volume"] == 40)
    for _ in range(10):                                     # a fast knob: nothing lost
        app.ask("/trigger/volume/music?delta=1")
    assert app.until(lambda y: y["player"]["volume"] == 50)
    app.ask("/api/music/cmd", {"command": "setVolume", "data": 33})
    assert app.until(lambda y: y["player"]["volume"] == 33)
    assert goxlr.clients, "Hellrider did not find the GoXLR"
    goxlr.patch("levels/volumes/Music", 255)
    assert app.until(lambda y: y["player"]["volume"] == 100)
    goxlr.patch("fader_status/C/mute_state", "MutedToAll")
    assert app.until(lambda y: y["player"]["muted"])
    goxlr.patch("fader_status/C/mute_state", "Unmuted")
    assert app.until(lambda y: not y["player"]["muted"])


def test_the_page_queue_and_position(app):
    app.ask("/api/music/play-item", {"videoId": "s1", "playlistId": "PLown"})
    assert app.plays("s1")
    app.ask("/api/music/queue", {"op": "next", "videoId": "s4"})
    ids = lambda y: [q["videoId"] for q in y["queue"]["items"]]
    assert app.until(lambda y: ids(y) == ["s1", "s4", "s2", "s3"])
    app.ask("/api/music/queue", {"op": "remove", "index": 1})
    assert app.until(lambda y: ids(y) == ["s1", "s2", "s3"])
    app.ask("/api/music/cmd", {"command": "playQueueIndex", "data": 2})
    assert app.plays("s3")
    app.ask("/api/music/cmd", {"command": "seekTo", "data": 30})
    assert app.until(lambda y: 29 < y["player"]["progress"] < 35)


def test_a_scene_and_a_routine_start_the_music(app):
    app.ask("/api/music/cmd", {"command": "pause"})
    sc = app.ask("/api/scenes", {"name": "Tavern", "preset": None, "sounds": [], "playlist": "PLfollowed"})[1]["scene"]
    assert app.ask(f"/api/scene/{sc['id']}/trigger", {})[1]["ok"]
    assert app.plays("s3")
    app.ask("/api/routines", {"start": "music volume 25\nmusic next", "end": "music stop"}, "PUT")
    assert app.ask("/trigger/session/start")[1] == "OK"
    assert app.plays("s4") and app.until(lambda y: y["player"]["volume"] == 25)
    app.until(lambda y: False, 1.0)
    assert app.ask("/trigger/session/end")[1] == "OK"
    assert app.until(lambda y: not y["player"]["playing"])


def test_the_rest_goes_on_when_the_player_crashes(app):
    from_the_top(app)
    app.ask("/api/music/cmd", {"command": "seekTo", "data": 20})
    assert app.until(lambda y: y["player"]["progress"] > 19)
    kids = psutil.Process(app.proc.pid).children()
    victim = next(k for k in kids if "fake_player" in " ".join(k.cmdline()) or "--player" in k.cmdline())
    before = app.ask("/api/music/player/check", {})[1]["restarts"]
    victim.kill()
    t0 = time.time()
    code, r = app.ask("/trigger/preset/goblin")
    assert code == 200 and time.time() - t0 < 2                 # voices do not wait for it
    # the fall noticed first: until then Hellrider still tells what it knew before
    assert app.until(lambda y: app.ask("/api/music/player/check", {})[1]["restarts"] > before, 20), app.log()
    y = app.until(lambda y: y["status"] == "ready" and y["player"]["playing"] and y["track"]["id"] == "s1" and y["player"]["progress"] > 19, 40)
    assert y, app.music()
    assert app.until(lambda y: not y["notice"])


def test_check_and_the_bot_side(app):
    r = app.ask("/api/music/player/check", {})[1]
    assert r["ok"] and r["status"] == "ready" and r["parts"]["The player answers"], f"{r}\n{app.log()}"
    m = app.ask("/api/music")[1]
    assert m["bot"]["status"] == "off" and m["tap"]["state"] in ("off", "missing")
    app.ask("/api/settings", {"music": {"device": "Music"}}, "PUT")
    assert app.until(lambda y: y["output"]["wanted"] == "Music")      # it follows the channel the bot hears
    app.ask("/api/settings", {"music": {"device": "Game"}}, "PUT")


def test_a_key_right_after_the_start_waits():
    a = App(wait=False, FAKE_STARTS_IN="1.5")
    try:
        assert a.ask("/trigger/playlist/PLown") == (200, "OK")
        assert a.plays("s1", 30)
    finally:
        a.stop()


def test_back_to_the_desktop_app_and_here_again():
    a = App()
    try:
        a.ask("/api/settings", {"music": {"player": "desktop"}}, "PUT")
        a.until(lambda y: False, 2.0)                       # settings are saved a moment later
        a.stop(wipe=False)
        a.start(wait=False)
        y = a.music()
        assert y["source"] == "desktop" and not y["paired"]
        assert a.ask("/api/music/player/check", {})[0] == 409
        assert not any("--player" in k.cmdline() or "fake_player" in " ".join(k.cmdline()) for k in psutil.Process(a.proc.pid).children())
        a.ask("/api/settings", {"music": {"player": "builtin"}}, "PUT")
        a.until(lambda y: False, 2.0)
        a.stop(wipe=False)
        a.start()
        assert a.music()["source"] == "builtin"
    finally:
        a.stop()
