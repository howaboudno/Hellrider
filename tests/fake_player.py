"""Stands in for HellriderWindow.exe --player where there is no WebView2: the
same lines in and out, with the songs of tests/fake_ytm."""

import json
import os
import sys
import threading
import time

SONGS = {"s1": ("First song", "Band A"), "s2": ("Second song", "Band A"), "s3": ("Third song", "Band B"), "s4": ("Fourth song", "Band C")}
LISTS = {"PLown": ["s1", "s2", "s3"], "PLfollowed": ["s3", "s4"], "LM": ["s2"]}
lock = threading.RLock()
queue, at, playing, pos, vol, muted, repeat, shuffled, likes, plist, out = [], -1, False, 0.0, 80, False, 0, False, {}, None, ""


def say(o):
    with lock:
        sys.stdout.write((o if isinstance(o, str) else "page " + json.dumps(o)) + "\n")
        sys.stdout.flush()


def state():
    now = queue[at] if 0 <= at < len(queue) else None
    items = [{"title": SONGS[s][0], "author": SONGS[s][1], "duration": "1:00", "videoId": s, "selected": i == at, "thumbnails": []} for i, s in enumerate(queue)]
    return {"player": {"trackState": -1 if now is None else 1 if playing else 0, "videoProgress": pos, "volume": vol, "muted": muted, "adPlaying": False,
                       "queue": {"items": items, "selectedItemIndex": at, "repeatMode": repeat, "shuffleEnabled": shuffled}},
            "video": now and {"id": now, "title": SONGS[now][0], "author": SONGS[now][1], "album": None, "likeStatus": likes.get(now, 1), "thumbnails": [], "durationSeconds": 60},
            "playlistId": plist, "signedIn": bool(os.environ.get("FAKE_SIGNED_IN")), "output": {"wanted": out, "state": "ok" if out else "default", "error": ""}, "trouble": ""}


def clock():
    global pos
    while True:
        time.sleep(0.25)
        with lock:
            if playing:
                pos += 0.25
            say({"state": state()})


def order(c, d):
    global queue, at, playing, pos, vol, muted, repeat, shuffled, plist, out
    if c == "changeVideo":
        plist = (d.get("playlistId") or "").removeprefix("VL") or None
        queue = list(LISTS.get(plist) or [d.get("videoId"), "s4"])
        at, playing, pos = (queue.index(d["videoId"]) if d.get("videoId") in queue else 0), True, 0.0
    elif c in ("play", "pause", "playPause"):
        playing = c == "play" or (c == "playPause" and not playing)
    elif c in ("next", "previous", "playQueueIndex"):
        at, pos, playing = {"next": min(at + 1, len(queue) - 1), "previous": max(0, at - 1)}.get(c, d), 0.0, True
    elif c == "seekTo":
        pos = float(d)
    elif c == "setVolume":
        vol = int(d)
    elif c in ("mute", "unmute"):
        muted = c == "mute"
    elif c == "repeatMode":
        repeat = d
    elif c == "shuffle":
        shuffled = not shuffled
    elif c == "queueAdd":
        queue[d["index"]:d["index"]] = [d["videoId"]] if d.get("videoId") else LISTS[d["playlistId"]]
    elif c == "queueRemove":
        queue.pop(d)
    elif c in ("toggleLike", "rate"):
        song, on = (queue[at], likes.get(queue[at]) != 2) if c == "toggleLike" else (d["videoId"], d["like"])
        likes[song] = 2 if on else 1
    elif c == "liked":
        return {i: likes.get(i) == 2 for i in d["ids"]}
    elif c == "output":
        out = d
    elif c == "check":
        return {"The page loads": True, "The player answers": True}


say(f"browser {os.getpid()}")
time.sleep(float(os.environ.get("FAKE_STARTS_IN", "0.3")))
say("loaded")
say({"ready": True})
threading.Thread(target=clock, daemon=True).start()
for line in sys.stdin:
    line = line.strip()
    if line == "quit":
        break
    if line.startswith("page "):
        m = json.loads(line[5:])
        with lock:
            value = order(m["cmd"], m.get("data"))
            say({"reply": m["id"], "ok": True, **({"value": value} if value is not None else {})})
            say({"state": state()})
os._exit(0)
