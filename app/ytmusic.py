"""YouTube Music Desktop (ytmdesktop.app v2) companion-server client.

Pairing (once): the user enables "companion authorization" in YT Music ->
Settings -> Integrations, Hellrider asks for a code, YT Music shows a
confirm dialog with that code, and on approval hands back a token that
Hellrider stores in settings. From then on: state polling (1 Hz while the
player is open), transport/volume commands, playlists, queue.

Everything is plain urllib on 127.0.0.1:9863 - no extra packages, no
internet. Album art URLs come from the state and are loaded by the browser.
"""

import json
import logging
import os
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from . import VERSION

log = logging.getLogger("ytmusic")

BASE = "http://127.0.0.1:9863/api/v1"
# YouTube Music refuses to pair unless this is three numbers: "3.4" is an error
APP = {"appId": "hellrider", "appName": "Hellrider",
       "appVersion": ".".join((VERSION.split(".") + ["0", "0"])[:3])}
NUDGE_DELAY = 0.3                  # a command has landed: re-poll after this long
POLL_PLAYING = 1.0
POLL_IDLE = 2.5
POLL_OFFLINE = 5.0
POLL_LIMITED = 5.2                 # YouTube Music Desktop 2.1 answers /state once per 5 s
REALTIME_RETRY = 10.0              # how long until a dropped live connection is tried again
FRESH_PATIENCE = 7.0               # how long a play waits for news of itself before giving up on knowing
PLAY_CHECK = 0.5                   # how often a play is looked at ...
PLAY_PATIENCE = 3.0                # ... and for how long before it gets a second push
PLAY_GAP = 1.0                     # between the commands of that push
RATE_LIMITED = "rate limit"        # "Rate limit exceeded, retry in 1 second"
YTMD_CONFIG = os.path.expandvars(r"%APPDATA%\YouTube Music Desktop App\config.json")
TRANSPORT = {"play", "pause", "playPause", "next", "previous", "seekTo", "playQueueIndex",
             "changeVideo"}


class YTMusic:
    source = "desktop"                 # "builtin": app/player.py

    def __init__(self, token: str | None, on_token, on_change=None, resume_file: str | None = None):
        self.token = token
        self._on_token = on_token          # persist a new token
        self._on_change = on_change or (lambda: None)
        self.lock = threading.Lock()
        self.connected = False             # server reachable
        self.authed = bool(token)          # token accepted
        self.error = ""
        self.state: dict = {}              # last /state
        self.playlists: list[dict] = []
        self.playlists_at = 0.0
        self.pairing: dict = {"active": False, "code": None, "error": ""}
        self.version = 0                   # bumps whenever the snapshot changes
        self._last_key = None
        self.on_volume = None              # fn(volume, muted) -> music tap compensation
        self.on_track = None               # fn(track dict) when the playing track changes
        self._last_track_id = None
        self.pin_volume = None             # e.g. 100 while Hellrider monitors the music itself
        self._stop = threading.Event()
        self._wake = threading.Event()     # set by command(): poll again soon
        self.resume_file = resume_file     # {"videoId", "playlistId"}: what a play starts when nothing is loaded
        self.resume = _read_json(resume_file) if resume_file else None
        self._generation = 0               # bumped by every command: a newer one cancels a play watch
        self.account = None                # ytaccount.Account, for likes and playlists (main sets it)
        self.followed = None               # ytfollowed.Followed: other people's playlists (main sets it)
        self.library = None                # ytlibrary.Library: what the user saved in YouTube Music (main sets it)
        self._state_at = 0.0               # monotonic time of the last news from the player
        self._limited = False              # /state refuses a faster poll than POLL_LIMITED
        self._rt = None                    # the live connection (socket.io), while it is up
        self._begin()

    def _begin(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="ytmusic", daemon=True)
        self._thread.start()
        threading.Thread(target=self._realtime, name="ytmusic-live", daemon=True).start()

    def _more_key(self) -> tuple:
        """What else the UI shows of it (app/player.py)."""
        return ()

    # ------------------------------------------------------------ http

    def _req(self, method: str, path: str, body=None, auth=True, timeout=4.0):
        data = json.dumps(body).encode() if body is not None else None
        url = path if path.startswith("http") else BASE + path
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if auth and self.token:
            req.add_header("Authorization", self.token)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            return json.loads(raw) if raw else {}

    # ------------------------------------------------------------ polling

    def _loop(self):
        while not self._stop.is_set():
            wait = POLL_OFFLINE
            try:
                if not self.token:
                    self.connected = self._ping()
                    self.authed = False
                else:
                    st = self._req("GET", "/state")
                    self._apply(st)
                    self.connected, self.authed, self.error = True, True, ""
                    pl = st.get("player") or {}
                    playing = pl.get("trackState") == 1
                    wait = POLL_PLAYING if playing else POLL_IDLE
                    if self._limited or self._rt is not None:
                        wait = POLL_LIMITED      # the live connection brings the rest
                    if time.time() - self.playlists_at > 300:
                        self._refresh_playlists()
            except urllib.error.HTTPError as e:
                self.connected = True
                if e.code == 429:              # asked too soon: nothing is wrong
                    self._limited = True
                    wait = 1.0
                elif e.code in (401, 403):
                    self.authed = False
                    self.error = "Hellrider is no longer authorised - pair again"
                else:
                    self.error = f"YouTube Music answered {e.code}"
            except Exception:
                if self.connected or not self.error:
                    self.error = "YouTube Music Desktop is not running (or its Companion Server is off)"
                self.connected = False
                with self.lock:
                    self.state = {}
            self._touch()
            if self._wake.wait(wait):      # a command went out: the state has moved
                self._wake.clear()
                self._stop.wait(NUDGE_DELAY)

    def _apply(self, st: dict) -> None:
        """News from the player, polled or pushed."""
        with self.lock:
            self.state = st
            self._state_at = time.monotonic()
        pl = st.get("player") or {}
        if self.on_volume:
            try:
                self.on_volume(pl.get("volume"), bool(pl.get("muted")))
            except Exception:
                pass
        if (self.pin_volume is not None and pl.get("volume") is not None
                and int(pl.get("volume")) != int(self.pin_volume)):
            self.command("setVolume", int(self.pin_volume))
        vid = st.get("video") or {}
        if vid.get("id"):
            self._remember(vid.get("id"), st.get("playlistId"))
        if self.on_track and vid.get("id") and vid.get("id") != self._last_track_id:
            self._last_track_id = vid.get("id")
            try:
                self.on_track(self.snapshot()["track"])
            except Exception:
                pass

    # ------------------------------------------------------------ live updates
    #
    # YouTube Music Desktop 2.1 lets /state be asked once per 5 seconds, which
    # is too slow for a like button or for seeing whether a play took. It also
    # pushes every change over socket.io; this is the little of that protocol
    # (engine.io 4, one namespace) it takes to listen. Without it everything
    # still works, from the poll alone.

    def _realtime(self):
        from websockets.sync.client import connect
        ns = "/api/v1/realtime"
        while not self._stop.wait(0.5):
            token = self.token
            if not token or not self.connected or not self.authed:
                continue
            try:
                url = f"ws://{urlsplit(BASE).netloc}/socket.io/?EIO=4&transport=websocket"
                with connect(url, open_timeout=4, max_size=None, proxy=None) as sock:
                    sock.recv(timeout=4)                                   # "0{...}": hello
                    sock.send(f"40{ns}," + json.dumps({"token": token}))
                    quiet = time.monotonic()
                    while not self._stop.is_set() and self.token == token:
                        try:
                            m = sock.recv(timeout=1.0)
                        except TimeoutError:
                            if time.monotonic() - quiet > 60:              # it pings every 25 s
                                break
                            continue
                        quiet = time.monotonic()
                        if m == "2":
                            sock.send("3")
                        elif m.startswith("40" + ns):
                            self._rt = sock
                        elif m.startswith("44"):
                            break                                          # refused
                        elif m.startswith("42" + ns + ","):
                            ev = json.loads(m[len("42" + ns + ","):])
                            if ev and ev[0] == "state-update" and len(ev) > 1 and isinstance(ev[1], dict):
                                self._apply(ev[1])
                                self._touch()
            except Exception as e:
                log.debug("live updates: %s", e)
            self._rt = None
            self._stop.wait(REALTIME_RETRY)

    def _touch(self):
        """Bump `version` when anything the UI shows has changed."""
        with self.lock:
            st = self.state
        pl = st.get("player") or {}
        vd = st.get("video") or {}
        q = pl.get("queue") or {}
        key = (tuple(sorted((self.account.snapshot() if self.account else {}).items())), vd.get("likeStatus"),
               tuple(it.get("videoId") for it in (q.get("items") or [])[:60]), q.get("shuffleEnabled"),
               self.connected, self.authed, self.error, vd.get("id"), pl.get("trackState"),
               int(pl.get("videoProgress") or 0), pl.get("volume"), pl.get("muted"),
               q.get("selectedItemIndex"), len(q.get("items") or []), q.get("repeatMode"),
               len(self.playlists), tuple(r["id"] for r in self.followed.rows()) if self.followed else (),
               tuple(self.library.snapshot().values()) if self.library else (), self._more_key(),
               tuple(sorted(self.pairing.items(), key=lambda kv: kv[0])))
        if key != self._last_key:
            self._last_key = key
            self.version += 1

    def _ping(self) -> bool:
        try:
            self._req("GET", "http://127.0.0.1:9863/metadata", auth=False, timeout=2.0)
            return True
        except Exception:
            return False

    def _refresh_playlists(self):
        try:
            pl = self._req("GET", "/playlists")
            if isinstance(pl, list):
                with self.lock:
                    self.playlists = [{"id": p.get("id"), "title": p.get("title"),
                                       "thumb": _thumb(p.get("thumbnails"))} for p in pl]
            self.playlists_at = time.time()
        except Exception as e:
            log.debug("playlists: %s", e)

    def stop(self):
        self._stop.set()
        self._wake.set()

    # ------------------------------------------------------------ pairing

    def pair(self) -> dict:
        """Start pairing on a thread; the UI polls `pairing`."""
        if self.pairing["active"]:
            return self.pairing
        self.pairing = {"active": True, "code": None, "error": ""}
        threading.Thread(target=self._pair, name="ytm-pair", daemon=True).start()
        return self.pairing

    def _pair(self):
        try:
            r = self._req("POST", "/auth/requestcode", APP, auth=False, timeout=6.0)
            code = r.get("code")
            self.pairing["code"] = code
            self._touch()
            # this call blocks until the user clicks Allow in YT Music (or ~30 s)
            r = self._req("POST", "/auth/request", {"appId": APP["appId"], "code": code},
                          auth=False, timeout=60.0)
            token = r.get("token")
            if not token:
                raise RuntimeError("no token returned")
            self.token = token
            self.authed = True
            self.error = ""
            self._on_token(token)
            log.info("paired with YouTube Music Desktop")
            self._refresh_playlists()
            self._on_change()
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read()).get("message", "")
            except Exception:
                msg = ""
            if e.code == 403 and "disabled" in msg.lower():
                self.pairing["error"] = ("Turn on \"Enable companion authorization\" in "
                                         "YouTube Music -> Settings -> Integrations, then try again.")
            elif e.code == 403:
                self.pairing["error"] = "Denied in YouTube Music."
            elif e.code == 504:
                self.pairing["error"] = "Timed out - click Allow in YouTube Music within 30 s."
            else:
                self.pairing["error"] = msg or f"YouTube Music answered {e.code}"
        except Exception as e:
            self.pairing["error"] = f"Could not reach YouTube Music Desktop ({e})"
        finally:
            self.pairing["active"] = False
            self._touch()

    def forget(self):
        self.token = None
        self.authed = False
        self._on_token(None)
        with self.lock:
            self.state = {}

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
        if not self.token:
            return "not paired with YouTube Music"
        body = {"command": command}
        if data is not None:
            body["data"] = data
        try:
            self._req("POST", "/command", body)
            self._wake.set()               # poll sooner, so play/pause shows without the 1-2 s lag
            return None
        except urllib.error.HTTPError as e:
            try:
                return json.loads(e.read()).get("message") or f"YouTube Music answered {e.code}"
            except Exception:
                return f"YouTube Music answered {e.code}"
        except Exception as e:
            return f"YouTube Music not reachable ({e})"

    # ------------------------------------------------------------ resuming the last song
    #
    # With "continue where you left off" + "...paused" on, YouTube Music Desktop
    # opens its player with Chromium's autoplay policy
    # "document-user-activation-required" (read from its app.asar, 2.1.0):
    # until somebody clicks inside its window, every play is refused and the
    # player shows a "Start playback" bubble. No command from outside can count
    # as that click. With "continue where you left off" off it uses
    # "no-user-gesture-required", but then starts on its home page with nothing
    # loaded - so Hellrider remembers the last song and a play with nothing
    # loaded starts that one (changeVideo). Same result as before, minus the lock.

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
        return _ytmd_last_song(_read_json(YTMD_CONFIG))     # first run: what YouTube Music remembered

    # ------------------------------------------------------------ making play stick
    #
    # YouTube Music Desktop restores the last song at startup, paused and never
    # played ("continue where you left off"). On that song a bare play - which
    # is what both "play" and "playPause" come down to inside it,
    # playerApi.playVideo() - often does not take: measured 2026-11-17, the
    # first play after a fresh start stuck in 4 of 6 tries, either sitting in
    # "buffering" at 0:00 for good or being ignored. Pressing play/pause again
    # only calls playVideo() again and stays stuck; clicking anywhere in its
    # window gets it going, which is why it looked like a boot problem. A pause
    # and then a play got it playing every time it was tried. So a play is
    # watched, and given exactly that if the music has not started.

    def _player_now(self, since: float = 0.0) -> dict | None:
        """The player as it is this moment - or None when nothing newer than
        `since` (monotonic) is known, which says nothing about the music."""
        if not self._limited or time.monotonic() - self._state_at > POLL_LIMITED:
            try:
                self._apply(self._req("GET", "/state", timeout=2.0))
                self._touch()
            except urllib.error.HTTPError as e:
                self._limited = self._limited or e.code == 429
            except Exception:
                pass
        with self.lock:
            return dict(self.state.get("player") or {}) if self._state_at > since else None

    def _moot(self, generation: int) -> bool:
        with self.lock:
            return generation != self._generation or self._stop.is_set()

    def _started(self, generation: int) -> bool | None:
        """True once playing, False if it is known not to be; None if something
        newer was sent meanwhile, or if there was no telling."""
        t0 = time.monotonic()
        known = False
        while time.monotonic() - t0 < (PLAY_PATIENCE if known else FRESH_PATIENCE):
            self._stop.wait(PLAY_CHECK)
            if self._moot(generation):
                return None
            # what was heard in the first moments can still be about before
            now = self._player_now(since=t0 + (1.0 if self._limited else 0.0))
            if now is None:
                if not self._limited and time.monotonic() - t0 >= PLAY_PATIENCE:
                    return False
                continue
            known = True
            if now.get("trackState") == 1:
                return True
        return False if known else None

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
            self._stop.wait(PLAY_GAP)          # the companion server refuses a burst
            if self._moot(generation):
                return
            err = self._send(step)
            if err and RATE_LIMITED in err.lower():
                self._stop.wait(1.1)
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
        player = st.get("player") or {}
        video = st.get("video") or {}
        queue = player.get("queue") or {}
        items = []
        for i, it in enumerate((queue.get("items") or [])[:60]):
            items.append({"i": i, "title": it.get("title"), "author": it.get("author"),
                          "duration": it.get("duration"), "videoId": it.get("videoId"),
                          "selected": bool(it.get("selected"))})
        return {
            "source": self.source, "connected": self.connected, "paired": bool(self.token), "authed": self.authed,
            "error": self.error if not self.authed or not self.connected else "",
            "pairing": dict(self.pairing),
            "track": {
                "title": video.get("title"), "artist": video.get("author"),
                "album": video.get("album"), "id": video.get("id"),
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
            "queue": {"index": queue.get("selectedItemIndex"), "items": items},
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


def _write_json(path, obj, indent=None):
    tmp = path + ".hellrider.tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(obj, indent=indent, ensure_ascii=False))
    os.replace(tmp, path)


def _ytmd_last_song(cfg) -> dict | None:
    st = (cfg or {}).get("state") or {}
    if not st.get("lastVideoId"):
        return None
    r = {"videoId": st["lastVideoId"]}
    if st.get("lastPlaylistId"):
        r["playlistId"] = st["lastPlaylistId"]
    return r


def unlock_play(path: str = YTMD_CONFIG, resume_file: str | None = None) -> bool:
    """Turn off YouTube Music Desktop's "continue where you left off" when it
    would start the player locked against plays from outside (see
    YTMusic.resume_target). Takes effect at its next start. True if changed."""
    cfg = _read_json(path)
    if not isinstance(cfg, dict):
        return False
    pb = cfg.get("playback")
    if not isinstance(pb, dict) or not (pb.get("continueWhereYouLeftOff", True)
                                        and pb.get("continueWhereYouLeftOffPaused", True)):
        return False
    last = _ytmd_last_song(cfg)
    if resume_file and last and not _read_json(resume_file):
        _write_json(resume_file, last)     # before it starts on its home page and forgets
    pb["continueWhereYouLeftOff"] = False
    _write_json(path, cfg, indent="\t")  # as YouTube Music writes it
    log.warning("YouTube Music Desktop: turned off \"continue where you left off\" - with it on, "
                "its player refuses every play until clicked; Hellrider resumes the last song itself")
    return True
