"""Music tap: what Hellrider's YouTube Music player plays goes to Discord.

The player plays on the GoXLR's Music channel, at full level, so the GoXLR's
Music fader is what the user hears. The bot gets its copy from Windows before
that: proctap.py records the player's own processes, not a channel, so no
fader, mute button or other program on that channel ever reaches Discord. Two
channels all the way.

The tap is open while the bot is in a voice channel. The music **ducks** for
the listeners: it dips by `duck_db` while the voice is above
`duck_threshold_db` and recovers with a musical release.

Clocking: Windows' sound engine writes, the bot reads 20 ms at a time by the
PC's clock, and the two drift apart by some samples a second. A small
reserve (TARGET) takes up the unevenness; when it has grown or shrunk by
10 ms, 5 ms are skipped or repeated under a crossfade of a whole slice, which
at such a drift happens a few times an hour and is not heard.
"""

import logging
import math
import os
import threading
import time

import numpy as np

from .. import SR
from . import eq

log = logging.getLogger("music")

DEFAULTS = {
    "duck_enabled": True,
    "duck_db": -8.0,             # how far the music dips under the voice
    "duck_threshold_db": -42.0,  # voice RMS that counts as "speaking"
}
DUCK_ATTACK_S = 0.03
DUCK_HOLD_S = 0.35
DUCK_RELEASE_S = 0.9
TARGET = SR * 60 // 1000         # frames in reserve between the two clocks
SLIP_AT = SR * 10 // 1000        # so far off (on average) = put it right...
SLIP = SR * 5 // 1000            # ...by this much at a time
LATE_S = 0.25                    # a change of the page's level is in the sound within this


def clean(cfg: dict | None) -> dict:
    out = dict(DEFAULTS)
    if isinstance(cfg, dict):
        if "duck_enabled" in cfg:
            out["duck_enabled"] = bool(cfg["duck_enabled"])
        for k, lo, hi in (("duck_db", -30.0, 0.0), ("duck_threshold_db", -70.0, -10.0)):
            if k in cfg:
                try:
                    v = float(cfg[k])
                    if math.isfinite(v):
                        out[k] = min(hi, max(lo, v))
                except (TypeError, ValueError):
                    pass
    return out


class MusicTap:
    """Owns the recording of the player, the bot's reserve and the ducking."""

    def __init__(self, block: int, cfg: dict | None = None):
        self.block = block
        self.pid_of = lambda: 0      # the player's process, 0 = it is not there (main sets it)
        # Without a GoXLR the page itself plays at the user's level, and the
        # bot's copy undoes that. 1 = nothing to undo.
        self.comp = 1.0
        self._comps: list[tuple] = []            # (until when, an older one that may still be in the sound)
        self._comp_now = 1.0
        self.eq = eq.Undo()          # takes the user's EQ out of the bot's copy
        self._tap = None             # proctap.ProcessTap
        self.state = "off"           # off | running | missing | error
        self.error = ""
        self.level = 0.0             # RMS of what comes in
        self.duck_gain = 1.0         # current duck envelope (linear)
        self._hold_until = 0.0
        self._lock = threading.Lock()
        self._cap = SR                          # ~1 s
        self._buf = np.zeros((self._cap, 2), dtype=np.float32)
        self._w = 0                             # producer (recording thread)
        self._r = 0                             # consumer (bot player thread)
        self._flowing = False
        self._fill = float(TARGET)              # the reserve, averaged over a second
        self.stereo_on = False                  # the bot is playing: keep the reserve fed
        self.underruns = 0
        self.slips = 0
        self.drops = 0
        self.configure(cfg)

    # ------------------------------------------------------------ config

    def undo_level(self, level: float) -> None:
        """The page plays at this level from about now (0-1, never 0)."""
        new = 1.0 / max(1e-4, min(1.0, float(level)))
        if new != self.comp:
            self._comps = [c for c in self._comps if c[0] > time.monotonic()] + [(time.monotonic() + LATE_S, self.comp)]
            self.comp = new

    def _undo(self) -> float:
        """What to multiply by at this moment. The new level is in the sound a
        little later than it was asked for: until then the smaller one counts,
        so a change is a short dip for the listeners and never a blast."""
        if self._comps:
            now = time.monotonic()
            self._comps = [c for c in self._comps if c[0] > now]
        return min([self.comp, *(c[1] for c in self._comps)])

    def configure(self, cfg: dict | None) -> None:
        self.cfg = c = clean(cfg)
        self.duck_floor = 10.0 ** (c["duck_db"] / 20.0) if c["duck_enabled"] else 1.0
        self.duck_thr = 10.0 ** (c["duck_threshold_db"] / 20.0)
        bs = self.block / SR
        self._ca = math.exp(-bs / DUCK_ATTACK_S)
        self._cr = math.exp(-bs / DUCK_RELEASE_S)

    # ------------------------------------------------------------ the recording

    def wanted(self) -> bool:
        return bool(self.stereo_on)

    def start(self) -> bool:
        self.stop()
        pid = self.pid_of()
        if not pid:
            self.state, self.error = "missing", "The music player is still starting"
            return False
        try:
            if os.name != "nt":
                raise OSError("one program can only be recorded on Windows")
            from .proctap import ProcessTap
            tap = ProcessTap(pid, self.hear)
        except OSError as e:
            if str(e) != self.error:
                log.error("music: %s", e)
            self.state, self.error = "error", str(e)
            return False
        with self._lock:
            self._tap = tap
        self.state, self.error = "running", ""
        log.info("music tap: recording the player (process %d), duck %s", pid,
                 f"{self.cfg['duck_db']:.0f} dB" if self.cfg["duck_enabled"] else "off")
        return True

    def stop(self) -> None:
        with self._lock:
            tap, self._tap = self._tap, None
        if tap is not None:
            tap.close()
        if self.state == "running":
            self.state = "off"

    def alive(self) -> bool:
        """Recording, and recording the player there is now."""
        tap = self._tap
        return tap is not None and tap.alive and tap.pid == self.pid_of()

    # ------------------------------------------------------------ in (recording thread)

    def hear(self, x: np.ndarray) -> None:
        """Frames x 2, only good during the call."""
        n = len(x)
        was, self._comp_now = self._comp_now, self._undo()
        if was != 1.0 or self._comp_now != 1.0:
            x = x * np.linspace(was, self._comp_now, n, dtype=np.float32)[:, None]
        x = self.eq.hear(x)
        self.level = math.sqrt(float(np.dot(x[:, 0], x[:, 0]) + np.dot(x[:, 1], x[:, 1])) / max(1, 2 * n))
        if not self.stereo_on:
            return
        if self._w - self._r + n > self._cap - SR // 50:     # nobody reads; keep clear of what is being read
            self.drops += 1
            return
        w = self._w % self._cap
        first = min(n, self._cap - w)
        self._buf[w:w + first] = x[:first]
        if first < n:
            self._buf[:n - first] = x[first:]
        self._w += n                             # last: now it may be read

    # ------------------------------------------------------------ out (bot player thread)

    def _copy(self, at: int, out: np.ndarray) -> None:
        r = at % self._cap
        first = min(len(out), self._cap - r)
        out[:first] = self._buf[r:r + first]
        if first < len(out):
            out[first:] = self._buf[:len(out) - first]

    def _over(self, out: np.ndarray, at: int) -> None:
        """`out` turns, over its whole length, into what is at `at`."""
        b = np.empty_like(out)
        self._copy(at, b)
        up = np.linspace(0.0, 1.0, len(out), dtype=np.float32)[:, None]
        out += (b - out) * up

    def stereo_read(self, out: np.ndarray) -> bool:
        """Fill `out` (frames x 2) for the bot. False = there was nothing."""
        n = len(out)
        there = self._w - self._r
        if not self._flowing:
            if there < TARGET + n:               # first a reserve
                out[:] = 0.0
                return False
            self._flowing, self._fill = True, float(TARGET)
            self._r = self._w - TARGET - n
            there = TARGET + n
            self._copy(self._r, out)
            out *= np.linspace(0.0, 1.0, n, dtype=np.float32)[:, None]
        elif there < n:                          # it stopped: out with what is left, softly
            self._flowing = False
            self.underruns += 1
            out[:] = 0.0
            if there > 0:
                self._copy(self._r, out[:there])
                out[:there] *= np.linspace(1.0, 0.0, there, dtype=np.float32)[:, None]
            self._r += there
            out *= self.duck_gain
            return there > 0
        else:
            self._copy(self._r, out)
        left = there - n
        self._fill += 0.02 * (left - self._fill)
        jump = 0
        if left > self._cap // 3:                # the bot stood still for a moment: catch up at once
            jump = left - TARGET
        elif self._fill - TARGET > SLIP_AT and left > SLIP:
            jump = SLIP
        elif self._fill - TARGET < -SLIP_AT and self._r >= SLIP:
            jump = -SLIP
        if jump:
            self._over(out, self._r + jump)
            self._fill = self._fill - jump if abs(jump) == SLIP else float(TARGET)
            self.slips += 1
        self._r += n + jump
        out *= self.duck_gain
        return True

    def stereo_reset(self) -> None:
        self._r = self._w
        self._flowing = False

    # ------------------------------------------------------------ ducking (broadcast callback)

    def duck(self, voice: np.ndarray) -> None:
        """Move the duck envelope along by one block of the voice. The bot
        applies it; the music itself never comes near the microphone."""
        if not self.stereo_on:
            return
        v = math.sqrt(float(np.dot(voice, voice)) / max(1, len(voice)))
        now = time.monotonic()
        if v >= self.duck_thr:
            self._hold_until = now + DUCK_HOLD_S
            target = self.duck_floor
        elif now < self._hold_until:
            target = self.duck_floor
        else:
            target = 1.0
        c = self._ca if target < self.duck_gain else self._cr
        self.duck_gain = target + (self.duck_gain - target) * c

    def snapshot(self) -> dict:
        return {
            "state": self.state, "error": self.error,
            "level": round(self.level, 5) if self._tap is not None else 0.0,
            "duck_db": round(20.0 * math.log10(max(self.duck_gain, 1e-6)), 1),
            "comp_db": round(20.0 * math.log10(self.comp), 1),
            "underruns": self.underruns, "slips": self.slips, "drops": self.drops,
        }
