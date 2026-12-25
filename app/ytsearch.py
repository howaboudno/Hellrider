"""YouTube Music search (ytmusicapi, unauthenticated) + "recently played".

Search reads YouTube Music's public web interface, which Google changes now
and then; when that happens `error` says so and the rest of Hellrider is
unaffected (fall back to the YT Music window until ytmusicapi is updated).
"""

import logging
import threading
import time

from . import paths, storage

log = logging.getLogger("ytsearch")

FILTERS = {"songs": "songs", "albums": "albums", "artists": "artists", "playlists": "playlists",
           "videos": "videos", None: None}


def _thumb(thumbs):
    if not isinstance(thumbs, list) or not thumbs:
        return None
    ok = [t for t in thumbs if isinstance(t, dict) and t.get("url")]
    ok.sort(key=lambda t: t.get("width") or 0)
    for t in ok:
        if (t.get("width") or 0) >= 100:
            return t["url"]
    return ok[-1]["url"] if ok else None


def _norm(item: dict) -> dict | None:
    kind = item.get("resultType") or item.get("category", "").lower()
    artists = ", ".join(a.get("name", "") for a in (item.get("artists") or []) if isinstance(a, dict))
    out = {"type": kind, "title": item.get("title") or item.get("artist") or "", "thumb": _thumb(item.get("thumbnails")),
           "videoId": item.get("videoId"), "playlistId": None, "browseId": item.get("browseId"),
           "subtitle": artists, "duration": item.get("duration")}
    if kind in ("song", "video"):
        if not out["videoId"]:
            return None
        if item.get("album") and isinstance(item["album"], dict):
            out["subtitle"] = " · ".join(x for x in (artists, item["album"].get("name")) if x)
    elif kind == "album":
        out["playlistId"] = item.get("playlistId")
        out["subtitle"] = " · ".join(x for x in (artists, str(item.get("year") or "")) if x)
    elif kind == "playlist":
        out["playlistId"] = item.get("browseId") or item.get("playlistId")
        out["subtitle"] = item.get("author") or f"{item.get('itemCount', '')} songs".strip()
    elif kind == "artist":
        out["subtitle"] = "artist"
        if not out["title"]:                     # the top result names its artist another way
            one = next((a for a in item.get("artists") or [] if isinstance(a, dict)), {})
            out["title"], out["browseId"] = one.get("name") or "", out["browseId"] or one.get("id")
    else:
        return None
    return out


def _songs(raw: list) -> list[dict]:
    return [n for n in (_norm(t) for t in raw if isinstance(t, dict) and t.get("isAvailable", True)) if n]


class Search:
    def __init__(self):
        self._yt = None
        self._lock = threading.Lock()
        self.error = ""
        self._turn = 0
        self._kept: dict[tuple, list] = {}       # the last searches: going back a letter asks nothing
        self._about: dict[str, dict] = {}        # videoId -> its artists and album
        self.recent: list[dict] = []
        self._load_recent()

    def _client(self):
        if self._yt is None:
            from ytmusicapi import YTMusic
            self._yt = YTMusic()
        return self._yt

    def search(self, query: str, kind: str | None = "songs", limit: int = 20, typing: bool = False) -> list[dict]:
        """kind None = songs, albums, artists and playlists together. `typing`:
        dropped when a newer one waits already."""
        query = (query or "").strip()
        if not query:
            return []
        self._turn = turn = self._turn + 1
        with self._lock:
            if typing and turn != self._turn:
                return []
            key = (query.lower(), kind, limit)
            if key in self._kept:
                return self._kept[key]
            try:
                raw = self._client().search(query, filter=FILTERS.get(kind), limit=limit)
                self.error = ""
            except Exception as e:
                self.error = f"YouTube Music search failed ({type(e).__name__}) - use the YouTube Music window for now"
                log.warning("search %r: %s", query, e)
                self._yt = None
                return []
        out = []
        for it in raw:
            n = _norm(it) if isinstance(it, dict) else None
            if n:
                out.append(n)
        out = out[:limit]
        self._kept = dict([*self._kept.items(), (key, out)][-40:])
        return out

    def album_playlist(self, browse_id: str) -> str | None:
        """Albums play through their audio playlist id."""
        with self._lock:
            try:
                a = self._client().get_album(browse_id)
                return a.get("audioPlaylistId")
            except Exception as e:
                log.debug("album %s: %s", browse_id, e)
                return None

    def about(self, vid: str) -> dict:
        """Whose song this is and what it is on, to go there. Raises when YouTube Music will not say."""
        if vid not in self._about:
            with self._lock:
                rows = self._client().get_watch_playlist(videoId=vid, limit=1).get("tracks") or []
            t = next((x for x in rows if x.get("videoId") == vid), rows[0] if rows else {})
            album = t.get("album") or {}
            self._about[vid] = {"artists": [{"name": a.get("name") or "", "id": a["id"]} for a in t.get("artists") or [] if a.get("id")],
                                "album": {"name": album.get("name") or "", "id": album["id"]} if album.get("id") else None}
            self._about = dict([*self._about.items()][-200:])
        return self._about[vid]

    def playlist_head(self, pid: str) -> dict:
        """A playlist's name and cover. Raises when YouTube Music will not show it."""
        with self._lock:
            d = self._client().get_playlist(pid, limit=1)
        if not d.get("title"):
            raise ValueError("no such playlist")
        return {"title": d["title"], "thumb": _thumb(d.get("thumbnails"))}

    def open(self, kind: str, ref: str) -> dict:
        """What is inside an album, a playlist or an artist. Raises when YouTube
        Music will not show it (a private playlist, for one)."""
        with self._lock:
            yt = self._client()
            if kind == "album":
                d = yt.get_album(ref)
                tracks = [{**t, "thumbnails": t.get("thumbnails") or d.get("thumbnails"), "resultType": "song", "album": None}
                          for t in d.get("tracks") or []]
                sub = " · ".join(x for x in (", ".join(a.get("name", "") for a in d.get("artists") or []),
                                                 str(d.get("year") or "")) if x)
                return {"title": d.get("title"), "subtitle": sub, "thumb": _thumb(d.get("thumbnails")),
                        "playlistId": d.get("audioPlaylistId"), "tracks": _songs(tracks), "albums": []}
            if kind == "artist":
                d = yt.get_artist(ref)
                songs, albums = d.get("songs") or {}, []
                for sec in ("albums", "singles"):
                    for a in (d.get(sec) or {}).get("results") or []:
                        albums.append({"type": "album", "title": a.get("title") or "", "browseId": a.get("browseId"),
                                       "subtitle": " · ".join(x for x in (a.get("type") or sec[:-1].title(), str(a.get("year") or "")) if x),
                                       "thumb": _thumb(a.get("thumbnails")), "videoId": None, "playlistId": None})
                more = songs.get("browseId") or ""
                return {"title": d.get("name"), "subtitle": "artist", "thumb": _thumb(d.get("thumbnails")),
                        "playlistId": more.removeprefix("VL") or None, "mixId": d.get("radioId"),
                        "tracks": _songs([{**t, "resultType": "song"} for t in songs.get("results") or []]), "albums": albums}
            pid = ref.removeprefix("VL")
            d = yt.get_playlist(pid, limit=200)
            a = d.get("author")
            return {"title": d.get("title"), "subtitle": (a.get("name") if isinstance(a, dict) else a) or "playlist",
                    "thumb": _thumb(d.get("thumbnails")), "playlistId": pid, "albums": [],
                    "tracks": _songs([{**t, "resultType": "song"} for t in d.get("tracks") or []])}

    # ------------------------------------------------------------ recents

    def _load_recent(self):
        d = storage.load_json(paths.DATA / "music_recent.json", {"recent": []})
        self.recent = [x for x in d.get("recent", []) if isinstance(x, dict) and x.get("id")][:60]
        plays = d.get("plays")
        if isinstance(plays, dict):
            self.plays = {k: v for k, v in plays.items() if isinstance(v, dict)}
        else:                                       # before v3.6: the recents are the history
            self.plays = {x["id"]: {"title": x.get("title"), "artist": x.get("artist"), "thumb": x.get("thumb"),
                                    "n": 1, "last": x.get("t") or 0} for x in self.recent}

    def note_playing(self, track: dict | None):
        """Called when the player's track changes (from the YT Music poll)."""
        if not track or not track.get("id"):
            return
        if self.recent and self.recent[0].get("id") == track["id"]:
            return
        self.recent = [x for x in self.recent if x.get("id") != track["id"]]
        self.recent.insert(0, {"id": track["id"], "title": track.get("title"), "artist": track.get("artist"),
                               "thumb": track.get("thumb"), "t": time.time()})
        del self.recent[60:]
        p = self.plays.get(track["id"]) or {"n": 0}
        p.update(title=track.get("title"), artist=track.get("artist"), thumb=track.get("thumb"),
                 n=int(p.get("n") or 0) + 1, last=time.time())
        self.plays[track["id"]] = p
        if len(self.plays) > PLAYS_KEPT:            # forget the songs played least, longest ago
            for k in sorted(self.plays, key=lambda k: _score(self.plays[k]))[:len(self.plays) - PLAYS_KEPT]:
                del self.plays[k]
        try:
            storage.atomic_write_json(paths.DATA / "music_recent.json", {"recent": self.recent, "plays": self.plays})
        except Exception as e:
            log.debug("recent: %s", e)

    def home(self, listen: int = 12, mixes: int = 8) -> dict:
        """"Listen again" (what you play most, lately) and "Mixes for you" (a mix
        from the song you play most by each of your most played artists). From
        Hellrider's own play history: YouTube Music's own home page is only
        given to a signed-in YouTube Music, not to an app."""
        ranked = sorted(self.plays.items(), key=lambda kv: _score(kv[1]), reverse=True)
        song = lambda k, p: {"type": "song", "videoId": k, "title": p.get("title"), "subtitle": p.get("artist"),
                             "thumb": p.get("thumb")}
        again = [song(k, p) for k, p in ranked if p.get("n", 0) >= 2][:listen]
        if len(again) < listen:                     # not much history yet: what played last fills up
            seen = {x["videoId"] for x in again}
            again += [song(k, p) for k, p in ranked if k not in seen][:listen - len(again)]
        by_artist: dict[str, float] = {}
        best: dict[str, tuple] = {}
        for k, p in ranked:
            a = (p.get("artist") or "").split(",")[0].split(" & ")[0].strip()
            if not a:
                continue
            by_artist[a] = by_artist.get(a, 0.0) + _score(p)
            best.setdefault(a, (k, p))
        mixed = []
        for a in sorted(by_artist, key=by_artist.get, reverse=True)[:mixes]:
            k, p = best[a]
            mixed.append({**song(k, p), "mix": True, "title": f"{a} mix", "subtitle": f"from {p.get('title') or 'a song'}",
                          "song_title": p.get("title"), "artist": p.get("artist")})
        return {"listen_again": again, "mixes": mixed}


PLAYS_KEPT = 400
HALF_LIFE_DAYS = 30.0


def _score(p: dict) -> float:
    """How much a song is "yours": plays, halved for every month since the last."""
    age = max(0.0, time.time() - float(p.get("last") or 0)) / 86400.0
    return float(p.get("n") or 0) * 0.5 ** (age / HALF_LIFE_DAYS)
