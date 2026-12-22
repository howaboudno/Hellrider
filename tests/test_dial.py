"""A knob's detents must all count, in order - app/dial.py.

The bug these pin down: twenty quick clicks of a D200X knob moved the music
by 2, because every click was added to YouTube Music's volume as last
polled (up to a second old), so every click wrote the same "old + 2".
"""

import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.dial import Dial, DialError


class StaleTarget:
    """YouTube Music as Hellrider sees it: the volume it reports only moves
    when the next poll comes round - never during a fast spin."""

    def __init__(self, volume=40):
        self.polled = volume
        self.writes = []

    def read(self):
        return self.polled

    def write(self, v):
        self.writes.append(v)
        return None


def wait_for(cond, seconds=2.0):
    end = time.time() + seconds
    while time.time() < end and not cond():
        time.sleep(0.01)
    return cond()


def test_the_old_way_lost_the_spin():
    """What the endpoint used to do, kept here so the failure is on record."""
    yt = StaleTarget(40)
    for _ in range(20):
        yt.write(yt.read() + 2)                 # read the stale value, add, write
    assert yt.writes[-1] == 42                  # twenty clicks, two percent


def test_a_fast_spin_counts_every_detent():
    yt = StaleTarget(40)
    dial = Dial("music", yt.read, yt.write, 0, 100, settle=3.0, gap=0.05, whole=True)
    answers = [dial.turn(+2) for _ in range(20)]
    assert answers == [42 + 2 * i for i in range(20)]       # each one, in order
    assert wait_for(lambda: yt.writes and yt.writes[-1] == 80)
    # and it did not hammer the rate-limited target with twenty commands
    assert len(yt.writes) <= 3, yt.writes


def test_writes_arrive_in_order_and_the_last_is_the_latest():
    yt = StaleTarget(10)
    dial = Dial("music", yt.read, yt.write, 0, 100, settle=3.0, gap=0.03, whole=True)
    for i in range(30):
        dial.turn(+1)
        time.sleep(0.004)
    assert wait_for(lambda: yt.writes and yt.writes[-1] == 40)
    assert yt.writes == sorted(yt.writes), yt.writes        # never a step backwards


def test_writes_never_come_closer_than_the_gap():
    """YouTube Music's companion server refuses commands that come too fast,
    so a long spin must still be written at most once per gap."""
    stamps = []
    yt = StaleTarget(0)

    def write(v):
        # a real write takes a few ms, and that is exactly the window in
        # which a detent used to start a second write (seen 2 ms apart)
        stamps.append(time.monotonic())
        time.sleep(0.015)
        return yt.write(v)

    dial = Dial("music", yt.read, write, 0, 100, settle=3.0, gap=0.05, whole=True)
    end = time.monotonic() + 0.4
    while time.monotonic() < end:               # a slow, steady turn across many gaps
        dial.turn(+1)
        time.sleep(0.003)
    final = dial.turn(+1)
    assert wait_for(lambda: yt.writes and yt.writes[-1] == final)
    spacing = [b - a for a, b in zip(stamps, stamps[1:])]
    assert len(stamps) >= 3, stamps
    assert min(spacing) >= 0.045, [round(s, 3) for s in spacing]


def test_parallel_requests_cannot_lose_a_turn():
    """The endpoint runs on a thread pool: twenty requests can be in it at
    once. A synchronous target is read and written inside one lock."""
    level = {"v": 0.0}
    dial = Dial("monitor_voice", lambda: level["v"],
                lambda v: level.__setitem__("v", v), -24, 12)
    go = threading.Event()

    def click():
        go.wait()
        dial.turn(+0.5)

    threads = [threading.Thread(target=click) for _ in range(20)]
    for t in threads:
        t.start()
    go.set()
    for t in threads:
        t.join()
    assert level["v"] == 10.0


def test_once_the_knob_rests_a_change_made_elsewhere_wins():
    """The own target only outranks the reading while the knob is moving -
    afterwards the slider in the app, or YouTube Music itself, is the truth."""
    yt = StaleTarget(40)
    dial = Dial("music", yt.read, yt.write, 0, 100, settle=0.1, gap=0.01, whole=True)
    dial.turn(+5)
    assert wait_for(lambda: yt.writes == [45])
    time.sleep(0.15)
    yt.polled = 70                              # somebody dragged YouTube Music's slider
    assert dial.turn(+1) == 71


def test_limits_and_jumps():
    level = {"v": 0.0}
    dial = Dial("gain", lambda: level["v"], lambda v: level.__setitem__("v", v), -24, 12)
    assert dial.turn(+100) == 12
    assert dial.turn(to=-6) == -6
    assert dial.turn(-100) == -24


def test_fractions_add_up_on_a_whole_number_target():
    """Acceleration hands out steps like 1.5; on a percent target they must
    add up rather than be cut off one by one."""
    yt = StaleTarget(0)
    dial = Dial("music", yt.read, yt.write, 0, 100, settle=3.0, gap=0.01, whole=True)
    for _ in range(4):
        dial.turn(+1.5)
    assert wait_for(lambda: yt.writes and yt.writes[-1] == 6)


def test_a_failed_write_is_tried_again_on_the_next_turn():
    calls = []

    def flaky(v):
        calls.append(v)
        return "YouTube Music answered 429" if len(calls) == 1 else None

    yt = StaleTarget(20)
    dial = Dial("music", yt.read, flaky, 0, 100, settle=3.0, gap=0.01, whole=True)
    dial.turn(+1)
    assert wait_for(lambda: len(calls) == 1)
    dial.turn(+1)
    assert wait_for(lambda: calls[-1] == 22)


def test_nothing_to_turn_says_so():
    dial = Dial("music", lambda: None, lambda v: None, 0, 100)
    with pytest.raises(DialError):
        dial.turn(+1)


def test_a_rate_limit_refusal_is_tried_again_after_the_wait_asked_for():
    """What the real YouTube Music did: refused the last write of a spin with
    "Rate limit exceeded, retry in 1 second", and the volume never got there."""
    calls = []

    def write(v):
        calls.append((time.monotonic(), v))
        if len(calls) == 1:
            return "Rate limit exceeded, retry in 0.2 seconds"
        return None

    yt = StaleTarget(29)
    dial = Dial("music", yt.read, write, 0, 100, settle=3.0, gap=0.01, whole=True)
    for _ in range(20):
        dial.turn(+1)
    assert wait_for(lambda: calls and calls[-1][1] == 49 and len(calls) >= 2, 3.0), calls
    assert calls[1][0] - calls[0][0] >= 0.19          # waited as it was told


def test_a_target_that_is_gone_is_not_hammered():
    """YouTube Music closed: one failed write, then quiet until the next turn."""
    calls = []
    dial = Dial("music", lambda: 10, lambda v: calls.append(v) or "YouTube Music not reachable",
                0, 100, settle=3.0, gap=0.01, whole=True)
    dial.turn(+1)
    time.sleep(0.3)
    assert calls == [11]
    dial.turn(+1)
    assert wait_for(lambda: calls == [11, 12])


def test_a_reading_that_lags_the_write_does_not_drag_the_knob_back():
    """Measured on the real YouTube Music: it took 49 and went on reporting
    30 - its own earlier value - for over five seconds. A knob turned in that
    window must carry on from 49, not jump back to 31."""
    yt = StaleTarget(29)
    dial = Dial("music", yt.read, yt.write, 0, 100, settle=0.05, gap=0.02, whole=True)
    dial.turn(+1)
    assert wait_for(lambda: yt.writes == [30])
    yt.polled = 30                               # the first write shows up...
    for _ in range(19):
        dial.turn(+1)
    assert wait_for(lambda: yt.writes[-1] == 49)
    time.sleep(0.1)                              # ...settle is long gone, and the
    assert yt.polled == 30                       # report still says 30
    assert dial.turn(+1) == 50
    yt.polled = 29                               # even the value from before the spin
    assert dial.turn(+1) == 51                   # is a stale one, not a change


def test_once_caught_up_a_change_elsewhere_still_wins():
    yt = StaleTarget(29)
    dial = Dial("music", yt.read, yt.write, 0, 100, settle=0.05, gap=0.02, whole=True)
    dial.turn(+10)
    assert wait_for(lambda: yt.writes == [39])
    time.sleep(0.1)
    yt.polled = 39                               # the report catches up
    assert dial.turn(+1) == 40
    assert wait_for(lambda: yt.writes[-1] == 40)
    time.sleep(0.1)
    yt.polled = 70                               # then somebody drags the slider
    assert dial.turn(+1) == 71


def test_a_reading_that_never_catches_up_is_believed_in_the_end():
    yt = StaleTarget(29)
    dial = Dial("music", yt.read, yt.write, 0, 100, settle=0.01, gap=0.01, whole=True,
                patience=0.2)
    dial.turn(+5)
    assert wait_for(lambda: yt.writes == [34])
    time.sleep(0.3)                              # past patience, still reports 29
    assert dial.turn(+1) == 30
