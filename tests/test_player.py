"""app/player.py with a stand-in for the window program: starting, falling
over, hanging, and starting again."""

import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import player as P  # noqa: E402

FAKE = r"""
import json, pathlib, sys, threading, time
plan = json.loads(pathlib.Path(sys.argv[1]).read_text()); log = open(sys.argv[2], "a")
def say(o): sys.stdout.write("page " + json.dumps(o) + "\n"); sys.stdout.flush()
if "code" in plan: sys.exit(plan["code"])
import os
if plan.get("broken"):
    for _ in range(plan["broken"]): print("failed ConnectionAborted", flush=True); time.sleep(0.05)
    time.sleep(30)
print("browser", os.getpid(), flush=True); print("loaded", flush=True)
st = {"player": {"trackState": -1, "volume": 80, "muted": False, "videoProgress": 0, "queue": {"items": [], "repeatMode": 0}}, "video": None, "playlistId": None,
      "signedIn": plan.get("signedIn", False), "output": {"wanted": "", "state": "default", "error": ""}}
time.sleep(plan.get("late", 0))
if not plan.get("deaf"): say({"ready": True}); say({"state": st})
for line in sys.stdin:
    line = line.strip(); log.write(line + "\n"); log.flush()
    if line == "quit": sys.exit(0)
    if not line.startswith("page "): continue
    m = json.loads(line[5:]); c = m["cmd"]; r = {"reply": m["id"], "ok": True}
    if c == "changeVideo": st["video"] = {"id": m["data"].get("videoId") or "s1", "title": "T", "likeStatus": 1}; st["player"]["trackState"] = plan.get("after", 1); st["playlistId"] = m["data"].get("playlistId")
    elif c == "pause": st["player"]["trackState"] = 0; plan.pop("after", None)
    elif c == "play": st["player"]["trackState"] = 1
    elif c == "setVolume": st["player"]["volume"] = m["data"]
    elif c == "output": st["output"] = {"wanted": m["data"], "state": "ok", "error": ""}
    elif c == "next": r = {"reply": m["id"], "ok": False, "error": "No next song"}
    elif c == "liked": r["value"] = {i: i == "a" for i in m["data"]["ids"]}
    elif c == "playlistCreate": r["value"] = {"id": "PLnew"}
    elif c == "previous": sys.exit(9)
    elif c == "shuffle": time.sleep(60)
    say(r); say({"state": st})
"""


def until(f, seconds=10.0):
    end = time.time() + seconds
    while time.time() < end:
        if f():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.setattr(P, "BACKOFF", (0.1, 0.1, 0.1))
    (tmp_path / "fake.py").write_text(FAKE)
    plan, log = tmp_path / "plan.json", tmp_path / "log.txt"
    plan.write_text("{}")
    made = []

    class Desk:
        def plan(self, **p):
            plan.write_text(json.dumps(p))

        def player(self, start=True):
            p = P.Player(tmp_path, program=lambda: [sys.executable, str(tmp_path / "fake.py"), str(plan), str(log)])
            made.append(p)
            if start:
                p.start()
                assert until(lambda: p.status == "ready")
            return p

        def music(self, **k):
            p = self.player(start=False)
            m = P.HostedMusic(p, **k)
            p.start()
            assert until(lambda: m.connected and m.state)
            return m

        def heard(self):
            return log.read_text().splitlines() if log.exists() else []

    yield Desk()
    for p in made:
        p.stop()


def test_starts_answers_and_quits(desk):
    p = desk.player()
    assert p.ask("play") is None
    with pytest.raises(RuntimeError, match="No next song"):
        p.ask("next")
    with pytest.raises(RuntimeError, match="did not answer"):
        p.ask("shuffle", timeout=0.3)
    proc = p._proc
    p.stop()
    assert proc.poll() is not None and p.status == "off"
    with pytest.raises(RuntimeError):
        p.ask("play")
    assert proc.pid not in p.pids()


def test_comes_back_after_a_crash_and_plays_on_the_same_device(desk):
    p = desk.player()
    p.set_home("Game")
    p.choose("Music (GoXLR)")
    assert p.output == "Music (GoXLR)" and p._proc.pid in p.pids()
    old = p._proc
    with pytest.raises(RuntimeError):
        p.ask("previous")                                   # it dies on this one
    assert until(lambda: p.status == "ready" and p._proc is not old)
    assert p.restarts == 1 and until(lambda: sum('"Music (GoXLR)"' in x for x in desk.heard()) == 2)
    p.choose("")
    assert p.output == "Game"


def test_knows_its_device_before_the_first_song(desk):
    """A song that starts before the device is known starts on Windows'
    default device, and stays there."""
    p = desk.player(start=False)
    p.set_home("Game")
    p.on_change = lambda: p.status == "ready" and p._post(9, "changeVideo", {"videoId": "s1"})     # as quick as can be
    p.start()
    assert until(lambda: any("changeVideo" in x for x in desk.heard()))
    said = [json.loads(x[5:])["cmd"] for x in desk.heard() if x.startswith("page ")]
    assert said[:3] == ["level", "output", "changeVideo"]


def test_a_page_that_hangs_is_started_again(desk, monkeypatch):
    monkeypatch.setattr(P, "SILENT_S", 0.5)
    p = desk.player()
    old = p._proc
    assert until(lambda: p._proc not in (None, old), 15)


def test_a_browser_that_cannot_load_anything_is_replaced(desk, monkeypatch):
    desk.plan(broken=3)
    p = desk.player(start=False)
    p.start()
    assert until(lambda: p._broken >= 3)
    desk.plan()
    assert until(lambda: p.status == "ready", 8) and p.restarts == 1 and p.error == ""


def test_no_webview2_says_what_to_do(desk):
    desk.plan(code=2)
    p = desk.player(start=False)
    p.start()
    assert until(lambda: p.status == "failed") and "WebView2" in p.error


def test_what_the_rest_of_hellrider_sees_of_it(desk, tmp_path):
    m = desk.music(resume_file=str(tmp_path / "resume.json"))
    s = m.snapshot()
    assert s["source"] == "builtin" and s["connected"] and s["track"] is None
    assert m.play("PLx") is None and until(lambda: m.snapshot()["player"]["playing"])
    assert m.snapshot()["playlistId"] == "PLx" and m.command("next") == "No next song"
    time.sleep(1.1)                                         # at most one correction a second
    m.command("setVolume", 40)                              # the page's own volume is always put back
    assert until(lambda: m.snapshot()["player"]["volume"] == 100)
    v = m.version
    m.player.stop()
    assert not m.connected and m.version > v and m.snapshot()["track"] is None
    assert m.command("play") and "starting" in m.command("play")


def test_a_play_that_does_not_take_gets_its_second_push(desk, monkeypatch):
    from app import ytmusic
    monkeypatch.setattr(ytmusic, "PLAY_PATIENCE", 0.6)
    desk.plan(after=2)
    m = desk.music()
    assert m.play(video_id="s1") is None
    assert until(lambda: m.snapshot()["player"]["playing"])
    assert [json.loads(x[5:])["cmd"] for x in desk.heard()][-2:] == ["pause", "play"]


def test_likes_and_playlists_need_only_the_sign_in(desk):
    desk.plan(signedIn=True)
    m = desk.music()
    a = m.account = P.PageAccount(m)
    assert a.snapshot()["connected"] and m.snapshot()["account"] == {"connected": True}
    assert a.liked(["a", "b"]) == {"a": True, "b": False} and a.create("x") == "PLnew"
    a.add("PLnew", "a"); a.rate("a", True)
    assert m.snapshot()["playlists"][0]["id"] == "LM"
    m.signed_in = False
    assert not a.snapshot()["connected"]
    with pytest.raises(RuntimeError, match="Sign in to YouTube Music"):
        a.rate("a", True)


def test_the_mixer_gives_it_a_device(desk, tmp_path, monkeypatch):
    from app import mixer as M
    monkeypatch.setattr(M.Mixer, "_run", lambda self: None)
    monkeypatch.setattr(M.paths, "DATA", tmp_path)
    p = desk.player(start=False)
    p.set_home("Game")
    x = M.Mixer(player=p)
    x.devices = [{"id": "{m}", "name": "Music (GoXLR)", "kind": "playback"}]
    app = {"pid": 5, "exe": M.PLAYER, "name": "YouTube Music", "routable": True}
    assert M.PLAYER == P.NAME
    x._set_route(app, "output", "{m}", remember=True)
    assert p.output == "Music (GoXLR)" and app["output"] == "{m}"
    p2 = desk.player(start=False)
    assert M.Mixer(player=p2).rules()[M.PLAYER]["output"] == "{m}" and p2.output == "Music (GoXLR)"
    x.set_rule(M.PLAYER, remove=True)
    assert p.output == "Game" and M.PLAYER not in x.rules()


class Goxlr:
    """Of a GoXLR link, what the music's level needs."""
    connected = True

    def __init__(self):
        self.levels, self.on_fader = {"Music": [40, False], "Game": [70, False]}, True

    def level(self, ch):
        return tuple(self.levels[ch]) if self.connected and ch in self.levels else None

    def set_level(self, ch, v):
        self.levels[ch][0] = v

    def set_muted(self, ch, on):
        if self.on_fader:
            self.levels[ch][1] = on
        return self.on_fader


def test_the_users_own_level(desk):
    from app.engine.music import MusicTap
    from app.ownlevel import HOME, OwnLevel
    m, tap, gx = desk.music(), MusicTap(256), Goxlr()
    p = m.player
    p.set_home(HOME)
    own = m.own = OwnLevel(p, lambda: tap, {"level": 30}, gx)
    own.keep()
    sent = lambda: [o["data"] for o in orders(desk) if o["cmd"] == "level"]
    # an install from before 4.16: full, as it was, until the user turns it
    now = m.snapshot()["player"]
    assert (now["on"], now["volume"], now["fader"]) == ("Music", 100, 40) and until(lambda: set(sent()) == {1.0}) and not own.saved()["apart"]
    assert m.command("setVolume", 65) is None and gx.levels["Music"] == [40, False]      # the player's, the fader stays where it is
    assert until(lambda: sent()[-1] == .65) and own.saved() == {"level": 65, "muted": False, "apart": True}
    steps = sent()
    assert all(a / b < 1.13 for a, b in zip(steps, steps[1:]))                           # it slides: no hole for the listeners
    assert m.command("mute") is None and m.snapshot()["player"]["muted"] and gx.levels["Music"][1] and m.command("toggleMute") is None
    assert gx.levels["Music"] == [40, False] and sent()[-1] == .65                       # the GoXLR mutes, the listeners notice nothing
    gx.levels["Music"][0] = 80                                                           # the fader by hand: the player stays
    assert (m.snapshot()["player"]["volume"], m.snapshot()["player"]["fader"]) == (65, 80)
    gx.on_fader = False                                       # no mute button: down to nothing, and back to where it was
    assert m.command("mute") is None and gx.levels["Music"][0] == 0 and m.snapshot()["player"]["muted"]
    assert m.command("unmute") is None and gx.levels["Music"][0] == 80
    p.choose("Game (TC-HELICON GoXLR Mini)")                  # moved in the Mixer: that channel's fader now
    assert own.get() == {"volume": 65, "muted": False, "on": "Game", "fader": 70}
    p.choose("Speakers (Realtek)")
    own.keep()
    assert own.get() == {"volume": 65, "muted": False, "on": "", "fader": None}
    m.command("setVolume", 2)
    assert until(lambda: sent()[-1] == .02) and round(tap.comp) == 50 and own.saved() == {"level": 2, "muted": False, "apart": True}
    m.command("mute")
    assert until(lambda: sent()[-1] == 1e-4) and own.get()["muted"]      # inaudible, and still whole for the listeners
    m.command("volumeUp")
    assert own.get() == {"volume": 12, "muted": False, "on": "", "fader": None}
    p.choose("")
    gx.connected = False                                      # the GoXLR is gone: Windows' default device plays it
    own.keep()
    assert own.get()["on"] == ""
    gx.connected = True
    own.keep()
    assert until(lambda: sent()[-1] == .12) and own.get()["on"] == "Music"
    p.missing = True
    assert own.get()["on"] == ""


# ---------------------------------------------------------------- getting up again

def orders(desk):
    return [json.loads(x[5:]) for x in desk.heard() if x.startswith("page ")]


def test_plays_on_after_a_crash(desk):
    m = desk.music()
    m.play(playlist_id="PLx", video_id="s7")
    assert until(lambda: m.snapshot()["player"]["playing"])
    m.state["player"]["videoProgress"] = 42.0
    m.player.kick()
    assert until(lambda: m.notice, 5)
    assert until(lambda: any(o["cmd"] == "seekTo" for o in orders(desk)))
    last = orders(desk)
    assert [o["data"] for o in last if o["cmd"] == "changeVideo"] == [{"videoId": "s7", "playlistId": "PLx"}] * 2
    assert 42 <= [o["data"] for o in last if o["cmd"] == "seekTo"][-1] <= 47
    assert until(lambda: m.notice == "") and m.snapshot()["player"]["playing"]


def test_paused_music_stays_paused_after_a_crash(desk):
    m = desk.music()
    m.play(video_id="s7")
    assert until(lambda: m.snapshot()["player"]["playing"])
    m.command("pause")
    assert until(lambda: m.snapshot()["player"]["state"] == 0)
    n = len(orders(desk))
    m.player.kick()
    assert until(lambda: not m.connected) and until(lambda: m.connected)
    time.sleep(0.4)
    assert "changeVideo" not in [o["cmd"] for o in orders(desk)[n:]]


def test_a_play_while_it_starts_waits_for_it(desk):
    desk.plan(late=1.0)
    p = desk.player(start=False)
    m = P.HostedMusic(p)
    p.start()
    assert m.command("setVolume", 5)                          # not worth waiting for: says so at once
    t0 = time.time()
    assert m.play(video_id="s1") is None and time.time() - t0 > 0.4
    assert until(lambda: m.snapshot()["player"]["playing"])


def test_music_that_stands_still_gets_a_push_then_a_fresh_player(desk, monkeypatch):
    monkeypatch.setattr(P, "STALL_S", 0.6)
    m = desk.music()
    first = m.player._proc
    m.play(video_id="s1")                                   # the stand-in's clock never moves
    assert until(lambda: [o["cmd"] for o in orders(desk)][-2:] == ["pause", "play"])
    assert until(lambda: m.player._proc not in (None, first))
    assert until(lambda: "internet" in m.notice, 15)


def test_play_pressed_during_the_hiccup_plays_the_same_song(desk):
    m = desk.music()
    m.play(video_id="s7")
    assert until(lambda: m.snapshot()["player"]["playing"])
    m.command("pause")
    assert until(lambda: m.snapshot()["player"]["state"] == 0)
    desk.plan(late=0.5)
    m.player.kick()
    assert until(lambda: not m.connected)
    s = m.snapshot()
    assert s["connected"] and s["track"]["id"] == "s7"        # the strip does not blink
    assert m.command("playPause") is None
    assert until(lambda: m.connected and m.snapshot()["player"]["playing"])
    assert [o["data"] for o in orders(desk) if o["cmd"] == "changeVideo"] == [{"videoId": "s7"}] * 2


def test_sound_that_stays_behind_on_the_old_device(desk):
    m = desk.music()
    p, said = m.player, []
    m._on_change = lambda: said.append(m.notice)
    p.set_home("Game")
    m.play(video_id="s7")
    assert until(lambda: m.snapshot()["player"]["playing"])
    for _ in range(3):
        p.heard("Game (TC-HELICON GoXLR Mini)")
    old = p._proc
    p.choose("Music (GoXLR)")
    end = time.time() + 6
    while p._proc is old and time.time() < end:
        p.heard("Game (TC-HELICON GoXLR Mini)")             # Windows says: still there
        time.sleep(0.1)
    assert until(lambda: any("Moving" in n for n in said))
    assert until(lambda: m.notice == "" and m.snapshot()["player"]["playing"])
    assert [o["data"] for o in orders(desk) if o["cmd"] == "changeVideo"] == [{"videoId": "s7"}] * 2
    end = time.time() + 6                                   # once is enough: then it says so
    while not p.heard_on and time.time() < end:
        p.heard("Game (TC-HELICON GoXLR Mini)")
        time.sleep(0.1)
    t0 = time.time()                                        # the next moves are as quick: they are no falls
    assert p.restarts == 1 and "comes out of Game" in m.snapshot()["output"]["error"]
    p.heard("Music (GoXLR)")
    assert m.snapshot()["output"]["state"] == "ok"
    for name, was in (("Chat", "Music (GoXLR)"), ("Game", "Chat (GoXLR)"), ("System", "Game (GoXLR)")):
        old = p._proc
        p.choose(name)
        while p._proc is old and time.time() < t0 + 40:
            p.heard(was)
            time.sleep(0.1)
        assert until(lambda: p.status == "ready", 5)
    assert p.restarts == 4 and time.time() - t0 < 25
