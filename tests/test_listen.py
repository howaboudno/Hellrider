"""app/listen.py: the output and master volume in the top bar."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.listen import Listening  # noqa: E402


class Mixer:
    def __init__(self, name=None, volume=70, mute=False):
        self.listening = name and {"id": "d1", "name": name, "volume": volume, "mute": mute}
        self.sent = []

    def set_device_volume(self, device, volume):
        self.sent.append(("volume", device, volume))

    def set_device_mute(self, device, on):
        self.sent.append(("mute", device, on))


class GoXLR:
    def __init__(self, connected=True, level=60):
        self.connected, self.at = connected, level

    def level(self, channel):
        return (self.at, False) if channel == "Headphones" else None

    def set_level(self, channel, percent):
        assert channel == "Headphones"
        self.at = percent


def test_the_goxlr_headphones_while_windows_plays_to_the_goxlr():
    m, g = Mixer("System (TC-HELICON GoXLR Mini)"), GoXLR()
    out = Listening(m, g)
    assert out.snapshot() == {"name": "GoXLR headphones", "volume": 60, "muted": False, "goxlr": True}
    out.set(35)
    assert g.at == 35 and m.sent == []
    out.set(mute=True)
    assert g.at == 0 and out.snapshot()["muted"]
    out.set(mute=True)
    out.set(mute=False)
    assert g.at == 35
    out.set(400)
    assert g.at == 100


@pytest.mark.parametrize("goxlr,name", [(None, "Speakers (Realtek)"), (GoXLR(False), "System (GoXLR)"), (GoXLR(), "Speakers (Realtek)")])
def test_windows_own_volume_otherwise(goxlr, name):
    m = Mixer(name, mute=True)
    out = Listening(m, goxlr)
    assert out.snapshot() == {"name": name, "volume": 70, "muted": True, "goxlr": False}
    out.set(20)                                            # turning it up means wanting to hear it
    assert m.sent == [("volume", "d1", 20), ("mute", "d1", False)]


def test_nothing_to_listen_on():
    out = Listening(Mixer(), None)
    assert out.snapshot() is None
    with pytest.raises(ValueError):
        out.set(10)
