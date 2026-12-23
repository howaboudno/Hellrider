"""The programs a routine may open, each approved once by the user.

Approving is choosing the program in Windows' own file window, which Hellrider
opens on this PC. No request can fill in a path: one that holds the key can make
that window appear, but not answer it. So neither a routine's text, a restored
backup, a web page nor a phone can add a program. A routine names one of the list
(`open "Obsidian"`), and it starts without anything added to its command line.

The list is data/programs.json, which is in no backup: another PC approves its own.
"""

import logging
import ntpath
import os
import re
import secrets
import threading

from . import paths, storage

log = logging.getLogger("programs")

KINDS = (".exe", ".lnk")
MOST = 50
TITLE = "Choose a program Hellrider's routines may open"


def refusal(path: str) -> str | None:
    """Why this cannot be a program of the list, or None."""
    if not re.fullmatch(r"[A-Za-z]:[\\/][^:*?\"<>|]+", path):
        return "Only programs on this PC itself, not on another one in the network"
    if ntpath.splitext(path)[1].lower() not in KINDS:
        return "That is not a program: choose an .exe or its shortcut"
    return None


class Programs:
    def __init__(self, choose=None):
        self.choose = choose or ask_windows          # -> the path, or None = cancelled
        self._asking = threading.Lock()
        d = storage.load_json(paths.DATA / "programs.json", [])
        self.rows = [{k: r[k] for k in ("id", "name", "path")} for r in (d if isinstance(d, list) else [])
                     if isinstance(r, dict) and all(isinstance(r.get(k), str) for k in ("id", "name", "path")) and not refusal(r["path"])][:MOST]

    def _save(self) -> None:
        storage.atomic_write_json(paths.DATA / "programs.json", self.rows)

    def snapshot(self) -> list[dict]:
        return [{**r, "there": os.path.isfile(r["path"])} for r in self.rows]

    def approve(self) -> dict | None:
        """Lets the user choose one. -> its row; None = they chose nothing. Raises ValueError with the reason."""
        if not self._asking.acquire(blocking=False):
            raise ValueError("The window to choose a program is open already")
        try:
            path = self.choose()
            if not path:
                return None
            path = ntpath.normpath(path)
            why = refusal(path)
            if why:
                raise ValueError(why)
            same = next((r for r in self.rows if r["path"].lower() == path.lower()), None)
            if same:
                return same
            if len(self.rows) >= MOST:
                raise ValueError(f"{MOST} programs is the most")
            stem = name = ntpath.splitext(ntpath.basename(path))[0].replace('"', "")
            n = 1
            while any(r["name"].lower() == name.lower() for r in self.rows):
                n += 1
                name = f"{stem} {n}"
            row = {"id": secrets.token_hex(6), "name": name, "path": path}
            self.rows = [*self.rows, row]
            self._save()
            log.info("approved for routines: %s", path)
            return row
        finally:
            self._asking.release()

    def remove(self, pid: str) -> bool:
        row = next((r for r in self.rows if r["id"] == pid), None)
        if row is None:
            return False
        self.rows = [r for r in self.rows if r is not row]
        self._save()
        log.info("no longer approved: %s", row["path"])
        return True

    def find(self, what: str) -> dict | None:
        """By its name in the list, or by exactly the path that was approved."""
        what = what.strip().strip('"').lower()
        return next((r for r in self.rows if what in (r["name"].lower(), r["path"].lower())), None)

    def open(self, what: str) -> str:
        row = self.find(what)
        if row is None:
            raise RuntimeError("not an approved program - approve it once under Programs on the Session tab")
        if not os.path.isfile(row["path"]):
            raise RuntimeError(f"{row['path']} is not there any more - approve the program again")
        start(row["path"])
        return "opened"


def start(path: str) -> None:
    os.startfile(path, cwd=os.path.dirname(path))        # as from the Start menu: a shortcut keeps its own settings


def ask_windows() -> str | None:
    """Blocks until the window is answered. It gets a thread of its own, as it needs COM set up its own way."""
    if os.name != "nt" or os.environ.get("HELLRIDER_NO_AUDIO"):
        return None
    said = []
    t = threading.Thread(target=lambda: said.append(_window()), name="choose-program", daemon=True)
    t.start()
    t.join()
    return said[0] if said else None


def _window() -> str | None:
    """Windows' "Open" window, on top, beginning at the Start menu's shortcuts. -> the path, None = cancelled."""
    import ctypes
    from ctypes import wintypes

    class OPENFILENAMEW(ctypes.Structure):
        _fields_ = [("lStructSize", wintypes.DWORD), ("hwndOwner", wintypes.HWND), ("hInstance", wintypes.HINSTANCE),
                    ("lpstrFilter", ctypes.c_void_p), ("lpstrCustomFilter", ctypes.c_void_p), ("nMaxCustFilter", wintypes.DWORD),
                    ("nFilterIndex", wintypes.DWORD), ("lpstrFile", ctypes.c_void_p), ("nMaxFile", wintypes.DWORD),
                    ("lpstrFileTitle", ctypes.c_void_p), ("nMaxFileTitle", wintypes.DWORD), ("lpstrInitialDir", wintypes.LPCWSTR),
                    ("lpstrTitle", wintypes.LPCWSTR), ("Flags", wintypes.DWORD), ("nFileOffset", wintypes.WORD),
                    ("nFileExtension", wintypes.WORD), ("lpstrDefExt", wintypes.LPCWSTR), ("lCustData", wintypes.LPARAM),
                    ("lpfnHook", ctypes.c_void_p), ("lpTemplateName", wintypes.LPCWSTR), ("pvReserved", ctypes.c_void_p),
                    ("dwReserved", wintypes.DWORD), ("FlagsEx", wintypes.DWORD)]

    user, dialogs, ole = ctypes.WinDLL("user32"), ctypes.WinDLL("comdlg32"), ctypes.WinDLL("ole32")
    user.CreateWindowExW.restype = wintypes.HWND
    user.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, *[ctypes.c_int] * 4,
                                     wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p]
    user.DestroyWindow.argtypes = user.SetForegroundWindow.argtypes = [wintypes.HWND]
    dialogs.GetOpenFileNameW.argtypes = [ctypes.POINTER(OPENFILENAMEW)]
    ole.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    file = ctypes.create_unicode_buffer(4096)
    kinds = ctypes.create_unicode_buffer("Programs and shortcuts\0*.exe;*.lnk\0\0")
    begin = os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), r"Microsoft\Windows\Start Menu\Programs")
    ole.CoInitializeEx(None, 2)                  # single-threaded: the window asks for it
    WS_EX_TOPMOST_TOOL, WS_POPUP = 0x00000088, 0x80000000
    owner = user.CreateWindowExW(WS_EX_TOPMOST_TOOL, "Static", TITLE, WS_POPUP, 0, 0, 0, 0, None, None, None, None)
    try:
        user.SetForegroundWindow(owner)
        # explorer look | file and folder must exist | leave the current folder alone | a shortcut stays a shortcut | no read-only box
        ask = OPENFILENAMEW(lStructSize=ctypes.sizeof(OPENFILENAMEW), hwndOwner=owner, lpstrFilter=ctypes.addressof(kinds), nFilterIndex=1,
                            lpstrFile=ctypes.addressof(file), nMaxFile=len(file), lpstrInitialDir=begin, lpstrTitle=TITLE,
                            Flags=0x00080000 | 0x00001000 | 0x00000800 | 0x00000008 | 0x00100000 | 0x00000004)
        return file.value if dialogs.GetOpenFileNameW(ctypes.byref(ask)) else None
    finally:
        user.DestroyWindow(owner)
        ole.CoUninitialize()
