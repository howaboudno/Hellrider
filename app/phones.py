"""Phones on the home network that may use Hellrider, and the door they come through.

Hellrider itself keeps answering this PC only (app/guard.py). While there is a
phone to let in, a second address listens on the home network, with rules of its own:

  pairing   Settings shows a QR code that works once, for two minutes. It carries a
            random secret behind the # of the address, which goes from the screen to
            the camera and never over the network. The phone then shows six digits,
            and only typing those on the PC lets it in, so a photo of the QR code
            is no use to anybody else.
  the key   is worked out from that secret on both sides and never sent either. The
            phone signs everything it asks with it, numbered, so what somebody on
            the network reads cannot be used to ask anything, nor be sent again.
  the list  of phones is in Settings: block or remove one and it is out at once.

What a phone may ask is a list (ALLOWED); settings, logs, backups, keys, routines
and the other phones are not on it, and what it is told about those is cut out.
The connection is not encrypted: who is on the same network can read along with
what the phone shows, and one who can change what passes through is not stopped.
"""

import asyncio
import hashlib
import hmac
import ipaddress
import json
import logging
import os
import re
import secrets
import socket
import threading
import time
import urllib.parse
from pathlib import Path

from . import dpapi, storage
from .guard import CSP, HEADERS

log = logging.getLogger("phones")

FILE = "phones.json"
SIGNED = "x-hellrider-phone"
SCAN_S, CODE_S = 120.0, 180.0
TRIES = 5
PHONES = 20
SESSIONS = 8                    # windows open at once on one phone
WINDOW = 256                    # requests may overtake each other by this much
BODY = 64 * 1024

ALLOWED = [(m, re.compile(p)) for m, p in (
    ("GET", r"/api/(presets|sounds|scenes|music|mixer)|/api/music/(search|home|recent|playlists|open|about)|/api/goxlr/(ui|panel|mic-level)"),
    ("POST", r"/api/(bypass|morph|preview)|/api/preset/[^/]+/(activate|deactivate)|/api/sound/[^/]+/(play|stop)|/api/voice/[^/]+/stop"),
    ("POST", r"/api/sounds/stop-all|/api/scene/[^/]+/trigger|/api/discord/(join|leave)|/api/goxlr/do"),
    ("POST", r"/api/music/(cmd|play|play-item|queue|like|liked|playlist-add)|/api/music/playlists/(refresh|follow|unfollow|pin)"),
    ("PUT", r"/api/voice/[^/]+|/api/output|/api/goxlr/level|/api/mixer/(session|app|group|device|rule)"),
    ("GET", r"/trigger/bot/(toggle|join|leave|on|off)"),
    ("WS", r"/ws"),
)]
OPEN = re.compile(r"/static/[\w.-]+")            # the page itself, which is public on GitHub
STATE_SETTINGS = ("gains", "music", "morph_ms", "crossfade_ms", "preview_mode", "deck")


def _mac(key: bytes, *words: str) -> str:
    return hmac.new(key, "|".join(words).encode(), hashlib.sha256).hexdigest()


def _same(a, b) -> bool:
    return isinstance(a, str) and hmac.compare_digest(a.encode("utf-8", "replace"), b.encode())


def code_of(secret: bytes, nonce: str) -> str:
    return f"{int(_mac(secret, 'code', nonce)[:12], 16) % 1_000_000:06d}"


def for_phone(state: dict) -> dict:
    """The live state without what is the PC's business."""
    out = {k: v for k, v in state.items() if k not in ("launcher", "update", "routine", "recovered_files")}
    out["settings"] = {k: v for k, v in (state.get("settings") or {}).items() if k in STATE_SETTINGS}
    out["settings"]["discord"] = {"token": "***" if ((state.get("settings") or {}).get("discord") or {}).get("token") else None}
    if isinstance(out.get("goxlr"), dict):
        out["goxlr"] = {k: v for k, v in out["goxlr"].items() if k != "serial"}
    return out


def address() -> str | None:
    """This PC on the home network."""
    found = []
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))              # sends nothing; says which address would be used
        found.append(s.getsockname()[0])
    except OSError:
        pass
    finally:
        s.close()
    try:
        import psutil
        up = {n for n, st in psutil.net_if_stats().items() if st.isup}
        found += [a.address for n, rows in psutil.net_if_addrs().items() if n in up for a in rows if a.family == socket.AF_INET]
    except Exception as e:
        log.info("network cards: %s", e)
    return next((a for a in found if _home(a) and not a.startswith(("127.", "169.254."))), None)


def _home(ip: str) -> bool:
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return a.is_private or a.is_loopback


def qr(text: str) -> str:
    """The QR code as an <svg> path on a grid of its own size."""
    import qrcode
    q = qrcode.QRCode(border=0, error_correction=qrcode.constants.ERROR_CORRECT_L)
    q.add_data(text)
    q.make(fit=True)
    rows = q.get_matrix()
    d = "".join(f"M{x} {y}h1v1h-1z" for y, row in enumerate(rows) for x, on in enumerate(row) if on)
    return f'<svg viewBox="-3 -3 {len(rows) + 6} {len(rows) + 6}" role="img" aria-label="QR code"><path fill="#fff" d="M-3-3h{len(rows) + 6}v{len(rows) + 6}h-{len(rows) + 6}z"/><path fill="#000" d="{d}"/></svg>'


class Phones:
    def __init__(self, folder: Path, port: int):
        self.path, self.port = Path(folder) / FILE, port
        self.app = None                          # what a phone that is let in talks to
        self.loop: asyncio.AbstractEventLoop | None = None
        self.on_added = lambda name: None
        self.error = ""
        self._lock = threading.RLock()
        self._pair: dict | None = None
        self._sessions: dict[str, dict] = {}
        self._hellos: list[str] = []
        self._live: dict[str, set] = {}          # phone -> the connections it has open
        self._server = None
        self._said: dict[str, float] = {}
        d = storage.load_json(self.path, {})
        rows = d.get("phones") if isinstance(d, dict) else None
        self.phones: dict[str, dict] = {}
        for p in rows if isinstance(rows, list) else []:
            key = dpapi.unseal(p.get("key") or "") if isinstance(p, dict) else None
            if key and isinstance(p.get("id"), str):
                self.phones[p["id"]] = {"name": str(p.get("name") or "Phone")[:40], "key": key, "added": float(p.get("added") or 0),
                                        "seen": float(p.get("seen") or 0), "blocked": bool(p.get("blocked"))}

    def _save(self) -> None:
        storage.atomic_write_json(self.path, {"phones": [{"id": i, **p, "key": dpapi.seal(p["key"])} for i, p in self.phones.items()]})
        if os.name != "nt":
            os.chmod(self.path, 0o600)

    # ------------------------------------------------------------ for the PC

    def snapshot(self) -> dict:
        with self._lock:
            p = self._pairing()
            pair = {k: p[k] for k in ("state", "name", "svg", "url", "why")} | {"left": max(0, round(p["until"] - time.monotonic()))} if p else None
            return {"open": self._server is not None, "address": address(), "port": self.port, "error": self.error, "pairing": pair,
                    "phones": [{"id": i, "name": x["name"], "added": x["added"], "seen": x["seen"], "blocked": x["blocked"],
                                "here": bool(self._live.get(i))} for i, x in self.phones.items()]}

    def _pairing(self) -> dict | None:
        p = self._pair
        if p and p["state"] in ("scan", "code") and time.monotonic() > p["until"]:
            p.update(state="over", why="The time is up", secret=b"", svg="", url="")
        return p

    def start(self) -> str | None:
        """A QR code to scan. An error, or None."""
        ip = address()
        if ip is None:
            return "This PC is not on a home network"
        with self._lock:
            if len(self.phones) >= PHONES:
                return "There are too many phones on the list; remove one first"
            secret = secrets.token_bytes(20)
            url = f"http://{ip}:{self.port}/#p={secret.hex()}"
            self._pair = {"state": "scan", "secret": secret, "until": time.monotonic() + SCAN_S, "url": url, "svg": qr(url), "name": "", "why": "", "tries": 0}
        self.settle()
        return self.error or None

    def cancel(self) -> None:
        with self._lock:
            self._pair = None
        self.settle()

    def confirm(self, code: str, name: str) -> str | None:
        """The digits on the phone, typed on the PC. An error, or None."""
        with self._lock:
            p = self._pairing()
            if not p or p["state"] != "code":
                return "There is no phone waiting. Show a new QR code"
            if not _same(re.sub(r"\D", "", str(code)), p["code"]):
                p["tries"] += 1
                if p["tries"] >= TRIES:
                    p.update(state="over", why="Five wrong codes", secret=b"", svg="", url="")
                    log.warning("a phone was turned away: five wrong codes")
                    return "Five wrong codes. Show a new QR code"
                return "That is not the code on the phone"
            now = time.time()
            name = (str(name or "").strip() or p["name"])[:40]
            self.phones[p["id"]] = {"name": name, "key": _mac(p["secret"], "key", p["nonce"]), "added": now, "seen": now, "blocked": False}
            self._save()
            p.update(state="done", name=name, secret=b"", svg="", url="")
        log.info("a phone was added: %s", name)
        self.settle()
        try:
            self.on_added(name)
        except Exception as e:
            log.warning("could not tell of the new phone: %s", e)
        return None

    def change(self, pid: str, name=None, blocked=None) -> bool:
        with self._lock:
            x = self.phones.get(pid)
            if x is None:
                return False
            if isinstance(name, str) and name.strip():
                x["name"] = name.strip()[:40]
            if blocked is not None:
                x["blocked"] = bool(blocked)
                log.info("phone %s: %s", "blocked" if x["blocked"] else "let in again", x["name"])
            self._save()
        if blocked:
            self._out(pid)
        self.settle()
        return True

    def remove(self, pid: str) -> bool:
        with self._lock:
            x = self.phones.pop(pid, None)
            if x is None:
                return False
            self._save()
        log.info("phone removed: %s", x["name"])
        self._out(pid)
        self.settle()
        return True

    def _out(self, pid: str) -> None:
        with self._lock:
            self._sessions = {s: v for s, v in self._sessions.items() if v["phone"] != pid}
            live = list(self._live.get(pid, ()))
        for stop in live:
            if self.loop is not None:
                self.loop.call_soon_threadsafe(stop.set)

    # ------------------------------------------------------------ listening

    def wanted(self) -> bool:
        with self._lock:
            p = self._pairing()
            return any(not x["blocked"] for x in self.phones.values()) or bool(p and p["state"] in ("scan", "code"))

    def settle(self) -> None:
        """Listens on the home network only while there is a phone to let in. From any thread but the server's."""
        if self.loop is None:
            return
        try:
            asyncio.run_coroutine_threadsafe(self._settle(), self.loop).result(10)
        except Exception as e:
            log.warning("the address for phones: %s", e)

    async def _settle(self) -> None:
        if self.wanted() and self._server is None:
            import uvicorn
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE if os.name == "nt" else socket.SO_REUSEADDR, 1)
            try:
                s.bind(("0.0.0.0", self.port))
            except OSError as e:
                s.close()
                self.error = f"Another program uses port {self.port}, which the phone needs"
                log.warning("%s: %s", self.error, e)
                return
            self.error = ""
            self._server = uvicorn.Server(uvicorn.Config(
                self.door, interface="asgi3", log_level="warning", log_config=None, lifespan="off", proxy_headers=False, server_header=False,
                ws_ping_interval=20, ws_ping_timeout=20, ws_max_size=4096, limit_concurrency=100, timeout_keep_alive=20))
            self._task = asyncio.create_task(self._server.serve(sockets=[s]))
            log.info("listening for phones on port %d", self.port)
        elif not self.wanted() and self._server is not None:
            server, self._server = self._server, None
            server.should_exit = server.force_exit = True
            await asyncio.wait([self._task], timeout=5)
            log.info("no longer listening for phones")

    async def opened(self, app) -> None:
        """Hellrider's server has started."""
        self.app, self.loop = app, asyncio.get_running_loop()
        await self._settle()
        self._watch = asyncio.create_task(self._tidy())

    async def _tidy(self) -> None:
        while True:                              # a QR code nobody scanned closes the address again
            await asyncio.sleep(5)
            await self._settle()

    # ------------------------------------------------------------ the door

    def _claim(self, d: dict) -> tuple[int, dict]:
        nonce, name = str(d.get("nonce") or ""), str(d.get("name") or "")[:40]
        with self._lock:
            p = self._pairing()
            if not p or p["state"] != "scan":
                return 409, {"error": "This QR code has been used or is too old. Show a new one on the PC."}
            if not re.fullmatch(r"[0-9a-f]{32}", nonce) or not _same(d.get("mac"), _mac(p["secret"], "pair", nonce, name)):
                return 403, {"error": "This QR code is not the one on the PC. Show a new one."}
            p.update(state="code", id=secrets.token_hex(8), nonce=nonce, name=name or "Phone", code=code_of(p["secret"], nonce),
                     until=time.monotonic() + CODE_S, svg="", url="")
            return 200, {"ok": True, "id": p["id"]}

    def _hello(self, d: dict) -> tuple[int, dict]:
        pid, r = str(d.get("id") or ""), str(d.get("r") or "")
        with self._lock:
            p, x = self._pairing(), self.phones.get(pid)
            if x is None:
                waiting = p is not None and p["state"] == "code" and p.get("id") == pid
                return (202, {"wait": True}) if waiting else (403, {"gone": True})
            key = x["key"].encode()
            if not re.fullmatch(r"[0-9a-f]{32}", r) or r in self._hellos or not _same(d.get("mac"), _mac(key, "hello", pid, r)):
                return 403, {"gone": False}
            if x["blocked"]:
                return 403, {"blocked": True}
            self._hellos = [*self._hellos[-499:], r]
            mine = [s for s, v in self._sessions.items() if v["phone"] == pid]
            for s in mine[:max(0, len(mine) - SESSIONS + 1)]:
                del self._sessions[s]
            sid = secrets.token_hex(16)
            self._sessions[sid] = {"phone": pid, "top": 0, "had": set()}
            if time.time() - x["seen"] > 60:
                x["seen"] = time.time()
                self._save()
            return 200, {"sid": sid, "name": x["name"], "mac": _mac(key, "server", r, sid)}

    def _signed(self, said: str, method: str, target: str, body: bytes) -> str | None:
        """The phone that asks this, or None."""
        sid, _, rest = said.partition(".")
        n, _, mac = rest.partition(".")
        if not re.fullmatch(r"\d{1,12}", n):
            return None
        with self._lock:
            s = self._sessions.get(sid)
            x = self.phones.get(s["phone"]) if s else None
            if x is None or x["blocked"] or not _same(mac, _mac(x["key"].encode(), method, target, sid, n, hashlib.sha256(body).hexdigest())):
                return None
            n = int(n)
            if n in s["had"] or n <= s["top"] - WINDOW or n > s["top"] + 10_000:
                return None
            s["top"] = max(s["top"], n)
            s["had"] = {k for k in s["had"] if k > s["top"] - WINDOW} | {n}
            x["seen"] = time.time()
            return s["phone"]

    def _note(self, path: str, why: str) -> None:
        now = time.monotonic()
        if now - self._said.get(why, -60.0) >= 60.0:
            self._said[why] = now
            log.warning("refused %s: %s", re.sub(r"[^\w/.-]", "?", path[:80]), why)

    async def door(self, scope, receive, send):
        web = scope["type"] == "http"
        if not web and scope["type"] != "websocket":
            return
        head = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        path, method = scope["path"], scope["method"] if web else "WS"
        here = f"{(scope.get('server') or ('', 0))[0]}:{self.port}"
        if web:
            send = _dressed(send, here, path)
        # a name instead of the address could be a website's own (DNS rebinding); and only from home
        if head.get("host") != here or head.get("origin", "http://" + here) != "http://" + here or not _home((scope.get("client") or ("",))[0]):
            self._note(path, "another address or website")
            return await _say(web, send, 421, {"error": "Wrong address"})
        if web and method in ("GET", "HEAD") and (path == "/" or OPEN.fullmatch(path)):
            return await self.app({**scope, "hellrider.who": "phone"}, receive, send)

        body = b""
        if web:
            if "transfer-encoding" in head or not head.get("content-length", "0").isdigit() or int(head.get("content-length", 0)) > BODY:
                return await _say(True, send, 413, {"error": "That is too large"})
            while True:
                m = await receive()
                if m["type"] != "http.request":
                    return
                body += m.get("body", b"")
                if not m.get("more_body"):
                    break
        if web and method == "POST" and path in ("/phone/pair", "/phone/hello"):
            try:
                d = json.loads(body)
            except ValueError:
                d = None
            st, out = (self._claim if path == "/phone/pair" else self._hello)(d if isinstance(d, dict) else {})
            return await _say(True, send, st, out)

        asked = scope.get("query_string", b"").decode("latin-1")
        said = head.get(SIGNED, "") if web else dict(urllib.parse.parse_qsl(asked)).get("p", "")
        target = (scope.get("raw_path") or path.encode()).decode("latin-1") + ("?" + asked if asked else "") if web else path
        pid = self._signed(said, method, target, body)
        if pid is None:
            self._note(path, "not signed by a phone that may come in")
            return await _say(web, send, 403, {"error": "Hellrider does not know this phone", "who": False})
        if not any(m == method and p.fullmatch(path) for m, p in ALLOWED):
            return await _say(web, send, 403, {"error": "That can only be done on the PC"})

        scope = {**scope, "hellrider.who": "phone"}
        if web:
            sent = iter([{"type": "http.request", "body": body, "more_body": False}])

            async def again():
                return next(sent, None) or await receive()
            return await self.app(scope, again, send)
        await self._socket({**scope, "query_string": b""}, receive, send, pid)

    async def _socket(self, scope, receive, send, pid: str) -> None:
        """The live connection, which ends the moment the phone is blocked."""
        stop = asyncio.Event()
        with self._lock:
            self._live.setdefault(pid, set()).add(stop)

        async def hear():
            if stop.is_set():
                return {"type": "websocket.disconnect", "code": 1008}
            a, b = asyncio.ensure_future(receive()), asyncio.ensure_future(stop.wait())
            await asyncio.wait((a, b), return_when=asyncio.FIRST_COMPLETED)
            b.cancel()
            if a.done():
                return a.result()
            a.cancel()
            await send({"type": "websocket.close", "code": 1008, "reason": ""})
            return {"type": "websocket.disconnect", "code": 1008}

        async def tell(m):
            if stop.is_set():
                raise OSError("blocked")
            if m["type"] == "websocket.send" and (m.get("text") or "").startswith('{"t": "state"'):
                d = json.loads(m["text"])
                m = {**m, "text": json.dumps({**d, "data": for_phone(d["data"])})}
            await send(m)
        try:
            await self.app(scope, hear, tell)
        finally:
            with self._lock:
                self._live[pid].discard(stop)


async def _say(web: bool, send, status: int, d: dict) -> None:
    if not web:
        return await send({"type": "websocket.close", "code": 1008, "reason": ""})
    body = json.dumps(d).encode()
    await send({"type": "http.response.start", "status": status, "headers": [
        (b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})


def _dressed(send, here: str, path: str):
    extra = {**HEADERS, "content-security-policy": CSP.replace("{host}", here), "cross-origin-resource-policy": "same-origin",
             "cache-control": "no-cache" if path.startswith("/static/") else "no-store"}

    async def out(m):
        if m["type"] == "http.response.start":
            have = {k.lower() for k, _ in m.get("headers", [])}
            m = {**m, "headers": [*m.get("headers", []), *((k.encode(), v.encode()) for k, v in extra.items() if k.encode() not in have)]}
        await send(m)
    return out
