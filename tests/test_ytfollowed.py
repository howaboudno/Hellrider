"""Playlists of other people (app/ytfollowed.py): found in pasted links, kept,
and listed after your own everywhere playlists are."""

import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import ytfollowed, ytmusic  # noqa: E402

A, B = "PLaaaaaaaaaaaaaaa", "RDCLAK5uy_bbbbbbbbb"


def test_links_are_found_in_pasted_text():
    text = (f"https://music.youtube.com/playlist?list={A}&si=xyz\n"
            f"https://music.youtube.com/watch?v=abc&list={B} VL{A} "
            f"https://music.youtube.com/browse/VLPLcccccccccccccc hello")
    assert ytfollowed.find_ids(text) == [A, B, "PLcccccccccccccc"]
    # liked songs and mixes are not playlists anybody follows; words are not ids
    assert ytfollowed.find_ids("?list=LM ?list=RDAMVMabcdefghijk averylongword PL") == []


def test_kept_and_listed_after_your_own(tmp_path, monkeypatch):
    monkeypatch.setattr(ytmusic.YTMusic, "_loop", lambda self: None)
    f = ytfollowed.Followed(tmp_path / "f.json")
    f.add("VL" + A, " Tavern ", "t.jpg")
    f.add(B, "Mine after all")
    y = ytmusic.YTMusic(None, lambda t: None)
    try:
        y.playlists = [{"id": "VL" + B, "title": "Mine", "thumb": None}]
        y.followed = ytfollowed.Followed(tmp_path / "f.json")          # as after a restart
        assert y.snapshot()["playlists"] == [
            {"id": "VL" + B, "title": "Mine", "thumb": None},
            {"id": A, "title": "Tavern", "thumb": "t.jpg", "followed": True}]
        y._touch(); v = y.version
        assert y.followed.remove("VL" + A) and not y.followed.remove(A)
        y._touch()
        assert y.version > v and len(y.snapshot()["playlists"]) == 1
    finally:
        y.stop()


def test_a_damaged_file_is_no_reason_to_stop(tmp_path):
    p = tmp_path / "f.json"
    for bad in ([], {"playlists": 3}, {"playlists": [None, {}, {"id": A}]}):
        p.write_text(json.dumps(bad))
        assert [r["id"] for r in ytfollowed.Followed(p).rows()] in ([], [A])


def test_over_the_api(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from app import api
    monkeypatch.setattr(ytmusic.YTMusic, "_loop", lambda self: None)
    y = ytmusic.YTMusic(None, lambda t: None)
    y.followed = ytfollowed.Followed(tmp_path / "f.json", on_change=y._touch)
    played = []
    y.play = lambda playlist_id=None, video_id=None: played.append(playlist_id)

    class Search:
        def playlist_head(self, pid):
            if pid != A:
                raise KeyError("contents")
            return {"title": "Tavern", "thumb": None}

    c = TestClient(api.create_app(SimpleNamespace(settings={"gains": {}}), {"ytm": y, "search": Search(), "lan_url": "http://x"}))
    try:
        follow = lambda **b: c.post("/api/music/playlists/follow", json=b)
        r = follow(text=f"https://music.youtube.com/playlist?list={A} https://music.youtube.com/playlist?list={B}")
        assert r.json() == {"ok": True, "added": ["Tavern"], "have": [], "failed": [B], "left": 0}
        assert follow(playlistId="VL" + A).json()["have"] == ["Tavern"]
        assert follow(text="hello").status_code == 400 and follow(playlistId=B).status_code == 409
        # the list the deck's Playlist key picks from, and its press
        assert c.get("/api/music/playlists").json() == {"playlists": [{"id": A, "name": "Tavern"}]}
        assert c.get(f"/trigger/playlist/{A}").text == "OK" and played == [A]
        assert c.post("/api/music/playlists/unfollow", json={"playlistId": A}).json() == {"ok": True}
        assert c.post("/api/music/playlists/unfollow", json={"playlistId": A}).status_code == 404
    finally:
        y.stop()
