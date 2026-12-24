"""Makes static/icons.js out of the two icon projects, unchanged drawings:

    npm pack lucide-static @tabler/icons      (unpack both)
    python tools/icons/build.py LUCIDE_PACKAGE TABLER_PACKAGE

Lucide (ISC) and Tabler Icons (MIT); their licences are in
THIRD-PARTY-LICENSES.txt. Hellrider's page, its icon picker and the Ulanzi keys
(tools/deck_icons.py) all draw from that one file.
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent

# Hellrider's name -> what it is called in the picker, Lucide's name, Tabler's name.
# The names up to "wind" are in people's own voices, sounds and scenes: never drop one.
CONTENT = {
    "grin": ("Goblin, grin", "laugh", "mood-crazy-happy"), "boulder": ("Giant, mountain", "mountain", "mountain"),
    "horns": ("Devil, horns", "zodiac-taurus", "zodiac-taurus"), "flame": ("Dragon, flame", "flame", "flame"),
    "ghost": ("Ghost", "ghost", "ghost-2"), "cog": ("Machine, cog", "cog", "settings"), "eye": ("Eye", "eye", "eye"),
    "sprout": ("Sprout, nature", "sprout", "seedling"), "moon": ("Moon, night", "moon-star", "moon-stars"),
    "radio": ("Radio", "radio-receiver", "radio"), "waves": ("Water, waves", "waves", "ripple"), "halo": ("Holy light", "sun", "sun"),
    "bug": ("Bug, swarm", "bug", "bug"), "sword": ("Sword", "sword", "sword"), "heart": ("Heart", "heart", "heart"),
    "flask": ("Potion", "flask-conical", "flask"), "pitchfork": ("Imp", "angry", "trident"), "scroll": ("Scroll", "scroll-text", "script"),
    "shield": ("Shield", "shield", "shield"), "coin": ("Coins", "coins", "coins"), "helmet": ("Helmet", "hard-hat", "helmet"),
    "person": ("Person", "user", "user"), "mask": ("Mask", "venetian-mask", "spy"), "crown": ("Crown", "crown", "crown"),
    "bolt": ("Lightning", "zap", "bolt"), "wolf": ("Wolf, dog", "dog", "dog"), "skull": ("Skull", "skull", "skull"),
    "cloud": ("Cloud, mist", "cloud-fog", "cloud-fog"), "note": ("Music", "music", "music"), "play": ("Play", "play", "player-play"),
    "mic": ("Microphone", "mic", "microphone"), "bell": ("Bell", "bell", "bell"), "door": ("Door", "door-open", "door"),
    "drop": ("Drop", "droplets", "droplet"), "wind": ("Wind", "wind", "wind"),
    "child": ("Child", "baby", "mood-kid"), "broom": ("Witch", "broom", "candle"), "brain": ("Telepathy, mind", "brain", "brain"),
    "wings": ("Celestial, feather", "feather", "feather"), "bone": ("Bone", "bone", "bone"), "headset": ("Comms, headset", "headset", "headset"),
    "knight": ("Rider, knight", "chess-knight", "chess-knight"), "robot": ("Robot", "bot", "robot"), "storm": ("Thunderstorm", "cloud-lightning", "cloud-storm"),
    "rain": ("Rain", "cloud-rain", "cloud-rain"), "snow": ("Snow, cold", "snowflake", "snowflake"), "fire": ("Camp fire", "flame-kindling", "campfire"),
    "clap": ("Applause, party", "party-popper", "confetti"), "swords": ("Battle", "swords", "swords"), "axe": ("Axe", "axe", "axe"),
    "hammer": ("Hammer, smith", "hammer", "hammer"), "castle": ("Castle", "castle", "building-castle"), "beer": ("Tavern", "beer", "beer"),
    "tent": ("Camp, tent", "tent", "tent"), "tree": ("Forest", "trees", "trees"), "ship": ("Ship", "sailboat", "sailboat"),
    "anchor": ("Harbour, anchor", "anchor", "anchor"), "book": ("Book", "book-open", "book"), "key": ("Key", "key-round", "key"),
    "gem": ("Gem", "gem", "diamond"), "map": ("Map, travel", "map", "map"), "dice": ("Dice", "dices", "dice-5"),
    "wand": ("Magic", "wand-sparkles", "wand"), "sparkles": ("Sparkles", "sparkles", "sparkles"), "star": ("Star", "star", "star"),
    "cat": ("Cat, beast", "cat", "cat"), "paw": ("Paw", "paw-print", "paw"), "fish": ("Fish", "fish", "fish"),
    "steps": ("Footsteps", "footprints", "shoe"), "clock": ("Clock", "clock", "clock"), "hourglass": ("Hourglass", "hourglass", "hourglass"),
    "bomb": ("Explosion", "bomb", "bomb"), "car": ("Car, engine", "car", "car"), "phone": ("Phone", "phone", "phone"),
    "siren": ("Alarm", "siren", "urgent"), "speaker": ("Loud", "megaphone", "speakerphone"), "theater": ("Theatre", "drama", "masks-theater"),
    "guitar": ("Guitar", "guitar", "guitar-pick"), "smile": ("Smile", "smile", "mood-smile"),
    "sad": ("Sad", "frown", "mood-sad"), "city": ("City", "building-2", "buildings"), "church": ("Temple, church", "church", "building-church"),
    "lamp": ("Lamp, light", "lightbulb", "bulb"),
}
# The keys on the deck: name -> (Lucide, Tabler), and what it turns into when on, where that says more than colour.
KEYS = {
    "hold": ("mic-vocal", "microphone-2"), "voice": ("audio-waveform", "wave-sine"), "sound": ("volume-2", "volume"),
    "scene": ("clapperboard", "movie"), "bypass": ("user", "user"), "stop": ("circle-stop", "player-stop"),
    "morph": ("blend", "blend-mode"), "preview": ("headphones", "headphones"), "gate": ("fence", "fence"),
    "music": ("play", "player-play"), "music_live": ("pause", "player-pause"), "playlist": ("list-music", "playlist"),
    "nowplaying": ("disc-3", "disc"), "nowdial": ("circle-gauge", "gauge"), "session": ("clipboard-list", "clipboard-list"),
    "bot": ("bot", "robot"), "volume": ("sliders-vertical", "adjustments"), "restart": ("rotate-cw", "refresh"),
    "music_next": ("skip-forward", "player-skip-forward"), "music_previous": ("skip-back", "player-skip-back"),
    "music_like": ("heart", "heart"), "music_shuffle": ("shuffle", "arrows-shuffle"), "music_repeat": ("repeat", "repeat"),
    "music_mute": ("volume-2", "volume"), "music_mute_live": ("volume-x", "volume-off"),
    "mute": ("mic", "microphone"), "mute_live": ("mic-off", "microphone-off"),
    "deafen": ("headphones", "headphones"), "deafen_live": ("headphone-off", "headphones-off"),
    "video": ("video-off", "video-off"), "video_live": ("video", "video"), "leave": ("phone-off", "phone-off"), "join": ("log-in", "login"),
    "plugin": ("sliders-vertical", "adjustments"), "plugin_discord": ("headset", "headset"),
}


def inner(folder: Path, name: str) -> str:
    """The drawing without its <svg>, nor Tabler's invisible frame."""
    svg = (folder / f"{name}.svg").read_text(encoding="utf-8")
    body = re.search(r"<svg\b[^>]*>(.*)</svg>", svg, re.S)[1]
    parts = [re.sub(r"\s+", " ", p).replace(" />", "/>") for p in re.findall(r"<\w[^>]*>", body)]
    return "".join(p for p in parts if "M0 0h24v24H0z" not in p)


def main():
    where = {"lucide": Path(sys.argv[1]) / "icons", "tabler": Path(sys.argv[2]) / "icons" / "outline"}
    missing = [f"{s} {n}" for i, s in enumerate(where) for n in [v[i + 1] for v in CONTENT.values()] + [v[i] for v in KEYS.values()]
               if not (where[s] / f"{n}.svg").exists()]
    if missing:
        sys.exit("not there: " + ", ".join(missing))
    out = {"names": {k: v[0] for k, v in CONTENT.items()}}
    for i, s in enumerate(where):
        out[s] = {k: inner(where[s], v[i + 1]) for k, v in CONTENT.items()}
    out["keys"] = {s: {k: inner(where[s], v[i]) for k, v in KEYS.items()} for i, s in enumerate(where)}
    versions = [json.loads((Path(p) / "package.json").read_text(encoding="utf-8"))["version"] for p in sys.argv[1:3]]
    (ROOT / "static" / "icons.js").write_text(
        "/* Written by tools/icons/build.py - do not edit. Icons of Lucide %s (ISC) and Tabler Icons %s (MIT),\n"
        "   see THIRD-PARTY-LICENSES.txt. */\nconst ICON_SETS = %s;\n" % (*versions, json.dumps(out, indent=0)), encoding="utf-8", newline="\n")
    print(len(CONTENT), "icons,", len(KEYS), "for the keys, twice")


main()
