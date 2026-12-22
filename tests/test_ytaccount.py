"""Likes and playlists through the user's Google account (app/ytaccount.py),
against a stand-in Google."""

import json
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import ytaccount, ytmusic  # noqa: E402


class Google:
    def __init__(self):
        self.calls, self.revoked, self.dead, self.fail = [], [], False, None
        g = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def answer(self, code, obj):
                b = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def handle_any(self):
                u = urllib.parse.urlsplit(self.path)
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if u.path == "/token":
                    f = dict(urllib.parse.parse_qsl(body.decode()))
                    g.calls.append(("token", f["grant_type"]))
                    if g.dead:
                        return self.answer(400, {"error": "invalid_grant"})
                    return self.answer(200, {"access_token": "A", "expires_in": 3600, "refresh_token": "R"})
                if u.path == "/revoke":
                    g.revoked.append(body.decode())
                    return self.answer(200, {})
                assert self.headers["Authorization"] == "Bearer A"
                q = dict(urllib.parse.parse_qsl(u.query))
                g.calls.append((self.command, u.path, q, json.loads(body) if body else None))
                if g.fail:
                    return self.answer(403, {"error": {"message": "x", "errors": [{"reason": g.fail}]}})
                if u.path == "/videos/getRating":
                    return self.answer(200, {"items": [{"videoId": v, "rating": "like" if v == "a" else "none"}
                                                       for v in q["id"].split(",")]})
                if u.path == "/playlists":
                    return self.answer(200, {"id": "PLnew"})
                self.answer(200, {})

            do_GET = do_POST = handle_any

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def google(monkeypatch):
    g = Google()
    for name, path in (("TOKEN", "/token"), ("REVOKE", "/revoke"), ("API", "")):
        monkeypatch.setattr(ytaccount, name, g.url + path)
    yield g
    g.server.shutdown()


def signed_in(tmp_path):
    a = ytaccount.Account(tmp_path / "google.json")
    assert a.configure("x.apps.googleusercontent.com", "shh") is None
    url = a.start("http://127.0.0.1:8787/oauth/google")
    state = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))["state"]
    a.finish(state, "code")
    return a, state


def test_signing_in_is_remembered_and_a_link_works_once(google, tmp_path):
    a, state = signed_in(tmp_path)
    assert a.snapshot() == {"configured": True, "connected": True, "error": ""}
    with pytest.raises(ytaccount.AccountError):
        a.finish(state, "code")                        # the same link again
    with pytest.raises(ytaccount.AccountError):
        a.finish("made-up", "code")
    again = ytaccount.Account(tmp_path / "google.json")
    assert again.snapshot()["connected"]
    again.sign_out()
    assert google.revoked == ["token=R"] and not ytaccount.Account(tmp_path / "google.json").snapshot()["connected"]


def test_a_wrong_client_id_is_refused(tmp_path):
    a = ytaccount.Account(tmp_path / "google.json")
    assert "client ID" in a.configure("hello", "shh")
    with pytest.raises(ytaccount.AccountError):
        a.start("http://127.0.0.1:8787/oauth/google")


def test_like_add_and_create(google, tmp_path):
    a, _ = signed_in(tmp_path)
    google.calls.clear()
    a.rate("v1", True)
    a.rate("v1", False)
    a.add("PL1", "v1")
    a.add("LM", "v2")                                  # "Liked music" is a like
    assert a.create("Crypt") == "PLnew"
    assert a.liked(["a", "b"]) == {"a": True, "b": False}
    assert [c[2].get("rating") for c in google.calls[:2]] == ["like", "none"]
    assert google.calls[2][3]["snippet"]["resourceId"]["videoId"] == "v1"
    assert google.calls[3][1:3] == ("/videos/rate", {"id": "v2", "rating": "like"})
    assert google.calls[4][3]["status"]["privacyStatus"] == "private"


def test_google_saying_no_is_put_plainly(google, tmp_path):
    a, _ = signed_in(tmp_path)
    google.fail = "quotaExceeded"
    with pytest.raises(ytaccount.AccountError, match="resets overnight"):
        a.add("PL1", "v1")


def test_a_sign_in_that_ran_out_says_so(google, tmp_path):
    signed_in(tmp_path)
    a = ytaccount.Account(tmp_path / "google.json")
    google.dead = True
    with pytest.raises(ytaccount.AccountError, match="sign in again"):
        a.rate("v1", True)
    assert a.snapshot()["connected"] is False and a.snapshot()["error"]


# ---------------------------------------------------------------- the player's side

class Stub(ytmusic.YTMusic):
    """YouTube Music with no network: /state answers from `answer`."""
    def __init__(self, answer):
        self.answer, self.sent = answer, []
        super().__init__("token", lambda t: None)

    def _req(self, method, path, body=None, auth=True, timeout=4.0):
        if path == "/command":
            self.sent.append(body)
            return {}
        if path == "/playlists":
            return []
        return self.answer()


def playing(state=1, sel=1, n=3):
    return {"player": {"trackState": state, "queue": {"selectedItemIndex": sel, "items": [{"videoId": f"q{i}"} for i in range(n)]}},
            "video": {"id": "q1", "likeStatus": 1}}


def test_queueing_next_and_last():
    y = Stub(playing)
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
    y = Stub(playing)
    try:
        y._apply(playing())
        y.like_current(False)
        assert y.sent == []
        y.like_current(True)
        assert y.sent == [{"command": "toggleLike"}]
    finally:
        y.stop()


def test_old_news_does_not_make_a_play_look_failed(monkeypatch):
    """YouTube Music Desktop 2.1 answers /state once per 5 s. What was known
    before the play used to count as "did not take", and the music was paused."""
    import io
    import urllib.error
    first = [playing(state=0)]

    def answer():
        if first:
            return first.pop()
        raise urllib.error.HTTPError("u", 429, "slow down", {}, io.BytesIO(b"{}"))
    monkeypatch.setattr(ytmusic, "FRESH_PATIENCE", 2.0)
    y = Stub(answer)
    try:
        end = time.time() + 3
        while not y.connected and time.time() < end:
            time.sleep(0.05)
        y.command("play")
        time.sleep(3.5)
        assert [c["command"] for c in y.sent] == ["play"]
        assert y.connected and y.authed and not y.error
    finally:
        y.stop()


def test_live_updates_arrive_at_once(monkeypatch):
    from websockets.sync.server import serve
    got = []

    def desk(sock):
        sock.send('0{"sid":"x"}')
        got.append(sock.recv())
        sock.send('40/api/v1/realtime,{"sid":"y"}')
        sock.send("2")
        got.append(sock.recv())
        sock.send('42/api/v1/realtime,["state-update",' + json.dumps(playing(state=1, sel=2)) + "]")
        time.sleep(2)

    with serve(desk, "127.0.0.1", 0) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        monkeypatch.setattr(ytmusic, "BASE", f"http://127.0.0.1:{server.socket.getsockname()[1]}/api/v1")
        y = Stub(lambda: playing(state=0))
        try:
            end = time.time() + 5
            while time.time() < end and y.state.get("player", {}).get("queue", {}).get("selectedItemIndex") != 2:
                time.sleep(0.02)
            assert y.state["player"]["queue"]["selectedItemIndex"] == 2
            assert got == ['40/api/v1/realtime,{"token": "token"}', "3"]
        finally:
            y.stop()
            server.shutdown()
