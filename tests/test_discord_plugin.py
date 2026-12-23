r"""The standalone Discord plugin: the package's own rules, and the plugin
actually running.

It is a Node plugin, not a webview one (UlanziDeck runs a .js CodePath in
Node, which is the only reason it can open \\.\pipe\discord-ipc-N itself),
so these tests start it with node and stand in for UlanziDeck on a
websocket - the same trick tests/test_deck_live.py plays on the other one.

The part that would touch the user's real Discord (actually muting them) is
behind HELLRIDER_TOUCH_DISCORD=1: a test run should not mute somebody's
microphone in the middle of a game.
"""

import asyncio
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from conftest import free_port  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "tools" / "ulanzi-plugin" / "com.hellrider.discord.ulanziPlugin"
MANIFEST = json.loads((PLUGIN / "manifest.json").read_text(encoding="utf-8"))
APP_JS = (PLUGIN / "plugin" / "app.js").read_text(encoding="utf-8")
UUID = MANIFEST["UUID"]
# UlanziDeck ships its own Node - 20.12 at the time of writing, with no
# global WebSocket, which is the whole reason plugin/ws.js exists. Test
# against that one by preference; HELLRIDER_NODE overrides it.
NODE = (os.environ.get("HELLRIDER_NODE")
        or r"C:\Program Files (x86)\Ulanzi Studio\nodejs\node.exe")
if not Path(NODE).exists():
    NODE = shutil.which("node") or NODE

needs_node = pytest.mark.skipif(not Path(NODE).exists(), reason="node is not installed")


# --------------------------------------------------------------- the package

def test_it_is_a_node_plugin_not_a_webview_one():
    """The whole design rests on this: a .js CodePath gets Node (and with it
    the pipe and the token exchange), a .html one gets a browser."""
    assert MANIFEST["CodePath"].endswith(".js")
    assert MANIFEST["Type"] == "JavaScript"
    assert (PLUGIN / MANIFEST["CodePath"]).exists()
    for mod in ("app.js", "rpc.js", "deck.js", "ws.js", "store.js"):
        assert (PLUGIN / "plugin" / mod).exists(), mod


def test_uuids_follow_the_sdk_rule():
    assert len(UUID.split(".")) == 4            # the main service has four
    for a in MANIFEST["Actions"]:
        assert len(a["UUID"].split(".")) > 4, a["Name"]
        assert a["UUID"].startswith(UUID + ".")


def test_every_file_the_manifest_names_is_there():
    for rel in (MANIFEST["Icon"], MANIFEST["CategoryIcon"]):
        assert rel.startswith("assets/icons/"), rel       # drawn by the installer
    for a in MANIFEST["Actions"]:
        assert (PLUGIN / a["PropertyInspectorPath"]).exists(), a["Name"]
        assert a["Controllers"] == ["Keypad"]
        assert a["DisableAutomaticStates"] is True


def test_the_plugin_knows_every_action_and_lights_every_lit_one():
    tails = re.search(r'for \(const tail of \[([^\]]+)\]\)', APP_JS).group(1)
    known = set(re.findall(r'"([a-z]+)"', tails))
    look = APP_JS[APP_JS.index("function look("):APP_JS.index("function draw(")]
    for a in MANIFEST["Actions"]:
        tail = a["UUID"].rsplit(".", 1)[1]
        assert tail in known, f"{tail} is in the manifest but not in the plugin"
        assert f"A.{tail}" in APP_JS, f"{tail} is never acted on"
        if len(a["States"]) > 1:
            assert f"case A.{tail}:" in look, f"{a['Name']} has a lit image nothing switches on"


def test_it_carries_no_dependencies():
    """No npm, no node_modules, nothing to install: the websocket client and
    the Discord client are both in here. The package.json is there for one
    reason only - UlanziDeck's Node 20 will not read a .js file as an ES
    module without it."""
    pkg = json.loads((PLUGIN / "package.json").read_text(encoding="utf-8"))
    assert pkg["type"] == "module"
    assert not pkg.get("dependencies") and not pkg.get("devDependencies")
    assert not (PLUGIN / "node_modules").exists()
    for mod in ("app.js", "rpc.js", "deck.js", "ws.js", "store.js"):
        src = (PLUGIN / "plugin" / mod).read_text(encoding="utf-8")
        for line in re.findall(r'^\s*import .*from "([^"]+)";', src, re.M):
            assert line.startswith("./") or line in (
                "crypto", "events", "fs", "https", "net", "os", "path", "url"), f"{mod}: {line}"


def test_the_settings_pages_use_the_sdk_and_the_shared_script():
    for a in MANIFEST["Actions"]:
        html = (PLUGIN / a["PropertyInspectorPath"]).read_text(encoding="utf-8")
        assert "../common.js" in html and "ulanziApi.js" in html, a["Name"]
        # the application id and secret are shared, so they must NOT sit in
        # the form UlanziDeck saves per key
        form = html[html.index('<form id="property-inspector">'):html.index("</form>")]
        assert "hr-client-id" not in form and "hr-client-secret" not in form, a["Name"]


def test_the_installer_builds_it(tmp_path):
    out = tmp_path / "built"
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "install_ulanzi_plugin.py"),
                        "--out", str(out), "--only", "discord"],
                       cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    made = out / PLUGIN.name
    wanted = {MANIFEST["Icon"], MANIFEST["CategoryIcon"]}
    for a in MANIFEST["Actions"]:
        wanted.add(a["Icon"])
        wanted.update(s["Image"] for s in a["States"])
    for rel in wanted:
        assert (made / rel).exists(), rel
    # the settings pages are web pages: they need Ulanzi's SDK copied in
    assert (made / "libs" / "js" / "ulanziApi.js").exists()
    assert (made / "libs" / "css" / "uspi.css").exists()


# ------------------------------------------------------------ actually running

class FakeDeck:
    """UlanziDeck's half: the websocket server the plugin connects back to,
    and the frames a key press produces."""

    def __init__(self):
        self.port = free_port()
        self.ws = None
        self.ready = asyncio.Event()
        self.icons = {}               # key -> (state, text)
        self.alerts = []
        self.panel = []               # what was sent to a settings page
        self.acks = []                # the plugin must acknowledge our commands

    async def _client(self, ws):
        self.ws = ws
        self.ready.set()
        async for raw in ws:
            m = json.loads(raw)
            if m.get("code") == 0 and m.get("cmd") not in ("state", "showAlert",
                                                           "sendToPropertyInspector",
                                                           "paramfromplugin"):
                self.acks.append(m.get("cmd"))
            for row in ((m.get("param") or {}).get("statelist") or []):
                self.icons[row["key"]] = (row.get("state"), row.get("textData") or "")
            if m.get("cmd") == "showAlert":
                self.alerts.append(m.get("key"))
            if m.get("cmd") == "sendToPropertyInspector":
                self.panel.append(m.get("payload") or {})

    async def __aenter__(self):
        import websockets
        self._server = await websockets.serve(self._client, "127.0.0.1", self.port)
        return self

    async def __aexit__(self, *exc):
        self._server.close()
        await self._server.wait_closed()

    async def send(self, cmd, tail="mute", key="1", **extra):
        await self.ws.send(json.dumps({
            "cmd": cmd, "cmdType": "REQUEST", "uuid": f"{UUID}.{tail}",
            "key": key, "actionid": "test", **extra}))
        await asyncio.sleep(0.3)

    async def lit(self, key, want, seconds=6.0):
        end = time.time() + seconds
        while time.time() < end:
            if self.icons.get(key, (None, ""))[0] == want:
                return True
            await asyncio.sleep(0.1)
        return False


async def run_plugin(home: Path, settings: dict | None):
    """Start the plugin the way UlanziDeck does: node, address and port in
    argv, its settings in its own folder (left alone when settings is None)."""
    deck = FakeDeck()
    home.mkdir(parents=True, exist_ok=True)
    if settings is not None:
        (home / "settings.json").write_text(json.dumps(settings), encoding="utf-8")
    env = dict(os.environ, HELLRIDER_DISCORD_HOME=str(home))
    proc = subprocess.Popen([NODE, str(PLUGIN / "plugin" / "app.js"), "127.0.0.1",
                             str(deck.port), "en"],
                            cwd=str(PLUGIN), env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    return deck, proc


@needs_node
def test_the_plugin_comes_up_and_draws_its_keys(tmp_path):
    """With no application id - what a fresh install looks like - every key
    still appears, dark, and the settings page is told why."""
    async def body():
        home = tmp_path / "home"
        deck, proc = await run_plugin(home, {})
        async with deck:
            try:
                await asyncio.wait_for(deck.ready.wait(), 20)
                for i, tail in enumerate(["mute", "deafen", "video", "leave", "join"]):
                    await deck.send("add", tail=tail, key=str(i + 1), param={})
                for i in range(5):
                    assert await deck.lit(str(i + 1), 0), f"key {i + 1} was never drawn"
                assert "add" in deck.acks, "the plugin never acknowledged a command"

                # a settings page asking what is going on
                await deck.send("sendToPlugin", tail="join", key="5",
                                payload={"want": "state"})
                end = time.time() + 5
                while time.time() < end and not deck.panel:
                    await asyncio.sleep(0.1)
                assert deck.panel, "the settings page was never answered"
                state = deck.panel[-1]["state"]
                assert state["status"] == "off"
                assert "application id" in state["error"]
                assert state["guilds"] == [] and state["clientId"] == ""

                # a join key with no channel picked flashes rather than guessing
                await deck.send("run", tail="join", key="5", param={})
                end = time.time() + 5
                while time.time() < end and not deck.alerts:
                    await asyncio.sleep(0.1)
                assert deck.alerts == ["5"]

                await deck.send("clear", param=[{"uuid": f"{UUID}.mute", "key": "1",
                                                 "actionid": "test"}])
            finally:
                proc.terminate()
                out = proc.communicate(timeout=20)[0]
        assert "crash" not in out, out
        log = (home / "plugin.log").read_text(encoding="utf-8")
        assert "UlanziDeck is listening to us" in log, log
        assert "crash" not in log and "unhandled" not in log, log

    if os.name == "nt":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(body())


@needs_node
def test_the_sign_in_is_encrypted_on_disk(tmp_path):
    """Windows' own encryption on Windows, a stand-in elsewhere."""
    f = tmp_path / "settings.json"
    f.write_text(json.dumps({"clientId": "1", "clientSecret": "s-e-c", "accessToken": "acc", "refreshToken": "ref"}), encoding="utf-8")
    js = """
      const { Store } = await import(process.argv[1]);
      const file = process.argv[2], fs = await import("fs"), win = process.platform === "win32";
      const back = t => [...t].reverse().join("");
      const box = win ? undefined : { seal: back, unseal: back }, away = { seal: () => null, unseal: () => null };
      const raw = () => JSON.parse(fs.readFileSync(file, "utf8")), out = [];
      const same = s => s.get("clientSecret") === "s-e-c" && s.get("accessToken") === "acc" && s.get("refreshToken") === "ref" && s.get("clientId") === "1";
      out.push(same(new Store(file, box)), !!raw().sealed, !raw().clientSecret && !raw().accessToken && !raw().refreshToken);
      out.push(same(new Store(file, box)));
      const other = new Store(file, away), was = raw().sealed;            // another account: nothing readable, nothing lost
      out.push(!other.get("clientSecret") && !!other.sealed); other.set({ redirectUri: "https://x/" });
      out.push(raw().sealed === was && same(new Store(file, box)));
      const s = new Store(file, box); s.set({ accessToken: "acc2" });
      out.push(new Store(file, box).get("accessToken") === "acc2");
      console.log(JSON.stringify(out));
    """
    r = subprocess.run([NODE, "--input-type=module", "-e", js, "--", (PLUGIN / "plugin" / "store.js").as_uri(), str(f)],
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0 and json.loads(r.stdout) == [True] * 7, r.stdout + r.stderr
    assert not any(x in f.read_text(encoding="utf-8") for x in ("s-e-c", "acc2")) or os.name != "nt"


@needs_node
@pytest.mark.skipif(not os.environ.get("HELLRIDER_TOUCH_DISCORD"),
                    reason="would mute the real Discord; set HELLRIDER_TOUCH_DISCORD=1")
def test_a_key_press_mutes_the_real_discord():
    """The whole point, against the real client: press the key, Discord
    mutes, the key lights from Discord's own report - then put it back.

    The key is lit only from Discord's real state (SET_VOICE_SETTINGS's
    answer, VOICE_SETTINGS_UPDATE). The first version lit it from
    VOICE_SETTINGS_2's echo of an app-scoped flag, and its mute key lit up
    beautifully while the microphone stayed open - so a lit key here has to
    mean a muted mic, and nothing else may drive it.

    Runs on the plugin's real settings, not a copy: Discord rotates the
    refresh token, and a copy that refreshed would strand the real one."""
    home = Path(os.environ.get("APPDATA", "")) / "Hellrider Discord"
    try:
        cfg = json.loads((home / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cfg = {}
    if not (cfg.get("sealed") or cfg.get("accessToken")):
        pytest.skip("the plugin has not been allowed in Discord on this PC yet")

    async def body():
        deck, proc = await run_plugin(home, None)
        async with deck:
            try:
                await asyncio.wait_for(deck.ready.wait(), 20)
                await deck.send("add", tail="mute", key="1", param={"how": "toggle"})
                assert await deck.lit("1", 0, seconds=12), "started out muted? put Discord back first"
                await deck.send("run", tail="mute", key="1", param={"how": "toggle"})
                assert await deck.lit("1", 1), "the key did not light from Discord's push"
                await deck.send("run", tail="mute", key="1", param={"how": "off"})
                assert await deck.lit("1", 0), "unmuting did not take"
            finally:
                proc.terminate()
                proc.communicate(timeout=20)

    if os.name == "nt":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(body())
