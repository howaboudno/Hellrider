"""Listen again and Mixes for you, from Hellrider's own play history."""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import paths, ytsearch  # noqa: E402


def test_what_you_play_most_comes_first(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "DATA", tmp_path)
    s = ytsearch.Search()
    plays = [("a", "Bardify"), ("b", "Bardify"), ("a", "Bardify"), ("c", "Yoko Shimomura, Square"),
             ("a", "Bardify"), ("c", "Yoko Shimomura, Square"), ("d", "Nobody")]
    for vid, artist in plays:
        s.note_playing({"id": vid, "title": vid.upper(), "artist": artist, "thumb": None})
        s.note_playing({"id": "x", "title": "X", "artist": "Nobody"})        # something in between
    h = s.home()
    assert [x["videoId"] for x in h["listen_again"]][:2] == ["x", "a"]
    mixes = {m["title"]: m for m in h["mixes"]}
    assert mixes["Bardify mix"]["videoId"] == "a" and mixes["Bardify mix"]["mix"] is True
    assert "Yoko Shimomura mix" in mixes                     # the first of several artists
    again = ytsearch.Search()                                # kept across a restart
    assert again.plays["a"]["n"] == 3


def test_old_history_counts_once(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "DATA", tmp_path)
    from app import storage
    storage.atomic_write_json(tmp_path / "music_recent.json",
                              {"recent": [{"id": "a", "title": "A", "artist": "B", "t": time.time()}]})
    h = ytsearch.Search().home()
    assert [x["videoId"] for x in h["listen_again"]] == ["a"] and h["mixes"][0]["title"] == "B mix"
