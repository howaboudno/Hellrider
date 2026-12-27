"""What older Hellriders left on this PC that still starts or opens them.

Setup copied the old settings, "Start with Windows" included, while the logon
task went on starting the old folder: the switch said on and the next boot
brought back a version from weeks ago. So every new version, once, and Setup
itself, make everything that started an older Hellrider start this one or
nothing: the logon task, the Startup folder, the desktop, the Start menu, the
taskbar. Of the installed versions this one and the one before it stay.

Never touched: data/, samples/, the old folders themselves (somebody's
settings, or a checkout with work in it) and a test version, which lives
beside the daily one on purpose.

    python -m app.leftovers          (Hellrider-Setup.exe runs this)
"""

import json
import logging
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from . import paths

log = logging.getLogger("leftovers")

DONE = "tidied.txt"                 # in data/: the build that did this last
TASK = "Hellrider"
UNINSTALL = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"

_LIST = r"""
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$s = New-Object -ComObject WScript.Shell
$found = @()
$places = $env:HR_PLACES | ConvertFrom-Json
if (-not $places.desktop) { $places.desktop = [Environment]::GetFolderPath('Desktop') }
foreach ($p in $places.PSObject.Properties) {
    if (-not $p.Value -or -not (Test-Path -LiteralPath $p.Value)) { continue }
    $deep = if ($p.Name -eq 'menu') { 2 } else { 0 }
    foreach ($f in @(Get-ChildItem -LiteralPath $p.Value -Filter *.lnk -File -Force -Depth $deep -ErrorAction SilentlyContinue)) {
        if ($p.Name -eq 'menu' -and $f.DirectoryName -eq $places.startup) { continue }
        $l = $s.CreateShortcut($f.FullName)
        $found += @{ place = $p.Name; item = $f.FullName; target = "$($l.TargetPath)"; args = "$($l.Arguments)" }
    }
}
if ($env:HR_TASKS) {
    foreach ($t in @(Get-ScheduledTask -TaskPath '\' -ErrorAction SilentlyContinue | Where-Object { $_.TaskName -like $env:HR_TASKS })) {
        $a = @($t.Actions)[0]
        $found += @{ place = 'task'; item = $t.TaskName; target = "$($a.Execute)".Trim('"'); args = "$($a.Arguments)" }
    }
}
ConvertTo-Json -Compress -InputObject @($found)
"""

# TargetPath etc. leave the rest of a shortcut alone, so a taskbar pin stays this window's pin
_CHANGE = r"""
$ErrorActionPreference = 'Stop'
$s = New-Object -ComObject WScript.Shell
$todo = $env:HR_TODO | ConvertFrom-Json
foreach ($f in @($todo.point)) {
    $l = $s.CreateShortcut($f)
    $l.TargetPath = "$env:HR_HOME\Hellrider.exe"; $l.Arguments = ''
    $l.WorkingDirectory = $env:HR_HOME; $l.IconLocation = "$env:HR_HOME\Hellrider.exe,0"
    $l.Save()
}
foreach ($t in @($todo.tasks)) { Unregister-ScheduledTask -TaskPath '\' -TaskName $t -Confirm:$false }
"""


def _powershell(script: str, **env) -> str:
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True,
                       encoding="utf-8", errors="replace", timeout=60,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), env=dict(os.environ, **env))
    if r.returncode or r.stderr.strip():
        raise OSError((r.stderr or "PowerShell failed").strip()[:300])
    return r.stdout


def places() -> dict:
    """desktop: Windows knows (it can be in OneDrive)."""
    roaming = Path(os.environ["APPDATA"])
    menu = roaming / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    return {"desktop": "", "menu": str(menu), "startup": str(menu / "Startup"),
            "taskbar": str(roaming / "Microsoft" / "Internet Explorer" / "Quick Launch" / "User Pinned" / "TaskBar")}


def entries(where: dict, tasks: str = "Hellrider*") -> list[dict]:
    """Every shortcut there and every logon task of that name: place, item, target, args."""
    found = json.loads(_powershell(_LIST, HR_PLACES=json.dumps(where), HR_TASKS=tasks) or "[]")
    folder = Path(where["startup"])
    for f in folder.glob("*.bat") if folder.is_dir() else ():
        m = re.search(r'"?([^"\r\n]+?\\run\.bat)', f.read_text(encoding="mbcs", errors="replace"), re.I)
        if m:                                        # start "" /min "C:\...\run.bat", up to 3.4
            found.append({"place": "startup", "item": str(f), "target": m[1], "args": ""})
    return found


def home_of(target: str, args: str) -> Path | None:
    """The Hellrider that this starts, if it is one."""
    m = (re.search(r'"?([^"]+?)\\tools\\boot\.pyw', args, re.I)
         or re.match(r"(.+)\\(?:bin\\HellriderWindow\.exe|Hellrider\.exe|run\.bat)$", target, re.I))
    if not m:
        return None
    folder = Path(m[1].strip())
    return folder.parent.parent if folder.parent.name.lower() == "versions" else folder


def same(a: Path, b: Path) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def is_old(folder: Path | None, home: Path) -> bool:
    """A Hellrider that this one has replaced: not this one, not a test version."""
    if folder is None or same(folder, home) or folder.name.lower() == "hellrider test":
        return False
    if not folder.exists():                         # what it started is gone already
        return "hellrider" in str(folder).lower()
    if (folder / "current.txt").exists():
        try:
            program = (folder / "current.txt").read_text(encoding="utf-8").split()[0]
            info = json.loads((folder / "versions" / program / "build.json").read_text(encoding="utf-8"))
            return info.get("channel") == "stable"
        except (OSError, ValueError, IndexError, AttributeError):
            return False
    return (folder / "app" / "main.py").exists() and (folder / "tools").is_dir()


def plan(found: list[dict], home: Path) -> dict:
    """-> remove: files to delete, point: shortcuts to send here, tasks: logon
    tasks to delete, starts: whether something already starts this one with Windows."""
    out = {"remove": [], "point": [], "tasks": [], "starts": False}
    here = {e["place"] for e in found
            if same(Path(e["target"] or "?"), home / "Hellrider.exe") and "--preview" not in e["args"]}
    taken = False                                    # by a test version, or by something of the user's own
    for e in found:
        old = is_old(home_of(e["target"], e["args"]), home)
        if e["place"] == "task":
            if old:
                out["tasks"].append(e["item"])
            elif e["item"].lower() == TASK.lower():
                taken = True
        elif not old:
            continue
        elif e["place"] == "taskbar":
            out["point"].append(e["item"])           # a deleted pin leaves a dead button on the taskbar
        elif e["place"] == "startup" or e["place"] in here:
            out["remove"].append(e["item"])
        else:
            out["point"].append(e["item"])           # the only way in there: it stays, and opens this one
            here.add(e["place"])
    out["starts"] = taken or "startup" in here
    return out


def tidy_entries(autostart: bool, apply_autostart, where: dict | None = None, tasks: str = "Hellrider*") -> None:
    todo = plan(entries(where or places(), tasks), paths.HOME)
    if todo["point"] or todo["tasks"]:
        _powershell(_CHANGE, HR_TODO=json.dumps(todo), HR_HOME=str(paths.HOME))
    for f in todo["remove"]:
        Path(f).unlink(missing_ok=True)
    for f in todo["point"]:
        log.info("now opens this Hellrider: %s", f)
    for f in todo["remove"] + todo["tasks"]:
        log.info("removed, it started an older Hellrider: %s", f)
    if autostart and not todo["starts"]:             # the switch says on: make it so
        apply_autostart(True)


def tidy_versions(home: Path) -> list[str]:
    """Keep the version in use and the one before it (to go back to), with the
    Python each needs. An update does this too; Setup only ever added."""
    if (home / "data" / "update-download").exists():      # its new folders are not in current.txt yet
        raise OSError("an update is being downloaded")
    program, runtime = (home / "current.txt").read_text(encoding="utf-8").split()
    if not (home / "versions" / program).is_dir():
        return []

    def number(d: Path) -> int:
        m = re.search(r"-b(\d+)$", d.name)
        return int(m[1]) if m else -1
    rest = sorted((d for d in (home / "versions").iterdir() if d.is_dir() and d.name != program), key=number)
    pythons = {runtime}
    if rest:
        try:
            pythons.add(json.loads((rest[-1] / "build.json").read_text(encoding="utf-8"))["runtime"])
        except (OSError, ValueError, KeyError, TypeError):
            return []                                # which Python it needs is unknown: leave all of it
    gone = rest[:-1] + [d for d in (home / "runtime").iterdir() if d.is_dir() and d.name not in pythons]
    for d in gone:
        shutil.rmtree(d, ignore_errors=True)
    if gone:
        log.info("older versions removed: %s", ", ".join(d.name for d in gone))
    return [d.name for d in gone]


def tidy_apps_list(version: str) -> None:
    """Windows' list of apps kept saying the version that Setup once installed."""
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL) as top:
        names = [winreg.EnumKey(top, i) for i in range(winreg.QueryInfoKey(top)[0])]
        for name in names:
            try:
                with winreg.OpenKey(top, name, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
                    if (same(Path(winreg.QueryValueEx(k, "InstallLocation")[0] or "?"), paths.HOME)
                            and winreg.QueryValueEx(k, "DisplayVersion")[0] != version):
                        winreg.SetValueEx(k, "DisplayVersion", 0, winreg.REG_SZ, version)
            except OSError:
                continue                             # no such value, or not ours to open


def tidy(autostart: bool, apply_autostart, again: bool = False) -> bool:
    """Once per version; `again`: also when this version did it before.
    -> whether it ran and all of it worked."""
    if not (paths.INSTALLED and paths.is_real() and (paths.HOME / "Hellrider.exe").exists()):
        return False
    info = paths.build()
    now = f"{info.get('channel')}-b{info.get('build')}"
    mark = paths.DATA / DONE
    try:
        if not again and mark.read_text(encoding="utf-8").strip() == now:
            return False
    except (OSError, ValueError):
        pass
    steps = [("versions", lambda: tidy_versions(paths.HOME)),
             ("list of apps", lambda: tidy_apps_list(str(info.get("version"))))]
    if not paths.is_test():                          # a test version replaces nothing
        steps.insert(0, ("shortcuts and logon task", lambda: tidy_entries(autostart, apply_autostart)))
    ok = True
    for what, do in steps:
        try:
            do()
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as e:
            ok = False                               # no mark: the next start tries again
            log.warning("older Hellriders, %s: %s", what, e)
    if ok:
        mark.write_text(now + "\n", encoding="utf-8")
    return ok


def main() -> int:
    from . import main as app_main
    from .logging_setup import setup_logging
    paths.ensure_dirs()
    setup_logging()
    try:
        autostart = bool(json.loads(paths.SETTINGS_JSON.read_text(encoding="utf-8")).get("autostart"))
    except (OSError, ValueError, AttributeError):
        autostart = False                            # a fresh start
    tidy(autostart, app_main.apply_autostart, again=True)    # an uninstall leaves data/, and the mark in it
    return 0


if __name__ == "__main__":
    sys.exit(main())
