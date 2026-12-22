"""app/single.py: a second click must not start a second Hellrider."""

import http.server
import json
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import single  # noqa: E402

HOLD = "import sys, time; from app import single; print(single.first(int(sys.argv[1])), flush=True); time.sleep(60)"


@pytest.fixture
def other():
    """Another program that holds the place on a free port."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    p = subprocess.Popen([sys.executable, "-c", HOLD, str(port)], cwd=ROOT, stdout=subprocess.PIPE, text=True)
    assert p.stdout.readline().strip() == "True"
    yield port, p
    p.kill()
    p.wait()


def test_the_second_stops_once_the_first_is_up(other):
    port, _ = other
    asked = []

    class Up(http.server.BaseHTTPRequestHandler):
        def _answer(self):
            asked.append((self.command, self.path))
            body = json.dumps({"ok": True}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        do_GET = do_POST = _answer

        def log_message(self, *a):
            pass

    got = []
    t = threading.Thread(target=lambda: got.append(single.first(port, show=True, wait=30)))
    t.start()
    time.sleep(1)
    assert not got                                          # still starting: it waits
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), Up)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    t.join(15)
    srv.shutdown()
    assert got == [False] and ("POST", "/api/app/show") in asked


def test_takes_over_when_the_first_quits_or_dies(other):
    port, p = other
    threading.Timer(0.7, p.kill).start()
    t0 = time.monotonic()
    assert single.first(port, wait=30) and time.monotonic() - t0 < 10


def test_one_that_hangs_does_not_block_forever(other):
    assert single.first(other[0], wait=0.6)
