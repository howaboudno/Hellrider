"""Build the Lite edition into a folder of its own (and a zip beside it).

    .venv\\Scripts\\python tools\\package_lite.py                 -> ..\\Hellrider-Lite
    .venv\\Scripts\\python tools\\package_lite.py --out D:\\Lite --port 8799 --no-zip

The package is a COMPLETE, standalone Hellrider: same engine, same UI, its
own `data\\` and its own virtual environment once the friend runs
install.bat. It carries a `lite.flag`, which is what makes the app leave out
YouTube Music, the Discord bot, the GoXLR link and the session routines -
voices, sounds and the Windows mixer are what is left.

Nothing here touches the installation it is built from: it only reads.
"""

import argparse
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import VERSION  # noqa: E402

# what a Lite install needs, straight from this source tree
TREES = ["app", "static"]
FILES = ["install.bat", "run.bat", "update.bat", "tools/update.ps1", "tools/stop.ps1", "tools/boot.pyw", "data/presets_builtin.json",
         "docs/voice-editing.md", "docs/troubleshooting.md"]
# the Lite-only wording (docs/lite/*) lands where a friend will look for it
LITE_FILES = {"docs/lite/START HERE.txt": "START HERE.txt",
              "docs/lite/README.md": "README.md",
              "docs/lite/setup.md": "docs/setup.md",
              "docs/lite/requirements.txt": "requirements.txt"}
SKIP = {"__pycache__", ".pytest_cache", "icon.png", "icon.ico"}


def copy_tree(src: Path, dst: Path) -> int:
    n = 0
    for p in src.rglob("*"):
        if any(part in SKIP for part in p.parts) or p.name in SKIP:
            continue
        if p.is_dir():
            continue
        out = dst / p.relative_to(src)
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, out)
        n += 1
    return n


def build(out: Path, port: int, make_zip: bool) -> Path:
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    files = 0
    for tree in TREES:
        files += copy_tree(ROOT / tree, out / tree)
    for rel in FILES:
        dst = out / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, dst)
        files += 1
    for src, rel in LITE_FILES.items():
        dst = out / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / src, dst)
        files += 1

    (out / "lite.flag").write_text(
        "Hellrider Lite: voices, sounds and the Windows mixer.\n"
        "Delete this file (and install the full requirements) to get the music,\n"
        "the Discord bot, the GoXLR tab and the session routines back.\n", encoding="ascii")
    (out / "data").mkdir(exist_ok=True)
    if port != 8787:
        (out / "data" / "settings.json").write_text('{\n  "port": %d\n}\n' % port, encoding="ascii")
    for folder in ("logs", "samples"):
        (out / folder).mkdir(exist_ok=True)
    print(f"{files} files -> {out}")

    if not make_zip:
        return out
    zip_path = out.parent / f"Hellrider-Lite-v{VERSION}.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for p in out.rglob("*"):
            if p.is_file():
                z.write(p, Path(out.name) / p.relative_to(out))
    print(f"{zip_path} ({zip_path.stat().st_size / 1e6:.1f} MB)")
    return zip_path


def main():
    ap = argparse.ArgumentParser(description="Build the Hellrider Lite package")
    ap.add_argument("--out", default=str(ROOT.parent / "Hellrider-Lite"),
                    help="folder to build into (wiped first); default ..\\Hellrider-Lite")
    ap.add_argument("--port", type=int, default=8787, help="port for the packaged install")
    ap.add_argument("--no-zip", action="store_true")
    a = ap.parse_args()
    out = Path(a.out).resolve()
    if out == ROOT or ROOT in out.parents:
        raise SystemExit(f"refusing to build inside the source tree: {out}")
    build(out, a.port, not a.no_zip)


if __name__ == "__main__":
    main()
