"""Per-app output / input (mixer.py + appdevices.py), without touching Windows."""

import pytest

from app import appdevices as A
from app.mixer import Mixer


class Fake:
    def __init__(self, have=None, fail=False):
        self.have, self.sets, self.fail = have or {}, [], fail

    def get(self, pid, kind):
        return self.have.get((pid, kind), "")

    def set(self, pid, kind, device_id):
        if self.fail:
            raise OSError("Windows refused")
        self.sets.append((pid, kind, device_id))


def app(exe="discord.exe", pid=7, **kw):
    return {"pid": pid, "exe": exe, "name": exe, "routable": True, "output": "", "input": "", "rule": None, **kw}


@pytest.fixture
def mixer(monkeypatch, tmp_path):
    monkeypatch.setattr("app.mixer.threading.Thread", lambda **k: type("T", (), {"start": lambda s: None})())
    monkeypatch.setattr("app.mixer.paths.DATA", tmp_path)
    m = Mixer()
    m._app_devices = Fake()
    m.sessions = [app(), app("system", 0, routable=False)]
    m.devices = [{"id": "{out}", "kind": "playback"}, {"id": "{mic}", "kind": "recording"}]
    return m


def test_device_paths_round_trip():
    for kind in ("playback", "recording"):
        path = A.to_path("{0.0.0.00000000}.{abc}", kind)
        assert path.startswith("\\\\?\\SWD#MMDEVAPI#{0.0.0") and A.from_path(path) == "{0.0.0.00000000}.{abc}"
    assert A.to_path("", "playback") == "" and A.from_path("") == ""


def test_only_real_devices_and_apps_are_accepted(mixer):
    for bad in ((99, "output", "{out}"), (0, "output", "{out}"), (7, "output", "{gone}"), (7, "output", "{mic}")):
        with pytest.raises(ValueError):
            mixer.set_app_device(*bad)
    mixer.set_app_device(7, "output", "{out}")
    mixer.set_app_device(7, "input", "")
    assert mixer._pending == [("output", 7, "{out}"), ("input", 7, "")]


def test_a_choice_is_remembered_and_default_forgets_it(mixer):
    a = app()
    mixer._rules = {"discord.exe": {"volume": 80}}
    mixer._set_route(a, "output", "{out}", remember=True)
    assert mixer._rules["discord.exe"] == {"volume": 80, "output": "{out}"} and a["output"] == "{out}"
    mixer._set_route(a, "output", "", remember=True)
    assert mixer._rules["discord.exe"] == {"volume": 80}
    assert mixer._app_devices.sets == [(7, "playback", "{out}"), (7, "playback", "")]


def test_a_remembered_device_is_applied_once_when_the_app_appears(mixer):
    mixer._rules = {"discord.exe": {"output": "{out}"}}
    for _ in range(3):
        a = app()
        mixer._route(a)
        assert a["output"] == "{out}"
    assert mixer._app_devices.sets == [(7, "playback", "{out}")]
    mixer._app_devices = Fake({(8, "playback"): "{out}"})       # Windows still knows it: leave it
    mixer._route(app(pid=8))
    assert mixer._app_devices.sets == []


def test_a_refusal_is_shown_and_not_remembered(mixer):
    mixer._app_devices = Fake(fail=True)
    mixer._set_route(app(), "output", "{out}", remember=True)
    assert "refused" in mixer.route_error and mixer._rules == {}


def test_removing_a_rule_gives_the_device_back(mixer):
    mixer._rules = {"discord.exe": {"output": "{out}"}}
    mixer.set_rule("discord.exe", remove=True)
    assert mixer._pending == [("output", 7, "")] and not mixer._rules
