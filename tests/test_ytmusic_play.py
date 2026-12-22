"""A play must end in music - app/ytmusic.py.

The bug: after YouTube Music Desktop starts (every boot), the song it
restores is paused and has never played, and on it a bare play often does
not take - it sits in "buffering" at 0:00, or is ignored. Pressing play/pause
again only repeats the bare play. A pause and then a play gets it going. The
stand-in below behaves the way the real player was measured to.
"""

import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import ytmusic

PLAYING, PAUSED, BUFFERING = 1, 0, 2


class Player:
    """YouTube Music Desktop's companion server, with the startup quirk."""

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


@pytest.fixture
def player(monkeypatch):
    p = Player()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, obj):
            raw = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            with p.lock:
                st, loaded = p.state, p.loaded
            self._send(200, {"player": {"trackState": st, "videoProgress": 0, "volume": 30},
                             "video": {"id": "x", "title": "ATONEMENT"} if loaded else None,
                             "playlistId": "PLx" if loaded else None})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            p.run(body["command"], body.get("data"))
            self.send_response(204)
            self.end_headers()

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(ytmusic, "BASE", f"http://127.0.0.1:{srv.server_port}/api/v1")
    monkeypatch.setattr(ytmusic, "PLAY_CHECK", 0.1)
    monkeypatch.setattr(ytmusic, "PLAY_PATIENCE", 0.6)
    monkeypatch.setattr(ytmusic, "PLAY_GAP", 0.2)
    monkeypatch.setattr(ytmusic.YTMusic, "_refresh_playlists", lambda self: None)
    yield p
    srv.shutdown()


def client():
    y = ytmusic.YTMusic("token", lambda t: None)
    end = time.time() + 5
    while time.time() < end and not y.connected:
        time.sleep(0.05)
    return y


def until(cond, seconds=5.0):
    end = time.time() + seconds
    while time.time() < end and not cond():
        time.sleep(0.05)
    return cond()


@pytest.mark.parametrize("quirk", ["buffering", "ignored"])
def test_the_first_play_after_startup_ends_in_music(player, quirk):
    player.quirk = quirk
    y = client()
    try:
        assert y.command("playPause") is None
        assert until(lambda: player.state == PLAYING), player.commands
        assert player.commands == ["playPause", "pause", "play"]
    finally:
        y.stop()


def test_a_play_that_works_is_left_alone(player):
    player.fresh = False
    y = client()
    try:
        y.command("playPause")
        time.sleep(1.2)
        assert player.state == PLAYING and player.commands == ["playPause"]
    finally:
        y.stop()


def test_a_pause_pressed_meanwhile_is_not_overruled(player):
    """Somebody pressing pause while the play is being watched meant it."""
    y = client()
    try:
        y.command("play")
        time.sleep(0.15)
        y.command("pause")
        time.sleep(1.5)
        assert player.state == PAUSED and player.commands == ["play", "pause"]
    finally:
        y.stop()


def test_turning_the_volume_meanwhile_does_not_cancel_the_rescue(player):
    y = client()
    try:
        y.command("playPause")
        y.command("setVolume", 40)
        assert until(lambda: player.state == PLAYING), player.commands
    finally:
        y.stop()


def test_pausing_music_that_plays_is_just_a_pause(player):
    player.state, player.fresh = PLAYING, False
    y = client()
    try:
        assert until(lambda: (y.state.get("player") or {}).get("trackState") == PLAYING)
        y.command("playPause")
        time.sleep(1.2)
        assert player.state == PAUSED and player.commands == ["playPause"]
    finally:
        y.stop()


def test_the_rescue_does_not_burst_into_the_rate_limit(player):
    y = client()
    try:
        y.command("playPause")
        assert until(lambda: player.state == PLAYING)
        gaps = [b - a for a, b in zip(player.stamps, player.stamps[1:])]
        assert min(gaps) >= ytmusic.PLAY_GAP * 0.9, gaps
    finally:
        y.stop()


# ---------------------------------------------------------------- the locked player
#
# With "continue where you left off" (+ paused) on, YouTube Music Desktop's
# player refuses every play until clicked ("Start playback"). Hellrider turns
# that setting off, so it starts with nothing loaded, and resumes the last song.

def test_a_play_with_nothing_loaded_resumes_the_last_song(player, tmp_path):
    player.loaded = False
    resume = tmp_path / "ytm_resume.json"
    resume.write_text(json.dumps({"videoId": "4kdv", "playlistId": "RDAM"}))
    y = ytmusic.YTMusic("token", lambda t: None, resume_file=str(resume))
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
    y = ytmusic.YTMusic("token", lambda t: None, resume_file=str(resume))
    try:
        assert until(resume.exists)
        assert json.loads(resume.read_text()) == {"videoId": "x", "playlistId": "PLx"} == y.resume
    finally:
        y.stop()
    player.loaded = False                                   # next start: home page
    y = ytmusic.YTMusic("token", lambda t: None, resume_file=str(resume))
    try:
        assert y.resume_target() == {"videoId": "x", "playlistId": "PLx"}
    finally:
        y.stop()


def test_first_run_falls_back_on_what_youtube_music_remembered(tmp_path, monkeypatch):
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({"state": {"lastVideoId": "abc", "lastPlaylistId": "RD1"}}))
    monkeypatch.setattr(ytmusic, "YTMD_CONFIG", str(cfg))
    y = ytmusic.YTMusic.__new__(ytmusic.YTMusic)
    y.resume = None
    assert y.resume_target() == {"videoId": "abc", "playlistId": "RD1"}


def test_unlocking_saves_the_song_youtube_music_was_going_to_restore(tmp_path):
    cfg = _ytmd_config(tmp_path, True, True)
    resume = tmp_path / "ytm_resume.json"
    assert ytmusic.unlock_play(str(cfg), resume_file=str(resume)) is True
    assert json.loads(resume.read_text()) == {"videoId": "abc", "playlistId": "RD1"}


def _ytmd_config(tmp_path, cont, paused):
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({"general": {"startOnBoot": True},
                               "playback": {"continueWhereYouLeftOff": cont,
                                            "continueWhereYouLeftOffPaused": paused,
                                            "enableSpeakerFill": True},
                               "state": {"lastUrl": "https://music.youtube.com/watch?v=é",
                                         "lastVideoId": "abc", "lastPlaylistId": "RD1"}},
                              indent="\t", ensure_ascii=False), encoding="utf-8")
    return cfg


def test_the_lock_setting_is_turned_off_and_nothing_else_touched(tmp_path):
    cfg = _ytmd_config(tmp_path, True, True)
    assert ytmusic.unlock_play(str(cfg)) is True
    d = json.loads(cfg.read_text(encoding="utf-8"))
    assert d["playback"] == {"continueWhereYouLeftOff": False, "continueWhereYouLeftOffPaused": True,
                             "enableSpeakerFill": True}
    assert d["general"] == {"startOnBoot": True}
    assert d["state"]["lastUrl"].endswith("é")
    assert cfg.read_bytes().startswith(b'{\n\t"general"')        # tabs, as YouTube Music writes it
    assert ytmusic.unlock_play(str(cfg)) is False           # once is enough


@pytest.mark.parametrize("cont,paused", [(False, True), (True, False), (False, False)])
def test_settings_that_do_not_lock_the_player_are_left_alone(tmp_path, cont, paused):
    cfg = _ytmd_config(tmp_path, cont, paused)
    before = cfg.read_bytes()
    assert ytmusic.unlock_play(str(cfg)) is False
    assert cfg.read_bytes() == before


def test_no_youtube_music_no_harm(tmp_path):
    assert ytmusic.unlock_play(str(tmp_path / "missing.json")) is False


@pytest.mark.parametrize("version, sent", [("3.4", "3.4.0"), ("3.4.2", "3.4.2"), ("4", "4.0.0")])
def test_the_version_sent_to_pair_is_three_numbers(version, sent):
    import importlib

    import app
    real = app.VERSION
    app.VERSION = version
    try:
        assert importlib.reload(ytmusic).APP["appVersion"] == sent
    finally:
        app.VERSION = real
        importlib.reload(ytmusic)
