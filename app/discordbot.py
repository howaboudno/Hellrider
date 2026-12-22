"""Discord bot that carries the music into the voice channel as its own
participant: stereo, 48 kHz, Opus in music mode at the channel's bitrate,
untouched by Discord's microphone processing. The voice and the soundboard
keep going through the microphone path.

Runs discord.py on its own thread and event loop. The audio source pulls
20 ms stereo slices from the music tap's FIFO (already ducked under the
voice). Hellrider talks to it only through thread-safe `call()`s.

Set-up on the user's side (docs/setup.md 8c): create an application + bot
in the Discord Developer Portal, tick the Server Members intent, paste the
token into Settings -> Music, invite the bot with Connect + Speak.

Where the bot sits: it joins a voice channel ONLY when told to - Join now
in the app, "bot join" in a routine, or the deck's bot key (which is "bot
join"). Coming online is not an order: until 2026-10-21 it went straight
into its home channel on every login, so every PC boot (Hellrider starts
with Windows, the power switch stays on) put it in the D&D channel
streaming whatever was playing. Now every run starts *parked*, and only
`join()` un-parks it. Once told, it stays told: dropped by Discord, it
goes back to the channel it was sent to (`wanted`), not to the home
channel. `leave()` parks it again.

`channel_id`, the home channel, is now only where "bot join" goes when it
cannot find you in a voice channel. `enabled` is the power switch
(persisted); the Session routines flip it with "bot on" / "bot off" - it
can be on and the bot still out of every channel, which is the normal state
after a boot.
"""

import asyncio
import logging
import threading
import time

import numpy as np

try:
    import discord
    _AudioBase = discord.AudioSource        # discord.py insists on a real subclass
except Exception:                           # missing / broken install: reported by start()
    discord = None
    _AudioBase = object

log = logging.getLogger("discordbot")

FRAME = 960                      # 20 ms at 48 kHz
DEFAULTS = {"token": None, "enabled": False, "gain_db": 0.0, "follow_user_id": None,
            "channel_id": None, "bitrate_kbps": 0}   # 0 = the channel's own bitrate


def clean(cfg: dict | None) -> dict:
    out = dict(DEFAULTS)
    if isinstance(cfg, dict):
        if "token" in cfg:
            out["token"] = cfg["token"].strip() if isinstance(cfg["token"], str) and cfg["token"].strip() else None
        if "enabled" in cfg:
            out["enabled"] = bool(cfg["enabled"])
        try:
            out["gain_db"] = float(min(12.0, max(-40.0, float(cfg.get("gain_db", 0.0)))))
        except (TypeError, ValueError):
            pass
        for k in ("follow_user_id", "channel_id"):
            v = cfg.get(k)
            out[k] = str(v) if v not in (None, "", 0, "0") else None
        try:
            out["bitrate_kbps"] = int(min(512, max(0, int(cfg.get("bitrate_kbps") or 0))))
        except (TypeError, ValueError):
            pass
    return out


class _TapSource(_AudioBase):
    """discord.AudioSource over the music tap's stereo FIFO."""

    def __init__(self, bot, gain_lin: float):
        self.bot = bot
        self.gain = gain_lin
        self._buf = np.zeros((FRAME, 2), dtype=np.float32)
        self._i16 = np.zeros((FRAME, 2), dtype=np.int16)
        self.frames = 0
        self.starved = 0                 # frames with nothing in the FIFO
        self.quiet = 0                   # frames below -60 dBFS (fed, but silence)

    def is_opus(self) -> bool:
        return False

    def read(self) -> bytes:
        tap = self.bot.tap
        if not tap.stereo_on:            # (re)arm the FIFO from the consumer side: always right,
            tap.stereo_reset()           # whatever an earlier player's stop callback did
            tap.stereo_on = True
        if not tap.stereo_read(self._buf):
            self.starved += 1
        elif float(np.abs(self._buf).max()) < 1e-3:
            self.quiet += 1
        np.multiply(self._buf, self.gain * 32767.0, out=self._buf)
        np.clip(self._buf, -32767.0, 32767.0, out=self._buf)
        self._i16[:] = self._buf
        self.frames += 1
        return self._i16.tobytes()

    def cleanup(self) -> None:
        pass


def _online() -> bool:
    """Can Discord be found at all? (The library gives up if its first login cannot.)"""
    import socket
    try:
        socket.getaddrinfo("discord.com", 443)
        return True
    except OSError:
        return False


class DiscordMusicBot:
    def __init__(self, engine, cfg: dict | None, on_change=None, resume: str | None = None):
        self._engine = engine            # the tap is re-created on engine restart
        self.cfg = clean(cfg)
        self._on_change = on_change or (lambda: None)
        self.version = 0
        self.status = "off"          # off | starting | online | joined | error
        self.error = ""
        self.user = ""               # bot's name
        self.guilds: list[dict] = []  # [{id, name, channels:[{id, name, bitrate, members:[{id,name}]}]}]
        self.joined: dict | None = None   # {guild, channel, bitrate}
        self.source: _TapSource | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._client = None
        self._thread: threading.Thread | None = None
        self._vc = None
        self._join_lock = None           # asyncio.Lock, created on the bot loop
        self.parked = True               # not told to join anything (yet): stays out
        self.wanted: str | None = None   # the channel it was last told to join
        self._stop = threading.Event()
        if self.cfg["enabled"] and self.cfg["token"]:
            self.start(rejoin=resume)

    @property
    def tap(self):
        return self._engine.music

    def fire(self, coro) -> None:
        """Schedule a coroutine on the bot loop without waiting."""
        loop = self._loop
        if loop is None:
            coro.close()
            return
        asyncio.run_coroutine_threadsafe(coro, loop)

    # ------------------------------------------------------------ lifecycle

    def _touch(self):
        self.version += 1
        try:
            self._on_change()
        except Exception:
            pass

    def configure(self, cfg: dict) -> dict:
        before = self.cfg
        self.cfg = clean({**before, **(cfg or {})})
        if self.source is not None:
            self.source.gain = 10 ** (self.cfg["gain_db"] / 20)
        want = self.cfg["enabled"] and bool(self.cfg["token"])
        if want and (not before["enabled"] or before["token"] != self.cfg["token"] or self.status in ("off", "error")):
            self.start()
        elif not want and self.status != "off":
            self.stop()
        # a new home channel is a setting, not an order: it is where the next
        # "bot join" goes, and the bot does not move until then
        self._touch()
        return self.cfg

    def start(self, rejoin: str | None = None):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        # logging in is not an order to join anything - unless it is a restart
        self.parked, self.wanted = (False, str(rejoin)) if rejoin else (True, None)
        self.status, self.error = "starting", ""
        self._thread = threading.Thread(target=self._run, name="discord-bot", daemon=True)
        self._thread.start()
        self._touch()

    def stop(self):
        self._stop.set()
        loop, client = self._loop, self._client
        if loop is not None and client is not None:
            try:
                fut = asyncio.run_coroutine_threadsafe(client.close(), loop)
                fut.result(timeout=8)
            except Exception:
                pass
        if self._thread:
            self._thread.join(timeout=10)
        self._thread = None
        self._vc = None
        self.joined = None
        self.tap.stereo_on = False
        self._follow()
        self.status = "off"
        self._touch()

    def _follow(self):
        """The bot left: close the tap unless something else needs it."""
        try:
            threading.Thread(target=self._engine.follow_music, name="music-follow", daemon=True).start()
        except Exception:
            pass

    def restart(self) -> None:
        """Log out and in again, and go back into the channel it was in."""
        back = self.wanted if not self.parked else None
        if self._thread:
            self.stop()
        self.start(rejoin=back)

    def resume(self, channel_id: str | None) -> None:
        """After a restart of Hellrider: be back in this channel once online."""
        if channel_id:
            self.parked, self.wanted = False, str(channel_id)

    def call(self, coro, timeout=15.0):
        """Run a coroutine on the bot loop from any thread; returns its result
        or raises. Used by the API and the session routines."""
        if self._loop is None:
            coro.close()
            raise RuntimeError("bot is not running")
        try:
            return asyncio.run_coroutine_threadsafe(coro, self._loop).result(timeout=timeout)
        except TimeoutError:
            raise RuntimeError(f"the bot did not answer within {timeout:.0f} s")

    def wait_online(self, timeout: float = 30.0) -> None:
        """Block until the bot is online (or joined); raises on error/timeout.
        For callers that just switched it on (session routines)."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.status in ("online", "joined"):
                return
            if self.status == "error":
                raise RuntimeError(self.error or "bot error")
            if self.status == "off" and not self._thread:
                raise RuntimeError("bot is off")
            time.sleep(0.2)
        raise RuntimeError(f"bot did not come online within {timeout:.0f} s")

    def _run(self):
        if discord is None:
            self.status, self.error = "error", "discord.py is not installed (run install.bat)"
            self._touch()
            return
        intents = discord.Intents.none()
        intents.guilds = True
        intents.voice_states = True
        intents.members = True           # names of people in voice (privileged: tick it in the portal)
        client = discord.Client(intents=intents)
        bot = self

        @client.event
        async def on_ready():
            bot.user = str(client.user)
            bot.status, bot.error = "online", ""
            bot._refresh_guilds()
            log.info("discord bot online as %s (%d server(s))", bot.user, len(client.guilds))
            bot._touch()
            bot._join_lock = asyncio.Lock()
            await bot._settle()

        @client.event
        async def on_voice_state_update(member, before, after):
            bot._refresh_guilds()
            bot._touch()
            if client.user and member.id == client.user.id:
                if after.channel is None:           # the bot got kicked / dropped (or left)
                    bot.joined = None
                    bot.tap.stereo_on = False
                    bot._follow()
                    bot._touch()
                    if bot.wanted and not bot.parked:    # it was told to be there
                        await asyncio.sleep(3.0)
                        await bot._settle()
                return
            fid = bot.cfg["follow_user_id"]
            if fid and str(member.id) == fid and not bot.cfg["channel_id"]:
                await bot._settle()

        @client.event
        async def on_guild_join(guild):
            bot._refresh_guilds(); bot._touch()
            await bot._settle()

        self._client = client
        loop = asyncio.new_event_loop()
        self._loop = loop
        asyncio.set_event_loop(loop)
        try:
            while not self._stop.is_set() and not _online():     # right after Windows starts
                self._stop.wait(3.0)
            if not self._stop.is_set():
                loop.run_until_complete(client.start(self.cfg["token"]))
        except discord.LoginFailure:
            self.status, self.error = "error", "Discord rejected the bot token"
        except discord.PrivilegedIntentsRequired:
            self.status, self.error = "error", ("Turn on 'Server Members Intent' for the bot in the "
                                                "Developer Portal (Bot -> Privileged Gateway Intents)")
        except Exception as e:
            if not self._stop.is_set():
                self.status, self.error = "error", f"bot stopped: {e}"
                log.error("discord bot: %s", e)
        finally:
            try:
                loop.run_until_complete(loop.shutdown_asyncgens())
            except Exception:
                pass
            loop.close()
            self._loop = None
            self._client = None
            self._vc = None
            self.joined = None
            self.tap.stereo_on = False
            self._follow()
            if self.status != "error":
                self.status = "off"
            self._touch()

    # ------------------------------------------------------------ voice

    def _refresh_guilds(self):
        c = self._client
        if c is None:
            return
        out = []
        for g in c.guilds:
            chans = []
            for ch in g.voice_channels:
                chans.append({"id": str(ch.id), "name": ch.name, "bitrate": ch.bitrate,
                              "members": [{"id": str(m.id), "name": m.display_name}
                                          for m in ch.members if not m.bot]})
            out.append({"id": str(g.id), "name": g.name, "channels": chans})
        self.guilds = out

    def _find_channel(self, channel_id: str):
        c = self._client
        if c is None:
            return None
        ch = c.get_channel(int(channel_id))
        return ch

    async def _settle(self):
        """Be where it was last TOLD to be. Called on login, after a drop and
        when the followed user moves. A bot that has not been told to join
        anything in this run - just started, or left on purpose - stays out:
        it never walks into a voice channel by itself."""
        if self.parked or not self.wanted:
            return
        if self.cfg["follow_user_id"] and not self.cfg["channel_id"]:
            await self._follow_now()         # told "join me": keeps following
            return
        if self._vc is None or not self._vc.is_connected() or \
                str(self._vc.channel.id) != self.wanted:
            await self.join(self.wanted)

    async def _follow_now(self):
        """Join the channel the followed user is in (or leave if they left)."""
        fid = self.cfg["follow_user_id"]
        c = self._client
        if not fid or c is None:
            return
        target = None
        for g in c.guilds:
            for ch in g.voice_channels:
                if any(str(m.id) == fid for m in ch.members):
                    target = ch
                    break
            if target:
                break
        if target is None:
            if self._vc is not None:
                await self.leave()
            return
        if self._vc is None or self._vc.channel.id != target.id:
            await self.join(str(target.id))

    async def join(self, channel_id: str) -> str | None:
        ch = self._find_channel(channel_id)
        if ch is None or not isinstance(ch, discord.VoiceChannel):
            return "unknown voice channel"
        if self._join_lock is None:
            self._join_lock = asyncio.Lock()
        self.parked = False                  # the one place it is told to be somewhere
        self.wanted = str(channel_id)
        # a join already in progress (on_ready settling into the home channel
        # while a routine says "bot join") is waited for, not refused; the
        # second pass then finds the bot in place and returns at once
        async with self._join_lock:
            return await self._join(ch)

    async def _join(self, ch) -> str | None:
        try:
            # a stale/half-open client from an earlier attempt blocks a new connect
            vc = ch.guild.voice_client
            if vc is not None and not vc.is_connected():
                try:
                    await vc.disconnect(force=True)
                except Exception:
                    pass
                vc = None
            if vc is not None:
                self._vc = vc
                if vc.channel.id != ch.id:
                    await vc.move_to(ch)
                    await asyncio.sleep(0.5)
                if vc.is_playing() and self.joined and self.joined.get("channel_id") == str(ch.id):
                    return None                 # already there and playing
            else:
                self._vc = await ch.connect(timeout=30.0, reconnect=True, self_deaf=True)
            kbps = self.cfg["bitrate_kbps"] or max(8, min(512, ch.bitrate // 1000))
            if self._vc.is_playing():
                self._vc.stop()
                await asyncio.sleep(0.1)
            self.source = _TapSource(self, 10 ** (self.cfg["gain_db"] / 20))
            self.tap.stereo_reset()
            self.tap.stereo_on = True
            await asyncio.get_running_loop().run_in_executor(None, self._engine.follow_music)   # the tap opens
            self._vc.play(self.source, application="audio", bitrate=kbps, fec=True,
                          expected_packet_loss=0.05, bandwidth="full", signal_type="music",
                          after=self._after_play)
            self.joined = {"guild": ch.guild.name, "channel": ch.name, "bitrate": kbps,
                           "channel_id": str(ch.id)}
            self.status = "joined"
            log.info("discord bot joined %s / %s, stereo opus %d kbps", ch.guild.name, ch.name, kbps)
            self._touch()
            return None
        except Exception as e:
            log.error("discord bot join failed: %s", e)
            self.error = f"could not join: {e}"
            self._touch()
            return self.error

    def _after_play(self, err):
        # NOTE: this runs on the OLD player's thread, possibly after a new player
        # has already started - it must not touch shared state (an earlier
        # version switched the FIFO off here and silenced the new player).
        if err:
            log.error("discord bot player stopped: %s", err)
            self.error = f"player stopped: {err}"
            if self.wanted:
                self.fire(self._settle())    # parked or not told: does nothing
        self._touch()

    async def leave(self) -> None:
        """Leave the voice channel and stay out (parked) until join()."""
        self.parked = True
        self.wanted = None
        vc, self._vc = self._vc, None
        self.tap.stereo_on = False
        self.joined = None
        self._follow()
        if vc is not None:
            try:
                vc.stop()
                await vc.disconnect(force=True)
            except Exception:
                pass
        if self.status == "joined":
            self.status = "online"
        self._touch()

    # ------------------------------------------------------------ view

    def snapshot(self) -> dict:
        return {
            "configured": bool(self.cfg["token"]), "enabled": self.cfg["enabled"],
            "status": self.status, "error": self.error, "user": self.user,
            "joined": self.joined, "guilds": self.guilds, "parked": self.parked,
            "channel_id": self.cfg["channel_id"], "bitrate_kbps": self.cfg["bitrate_kbps"],
            "follow_user_id": self.cfg["follow_user_id"], "gain_db": self.cfg["gain_db"],
            "frames": self.source.frames if self.source else 0,
            "starved": self.source.starved if self.source else 0,
            "quiet": self.source.quiet if self.source else 0,
        }
