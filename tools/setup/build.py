"""Build what a release holds (GitHub Actions runs this on Windows):

    python tools/setup/build.py --build 12 --channel stable [--title "..."]

    dist/stage/              the installed layout: Hellrider.exe, current.txt, versions/, runtime/
    dist/program-*.zip       the program alone, what most updates download
    dist/runtime-*.zip       Python and the libraries, only downloaded when they changed
    dist/update.json         what app/updater.py reads
    dist/Hellrider-Setup.exe (Hellrider-Test-Setup.exe for a test channel)

Only files git knows go in, so nothing private can slip in by lying around.
"""

import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
from app import VERSION  # noqa: E402

HERE = Path(__file__).resolve().parent
DIST = ROOT / "dist"
REPO = "howaboudno/Hellrider"
TREES = ("app/", "static/", "docs/", "tools/")
FILES = ("CHANGELOG.md", "THIRD-PARTY-LICENSES.txt", "requirements.txt", "data/presets_builtin.json")
LEFT_OUT = ("docs/friend/", "docs/lite/", "tools/setup/", "tools/package_", "tools/update.ps1", "tools/rollback.bat")


def run(*cmd, **kw):
    print(">", " ".join(map(str, cmd)), flush=True)
    return subprocess.run([str(c) for c in cmd], check=True, **kw)


def runtime_id() -> str:
    """Changes when Python, a library or the way they are packed changes."""
    h = hashlib.sha256()
    for f in ("requirements-lock.txt", "python-version.txt", "runtime-revision.txt"):
        h.update((HERE / f).read_bytes().replace(b"\r\n", b"\n"))
    return f"py{(HERE / 'python-version.txt').read_text().split()[0]}-{h.hexdigest()[:10]}"


def make_runtime(dest: Path) -> None:
    """The complete Python from python.org's NuGet package, with the libraries in it."""
    version, _, digest = (HERE / "python-version.txt").read_text().strip().partition(" ")
    url = f"https://api.nuget.org/v3-flatcontainer/python/{version}/python.{version}.nupkg"
    package = urllib.request.urlopen(url, timeout=120).read()
    if hashlib.sha256(package).hexdigest() != digest.strip():
        raise SystemExit(f"python {version} from nuget.org is not the file it was")
    with zipfile.ZipFile(io.BytesIO(package)) as z:
        for n in z.namelist():
            if n.startswith("tools/") and not n.endswith("/"):
                f = dest / n[len("tools/"):]
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(z.read(n))
    py = dest / "python.exe"
    run(py, "-m", "ensurepip")
    run(py, "-m", "pip", "install", "--no-deps", "--no-warn-script-location", "--disable-pip-version-check",
        "--require-hashes", "-r", HERE / "requirements-lock.txt")
    run(py, "-m", "pip", "check", "--disable-pip-version-check")
    run(py, "-m", "pip", "uninstall", "-y", "pip")
    for junk in ("include", "libs", "Scripts", "Lib/test", "Lib/idlelib", "Lib/tkinter", "Lib/turtledemo",
                 "Lib/ensurepip", "tcl"):
        shutil.rmtree(dest / junk, ignore_errors=True)
    for f in [*dest.glob("DLLs/_tkinter*"), *dest.glob("DLLs/tcl*"), *dest.glob("DLLs/tk*")]:
        f.unlink()
    site = dest / "Lib" / "site-packages"
    for pkg in ("numpy", "scipy"):
        for d in [d for d in (site / pkg).rglob("tests") if d.is_dir()]:
            shutil.rmtree(d, ignore_errors=True)
    run(py, "-m", "compileall", "-q", "-j", "0", "--invalidation-mode", "unchecked-hash", dest / "Lib")


def make_program(dest: Path, info: dict, py: Path) -> None:
    known = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z"], capture_output=True, check=True,
                           encoding="utf-8").stdout.split("\0")
    for p in known:
        if (p.startswith(TREES) or p in FILES) and not p.startswith(LEFT_OUT):
            f = dest / p
            f.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / p, f)
    (dest / "build.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
    # the window program and the icons, made here instead of on the first start
    run(py, "-c", "from app import icon, window; icon.write_files(); window.build()", cwd=dest)
    run(py, "-m", "compileall", "-q", "--invalidation-mode", "unchecked-hash", dest / "app")


def zipped(folder: Path, path: Path) -> dict:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in sorted(folder.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(folder).as_posix())
    return {"folder": folder.name, "name": path.name, "size": path.stat().st_size,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def notes() -> str:
    """The newest part of CHANGELOG.md, as plain text for the Update button."""
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    part = re.split(r"^## ", text, flags=re.M)[1].split("\n", 1)[1]
    part = re.sub(r"\n(?!\s*[-*] |\n)\s*", " ", part.strip())
    return re.sub(r"[*`]", "", re.sub(r"^- ", "• ", part, flags=re.M)).replace("\n\n", "\n")[:4000]


def compiler() -> Path:
    return Path(os.environ["WINDIR"]) / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", type=int, required=True)
    ap.add_argument("--channel", default="stable")
    ap.add_argument("--title", default="")
    ap.add_argument("--no-setup", action="store_true", help="skip Inno Setup")
    a = ap.parse_args()
    shutil.rmtree(DIST, ignore_errors=True)
    stage, rt = DIST / "stage", runtime_id()
    info = {"repo": REPO, "version": VERSION, "build": a.build, "channel": a.channel, "title": a.title,
            "runtime": rt}
    program = stage / "versions" / f"{VERSION}-b{a.build}"
    runtime = stage / "runtime" / rt
    cache = ROOT / "build" / rt                      # Actions keeps this between runs
    if not (cache / "python.exe").exists():
        shutil.rmtree(cache, ignore_errors=True)
        make_runtime(cache)
    shutil.copytree(cache, runtime)
    make_program(program, info, runtime / "python.exe")
    run(compiler(), "/nologo", "/target:winexe", "/optimize+", f"/out:{stage / 'Hellrider.exe'}",
        f"/win32icon:{program / 'static' / 'icon.ico'}", "/reference:System.Windows.Forms.dll", HERE / "Launcher.cs")
    (stage / "current.txt").write_text(f"{program.name}\n{rt}\n", encoding="ascii")
    m = {"version": VERSION, "build": a.build, "channel": a.channel, "notes": notes(),
         "program": zipped(program, DIST / f"program-{program.name}.zip"),
         "runtime": zipped(runtime, DIST / f"runtime-{rt}.zip")}
    (DIST / "update.json").write_text(json.dumps(m, indent=1), encoding="utf-8")
    (DIST / "notes.md").write_text(notes(), encoding="utf-8")
    if not a.no_setup:
        iscc = shutil.which("iscc") or r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
        run(iscc, "/Qp", f"/DVersion={VERSION}", f"/DBuild={a.build}", f"/DProgram={program.name}",
            f"/DRuntime={rt}", *(["/DTest"] if a.channel != "stable" else []), HERE / "hellrider.iss")
    for f in sorted(DIST.iterdir()):
        if f.is_file():
            print(f"{f.name}: {f.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
