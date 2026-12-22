"""Bring the GoXLR up: find it, attach, apply the profile (stage 3).

This is what makes the GoXLR's audio work after a boot - the Utility's job
until now. Profiles are read where the Utility keeps them, with the same
fallback: a profile that will not load is taken from the Utility's backups
folder instead.
"""

import json
import logging
import os
import shutil
import time
from pathlib import Path

from . import apply as A
from .device import GoXLR
from .. import paths
from .model import MicProfile, Profile, ProfileError
from .profile import UTILITY_DIR

log = logging.getLogger("goxlr")

OTHER_OWNERS = ("goxlr-daemon.exe", "GoXLR App.exe")


def other_owner() -> str | None:
    """The GoXLR Utility or TC-Helicon's app, if one is running - the GoXLR
    holds one conversation at a time, so then Hellrider must keep out."""
    import subprocess
    try:
        out = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, text=True,
                             timeout=10, creationflags=0x08000000).stdout.lower()
    except Exception:
        return None
    return next((n for n in OTHER_OWNERS if f'"{n.lower()}"' in out), None)


DEFAULTS = Path(__file__).parent / "defaults"             # the Utility's own starting profiles
KINDS = (("profiles", "Profiles", "*.goxlr"), ("mic-profiles", "MicProfiles", "*.goxlrMicProfile"))


def tc_folders() -> list[Path]:
    """Where TC-Helicon's app keeps its profiles (the same format)."""
    roots = [os.environ.get("USERPROFILE"), os.environ.get("OneDrive")]
    return [Path(r) / "Documents" / "GoXLR" for r in roots if r]


def home(folder=None) -> Path:
    """The folder with the GoXLR's profiles: the Utility's, if it was ever used
    on this PC. Otherwise Hellrider's own, laid out the same and filled with the
    Utility's default profiles and copies of any that TC-Helicon's app made."""
    if folder is None and (UTILITY_DIR / "config" / "settings.json").exists():
        return UTILITY_DIR
    base = Path(folder) if folder else paths.DATA / "goxlr"
    cfg = base / "config" / "settings.json"
    if not cfg.exists():
        for ours, theirs, pattern in KINDS:
            to = base / "data" / ours
            to.mkdir(parents=True, exist_ok=True)
            for src in (DEFAULTS / ours, *(d / theirs for d in ([] if folder else tc_folders()))):
                for f in src.glob(pattern):
                    if not (to / f.name).exists():
                        try:
                            shutil.copyfile(f, to / f.name)
                        except OSError as e:
                            log.warning("GoXLR: could not copy %s: %s", f.name, e)
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text('{"devices": {}}', encoding="utf-8")
        log.info("GoXLR: profiles are kept in %s", base)
    return base


def _firmware_tuple(fw: str) -> tuple:
    return tuple(int(x) for x in fw.split("."))


def load_profiles(serial: str, base=UTILITY_DIR) -> tuple[Profile, MicProfile, dict]:
    try:
        cfg = json.loads((base / "config" / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ProfileError(f"the GoXLR Utility's settings could not be read: {e}")
    dev = (cfg.get("devices") or {}).get(serial) or {}
    pdir = Path(cfg["profile_directory"]) if cfg.get("profile_directory") else base / "data" / "profiles"
    mdir = Path(cfg["mic_profile_directory"]) if cfg.get("mic_profile_directory") else base / "data" / "mic-profiles"
    backups = base / "data" / "backups"
    pname, mname = dev.get("profile") or "Default", dev.get("mic_profile") or "DEFAULT"

    def first(loader, *paths):
        last = None
        for path in paths:
            try:
                return loader(path)
            except ProfileError as e:
                log.warning("GoXLR: %s", e)
                last = e
        raise last

    p = first(Profile.load, pdir / f"{pname}.goxlr", backups / f"{pname}.goxlr")
    m = first(MicProfile.load, mdir / f"{mname}.goxlrMicProfile", backups / f"{mname}.goxlrMicProfile")
    return p, m, A.device_settings(dev)


def bring_up(transport, profiles=None, base=UTILITY_DIR) -> dict:
    """Attach to the GoXLR behind `transport` and configure it. -> what was done.
    `profiles`: (profile, mic profile, settings) - else read from the Utility's folder."""
    t0 = time.monotonic()
    g = transport if hasattr(transport, "firmware") else GoXLR(transport).attach()   # (a pretend one is ready)
    fw = g.firmware()
    serial, _made = g.serial()
    p, m, s = profiles or load_profiles(serial, base)
    steps = A.plan(p, m, s, _firmware_tuple(fw["firmware"]))
    A.run(g, steps)
    took = time.monotonic() - t0
    log.info("GoXLR %s (firmware %s) configured in %.2f s: profile %s, mic profile %s, %d commands",
             serial, fw["firmware"], took, p.name, m.name, len(steps))
    return {"goxlr": g, "serial": serial, "firmware": fw["firmware"], "profile": p.name,
            "mic_profile": m.name, "steps": len(steps), "seconds": round(took, 2),
            "loaded": (p, m, s, _firmware_tuple(fw["firmware"]))}


def go_live(transport, on_change=None, save=True, profiles=None, base=UTILITY_DIR):
    """bring_up, then keep running: buttons, faders and lights (stage 4).
    -> (Live, what bring_up did). Live.stop() saves and lets go."""
    from .live import Live
    r = bring_up(transport, profiles, base)
    p, m, s, fw = r.pop("loaded")
    live = Live(r["goxlr"], p, m, s, fw, on_change=on_change, save=save)
    transport.on_input = live.notify
    return live.start(), r
