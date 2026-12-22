"""Small Windows helpers shared by the routines, the launcher and main:
process lookup by image name, top-level windows of a process, WM_CLOSE, and
the user's default browser with its "new window" flag.

Everything here degrades to "nothing found" rather than raising, so a
missing psutil or an odd registry never stops a session routine.
"""

import logging
import os

log = logging.getLogger("winutil")


def pids_named(exe: str) -> list[int]:
    """PIDs of every process whose image name is `exe` (case-insensitive)."""
    try:
        import psutil
        want = exe.lower()
        return [p.pid for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() == want]
    except Exception:
        return []


def is_running(exe: str) -> bool:
    return bool(pids_named(exe))


def top_windows_of(exes) -> list[int]:
    """Visible, unowned top-level windows (HWNDs) of processes with these image names."""
    import ctypes
    from ctypes import wintypes
    pids = set()
    for x in exes:
        pids.update(pids_named(x))
    if not pids:
        return []
    out = []
    u32 = ctypes.windll.user32

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, lparam):
        if not u32.IsWindowVisible(hwnd):
            return True
        pid = wintypes.DWORD()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids and u32.GetWindow(hwnd, 4) == 0:      # GW_OWNER == 0: top-level
            out.append(int(hwnd))
        return True
    u32.EnumWindows(cb, 0)
    return out


def close_hwnd(hwnd: int) -> bool:
    """Ask a window to close (WM_CLOSE). False if the handle is gone already."""
    import ctypes
    u32 = ctypes.windll.user32
    if not u32.IsWindow(hwnd):
        return False
    u32.PostMessageW(hwnd, 0x0010, 0, 0)          # WM_CLOSE
    return True


def hide_hwnd(hwnd: int) -> None:
    import ctypes
    ctypes.windll.user32.ShowWindow(hwnd, 0)       # SW_HIDE


def default_browser() -> list[str] | None:
    """The user's default http handler as [exe, new-window-flag], or None if
    it isn't a browser we know how to ask for a new window."""
    import winreg
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\http\UserChoice",
        ) as k:
            progid = winreg.QueryValueEx(k, "ProgId")[0]
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, rf"{progid}\shell\open\command") as k:
            cmd = winreg.QueryValueEx(k, None)[0].strip()
    except OSError:
        return None
    exe = cmd[1:cmd.index('"', 1)] if cmd.startswith('"') else cmd.split(" ", 1)[0]
    name = os.path.basename(exe).lower()
    if "firefox" in name:
        return [exe, "-new-window"]
    if any(b in name for b in ("chrome", "msedge", "brave", "vivaldi", "opera", "chromium")):
        return [exe, "--new-window"]
    return None


BROWSER_EXES = ("firefox.exe", "chrome.exe", "msedge.exe", "brave.exe", "vivaldi.exe", "opera.exe")
