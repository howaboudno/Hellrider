"""Global hotkeys: keys that work while a game or any other window has focus.

Windows' own RegisterHotKey. Hellrider tells Windows which combinations it
wants and hears of those and of nothing else: no other key you press passes
through it. A combination belongs to one program, so while it is on, the game
does not get it, and one that another program has taken is refused by Windows
(the row in Settings then says so).

A binding is {"combo": "<ctrl>+<alt>+1", "action": "music:next"}. Actions:

    music:toggle | next | previous | like | up | down | mute
    app:up | down | mute :<exe>      group:up | down | mute :<name>
    mic:mute
    preset:<id> | sound:<id> | scene:<id>
    bypass | stop-all | preview:on | preview:off | preview:toggle | morph:toggle
"""

import ctypes
import logging
import os
import queue
import threading
import time

log = logging.getLogger("hotkeys")

MODS = {"ctrl": 2, "alt": 1, "shift": 4, "win": 8}
SAME = {"control": "ctrl", "cmd": "win", "alt_gr": "alt"}
NO_REPEAT = 0x4000
STEP = 4                                  # % per press, and per repeat while the key is held
SETTLE_S = 1.0                            # how long our own target counts before the reading does

KEYS = {**{c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"},
        **{f"f{i}": 0x6F + i for i in range(1, 25)}, **{f"num_{i}": 0x60 + i for i in range(10)},
        "num_multiply": 0x6A, "num_add": 0x6B, "num_subtract": 0x6D, "num_decimal": 0x6E, "num_divide": 0x6F,
        "space": 0x20, "page_up": 0x21, "page_down": 0x22, "end": 0x23, "home": 0x24,
        "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "insert": 0x2D, "delete": 0x2E, "pause": 0x13,
        "media_volume_mute": 0xAD, "media_volume_down": 0xAE, "media_volume_up": 0xAF,
        "media_next": 0xB0, "media_previous": 0xB1, "media_stop": 0xB2, "media_play_pause": 0xB3,
        "equal": 0xBB, "comma": 0xBC, "minus": 0xBD, "period": 0xBE}
PLAIN = {"bypass", "stop-all", "preview:on", "preview:off", "preview:toggle", "morph:toggle", "mic:mute"}
MUSIC = {"toggle": "playPause", "next": "next", "previous": "previous", "like": "toggleLike"}


def parse(combo: str) -> tuple[str, int, int]:
    """-> the combination in one spelling, Windows' modifiers, Windows' key. Raises ValueError."""
    mods, key = set(), None
    for part in str(combo or "").lower().split("+"):
        part = part.strip().removeprefix("<").removesuffix(">")
        part = SAME.get(part, part)
        if part in MODS:
            mods.add(part)
        elif part in KEYS and key is None:
            key = part
        else:
            raise ValueError("choose a key" if not part else f"{combo} is not a key Hellrider can use")
    if key is None:
        raise ValueError("choose a key")
    alone = key.startswith("media_") or (key[0] == "f" and key[1:].isdigit())
    if not alone and not mods & {"ctrl", "alt", "win"}:
        raise ValueError("needs Ctrl, Alt or the Windows key with it, or you could not type that key any more")
    text = "+".join([*(f"<{m}>" for m in MODS if m in mods), key if len(key) == 1 else f"<{key}>"])
    return text, sum(MODS[m] for m in mods), KEYS[key]


def known(action: str) -> bool:
    a = str(action or "")
    if a in PLAIN:
        return True
    head, _, rest = a.partition(":")
    if head == "music":
        return rest in MUSIC or rest in ("up", "down", "mute")
    if head in ("app", "group"):
        how, _, what = rest.partition(":")
        return how in ("up", "down", "mute") and bool(what)
    return head in ("preset", "sound", "scene") and bool(rest)


def check(bindings) -> list[dict]:
    """The bindings in one spelling. Raises ValueError with what is wrong with them."""
    if not isinstance(bindings, list) or len(bindings) > 100:
        raise ValueError("that is not a list of hotkeys")
    out, seen = [], {}
    for n, b in enumerate(bindings, 1):
        b = b if isinstance(b, dict) else {}
        try:
            combo = parse(b.get("combo"))[0]
        except ValueError as e:
            raise ValueError(f"Hotkey {n}: {e}") from None
        if not known(b.get("action")):
            raise ValueError(f"Hotkey {n}: choose what it does")
        if combo in seen:
            raise ValueError(f"Hotkeys {seen[combo]} and {n} are the same key. Give one of them another")
        seen[combo] = n
        out.append({"combo": combo, "action": str(b["action"])})
    return out


class HotkeyManager:
    def __init__(self, engine, ytm=None, mixer=None, goxlr=None):
        self.engine, self.ytm, self.mixer, self.goxlr = engine, ytm, mixer, goxlr
        self.enabled = False
        self.rows: list[dict] = []             # the bindings, each with "error"
        self._targets: dict[str, tuple] = {}   # what a volume was last set to, and when
        self._keys = _Keys()
        self._todo: queue.SimpleQueue = queue.SimpleQueue()
        self._worker: threading.Thread | None = None
        self._resume: threading.Timer | None = None
        self._lock = threading.RLock()

    # ------------------------------------------------------------ what a key does

    def do(self, action: str) -> None:
        """Raises ValueError / RuntimeError with the reason."""
        e, (head, _, rest) = self.engine, action.partition(":")
        plain = {"bypass": e.bypass, "stop-all": e.stop_all_sounds, "preview:on": lambda: e.set_preview(True),
                 "preview:off": lambda: e.set_preview(False), "preview:toggle": lambda: e.set_preview(not e.preview_on),
                 "morph:toggle": lambda: e.set_morph(not e.morph_on), "mic:mute": self._mic}
        if action in plain:
            plain[action]()
        elif head == "music":
            self._music(rest)
        elif head in ("app", "group"):
            how, _, what = rest.partition(":")
            (self._app if head == "app" else self._group)(how, what)
        elif head in ("preset", "sound", "scene"):
            {"preset": e.activate_preset, "sound": e.play_sound, "scene": e.trigger_scene}[head](rest)
        else:
            raise ValueError(f"unknown action {action}")

    def _step(self, what: str, how: str, reading) -> int:
        """The next volume. Our own last target counts for a moment: the reading runs behind a held key."""
        value, at = self._targets.get(what, (None, 0.0))
        if value is None or time.monotonic() - at > SETTLE_S:
            if reading is None:
                raise RuntimeError("its volume is not known")
            value = reading
        value = max(0, min(100, int(value) + (STEP if how == "up" else -STEP)))
        self._targets[what] = (value, time.monotonic())
        return value

    def _music(self, how: str) -> None:
        if self.ytm is None:
            raise RuntimeError("the music player is not there")
        order, data = MUSIC.get(how), None
        if order is None:
            player = self.ytm.snapshot()["player"]
            if how == "mute":
                order = "unmute" if player["muted"] else "mute"
            else:
                order, data = "setVolume", self._step("music", how, player["volume"])
        err = self.ytm.command(order, data)
        if err:
            raise RuntimeError(err)

    def _app(self, how: str, exe: str) -> None:
        a = next((a for a in self.mixer.desk.snapshot() if a["exe"] == exe), None) if self.mixer else None
        if a is None or not a["running"]:
            raise RuntimeError(f"{exe} has no sound open")
        if how == "mute":
            self.mixer.set_app(exe, mute=not a["mute"])
            a["mute"] = not a["mute"]                    # until Windows tells the same
        else:
            self.mixer.set_app(exe, volume=self._step("app " + exe, how, a["volume"]))

    def _group(self, how: str, group: str) -> None:
        mine = [a for a in self.mixer.desk.snapshot() if a["group"] == group and a["running"] and a["volume"] is not None] if self.mixer else []
        if not mine:
            raise RuntimeError(f"nothing in {group} has sound open")
        if how == "mute":
            on = not all(a["mute"] for a in mine)
            self.mixer.set_group(group, mute=on)
            for a in mine:
                a["mute"] = on
        else:
            self.mixer.set_group(group, volume=self._step("group " + group, how, max(a["volume"] for a in mine)))

    def _mic(self) -> None:
        """The GoXLR's own mute, as its button does. Else the microphone Windows gives to calls."""
        g = self.goxlr
        now = g.level("Mic") if g is not None and g.connected else None
        if now is not None and g.set_muted("Mic", not now[1]) is not False:
            return
        if self.mixer is None:
            raise RuntimeError("there is no microphone to mute")
        self.mixer.toggle_mic()

    # ------------------------------------------------------------ on and off

    def rebuild(self, enabled: bool, bindings) -> list[dict]:
        """Take these from now on. -> the rows, each with what is wrong with it."""
        with self._lock:
            self._cancel()
            self._keys.close()
            self.enabled, self.rows, want, seen = bool(enabled), [], [], set()
            for b in bindings if isinstance(bindings, list) else []:
                row = {"combo": str(b.get("combo") or ""), "action": str(b.get("action") or ""), "error": ""}
                self.rows.append(row)
                try:
                    row["combo"], mods, key = parse(row["combo"])
                    if not known(row["action"]):
                        raise ValueError("does nothing")
                    if row["combo"] in seen:
                        raise ValueError("the same key as another one")
                    seen.add(row["combo"])
                    want.append((row, mods, key))
                except ValueError as e:
                    row["error"] = str(e)
            self._want = want
            self._open()
            return self.rows

    _want: list = []

    def _open(self) -> None:
        if not self.enabled or not self._want:
            return
        if self._worker is None:
            self._worker = threading.Thread(target=self._work, name="hotkeys-do", daemon=True)
            self._worker.start()
        held = lambda action: action.split(":")[1:2] in (["up"], ["down"])
        refused = self._keys.open([(mods | (0 if held(r["action"]) else NO_REPEAT), key) for r, mods, key in self._want],
                                  lambda i, rows=self._want: self._todo.put(rows[i][0]["action"]))
        for i, (row, _, _) in enumerate(self._want):
            row["error"] = "another program has this key" if i in refused else ""
        log.info("hotkeys on: %d of %d", len(self._want) - len(refused), len(self.rows))

    def pause(self, seconds: float) -> None:
        """Let go of the keys for a moment, so that Settings can hear one being pressed. 0 = take them back."""
        with self._lock:
            self._cancel()
            self._keys.close()
            if seconds > 0:
                self._resume = threading.Timer(seconds, self.pause, (0,))
                self._resume.daemon = True
                self._resume.start()
            else:
                self._open()

    def _cancel(self) -> None:
        if self._resume is not None:
            self._resume.cancel()
            self._resume = None

    def _work(self) -> None:
        while True:
            action = self._todo.get()
            if action is None:
                return
            try:
                self.do(action)
            except Exception as e:
                log.warning("hotkey %s: %s", action, e)

    def snapshot(self) -> dict:
        apps = [{"exe": a["exe"], "name": a["name"]} for a in self.mixer.desk.snapshot()] if self.mixer else []
        return {"enabled": self.enabled, "bindings": [dict(r) for r in self.rows], "apps": apps}

    def stop(self) -> None:
        with self._lock:
            self._cancel()
            self._keys.close()
            if self._worker is not None:
                self._todo.put(None)
                self._worker = None


class _Keys:
    """The keys themselves. Windows tells the thread that asked for them, so that one waits for news."""

    WM_HOTKEY, WM_QUIT = 0x0312, 0x0012

    def __init__(self):
        self._thread: threading.Thread | None = None
        self._id = 0

    def open(self, keys: list[tuple[int, int]], pressed) -> set[int]:
        """-> the numbers of those Windows refused."""
        if os.name != "nt":
            return set()
        ready, refused = threading.Event(), set()
        self._thread = threading.Thread(target=self._run, args=(keys, pressed, ready, refused), name="hotkeys", daemon=True)
        self._thread.start()
        ready.wait(5.0)
        return refused

    def _run(self, keys, pressed, ready, refused) -> None:
        from ctypes import wintypes
        user = ctypes.WinDLL("user32", use_last_error=True)
        user.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
        user.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
        user.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
        msg = wintypes.MSG()
        user.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)          # the thread has a queue from here on
        self._id = ctypes.WinDLL("kernel32").GetCurrentThreadId()
        for i, (mods, key) in enumerate(keys):
            if not user.RegisterHotKey(None, i + 1, mods, key):
                refused.add(i)
        ready.set()
        while user.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == self.WM_HOTKEY:
                pressed(msg.wParam - 1)
        for i in range(len(keys)):
            if i not in refused:
                user.UnregisterHotKey(None, i + 1)

    def close(self) -> None:
        t, self._thread = self._thread, None
        if t is not None and t.is_alive():
            ctypes.WinDLL("user32").PostThreadMessageW(self._id, self.WM_QUIT, 0, 0)
            t.join(3.0)
