"""Philips Hue: the lights a routine may change (routines.py, `hue ...`).

Hellrider talks to the Hue Bridge itself, on the home network: no Philips
account, no cloud, nothing on the internet. It only ever connects to the address
the user typed, which has to be one of a home network, and says nothing there
before the bridge has shown who it is: its certificate is signed by Philips and
carries the bridge's number, the one that was paired. (The oldest bridges signed
their own; that exact certificate is remembered when pairing.)

Pairing is pressing the button on the bridge, which then gives Hellrider a key of
its own. data/hue.json holds it encrypted (dpapi.py) and is in no backup. It
also holds how the lights were before a routine changed them, for `hue back`.
"""

import http.client
import ipaddress
import json
import logging
import re
import ssl
import threading
import time

from . import dpapi, paths, storage

log = logging.getLogger("hue")

FILE = "hue.json"
PORT = 443
TIMEOUT = 5.0
WAIT = 60                    # seconds to press the button
LARGEST = 8 * 1024 * 1024
KEEP = 12 * 3600             # how the lights were longer ago than this is no longer "before the session"
FRESH = 20                   # what the bridge said may be this old when a step looks up a name
PACE = {"grouped_light": 1.0, "scene": 1.0, "smart_scene": 1.0, "light": 0.1}      # Philips' own limits
NO_BRIDGE = "no Hue Bridge is paired yet (Settings > System > Philips Hue)"

# Who signs the certificates of the bridges, as published on developers.meethue.com:
# "root-bridge" (2017) and "Hue Root CA 01" (2025).
SIGNERS = """-----BEGIN CERTIFICATE-----
MIICMjCCAdigAwIBAgIUO7FSLbaxikuXAljzVaurLXWmFw4wCgYIKoZIzj0EAwIw
OTELMAkGA1UEBhMCTkwxFDASBgNVBAoMC1BoaWxpcHMgSHVlMRQwEgYDVQQDDAty
b290LWJyaWRnZTAiGA8yMDE3MDEwMTAwMDAwMFoYDzIwMzgwMTE5MDMxNDA3WjA5
MQswCQYDVQQGEwJOTDEUMBIGA1UECgwLUGhpbGlwcyBIdWUxFDASBgNVBAMMC3Jv
b3QtYnJpZGdlMFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEjNw2tx2AplOf9x86
aTdvEcL1FU65QDxziKvBpW9XXSIcibAeQiKxegpq8Exbr9v6LBnYbna2VcaK0G22
jOKkTqOBuTCBtjAPBgNVHRMBAf8EBTADAQH/MA4GA1UdDwEB/wQEAwIBhjAdBgNV
HQ4EFgQUZ2ONTFrDT6o8ItRnKfqWKnHFGmQwdAYDVR0jBG0wa4AUZ2ONTFrDT6o8
ItRnKfqWKnHFGmShPaQ7MDkxCzAJBgNVBAYTAk5MMRQwEgYDVQQKDAtQaGlsaXBz
IEh1ZTEUMBIGA1UEAwwLcm9vdC1icmlkZ2WCFDuxUi22sYpLlwJY81Wrqy11phcO
MAoGCCqGSM49BAMCA0gAMEUCIEBYYEOsa07TH7E5MJnGw557lVkORgit2Rm1h3B2
sFgDAiEA1Fj/C3AN5psFMjo0//mrQebo0eKd3aWRx+pQY08mk48=
-----END CERTIFICATE-----
-----BEGIN CERTIFICATE-----
MIIBzDCCAXOgAwIBAgICEAAwCgYIKoZIzj0EAwIwPDELMAkGA1UEBhMCTkwxFDAS
BgNVBAoMC1NpZ25pZnkgSHVlMRcwFQYDVQQDDA5IdWUgUm9vdCBDQSAwMTAgFw0y
NTAyMjUwMDAwMDBaGA8yMDUwMTIzMTIzNTk1OVowPDELMAkGA1UEBhMCTkwxFDAS
BgNVBAoMC1NpZ25pZnkgSHVlMRcwFQYDVQQDDA5IdWUgUm9vdCBDQSAwMTBZMBMG
ByqGSM49AgEGCCqGSM49AwEHA0IABFfOO0jfSAUXGQ9kjEDzyBrcMQ3ItyA5krE+
cyvb1Y3xFti7KlAad8UOnAx0FBLn7HZrlmIwm1QnX0fK3LPM13mjYzBhMB0GA1Ud
DgQWBBTF1pSpsCASX/z0VHLigxU2CAaqoTAfBgNVHSMEGDAWgBTF1pSpsCASX/z0
VHLigxU2CAaqoTAPBgNVHRMBAf8EBTADAQH/MA4GA1UdDwEB/wQEAwIBBjAKBggq
hkjOPQQDAgNHADBEAiAk7duT+IHbOGO4UUuGLAEpyYejGZK9Z7V9oSfnvuQ5BQIg
IYSgwwxHXm73/JgcU9lAM6c8Bmu3UE3kBIUwBs1qXFw=
-----END CERTIFICATE-----
"""


class HueError(RuntimeError):
    """Something to tell the user."""


class Stranger(HueError):
    """What answers there is not the bridge."""


def home_address(text) -> str:
    """An IPv4 address of a home network, or ValueError."""
    try:
        ip = ipaddress.IPv4Address(str(text or "").strip())
    except ValueError:
        raise ValueError("That is not an IP address, like 192.168.1.20. The Hue app shows it at the bridge's settings") from None
    if not any(ip in ipaddress.IPv4Network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")):
        raise ValueError("That address is not on a home network")
    return str(ip)


def xy(rgb: str) -> dict:
    """ff8800 as the bridge wants a colour: where it lies, without how bright."""
    r, g, b = (((c + 0.055) / 1.055) ** 2.4 if c > 0.04045 else c / 12.92 for c in (int(rgb[i:i + 2], 16) / 255 for i in (0, 2, 4)))
    x, y, z = 0.4124 * r + 0.3576 * g + 0.1805 * b, 0.2126 * r + 0.7152 * g + 0.0722 * b, 0.0193 * r + 0.1192 * g + 0.9505 * b
    n = x + y + z
    return {"x": round(x / n, 4), "y": round(y / n, 4)} if n else {"x": 0.3127, "y": 0.3290}


def _context(signers: str) -> ssl.SSLContext:
    """The certificate names the bridge's number, not its address: `_say` compares that itself."""
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    c.minimum_version = ssl.TLSVersion.TLSv1_2
    c.check_hostname = False
    c.verify_mode = ssl.CERT_REQUIRED
    c.load_verify_locations(cadata=signers)
    return c


def _number(cert: dict) -> str:
    return next((v for part in cert.get("subject", ()) for k, v in part if k == "commonName"), "").lower()


def _say(address: str, method: str, path: str, body=None, *, cert: str | None = None, number: str | None = None, key: str | None = None) -> tuple[int, object, str]:
    """One request. -> status, answer, the bridge's number. Nothing is sent before it is known to be that bridge."""
    c = http.client.HTTPSConnection(address, PORT, timeout=TIMEOUT, context=_context(cert or SIGNERS))
    try:
        c.connect()
        who = _number(c.sock.getpeercert())
        if not re.fullmatch(r"[0-9a-f]{16}", who) or number not in (None, who):
            raise Stranger("another device answers at the bridge's address")
        head = {"Content-Type": "application/json"}
        if key:
            head["hue-application-key"] = key
        c.request(method, path, json.dumps(body) if body is not None else None, head)
        r = c.getresponse()
        raw = r.read(LARGEST + 1)
        if len(raw) > LARGEST:
            raise HueError("the bridge's answer is too long")
        try:
            return r.status, json.loads(raw or b"null"), who
        except ValueError:
            return r.status, None, who
    except ssl.SSLCertVerificationError:
        raise Stranger("what answers there cannot prove that it is a Hue Bridge") from None
    except (OSError, http.client.HTTPException) as e:
        log.info("bridge: %s", e)
        raise HueError(f"the Hue Bridge does not answer at {address}. Is it on, and is that still its address?") from None
    finally:
        c.close()


def _own_certificate(address: str) -> str | None:
    """The certificate of a bridge that signed its own, else None."""
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    c.check_hostname, c.verify_mode = False, ssl.CERT_NONE
    h = http.client.HTTPSConnection(address, PORT, timeout=TIMEOUT, context=c)
    try:
        h.connect()
        return ssl.DER_cert_to_PEM_cert(h.sock.getpeercert(True))
    except OSError:
        return None
    finally:
        h.close()


class Hue:
    def __init__(self, data=None):
        self.file = (data or paths.DATA) / FILE
        d = storage.load_json(self.file, {})
        d = d if isinstance(d, dict) else {}
        self.address, self.number = d.get("address") or "", d.get("number") or ""
        self.cert, self.before = d.get("cert"), d.get("before") if isinstance(d.get("before"), dict) else {}
        self._sealed = d.get("key") or ""
        self.key = dpapi.unseal(self._sealed) if self._sealed else None
        self.pairing: dict | None = None
        self._round = 0                                      # a new pairing, or a cancel, ends the one before
        self._lock = threading.RLock()
        self._seen: tuple[float, dict] = (0.0, {})
        self._last: dict[str, float] = {}

    def _save(self) -> None:
        if not self.number:
            self.file.unlink(missing_ok=True)
            return
        storage.atomic_write_json(self.file, {"address": self.address, "number": self.number, "cert": self.cert,
                                              "key": dpapi.seal(self.key) if self.key else self._sealed, "before": self.before})

    def snapshot(self) -> dict:
        p = self.pairing
        return {"paired": bool(self.key), "lost": bool(self._sealed and not self.key), "address": self.address, "own_certificate": bool(self.cert),
                "pairing": p and {"state": p["state"], "why": p["why"], "left": max(0, int(p["until"] - time.monotonic()))}}

    # ------------------------------------------------------------ pairing

    def pair(self, address) -> None:
        """Looks who answers there, then waits for the button on the bridge. Raises ValueError with the reason."""
        address = home_address(address)
        cert = None
        try:
            try:
                status, said, number = _say(address, "GET", "/api/config")
            except Stranger:
                cert = _own_certificate(address)
                if cert is None:
                    raise
                status, said, number = _say(address, "GET", "/api/config", cert=cert)
        except HueError as e:
            raise ValueError(str(e)[0].upper() + str(e)[1:]) from None
        if status != 200 or not isinstance(said, dict) or str(said.get("bridgeid", "")).lower() != number:
            raise ValueError("What answers there is not a Hue Bridge")
        if said.get("modelid") == "BSB001":
            raise ValueError("That is the round Hue Bridge, which is too old for this. Hellrider needs a square one")
        with self._lock:
            self._round += 1
            self.pairing = {"state": "press", "why": "", "until": time.monotonic() + WAIT}
            threading.Thread(target=self._ask, args=(self._round, address, number, cert), name="hue-pair", daemon=True).start()

    def _ask(self, mine: int, address: str, number: str, cert: str | None) -> None:
        why = "The button on the bridge was not pressed in time"
        until = self.pairing["until"] if self.pairing else 0
        while time.monotonic() < until and mine == self._round:
            try:
                _, said, _ = _say(address, "POST", "/api", {"devicetype": "hellrider#windows"}, cert=cert, number=number)
            except HueError as e:
                why = str(e)
                break
            first = said[0] if isinstance(said, list) and said and isinstance(said[0], dict) else {}
            key = (first.get("success") or {}).get("username")
            if isinstance(key, str) and re.fullmatch(r"[\w-]{10,128}", key):
                with self._lock:
                    if mine != self._round:
                        return
                    self.address, self.number, self.cert, self.key, self.before, self._seen = address, number, cert, key, {}, (0.0, {})
                    self._save()
                    self.pairing = {"state": "done", "why": "", "until": 0}
                log.info("paired with the Hue Bridge")
                return
            if (first.get("error") or {}).get("type") != 101:                 # 101: the button was not pressed yet
                why = "The bridge gave no key"
                break
            time.sleep(1)
        with self._lock:
            if mine == self._round:
                self.pairing = {"state": "over", "why": why[0].upper() + why[1:], "until": 0}

    def cancel(self) -> None:
        with self._lock:
            self._round += 1
            self.pairing = None

    def forget(self) -> None:
        self.cancel()
        with self._lock:
            self.address = self.number = self._sealed = ""
            self.key = self.cert = None
            self.before, self._seen = {}, (0.0, {})
            self._save()
        log.info("the Hue Bridge is forgotten")

    def move(self, address) -> None:
        """The same bridge at another address. Raises ValueError with the reason."""
        address = home_address(address)
        if not self.key:
            raise ValueError("No Hue Bridge is paired")
        try:
            _say(address, "GET", "/api/config", cert=self.cert, number=self.number)
        except HueError as e:
            raise ValueError(str(e)[0].upper() + str(e)[1:]) from None
        with self._lock:
            self.address = address
            self._save()

    # ------------------------------------------------------------ the bridge

    def _call(self, method: str, path: str, body=None):
        if not self.key:
            raise HueError("the Hue key was encrypted by another Windows account or PC: pair the bridge again" if self._sealed else NO_BRIDGE)
        for again in (True, False):
            status, said, _ = _say(self.address, method, "/clip/v2/resource" + path, body, cert=self.cert, number=self.number, key=self.key)
            if status not in (429, 503) or not again:
                break
            time.sleep(1)                                    # too much at once: the bridge asks for a moment
        if status in (401, 403):
            raise HueError("the Hue Bridge no longer knows Hellrider: pair it again (Settings > System > Philips Hue)")
        errors = [str(e.get("description", "")) for e in (said.get("errors") or [])] if isinstance(said, dict) else []
        if status >= 400 or errors or not isinstance(said, dict):
            raise HueError("the bridge says: " + (errors[0][:200] if errors and errors[0] else f"error {status}"))
        return said.get("data") or []

    def _put(self, kind: str, rid: str, body: dict) -> None:
        wait = self._last.get(kind, 0) + PACE[kind] - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        try:
            self._call("PUT", f"/{kind}/{rid}", body)
        finally:
            self._last[kind] = time.monotonic()

    def _all(self, age: float) -> dict[str, dict]:
        """Everything the bridge knows, by id."""
        at, seen = self._seen
        if not seen or time.monotonic() - at > age:
            seen = {x["id"]: x for x in self._call("GET", "") if isinstance(x, dict) and isinstance(x.get("id"), str)}
            self._seen = (time.monotonic(), seen)
        return seen

    @staticmethod
    def _of(seen: dict, *kinds: str) -> list[dict]:
        return [x for k in kinds for x in seen.values() if x.get("type") == k]

    @staticmethod
    def _name(x: dict) -> str:
        return str((x.get("metadata") or {}).get("name") or "")

    def _scenes(self, seen: dict, group: dict) -> list[dict]:
        return [s for s in self._of(seen, "scene", "smart_scene") if (s.get("group") or {}).get("rid") == group["id"]]

    def _lamps(self, seen: dict, group: dict) -> list[dict]:
        """A room holds devices, a zone lamps; the whole house is every lamp."""
        if group["type"] == "bridge_home":
            return self._of(seen, "light")
        inside = {c.get("rid") for c in group.get("children") or []}
        return [x for x in self._of(seen, "light") if x["id"] in inside or (x.get("owner") or {}).get("rid") in inside]

    def things(self) -> dict:
        """What a routine can name: rooms (and zones) with their scenes, and lamps."""
        with self._lock:
            seen = self._all(0)
        return {"rooms": [{"name": self._name(g), "scenes": sorted({self._name(s) for s in self._scenes(seen, g)}, key=str.casefold)}
                          for g in sorted(self._of(seen, "room", "zone"), key=lambda g: self._name(g).casefold())],
                "lamps": sorted(({"name": self._name(x), "color": "color" in x} for x in self._of(seen, "light")), key=lambda x: x["name"].casefold())}

    # ------------------------------------------------------------ steps of a routine

    def do(self, p: list[str]) -> str:
        """`hue ...` without the first word. -> what it did; raises HueError."""
        with self._lock:
            what = p[0].lower() if p else ""
            if what == "back" and len(p) == 1:
                return self._back()
            if what == "scene" and len(p) == 3:
                return self._scene(p[1], p[2])
            if what in ("room", "lamp") and len(p) >= 3:
                return self._set(what, p[1], p[2:])
            if what == "all" and len(p) >= 2:
                return self._set(what, "", p[1:])
            raise HueError('hue scene "Room" "Scene" | hue room "Room" on|off|brightness 40|color ff8800 | hue lamp "Lamp" … | hue all … | hue back')

    def _find(self, rows: list[dict], name: str, what: str) -> dict:
        hit = next((x for x in rows if self._name(x).casefold() == name.strip().casefold()), None)
        if hit is None:
            there = ", ".join(sorted({self._name(x) for x in rows}, key=str.casefold)[:12])
            raise HueError(f"no {what} called {name!r}" + (f" - there is: {there}" if there else ""))
        return hit

    def _scene(self, room: str, name: str) -> str:
        seen = self._all(FRESH)
        group = self._find(self._of(seen, "room", "zone"), room, "room")
        scene = self._find(self._scenes(seen, group), name, f"scene in {self._name(group)}")
        self._remember(self._lamps(seen, group))
        self._put(scene["type"], scene["id"], {"recall": {"action": "activate" if scene["type"] == "smart_scene" else "active"}})
        return f"{self._name(scene)} in {self._name(group)}"

    def _set(self, what: str, name: str, how: list[str]) -> str:
        do, value = how[0].lower(), how[1] if len(how) == 2 else ""
        body, said = {"on": {"on": do != "off"}}, do
        if do == "brightness" and re.fullmatch(r"\d{1,3}", value) and 1 <= int(value) <= 100:
            body["dimming"], said = {"brightness": int(value)}, f"{int(value)} %"
        elif do == "color" and re.fullmatch(r"#?[0-9a-fA-F]{6}", value):
            body["color"], said = {"xy": xy(value[-6:])}, f"colour {value[-6:].lower()}"
        elif do not in ("on", "off") or len(how) != 1:
            raise HueError("on | off | brightness 1 to 100 | color ff8800")
        seen = self._all(FRESH)
        if what == "lamp":
            lamp = self._find(self._of(seen, "light"), name, "lamp")
            lamps, kind, rid, label = [lamp], "light", lamp["id"], self._name(lamp)
        else:
            group = self._find(self._of(seen, "room", "zone"), name, "room") if what == "room" else next(iter(self._of(seen, "bridge_home")), None)
            service = next((s["rid"] for s in (group or {}).get("services") or [] if s.get("rtype") == "grouped_light"), None)
            if service is None:
                raise HueError("there are no lamps in it")
            lamps, kind, rid, label = self._lamps(seen, group), "grouped_light", service, "everything" if what == "all" else self._name(group)
        if do == "color" and not any("color" in x for x in lamps):
            raise HueError(f"{label} has no lamp with colours")
        self._remember(lamps)
        self._put(kind, rid, body)
        return f"{label}: {said}"

    # how the lights were, for `hue back`

    def _remember(self, lamps: list[dict]) -> None:
        """Each lamp as it was before the first routine that touched it, until `hue back`."""
        if time.time() - self.before.get("at", 0) > KEEP:
            self.before = {}
        known = self.before.get("lamps", {})
        news = [x["id"] for x in lamps if x["id"] not in known]
        if not news:
            return
        now = self._all(1)
        for i in news:
            x = now.get(i)
            if x is None:
                continue
            was = {"on": {"on": bool((x.get("on") or {}).get("on"))}}
            if was["on"]["on"]:
                if (x.get("dimming") or {}).get("brightness"):
                    was["dimming"] = {"brightness": x["dimming"]["brightness"]}
                temperature = x.get("color_temperature") or {}
                points = (x.get("gradient") or {}).get("points") or []
                if temperature.get("mirek_valid") and temperature.get("mirek"):
                    was["color_temperature"] = {"mirek": temperature["mirek"]}
                elif len(points) > 1:
                    was["gradient"] = {"points": [{"color": {"xy": p["color"]["xy"]}} for p in points]}
                elif (x.get("color") or {}).get("xy"):
                    was["color"] = {"xy": x["color"]["xy"]}
            known[i] = was
        self.before = {"at": self.before.get("at") or time.time(), "lamps": known}
        self._save()

    def _back(self) -> str:
        if not self.key:
            self._call("GET", "")                            # says why
        if time.time() - self.before.get("at", 0) > KEEP or not self.before.get("lamps"):
            return "no routine changed the lights"
        failed, lamps = "", self.before["lamps"]
        left = dict(lamps)
        for i, was in lamps.items():
            try:
                self._put("light", i, was)
                del left[i]
            except HueError as e:
                failed = str(e)
        self.before, self._seen = {}, (0.0, {})
        self._save()
        if failed:
            raise HueError(f"{len(left)} of {len(lamps)} lamps did not go back: {failed}")
        return f"{len(lamps)} lamps as they were"
