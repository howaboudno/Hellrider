from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP_DIR = ROOT / "app"
DATA = ROOT / "data"
SOUNDS_DIR = DATA / "sounds"
SOUNDS_ORIG_DIR = SOUNDS_DIR / "orig"
STATIC = ROOT / "static"
LOGS = ROOT / "logs"
SAMPLES = ROOT / "samples"
DOCS = ROOT / "docs"

PRESETS_BUILTIN = DATA / "presets_builtin.json"
PRESETS_USER = DATA / "presets_user.json"
SOUNDS_JSON = DATA / "sounds.json"
SETTINGS_JSON = DATA / "settings.json"
SCENES_JSON = DATA / "scenes.json"
SAMPLE_WAV = DATA / "dm_sample.wav"     # the user's recorded test line
QR_PNG = DATA / "qr.png"
LOG_FILE = LOGS / "hellrider.log"


def use_data_dir(root) -> None:
    """Re-point every data path at `root` (dev/test instances, --data)."""
    global DATA, SOUNDS_DIR, SOUNDS_ORIG_DIR, PRESETS_BUILTIN, PRESETS_USER
    global SOUNDS_JSON, SETTINGS_JSON, SCENES_JSON, QR_PNG, LOGS, LOG_FILE, SAMPLE_WAV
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
    QR_PNG = DATA / "qr.png"


def ensure_dirs() -> None:
    for p in (DATA, SOUNDS_DIR, SOUNDS_ORIG_DIR, LOGS, SAMPLES):
        p.mkdir(parents=True, exist_ok=True)
