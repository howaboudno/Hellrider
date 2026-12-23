"""GoXLR Utility link: JSON-patch state tracking, the channels' levels, setting one."""

import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.goxlr import GoXLRLink, _apply_patch, clean


def make(status, **cfg):
    link = GoXLRLink.__new__(GoXLRLink)          # no websocket thread
    link.cfg = clean(cfg)
    link.sent, link.told = [], []
    link.command = link.sent.append
    link.on_change = lambda: link.told.append(1)
    link.status = status
    link.serial = None
    link.connected = True
    link.error = ""
    link.version = 0
    link._seen = None
    return link


STATUS = {"mixers": {"S1": {
    "hardware": {"device_type": "Mini"},
    "fader_status": {"A": {"channel": "Mic", "mute_state": "Unmuted"},
                     "C": {"channel": "Music", "mute_state": "Unmuted"}},
    "levels": {"volumes": {"Mic": 106, "Music": 71}},
    "mic_status": {"noise_gate": {"threshold": -40}},
    "profile_name": "My profile", "mic_profile_name": "Best settings 2026",
}}}


def test_levels_follow_the_device():
    link = make(copy.deepcopy(STATUS))
    link._sync_from_status()
    assert link.levels() == {"Mic": [42, False, "A"], "Music": [28, False, "C"]} and link.level("Music") == (28, False)
    _apply_patch(link.status, [{"op": "replace", "path": "/mixers/S1/levels/volumes/Music", "value": 255},
                               {"op": "replace", "path": "/mixers/S1/fader_status/C/mute_state", "value": "MutedToAll"}])
    link._sync_from_status()
    assert link.level("Music") == (100, True) and link.level("Game") is None and len(link.told) == 2
    link._sync_from_status()
    assert len(link.told) == 2                                       # nothing new, nothing said
    snap = link.snapshot()
    assert snap["levels"]["Music"] == [100, True, "C"] and snap["faders"] == {"A": "Mic", "C": "Music"}
    link.connected = False
    assert link.level("Music") is None


def test_setting_a_level_and_a_mute():
    link = make(copy.deepcopy(STATUS))
    link.set_level("Music", 40)
    assert link.set_muted("Music", True) and link.set_muted("Music", False) and not link.set_muted("Game", True)
    assert link.sent == [{"SetVolume": ["Music", 102]}, {"SetFaderMuteState": ["C", "MutedToAll"]}, {"SetFaderMuteState": ["C", "Unmuted"]}]
    assert clean({"fader_channel": "Bogus", "native": 0}) == {"native": False}
