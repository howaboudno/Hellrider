"""Cleans up after the Google Cloud sign-in that Hellrider had up to 4.2: a key
to the user's YouTube account, in data/google.json. The player's own sign-in
does likes and playlists now, so the key is handed back to Google and the file
goes. Runs once, a while after the start: an update that goes back to the old
version (tools/apply_update.py) must find it as it was."""

import json
import logging
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import net

log = logging.getLogger("oldgoogle")

REVOKE = "https://oauth2.googleapis.com/revoke"
AFTER_S = 180.0


def clean_up(data: Path, revoke: bool = True) -> bool:
    """-> whether there is nothing left. revoke=False for a test version: its
    file is a copy, and the key is still in use by the Hellrider beside it."""
    files = [f for f in (data / "google.json", data / "before-update" / "google.json") if f.exists()]
    for f in files:
        try:
            key = json.loads(f.read_text(encoding="utf-8")).get("refresh_token")
        except (OSError, ValueError, AttributeError):
            key = None
        if key and revoke:
            try:
                net.urlopen(urllib.request.Request(
                    REVOKE, data=urllib.parse.urlencode({"token": key}).encode()), timeout=10).close()
            except urllib.error.HTTPError:
                pass                                  # Google no longer knows it: as good as handed back
            except OSError as e:
                log.info("could not hand the old Google key back yet: %s", type(e).__name__)
                return False                          # the next start tries again
        f.unlink(missing_ok=True)
        log.info("the old Google sign-in is gone")
    return True


def later(data: Path, revoke: bool) -> None:
    if (data / "google.json").exists() or (data / "before-update" / "google.json").exists():
        t = threading.Timer(AFTER_S, clean_up, (data, revoke))
        t.daemon = True
        t.start()
