"""How loud the user hears the music.

The level in Hellrider is the player's: the page plays at it, and the bot's
copy undoes it (engine/music.py), so the listeners hear no difference. On a
GoXLR channel that channel's fader comes on top, on its own: 40 % here is what
the user gets with the fader all the way up. YouTube Music's own volume button
stays at 100 %.

Mute is the GoXLR's on such a channel, the one its mute button lights up for,
and the page's own without one.

"You hear" on screen, the deck's music knob, the hotkeys and the music's row
in the Mixer all come through here.
"""

import logging
import threading
import time

log = logging.getLogger("music")

HOME = "Music"                    # the GoXLR channel the music plays on
SILENT = 1e-4                     # muted is not silent but inaudible, so that the listeners' copy can be brought back whole
STEP, STEP_S = 1.12, 0.04         # a change slides, 1 dB at a time: the bot's copy follows a moment later (engine/music.py)
CHANNELS = ("Music", "Game", "System", "Chat", "Sample")      # GoXLR channels Windows can play on


def channel_of(device: str) -> str | None:
    """'Music (TC-HELICON GoXLR Mini)' -> 'Music'; None if that is no GoXLR channel."""
    name = (device or "").strip()
    if name == HOME:
        return HOME
    first = name.split(" (", 1)[0].strip()
    return first if "goxlr" in name.lower() and first in CHANNELS else None


class OwnLevel:
    def __init__(self, player, tap_of, cfg: dict | None = None, goxlr=None):
        """tap_of() -> the music tap of the moment; cfg: {"level", "muted", "apart"} as last saved."""
        cfg = cfg or {}
        self.player = player                  # player.Player
        self.tap_of = tap_of
        self.goxlr = goxlr                    # goxlr.GoXLRLink / goxlr_native.link.NativeLink
        self.on_change = lambda: None
        self.volume = max(0, min(100, int(cfg.get("level", 60))))
        self.muted = bool(cfg.get("muted"))   # the page's, where no GoXLR channel has a mute
        # before 4.16 the page played at 100 % on a GoXLR channel: it goes on like that until the user turns it
        self.apart = bool(cfg.get("apart"))
        self._before = 50                     # the GoXLR's level from before a mute that had to be a zero
        self._sent = self._goal = None
        self._sliding = False
        self._lock = threading.Lock()

    def saved(self) -> dict:
        return {"level": self.volume, "muted": self.muted, "apart": self.apart}

    def channel(self) -> str | None:
        """The GoXLR channel that carries the music now; None = it plays somewhere else."""
        g = self.goxlr
        if g is None or not g.connected or self.player.missing:
            return None
        ch = channel_of(self.player.output)
        return ch if ch and g.level(ch) is not None else None

    def get(self) -> dict:
        """{"volume": 0-100, "muted", "on": the GoXLR channel or "", "fader": that channel's volume or None}"""
        ch = self.channel()
        got = self.goxlr.level(ch) if ch else None
        if got:
            return {"volume": self.volume if self.apart else 100, "muted": got[1] or got[0] == 0 or self.apart and self.volume == 0,
                    "on": ch, "fader": got[0]}
        return {"volume": self.volume, "muted": self.muted or self.volume == 0, "on": "", "fader": None}

    def set(self, volume) -> str | None:
        """-> what went wrong, or None."""
        volume = max(0, min(100, int(round(float(volume)))))
        self.volume = volume
        if self.channel():
            self.apart = True
        else:
            self.muted = False
        self.keep()
        self.on_change()
        return None

    def mute(self, on: bool | None = None) -> str | None:
        """On, off, or (None) the other way round. Only for the user: the listeners hear on."""
        now = self.get()
        on = (not now["muted"]) if on is None else bool(on)
        if on == now["muted"]:
            return None
        ch = now["on"]
        if not ch:
            self.muted = on
            if not on and self.volume == 0:
                self.volume = 50
            self.keep()
            self.on_change()
            return None

        if not on and self.apart and self.volume == 0:
            self.set(50)

        def go():
            pressed = self.goxlr.set_muted(ch, on)       # False: on no fader, so no mute button either
            if on and not pressed:
                self._before = now["fader"] or 50
                self.goxlr.set_level(ch, 0)
            elif not on and now["fader"] == 0:
                self.goxlr.set_level(ch, self._before)
        return self._try(go)

    @staticmethod
    def _try(f) -> str | None:
        try:
            f()
        except (RuntimeError, OSError, ValueError) as e:
            return str(e) or "the GoXLR did not answer"
        return None

    def keep(self) -> None:
        """Have the page play at the level it should. Called whenever the player,
        its device or the GoXLR changes."""
        with self._lock:
            now = self.get()
            silent = self.muted and not now["on"]             # a GoXLR channel mutes by itself
            self._goal = max(SILENT, 0.0 if silent else now["volume"] / 100)
            if self._sent is None or min(self._goal, self._sent) <= SILENT:
                self._put(self._goal)
            elif self._goal != self._sent and not self._sliding:
                self._sliding = True
                threading.Thread(target=self._slide, name="music-level", daemon=True).start()

    def _put(self, level: float) -> None:
        if level != self._sent:
            self._sent = level
            self.tap_of().undo_level(level)
            self.player.set_level(level)

    def _slide(self) -> None:
        while True:
            with self._lock:
                goal, at = self._goal, self._sent
                self._put(min(goal, at * STEP) if goal > at else max(goal, at / STEP))
                if self._sent == self._goal:
                    self._sliding = False
                    return
            time.sleep(STEP_S)
