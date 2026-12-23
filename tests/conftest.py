"""Every test runs against a scratch copy of the data folder.

Done at import time (not in a fixture) because test modules build stores at
module level, which happens during collection — before any fixture runs.
`paths.use_data_dir` re-points everything, the log folder included, so a
test run never writes into the real data\\ or logs\\.

`spawn_app()` starts a real Hellrider (--no-audio) on a free port for the
API and browser tests; see tests/test_api.py and tests/test_ui.py.
"""

import atexit
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import paths  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
_tmp = Path(tempfile.mkdtemp(prefix="hellrider-tests-"))
shutil.copy(paths.PRESETS_BUILTIN, _tmp / "presets_builtin.json")
paths.use_data_dir(_tmp)
paths.ensure_dirs()
atexit.register(lambda: shutil.rmtree(_tmp, ignore_errors=True))


# Hellrider answers nobody without a key (app/guard.py). These tests are one of
# its helpers: urllib gets the key of every Hellrider started below.
KEYS: dict[int, str] = {}


class _Keyed(urllib.request.BaseHandler):
    def http_request(self, req):
        port = urllib.parse.urlsplit(req.full_url).port
        if port in KEYS and not req.has_header("X-hellrider-key"):
            req.add_unredirected_header("X-Hellrider-Key", KEYS[port])
        return req


urllib.request.install_opener(urllib.request.build_opener(_Keyed))


def let_in(port: int, data: Path) -> None:
    KEYS[port] = json.loads((data / "keys.json").read_text())["local"]


def way_in(url: str) -> str:
    """An address that lets a browser in, once."""
    base = "http://" + urllib.parse.urlsplit(url).netloc
    req = urllib.request.Request(base + "/api/ticket", data=b'{"page": ""}', headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return base + json.load(r)["url"]


def free_port() -> int:
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def wait_port(port: int, seconds: float = 25) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                return True
        except OSError:
            time.sleep(0.2)
    return False


class SpawnedApp:
    """A Hellrider process on its own port with its own scratch data folder."""

    def __init__(self, *extra_args: str):
        self.port = free_port()
        self.data = Path(tempfile.mkdtemp(prefix="hellrider-app-"))
        shutil.copy(ROOT / "data" / "presets_builtin.json", self.data / "presets_builtin.json")
        env = dict(os.environ, HELLRIDER_NO_AUDIO="1")
        self.proc = subprocess.Popen([sys.executable, "-m", "app.main", "--no-tray", "--no-audio",
                                      "--port", str(self.port), "--data", str(self.data), *extra_args],
                                     cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        assert wait_port(self.port), "app did not start"
        let_in(self.port, self.data)
        self.url = f"http://127.0.0.1:{self.port}"

    def stop(self):
        self.proc.kill(); self.proc.wait(5)
        shutil.rmtree(self.data, ignore_errors=True)


def spawn_app(*extra_args: str) -> SpawnedApp:
    """A running app to test against; `--lite` gives the friends' edition."""
    return SpawnedApp(*extra_args)
