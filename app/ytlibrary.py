"""The user's YouTube Music library: the playlists they saved, other people's too.

Neither YouTube Music Desktop's companion server nor Google's official API
passes those on; only YouTube Music's own web page has them. So Hellrider's
window program opens that page (app/shell: HellriderWindow.exe --library), the
user signs in to Google in it once, and from then on it is opened unseen for a
few seconds now and then to read the list (app/shell/library.js).

The sign-in lives in that browser profile, data/ytmusic, which Windows
encrypts for this user; it never passes through here. What was read is kept in
data/ytm_library.json, so the playlists are there at once after a start.
"""

import json
import logging
import shutil
import subprocess
import threading
import time
from pathlib import Path

from . import paths, storage

log = logging.getLogger("ytlibrary")

SCRIPT = Path(__file__).resolve().parent / "shell" / "library.js"
FIRST_AFTER = 20.0            # s after the start: not while everything else is starting
EVERY = 6 * 3600.0
RETRY = 15 * 60.0             # after a failure
CLOSED, TOO_LONG, REFUSED = 3, 4, 5       # exit codes of the window program


def _rows(raw) -> list[dict]:
    out, seen = [], set()
    for p in raw if isinstance(raw, list) else []:
        pid = str(p.get("id") or "").removeprefix("VL") if isinstance(p, dict) else ""
        if len(pid) < 10 or pid in seen:                    # LM, SE: YouTube Music's own lists
            continue
        seen.add(pid)
        thumb = p.get("thumb")
        out.append({"id": pid, "title": str(p.get("title") or "").strip()[:200] or pid,
                    "thumb": thumb if str(thumb or "").startswith("https://") else None,
                    "by": str(p.get("by") or "")[:200], "owned": bool(p.get("owned"))})
    return out


class Library:
    def __init__(self, folder: Path, on_change=None, program=None, player=None):
        self._player = player                               # player.Player, which uses the same sign-in
        self._cache = folder / "ytm_library.json"
        self._profile = folder / "ytmusic"
        self._out = folder / "ytm_library.new.tmp"
        self._on_change = on_change or (lambda: None)
        self._program = program or _program
        d = storage.load_json(self._cache, {})
        d = d if isinstance(d, dict) else {}
        self.signed_in = bool(d.get("signed_in"))
        self.at = float(d.get("at") or 0)
        self._playlists = _rows(d.get("playlists"))
        self.error = ""
        self.busy = ""                                      # "", "signin" or "read"
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        self._stop = threading.Event()
        self._wake = threading.Event()

    def start(self) -> None:
        threading.Thread(target=self._loop, name="ytlibrary", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        self._end_program()

    def _end_program(self) -> None:
        p = self._proc
        if p is not None and p.poll() is None:
            p.terminate()

    def snapshot(self) -> dict:
        return {"signed_in": self.signed_in, "busy": self.busy, "error": self.error, "at": self.at,
                "count": len(self._playlists)}

    def rows(self) -> list[dict]:
        return list(self._playlists)

    def _loop(self) -> None:
        wait = FIRST_AFTER
        while True:
            self._wake.wait(wait)
            self._wake.clear()
            if self._stop.is_set():
                return
            wait = EVERY
            if self.signed_in and not self._run("read"):
                wait = RETRY if self.signed_in else EVERY

    # ------------------------------------------------------------ asked for

    def refresh(self) -> None:
        """Read it again soon (does nothing when not signed in)."""
        self._wake.set()

    def sign_in(self) -> str | None:
        """Opens the sign-in window on this PC. An error, or None."""
        if self.busy == "signin":
            return "The sign-in window is already open on the PC"
        threading.Thread(target=self._run, args=("signin",), name="ytlibrary-signin", daemon=True).start()
        return None

    def sign_out(self) -> None:
        self._end_program()
        playing = self._player is not None and self._player.status != "off"
        if playing:
            self._player.stop()                             # it holds the profile open
        try:
            self._forget()
        finally:
            if playing:
                self._player.start()

    def _forget(self) -> None:
        with self._lock:                                    # whatever ran has ended
            self.signed_in, self._playlists, self.at, self.error = False, [], 0.0, ""
            self._save()
            for _ in range(20):                             # the browser lets go of its files a moment later
                shutil.rmtree(self._profile, ignore_errors=True)
                if not self._profile.exists():
                    break
                time.sleep(0.25)
            else:
                self.error = "The sign-in could not be removed completely. Restart Hellrider and sign out again."
        self._on_change()

    # ------------------------------------------------------------ the window program

    def _save(self) -> None:
        storage.atomic_write_json(self._cache, {"signed_in": self.signed_in, "at": self.at,
                                                "playlists": self._playlists})

    def _run(self, what: str) -> bool:
        with self._lock:
            if self._stop.is_set() or (what == "read" and not self.signed_in):
                return False
            self.busy = what
            self._on_change()
            t0 = time.monotonic()
            try:
                self._take(what, self._ask(what))
                self.error = ""
                if what == "signin" and self._player is not None:
                    self._player.reload()                   # it is signed in now too
                log.info("library %s: %d playlists in %.1f s", what, len(self._playlists), time.monotonic() - t0)
                return True
            except _Closed:
                return False
            except Exception as e:
                if not self._stop.is_set():
                    self.error = str(e)
                    log.warning("library %s: %s", what, e)
                return False
            finally:
                self.busy = ""
                self._on_change()

    def _ask(self, what: str) -> dict:
        exe = self._program()
        if exe is None:
            raise RuntimeError("Hellrider's own window cannot run on this PC, so there is no sign-in")
        self._out.unlink(missing_ok=True)
        try:
            self._proc = subprocess.Popen([*exe, "--library", what, "--data", str(self._profile),
                                           "--out", str(self._out), "--script", str(SCRIPT),
                                           "--log", str(paths.LOGS / "window.log")], close_fds=True)
            code = self._proc.wait(16 * 60 if what == "signin" else 75)
            if code == 0:
                return json.loads(self._out.read_text(encoding="utf-8"))
        except subprocess.TimeoutExpired:
            self._end_program()
            code = TOO_LONG
        finally:
            self._proc = None
            self._out.unlink(missing_ok=True)
        if what == "signin" and code == CLOSED:
            raise _Closed()
        if code == REFUSED:
            raise RuntimeError("Google did not accept the sign-in inside Hellrider's window. Everything else keeps working; "
                               "playlists by other people can still be added by their link")
        raise RuntimeError("YouTube Music took too long to answer" if code == TOO_LONG
                           else f"The YouTube Music window stopped ({code})")

    def _take(self, what: str, d: dict) -> None:
        if d.get("error"):
            raise RuntimeError(f"Could not read your YouTube Music library: {str(d['error'])[:200]}")
        if not d.get("signedIn"):
            self.signed_in = False                          # the list stays: they still play
            self._save()
            raise RuntimeError("The YouTube Music sign-in has run out. Sign in again.")
        self._playlists = _rows(d.get("playlists"))
        self.signed_in, self.at = True, time.time()
        self._save()


class _Closed(Exception):
    """The user closed the sign-in window."""


def _program() -> list[str] | None:
    from . import window
    return [str(window.EXE)] if window.available() else None
