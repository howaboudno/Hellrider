"""Where everything is.

ROOT is the program: app/, static/, tools/. HOME is where the user's things
live: data/, samples/, logs/. For a checkout or an unzipped copy they are the
same folder. Installed by Hellrider-Setup.exe the program sits in
HOME/versions/<version>/, so that an update is a new folder beside the old
one and never touches what the user made (app/updater.py).
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOME = ROOT.parent.parent if (ROOT.parent.name == "versions" and (ROOT / "build.json").exists()) else ROOT
INSTALLED = HOME != ROOT
APP_DIR = ROOT / "app"
DATA = HOME / "data"
SOUNDS_DIR = DATA / "sounds"
SOUNDS_ORIG_DIR = SOUNDS_DIR / "orig"
STATIC = ROOT / "static"
LOGS = HOME / "logs"
SAMPLES = HOME / "samples"
DOCS = ROOT / "docs"

PRESETS_BUILTIN = ROOT / "data" / "presets_builtin.json"
PRESETS_USER = DATA / "presets_user.json"
SOUNDS_JSON = DATA / "sounds.json"
SETTINGS_JSON = DATA / "settings.json"
SCENES_JSON = DATA / "scenes.json"
SAMPLE_WAV = DATA / "dm_sample.wav"     # the user's recorded test line
LOG_FILE = LOGS / "hellrider.log"


def is_real() -> bool:
    """The install in use, not a --data dev or test copy. Only that one may
    touch the GoXLR, the logon task or YouTube Music's own settings."""
    return DATA == HOME / "data"


def build() -> dict:
    """What tools/setup/build.py wrote beside the program: channel, build
    number, runtime. Empty for a checkout."""
    try:
        d = json.loads((ROOT / "build.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def is_test() -> bool:
    """A test version, which installs beside the daily one."""
    return build().get("channel", "stable") != "stable"


def name() -> str:
    """What the window, the tray and the taskbar call this copy."""
    return "Hellrider Test" if is_test() else "Hellrider"


def use_data_dir(root) -> None:
    """Re-point every data path at `root` (dev/test instances, --data)."""
    global DATA, SOUNDS_DIR, SOUNDS_ORIG_DIR, PRESETS_BUILTIN, PRESETS_USER
    global SOUNDS_JSON, SETTINGS_JSON, SCENES_JSON, LOGS, LOG_FILE, SAMPLE_WAV
    DATA = Path(root).resolve()
    LOGS = DATA / "logs"            # a dev instance must not write the real log
    LOG_FILE = LOGS / "hellrider.log"
    SOUNDS_DIR = DATA / "sounds"
    SOUNDS_ORIG_DIR = SOUNDS_DIR / "orig"
    PRESETS_BUILTIN = DATA / "presets_builtin.json"
    PRESETS_USER = DATA / "presets_user.json"
    SOUNDS_JSON = DATA / "sounds.json"
    SETTINGS_JSON = DATA / "settings.json"
    SCENES_JSON = DATA / "scenes.json"
    SAMPLE_WAV = DATA / "dm_sample.wav"


def ensure_dirs() -> None:
    for p in (DATA, SOUNDS_DIR, SOUNDS_ORIG_DIR, LOGS, SAMPLES):
        p.mkdir(parents=True, exist_ok=True)
