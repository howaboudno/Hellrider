"""One Hellrider at a time. A start takes a while before its window shows (the
first after installing took 16 s), and a second click in that time used to
start a second Hellrider: both on the GoXLR, both with a music player.

Another version on the same port (a test version beside the normal one) is not
"already running": the one that was clicked takes its place. tools/boot.pyw does
that when the other is up; here it is one that was still starting then."""

import json
import logging
import os
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

from . import guard, paths

log = logging.getLogger("single")
WAIT_S = 60.0
_held = []                      # kept until this program ends, however it ends


class _Lock:
    """Windows lets go of it by itself when its owner dies."""

    def __init__(self, port: int):
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            k = ctypes.WinDLL("kernel32", use_last_error=True)
            k.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
            k.CreateMutexW.restype = wintypes.HANDLE
            k.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
            k.WaitForSingleObject.restype = wintypes.DWORD
            self._k, self._h = k, k.CreateMutexW(None, False, f"Local\\Hellrider.App.{port}")
            if not self._h:
                raise OSError(ctypes.get_last_error(), "CreateMutex")
        else:
            self._f = open(Path(tempfile.gettempdir()) / f"hellrider-{port}.lock", "a")

    def take(self) -> bool:
        if os.name == "nt":
            return self._k.WaitForSingleObject(self._h, 0) in (0x0, 0x80)      # free, or its owner died
        import fcntl
        try:
            fcntl.flock(self._f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            return False


def _ask(port: int, path: str, post: bool = False) -> dict | None:
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=b"" if post else None,
                                     method="POST" if post else "GET",
                                     headers={guard.HEADER: guard.read_key(paths.DATA, "local")})
        with urllib.request.urlopen(req, timeout=2) as r:
            return json.load(r)
    except (OSError, ValueError):
        return None


def _stop_other(port: int) -> None:
    try:
        subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                        str(paths.ROOT / "tools" / "stop.ps1"), "-Port", str(port), "-Root", str(paths.HOME), "-PortOnly"],
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        log.warning("could not stop the other version: %s", e)


def first(port: int, show: bool = False, wait: float = WAIT_S) -> bool:
    """Is this the Hellrider to go on? Waits while another one is still
    quitting (then: yes) or still starting (then: no, and its window shows).
    `show`: somebody clicked, so another version makes way for this one."""
    try:
        lock = _Lock(port)
    except OSError as e:
        log.warning("cannot tell whether Hellrider already runs: %s", e)
        return True
    end, said, stopped = time.monotonic() + wait, False, False
    mine = paths.build()
    while not lock.take():
        if not said:
            said = True
            log.info("another Hellrider is starting or quitting: waiting for it")
        there = None if stopped else _ask(port, "/api/app/version")
        if there is not None and show and any(there.get(k) != mine.get(k) for k in ("build", "channel")):
            log.info("another version runs (%s, build %s): taking its place", there.get("channel"), there.get("build"))
            _stop_other(port)
            stopped = True
            continue
        if there is not None:
            if show:
                _ask(port, "/api/app/show", post=True)
            log.info("Hellrider already runs: this second one stops here")
            return False
        if time.monotonic() > end:
            log.warning("the other Hellrider does not answer: starting anyway")
            break
        time.sleep(0.25)
    _held.append(lock)
    return True
