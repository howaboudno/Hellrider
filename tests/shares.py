"""Divides the test files over several PCs, so GitHub runs them side by side.

    python tests/shares.py 2 4             the files of share 2 out of 4
    python tests/shares.py --times x.xml   seconds per file, from pytest --junitxml

Every tests/test_*.py is always in exactly one share. SECONDS only decides how
even the shares are: a new or renamed file counts as OTHER and still runs.
"""
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent

# rounded, on GitHub's Windows PC; refresh with --times when one share lags
SECONDS = {
    "test_ui": 78, "test_preview": 64, "test_deck_music": 45, "test_player_page": 39,
    "test_player": 33, "test_guard": 27, "test_update": 25, "test_presets": 25,
    "test_together": 23, "test_hue": 23, "test_net": 20, "test_phones": 17,
    "test_shell": 14, "test_restart": 11, "test_ytmusic_play": 9, "test_deck_live": 8,
    "test_ytlibrary_page": 8, "test_eq": 8, "test_single": 7, "test_discord_plugin": 6,
}
OTHER = 2


def shares(count: int) -> list[list[str]]:
    """The longest file first, each to the share with the least work so far."""
    names = sorted((p.stem for p in HERE.glob("test_*.py")),
                   key=lambda n: (-SECONDS.get(n, OTHER), n))
    out: list[list[str]] = [[] for _ in range(count)]
    load = [0] * count
    for name in names:
        i = load.index(min(load))
        out[i].append(name)
        load[i] += SECONDS.get(name, OTHER)
    return [sorted(s) for s in out]


def times(report: str) -> Counter:
    took: Counter = Counter()
    for case in ET.parse(report).iter("testcase"):
        module = next((p for p in case.get("classname", "").split(".")
                       if p.startswith("test_")), "?")
        took[module] += float(case.get("time") or 0)
    return took


if __name__ == "__main__":
    if sys.argv[1] == "--times":
        for module, seconds in times(sys.argv[2]).most_common():
            print(f"{seconds:7.1f}  {module}")
    else:
        for module in shares(int(sys.argv[2]))[int(sys.argv[1]) - 1]:
            print(f"tests/{module}.py")
