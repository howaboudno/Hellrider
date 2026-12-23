"""app/mixerdesk.py and what Mixer does with it: rows that keep their place, groups."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import mixer as M  # noqa: E402
from app.mixerdesk import Desk, guess  # noqa: E402


def heard(exe, pid, volume=50, active=True, **more):
    return {"pid": pid, "exe": exe, "name": exe.removesuffix(".exe").title(), "volume": volume, "mute": False, "peak": 0.1 if active else 0.0, "active": active,
            "device": "System (GoXLR)", "channel": "System", "recording": None, "pinned": False, "path": "", **more}


def names(d, group=None):
    return [a["exe"] for a in d.snapshot() if group in (None, a["group"])]


@pytest.mark.parametrize("exe,path,group", [
    ("discord.exe", "", "Chat"), ("hellrider-music", "", "Music"), ("Spotify.exe", "", "Music"), ("msedge.exe", "", "Browser"), ("steam.exe", "", "Games"),
    ("anything.exe", r"D:\SteamLibrary\steamapps\common\Anything\anything.exe", "Games"), ("Thing-Win64-Shipping.exe", "", "Games"),
    ("obs64.exe", r"C:\Program Files\obs-studio\bin\obs64.exe", "Other"), ("system", "", "Other")])
def test_where_an_app_belongs(exe, path, group):
    assert guess(exe, path) == group


def test_rows_keep_their_place():
    d = Desk()
    assert d.update([heard("a.exe", 1), heard("b.exe", 2), heard("c.exe", 3)])
    assert not d.update([heard("c.exe", 3, channel="Game"), heard("a.exe", 1, active=False)])        # another device, silence, b closed
    assert names(d) == ["a.exe", "b.exe", "c.exe"]
    b = d.snapshot()[1]
    assert not b["running"] and b["pids"] == [] and b["volume"] == 50
    d.update([heard("c.exe", 3), heard("a.exe", 1), heard("aa.exe", 9), heard("b.exe", 22)])          # b is back, with another number; aa is new
    assert names(d) == ["a.exe", "b.exe", "c.exe", "aa.exe"] and d.snapshot()[1]["pids"] == [22]


def test_one_row_for_a_program_with_several_sessions():
    d = Desk()
    d.update([heard("chrome.exe", 1, 20, active=False), heard("chrome.exe", 2, 80), heard("chrome.exe", 3, None, recording="Mic")])
    (a,) = d.snapshot()
    assert a["volume"] == 80 and a["pids"] == [1, 2, 3] and a["active"] and a["recording"] == "Mic"


def test_the_group_slider_keeps_the_balance():
    d = Desk({"x.exe": "Games", "y.exe": "Games"})
    d.update([heard("x.exe", 1, 80), heard("y.exe", 2, 40), heard("other.exe", 3, 90)])
    assert d.share_out("Games", 40) == {"x.exe": 40, "y.exe": 20}
    assert d.share_out("Games", 0) == {"x.exe": 0, "y.exe": 0}
    assert d.share_out("Games", 100) == {"x.exe": 100, "y.exe": 50}                                   # nothing lost on the way
    d.update([heard("x.exe", 1, 100), heard("y.exe", 2, 100), heard("other.exe", 3, 90)])             # one moved by itself
    assert d.share_out("Games", 60) == {"x.exe": 60, "y.exe": 60}
    silent = Desk()
    silent.update([heard("other.exe", 3, 0)])
    assert silent.share_out("Other", 30) == {"other.exe": 30}


@pytest.fixture
def mixer(monkeypatch, tmp_path):
    monkeypatch.setattr("app.mixer.threading.Thread", lambda **k: type("T", (), {"start": lambda s: None})())
    monkeypatch.setattr("app.mixer.paths.DATA", tmp_path)
    m = M.Mixer()
    m.desk.update([heard("discord.exe", 1), heard("discord.exe", 2), heard("tool.exe", 3)])
    return m


def test_moving_to_another_group_is_kept(mixer, tmp_path):
    mixer.set_app("tool.exe", group="Chat")
    assert names(mixer.desk, "Chat") == ["discord.exe", "tool.exe"]
    again = M.Mixer()                                          # after a restart
    again.desk.update([heard("tool.exe", 8), heard("discord.exe", 9)])
    assert names(again.desk, "Chat") == ["discord.exe", "tool.exe"]
    assert json.loads((tmp_path / "mixer.json").read_text())["groups"] == {"tool.exe": "Chat"}


def test_a_row_and_a_group_reach_every_session(mixer):
    mixer.set_app("discord.exe", volume=30, mute=True)
    assert mixer._pending == [("volume", 1, 30), ("mute", 1, True), ("volume", 2, 30), ("mute", 2, True)]
    mixer._pending = []
    mixer.set_group("Chat", volume=10)
    assert mixer._pending == [("volume", 1, 10), ("volume", 2, 10)]
    for f in (lambda: mixer.set_app("gone.exe", volume=1), lambda: mixer.set_app("tool.exe", group="Nope"), lambda: mixer.set_group("Nope", volume=1)):
        with pytest.raises(ValueError):
            f()


def test_a_damaged_file(monkeypatch, tmp_path):
    d = Desk({"a.exe": "Nope", "b.exe": "Chat"}, "x")
    assert d.groups == {"b.exe": "Chat"} and d.order == [] and Desk([], None).groups == {}
