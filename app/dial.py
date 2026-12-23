"""A knob's value, owned by Hellrider while somebody is turning it.

Why this exists: a deck knob sends one small delta per detent, and twenty
detents arrive in well under a second. The first version answered each one
with `set(read() + delta)`. For the music that `read()` is YouTube Music's
volume as of Hellrider's last poll - up to a second old while it plays,
2.5 s when paused - so every detent of a fast spin read the SAME number
and wrote "that + 2". Twenty clicks moved the volume by 2.

So a Dial keeps its own target while it is being turned: a delta is added
to the last value *asked for*, under a lock. Every detent counts, in the
order it arrived.

When is `read()` the truth again? Not after a fixed time: measured on
2026-10-17, YouTube Music took 49 at once and went on REPORTING 30 for more
than five seconds. A clock-based handover would have read that 30 and
dropped the volume back. So the own target stands until the reading shows
the value that was actually written. While it shows something we already
know to be stale - the value before the spin, or one of our own earlier
writes - the reading has simply not caught up. Any other value means
somebody changed it elsewhere (YouTube Music's slider, the app), and that
wins at once.

Writing is separate from turning. A synchronous target (Hellrider's own
gains) is written inside the lock, so read-modify-write cannot interleave.
A slow one (the music player's page, a GoXLR) is written at most once per `gap` seconds, always with the latest
total, from one writer at a time - so a fast spin costs a handful of
commands and the last one sent is always the last value turned to.

Every step is logged to logs/dial.log with millisecond timestamps: the
endpoint logs what arrived, `turn` logs what it was added to, and the writer
logs what actually reached the target.
"""

import logging
import logging.handlers
import math
import re
import threading
import time

from . import paths

log = logging.getLogger("dial")

# a target may refuse with "Rate limit exceeded, retry in 1 second"
RATE_LIMITED = re.compile(r"rate.?limit", re.I)
RETRY_AFTER = re.compile(r"retry in (\d+(?:\.\d+)?) ?s", re.I)
RETRIES = 5                    # then give up until the knob moves again


def setup_dial_log() -> None:
    """logs/dial.log: one line per detent, millisecond timestamps, rotated.
    Kept out of hellrider.log - a busy knob would drown everything else."""
    if any(isinstance(h, logging.handlers.RotatingFileHandler) for h in log.handlers):
        return
    paths.ensure_dirs()
    fh = logging.handlers.RotatingFileHandler(
        paths.LOG_FILE.with_name("dial.log"), maxBytes=1_000_000, backupCount=2,
        encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s.%(msecs)03d  %(message)s",
                                      "%Y-%m-%d %H:%M:%S"))
    log.addHandler(fh)
    log.setLevel(logging.INFO)
    log.propagate = False


class DialError(RuntimeError):
    """Nothing to turn: the target is not there (YouTube Music closed...)."""


class Dial:
    def __init__(self, name: str, read, write, lo: float, hi: float, *,
                 settle: float = 0.0, gap: float = 0.0, whole: bool = False,
                 patience: float = 15.0):
        """read() -> current value or None; write(v) -> error string or None.
        settle: how long the own target outranks read() after the last turn,
            whatever the reading says (mid-spin).
        gap: least seconds between writes (0 = write inside the turn).
        whole: the target only takes integers (YouTube Music's percent).
        patience: how long to wait for the reading to catch up with a write
            before believing it anyway."""
        self.name = name
        self.read = read
        self.write = write
        self.lo, self.hi = lo, hi
        self.settle = settle
        self.gap = gap
        self.whole = whole
        self.patience = patience
        self._stale: set[float] = set()        # readings known to be behind us
        self._lock = threading.RLock()         # the value (re-entered by a locked write)
        self._writing = threading.Lock()       # one writer at a time
        self._target: float | None = None
        self._touched = 0.0                    # monotonic time of the last turn
        self._written: float | None = None     # what the target last accepted
        self._last_write = 0.0
        self._timer: threading.Timer | None = None
        self._turns_since_write = 0
        self._refused = 0                      # rate-limit refusals in a row
        self._not_before = 0.0                 # the server asked us to wait until then
        self._stuck = False                    # a write failed for good; wait for a turn

    def _clamp(self, v: float) -> float:
        return max(self.lo, min(self.hi, v))

    def shown(self, v: float) -> float:
        return float(round(v)) if self.whole else v

    def turn(self, delta: float | None = None, to: float | None = None,
             tag: str = "") -> float:
        """Add a delta (or jump to a value) and return the new value."""
        if not math.isfinite(float(to if to is not None else delta)):
            raise ValueError("not a number")          # it would come out as the loudest
        with self._lock:
            now = time.monotonic()
            age = now - self._touched
            reading = self.read()
            seen = None if reading is None else self.shown(float(reading))
            if seen is not None and seen == self._written:
                self._stale.clear()             # the target has caught up with us
            base = None
            if self._target is not None:
                if self._timer is not None:
                    base, source = self._target, "own target, a write is due"
                elif age < self.settle:
                    base, source = self._target, f"own target, {age:.2f} s old"
                elif (seen in self._stale and self._written != seen
                      and now - self._last_write < self.patience):
                    base, source = self._target, f"own target, reading {seen:g} not caught up"
            if base is None:
                if reading is None:
                    raise DialError(f"{self.name} is not available")
                base, source = float(reading), "read"
                self._stale = {seen}            # what a lagging reading will look like
            new = self._clamp(float(to) if to is not None else base + float(delta))
            self._target = new
            self._touched = now
            self._stuck = False
            self._turns_since_write += 1
            how = f"to {to:g}" if to is not None else f"{delta:+g}"
            log.info("apply  %-16s %s %6.2f -> %6.2f  (base: %s)%s",
                     self.name, how, base, new, source, f"  {tag}" if tag else "")
            if self.gap <= 0:                   # synchronous target: write it now, still locked
                self._write_now(new, self._take_turns())
                return self.shown(new)
        self._schedule()
        return self.shown(new)

    def _take_turns(self) -> int:
        """Call with the lock held: how many turns this write carries."""
        n, self._turns_since_write = self._turns_since_write, 0
        return n

    # ---------------------------------------------------------- the writer
    #
    # Measured against the real YouTube Music on 2026-10-17, the first version
    # of this sent two commands 2 ms apart and then had the third refused
    # ("Rate limit exceeded, retry in 1 second") - so the volume never got
    # there. Two rules came out of it: the write slot stays taken until the
    # write has come back (a detent that arrives mid-write must not start a
    # second one), and the gap counts from when a write STARTS. A refusal for
    # going too fast is tried again after the wait the server asks for.

    def _schedule(self) -> None:
        with self._lock:
            if self._timer is not None:         # a write is coming; it will take the latest
                return
            now = time.monotonic()
            wait = max(0.0, self.gap - (now - self._last_write), self._not_before - now)
            self._timer = threading.Timer(wait, self._flush)
            self._timer.daemon = True
            self._timer.start()

    def _flush(self) -> None:
        with self._writing:
            with self._lock:
                value = self._target
                turns = self._take_turns()
            if value is not None:
                self._write_now(value, turns)
            # Freeing the slot and booking the follow-up happen under one lock:
            # in between, a detent would book a write of its own, straight
            # away, and walk over the wait the server just asked for.
            with self._lock:
                self._timer = None
                if (self._target is not None and not self._stuck
                        and self.shown(self._target) != self._written):
                    self._schedule()            # refused, or turned again meanwhile

    def _write_now(self, value: float, turns: int) -> float | None:
        """Write one value. Returns seconds to wait before trying again when
        the target refused it for coming too fast, else None."""
        send = self.shown(value)
        if send == self._written:
            return None
        t0 = time.monotonic()
        self._last_write = t0                   # the gap counts from the start
        err = self.write(int(send) if self.whole else send)
        ms = (time.monotonic() - t0) * 1000
        if not err:
            with self._lock:
                if self._written is not None:   # a reading of our last write is now behind
                    self._stale.add(self._written)
                self._written = send
            self._refused = 0
            log.info("write  %-16s %g  (%d turn%s, %d ms)",
                     self.name, send, turns, "" if turns == 1 else "s", ms)
            return None
        if RATE_LIMITED.search(err) and self._refused < RETRIES:
            self._refused += 1
            m = RETRY_AFTER.search(err)
            wait = min(5.0, float(m.group(1))) if m else 1.0
            self._not_before = time.monotonic() + wait
            log.info("write  %-16s %g REFUSED after %d ms: %s - again in %g s (try %d of %d)",
                     self.name, send, ms, err, wait, self._refused, RETRIES)
            return wait
        self._refused = 0
        self._stuck = True                      # leave it until the knob moves again
        log.info("write  %-16s %g FAILED after %d ms: %s", self.name, send, ms, err)
        logging.getLogger("api").warning("knob %s: %s", self.name, err)
        return None
