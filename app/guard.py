"""Who may talk to Hellrider: the one door in front of every page and command.

Hellrider answers on 127.0.0.1 only, so nothing outside this PC reaches it. (Paired
phones come in through app/phones.py, a door with rules of its own.)
That leaves the websites open in a browser ON this PC, which can send requests
to 127.0.0.1 too, and other programs. So nothing is answered without a key:

  ui      Hellrider's own window, or the browser that stands in for it. It
          arrives through /enter with a ticket that works once, and gets its key
          as a cookie that scripts cannot read and other sites cannot send.
  local   Hellrider's own helpers (app/single.py, tools/boot.pyw): a header.
  deck    the deck plugin and hand-made button links: ?k=... It opens the
          triggers, the lists a key's settings page offers, and the live state.
          No settings, no logs, no backup, nothing that writes a routine.

The keys are random, made on the first start, in data/keys.json. They are in no
backup, package, log or API answer (the button links, which are links WITH a
key, are only given to the ui).

On top of the key: the address asked for has to be this PC's (against DNS
rebinding), a request a browser sends for another site is refused whatever it
carries, and bodies are limited in size.
"""

import hmac
import json
import logging
import os
import re
import secrets
import threading
import time
import urllib.parse
from pathlib import Path

from . import storage

log = logging.getLogger("guard")

FILE = "keys.json"
NAMES = ("ui", "local", "deck")
COOKIE = "hellrider"
HEADER = "x-hellrider-key"
TICKET_S = 600.0
TICKETS = 32
YEAR = 365 * 24 * 3600

# what the deck's key opens, reading only
DECK = re.compile(r"/trigger/.+|/api/(presets|sounds|scenes|music/playlists|music/art)|/ws")
# open to any program on this PC, because it says no more than "Hellrider 4.3": an
# update asks it whether the new version came up (tools/apply_update.py)
PUBLIC = ("/api/app/version",)
MB = 1024 * 1024
BODY = MB
BIG = {"/api/sounds": 512 * MB, "/api/restore": 2048 * MB}

HEADERS = {
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "no-referrer",
    "cross-origin-opener-policy": "same-origin",
    "permissions-policy": "camera=(), microphone=(), geolocation=(), usb=(), serial=(), hid=(), payment=()",
}
# scripts from Hellrider only; pictures also from where YouTube Music keeps its
# covers; the frame is the GoXLR Utility's own page, for a full-size GoXLR
CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self'; "
       "img-src 'self' data: https://*.googleusercontent.com https://*.ytimg.com https://*.ggpht.com; "
       "connect-src 'self' ws://{host}; frame-src http://127.0.0.1:14564; manifest-src 'self'; "
       "form-action 'self'; base-uri 'none'; object-src 'none'; frame-ancestors 'none'")

LOCKED = """<!doctype html><meta charset=utf-8><title>Hellrider</title>
<body style="font:18px system-ui;max-width:34em;margin:18vh auto;padding:0 1em;background:#14171c;color:#e8edf2">
<h1>This page is locked</h1><p>Open Hellrider with its shortcut, or from its icon next to the clock.</p>
<p>If Hellrider's own window shows this: choose Quit from that icon and start Hellrider again.</p>"""


class Keys:
    def __init__(self, folder: Path):
        self.path = Path(folder) / FILE
        self._lock = threading.Lock()
        self._tickets: dict[str, tuple[float, str]] = {}       # ticket -> (until, the page it is for)
        self.on_change = lambda: None
        d = storage.load_json(self.path, {})
        d = d if isinstance(d, dict) else {}
        self.keys = {n: d[n] if isinstance(d.get(n), str) and len(d[n]) >= 43 else secrets.token_urlsafe(32) for n in NAMES}
        if self.keys != d:
            self._save()

    def _save(self) -> None:
        storage.atomic_write_json(self.path, self.keys)
        if os.name != "nt":
            os.chmod(self.path, 0o600)

    def __getitem__(self, name: str) -> str:
        return self.keys[name]

    def fits(self, name: str, said: str | None) -> bool:
        return bool(said) and hmac.compare_digest(self.keys[name].encode(), said.encode("utf-8", "replace"))

    def renew(self) -> None:
        """All new: every window, button and link of before is shut out."""
        with self._lock:
            self.keys = {n: secrets.token_urlsafe(32) for n in NAMES}
            self._tickets.clear()
            self._save()
        self.on_change()

    def ticket(self, page: str = "") -> str:
        """Good for one visit, within ten minutes. Without a page: for coming in."""
        t, now = secrets.token_urlsafe(32), time.monotonic()
        with self._lock:
            self._tickets = {k: v for k, v in list(self._tickets.items())[-TICKETS + 1:] if v[0] > now}
            self._tickets[t] = (now + TICKET_S, page)
        return t

    def redeem(self, ticket: str, page: str = "") -> bool:
        with self._lock:
            until, what = self._tickets.get(ticket or "", (0.0, None))
            if what != page or until < time.monotonic():
                return False
            del self._tickets[ticket]
            return True


def read_key(folder: Path, name: str) -> str:
    """For a helper outside this process; "" when there is none."""
    try:
        return str(json.loads((Path(folder) / FILE).read_text(encoding="utf-8")).get(name) or "")
    except (OSError, ValueError, AttributeError):
        return ""



class Guard:
    """The ASGI app that stands around the real one."""

    def __init__(self, app, keys: Keys, port: int):
        self.app, self.keys = app, keys
        self.hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        self.origins = {"http://" + h for h in self.hosts}
        self._said: dict[str, float] = {}

    @property
    def state(self):
        return self.app.state

    # ------------------------------------------------------------ who is it

    def _who(self, scope, head: dict, query: dict) -> tuple[str | None, str]:
        """(the key it carries, why it is refused)."""
        path, method = scope["path"], scope.get("method", "GET")
        origin, site = head.get("origin"), head.get("sec-fetch-site")
        if "k" in query:                             # a key of the deck, from wherever its page is
            if not self.keys.fits("deck", query["k"]):
                return None, "a wrong deck key"
            return ("deck", "") if method in ("GET", "HEAD") and DECK.fullmatch(path) else (None, "not for the deck")
        if origin is not None and origin not in self.origins:
            return None, "sent by another site"
        if site not in (None, "same-origin", "none"):
            return None, "sent by another site"
        if self.keys.fits("local", head.get(HEADER)):
            return "local", ""
        if self.keys.fits("ui", _cookie(head.get("cookie", ""))):
            acts = method not in ("GET", "HEAD") or path.startswith("/trigger/") or scope["type"] == "websocket"
            if acts and origin is None and site != "same-origin":
                return None, "not sent by Hellrider's own page"
            return "ui", ""
        return None, "no key"

    def _note(self, path: str, why: str) -> None:
        now = time.monotonic()
        if now - self._said.get(why, -60.0) >= 60.0:           # a page that keeps trying does not fill the log
            self._said[why] = now
            log.warning("refused %s: %s", re.sub(r"[^\w/.-]", "?", path[:80]), why)

    # ------------------------------------------------------------ the door

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            return await self.app(scope, receive, send)
        if scope["type"] not in ("http", "websocket"):
            return
        head = {}
        for k, v in scope["headers"]:
            name, value = k.decode("latin-1").lower(), v.decode("latin-1")
            head[name] = head[name] + "; " + value if name == "cookie" and name in head else value
        query = dict(urllib.parse.parse_qsl(scope.get("query_string", b"").decode("latin-1"), keep_blank_values=True))
        path, web = scope["path"], scope["type"] == "http"
        if web:
            send = self._dressed(send, path, "k" in query)

        if head.get("host", "").lower() not in self.hosts:
            self._note(path, "asked for under another address")
            return await self._refuse(web, send, 421, "Wrong address")
        if web and path == "/enter" and scope["method"] == "GET":
            return await self._enter(send, head, query)
        who, why = self._who(scope, head, query)
        if who is None and web and path in PUBLIC and scope["method"] == "GET" and why == "no key":
            who = "anyone"
        if web and path == "/once" and scope["method"] == "GET" and why in ("", "no key"):
            page = query.get("page", "")
            who, why = ("once", "") if page and self.keys.redeem(query.get("t", ""), page) else (None, "a used or old ticket")
            scope = {**scope, "path": page, "raw_path": page.encode(), "query_string": b""}
        if who is None:
            self._note(path, why)
            if web and path in ("/", "/once") and scope["method"] == "GET":
                return await _page(send, 403, LOCKED)
            return await self._refuse(web, send, 403, "Hellrider does not know who is asking")
        scope = {**scope, "hellrider.who": who}
        if not web:
            return await self.app(scope, receive, send)

        most = BIG.get(path, BODY)
        length = head.get("content-length")
        if "transfer-encoding" in head:              # in pieces, so without a size to judge it by
            return await self._refuse(True, send, 411, "Say how long it is")
        if length is not None and (not length.isdigit() or int(length) > most):
            return await self._refuse(True, send, 413, "That is too large")
        await self.app(scope, receive, send)

    async def _enter(self, send, head: dict, query: dict) -> None:
        known = self.keys.fits("ui", _cookie(head.get("cookie", "")))
        if not known and not self.keys.redeem(query.get("t", "")):
            self._note("/enter", "a used or old ticket")
            return await _page(send, 403, LOCKED)
        await send({"type": "http.response.start", "status": 303, "headers": [
            (b"location", b"/"), (b"content-length", b"0"), (b"set-cookie", self.cookie().encode())]})
        await send({"type": "http.response.body", "body": b""})

    def cookie(self) -> str:
        return f"{COOKIE}={self.keys['ui']}; Path=/; Max-Age={YEAR}; HttpOnly; SameSite=Strict"

    async def _refuse(self, web: bool, send, status: int, words: str) -> None:
        if not web:                                  # before the handshake: the browser sees a 403
            return await send({"type": "websocket.close", "code": 1008, "reason": ""})
        body = json.dumps({"ok": False, "error": words}).encode()
        await send({"type": "http.response.start", "status": status, "headers": [
            (b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})

    def _dressed(self, send, path: str, deck: bool):
        """Every answer, a refusal and an error included, leaves with these."""
        extra = {**HEADERS, "content-security-policy": CSP.replace("{host}", next(h for h in self.hosts if h[0] == "1"))}
        extra["cache-control"] = "no-cache" if path.startswith("/static/") else "no-store"
        if deck:                                     # its page is another origin: let it read the answer
            extra["access-control-allow-origin"] = "*"
        else:
            extra["cross-origin-resource-policy"] = "same-origin"

        async def out(message):
            if message["type"] == "http.response.start":
                have = {k.lower() for k, _ in message.get("headers", [])}
                message = {**message, "headers": [*message.get("headers", []), *(
                    (k.encode(), v.encode()) for k, v in extra.items() if k.encode() not in have)]}
            await send(message)
        return out


def _cookie(text: str) -> str:
    for part in text.split(";"):
        name, _, value = part.strip().partition("=")
        if name == COOKIE:
            return value
    return ""


async def _page(send, status: int, text: str) -> None:
    body = text.encode()
    await send({"type": "http.response.start", "status": status, "headers": [
        (b"content-type", b"text/html; charset=utf-8"), (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})
