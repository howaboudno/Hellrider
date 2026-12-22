"""The YouTube Music library (app/ytlibrary.py) with a stand-in for the window
program. The page script it runs is tested in test_ytlibrary_page.py."""

import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import ytfollowed, ytlibrary, ytmusic  # noqa: E402

OWN, THEIRS, HAND = "PLoooooooooooooo", "PLtttttttttttttt", "PLhhhhhhhhhhhhhh"
ANSWER = {"signedIn": True, "playlists": [
    {"id": "LM", "title": "Liked Music"}, {"id": OWN, "title": "Mine", "owned": True},
    {"id": THEIRS, "title": "Swamp", "by": "Cephean", "thumb": "https://x/y.jpg", "owned": False}]}

FAKE = """
import json, sys, time, pathlib
a = dict(zip(sys.argv[2::2], sys.argv[3::2])); plan = json.loads(pathlib.Path(sys.argv[1]).read_text())
pathlib.Path(a["--data"]).mkdir(exist_ok=True)
assert pathlib.Path(a["--script"]).exists()
time.sleep(plan.get("sleep", 0))
if "answer" in plan: pathlib.Path(a["--out"]).write_text(json.dumps(plan["answer"]), encoding="utf-8")
sys.exit(plan.get("code", 0))
"""


@pytest.fixture
def desk(tmp_path):
    (tmp_path / "fake.py").write_text(FAKE)
    plan = tmp_path / "plan.json"

    class Desk:
        folder = tmp_path

        def plan(self, **p):
            plan.write_text(json.dumps(p))

        def library(self):
            return ytlibrary.Library(tmp_path, program=lambda: [sys.executable, str(tmp_path / "fake.py"), str(plan)])

    return Desk()


def test_sign_in_read_and_sign_out(desk):
    desk.plan(answer=ANSWER)
    lib = desk.library()
    assert not lib._run("read") and not lib.signed_in       # never opened unasked before a sign-in
    assert lib.sign_in() is None
    end = time.time() + 10
    while (not lib.signed_in or lib.busy) and time.time() < end:      # busy: it still writes it down
        time.sleep(0.05)
    assert [r["title"] for r in lib.rows()] == ["Mine", "Swamp"]
    assert not (desk.folder / "ytm_library.new.tmp").exists()
    again = desk.library()                                   # after a restart: there at once
    assert again.signed_in and again.rows() == lib.rows()
    again.sign_out()
    assert not again.signed_in and not again.rows() and not (desk.folder / "ytmusic").exists()
    assert not desk.library().signed_in


def test_what_goes_wrong_keeps_the_list(desk):
    desk.plan(answer=ANSWER)
    lib = desk.library()
    assert lib._run("signin")
    desk.plan(answer={"error": "boom"})
    assert not lib._run("read") and "boom" in lib.error and lib.signed_in and len(lib.rows()) == 2
    desk.plan(code=4)
    assert not lib._run("read") and "too long" in lib.error and lib.signed_in
    desk.plan(answer={"signedIn": False})
    assert not lib._run("read") and "Sign in again" in lib.error and not lib.signed_in and len(lib.rows()) == 2
    lib.error = ""
    desk.plan(code=3)
    assert not lib._run("signin") and lib.error == ""         # closing the window is no error
    assert lib.snapshot()["busy"] == ""


def test_no_window_program(tmp_path):
    lib = ytlibrary.Library(tmp_path, program=lambda: None)
    assert not lib._run("signin") and "cannot run" in lib.error


def test_listed_once_each_in_order(desk, monkeypatch):
    monkeypatch.setattr(ytmusic.YTMusic, "_loop", lambda self: None)
    desk.plan(answer=ANSWER)
    y = ytmusic.YTMusic(None, lambda t: None)
    try:
        y.library = desk.library()
        y.followed = ytfollowed.Followed(desk.folder / "f.json")
        y.followed.add(THEIRS, "Swamp, by hand")
        y.followed.add(HAND, "By hand")
        y.playlists = []                                     # YouTube Music Desktop has none until a song is loaded
        y._touch(); v = y.version
        assert y.library._run("signin")
        y._touch()
        assert y.version > v
        rows = y.snapshot()["playlists"]
        assert [(r["title"], bool(r.get("followed")), bool(r.get("saved"))) for r in rows] == [
            ("Mine", False, True), ("Swamp", True, True), ("By hand", True, False)]
        y.playlists = [{"id": OWN, "title": "Mine", "thumb": None}]
        assert [r["title"] for r in y.snapshot()["playlists"]] == ["Mine", "Swamp", "By hand"]
    finally:
        y.stop()
