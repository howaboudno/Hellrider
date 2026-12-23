"""How loud the user hears the music: one level, wherever it is really set.

The music plays on a GoXLR channel at full level, and that channel's volume
in the GoXLR is the user's own level: the same one the fader moves. Without a
GoXLR (or with the music sent to another device in the Mixer) the page plays
at that level instead, and the bot's copy undoes it (engine/music.py). Either
way the listeners hear no difference. YouTube Music's own volume button stays
at 100 %.

"You hear" on screen, the deck's music knob, the hotkeys and the music's row
in the Mixer all come through here.
"""

import logging
import threading

log = logging.getLogger("music")

HOME = "Music"                    # the GoXLR channel the music plays on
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
        """tap_of() -> the music tap of the moment; cfg: {"level", "muted"} as last saved."""
        cfg = cfg or {}
        self.player = player                  # player.Player
        self.tap_of = tap_of
        self.goxlr = goxlr                    # goxlr.GoXLRLink / goxlr_native.link.NativeLink
        self.on_change = lambda: None
        self.volume = max(0, min(100, int(cfg.get("level", 60))))     # the page's, where that counts
        self.muted = bool(cfg.get("muted"))
        self._before = 50                     # the GoXLR's level from before a mute that had to be a zero
        self._sent = None
        self._lock = threading.Lock()

    def saved(self) -> dict:
        return {"level": self.volume, "muted": self.muted}

    def channel(self) -> str | None:
        """The GoXLR channel that carries the music now; None = the page's own level counts."""
        g = self.goxlr
        if g is None or not g.connected or self.player.missing:
            return None
        ch = channel_of(self.player.output)
        return ch if ch and g.level(ch) is not None else None

    def get(self) -> dict:
        """{"volume": 0-100, "muted", "on": the GoXLR channel, or "" for the page}"""
        ch = self.channel()
        got = self.goxlr.level(ch) if ch else None
        if got:
            return {"volume": got[0], "muted": got[1] or got[0] == 0, "on": ch}
        return {"volume": self.volume, "muted": self.muted or self.volume == 0, "on": ""}

    def set(self, volume) -> str | None:
        """-> what went wrong, or None."""
        volume = max(0, min(100, int(round(float(volume)))))
        ch = self.channel()
        if ch:
            return self._try(lambda: self.goxlr.set_level(ch, volume))
        self.volume, self.muted = volume, False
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

        def go():
            pressed = self.goxlr.set_muted(ch, on)       # False: on no fader, so no mute button either
            if on and not pressed:
                self._before = now["volume"] or 50
                self.goxlr.set_level(ch, 0)
            elif not on and now["volume"] == 0:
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
        """Have the page play at the level it should: full while a GoXLR channel is
        in charge. Called whenever the player, its device or the GoXLR changes."""
        with self._lock:
            now = self.get()
            # muted is not silent but inaudible, so that the listeners' copy can be brought back whole
            level = 1.0 if now["on"] else max(1e-4, 0.0 if now["muted"] else now["volume"] / 100)
            if level != self._sent:
                self._sent = level
                self.player.set_level(level)
                self.tap_of().undo_level(level)
