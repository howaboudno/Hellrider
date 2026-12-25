"""What Hellrider knows about the YouTube Music that plays, and how it gives it
orders: the state and its snapshot, the queue, the likes, resuming the last
song, and seeing to it that a play ends in music.

`YTMusic` is the part that does not care who plays. app/player.py
(`HostedMusic`) is the player: it brings the news (`_apply`) and carries the
orders out (`_send`).
"""

import json
import logging
import os
import threading
import time

log = logging.getLogger("ytmusic")

PLAY_CHECK = 0.5                   # how often a play is looked at ...
PLAY_PATIENCE = 3.0                # ... and for how long before it gets a second push
PLAY_GAP = 1.0                     # between the commands of that push
TRANSPORT = {"play", "pause", "playPause", "next", "previous", "seekTo", "playQueueIndex",
             "changeVideo"}


class YTMusic:
    source = "builtin"                 # the deck plugin asks

    def __init__(self, on_change=None, resume_file: str | None = None):
        self._on_change = on_change or (lambda: None)
        self.lock = threading.Lock()
        self.connected = False             # the player is up
        self.error = ""
        self.state: dict = {}              # the last news
        self.playlists: list[dict] = []
        self.playlists_at = 0.0
        self.version = 0                   # bumps whenever the snapshot changes
        self._last_key = None
        self.on_track = None               # fn(track dict) when the playing track changes
        self._last_track_id = None
        self._pinned = 0.0                 # when the page's own volume was last put back to 100 %
        self._stop = threading.Event()
        self.resume_file = resume_file     # {"videoId", "playlistId"}: what a play starts when nothing is loaded
        self.resume = _read_json(resume_file) if resume_file else None
        self._generation = 0               # bumped by every command: a newer one cancels a play watch
        self.pinned: list[str] = []        # playlists kept on top (main sets it)
        self.account = None                # player.PageAccount, for likes and playlists (main sets it)
        self.followed = None               # ytfollowed.Followed: other people's playlists (main sets it)
        self.library = None                # ytlibrary.Library: what the user saved in YouTube Music (main sets it)
        self._state_at = 0.0               # monotonic time of the last news from the player
        self._begin()

    def _begin(self) -> None:
        """For the player: start what brings the news."""

    def _more_key(self) -> tuple:
        """What else the UI shows of it (app/player.py)."""
        return ()

    def _apply(self, st: dict) -> None:
        """News from the player."""
        with self.lock:
            self.state = st
            self._state_at = time.monotonic()
        pl = st.get("player") or {}
        # the page's own volume and mute stay out of the way: app/ownlevel.py is the user's level
        off = pl.get("volume") not in (None, 100), bool(pl.get("muted"))
        if any(off) and time.monotonic() - self._pinned > 1.0:
            self._pinned = time.monotonic()
            for order, wrong in (("setVolume", off[0]), ("unmute", off[1])):
                if wrong:
                    self._send(order, 100 if order == "setVolume" else None)
        vid = st.get("video") or {}
        if vid.get("id"):
            self._remember(vid.get("id"), st.get("playlistId"))
        if self.on_track and vid.get("id") and vid.get("id") != self._last_track_id:
            self._last_track_id = vid.get("id")
            try:
                self.on_track(self.snapshot()["track"])
            except Exception:
                pass

    def _touch(self):
        """Bump `version` when anything the UI shows has changed."""
        with self.lock:
            st = self.state
        pl = st.get("player") or {}
        vd = st.get("video") or {}
        q = pl.get("queue") or {}
        key = (tuple(sorted((self.account.snapshot() if self.account else {}).items())), vd.get("likeStatus"),
               tuple(it.get("videoId") for it in (q.get("items") or [])[:60]), q.get("shuffleEnabled"),
               self.connected, self.error, vd.get("id"), pl.get("trackState"),
               int(pl.get("videoProgress") or 0), pl.get("volume"), pl.get("muted"),
               q.get("selectedItemIndex"), len(q.get("items") or []), q.get("repeatMode"),
               len(self.playlists), tuple(r["id"] for r in self.followed.rows()) if self.followed else (),
               tuple(self.library.snapshot().values()) if self.library else (), self._more_key())
        if key != self._last_key:
            self._last_key = key
            self.version += 1

    def _refresh_playlists(self):
        self.playlists_at = time.time()    # they come from the library (ytlibrary.py)

    def stop(self):
        self._stop.set()

    # ------------------------------------------------------------ commands

    def command(self, command: str, data=None) -> str | None:
        """Returns an error string or None.

        A command that should START playback is also watched until the music
        is really playing, and given a second push if it is not - see
        _see_it_play. Every other command is sent as it is."""
        with self.lock:
            loaded = bool((self.state.get("video") or {}).get("id"))
        if command in ("play", "playPause") and not loaded and self.connected:
            target = self.resume_target()
            if target:                     # nothing in the player: start the last song again
                log.info("%s with nothing loaded - resuming %s", command, target.get("videoId"))
                command, data = "changeVideo", target
        with self.lock:
            if command in TRANSPORT:       # a newer play, pause, skip... makes an older watch moot
                self._generation += 1      # (a knob turning the volume meanwhile does not)
            generation = self._generation
            was_playing = (self.state.get("player") or {}).get("trackState") == 1
        err = self._send(command, data)
        starts = command in ("play", "changeVideo") or (command == "playPause" and not was_playing)
        if err is None and starts:
            threading.Thread(target=self._see_it_play, args=(command, generation),
                             name="ytmusic-play", daemon=True).start()
        return err

    def _send(self, command: str, data=None) -> str | None:
        raise NotImplementedError          # app/player.py

    # ------------------------------------------------------------ resuming the last song
    #
    # A freshly started player has nothing loaded, so a bare play would do
    # nothing. Hellrider remembers the last song, and a play with nothing
    # loaded starts that one (changeVideo).

    def _remember(self, video_id: str, playlist_id: str | None) -> None:
        r = {"videoId": video_id}
        if playlist_id:
            r["playlistId"] = playlist_id
        if r != self.resume:
            self.resume = r
            if self.resume_file:
                try:
                    _write_json(self.resume_file, r)
                except OSError as e:
                    log.debug("remember last song: %s", e)

    def resume_target(self) -> dict | None:
        if isinstance(self.resume, dict) and self.resume.get("videoId"):
            return dict(self.resume)
        return None

    # ------------------------------------------------------------ making play stick
    #
    # On a song that was restored but never played, a bare play often does not
    # take: it sits in "buffering" at 0:00 for good, or is ignored, and pressing
    # play again only repeats that. A pause and then a play got it going every
    # time it was tried (measured 2026-11-17). So a play is watched, and given
    # exactly that if the music has not started.

    def _player_now(self, since: float = 0.0) -> dict | None:
        """The player as it is this moment - or None when nothing newer than
        `since` (monotonic) is known, which says nothing about the music."""
        with self.lock:
            return dict(self.state.get("player") or {}) if self._state_at > since else None

    def _moot(self, generation: int) -> bool:
        with self.lock:
            return generation != self._generation or self._stop.is_set()

    def _started(self, generation: int) -> bool | None:
        """True once playing, False if that does not come; None if something
        newer was sent meanwhile."""
        t0 = time.monotonic()
        while time.monotonic() - t0 < PLAY_PATIENCE:
            self._stop.wait(PLAY_CHECK)
            if self._moot(generation):
                return None
            if (self._player_now(since=t0) or {}).get("trackState") == 1:
                return True
        return False

    def _see_it_play(self, command: str, generation: int) -> None:
        t0 = time.monotonic()
        got = self._started(generation)
        if got is None:
            return
        if got:
            log.info("%s: playing after %.1f s", command, time.monotonic() - t0)
            return
        pl = self._player_now() or {}
        log.warning("%s did not take (state %s at %.1f s) - pause, then play",
                    command, pl.get("trackState"), pl.get("videoProgress") or 0)
        for step in ("pause", "play"):
            self._stop.wait(PLAY_GAP)          # the page needs a moment between the two
            if self._moot(generation):
                return
            err = self._send(step)
            if err:
                log.warning("could not %s: %s", step, err)
                return
        got = self._started(generation)
        if got is not None:
            log.log(logging.INFO if got else logging.WARNING, "after pause + play: %s",
                    "playing" if got else f"still not playing (state {(self._player_now() or {}).get('trackState')})")

    def play(self, playlist_id: str | None = None, video_id: str | None = None) -> str | None:
        """Play something chosen by name or search."""
        data = {}
        if playlist_id:
            data["playlistId"] = playlist_id
        if video_id:
            data["videoId"] = video_id
        return self.command("changeVideo", data)

    # ------------------------------------------------------------ the queue, likes

    def enqueue(self, where: str, video_id=None, playlist_id=None) -> str | None:
        """Into the queue: "next" right after the song that plays, "end" last."""
        if bool(video_id) == bool(playlist_id):
            return "say which song or which playlist"
        with self.lock:
            q = (self.state.get("player") or {}).get("queue") or {}
        n, sel = len(q.get("items") or []), q.get("selectedItemIndex")
        if not n:                                          # nothing queued: just play it
            return self.play(playlist_id, video_id)
        at = min(n, sel + 1) if where == "next" and isinstance(sel, int) and sel >= 0 else n
        return self._send("queueAdd", {"videoId": video_id, "index": at} if video_id
                          else {"playlistId": playlist_id, "index": at})

    def dequeue(self, index: int) -> str | None:
        return self._send("queueRemove", index)

    def move(self, source: int, target: int, video_id: str) -> str | None:
        """The song at `source` goes to `target`. `video_id` is
        the song meant: the queue may have moved on since the user saw it."""
        return self._send("queueMove", {"from": source, "to": target, "videoId": video_id})

    def current(self) -> dict:
        with self.lock:
            return dict(self.state.get("video") or {})

    def like_current(self, on: bool) -> str | None:
        """Like the song that plays, or take the like back."""
        return None if (self.current().get("likeStatus") == 2) == on else self._send("toggleLike")

    # ------------------------------------------------------------ view

    def snapshot(self) -> dict:
        account = self.account.snapshot() if self.account else None     # not under self.lock
        with self.lock:
            st = self.state
            playlists = list(self.playlists)
        have = {str(p.get("id") or "").removeprefix("VL") for p in playlists}
        saved = [{**r, "saved": True} for r in self.library.rows() if r["id"] not in have] if self.library else []
        have |= {r["id"] for r in saved}
        playlists += [r for r in saved if r["owned"]] + [{**r, "followed": True} for r in saved if not r["owned"]]
        if self.followed:                      # added by hand, unless the library has them now
            playlists += [r for r in self.followed.rows() if r["id"] not in have]
        if self.pinned:
            pinned = {p: i for i, p in enumerate(self.pinned)}
            bare = lambda p: str(p.get("id") or "").removeprefix("VL")
            playlists = sorted(({**p, "pinned": True} if bare(p) in pinned else p for p in playlists),
                               key=lambda p: pinned.get(bare(p), len(pinned)))
        player = st.get("player") or {}
        video = st.get("video") or {}
        queue = player.get("queue") or {}
        items = []
        for i, it in enumerate(queue.get("items") or []):
            items.append({"i": i, "title": it.get("title"), "author": it.get("author"),
                          "duration": it.get("duration"), "videoId": it.get("videoId"),
                          "selected": bool(it.get("selected"))})
        return {
            "source": self.source, "connected": self.connected,
            "error": "" if self.connected else self.error,
            "track": {
                "title": video.get("title"), "artist": video.get("author"),
                "album": video.get("album"), "id": video.get("id"),
                "artists": video.get("artists") or [], "album_id": video.get("albumId"),      # to go to
                "duration": video.get("durationSeconds") or 0,
                "thumb": _thumb(video.get("thumbnails")),
                "like": video.get("likeStatus"),
            } if video else None,
            "player": {
                "playing": player.get("trackState") == 1,
                "state": player.get("trackState"),
                "progress": player.get("videoProgress") or 0,
                "volume": player.get("volume"),
                "muted": bool(player.get("muted")),
                "repeat": queue.get("repeatMode"),
                "shuffle": bool(queue.get("shuffleEnabled")),
                "ad": bool(player.get("adPlaying")),
            },
            # from `own` on: what YouTube Music plays by itself once the queue is over
            "queue": {"index": queue.get("selectedItemIndex"), "items": items, "own": queue.get("own", len(items))},
            "playlistId": st.get("playlistId"),     # what is playing from; the deck's Playlist key lights on it
            "playlists": playlists,
            "library": self.library.snapshot() if self.library else None,
            "account": account,
        }


def _thumb(thumbs) -> str | None:
    """Smallest thumbnail that is at least ~120 px (the strip shows 56 px)."""
    if not isinstance(thumbs, list) or not thumbs:
        return None
    ok = [t for t in thumbs if isinstance(t, dict) and t.get("url")]
    if not ok:
        return None
    ok.sort(key=lambda t: t.get("width") or 0)
    for t in ok:
        if (t.get("width") or 0) >= 120:
            return t["url"]
    return ok[-1]["url"]


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _write_json(path, obj):
    tmp = path + ".hellrider.tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(obj, ensure_ascii=False))
    os.replace(tmp, path)
