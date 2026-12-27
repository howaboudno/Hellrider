"""Settings defaults stay in step with the modules that validate them, and
small helpers that have no other home."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import deckplugin, storage
from app.engine import gate, music
from app import discordbot, goxlr, launcher


def test_default_settings_match_module_defaults():
    d = storage.DEFAULT_SETTINGS
    assert d["gate"] == gate.DEFAULTS
    assert {k: v for k, v in d["music"].items() if k not in ("level", "muted", "apart")} == music.DEFAULTS
    assert d["discord"] == discordbot.DEFAULTS
    assert d["goxlr"] == goxlr.DEFAULTS
    assert d["launcher"] == launcher.DEFAULTS
    assert deckplugin.clean(d["deck"]) == d["deck"] == deckplugin.clean({"icons": "../x", "theme": "pink"})
    # every section survives a clean() round trip unchanged
    assert gate.clean(d["gate"]) == d["gate"] and music.clean(d["music"]).items() <= d["music"].items()
    assert discordbot.clean(d["discord"]) == d["discord"] and goxlr.clean(d["goxlr"]) == d["goxlr"]
    assert launcher.clean(d["launcher"]) == d["launcher"]


def test_settings_merge_keeps_unknown_and_fills_new(tmp_path):
    p = tmp_path / "settings.json"
    storage.atomic_write_json(p, {"port": 9000, "music": {"gain_db": -3.0}, "extra": 1})
    s = storage.read_settings(p)
    assert s["port"] == 9000 and s["extra"] == 1
    assert s["music"]["gain_db"] == -3.0 and s["music"]["duck_db"] == -8.0     # new keys filled in
    assert s["gate"] == gate.DEFAULTS


def test_corrupt_settings_are_backed_up(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text("{not json", encoding="utf-8")
    s = storage.read_settings(p)
    assert s["port"] == 8787
    assert any(f.name.startswith("settings.corrupt-") for f in tmp_path.iterdir())
    assert "settings.json" in storage.recovered_files


def test_mixer_pending_queue_is_per_pid():
    from app.mixer import Mixer
    m = Mixer()
    m.set_volume(5, 40); m.set_mute(7, True); m.set_volume(5, 60); m.set_volume(9, 200)
    assert m._take_pending(5) == [("volume", 5, 40), ("volume", 5, 60)]
    assert m._pending == [("mute", 7, True), ("volume", 9, 100)]            # clamped, others kept
    assert m._take_pending(1) == [] and len(m._pending) == 2


def test_what_the_desktop_app_needed_is_dropped():
    s = {"music": {"token": "t", "player": "desktop", "duck_db": -6}, "launcher": {"ytmusic": True, "goxlr": True}, "discord": {"token": "keep"}}
    storage.drop_old(s)
    assert s == {"music": {"duck_db": -6}, "launcher": {"goxlr": True}, "discord": {"token": "keep"}}
