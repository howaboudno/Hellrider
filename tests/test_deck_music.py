"""The deck's music keys against a whole Hellrider with its own player: the
plugin runs in a browser, as in UlanziDeck, and the presses are the deck's."""

import asyncio
import json
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import psutil
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from conftest import ROOT, free_port, wait_port  # noqa: E402
from test_deck_live import MAIN_UUID, FakeDeck, plugin_url  # noqa: E402,F401
from test_together import App  # noqa: E402
from test_ui import BROWSER  # noqa: E402

pytestmark = pytest.mark.skipif(BROWSER is None, reason="no Chromium browser installed")
MUSIC, PLAYLIST, NOW, DIAL, VOLUME = (f"{MAIN_UUID}.{x}" for x in ("music", "playlist", "nowplaying", "nowdial", "volume"))


@pytest.fixture(scope="module")
def drawn():
    """assets/looks, as the installer writes them."""
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "install_ulanzi_plugin.py"), "--only", "desk", "--out",
                        tempfile.mkdtemp(prefix="hellrider-deck-")], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


async def _music(app, plugin_url):
    import websockets
    port = free_port()
    proc = subprocess.Popen([BROWSER, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
                             f"--remote-debugging-port={port}", f"--user-data-dir={tempfile.mkdtemp(prefix='hr-deck-')}", "about:blank"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    ask = lambda *a: asyncio.to_thread(app.ask, *a)
    until = lambda f, s=10.0: asyncio.to_thread(app.until, f, s)

    async def soon(f, seconds=8.0):
        end = time.time() + seconds
        while time.time() < end and not f():
            await asyncio.sleep(0.05)
        return f()

    try:
        assert await asyncio.to_thread(wait_port, port, 20)
        tabs = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json").read())
        ws_url = next(t for t in tabs if t["type"] == "page")["webSocketDebuggerUrl"]
        async with FakeDeck() as deck:
            async with websockets.connect(ws_url, max_size=None) as cdp:
                await cdp.send(json.dumps({"id": 1, "method": "Page.navigate", "params": {
                    "url": f"{plugin_url}/plugin/app.html?address=127.0.0.1&port={deck.port}&uuid={MAIN_UUID}"}}))
                await asyncio.wait_for(deck.ready.wait(), 20)
            where = {"host": "127.0.0.1", "port": str(app.port)}
            keys = {"1": (PLAYLIST, {"playlist": "PLown"}), "2": (MUSIC, {"cmd": "toggle"}), "3": (MUSIC, {"cmd": "next"}),
                    "4": (MUSIC, {"cmd": "like"}), "5": (MUSIC, {"cmd": "shuffle"}), "6": (MUSIC, {"cmd": "repeat"}),
                    "7": (MUSIC, {"cmd": "mute"}), "8": (NOW, {"shape": "wide"}), "9": (DIAL, {}), "10": (VOLUME, {"target": "music", "step": "2"})}
            for k, (uuid, param) in keys.items():
                await deck.send("add", uuid=uuid, key=k, param={**where, **param})
            press = lambda k: deck.send("run", uuid=keys[k][0], key=k)
            image = lambda k: deck.images.get(k)
            says = lambda word: soon(lambda: word in json.dumps(deck.feedback.get("9", {}), ensure_ascii=False))

            # nothing plays, and there is a reason: nobody signed in, or no "Music" channel on this PC
            assert await soon(lambda: any(w in json.dumps(deck.feedback.get("9", {})) for w in ("Sign in", "No sound"))), deck.feedback
            await press("1")                                        # a playlist
            assert await until(lambda y: y["player"]["playing"] and y["track"]["id"] == "s1")
            assert await deck.lit("2", 1) and await deck.lit("1", 1)
            assert await says("First song")
            await press("3")
            assert await until(lambda y: y["track"]["id"] == "s2") and await says("Second song")

            for k, on in (("5", lambda y: y["player"]["shuffle"]), ("7", lambda y: y["player"]["muted"]), ("6", lambda y: y["player"]["repeat"] == 1)):
                dark = image(k)
                assert dark, f"key {k} has no picture of its own"
                await press(k)
                assert await until(on), k
                assert await soon(lambda: image(k) != dark), f"key {k} did not light up"
            await press("7")
            assert await until(lambda y: not y["player"]["muted"])
            await press("6")
            assert await until(lambda y: y["player"]["repeat"] == 2)
            await press("6")
            assert await until(lambda y: y["player"]["repeat"] == 0)

            # other icons and another theme in Hellrider: every key follows, at once
            for look in ({"icons": "tabler"}, {"theme": "avernus"}):
                was = dict(deck.images)
                await ask("/api/settings", {"deck": look}, "PUT")
                for k in keys:
                    if k not in ("8", "9") or "theme" in look:
                        now = (lambda: deck.feedback.get("9")) if k == "9" else (lambda: image(k))
                        assert await soon(lambda: now() and now() != was.get(k)), f"key {k} kept its look: {look}"
            await ask("/api/settings", {"deck": {"icons": "lucide", "theme": "styx"}}, "PUT")
            assert await deck.lit("2", 1) and await deck.lit("1", 1)

            before = (await ask("/api/music"))[1]["ytm"]["player"]["volume"]
            for _ in range(5):
                await deck.ws.send(json.dumps({"cmd": "dialrotate", "uuid": VOLUME, "key": "10", "actionid": "deck-test",
                                               "rotateEvent": "left", "param": {**where, "target": "music", "step": "2", "accel": "off"}}))
            assert await until(lambda y: y["player"]["volume"] == before - 10)

            await press("2")                                        # pause, and the player falls over
            assert await until(lambda y: not y["player"]["playing"]) and await deck.lit("2", 0)
            await press("2")
            assert await until(lambda y: y["player"]["playing"])
            kids = psutil.Process(app.proc.pid).children()
            next(k for k in kids if "fake_player" in " ".join(k.cmdline()) or "--player" in k.cmdline()).kill()
            assert await says("The player"), deck.feedback
            assert await until(lambda y: y["player"]["playing"] and y["track"]["id"] == "s2", 40)
            assert await says("Second song") and await deck.lit("2", 1)
    finally:
        proc.kill()


@pytest.fixture(scope="module")
def app():
    a = App()
    yield a
    a.stop()


def test_every_music_key(drawn, app, plugin_url):  # noqa: F811
    asyncio.run(_music(app, plugin_url))


def test_the_keys_are_installed_from_settings(monkeypatch, tmp_path):
    from app import deckplugin
    monkeypatch.setenv("APPDATA", str(tmp_path / "none"))
    assert not deckplugin.snapshot()["deck"] and "not installed" in deckplugin.install()
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(deckplugin.paths, "DATA", tmp_path / "data")
    there = tmp_path / "ulanzi" / "UlanziDeck" / "Plugins" / deckplugin.NAME
    there.mkdir(parents=True)
    (there / "manifest.json").write_text('{"Version": "1.9.0"}')
    s = deckplugin.snapshot()
    assert s["deck"] and s["installed"] == "1.9.0" and s["version"] != "1.9.0"
    assert deckplugin.install("the-key", 8787) is None and deckplugin.has_key("the-key")
    assert deckplugin.snapshot()["installed"] == s["version"]
    assert (there / "assets" / "looks" / "tabler-elturel.js").exists() and (there / "assets" / "icons" / "music.png").exists()
    assert "1.9.0" in (tmp_path / "data" / "deck-plugin-before" / "manifest.json").read_text()

    # the separate Discord keys: only where they already are; they get the look in a file
    assert "discord" not in deckplugin.snapshot()
    dc = there.with_name(deckplugin.DISCORD)
    dc.mkdir(parents=True)
    deckplugin.give_look({"icons": "tabler"})
    assert not (dc / "look.json").exists()
    (dc / "manifest.json").write_text('{"Version": "1.1.0"}')
    assert deckplugin.snapshot()["discord"]["installed"] == "1.1.0"
    assert deckplugin.install("the-key", 8787) is None
    d = deckplugin.snapshot()["discord"]
    assert d["installed"] == d["version"] != "1.1.0" and (dc / "plugin" / "dpapi.js").exists() and (dc / "assets" / "looks" / "tabler-elturel.json").exists()
    deckplugin.give_look({"icons": "tabler", "theme": "elturel"})
    assert json.loads((dc / "look.json").read_text()) == {"look": "tabler-elturel"}
    assert "1.1.0" in (tmp_path / "data" / "discord-plugin-before" / "manifest.json").read_text()
