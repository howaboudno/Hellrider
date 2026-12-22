"""Session routines: parsing and execution against the real engine (no audio)."""

import copy
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import storage
from app.engine.engine import Engine
from app.routines import Runner, parse


def test_parse_lines_quotes_and_comments():
    steps = parse('''
# comment
bot join
music search "dnd ambience tavern"   # trailing comment
open https://example.com/a#frag
open "C:\\Program Files\\Obsidian\\Obsidian.exe"
run "echo hi # kept"
wait 2
''')
    assert steps == [["bot", "join"], ["music", "search", "dnd ambience tavern"],
                     ["open", "https://example.com/a#frag"],
                     ["open", "C:\\Program Files\\Obsidian\\Obsidian.exe"],
                     ["run", "echo hi # kept"], ["wait", "2"]]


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
    assert st["voice dry"] == "ok" and st["preview off"] == "ok" and st["wait 0.1"] == "ok"
    assert e.active_id is None and e.preview_on is False
    assert any(ev.get("message") == "hello table" for ev in events)
    # a second run while idle is accepted; a run while running is refused
    assert r.run("end", "wait 0.3") and not r.run("end", "wait 0.1")
