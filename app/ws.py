"""WebSocket hub: state sync + 20 Hz meters to every client (§10.1, D50).

A client may send {"meters": false} (a hidden tab does) and the 20 Hz meter
frames stop for it until it sends {"meters": true}; state pushes always go
to everyone.
"""

import asyncio
import json
import logging

from fastapi import WebSocket, WebSocketDisconnect

log = logging.getLogger("ws")


class Hub:
    def __init__(self, engine, ytm=None, bot=None, mixer=None):
        self.engine = engine
        self.ytm = ytm
        self.bot = bot
        self.mixer = mixer
        self.mixer_clients: set = set()      # clients showing the Mixer tab
        self._last_mixer = -1
        self._last_music = -1
        self.clients: dict[WebSocket, bool] = {}   # ws -> wants meter frames
        self.loop: asyncio.AbstractEventLoop | None = None
        self._last_version = -1

    def _music_version(self) -> int:
        return (self.ytm.version if self.ytm else 0) + (self.bot.version if self.bot else 0)

    def _music_snapshot(self) -> dict:
        d = self.ytm.snapshot() if self.ytm else {}
        d["bot"] = self.bot.snapshot() if self.bot else None
        return d

    async def endpoint(self, ws: WebSocket):
        await ws.accept()
        self.clients[ws] = True
        try:
            await ws.send_text(json.dumps(
                {"t": "state", "data": self.engine.get_state()}))
            if self.ytm is not None:
                await ws.send_text(json.dumps({"t": "music", "data": self._music_snapshot()}))
            while True:
                text = await ws.receive_text()
                try:
                    msg = json.loads(text)
                except ValueError:
                    continue
                if isinstance(msg, dict) and "meters" in msg:
                    self.clients[ws] = bool(msg["meters"])
                if isinstance(msg, dict) and "mixer" in msg:
                    if msg["mixer"]:
                        self.mixer_clients.add(ws)
                        if self.mixer is not None:
                            self.mixer.watch(True)
                            await ws.send_text(json.dumps({"t": "mixer", "data": self.mixer.snapshot()}))
                    else:
                        self.mixer_clients.discard(ws)
                        self._watch_mixer()
        except WebSocketDisconnect:
            pass
        except Exception:
            pass
        finally:
            self.clients.pop(ws, None)
            self.mixer_clients.discard(ws)
            self._watch_mixer()

    def _watch_mixer(self):
        """The device list is only refreshed while a Mixer tab is open."""
        if self.mixer is not None:
            self.mixer.watch(bool(self.mixer_clients))

    def local_clients(self) -> int:
        """UIs connected from this PC (a browser tab that survived a restart)."""
        n = 0
        for ws in list(self.clients):
            host = ws.client.host if ws.client else ""
            if host in ("127.0.0.1", "::1", "localhost"):
                n += 1
        return n

    def drop_all(self) -> None:
        """Every page has to come in again (new keys). From any thread."""
        async def close():
            for ws in list(self.clients):
                try:
                    await ws.close()
                except Exception:
                    pass
        if self.loop is not None:
            asyncio.run_coroutine_threadsafe(close(), self.loop)

    async def broadcaster(self):
        self.loop = asyncio.get_running_loop()
        # engine threads deliver events through this hook (D19/D20 surfacing)
        self.engine.notify = self.push_event_threadsafe
        while True:
            await asyncio.sleep(0.05)  # 20 Hz
            if not self.clients:
                continue
            try:
                if self.engine.state_version != self._last_version:
                    self._last_version = self.engine.state_version
                    await self._send({"t": "state", "data": self.engine.get_state()})
                if self.ytm is not None and self._music_version() != self._last_music:
                    self._last_music = self._music_version()
                    await self._send({"t": "music", "data": self._music_snapshot()})
                if any(self.clients.values()):
                    await self._send({"t": "meters", **self.engine.meters_frame()},
                                     meters=True)
                if self.mixer is not None and self.mixer_clients and self.mixer.version != self._last_mixer:
                    self._last_mixer = self.mixer.version
                    text = json.dumps({"t": "mixer", "data": self.mixer.snapshot()})
                    for ws in list(self.mixer_clients):
                        try:
                            await ws.send_text(text)
                        except Exception:
                            self.mixer_clients.discard(ws)
            except Exception:
                log.exception("broadcaster tick failed")

    async def _send(self, obj: dict, meters: bool = False):
        text = json.dumps(obj)
        dead = []
        for ws, wants in list(self.clients.items()):
            if meters and not wants:
                continue
            try:
                await ws.send_text(text)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.pop(ws, None)

    def push_event_threadsafe(self, event: dict):
        """Called from engine threads: error/warning surfaced to all UIs."""
        if self.loop is None:
            return
        payload = {"t": event.get("type", "warning"),
                   "message": event.get("message", "")}
        self.loop.call_soon_threadsafe(
            lambda: asyncio.ensure_future(self._send(payload)))
