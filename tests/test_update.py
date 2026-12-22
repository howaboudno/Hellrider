"""update.bat: a new version takes over from an installed one, bringing its data along. The
installs here are make-believe (a stub app, install.bat, pip and run.bat); the PowerShell is the
real thing. Every run gets -LookIn, so it never looks at this PC's own shortcuts, Lite or task."""

import os
import shutil
import socket
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")

MAIN = """import socket, sys, time
s = socket.socket(); s.bind(("127.0.0.1", int(sys.argv[-1]))); s.listen()
time.sleep(120)
"""
RUN = '@echo off\r\ncd /d "%~dp0"\r\nif exist BROKEN exit /b 1\r\ntype app\\__init__.py >> data\\started.txt\r\nexit /b 0\r\n'
INSTALL = ('@echo off\r\ncd /d "%~dp0"\r\nif exist NOINSTALL exit /b 1\r\n'
           '"%HR_TEST_PY%" -m venv --without-pip .venv\r\necho %* >> installed.txt\r\nexit /b 0\r\n')
PIP = 'import pathlib, sys\nopen("pip.txt", "a").write(" ".join(sys.argv[1:]) + "\\n")\nsys.exit("no-such-part" in pathlib.Path("requirements.txt").read_text())\n'


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def write(folder, files):
    for rel, text in files.items():
        p = folder / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text.encode())


def new_version(folder, version="3.6.1"):
    write(folder, {"app/__init__.py": f'VERSION = "{version}"\n', "app/main.py": MAIN, "app/fresh.py": "new\n",
                   "static/app.js": "new", "run.bat": RUN, "install.bat": INSTALL, "requirements.txt": "x\n",
                   "data/presets_builtin.json": "new", "data/settings.json": "NOT THIS ONE"})
    (folder / "tools").mkdir(exist_ok=True)
    for f in ("tools/update.ps1", "tools/stop.ps1", "update.bat"):
        shutil.copy(ROOT / f, folder / f)
    return folder


def installed(folder, version="3.4.2"):
    port = free_port()
    write(folder, {"app/__init__.py": f'VERSION = "{version}"\n', "app/main.py": MAIN, "app/moods.py": "old\n",
                   "static/app.js": "old", "run.bat": RUN, "requirements.txt": "old\n", "static/icon.ico": "made here",
                   "data/presets_builtin.json": "old", "data/settings.json": '{"port": %d}' % port,
                   "data/sounds/a.npy": "my sound", "data/webview/cache": "x", "samples/voice_dry.wav": "me"})
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(folder / ".venv")], check=True)
    write(folder / ".venv/Lib/site-packages/pip", {"__main__.py": PIP, "__init__.py": ""})
    return port


def lite(folder):
    port = installed(folder, "2.3.0")
    write(folder, {"lite.flag": "Hellrider Lite", "README.md": "lite", "data/presets_user.json": "my voice"})
    return port


def update(new, *args, pc=None, **env):
    pc = pc or new.parent / "pc"
    pc.mkdir(exist_ok=True)
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                        str(new / "tools" / "update.ps1"), *map(str, args), "-NoPause", "-LookIn", str(pc)],
                       capture_output=True, text=True, timeout=180,
                       env=dict(os.environ, HR_TEST_PY=sys.executable, **env))
    print(r.stdout, r.stderr)
    return r


def link(path, target, args=""):
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["powershell", "-NoProfile", "-Command",
                    "$l = (New-Object -ComObject WScript.Shell).CreateShortcut($env:L); $l.TargetPath = $env:T;"
                    "$l.Arguments = $env:A; $l.Save()"],
                   check=True, env=dict(os.environ, L=str(path), T=str(target), A=args))


def link_points(path):
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        "$l = (New-Object -ComObject WScript.Shell).CreateShortcut($env:L); $l.TargetPath + '|' + $l.Arguments"],
                       capture_output=True, text=True, check=True, env=dict(os.environ, L=str(path)))
    return r.stdout.strip()


def start(folder, port):
    p = subprocess.Popen([str(folder / ".venv/Scripts/python.exe"), "-m", "app.main", "--root", str(folder), str(port)],
                         cwd=folder)
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            return p
        except OSError:
            time.sleep(0.1)
    p.kill()
    raise AssertionError("the stub did not start")


def kill(p):
    subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)


def test_the_settings_move_to_the_new_one(tmp_path):
    old, new = tmp_path / "Hell rider (1)", new_version(tmp_path / "new one")
    port = installed(old)
    other = tmp_path / "Hell rider (1)-2"             # its name begins the same: must live
    port2 = installed(other)
    pc = tmp_path / "pc"
    link(pc / "Desktop/Hellrider.lnk", old / "run.bat")
    link(pc / "Startup/Hellrider.lnk", "pythonw.exe", f'"{old}\\tools\\boot.pyw"')
    link(pc / "Desktop/Other.lnk", other / "run.bat")
    p, q = start(old, port), start(other, port2)
    try:
        r = update(new, "-To", old)
        assert r.returncode == 0 and "3.6.1 is running from" in r.stdout
        p.wait(5)
        assert q.poll() is None
    finally:
        kill(p), kill(q)
    assert "-y" in (new / "installed.txt").read_text() and (new / ".venv/Scripts/python.exe").exists()
    assert "3.6.1" in (new / "data/started.txt").read_text()
    assert (new / "data/settings.json").read_text() == '{"port": %d}' % port
    assert (new / "data/sounds/a.npy").read_text() == "my sound"
    assert (new / "samples/voice_dry.wav").read_text() == "me"
    assert (new / "data/presets_builtin.json").read_text() == "new"      # the new version's own
    assert not (new / "data/webview").exists()
    # the old folder is as it was
    assert (old / "static/app.js").read_text() == "old" and (old / "app/moods.py").exists()
    assert not (old / "data/started.txt").exists() and (old / "data/sounds/a.npy").exists()
    # what started the old one starts the new one; what started the other one is left alone
    assert link_points(pc / "Desktop/Hellrider.lnk").lower() == f"{new}\\run.bat|".lower()
    assert f'"{new}\\tools\\boot.pyw"'.lower() in link_points(pc / "Startup/Hellrider.lnk").lower()
    assert link_points(pc / "Desktop/Other.lnk").lower().startswith(str(other / "run.bat").lower())
    assert "old version is still in" in r.stdout


@pytest.mark.parametrize("bad", ["install", "start"])
def test_a_failed_update_leaves_the_old_one(tmp_path, bad):
    old, new = tmp_path / "old", new_version(tmp_path / "new")
    installed(old)
    link(tmp_path / "pc/Desktop/Hellrider.lnk", old / "run.bat")
    write(new, {"NOINSTALL": ""} if bad == "install" else {"BROKEN": ""})
    r = update(new, "-To", old)
    assert r.returncode == 1
    if bad == "install":
        assert "could not be installed" in r.stdout and not (old / "data/started.txt").exists()
    else:
        assert "3.4.2 is running again" in r.stdout and "3.4.2" in (old / "data/started.txt").read_text()
    assert (old / "static/app.js").read_text() == "old" and (old / "data/sounds/a.npy").exists()
    assert link_points(tmp_path / "pc/Desktop/Hellrider.lnk").lower().startswith(str(old / "run.bat").lower())


def test_a_zip_dragged_on_the_installed_one(tmp_path):
    old = tmp_path / "old"
    new_version(old, "3.4.2")                           # it has update.bat already
    installed(old)
    new = new_version(tmp_path / "stage" / "Hellrider")
    z = tmp_path / "Hellrider v3.6.1.zip"
    with zipfile.ZipFile(z, "w") as f:
        for p in new.rglob("*"):
            if p.is_file():
                f.write(p, p.relative_to(new.parent))
    left = set(Path(os.environ["TEMP"]).glob("hellrider-update-*"))
    assert update(old, z, pc=tmp_path / "pc").returncode == 0
    dest = tmp_path / "Hellrider 3.6.1"                 # beside the installed one
    assert "3.6.1" in (dest / "data/started.txt").read_text()
    assert (dest / "data/sounds/a.npy").read_text() == "my sound"
    assert set(Path(os.environ["TEMP"]).glob("hellrider-update-*")) == left


def test_lite_takes_its_settings_along_and_goes(tmp_path):
    old, new = tmp_path / "Hellrider Lite", new_version(tmp_path / "new")
    lite(old)
    write(old, {"my notes.txt": "not Hellrider's"})
    pc = tmp_path / "pc"
    link(pc / "Desktop/Hellrider.lnk", old / "run.bat")
    r = update(new, "-To", old)
    assert r.returncode == 0 and "Lite" in r.stdout
    assert (new / "data/presets_user.json").read_text() == "my voice"
    assert not (new / "Hellrider Lite - saved data.zip").exists()     # it came along already
    assert sorted(p.name for p in old.iterdir()) == ["my notes.txt"]
    assert link_points(pc / "Desktop/Hellrider.lnk").lower() == f"{new}\\run.bat|".lower()


def test_any_other_lite_goes_and_keeps_its_data_in_a_zip(tmp_path):
    old, new = tmp_path / "old", new_version(tmp_path / "new")
    installed(old)
    pc = tmp_path / "pc"
    other = pc / "Hellrider-Lite"
    lite(other)
    link(pc / "Desktop/Lite.lnk", other / "run.bat")
    write(pc, {"Startup/Hellrider.bat": f'start "" /min "{other}\\run.bat"\n'})
    dev = new_version(pc / "Hellrider-Lite-checkout")           # a developer's Lite: left alone
    write(dev, {"lite.flag": "", ".git/HEAD": ""})
    r = update(new, "-To", old)
    assert r.returncode == 0 and f"Hellrider Lite in {other} goes" in r.stdout
    assert not other.exists() and dev.exists()
    assert not (pc / "Desktop/Lite.lnk").exists() and not (pc / "Startup/Hellrider.bat").exists()
    with zipfile.ZipFile(new / "Hellrider Lite - saved data.zip") as z:
        assert z.read("data/presets_user.json") == b"my voice"
        assert "data/presets_builtin.json" not in z.namelist() and "data/webview/cache" not in z.namelist()


def test_a_dry_run_changes_nothing(tmp_path):
    old, new = tmp_path / "old", new_version(tmp_path / "new")
    installed(old)
    other = tmp_path / "pc" / "Lite"
    lite(other)
    r = update(new, "-To", old, "-DryRun")
    assert r.returncode == 0 and f"Hellrider Lite in {other} goes" in r.stdout
    assert other.exists() and not (new / ".venv").exists() and not (old / "data/started.txt").exists()


def test_what_it_refuses(tmp_path):
    old, new = tmp_path / "old", new_version(tmp_path / "new", "3.4.1")
    installed(old)
    assert "older version" in update(new, "-To", old).stdout
    (new / "lite.flag").write_text("")
    assert "Lite, which is no more" in update(new, "-To", old).stdout
    (new / "lite.flag").unlink()
    assert "no installed Hellrider" in update(new, "-To", tmp_path).stdout
    (tmp_path / "x.zip").write_bytes(b"not a zip")
    assert update(new, tmp_path / "x.zip", "-To", old).returncode == 1
    assert (old / "static/app.js").read_text() == "old" and not (old / "data/started.txt").exists()
    assert not (new / ".venv").exists()


def test_in_the_installed_one_it_only_restarts(tmp_path):
    old = tmp_path / "old"
    new_version(old, "3.4.2")
    installed(old)
    r = update(old)
    assert r.returncode == 0 and "only restarts" in r.stdout
    assert (old / "static/app.js").read_text() == "old" and (old / "data/started.txt").exists()
    assert not (old / "installed.txt").exists()


def test_it_is_in_the_package():
    from tools import package_friend
    files = package_friend.contents()
    assert {"update.bat", "tools/update.ps1", "tools/stop.ps1", "install.bat"} <= set(files)
    for f in ("update.bat", "tools/update.ps1"):
        files[f].decode("ascii")                       # Windows PowerShell reads a BOM-less file as ANSI
        assert b"\r\n" in files[f]
