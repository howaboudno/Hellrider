"""app/pins.py: which taskbar pins are looked at, and when. The repair itself
runs on a real install in tests/setup/try_setup.py."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import paths, pins  # noqa: E402


def test_only_shortcuts_to_the_window_program_are_suspect(tmp_path):
    (tmp_path / "ansi.lnk").write_bytes(b"\0x\\bin\\HellriderWindow.exe\0")
    (tmp_path / "wide.lnk").write_bytes("x\\bin\\HellriderWindow.exe".encode("utf-16-le"))
    (tmp_path / "Firefox.lnk").write_bytes(b"firefox.exe")
    (tmp_path / "good.lnk").write_bytes(b"\\Hellrider\\Hellrider.exe")
    assert sorted(f.name for f in pins.suspects(tmp_path)) == ["ansi.lnk", "wide.lnk"]


def test_a_checkout_touches_no_pins(monkeypatch):
    monkeypatch.setattr(pins, "folder", lambda: 1 / 0)
    assert not paths.INSTALLED and pins.repair() == []


def test_no_suspect_no_powershell(tmp_path, monkeypatch):
    (tmp_path / "Hellrider.exe").write_bytes(b"")
    monkeypatch.setattr(paths, "INSTALLED", True)
    monkeypatch.setattr(paths, "HOME", tmp_path)
    monkeypatch.setattr(paths, "DATA", tmp_path / "data")
    monkeypatch.setattr(pins, "folder", lambda: tmp_path)
    monkeypatch.setattr(pins.subprocess, "run", lambda *a, **k: 1 / 0)
    assert pins.repair() == []
