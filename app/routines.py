"""Session routines: "Start D&D session" / "End D&D session".

A routine is plain text, one action per line, edited in the Session tab: as boxes
(static/session.js, which reads and writes these lines) or as the text itself.
Comments start with #.

    bot join                # switches the bot on if needed, then joins the channel YOU
                            # are in (Settings -> Music -> tap your name), else its home channel
    bot leave               # leaves and stays out (no auto-rejoin) - the bot stays online
    bot on | bot off        # power: on = start and wait until online; off = leave + stop
                            # (both are remembered in settings, like the Bot tab switch)
    music search "dnd ambience tavern"   # play the first result
    music playlist "Tavern ambience"     # one of your library playlists
    music play | pause | stop | next | previous | volume 40
    voice "Zariel" | voice dry
    scene "Throne room"
    sound "Door opening"
    preview on | off
    morph on | off
    goxlr profile "My profile"           # loads a Utility profile
    open https://...                     # a web address
    open "Obsidian"                      # a program you approved (Session tab > Programs)
    close urls                           # closes the browser window(s) this routine opened
    close "obsidian"                     # closes windows of that program (WM_CLOSE, then kill after 8 s)
    hue scene "Living room" "Relax"      # a scene from the Hue app (hue.py)
    hue room "Living room" on            # on | off | brightness 40 | color ff8800
    hue lamp "Desk" off                  # the same for one lamp, and `hue all off` for every one
    hue back                             # every lamp as it was before a routine changed it
    wait 2                               # seconds
    say "Toast text"

Every step reports ok / failed with a reason; a failed step never stops
the routine (the point is to get to the table).

A routine cannot run a command, open a file or start a program that is not on the
list the user approved (programs.py): whoever got hold of the text could otherwise
do anything on this PC.
"""

import logging
import os
import re
import subprocess
import threading
import time

from . import paths, storage
from .winutil import BROWSER_EXES, close_hwnd, default_browser, pids_named, top_windows_of

log = logging.getLogger("routines")

DEFAULT_START = """# Start D&D session
bot join
music search "dnd ambience tavern"
voice dry
preview off
# your own pages, for example:
# open https://www.dndbeyond.com/my-campaigns
"""
DEFAULT_END = """# End D&D session
bot off
music stop
voice dry
preview off
close urls
"""
# the v2.0 default ended with "bot leave", which kept the bot online (and,
# with a home channel, rejoining); a stored copy of exactly that text is
# upgraded to the new default once
_END_V20 = DEFAULT_END.replace("bot off", "bot leave") + 'close "obsidian"\n'

# (what the Session tab's picker inserts, what the Actions panel says about it) - one
# valid line each, so an inserted template runs as it is
ACTIONS = [
    ("bot join", "Switch the bot on if needed and join the channel you are in (or its home)"),
    ("bot leave", "Bot leaves the channel and stays out (still online)"),
    ("bot on", "Switch the bot on and wait until it is online"),
    ("bot off", "Bot leaves and switches off"),
    ('music search "dnd ambience tavern"', "Play the first search result for the words"),
    ('music playlist "Tavern ambience"', "Play one of your playlists (name, or part of it)"),
    ("music play", "also: music pause · music stop · music next · music previous"),
    ("music volume 40", "YouTube Music volume 0-100 (what you hear)"),
    ('voice "Zariel"', "Switch voice (name, id, or part of the name)"),
    ("voice dry", "Back to your own voice"),
    ('scene "Throne room"', "Fire a scene"),
    ('sound "Door opening"', "Play a sound"),
    ("preview off", "PREVIEW off (or: preview on)"),
    ("morph off", "MORPH off (or: morph on)"),
    ('goxlr profile "My profile"', "Load a GoXLR Utility profile"),
    ("open https://www.dndbeyond.com/", "Open a URL (the first one gets a new browser window, the rest become its tabs)"),
    ('open "Obsidian"', "Open a program you approved in the Programs list (its name there)"),
    ("close urls", "Close the browser window(s) this routine opened"),
    ('close "obsidian"', "Close a program's windows (kill after 8 s)"),
    ('hue scene "Living room" "Relax"', "Start a Philips Hue scene in a room (its names in the Hue app)"),
    ('hue room "Living room" on', "also: off · brightness 40 · color ff8800"),
    ('hue lamp "Desk" off', "The same for one lamp; hue all off is every lamp"),
    ("hue back", "The lights as they were before a routine changed them"),
    ("wait 2", "Seconds"),
    ('say "Roll initiative"', "Show a toast on every screen"),
]


# a name in quotes, a word, or where a comment begins; static/session.js reads a line the same way
WORD = re.compile(r'''"([^"]*)"(?!\S)|'([^']*)'(?!\S)|(#).*|(\S+)''')


def words(line: str) -> list[str]:
    out = []
    for m in WORD.finditer(line):
        if m[3]:
            break
        out.append(next(x for x in (m[1], m[2], m[4]) if x is not None))
    return out


def numbered(text: str) -> list[tuple[int, list[str]]]:
    """The steps, each with the number of its line (from 0)."""
    return [(n, p) for n, p in enumerate(map(words, (text or "").splitlines())) if p]


def parse(text: str) -> list[list[str]]:
    return [p for _, p in numbered(text)]


WEB = ("http://", "https://")


OFF = "# no longer possible: "


def without_commands(text: str) -> tuple[str, int]:
    """`run` lines as comments: Hellrider runs no commands. -> the text, and how
    many. `open` lines stay, or come back where 4.4 to 4.12 switched them off:
    what they may open is decided when they run (programs.py)."""
    out, n = [], 0
    for line in text.splitlines():
        old = line.strip().removeprefix(OFF)
        if old != line.strip() and (parse(old) or [[""]])[0][0].lower() == "open":
            line = old
        elif (parse(line) or [[""]])[0][0].lower() == "run":
            line, n = OFF + line.strip(), n + 1
        out.append(line)
    return "\n".join(out) + ("\n" if text.endswith("\n") else ""), n


def _address(what: str) -> str | None:
    what = what.strip().strip('"')
    return what if what.lower().startswith(WEB) else None


class RoutineStore:
    def __init__(self):
        self.load()

    def load(self):
        """Lines from before 4.4 that run a command become comments."""
        d = storage.load_json(paths.DATA / "routines.json", {})
        self.start = d.get("start") if isinstance(d.get("start"), str) else DEFAULT_START
        self.end = d.get("end") if isinstance(d.get("end"), str) else DEFAULT_END
        if self.end == _END_V20:
            self.end = DEFAULT_END
            self.save()
        was = self.start, self.end
        (self.start, a), (self.end, b) = without_commands(self.start), without_commands(self.end)
        if a + b:
            log.info("%d routine lines that run commands are switched off", a + b)
        if was != (self.start, self.end):
            self.save()

    def save(self):
        storage.atomic_write_json(paths.DATA / "routines.json", {"start": self.start, "end": self.end})


class Runner:
    """Executes a routine on its own thread; `state` is polled by the UI."""

    def __init__(self, engine, ytm=None, bot=None, goxlr=None, search=None, programs=None, hue=None):
        self.engine = engine
        self.ytm = ytm
        self.bot = bot
        self.goxlr = goxlr
        self.search = search              # ytsearch.Search
        self.programs = programs          # programs.Programs: what `open "name"` may start
        self.hue = hue                    # hue.Hue: the lights
        self.opened_windows: list[int] = []   # browser HWNDs opened by `open <url>`
        self.state = {"running": False, "name": "", "steps": []}
        self.version = 0
        self._lock = threading.Lock()

    def snapshot(self) -> dict:
        """A copy for the state push (the runner thread appends while it is serialised)."""
        st = self.state
        return {"running": st["running"], "name": st["name"], "steps": [dict(x) for x in st["steps"]]}

    # ------------------------------------------------------------ run

    def run(self, name: str, text: str) -> bool:
        with self._lock:
            if self.state["running"]:
                return False
            self.state = {"running": True, "name": name, "steps": []}
            self.version += 1
        threading.Thread(target=self._run, args=(name, text), name=f"routine-{name}", daemon=True).start()
        return True

    def one(self, line: str) -> str:
        """Run a single action line and return what it did.

        The deck's bot key goes through here so that pressing it is exactly
        what a routine's `bot join` does - the power switch, the lock, the
        follow-me channel - instead of a second, subtly different path.
        Callers pass a line they built themselves; this is not a place to
        put text that arrived over the network.
        """
        return self._do(line.split()) or "OK"

    def _run(self, name, text):
        steps = numbered(text)
        log.info("routine %s: %d steps", name, len(steps))
        for n, parts in steps:
            entry = {"n": n, "line": " ".join(parts), "status": "running", "detail": ""}
            self.state["steps"].append(entry)
            self.version += 1
            self.engine._bump()
            try:
                detail = self._do(parts) or ""
                entry["status"], entry["detail"] = "ok", detail
            except Exception as e:
                entry["status"], entry["detail"] = "failed", str(e)
                log.warning("routine %s: %s -> %s", name, entry["line"], e)
            self.version += 1
            self.engine._bump()
        self.state["running"] = False
        self.version += 1
        self.engine._bump()
        self.engine._event("routine", name, f"{sum(1 for s in self.state['steps'] if s['status'] == 'ok')}/{len(steps)} ok")
        log.info("routine %s finished", name)

    # ------------------------------------------------------------ actions

    def _do(self, p: list[str]) -> str | None:
        cmd = p[0].lower()
        arg = p[1].lower() if len(p) > 1 else ""
        rest = " ".join(p[1:])
        e = self.engine

        if cmd == "wait":
            time.sleep(min(60.0, float(arg or 1)))
            return None
        if cmd == "say":
            e.notify({"type": "info", "message": rest})
            return None

        if cmd == "bot":
            if not self.bot:
                raise RuntimeError("the music bot is not available")
            if arg == "on":
                return self._bot_power(True)
            if arg == "off":
                return self._bot_power(False)
            if arg == "join":
                return self._bot_join_me()
            if arg == "leave":
                if self.bot.status not in ("online", "joined"):
                    return "bot is not online"
                self.bot.call(self.bot.leave(), timeout=15)
                return "left"
            raise RuntimeError("bot join | bot leave | bot on | bot off")

        if cmd == "music":
            if not self.ytm:
                raise RuntimeError("Hellrider does not play music here")
            if arg in ("play", "pause", "next", "previous"):
                err = self.ytm.command({"play": "play", "pause": "pause", "next": "next", "previous": "previous"}[arg])
            elif arg == "stop":
                err = self.ytm.command("pause")
            elif arg == "volume":
                err = self.ytm.command("setVolume", int(float(p[2])))
            elif arg == "playlist":
                title = " ".join(p[2:]).strip().lower()
                pl = next((x for x in self.ytm.snapshot()["playlists"] if (x.get("title") or "").lower() == title), None) \
                    or next((x for x in self.ytm.snapshot()["playlists"] if title in (x.get("title") or "").lower()), None)
                if not pl:
                    raise RuntimeError(f"no playlist called {title!r}")
                err = self.ytm.play(playlist_id=pl["id"])
            elif arg == "search":
                if not self.search:
                    raise RuntimeError("search is not available")
                q = " ".join(p[2:])
                hits = self.search.search(q, "songs", limit=3) or self.search.search(q, None, limit=5)
                hit = next((h for h in hits if h.get("videoId")), None)
                if not hit:
                    raise RuntimeError(f"nothing found for {q!r}")
                err = self.ytm.play(video_id=hit["videoId"])
                if not err:
                    return f"playing {hit.get('title')}"
            else:
                raise RuntimeError("music play|pause|stop|next|previous|volume N|playlist \"…\"|search \"…\"")
            if err:
                raise RuntimeError(err)
            return None

        if cmd == "voice":
            if arg in ("dry", "off", "none"):
                e.bypass()
                return "dry"
            pid = self._find_preset(rest)
            if not pid:
                raise RuntimeError(f"no voice called {rest!r}")
            e.activate_preset(pid)
            return pid
        if cmd == "scene":
            sc = next((s for s in e.scenes.listing() if s["name"].lower() == rest.lower()), None) \
                or next((s for s in e.scenes.listing() if rest.lower() in s["name"].lower()), None)
            if not sc:
                raise RuntimeError(f"no scene called {rest!r}")
            e.trigger_scene(sc["id"])
            return sc["name"]
        if cmd == "sound":
            m = next((x for x in e.library.listing() if x["name"].lower() == rest.lower()), None) \
                or next((x for x in e.library.listing() if rest.lower() in x["name"].lower()), None)
            if not m:
                raise RuntimeError(f"no sound called {rest!r}")
            e.play_sound(m["id"])
            return m["name"]
        if cmd == "preview":
            e.set_preview(arg == "on")
            return None
        if cmd == "morph":
            e.set_morph(arg == "on")
            return None

        if cmd == "goxlr":
            if arg == "profile" and self.goxlr:
                self.goxlr.load_profile(" ".join(p[2:]))
                return None
            raise RuntimeError('goxlr profile "…"')

        if cmd == "hue":
            if self.hue is None:
                raise RuntimeError("Hellrider controls no lights here")
            return self.hue.do(p[1:])

        if cmd == "open":
            return self._open(rest)
        if cmd == "close":
            if arg == "urls":
                return self._close_urls()
            return self._close_program(rest)
        if cmd == "run":
            raise RuntimeError("Hellrider runs no commands any more")
        raise RuntimeError(f"unknown action {cmd!r}")

    # ------------------------------------------------------------ helpers

    def _find_preset(self, name: str):
        name = name.lower().strip()
        lst = self.engine.presets.listing()
        hit = next((x for x in lst if x["name"].lower() == name or x["id"] == name), None) \
            or next((x for x in lst if name in x["name"].lower()), None)
        return hit["id"] if hit else None

    def _bot_power(self, on: bool) -> str:
        """Flip the bot's power switch (persisted, same as Settings -> Music)."""
        bot = self.bot
        if on:
            if not bot.cfg.get("token"):
                raise RuntimeError("the bot has no token yet (Settings -> Music)")
            was = bot.status
            self._save_bot_cfg({"enabled": True})
            bot.wait_online(30.0)
            return "already online" if was in ("online", "joined") else "online"
        if bot.status in ("online", "joined"):
            try:
                bot.call(bot.leave(), timeout=15)
            except Exception as e:
                log.warning("bot off: leave failed (%s) - stopping anyway", e)
        self._save_bot_cfg({"enabled": False})
        return "off"

    def _save_bot_cfg(self, fields: dict) -> None:
        self.engine.settings["discord"] = self.bot.configure(fields)
        storage.write_settings(paths.SETTINGS_JSON, self.engine.settings)
        self.engine._bump()

    def _bot_join_me(self) -> str:
        bot = self.bot
        if bot.status not in ("online", "joined"):
            self._bot_power(True)
        uid = bot.cfg.get("follow_user_id")
        target = None
        for g in bot.guilds:
            for ch in g["channels"]:
                if uid and any(m["id"] == uid for m in ch["members"]):
                    target = ch
                    break
            if target:
                break
        if target is None and bot.cfg.get("channel_id"):
            target = {"id": bot.cfg["channel_id"], "name": "home channel"}
        if target is None:
            raise RuntimeError("you are not in a voice channel (Settings -> Music -> tap your name) "
                               "and the bot has no home channel")
        err = bot.call(bot.join(target["id"]), timeout=45)
        if err:
            raise RuntimeError(err)
        return f"joined {target['name']}"

    def _open(self, what: str) -> str:
        url = _address(what)
        if url is None:
            if self.programs is None:
                raise RuntimeError("Hellrider opens web addresses only (https://…)")
            return self.programs.open(what)
        before = top_windows_of(BROWSER_EXES)
        browser = default_browser()
        if browser:
            # first URL of a routine opens a NEW window; the next ones land in it as tabs,
            # so `close urls` closes exactly what the routine opened
            args = browser if not self.opened_windows else browser[:1]
            subprocess.Popen(args + [url], close_fds=True,
                             creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
        else:
            os.startfile(url)
        if self.opened_windows:
            time.sleep(0.8)
            return "opened (tab)"
        # remember the browser window that appeared so `close urls` can shut it
        for _ in range(30):
            time.sleep(0.2)
            new = [h for h in top_windows_of(BROWSER_EXES) if h not in before]
            if new:
                self.opened_windows.extend(h for h in new if h not in self.opened_windows)
                break
        return "opened"

    def _close_urls(self) -> str:
        n = 0
        for h in list(self.opened_windows):
            if close_hwnd(h):
                n += 1
        self.opened_windows = []
        return f"closed {n} window(s)"

    def _close_program(self, name: str) -> str:
        name = name.strip().strip('"').lower()
        if not name.endswith(".exe"):
            name += ".exe"
        pids = pids_named(name)
        if not pids:
            return "not running"
        for h in top_windows_of((name,)):
            close_hwnd(h)
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline and pids_named(name):
            time.sleep(0.3)
        left = pids_named(name)
        if left:
            subprocess.run(["taskkill", "/F", "/IM", name], capture_output=True)
            return "killed"
        return "closed"
