"""The Update button's own rules, against a pretend GitHub. The real thing -
Setup, a restart into a new version, a broken one that goes back - is
tests/setup/try_setup.py, which GitHub Actions runs on Windows."""

import hashlib
import http.server
import json
import sys
import threading
import time
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import apply_update
from app import takeover, updater


@pytest.fixture
def github(monkeypatch):
    files = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = files.get(self.path.split("?")[0])
            self.send_response(200 if body is not None else 404)
            self.end_headers()
            self.wfile.write(body or b"")

        def log_message(self, *a):
            pass
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{s.server_port}"
    monkeypatch.setenv("HELLRIDER_UPDATE_API", base)

    def publish(tmp, build, channel="stable", damage=False, runtime="rt1"):
        z = tmp / f"program-{build}.zip"
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("app/main.py", "new")
        part = {"folder": f"9.0-b{build}", "name": z.name, "size": z.stat().st_size,
                "sha256": hashlib.sha256(b"other" if damage else z.read_bytes()).hexdigest()}
        m = {"version": "9.0", "build": build, "channel": channel, "notes": "n", "program": part,
             "runtime": {"folder": runtime, "name": "rt.zip", "size": 5, "sha256": "0" * 64}}
        files["/u.json"], files["/p.zip"], files["/rt.zip"] = json.dumps(m).encode(), z.read_bytes(), b"12345"
        rel = {"tag_name": f"{channel}-b{build}", "assets": [
            {"name": n, "browser_download_url": base + p}
            for n, p in (("update.json", "/u.json"), (z.name, "/p.zip"), ("rt.zip", "/rt.zip"))]}
        files["/repos/x/y/releases/latest"] = json.dumps(rel).encode()
        files["/repos/x/y/releases"] = json.dumps([rel]).encode()
    yield publish
    s.shutdown()


def install(tmp, channel="stable", build=5):
    home = tmp / "home"
    (home / "data").mkdir(parents=True)
    (home / "runtime" / "rt1").mkdir(parents=True)
    (home / "runtime" / "rt1" / "pythonw.exe").write_text("")
    (home / "versions" / "8.0-b5").mkdir(parents=True)
    (home / "current.txt").write_text("8.0-b5\nrt1\n")
    return updater.Updater(home=home, build={"repo": "x/y", "channel": channel, "build": build})


def settle(u):
    end = time.time() + 10
    while u.status not in ("idle", "installing") and time.time() < end:
        time.sleep(0.05)


def test_a_newer_build_is_offered_and_an_older_one_is_not(tmp_path, github):
    github(tmp_path, 7)
    assert install(tmp_path).check()["available"]["build"] == 7
    github(tmp_path, 5)
    u = updater.Updater(home=tmp_path / "home", build={"repo": "x/y", "channel": "stable", "build": 5})
    assert u.check()["available"] is None


def test_it_looks_by_itself_and_installs_nothing(tmp_path, github, monkeypatch):
    monkeypatch.setattr(updater, "FIRST_LOOK_S", 0.05)
    monkeypatch.setattr(updater, "EVERY_S", 0.2)
    monkeypatch.setattr(updater, "AGAIN_S", 0.1)
    u = install(tmp_path)
    before = sorted(p.name for p in u.home.rglob("*"))
    looks, look = [], u._look

    def once_offline():
        looks.append(1)
        if len(looks) == 1:
            raise OSError("no network yet")
        return look()
    monkeypatch.setattr(u, "_look", once_offline)
    github(tmp_path, 6)
    u.start()
    try:
        end = time.time() + 10
        while (len(looks) < 3 or not u.snapshot()["available"]) and time.time() < end:
            time.sleep(0.02)
        assert u.snapshot()["available"]["build"] == 6 and not u.error       # the failed look stays quiet
        assert len(looks) >= 3 and sorted(p.name for p in u.home.rglob("*") if p.name not in ("program-6.zip",)) == before
    finally:
        u.stop()


def test_nothing_published_yet_is_not_an_error(tmp_path, github):
    r = install(tmp_path).check()
    assert r["available"] is None and r["error"] == ""


def test_a_test_version_only_follows_its_own_step():
    rel = [{"tag_name": t} for t in ("stable-b90", "test-2-b80", "test-1-b7", "test-1-b12", "test-1-b9")]
    assert updater.pick(rel, "test-1")["tag_name"] == "test-1-b12"
    assert updater.pick(rel, "test-3") is None


def test_install_unpacks_beside_the_old_one_and_hands_over(tmp_path, github, monkeypatch):
    github(tmp_path, 7)
    u = install(tmp_path)
    u.check()
    handed, quits = [], []
    monkeypatch.setattr(u, "_hand_over", handed.append)
    u.install(lambda: quits.append(1))
    settle(u)
    time.sleep(0.2)
    assert u.status == "installing" and quits == [1] and handed[0]["build"] == 7
    assert (u.home / "versions" / "9.0-b7" / "app" / "main.py").read_text() == "new"
    assert (u.home / "current.txt").read_text() == "8.0-b5\nrt1\n", "only apply_update.py may switch"


def test_a_damaged_download_changes_nothing(tmp_path, github):
    github(tmp_path, 7, damage=True)
    u = install(tmp_path)
    u.check()
    u.install(lambda: pytest.fail("must not restart"))
    settle(u)
    assert u.status == "idle" and "whole" in u.error
    assert [d.name for d in (u.home / "versions").iterdir()] == ["8.0-b5"]


def test_a_new_runtime_comes_along_only_when_needed(tmp_path, github):
    github(tmp_path, 7)
    u = install(tmp_path)
    small = u.check()["available"]["size"]
    github(tmp_path, 7, runtime="rt2")
    assert u.check()["available"]["size"] == small + 5


def test_a_zip_cannot_write_outside_its_folder(tmp_path):
    z = tmp_path / "bad.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("../../evil.txt", "x")
    with pytest.raises(updater.UpdateError):
        updater.unpack(z, tmp_path / "a" / "b" / "c")
    assert not list(tmp_path.rglob("evil.txt"))


def test_a_checkout_does_not_update_itself():
    u = updater.Updater()
    assert not u.supported
    with pytest.raises(updater.UpdateError):
        u.install(lambda: None)


def test_going_back_restores_the_settings(tmp_path):
    (tmp_path / "data").mkdir()
    f = tmp_path / "data" / "settings.json"
    f.write_text("old")
    apply_update.keep_settings(tmp_path)
    f.write_text("written by the new version")
    apply_update.put_settings_back(tmp_path)
    assert f.read_text() == "old"


def test_the_users_things_come_along_and_the_cache_does_not(tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    for f in ("app/main.py", "data/settings.json", "data/sounds/a.wav", "data/webview/x", "data/ytmusic/cookie",
              "data/window.state", "samples/s.wav"):
        (old / f).parent.mkdir(parents=True, exist_ok=True)
        (old / f).write_text("x")
    new.mkdir()
    assert takeover.bring(old, new) == 3
    assert (new / "data/sounds/a.wav").exists() and not (new / "data/webview").exists()
    with pytest.raises(ValueError):
        takeover.bring(tmp_path / "nothing", new)
