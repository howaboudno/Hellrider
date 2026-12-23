"""The bot token on the disk: encrypted by Windows, readable for this account only."""

import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import dpapi, storage
from app.engine.engine import Engine

TOKEN = "MTIz.a-bot-token.for-this-test"


@pytest.mark.skipif(os.name != "nt", reason="Windows encrypts")
def test_windows_encrypts_and_gives_it_back():
    s = dpapi.seal(TOKEN + "é")
    assert s.startswith("dpapi:") and "bot-token" not in s and dpapi.unseal(s) == TOKEN + "é"
    assert dpapi.seal(s) == s
    assert dpapi.unseal(s[:-8] + "AAAAAAA=") is None and dpapi.unseal("dpapi:???") is None


@pytest.fixture
def box(monkeypatch):
    """Windows' part, readable while `box` is on."""
    on = {"mine": True}
    if os.name != "nt":
        monkeypatch.setattr(dpapi, "seal", lambda t: t if t.startswith("dpapi:") else "dpapi:" + t[::-1])
        monkeypatch.setattr(dpapi, "unseal", lambda t: t if not t.startswith("dpapi:") else t[6:][::-1] if on["mine"] else None)
    else:
        real = dpapi.unseal
        monkeypatch.setattr(dpapi, "unseal", lambda t: real(t) if on["mine"] or not t.startswith("dpapi:") else None)
    monkeypatch.setattr(storage, "_unreadable", {})
    return on


def stored(f):
    return json.loads(f.read_text())["discord"]["token"]


def test_a_plain_token_is_encrypted_at_the_first_write(tmp_path, box):
    f = tmp_path / "settings.json"
    f.write_text(json.dumps({"discord": {"token": TOKEN}}))
    assert storage.has_plain(f)
    s = storage.read_settings(f)
    storage.write_settings(f, s)
    assert s["discord"]["token"] == TOKEN                       # plain in memory, as the bot needs it
    assert TOKEN not in f.read_text() and stored(f).startswith("dpapi:") and not storage.has_plain(f)
    assert storage.read_settings(f)["discord"]["token"] == TOKEN
    s["discord"]["token"] = None
    storage.write_settings(f, s)
    assert stored(f) is None


def test_another_accounts_token_is_kept_until_there_is_a_new_one(tmp_path, box, monkeypatch):
    f = tmp_path / "settings.json"
    storage.write_settings(f, {"discord": {"token": TOKEN}})
    was = stored(f)
    box["mine"] = False
    s = storage.read_settings(f)
    assert s["discord"]["token"] is None and storage.lost(f, "discord", "token")
    monkeypatch.setattr(storage, "lost", lambda path, *k, real=storage.lost: real(f, *k))
    e = Engine(s)
    assert e.public_settings()["discord"]["token_lost"] is True
    storage.write_settings(f, s)
    assert stored(f) == was
    box["mine"] = True
    assert storage.read_settings(f)["discord"]["token"] == TOKEN
    storage.write_settings(f, {"discord": {"token": "new"}})
    assert not storage.lost(f, "discord", "token") and storage.read_settings(f)["discord"]["token"] == "new"


def test_the_copies_an_update_left(tmp_path, box):
    kept = tmp_path / "before-update" / "settings.json"
    kept.parent.mkdir()
    kept.write_text(json.dumps({"port": 1, "discord": {"token": TOKEN}, "music": {"token": None}}, indent=2))
    bad = tmp_path / "settings.corrupt-20260101-000000.json"
    bad.write_text('{"discord": {"token": "' + TOKEN + '", ')
    storage.seal_copies(tmp_path)
    assert TOKEN not in kept.read_text() + bad.read_text()
    assert storage.read_settings(kept)["discord"]["token"] == TOKEN and json.loads(kept.read_text())["port"] == 1
    was = kept.read_text()
    storage.seal_copies(tmp_path)
    assert kept.read_text() == was and not list(tmp_path.rglob("*.tmp"))


def test_the_settings_file_starts_no_other_program():
    from app.launcher import Launcher
    ours = r"D:\GoXLR\goxlr-daemon.exe"
    assert Launcher({"goxlr_path": ours}).cfg["goxlr_path"] == ours
    assert Launcher({"goxlr_path": r"C:\Windows\System32\cmd.exe"}).cfg["goxlr_path"] is None
    assert Launcher({"goxlr_path": ours}).configure({"goxlr_path": r"C:\evil\goxlr-daemon.exe", "goxlr": False}) == \
        {"goxlr": False, "close_goxlr_ui": True, "goxlr_path": ours}
