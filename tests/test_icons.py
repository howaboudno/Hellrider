"""The icons of Lucide and Tabler: both sets complete, and one that fits a name."""

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import deck_icons  # noqa: E402
import install_ulanzi_plugin as deck  # noqa: E402

from app import deckplugin, paths, storage  # noqa: E402
from app.engine.icons import ICONS, WORDS, guess  # noqa: E402
from app.engine.scenes import SceneStore  # noqa: E402

SETS = deck_icons.icons()


def test_both_sets_have_every_icon():
    assert set(ICONS) == set(SETS["names"]) == set(SETS["lucide"]) == set(SETS["tabler"])
    assert all(len(set(SETS[s].values())) == len(ICONS) for s in deck_icons.SETS), "two names share a drawing"
    assert {i for i, _ in WORDS} <= set(ICONS)
    keys = set(SETS["keys"]["lucide"])
    assert keys == set(SETS["keys"]["tabler"])
    assert keys >= {*deck.ICONS, *deck.MUSIC_ICONS, *deck.DISCORD_ICONS}
    for s in deck_icons.SETS:
        for name in (*ICONS, *keys):
            points = [p for line in deck_icons.outline(s, name) for p in line]
            assert points and all(0 <= v <= 24 for p in points for v in p), (s, name)


def test_the_looks_follow_the_themes_and_on_looks_different():
    assert deckplugin.THEMES == deck_icons.THEMES and deckplugin.ICON_SETS == deck_icons.SETS
    page = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    assert set(re.findall(r'\["(\w+)"', page[page.index("const THEMES = "):page.index("const PALETTES")])) == set(deckplugin.THEMES)
    key = lambda look, on: deck_icons.key_image(look, "mute", "MUTE", "crimson", on, False).tobytes()
    assert len({key(look, False) for look in deck_icons.LOOKS}) == 16
    assert all(key(look, True) != key(look, False) for look in deck_icons.LOOKS)
    for theme, c in deck_icons.COLOURS.items():      # readable from a chair: text on the key, and the icon
        light = lambda rgb: sum(w * ((v / 255 + .055) / 1.055) ** 2.4 for w, v in zip((.2126, .7152, .0722), rgb))
        ratio = lambda a, b: (max(light(a), light(b)) + .05) / (min(light(a), light(b)) + .05)
        for name, h in c["hues"].items():
            assert ratio(h["on"], c["back"]) >= 3 and ratio(h["ink"], h["on"]) >= 4.5, (theme, name)


@pytest.mark.parametrize("name, icon", [("Rain on the window", "rain"), ("Onweer", "storm"), ("Kampvuur", "fire"), ("Vine boom", "bomb"),
                                        ("Tavern crowd", "clap"), ("Zwaard", "sword"), ("Birds", "wings"), ("Botox", "play"), ("", "play")])
def test_a_name_gets_a_fitting_icon(name, icon):
    assert guess(name, "play") == icon


def test_what_you_chose_yourself_stays(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "SCENES_JSON", tmp_path / "scenes.json")
    storage.atomic_write_json(paths.SCENES_JSON, {"scenes": [{"id": "a", "name": "Tavern", "icon": "bolt"}, {"id": "b", "name": "Tavern", "icon": "crown"}]})
    s = SceneStore()
    assert [x["icon"] for x in s.scenes] == ["beer", "crown"]
    s.update("a", {"icon": "bolt"})                 # and now it is a choice
    assert SceneStore().get("a")["icon"] == "bolt"
