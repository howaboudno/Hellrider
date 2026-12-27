"""Hellrider-Setup.exe and the Update button, for real, on a Windows machine
that may be thrown away (GitHub Actions). Installs, starts, updates, survives a
broken update, starts with Windows, uninstalls.

    python tests/setup/try_setup.py            after tools/setup/build.py

Not part of `pytest tests`: it touches this Windows account's own Hellrider.
"""

import hashlib
import http.server
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
DIST = ROOT / "dist"
M = json.loads((DIST / "update.json").read_text(encoding="utf-8"))
TEST = M["channel"] != "stable"
HOME = Path(os.environ["LOCALAPPDATA"]) / "Programs" / ("Hellrider Test" if TEST else "Hellrider")
PORT, WEB = 8791, 8792
TOKEN = "not-a-real-token-but-secret"
URL = f"http://127.0.0.1:{PORT}"


def step(text):
    print(f"\n=== {text}", flush=True)


def key():
    f = HOME / "data" / "keys.json"                 # made at the first start
    return {"X-Hellrider-Key": json.loads(f.read_text())["local"]} if f.exists() else {}


def call(path, post=False):
    req = urllib.request.Request(URL + path, data=b"" if post else None, method="POST" if post else "GET", headers=key())
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


def wait(what, seconds, fn):
    t0 = time.monotonic()
    while time.monotonic() - t0 < seconds:
        try:
            if v := fn():
                print(f"{what}: {time.monotonic() - t0:.1f} s", flush=True)
                return v
        except (OSError, ValueError):
            pass
        time.sleep(0.25)
    for home in (HOME, HOME.parent / "Hellrider Other"):
        for log in ("logs/update.log", "logs/hellrider.log"):
            if (home / log).exists():
                print(f"--- {home / log}\n" + (home / log).read_text(encoding="utf-8", errors="replace")[-4000:])
    print(ps("Get-CimInstance Win32_Process | Where-Object { $_.Name -match '^(python|hellrider|powershell)' } | "
             "ForEach-Object { \"$($_.ProcessId) $($_.CommandLine)\" }"))
    raise SystemExit(f"FAILED: {what} (waited {seconds} s)")


def ps(script):
    r = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True)
    return r.stdout.strip()


def task():
    return ps("$t = Get-ScheduledTask -TaskName Hellrider -ErrorAction SilentlyContinue; if ($t) { $t.Actions[0].Execute }")


def pythons():
    return int(ps("@(Get-CimInstance Win32_Process -Filter \"Name='pythonw.exe'\" | "
                  "Where-Object { $_.CommandLine -match 'app\\.main' }).Count"))


class Releases(http.server.SimpleHTTPRequestHandler):
    """GitHub's two answers, from a folder on this PC."""
    folder, releases = None, []

    def do_GET(self):
        if "/releases" in self.path and "/files/" not in self.path:
            latest = self.releases[-1:]
            body = json.dumps(latest[0] if self.path.endswith("/latest") else self.releases).encode()
        else:
            body = (self.folder / self.path.rsplit("/", 1)[1]).read_bytes()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def release(folder, build, broken=False, damaged=False):
    """This very version again with a higher build number."""
    name = f"{M['version']}-b{build}"
    src = folder / name
    shutil.copytree(DIST / "stage" / "versions" / M["program"]["folder"], src)
    info = json.loads((src / "build.json").read_text(encoding="utf-8"))
    (src / "build.json").write_text(json.dumps({**info, "build": build}), encoding="utf-8")
    if broken:
        for f in (src / "app" / "__pycache__").glob("main.*"):
            f.unlink()
        (src / "app" / "main.py").write_text("raise SystemExit('broken on purpose')\n")
    z = Path(shutil.make_archive(str(folder / f"program-{name}"), "zip", src))
    m = {**M, "build": build, "notes": "a test", "program": {
        "folder": name, "name": z.name, "size": z.stat().st_size, "sha256": hashlib.sha256(z.read_bytes()).hexdigest()}}
    (folder / f"update-{build}.json").write_text(json.dumps(m))
    if damaged:                                   # one byte, on its way here
        raw = bytearray(z.read_bytes())
        raw[len(raw) // 2] ^= 1
        z.write_bytes(raw)
    url = f"http://127.0.0.1:{WEB}/files/"
    Releases.releases.append({"tag_name": f"{M['channel']}-b{build}", "draft": False, "assets": [
        {"name": "update.json", "browser_download_url": f"{url}update-{build}.json"},
        {"name": z.name, "browser_download_url": url + z.name},
        {"name": M["runtime"]["name"], "browser_download_url": url + M["runtime"]["name"]}]})


def windows(home):
    return int(ps("@(Get-CimInstance Win32_Process -Filter \"Name='HellriderWindow.exe'\" | "
                  f"Where-Object {{ $_.ExecutablePath -like '{home}\\*' }}).Count"))


def show_window(home, program):
    """This test runs Hellrider without its window; open one as Hellrider would."""
    subprocess.Popen([str(home / "versions" / program / "bin" / "HellriderWindow.exe"), "--url", URL,
                      "--state", str(home / "data" / "window.state"), "--data", str(home / "data" / "webview-try")])
    wait("a window", 30, lambda: windows(home))


PINS = Path(os.environ["APPDATA"]) / "Microsoft/Internet Explorer/Quick Launch/User Pinned/TaskBar"


def shell(*args):
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                        str(ROOT / "tests" / "setup" / "shellprops.ps1"), *args], capture_output=True, text=True)
    assert r.returncode == 0 and not r.stderr.strip(), r.stderr
    return r.stdout.strip()


def target(name):
    return ps(f"$l = (New-Object -ComObject WScript.Shell).CreateShortcut('{PINS / name}'); $l.TargetPath + '|' + $l.IconLocation")


def old_pins():
    """Pins as an older version's window left them: into a version's folder, one of them deleted since."""
    PINS.mkdir(parents=True, exist_ok=True)
    elsewhere = HOME.parent / "Hellrider Other" / "versions" / "1" / "bin" / "HellriderWindow.exe"
    for name, to in (("HellriderWindow.lnk", HOME / "versions" / M["program"]["folder"] / "bin" / "HellriderWindow.exe"),
                     ("Gone.lnk", HOME / "versions" / "4.2.1-b27" / "bin" / "HellriderWindow.exe"), ("Other.lnk", elsewhere)):
        ps(f"$l = (New-Object -ComObject WScript.Shell).CreateShortcut('{PINS / name}'); $l.TargetPath = '{to}'; $l.Save()")
        assert target(name).startswith(str(to)), target(name)
    assert shell("-Link", str(PINS / "HellriderWindow.lnk"), "-SetId", "Hellrider.App") == "Hellrider.App"


def pins_are_right():
    good = f"{HOME}\\Hellrider.exe|{HOME}\\Hellrider.exe,0"
    wait("the pins are repaired", 40, lambda: target("HellriderWindow.lnk") == good and target("Gone.lnk") == good)
    assert "Hellrider Other" in target("Other.lnk"), "another Hellrider's pin is none of ours"
    assert shell("-Link", str(PINS / "HellriderWindow.lnk")) == "Hellrider.App", "the pin forgot whose window it is"


def two_versions():
    """A test version and the normal one, side by side on one port: the one
    that is clicked closes the other, window and all."""
    program = M["program"]["folder"]
    other, theirs = HOME.parent / "Hellrider Other", {"build": M["build"] + 100, "channel": "other"}
    shutil.copytree(HOME, other, ignore=lambda at, names:            # it has a key and a log of its own
                    {"webview", "webview-try", "keys.json", "logs"} & set(names) if Path(at) in (HOME, HOME / "data") else ())
    info = other / "versions" / program / "build.json"
    info.write_text(json.dumps({**json.loads(info.read_text(encoding="utf-8")), **theirs}), encoding="utf-8")

    def runs(build):
        return wait(f"build {build} runs", 90, lambda: call("/api/app/version")["build"] == build)

    show_window(HOME, program)
    pid = ps(f"(Get-CimInstance Win32_Process -Filter \"Name='HellriderWindow.exe'\" | "
             f"Where-Object {{ $_.ExecutablePath -like '{HOME}\\*' }}).ProcessId")
    told = wait("the window says what to pin", 15, lambda: shell("-WindowOf", pid))
    assert told == f'"{HOME}\\Hellrider.exe"|Hellrider|{HOME}\\Hellrider.exe,0|Hellrider.App', told
    subprocess.Popen([str(other / "Hellrider.exe")])
    runs(theirs["build"])
    assert windows(HOME) == 0, "the window of the one that was replaced is still there"
    assert pythons() == 1, pythons()

    show_window(other, program)
    pinned = HOME / "versions" / program / "bin" / "HellriderWindow.exe"
    subprocess.Popen([str(pinned)])                       # as from a pinned taskbar button
    runs(M["build"])
    assert windows(other) == 0 and pythons() == 1, (windows(other), pythons())

    step("another version that is still starting")
    log = other / "logs" / "hellrider.log"
    subprocess.run(["powershell", "-NoProfile", "-File", str(ROOT / "tools" / "stop.ps1"), "-Port", str(PORT), "-Root", str(HOME)])
    before = log.read_text(encoding="utf-8").count(" starting")
    subprocess.Popen([str(other / "Hellrider.exe")])
    wait("it is starting", 60, lambda: log.read_text(encoding="utf-8").count(" starting") > before)
    subprocess.Popen([str(HOME / "Hellrider.exe")])
    runs(M["build"])
    time.sleep(8)
    assert call("/api/app/version")["build"] == M["build"] and pythons() == 1, pythons()
    shutil.rmtree(other, ignore_errors=True)


def main():
    tmp = Path(tempfile.mkdtemp())
    step("an older Hellrider to copy from")
    old = tmp / "old one"
    (old / "app").mkdir(parents=True)
    (old / "app" / "main.py").write_text("")
    (old / "data" / "sounds").mkdir(parents=True)
    (old / "data" / "webview").mkdir()
    (old / "data" / "webview" / "cache").write_text("x")
    (old / "data" / "sounds" / "roar.wav").write_bytes(b"RIFF")
    (old / "data" / "settings.json").write_text(json.dumps({"port": PORT, "autostart": not TEST, "hotkeys": {"enabled": False}, "discord": {"token": TOKEN}}))
    setup = DIST / ("Hellrider-Test-Setup.exe" if TEST else "Hellrider-Setup.exe")
    quiet = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOSTART"]

    step("install on a PC that never had a Hellrider")
    r = subprocess.run([str(setup), *quiet, f"/LOG={tmp / 'fresh.log'}"], timeout=600)
    assert r.returncode == 0 and (HOME / "Hellrider.exe").exists(), (r.returncode, (tmp / "fresh.log").read_text(errors="replace")[-2000:])
    assert not (HOME / "data" / "settings.json").exists()
    subprocess.run([str(next(HOME.glob("unins*.exe"))), "/VERYSILENT", "/SUPPRESSMSGBOXES"], check=True, timeout=300)
    wait("it is gone again", 60, lambda: not (HOME / "Hellrider.exe").exists() and not list(HOME.glob("unins*.exe")))

    before = "C:\\Windows\\System32\\cmd.exe"
    ps(f"Register-ScheduledTask -TaskName Hellrider -Force -Action (New-ScheduledTaskAction -Execute '{before}')")

    (old / "tools").mkdir()                       # what opened and started the older one (app/leftovers.py)
    (old / "run.bat").write_text("")
    icon = Path(ps("[Environment]::GetFolderPath('Desktop')")) / "Old one.lnk"
    ps(f"$l = (New-Object -ComObject WScript.Shell).CreateShortcut('{icon}'); $l.TargetPath = '{old}\\run.bat'; $l.Save()")
    assert icon.exists()
    if not TEST:
        ps("Register-ScheduledTask -TaskName Hellrider -Force -Action (New-ScheduledTaskAction -Execute 'pythonw.exe' "
           f"-Argument '\"{old}\\tools\\boot.pyw\"')")
        assert task() == "pythonw.exe", task()

    step("install")
    t0 = time.monotonic()
    subprocess.run([str(setup), *quiet, f"/FROM={old}",
                    f"/LOG={tmp / 'setup.log'}"], check=True, timeout=600)
    print(f"installed in {time.monotonic() - t0:.0f} s")
    assert (HOME / "data" / "sounds" / "roar.wav").exists(), (tmp / "setup.log").read_text(errors="replace")[-3000:]
    assert not (HOME / "data" / "webview").exists()
    assert json.loads((HOME / "data" / "settings.json").read_text())["port"] == PORT
    assert icon.exists() == TEST, "the older one's icon: Setup removes it, a test version leaves it"
    # "Start with Windows" was on in the old one: now it is this one that starts
    assert task().lower() == (before if TEST else str(HOME / "Hellrider.exe")).lower(), task()
    icon.unlink(missing_ok=True)

    step("the preview")
    menu = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    assert (menu / f"{HOME.name} Preview.lnk").exists(), sorted(p.name for p in menu.glob("*.lnk"))
    program, runtime = (HOME / "current.txt").read_text().split()
    subprocess.run([str(HOME / "runtime" / runtime / "python.exe"), "-m", "app.preview", "--to", str(tmp / "preview.html")],
                   cwd=HOME / "versions" / program, check=True, timeout=60)
    assert "Hellrider preview" in (tmp / "preview.html").read_text(encoding="utf-8")

    step("start")
    os.environ.update(HELLRIDER_NO_AUDIO="1", HELLRIDER_UPDATE_API=f"http://127.0.0.1:{WEB}")
    exe = str(HOME / "Hellrider.exe")
    for _ in range(3):                            # impatient: clicked again while nothing shows yet
        subprocess.Popen([exe])
        time.sleep(0.5)
    v = wait("first start", 90, lambda: call("/api/app/version"))
    wait("the token is encrypted", 10, lambda: '"dpapi:' in (HOME / "data" / "settings.json").read_text())
    s = urllib.request.urlopen(urllib.request.Request(URL + "/api/settings", headers=key()), timeout=5).read()
    assert b'"***"' in s and b"token_lost" not in s, s
    time.sleep(5)
    assert pythons() == 1, f"{pythons()} Hellriders after three quick clicks"
    assert v["build"] == M["build"] and v["version"] == M["version"], v
    subprocess.Popen([exe])                       # the shortcut again: no second Hellrider
    time.sleep(5)
    assert pythons() == 1, pythons()
    page = urllib.request.urlopen(urllib.request.Request(URL, headers=key()), timeout=5).read()
    assert b"<title>Hellrider" in page and b"locked" not in page
    try:
        urllib.request.urlopen(URL, timeout=5)
        raise SystemExit("FAILED: the page opens without a key")
    except urllib.error.HTTPError as e:
        assert e.code == 403, e.code
    window = HOME / "versions" / M["program"]["folder"] / "bin" / "HellriderWindow.exe"
    assert window.exists()

    step("a restart, and how long a warm start takes")
    old_pins()
    call("/api/app/restart", post=True)
    time.sleep(3)
    wait("restarted", 60, lambda: call("/api/app/version"))
    pins_are_right()

    step("another version beside it")
    two_versions()

    step("update")
    Releases.folder = tmp / "web"
    Releases.folder.mkdir()
    web = http.server.ThreadingHTTPServer(("127.0.0.1", WEB), Releases)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    good, bad = M["build"] + 1, M["build"] + 2
    release(Releases.folder, good)
    u = call("/api/update/check", post=True)
    assert u["available"] and u["available"]["build"] == good, u
    assert u["available"]["size"] < 20e6, "an update without a new runtime has to be small"
    print("size of the update:", u["available"]["size"])
    assert call("/api/update/install", post=True)["ok"]
    wait("updated", 120, lambda: call("/api/app/version")["build"] == good)
    r = wait("result told", 30, lambda: call("/api/update")["result"])
    assert r["ok"], r
    for f in (HOME / "data").rglob("*.json"):
        assert TOKEN not in f.read_text(encoding="utf-8", errors="replace"), f
    assert json.loads((HOME / "data" / "settings.json").read_text())["port"] == PORT

    step("a damaged download is not installed")
    release(Releases.folder, bad, damaged=True)
    assert call("/api/update/check", post=True)["available"]["build"] == bad
    assert call("/api/update/install", post=True)["ok"]
    print(wait("refused", 60, lambda: call("/api/update")["error"]))
    assert call("/api/app/version")["build"] == good and not list((HOME / "versions").glob(f"*b{bad}*"))
    assert f"-b{bad}" not in (HOME / "current.txt").read_text()
    bad += 1

    step("a broken update goes back")
    release(Releases.folder, bad, broken=True)
    assert call("/api/update/check", post=True)["available"]["build"] == bad
    assert call("/api/update/install", post=True)["ok"]
    wait("the update was tried", 60, lambda: "going back" in (HOME / "logs" / "update.log").read_text())
    wait("the old one is back", 60, lambda: call("/api/app/version")["build"] == good)
    r = wait("result told", 30, lambda: call("/api/update")["result"])
    assert r["ok"] is False, r
    assert pythons() == 1, pythons()

    step("start with Windows")
    req = urllib.request.Request(URL + "/api/settings", data=b'{"autostart": true}', method="PUT",
                                 headers={"Content-Type": "application/json", **key()})
    urllib.request.urlopen(req, timeout=60).read()
    wait("the logon task", 30, lambda: task().lower() == exe.lower())
    subprocess.run(["powershell", "-NoProfile", "-File", str(ROOT / "tools" / "stop.ps1"), "-Port", str(PORT), "-Root", str(HOME)])
    # the task's program with the task's argument, as at a logon (the task itself would lack this test's environment)
    subprocess.Popen([exe, "--boot"])
    wait("started like at logon", 60, lambda: call("/api/app/version"))

    step("uninstall")
    un = next(HOME.glob("unins*.exe"))
    subprocess.run([str(un), "/VERYSILENT", "/SUPPRESSMSGBOXES"], check=True, timeout=300)
    wait("the program is gone", 60, lambda: not (HOME / "Hellrider.exe").exists() and not (HOME / "versions").exists())
    assert (HOME / "data" / "settings.json").exists(), "the settings must stay"
    assert (task() == before) if TEST else (task() == ""), task()
    assert pythons() == 0
    print("\nALL GOOD")


if __name__ == "__main__":
    main()
