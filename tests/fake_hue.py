"""A pretend Hue Bridge on this PC: HTTPS with a certificate of its own maker, a
button, and a house of three lamps. Nothing here is a real bridge's data."""

import http.server
import json
import re
import shutil
import ssl
import subprocess
import threading
from pathlib import Path

NUMBER = "001788fffe000001"
KEY = "sample-key-of-the-pretend-bridge"


def _openssl(*args) -> None:
    exe = shutil.which("openssl")
    assert exe, "these tests make their certificates with openssl"
    subprocess.run([exe, *map(str, args)], check=True, capture_output=True, timeout=60)


def signer(folder: Path, name="pretend") -> tuple[Path, Path]:
    """Somebody who signs certificates. -> certificate, key"""
    cert, key = folder / f"{name}-ca.pem", folder / f"{name}-ca.key"
    _openssl("req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-days", 30,
             "-subj", f"/O={name}/CN=root", "-keyout", key, "-out", cert)
    return cert, key


def certificate(folder: Path, number: str, by=None, name="bridge") -> Path:
    """One file with the certificate and its key; by=None: it signs itself."""
    key, req, cert = (folder / f"{name}.{x}" for x in ("key", "csr", "pem"))
    if by is None:
        _openssl("req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-days", 30,
                 "-subj", f"/O=Philips Hue/CN={number}", "-keyout", key, "-out", cert)
    else:
        _openssl("req", "-new", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
                 "-subj", f"/O=Philips Hue/CN={number}", "-keyout", key, "-out", req)
        _openssl("x509", "-req", "-in", req, "-CA", by[0], "-CAkey", by[1], "-set_serial", 1, "-days", 30, "-out", cert)
    cert.write_text(cert.read_text() + key.read_text())
    return cert


def house() -> dict[str, dict]:
    def lamp(i, name, on, bright, **more):
        return {"id": i, "type": "light", "owner": {"rid": "dev-" + i, "rtype": "device"}, "metadata": {"name": name}, "on": {"on": on}, "dimming": {"brightness": bright}, **more}

    def scene(i, name, room, kind="scene"):
        return {"id": i, "type": kind, "metadata": {"name": name}, "group": {"rid": room, "rtype": "room"}}
    rows = [lamp("l1", "Ceiling", True, 80.0, color={"xy": {"x": 0.4, "y": 0.4}}, color_temperature={"mirek": 366, "mirek_valid": True}),
            lamp("l2", "Corner", True, 30.0, color={"xy": {"x": 0.6, "y": 0.3}}, color_temperature={"mirek": None, "mirek_valid": False}),
            lamp("l3", "Desk", False, 50.0),
            {"id": "r1", "type": "room", "metadata": {"name": "Living room"}, "children": [{"rid": "dev-l1", "rtype": "device"}, {"rid": "dev-l2", "rtype": "device"}],
             "services": [{"rid": "g1", "rtype": "grouped_light"}]},
            {"id": "r2", "type": "room", "metadata": {"name": "Study"}, "children": [{"rid": "dev-l3", "rtype": "device"}], "services": [{"rid": "g2", "rtype": "grouped_light"}]},
            {"id": "z1", "type": "zone", "metadata": {"name": "Table"}, "children": [{"rid": "l2", "rtype": "light"}, {"rid": "l3", "rtype": "light"}],
             "services": [{"rid": "g3", "rtype": "grouped_light"}]},
            {"id": "b1", "type": "bridge_home", "children": [], "services": [{"rid": "g0", "rtype": "grouped_light"}]},
            scene("s1", "Relax", "r1"), scene("s2", "Relax", "r2"), scene("s3", "Whole day", "r1", "smart_scene")]
    return {x["id"]: x for x in rows}


class FakeBridge:
    def __init__(self, cert: Path, number=NUMBER, model="BSB002"):
        self.number, self.model, self.pressed, self.house = number, model, False, house()
        self.asked: list[tuple] = []                 # (method, path, key, body)
        self.answers: list[tuple] = []               # what to say instead, once each: (status, body)
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def _do(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n)) if n else None
                outer.asked.append((self.command, self.path, self.headers.get("hue-application-key"), body))
                status, said = outer.answers.pop(0) if outer.answers and self.path.startswith("/clip") else outer.say(self.command, self.path, self.headers.get("hue-application-key"), body)
                raw = json.dumps(said).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            do_GET = do_POST = do_PUT = _do

            def log_message(self, *a):
                pass

        class Server(http.server.ThreadingHTTPServer):
            def handle_error(self, *a):              # a caller that did not like the certificate
                pass
        self.server = Server(("127.0.0.1", 0), Handler)
        c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        c.load_cert_chain(cert)
        self.server.socket = c.wrap_socket(self.server.socket, server_side=True, do_handshake_on_connect=False)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def say(self, method, path, key, body):
        if path == "/api/config":
            return 200, {"name": "Pretend bridge", "bridgeid": self.number.upper(), "modelid": self.model}
        if path == "/api" and method == "POST":
            return 200, [{"success": {"username": KEY}}] if self.pressed else [{"error": {"type": 101, "description": "link button not pressed"}}]
        if key != KEY:
            return 403, None
        if method == "GET":
            return 200, {"errors": [], "data": list(self.house.values())}
        m = re.fullmatch(r"/clip/v2/resource/(\w+)/([\w-]+)", path)
        if m[1] == "light":
            self.house[m[2]].update(body)
        return 200, {"errors": [], "data": [{"rid": m[2], "rtype": m[1]}]}

    def changes(self) -> list[tuple]:
        return [(p.removeprefix("/clip/v2/resource/"), b) for m, p, _, b in self.asked if m == "PUT"]

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
