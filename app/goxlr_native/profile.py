"""Reading the GoXLR Utility's profile files (stage 2, the reading half).

  <name>.goxlr             a zip: profile.xml + the scribble PNGs
  <name>.goxlrMicProfile   plain XML

Both are TC-Helicon's "ValueTree" XML: every setting is an attribute of an
element named after its part (mixerTree, muteChat, FaderMeter0, ...). This
reads them into {element name: {attribute: text}} and leaves the meaning to
the code that turns them into commands (stage 3, ported from the Utility's
profile/ and daemon/src/profile.rs, mic_profile.rs).

The Utility keeps these in %APPDATA%\\GoXLR-on-Linux\\GoXLR-Utility\\data, and
its config\\settings.json says which profile each device uses - read here
too, so the switch-over needs no copying and the Utility stays a fallback.
"""

import json
import os
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

UTILITY_DIR = Path(os.path.expandvars(r"%APPDATA%\GoXLR-on-Linux\GoXLR-Utility"))


def _tree(root: ET.Element) -> dict:
    """Every element by tag (first one wins, as the Utility reads them), with
    nested elements flattened in: submixerTree's monitorTree is just
    "monitorTree"."""
    out = {"_root": dict(root.attrib)}
    for el in root.iter():
        if el is root:
            continue
        out.setdefault(el.tag, dict(el.attrib))
    return out


def read_profile(path) -> dict:
    with zipfile.ZipFile(path) as z:
        return _tree(ET.fromstring(z.read("profile.xml")))


def read_mic_profile(path) -> dict:
    return _tree(ET.parse(path).getroot())


def utility_choice(serial: str | None = None, base: Path = UTILITY_DIR) -> dict:
    """Which profile and mic profile the Utility applies to a device:
    {profile, mic_profile, profile_path, mic_profile_path} (None if unknown)."""
    try:
        cfg = json.loads((base / "config" / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    devs = cfg.get("devices") or {}
    d = devs.get(serial) if serial else None
    if d is None and devs:
        d = next(iter(devs.values()))
    if not d:
        return {}
    dirs = cfg.get("profile_directory"), cfg.get("mic_profile_directory")
    pdir = Path(dirs[0]) if dirs[0] else base / "data" / "profiles"
    mdir = Path(dirs[1]) if dirs[1] else base / "data" / "mic-profiles"
    p, m = d.get("profile"), d.get("mic_profile")
    return {"profile": p, "mic_profile": m,
            "profile_path": pdir / f"{p}.goxlr" if p else None,
            "mic_profile_path": mdir / f"{m}.goxlrMicProfile" if m else None}
