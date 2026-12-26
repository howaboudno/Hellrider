"""The Update button: looks for a newer Hellrider on GitHub, soon after a start,
once a day after that and when asked to. It only looks: nothing is downloaded or
installed until the button is pressed.

Only a Hellrider that came from Hellrider-Setup.exe updates itself. It lives in

    HOME/Hellrider.exe          starts what current.txt names
    HOME/current.txt            line 1: folder in versions/, line 2: folder in runtime/
    HOME/versions/<version>/    the program, one folder per version
    HOME/runtime/<id>/          Python and the libraries; most updates keep it
    HOME/data, samples, logs    the user's own

so an update is downloaded and unpacked beside the version that keeps playing,
and only then tools/apply_update.py rewrites current.txt and restarts. If the
new version does not answer, current.txt goes back and the old one starts.

A release holds update.json (written by tools/setup/build.py) with the size
and sha256 of each part. Versions on the channel "stable" follow GitHub's
latest release. A test version follows the pre-releases of its own step only,
so nobody is offered one who did not install one.
"""

import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

from . import VERSION, net, paths, storage

log = logging.getLogger("update")

HOSTS = (".github.com", ".githubusercontent.com")
RESULT = "update-result.json"
RESULT_WAIT_S = 120
FIRST_LOOK_S = 60             # after a start: the voice and the music go first
EVERY_S, AGAIN_S = 24 * 3600, 3600      # again when GitHub could not be reached
_SAFE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,80}\Z")


class UpdateError(Exception):
    """A sentence for the user."""


def _open(url: str, timeout: float = 20.0):
    api = os.environ.get("HELLRIDER_UPDATE_API")          # tests: a server on this PC
    if not url.startswith("https://") and not (api and url.startswith(api)):
        raise UpdateError("The update has an address Hellrider does not trust.")
    req = urllib.request.Request(url, headers={"User-Agent": "Hellrider", "Accept": "application/octet-stream"
                                               if "/releases/assets/" in url else "application/vnd.github+json"})
    r = net.urlopen(req, timeout=timeout)
    u = urllib.parse.urlsplit(r.geturl())                 # GitHub passes a download on to another of its own
    if not (u.scheme == "https" and ("." + (u.hostname or "")).endswith(HOSTS)) \
            and not (api and r.geturl().startswith(api)):
        r.close()
        raise UpdateError("The update has an address Hellrider does not trust.")
    return r


def pick(releases: list, channel: str) -> dict | None:
    """The newest release of this channel. Test releases are tagged
    <channel>-b<build number>."""
    best, best_n = None, -1
    for r in releases:
        m = re.fullmatch(re.escape(channel) + r"-b(\d+)", str(r.get("tag_name") or ""))
        if m and not r.get("draft") and int(m.group(1)) > best_n:
            best, best_n = r, int(m.group(1))
    return best


def unpack(archive: Path, dest: Path) -> None:
    """Into dest, all or nothing; refuses a path that would leave it."""
    tmp = dest.with_name(dest.name + ".new")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    root = tmp.resolve()
    with zipfile.ZipFile(archive) as z:
        for n in z.namelist():
            if not (root / n).resolve().is_relative_to(root):
                raise UpdateError("The download is not a Hellrider update.")
        z.extractall(tmp)
    shutil.rmtree(dest, ignore_errors=True)
    os.replace(tmp, dest)


class Updater:
    def __init__(self, on_change=None, home: Path | None = None, build: dict | None = None):
        self.home = Path(home or paths.HOME)
        self.build = paths.build() if build is None else build
        self.supported = bool(self.build.get("repo")) and (self.home / "current.txt").exists()
        self.on_change = on_change or (lambda: None)
        self.status = "idle"         # idle | checking | downloading | ready | installing
        self.error = ""
        self.progress = 0
        self.checked_at = 0.0
        self.found: dict | None = None
        self.result: dict | None = None      # how the last update ended ...
        self.told = False                    # ... and whether a page has said so
        self._assets: dict[str, str] = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()

    # ------------------------------------------------------------ for the page

    def snapshot(self) -> dict:
        f = self.found
        return {"version": VERSION, "build": self.build.get("build"), "channel": self.build.get("channel"),
                "title": self.build.get("title"), "supported": self.supported, "status": self.status,
                "error": self.error, "progress": self.progress, "checked_at": self.checked_at,
                "result": self.result, "told": self.told,
                "available": None if not f else {"version": f["version"], "build": f["build"],
                                                 "notes": f.get("notes", ""), "size": self._size(f)}}

    def _set(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)
        self.on_change()

    def _await_result(self):
        """tools/apply_update.py writes how it went once it has seen this very
        Hellrider run for a while, so the file comes after the start."""
        f = self.home / "data" / RESULT
        for _ in range(RESULT_WAIT_S):
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
                f.unlink()
                if isinstance(d, dict):
                    if d.get("ok"):
                        storage.seal_copies(self.home / "data")
                    self._set(result=d, told=False)
                return
            except (OSError, ValueError):
                if self._stop.wait(1.0):
                    return

    def seen(self):
        self._set(told=True)

    # ------------------------------------------------------------ looking

    def start(self):
        if self.supported:
            threading.Thread(target=self._await_result, name="update-result", daemon=True).start()
            threading.Thread(target=self._daily, name="update-look", daemon=True).start()

    def _daily(self):
        wait = FIRST_LOOK_S
        while not self._stop.wait(wait):
            before = self.checked_at
            self.check(quiet=True)
            wait = EVERY_S if self.checked_at != before else AGAIN_S

    def stop(self):
        self._stop.set()

    def _api(self) -> str:
        base = os.environ.get("HELLRIDER_UPDATE_API") or "https://api.github.com"
        return f"{base}/repos/{self.build['repo']}/releases"

    def check(self, quiet: bool = False) -> dict:
        """Ask GitHub. `quiet`: nobody asked, so nobody hears that it failed."""
        if not self.supported:
            return self.snapshot()
        with self._lock:
            if self.status not in ("idle",):
                return self.snapshot()
            self._set(status="checking", error=self.error if quiet else "")
            try:
                self.found = self._look()
                self.checked_at = time.time()
                if self.found:
                    log.info("update available: %s (build %s)", self.found["version"], self.found["build"])
            except UpdateError as e:
                log.info("update check: %s", e)
                self.error = self.error if quiet else str(e)
            except (OSError, ValueError, KeyError, TypeError) as e:
                log.info("update check: %s", e)
                if not quiet:
                    self.error = ("Something answered that could not prove it is GitHub, so Hellrider did not look any further. "
                                  "Is the date of this PC right?" if net.unverified(e) else "Could not reach GitHub to look for an update.")
            self._set(status="idle")
        return self.snapshot()

    def _look(self) -> dict | None:
        channel = self.build.get("channel") or "stable"
        if channel == "stable":
            try:
                with _open(self._api() + "/latest") as r:
                    release = json.load(r)
            except urllib.error.HTTPError as e:
                if e.code == 404:                       # nothing published yet
                    return None
                raise
        else:
            with _open(self._api() + "?per_page=100") as r:
                release = pick(json.load(r), channel)
        if not release:
            return None
        assets = {a["name"]: a["browser_download_url"] for a in release.get("assets") or []}
        if "update.json" not in assets:
            return None
        with _open(assets["update.json"]) as r:
            m = json.load(r)
        if m.get("channel") != channel or int(m["build"]) <= int(self.build.get("build") or 0):
            return None
        for part in (m["program"], m["runtime"]):
            if not (_SAFE.match(part["folder"]) and _SAFE.match(part["name"]) and part["name"] in assets
                    and re.fullmatch(r"[0-9a-f]{64}", part["sha256"])):
                raise UpdateError("The newest release is not complete. Try again later.")
        self._assets = assets
        return m

    # ------------------------------------------------------------ installing

    def _parts(self, m: dict) -> list[tuple[dict, Path]]:
        """What still has to come: always the program, the runtime when it is a new one."""
        out = [(m["program"], self.home / "versions" / m["program"]["folder"])]
        rt = self.home / "runtime" / m["runtime"]["folder"]
        if not (rt / "pythonw.exe").exists() and not (rt / "python").exists():
            out.append((m["runtime"], rt))
        return out

    def _size(self, m: dict) -> int:
        return sum(int(p["size"]) for p, _ in self._parts(m))

    def install(self, restart) -> dict:
        """Download, unpack, hand over to tools/apply_update.py; `restart` then
        quits this Hellrider. Returns at once."""
        if not self.supported:
            raise UpdateError("This copy of Hellrider was not installed with Hellrider-Setup.exe, "
                              "so it cannot update itself.")
        with self._lock:
            if self.status != "idle":
                raise UpdateError("An update is already on its way.")
            if not self.found:
                raise UpdateError("There is no newer version.")
            self._set(status="downloading", progress=0, error="")
        threading.Thread(target=self._install, args=(self.found, restart), name="update", daemon=True).start()
        return self.snapshot()

    def _install(self, m: dict, restart):
        tmp = self.home / "data" / "update-download"
        try:
            shutil.rmtree(tmp, ignore_errors=True)
            tmp.mkdir(parents=True)
            parts, total, done = self._parts(m), self._size(m), 0
            if shutil.disk_usage(self.home).free < total * 5 + 200_000_000:
                raise UpdateError("There is not enough free space on this disk for the update.")
            for part, dest in parts:
                f = tmp / part["name"]
                done = self._fetch(self._assets[part["name"]], f, part, done, total)
                unpack(f, dest)
                f.unlink()
            self._set(status="installing", progress=100)
            self._hand_over(m)
            log.info("update to %s: restarting", m["version"])
            restart()
        except UpdateError as e:
            self._fail(str(e))
        except zipfile.BadZipFile:
            self._fail("The download was damaged. Nothing was changed; try again.")
        except OSError as e:
            self._fail(f"The update could not be downloaded ({e}). Nothing was changed.")
        except Exception as e:
            log.exception("update")
            self._fail(f"The update did not work ({e}). Nothing was changed.")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def _fail(self, words: str):
        log.warning("update: %s", words)
        self._set(status="idle", error=words, progress=0)

    def _fetch(self, url: str, dest: Path, part: dict, done: int, total: int) -> int:
        h, got = hashlib.sha256(), 0
        with _open(url, timeout=30) as r, open(dest, "wb") as f:
            while chunk := r.read(256 * 1024):
                h.update(chunk)
                f.write(chunk)
                got += len(chunk)
                if got > int(part["size"]):
                    break
                p = min(99, int((done + got) * 100 / max(1, total)))
                if p != self.progress:
                    self._set(progress=p)
        if got != int(part["size"]) or h.hexdigest() != part["sha256"]:
            raise UpdateError("The download did not arrive whole. Nothing was changed; try again.")
        return done + got

    def _hand_over(self, m: dict):
        port = storage.read_settings(self.home / "data" / "settings.json").get("port") or 8787
        cmd = [sys.executable, str(paths.ROOT / "tools" / "apply_update.py"), "--home", str(self.home),
               "--program", m["program"]["folder"], "--runtime", m["runtime"]["folder"],
               "--build", str(m["build"]), "--version", str(m["version"]), "--port", str(port),
               "--wait", str(os.getpid())]
        # not in the program folder: nothing may hold the version that goes
        subprocess.Popen(cmd, cwd=str(self.home), close_fds=True, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                         | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
