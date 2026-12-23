"""JSON persistence with atomic writes and corrupted-file recovery (D57)."""

import json
import logging
import os
import shutil
import time
from pathlib import Path
from typing import Any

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
        "device": "Game",
        "duck_enabled": True, "duck_db": -8.0, "duck_threshold_db": -42.0,
        "monitor": False, "monitor_db": 0.0, "monitor_mute": False,
    },
    "discord": {                # music bot (discordbot.py)
        "token": None, "enabled": False, "gain_db": 0.0,
        "follow_user_id": None, "channel_id": None, "bitrate_kbps": 0,
    },
    "goxlr": {                  # GoXLR Utility link (goxlr.py): fader -> YouTube Music volume
        "enabled": True, "fader_channel": "Music", "sync_volume": True, "sync_mute": True,
        "native": True,         # Hellrider runs the GoXLR itself; False: the GoXLR Utility does (needs a restart)
    },
    "launcher": {               # startup manager (launcher.py)
        "goxlr": True, "close_goxlr_ui": True,
        "goxlr_path": None,
    },
    "hotkeys": {"enabled": False, "bindings": []},  # D54: off by default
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
GONE = (("music", "token"), ("music", "player"), ("launcher", "ytmusic"), ("launcher", "ytmusic_path"))


def drop_old(settings: dict) -> None:
    for part, key in GONE:
        if isinstance(settings.get(part), dict):
            settings[part].pop(key, None)


def read_settings(path: Path) -> dict[str, Any]:
    raw = load_json(path, {})
    return _merge_defaults(raw, DEFAULT_SETTINGS)


def write_settings(path: Path, settings: dict[str, Any]) -> None:
    atomic_write_json(path, settings)
