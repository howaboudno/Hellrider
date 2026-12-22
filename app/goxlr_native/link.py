"""Hellrider running the GoXLR itself (stage 5): finds it, keeps it, and
offers the rest of Hellrider what goxlr.GoXLRLink offered for the Utility -
plus `panel()` and `do()` for the GoXLR tab.

Switched on by settings["goxlr"]["native"]; it takes a restart. The GoXLR
holds one conversation at a time, so while the GoXLR Utility (or TC-Helicon's
app) runs, this keeps out and says so; if one starts later, this lets go.

Only a real install touches the hardware: never with --no-audio or --data.
HELLRIDER_GOXLR_SIM=<folder laid out like the Utility's> runs a pretend
GoXLR on those profiles instead, for tests and for building the interface.
"""

import json
import logging
import math
import os
import re
import shutil
import threading
import time
from pathlib import Path

from .. import paths, storage
from ..goxlr import clean
from .live import FADER_CHANNELS
from .model import ANIMATION_MODES, MUTE_FUNCTIONS, MicProfile, Profile
from .profile import UTILITY_DIR
from .startup import go_live, home, other_owner

log = logging.getLogger("goxlr")

OWNER_CHECK = 10.0            # seconds between looks for the Utility
SLEPT = 20.0                  # a gap this long between two looks: the PC was asleep


def sim_folder() -> Path | None:
    v = os.environ.get("HELLRIDER_GOXLR_SIM")
    if not v or Path(v).resolve() == UTILITY_DIR.resolve():
        return None
    return Path(v)


def use_native(cfg: dict | None) -> bool:
    if sim_folder():
        return True
    return (clean(cfg)["native"] and not os.environ.get("HELLRIDER_NO_AUDIO")
            and paths.DATA == paths.ROOT / "data")


FULL_SIZE = 0x8FE0            # product id; the Mini's is 0x8FE4


def full_size_only() -> bool:
    """Is the only GoXLR here the big one? Its motor faders, sampler and effects
    are not ported, so the Utility has to run that one."""
    try:
        from .tusb import TusbApi
        found = TusbApi().devices()
    except Exception as e:
        log.debug("looking for a GoXLR: %s", e)
        return False
    return bool(found) and all(d["product_id"] == FULL_SIZE for d in found)


class SimGoXLR:
    """A pretend GoXLR Mini (see the module's docstring)."""

    alive = True
    on_input = None

    def __init__(self, serial="SIM"):
        self._serial = serial

    def firmware(self):
        return {"firmware": "1.3.1.50"}

    def serial(self):
        return self._serial, ""

    def button_states(self):
        return {"pressed": set(), "volumes": [0, 0, 0, 0], "encoders": [0] * 4}

    def mic_level(self):
        return int(300 + 250 * math.sin(time.monotonic() * 3))

    def close(self):
        pass

    def __getattr__(self, name):
        if name.startswith("set_"):
            return lambda *a: None
        raise AttributeError(name)


class NativeLink:
    native = True

    def __init__(self, cfg=None, on_volume=None, on_mute=None, on_change=None, base=None, opener=None,
                 start=True):
        self.cfg = clean(cfg)
        self.on_volume = on_volume            # fn(percent 0-100)
        self.on_mute = on_mute                # fn(bool muted)
        self.on_change = on_change or (lambda: None)
        sim = sim_folder()
        self.base = Path(base) if base else home(sim)
        self._opener = opener or ((lambda: SimGoXLR()) if sim else None)
        self.live = None
        self.serial = self.firmware = None
        self.connected = False
        self.error = "Looking for the GoXLR…"
        self.version = 0
        self.fader_value = self.fader_muted = None
        self._last_sent_pct = None
        self._api = None
        self._backed_up = set()
        self._kick = threading.Event()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="goxlr-link", daemon=True)
        if start:
            self._thread.start()

    # ------------------------------------------------------------ what GoXLRLink offers

    def configure(self, cfg: dict) -> dict:
        self.cfg = clean({**self.cfg, **(cfg or {})})
        self._last_sent_pct = self.fader_value = self.fader_muted = None
        self._kick.set()
        return self.cfg

    def stop(self):
        self._stop.set()
        self._kick.set()
        if self._thread.is_alive() and self._thread is not threading.current_thread():
            self._thread.join(6)              # saves the profile

    def load_profile(self, name: str) -> None:
        names = self._names("profile")
        hit = (next((n for n in names if n.lower() == name.lower()), None)
               or next((n for n in names if name.lower() in n.lower()), None))
        if not hit:
            raise RuntimeError(f"no GoXLR profile called {name!r}")
        self.do({"do": "profile", "name": hit})

    def snapshot(self) -> dict:
        """Part of every state push: reads, never waits for the device."""
        live = self.live
        d = {"native": True, "connected": self.connected, "error": self.error, "serial": self.serial,
             "rev": self.version, "enabled": self.cfg["enabled"], "fader_channel": self.cfg["fader_channel"],
             "fader": None, "fader_value": self.fader_value, "fader_muted": self.fader_muted,
             "percent": None if self.fader_value is None else round(self.fader_value * 100 / 255),
             "device": "Mini", "profile": None, "mic_profile": None, "gate": None, "compressor": None, "faders": {}}
        if live is not None:
            p = live.profile
            d.update(profile=p.name, mic_profile=live.mic.name, fader=p.fader_of(self.cfg["fader_channel"]),
                     faders={f: p.fader_channel(f) for f in "ABCD"})
        return d

    # ------------------------------------------------------------ keeping hold of it

    def _run(self):
        wait = 2.0
        while not self._stop.is_set():
            try:
                self._session()
            except Exception as e:
                msg = str(e) or type(e).__name__
                if msg != self.error:
                    log.warning("GoXLR: %s", msg)
                self.error = msg
            if self.connected:
                self.connected = False
            self.live = None
            self._touch()
            self._stop.wait(wait)

    def _open(self):
        if self._opener:
            return self._opener()
        from .tusb import TusbApi, TusbTransport
        if self._api is None:
            self._api = TusbApi()
        found = self._api.devices()           # nothing of ours is open here
        if found and all(d["product_id"] == FULL_SIZE for d in found):
            raise RuntimeError("This is the full-size GoXLR, and Hellrider can only run the Mini by itself. "
                               "Restart Hellrider and it uses the GoXLR Utility instead.")
        found = [d for d in found if d["product_id"] != FULL_SIZE]
        if not found:
            raise RuntimeError("No GoXLR found. Is it plugged in?")
        return TusbTransport(self._api, found[0]["id"])

    def _owner(self):
        return None if self._opener else other_owner()

    def _session(self):
        owner = self._owner()
        if owner:
            raise RuntimeError(("The GoXLR Utility" if "daemon" in owner else "TC-Helicon’s GoXLR App")
                               + " is running. Close it and Hellrider takes over.")
        transport = self._open()
        live = None
        try:
            live, r = go_live(transport, on_change=self._on_live, base=self.base)
            self.serial, self.firmware, self.live = r["serial"], r["firmware"], live
            self.connected, self.error = True, ""
            self._back_up(live.profile.path, live.mic.path)
            self._kick.set()
            wall, looked = time.time(), time.monotonic()
            while not self._stop.is_set():
                kicked = self._kick.wait(1.0)
                self._kick.clear()
                if self._stop.is_set():
                    break
                if not transport.alive or live.failed:
                    raise RuntimeError("Lost the GoXLR. Reconnecting…")
                now = time.time()
                if now - wall > SLEPT:
                    log.info("GoXLR: the PC was asleep - setting it up again")
                    live.reapply()
                wall = now
                if time.monotonic() - looked > OWNER_CHECK:
                    looked = time.monotonic()
                    if self._owner():
                        raise RuntimeError("The GoXLR Utility was started, so Hellrider let go of the GoXLR.")
                if kicked:
                    self._sync()
        finally:
            self.live, self.connected = None, False
            if live is not None:
                live.stop()
            transport.close()

    def _on_live(self, kind, **data):
        """From the button thread, with Live's lock held: only take note."""
        self._kick.set()

    def _touch(self):
        self.version += 1
        try:
            self.on_change()
        except Exception:
            pass

    def _sync(self):
        """The followed fader -> YouTube Music, then the interface."""
        live = self.live
        if live is None:
            return
        p, ch = live.profile, self.cfg["fader_channel"]
        vol, fader = p.volume(ch), p.fader_of(ch)
        muted = (lambda s: s[0] or s[1])(p.mute_state(fader)) if fader else None
        if vol != self.fader_value:
            self.fader_value = vol
            pct = round(vol * 100 / 255)
            if self.cfg["enabled"] and self.cfg["sync_volume"] and self.on_volume and pct != self._last_sent_pct:
                self._last_sent_pct = pct
                try:
                    self.on_volume(pct)
                except Exception as e:
                    log.debug("on_volume: %s", e)
        if muted is not None and muted != self.fader_muted:
            self.fader_muted = muted
            if self.cfg["enabled"] and self.cfg["sync_mute"] and self.on_mute:
                try:
                    self.on_mute(muted)
                except Exception as e:
                    log.debug("on_mute: %s", e)
        self._touch()

    # ------------------------------------------------------------ profile files (the Utility's own folder)

    def _config(self) -> dict:
        return json.loads((self.base / "config" / "settings.json").read_text(encoding="utf-8"))

    def _dir(self, kind: str) -> Path:
        cfg = self._config()
        if kind == "profile":
            return Path(cfg["profile_directory"]) if cfg.get("profile_directory") else self.base / "data" / "profiles"
        return Path(cfg["mic_profile_directory"]) if cfg.get("mic_profile_directory") else self.base / "data" / "mic-profiles"

    _EXT = {"profile": ".goxlr", "mic_profile": ".goxlrMicProfile"}

    def _names(self, kind: str) -> list[str]:
        try:
            return sorted((f.stem for f in self._dir(kind).glob("*" + self._EXT[kind])), key=str.lower)
        except (OSError, ValueError):
            return []

    def _remember(self, **values) -> None:
        """Into the Utility's settings, so it picks up where Hellrider left off."""
        cfg = self._config()
        cfg.setdefault("devices", {}).setdefault(self.serial, {}).update(values)
        storage.atomic_write_json(self.base / "config" / "settings.json", cfg)

    def _back_up(self, *files) -> None:
        """Once per run and file: how it was, for "put back" (and for the
        Utility, which keeps the same copies in the same place)."""
        for f in files:
            if f is None or f in self._backed_up or f.parent == self.base / "data" / "backups":
                continue
            try:
                (self.base / "data" / "backups").mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, self.base / "data" / "backups" / f.name)
                self._backed_up.add(f)
            except OSError as e:
                log.warning("GoXLR: no backup of %s: %s", f.name, e)

    # ------------------------------------------------------------ the GoXLR tab

    def mic_level_db(self):
        live = self.live
        if live is None:
            return None
        level = live.goxlr.mic_level()
        return round(max(-72.2, min(0.0, 20 * math.log10(level) - 72.2)), 1) if level > 0 else -72.2

    def panel(self) -> dict:
        live = self.live
        d = {"native": True, "connected": self.connected and live is not None, "error": self.error, "rev": self.version}
        if live is not None:
            d.update(live.panel(), serial=self.serial, firmware=self.firmware,
                     profiles=self._names("profile"), mic_profiles=self._names("mic_profile"),
                     fader_channels=FADER_CHANNELS, mute_functions=MUTE_FUNCTIONS,
                     animation_modes=[m for m in ANIMATION_MODES if m != "Ripple"])
        return d

    def do(self, b: dict) -> None:
        live = self.live
        if live is None:
            raise RuntimeError(self.error or "The GoXLR is not connected.")
        what = b.get("do")
        if what == "volume":
            if b["channel"] not in FADER_CHANNELS:
                raise ValueError("unknown channel")
            live.set_volume(b["channel"], int(b["value"]))
        elif what == "mute":
            live.press_mute(self._fader(b), hold=bool(b.get("all")))
        elif what == "mic_mute":
            live.toggle_mic_mute()
        elif what == "fader":
            live.set_fader(self._fader(b), b["channel"])
        elif what == "mute_function":
            live.set_mute_function(self._fader(b), self._function(b))
        elif what == "cough":
            live.set_cough(self._function(b) if "function" in b else None,
                           bool(b["toggle"]) if "toggle" in b else None)
        elif what == "route":
            live.set_route(b["input"], b["output"], bool(b["on"]))
        elif what == "mic":
            live.set_mic(b["name"], b["value"])
        elif what == "eq":
            live.set_eq(int(b["band"]) % 6, gain=b.get("gain"), freq=b.get("freq"))
        elif what == "light":
            live.set_light(b["target"], int(b["index"]), str(b["colour"]))
        elif what == "off_style":
            live.set_off_style(b["target"], b["style"])
        elif what == "fader_light":
            live.set_fader_light([f for f in "ABCD" if f in b["faders"]], top=b.get("top"),
                                 bottom=b.get("bottom"), style=b.get("style"))
        elif what == "animation":
            live.set_animation(**{k: b[k] for k in ("mode", "mod1", "mod2", "waterfall") if k in b})
        elif what == "option":
            live.set_option(b["name"], b["value"])
            self._remember(**{b["name"]: live.settings[b["name"]]})
        elif what in ("profile", "mic_profile"):
            self._load(what, b["name"])
        elif what == "save_as":
            self._save_as(b["kind"], b["name"])
        elif what == "revert":
            self._revert(b["kind"])
        else:
            raise ValueError("unknown command")
        self._kick.set()

    @staticmethod
    def _fader(b):
        if b.get("fader") not in ("A", "B", "C", "D"):
            raise ValueError("which fader?")
        return b["fader"]

    @staticmethod
    def _function(b):
        if b["function"] not in MUTE_FUNCTIONS:
            raise ValueError("unknown mute target")
        return b["function"]

    def _load(self, kind: str, name: str) -> None:
        if name not in self._names(kind):
            raise ValueError(f"no {kind.replace('_', ' ')} called {name!r}")
        live, path = self.live, self._dir(kind) / (name + self._EXT[kind])
        if kind == "profile":
            live.save_now()                   # before reading: it may be the same file
            live.use_profiles(profile=Profile.load(path))
        else:
            live.save_now()
            live.use_profiles(mic=MicProfile.load(path))
        self._back_up(path)
        self._remember(**{kind: name})

    def _save_as(self, kind: str, name: str) -> None:
        name = name.strip()
        if kind not in self._EXT:
            raise ValueError("unknown kind")
        if not re.fullmatch(r"[\w][\w .,'()&+-]{0,59}", name) or name.endswith("."):
            raise ValueError("use letters, digits and spaces for the name")
        if name.lower() in (n.lower() for n in self._names(kind)):
            raise ValueError(f"“{name}” already exists")
        live = self.live
        with live.lock:
            live.save_now()
            prof = live.profile if kind == "profile" else live.mic
            path = self._dir(kind) / (name + self._EXT[kind])
            prof.save(path)
            prof.path, prof.name = path, name
        self._back_up(path)
        self._remember(**{kind: name})

    def _revert(self, kind: str) -> None:
        if kind not in self._EXT:
            raise ValueError("unknown kind")
        live = self.live
        with live.lock:
            prof = live.profile if kind == "profile" else live.mic
            copy = self.base / "data" / "backups" / (prof.name + self._EXT[kind])
            if not copy.exists():
                raise RuntimeError("there is no earlier copy of this one")
            new = (Profile if kind == "profile" else MicProfile).load(copy)
            new.path = prof.path
            live.use_profiles(**{"profile" if kind == "profile" else "mic": new})
            shutil.copy2(copy, new.path)
