"""Searching YouTube Music - app/ytsearch.py, on answers as ytmusicapi gives them."""

import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import ytsearch

ANSWER = [
    {"category": "Top result", "resultType": "artist", "artists": [{"name": "The Band", "id": "UC1"}], "thumbnails": []},
    {"category": "Songs", "resultType": "song", "title": "One", "videoId": "v1", "artists": [{"name": "The Band"}], "album": {"name": "First"}, "duration": "3:00"},
    {"category": "Videos", "resultType": "video", "title": "Live", "videoId": "v2", "artists": [{"name": "The Band"}]},
    {"category": "Albums", "resultType": "album", "title": "First", "browseId": "MPRE1", "artists": [{"name": "The Band"}], "year": "2001"},
    {"category": "Community playlists", "resultType": "playlist", "title": "Best of", "browseId": "VLPL1", "author": "Someone"},
    {"category": "Artists", "resultType": "artist", "artist": "The Band", "browseId": "UC1"},
    {"category": "Podcasts", "resultType": "podcast", "title": "Talk", "browseId": "P1"},
]


@pytest.fixture
def search(monkeypatch, tmp_path):
    monkeypatch.setattr(ytsearch.paths, "DATA", tmp_path)
    s = ytsearch.Search()
    s.asked = []

    class Client:
        def search(self, q, filter=None, limit=20):
            s.asked.append((q, filter))
            return ANSWER
    s._yt = Client()
    return s


def test_everything_together(search):
    got = search.search("band", None, 40)
    assert [x["type"] for x in got] == ["artist", "song", "video", "album", "playlist", "artist"]
    assert got[0]["title"] == "The Band" and got[0]["browseId"] == "UC1" and search.asked == [("band", None)]


def test_going_back_a_letter_asks_nothing(search):
    for q in ("ban", "band", "ban", "Band "):
        search.search(q, None, 40, typing=True)
    assert [q for q, _ in search.asked] == ["ban", "band"]


def test_only_the_newest_of_what_was_typed_is_looked_up(search):
    begun, go = threading.Event(), threading.Event()
    inner = search._yt.search

    def slow(q, **k):
        begun.set()
        go.wait(5)
        return inner(q, **k)
    search._yt.search = slow
    threads = [threading.Thread(target=search.search, args=("b", None, 40, True))]
    threads[0].start()
    begun.wait(5)
    for q in ("ba", "ban", "band"):
        t = threading.Thread(target=search.search, args=(q, None, 40, True))
        t.start()
        threads.append(t)
        while search._turn < len(threads):
            pass
    go.set()
    for t in threads:
        t.join(5)
    assert [q for q, _ in search.asked] == ["b", "band"]


def test_where_a_song_is_from(search):
    asked = []

    def watch(videoId, limit):
        asked.append(videoId)
        return {"tracks": [{"videoId": videoId, "artists": [{"name": "The Band", "id": "UC1"}, {"name": "A guest", "id": None}],
                            "album": {"name": "First", "id": "MPRE1"} if videoId == "v1" else None}]}
    search._yt.get_watch_playlist = watch
    assert search.about("v1") == {"artists": [{"name": "The Band", "id": "UC1"}], "album": {"name": "First", "id": "MPRE1"}}
    search.about("v1")
    assert search.about("v2")["album"] is None and asked == ["v1", "v2"]          # asked once per song
