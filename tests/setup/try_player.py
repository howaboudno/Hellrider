"""Hellrider's own YouTube Music player on a Windows machine with a sound
device, for GitHub (see .github/workflows/player.yml). In two parts:

  try_player.py fake   the real window program on the stand-in site: does the
                       sound come out on the device asked for, does the music
                       tap hear it, does the Mixer know it, does it come back
                       after its browser is killed?
  try_player.py real   the real music.youtube.com, signed out: is everything
                       player.js leans on still there?
"""

import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
HOME = Path(tempfile.mkdtemp(prefix="hellrider-player-"))

from app import paths  # noqa: E402

paths.use_data_dir(HOME)
paths.ensure_dirs()
failed = []


def tell(what, ok, more=""):
    print(f"{'  ok  ' if ok else ' FAIL '} {what} {more}", flush=True)
    if not ok:
        failed.append(what)


def until(f, seconds):
    end = time.time() + seconds
    while time.time() < end:
        got = f()
        if got:
            return got
        time.sleep(0.1)
    return f()


def fake():
    os.environ["HELLRIDER_PLAYER_SITE"] = str(ROOT / "tests" / "fake_ytm")
    import numpy as np

    import sounddevice as sd

    from app.engine import eq
    from app.engine.music import MusicTap
    from app.mixer import Mixer, PLAYER
    from app.player import HostedMusic, Player

    devices = [d["name"] for d in sd.query_devices() if d["max_output_channels"] and "WASAPI" in sd.query_hostapis(d["hostapi"])["name"]]
    print("sound devices:", devices, flush=True)
    tell("there is a sound device", bool(devices))
    if not devices:
        return
    player = Player(HOME)
    music = HostedMusic(player)
    mixer = Mixer(player=player)
    mixer.watch(True)
    outs = until(lambda: [d for d in mixer.devices if d["kind"] == "playback"], 10)
    outs.sort(key=lambda d: d["default"])
    first, last = outs[0]["name"], outs[-1]["name"]         # first: not the one Windows would choose
    print("asked for:", first, "- Windows' default:", last, flush=True)
    player.set_home(first)
    t0 = time.time()
    player.start()
    tell("the player gets ready", until(lambda: player.status == "ready", 90), f"{time.time() - t0:.1f} s {player.error}")
    err = music.play(playlist_id="PLown")
    tell("plays a playlist", err is None and until(lambda: music.snapshot()["player"]["playing"], 10), str(err or ""))
    tell("on the device asked for", until(lambda: music.output.get("state") == "ok", 10), str(music.output))

    def in_mixer():
        return next((s for s in mixer.sessions if s["exe"] == PLAYER and s["active"]), None)

    row = until(in_mixer, 10)
    tell("the Mixer shows it by name, on that device", bool(row) and row["name"] == "YouTube Music" and row["device"] == first, str(row))

    undo, sides = eq.Undo(), [0.0, 0.0]
    music.on_eq = undo.follow

    def heard(as_the_user_hears_it=False):
        """What the bot sends: the level and the pitch of both sides."""
        tap = MusicTap(256)
        if not as_the_user_hears_it:
            tap.eq = undo
        tap.pid_of, tap.stereo_on = (lambda: player.process), True
        if not tap.start():
            return 0.0, 0.0, 0.0, tap.error
        out, got = np.zeros((960, 2), "float32"), []
        while len(got) < 75:
            time.sleep(0.02)
            tap.stereo_read(out)
            got.append(out.copy())
        tap.stop()
        x = np.concatenate(got[25:])
        pitch = [float(np.argmax(np.abs(np.fft.rfft(x[:, i] * np.hanning(len(x))))) * 48000 / len(x)) for i in (0, 1)]
        sides[:] = [float(v) for v in np.sqrt(np.mean(x ** 2, axis=0))]
        return float(np.sqrt(np.mean(x ** 2))), *pitch, f"process {tap.pid_of()} (browser {player._browser}), {tap.snapshot()}"

    rms, left, right, why = heard()
    tell("the bot hears the player, left and right apart", rms > 0.05 and abs(left - 440) < 5 and abs(right - 880) < 5,
         f"level {rms:.3f}, {left:.0f} / {right:.0f} Hz, {why}")
    plain = list(sides)
    gains = [0, 0, 0, 0, -12, 6, 0, 0, 0, 0]
    player.set_eq({"gains": gains, "pre": eq.headroom(gains)})
    time.sleep(2.5)
    heard()
    bot, _ = list(sides), heard(as_the_user_hears_it=True)
    tell("the EQ changes what the user hears", sides[0] < plain[0] * 0.4 and sides[1] > plain[1] * 0.7, f"without {plain}, with {sides}")
    tell("and nothing for the listeners", all(abs(a / b - 1) < 0.02 for a, b in zip(bot, plain)), f"without {plain}, with {bot}")
    player.set_eq({"gains": [0.0] * 10, "pre": 1.0})
    time.sleep(1.5)
    player.set_level(0.02)
    time.sleep(1)
    low = heard()[0]
    tell("the user's own level reaches the sound", abs(low / max(rms, 1e-9) - 0.02) < 0.005, f"{low / max(rms, 1e-9):.4f}")
    player.set_level(1.0)
    if row:
        mixer.set_volume(row["pid"], 40)
        tell("the Mixer's volume works", until(lambda: (in_mixer() or {}).get("volume") == 40, 5))
        mixer.set_volume(row["pid"], 30)
        until(lambda: (in_mixer() or {}).get("volume") == 30, 5)
        from app.ownlevel import OwnLevel
        tap = MusicTap(256)
        mixer.own = OwnLevel(player, lambda: tap, {"level": 100})
        time.sleep(1.5)
        full = heard()[0]
        tell("the slider in Windows goes back to full, or the bot would hear less", abs(full / max(rms, 1e-9) - 1) < 0.05, f"{full / max(rms, 1e-9):.3f}")
        mixer.set_volume(row["pid"], 40)
        tell("and the Mixer sets the user's own level", until(lambda: (in_mixer() or {}).get("volume") == 40, 5) and player.level == 0.4, str(player.level))
        out = mixer.listening
        tell("what the user listens on is known", bool(out and out["name"] and 0 <= out["volume"] <= 100), str(out))
        mixer.set_device_volume(out["id"], 37)
        tell("and its volume follows", until(lambda: (mixer.listening or {}).get("volume") == 37, 5), str(mixer.listening))
        quiet = heard()[0]
        tell("which changes nothing for the listeners", abs(quiet / max(rms, 1e-9) - 0.4) < 0.05, f"{quiet / max(rms, 1e-9):.3f} (the page's own level is at 0.4)")
        mixer.set_device_volume(out["id"], out["volume"])
        mixer.own = None
        player.set_level(1.0)
    if last != first:
        target = until(lambda: next((d for d in mixer.devices if d["name"] == last and d["kind"] == "playback"), None), 10)
        if row and target:
            at = lambda: ((in_mixer() or {}).get("device"), (music.current() or {}).get("id"), music.snapshot()["player"]["progress"])
            before = at()
            mixer.set_app_device(row["pid"], "output", target["id"])
            tell("moves to another device while it plays", until(lambda: at()[0] == last, 25), f"{before} -> {at()} {music.snapshot()['output']}")
            tell("with the same song, not from the start", until(lambda: at()[1] == before[1] and at()[2] > 3, 10), str(at()))
            mixer.set_rule(PLAYER, remove=True)
            tell("and back", until(lambda: at()[0] == first, 25), f"{at()} {music.snapshot()['output']}")
    else:
        print("   -   only one sound device here: moving between two was not tried", flush=True)

    import psutil
    old = player._browser
    psutil.Process(old).kill()
    t0 = time.time()
    tell("comes back when its browser is killed", until(lambda: player.status == "ready" and player._browser not in (0, old), 40), f"{time.time() - t0:.1f} s")
    err = music.play(playlist_id="PLown")
    row = until(in_mixer, 10)
    tell("and plays on the same device again", err is None and bool(row) and row["device"] == first, str(err or row))
    pids = player.pids()
    print("processes:", len(pids), "memory:", sum(psutil.Process(p).memory_info().rss for p in pids if psutil.pid_exists(p)) // 2**20, "MB", flush=True)
    mixer.stop()
    music.stop()
    tell("leaves nothing behind", until(lambda: not any(psutil.pid_exists(p) for p in pids), 10))


def real():
    from app.player import HostedMusic, Player
    player = Player(HOME)
    music = HostedMusic(player)
    t0 = time.time()
    player.start()
    tell("the real site gets ready", until(lambda: player.status == "ready", 60), f"{time.time() - t0:.1f} s {player.error}")
    parts = player.check()["parts"]
    for k, v in parts.items():
        if k in ("Signed in", "Sound devices are visible"):
            print("   -  ", k, v, flush=True)
        else:
            tell(k, v)

    def state():
        s = music.snapshot()
        return s["player"]["state"], s["player"]["progress"], s["player"]["ad"], (s["track"] or {}).get("title"), len(s["queue"]["items"]), s["refused"]

    for what, order in (("a song", ("changeVideo", {"videoId": "dQw4w9WgXcQ"})), ("the next one", ("next", None)),
                        ("a playlist", ("changeVideo", {"playlistId": "RDCLAK5uy_kmPRjHDECIcuVwnKsx2Ng7fyNgFKWNJFs"})),
                        ("another from the queue", ("playQueueIndex", 2)), ("a mix", ("changeVideo", {"videoId": "dQw4w9WgXcQ", "playlistId": "RDAMVMdQw4w9WgXcQ"}))):
        before = (music.snapshot()["track"] or {}).get("id")
        err = music.command(*order)
        ok = err is None and until(lambda: (music.snapshot()["track"] or {}).get("id") not in (None, before)
                                   and (music.snapshot()["player"]["playing"] or music.snapshot()["player"]["ad"]), 20)
        if not ok and "not a bot" in music.refused:    # YouTube distrusts GitHub's machines; the order itself arrived
            print(f"   -   {what}: the order arrived, but YouTube wants a sign-in from this machine {state()}", flush=True)
            moved = (music.snapshot()["track"] or {}).get("id") not in (None, before)
            tell(f"changes to {what}", moved)
        else:
            tell(f"plays {what}", ok, f"{err or ''} {state()}")
        time.sleep(3)
        print("       3 s later:", state(), flush=True)
        queue = lambda: [x["videoId"] for x in music.snapshot()["queue"]["items"]]
        was = queue()
        print("       in the queue:", len(was), "of which the user's own:", music.snapshot()["queue"].get("own"), flush=True)
        for source, target in ((3, 1), (1, 4), (len(was) - 1, 2)):
            if len(was) > 5:
                was = queue()
                err = music.move(source, target, was[source])
                want = [v for i, v in enumerate(was) if i != source]
                want.insert(target, was[source])
                tell(f"moves song {source} to {target} in the queue", err is None and until(lambda: queue()[:6] == want[:6], 5), f"{err or ''} {queue()[:6]} {len(queue())}")
        if what == "a song" and ok:
            from app.engine import eq
            from app.engine.music import MusicTap
            tap, gains = MusicTap(256), [0, 0, 0, 0, 0, 0, 0, -12, -12, -12]
            tap.pid_of, tap.stereo_on = (lambda: player.process), True
            tap.start()
            for on in (False, True):
                if on:
                    player.set_eq({"gains": gains, "pre": eq.headroom(gains)})
                    time.sleep(3)
                peak = []
                until(lambda: peak.append(tap.level) or max(peak) > 0.01 and len(peak) > 10, 15)
                tell(f"the song sounds {'with' if on else 'without'} an EQ", max(peak) > 0.01, f"{max(peak):.3f} {tap.state} {tap.error} {music.state.get('eq')}")
            tap.stop()
    music.stop()


{"fake": fake, "real": real}[sys.argv[1]]()
log = paths.LOGS / "window.log"
if failed:
    print(log.read_text(encoding="utf-8", errors="replace")[-3000:] if log.exists() else "no window.log")
    sys.exit("failed: " + ", ".join(failed))
