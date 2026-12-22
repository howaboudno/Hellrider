"""Build the full Hellrider for a friend with a similar desk: one zip.

    .venv\\Scripts\\python tools\\package_friend.py          -> ..\\Hellrider-vX.Y.zip

Everything except what belongs to this desk: no settings, tokens, sounds,
voices or logs (data\\ goes out with the 22 built-in voices only), no
Ulanzi deck plugins, no tests. Only files git knows about are considered, so
nothing private can slip in by lying around; then the result is searched for
this desk's secrets and the build is refused if one turns up.

Nothing here touches the installation it is built from: it only reads.
(tools/package_lite.py builds the cut-down edition.)
"""

import argparse
import getpass
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import VERSION  # noqa: E402

TREES = ("app/", "static/")
FILES = ["install.bat", "run.bat", "update.bat", "tools/update.ps1", "CHANGELOG.md", "data/presets_builtin.json",
         "tools/stop.ps1", "tools/boot.pyw", "tools/check_setup.py", "tools/devices.py",
         "docs/user-guide.md", "docs/voice-editing.md", "docs/troubleshooting.md", "docs/settings.md"]
FRIEND = {"docs/friend/START HERE.txt": "START HERE.txt", "docs/friend/setup.md": "docs/setup.md",
          "docs/friend/LICENSES.txt": "LICENSES.txt"}
CRLF = {".bat", ".txt", ".ps1"}


def contents() -> dict[str, bytes]:
    known = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z"], capture_output=True, check=True,
                           encoding="utf-8").stdout.split("\0")
    out = {p: (ROOT / p).read_bytes() for p in known if p.startswith(TREES)}
    if not any(p.endswith(".goxlr") for p in out):
        raise SystemExit("the GoXLR starting profiles are missing")
    for p in FILES:
        if p not in known:
            raise SystemExit(f"{p} is not in git")
        out[p] = (ROOT / p).read_bytes()
    for src, dst in FRIEND.items():
        out[dst] = (ROOT / src).read_bytes()
    need = [ln for ln in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.startswith("pytest")]
    out["requirements.txt"] = ("\n".join(need) + "\n").encode()
    for p in out:
        if Path(p).suffix in CRLF:
            out[p] = out[p].replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    return out


def secrets() -> list[str]:
    """Every token, id and path of this desk that must not leave it."""
    found = [getpass.getuser()]
    try:                          # one word per line, kept out of git
        found += (ROOT / "data" / "private_words.txt").read_text(encoding="utf-8").split()
    except OSError:
        pass

    def walk(v, key=""):
        if isinstance(v, dict):
            for k, x in v.items():
                walk(x, k)
        elif isinstance(v, list):
            for x in v:
                walk(x, key)
        elif v and re.search(r"token|secret|password|_id$", key) and len(str(v)) >= 8:
            found.append(str(v))

    try:
        walk(json.loads((ROOT / "data" / "settings.json").read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    try:                                                # the Google sign-in (app/ytaccount.py)
        walk(json.loads((ROOT / "data" / "google.json").read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    return found


def check(files: dict[str, bytes]) -> None:
    for name, body in files.items():
        low = body.lower()
        for s in secrets():
            if s.lower().encode() in low:
                raise SystemExit(f"refused: {name} holds something of this desk ({s[:3]}...)")
    for name in files:
        if name.startswith("data/") and name != "data/presets_builtin.json":
            raise SystemExit(f"refused: {name}")


def main():
    ap = argparse.ArgumentParser(description="Build the Hellrider package for a friend")
    ap.add_argument("--out", default=str(ROOT.parent), help="folder for the zip; default beside this one")
    a = ap.parse_args()
    files = contents()
    check(files)
    path = Path(a.out).resolve() / f"Hellrider-v{VERSION}.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(files):
            z.writestr(f"Hellrider/{name}", files[name])
    print(f"{path}: {len(files)} files, {path.stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
