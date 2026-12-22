"""Startup manager: Hellrider starts the helpers it depends on, hidden.

  * GoXLR Utility service (goxlr-daemon.exe) - must run for the fader link
    and the GoXLR tab; its own little UI window is closed if it pops up.
  * YouTube Music Desktop - must run (it is the player); started and then
    hidden to its tray icon (WM_CLOSE with "hide to tray on close", else
    the window is hidden).

So the user can remove both from Windows startup and boot straight into
one window. Paths are found automatically (running process, registry,
known folders) and can be overridden in settings.
"""

import glob
import logging
import os
import subprocess
import threading
import time

from .winutil import close_hwnd, hide_hwnd, is_running, top_windows_of

log = logging.getLogger("launcher")

GOXLR_EXE = "goxlr-daemon.exe"
GOXLR_UI_EXE = "goxlr-utility-ui.exe"
YTM_EXE = "youtube-music-desktop-app.exe"
SNAPSHOT_TTL = 5.0            # process scans are not free: cache them for the UI

DEFAULTS = {"goxlr": True, "ytmusic": True, "close_goxlr_ui": True,
            "goxlr_path": None, "ytmusic_path": None}


def clean(cfg: dict | None) -> dict:
    out = dict(DEFAULTS)
    if isinstance(cfg, dict):
        for k in ("goxlr", "ytmusic", "close_goxlr_ui"):
            if k in cfg:
                out[k] = bool(cfg[k])
        for k in ("goxlr_path", "ytmusic_path"):
            v = cfg.get(k)
            out[k] = v.strip() if isinstance(v, str) and v.strip() else None
    return out


def find_goxlr() -> str | None:
    for c in (r"C:\Program Files\GoXLR Utility\goxlr-daemon.exe",
              os.path.expandvars(r"%LOCALAPPDATA%\Programs\goxlr-utility\goxlr-daemon.exe")):
        if os.path.isfile(c):
            return c
    return None


def find_ytmusic() -> str | None:
    base = os.path.expandvars(r"%LOCALAPPDATA%\youtube_music_desktop_app")
    cands = sorted(glob.glob(os.path.join(base, "app-*", "youtube-music-desktop-app.exe")))
    if cands:
        return cands[-1]                       # newest version folder
    upd = os.path.join(base, "Update.exe")
    return upd if os.path.isfile(upd) else None


class Launcher:
    def __init__(self, cfg: dict | None, native_goxlr: bool = False, own_player: bool = False):
        self.own_player = own_player         # Hellrider plays YouTube Music itself: leave the other one shut
        self.cfg = clean(cfg)
        self.native_goxlr = native_goxlr     # Hellrider runs the GoXLR: the Utility must stay off
        self.report: dict[str, str] = {}
        self.version = 0
        self._snap: dict | None = None
        self._snap_at = 0.0

    def configure(self, cfg: dict) -> dict:
        self.cfg = clean({**self.cfg, **(cfg or {})})
        return self.cfg

    def start_all(self):
        threading.Thread(target=self._start_all, name="launcher", daemon=True).start()

    def _start_all(self):
        if self.cfg["goxlr"] and not self.native_goxlr:
            self.report["goxlr"] = self._start_goxlr()
        if self.cfg["ytmusic"] and not self.own_player:
            self.report["ytmusic"] = self._start_ytmusic()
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

    # ------------------------------------------------------------ YouTube Music

    def _start_ytmusic(self) -> str:
        exe = YTM_EXE
        was_running = is_running(exe)
        if not was_running:
            path = self.cfg["ytmusic_path"] or find_ytmusic()
            if not path:
                return "YouTube Music Desktop not found"
            try:
                if path.lower().endswith("update.exe"):
                    subprocess.Popen([path, "--processStart", exe], close_fds=True,
                                     creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
                else:
                    subprocess.Popen([path], close_fds=True, cwd=os.path.dirname(path),
                                     creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
            except OSError as e:
                return f"could not start: {e}"
        # hide its window: it keeps playing and stays in its tray icon
        hidden = self._hide_ytmusic_window(timeout=25.0 if not was_running else 3.0)
        return ("already running" if was_running else "started") + (", window hidden" if hidden else "")

    def _hide_ytmusic_window(self, timeout: float) -> bool:
        hide_on_close = False
        try:
            import json
            cfgp = os.path.expandvars(r"%APPDATA%\YouTube Music Desktop App\config.json")
            with open(cfgp, encoding="utf-8") as f:
                hide_on_close = bool(json.load(f).get("general", {}).get("hideToTrayOnClose"))
        except Exception:
            pass
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            wins = top_windows_of((YTM_EXE,))
            if wins:
                time.sleep(1.5)                  # let it finish loading before hiding
                for h in top_windows_of((YTM_EXE,)):
                    if hide_on_close:
                        close_hwnd(h)            # "hide to tray on close" is on: a clean tray-hide
                    else:
                        hide_hwnd(h)             # SW_HIDE; its tray icon restores it
                return True
            time.sleep(0.5)
        return False

    def snapshot(self) -> dict:
        """What the Settings page shows. Cached for a few seconds: it is part
        of every state push, and a process scan per push would cost the audio
        callbacks their GIL time."""
        now = time.monotonic()
        if self._snap is None or now - self._snap_at > SNAPSHOT_TTL:
            self._snap = {"cfg": self.cfg, "report": self.report, "own_player": self.own_player,
                          "goxlr_running": is_running(GOXLR_EXE),
                          "ytmusic_running": is_running(YTM_EXE),
                          "goxlr_path": self.cfg["goxlr_path"] or find_goxlr(),
                          "ytmusic_path": self.cfg["ytmusic_path"] or find_ytmusic()}
            self._snap_at = now
        return self._snap
