"""The Hue Bridge: who it has to be, pairing, and the steps of a routine, against a pretend one."""

import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fake_hue import KEY, NUMBER, FakeBridge, certificate, signer

from app import hue as hue_mod
from app.hue import Hue, HueError, home_address, xy
from app.routines import Runner, parse


@pytest.fixture(scope="module")
def certs(tmp_path_factory):
    d = tmp_path_factory.mktemp("certs")
    philips, other = signer(d, "philips"), signer(d, "other")
    return {"signers": philips[0].read_text(), "good": certificate(d, NUMBER, philips, "good"), "upper": certificate(d, NUMBER.upper(), philips, "upper"),
            "neighbour": certificate(d, "001788fffe000002", philips, "neighbour"), "forged": certificate(d, NUMBER, other, "forged"),
            "own": certificate(d, NUMBER, None, "own"), "own2": certificate(d, NUMBER, None, "own2")}


@pytest.fixture
def world(certs, monkeypatch, tmp_path):
    """Starts bridges, one at a time answering at the address."""
    monkeypatch.setattr(hue_mod, "SIGNERS", certs["signers"])
    monkeypatch.setattr(hue_mod, "home_address", lambda a: a)
    monkeypatch.setattr(hue_mod, "PACE", dict.fromkeys(hue_mod.PACE, 0))
    up = []

    def start(cert="good", **more) -> FakeBridge:
        b = FakeBridge(certs[cert], **more)
        up.append(b)
        monkeypatch.setattr(hue_mod, "PORT", b.port)
        return b
    start.data = tmp_path
    yield start
    for b in up:
        b.stop()


def settle(h: Hue) -> dict:
    end = time.time() + 10
    while h.pairing and h.pairing["state"] == "press" and time.time() < end:
        time.sleep(0.05)
    return h.snapshot()


@pytest.fixture
def paired(world):
    b, h = world(), Hue(world.data)
    b.pressed = True
    h.pair("127.0.0.1")
    assert settle(h)["paired"]
    b.asked.clear()
    return h, b


def steps(h, *lines):
    r = Runner(None, hue=h)
    return [r._do(parse(x)[0]) for x in lines]


def test_only_an_address_at_home():
    assert home_address(" 192.168.1.20 ") == "192.168.1.20" and home_address("10.0.0.5") and home_address("172.20.1.1")
    for bad in (None, "", "bridge.local", "127.0.0.1", "169.254.1.1", "8.8.8.8", "172.32.0.1", "0.0.0.0", "192.168.1.20:80", "192.168.1.20/x", "::1", "evil.com#192.168.1.1", 5):
        with pytest.raises(ValueError):
            home_address(bad)


def test_pairing_waits_for_the_button(world):
    b, h = world(), Hue(world.data)
    h.pair("127.0.0.1")
    s = h.snapshot()
    assert s["pairing"]["state"] == "press" and 50 < s["pairing"]["left"] <= 60 and not s["paired"]
    time.sleep(0.3)
    assert not h.key
    b.pressed = True
    s = settle(h)
    assert s["paired"] and s["pairing"]["state"] == "done" and not s["own_certificate"]
    assert KEY not in json.dumps(s)
    again = Hue(world.data)                                  # after a restart
    assert again.key == KEY and again.number == NUMBER
    asked = next(x for x in b.asked if x[1] == "/api")
    assert asked[3] == {"devicetype": "hellrider#windows"}   # nothing about this PC or its user
    again.forget()
    assert not (world.data / "hue.json").exists() and not again.snapshot()["paired"]
    with pytest.raises(HueError, match="no Hue Bridge"):
        again.do(["back"])


def test_a_cancelled_pairing_stays_cancelled(world):
    b, h = world(), Hue(world.data)
    h.pair("127.0.0.1")
    h.cancel()
    b.pressed = True
    time.sleep(1.5)
    assert not h.key and h.snapshot()["pairing"] is None


def test_the_button_in_time(world, monkeypatch):
    monkeypatch.setattr(hue_mod, "WAIT", 0.5)
    world()
    h = Hue(world.data)
    h.pair("127.0.0.1")
    s = settle(h)
    assert s["pairing"]["state"] == "over" and "not pressed" in s["pairing"]["why"] and not s["paired"]


def test_what_is_not_a_bridge_cannot_be_paired(world):
    h = Hue(world.data)
    for cert, more, why in (("forged", {}, "not|cannot"), ("good", {"number": "001788fffe00beef"}, "not a Hue"), ("good", {"model": "BSB001"}, "round")):
        world(cert, **more)
        with pytest.raises(ValueError, match=why):
            h.pair("127.0.0.1")
    hue_mod.PORT = 1                                         # nobody there
    with pytest.raises(ValueError, match="does not answer"):
        h.pair("127.0.0.1")
    assert not h.snapshot()["paired"] and h.pairing is None


@pytest.mark.parametrize("cert", ["forged", "neighbour", "own"])
def test_the_key_goes_to_the_paired_bridge_only(paired, world, cert):
    h, _ = paired
    thief = world(cert)                                      # somebody else at that address
    with pytest.raises(HueError):
        h.do(["room", "Living room", "off"])
    with pytest.raises(ValueError):
        h.move("127.0.0.1")
    assert thief.asked == []


def test_a_bridge_that_signed_its_own_certificate(world):
    b, h = world("own"), Hue(world.data)
    b.pressed = True
    h.pair("127.0.0.1")
    assert settle(h)["own_certificate"] and h.do(["all", "off"])
    thief = world("own2")                                    # the same number, another certificate
    with pytest.raises(HueError, match="cannot prove"):
        h.do(["all", "on"])
    assert thief.asked == []


def test_a_number_in_capitals(world):
    b, h = world("upper"), Hue(world.data)
    b.pressed = True
    h.pair("127.0.0.1")
    assert settle(h)["paired"]


def test_rooms_scenes_and_lamps(paired):
    h, _ = paired
    assert h.things() == {"rooms": [{"name": "Living room", "scenes": ["Relax", "Whole day"]}, {"name": "Study", "scenes": ["Relax"]}, {"name": "Table", "scenes": []}],
                          "lamps": [{"name": "Ceiling", "color": True}, {"name": "Corner", "color": True}, {"name": "Desk", "color": False}]}


def test_the_steps(paired):
    h, b = paired
    said = steps(h, 'hue scene "living ROOM" "Relax"', 'hue scene Study Relax', 'hue scene "Living room" "Whole day"', 'hue room "Living room" off',
                 'hue room Table brightness 40', 'hue lamp Corner color ff0000   # red', 'hue lamp Desk on', "hue all off")
    assert b.changes() == [("scene/s1", {"recall": {"action": "active"}}), ("scene/s2", {"recall": {"action": "active"}}),
                           ("smart_scene/s3", {"recall": {"action": "activate"}}), ("grouped_light/g1", {"on": {"on": False}}),
                           ("grouped_light/g3", {"on": {"on": True}, "dimming": {"brightness": 40}}),
                           ("light/l2", {"on": {"on": True}, "color": {"xy": xy("ff0000")}}), ("light/l3", {"on": {"on": True}}),
                           ("grouped_light/g0", {"on": {"on": False}})]
    assert said[0] == "Relax in Living room" and said[4] == "Table: 40 %" and said[-1] == "everything: off"
    assert xy("ff0000") == {"x": 0.6401, "y": 0.33} and xy("000000") == {"x": 0.3127, "y": 0.329}


@pytest.mark.parametrize("line, why", [
    ('hue room "Kitchen" on', "no room called 'Kitchen' - there is: Living room, Study, Table"), ('hue scene Study "Whole day"', "no scene in Study"),
    ("hue room Study color ff0000", "no lamp with colours"), ("hue lamp Desk brightness 0", "1 to 100"), ("hue lamp Desk brightness 101", "1 to 100"),
    ("hue lamp Desk color red", "color ff8800"), ("hue lamp Desk on 5", "on | off"), ("hue", "hue scene"), ("hue room", "hue scene"), ("hue lamp ../../x on", "no lamp")])
def test_steps_that_cannot_be(paired, line, why):
    h, b = paired
    with pytest.raises(HueError) as e:
        steps(h, line)
    assert why in str(e.value) and b.changes() == []


def test_the_lights_go_back(paired, world):
    h, b = paired
    assert steps(h, "hue back") == ["no routine changed the lights"]
    steps(h, 'hue room "Living room" brightness 10')
    b.house["l1"].update(on={"on": False}, dimming={"brightness": 10})
    b.house["l2"].update(color={"xy": {"x": 0.1, "y": 0.1}})
    h = Hue(world.data)                                      # Hellrider was restarted during the session
    steps(h, 'hue scene "Living room" Relax', "hue lamp Desk on")
    b.asked.clear()
    assert steps(h, "hue back") == ["3 lamps as they were"]
    assert b.changes() == [("light/l1", {"on": {"on": True}, "dimming": {"brightness": 80.0}, "color_temperature": {"mirek": 366}}),
                           ("light/l2", {"on": {"on": True}, "dimming": {"brightness": 30.0}, "color": {"xy": {"x": 0.6, "y": 0.3}}}),
                           ("light/l3", {"on": {"on": False}})]
    assert steps(h, "hue back") == ["no routine changed the lights"]


def test_lights_of_days_ago_do_not_come_back(paired):
    h, b = paired
    steps(h, "hue lamp Desk on")
    h.before["at"] -= hue_mod.KEEP + 1
    b.asked.clear()
    h._seen = (0.0, {})
    assert steps(h, "hue back") == ["no routine changed the lights"] and b.changes() == []
    steps(h, "hue lamp Desk off")                            # and the next routine looks again: the lamp is on now
    assert h.before["lamps"] == {"l3": {"on": {"on": True}, "dimming": {"brightness": 50.0}}}


def test_what_the_bridge_refuses(paired):
    h, b = paired
    b.answers = [(403, None)]
    with pytest.raises(HueError, match="pair it again"):
        h.things()
    b.answers = [(429, None)]                                # too busy: once more
    assert h.things()["lamps"]
    h.things()
    b.answers = [(207, {"errors": [{"description": "device has communication issues"}], "data": []})]
    with pytest.raises(HueError, match="communication issues"):
        h._put("light", "l1", {"on": {"on": True}})
    b.answers = [(200, ["not", "a", "bridge"])]
    with pytest.raises(HueError):
        h.things()


def test_a_routine_goes_on_without_the_bridge(paired):
    h, b = paired
    b.stop()
    from test_routines import run_all
    assert [s["status"] for s in run_all(Runner(_Quiet(), hue=h), "hue all off\nwait 0")] == ["failed", "ok"]


class _Quiet:
    def _bump(self): pass
    def _event(self, *a): pass
