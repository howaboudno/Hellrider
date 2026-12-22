"""Playlists of other people that you follow, kept by Hellrider itself.

YouTube Music Desktop's companion server fills its /playlists from the
"add to playlist" menu, which only has the playlists you can edit. Google's
YouTube Data API leaves the followed ones out as well. So they are added here
by link, from a search, or while one plays, and kept in
data/playlists_followed.json. YTMusic.snapshot() puts them after your own
playlists, so everything that lists playlists (Music tab, scenes, routines,
the deck) has them.
"""

import re
import threading

from . import storage

_LINK = re.compile(r"(?:[?&]list=|/browse/VL)([\w-]+)")
_BARE = re.compile(r"(?:VL)?((?:PL|OLAK5uy_|RDCLAK)[\w-]{8,})")
MOST = 25                                  # links looked up in one go


def bare_id(pid) -> str:
    return str(pid or "").strip().removeprefix("VL")


def followable(pid) -> bool:
    """Not your own system lists, and not a mix (made up anew every time)."""
    pid = bare_id(pid)
    return (bool(re.fullmatch(r"[\w-]{10,}", pid))
            and (not pid.startswith("RD") or pid.startswith("RDCLAK")))


def find_ids(text: str) -> list[str]:
    """The playlists in pasted text: links (any number of them) or bare ids."""
    out = []
    for word in str(text or "").split():
        m = _LINK.search(word) or _BARE.fullmatch(word)
        if m and followable(m[1]) and bare_id(m[1]) not in out:
            out.append(bare_id(m[1]))
    return out


class Followed:
    def __init__(self, path, on_change=None):
        self._path = path
        self._on_change = on_change or (lambda: None)
        self._lock = threading.Lock()
        d = storage.load_json(path, {})
        rows = d.get("playlists") if isinstance(d, dict) else None
        self._rows = [{"id": bare_id(r["id"]), "title": r.get("title"), "thumb": r.get("thumb")}
                      for r in (rows if isinstance(rows, list) else []) if isinstance(r, dict) and r.get("id")]

    def rows(self) -> list[dict]:
        with self._lock:
            return [{**r, "followed": True} for r in self._rows]

    def add(self, pid: str, title: str, thumb: str | None = None) -> None:
        row = {"id": bare_id(pid), "title": str(title or "").strip()[:200] or bare_id(pid), "thumb": thumb}
        with self._lock:
            self._save([r for r in self._rows if r["id"] != row["id"]] + [row])
        self._on_change()

    def remove(self, pid: str) -> bool:
        with self._lock:
            left = [r for r in self._rows if r["id"] != bare_id(pid)]
            if len(left) == len(self._rows):
                return False
            self._save(left)
        self._on_change()
        return True

    def _save(self, rows: list[dict]) -> None:
        storage.atomic_write_json(self._path, {"playlists": rows})
        self._rows = rows
