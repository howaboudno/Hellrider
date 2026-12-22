"""GoXLR Utility link: JSON-patch state tracking and fader -> volume/mute mapping."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.goxlr import GoXLRLink, _apply_patch, clean


def make(status, **cfg):
    seen = {"vol": [], "mute": []}
    link = GoXLRLink.__new__(GoXLRLink)          # no websocket thread
    link.cfg = clean(cfg)
    link.on_volume = seen["vol"].append
    link.on_mute = seen["mute"].append
    link.on_change = lambda: None
    link.status = status
    link.serial = None
    link.connected = True
    link.error = ""
    link.version = 0
    link.fader_value = None
    link.fader_muted = None
    link._last_sent_pct = None
    return link, seen


STATUS = {"mixers": {"S1": {
    "hardware": {"device_type": "Mini"},
    "fader_status": {"A": {"channel": "Mic", "mute_state": "Unmuted"},
                     "C": {"channel": "Music", "mute_state": "Unmuted"}},
    "levels": {"volumes": {"Mic": 106, "Music": 71}},
    "mic_status": {"noise_gate": {"threshold": -40}},
    "profile_name": "My profile", "mic_profile_name": "Best settings 2026",
}}}


def test_initial_sync_and_patches():
    import copy
    link, seen = make(copy.deepcopy(STATUS))
    link._sync_from_status()
    assert seen["vol"] == [28] and seen["mute"] == [False]           # 71/255 -> 28 %
    _apply_patch(link.status, [{"op": "replace", "path": "/mixers/S1/levels/volumes/Music", "value": 255}])
    link._sync_from_status()
    assert seen["vol"][-1] == 100
    _apply_patch(link.status, [{"op": "replace", "path": "/mixers/S1/fader_status/C/mute_state", "value": "MutedToAll"}])
    link._sync_from_status()
    assert seen["mute"][-1] is True
    # other channels are ignored; same value is not re-sent
    n = len(seen["vol"])
    _apply_patch(link.status, [{"op": "replace", "path": "/mixers/S1/levels/volumes/Mic", "value": 10},
                               {"op": "replace", "path": "/mixers/S1/levels/volumes/Music", "value": 255}])
    link._sync_from_status()
    assert len(seen["vol"]) == n
    snap = link.snapshot()
    assert snap["fader"] == "C" and snap["percent"] == 100 and snap["fader_muted"] is True
    assert snap["faders"] == {"A": "Mic", "C": "Music"}


def test_disabled_link_tracks_but_does_not_drive():
    import copy
    link, seen = make(copy.deepcopy(STATUS), enabled=False)
    link._sync_from_status()
    assert seen["vol"] == [] and link.fader_value == 71
    assert clean({"fader_channel": "Bogus"})["fader_channel"] == "Music"
