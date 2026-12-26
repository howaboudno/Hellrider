"""app/guard.py: nobody gets in without a key, and no website gets in at all.
Against a real Hellrider, and with a real browser on a hostile page."""

import asyncio
import http.client
import io
import json
import os
import socket
import sys
import time
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from conftest import spawn_app  # noqa: E402

from app import dpapi  # noqa: E402

EVIL = "https://evil.example"


@pytest.fixture(scope="module")
def app():
    a = spawn_app()
    a.keys = json.loads((a.data / "keys.json").read_text())
    yield a
    a.stop()


def ask(app, method, path, body=None, host=None, **headers):
    """Bare: no key unless a test gives one."""
    c = http.client.HTTPConnection("127.0.0.1", app.port, timeout=10)
    c.request(method, path, body, {"Host": host or f"127.0.0.1:{app.port}", **{k.replace("_", "-"): v for k, v in headers.items()}})
    r = c.getresponse()
    data = r.read()
    c.close()
    return r.status, dict((k.lower(), v) for k, v in r.getheaders()), data


def cookie(app):
    return "hellrider=" + app.keys["ui"]


def ticket(app, page=""):
    st, _, b = ask(app, "POST", "/api/ticket", json.dumps({"page": page}), X_Hellrider_Key=app.keys["local"])
    assert st == 200, b
    return json.loads(b)["url"]


def own(app):
    return f"http://127.0.0.1:{app.port}"


# ---------------------------------------------------------------- without a key

def routes():
    """Every route there is, so that a new one is tested without being listed here."""
    from types import SimpleNamespace
    from app import api
    guard = api.create_app(SimpleNamespace(settings={"gains": {}}, music=SimpleNamespace(cfg={})), {})
    for r in guard.app.routes:
        for m in getattr(r, "methods", None) or ():
            yield m, r.path.replace("{", "").replace("}", "")
    yield "GET", "/static/app.js"


def test_every_route_is_closed_without_a_key(app):
    n = 0
    for method, path in routes():
        if path == "/api/app/version":
            continue
        st = ask(app, method, path)[0]
        assert st == 403, f"{method} {path} answered {st}"
        n += 1
    assert n > 100


def test_the_version_is_open_and_says_nothing_else(app):
    st, _, b = ask(app, "GET", "/api/app/version")
    assert st == 200 and set(json.loads(b)) == {"app", "version", "build", "channel"}
    assert ask(app, "GET", "/api/app/version", Origin=EVIL)[0] == 403


def test_a_wrong_key_is_no_key(app):
    for h in ({"X_Hellrider_Key": "x"}, {"X_Hellrider_Key": app.keys["deck"]}, {"Cookie": "hellrider=x"}, {"Cookie": "hellrider="}):
        assert ask(app, "GET", "/api/state", **h)[0] == 403
    assert ask(app, "GET", "/api/state?k=x")[0] == 403 and ask(app, "GET", "/api/state?k=")[0] == 403


def test_it_listens_on_this_pc_only(app):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))                 # sends nothing; says which address this PC has
        ip = s.getsockname()[0]
    except OSError:
        pytest.skip("no network")
    finally:
        s.close()
    if ip.startswith("127."):
        pytest.skip("no network")
    with pytest.raises(OSError):
        socket.create_connection((ip, app.port), timeout=2)


# ---------------------------------------------------------------- the window

def test_a_ticket_works_once(app):
    way = ticket(app)
    st, h, _ = ask(app, "GET", way)
    assert st == 303 and h["location"] == "/"
    assert "HttpOnly" in h["set-cookie"] and "SameSite=Strict" in h["set-cookie"] and cookie(app) in h["set-cookie"]
    assert ask(app, "GET", way)[0] == 403
    assert ask(app, "GET", way, Cookie=cookie(app))[0] == 303        # the window's own reload
    assert ask(app, "GET", "/enter")[0] == 403 and ask(app, "GET", "/enter?t=x")[0] == 403
    assert ask(app, "GET", "/", Cookie=cookie(app))[0] == 200


def test_a_ticket_runs_out(tmp_path, monkeypatch):
    from app import guard
    k = guard.Keys(tmp_path)
    monkeypatch.setattr(guard, "TICKET_S", -1.0)
    assert not k.redeem(k.ticket())
    monkeypatch.setattr(guard, "TICKET_S", 600.0)
    a = k.ticket()
    for _ in range(100):
        k.ticket()
    assert len(k._tickets) <= guard.TICKETS and not k.redeem(a)      # no heap of them


def test_the_window_can_do_everything(app):
    c = {"Cookie": cookie(app), "Content_Type": "application/json"}
    assert ask(app, "GET", "/api/settings", **c)[0] == 200
    assert ask(app, "POST", "/api/bypass", "{}", Origin=own(app), **c)[0] == 200
    assert ask(app, "GET", "/trigger/bypass", Sec_Fetch_Site="same-origin", **c)[0] == 200


def test_the_cookie_alone_moves_nothing(app):
    """What a website could make the browser send, if it could send the cookie."""
    c = {"Cookie": cookie(app)}
    run = json.dumps({"name": "start", "text": "preview on"})
    for h in ({"Origin": EVIL}, {"Origin": "null"}, {"Sec_Fetch_Site": "cross-site"}, {"Sec_Fetch_Site": "same-site"},
              {"Origin": f"http://127.0.0.1:{app.port + 1}"}, {}):
        assert ask(app, "POST", "/api/routines/run", run, Content_Type="text/plain", **c, **h)[0] == 403, h
        assert ask(app, "GET", "/trigger/preview/on", **c, **h)[0] == 403, h
    assert ask(app, "GET", "/api/settings", Origin=EVIL, **c)[0] == 403
    assert ask(app, "GET", "/api/state", Origin=EVIL, X_Hellrider_Key=app.keys["local"])[0] == 403


@pytest.mark.parametrize("host", ["evil.example", "evil.example:{p}", "127.0.0.1.evil.example:{p}", "127.0.0.1", "127.0.0.1:1", "0.0.0.0:{p}"])
def test_another_address_is_refused(app, host):
    """DNS rebinding: the attacker's name, pointing at this PC."""
    assert ask(app, "GET", "/api/state", host=host.format(p=app.port), X_Hellrider_Key=app.keys["local"])[0] == 421


def test_a_page_for_the_browser_opens_once(app):
    way = ticket(app, "/logs/hellrider.log")
    assert way.startswith("/once?")
    assert ask(app, "GET", way.replace("hellrider.log", "session.log"))[0] == 403
    st, h, b = ask(app, "GET", way)
    assert st == 200 and b"Hellrider" in b and "set-cookie" not in h
    assert ask(app, "GET", way)[0] == 403
    k = {"X_Hellrider_Key": app.keys["local"]}
    assert ask(app, "POST", "/api/ticket", '{"page": "/api/backup"}', **k)[0] == 404
    assert ask(app, "POST", "/api/ticket", '{"page": ""}', Cookie=cookie(app), Origin=own(app))[0] == 404


# ---------------------------------------------------------------- the deck

def test_what_the_deck_may(app):
    k = "k=" + app.keys["deck"]
    for path in ("/api/presets", "/api/sounds", "/api/scenes", "/api/music/playlists", "/trigger/sounds/stop-all", "/trigger/state"):
        for origin in ({}, {"Origin": "null"}, {"Origin": "file://"}):
            st, h, _ = ask(app, "GET", f"{path}?{k}", **origin)
            assert st == 200 and h["access-control-allow-origin"] == "*", path
    for method, path in (("GET", "/api/settings"), ("GET", "/api/backup"), ("GET", "/api/routines"), ("GET", "/logs/hellrider.log"),
                         ("GET", "/api/trigger-map"), ("GET", "/"), ("GET", "/enter"), ("POST", "/api/presets"), ("PUT", "/api/routines"),
                         ("POST", "/api/ticket"), ("GET", "/once"), ("GET", "/api/presets/../settings"), ("GET", "/api/sounds/x")):
        assert ask(app, method, f"{path}?{k}", "{}" if method != "GET" else None)[0] == 403, (method, path)


def test_the_button_links_work_as_they_are(app):
    b = ask(app, "GET", "/api/trigger-map", X_Hellrider_Key=app.keys["local"])[2].decode()
    links = [x.strip() for x in b.splitlines() if x.strip().startswith("http")]
    assert len(links) > 20 and all(x.startswith(own(app) + "/trigger/") and "k=" + app.keys["deck"] in x for x in links)
    assert ask(app, "GET", next(x for x in links if "/trigger/preset/" in x)[len(own(app)):])[0] == 200


# ---------------------------------------------------------------- the live connection

def ws(app, path="/ws", **headers):
    import websockets

    async def go():
        async with websockets.connect(f"ws://127.0.0.1:{app.port}{path}", additional_headers=headers, proxy=None, max_size=None) as s:
            return json.loads(await s.recv())["t"]
    try:
        return asyncio.run(go())
    except websockets.exceptions.InvalidStatus as e:
        return e.response.status_code


def test_the_live_connection(app):
    c = {"Cookie": cookie(app)}
    assert ws(app) == 403 and ws(app, **c) == 403 and ws(app, **c, Origin=EVIL) == 403
    assert ws(app, "/ws?k=x", Origin="null") == 403
    assert ws(app, **c, Origin=own(app)) == "state" == ws(app, "/ws?k=" + app.keys["deck"], Origin="file://")


# ---------------------------------------------------------------- what every answer carries, and sizes

def test_headers_on_every_answer(app):
    k = {"X_Hellrider_Key": app.keys["local"]}
    for st, h, _ in (ask(app, "GET", "/", **k), ask(app, "GET", "/api/state"), ask(app, "GET", "/nope", **k), ask(app, "GET", "/static/app.js", **k)):
        assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "DENY" and h["referrer-policy"] == "no-referrer"
        assert "script-src 'self';" in h["content-security-policy"] and "frame-ancestors 'none'" in h["content-security-policy"]
        assert "access-control-allow-origin" not in h and "server" not in h and h["cache-control"] in ("no-store", "no-cache")


def test_too_large_and_unreadable(app):
    k = {"X_Hellrider_Key": app.keys["local"], "Content_Type": "application/json"}
    assert ask(app, "PUT", "/api/settings", b" " * (1024 * 1024 + 1), **k)[0] == 413
    assert ask(app, "PUT", "/api/settings", iter([b"{}"]), **k)[0] == 411
    st, _, b = ask(app, "PUT", "/api/settings", "{nope", **k)
    assert st == 400 and b"JSON" in b
    st, _, b = ask(app, "PUT", "/api/settings", '{"gains": 5}', **k)
    assert st == 500 and b"Traceback" not in b and b"int" not in b


# ---------------------------------------------------------------- backup and restore

def test_no_secret_leaves_in_a_backup_and_none_is_lost(app):
    k = {"X_Hellrider_Key": app.keys["local"]}
    token = "a-secret-bot-token-for-this-test"
    assert ask(app, "PUT", "/api/settings", json.dumps({"discord": {"token": token, "enabled": False}}), Content_Type="application/json", **k)[0] == 200
    stored = json.loads((app.data / "settings.json").read_text())["discord"]["token"]
    assert stored.startswith("dpapi:") and token not in stored if os.name == "nt" else stored == token
    ask(app, "POST", "/api/scenes", '{"name": "x"}', Content_Type="application/json", **k)
    assert ask(app, "PUT", "/api/presets/goblin", '{"intensity": 0.5, "save": true}', Content_Type="application/json", **k)[0] == 200
    b = ask(app, "GET", "/api/backup", **k)[2]
    z = zipfile.ZipFile(io.BytesIO(b))
    assert "keys.json" not in z.namelist() and "settings.json" in z.namelist()
    everything = b"".join(z.read(n) for n in z.namelist())
    assert token.encode() not in everything and not any(v.encode() in everything for v in app.keys.values())
    for path in ("/api/settings", "/api/state", "/logs/hellrider.log"):
        assert token.encode() not in ask(app, "GET", path, **k)[2], path

    def restore(files):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as w:
            for n, v in files.items():
                w.writestr(n, v)
        body = b'--x\r\nContent-Disposition: form-data; name="file"; filename="b.zip"\r\n\r\n' + buf.getvalue() + b"\r\n--x--\r\n"
        st, _, r = ask(app, "POST", "/api/restore", body, Content_Type="multipart/form-data; boundary=x", **k)
        return st, json.loads(r)

    before = (app.data / "keys.json").read_text()
    evil = {"presets_user.json": "[]", "keys.json": '{"ui": "mine"}', "../out.txt": "x", "sounds/../../out.txt": "x", "sounds/C:x": "x",
            "settings.json": json.dumps({"launcher": {"goxlr_path": "C:\\evil.exe"}, "discord": {"token": "theirs"}})}
    if "presets_user.json" in z.namelist():
        evil["presets_user.json"] = z.read("presets_user.json").decode()
    st, r = restore(evil)
    assert st == 200 and r["files"] == 2, r
    assert (app.data / "keys.json").read_text() == before and not list(app.data.parent.glob("out.txt"))
    s = json.loads((app.data / "settings.json").read_text())
    assert dpapi.unseal(s["discord"]["token"]) == token and s["launcher"]["goxlr_path"] is None
    assert restore({"presets_user.json": "{", "scenes.json": "[]"})[0] == 400
    assert restore({"hello.txt": "x"})[0] == 400
    big = io.BytesIO()                                              # 65 MB of nothing, packed small
    with zipfile.ZipFile(big, "w", zipfile.ZIP_DEFLATED) as w:
        w.writestr("sounds.json", b" " * (65 * 1024 * 1024))
    body = b'--x\r\nContent-Disposition: form-data; name="file"; filename="b.zip"\r\n\r\n' + big.getvalue() + b"\r\n--x--\r\n"
    assert ask(app, "POST", "/api/restore", body, Content_Type="multipart/form-data; boundary=x", **k)[0] == 400


def test_a_backup_brings_no_commands_along(app):
    from app import routines
    text = '# x\nbot join\nRUN "calc"\n  open "C:\\evil.exe"\nopen https://example.com/a#b\nopen file://server/x\nopen\nvoice dry\n'
    got, n = routines.without_commands(text)
    assert n == 1 and "# no longer possible: RUN" in got and not any(p[0].lower() == "run" for p in routines.parse(got))
    assert routines.without_commands(got) == (got, 0)
    with pytest.raises(RuntimeError):                                # and what it opens has to be approved here (test_routines.py)
        routines.Runner(None)._do(["open", "C:\\evil.exe"])
    k = {"X_Hellrider_Key": app.keys["local"]}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as w:
        w.writestr("presets_user.json", "{}")
        w.writestr("routines.json", json.dumps({"start": 'run "calc"\nvoice dry', "end": 5}))
    body = b'--x\r\nContent-Disposition: form-data; name="file"; filename="b.zip"\r\n\r\n' + buf.getvalue() + b"\r\n--x--\r\n"
    st, _, b = ask(app, "POST", "/api/restore", body, Content_Type="multipart/form-data; boundary=x", **k)
    assert st == 200 and json.loads(b)["switched_off"] == 1
    now = json.loads(ask(app, "GET", "/api/routines", **k)[2])       # at once, not after a restart
    assert routines.parse(now["start"]) == [["voice", "dry"]] and "calc" in now["start"]


def test_clips_that_are_not_what_they_say(app):
    import numpy as np
    import soundfile as sf
    long = io.BytesIO()
    sf.write(long, np.zeros((48000 * 600, 1), "float32"), 48000, format="FLAC")

    def send(name, data):
        body = f'--x\r\nContent-Disposition: form-data; name="files"; filename="{name}"\r\n\r\n'.encode() + data + b"\r\n--x--\r\n"
        return json.loads(ask(app, "POST", "/api/sounds", body, Content_Type="multipart/form-data; boundary=x", X_Hellrider_Key=app.keys["local"])[2])
    assert "60 s" in send("long.flac", long.getvalue())["errors"][0]["error"]
    for name in ("page.wav", "../../page.wav", "page.jpg"):
        r = send(name, b"<script>alert(1)</script>")
        assert not r["imported"] and "orig" not in r["errors"][0]["error"], r
    assert not list((app.data / "sounds" / "orig").glob("*"))


def test_rubbish_tells_nothing_and_breaks_nothing(app):
    """With the key: every route, with bodies no page of Hellrider's sends."""
    import re
    k = {"X_Hellrider_Key": app.keys["local"]}
    inside = re.compile(rb"Traceback|\.py\b|site-packages|starlette|pydantic|fastapi|object at 0x|NoneType|int_parsing|" + re.escape(app.data.name.encode()))
    skip = ("restart", "new-keys", "close-firewall", "/api/app/show", "/api/update/", "/api/deck/install", "/logs/", "/api/logs", "/api/backup", "/static")
    odd = ["{", "[]", "null", '{"on":{"a":1},"name":[1],"from":{},"volume":"x","pid":"x","id":"\'","delta":"x","ids":5,"op":"next","text":5}', "[" * 5000]
    for method, path in routes():
        if any(x in path for x in skip):
            continue
        for body in odd if method in ("POST", "PUT") else [None]:
            try:
                st, _, b = ask(app, method, path, body, **k)
            except TimeoutError:
                log = b"".join(f.read_bytes() for f in (app.data / "logs").glob("hellrider.log")).decode("utf-8", "replace")
                raise AssertionError(f"no answer within 10 s: {method} {path} {body and body[:80]}\n{log[-3000:]}") from None
            assert not inside.search(b), (method, path, body, b[:300])
    for q in ("to=nan", "to=inf", "delta=-inf", "to=1e999", "to=x"):
        assert ask(app, "GET", "/trigger/volume/monitor_voice?" + q, **k)[0] == 400, q
    for path in ("/.env", "/.git/config", "/data/keys.json", "/docs", "/redoc", "/openapi.json", "/static/", "/static/app.js.map",
                 "/static/..%2f..%2fdata%2fkeys.json", "/static/%2e%2e/app/guard.py"):
        assert ask(app, "GET", path, **k)[0] == 404, path
    assert ask(app, "GET", "/api/state", **k)[0] == 200
    logs = b"".join(f.read_bytes() for f in (app.data / "logs").glob("*"))
    assert logs and not any(v.encode() in logs for v in app.keys.values())


# ---------------------------------------------------------------- a hostile page in a real browser

@pytest.mark.parametrize("name", ["127.0.0.1", "localhost"])
def test_a_hostile_website_gets_nowhere(app, name):
    """tests/attack.html, from another port of this PC and from another site; the
    browser is signed in to Hellrider, as the one that stands in for the window is."""
    import functools
    import http.server
    import shutil
    import tempfile
    import threading
    from test_ui import BROWSER, CDP
    from conftest import free_port, wait_port, way_in
    if BROWSER is None:
        pytest.skip("no Chromium browser installed")
    import subprocess
    import urllib.request
    k = {"X_Hellrider_Key": app.keys["local"]}
    ask(app, "GET", "/trigger/morph/off", **k)
    web = http.server.ThreadingHTTPServer((name, 0), functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(Path(__file__).parent)))
    threading.Thread(target=web.serve_forever, daemon=True).start()
    port, prof = free_port(), tempfile.mkdtemp(prefix="hellrider-evil-")
    p = subprocess.Popen([BROWSER, "--headless=new", "--disable-gpu", "--no-first-run", "--disable-features=LocalNetworkAccessChecks",
                          f"--remote-debugging-port={port}", f"--user-data-dir={prof}", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        assert wait_port(port, 20)
        page = next(t for t in json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json").read()) if t["type"] == "page")
        cdp = CDP(page["webSocketDebuggerUrl"])
        assert cdp.run(app.url + "/", "fetch('/api/settings').then(r => r.status)") == 200        # the browser has the key
        url = f"http://{name}:{web.server_port}/attack.html?port={app.port}&go"
        cdp.inside.add(url)
        out = cdp.run(url, """new Promise(async done => { while (document.body.dataset.holes === undefined) await wait(100);
            done([...document.querySelectorAll('#out tr')].map(r => r.innerText)); })""")
        assert len(out) == 12 and not any("IT WORKED" in x for x in out), out
        assert json.loads(ask(app, "GET", "/api/state", **k)[2])["morph"] is False
    finally:
        web.shutdown(); p.kill(); p.wait(5)
        shutil.rmtree(prof, ignore_errors=True)


# ---------------------------------------------------------------- new keys (last: it shuts this test out)

def test_new_keys_shut_the_old_ones_out(app):
    old = dict(app.keys)
    st, h, _ = ask(app, "POST", "/api/security/new-keys", Cookie=cookie(app), Origin=own(app))
    assert st == 200
    app.keys = json.loads((app.data / "keys.json").read_text())
    assert not set(old.values()) & set(app.keys.values()) and cookie(app) in h["set-cookie"]
    time.sleep(0.2)
    assert ask(app, "GET", "/api/state", Cookie="hellrider=" + old["ui"])[0] == 403
    assert ask(app, "GET", "/api/state", X_Hellrider_Key=old["local"])[0] == 403
    assert ask(app, "GET", "/trigger/bypass?k=" + old["deck"])[0] == 403
    assert ask(app, "GET", "/api/state", Cookie=cookie(app))[0] == 200


# ---------------------------------------------------------------- the parts beside it

def test_the_deck_gets_its_key(tmp_path, monkeypatch):
    from app import deckplugin
    f = tmp_path / "ulanzi" / "UlanziDeck" / "Plugins" / deckplugin.NAME / "plugin"
    monkeypatch.setenv("APPDATA", str(tmp_path))
    deckplugin.give_key("nobody", 8787)                             # no plugin: nothing happens
    f.mkdir(parents=True)
    deckplugin.give_key("one", 8787); deckplugin.give_key("two", 8788)
    assert (f / "key.js").read_text().startswith("window.HELLRIDER_KEYS = {")
    assert deckplugin.has_key("one") and deckplugin.has_key("two")
    deckplugin.give_key("three", 8787)
    assert not deckplugin.has_key("one") and deckplugin.has_key("two") and deckplugin.has_key("three")


def test_the_old_google_key_is_handed_back(tmp_path, monkeypatch):
    from app import oldgoogle
    sent = []

    class Done:
        def close(self):
            pass
    monkeypatch.setattr(oldgoogle.urllib.request, "urlopen", lambda r, timeout, context=None: sent.append(r.data) or Done())
    f = tmp_path / "google.json"
    f.write_text('{"refresh_token": "abc"}')
    assert oldgoogle.clean_up(tmp_path, revoke=False) and not sent and not f.exists()     # a test version's copy
    f.write_text('{"refresh_token": "abc"}')

    def offline(r, timeout, context=None):
        raise OSError("no internet")
    good = oldgoogle.urllib.request.urlopen
    monkeypatch.setattr(oldgoogle.urllib.request, "urlopen", offline)
    assert not oldgoogle.clean_up(tmp_path) and f.exists()                                # tried again later
    monkeypatch.setattr(oldgoogle.urllib.request, "urlopen", good)
    assert oldgoogle.clean_up(tmp_path) and sent == [b"token=abc"] and not f.exists()


def test_an_update_from_elsewhere_is_refused(monkeypatch):
    from app import updater

    class R:
        def __init__(self, url): self.url = url
        def geturl(self): return self.url
        def close(self): pass
    for url, ok in (("https://objects.githubusercontent.com/x", True), ("https://github.com/x", True), ("http://github.com/x", False),
                    ("https://evilgithub.com/x", False), ("https://github.com.evil.example/x", False)):
        monkeypatch.setattr(updater.urllib.request, "urlopen", lambda r, timeout, context=None, u=url: R(u))
        if ok:
            updater._open("https://api.github.com/x")
        else:
            with pytest.raises(updater.UpdateError):
                updater._open("https://api.github.com/x")
