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

The key images are drawn with PIL (tools/deck_icons.py) from Lucide's and
Tabler's icons, so the repository carries no binary assets: one look for each
set in each of Hellrider's themes. The first is the images the manifest names,
all of them are data: URLs in assets/looks, and the plugins put the one on the
keys that is chosen in Hellrider (Settings > Theme).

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

# name -> label, colour (a name from Hellrider's themes), and whether the key has a lit twin (<name>_live).
# "room" leaves the lower third empty because UlanziDeck writes the key's own
# text there - the volume reading, the track title.
ICONS = {
    "hold": ("HOLD", "ember", True, False),
    "voice": ("VOICE", "azure", True, False),
    "sound": ("SOUND", "teal", True, False),
    "scene": ("SCENE", "violet", False, False),
    "bypass": ("ME", "moss", True, False),
    "stop": ("STOP", "crimson", False, False),
    "morph": ("MORPH", "ember", True, False),
    "preview": ("PREVIEW", "azure", True, False),
    "gate": ("GATE", "violet", True, False),
    "music": ("MUSIC", "moss", True, True),
    "playlist": ("PLAYLIST", "moss", True, True),
    "nowplaying": ("PLAYING", "moss", False, True),
    "nowdial": ("DIAL", "moss", False, True),
    "session": ("SESSION", "magenta", True, False),
    "bot": ("BOT", "indigo", True, False),
    "volume": ("VOL", "amber", False, True),
    "restart": ("RESTART", "steel", False, False),
}

# The Music key's other jobs. The manifest names one picture per key, so these
# only go into the looks.
MUSIC_ICONS = {
    "music_next": ("NEXT", "moss", False, True),
    "music_previous": ("BACK", "moss", False, True),
    "music_like": ("LIKE", "crimson", True, True),
    "music_shuffle": ("SHUFFLE", "moss", True, True),
    "music_repeat": ("REPEAT", "moss", True, True),
    "music_mute": ("MUTE", "crimson", True, True),
}


# The standalone Discord plugin (same folder, no Hellrider needed to run it).
DISCORD_ICONS = {
    "mute": ("MUTE", "crimson", True, False),
    "deafen": ("DEAFEN", "violet", True, False),
    "video": ("CAMERA", "azure", True, False),
    "leave": ("LEAVE", "ember", False, False),
    "join": ("JOIN", "indigo", True, False),
}


def write_assets(dst: Path, icons: dict, extra: dict | None = None, plugin: str = "plugin") -> int:
    """Draw every key image where the manifest looks for it, and every look into
    assets/looks. `extra`: pictures no action of the manifest has."""
    out, looks = dst / "assets" / "icons", dst / "assets" / "looks"
    out.mkdir(parents=True, exist_ok=True)
    looks.mkdir(parents=True, exist_ok=True)
    for name, img in _images(icons, deck_icons.FIRST):
        img.save(out / f"{name}.png")
    for name in ("plugin", "category"):
        deck_icons.plugin_icon(deck_icons.FIRST, plugin).save(out / f"{name}.png")
    for look in deck_icons.LOOKS:
        d = {"colours": deck_icons.colours(look),
             "pictures": {name: _data_url(img) for name, img in _images({**icons, **(extra or {})}, look)}}
        if dst == DISCORD:                        # Node reads a file, the desk's page loads a script
            (looks / f"{look}.json").write_text(json.dumps(d), encoding="utf-8")
        else:
            (looks / f"{look}.js").write_text(f'(window.HELLRIDER_LOOKS = window.HELLRIDER_LOOKS || {{}})["{look}"] = {json.dumps(d)};\n', encoding="utf-8")
    return len(deck_icons.LOOKS)


def _images(icons: dict, look: str):
    for name, (label, hue, lit, room) in icons.items():
        yield name, deck_icons.key_image(look, name, label, hue, False, room)
        if lit:
            yield f"{name}_live", deck_icons.key_image(look, name, label, hue, True, room)


def _data_url(img) -> str:
    buf = io.BytesIO()
    img.quantize(48).save(buf, "PNG")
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


def install(src: Path, dst_root: Path | None, link: bool) -> Path:
    n = write_assets(src, DISCORD_ICONS, plugin="plugin_discord") if src == DISCORD else write_assets(src, ICONS, MUSIC_ICONS)
    copy_libs(src)
    print(f"{src.name}: the keys drawn in {n} looks")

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
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", ".data", "key.js", "key.js.tmp", "look.json", "look.json.tmp"))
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
    a = ap.parse_args()

    out = Path(a.out).resolve() if a.out else None
    if out is None and not DECK_PLUGINS.exists():
        raise SystemExit(f"UlanziDeck is not installed here: {DECK_PLUGINS}")

    wanted = [("desk", SRC), ("discord", DISCORD)]
    names = []
    for which, src in wanted:
        if a.only and a.only != which:
            continue
        install(src, out, a.link)
        names.append(json.loads((src / "manifest.json").read_text(encoding="utf-8"))["Name"])

    print("\nNow quit UlanziDeck from the tray and start it again; it reads its\n"
          "plugin folder once, at startup. In the action list: "
          + ", ".join(f'"{n}"' for n in names) + ".")


if __name__ == "__main__":
    main()
