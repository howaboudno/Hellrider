"""Restart Hellrider from its own interface: the old process goes, a new one
with the same arguments comes, and the bot's channel is handed over."""

import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from conftest import let_in  # noqa: E402

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def owner(port):
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        f"(Get-NetTCPConnection -LocalPort {port} -State Listen -ErrorAction SilentlyContinue).OwningProcess"],
                       capture_output=True, text=True)
    return int(r.stdout.split()[0]) if r.stdout.strip() else None


def up(port, s=30):
    end = time.time() + s
    while time.time() < end:
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/app/version", timeout=1)
            return True
        except OSError:
            time.sleep(0.3)
    return False


def test_restart_comes_back_with_the_same_arguments(tmp_path):
    port = free_port()
    p = subprocess.Popen([sys.executable, "-m", "app.main", "--no-tray", "--no-audio", "--port", str(port),
                          "--data", str(tmp_path)], cwd=ROOT, env=dict(os.environ, PYTHONIOENCODING="utf-8"),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    new = None
    try:
        assert up(port)
        first = owner(port)
        let_in(port, tmp_path)
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/app/restart", data=b"", method="POST")
        assert json.load(urllib.request.urlopen(req, timeout=5))["ok"]
        p.wait(20)
        assert up(port)
        new = owner(port)
        assert new and new != first
        cl = subprocess.run(["powershell", "-NoProfile", "-Command",
                             f"(Get-CimInstance Win32_Process -Filter 'ProcessId={new}').CommandLine"],
                            capture_output=True, text=True).stdout
        assert str(tmp_path) in cl and f"--port {port}" in cl
        assert not (tmp_path / "restart.json").exists()        # read and gone
    finally:
        p.kill()
        if new:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(new)], capture_output=True)


def test_what_a_restart_leaves_for_the_next_run(tmp_path, monkeypatch):
    from app import main, paths
    monkeypatch.setattr(paths, "DATA", tmp_path)
    (tmp_path / "restart.json").write_text(json.dumps({"bot": "123", "t": time.time()}))
    assert main.take_resume() == {"bot": "123", "t": pytest.approx(time.time(), abs=5)}
    assert main.take_resume() == {}                             # once
    (tmp_path / "restart.json").write_text(json.dumps({"bot": "123", "t": time.time() - 600}))
    assert main.take_resume() == {}                             # a new start, not a restart
    monkeypatch.setattr(sys, "argv", ["x", "--open", "--background", "--boot", "--port", "1"])
    assert main.relaunch_command()[1:] == ["-m", "app.main", "--open", "--background", "--port", "1"]
