r"""Put the Hellrider plugins on an Ulanzi deck (D200 / D200X / anything
UlanziDeck drives). Two of them:

  com.hellrider.ulanzideck   the whole Hellrider desk - every key is a GET
                             against a running Hellrider
  com.hellrider.discord      your own Discord client (mute, deafen, camera,
                             leave, join), standalone: it opens Discord's
                             pipe itself and needs nothing else running

    .venv\Scripts\python tools\install_ulanzi_plugin.py
    .venv\Scripts\python tools\install_ulanzi_plugin.py --link     (for editing)
    .venv\Scripts\python tools\install_ulanzi_plugin.py --out DIR   (just build)
    .venv\Scripts\python tools\install_ulanzi_plugin.py --theme dnd (D&D look by default)

The plugin's key images are drawn with PIL (tools/deck_icons.py), the same
way app/icon.py draws the tray icon, so the repository carries no binary
assets. There are two looks, "generic" (plain icons, the default) and "dnd";
--theme picks the one the manifest's images get. The desk plugin also gets
the other look as data: URLs in plugin/themes.js, so "Key style" on any
key's settings page switches the whole deck without reinstalling.

Afterwards: quit UlanziDeck from the tray and start it again - it reads the
plugin folder once, at startup. "Hellrider" then sits in the action list.
"""

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

import base64
import io

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import deck_icons  # noqa: E402

PLUGINS = ROOT / "tools" / "ulanzi-plugin"
SRC = PLUGINS / "com.hellrider.ulanzideck.ulanziPlugin"
DISCORD = PLUGINS / "com.hellrider.discord.ulanziPlugin"
DECK_PLUGINS = Path(os.environ.get("APPDATA", "")) / "ulanzi" / "UlanziDeck" / "Plugins"

EMBER = (236, 98, 28)

# name -> label, accent, and whether the key has a lit twin (<name>_live).
# "room" leaves the lower third empty because UlanziDeck writes the key's own
# text there - the volume reading, the track title.
ICONS = {
    "hold": ("HOLD", EMBER, True, False),
    "voice": ("VOICE", (224, 150, 58), True, False),
    "sound": ("SOUND", (96, 170, 228), True, False),
    "scene": ("SCENE", (150, 128, 224), False, False),
    "bypass": ("ME", (120, 200, 140), True, False),
    "stop": ("STOP", (224, 82, 82), False, False),
    "morph": ("MORPH", (236, 98, 28), True, False),
    "preview": ("PREVIEW", (96, 170, 228), True, False),
    "gate": ("GATE", (150, 128, 224), True, False),
    "music": ("MUSIC", (120, 200, 140), True, True),
    "playlist": ("PLAYLIST", (120, 200, 140), True, True),
    "nowplaying": ("PLAYING", (120, 200, 140), False, True),
    "nowdial": ("DIAL", (120, 200, 140), False, True),
    "session": ("SESSION", (224, 150, 58), True, False),
    "bot": ("BOT", (114, 137, 238), True, False),
    "volume": ("VOL", (200, 196, 190), False, True),
    "restart": ("RESTART", (224, 82, 82), False, False),
}

# The Music key's other jobs. The manifest names one picture per key, so these
# go into plugin/themes.js, in both looks.
MUSIC_ICONS = {
    "music_next": ("NEXT", (120, 200, 140), False, True),
    "music_previous": ("BACK", (120, 200, 140), False, True),
    "music_like": ("LIKE", (232, 100, 120), True, True),
    "music_shuffle": ("SHUFFLE", (120, 200, 140), True, True),
    "music_repeat": ("REPEAT", (120, 200, 140), True, True),
    "music_mute": ("MUTE", (224, 82, 82), True, True),
}


# The standalone Discord plugin (same folder, no Hellrider needed to run it).
DISCORD_ICONS = {
    "mute": ("MUTE", (224, 82, 82), True, False),
    "deafen": ("DEAFEN", (150, 128, 224), True, False),
    "video": ("CAMERA", (96, 170, 228), True, False),
    "leave": ("LEAVE", (224, 150, 58), False, False),
    "join": ("JOIN", (114, 137, 238), True, False),
}


def write_assets(dst: Path, icons: dict | None = None, theme: str = "generic",
                 themes_js: bool = False) -> int:
    """Draw every key image in `theme` where the manifest looks for it; with
    themes_js, also write plugin/themes.js holding the other looks."""
    icons = icons or ICONS
    out = dst / "assets" / "icons"
    out.mkdir(parents=True, exist_ok=True)
    n = 0
    for name, img in _images(icons, theme):
        img.save(out / f"{name}.png")
        n += 1
    pic = deck_icons.plugin_icon(theme)
    pic.save(out / "plugin.png")
    pic.save(out / "category.png")
    if themes_js:
        extra = {name: _data_url(img) for name, img in _images(MUSIC_ICONS, theme)}
        others = {t: {name: _data_url(img) for name, img in _images({**icons, **MUSIC_ICONS}, t)}
                  for t in deck_icons.THEMES if t != theme}
        (dst / "plugin" / "themes.js").write_text(
            "/* Written by tools/install_ulanzi_plugin.py - do not edit, do not commit.\n"
            " * THEME_DEFAULT is the look the manifest's images were drawn in; the\n"
            " * others are here as pictures for the \"Key style\" setting. */\n"
            f"const THEME_DEFAULT = {json.dumps(theme)};\n"
            f"const THEME_ICONS = {json.dumps(others)};\n"
            f"const EXTRA_ICONS = {json.dumps(extra)};\n", encoding="utf-8")
    return n + 2


def _images(icons: dict, theme: str):
    for name, (label, accent, lit, room) in icons.items():
        yield name, deck_icons.key_image(theme, name, label, accent, False, room)
        if lit:
            yield f"{name}_live", deck_icons.key_image(theme, name, label, accent, True, room)


def _data_url(img) -> str:
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def copy_libs(dst: Path) -> None:
    """The settings pages are ordinary web pages and need Ulanzi's SDK. One
    vendored copy lives with the first plugin; the second borrows it rather
    than keeping a second copy in the repository."""
    if dst == SRC:
        return
    lib = dst / "libs"
    if lib.exists():
        shutil.rmtree(lib)
    shutil.copytree(SRC / "libs", lib)


def install(src: Path, dst_root: Path | None, link: bool, icons=None, theme="generic") -> Path:
    n = write_assets(src, icons, theme, themes_js=(src == SRC))
    copy_libs(src)
    print(f"{src.name}: {n} key images drawn ({theme})")

    dst = (dst_root / src.name) if dst_root else DECK_PLUGINS / src.name
    if dst.exists() or dst.is_symlink():
        if dst.is_symlink():
            dst.unlink()
        else:
            shutil.rmtree(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if link:
        try:
            dst.symlink_to(src, target_is_directory=True)
        except OSError as ex:
            raise SystemExit(f"could not link (run as administrator): {ex}")
        print(f"  linked {dst} -> {src}")
    else:
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", ".data", "key.js", "key.js.tmp"))
        print(f"  copied -> {dst}")
    return dst


def main():
    ap = argparse.ArgumentParser(description="Install the Hellrider UlanziDeck plugins")
    ap.add_argument("--out", help="build into this folder instead of UlanziDeck's "
                                  "(each plugin into its own subfolder)")
    ap.add_argument("--link", action="store_true",
                    help="symlink the source folders instead of copying (needs admin)")
    ap.add_argument("--only", choices=("desk", "discord"),
                    help="just the Hellrider desk, or just the standalone Discord one")
    ap.add_argument("--theme", choices=deck_icons.THEMES, default="generic",
                    help="the look the keys start in: plain icons (generic, the default) or "
                         "the D&D set; the desk's keys can switch later under Key style")
    a = ap.parse_args()

    out = Path(a.out).resolve() if a.out else None
    if out is None and not DECK_PLUGINS.exists():
        raise SystemExit(f"UlanziDeck is not installed here: {DECK_PLUGINS}")

    wanted = [("desk", SRC, None), ("discord", DISCORD, DISCORD_ICONS)]
    names = []
    for which, src, icons in wanted:
        if a.only and a.only != which:
            continue
        install(src, out, a.link, icons, a.theme)
        names.append(json.loads((src / "manifest.json").read_text(encoding="utf-8"))["Name"])

    print("\nNow quit UlanziDeck from the tray and start it again; it reads its\n"
          "plugin folder once, at startup. In the action list: "
          + ", ".join(f'"{n}"' for n in names) + ".")


if __name__ == "__main__":
    main()
