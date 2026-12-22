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


def _plugins() -> Path | None:
    base = os.environ.get("APPDATA")
    p = Path(base) / "ulanzi" / "UlanziDeck" / "Plugins" if base else None
    return p if p and p.exists() else None


def _version(folder: Path) -> str | None:
    try:
        return json.loads((folder / "manifest.json").read_text(encoding="utf-8"))["Version"]
    except (OSError, ValueError, KeyError):
        return None


def snapshot() -> dict:
    where = _plugins()
    return {"deck": where is not None, "installed": _version(where / NAME) if where else None, "version": _version(SOURCE)}


def install() -> str | None:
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
    return None
