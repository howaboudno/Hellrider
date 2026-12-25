"""HTTP API (§10), behind app/guard.py: only Hellrider's own window, its helpers
and the deck get this far. Every control endpoint is idempotent and safe to
hammer (D51); /trigger/* GET aliases exist for Stream Deck / Companion style
controllers (D52)."""

import asyncio
import io
import json
import logging
import re
import threading
import time
import urllib.parse
import urllib.request
import zipfile
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, WebSocket
from fastapi.exceptions import RequestValidationError
from fastapi.responses import (HTMLResponse, JSONResponse,
                               PlainTextResponse, Response, StreamingResponse)
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import UploadFile

from . import VERSION, deckplugin, paths, preview, storage, ytfollowed
from .engine.soundboard import MAX_BYTES
from .dial import Dial, DialError, setup_dial_log
from .guard import Guard, Keys
from .logging_setup import ring_log
from .phones import Phones
from .player import LEVEL
from .routines import without_commands
from .updater import UpdateError
from .ws import Hub

log = logging.getLogger("api")

BACKUP_FILES = ("presets_user.json", "sounds.json", "settings.json", "scenes.json",
                "routines.json", "mixer.json", "music_recent.json", "eq.json",
                "playlists_followed.json",
                "dm_sample.wav")
SECRETS = (("discord", "token"), ("music", "token"))      # never in a backup; the second is from before 4.3
CLIP = re.compile(r"sounds/(orig/)?[\w][\w .()-]{0,120}\Z")
RESTORE_FILE, RESTORE_ALL, RESTORE_COUNT = 64 * 1024 * 1024, 4 * 1024 ** 3, 5000
ONCE = ("/api/trigger-map", "/logs/session.log", "/logs/hellrider.log")     # pages the window opens in the browser


def _int_or_none(v):
    try:
        return None if v is None or v == "" else int(v)
    except (TypeError, ValueError):
        return None


def create_app(engine, extras: dict) -> Guard:
    """extras (all optional): port, keys (guard.Keys), hotkeys, apply_autostart(bool),
    ytm (player.HostedMusic), bot (DiscordMusicBot), goxlr (GoXLRLink),
    search (ytsearch.Search), mixer (Mixer), routines (RoutineStore),
    runner (routines.Runner), launcher (Launcher), account (player.PageAccount). docs/api.md lists every
    route this builds."""
    ytm = extras.get("ytm")
    bot = extras.get("bot")
    goxlr = extras.get("goxlr")
    search = extras.get("search")
    mixer = extras.get("mixer")
    listening = extras.get("listening")
    equalizer = extras.get("equalizer")
    routines = extras.get("routines")
    runner = extras.get("runner")
    programs = extras.get("programs")
    hue = extras.get("hue")
    launcher = extras.get("launcher")
    account = extras.get("account")
    updater = extras.get("updater")
    hub = Hub(engine, ytm, bot, mixer)
    port = extras.get("port") or 8787
    keys = extras.get("keys") or Keys(paths.DATA)
    phones = extras.get("phones") or Phones(paths.DATA, port + 1)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        task = asyncio.create_task(hub.broadcaster())
        await phones.opened(app)
        yield
        task.cancel()

    app = FastAPI(title="Hellrider", version=VERSION, lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)

    @app.exception_handler(json.JSONDecodeError)
    async def not_json(request: Request, exc):
        return JSONResponse({"ok": False, "error": "that is not JSON"}, 400)

    @app.exception_handler(RequestValidationError)
    async def not_right(request: Request, exc):
        return JSONResponse({"ok": False, "error": "that is not what this address takes"}, 400)

    @app.exception_handler(Exception)
    async def went_wrong(request: Request, exc):          # the log has the details, the answer does not
        return JSONResponse({"ok": False, "error": "That did not work. The log says why (Diagnostics)."}, 500)

    def restart_later():
        threading.Thread(target=engine.restart, daemon=True).start()

    # a knob on the deck sends a change per detent; the setting applies at
    # once and the file is written when the hand stops moving
    _save_timer: dict = {"t": None}

    def _save_soon(seconds: float = 2.0):
        if _save_timer["t"] is not None:
            _save_timer["t"].cancel()
        t = threading.Timer(seconds, lambda: storage.write_settings(paths.SETTINGS_JSON, engine.settings))
        t.daemon = True
        _save_timer["t"] = t
        t.start()

    # ------------------------------------------------------------ state / ws

    @app.get("/api/state")
    def get_state():
        st = engine.get_state()
        st["clients"] = {"total": len(hub.clients), "local": hub.local_clients()}
        return st

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket):
        await hub.endpoint(ws)

    # ------------------------------------------------------------ control

    async def _fade_of(req: Request):
        try:
            body = await req.json()
        except Exception:
            body = {}
        return _int_or_none(body.get("fade")) if isinstance(body, dict) else None

    @app.post("/api/bypass")
    async def post_bypass(req: Request):
        engine.bypass(fade=await _fade_of(req))
        return {"ok": True}

    @app.post("/api/preset/{pid}/activate")
    async def post_activate(req: Request, pid: str):
        if not engine.activate_preset(pid, fade=await _fade_of(req)):
            return JSONResponse({"ok": False, "error": "unknown preset"}, 404)
        return {"ok": True}

    @app.post("/api/preset/{pid}/deactivate")
    async def post_deactivate(req: Request, pid: str):
        engine.deactivate_preset(pid, fade=await _fade_of(req))
        return {"ok": True}

    @app.post("/api/morph")
    async def post_morph(req: Request):
        body = await req.json()
        engine.set_morph(bool(body.get("on")))
        return {"ok": True}

    @app.post("/api/preview")
    async def post_preview(req: Request):
        body = await req.json()
        engine.set_preview(bool(body.get("on")))
        return {"ok": True}

    @app.post("/api/sound/{sid}/play")
    async def post_play(req: Request, sid: str):
        """{"start": seconds} plays from inside the clip (waveform click)."""
        try:
            body = await req.json()
        except Exception:
            body = {}
        start = float(body.get("start") or 0.0) if isinstance(body, dict) else 0.0
        if sid not in engine.library.meta:
            return JSONResponse({"ok": False, "error": "unknown sound"}, 404)
        vid = engine.play_sound(sid, start_s=start)
        if vid is None:
            return JSONResponse({"ok": False, "error": "no output device is running"}, 409)
        return {"ok": True, "voice_id": vid}

    @app.post("/api/sound/{sid}/stop")
    def post_stop_sound(sid: str):
        engine.stop_sound(sid)
        return {"ok": True}

    @app.post("/api/voice/{vid}/stop")
    async def post_stop_voice(req: Request, vid: int):
        """Stop one playing copy. {"fade": ms} overrides the clip's own
        fade-out (0 = at once); no body = the clip's setting."""
        engine.stop_voice(vid, fade_ms=await _fade_of(req))
        return {"ok": True}

    @app.put("/api/voice/{vid}")
    async def put_voice(req: Request, vid: int):
        """Live changes to one playing copy (the now-playing dock):
        {"gain_db": -24..12, "loop": bool}"""
        body = await req.json()
        gain = body.get("gain_db") if isinstance(body, dict) else None
        loop = body.get("loop") if isinstance(body, dict) else None
        engine.set_voice(vid, gain_db=None if gain is None else float(gain),
                         loop=None if loop is None else bool(loop))
        return {"ok": True}

    @app.post("/api/sounds/stop-all")
    def post_stop_all():
        engine.stop_all_sounds()
        return {"ok": True}

    @app.post("/api/scene/{sid}/trigger")
    def post_scene(sid: str):
        if not engine.trigger_scene(sid):
            return JSONResponse({"ok": False, "error": "unknown scene"}, 404)
        return {"ok": True}

    @app.post("/api/sample/record")
    async def post_sample_record(req: Request):
        try:
            body = await req.json()
        except Exception:
            body = {}
        secs = float(body.get("seconds") or 3.0) if isinstance(body, dict) else 3.0
        if not engine.record_sample(secs):
            return JSONResponse({"ok": False, "error": "microphone is not running"}, 409)
        return {"ok": True}

    @app.post("/api/audition")
    async def post_audition(req: Request):
        """Play the recorded test line through a voice, headphones only.
        {"preset": id | null}  (null = dry)"""
        try:
            body = await req.json()
        except Exception:
            body = {}
        pid = body.get("preset") if isinstance(body, dict) else None
        err = engine.audition(pid)
        if err:
            return JSONResponse({"ok": False, "error": err}, 409)
        return {"ok": True}

    # ------------------------------------------------------------ music (YouTube Music)

    @app.get("/api/music")
    def get_music():
        return {"ytm": ytm.snapshot() if ytm else None, "tap": engine.music.snapshot(),
                "bot": bot.snapshot() if bot else None,
                "settings": engine.public_settings().get("music", {})}

    @app.post("/api/music/player/{what}")
    async def post_music_player(what: str):
        """Hellrider's own YouTube Music player: "check" its parts one by one,
        "show" its window, or "restart" it."""
        player = getattr(ytm, "player", None)
        if player is None:
            return JSONResponse({"ok": False, "error": "Hellrider does not play music here"}, 409)
        if what == "check":
            return {"ok": True, **await asyncio.to_thread(player.check)}
        if what == "show":
            player.show()
        elif what == "restart":
            await asyncio.to_thread(player.restart)
        else:
            return JSONResponse({"ok": False, "error": "unknown"}, 404)
        return {"ok": True}

    @app.post("/api/discord/join")
    async def post_discord_join(req: Request):
        """{"channel_id"}: join that voice channel (waits for a join already
        in progress rather than refusing)."""
        body = await req.json()
        if not bot or bot.status in ("off", "error", "starting"):
            return JSONResponse({"ok": False, "error": (bot.error if bot else "") or "bot is not online"}, 409)
        try:
            err = bot.call(bot.join(str(body.get("channel_id"))), timeout=45.0)
        except Exception as e:
            err = str(e) or type(e).__name__
        if err:
            return JSONResponse({"ok": False, "error": err}, 409)
        return {"ok": True}

    @app.post("/api/discord/restart")
    def post_discord_restart():
        """Log the bot out and in again; it goes back into its channel."""
        if not bot or not bot.cfg.get("token"):
            return JSONResponse({"ok": False, "error": "no bot token yet"}, 409)
        threading.Thread(target=bot.restart, name="bot-restart", daemon=True).start()
        return {"ok": True}

    @app.post("/api/app/restart")
    def post_app_restart():
        """Quit Hellrider entirely - window and tray included - and start it again."""
        go = extras.get("restart_app")
        if go is None:
            return JSONResponse({"ok": False, "error": "this Hellrider cannot restart itself"}, 409)
        go()
        return {"ok": True}

    @app.get("/api/app/version")
    def get_app_version():
        """Which Hellrider this is: tools/boot.pyw and an update ask."""
        b = paths.build()
        return {"app": "Hellrider", "version": VERSION, "build": b.get("build"), "channel": b.get("channel")}

    @app.post("/api/app/show")
    def post_app_show():
        """Bring the window forward (the desktop shortcut, while Hellrider runs)."""
        show = extras.get("show_window")
        if show is None:
            return JSONResponse({"ok": False, "error": "this Hellrider has no window of its own"}, 409)
        show()
        return {"ok": True}

    @app.get("/api/update")
    def get_update():
        return updater.snapshot() if updater else {"supported": False}

    @app.post("/api/update/check")
    def post_update_check():
        """Look on GitHub for a newer version, now."""
        return {"ok": True, **updater.check()} if updater else {"ok": False, "supported": False}

    @app.post("/api/update/install")
    def post_update_install():
        """Download the version found, restart into it, and go back if it does
        not start. The sound is gone for a few seconds while it restarts."""
        go = extras.get("restart_app")
        if not updater or go is None:
            return JSONResponse({"ok": False, "error": "this Hellrider cannot update itself"}, 409)
        try:
            return {"ok": True, **updater.install(lambda: go(relaunch=False))}
        except UpdateError as e:
            return JSONResponse({"ok": False, "error": str(e)}, 409)

    @app.get("/api/deck")
    def get_deck():
        """The keys for an Ulanzi deck: is there one, which version is on it."""
        return deckplugin.snapshot()

    @app.post("/api/deck/install")
    def post_deck_install():
        err = deckplugin.install(keys["deck"], port)
        return JSONResponse({"ok": False, "error": err}, 409) if err else {"ok": True, **deckplugin.snapshot()}

    @app.post("/api/preview-page")
    def post_preview_page():
        """Opens the page with made-up apps and songs (app/preview) in the browser."""
        try:
            preview.show()
        except (OSError, ValueError) as e:
            log.warning("preview: %s", e)
            return JSONResponse({"ok": False, "error": "The preview could not be opened"}, 500)
        return {"ok": True}

    @app.post("/api/update/seen")
    def post_update_seen():
        """The interface has told how the last update ended."""
        if updater:
            updater.seen()
        return {"ok": True}

    @app.post("/api/discord/leave")
    def post_discord_leave():
        if bot and bot._loop is not None:
            try:
                bot.call(bot.leave(), timeout=15.0)
            except Exception as e:
                return JSONResponse({"ok": False, "error": str(e)}, 409)
        return {"ok": True}

    _art: dict = {}                      # thumbnail url -> (bytes, content type)
    ART_HOSTS = (".googleusercontent.com", ".ytimg.com", ".ggpht.com")

    def _biggest_thumb() -> str | None:
        """The UI picks a small cover for a 56 px strip; a deck draws it at
        200 px, so take the largest one YouTube Music offers (within
        reason) instead."""
        if not ytm:
            return None
        thumbs = ((ytm.state.get("video") or {}).get("thumbnails") or []) if ytm.state else []
        ok = [t for t in thumbs if isinstance(t, dict) and t.get("url") and (t.get("width") or 0) <= 800]
        if not ok:
            return None
        url = max(ok, key=lambda t: t.get("width") or 0)["url"]
        # Google serves these at whatever size the url asks for, and the
        # one in the payload is sized for a thumbnail strip
        return re.sub(r"=w\d+-h\d+", "=w400-h400", url)

    @app.get("/api/music/art")
    def get_music_art():
        """The current track's cover, fetched here rather than by whoever is
        drawing it: a deck key paints the cover onto a canvas, and an image
        loaded straight from Google would taint that canvas (same-origin
        rules) so it could never be read back out again.
        """
        url = _biggest_thumb() or ((ytm.snapshot().get("track") or {}) if ytm else {}).get("thumb")
        if not url:
            return Response(status_code=404)
        if url not in _art:
            host = urllib.parse.urlparse(url).hostname or ""
            if not url.startswith("https://") or not host.endswith(ART_HOSTS):
                return Response(status_code=404)
            try:
                with urllib.request.urlopen(url, timeout=5) as r:
                    kind = r.headers.get_content_type()
                    if not kind.startswith("image/") or not (urllib.parse.urlparse(r.geturl()).hostname or "").endswith(ART_HOSTS):
                        return Response(status_code=404)
                    _art[url] = (r.read(2_000_000), kind)
            except Exception as e:
                log.info("cover art %s: %s", url, e)
                return Response(status_code=404)
            for old_url in list(_art)[:-8]:          # a handful of recent covers
                _art.pop(old_url, None)
        body, kind = _art[url]
        return Response(body, media_type=kind, headers={"Cache-Control": "max-age=300"})

    @app.post("/api/music/cmd")
    async def post_music_cmd(req: Request):
        body = await req.json()
        cmd = str(body.get("command", ""))
        allowed = {"playPause", "play", "pause", "next", "previous", "setVolume", "mute", "unmute",
                   "seekTo", "shuffle", "repeatMode", "playQueueIndex", "toggleLike", "toggleDislike",
                   "volumeUp", "volumeDown", "toggleMute"}
        if cmd not in allowed:
            return JSONResponse({"ok": False, "error": "unknown command"}, 400)
        if cmd == "setVolume" and not isinstance(body.get("data"), (int, float)):
            return JSONResponse({"ok": False, "error": "that is not a volume"}, 400)
        err = await asyncio.to_thread(ytm.command, cmd, body.get("data")) if ytm else "music client not running"
        if cmd in LEVEL:
            _save_soon()
        if err:
            return JSONResponse({"ok": False, "error": err}, 409)
        return {"ok": True}

    @app.post("/api/music/play")
    async def post_music_play(req: Request):
        body = await req.json()
        err = await asyncio.to_thread(ytm.play, body.get("playlistId"), body.get("videoId")) if ytm else "music client not running"
        if err:
            return JSONResponse({"ok": False, "error": err}, 409)
        return {"ok": True}

    @app.get("/api/music/search")
    def music_search(q: str = "", type: str = "all", limit: int = 20, typing: int = 0):
        """type: songs | albums | artists | playlists | videos, or all of them together.
        typing=1: more letters may follow, only the newest of these is looked up."""
        if not search:
            return {"results": [], "error": "search not available"}
        kind = type if type in ("songs", "albums", "artists", "playlists", "videos") else None
        res = search.search(q, kind, limit=min(40, max(1, limit)), typing=bool(typing))
        return {"results": res, "error": search.error}

    @app.get("/api/music/home")
    def get_music_home():
        return search.home() if search else {"listen_again": [], "mixes": []}

    @app.get("/api/music/recent")
    def music_recent():
        return {"recent": search.recent if search else []}

    @app.post("/api/music/play-item")
    async def music_play_item(req: Request):
        """Play a search result: {"videoId"} | {"playlistId"} | {"browseId"} (album) | {"videoId", "radio": true}"""
        body = await req.json()
        if not ytm:
            return JSONResponse({"ok": False, "error": "music client not running"}, 503)
        vid, pl, browse = body.get("videoId"), body.get("playlistId"), body.get("browseId")
        if browse and not pl and search:
            pl = await asyncio.to_thread(search.album_playlist, browse)
            if not pl:
                return JSONResponse({"ok": False, "error": "could not open that album"}, 409)
        if vid and body.get("radio"):
            err = await asyncio.to_thread(ytm.play, "RDAMVM" + vid, vid)
        elif pl:                            # with a song: that one first
            err = await asyncio.to_thread(ytm.play, pl, vid)
        elif vid:
            err = await asyncio.to_thread(ytm.play, None, vid)
        else:
            return JSONResponse({"ok": False, "error": "nothing to play"}, 400)
        if err:
            return JSONResponse({"ok": False, "error": err}, 409)
        return {"ok": True}

    @app.get("/api/music/about")
    async def music_about(id: str):
        """Where a song's artists and album are: {"artists": [{"name", "id"}], "album": {"name", "id"} | null}."""
        if not search or not re.fullmatch(r"[\w-]{1,32}", id):
            return JSONResponse({"ok": False, "error": "no such song"}, 400)
        try:
            return {"ok": True, **await asyncio.to_thread(search.about, id)}
        except Exception as e:
            log.info("about %s: %s", id, e.__class__.__name__)
            return JSONResponse({"ok": False, "error": "YouTube Music would not say where this song is from"}, 409)

    @app.get("/api/music/open")
    async def music_open(type: str, id: str):
        """The songs of an album, an artist or a playlist (the user's own private
        playlists too, once signed in)."""
        if type not in ("album", "artist", "playlist") or not search:
            return JSONResponse({"ok": False, "error": "nothing to open"}, 400)
        try:
            return {"ok": True, **await asyncio.to_thread(search.open, type, id)}
        except Exception as e:
            log.info("open %s %s: %s", type, id, e.__class__.__name__)
        if type == "playlist" and account and account.snapshot()["connected"]:
            try:
                tracks = await asyncio.to_thread(account.tracks, id)
                return {"ok": True, "title": None, "subtitle": "your playlist", "thumb": None,
                        "playlistId": id, "tracks": tracks, "albums": []}
            except Exception as e:
                return {"ok": False, "reason": str(e)}
        return {"ok": False, "reason": "private" if type == "playlist" else "YouTube Music would not show this right now"}

    @app.post("/api/music/queue")
    async def music_queue(req: Request):
        """{"op": "next" | "end", "videoId" | "playlistId" | "browseId" (an album)} or
        {"op": "remove", "index"} or {"op": "move", "from", "to", "videoId"} (the song's
        place, its new one, and which song it is) or {"op": "save", "title"}: the queue
        as a new, private playlist."""
        b = await req.json()
        if not ytm:
            return JSONResponse({"ok": False, "error": "music client not running"}, 503)
        op = b.get("op")
        if op in ("next", "end"):
            vid, pl = b.get("videoId"), b.get("playlistId")
            if b.get("browseId") and not vid and not pl and search:
                pl = await asyncio.to_thread(search.album_playlist, b["browseId"])
            err = await asyncio.to_thread(ytm.enqueue, op, vid, None if vid else pl)
        elif op == "remove" and isinstance(b.get("index"), int) and b["index"] >= 0:
            err = await asyncio.to_thread(ytm.dequeue, b["index"])
        elif op == "move" and all(isinstance(b.get(k), int) and b[k] >= 0 for k in ("from", "to")):
            err = await asyncio.to_thread(ytm.move, b["from"], b["to"], str(b.get("videoId") or ""))
        elif op == "save" and str(b.get("title") or "").strip():
            title = str(b["title"]).strip()[:150]
            if not account or not account.snapshot()["connected"]:
                return _need_account()
            try:
                made = await asyncio.to_thread(account.save_queue, title)
            except Exception as e:
                return JSONResponse({"ok": False, "error": str(e)}, 409)
            ytm.playlists = [*ytm.playlists, {"id": made["id"], "title": title, "thumb": None}]    # YouTube Music's own list follows
            ytm._touch()
            return {"ok": True, **made}
        else:
            return JSONResponse({"ok": False, "error": "unknown queue action"}, 400)
        return JSONResponse({"ok": False, "error": err}, 409) if err else {"ok": True}

    # ------------------------------------------------------------ likes and playlists (player.PageAccount)

    def _need_account():
        return JSONResponse({"ok": False, "need": "account"}, 409)

    @app.post("/api/music/like")
    async def music_like(req: Request):
        """{"videoId", "like": true|false}. The song that plays is liked on
        the page itself; any other needs the YouTube Music sign-in."""
        b = await req.json()
        vid, on = str(b.get("videoId") or ""), bool(b.get("like"))
        if not vid:
            return JSONResponse({"ok": False, "error": "which song?"}, 400)
        if ytm and ytm.current().get("id") == vid and ytm.current().get("likeStatus") in (0, 1, 2):
            err = await asyncio.to_thread(ytm.like_current, on)
            return JSONResponse({"ok": False, "error": err}, 409) if err else {"ok": True}
        if not account or not account.snapshot()["connected"]:
            return _need_account()
        try:
            await asyncio.to_thread(account.rate, vid, on)
        except Exception as e:
            return JSONResponse({"ok": False, "error": str(e)}, 409)
        return {"ok": True}

    @app.post("/api/music/liked")
    async def music_liked(req: Request):
        """{"ids"}: which of these songs the user likes. Empty when not signed in."""
        ids = [str(x) for x in (await req.json()).get("ids") or []][:150]
        if not ids or not account or not account.snapshot()["connected"]:
            return {"liked": {}}
        try:
            return {"liked": await asyncio.to_thread(account.liked, ids)}
        except Exception:
            return {"liked": {}}

    @app.post("/api/music/playlist-add")
    async def music_playlist_add(req: Request):
        """{"videoId", "playlistId"} or {"videoId", "title"} (a new, private playlist)."""
        b = await req.json()
        vid, pid, title = b.get("videoId"), b.get("playlistId"), str(b.get("title") or "").strip()
        if not vid or not (pid or title):
            return JSONResponse({"ok": False, "error": "which song, and which playlist?"}, 400)
        if not account or not account.snapshot()["connected"]:
            return _need_account()
        try:
            made = None
            if not pid:
                made = pid = await asyncio.to_thread(account.create, title)
                if ytm:                     # shown at once; YouTube Music's own list follows
                    ytm.playlists = [*ytm.playlists, {"id": pid, "title": title, "thumb": None}]
                    ytm._touch()
            await asyncio.to_thread(account.add, pid, vid)
        except Exception as e:
            return JSONResponse({"ok": False, "error": str(e)}, 409)
        return {"ok": True, "created": made}

    # ------------------------------------------------------------ Windows mixer

    @app.get("/api/mixer")
    def get_mixer():
        return mixer.snapshot() if mixer else {"sessions": [], "rules": {}, "error": "mixer not running"}

    @app.put("/api/mixer/session")
    async def put_mixer_session(req: Request):
        body = await req.json()
        if not mixer:
            return JSONResponse({"ok": False, "error": "mixer not running"}, 503)
        pid = int(body.get("pid", -1))
        if "volume" in body:
            mixer.set_volume(pid, int(body["volume"]))
        if "mute" in body:
            mixer.set_mute(pid, bool(body["mute"]))
        try:
            for what in ("output", "input"):              # a device id; "" = follow Windows' default
                if what in body:
                    mixer.set_app_device(pid, what, body[what])
        except ValueError as e:
            return JSONResponse({"ok": False, "error": str(e)}, 400)
        return {"ok": True}

    @app.put("/api/mixer/app")
    async def put_mixer_app(req: Request):
        """A row of the Mixer, one program with all its sessions: {"exe", "volume"?,
        "mute"?, "output"? / "input"?: device id, "" = Windows' default, "group"?}."""
        b = await req.json()
        return _mixed(lambda: mixer.set_app(b.get("exe"), **{k: b[k] for k in ("volume", "mute", "output", "input", "group") if k in b}))

    @app.put("/api/mixer/group")
    async def put_mixer_group(req: Request):
        """Every app of a group at once: {"group", "volume"?, "mute"?}."""
        b = await req.json()
        return _mixed(lambda: mixer.set_group(b.get("group"), b.get("volume"), b.get("mute")))

    def _mixed(f):
        if not mixer:
            return JSONResponse({"ok": False, "error": "mixer not running"}, 503)
        try:
            f()
        except (TypeError, ValueError) as e:
            return JSONResponse({"ok": False, "error": str(e)}, 409)
        except RuntimeError as e:
            return JSONResponse({"ok": False, "error": str(e)}, 409)
        return {"ok": True}

    @app.put("/api/goxlr/level")
    async def put_goxlr_level(req: Request):
        """A fader on the Mixer page, with the Utility or without: {"channel", "volume"?: 0-100, "muted"?}."""
        b = await req.json()
        ch = str(b.get("channel"))
        if not goxlr or not goxlr.connected or goxlr.level(ch) is None:
            return JSONResponse({"ok": False, "error": "the GoXLR is not connected"}, 409)
        try:
            if "volume" in b:
                await asyncio.to_thread(goxlr.set_level, ch, max(0, min(100, int(b["volume"]))))
            if "muted" in b:
                await asyncio.to_thread(goxlr.set_muted, ch, bool(b["muted"]))
        except (RuntimeError, TypeError, ValueError) as e:
            return JSONResponse({"ok": False, "error": str(e)}, 409)
        return {"ok": True}

    @app.put("/api/mixer/device")
    async def put_mixer_device(req: Request):
        """A playback / recording endpoint: {"id", "volume"?, "mute"?,
        "default"?: true, "comms"?: true}. `default` makes Windows play to (or
        record from) it; `comms` does the same for calls, which Windows keeps
        as its own setting."""
        body = await req.json()
        if not mixer:
            return JSONResponse({"ok": False, "error": "mixer not running"}, 503)
        did = str(body.get("id") or "")
        if not did:
            return JSONResponse({"ok": False, "error": "no device id"}, 400)
        if "volume" in body:
            mixer.set_device_volume(did, int(body["volume"]))
        if "mute" in body:
            mixer.set_device_mute(did, bool(body["mute"]))
        if body.get("default"):
            mixer.set_default_device(did, comms=False)
        if body.get("comms"):
            mixer.set_default_device(did, comms=True)
        return {"ok": True}

    # ------------------------------------------------------------ EQ (equalizer.py)

    async def _eq(req: Request | None, f):
        """One change to the EQ. -> how it is now."""
        if not equalizer:
            return JSONResponse({"ok": False, "error": "no music player in this edition"}, 409)
        body = await req.json() if req is not None else {}
        if not isinstance(body, dict):
            return JSONResponse({"ok": False, "error": "that is not an EQ"}, 400)
        try:
            await asyncio.to_thread(f, body)
        except ValueError as e:
            return JSONResponse({"ok": False, "error": str(e)}, 400)
        return {"ok": True, **equalizer.snapshot()}

    @app.get("/api/eq")
    async def get_eq():
        return await _eq(None, lambda b: None)

    @app.put("/api/eq")
    async def put_eq(req: Request):
        """{"on"?, "preset"?}, or {"listen": ten bands in dB | null} while the editor is open."""
        return await _eq(req, lambda b: equalizer.listen(b["listen"]) if "listen" in b else equalizer.choose(b.get("on"), b.get("preset")))

    @app.post("/api/eq/preset")
    async def post_eq_preset(req: Request):
        return await _eq(req, lambda b: equalizer.add(b.get("name"), b.get("gains")))

    @app.put("/api/eq/preset/{pid}")
    async def put_eq_preset(pid: str, req: Request):
        return await _eq(req, lambda b: equalizer.change(pid, b.get("name"), b.get("gains")))

    @app.delete("/api/eq/preset/{pid}")
    async def delete_eq_preset(pid: str):
        return await _eq(None, lambda b: equalizer.delete(pid))

    @app.put("/api/output")
    async def put_output(req: Request):
        """What the user listens on, in the top bar: {"volume"?: 0-100, "mute"?}.
        Never what Discord hears."""
        body = await req.json()
        volume = body.get("volume")
        if volume is not None and (isinstance(volume, bool) or not isinstance(volume, (int, float)) or volume != volume):
            return JSONResponse({"ok": False, "error": "a volume is a number from 0 to 100"}, 400)
        try:
            if not listening:
                raise ValueError("there is no sound device to set")
            await asyncio.to_thread(listening.set, volume, body.get("mute"))
        except (RuntimeError, ValueError, OSError) as e:
            return JSONResponse({"ok": False, "error": str(e)}, 409)
        return {"ok": True}

    @app.put("/api/mixer/rule")
    async def put_mixer_rule(req: Request):
        body = await req.json()
        if not mixer:
            return JSONResponse({"ok": False, "error": "mixer not running"}, 503)
        mixer.set_rule(str(body.get("exe", "")), volume=body.get("volume"), mute=body.get("mute"),
                       remove=bool(body.get("remove")))
        return {"ok": True, "rules": mixer.rules()}

    # ------------------------------------------------------------ session routines

    @app.get("/api/routines")
    def get_routines():
        from .routines import ACTIONS
        if not routines:
            return {"start": "", "end": "", "actions": ACTIONS, "state": None,
                    "error": "session routines are off in the Lite edition"}
        return {"start": routines.start, "end": routines.end, "actions": ACTIONS,
                "state": runner.state if runner else None}

    @app.put("/api/routines")
    async def put_routines(req: Request):
        if not routines:
            return JSONResponse({"ok": False, "error": "session routines are off"}, 503)
        body = await req.json()
        if isinstance(body.get("start"), str):
            routines.start = body["start"]
        if isinstance(body.get("end"), str):
            routines.end = body["end"]
        routines.save()
        return {"ok": True}

    @app.post("/api/routines/run")
    async def post_routines_run(req: Request):
        if not (routines and runner):
            return JSONResponse({"ok": False, "error": "session routines are off"}, 503)
        body = await req.json()
        name = body.get("name")
        text = body.get("text")            # "Test run" of unsaved text
        if name not in ("start", "end"):
            return JSONResponse({"ok": False, "error": "name must be start or end"}, 400)
        if not isinstance(text, str):
            text = routines.start if name == "start" else routines.end
        if not runner.run(name, text):
            return JSONResponse({"ok": False, "error": "a routine is already running"}, 409)
        return {"ok": True}

    # the programs `open "name"` may start (programs.py)

    @app.get("/api/programs")
    def get_programs():
        return {"programs": programs.snapshot() if programs else []}

    @app.post("/api/programs")
    async def post_programs():
        """Opens Windows' file window on this PC and waits for the user: what they choose
        there is approved. Nothing in the request can name a program."""
        if not programs:
            return JSONResponse({"ok": False, "error": "session routines are off"}, 503)
        try:
            row = await asyncio.to_thread(programs.approve)
        except ValueError as e:
            return JSONResponse({"ok": False, "error": str(e)}, 409)
        return {"ok": True, "added": row["name"] if row else None, "programs": programs.snapshot()}

    @app.delete("/api/programs/{pid}")
    def delete_program(pid: str):
        if not programs or not programs.remove(pid):
            return JSONResponse({"ok": False, "error": "that program is not in the list any more"}, 404)
        return {"ok": True, "programs": programs.snapshot()}

    # ------------------------------------------------------------ Philips Hue (hue.py)

    def _hue(do) -> JSONResponse | dict:
        if not hue:
            return JSONResponse({"ok": False, "error": "session routines are off"}, 503)
        try:
            do()
        except ValueError as e:
            return JSONResponse({"ok": False, "error": str(e)}, 409)
        return {"ok": True, **hue.snapshot()}

    @app.get("/api/hue")
    def get_hue():
        """{"paired", "address", "pairing": {"state": press|done|over, "left", "why"} | null, ...}"""
        return hue.snapshot() if hue else {"paired": False, "pairing": None}

    @app.get("/api/hue/things")
    def get_hue_things():
        """The rooms with their scenes, and the lamps, asked of the bridge now."""
        if not hue or not hue.key:
            return {"ok": False, "paired": False, "rooms": [], "lamps": []}
        try:
            return {"ok": True, "paired": True, **hue.things()}
        except RuntimeError as e:
            return {"ok": False, "paired": True, "why": str(e), "rooms": [], "lamps": []}

    @app.post("/api/hue/pair")
    async def post_hue_pair(req: Request):
        """{"address"}: looks for the bridge there and waits for its button."""
        body = await req.json()
        return await asyncio.to_thread(_hue, lambda: hue.pair(body.get("address")))

    @app.post("/api/hue/cancel")
    def post_hue_cancel():
        return _hue(lambda: hue.cancel())

    @app.put("/api/hue")
    async def put_hue(req: Request):
        """{"address"}: the paired bridge has another address now."""
        body = await req.json()
        return await asyncio.to_thread(_hue, lambda: hue.move(body.get("address")))

    @app.delete("/api/hue")
    def delete_hue():
        return _hue(lambda: hue.forget())

    # ------------------------------------------------------------ startup manager / GoXLR tab

    @app.get("/api/launcher")
    def get_launcher():
        return launcher.snapshot() if launcher else {}

    @app.post("/api/launcher/start")
    def post_launcher_start():
        if launcher:
            launcher.start_all()
        return {"ok": True}

    @app.get("/api/goxlr/ui")
    def goxlr_ui():
        """Where the GoXLR Utility's web UI is."""
        return {"url": "http://127.0.0.1:14564/", "connected": bool(goxlr and goxlr.connected),
                "native": bool(getattr(goxlr, "native", False))}

    @app.get("/api/goxlr/panel")
    def goxlr_panel():
        """What the GoXLR tab shows (only when Hellrider runs the GoXLR itself)."""
        if not getattr(goxlr, "native", False):
            return JSONResponse({"ok": False, "error": "the GoXLR Utility runs the GoXLR"}, 409)
        return goxlr.panel()

    @app.get("/api/goxlr/mic-level")
    def goxlr_mic_level():
        return {"db": goxlr.mic_level_db() if getattr(goxlr, "native", False) else None}

    @app.post("/api/goxlr/do")
    async def goxlr_do(req: Request):
        """One change to the GoXLR: {"do": name, ...} - goxlr_native/link.py lists them."""
        if not getattr(goxlr, "native", False):
            return JSONResponse({"ok": False, "error": "the GoXLR Utility runs the GoXLR"}, 409)
        body = await req.json()
        try:
            await asyncio.to_thread(goxlr.do, body)
        except Exception as e:
            return JSONResponse({"ok": False, "error": str(e) or type(e).__name__}, 400)
        return {"ok": True}

    @app.get("/api/music/playlists")
    def get_music_playlists():
        """Your own playlists and the ones you follow, for the deck's Playlist key."""
        rows = ytm.snapshot()["playlists"] if ytm else []
        return {"playlists": [{"id": p["id"], "name": p.get("title") or p["id"]} for p in rows if p.get("id")]}

    @app.post("/api/music/playlists/refresh")
    def post_music_playlists_refresh():
        if ytm:
            ytm._refresh_playlists()
            if ytm.library:
                ytm.library.refresh()
            ytm._touch()
        return {"ok": True}

    @app.post("/api/music/library/{what}")
    async def post_music_library(what: str):
        """connect: opens the YouTube Music sign-in window on this PC; disconnect."""
        lib = ytm.library if ytm else None
        if what not in ("connect", "disconnect") or not lib:
            return JSONResponse({"ok": False, "error": "not available"}, 404)
        if what == "connect":
            err = lib.sign_in()
            return JSONResponse({"ok": False, "error": err}, 409) if err else {"ok": True}
        await asyncio.to_thread(lib.sign_out)
        return JSONResponse({"ok": False, "error": lib.error}, 409) if lib.error else {"ok": True}

    @app.post("/api/music/playlists/follow")
    async def post_music_playlists_follow(req: Request):
        """{"text"}: one or more playlist links, or {"playlistId"}."""
        if not ytm or not ytm.followed or not search:
            return JSONResponse({"ok": False, "error": "music client not running"}, 503)
        b = await req.json()
        ids = ytfollowed.find_ids(b.get("text")) if b.get("text") else \
            [ytfollowed.bare_id(b.get("playlistId"))] if ytfollowed.followable(b.get("playlistId")) else []
        if not ids:
            return JSONResponse({"ok": False, "error": "That is not a playlist link. In YouTube Music: "
                                                       "open the playlist, Share, Copy link."}, 400)
        added, have, failed = [], [], []
        rows = {ytfollowed.bare_id(p.get("id")): p.get("title") for p in ytm.snapshot()["playlists"]}
        for pid in ids[:ytfollowed.MOST]:
            if pid in rows:
                have.append(rows[pid] or pid)
                continue
            try:
                head = await asyncio.to_thread(search.playlist_head, pid)
            except Exception as e:
                log.info("follow %s: %s", pid, e.__class__.__name__)
                failed.append(pid)
                continue
            await asyncio.to_thread(ytm.followed.add, pid, head["title"], head["thumb"])
            added.append(head["title"])
        left = len(ids) - ytfollowed.MOST
        if failed and not added and not have:
            return JSONResponse({"ok": False, "failed": failed, "error":
                                 "YouTube Music would not show that playlist. It may be private."}, 409)
        return {"ok": True, "added": added, "have": have, "failed": failed, "left": max(0, left)}

    @app.post("/api/music/playlists/pin")
    async def post_music_playlists_pin(req: Request):
        """{"playlistId", "on"}: keep it on top of the list."""
        b = await req.json()
        pid = str(b.get("playlistId") or "").removeprefix("VL")
        if not ytm or not pid:
            return JSONResponse({"ok": False, "error": "which playlist?"}, 400)
        s = engine.settings
        s["music"]["pinned"] = ytm.pinned = [*(p for p in ytm.pinned if p != pid), *([pid] if b.get("on") else [])][-50:]
        storage.write_settings(paths.SETTINGS_JSON, s)
        ytm._touch()
        return {"ok": True}

    @app.post("/api/music/playlists/unfollow")
    async def post_music_playlists_unfollow(req: Request):
        """{"playlistId"}: off Hellrider's list. YouTube Music itself is not touched."""
        pid = (await req.json()).get("playlistId")
        if not ytm or not ytm.followed or not await asyncio.to_thread(ytm.followed.remove, pid):
            return JSONResponse({"ok": False, "error": "that playlist is not on the list"}, 404)
        return {"ok": True}

    @app.post("/api/gate/learn")
    def post_gate_learn():
        engine.gate_learn(3.0)
        return {"ok": True}

    @app.post("/api/test-tone")
    def post_test_tone():
        engine.test_tone()
        return {"ok": True}

    @app.post("/api/engine/restart")
    def post_restart():
        restart_later()
        return {"ok": True}

    @app.post("/api/undo/{token}")
    def post_undo(token: str):
        label = engine.undo(token)
        if label is None:
            return JSONResponse({"ok": False, "error": "nothing to undo (expired)"}, 404)
        return {"ok": True, "restored": label}

    # ------------------------------------------------------------ presets

    @app.get("/api/presets")
    def get_presets():
        return {"presets": engine.preset_listing(),
                "groups": engine.presets.all_groups()}

    @app.post("/api/presets")
    async def post_presets(req: Request):
        body = await req.json()
        src = body.get("from")
        name = (body.get("name") or "").strip() or "New preset"
        try:
            new = engine.save_preset_as(src, name)
        except KeyError:
            return JSONResponse({"ok": False, "error": "unknown source preset"}, 404)
        return {"ok": True, "id": new["id"]}

    @app.put("/api/presets/{pid}")
    async def put_preset(req: Request, pid: str):
        body = await req.json()
        try:
            if "params" in body:
                for p in body["params"]:
                    engine.set_preset_param(pid, int(p["node"]), p["name"], p["value"])
            if "intensity" in body:
                engine.set_intensity(pid, float(body["intensity"]))
                if body.get("commit"):
                    engine.bump_content()   # drag ended: other clients refresh
            if "favourite" in body:
                engine.set_preset_favourite(pid, bool(body["favourite"]))
            if "color" in body and not engine.set_preset_color(pid, str(body["color"])):
                return JSONResponse({"ok": False, "error": "unknown colour"}, 400)
            if "icon" in body and not engine.set_preset_icon(pid, str(body["icon"])):
                return JSONResponse({"ok": False, "error": "unknown icon"}, 400)
            if "group" in body and not engine.set_preset_group(pid, str(body["group"])):
                return JSONResponse({"ok": False, "error": "group cannot be empty"}, 400)
            if "fade_ms" in body:
                engine.set_preset_fade(pid, _int_or_none(body["fade_ms"]))
            if "name" in body and str(body["name"]).strip():
                engine.rename_preset(pid, str(body["name"]).strip()[:40])
            if body.get("save"):
                engine.save_preset(pid)
        except KeyError:
            return JSONResponse({"ok": False, "error": "unknown preset"}, 404)
        return {"ok": True}

    @app.post("/api/presets/{pid}/move")
    async def move_preset(req: Request, pid: str):
        body = await req.json()
        ok = engine.move_preset(pid, body.get("before"), int(body.get("delta") or 0))
        return {"ok": ok}

    @app.post("/api/presets/group-rename")
    async def post_group_rename(req: Request):
        body = await req.json()
        if not engine.rename_preset_group(str(body.get("from", "")),
                                          str(body.get("to", ""))):
            return JSONResponse({"ok": False, "error": "name cannot be empty"}, 400)
        return {"ok": True}

    @app.delete("/api/presets/{pid}")
    def delete_preset(pid: str):
        token = engine.delete_preset(pid)
        if token is None:
            return JSONResponse(
                {"ok": False, "error": "only custom presets can be deleted"}, 400)
        return {"ok": True, "undo": token}

    @app.post("/api/presets/{pid}/reset")
    def reset_preset(pid: str):
        if not engine.reset_preset(pid):
            return JSONResponse({"ok": False, "error": "not a built-in"}, 400)
        return {"ok": True}

    # ------------------------------------------------------------ sounds

    @app.get("/api/sounds")
    def get_sounds():
        return {"sounds": engine.library.listing(),
                "categories": engine.library.categories()}

    @app.post("/api/sounds")
    async def post_sounds(req: Request):
        form = await req.form()
        imported, errors = [], []
        for key, item in form.multi_items():
            if not isinstance(item, UploadFile):
                continue
            if (item.size or 0) > MAX_BYTES:
                errors.append({"file": item.filename, "error": "larger than 20 MB"})
                continue
            blob = await item.read()
            try:
                imported.append(engine.library.import_bytes(
                    item.filename or "sound.wav", blob))
            except ValueError as e:
                errors.append({"file": item.filename, "error": str(e)})
        engine.bump_content()
        return {"ok": not errors, "imported": imported, "errors": errors}

    @app.put("/api/sounds/{sid}")
    async def put_sound(req: Request, sid: str):
        if sid not in engine.library.meta:
            return JSONResponse({"ok": False, "error": "unknown sound"}, 404)
        body = await req.json()
        if "trim" in body or body.get("retrim"):
            engine.stop_sound(sid)
        meta = engine.library.update(sid, body)
        engine.bump_content()
        return {"ok": True, "sound": meta}

    @app.post("/api/sounds/{sid}/move")
    async def move_sound(req: Request, sid: str):
        body = await req.json()
        ok = engine.library.move(sid, body.get("before"), int(body.get("delta") or 0))
        if ok:
            engine.bump_content()
        return {"ok": ok}

    @app.post("/api/sounds/category-rename")
    async def post_category_rename(req: Request):
        body = await req.json()
        n = engine.rename_sound_category(str(body.get("from", "")),
                                         str(body.get("to", "")))
        return {"ok": True, "moved": n}

    @app.delete("/api/sounds/{sid}")
    def delete_sound(sid: str):
        token = engine.delete_sound(sid)
        if token is None:
            return JSONResponse({"ok": False, "error": "unknown sound"}, 404)
        return {"ok": True, "undo": token}

    # ------------------------------------------------------------ scenes

    @app.get("/api/scenes")
    def get_scenes():
        return {"scenes": engine.scenes.listing()}

    @app.post("/api/scenes")
    async def post_scenes(req: Request):
        body = await req.json()
        sc = engine.scenes.create(body)
        engine.bump_content()
        return {"ok": True, "scene": sc}

    @app.put("/api/scenes/{sid}")
    async def put_scene(req: Request, sid: str):
        body = await req.json()
        sc = engine.scenes.update(sid, body)
        if sc is None:
            return JSONResponse({"ok": False, "error": "unknown scene"}, 404)
        engine.bump_content()
        return {"ok": True, "scene": sc}

    @app.post("/api/scenes/{sid}/move")
    async def move_scene(req: Request, sid: str):
        body = await req.json()
        ok = engine.scenes.move(sid, body.get("before"), int(body.get("delta") or 0))
        if ok:
            engine.bump_content()
        return {"ok": ok}

    @app.delete("/api/scenes/{sid}")
    def delete_scene(sid: str):
        token = engine.delete_scene(sid)
        if token is None:
            return JSONResponse({"ok": False, "error": "unknown scene"}, 404)
        return {"ok": True, "undo": token}

    # ------------------------------------------------------------ devices / settings

    @app.get("/api/devices")
    def get_devices():
        from .engine.devices import list_devices
        devs = list_devices()
        return {
            "capture": [d for d in devs if d["max_input_channels"] > 0],
            "playback": [d for d in devs if d["max_output_channels"] > 0],
            "current": {r: s for r, s in engine.dev_state.items()},
        }

    @app.get("/api/settings")
    def get_settings():
        return engine.public_settings()

    @app.put("/api/settings")
    async def put_settings(req: Request):
        body = await req.json()
        s = engine.settings
        needs_restart = False

        profile = body.get("profile")
        if profile == "low":
            body.update(block_size=128, safe_mode=False, exclusive=True)
        elif profile == "balanced":
            body.update(block_size=256, safe_mode=False, exclusive=False)
        elif profile == "safe":
            body.update(safe_mode=True, exclusive=False)

        if "devices" in body:
            for role in ("capture", "broadcast", "monitor"):
                if role in body["devices"]:
                    s["devices"][role] = body["devices"][role] or None
            needs_restart = True
        if "block_size" in body and int(body["block_size"]) in (128, 256, 512, 1024):
            if s["block_size"] != int(body["block_size"]):
                s["block_size"] = int(body["block_size"])
                needs_restart = True
        if "safe_mode" in body and bool(body["safe_mode"]) != s["safe_mode"]:
            s["safe_mode"] = bool(body["safe_mode"])
            needs_restart = True
        if "exclusive" in body and bool(body["exclusive"]) != bool(s.get("exclusive")):
            s["exclusive"] = bool(body["exclusive"])
            needs_restart = True
        if "crossfade_ms" in body:
            s["crossfade_ms"] = int(max(0, min(1500, int(body["crossfade_ms"]))))
        if "morph_ms" in body:
            s["morph_ms"] = int(max(0, min(1500, int(body["morph_ms"]))))
        if "gains" in body:
            for k, v in body["gains"].items():
                if k in s["gains"]:
                    engine.set_gain(k, float(v))
        if "gate" in body and isinstance(body["gate"], dict):
            engine.set_gate(body["gate"])
        if "music" in body and isinstance(body["music"], dict):
            engine.set_music(body["music"])
        if "discord" in body and isinstance(body["discord"], dict) and bot:
            s["discord"] = bot.configure(body["discord"])
        if "goxlr" in body and isinstance(body["goxlr"], dict) and goxlr:
            s["goxlr"] = goxlr.configure(body["goxlr"])
        if "launcher" in body and isinstance(body["launcher"], dict) and launcher:
            s["launcher"] = launcher.configure(body["launcher"])
        if "preview_mode" in body:
            s["preview_mode"] = body["preview_mode"]
            engine.set_preview_mode(body["preview_mode"])
        if "hotkeys" in body:
            hk, new = s["hotkeys"], body["hotkeys"]
            hk["enabled"] = bool(new.get("enabled", hk["enabled"]))
            if isinstance(new.get("bindings"), list):
                hk["bindings"] = [{"combo": str(b.get("combo") or ""), "action": str(b.get("action") or "")}
                                  for b in new["bindings"][:100] if isinstance(b, dict)]
            if extras.get("hotkeys"):
                await asyncio.to_thread(extras["hotkeys"].rebuild, hk["enabled"], hk["bindings"])
        if "notify_corrections" in body:
            s["notify_corrections"] = bool(body["notify_corrections"])
        if "deck" in body and isinstance(body["deck"], dict):
            s["deck"] = deckplugin.clean({**s["deck"], **body["deck"]})
            deckplugin.give_look(s["deck"])
        if "autostart" in body and bool(body["autostart"]) != s["autostart"]:
            s["autostart"] = bool(body["autostart"])
            try:
                extras["apply_autostart"](s["autostart"])
            except Exception as e:
                log.error("autostart toggle failed: %s", e)

        storage.write_settings(paths.SETTINGS_JSON, s)
        engine._bump()
        if needs_restart:
            restart_later()
        return {"ok": True, "restarting": needs_restart}

    # ------------------------------------------------------------ hotkeys

    @app.get("/api/hotkeys")
    def get_hotkeys():
        """The hotkeys, each with what is wrong with it ("another program has this key")."""
        hk = extras.get("hotkeys")
        return hk.snapshot() if hk else {"enabled": False, "bindings": [], "apps": []}

    @app.post("/api/hotkeys/listen")
    async def post_hotkeys_listen(req: Request):
        """{"on"}: Settings waits for a key to be pressed, so none of them does anything (20 s at most)."""
        if extras.get("hotkeys"):
            await asyncio.to_thread(extras["hotkeys"].pause, 20.0 if (await req.json()).get("on") else 0)
        return {"ok": True}

    # ------------------------------------------------------------ backup / restore

    @app.get("/api/backup")
    def get_backup():
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for name in BACKUP_FILES:
                p = paths.DATA / name
                if name == "settings.json":
                    z.writestr(name, json.dumps(_without_secrets(engine.settings), indent=2, ensure_ascii=False))
                elif p.exists():
                    z.write(p, name)
            for p in paths.SOUNDS_DIR.glob("*.npy"):
                z.write(p, f"sounds/{p.name}")
            for p in paths.SOUNDS_ORIG_DIR.iterdir():
                if p.is_file():
                    z.write(p, f"sounds/orig/{p.name}")
        buf.seek(0)
        import time as _t
        fname = f"hellrider-backup-{_t.strftime('%Y%m%d-%H%M')}.zip"
        return StreamingResponse(buf, media_type="application/zip",
                                 headers={"Content-Disposition": f'attachment; filename="{fname}"'})

    @app.post("/api/restore")
    async def post_restore(req: Request):
        form = await req.form()
        item = next((x for _, x in form.multi_items() if isinstance(x, UploadFile)), None)
        if item is None:
            return JSONResponse({"ok": False, "error": "no file"}, 400)
        try:
            n, off = await asyncio.to_thread(_restore, item.file)
        except ValueError as e:
            return JSONResponse({"ok": False, "error": str(e)}, 400)
        log.info("restored %d files from backup — restarting engine", n)
        restart_later()
        return {"ok": True, "files": n, "switched_off": off, "restarting": True}

    def _without_secrets(settings: dict) -> dict:
        out = json.loads(json.dumps(settings))
        for part, key in SECRETS:
            if isinstance(out.get(part), dict):
                out[part].pop(key, None)
        return out

    def _restore(file) -> tuple[int, int]:
        """Looks at the whole backup first, and only then writes anything.
        -> files written, routine lines switched off."""
        off = 0
        try:
            with zipfile.ZipFile(file) as z:
                rows = [(i, i.filename.replace("\\", "/")) for i in z.infolist() if not i.is_dir()]
                if not {"presets_user.json", "sounds.json"} & {name for _, name in rows}:
                    raise ValueError("not a Hellrider backup")
                rows = [(i, name) for i, name in rows if name in BACKUP_FILES or CLIP.match(name)]
                if len(rows) > RESTORE_COUNT or sum(i.file_size for i, _ in rows) > RESTORE_ALL \
                        or any(i.file_size > RESTORE_FILE for i, _ in rows):
                    raise ValueError("that backup is too large")
                small = {}
                for i, name in rows:
                    if name.endswith(".json"):
                        try:
                            small[name] = json.loads(z.read(i))
                        except ValueError:
                            raise ValueError(f"the backup is damaged ({name})") from None
                if "settings.json" in small:
                    if not isinstance(small["settings.json"], dict):
                        raise ValueError("the backup is damaged (settings.json)")
                    new = _without_secrets(small["settings.json"])
                    for part, key in SECRETS:            # the bot keeps the token it has here
                        if (engine.settings.get(part) or {}).get(key):
                            new[part] = {**(new.get(part) or {}), key: engine.settings[part][key]}
                    was, now = engine.settings.get("launcher") or {}, new.get("launcher")
                    if isinstance(now, dict):            # which program starts is not for a file to say
                        now["goxlr_path"] = was.get("goxlr_path")
                    small["settings.json"] = new
                if "routines.json" in small:         # nor may a file bring commands along
                    r = small["routines.json"] if isinstance(small["routines.json"], dict) else {}
                    for part in ("start", "end"):
                        if isinstance(r.get(part), str):
                            r[part], k = without_commands(r[part])
                            off += k
                    small["routines.json"] = r
                for i, name in rows:
                    dest = paths.DATA / name
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    if name == "settings.json":
                        storage.write_settings(dest, small[name])
                    elif name in small:
                        storage.atomic_write_json(dest, small[name])
                    else:
                        dest.write_bytes(z.read(i))
                if routines:
                    routines.load()
                return len(rows), off
        except (zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError):
            raise ValueError("that is not a zip file Hellrider can read") from None

    # ------------------------------------------------------------ triggers (D52)

    def _trigger_urls() -> list[tuple[str, str]]:
        base, key = f"http://127.0.0.1:{port}", keys["deck"]
        rows = [("No filter", f"{base}/trigger/bypass"),
                ("Preview on", f"{base}/trigger/preview/on"),
                ("Preview off", f"{base}/trigger/preview/off"),
                ("Preview toggle", f"{base}/trigger/preview/toggle"),
                ("MORPH on (long fades)", f"{base}/trigger/morph/on"),
                ("MORPH off", f"{base}/trigger/morph/off"),
                ("MORPH toggle", f"{base}/trigger/morph/toggle"),
                ("Noise gate on / off / toggle", f"{base}/trigger/gate/toggle"),
                ("STOP ALL sounds", f"{base}/trigger/sounds/stop-all"),
                ("Your headphones: voice louder", f"{base}/trigger/volume/monitor_voice?delta=1"),
                ("Your headphones: sounds louder", f"{base}/trigger/volume/monitor_sounds?delta=1"),
                ("To Discord: voice louder", f"{base}/trigger/volume/broadcast_voice?delta=1"),
                ("To Discord: sounds louder", f"{base}/trigger/volume/broadcast_sounds?delta=1"),
                ("Reopen the audio devices", f"{base}/trigger/engine/restart"),
                ("What Hellrider is doing, as JSON", f"{base}/trigger/state")]
        if ytm:
            rows += [("Music play/pause", f"{base}/trigger/music/toggle"),
                     ("Music next", f"{base}/trigger/music/next"),
                     ("Music previous", f"{base}/trigger/music/previous"),
                     ("Music louder", f"{base}/trigger/volume/music?delta=2")]
            for pl in ytm.snapshot()["playlists"]:
                if pl.get("id"):
                    rows.append((f"Playlist: {pl.get('title') or pl['id']}",
                                 f"{base}/trigger/playlist/{urllib.parse.quote(pl['id'])}"))
        if bot and runner:
            rows += [("Bot: join my channel", f"{base}/trigger/bot/join"),
                     ("Bot: leave", f"{base}/trigger/bot/leave"),
                     ("Bot: join / leave (toggle)", f"{base}/trigger/bot/toggle")]
        if runner:
            rows += [("Start D&D session", f"{base}/trigger/session/start"),
                     ("End D&D session", f"{base}/trigger/session/end")]
        for sc in engine.scenes.listing():
            rows.append((f"Scene: {sc['name']}", f"{base}/trigger/scene/{sc['id']}"))
        for p in engine.presets.listing():
            rows.append((f"Voice: {p['name']}", f"{base}/trigger/preset/{p['id']}"))
            rows.append((f"Voice, 1 s morph: {p['name']}",
                         f"{base}/trigger/preset/{p['id']}?fade=1000"))
            rows.append((f"Voice (hold-down): {p['name']}",
                         f"{base}/trigger/preset/{p['id']}/hold/down"))
            rows.append((f"Voice (hold-up): {p['name']}",
                         f"{base}/trigger/preset/{p['id']}/hold/up"))
        for m in engine.library.listing():
            rows.append((f"Sound: {m['name']}", f"{base}/trigger/sound/{m['id']}"))
        return [(label, f"{url}{'&' if '?' in url else '?'}k={key}") for label, url in rows]

    @app.get("/api/trigger-map", response_class=PlainTextResponse)
    def trigger_map():
        lines = [f"{label}\n  {url}" for label, url in _trigger_urls()]
        return ("Hellrider trigger URLs, for buttons on this PC (GET any of these; add &fade=<ms> to a "
                "voice URL for a crossfade).\nThe k= at the end is a key: whoever has it can press "
                "these buttons on this PC. Settings > System > Security makes new ones.\n\n" + "\n".join(lines) + "\n")

    @app.get("/trigger/bypass", response_class=PlainTextResponse)
    def t_bypass(fade: int | None = None):
        engine.bypass(fade=fade)
        return "OK"

    @app.get("/trigger/preset/{pid}", response_class=PlainTextResponse)
    def t_preset(pid: str, fade: int | None = None):
        return "OK" if engine.activate_preset(pid, fade=fade) else Response("unknown preset", 404)

    # a held key puts a voice on for as long as it is down, then puts back
    # whatever you were using before - holding the goblin in the middle of a
    # narrator scene should land you back in the narrator, not bare
    held_over: dict[str, str | None] = {}

    @app.get("/trigger/preset/{pid}/hold/down", response_class=PlainTextResponse)
    def t_hold_down(pid: str, fade: int | None = None):
        previous = engine.active_id
        if not engine.activate_preset(pid, fade=fade):
            return Response("unknown preset", 404)
        if previous != pid:
            held_over[pid] = previous
        return "OK"

    @app.get("/trigger/preset/{pid}/hold/up", response_class=PlainTextResponse)
    def t_hold_up(pid: str, fade: int | None = None):
        previous = held_over.pop(pid, None)
        if previous is not None and engine.active_id == pid:
            engine.activate_preset(previous, fade=fade)
        else:
            engine.deactivate_preset(pid, fade=fade)
        return "OK"

    @app.get("/trigger/scene/{sid}", response_class=PlainTextResponse)
    def t_scene(sid: str):
        return "OK" if engine.trigger_scene(sid) else Response("unknown scene", 404)

    @app.get("/trigger/sound/{sid}", response_class=PlainTextResponse)
    def t_sound(sid: str):
        return "OK" if engine.play_sound(sid) is not None else Response("unknown sound", 404)

    @app.get("/trigger/sounds/stop-all", response_class=PlainTextResponse)
    def t_stop_all():
        engine.stop_all_sounds()
        return "OK"

    @app.get("/trigger/preview/on", response_class=PlainTextResponse)
    def t_preview_on():
        engine.set_preview(True)
        return "OK"

    @app.get("/trigger/preview/off", response_class=PlainTextResponse)
    def t_preview_off():
        engine.set_preview(False)
        return "OK"

    @app.get("/trigger/music/{cmd}", response_class=PlainTextResponse)
    def trig_music(cmd: str):
        """play | pause | toggle | next | previous | like | shuffle | repeat | mute.
        The last four are switches; repeat goes off, the queue, this song."""
        m = {"play": "play", "pause": "pause", "toggle": "playPause", "next": "next", "previous": "previous",
             "like": "toggleLike", "shuffle": "shuffle", "repeat": "repeatMode", "mute": "mute"}
        if cmd not in m or not ytm:
            return PlainTextResponse("unknown", status_code=404)
        player, order, data = ytm.snapshot()["player"], m[cmd], None
        if cmd == "repeat":
            data = {0: 1, 1: 2}.get(player["repeat"], 0)
        elif cmd == "mute" and player["muted"]:
            order = "unmute"
        err = ytm.command(order, data)
        return PlainTextResponse(err, status_code=409) if err else "OK"      # the key flashes red

    def _same_playlist(a, b) -> bool:
        """YouTube Music names one playlist "PLxyz" in the library and
        "VLPLxyz" as a browse id; either spelling is the same list."""
        norm = lambda x: str(x or "")[2:] if str(x or "").startswith("VL") else str(x or "")
        return bool(a) and norm(a) == norm(b)

    @app.get("/trigger/playlist/{pid}", response_class=PlainTextResponse)
    def trig_playlist(pid: str, again: str = "next", shuffle: int = 0):
        """Play one of your playlists. Pressed again while that playlist is
        the one playing: again=next (default) skips a song, again=toggle
        pauses / resumes, again=restart starts it from the top. shuffle=1
        shuffles the queue once it has loaded."""
        if not ytm:
            return PlainTextResponse("music client not running", status_code=404)
        snap = ytm.snapshot()
        if again in ("next", "toggle") and _same_playlist(snap.get("playlistId"), pid) and snap.get("track"):
            err = ytm.command("next" if again == "next" else "playPause")
            return PlainTextResponse(err, status_code=409) if err else "OK"
        err = ytm.play(playlist_id=pid)
        if err:
            return PlainTextResponse(err, status_code=409)
        if shuffle:
            # the queue has to be the new one before shuffling it, or the
            # shuffle lands on whatever played before
            t = threading.Timer(1.5, lambda: ytm.command("shuffle"))
            t.daemon = True
            t.start()
        return "OK"

    @app.get("/trigger/session/{name}", response_class=PlainTextResponse)
    def trig_session(name: str):
        if name not in ("start", "end") or not runner or not routines:
            return PlainTextResponse("unknown", status_code=404)
        ok = runner.run(name, routines.start if name == "start" else routines.end)
        return "OK" if ok else "busy"

    @app.get("/trigger/morph/toggle", response_class=PlainTextResponse)
    def t_morph_toggle():
        engine.set_morph(not engine.morph_on)
        return "on" if engine.morph_on else "off"

    @app.get("/trigger/preview/toggle", response_class=PlainTextResponse)
    def t_preview_toggle():
        engine.set_preview(not engine.preview_on)
        return "on" if engine.preview_on else "off"

    @app.get("/trigger/gate/{how}", response_class=PlainTextResponse)
    def t_gate(how: str):
        """on | off | toggle"""
        if how not in ("on", "off", "toggle"):
            return PlainTextResponse("unknown", status_code=404)
        was = bool(engine.settings["gate"]["enabled"])
        engine.set_gate({"enabled": (not was) if how == "toggle" else how == "on"})
        _save_soon()
        return "on" if engine.settings["gate"]["enabled"] else "off"

    @app.get("/trigger/bot/{how}", response_class=PlainTextResponse)
    def t_bot(how: str):
        """on | off | join | leave | toggle - the same path a routine takes"""
        if not (bot and runner) or how not in ("on", "off", "join", "leave", "toggle"):
            return PlainTextResponse("unknown", status_code=404)
        if how == "toggle":
            how = "leave" if bot.status == "joined" else "join"
        try:
            return runner.one(f"bot {how}")
        except Exception as e:
            return PlainTextResponse(str(e), status_code=409)

    # One Dial per thing a knob can turn - app/dial.py has the why. In short:
    # each detent is added to the last value ASKED for, under a lock, never
    # to a reading that may be a second old.
    setup_dial_log()
    dial_log = logging.getLogger("dial")

    def _gain_writer(which: str):
        def write(v: float):
            engine.set_gain(which, v)
            _save_soon()
        return write

    dials = {k: Dial(k, lambda k=k: engine.settings["gains"][k], _gain_writer(k), -24.0, 12.0)
             for k in engine.settings["gains"]}
    if ytm:
        # the GoXLR answers a moment later: keep our own target until the
        # reading has caught up with what was written
        def music_level(v):
            err = ytm.command("setVolume", int(v))
            _save_soon()
            return err
        dials["music %"] = Dial("music %", lambda: (ytm.snapshot().get("player") or {}).get("volume"), music_level,
                                0, 100, settle=1.0, gap=0.05, whole=True)

    @app.get("/trigger/volume/{target}", response_class=PlainTextResponse)
    def t_volume(target: str, delta: float | None = None, to: float | None = None,
                 seq: str | None = None, n: int | None = None, pt: float | None = None):
        """A knob: ?delta=+1 / ?to=-6. Answers with the new value.

        `music` is "You hear" from the player, in percent: the volume of the
        GoXLR channel the music plays on (app/ownlevel.py).

        seq / n / pt are the deck plugin's: which detents this request
        carries, how many, and when (ms since 1970) the first was turned -
        only for the log, so a lost or late detent can be seen.
        """
        took = time.time()
        sent = f" plugin +{took * 1000 - pt:.0f} ms ago" if pt else ""
        dial_log.info("recv   %-16s delta=%s to=%s seq=%s detents=%s%s",
                      target, "-" if delta is None else f"{delta:+g}",
                      "-" if to is None else f"{to:g}", seq or "-", n or "-", sent)
        if delta is None and to is None:
            return PlainTextResponse("give ?delta= or ?to=", status_code=400)

        if target == "music":
            if not ytm:
                return PlainTextResponse("YouTube Music is not set up", status_code=404)
            else:
                dial = dials["music %"]
        elif target in dials and target in engine.settings["gains"]:
            dial = dials[target]
        else:
            return PlainTextResponse("unknown", status_code=404)

        try:
            value = dial.turn(delta, to, tag=f"seq={seq}" if seq else "")
        except DialError:
            return PlainTextResponse("YouTube Music is not connected", status_code=409)
        except ValueError:
            return PlainTextResponse("give a number", status_code=400)
        if dial.whole:
            return str(int(value))
        return f"{round(value, 1) + 0.0:g}"

    @app.get("/trigger/engine/restart", response_class=PlainTextResponse)
    def t_engine_restart():
        restart_later()
        return "OK"

    @app.get("/trigger/state")
    def t_state():
        """Everything a controller needs to light its own keys, in one GET.

        A deck plugin follows the websocket instead; this is for the ones
        that can only poll, and for seeing at a glance what Hellrider thinks
        is going on.
        """
        st = engine.get_state()
        music = ytm.snapshot() if ytm else None
        track = (music or {}).get("track") or {}
        player = (music or {}).get("player") or {}
        return {
            "edition": st["edition"],
            "voice": st["active_preset"],
            "bypass": st["bypass"],
            "morph": st["morph"],
            "preview": st["preview"]["on"],
            "gate": bool(st["settings"]["gate"]["enabled"]),
            "gains": st["settings"]["gains"],
            "playing": [{"voice": v["voice_id"], "sound": v["sound_id"]} for v in st["playing"]],
            "music": None if music is None else {
                "connected": music["connected"],
                "playing": bool(player.get("playing")),
                "title": track.get("title"), "artist": track.get("artist"),
                "volume": player.get("volume"),
            },
            "session": st.get("routine"),      # Lite has no routines at all
            "bot": bot.snapshot() if bot else None,
        }

    @app.get("/trigger/morph/on", response_class=PlainTextResponse)
    def t_morph_on():
        engine.set_morph(True)
        return "OK"

    @app.get("/trigger/morph/off", response_class=PlainTextResponse)
    def t_morph_off():
        engine.set_morph(False)
        return "OK"

    # ------------------------------------------------------------ misc

    @app.post("/api/ticket")
    async def post_ticket(req: Request):
        """{"page"}: an address that shows that page once, for a browser that has no key."""
        body = await req.json()
        page = body.get("page") if isinstance(body, dict) else None
        if page == "" and req.scope.get("hellrider.who") == "local":        # to come in as the window does
            return {"ok": True, "url": "/enter?" + urllib.parse.urlencode({"t": keys.ticket()})}
        if page not in ONCE:
            return JSONResponse({"ok": False, "error": "unknown page"}, 404)
        return {"ok": True, "url": "/once?" + urllib.parse.urlencode({"page": page, "t": keys.ticket(page)})}

    @app.get("/api/security")
    def get_security():
        from . import firewall
        return {"deck_key": deckplugin.has_key(keys["deck"]), "firewall_rule": firewall.exists()}

    @app.post("/api/security/new-keys")
    def post_new_keys():
        """Shuts out every window, deck and button link there is, but this one."""
        keys.renew()
        log.info("new keys")
        resp = JSONResponse({"ok": True})
        resp.headers["Set-Cookie"] = guard.cookie()
        return resp

    @app.post("/api/security/close-firewall")
    def post_close_firewall():
        from . import firewall
        err = firewall.remove()
        return JSONResponse({"ok": False, "error": err}, 409) if err else {"ok": True}

    # ------------------------------------------------------------ phones (phones.py)

    @app.get("/api/phones")
    def get_phones():
        """The phones that may come in, and the QR code or the code that is waited for."""
        return phones.snapshot()

    @app.post("/api/phones/pair")
    def post_phones_pair():
        """Shows a new QR code. The first time Windows asks to open the firewall for it."""
        from . import firewall
        err = firewall.let_phones_in(phones.port) or phones.start()
        if err:
            return JSONResponse({"ok": False, "error": err}, 409)
        return {"ok": True, "public": firewall.public_network(), **phones.snapshot()}

    @app.post("/api/phones/pair/cancel")
    def post_phones_cancel():
        phones.cancel()
        return {"ok": True}

    @app.post("/api/phones/pair/code")
    async def post_phones_code(req: Request):
        """{"code", "name"}: the six digits on the phone."""
        body = await req.json()
        err = await asyncio.to_thread(phones.confirm, body.get("code"), body.get("name"))
        return JSONResponse({"ok": False, "error": err}, 409) if err else {"ok": True}

    @app.put("/api/phones/{pid}")
    async def put_phone(pid: str, req: Request):
        """{"name"?, "blocked"?}. Blocking ends what the phone has open at once."""
        body = await req.json()
        return {"ok": True} if await asyncio.to_thread(phones.change, pid, body.get("name"), body.get("blocked")) else JSONResponse({"ok": False, "error": "unknown phone"}, 404)

    @app.delete("/api/phones/{pid}")
    def delete_phone(pid: str):
        return {"ok": True} if phones.remove(pid) else JSONResponse({"ok": False, "error": "unknown phone"}, 404)

    @app.get("/api/session")
    def session_log(n: int = 200):
        return {"events": engine.session_events(min(n, 1000))}

    @app.get("/logs/session.log")
    def session_file():
        f = paths.LOGS / "session.log"
        if not f.exists():
            return PlainTextResponse("(no session log yet)")
        return Response(f.read_bytes(), media_type="text/plain; charset=utf-8")

    @app.get("/api/logs/tail")
    def logs_tail(n: int = 200):
        return {"lines": ring_log.tail(min(n, 400))}

    @app.get("/logs/hellrider.log")
    def logs_file(download: int = 0, tail_kb: int = 0):
        """The log file itself, readable in a browser tab (the app has no
        console window to look at). ?download=1 saves it, ?tail_kb=N shows
        only the last N KB."""
        if not paths.LOG_FILE.exists():
            return PlainTextResponse("(no log file yet)")
        data = paths.LOG_FILE.read_bytes()
        if tail_kb > 0 and len(data) > tail_kb * 1024:
            data = data[-tail_kb * 1024:]
            nl = data.find(b"\n")
            data = data[nl + 1:] if nl >= 0 else data
        headers = {}
        if download:
            stamp = time.strftime("%Y%m%d-%H%M")
            headers["Content-Disposition"] = f'attachment; filename="hellrider-{stamp}.log"'
        return Response(data, media_type="text/plain; charset=utf-8", headers=headers)

    # ------------------------------------------------------------ static UI

    @app.get("/")
    @app.head("/")
    def index(request: Request):
        html = (paths.STATIC / "index.html").read_text(encoding="utf-8")
        for name in ("style.css", "app.js", "music.js", "boot.js", "phone.js", "session.js", "icons.js", "goxlr.js", "themes.css"):
            v = int((paths.STATIC / name).stat().st_mtime)
            html = html.replace(f"/static/{name}\"", f"/static/{name}?v={v}\"")
        if request.scope.get("hellrider.who") == "phone":
            html = html.replace("<html ", "<html data-phone=\"1\" ", 1)
        return HTMLResponse(html)

    app.mount("/static", StaticFiles(directory=paths.STATIC), name="static")
    app.state.hub = hub

    def renewed():
        hub.drop_all()
        deckplugin.give_key(keys["deck"], port)
    keys.on_change = renewed
    guard = Guard(app, keys, port)
    return guard
