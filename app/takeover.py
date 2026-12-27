"""Bring the user's things from a Hellrider that is already on this PC.

    python -m app.takeover --from C:\\path\\to\\Hellrider     (Hellrider-Setup.exe runs this)

Copies data/ and samples/ into this install and changes nothing in the old
folder. What the old one can make again, or what belongs to one install only
(the page's cache, the window's place, leftovers of an update), stays behind.
"""

import argparse
import re
import shutil
import sys
from pathlib import Path

from . import paths

NOT_MOVED = re.compile(r"(presets_builtin\.json|qr\.png|keys\.json|google\.json|restart\.json|window\.state|logon-task-before\.xml|tidied\.txt|"
                       r"update-result\.json|(webview|ytmusic|before-update|update-download|logs|switchover)(/.*)?|"
                       r".*\.tmp|.*\.corrupt-.*)\Z", re.I)


def is_hellrider(folder: Path) -> bool:
    return (folder / "data").is_dir() and ((folder / "app" / "main.py").exists() or (folder / "current.txt").exists())


def bring(old: Path, home: Path) -> int:
    """-> how many files came along."""
    old, home = Path(old).resolve(), Path(home).resolve()
    if old == home:
        return 0
    if not is_hellrider(old):
        raise ValueError(f"There is no Hellrider in {old}.")
    n = 0
    for part in ("data", "samples"):
        src = old / part
        if not src.is_dir():
            continue
        for f in sorted(src.rglob("*")):
            rel = f.relative_to(src)
            if not f.is_file() or (part == "data" and NOT_MOVED.match(rel.as_posix())):
                continue
            dst = home / part / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, dst)
            n += 1
    return n


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="old", required=True)
    a = ap.parse_args()
    if (paths.HOME / "data" / "settings.json").exists():
        print("this install has its own settings already")
        return 0
    try:
        print(f"{bring(Path(a.old), paths.HOME)} files copied")
        return 0
    except (OSError, ValueError) as e:
        print(e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
