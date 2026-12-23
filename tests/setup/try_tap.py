"""Recording one program (app/engine/proctap.py) on a Windows machine with a
sound device, for GitHub (see .github/workflows/player.yml): only that program
and what it started, left and right apart, at a level its device does not touch."""

import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import psutil

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from app.engine.proctap import ProcessTap  # noqa: E402

RATE = 48000
TONE = """
import sys, time, numpy as np, sounddevice as sd
left, right, level, wait = map(float, sys.argv[1:5])
time.sleep(wait)
t = np.arange(48000 * 40) / 48000
sd.play(np.stack([level * np.sin(6.283185307 * f * t) for f in (left, right)], axis=1).astype("float32"), 48000, blocking=True)
"""
HOLDER = "import subprocess, sys, time; subprocess.run([sys.executable, '-c', *sys.argv[1:]])"
failed = []


def tell(what, ok, more=""):
    print(f"{'  ok  ' if ok else ' FAIL '} {what} {more}", flush=True)
    if not ok:
        failed.append(what)


def tone(*a):
    return [sys.executable, "-c", TONE, *map(str, a)]


def listen(pid, before, seconds):
    got = []
    tap = ProcessTap(pid, lambda x: got.append(x.copy()))
    time.sleep(before + seconds)
    tap.close()
    x = np.concatenate(got) if got else np.zeros((1, 2), "float32")
    print(f"       {len(got)} pieces, {len(x)} frames in {before + seconds} s, peak {np.abs(x).max():.4f}", flush=True)
    return x[-int(seconds * RATE):]


def level(x, hz):
    """The size of that tone in it."""
    t = np.arange(len(x)) / RATE
    return 2 * abs(np.mean(x * np.exp(-2j * np.pi * hz * t)))


one = subprocess.Popen(tone(440, 660, 0.25, 0))
other = subprocess.Popen(tone(1000, 1000, 0.25, 0))
time.sleep(4)
x = listen(one.pid, 1, 2)
tell("it is heard, at its own level", abs(level(x[:, 0], 440) - 0.25) < 0.02, f"{level(x[:, 0], 440):.3f}")
tell("left stays left and right stays right", level(x[:, 1], 660) > 0.2 and level(x[:, 0], 660) < 0.002 and level(x[:, 1], 440) < 0.002,
     f"{level(x[:, 1], 660):.3f} {level(x[:, 0], 660):.5f} {level(x[:, 1], 440):.5f}")
tell("the other program is not", level(x[:, 0], 1000) < 0.002, f"{level(x[:, 0], 1000):.5f}")
from pycaw.pycaw import AudioUtilities  # noqa: E402

mine = [s for s in AudioUtilities.GetAllSessions() if s.ProcessId == one.pid]
for volume, mute in ((0.3, 0), (1.0, 1)):
    for s in mine:
        s.SimpleAudioVolume.SetMasterVolume(volume, None)
        s.SimpleAudioVolume.SetMute(mute, None)
    x = listen(one.pid, 1, 1)
    print(f"   -   its slider in Windows' mixer at {volume}, mute {mute}: {level(x[:, 0], 440):.4f} ({len(mine)} sessions)", flush=True)
later = subprocess.Popen([sys.executable, "-c", HOLDER, TONE, "550", "550", "0.25", "4"])
x = listen(later.pid, 9, 1)
print(f"   -   a program it starts after that: {level(x[:, 0], 550):.3f}", flush=True)       # 0: player.py watches for it
x = listen(later.pid, 1, 1)
print(f"   -   one it started before: {level(x[:, 0], 550):.3f}", flush=True)
child = psutil.Process(later.pid).children(recursive=True)[-1].pid
x = listen(child, 1, 1)
tell("the started one itself is heard", level(x[:, 0], 550) > 0.2, f"{level(x[:, 0], 550):.3f}")
try:
    ProcessTap(4_000_000_000, lambda x: None).close()
    print("   -   a program that is not there gives silence", flush=True)
except OSError as e:
    print("   -   a program that is not there:", e, flush=True)
for p in (*psutil.Process(later.pid).children(recursive=True), one, other, later):
    p.kill()
if failed:
    sys.exit("failed: " + ", ".join(failed))
