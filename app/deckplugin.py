"""Hellrider's keys for an Ulanzi deck, put in place from Settings > System:
an installed Hellrider has no command line to run tools/install_ulanzi_plugin.py
from. The version that was there is kept in data/deck-plugin-before."""

import json
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import paths

log = logging.getLogger("deck")

ROOT = Path(__file__).resolve().parent.parent
NAME = "com.hellrider.ulanzideck.ulanziPlugin"
SOURCE = ROOT / "tools" / "ulanzi-plugin" / NAME
DISCORD = "com.hellrider.discord.ulanziPlugin"       # the separate Discord keys; only kept up to date where they are


def _plugins() -> Path | None:
    base = os.environ.get("APPDATA")
    p = Path(base) / "ulanzi" / "UlanziDeck" / "Plugins" if base else None
    return p if p and p.exists() else None


def _version(folder: Path) -> str | None:
    try:
        return json.loads((folder / "manifest.json").read_text(encoding="utf-8"))["Version"]
    except (OSError, ValueError, KeyError):
        return None


def _key_file() -> Path | None:
    where = _plugins()
    return where / NAME / "plugin" / "key.js" if where and (where / NAME / "plugin").is_dir() else None


def _keys(f: Path | None) -> dict:
    """What key.js says: the port of each Hellrider here, and its key."""
    try:
        d = json.loads(f.read_text(encoding="utf-8").split("=", 1)[1].strip().rstrip(";"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError, IndexError, AttributeError):
        return {}


def has_key(key: str) -> bool:
    return key in _keys(_key_file()).values()


def give_key(key: str, port: int) -> None:
    """Lets the keys on the deck in (app/guard.py). The plugin reads this file
    when it starts and whenever it is refused, so a new key needs no restart."""
    f = _key_file()
    if f is None or _keys(f).get(str(port)) == key:
        return
    try:
        tmp = f.with_name("key.js.tmp")
        tmp.write_text(f"window.HELLRIDER_KEYS = {json.dumps({**_keys(f), str(port): key})};\n", encoding="utf-8")
        os.replace(tmp, f)
        log.info("the deck has its key")
    except OSError as e:
        log.warning("the deck did not get its key: %s", e)


def snapshot() -> dict:
    where = _plugins()
    d = {"deck": where is not None, "installed": _version(where / NAME) if where else None, "version": _version(SOURCE)}
    there, new = _version(where / DISCORD) if where else None, _version(SOURCE.with_name(DISCORD))
    if there and new and not (where / DISCORD).is_symlink():
        d["discord"] = {"installed": there, "version": new}
    return d


def _update_discord(there: Path) -> str | None:
    """New program files in the Discord keys that are on the deck; their pictures stay."""
    if _version(there) is None or there.is_symlink():
        return None
    try:
        kept = paths.DATA / "discord-plugin-before"
        shutil.rmtree(kept, ignore_errors=True)
        shutil.copytree(there, kept)
        for name in ("plugin", "property-inspector", "package.json", "README.md", "manifest.json"):      # the version last
            src = SOURCE.with_name(DISCORD) / name
            (shutil.copytree(src, there / name, dirs_exist_ok=True) if src.is_dir() else shutil.copy2(src, there / name))
    except OSError as e:
        return f"The Discord keys could not be updated: {e}"
    return None


def install(key: str = "", port: int = 8787) -> str | None:
    """An error, or None. UlanziDeck reads its plugins when it starts."""
    where = _plugins()
    if where is None:
        return "The UlanziDeck app is not installed on this PC"
    there = where / NAME
    if there.is_symlink():
        return "The deck uses the keys of a Hellrider folder directly (a link), so there is nothing to install"
    if there.exists():
        kept = paths.DATA / "deck-plugin-before"
        shutil.rmtree(kept, ignore_errors=True)
        try:
            shutil.copytree(there, kept)
        except OSError as e:
            return f"The keys that are there could not be kept first: {e}"
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "install_ulanzi_plugin.py"), "--only", "desk"], capture_output=True,
                       text=True, timeout=120, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    log.info("deck plugin: %s", (r.stdout or r.stderr).strip()[-300:])
    if r.returncode:
        return ((r.stderr or r.stdout).strip().splitlines() or ["The installer stopped"])[-1]
    if key:
        give_key(key, port)
    return _update_discord(where / DISCORD)
