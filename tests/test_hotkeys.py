"""Hotkeys - app/hotkeys.py. The keys themselves are Windows'; what they do and
what is refused is checked here, and on Windows one real key as well."""

import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import hotkeys
from app.mixerdesk import Desk


class Engine:
    preview_on = morph_on = False

    def __init__(self):
        self.did = []

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return lambda *a: self.did.append((name, *a))


def app(exe, volume=50, **more):
    return {"exe": exe, "pid": hash(exe) % 999, "name": exe, "volume": volume, "mute": False, "active": True, "peak": 0.0, "recording": None, **more}


@pytest.fixture
def keys():
    ytm = SimpleNamespace(did=[], volume=50, muted=False, say=None)
    ytm.snapshot = lambda: {"player": {"volume": ytm.volume, "muted": ytm.muted}}
    ytm.command = lambda *a: ytm.did.append(a) or ytm.say
    desk = Desk()
    desk.update([app("discord.exe", 80), app("game.exe", 60)])
    desk.move("game.exe", "Games")
    mixer = SimpleNamespace(did=[], desk=desk)
    for name in ("set_app", "set_group", "toggle_mic"):
        setattr(mixer, name, lambda *a, n=name, **k: mixer.did.append((n, *a, k)))
    k = hotkeys.HotkeyManager(Engine(), ytm=ytm, mixer=mixer)
    yield k
    k.stop()


def test_a_combination_has_one_spelling():
    assert hotkeys.parse("<ctrl>+<alt>+1") == ("<ctrl>+<alt>+1", 3, 0x31)
    assert hotkeys.parse("<Alt>+<control>+H")[0] == "<ctrl>+<alt>+h"
    assert hotkeys.parse("<f13>") == ("<f13>", 0, 0x7C) and hotkeys.parse("<media_next>")[2] == 0xB0
    assert hotkeys.parse("<cmd>+<page_up>") == ("<win>+<page_up>", 8, 0x21)
    for bad in ("", "a", "<shift>+a", "<space>", "<ctrl>", "<ctrl>+a+b", "<ctrl>+ß", "<num_1>"):
        with pytest.raises(ValueError):
            hotkeys.parse(bad)


def test_the_music(keys):
    for how in ("toggle", "next", "previous", "like", "mute"):
        keys.do("music:" + how)
    keys.ytm.muted = True
    keys.do("music:mute")
    assert keys.ytm.did == [("playPause", None), ("next", None), ("previous", None), ("toggleLike", None), ("mute", None), ("unmute", None)]
    keys.ytm.say = "not there"
    with pytest.raises(RuntimeError, match="not there"):
        keys.do("music:next")


def test_a_held_key_keeps_going_while_the_reading_runs_behind(keys):
    for _ in range(3):
        keys.do("music:up")
    assert [d for _, d in keys.ytm.did] == [54, 58, 62]
    for _ in range(12):
        keys.do("music:up")
    assert keys.ytm.did[-1] == ("setVolume", 100)
    keys._targets.clear()                       # a while later the reading counts again
    keys.do("music:down")
    assert keys.ytm.did[-1] == ("setVolume", 46)


def test_one_app_and_a_whole_group(keys):
    keys.do("app:down:discord.exe")
    keys.do("app:mute:discord.exe")
    keys.do("app:mute:discord.exe")
    keys.do("group:up:Games")
    keys.do("group:mute:Games")
    assert keys.mixer.did == [("set_app", "discord.exe", {"volume": 76}), ("set_app", "discord.exe", {"mute": True}), ("set_app", "discord.exe", {"mute": False}),
                              ("set_group", "Games", {"volume": 64}), ("set_group", "Games", {"mute": True})]
    for gone in ("app:up:none.exe", "group:up:Browser"):
        with pytest.raises(RuntimeError):
            keys.do(gone)


def test_the_microphone(keys):
    keys.do("mic:mute")
    assert keys.mixer.did.pop()[0] == "toggle_mic"                # no GoXLR: Windows' own
    g = keys.goxlr = SimpleNamespace(connected=True, on=False, fader=True, level=lambda ch: (80, g.on))
    g.set_muted = lambda ch, on: setattr(g, "on", on) if g.fader else False
    keys.do("mic:mute")
    assert g.on and not keys.mixer.did
    keys.do("mic:mute")
    assert not g.on
    g.fader = False                                              # on no fader: it has no mute there
    keys.do("mic:mute")
    assert keys.mixer.did.pop()[0] == "toggle_mic"


def test_the_voice_changer_as_before(keys):
    for a in ("bypass", "stop-all", "preview:on", "preview:toggle", "morph:toggle", "preset:goblin", "sound:door", "scene:cave"):
        assert hotkeys.known(a)
        keys.do(a)
    assert [d[0] for d in keys.engine.did] == ["bypass", "stop_all_sounds", "set_preview", "set_preview", "set_morph", "activate_preset", "play_sound", "trigger_scene"]
    assert not any(hotkeys.known(a) for a in ("", None, "music:loud", "app:up:", "app:x:discord.exe", "run:calc"))


def test_one_wrong_row_does_not_stop_the_others(keys):
    rows = keys.rebuild(True, [{"combo": "<ctrl>+<alt>+n", "action": "music:next"}, {"combo": "<alt>+<ctrl>+N", "action": "music:like"},
                               {"combo": "q", "action": "music:next"}, {"combo": "<f13>", "action": "nothing"}, {"combo": "<f14>", "action": "mic:mute"}])
    assert [bool(r["error"]) for r in rows] == [False, True, True, True, False], rows
    assert "same key" in rows[1]["error"] and [r["action"] for r, *_ in keys._want] == ["music:next", "mic:mute"]


@pytest.mark.skipif(os.name != "nt", reason="Windows' own keys")
def test_a_real_key(keys):
    import ctypes
    user = ctypes.WinDLL("user32")

    def press():
        for up in (0, 2):
            user.keybd_event(0x87, 0, up, 0)                     # F24
        time.sleep(0.4)
    combo = [{"combo": "<f24>", "action": "music:next"}]
    other = hotkeys.HotkeyManager(Engine())
    assert keys.rebuild(True, combo)[0]["error"] == ""
    press()
    assert keys.ytm.did == [("next", None)]
    assert "another program" in other.rebuild(True, combo)[0]["error"]
    keys.pause(20)                                               # Settings listens
    press()
    keys.pause(0)
    assert len(keys.ytm.did) == 1
    press()
    assert len(keys.ytm.did) == 2
    keys.rebuild(False, combo)
    press()
    assert len(keys.ytm.did) == 2 and other.rebuild(True, combo)[0]["error"] == ""
    other.stop()
