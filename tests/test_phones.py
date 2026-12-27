"""app/phones.py: only a phone that was let in gets in, only to what a phone may do,
and it is out the moment it is blocked. Attacked the way somebody on the network would."""

import asyncio
import hashlib
import http.client
import json
import secrets
import socket
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from conftest import spawn_app, wait_port  # noqa: E402
from test_guard import routes  # noqa: E402
from test_ui import BROWSER, cdp  # noqa: E402,F401

from app.phones import ALLOWED, WINDOW, Phones, _mac, code_of, for_phone  # noqa: E402


def pc(app, path, body=None, method=None):
    """What the PC's own window asks."""
    r = urllib.request.Request(app.url + path, None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json"},
                               method=method or ("GET" if body is None else "POST"))
    try:
        with urllib.request.urlopen(r, timeout=20) as f:
            return json.load(f)
    except urllib.error.HTTPError as e:
        return json.loads(e.read())


def ask(app, method, path, body=b"", **headers):
    """Bare, over the address for phones."""
    c = http.client.HTTPConnection("127.0.0.1", app.port + 1, timeout=10)
    c.request(method, path, body, {"Host": f"127.0.0.1:{app.port + 1}", **{k.replace("_", "-"): v for k, v in headers.items()}})
    r = c.getresponse()
    data = r.read()
    c.close()
    try:
        return r.status, json.loads(data)
    except ValueError:
        return r.status, data


class Phone:
    def __init__(self, app, url, name="Test phone"):
        self.app, self.n, self.name = app, 0, name
        self.secret, self.nonce = bytes.fromhex(url.split("#p=")[1]), secrets.token_hex(16)

    def scan(self):
        st, d = ask(self.app, "POST", "/phone/pair", json.dumps({"nonce": self.nonce, "name": self.name, "mac": _mac(self.secret, "pair", self.nonce, self.name)}))
        self.id, self.key, self.code = d.get("id"), _mac(self.secret, "key", self.nonce).encode(), code_of(self.secret, self.nonce)
        return st

    def hello(self):
        r = secrets.token_hex(16)
        self.said = json.dumps({"id": self.id, "r": r, "mac": _mac(self.key, "hello", self.id, r)})
        st, d = ask(self.app, "POST", "/phone/hello", self.said)
        if st == 200:
            assert d["mac"] == _mac(self.key, "server", r, d["sid"])
            self.sid, self.n = d["sid"], 0
        return st, d

    def sign(self, method, target, body=b"", n=None):
        self.n += 1
        n = str(n or self.n)
        return f"{self.sid}.{n}.{_mac(self.key, method, target, self.sid, n, hashlib.sha256(body).hexdigest())}"

    def ask(self, method, target, body=None):
        raw = b"" if body is None else json.dumps(body).encode()
        return ask(self.app, method, target, raw, X_Hellrider_Phone=self.sign(method, target, raw))


@pytest.fixture(scope="module")
def app():
    a = spawn_app()
    yield a
    a.stop()


def qr(app):
    until = time.monotonic() + 20                    # Windows can hold a port that was just closed for a moment
    while not (r := pc(app, "/api/phones/pair", {})).get("ok"):
        if "home network" in r.get("error", ""):
            pytest.skip(r["error"])
        assert time.monotonic() < until, r
        print("asked again:", r)
        time.sleep(1)
    assert wait_port(app.port + 1)
    return r["pairing"]["url"]


@pytest.fixture
def phone(app):
    p = Phone(app, qr(app))
    assert p.scan() == 200 and p.hello()[0] == 202
    assert pc(app, "/api/phones/pair/code", {"code": p.code, "name": p.name})["ok"] and p.hello()[0] == 200
    yield p
    pc(app, f"/api/phones/{p.id}", method="DELETE")


def test_nothing_listens_until_there_is_a_phone(app):
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", app.port + 1), timeout=2)
    assert not pc(app, "/api/phones")["open"]
    qr(app)
    assert pc(app, "/api/phones")["open"]
    pc(app, "/api/phones/pair/cancel", {})
    assert not pc(app, "/api/phones")["open"]
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", app.port + 1), timeout=2)


def test_only_the_phone_whose_code_is_typed_gets_in(app):
    url = qr(app)
    thief, mine = Phone(app, url), Phone(app, url)
    wrong = Phone(app, url[:-40] + "0" * 40)
    assert wrong.scan() == 403
    assert thief.scan() == 200 and mine.scan() == 409                # a photo of the QR code, scanned first
    assert thief.hello()[0] == 202 and thief.code != mine.code       # and it waits for digits nobody sees on their own phone
    assert not pc(app, "/api/phones/pair/code", {"code": mine.code})["ok"]
    for _ in range(4):
        r = pc(app, "/api/phones/pair/code", {"code": "x"})
    assert "Five" in r["error"] and thief.hello() == (403, {"gone": True})
    assert not pc(app, "/api/phones/pair/code", {"code": thief.code})["ok"] and not pc(app, "/api/phones")["phones"]


def test_the_secret_is_forgotten_and_never_logged(app, phone):
    seen = json.dumps(pc(app, "/api/phones")) + (app.data / "phones.json").read_text() + (app.data / "logs" / "hellrider.log").read_text()
    assert phone.secret.hex() not in seen and phone.id in seen
    assert Phone(app, "#p=" + phone.secret.hex()).scan() == 409     # the same QR code again
    assert phone.key.decode() not in json.dumps(pc(app, "/api/phones"))


def test_every_route_is_closed_without_a_signature(app, phone):
    n = 0
    for method, path in routes():
        if path in ("/", "/static/app.js"):          # the page, which is public
            continue
        assert ask(app, method, path)[0] == 403, (method, path)
        n += 1
    assert n > 100
    key = json.loads((app.data / "keys.json").read_text())
    for h in ({"X_Hellrider_Key": key["local"]}, {"Cookie": "hellrider=" + key["ui"]}):
        assert ask(app, "GET", "/api/presets", **h)[0] == 403        # the PC's keys are worth nothing here
    assert ask(app, "GET", f"/api/presets?k={key['deck']}")[0] == 403


def test_a_phone_gets_the_music_and_not_the_settings(app, phone):
    assert phone.ask("GET", "/api/presets")[1]["presets"] and phone.ask("POST", "/api/morph", {"on": True})[0] == 200
    assert pc(app, "/api/state")["morph"] and phone.ask("POST", "/api/morph", {"on": False})[0] == 200
    closed = 0
    for method, path in routes():
        if path in ("/", "/static/app.js") or any(m == method and p.fullmatch(path) for m, p in ALLOWED):
            continue
        st, d = phone.ask(method, path)
        assert st == 403 and "on the PC" in str(d), (method, path, st)
        closed += 1
    assert closed > 60
    for path in ("/api/settings", "/api/backup", "/api/phones", "/logs/hellrider.log", "/api/routines", "/api/state", "/api/ticket", "/api/trigger-map", "/enter", "/once"):
        assert phone.ask("GET", path)[0] == 403, path
    for path in ("/api/presets/../settings", "/api/presets/%2e%2e/settings", "/static/../data/keys.json", "/static/%2e%2e/data/keys.json", "//api/settings"):
        assert phone.ask("GET", path)[0] in (403, 404), path


def test_what_was_overheard_is_of_no_use(app, phone):
    body = json.dumps({"on": True}).encode()
    seen = phone.sign("POST", "/api/morph", body)
    assert ask(app, "POST", "/api/morph", body, X_Hellrider_Phone=seen)[0] == 200
    pc(app, "/api/morph", {"on": False})
    assert ask(app, "POST", "/api/morph", body, X_Hellrider_Phone=seen)[0] == 403                   # again
    fresh = phone.sign("POST", "/api/morph", body)
    assert ask(app, "POST", "/api/morph", b'{"on": false}', X_Hellrider_Phone=fresh)[0] == 403       # something else
    assert ask(app, "POST", "/api/preview", body, X_Hellrider_Phone=fresh)[0] == 403                 # somewhere else
    assert not pc(app, "/api/state")["morph"]
    assert ask(app, "POST", "/phone/hello", phone.said)[0] == 403                                    # a greeting, again
    late = phone.sign("GET", "/api/presets", n=1)
    phone.n = WINDOW + 5
    assert phone.ask("GET", "/api/presets")[0] == 200
    assert ask(app, "GET", "/api/presets", X_Hellrider_Phone=late)[0] == 403
    for bad in ("", "x", "a.b.c", f"{phone.sid}.99999999999.x", f"{phone.sid}..", "." * 500):
        assert ask(app, "GET", "/api/presets", X_Hellrider_Phone=bad)[0] == 403


def test_websites_and_other_names_are_refused(app, phone):
    h = lambda **k: {"X_Hellrider_Phone": phone.sign("GET", "/api/presets"), **k}
    assert ask(app, "GET", "/api/presets", **h(Origin="https://evil.example"))[0] == 421
    assert ask(app, "GET", "/api/presets", **h(Host=f"evil.example:{app.port + 1}"))[0] == 421
    assert ask(app, "GET", "/", Host="evil.example")[0] == 421
    assert ask(app, "POST", "/phone/pair", b"[]")[0] == 409 and ask(app, "POST", "/phone/hello", b"no json")[0] == 403
    assert ask(app, "POST", "/phone/hello", b"x" * 70_000)[0] == 413


def test_blocking_ends_the_live_connection(app, phone):
    import websockets

    async def go():
        async with websockets.connect(f"ws://127.0.0.1:{app.port + 1}/ws?p={phone.sign('WS', '/ws')}", proxy=None) as ws:
            first = json.loads(await asyncio.wait_for(ws.recv(), 5))
            assert first["t"] == "state" and "launcher" not in first["data"] and "port" not in first["data"]["settings"]
            await asyncio.to_thread(pc, app, f"/api/phones/{phone.id}", {"blocked": True}, "PUT")
            t = time.monotonic()
            with pytest.raises(websockets.ConnectionClosed):
                while time.monotonic() - t < 5:
                    await asyncio.wait_for(ws.recv(), 5)
    asyncio.run(go())
    assert not pc(app, "/api/phones")["open"]            # the only phone: the address is closed too
    qr(app)
    assert phone.ask("GET", "/api/presets")[0] == 403 and phone.hello() == (403, {"blocked": True})
    pc(app, f"/api/phones/{phone.id}", {"blocked": False}, "PUT")
    assert phone.hello()[0] == 200 and phone.ask("GET", "/api/presets")[0] == 200
    pc(app, f"/api/phones/{phone.id}", method="DELETE")
    assert phone.hello() == (403, {"gone": True}) and phone.ask("GET", "/api/presets")[0] == 403
    pc(app, "/api/phones/pair/cancel", {})


def test_a_qr_code_runs_out_and_the_list_survives(tmp_path, monkeypatch):
    from app import phones
    monkeypatch.setattr(phones, "address", lambda: "192.168.1.5")
    p = Phones(tmp_path, 8788)
    monkeypatch.setattr(phones, "SCAN_S", -1.0)
    assert p.start() is None and p.snapshot()["pairing"]["state"] == "over" and not p.wanted()
    monkeypatch.setattr(phones, "SCAN_S", 120.0)
    p.start()
    secret, told = p._pair["secret"], []
    p.on_added = told.append
    n = "a" * 32
    assert p._claim({"nonce": n, "name": "Mine", "mac": _mac(secret, "pair", n, "Mine")})[0] == 200
    assert p.confirm(" " + code_of(secret, n)[:3] + " " + code_of(secret, n)[3:], "My phone") is None and told == ["My phone"]
    again = Phones(tmp_path, 8788)
    assert [x["name"] for x in again.snapshot()["phones"]] == ["My phone"] and again.wanted()


def test_the_state_leaves_the_pc_s_business_out():
    out = for_phone({"settings": {"gains": {}, "port": 1, "discord": {"token": "secret", "channel_id": 5}, "launcher": {}}, "launcher": {"goxlr_path": "C:/"}, "goxlr": {"serial": "S1", "connected": True}})
    assert out == {"settings": {"gains": {}, "discord": {"token": "***"}}, "goxlr": {"connected": True}}


@pytest.mark.skipif(BROWSER is None, reason="no Chromium browser installed")
def test_a_phone_in_a_real_browser(app, cdp):  # noqa: F811
    import websockets
    url = qr(app)

    async def go():
        async with websockets.connect(cdp.url, max_size=None) as ws:
            js = lambda e: cdp._call(ws, "Runtime.evaluate", expression=e, returnByValue=True, awaitPromise=True)

            async def until(e):
                end = time.time() + 10
                while time.time() < end:
                    v = (await js(e))["result"].get("value")
                    if v:
                        return v
                    await asyncio.sleep(0.1)
                raise AssertionError(e)
            await cdp._call(ws, "Page.navigate", url=f"http://127.0.0.1:{app.port + 1}/#p=" + url.split("#p=")[1])
            code = await until("document.querySelector('.pair-code')?.textContent")
            assert (await js("location.hash"))["result"]["value"] == ""
            assert (await asyncio.to_thread(pc, app, "/api/phones/pair/code", {"code": code, "name": "Browser"}))["ok"]
            await until("state.wsOk && !!state.engine && !document.querySelector('#pairing')")
            assert await until("state.presets.length") > 10
            await js("api('/api/morph', 'POST', { on: true })")
            assert await until("state.engine.morph")
            await js("api('/api/morph', 'POST', { on: false })")
            assert (await js("appShown('session') || !!document.querySelector('.item-actions')?.offsetParent"))["result"]["value"] is False
            pid = (await asyncio.to_thread(pc, app, "/api/phones"))["phones"][0]["id"]
            await asyncio.to_thread(pc, app, f"/api/phones/{pid}", {"blocked": True}, "PUT")
            await until("!state.wsOk")
            await asyncio.to_thread(pc, app, f"/api/phones/{pid}", None, "DELETE")
            await cdp._call(ws, "Page.navigate", url="about:blank")
    asyncio.run(go())
