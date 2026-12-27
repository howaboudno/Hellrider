"""Hellrider's own YouTube Music player.

music.youtube.com runs in a window nobody sees (app/shell: HellriderWindow.exe
--player), signed in with the same browser profile as the library
(app/ytlibrary.py), and app/shell/player.js works its buttons. So there is no
second program to install, pair or keep alive, and no limit of one look per
five seconds.

`Player` owns that program: starts it, starts it again when it falls over,
passes orders and news. `HostedMusic` is that player to the rest of Hellrider (ytmusic.YTMusic has the
part that does not care who plays).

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
ASTRAY_S = 2.5                        # heard on the wrong device for so long = it did not move
SILENT_S = 25.0                       # it reports every 5 s at least; this long without = hung
ANSWER_S = 8.0
BACKOFF = (1, 3, 8, 20, 60)
NO_WEBVIEW2 = 2
PATIENT = ("play", "playPause", "changeVideo")     # worth waiting for while the player starts...
MUTE = {"mute": True, "unmute": False, "toggleMute": None}
LEVEL = ("setVolume", "volumeUp", "volumeDown", *MUTE)   # the user's own level, not the page's (app/ownlevel.py)
PATIENCE_S = 15.0                                  # ...this long
STALL_S = 15.0                        # "playing" with the clock standing still for so long = stuck
AWAY_S = 45.0                         # after this long away, the music is not picked up by itself any more
BROKEN = ("Unknown", "ConnectionAborted", "ConnectionReset", "UnexpectedError")   # its own trouble, not the internet's


def _program() -> list[str] | None:
    from . import window
    return [str(window.EXE), "--name", paths.name()] if window.available() else None


class Player:
    def __init__(self, folder: Path, on_state=None, on_change=None, program=None):
        self._profile = folder / "ytmusic"
        self.on_state = on_state or (lambda s: None)
        self.on_change = on_change or (lambda: None)
        self.on_ready = lambda: None
        self.eq: dict | None = None           # the EQ, as set_eq was told
        self.on_browser = lambda: None        # its processes are new: the music tap has to follow
        self.on_misplaced = lambda: None      # it is heard on another device than it was told
        self.missing = False                  # its device is not on this PC: Windows' default has it
        self.heard_on = ""                    # the wrong device, when a fresh player did not help
        self._astray = 0.0                    # since when
        self._moved_for = ""                  # the output a fresh player was started for
        self._program = program or _program
        self.status = "off"                   # off | starting | ready | failed
        self.error = ""
        self.home = ""                        # the device it plays on; "" = Windows' default
        self.level = 1.0                      # how loud the page plays, 0-1 (app/ownlevel.py)
        self.chosen = ""                      # another device, picked in the Mixer
        self.restarts = 0
        self._meant = False                   # the program is ended on purpose
        self._proc: subprocess.Popen | None = None
        self._browser = 0
        self._audio = 0                       # the browser's process for sound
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
            self._let_go()
            if not self._on or self._stop.is_set():
                break
            if code == NO_WEBVIEW2:
                self._set("failed", "Windows' WebView2 is missing or broken, so Hellrider cannot play YouTube Music itself. "
                                    "Settings > Music has a button to start it again.")
                falls = len(BACKOFF)
            if self._meant:                       # for another device: no fall, so no waiting longer each time
                self._meant, pause = False, 0
            else:
                falls = 0 if time.monotonic() - t0 > 300 else falls + 1
                pause = BACKOFF[min(falls, len(BACKOFF)) - 1] if falls else BACKOFF[0]
            self.restarts += 1
            log.warning("the player ended (%s) - again in %d s", code, pause)
            if self.status != "failed":
                self._set("starting", "" if falls < 3 else "The YouTube Music player keeps stopping. Hellrider keeps trying.")
            self._kick.clear()
            self._kick.wait(pause)

    def _let_go(self) -> None:
        """The window program died, but its browser takes a moment to notice. A
        new one would join that browser and go down with it."""
        old, self._browser, self._audio = self._browser, 0, 0
        if not old:
            return
        import psutil
        try:
            psutil.Process(old).wait(5)
        except psutil.TimeoutExpired:
            log.info("the browser part stays (the library uses it too)")
        except psutil.Error:
            pass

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
        self._proc, self._heard, self._browser, self._audio, self._broken = p, time.monotonic(), 0, 0, 0
        threading.Thread(target=self._watch, args=(p,), name="player-watch", daemon=True).start()
        try:
            for line in p.stdout:
                self._hear(line.rstrip("\n"))
        except (OSError, ValueError):
            pass
        code = p.wait()
        self._proc = None
        if self._on and self.status == "ready":
            self._set("starting")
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
                self._post(0, "level", self.level)
                if self.eq and any(self.eq["gains"]):
                    self._post(0, "eq", self.eq)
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
            self.on_browser()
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

    def set_level(self, level: float) -> None:
        self.level = float(level)
        if self.status == "ready":
            self._post(0, "level", self.level)

    def set_eq(self, order: dict) -> None:
        """{"gains": dB per band, "pre": what to multiply by first} (engine/eq.py)."""
        self.eq = order
        if self.status == "ready":
            self._post(0, "eq", order)

    def set_home(self, name: str) -> None:
        self._set_output(name or "", self.chosen)

    def choose(self, name: str) -> None:
        self._set_output(self.home, name or "")

    def _set_output(self, home: str, chosen: str) -> None:
        before = self.output
        self.home, self.chosen = home, chosen
        if self.output != before:
            self.heard_on, self._astray, self._moved_for = "", 0.0, ""
            log.info("plays on: %s", self.output or "Windows' default device")
            if self.status == "ready":
                self._post(0, "output", self.output)

    def wait_ready(self, seconds: float) -> bool:
        end = time.monotonic() + seconds
        while self.status == "starting" and time.monotonic() < end and not self._stop.wait(0.05):
            pass
        return self.status == "ready"

    def kick(self) -> None:
        """End the program; _keep starts a fresh one."""
        p = self._proc
        if p is not None:
            self._kill(p)

    def show(self) -> None:
        self._line("show")

    def reload(self) -> None:
        self._line("reload")

    def heard(self, device: str) -> None:
        """The mixer, about twice a second while it sounds: where Windows really
        plays it. The page can believe it changed device while the sound
        stayed, and loading the page anew does not help then (measured); a
        fresh player starts on the right one."""
        want = self.output.lower()
        if not want or want in device.lower() or self.missing:
            self._astray = 0.0
            if self.heard_on:
                self.heard_on = ""
                self.on_change()
            return
        now = time.monotonic()
        self._astray = self._astray or now
        if now - self._astray < ASTRAY_S or self.status != "ready":
            return
        self._astray = now
        if self._moved_for != self.output:
            self._moved_for = self.output
            log.warning("told to play on %s, heard on %s - a fresh player", self.output, device)
            self.on_misplaced()
            self._meant = True
            self.kick()
        elif self.heard_on != device:
            log.warning("still heard on %s instead of %s", device, self.output)
            self.heard_on = device
            self.on_change()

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

    @property
    def process(self) -> int:
        """The process its sound comes from; 0 = the player is not there. The browser
        part has one of its own for sound. It counts from the moment it exists: a
        recording takes along only what was started before it (measured)."""
        self.pids()
        return self._audio or self._browser

    def pids(self, now: bool = False) -> frozenset:
        """The processes its sound can come from: the browser part and all it
        started. Looked up again now and then, as they come and go."""
        if not self._browser:
            return frozenset()
        at, known = self._pids
        if now or time.monotonic() - at > (3.0 if self._audio else 0.5):
            import psutil
            try:
                b = psutil.Process(self._browser)
                parts = b.children(recursive=True)
                known = frozenset([b.pid, *(c.pid for c in parts)])
                if self._audio not in known:
                    self._audio = next((c.pid for c in parts if self._makes_sound(c)), 0)
            except psutil.Error:
                known, self._audio = frozenset(), 0
            self._pids = (time.monotonic(), known)
        return known

    @staticmethod
    def _makes_sound(p) -> bool:
        import psutil
        try:
            return any("audio.mojom.AudioService" in a for a in p.cmdline())
        except psutil.Error:
            return False


class HostedMusic(ytmusic.YTMusic):
    """ytmusic.YTMusic, played by Hellrider itself."""
    source = "builtin"

    def __init__(self, player: Player, on_change=None, resume_file: str | None = None):
        self.player = player
        self.on_eq = lambda said: None        # what the page's EQ does now, for the bot's copy (engine/eq.py)
        self.own = None                        # ownlevel.OwnLevel: how loud the user hears it (main sets it)
        self.signed_in = False
        self.output = {"wanted": "", "state": "default", "error": ""}
        self._lost: dict | None = None         # what played when the player fell over
        self._lost_at = 0.0
        self.notice = ""                       # said in the player strip
        self._why = ""                         # it goes away on purpose: what to say instead of "stopped"
        self.refused = ""                      # why YouTube will not play this song
        super().__init__(on_change, resume_file)
        self.connected = False
        player.on_state = self._news
        player.on_change = self._moved
        player.on_misplaced = lambda: setattr(self, "_why", "Moving the music to the other device…")
        self.playlists_at = time.time()

    def _begin(self) -> None:
        """No polling and no live connection: the page tells. Only an eye on
        music that says it plays and does not."""
        threading.Thread(target=self._mind, name="player-mind", daemon=True).start()

    # ------------------------------------------------------------ falling over and getting up

    def _keep_place(self) -> None:
        """The player went away: remember the song, the place in it, and whether it played."""
        with self.lock:
            st, at = self.state, self._state_at
        pl, vid = st.get("player") or {}, (st.get("video") or {}).get("id")
        if not vid:
            return
        playing = pl.get("trackState") in (1, 2)
        gone = min(5.0, time.monotonic() - at) if pl.get("trackState") == 1 else 0.0
        self._lost = {"videoId": vid, "playlistId": st.get("playlistId"), "playing": playing,
                      "at": 0.0 if pl.get("adPlaying") else float(pl.get("videoProgress") or 0) + gone}
        self._lost_at = time.monotonic()

    def _pick_up(self) -> None:
        """The player is back: play on where it was."""
        lost, self._lost = self._lost, None
        if not lost or not lost["playing"] or time.monotonic() - self._lost_at > AWAY_S:
            self._say("")
            return
        with self.lock:
            generation = self._generation
        log.info("playing on: %s at %.0f s", lost["videoId"], lost["at"])
        data = {"videoId": lost["videoId"]}
        if lost["playlistId"]:
            data["playlistId"] = lost["playlistId"]
        if self.player_order("changeVideo", data) is None and lost["at"] > 3:
            end = time.monotonic() + 15
            while time.monotonic() < end and not self._moot(generation):
                pl = self._player_now() or {}
                if pl.get("trackState") == 1 and not pl.get("adPlaying") and self.current().get("id") == lost["videoId"]:
                    self.player_order("seekTo", int(lost["at"]))
                    break
                self._stop.wait(0.2)
        self._say("")

    def _say(self, notice: str) -> None:
        if notice != self.notice:
            self.notice = notice
            self._touch()
            self._on_change()

    def _mind(self) -> None:
        """Music that says it plays while its clock stands still: a push first,
        a fresh player next, and then a word about it."""
        since, last, tries, stuck = time.monotonic(), (None, 0), 0, None
        while not self._stop.wait(min(1.0, STALL_S / 5)):
            with self.lock:
                pl = self.state.get("player") or {}
                here = ((self.state.get("video") or {}).get("id"), int(pl.get("videoProgress") or 0))
            if not self.connected or pl.get("trackState") not in (1, 2) or pl.get("adPlaying") or here != last:
                moves = here[0] == last[0] and here[1] > last[1]
                if tries and here[0] and (moves or here[0] != stuck):
                    tries = 0
                    self._say("")
                since, last = time.monotonic(), here
                continue
            if time.monotonic() - since < STALL_S:
                continue
            since, tries, stuck = time.monotonic(), tries + 1, here[0]
            log.warning("the music stands still at %s s of %s (try %d)", here[1], here[0], tries)
            if tries == 2:
                self._say("The music got stuck. Starting the player again…")
                self.player.kick()
            else:
                if tries > 2:
                    self._say("This song does not load. Is the internet working?")
                with self.lock:
                    generation = self._generation
                self.player_order("pause")
                self._stop.wait(0.3)
                if not self._moot(generation):
                    self.player_order("play")

    def _news(self, st: dict) -> None:
        self.signed_in = bool(st.get("signedIn"))
        self.output = st.get("output") or self.output
        self.player.missing = self.output.get("state") == "missing"
        if self.own is not None:
            self.own.keep()
        self.on_eq(st.get("eq"))
        self.refused = str(st.get("trouble") or "")
        self.connected = self.player.status == "ready"
        self._apply(st)
        self._touch()

    def _moved(self) -> None:
        was, self.connected = self.connected, self.player.status == "ready"
        self.error = "" if self.connected else self.player.error
        if not self.connected:
            if was and self.player.status == "starting":
                self._keep_place()
                if self._lost and self._lost["playing"]:
                    self._say(self._why or "The player stopped. Starting it again…")
                self._why = ""
            with self.lock:                           # the song stays in the strip meanwhile
                self.state = {**self.state, "player": {**(self.state.get("player") or {}), "trackState": 0}} if self._lost else {}
        elif not was:
            threading.Thread(target=self._pick_up, name="player-pick-up", daemon=True).start()
        self._touch()
        self._on_change()

    def _more_key(self) -> tuple:
        own = self.own.get() if self.own else {}
        return (*own.values(), self.player.status, self.signed_in, self.output.get("state"), self.output.get("wanted"), self.player.heard_on, self.notice, self.refused)

    def command(self, command: str, data=None) -> str | None:
        """An order from the user. A play while the player still starts (a deck
        key right after the PC did) waits for it instead of failing."""
        if self.own is not None and command in LEVEL:
            now = self.own.get()["volume"]
            err = (self.own.set({"setVolume": data, "volumeUp": now + 10, "volumeDown": now - 10}[command]) if command not in MUTE
                   else self.own.mute(MUTE[command]))
            self._touch()
            return err
        lost = self._lost
        if lost and self.player.status == "starting" and command in ("play", "playPause"):
            lost["playing"], self._lost_at = True, time.monotonic()     # once it is back
            return None
        if self.player.status == "starting" and command in PATIENT:
            self._lost = None                         # this is what they want now
            self.player.wait_ready(PATIENCE_S)
        elif command == "pause" and self._lost:
            self._lost = None                         # and this: not picking it up again
            return None
        return super().command(command, data)

    def _send(self, command: str, data=None) -> str | None:
        return self.player_order(command, data)

    def player_order(self, command: str, data=None) -> str | None:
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

    def stop(self) -> None:
        super().stop()
        self.player.stop()

    def snapshot(self) -> dict:
        s = super().snapshot()
        if self._lost and self.player.status == "starting" and time.monotonic() - self._lost_at < AWAY_S:
            s["connected"], s["error"] = True, ""     # a hiccup: the notice says so
        if self.signed_in and not any(p["id"] == "LM" for p in s["playlists"]):
            s["playlists"].insert(0, {"id": "LM", "title": "Liked music", "thumb": None})
        if self.player.heard_on:
            s_out = {"wanted": self.player.output, "state": "error", "error": f"it comes out of {self.player.heard_on}"}
        else:
            s_out = self.output
        if self.own is not None:
            own = self.own.get()
            s["player"].update(volume=own["volume"], muted=own["muted"], on=own["on"], fader=own["fader"])
        s.update(signed_in=self.signed_in, status=self.player.status, output=s_out, notice=self.notice, refused=self.refused)
        return s


class PageAccount:
    """Likes and playlists, with the sign-in of the player's own window: the
    page does it, and Hellrider holds no password and no key of Google's."""

    def __init__(self, music: HostedMusic):
        self.music = music

    def snapshot(self) -> dict:
        return {"connected": bool(self.music.signed_in and self.music.connected)}

    def _ask(self, cmd: str, data):
        if not self.snapshot()["connected"]:
            raise RuntimeError("Sign in to YouTube Music first (Settings > Music)")
        return self.music.player.ask(cmd, data, timeout=20.0) or {}

    def rate(self, video_id: str, like: bool) -> None:
        self._ask("rate", {"videoId": video_id, "like": bool(like)})

    def liked(self, ids: list[str]) -> dict[str, bool]:
        out = {}
        for i in range(0, len(ids), 50):
            out.update({k: bool(v) for k, v in self._ask("liked", {"ids": ids[i:i + 50]}).items()})
        return out

    def add(self, playlist_id: str, video_id: str) -> None:
        self._ask("playlistAdd", {"playlistId": playlist_id, "videoId": video_id})

    def create(self, title: str) -> str:
        pid = self._ask("playlistCreate", {"title": title}).get("id")
        if not pid:
            raise RuntimeError("YouTube Music did not make the playlist")
        return pid

    def save_queue(self, title: str) -> dict:
        """-> {"id", "songs": how many}"""
        return self._ask("queueSave", {"title": title})

    def tracks(self, playlist_id: str, limit: int = 200) -> list[dict]:
        return self._ask("tracks", {"playlistId": playlist_id, "limit": limit}).get("tracks") or []
