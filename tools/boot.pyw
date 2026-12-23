"""Start Hellrider with no console window at all.

A checkout or an unzipped copy: the logon task (or the Startup folder) runs
this with the windowless pythonw.exe. Installed by Hellrider-Setup.exe:
Hellrider.exe runs it, for the desktop shortcut too.

The Startup folder used to hold a batch file saying `start "" /min run.bat`,
and `start` hands a batch file to `cmd /K` - K for keep: the prompt stayed open
on the taskbar after every boot, however cleanly run.bat ended.

Standard library only, and no import of the app (app.preview is the same): with a .venv this runs on the
base Python, outside the virtual environment, for the same reason run.bat does -
the venv's own pythonw.exe is only a launcher, and the one in Python 3.13.0
starts the CONSOLE interpreter by mistake.

    boot.pyw            what the shortcut does: show Hellrider, starting it if
                        it is not running. Another Hellrider on the port (an
                        older copy, a test version) is stopped first, because
                        only one can hold the GoXLR.
    boot.pyw --boot     what the logon task does: start it unless one runs.
    boot.pyw --preview  opens the preview page in the browser (app/preview) and
                        leaves a running Hellrider alone.
"""

import json
import os
import socket
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INSTALLED = ROOT.parent.name == "versions" and (ROOT / "build.json").exists()
HOME = ROOT.parent.parent if INSTALLED else ROOT


def port() -> int:
    try:
        return int(json.loads((HOME / "data" / "settings.json")
                              .read_text(encoding="utf-8")).get("port") or 8787)
    except (OSError, ValueError, TypeError):
        return 8787


def running(p: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", p), timeout=0.5):
            return True
    except OSError:
        return False


def key() -> str:
    """Lets this in at the Hellrider that runs from here (app/guard.py)."""
    try:
        return str(json.loads((HOME / "data" / "keys.json").read_text(encoding="utf-8")).get("local") or "")
    except (OSError, ValueError, AttributeError):
        return ""


def ask(p: int, path: str, post: bool = False) -> dict:
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{p}{path}", data=b"" if post else None,
                                     method="POST" if post else "GET", headers={"X-Hellrider-Key": key()})
        with urllib.request.urlopen(req, timeout=3) as r:
            d = json.load(r)
            return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def build() -> dict:
    try:
        return json.loads((ROOT / "build.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def command(boot: bool = True) -> list[str]:
    return ([sys.executable, "-m", "app.main", "--open", "--background"] + (["--boot"] if boot else [])
            + ["--root", str(ROOT)])


def start(boot: bool) -> None:
    env = dict(os.environ)
    if (ROOT / ".venv").exists():
        env["__PYVENV_LAUNCHER__"] = str(ROOT / ".venv" / "Scripts" / "pythonw.exe")
    subprocess.Popen(command(boot), cwd=ROOT, env=env, close_fds=True)


def main() -> None:
    if "--preview" in sys.argv[1:]:
        sys.path.insert(0, str(ROOT))
        from app import preview
        preview.show()
        return
    p = port()
    at_logon = "--boot" in sys.argv[1:] or not INSTALLED
    if running(p):
        if at_logon:                     # logged out and back in: it is already up
            return
        there = ask(p, "/api/app/version")
        if there.get("build") == build().get("build") and there.get("channel") == build().get("channel"):
            ask(p, "/api/app/show", post=True)
            return
        subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                        str(ROOT / "tools" / "stop.ps1"), "-Port", str(p), "-Root", str(HOME)],
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    start(at_logon)


if __name__ == "__main__":
    main()
