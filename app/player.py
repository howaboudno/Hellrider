"""Hellrider's own YouTube Music player.

music.youtube.com runs in a window nobody sees (app/shell: HellriderWindow.exe
--player), signed in with the same browser profile as the library
(app/ytlibrary.py), and app/shell/player.js works its buttons. So there is no
second program to install, pair or keep alive, and no limit of one look per
five seconds.

`Player` owns that program: starts it, starts it again when it falls over,
passes orders and news. `HostedMusic` puts it where YouTube Music Desktop's
client (ytmusic.YTMusic) stood: the same methods, the same snapshot, so the
engine, bot, mixer, routines, deck and page do not know the difference.
Settings > Music chooses between the two ("music.player": builtin / desktop).

The sound: Windows knows programs by their file, and every WebView2 program on
the PC shares one file, msedgewebview2.exe. So a per-program device (as the
Mixer sets for others) would drag them all along. Instead the page itself is
told which device to play on, by name, and the mixer finds the player's sound
by process id (pids()).
"""

import itertools
import json
import logging
import os
import subprocess
import threading
import time
from pathlib import Path

from . import paths, ytmusic

log = logging.getLogger("player")

SCRIPT = Path(__file__).resolve().parent / "shell" / "player.js"
NAME = "hellrider-music"              # its name in the mixer and its rules, where others have their .exe
READY_S = 40.0                        # the page has to answer by then
SILENT_S = 25.0                       # it reports every 5 s at least; this long without = hung
ANSWER_S = 8.0
BACKOFF = (1, 3, 8, 20, 60)
NO_WEBVIEW2 = 2
BROKEN = ("Unknown", "ConnectionAborted", "ConnectionReset", "UnexpectedError")   # its own trouble, not the internet's


def _program() -> list[str] | None:
    from . import window
    return [str(window.EXE)] if window.available() else None


class Player:
    def __init__(self, folder: Path, on_state=None, on_change=None, program=None):
        self._profile = folder / "ytmusic"
        self.on_state = on_state or (lambda s: None)
        self.on_change = on_change or (lambda: None)
        self.on_ready = lambda: None
        self._program = program or _program
        self.status = "off"                   # off | starting | ready | failed
        self.error = ""
        self.home = ""                        # the channel the bot listens on; "" = Windows' default
        self.chosen = ""                      # another device, picked in the Mixer
        self.restarts = 0
        self._proc: subprocess.Popen | None = None
        self._browser = 0
        self._pids: tuple[float, frozenset] = (0.0, frozenset())
        self._ids = itertools.count(1)
        self._waiting: dict[int, list] = {}   # id -> [event, answer]
        self._write = threading.Lock()
        self._heard = 0.0
        self._broken = 0                      # loads in a row that ended in BROKEN
        self._latest: dict | None = None
        self._news = threading.Event()
        self._on = False
        self._stop = threading.Event()
        self._kick = threading.Event()
        self._thread: threading.Thread | None = None

    # ------------------------------------------------------------ running it

    def start(self) -> None:
        self._on = True
        self._kick.set()
        if self._thread is None or not self._thread.is_alive():
            self._stop.clear()
            self._thread = threading.Thread(target=self._keep, name="player", daemon=True)
            self._thread.start()
            threading.Thread(target=self._pass_on, args=(self._thread,), name="player-news", daemon=True).start()

    def _pass_on(self, alive: threading.Thread) -> None:
        """Not on the thread that reads: whoever gets the news may answer with an
        order, and that thread has to be free to read the reply."""
        while alive.is_alive():
            if not self._news.wait(1.0):
                continue
            self._news.clear()
            st, self._latest = self._latest, None
            if st is not None:
                try:
                    self.on_state(st)
                except Exception:
                    log.exception("player news")

    def stop(self) -> None:
        """For good, or until start(): signing out has to delete the profile."""
        self._on = False
        self._stop.set()
        self._kick.set()
        self._end()
        t = self._thread
        if t is not None and t is not threading.current_thread():
            t.join(8)
        self._thread = None
        self._set("off")

    def _set(self, status: str, error: str = "") -> None:
        if (status, error) != (self.status, self.error):
            self.status, self.error = status, error
            self.on_change()

    def _keep(self) -> None:
        falls = 0
        while self._on and not self._stop.is_set():
            t0 = time.monotonic()
            code = self._run_once()
            if not self._on or self._stop.is_set():
                break
            if code == NO_WEBVIEW2:
                self._set("failed", "Windows' WebView2 is missing or broken, so Hellrider cannot play YouTube Music itself. "
                                    "Settings > Music can switch back to YouTube Music Desktop.")
                falls = len(BACKOFF)
            falls = 0 if time.monotonic() - t0 > 300 else falls + 1
            pause = BACKOFF[min(falls, len(BACKOFF)) - 1] if falls else BACKOFF[0]
            self.restarts += 1
            log.warning("the player ended (%s) - again in %d s", code, pause)
            if self.status != "failed":
                self._set("starting", "" if falls < 3 else "The YouTube Music player keeps stopping. Hellrider keeps trying.")
            self._kick.clear()
            self._kick.wait(pause)

    def _run_once(self) -> int | None:
        exe = self._program()
        if exe is None:
            return NO_WEBVIEW2
        if self.status != "failed":
            self._set("starting", self.error)
        cmd = [*exe, "--player", "--data", str(self._profile), "--script", str(SCRIPT),
               "--log", str(paths.LOGS / "window.log")]
        if os.environ.get("HELLRIDER_PLAYER_DEBUG"):
            cmd += ["--debug-port", os.environ["HELLRIDER_PLAYER_DEBUG"]]
        if os.environ.get("HELLRIDER_PLAYER_SITE"):          # tests: a folder instead of the real site
            cmd += ["--simulate", os.environ["HELLRIDER_PLAYER_SITE"]]
        try:
            p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8", errors="replace",
                                 close_fds=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as e:
            log.warning("the player could not start: %s", e)
            return None
        self._proc, self._heard, self._browser, self._broken = p, time.monotonic(), 0, 0
        threading.Thread(target=self._watch, args=(p,), name="player-watch", daemon=True).start()
        try:
            for line in p.stdout:
                self._hear(line.rstrip("\n"))
        except (OSError, ValueError):
            pass
        code = p.wait()
        self._proc = None
        for w in list(self._waiting.values()):
            w[0].set()
        return code

    def _watch(self, p: subprocess.Popen) -> None:
        """A page that hangs says nothing; end it, and _keep starts another."""
        t0 = time.monotonic()
        reloaded = False
        while p.poll() is None and not self._stop.wait(2.0):
            now = time.monotonic()
            quiet = now - self._heard
            if self.status != "ready" and now - t0 > READY_S and not reloaded:
                reloaded = True
                log.warning("YouTube Music has not loaded after %d s - reloading", READY_S)
                self._line("reload")
                self._set(self.status, "YouTube Music does not load. Is the internet working?")
            elif self.status != "ready" and (now - t0 > 2 * READY_S or self._broken >= 3):
                log.warning("still no YouTube Music - a fresh player")
                self._kill(p)
                return
            elif self.status == "ready" and quiet > SILENT_S:
                log.warning("the player has been silent for %d s - starting it again", quiet)
                self._kill(p)
                return

    @staticmethod
    def _kill(p: subprocess.Popen) -> None:
        try:
            p.kill()
        except OSError:
            pass

    def _end(self) -> None:
        p = self._proc
        if p is None or p.poll() is not None:
            return
        self._line("quit")
        try:
            p.wait(4)
        except subprocess.TimeoutExpired:
            self._kill(p)

    # ------------------------------------------------------------ talking

    def _line(self, text: str) -> bool:
        p = self._proc
        if p is None or p.stdin is None:
            return False
        with self._write:
            try:
                p.stdin.write(text + "\n")
                p.stdin.flush()
                return True
            except (OSError, ValueError):
                return False

    def _hear(self, line: str) -> None:
        self._heard = time.monotonic()
        what, _, rest = line.partition(" ")
        if what == "page":
            try:
                m = json.loads(rest)
            except ValueError:
                return
            if "state" in m:
                self._latest = m["state"]
                self._news.set()
            elif "reply" in m:
                w = self._waiting.get(m["reply"])
                if w:
                    w[1] = m
                    w[0].set()
            elif m.get("ready"):
                log.info("YouTube Music is ready")
                self._broken = 0
                told = self.output                  # before anybody hears "ready" and plays:
                if told:                            # a sound that has started stays where it is
                    self._post(0, "output", told)
                self._set("ready")
                if self.output != told:             # changed this very moment
                    self._post(0, "output", self.output)
                self.on_ready()
            elif "hello" in m and self.status == "ready":
                self._set("starting")               # the page is loading anew
        elif what == "browser" and rest.isdigit():
            self._browser = int(rest)
            self._pids = (0.0, frozenset())
        elif what in ("failed", "crashed"):
            log.warning("player: %s", line)
            if what == "crashed":
                self._set("starting")
            elif self.status != "ready":
                self._broken = self._broken + 1 if rest in BROKEN else 0
                self._set("starting", "YouTube Music does not load. Is the internet working?")

    def _post(self, number: int, cmd: str, data=None) -> bool:
        return self._line("page " + json.dumps({"id": number, "cmd": cmd, "data": data}))

    def ask(self, cmd: str, data=None, timeout: float = ANSWER_S):
        """-> what the page answered. Raises RuntimeError with a sentence for the user."""
        if self.status != "ready":
            raise RuntimeError(self.error or "YouTube Music is still starting")
        n = next(self._ids)
        w = self._waiting[n] = [threading.Event(), None]
        try:
            if not self._post(n, cmd, data) or not w[0].wait(timeout) or w[1] is None:
                raise RuntimeError("YouTube Music did not answer")
            if not w[1].get("ok"):
                raise RuntimeError(w[1].get("error") or "YouTube Music refused")
            return w[1].get("value")
        finally:
            self._waiting.pop(n, None)

    @property
    def output(self) -> str:
        """The name (or its beginning) of the device the page is told to play on."""
        return self.chosen or self.home

    def set_home(self, name: str) -> None:
        self._set_output(name or "", self.chosen)

    def choose(self, name: str) -> None:
        self._set_output(self.home, name or "")

    def _set_output(self, home: str, chosen: str) -> None:
        before = self.output
        self.home, self.chosen = home, chosen
        if self.output != before:
            log.info("plays on: %s", self.output or "Windows' default device")
            if self.status == "ready":
                self._post(0, "output", self.output)

    def show(self) -> None:
        self._line("show")

    def reload(self) -> None:
        self._line("reload")

    def restart(self) -> None:
        self.stop()
        self.start()

    def check(self) -> dict:
        """What works and what does not, for Settings > Music."""
        out = {"status": self.status, "error": self.error, "output": self.output, "restarts": self.restarts, "parts": {}}
        if self.status == "ready":
            try:
                out["parts"] = self.ask("check", timeout=15.0) or {}
            except RuntimeError as e:
                out["error"] = str(e)
        log.info("check: %s", out)
        return out

    def pids(self, now: bool = False) -> frozenset:
        """The processes its sound can come from: the browser part and all it
        started. Looked up again now and then, as they come and go."""
        if not self._browser:
            return frozenset()
        at, known = self._pids
        if now or time.monotonic() - at > 3.0:
            import psutil
            try:
                b = psutil.Process(self._browser)
                known = frozenset([b.pid, *(c.pid for c in b.children(recursive=True))])
            except psutil.Error:
                known = frozenset()
            self._pids = (time.monotonic(), known)
        return known


class HostedMusic(ytmusic.YTMusic):
    """ytmusic.YTMusic, played by Hellrider itself."""
    source = "builtin"

    def __init__(self, player: Player, on_change=None, resume_file: str | None = None):
        self.player = player
        self.signed_in = False
        self.output = {"wanted": "", "state": "default", "error": ""}
        self.refused = ""                      # why YouTube will not play this song
        super().__init__("builtin", lambda t: None, on_change, resume_file)
        self.connected = False
        player.on_state = self._news
        player.on_change = self._moved
        self.playlists_at = time.time()

    def _begin(self) -> None:
        """No polling and no live connection: the page tells."""

    def _news(self, st: dict) -> None:
        self.signed_in = bool(st.get("signedIn"))
        self.output = st.get("output") or self.output
        self.refused = str(st.get("trouble") or "")
        self.connected = self.player.status == "ready"
        self._apply(st)
        self._touch()

    def _moved(self) -> None:
        self.connected = self.player.status == "ready"
        self.error = "" if self.connected else self.player.error
        if not self.connected:
            with self.lock:
                self.state = {}
        self._touch()
        self._on_change()

    def _more_key(self) -> tuple:
        return (self.player.status, self.signed_in, self.output.get("state"), self.output.get("wanted"), self.refused)

    def _send(self, command: str, data=None) -> str | None:
        try:
            self.player.ask(command, data)
            return None
        except RuntimeError as e:
            return str(e)

    def _player_now(self, since: float = 0.0) -> dict | None:
        with self.lock:
            pl = dict(self.state.get("player") or {}) if self._state_at > since else None
        if pl and pl.get("adPlaying"):
            pl["trackState"] = 1                  # an advert first: the play did take
        return pl

    def _refresh_playlists(self) -> None:
        self.playlists_at = time.time()           # they come from the library (ytlibrary)

    def pair(self) -> dict:
        return self.pairing

    def forget(self) -> None:
        pass

    def stop(self) -> None:
        super().stop()
        self.player.stop()

    def snapshot(self) -> dict:
        s = super().snapshot()
        if self.signed_in and not any(p["id"] == "LM" for p in s["playlists"]):
            s["playlists"].insert(0, {"id": "LM", "title": "Liked music", "thumb": None})
        s.update(signed_in=self.signed_in, status=self.player.status, output=self.output, refused=self.refused)
        return s


class PageAccount:
    """Likes and playlists. With the player's own sign-in when there is one: no
    Google Cloud project needed. Otherwise with the user's Google account
    (ytaccount.Account), whose words these are, and which does the rest."""

    def __init__(self, music: HostedMusic, google):
        self.music, self.google = music, google

    def __getattr__(self, name):                    # configure, start, finish, sign_out
        return getattr(self.google, name)

    @property
    def _page(self) -> bool:
        return self.music.signed_in and self.music.connected

    def snapshot(self) -> dict:
        s = self.google.snapshot()
        return {**s, "connected": True, "error": "", "by": "page"} if self._page else s

    def _ask(self, cmd: str, data):
        return self.music.player.ask(cmd, data, timeout=20.0) or {}

    def rate(self, video_id: str, like: bool) -> None:
        if not self._page:
            return self.google.rate(video_id, like)
        self._ask("rate", {"videoId": video_id, "like": bool(like)})

    def liked(self, ids: list[str]) -> dict[str, bool]:
        if not self._page:
            return self.google.liked(ids)
        out = {}
        for i in range(0, len(ids), 50):
            out.update({k: bool(v) for k, v in self._ask("liked", {"ids": ids[i:i + 50]}).items()})
        return out

    def add(self, playlist_id: str, video_id: str) -> None:
        if not self._page:
            return self.google.add(playlist_id, video_id)
        self._ask("playlistAdd", {"playlistId": playlist_id, "videoId": video_id})

    def create(self, title: str) -> str:
        if not self._page:
            return self.google.create(title)
        pid = self._ask("playlistCreate", {"title": title}).get("id")
        if not pid:
            raise RuntimeError("YouTube Music did not make the playlist")
        return pid

    def tracks(self, playlist_id: str, limit: int = 200) -> list[dict]:
        if not self._page:
            return self.google.tracks(playlist_id, limit)
        return self._ask("tracks", {"playlistId": playlist_id, "limit": limit}).get("tracks") or []
