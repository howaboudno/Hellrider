"""Windows per-app volume mixer (pycaw / Core Audio), plus volume rules,
plus the playback/recording devices themselves.

Lists every app that has an audio session on the default playback device -
and on the GoXLR channels, since the user routes apps per channel - with
live peak level, volume and mute. `rules` = {"valorant.exe": 100,
"other games": 60}: applied automatically when a session for that app
appears (the "Valorant gets a boost" habit, done for you).

Each app can also be given its own output and input (appdevices.py). Windows
remembers that per program file; Hellrider keeps it as a rule per program name
too, because Discord and YouTube Music live in a new folder after every
update and Windows then forgets.

The device half is Hellrider's EarTrumpet: every active playback and
recording endpoint with its own volume and mute, which one Windows sends
sound to (the *default*) and which one it gives to calls (the
*communications* default), and one click to change either. Hellrider's own
three devices are addressed by name, so switching a default never moves
them.

Windows only. Everything runs on one worker thread with its own COM
apartment; the API thread only reads the last snapshot.
"""

import logging
import threading
import time

from . import paths, storage
from .mixerdesk import GROUPS, Desk

log = logging.getLogger("mixer")

POLL_S = 0.5
DEVICE_POLL_S = 3.0          # endpoints + their volumes cost ~100 ms: only while someone looks
PINNED = ("discord.exe", "hellrider-music", "youtube-music-desktop-app.exe", "firefox.exe", "chrome.exe", "msedge.exe")
FRIENDLY = {"hellrider-music": "YouTube Music", "discord.exe": "Discord", "youtube-music-desktop-app.exe": "YouTube Music",
            "firefox.exe": "Firefox", "chrome.exe": "Chrome", "msedge.exe": "Edge",
            "steam.exe": "Steam", "explorer.exe": "Windows", "valorant-win64-shipping.exe": "Valorant",
            "pythonw.exe": "Hellrider", "python.exe": "Hellrider", "system": "System sounds"}

# sound that is nobody's, and Hellrider itself (its devices are in Settings -> Audio)
PLAYER = "hellrider-music"        # player.NAME: Hellrider's own YouTube Music player
NOT_ROUTABLE = ("system", "pythonw.exe", "python.exe")
ROUTE_KIND = {"output": "playback", "input": "recording"}


def _channel_of(device_name: str) -> str | None:
    """'Music (TC-HELICON GoXLR Mini)' -> 'Music'; other devices -> their short name."""
    n = device_name or ""
    if "goxlr" in n.lower():
        return n.split(" (", 1)[0].strip()
    return n.split(" (", 1)[0].strip() or None


class Mixer:
    def __init__(self, player=None, own=None):
        self.own = own                           # ownlevel.OwnLevel: the player's row is the user's own level
        self.player = player                     # player.Player: its sound is known by process, not by .exe
        self.sessions: list[dict] = []
        self.devices: list[dict] = []
        self.listening: dict | None = None       # Windows' default output: {"id", "name", "volume", "mute"}
        self.on_listening = lambda: None
        self.error = ""
        self.device_error = ""
        self.version = 0
        self._rules: dict[str, dict] = {}
        self._applied: set[tuple] = set()
        self._pending: list[tuple] = []          # (kind, key, value) from the API
        self._dev_pending: list[tuple] = []      # (kind, device id, value)
        self._app_devices = None                 # appdevices.AppDevices, made on the worker
        self.route_error = ""
        self._routes: dict[int, dict] = {}       # pid -> {"output": device id, "input": device id}
        self._routes_at = 0.0
        self._watching = False                   # a client is on the Mixer tab
        self._dev_at = 0.0
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._load()
        if player is not None:
            player.choose((self._rules.get(PLAYER) or {}).get("output_name") or "")
        self._thread = threading.Thread(target=self._run, name="mixer", daemon=True)
        self._thread.start()

    # ------------------------------------------------------------ rules

    def _load(self):
        d = storage.load_json(paths.DATA / "mixer.json", {"rules": {}})
        self._rules = {k.lower(): v for k, v in (d.get("rules") or {}).items() if isinstance(v, dict)}
        self.desk = Desk(d.get("groups"), d.get("order"))

    def _save(self):
        storage.atomic_write_json(paths.DATA / "mixer.json", {"rules": self._rules, "groups": self.desk.groups, "order": self.desk.order})

    def rules(self) -> dict:
        return dict(self._rules)

    def set_rule(self, exe: str, volume=None, mute=None, remove=False):
        exe = (exe or "").strip().lower()
        if not exe:
            return
        if remove:
            old = self._rules.pop(exe, None) or {}
            if exe == PLAYER and self.player is not None:
                self.player.choose("")
            for what in ROUTE_KIND:              # a remembered device goes back to Windows' default
                if what in old:
                    self._pending += [(what, s["pid"], "") for s in self.sessions if s["exe"] == exe]
        else:
            r = self._rules.setdefault(exe, {})
            if volume is not None:
                r["volume"] = int(max(0, min(100, int(volume))))
            if mute is not None:
                r["mute"] = bool(mute)
        self._applied = {a for a in self._applied if a[0] != exe}   # re-apply
        self._save()
        self.version += 1

    # ------------------------------------------------------------ control (any thread)

    def _take_pending(self, pid: int) -> list[tuple]:
        """Every queued change for this pid, in order; the rest stays queued."""
        mine = [p_ for p_ in self._pending if p_[1] == pid]
        if mine:
            self._pending = [p_ for p_ in self._pending if p_[1] != pid]
        return mine

    def _is_player(self, pid: int) -> bool:
        return self.own is not None and any(s["pid"] == int(pid) and s["exe"] == PLAYER for s in self.sessions)

    def set_volume(self, pid: int, volume: int):
        if self._is_player(pid):                 # its slider in Windows would change what the listeners get
            self.own.set(volume)
            self.version += 1
            return
        self._pending.append(("volume", int(pid), int(max(0, min(100, volume)))))

    def set_mute(self, pid: int, mute: bool):
        if self._is_player(pid):
            self.own.mute(bool(mute))
            self.version += 1
            return
        self._pending.append(("mute", int(pid), bool(mute)))

    # one row on the Mixer page is one program, with all its sessions

    def _app(self, exe: str) -> dict:
        a = self.desk.apps.get(str(exe))
        if a is None:
            raise ValueError("that app is not there any more")
        return a

    def set_app(self, exe: str, volume=None, mute=None, output=None, input=None, group=None) -> None:
        a = self._app(exe)
        if group is not None:
            self.desk.move(a["exe"], str(group))
            self._save()
        for pid in a["pids"]:
            if volume is not None:
                self.set_volume(pid, int(volume))
            if mute is not None:
                self.set_mute(pid, bool(mute))
            for what, device in (("output", output), ("input", input)):
                if device is not None:
                    self.set_app_device(pid, what, device)
        self.version += 1

    def set_group(self, group: str, volume=None, mute=None) -> None:
        if group not in GROUPS:
            raise ValueError("there is no such group")
        if volume is not None:
            for exe, v in self.desk.share_out(group, max(0, min(100, int(volume)))).items():
                for pid in self.desk.apps[exe]["pids"]:
                    self.set_volume(pid, v)
        if mute is not None:
            for a in self.desk.snapshot():
                if a["group"] == group:
                    for pid in a["pids"]:
                        self.set_mute(pid, bool(mute))
        self.version += 1

    def set_app_device(self, pid: int, what: str, device_id: str):
        """what: "output" / "input"; device_id "" = follow Windows' default."""
        s = next((s for s in self.sessions if s["pid"] == int(pid)), None)
        if s is None:
            raise ValueError("that app is not there any more")
        if not s["routable"]:
            raise ValueError("this one's devices cannot be chosen here")
        kind, device_id = ROUTE_KIND[what], str(device_id or "")
        if device_id and not any(d["id"] == device_id and d["kind"] == kind for d in self.devices):
            raise ValueError("that device is not connected")
        self._pending.append((what, int(pid), device_id))

    def _set_route(self, app: dict, what: str, device_id: str, remember: bool) -> None:
        """On the worker: give one app a device."""
        if app["exe"] == PLAYER:
            self._route_player(app, device_id if what == "output" else "")
            return
        try:
            self._app_devices.set(app["pid"], ROUTE_KIND[what], device_id)
        except Exception as e:
            self.route_error = f"{app['name']}: {e}"
            log.warning("mixer %s of %s: %s", what, app["exe"], e)
            return
        self.route_error = ""
        app[what] = device_id
        self._routes.setdefault(app["pid"], {})[what] = device_id
        log.info("mixer: %s of %s -> %s", what, app["exe"], device_id or "Windows' default")
        if remember:
            if device_id:
                self._rules.setdefault(app["exe"], {})[what] = device_id
            elif what in self._rules.get(app["exe"], {}):
                del self._rules[app["exe"]][what]
                if not self._rules[app["exe"]]:
                    del self._rules[app["exe"]]
            app["rule"] = self._rules.get(app["exe"])
            self._save()

    def _route_player(self, app: dict, device_id: str) -> None:
        """Hellrider's own player is told by name, in its page (player.py says why)."""
        name = next((d["name"] for d in self.devices if d["id"] == device_id), "")
        self.player.choose(name)
        rule = self._rules.setdefault(PLAYER, {})
        rule.pop("output", None)
        rule.pop("output_name", None)
        if name:
            rule.update(output=device_id, output_name=name)
        elif not rule:
            del self._rules[PLAYER]
        app["output"], app["rule"], self.route_error = device_id, self._rules.get(PLAYER), ""
        self._save()

    def _route(self, app: dict) -> None:
        """On the worker, for every app each round: its rule, the first time it
        is seen; what Windows has for it, now and then; and queued changes."""
        if app["exe"] == PLAYER:
            app["output"] = (self._rules.get(PLAYER) or {}).get("output", "")
            return
        if self._app_devices is None or not app["routable"]:
            return
        pid, rule = app["pid"], self._rules.get(app["exe"]) or {}
        if pid not in self._routes:
            self._routes[pid] = {w: self._app_devices.get(pid, k) for w, k in ROUTE_KIND.items()}
            for what in ROUTE_KIND:
                if rule.get(what) and rule[what] != self._routes[pid][what]:
                    self._set_route(app, what, rule[what], remember=False)
        app.update(self._routes[pid])

    # ------------------------------------------------------------ devices (any thread)

    def set_device_volume(self, device_id: str, volume: int):
        self._dev_pending.append(("volume", str(device_id), int(max(0, min(100, volume)))))

    def set_device_mute(self, device_id: str, mute: bool):
        self._dev_pending.append(("mute", str(device_id), bool(mute)))

    def toggle_mic(self) -> None:
        """Mute, or not any more, the microphone Windows gives to calls."""
        self._dev_pending.append(("mic", "", None))

    def set_default_device(self, device_id: str, comms: bool = False):
        """Make it the device Windows plays to / records from (or the one it
        gives to calls, which Windows keeps separately)."""
        self._dev_pending.append(("default", str(device_id), bool(comms)))

    def watch(self, on: bool):
        """The Mixer tab is open somewhere: keep the device list fresh."""
        if on and not self._watching:
            self._dev_at = 0.0
        self._watching = bool(on)

    def stop(self):
        self._stop.set()

    def snapshot(self) -> dict:
        return {"apps": self.desk.snapshot(), "groups": list(GROUPS), "sessions": self.sessions, "devices": self.devices, "rules": self._rules,
                "error": self.error, "device_error": self.device_error, "route_error": self.route_error,
                "can_route": self._app_devices is not None}

    # ------------------------------------------------------------ worker

    def _run(self):
        try:
            import comtypes
            comtypes.CoInitialize()
            from comtypes import CLSCTX_ALL
            from pycaw.pycaw import (AudioUtilities, AudioSession, IAudioMeterInformation,
                                     IAudioSessionControl2, IAudioSessionManager2)
            from pycaw.constants import EDataFlow, DEVICE_STATE, ERole
        except Exception as e:
            self.error = f"mixer unavailable: {e}"
            log.warning(self.error)
            return

        try:
            from .appdevices import AppDevices
            self._app_devices = AppDevices()
        except Exception as e:
            log.warning("per-app devices unavailable: %s", e)

        FLOWS = (("playback", EDataFlow.eRender.value), ("recording", EDataFlow.eCapture.value))
        ROLES = ((ERole.eConsole.value, "default"), (ERole.eCommunications.value, "comms"))

        def endpoints():
            """Every active playback / recording device, with what Windows uses
            it for and its own volume."""
            en = AudioUtilities.GetDeviceEnumerator()
            default = {}
            for kind, flow in FLOWS:
                for role, tag in ROLES:
                    try:
                        default[(kind, tag)] = en.GetDefaultAudioEndpoint(flow, role).GetId()
                    except Exception:
                        default[(kind, tag)] = None
            out = []
            for kind, flow in FLOWS:
                for d in AudioUtilities.GetAllDevices(flow, DEVICE_STATE.ACTIVE.value):
                    try:
                        vol = d.EndpointVolume
                        volume, mute = round(vol.GetMasterVolumeLevelScalar() * 100), bool(vol.GetMute())
                    except Exception:
                        volume, mute = None, False
                    name = d.FriendlyName or "?"
                    out.append({"id": d.id, "name": name, "kind": kind,
                                "channel": _channel_of(name), "volume": volume, "mute": mute,
                                "default": default.get((kind, "default")) == d.id,
                                "comms": default.get((kind, "comms")) == d.id})
            return out

        def listening():
            """Windows' default output, for the top bar: cheap enough for every round."""
            try:
                d = AudioUtilities.GetSpeakers()
                vol = d.EndpointVolume
                return {"id": d.id, "name": d.FriendlyName or "?", "volume": round(vol.GetMasterVolumeLevelScalar() * 100), "mute": bool(vol.GetMute())}
            except Exception as e:                          # nothing to play on
                log.debug("default output: %s", e)
                return None

        def device_of(device_id):
            for d in AudioUtilities.GetAllDevices():
                if d.id == device_id:
                    return d
            return None

        def apply_device_commands():
            while self._dev_pending:
                kind, device_id, value = self._dev_pending.pop(0)
                try:
                    if kind == "default":
                        roles = [ERole.eCommunications] if value else [ERole.eConsole, ERole.eMultimedia]
                        AudioUtilities.SetDefaultDevice(device_id, roles)
                        log.info("default %sdevice -> %s", "call " if value else "", device_id)
                    elif kind == "mic":
                        vol = AudioUtilities.CreateDevice(AudioUtilities.GetDeviceEnumerator().GetDefaultAudioEndpoint(
                            EDataFlow.eCapture.value, ERole.eCommunications.value)).EndpointVolume
                        vol.SetMute(not vol.GetMute(), None)
                    else:
                        d = device_of(device_id)
                        if d is None:
                            raise RuntimeError("that device is gone")
                        if kind == "volume":
                            d.EndpointVolume.SetMasterVolumeLevelScalar(value / 100.0, None)
                        else:
                            d.EndpointVolume.SetMute(bool(value), None)
                    self.device_error = ""
                except Exception as e:
                    self.device_error = f"{kind}: {e}"
                    log.warning("mixer device %s on %s: %s", kind, device_id, e)
                self._dev_at = 0.0          # re-read at once so the UI shows the truth

        def all_sessions(flow=EDataFlow.eRender.value):
            """(device name, AudioSession) for every ACTIVE render device - the
            user routes apps to GoXLR channels, so the default device alone
            would miss Discord and the music."""
            out = []
            devs = []
            try:
                devs = AudioUtilities.GetAllDevices(flow, DEVICE_STATE.ACTIVE.value)
            except Exception as e:
                log.debug("devices: %s", e)
            for d in devs:
                try:
                    mgr = d._dev.Activate(IAudioSessionManager2._iid_, CLSCTX_ALL, None)
                    mgr = mgr.QueryInterface(IAudioSessionManager2)
                    en = mgr.GetSessionEnumerator()
                    for i in range(en.GetCount()):
                        ctl = en.GetSession(i)
                        if ctl is None:
                            continue
                        ctl2 = ctl.QueryInterface(IAudioSessionControl2)
                        if ctl2 is not None:
                            out.append((d.FriendlyName, AudioSession(ctl2)))
                except Exception as e:
                    log.debug("sessions on %s: %s", getattr(d, "FriendlyName", "?"), e)
            return out

        last_key = None
        where = {}                                          # pid -> its program file, for the group
        strangers = set()                                   # other programs' WebView2, already asked about
        while not self._stop.is_set():
            try:
                # playing first, so that of an app's several sessions the live one
                # speaks for it (after a change of output the old one lingers)
                sessions = sorted(all_sessions(), key=lambda x: x[1].State != 1)
                recording = all_sessions(EDataFlow.eCapture.value) if self._watching else []
                if time.monotonic() - self._routes_at > DEVICE_POLL_S and self._watching:
                    self._routes_at = time.monotonic()
                    for pid, was in self._routes.items():        # changed in Windows itself?
                        if self._app_devices is not None:
                            was.update({w: self._app_devices.get(pid, k) for w, k in ROUTE_KIND.items()})
                own = self.player.pids() if self.player is not None else ()
                strangers &= {s.ProcessId for _, s in sessions}
                seen = {}
                controls = {}                               # pid -> the volumes of all its sessions
                out = []
                for devname, s in sessions:
                    try:
                        proc = s.Process
                        pid = proc.pid if proc else 0
                        exe = (proc.name() if proc else "system").lower()
                        if exe.startswith("@") or (not proc and not exe.endswith(".exe")):
                            exe = "system"
                        if exe == "msedgewebview2.exe" and pid not in own and pid not in strangers and self.player is not None:
                            own = self.player.pids(now=True)     # it may have started this very second
                            strangers.add(pid)
                        if pid in own:
                            exe = PLAYER
                        vol = s.SimpleAudioVolume
                        if vol is None:
                            continue
                        try:
                            meter = s._ctl.QueryInterface(IAudioMeterInformation)
                            peak = float(meter.GetPeakValue())
                        except Exception:
                            peak = 0.0
                        state = s.State                     # 0 inactive, 1 active, 2 expired
                        if state == 2:
                            continue
                        name = FRIENDLY.get(exe) or (exe[:-4] if exe.endswith(".exe") else exe).title()
                        key = (exe, pid)
                        controls.setdefault(pid, []).append(vol)
                        if exe == PLAYER and self.own is not None:       # full, or the listeners hear less
                            if vol.GetMasterVolume() < 0.999:
                                vol.SetMasterVolume(1.0, None)
                            if vol.GetMute():
                                vol.SetMute(False, None)
                        if key in seen:                     # several sessions of one app: merge peaks
                            seen[key]["peak"] = max(seen[key]["peak"], peak)
                            continue
                        if pid not in where:
                            try:
                                where[pid] = proc.exe() if proc else ""
                            except Exception:           # another user's
                                where[pid] = ""
                        item = {"pid": pid, "exe": exe, "path": where[pid], "name": name, "volume": round(vol.GetMasterVolume() * 100),
                                "mute": bool(vol.GetMute()), "peak": round(peak, 3), "active": state == 1,
                                "device": devname, "channel": _channel_of(devname),
                                "pinned": exe in PINNED, "rule": self._rules.get(exe),
                                "routable": exe not in NOT_ROUTABLE, "output": "", "input": "",
                                "recording": None}
                        if exe == PLAYER and self.own is not None:
                            level = self.own.get()
                            item["volume"], item["mute"] = level["volume"], level["muted"]
                        self._route(item)
                        seen[key] = item
                        out.append(item)
                        # rules: once per (exe, pid)
                        rule = self._rules.get(exe)
                        if rule and (exe, pid) not in self._applied and not (exe == PLAYER and self.own is not None):
                            self._applied.add((exe, pid))
                            if "volume" in rule:
                                vol.SetMasterVolume(rule["volume"] / 100.0, None)
                                item["volume"] = rule["volume"]
                            if "mute" in rule:
                                vol.SetMute(rule["mute"], None)
                                item["mute"] = rule["mute"]
                            log.info("mixer rule applied: %s -> %s", exe, rule)
                    except Exception as e:
                        log.debug("session: %s", e)
                for devname, s in recording:
                    try:
                        proc = s.Process
                        if not proc or s.State != 1:
                            continue
                        pid, exe = proc.pid, proc.name().lower()
                        if pid in own:                      # only looking at the device list
                            continue
                        item = seen.get((exe, pid))
                        if item is None:                    # it records but plays nothing: no volume to show
                            name = FRIENDLY.get(exe) or exe.removesuffix(".exe").title()
                            item = {"pid": pid, "exe": exe, "name": name, "volume": None, "mute": False, "peak": 0.0,
                                    "active": True, "device": None, "channel": None, "pinned": exe in PINNED,
                                    "rule": self._rules.get(exe), "routable": exe not in NOT_ROUTABLE,
                                    "output": "", "input": "", "recording": None}
                            if not item["routable"]:
                                continue
                            self._route(item)
                            seen[(exe, pid)] = item
                            out.append(item)
                        item["recording"] = devname
                    except Exception as e:
                        log.debug("recording session: %s", e)
                # queued changes of the user's, in order
                for item in out:
                    for kind, _, value in self._take_pending(item["pid"]):
                        try:
                            if kind in ROUTE_KIND:
                                if self._app_devices is not None or item["exe"] == PLAYER:
                                    self._set_route(item, kind, value, remember=True)
                                continue
                            for vol in controls.get(item["pid"], []):
                                if kind == "volume":
                                    vol.SetMasterVolume(value / 100.0, None)
                                else:
                                    vol.SetMute(value, None)
                            item[kind] = value
                        except Exception as e:
                            log.debug("mixer %s: %s", kind, e)
                self._routes = {pid: r for pid, r in self._routes.items() if any(o["pid"] == pid for o in out)}
                # anything pending for a pid that vanished: drop it
                self._pending = [p for p in self._pending if any(o["pid"] == p[1] for o in out)]
                out.sort(key=lambda x: (not x["pinned"], not x["active"], x["channel"] or "~", x["name"].lower()))
                # one queued while this round was read counts already, or the slider jumps back for a moment
                for kind, pid, value in list(self._pending):
                    if kind in ("volume", "mute"):
                        for o in out:
                            if o["pid"] == pid:
                                o[kind] = value
                if self.desk.update(out):
                    self._save()
                for o in out:
                    o.pop("path", None)
                where = {pid: p for pid, p in where.items() if any(o["pid"] == pid for o in out)}
                self.sessions = out
                for o in out:
                    if o["exe"] == PLAYER and self.player is not None and o["active"] and o["peak"] > 0.001 and o["device"]:
                        self.player.heard(o["device"])
                self.error = ""
                key = tuple((o["pid"], o["volume"], o["mute"], int(o["peak"] * 50), o["output"], o["input"],
                             o["device"], o["recording"]) for o in out)
                if key != last_key:
                    last_key = key
                    self.version += 1
            except Exception as e:
                self.error = f"mixer: {e}"
                log.debug(self.error)
            if self._dev_pending or (self._watching and time.monotonic() - self._dev_at > DEVICE_POLL_S):
                apply_device_commands()
                try:
                    before = self.devices
                    self.devices = endpoints()
                    self._dev_at = time.monotonic()
                    if before != self.devices:
                        self.version += 1
                except Exception as e:
                    self.device_error = str(e)
                    log.debug("devices: %s", e)
            now = listening()
            if now != self.listening:
                self.listening = now
                self.on_listening()
            self._stop.wait(POLL_S)
        try:
            comtypes.CoUninitialize()
        except Exception:
            pass
