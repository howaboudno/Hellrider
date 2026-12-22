"""Discord music bot: parked-after-leave semantics, power switch from a
session routine, and the join-in-progress race. No Discord connection:
the bot object is driven directly / with a stand-in."""

import asyncio
import copy
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import storage
from app.discordbot import DiscordMusicBot, clean
from app.engine.engine import Engine
from app.routines import DEFAULT_END, RoutineStore, Runner, _END_V20


class _Tap:
    stereo_on = False

    def stereo_reset(self):
        pass


class _Engine:
    music = _Tap()


def make_bot(**cfg):
    return DiscordMusicBot(_Engine(), {"token": None, "enabled": False, **cfg})


def told(bot, monkeypatch):
    """Wire the real join() to a recording _join, the way test_join_waits_for
    _a_join_in_progress does, so `wanted` and `parked` move for real."""
    import app.discordbot as m
    joins = []

    class Chan:
        def __init__(self, cid):
            self.id = int(cid)
    bot._find_channel = lambda cid: Chan(cid)
    monkeypatch.setattr(m, "discord", type("D", (), {"VoiceChannel": Chan}))

    async def record(ch):
        joins.append(str(ch.id))
        return None
    bot._join = record
    return joins


def test_coming_online_is_not_an_order_to_join(monkeypatch):
    """The boot bug: Hellrider starts with Windows, the power switch is still
    on from the last session, the bot logs in - and on_ready's settle walked
    it straight into the home channel. A fresh run must stay out."""
    bot = make_bot(channel_id="123", enabled=True)
    joins = told(bot, monkeypatch)
    assert bot.parked is True and bot.wanted is None
    asyncio.run(bot._settle())               # what on_ready does after login
    assert joins == []
    bot._run = lambda: None                  # no real login thread here
    bot.start()                              # switching it on is not an order either
    asyncio.run(bot._settle())
    assert joins == [] and bot.parked is True


def test_once_told_it_rejoins_where_it_was_sent_not_the_home_channel(monkeypatch):
    bot = make_bot(channel_id="123")
    joins = told(bot, monkeypatch)
    assert asyncio.run(bot.join("777")) is None      # "bot join" found you in 777
    assert joins == ["777"] and bot.parked is False and bot.wanted == "777"
    bot._vc = None                            # Discord dropped it
    asyncio.run(bot._settle())
    assert joins == ["777", "777"]            # back where it was sent, not to 123


def test_leave_parks_and_nothing_brings_it_back_but_a_join(monkeypatch):
    bot = make_bot(channel_id="123")
    joins = told(bot, monkeypatch)
    asyncio.run(bot.join("123"))
    asyncio.run(bot.leave())
    assert bot.parked and bot.joined is None and bot.wanted is None
    asyncio.run(bot._settle())
    assert joins == ["123"]                   # parked: no auto-rejoin
    assert bot.snapshot()["parked"] is True


def test_a_new_home_channel_does_not_move_the_bot(monkeypatch):
    """Picking the home channel in Settings is a setting, not an order."""
    bot = make_bot(channel_id="123")
    joins = told(bot, monkeypatch)
    bot.cfg = clean({"token": "x", "enabled": True, "channel_id": "123"})
    bot.status = "online"
    fired = []
    bot.fire = lambda coro: (fired.append(coro), coro.close())
    bot.configure({"channel_id": "456"})
    bot.configure({"follow_user_id": "99"})
    assert fired == [] and joins == [] and bot.parked is True
    assert clean({"bitrate_kbps": 96})["bitrate_kbps"] == 96


def test_join_waits_for_a_join_in_progress(monkeypatch):
    """on_ready settling into the home channel while a routine says
    "bot join": the second join must wait, not be refused."""
    import app.discordbot as m
    bot = make_bot(channel_id="1")
    order = []

    class Chan:
        id = 1
    bot._find_channel = lambda cid: Chan()
    monkeypatch.setattr(m, "discord", type("D", (), {"VoiceChannel": Chan}))   # isinstance check

    async def slow_join(ch):
        order.append("start")
        await asyncio.sleep(0.2)
        order.append("end")
        return None
    bot._join = slow_join

    async def both():
        bot._join_lock = asyncio.Lock()
        a = asyncio.create_task(bot.join("1"))
        await asyncio.sleep(0.05)
        b = asyncio.create_task(bot.join("1"))
        return await asyncio.gather(a, b)
    res = asyncio.run(both())
    assert res == [None, None] and order == ["start", "end", "start", "end"]


def test_wait_online_states():
    bot = make_bot()
    bot.status = "online"
    bot.wait_online(0.5)
    bot.status = "error"; bot.error = "bad token"
    with pytest.raises(RuntimeError, match="bad token"):
        bot.wait_online(0.5)
    bot.status = "starting"
    t0 = time.monotonic()
    with pytest.raises(RuntimeError, match="did not come online"):
        bot.wait_online(0.4)
    assert 0.3 < time.monotonic() - t0 < 2.0


class FakeBot:
    """Status machine only: enabled -> online after a moment; join/leave tracked."""

    def __init__(self, token="tok", home="home1"):
        self.cfg = {"token": token, "enabled": False, "follow_user_id": None, "channel_id": home}
        self.status = "off"
        self.guilds = [{"id": "g", "name": "Guild", "channels": [
            {"id": "home1", "name": "D&D", "members": []},
            {"id": "other", "name": "Lobby", "members": [{"id": "u1", "name": "DM"}]}]}]
        self.joined = None
        self.log = []
        self._loop = True

    def configure(self, fields):
        self.cfg = {**self.cfg, **fields}
        self.log.append(("configure", dict(fields)))
        if self.cfg["enabled"] and self.cfg["token"]:
            self.status = "starting"
            threading.Timer(0.15, self._online).start()
        elif not self.cfg["enabled"]:
            self.status = "off"; self.joined = None
        return self.cfg

    def _online(self):
        if self.status == "starting":
            self.status = "online"

    def wait_online(self, timeout=30.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end and self.status not in ("online", "joined"):
            time.sleep(0.02)
        if self.status not in ("online", "joined"):
            raise RuntimeError("timeout")

    def join(self, cid):
        async def go():
            self.joined = {"channel_id": cid}; self.status = "joined"
            self.log.append(("join", cid))
        return go()

    def leave(self):
        async def go():
            self.joined = None; self.status = "online"; self.log.append(("leave",))
        return go()

    def call(self, coro, timeout=15):
        return asyncio.run(coro)


def run_routine(runner, text):
    assert runner.run("start", text)
    for _ in range(200):
        if not runner.state["running"]:
            break
        time.sleep(0.05)
    return {s["line"]: (s["status"], s["detail"]) for s in runner.state["steps"]}


def test_routine_bot_join_switches_the_bot_on_and_off(tmp_path, monkeypatch):
    from app import paths
    monkeypatch.setattr(paths, "SETTINGS_JSON", tmp_path / "settings.json")
    s = copy.deepcopy(storage.DEFAULT_SETTINGS); s["block_size"] = 256
    e = Engine(s)
    bot = FakeBot()
    r = Runner(e, bot=bot)
    st = run_routine(r, "bot join")
    assert st["bot join"] == ("ok", "joined home channel")      # off -> on -> joined home
    assert bot.cfg["enabled"] is True and e.settings["discord"]["enabled"] is True
    assert storage.read_settings(paths.SETTINGS_JSON)["discord"]["enabled"] is True
    # knows who I am: joins the channel I'm in instead of home
    bot.cfg["follow_user_id"] = "u1"
    st = run_routine(r, "bot join")
    assert st["bot join"] == ("ok", "joined Lobby")
    st = run_routine(r, "bot leave")
    assert st["bot leave"] == ("ok", "left") and bot.status == "online"
    st = run_routine(r, "bot off")
    assert st["bot off"] == ("ok", "off") and bot.status == "off"
    assert storage.read_settings(paths.SETTINGS_JSON)["discord"]["enabled"] is False
    st = run_routine(r, "bot leave\nbot on\nbot frob")
    assert st["bot leave"][0] == "ok" and st["bot leave"][1] == "bot is not online"
    assert st["bot on"] == ("ok", "online") and st["bot frob"][0] == "failed"
    # no token: a clear message instead of a hang
    bot2 = FakeBot(token=None); r2 = Runner(e, bot=bot2)
    st = run_routine(r2, "bot join")
    assert st["bot join"][0] == "failed" and "token" in st["bot join"][1]


def test_end_routine_upgrades_from_v20_default(tmp_path, monkeypatch):
    from app import paths
    monkeypatch.setattr(paths, "DATA", tmp_path)
    storage.atomic_write_json(tmp_path / "routines.json", {"start": "bot join\n", "end": _END_V20})
    rs = RoutineStore()
    assert rs.end == DEFAULT_END and "bot off" in rs.end
    assert storage.load_json(tmp_path / "routines.json", {})["end"] == DEFAULT_END
    storage.atomic_write_json(tmp_path / "routines.json", {"start": "x\n", "end": "bot leave\nmusic stop\n"})
    assert RoutineStore().end == "bot leave\nmusic stop\n"                # an edited routine is left alone


def test_a_restarted_bot_goes_back_where_it_was():
    from app.discordbot import DiscordMusicBot
    started = []

    class Eng:
        class music:
            stereo_on = False
        def follow_music(self):
            pass
        def _bump(self):
            pass

    b = DiscordMusicBot(Eng(), {"token": None})
    b.start = lambda rejoin=None: started.append(rejoin)
    b.parked, b.wanted = False, "42"
    b.restart()
    b.parked, b.wanted = True, None
    b.restart()
    assert started == ["42", None]
    b.resume("7")
    assert (b.parked, b.wanted) == (False, "7")
