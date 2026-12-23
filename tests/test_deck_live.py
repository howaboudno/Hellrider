"""The deck plugin, actually running.

UlanziDeck loads plugin/app.html in a webview and talks to it over a local
websocket. This stands in for the deck: it serves the plugin folder, opens
app.html in a headless Chromium, speaks the same protocol, and then checks
both directions against a real Hellrider - a press moves Hellrider, and
Hellrider moving (from anywhere) redraws the key.
"""

import asyncio
import base64
import functools
import http.server
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from conftest import free_port, spawn_app, wait_port  # noqa: E402
from test_ui import BROWSER  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "tools" / "ulanzi-plugin" / "com.hellrider.ulanzideck.ulanziPlugin"
MAIN_UUID = "com.hellrider.ulanzideck.desk"
HOLD_UUID = MAIN_UUID + ".hold"

pytestmark = pytest.mark.skipif(BROWSER is None, reason="no Chromium browser installed")

# A track, a queue and a position, handed to the plugin from inside the page:
# a test app has no YouTube Music to pair with, and what is being checked is
# the drawing, not the pairing.
# The cover comes from Hellrider over HTTP, which a test app has no track
# for; this puts one straight into the plugin's cache and repaints, to check
# that a cover moves the words over instead of being drawn under them.
WITH_COVER = """
(async () => {
  const c = document.createElement("canvas");
  c.width = c.height = 8;
  const g = c.getContext("2d");
  g.fillStyle = "#2ecc71"; g.fillRect(0, 0, 8, 8);
  const img = new Image();
  img.src = c.toDataURL();
  await img.decode();
  ART["trk1"] = img;
  const ctx = Object.keys(KEYS).find(x => KEYS[x].uuid.endsWith(".nowplaying"));
  KEYS[ctx].drawn = null;
  paint(ctx);
  return true;
})()
"""

NO_COVER = """
(() => {
  Object.keys(ART).forEach(k => delete ART[k]);
  const ctx = Object.keys(KEYS).find(x => KEYS[x].uuid.endsWith(".nowdial"));
  KEYS[ctx].drawn = null;
  feedback(ctx);
  return true;
})()
"""

NOW_PLAYING_FRAME = """
(() => {
  const l = Object.values(LINKS)[0];
  l.music = {
    connected: true, paired: true,
    track: {id: "trk1", title: "The Long Road to Avernus", artist: "Dungeon Synth",
            duration: 240, thumb: null},
    player: {playing: true, progress: 60, volume: 40, muted: false},
    queue: {index: 0, items: [{title: "Tavern at Dusk"}, {title: "Bone Bridge"}]}
  };
  drawAll(l);
  return l.keys.size;
})()
"""


@pytest.fixture(scope="module")
def app():
    a = spawn_app()
    yield a
    a.stop()


@pytest.fixture(scope="module")
def plugin_url(app, tmp_path_factory):
    """The plugin folder over HTTP: a webview origin, like the deck's. With the
    key Hellrider writes beside it (app/deckplugin.py)."""
    folder = tmp_path_factory.mktemp("deck") / "plugin"
    shutil.copytree(PLUGIN, folder)
    key = json.loads((app.data / "keys.json").read_text())["deck"]
    (folder / "plugin" / "key.js").write_text(f"window.HELLRIDER_KEYS = {json.dumps({str(app.port): key})};")
    port = free_port()
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(folder))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{port}"
    srv.shutdown()


def state(app):
    with urllib.request.urlopen(app.url + "/api/state", timeout=5) as r:
        return json.loads(r.read())


async def wait_voice(app, want, seconds=6.0):
    end = time.time() + seconds
    while time.time() < end:
        if state(app)["active_preset"] == want:
            return True
        await asyncio.sleep(0.1)
    return False


class FakeDeck:
    """The half of the protocol UlanziDeck owns: a websocket server the
    plugin connects back to, and the frames a key press produces."""

    def __init__(self):
        self.port = free_port()
        self.ws = None
        self.ready = asyncio.Event()
        self.icons = {}               # key -> (state, text), the last one drawn
        self.images = {}              # key -> data: URL, for the keys that draw themselves
        self.feedback = {}            # key -> what was put in the dial's slot
        self.layouts = {}             # key -> which built-in slot layout it asked for
        self.logs = []                # what the plugin wrote to its UlanziDeck log

    async def _client(self, ws):
        self.ws = ws
        self.ready.set()
        async for raw in ws:          # the plugin echoes our frames and draws its keys
            try:
                m = json.loads(raw)
            except ValueError:
                continue
            for row in ((m.get("param") or {}).get("statelist") or []):
                self.icons[row["key"]] = (row.get("state"), row.get("textData") or "")
                if row.get("data"):            # a whole image for the key, not an icon number
                    self.images[row["key"]] = row["data"]
            if m.get("cmd") == "setFeedback":
                self.feedback[m["key"]] = m.get("layout") or {}
            if m.get("cmd") == "setFeedbackLayout":
                self.layouts[m["key"]] = m.get("layout")
            if m.get("cmd") == "logMessage":
                self.logs.append(m.get("message") or "")

    async def __aenter__(self):
        import websockets
        self._server = await websockets.serve(self._client, "127.0.0.1", self.port)
        return self

    async def __aexit__(self, *exc):
        self._server.close()
        await self._server.wait_closed()

    async def send(self, cmd, uuid=HOLD_UUID, key="1", **extra):
        await self.ws.send(json.dumps({"cmd": cmd, "uuid": uuid,
                                       "key": key, "actionid": "deck-test", **extra}))
        await asyncio.sleep(0.25)

    async def lit(self, key, want, seconds=6.0):
        """Wait for a key to be drawn in `want` (its state number)."""
        end = time.time() + seconds
        while time.time() < end:
            if self.icons.get(key, (None, ""))[0] == want:
                return True
            await asyncio.sleep(0.1)
        return False


async def _drive(app, plugin_url):
    import websockets

    browser_port = free_port()
    prof = tempfile.mkdtemp(prefix="hellrider-deck-prof-")
    proc = subprocess.Popen([BROWSER, "--headless=new", "--disable-gpu", "--no-first-run",
                             "--no-default-browser-check", f"--remote-debugging-port={browser_port}",
                             f"--user-data-dir={prof}", "about:blank"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        assert wait_port(browser_port, 20), "browser did not start"
        ws_url = None
        for _ in range(50):
            try:
                tabs = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{browser_port}/json").read())
                page = next((t for t in tabs if t.get("type") == "page"), None)
                if page:
                    ws_url = page["webSocketDebuggerUrl"]
                    break
            except Exception:
                pass
            await asyncio.sleep(0.2)
        assert ws_url, "no debuggable page"

        async def in_page(script):
            """Run something inside the plugin, the way nothing else can reach it."""
            async with websockets.connect(ws_url, max_size=None) as cdp:
                await cdp.send(json.dumps({"id": 9, "method": "Runtime.evaluate", "params": {
                    "expression": script, "returnByValue": True, "awaitPromise": True}}))
                while True:
                    m = json.loads(await cdp.recv())
                    if m.get("id") == 9:
                        assert "exceptionDetails" not in m.get("result", {}), m
                        return m["result"]["result"].get("value")

        async with FakeDeck() as deck:
            async with websockets.connect(ws_url, max_size=None) as cdp:
                await cdp.send(json.dumps({"id": 1, "method": "Page.navigate", "params": {
                    "url": f"{plugin_url}/plugin/app.html"
                           f"?address=127.0.0.1&port={deck.port}&uuid={MAIN_UUID}"}}))
                await asyncio.wait_for(deck.ready.wait(), 20)

            port = app.url.rsplit(":", 1)[1]
            where = {"host": "127.0.0.1", "port": port}

            # --- a held key wears the voice only while it is down ---------
            # the DM is already in a voice when the held key goes down
            urllib.request.urlopen(app.url + "/trigger/preset/ogre", timeout=5).read()
            assert await wait_voice(app, "ogre")

            await deck.send("add", param={**where, "preset": "goblin"})
            await deck.send("keydown")
            assert await wait_voice(app, "goblin"), "the held key did not put the voice on"
            assert await deck.lit("1", 1), "the held key did not light up"
            await deck.send("keyup")
            assert await wait_voice(app, "ogre"), "releasing the key did not give the voice back"
            assert await deck.lit("1", 0), "the key stayed lit after the release"

            # --- a key follows Hellrider, not the other way round ---------
            morph = MAIN_UUID + ".morph"
            await deck.send("add", uuid=morph, key="2", param=where)
            assert await deck.lit("2", 0), "MORPH should start dark"
            urllib.request.urlopen(app.url + "/trigger/morph/on", timeout=5).read()
            assert await deck.lit("2", 1), "MORPH turned on in the app did not light the key"
            await deck.send("run", uuid=morph, key="2")          # and the key turns it back off
            assert await deck.lit("2", 0), "pressing MORPH did not turn it off"
            assert state(app)["morph"] is False

            # --- the knob rides a level ----------------------------------
            vol = MAIN_UUID + ".volume"
            await deck.send("add", uuid=vol, key="3",
                            param={**where, "target": "monitor_voice", "step": "2"})
            before = state(app)["settings"]["gains"]["monitor_voice"]
            await deck.send("dialrotate", uuid=vol, key="3", rotateEvent="right")
            end = time.time() + 5
            while time.time() < end and state(app)["settings"]["gains"]["monitor_voice"] == before:
                await asyncio.sleep(0.1)
            assert state(app)["settings"]["gains"]["monitor_voice"] == before + 2, "the knob did not move the level"
            assert "dB" in deck.icons.get("3", (0, ""))[1], "the knob did not show the level"

            # --- a fast spin: twenty detents back to back, none lost ----------
            # (the bug: twenty clicks moved the level by one or two)
            async def spin(key, settings, detents=20):
                await deck.send("add", uuid=vol, key=key, param={**where, **settings})
                for _ in range(detents):          # no pause: a flick of the wrist
                    await deck.ws.send(json.dumps({
                        "cmd": "dialrotate", "uuid": vol, "key": key, "actionid": "deck-test",
                        "rotateEvent": "right", "param": {**where, **settings}}))

            async def settles_at(want, seconds=8.0):
                end = time.time() + seconds
                while time.time() < end:
                    if state(app)["settings"]["gains"]["monitor_sounds"] == want:
                        return True
                    await asyncio.sleep(0.1)
                return False

            urllib.request.urlopen(app.url + "/trigger/volume/monitor_sounds?to=-10", timeout=5).read()
            deck.logs.clear()
            await spin("6", {"target": "monitor_sounds", "step": "0.5", "accel": "off"})
            assert await settles_at(0.0), (
                "20 detents of 0.5 dB did not add up to 10 dB: "
                f"{state(app)['settings']['gains']['monitor_sounds']}")
            # settles_at() polls with a blocking call; when the level is already
            # there on the first poll the stand-in deck has not yet read the log
            # frames waiting on its socket - so give it the chance, as for the level
            end = time.time() + 5
            while time.time() < end and sum(" detent #" in ln for ln in deck.logs) < 20:
                await asyncio.sleep(0.05)
            turns = [ln for ln in deck.logs if " detent #" in ln]
            sends = [ln for ln in deck.logs if " send #" in ln]
            assert len(turns) == 20, f"the plugin logged {len(turns)} of 20 detents"
            assert 1 <= len(sends) < 20, f"{len(sends)} sends: the detents were not gathered up"

            # the same spin with speed-up covers more ground than ten steps
            urllib.request.urlopen(app.url + "/trigger/volume/monitor_sounds?to=-10", timeout=5).read()
            await spin("7", {"target": "monitor_sounds", "step": "0.5", "accel": "gentle"})
            end = time.time() + 8
            while time.time() < end and state(app)["settings"]["gains"]["monitor_sounds"] <= 0:
                await asyncio.sleep(0.1)
            assert state(app)["settings"]["gains"]["monitor_sounds"] > 0, "speed-up did nothing"
            urllib.request.urlopen(app.url + "/trigger/volume/monitor_sounds?to=0", timeout=5).read()

            # --- the wide key draws itself -------------------------------
            # no YouTube Music is paired in a test app, so the track is put
            # in from inside the plugin; everything after that is real.
            now = MAIN_UUID + ".nowplaying"
            await deck.send("add", uuid=now, key="4", param={**where, "shape": "wide"})
            drawn = await in_page(NOW_PLAYING_FRAME)
            assert drawn >= 1, "the plugin did not take the fake track"
            end = time.time() + 5
            while time.time() < end and "4" not in deck.images:
                await asyncio.sleep(0.1)
            assert "4" in deck.images, "the wide key was never drawn"
            png = deck.images["4"]
            assert png.startswith("data:image/png;base64,"), png[:40]
            raw = base64.b64decode(png.split(",", 1)[1])
            assert int.from_bytes(raw[16:20], "big") == 392, "the wide key should be drawn 2:1"
            assert int.from_bytes(raw[20:24], "big") == 196
            img = Image.open(io.BytesIO(raw)).convert("RGB")
            pix = np.asarray(img)
            assert len(np.unique(pix.reshape(-1, 3), axis=0)) > 20, "the key is a blank rectangle"
            # the words are really on it: light pixels where the title goes
            assert (pix[30:56, 12:380, :2] > 180).all(axis=-1).any(), "no title drawn"
            if os.environ.get("HELLRIDER_DECK_DUMP"):
                pathlib.Path(os.environ["HELLRIDER_DECK_DUMP"]).write_bytes(raw)

            # and again with a cover: it takes the left square, the words move over
            assert await in_page(WITH_COVER)
            end = time.time() + 5
            while time.time() < end and deck.images["4"] == png:
                await asyncio.sleep(0.1)
            raw = base64.b64decode(deck.images["4"].split(",", 1)[1])
            pix = np.asarray(Image.open(io.BytesIO(raw)).convert("RGB"))
            assert tuple(pix[98, 60]) == (46, 204, 113), "the cover is not on the left"
            assert not (pix[30:56, 12:180, :2] > 180).all(axis=-1).any(), "the title is over the cover"
            assert (pix[30:56, 200:380, :2] > 180).all(axis=-1).any(), "the title did not move over"
            if os.environ.get("HELLRIDER_DECK_DUMP"):
                pathlib.Path(os.environ["HELLRIDER_DECK_DUMP"]).with_suffix(".cover.png").write_bytes(raw)

            # --- the dial slot: the SDK's own way onto the long strip -----
            dial = MAIN_UUID + ".nowdial"
            await deck.send("add", uuid=dial, key="5", param={**where, "second": "next"})
            await in_page(NOW_PLAYING_FRAME)        # the same track, for the dial this time
            end = time.time() + 5
            while time.time() < end and "5" not in deck.feedback:
                await asyncio.sleep(0.1)
            assert deck.layouts.get("5") == "$UA1", "the dial did not ask for a built-in layout"
            fb = deck.feedback["5"]
            assert fb["title"]["text"].startswith("The Long Road"), fb["title"]
            assert fb["icon"]["value"].startswith("data:image/png;base64,"), fb["icon"]["value"][:40]
            slot = base64.b64decode(fb["icon"]["value"].split(",", 1)[1])
            assert int.from_bytes(slot[16:20], "big") == int.from_bytes(slot[20:24], "big"), \
                "the slot picture must be square"
            if os.environ.get("HELLRIDER_DECK_DUMP"):
                pathlib.Path(os.environ["HELLRIDER_DECK_DUMP"]).with_suffix(".slot.png").write_bytes(slot)

            # and with no cover to be had, which is most of a D&D playlist
            assert await in_page(NO_COVER)
            end = time.time() + 5
            while time.time() < end and deck.feedback["5"]["icon"]["value"] == fb["icon"]["value"]:
                await asyncio.sleep(0.1)
            bare = base64.b64decode(deck.feedback["5"]["icon"]["value"].split(",", 1)[1])
            assert bare != slot, "the slot did not redraw without the cover"
            assert int.from_bytes(bare[16:20], "big") == 200
            if os.environ.get("HELLRIDER_DECK_DUMP"):
                pathlib.Path(os.environ["HELLRIDER_DECK_DUMP"]).with_suffix(".bare.png").write_bytes(bare)
    finally:
        proc.kill()
        proc.wait(5)
        shutil.rmtree(prof, ignore_errors=True)


def test_the_deck_drives_hellrider_and_follows_it(app, plugin_url):
    if os.name == "nt":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(_drive(app, plugin_url))
