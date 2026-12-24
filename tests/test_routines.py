"""Session routines: parsing and execution against the real engine (no audio)."""

import copy
import ctypes
import io
import json
import os
import sys
import threading
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

from app import paths, programs, storage
from app.engine.engine import Engine
from app.programs import Programs, refusal
from app.routines import ACTIONS, RoutineStore, Runner, parse


def test_parse_lines_quotes_and_comments():
    steps = parse('''
# comment
bot join
music search "dnd ambience tavern"   # trailing comment
open https://example.com/a#frag
wait 2
''')
    assert steps == [["bot", "join"], ["music", "search", "dnd ambience tavern"],
                     ["open", "https://example.com/a#frag"],
                     ["wait", "2"]]


def test_words_are_read_the_way_the_boxes_write_them():
    from app.routines import numbered, words
    assert words("sound \"Hit #2\"  # the second") == ["sound", "Hit #2"] and words("voice Dragon's roar") == ["voice", "Dragon's", "roar"]
    assert words("say 'he said \"no\"'") == ["say", 'he said "no"'] and words('say "open quote') == ["say", '"open', "quote"]
    assert words("#only") == words("  ") == [] and words('voice ""') == ["voice", ""]
    assert numbered("a\n\n# b\nc d") == [(0, ["a"]), (3, ["c", "d"])]


def run_all(r, text) -> list[dict]:
    assert r.run("start", text)
    end = time.time() + 20
    while r.state["running"] and time.time() < end:
        time.sleep(0.02)
    return r.state["steps"]


def test_runner_executes_engine_actions_and_reports_failures():
    s = copy.deepcopy(storage.DEFAULT_SETTINGS)
    s["block_size"] = 256
    e = Engine(s)
    events = []
    e.notify = events.append
    r = Runner(e)                              # no ytm / bot: those steps must fail cleanly
    ok = r.run("start", '''
voice "Goblin"
preview on
say "hello table"
bot join
music play
voice dry
preview off
frobnicate now
run "echo x"
open "C:\\Windows\\System32\\calc.exe"
open file:///C:/Windows/win.ini
wait 0.1
''')
    assert ok
    for _ in range(100):
        if not r.state["running"]:
            break
        time.sleep(0.05)
    st = {s_["line"]: s_["status"] for s_ in r.state["steps"]}
    assert st["voice Goblin"] == "ok" and st["preview on"] == "ok" and st["say hello table"] == "ok"
    assert st["bot join"] == "failed" and st["music play"] == "failed" and st["frobnicate now"] == "failed"
    assert [s_["status"] for s_ in r.state["steps"] if s_["line"].startswith(("run", "open"))] == ["failed"] * 3
    assert st["voice dry"] == "ok" and st["preview off"] == "ok" and st["wait 0.1"] == "ok"
    assert e.active_id is None and e.preview_on is False
    assert any(ev.get("message") == "hello table" for ev in events)
    # a second run while idle is accepted; a run while running is refused
    assert r.run("end", "wait 0.3") and not r.run("end", "wait 0.1")


def test_old_lines_commands_go_and_programs_come_back(tmp_path, monkeypatch):
    f = tmp_path / "routines.json"
    monkeypatch.setattr(paths, "DATA", tmp_path)
    f.write_text(json.dumps({"start": 'bot join\n# no longer possible: open "C:\\x.exe"\nopen https://example.com\n# open "mine"', "end": 'run "x"\nclose urls\n'}))
    st = RoutineStore()
    assert parse(st.start) == [["bot", "join"], ["open", "C:\\x.exe"], ["open", "https://example.com"]] and parse(st.end) == [["close", "urls"]]
    assert '# open "mine"' in st.start and json.loads(f.read_text()) == {"start": st.start, "end": st.end}
    assert RoutineStore().end == st.end == '# no longer possible: run "x"\nclose urls\n'
    assert not any(a.startswith("run") for a, _ in ACTIONS)


@pytest.fixture
def mine(tmp_path, monkeypatch):
    """Two approved programs, and what was started."""
    monkeypatch.setattr(paths, "DATA", tmp_path)
    picks, started = [], []
    monkeypatch.setattr(programs, "start", started.append)
    monkeypatch.setattr(programs.os.path, "isfile", lambda p: "gone" not in p)
    p = Programs(choose=lambda: picks.pop(0))
    p.picks, p.started = picks, started
    for x in ("C:\\Apps\\Obsidian.exe", "C:\\Menu\\Obsidian.lnk", "C:\\Apps\\gone.exe"):
        picks.append(x)
        p.approve()
    return p


def test_only_an_approved_program_opens(mine):
    assert [r["name"] for r in mine.snapshot()] == ["Obsidian", "Obsidian 2", "gone"]
    r = Runner(None, programs=mine)
    for line in ('open "Obsidian"', "open obsidian 2", 'open "C:\\Apps\\Obsidian.exe"'):
        assert r._do(parse(line)[0]) == "opened"
    assert mine.started == ["C:\\Apps\\Obsidian.exe", "C:\\Menu\\Obsidian.lnk", "C:\\Apps\\Obsidian.exe"]
    for line in ("open calc", 'open "C:\\Windows\\System32\\calc.exe"', "open Obsidian --flag", 'open "Obsidian" "C:\\x.txt"', "open Obs", "open", 'open ""',
                 'open "C:\\Apps\\..\\Apps\\Obsidian.exe"', "open C:\\Apps\\Obsidian.exe & calc", "open file:///C:/Apps/Obsidian.exe", "open shell:startup",
                 "open obsidian://x", "open gone", "run Obsidian"):
        with pytest.raises(RuntimeError):
            r._do(parse(line)[0])
    assert len(mine.started) == 3


def test_what_can_be_approved_and_taken_back(mine):
    for bad in ("\\\\server\\x\\a.exe", "//server/x/a.exe", "\\\\?\\C:\\a.exe", "C:a.exe", "a.exe", "C:\\a.bat", "C:\\a.ps1", "C:\\a.exe:b.txt", "C:\\readme.txt"):
        assert refusal(bad), bad
        mine.picks.append(bad)
        with pytest.raises(ValueError):
            mine.approve()
    mine.picks += [None, "c:\\apps\\OBSIDIAN.exe"]
    assert mine.approve() is None and mine.approve()["name"] == "Obsidian" and len(mine.rows) == 3       # cancelled; there already
    assert mine.remove(mine.rows[0]["id"]) and not mine.remove("x")
    assert [r["name"] for r in Programs().rows] == ["Obsidian 2", "gone"]                                # and it is kept
    with pytest.raises(RuntimeError):
        mine.open("Obsidian")
    (paths.DATA / "programs.json").write_text('[{"id": "a", "name": "x", "path": "\\\\\\\\s\\\\x.exe"}, 5, {"id": 1}]')
    assert Programs().rows == []


def test_one_window_at_a_time(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "DATA", tmp_path)
    go, there = threading.Event(), threading.Event()
    p = Programs(choose=lambda: (there.set(), go.wait(5)) and None)
    t = threading.Thread(target=p.approve)
    t.start()
    there.wait(5)
    with pytest.raises(ValueError):
        p.approve()
    go.set()
    t.join()
    assert p.approve() is None


def test_over_the_api_nothing_can_name_a_program(app_url):
    import urllib.request

    def ask(path, method="GET", body=None, kind="application/json"):
        with urllib.request.urlopen(urllib.request.Request(app_url + path, body, {"Content-Type": kind}, method=method), timeout=10) as r:
            return json.load(r)
    evil = {"path": "C:\\Windows\\System32\\calc.exe", "name": "calc", "programs": [{"id": "a", "name": "calc", "path": "C:\\Windows\\System32\\calc.exe"}]}
    assert ask("/api/programs", "POST", json.dumps(evil).encode())["added"] is None
    z = io.BytesIO()
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("presets_user.json", "{}")
        f.writestr("programs.json", json.dumps(evil["programs"]))
        f.writestr("routines.json", json.dumps({"start": "open calc", "end": "run calc"}))
    body = b'--x\r\nContent-Disposition: form-data; name="file"; filename="b.zip"\r\nContent-Type: application/zip\r\n\r\n' + z.getvalue() + b"\r\n--x--\r\n"
    r = ask("/api/restore", "POST", body, "multipart/form-data; boundary=x")
    assert r["ok"] and r["files"] == 2 and r["switched_off"] == 1
    assert ask("/api/programs")["programs"] == []
    ask("/api/routines/run", "POST", b'{"name": "start"}')
    for _ in range(50):
        st = ask("/api/routines")["state"]
        if st["steps"] and not st["running"]:
            break
        time.sleep(0.1)
    assert [s["status"] for s in st["steps"]] == ["failed"] and "approve" in st["steps"][0]["detail"]


@pytest.fixture(scope="module")
def app_url():
    from conftest import spawn_app
    a = spawn_app()
    yield a.url
    a.stop()


@pytest.mark.skipif(os.name != "nt", reason="Windows' own file window")
@pytest.mark.parametrize("answer", ["choose", "cancel"])
def test_windows_own_window(answer):
    user, got = ctypes.WinDLL("user32"), []
    user.FindWindowW.restype = user.GetDlgItem.restype = ctypes.c_void_p
    user.GetDlgItem.argtypes = [ctypes.c_void_p, ctypes.c_int]
    user.SendMessageW.argtypes = user.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_wchar_p]
    calc = os.path.join(os.environ["SystemRoot"], "System32", "calc.exe")
    t = threading.Thread(target=lambda: got.append(programs._window()), daemon=True)
    t.start()
    end, w = time.time() + 20, None
    while time.time() < end and not (w and user.IsWindowVisible(ctypes.c_void_p(w))):
        time.sleep(0.2)
        w = user.FindWindowW("#32770", programs.TITLE)
    assert w, "the window did not open"
    time.sleep(1)
    if answer == "choose":
        user.SendMessageW(user.GetDlgItem(w, 0x47C), 0x000C, 0, calc)       # WM_SETTEXT in "File name"
    user.PostMessageW(w, 0x0111, 1 if answer == "choose" else 2, None)      # WM_COMMAND: Open / Cancel
    t.join(15)
    assert not t.is_alive() and (got[0].lower() == calc.lower() if answer == "choose" else got == [None])
