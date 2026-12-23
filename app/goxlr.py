"""GoXLR Utility client (goxlr-on-linux daemon, local websocket API).

It knows the volume of every channel and which fader it is on, and sets one
when the user turns the music's level in Hellrider (app/ownlevel.py). Nothing
else on the GoXLR is changed by Hellrider - the profile stays exactly as the
user tuned it. The mic gate/compressor values are read so the UI can show them
beside Hellrider's own gate.

Protocol (verified against Utility 1.2.4): ws://127.0.0.1:14564/api/websocket
  -> {"id": n, "data": "GetStatus"}                 <- {"id": n, "data": {"Status": {...}}}
  -> {"id": n, "data": {"Command": [serial, {...}]}} <- {"id": n, "data": "Ok"}
  <- {"id": 2**64-1, "data": {"Patch": [ {op, path, value}, ... ]}}   (JSON Patch, unsolicited)
"""

import asyncio
import json
import logging
import threading

log = logging.getLogger("goxlr")

URL = "ws://127.0.0.1:14564/api/websocket"
DEFAULTS = {"native": True}       # True: Hellrider runs the GoXLR itself (goxlr_native/link.py)
MUTED = ("MutedToX", "MutedToAll")


def clean(cfg: dict | None) -> dict:
    out = dict(DEFAULTS)
    if isinstance(cfg, dict) and "native" in cfg:
        out["native"] = bool(cfg["native"])
    return out


def _apply_patch(doc, ops):
    for op in ops:
        path = op.get("path", "")
        parts = [p.replace("~1", "/").replace("~0", "~") for p in path.split("/")[1:]]
        if not parts:
            continue
        cur = doc
        ok = True
        for p in parts[:-1]:
            if isinstance(cur, list):
                try:
                    cur = cur[int(p)]
                except (ValueError, IndexError):
                    ok = False
                    break
            elif isinstance(cur, dict):
                if p not in cur:
                    cur[p] = {}
                cur = cur[p]
            else:
                ok = False
                break
        if not ok:
            continue
        last = parts[-1]
        kind = op.get("op")
        if kind in ("replace", "add"):
            if isinstance(cur, list):
                try:
                    if last == "-":
                        cur.append(op.get("value"))
                    elif kind == "add":
                        cur.insert(int(last), op.get("value"))
                    else:
                        cur[int(last)] = op.get("value")
                except (ValueError, IndexError):
                    pass
            elif isinstance(cur, dict):
                cur[last] = op.get("value")
        elif kind == "remove":
            try:
                if isinstance(cur, list):
                    del cur[int(last)]
                elif isinstance(cur, dict):
                    cur.pop(last, None)
            except (ValueError, IndexError):
                pass


class GoXLRLink:
    def __init__(self, cfg: dict | None, on_change=None):
        self.cfg = clean(cfg)
        self.on_change = on_change or (lambda: None)
        self.status: dict = {}
        self.serial: str | None = None
        self.connected = False
        self.error = ""
        self.version = 0
        self._seen = None                 # the levels the interface has been told
        self._stop = threading.Event()
        self._loop = None
        self._ws = None
        self._req_id = 10
        self._thread = threading.Thread(target=self._run, name="goxlr", daemon=True)
        self._thread.start()

    # ------------------------------------------------------------ config

    def configure(self, cfg: dict) -> dict:
        self.cfg = clean({**self.cfg, **(cfg or {})})
        self._touch()
        return self.cfg

    def stop(self):
        self._stop.set()

    # ------------------------------------------------------------ commands (from any thread)

    def command(self, payload: dict, timeout: float = 5.0):
        """Send one Utility command for the connected mixer, e.g. {"LoadProfile": [name, true]}."""
        if self._loop is None or self._ws is None or not self.serial:
            raise RuntimeError("GoXLR Utility is not connected")
        self._req_id += 1
        msg = {"id": self._req_id, "data": {"Command": [self.serial, payload]}}
        fut = asyncio.run_coroutine_threadsafe(self._ws.send(json.dumps(msg)), self._loop)
        fut.result(timeout=timeout)

    def load_profile(self, name: str) -> None:
        names = (self.status.get("files") or {}).get("profiles") or []
        hit = (next((n for n in names if n.lower() == name.lower()), None)
               or next((n for n in names if name.lower() in n.lower()), None))
        if names and not hit:
            raise RuntimeError(f"no GoXLR profile called {name!r}")
        self.command({"LoadProfile": [hit or name, False]})

    def _touch(self):
        self.version += 1
        try:
            self.on_change()
        except Exception:
            pass

    # ------------------------------------------------------------ state

    def mixer(self) -> dict | None:
        mixers = self.status.get("mixers") or {}
        if not mixers:
            return None
        if self.serial not in mixers:
            self.serial = next(iter(mixers))
        return mixers[self.serial]

    def _fader_for(self, m: dict, channel: str):
        for fid, f in (m.get("fader_status") or {}).items():
            if f.get("channel") == channel:
                return fid, f
        return None, None

    def levels(self) -> dict:
        """{channel: [percent, muted, fader or None]}"""
        m, out = self.mixer() or {}, {}
        for ch, v in ((m.get("levels") or {}).get("volumes") or {}).items():
            fid, f = self._fader_for(m, ch)
            out[ch] = [round(int(v) * 100 / 255), bool(f) and f.get("mute_state") in MUTED, fid]
        return out

    def level(self, channel: str) -> tuple[int, bool] | None:
        got = self.levels().get(channel) if self.connected else None
        return (got[0], got[1]) if got else None

    def set_level(self, channel: str, percent: int) -> None:
        self.command({"SetVolume": [channel, round(percent * 255 / 100)]})

    def set_muted(self, channel: str, on: bool) -> bool:
        """False: that channel is on no fader, so there is no mute button to press."""
        fid, _ = self._fader_for(self.mixer() or {}, channel)
        if fid is None:
            return False
        self.command({"SetFaderMuteState": [fid, "MutedToAll" if on else "Unmuted"]})
        return True

    def _sync_from_status(self):
        now = self.levels()
        if now != self._seen:
            self._seen = now
            self._touch()

    def snapshot(self) -> dict:
        m = self.mixer() or {}
        mic = m.get("mic_status") or {}
        return {
            "connected": self.connected, "error": self.error, "serial": self.serial,
            "levels": self.levels(),
            "device": (m.get("hardware") or {}).get("device_type"),
            "profile": m.get("profile_name"), "mic_profile": m.get("mic_profile_name"),
            "gate": mic.get("noise_gate"), "compressor": mic.get("compressor"),
            "faders": {k: v.get("channel") for k, v in (m.get("fader_status") or {}).items()},
        }

    # ------------------------------------------------------------ websocket

    def _run(self):
        loop = asyncio.new_event_loop()
        self._loop = loop
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self._main())
        finally:
            loop.close()

    async def _main(self):
        import websockets
        backoff = 2.0
        while not self._stop.is_set():
            try:
                async with websockets.connect(URL, max_size=None, open_timeout=4) as ws:
                    await ws.send(json.dumps({"id": 1, "data": "GetStatus"}))
                    first = json.loads(await asyncio.wait_for(ws.recv(), 5))
                    st = (first.get("data") or {}).get("Status")
                    if not isinstance(st, dict):
                        raise RuntimeError("unexpected reply to GetStatus")
                    self.status = st
                    self.serial = None
                    self._ws = ws
                    m = self.mixer()
                    self.connected, self.error = True, ""
                    backoff = 2.0
                    log.info("GoXLR Utility connected: %s", (m or {}).get("hardware", {}).get("device_type"))
                    self._sync_from_status()
                    while not self._stop.is_set():
                        try:
                            raw = await asyncio.wait_for(ws.recv(), 30)
                        except asyncio.TimeoutError:
                            await ws.send(json.dumps({"id": 2, "data": "Ping"}))
                            continue
                        msg = json.loads(raw)
                        d = msg.get("data")
                        if isinstance(d, dict) and "Patch" in d:
                            _apply_patch(self.status, d["Patch"])
                            self._sync_from_status()
            except Exception as e:
                self._ws = None
                if self.connected or not self.error:
                    log.info("GoXLR Utility not reachable (%s) - retrying", e)
                self.connected = False
                self.error = "GoXLR Utility is not running (or its API is off)"
                self._touch()
            if self._stop.is_set():
                break
            await asyncio.sleep(backoff)
            backoff = min(backoff * 1.5, 20.0)
