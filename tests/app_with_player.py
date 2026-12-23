"""Hellrider with its music player on the stand-in for YouTube Music: the real
window program on Windows, tests/fake_player.py elsewhere."""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["HELLRIDER_PLAYER"] = "1"
os.environ["HELLRIDER_PLAYER_SITE"] = str(ROOT / "tests" / "fake_ytm")

from app import main, ownlevel, player, window  # noqa: E402

if os.environ.get("HELLRIDER_FAKE_PLAYER") or not window._compiler().exists():
    player._program = lambda: [sys.executable, str(ROOT / "tests" / "fake_player.py")]

# GitHub's PC has no GoXLR sound devices, so there the page's own level would count; the
# stand-in for the GoXLR (test_together.py) is to be the one in charge, as on the user's PC
ownlevel.OwnLevel.channel = lambda self: ownlevel.HOME if self.goxlr is not None and self.goxlr.connected and self.goxlr.level(ownlevel.HOME) else None

if __name__ == "__main__":
    sys.exit(main.main())
