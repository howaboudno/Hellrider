"""The second half of an update (app/updater.py has done the first): wait for
the old Hellrider to quit, point current.txt at the new version, start it, and
go back to the old one if it does not answer.

Runs on the OLD version's Python and files, which an update never touches.
Everything it does is in logs/update.log; how it ended is left in
data/update-result.json for the interface to tell.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ANSWER_S = 90               # the first start of a new version also fills its caches
STAY_S = 6                  # and it has to stay up this long
BACKUP = "before-update"


def say(home: Path, text: str) -> None:
    (home / "logs").mkdir(exist_ok=True)
    with open(home / "logs" / "update.log", "a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {text}\n")


def write(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def wait_gone(pid: int, seconds: float = 30) -> None:
    import psutil
    try:
        p = psutil.Process(pid)
        p.wait(seconds)
    except psutil.TimeoutExpired:
        p.kill()
    except psutil.Error:
        pass


def ours(home: Path, *words: str) -> list:
    """Every process started from this home with one of these in its command
    line (never this script)."""
    import psutil
    mine, home_s = os.getpid(), str(home).lower()
    found = []
    for p in psutil.process_iter(["pid", "cmdline"]):
        line = " ".join(p.info["cmdline"] or []).lower()
        if p.info["pid"] != mine and home_s in line and any(w in line for w in words):
            found.append(p)
    return found


def stop_all(home: Path) -> None:
    import psutil
    found = ours(home, "app.main", "hellriderwindow", "boot.pyw")
    for p in found:
        try:
            p.kill()
        except psutil.Error:
            pass
    psutil.wait_procs(found, timeout=8)


def start(home: Path) -> None:
    exe = home / "Hellrider.exe"
    if exe.exists():
        cmd = [str(exe), "--quiet"]
    else:                                        # tests on a machine without it
        program, runtime = (home / "current.txt").read_text(encoding="utf-8").split()
        cmd = [sys.executable, str(home / "versions" / program / "tools" / "boot.pyw")]
    subprocess.Popen(cmd, cwd=str(home), close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL)


def answers(port: int, build: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/app/version", timeout=2) as r:
            return int(json.load(r).get("build") or 0) == build
    except (OSError, ValueError, TypeError, AttributeError):
        return False


def works(home: Path, port: int, build: int, seconds: float) -> bool:
    end, gone_since = time.monotonic() + seconds, None
    while time.monotonic() < end:
        if answers(port, build):
            time.sleep(STAY_S)
            return answers(port, build)
        if ours(home, "app.main", "boot.pyw", "hellrider.exe"):
            gone_since = None
        else:                            # it ended by itself: no need to wait longer
            gone_since = gone_since or time.monotonic()
            if time.monotonic() - gone_since > 8:
                return False
        time.sleep(0.5)
    return False


def keep_settings(home: Path) -> None:
    """The small files, so that going back also undoes what the new version wrote."""
    data, kept = home / "data", home / "data" / BACKUP
    shutil.rmtree(kept, ignore_errors=True)
    kept.mkdir(parents=True, exist_ok=True)
    for f in data.glob("*.json"):
        shutil.copy2(f, kept / f.name)


def put_settings_back(home: Path) -> None:
    for f in (home / "data" / BACKUP).glob("*.json"):
        shutil.copy2(f, home / "data" / f.name)


def tidy(home: Path, keep: list[tuple[str, str]]) -> None:
    """Keep this version and the one before it."""
    for kind, i in (("versions", 0), ("runtime", 1)):
        names = {k[i] for k in keep}
        for d in (home / kind).iterdir():
            if d.is_dir() and d.name not in names:
                shutil.rmtree(d, ignore_errors=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    for a in ("--home", "--program", "--runtime", "--version"):
        ap.add_argument(a, required=True)
    for a in ("--build", "--port", "--wait"):
        ap.add_argument(a, type=int, required=True)
    ap.add_argument("--answer-s", type=float, default=ANSWER_S)
    a = ap.parse_args()
    home = Path(a.home).resolve()
    current = home / "current.txt"
    old = tuple(current.read_text(encoding="utf-8").split())
    new = (a.program, a.runtime)
    say(home, f"update {old} -> {new}")
    wait_gone(a.wait)
    stop_all(home)
    ok, why = False, ""
    try:
        keep_settings(home)
        write(current, "\n".join(new) + "\n")
        start(home)
        ok = works(home, a.port, a.build, a.answer_s)
        why = "" if ok else "it did not start"
    except OSError as e:
        why = str(e)
    if ok:
        say(home, "the new version runs")
        write(home / "data" / "update-result.json", json.dumps({"ok": True, "version": a.version}))
        tidy(home, [new, old])
        return 0
    say(home, f"going back: {why}")
    stop_all(home)
    put_settings_back(home)
    write(home / "data" / "update-result.json", json.dumps({"ok": False, "version": a.version, "why": why}))
    write(current, "\n".join(old) + "\n")
    start(home)
    if new[0] != old[0]:
        shutil.rmtree(home / "versions" / new[0], ignore_errors=True)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
