"""Hellrider on the taskbar, pinned.

A window that is pinned gives Windows a shortcut to its own program, and that is
versions\\<version>\\bin\\HellriderWindow.exe: up to 4.14.0 a click on it did
nothing, and the update after the next one deletes that folder, so the pin
loses its icon too. Since 4.14.2 the window tells Windows to pin Hellrider.exe,
which stays where it is (Identity in app/shell/HellriderWindow.cs). Pins made
before that are pointed there here.
"""

import logging
import os
import subprocess
from pathlib import Path

from . import paths

log = logging.getLogger("pins")

WINDOW = "hellriderwindow.exe"
# TargetPath etc. leave the rest of the shortcut alone, so Windows still knows whose window belongs to it
_REPAIR = r"""
$s = New-Object -ComObject WScript.Shell
foreach ($f in Get-ChildItem -LiteralPath $env:HR_PINS -Filter *.lnk) {
    $l = $s.CreateShortcut($f.FullName)
    $t = "$($l.TargetPath)".ToLower()
    if ($t.StartsWith("$env:HR_HOME\versions\".ToLower()) -and $t.EndsWith('\bin\hellriderwindow.exe')) {
        $l.TargetPath = "$env:HR_HOME\Hellrider.exe"; $l.Arguments = ''
        $l.WorkingDirectory = $env:HR_HOME; $l.IconLocation = "$env:HR_HOME\Hellrider.exe,0"
        $l.Save(); $f.Name
    }
}
"""


def folder() -> Path:
    return (Path(os.environ["APPDATA"]) / "Microsoft" / "Internet Explorer" / "Quick Launch" / "User Pinned" / "TaskBar")


def suspects(where: Path) -> list[Path]:
    """Shortcuts that name the window program. Looking takes no PowerShell."""
    found = []
    for f in where.glob("*.lnk"):
        try:
            raw = f.read_bytes().lower()
        except OSError:
            continue
        if WINDOW.encode() in raw or WINDOW.encode("utf-16-le") in raw:
            found.append(f)
    return found


def repair() -> list[str]:
    """Point this Hellrider's old pins at Hellrider.exe. -> which ones."""
    if not (paths.INSTALLED and paths.is_real() and (paths.HOME / "Hellrider.exe").exists()):
        return []
    try:
        where = folder()
        if not suspects(where):
            return []
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _REPAIR], capture_output=True,
                           text=True, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                           env=dict(os.environ, HR_PINS=str(where), HR_HOME=str(paths.HOME)))
    except (OSError, KeyError, subprocess.TimeoutExpired) as e:
        log.warning("taskbar pins: %s", e)
        return []
    if r.stderr.strip():
        log.warning("taskbar pins: %s", r.stderr.strip()[:200])
    done = r.stdout.split("\n")
    done = [d.strip() for d in done if d.strip()]
    if done:
        log.info("taskbar pin now starts Hellrider.exe: %s", ", ".join(done))
    return done
