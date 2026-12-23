"""A play must end in music - app/ytmusic.py.

A song the player restored but never played often ignores a bare play: it sits
in "buffering" at 0:00, or nothing happens. Pressing play/pause again only
repeats the bare play. A pause and then a play gets it going. The stand-in
below behaves the way the real player was measured to.
"""

import json
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import ytmusic

PLAYING, PAUSED, BUFFERING = 1, 0, 2


class Player:
    """YouTube Music's page, with the startup quirk."""

    def __init__(self, fresh=True, quirk="buffering", playing=False):
        self.state = PLAYING if playing else PAUSED
        self.fresh = fresh            # restored at startup, never played
        self.quirk = quirk            # what a bare play does on a fresh song
        self.loaded = True            # a song in the player (False: its home page)
        self.data = []
        self.commands = []
        self.stamps = []
        self.lock = threading.Lock()

    def run(self, command, data=None):
        with self.lock:
            self.commands.append(command)
            self.data.append(data)
            self.stamps.append(time.monotonic())
            if command == "playPause":
                command = "pause" if self.state == PLAYING else "play"
            if command == "changeVideo":
                self.loaded, self.fresh, self.state = True, False, PLAYING
            elif not self.loaded:
                return                # nothing to play or pause
            elif command == "pause":
                self.state = PAUSED
                self.fresh = False    # what makes the next play work
            elif command == "play":
                if self.fresh:
                    self.state = BUFFERING if self.quirk == "buffering" else self.state
                else:
                    self.state = PLAYING


class Music(ytmusic.YTMusic):
    """What app/player.py does: news from the page, orders to it."""

    def __init__(self, page, **kw):
        self.page = page
        super().__init__(**kw)

    def _begin(self):
        def news():
            while not self._stop.wait(0.05):
                with self.page.lock:
                    st, loaded = self.page.state, self.page.loaded
                self._apply({"player": {"trackState": st, "videoProgress": 0, "volume": 100},
                             "video": {"id": "x", "title": "ATONEMENT"} if loaded else None,
                             "playlistId": "PLx" if loaded else None})
                self.connected = True
        threading.Thread(target=news, daemon=True).start()

    def _send(self, command, data=None):
        self.page.run(command, data)


@pytest.fixture
def player(monkeypatch):
    monkeypatch.setattr(ytmusic, "PLAY_CHECK", 0.1)
    monkeypatch.setattr(ytmusic, "PLAY_PATIENCE", 0.6)
    monkeypatch.setattr(ytmusic, "PLAY_GAP", 0.2)
    return Player()


def client(page, **kw):
    y = Music(page, **kw)
    assert until(lambda: y.connected)
    return y


def until(cond, seconds=5.0):
    end = time.time() + seconds
    while time.time() < end and not cond():
        time.sleep(0.05)
    return cond()


@pytest.mark.parametrize("quirk", ["buffering", "ignored"])
def test_the_first_play_after_startup_ends_in_music(player, quirk):
    player.quirk = quirk
    y = client(player)
    try:
        assert y.command("playPause") is None
        assert until(lambda: player.state == PLAYING), player.commands
        assert player.commands == ["playPause", "pause", "play"]
    finally:
        y.stop()


def test_a_play_that_works_is_left_alone(player):
    player.fresh = False
    y = client(player)
    try:
        y.command("playPause")
        time.sleep(1.2)
        assert player.state == PLAYING and player.commands == ["playPause"]
    finally:
        y.stop()


def test_a_pause_pressed_meanwhile_is_not_overruled(player):
    """Somebody pressing pause while the play is being watched meant it."""
    y = client(player)
    try:
        y.command("play")
        time.sleep(0.15)
        y.command("pause")
        time.sleep(1.5)
        assert player.state == PAUSED and player.commands == ["play", "pause"]
    finally:
        y.stop()


def test_turning_the_volume_meanwhile_does_not_cancel_the_rescue(player):
    y = client(player)
    try:
        y.command("playPause")
        y.command("setVolume", 40)
        assert until(lambda: player.state == PLAYING), player.commands
    finally:
        y.stop()


def test_pausing_music_that_plays_is_just_a_pause(player):
    player.state, player.fresh = PLAYING, False
    y = client(player)
    try:
        assert until(lambda: (y.state.get("player") or {}).get("trackState") == PLAYING)
        y.command("playPause")
        time.sleep(1.2)
        assert player.state == PAUSED and player.commands == ["playPause"]
    finally:
        y.stop()


def test_the_rescue_gives_the_page_a_moment(player):
    y = client(player)
    try:
        y.command("playPause")
        assert until(lambda: player.state == PLAYING)
        gaps = [b - a for a, b in zip(player.stamps, player.stamps[1:])]
        assert min(gaps) >= ytmusic.PLAY_GAP * 0.9, gaps
    finally:
        y.stop()


def test_a_play_with_nothing_loaded_resumes_the_last_song(player, tmp_path):
    player.loaded = False
    resume = tmp_path / "ytm_resume.json"
    resume.write_text(json.dumps({"videoId": "4kdv", "playlistId": "RDAM"}))
    y = Music(player, resume_file=str(resume))
    try:
        assert until(lambda: y.connected)
        assert until(lambda: "player" in y.state)
        assert y.command("playPause") is None
        assert until(lambda: player.state == PLAYING), player.commands
        assert player.commands == ["changeVideo"]
        assert player.data == [{"videoId": "4kdv", "playlistId": "RDAM"}]
    finally:
        y.stop()


def test_the_last_song_is_remembered_across_restarts(player, tmp_path):
    player.fresh = False
    resume = tmp_path / "ytm_resume.json"
    y = Music(player, resume_file=str(resume))
    try:
        assert until(resume.exists)
        assert json.loads(resume.read_text()) == {"videoId": "x", "playlistId": "PLx"} == y.resume
    finally:
        y.stop()
    player.loaded = False                                   # next start: home page
    y = Music(player, resume_file=str(resume))
    try:
        assert y.resume_target() == {"videoId": "x", "playlistId": "PLx"}
    finally:
        y.stop()


class Stub(ytmusic.YTMusic):
    def __init__(self):
        self.sent = []
        super().__init__()

    def _send(self, command, data=None):
        self.sent.append({"command": command, **({} if data is None else {"data": data})})


def playing(state=1, sel=1, n=3):
    return {"player": {"trackState": state, "queue": {"selectedItemIndex": sel, "items": [{"videoId": f"q{i}"} for i in range(n)]}},
            "video": {"id": "q1", "likeStatus": 1}}


def test_queueing_next_and_last():
    y = Stub()
    try:
        y._apply(playing())
        y.enqueue("next", video_id="a")
        y.enqueue("end", playlist_id="PL")
        y.dequeue(2)
        assert y.sent == [{"command": "queueAdd", "data": {"videoId": "a", "index": 2}},
                          {"command": "queueAdd", "data": {"playlistId": "PL", "index": 3}},
                          {"command": "queueRemove", "data": 2}]
        assert y.enqueue("end") and len(y.sent) == 3
    finally:
        y.stop()


def test_liking_the_song_that_plays_only_toggles_when_needed():
    y = Stub()
    try:
        y._apply(playing())
        y.like_current(False)
        assert y.sent == []
        y.like_current(True)
        assert y.sent == [{"command": "toggleLike"}]
    finally:
        y.stop()
