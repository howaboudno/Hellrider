"""What of Hellrider's surroundings is on this PC? Printed at the end of
install.bat; only looks, changes nothing."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def main() -> None:
    try:
        from app.engine.devices import list_devices
        names = [d["name"].lower() for d in list_devices()]
    except Exception as e:
        print(f"(could not list the sound devices: {e})")
        return
    from app.launcher import find_ytmusic
    cable = any("cable input" in n for n in names)
    goxlr = any("goxlr" in n for n in names)
    discord = os.path.isdir(os.path.expandvars(r"%LOCALAPPDATA%\Discord"))
    rows = [(cable, "VB-Cable", "needed: the microphone Discord hears. vb-audio.com/Cable, then restart the PC"),
            (goxlr, "GoXLR", "not seen. Is it plugged in? Without one, Hellrider uses Windows' own microphone"),
            (bool(find_ytmusic()), "YouTube Music Desktop", "needed for music: ytmdesktop.app"),
            (discord, "Discord", "not found in its usual place")]
    print()
    print("What is on this PC:")
    for ok, name, missing in rows:
        print(f"  [{'ok' if ok else '  '}] {name}" + ("" if ok else f" - {missing}"))


if __name__ == "__main__":
    main()
