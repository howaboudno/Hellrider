"""Preset definitions, user overrides/customs, and chain construction (§6).

Storage model (D36):
  * data/presets_builtin.json — read-only, shipped.
  * data/presets_user.json    — {"overrides": {builtin_id: full def},
                                 "customs":  {custom_id: full def},
                                 "favourites": [ids], ...}
    Editing a built-in's SOUND stores a full shadow copy under its own id;
    "Reset to default" deletes the shadow.

Everything that is not a DSP setting lives beside the presets, keyed by id,
so changing it never marks a built-in as "edited": colour, icon, group,
list order, crossfade time and intensity.
"""

import copy
import logging
import time

from .. import paths, storage
from .chain import Chain
from .nodes import NODE_REGISTRY
from .nodes.basic import LimiterNode

log = logging.getLogger("presets")

# Palette keys the UI knows how to render (static/style.css defines each one).
COLORS = ("azure", "teal", "indigo", "violet", "magenta", "crimson",
          "ember", "amber", "moss", "steel")
# Glyph keys the UI knows how to draw (static/app.js ICONS).
ICONS = ("grin", "boulder", "horns", "flame", "ghost", "cog", "eye", "sprout",
         "moon", "radio", "waves", "halo", "bug", "sword", "heart", "flask",
         "pitchfork", "scroll", "shield", "coin", "helmet", "person", "mask",
         "crown", "bolt", "wolf", "skull", "cloud", "note", "play", "mic",
         "bell", "door", "drop", "wind")
GROUP_DEFAULT_COLOR = {
    "General fantasy": "azure",
    "Descent into Avernus": "indigo",
    "Custom": "teal",
}
DEFAULT_PRESET_COLOR = "azure"
DEFAULT_ICON = "mask"
MAX_FADE_MS = 1500
INTENSITY_RANGE = (0.0, 1.5)


def build_chain(pdef: dict, sr: int, block: int) -> Chain:
    nodes = []
    for spec in pdef["chain"]:
        cls = NODE_REGISTRY.get(spec["type"])
        if cls is None:
            raise ValueError(f"unknown node type {spec['type']!r}")
        if spec["type"] == "limiter":
            continue  # implicit; appended below (D30)
        nodes.append(cls(**spec.get("params", {})))
    nodes.append(LimiterNode())
    chain = Chain(pdef["id"], nodes)
    chain.prepare(sr, block)
    return chain


class PresetStore:
    def __init__(self):
        raw = storage.load_json(paths.PRESETS_BUILTIN, {"presets": []})
        self.builtins: dict[str, dict] = {p["id"]: p for p in raw["presets"]}
        self.builtin_order = [p["id"] for p in raw["presets"]]
        user = storage.load_json(
            paths.PRESETS_USER, {"overrides": {}, "customs": {}, "favourites": []}
        )
        self.overrides: dict[str, dict] = user.get("overrides", {})
        self.customs: dict[str, dict] = user.get("customs", {})
        self.custom_order: list[str] = user.get("custom_order", list(self.customs))
        self.favourites: list[str] = user.get("favourites", [])
        self.colors: dict[str, str] = user.get("colors", {})
        self.icons: dict[str, str] = user.get("icons", {})
        self.groups: dict[str, str] = user.get("groups", {})        # pid -> group
        self.group_names: dict[str, str] = user.get("group_names", {})
        self.order: list[str] = user.get("order", [])                # full list order
        self.fades: dict[str, int] = user.get("fades", {})           # pid -> ms
        self.intensity: dict[str, float] = user.get("intensity", {})
        self.recent: list[str] = [x for x in user.get("recent", []) if isinstance(x, str)]

    # ------------------------------------------------------------- queries

    def effective(self, pid: str) -> dict | None:
        if pid in self.customs:
            return self.customs[pid]
        if pid in self.overrides:
            return self.overrides[pid]
        return self.builtins.get(pid)

    def all_ids(self) -> list[str]:
        base = self.builtin_order + [c for c in self.custom_order if c in self.customs]
        if not self.order:
            return base
        known = set(base)
        ordered = [pid for pid in self.order if pid in known]
        seen = set(ordered)
        return ordered + [pid for pid in base if pid not in seen]

    def group_of(self, pid: str) -> str:
        g = self.groups.get(pid)
        if g:
            return g
        pdef = self.effective(pid) or {}
        return pdef.get("group", "Custom")

    def color_of(self, pid: str) -> str:
        c = self.colors.get(pid)
        if c in COLORS:
            return c
        pdef = self.effective(pid) or {}
        c = pdef.get("color")
        if c in COLORS:
            return c
        return GROUP_DEFAULT_COLOR.get(self.group_of(pid), DEFAULT_PRESET_COLOR)

    def icon_of(self, pid: str) -> str:
        i = self.icons.get(pid)
        if i in ICONS:
            return i
        pdef = self.effective(pid) or {}
        i = pdef.get("icon")
        return i if i in ICONS else DEFAULT_ICON

    def all_groups(self) -> list[str]:
        out = []
        for pid in self.all_ids():
            g = self.group_of(pid)
            if g not in out:
                out.append(g)
        return out

    def listing(self) -> list[dict]:
        out = []
        for pid in self.all_ids():
            d = copy.deepcopy(self.effective(pid))
            group_id = self.group_of(pid)
            d["group_id"] = group_id
            d["group"] = self.group_names.get(group_id, group_id)
            d["color"] = self.color_of(pid)
            d["icon"] = self.icon_of(pid)
            d["favourite"] = pid in self.favourites
            d["custom"] = pid in self.customs
            d["modified"] = pid in self.overrides
            d["fade_ms"] = self.fades.get(pid)          # None = use default
            d["intensity"] = float(self.intensity.get(pid, 1.0))
            out.append(d)
        return out

    # ------------------------------------------------------------- mutation

    def save(self) -> None:
        storage.atomic_write_json(
            paths.PRESETS_USER,
            {
                "overrides": self.overrides,
                "customs": self.customs,
                "custom_order": self.custom_order,
                "favourites": self.favourites,
                "colors": self.colors,
                "icons": self.icons,
                "groups": self.groups,
                "group_names": self.group_names,
                "order": self.order,
                "fades": self.fades,
                "intensity": self.intensity,
                "recent": self.recent,
            },
        )

    def touch_recent(self, pid: str, keep: int = 8) -> None:
        """Most-recently-used list (the "Recent" row); persisted lazily."""
        if pid in self.recent:
            self.recent.remove(pid)
        self.recent.insert(0, pid)
        del self.recent[keep:]

    def set_favourite(self, pid: str, fav: bool) -> None:
        if fav and pid not in self.favourites:
            self.favourites.append(pid)
        if not fav and pid in self.favourites:
            self.favourites.remove(pid)
        self.save()

    def set_color(self, pid: str, color: str) -> bool:
        if color not in COLORS:
            return False
        self.colors[pid] = color
        self.save()
        return True

    def set_icon(self, pid: str, icon: str) -> bool:
        if icon not in ICONS:
            return False
        self.icons[pid] = icon
        self.save()
        return True

    def set_group(self, pid: str, group: str) -> bool:
        group = (group or "").strip()[:40]
        if not group:
            return False
        self.groups[pid] = group
        self.save()
        return True

    def set_fade(self, pid: str, ms) -> None:
        if ms is None:
            self.fades.pop(pid, None)
        else:
            self.fades[pid] = int(max(0, min(MAX_FADE_MS, int(ms))))
        self.save()

    def set_intensity(self, pid: str, v: float) -> float:
        lo, hi = INTENSITY_RANGE
        v = float(max(lo, min(hi, float(v))))
        if abs(v - 1.0) < 1e-6:
            self.intensity.pop(pid, None)
        else:
            self.intensity[pid] = round(v, 3)
        self.save()
        return v

    def rename_group(self, group_id: str, new_name: str) -> bool:
        new_name = (new_name or "").strip()[:40]
        if not new_name:
            return False
        if new_name == group_id:
            self.group_names.pop(group_id, None)
        else:
            self.group_names[group_id] = new_name
        self.save()
        return True

    def move(self, pid: str, before: str | None = None, delta: int = 0) -> bool:
        """Reorder: place `pid` before `before` (None = end), or shift it by
        `delta` positions within the visible list order."""
        ids = self.all_ids()
        if pid not in ids:
            return False
        cur = ids.index(pid)
        ids.remove(pid)
        if before is not None and before in ids:
            ids.insert(ids.index(before), pid)
        elif delta:
            ids.insert(max(0, min(len(ids), cur + delta)), pid)
        else:
            ids.append(pid)
        self.order = ids
        self.save()
        return True

    def store_edit(self, pid: str, pdef: dict) -> None:
        """Persist edited params/name. Built-in -> shadow override (D36)."""
        pdef = copy.deepcopy(pdef)
        pdef["id"] = pid
        if pid in self.customs:
            self.customs[pid] = pdef
        else:
            pdef["base"] = pid
            self.overrides[pid] = pdef
        self.save()

    def reset_builtin(self, pid: str) -> dict | None:
        if pid in self.overrides:
            del self.overrides[pid]
            self.save()
        return self.builtins.get(pid)

    def create_custom(self, base_def: dict, name: str, after: str | None = None) -> dict:
        n = 1
        while f"custom_{n}" in self.customs:
            n += 1
        cid = f"custom_{n}"
        pdef = copy.deepcopy(base_def)
        pdef["id"] = cid
        pdef["name"] = name
        pdef["created"] = time.time()
        self.customs[cid] = pdef
        self.custom_order.append(cid)
        if after:
            # inherit the look and sit right after the source voice
            for m in (self.colors, self.icons, self.groups, self.fades, self.intensity):
                if after in m:
                    m[cid] = m[after]
            if after not in self.groups:
                self.groups[cid] = self.group_of(after)
            ids = self.all_ids()
            if after in ids:
                ids.remove(cid)
                ids.insert(ids.index(after) + 1, cid)
                self.order = ids
        self.save()
        return pdef

    def delete_custom(self, pid: str) -> dict | None:
        """Remove a custom preset; returns a snapshot for undo."""
        if pid not in self.customs:
            return None
        snap = {
            "def": self.customs.pop(pid),
            "favourite": pid in self.favourites,
            "order": list(self.all_ids()),
            "side": {k: m.get(pid) for k, m in
                     (("colors", self.colors), ("icons", self.icons),
                      ("groups", self.groups), ("fades", self.fades),
                      ("intensity", self.intensity))},
        }
        if pid in self.custom_order:
            self.custom_order.remove(pid)
        if pid in self.favourites:
            self.favourites.remove(pid)
        for m in (self.colors, self.icons, self.groups, self.fades, self.intensity):
            m.pop(pid, None)
        self.save()
        return snap

    def restore_custom(self, pid: str, snap: dict) -> None:
        self.customs[pid] = snap["def"]
        if pid not in self.custom_order:
            self.custom_order.append(pid)
        if snap["favourite"] and pid not in self.favourites:
            self.favourites.append(pid)
        for k, m in (("colors", self.colors), ("icons", self.icons),
                     ("groups", self.groups), ("fades", self.fades),
                     ("intensity", self.intensity)):
            if snap["side"].get(k) is not None:
                m[pid] = snap["side"][k]
        self.order = snap["order"]
        self.save()
