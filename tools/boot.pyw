"""Start Hellrider at Windows login, with no console window at all.

The Startup folder holds a shortcut to the windowless pythonw.exe running this
file. It used to hold a batch file saying `start "" /min run.bat`, and `start`
hands a batch file to `cmd /K` - K for keep: the prompt stayed open on the
taskbar after every boot, however cleanly run.bat ended.

Standard library only, and no import of the app: this runs on the base Python,
outside the virtual environment, for the same reason run.bat does - the venv's
own pythonw.exe is only a launcher, and the one in Python 3.13.0 starts the
CONSOLE interpreter by mistake.
"""

import json
import os
import socket
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def port() -> int:
    try:
        return int(json.loads((ROOT / "data" / "settings.json")
                              .read_text(encoding="utf-8")).get("port") or 8787)
    except (OSError, ValueError, TypeError):
        return 8787


def running(p: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", p), timeout=0.5):
            return True
    except OSError:
        return False


def command() -> list[str]:
    return [sys.executable, "-m", "app.main", "--open", "--background", "--boot", "--root", str(ROOT)]


def main() -> None:
    if running(port()):                  # logged out and back in: it is already up
        return
    env = dict(os.environ, __PYVENV_LAUNCHER__=str(ROOT / ".venv" / "Scripts" / "pythonw.exe"))
    subprocess.Popen(command(), cwd=ROOT, env=env, close_fds=True)


if __name__ == "__main__":
    main()
