"""Startup manager: a full-size GoXLR needs the GoXLR Utility's service
(goxlr-daemon.exe) for the fader link and the GoXLR tab, so Hellrider starts it,
hidden, and closes the little window it pops up. The user can then take it out
of Windows' startup. Its path is found automatically and can be overridden in
the settings file.
"""

import logging
import ntpath
import os
import subprocess
import threading
import time

from .winutil import is_running

log = logging.getLogger("launcher")

GOXLR_EXE = "goxlr-daemon.exe"
GOXLR_UI_EXE = "goxlr-utility-ui.exe"
SNAPSHOT_TTL = 5.0            # process scans are not free: cache them for the UI

DEFAULTS = {"goxlr": True, "close_goxlr_ui": True, "goxlr_path": None}


def clean(cfg: dict | None) -> dict:
    out = dict(DEFAULTS)
    if isinstance(cfg, dict):
        for k in ("goxlr", "close_goxlr_ui"):
            if k in cfg:
                out[k] = bool(cfg[k])
        v = cfg.get("goxlr_path")
        # this program and no other: a settings file must not be a way to start something
        out["goxlr_path"] = v.strip() if isinstance(v, str) and ntpath.basename(v.strip()).lower() == GOXLR_EXE else None
    return out


def find_goxlr() -> str | None:
    for c in (r"C:\Program Files\GoXLR Utility\goxlr-daemon.exe",
              os.path.expandvars(r"%LOCALAPPDATA%\Programs\goxlr-utility\goxlr-daemon.exe")):
        if os.path.isfile(c):
            return c
    return None


class Launcher:
    def __init__(self, cfg: dict | None, native_goxlr: bool = False):
        self.cfg = clean(cfg)
        self.native_goxlr = native_goxlr     # Hellrider runs the GoXLR: the Utility must stay off
        self.report: dict[str, str] = {}
        self.version = 0
        self._snap: dict | None = None
        self._snap_at = 0.0

    def configure(self, cfg: dict) -> dict:
        # the path comes from the settings file only, not from a page
        self.cfg = clean({**self.cfg, **(cfg or {}), "goxlr_path": self.cfg["goxlr_path"]})
        return self.cfg

    def start_all(self):
        threading.Thread(target=self._start_all, name="launcher", daemon=True).start()

    def _start_all(self):
        if self.cfg["goxlr"] and not self.native_goxlr:
            self.report["goxlr"] = self._start_goxlr()
        self.version += 1
        self._snap = None

    # ------------------------------------------------------------ GoXLR Utility

    def _start_goxlr(self) -> str:
        if is_running(GOXLR_EXE):
            msg = "already running"
        else:
            path = self.cfg["goxlr_path"] or find_goxlr()
            if not path:
                return "goxlr-daemon.exe not found"
            try:
                subprocess.Popen([path], close_fds=True, cwd=os.path.dirname(path),
                                 creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
                msg = "started"
            except OSError as e:
                return f"could not start: {e}"
        if self.cfg["close_goxlr_ui"]:
            # the daemon may pop its viewer window; Hellrider embeds the same page
            for _ in range(20):
                time.sleep(0.5)
                if is_running(GOXLR_UI_EXE):
                    subprocess.run(["taskkill", "/IM", GOXLR_UI_EXE], capture_output=True)
                    msg += ", viewer window closed"
                    break
        return msg

    def snapshot(self) -> dict:
        """What the Settings page shows. Cached for a few seconds: it is part
        of every state push, and a process scan per push would cost the audio
        callbacks their GIL time."""
        now = time.monotonic()
        if self._snap is None or now - self._snap_at > SNAPSHOT_TTL:
            self._snap = {"cfg": self.cfg, "report": self.report,
                          "goxlr_running": is_running(GOXLR_EXE),
                          "goxlr_path": self.cfg["goxlr_path"] or find_goxlr()}
            self._snap_at = now
        return self._snap
