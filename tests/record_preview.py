"""Records what the preview (app/preview) answers with: the real answers of a
Hellrider without audio, with a pretend GoXLR and invented sounds and scenes.

    python tests/record_preview.py        writes app/preview/recorded.json

Run it again when an answer of the server changes shape; tests/test_preview.py
fails until then.
"""

import io
import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent))
from conftest import spawn_app  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "app" / "preview" / "recorded.json"
SR = 48000
# name, category, colour, icon, seconds, how fast it dies away, loop
SOUNDS = [("Door knock", "Indoors", "ember", "door", 1.2, 9.0, False),
          ("Rain on the window", "Weather", "azure", "rain", 8.0, 0.0, True),
          ("Thunder", "Weather", "steel", "storm", 5.0, 0.9, False),
          ("Applause", "Crowd", "amber", "clap", 4.0, 0.4, False),
          ("Camp fire", "Weather", "crimson", "fire", 7.0, 0.0, True),
          ("Bell", "Indoors", "moss", "bell", 3.0, 1.6, False)]
READ = {"state": "/api/state", "panel": "/api/goxlr/panel", "goxlr_ui": "/api/goxlr/ui", "music": "/api/music",
        "devices": "/api/devices", "deck": "/api/deck", "security": "/api/security", "settings": "/api/settings",
        "mixer": "/api/mixer", "eq": "/api/eq", "routines": "/api/routines", "presets": "/api/presets", "sounds": "/api/sounds",
        "scenes": "/api/scenes", "home": "/api/music/home"}


def clip(seconds: float, decay: float, seed: int) -> bytes:
    rng, t = np.random.default_rng(seed), np.arange(int(seconds * SR)) / SR
    x = rng.standard_normal(len(t)) * (0.6 + 0.4 * np.sin(2 * np.pi * (0.7 + 0.3 * seed) * t)) * np.exp(-decay * t) * 0.2
    f = io.BytesIO()
    sf.write(f, x.astype(np.float32), SR, format="WAV")
    return f.getvalue()


def record() -> dict:
    before = os.environ.get("HELLRIDER_GOXLR_SIM")
    os.environ["HELLRIDER_GOXLR_SIM"] = tempfile.mkdtemp(prefix="hellrider-goxlr-")
    app = spawn_app()

    def call(path, method="GET", body=None, headers=None):
        data = body if isinstance(body, bytes) else json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(app.url + path, data=data, method=method, headers=headers or {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    try:
        ids = []
        for n, (name, cat, colour, icon, secs, decay, loop) in enumerate(SOUNDS):
            form = (b'--x\r\nContent-Disposition: form-data; name="files"; filename="' + name.encode()
                    + b'.wav"\r\nContent-Type: audio/wav\r\n\r\n' + clip(secs, decay, n + 1) + b"\r\n--x--\r\n")
            sid = call("/api/sounds", "POST", form, {"Content-Type": "multipart/form-data; boundary=x"})["imported"][0]["id"]
            call(f"/api/sounds/{sid}", "PUT", {"name": name, "category": cat, "color": colour, "icon": icon, "loop": loop, "favourite": n < 2})
            ids.append(sid)
        ps = call("/api/presets")["presets"]
        for name, colour, icon, preset, sounds in (("Storm", "azure", "storm", ps[0]["id"], [ids[1], ids[2]]),
                                                   ("Around the fire", "crimson", "fire", None, [ids[4]])):
            call("/api/scenes", "POST", {"name": name, "color": colour, "icon": icon, "preset": preset, "sounds": sounds})
        for p in ps[:3]:
            call(f"/api/presets/{p['id']}", "PUT", {"favourite": True})
        end = time.time() + 20
        while not call("/api/goxlr/panel")["connected"] and time.time() < end:
            time.sleep(0.2)
        got = {k: call(p) for k, p in READ.items()}
    finally:
        app.stop()
        if before is None:
            os.environ.pop("HELLRIDER_GOXLR_SIM", None)
        else:
            os.environ["HELLRIDER_GOXLR_SIM"] = before
    got["mixer"].update(error="", device_error="", route_error="")          # of the machine this ran on
    return got


if __name__ == "__main__":
    d = record()
    OUT.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":"), sort_keys=True).replace("},{", "},\n{") + "\n", encoding="utf-8", newline="\n")
    print(OUT, OUT.stat().st_size, "bytes")
