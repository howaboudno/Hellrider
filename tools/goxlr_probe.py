r"""Talk to the GoXLR with Hellrider's own code (goxlr-native branch).

    python tools\goxlr_probe.py --list     what the driver sees; safe at any time
                                           (the same calls the Utility's own
                                           device discovery makes)
    python tools\goxlr_probe.py --plan     what Hellrider would send to set the
                                           GoXLR up from your profile; sends
                                           nothing, safe at any time
    python tools\goxlr_probe.py            attach and read: firmware, serial,
                                           faders and buttons
    python tools\goxlr_probe.py --apply    attach and set the GoXLR up from your
                                           profile, as the Utility does at start;
                                           --hold 120 then keeps it running (buttons,
                                           faders, lights) and prints what happens;
                                           --save writes changes to the profile

Attaching (the last two) refuses while the GoXLR Utility or TC-Helicon's
GoXLR App runs: a GoXLR holds one conversation at a time. Only --apply
changes anything on the device, and only to what your profile says.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.goxlr_native.device import GoXLR          # noqa: E402
from app.goxlr_native.tusb import TusbApi, TusbTransport   # noqa: E402

OTHERS = ("goxlr-daemon.exe", "GoXLR App.exe")


def others_running() -> list[str]:
    out = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, text=True).stdout.lower()
    return [n for n in OTHERS if f'"{n.lower()}"' in out]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true", help="only list devices (safe alongside the Utility)")
    ap.add_argument("--plan", action="store_true", help="print the start-up commands, send nothing")
    ap.add_argument("--apply", action="store_true", help="set the GoXLR up from the profile")
    ap.add_argument("--firmware", default="1.3.1.50", help="for --plan: the firmware to plan for")
    ap.add_argument("--hold", type=float, default=0, help="for --apply: stay attached this many seconds,"
                    " with the buttons and faders working")
    ap.add_argument("--save", action="store_true", help="for --apply: write changes back to the profile")
    a = ap.parse_args()

    if a.plan:
        from app.goxlr_native import apply as A
        from app.goxlr_native.profile import UTILITY_DIR
        from app.goxlr_native.startup import load_profiles
        cfg = json.loads((UTILITY_DIR / "config" / "settings.json").read_text(encoding="utf-8"))
        serial = next(iter(cfg.get("devices") or {"?": 0}))
        p, m, s = load_profiles(serial)
        steps = A.plan(p, m, s, tuple(int(x) for x in a.firmware.split(".")))
        print(f"profile {p.name}, mic profile {m.name}, settings {s}")
        for line in A.describe(steps):
            print("  " + line)
        print(f"{len(steps)} commands")
        return

    api = TusbApi()
    print(f"driver API {api.api[0]}.{api.api[1]}  driver {api.driver_version()}  ({api.path})")
    devs = api.devices()
    print(json.dumps(devs, indent=2))
    if a.list or not devs:
        return
    busy = others_running()
    if busy:
        raise SystemExit(f"not attaching: {', '.join(busy)} is running and owns the GoXLR's command channel")
    t = TusbTransport(api, devs[0]["id"])
    if a.apply:
        import logging
        import time
        from app.goxlr_native.startup import go_live
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")

        def changed(kind, **data):
            print(time.strftime("%H:%M:%S"), kind, data, flush=True)

        live, r = go_live(t, on_change=changed, save=a.save)
        r.pop("goxlr")
        print(r, flush=True)
        try:
            # stay attached, as the Utility would: buttons, faders and lights work
            end, tick = time.monotonic() + a.hold, 0
            while time.monotonic() < end:
                time.sleep(0.5)
                tick += 1
                if tick % 10 == 0:
                    with live.lock:
                        print(time.strftime("%H:%M:%S"), "mic level", live.goxlr.mic_level(), flush=True)
        finally:
            live.stop()
            print(live.status(), flush=True)
            live.goxlr.close()
        return
    g = GoXLR(t).attach()
    try:
        print("firmware", g.firmware())
        print("serial", g.serial())
        print("buttons", g.button_states())
        print("mic level", g.mic_level())
    finally:
        g.close()


if __name__ == "__main__":
    main()
