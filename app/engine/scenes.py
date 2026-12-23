"""Scenes: one tap sets a voice and fires sounds (data/scenes.json).

A scene is {id, name, color, icon, preset (id | None = DM voice),
sounds: [sound ids], fade_ms (None = the voice's own / default)}.
"""

import re
import time
import unicodedata

from .. import paths, storage
from .icons import ICONS, guess
from .presets import COLORS, MAX_FADE_MS

DEFAULT_COLOR = "magenta"
DEFAULT_ICON = "bolt"


def _slug(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-zA-Z0-9]+", "-", s).strip("-").lower()
    return s[:32] or "scene"


class SceneStore:
    def __init__(self):
        data = storage.load_json(paths.SCENES_JSON, {"scenes": []})
        rows = data.get("scenes", [])
        if "icons" not in data:                  # before 4.11 a scene nobody chose an icon for had the default
            rows = [{**s, "icon": None} if s.get("icon") == DEFAULT_ICON else s for s in rows]
        self.scenes: list[dict] = [self._clean(s) for s in rows]

    def _clean(self, s: dict) -> dict:
        fade = s.get("fade_ms")
        return {
            "id": s["id"],
            "name": (s.get("name") or "Scene").strip()[:40],
            "color": s.get("color") if s.get("color") in COLORS else DEFAULT_COLOR,
            "icon": s.get("icon") if s.get("icon") in ICONS else guess(s.get("name"), DEFAULT_ICON),
            "preset": s.get("preset") or None,
            "sounds": [x for x in (s.get("sounds") or []) if isinstance(x, str)][:8],
            "fade_ms": None if fade is None else int(max(0, min(MAX_FADE_MS, int(fade)))),
            "playlist": (s.get("playlist") or None) if isinstance(s.get("playlist"), (str, type(None))) else None,
            "playlist_name": (s.get("playlist_name") or "")[:60] if isinstance(s.get("playlist_name"), str) else "",
        }

    def save(self) -> None:
        storage.atomic_write_json(paths.SCENES_JSON, {"icons": 2, "scenes": self.scenes})

    def get(self, sid: str) -> dict | None:
        return next((s for s in self.scenes if s["id"] == sid), None)

    def listing(self) -> list[dict]:
        return list(self.scenes)

    def create(self, fields: dict) -> dict:
        base = _slug(fields.get("name") or "scene")
        sid, n = base, 1
        while self.get(sid):
            n += 1
            sid = f"{base}-{n}"
        s = self._clean({**fields, "id": sid})
        s["created"] = time.time()
        self.scenes.append(s)
        self.save()
        return s

    def update(self, sid: str, fields: dict) -> dict | None:
        s = self.get(sid)
        if s is None:
            return None
        merged = {**s, **{k: v for k, v in fields.items() if k != "id"}}
        new = self._clean(merged)
        new["created"] = s.get("created")
        self.scenes[self.scenes.index(s)] = new
        self.save()
        return new

    def delete(self, sid: str) -> dict | None:
        s = self.get(sid)
        if s is None:
            return None
        idx = self.scenes.index(s)
        self.scenes.remove(s)
        self.save()
        return {"scene": s, "index": idx}

    def restore(self, snap: dict) -> None:
        self.scenes.insert(min(snap["index"], len(self.scenes)), snap["scene"])
        self.save()

    def move(self, sid: str, before: str | None = None, delta: int = 0) -> bool:
        s = self.get(sid)
        if s is None:
            return False
        cur = self.scenes.index(s)
        self.scenes.remove(s)
        if before is not None and self.get(before):
            self.scenes.insert(self.scenes.index(self.get(before)), s)
        elif delta:
            self.scenes.insert(max(0, min(len(self.scenes), cur + delta)), s)
        else:
            self.scenes.append(s)
        self.save()
        return True

    def forget_sound(self, sound_id: str) -> None:
        changed = False
        for s in self.scenes:
            if sound_id in s["sounds"]:
                s["sounds"].remove(sound_id)
                changed = True
        if changed:
            self.save()

    def forget_preset(self, pid: str) -> None:
        changed = False
        for s in self.scenes:
            if s["preset"] == pid:
                s["preset"] = None
                changed = True
        if changed:
            self.save()
