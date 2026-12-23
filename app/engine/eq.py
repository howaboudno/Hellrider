"""The equalizer's arithmetic, and undoing it for the listeners.

The EQ is ten bands in the player's own page (shell/player.js, Web Audio's
"peaking" filters, which are the RBJ cookbook's), so it changes what the user
hears. The bot's copy is recorded behind that page, so MusicTap turns every
band back: the same filter with its two halves swapped is its exact opposite,
and what comes out is the song as it was.

Boosting a band can push a loud song over full scale, which crackles. So the
page first turns everything down by as much as the highest point of the whole
curve (`headroom`); that too is undone here.

A change slides in over RAMP_S on both sides. The page says when it begins,
and on one PC the two clocks are the same one; the sound arrives here LATE_S
later. That leaves a few hundredths of a second of doubt, which at this pace
is a fraction of a dB for a moment.
"""

import math
import time

import numpy as np

BANDS = (31.25, 62.5, 125.0, 250.0, 500.0, 1000.0, 2000.0, 4000.0, 8000.0, 16000.0)     # as in shell/player.js
Q = 1.41
RATE = 48000                     # the page's sound graph runs at this rate, whatever the device does
LIMIT = 12.0                     # dB, both ways
LATE_S = 0.04
FLAT = (0.0,) * len(BANDS)


def clean(gains) -> list[float]:
    """Ten numbers in dB. Raises ValueError."""
    if not isinstance(gains, (list, tuple)) or len(gains) != len(BANDS):
        raise ValueError(f"an EQ has {len(BANDS)} bands")
    out = []
    for g in gains:
        if isinstance(g, bool) or not isinstance(g, (int, float)) or not math.isfinite(g):
            raise ValueError("a band is a number of dB")
        out.append(round(max(-LIMIT, min(LIMIT, float(g))), 1))
    return out


def sections(gains) -> np.ndarray:
    """The bands as second-order sections, b0 b1 b2 a0 a1 a2 (not yet divided by a0)."""
    w = 2 * np.pi * np.array(BANDS) / RATE
    alpha, a = np.sin(w) / (2 * Q), 10.0 ** (np.asarray(gains, dtype=float) / 40.0)
    c = -2 * np.cos(w)
    return np.stack([1 + alpha * a, c, 1 - alpha * a, 1 + alpha / a, c, 1 - alpha / a], axis=1)


def headroom(gains) -> float:
    """What to multiply by first, so that no tone comes out louder than it went in (at most 1)."""
    f = np.geomspace(20.0, 20000.0, 600)
    z = np.exp(-2j * np.pi * f / RATE)[:, None] ** np.arange(3)
    s = sections(gains)
    peak = np.abs(np.prod((z @ s[:, :3].T) / (z @ s[:, 3:].T), axis=1)).max()
    return float(1.0 / max(1.0, peak))


class Undo:
    """Takes the EQ out of what is recorded. `follow` from any thread, `hear` from the recording's."""

    def __init__(self):
        self._said = None                      # what the page said last
        self._plan = (0.0, 0.0, FLAT, 1.0, FLAT, 1.0)      # begins, lasts, from (bands, headroom), to (bands, headroom)
        self._state = np.zeros((len(BANDS), 2, 2))
        self._for = None                       # the bands and the opposite filters made for them
        self._pre = 1.0
        self._sos = None

    def follow(self, said: dict | None) -> None:
        """What the page does: {"start": when it begins (s since 1970), "ramp": s,
        "from": [bands, headroom], "to": [bands, headroom]}; None = it has no EQ."""
        if said == self._said:
            return
        self._said = said
        if said is None:
            self._plan = (0.0, 0.0, FLAT, 1.0, FLAT, 1.0)
            return
        (g0, p0), (g1, p1) = said["from"], said["to"]
        self._plan = (float(said["start"]) + LATE_S, float(said["ramp"]), tuple(g0), float(p0), tuple(g1), float(p1))

    def _at(self, t: float) -> tuple:
        start, lasts, g0, p0, g1, p1 = self._plan
        x = 1.0 if t >= start + lasts else 0.0 if t <= start else (t - start) / lasts
        if x == 1.0:
            return g1, p1
        return tuple(a + (b - a) * x for a, b in zip(g0, g1)), p0 + (p1 - p0) * x

    def hear(self, x: np.ndarray, now: float | None = None) -> np.ndarray:
        """Frames x 2 -> the same without the EQ."""
        gains, pre = self._at((time.time() if now is None else now) - len(x) / RATE / 2)
        if gains == FLAT and pre == 1.0 and self._pre == 1.0 and self._for in (None, FLAT):
            return x
        from scipy.signal import sosfilt
        if gains != self._for:
            s = sections(gains)
            back = np.concatenate([s[:, 3:], s[:, :3]], axis=1)
            self._sos, self._for = back / back[:, 3:4], gains
        y, self._state = sosfilt(self._sos, x, axis=0, zi=self._state)
        was, self._pre = self._pre, pre
        up = 1.0 / pre if was == pre else np.linspace(1.0 / was, 1.0 / pre, len(x))[:, None]
        if gains == FLAT and pre == 1.0:       # out again: nothing left to undo from the next piece on
            self._state = np.zeros_like(self._state)
        return (y * up).astype(np.float32)
