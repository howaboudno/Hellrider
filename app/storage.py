"""JSON persistence with atomic writes and corrupted-file recovery (D57)."""

import json
import logging
import os
import re
import shutil
import time
from pathlib import Path
from typing import Any

from . import dpapi

log = logging.getLogger("storage")

# Set by load_json when a file fails to parse, so the UI can warn (D57).
recovered_files: list[str] = []


def atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def load_json(path: Path, default: Any) -> Any:
    """Load JSON; on corruption, back the bad file up and return defaults."""
    if not path.exists():
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        backup = path.with_name(
            f"{path.stem}.corrupt-{time.strftime('%Y%m%d-%H%M%S')}{path.suffix}"
        )
        try:
            shutil.copy2(path, backup)
        except OSError:
            pass
        log.error("Failed to parse %s (%s). Backed up to %s, using defaults.",
                  path.name, e, backup.name)
        recovered_files.append(path.name)
        return default


# ---------------------------------------------------------------- settings

DEFAULT_SETTINGS: dict[str, Any] = {
    "devices": {"capture": None, "broadcast": None, "monitor": None},  # None = auto
    "block_size": 256,
    "safe_mode": False,
    "gains": {  # dB
        "broadcast_voice": 0.0,
        "broadcast_sounds": 0.0,
        "monitor_voice": 0.0,
        "monitor_sounds": 0.0,
    },
    "preview_mode": "private",  # 'private' | 'live'  (D49)
    "exclusive": False,         # WASAPI exclusive on mic + cable (low latency)
    "crossfade_ms": 15,         # default voice switch fade
    "morph_ms": 1000,           # fade used while MORPH is on
    "gate": {                   # mic noise gate (engine/gate.py)
        "enabled": False, "threshold_db": -45.0, "attack_ms": 5.0,
        "hold_ms": 120.0, "release_ms": 150.0, "floor_db": -80.0,
    },
    "music": {                  # YouTube Music -> the music bot (engine/music.py, player.py)
        "level": 60, "muted": False,      # the user's own, where no GoXLR channel is it (ownlevel.py)
        "duck_enabled": True, "duck_db": -8.0, "duck_threshold_db": -42.0,
    },
    "discord": {                # music bot (discordbot.py)
        "token": None, "enabled": False, "gain_db": 0.0,
        "follow_user_id": None, "channel_id": None, "bitrate_kbps": 0,
    },
    "goxlr": {
        "native": True,         # Hellrider runs the GoXLR itself; False: the GoXLR Utility does (needs a restart)
    },
    "launcher": {               # startup manager (launcher.py)
        "goxlr": True, "close_goxlr_ui": True,
        "goxlr_path": None,
    },
    "hotkeys": {"enabled": False, "bindings": []},  # D54: off by default
    "deck": {"icons": "lucide", "theme": None},     # the icons, and the deck's colours (deckplugin.py)
    "autostart": False,
    "notify_corrections": True, # toast on clock-correction storms (Settings → System)
    "port": 8787,
}


def _merge_defaults(data: dict, defaults: dict) -> dict:
    out = dict(defaults)
    for k, v in (data or {}).items():
        if k in defaults and isinstance(defaults[k], dict) and isinstance(v, dict):
            out[k] = {**defaults[k], **v}
        else:
            out[k] = v
    return out


# up to 4.2 the YouTube Music Desktop app could play the music
GONE = (("music", "token"), ("music", "player"), ("launcher", "ytmusic"), ("launcher", "ytmusic_path"),
        ("music", "device"), ("music", "monitor"), ("music", "monitor_db"), ("music", "monitor_mute"),
        ("goxlr", "enabled"), ("goxlr", "fader_channel"), ("goxlr", "sync_volume"), ("goxlr", "sync_mute"))


def drop_old(settings: dict) -> None:
    for part, key in GONE:
        if isinstance(settings.get(part), dict):
            settings[part].pop(key, None)


# encrypted in the file, plain in memory (dpapi.py)
SEALED = (("discord", "token"),)
_unreadable: dict[tuple, str] = {}      # (file, part, key) -> what stays in the file until there is a new one


def read_settings(path: Path) -> dict[str, Any]:
    raw = load_json(path, {})
    out = _merge_defaults(raw, DEFAULT_SETTINGS)
    for part, key in SEALED:
        v = out[part].get(key) if isinstance(out.get(part), dict) else None
        if isinstance(v, str) and v.startswith(dpapi.MARK):
            text = dpapi.unseal(v)
            if text is None:
                log.error("%s.%s was encrypted by another Windows account or PC", part, key)
                _unreadable[(str(path), part, key)] = v
            out[part] = {**out[part], key: text}
    return out


def write_settings(path: Path, settings: dict[str, Any]) -> None:
    out = dict(settings)
    for part, key in SEALED:
        if not isinstance(out.get(part), dict):
            continue
        v, at = out[part].get(key), (str(path), part, key)
        if isinstance(v, str) and v:
            _unreadable.pop(at, None)
            out[part] = {**out[part], key: dpapi.seal(v)}
        elif at in _unreadable:
            out[part] = {**out[part], key: _unreadable[at]}
    atomic_write_json(path, out)


def lost(path: Path, part: str, key: str) -> bool:
    """There is one, but this Windows account cannot read it."""
    return (str(path), part, key) in _unreadable


def has_plain(path: Path) -> bool:
    """A file from before 4.4, with a secret anybody can read."""
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return any(isinstance(d.get(p), dict) and isinstance(d[p].get(k), str) and not d[p][k].startswith(dpapi.MARK) for p, k in SEALED)
    except (OSError, ValueError, AttributeError):
        return False


def seal_copies(data: Path) -> None:
    """The copies of the settings that an update or a damaged file left behind.
    Only once this version has proved itself: going back needs them as they were."""
    for f in [data / "before-update" / "settings.json", *data.glob("settings.corrupt-*.json")]:
        try:
            was = f.read_text(encoding="utf-8")
            now = re.sub(r'("token"\s*:\s*")([^"\\]+)(")', lambda m: m[1] + dpapi.seal(m[2]) + m[3], was)
            if now != was:
                tmp = f.with_name(f.name + ".tmp")
                tmp.write_text(now, encoding="utf-8")
                os.replace(tmp, f)
                log.info("encrypted the token in %s", f.name)
        except (OSError, ValueError) as e:
            if f.exists():
                log.warning("%s: %s", f.name, e)
