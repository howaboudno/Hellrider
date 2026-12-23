"""Session routines: parsing and execution against the real engine (no audio)."""

import copy
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import paths, storage
from app.engine.engine import Engine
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


def test_old_lines_that_start_programs_become_comments(tmp_path, monkeypatch):
    f = tmp_path / "routines.json"
    monkeypatch.setattr(paths, "DATA", tmp_path)
    f.write_text(json.dumps({"start": 'bot join\nopen "C:\\x.exe"\nopen https://example.com', "end": 'run "x"\nclose urls\n'}))
    st = RoutineStore()
    assert parse(st.start) == [["bot", "join"], ["open", "https://example.com"]] and parse(st.end) == [["close", "urls"]]
    assert 'C:\\x.exe' in st.start and json.loads(f.read_text()) == {"start": st.start, "end": st.end}
    assert not any(a.startswith("run") or a.startswith("open") and "http" not in a for a, _ in ACTIONS)
