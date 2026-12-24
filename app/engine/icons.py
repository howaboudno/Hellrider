"""The icons a voice, a sound or a scene can have, by name. The drawings are in
static/icons.js, once from Lucide and once from Tabler (tools/icons/build.py)."""

import re

ICONS = ("grin", "boulder", "horns", "flame", "ghost", "cog", "eye", "sprout", "moon", "radio", "waves", "halo", "bug",
         "sword", "heart", "flask", "pitchfork", "scroll", "shield", "coin", "helmet", "person", "mask", "crown", "bolt",
         "wolf", "skull", "cloud", "note", "play", "mic", "bell", "door", "drop", "wind", "child", "broom", "brain", "wings",
         "bone", "headset", "knight", "robot", "storm", "rain", "snow", "fire", "clap", "swords", "axe", "hammer", "castle",
         "beer", "tent", "tree", "ship", "anchor", "book", "key", "gem", "map", "dice", "wand", "sparkles", "star", "cat",
         "paw", "fish", "steps", "clock", "hourglass", "bomb", "car", "phone", "siren", "speaker", "theater", "guitar",
         "smile", "sad", "city", "church", "lamp")

# What a name says, in English and Dutch: the first line that fits. A word fits as the start of a word in the name;
# one with a $ only as the whole word.
WORDS = [(icon, words.split()) for icon, words in {
    "storm": "thunder storm donder onweer bliksem lightning",
    "rain": "rain regen drizzle motregen",
    "snow": "snow sneeuw blizzard ice$ ijs$ frost cold$ frozen winter",
    "wind": "wind$ gust breeze whoosh swoosh swish",
    "fire": "campfire kampvuur fire$ fireplace haard vuur$ bonfire torch fakkel",
    "bomb": "explo bomb boom$ blast ontplof fireball vuurbal cannon kanon gunshot schot",
    "clap": "applau clap cheer klap juich party feest tada crowd publiek",
    "smile": "laugh lach giggle haha lol$ joke grap funny",
    "sad": "sad$ cry$ crying sob$ huil fail$ trombone aww$ verdriet",
    "ghost": "ghost spook geest$ haunt phantom wraith specter spectre",
    "skull": "skull skelet death dood$ undead zombie lich necro grave graf$ crypt",
    "horns": "devil demon duivel fiend hell$ hel$ infernal satan",
    "flame": "dragon draak wyrm flame vlam",
    "grin": "goblin kobold gnoom gnome troll orc$ ork$",
    "boulder": "giant ogre reus$ golem rock$ rots boulder mountain berg$ cave grot$ stone steen$ earthquake",
    "wolf": "wolf dog$ hond$ bark$ blaf howl werewolf hound",
    "cat": "cat$ kat$ meow miauw lion leeuw tiger tijger",
    "paw": "beast beest animal dier$ bear$ beer$ horse paard growl grom roar brul",
    "bug": "bug$ insect swarm zwerm spider spin$ bee$ bijen fly$ cricket krekel rat$ rats",
    "fish": "fish vis$ shark haai whale walvis",
    "waves": "water ocean oceaan sea$ zee$ wave golf river rivier underwater onderwater splash plons lake beach strand",
    "drop": "drop$ druppel drip slime slijm blood bloed poison gif$",
    "ship": "ship schip boat boot$ sail zeil pirate piraat",
    "anchor": "harbour harbor haven$ anchor anker dock$",
    "swords": "battle gevecht fight$ combat war$ oorlog initiative initiatief duel clash",
    "sword": "sword zwaard blade dagger dolk slash knife mes$",
    "axe": "axe$ bijl barbarian",
    "hammer": "hammer hamer smith smid forge anvil aambeeld build bouw",
    "shield": "shield schild block$ armor armour harnas",
    "castle": "castle kasteel fort$ keep$ tower toren dungeon kerker throne troon",
    "crown": "king$ koning queen koningin royal prince prins crown kroon victory winner fanfare",
    "beer": "tavern taverne inn$ herberg kroeg cafe$ bar$ pub$ bier$ drink cheers proost",
    "tent": "camp$ kamp$ tent$ rest$ rust$",
    "tree": "forest bos$ tree boom wood$ jungle druid",
    "church": "church kerk temple tempel monk monnik choir koor",
    "halo": "holy heilig heal genees bless zegen",
    "wings": "angel engel celestial bird vogel feather wing$ wings fairy fee$ crow$ raven raaf owl uil$ hawk eagle",
    "wand": "magic magie spell spreuk wizard tovenaar mage$ cast$ sorcer arcane",
    "sparkles": "sparkle twinkle glitter shimmer teleport portal",
    "broom": "witch heks$ crone hag$ sorceress",
    "brain": "mind$ telepath think denk psychic",
    "flask": "potion drank$ brew alchem mad$ scientist",
    "door": "door deur$ knock klop creak kraak gate$ poort",
    "steps": "footstep voetstap steps walk$ loop$ run$ running march",
    "key": "key$ keys sleutel lock$ slot$ unlock",
    "coin": "coin munt gold$ goud money geld cash kaching loot buit",
    "gem": "gem$ gems diamond treasure schat$ crystal kristal",
    "dice": "dice$ dobbel d20 roll$ critical crit$ nat20",
    "bell": "bell$ bells bel$ gong chime klok$ ding$ dong$",
    "siren": "alarm siren sirene alert warning police politie airhorn horn$ toeter",
    "clock": "clock tick$ ticking timer countdown",
    "hourglass": "wait$ hourglass suspense spanning jeopardy",
    "phone": "phone telefoon ringtone",
    "headset": "comms intercom headset walkie",
    "radio": "radio static$ ruis transmission",
    "robot": "robot android cyborg droid",
    "cog": "machine engine$ motor gear construct mechanic",
    "car": "car$ auto$ truck race$ drive",
    "lamp": "lamp light$ lights$ licht$ lichten",
    "city": "city stad$ town market markt street straat",
    "map": "travel reis journey map$ quest",
    "book": "book boek$ library bibliothe story verhaal",
    "scroll": "scroll letter brief$ contract",
    "guitar": "guitar gitaar bard$ lute luit",
    "theater": "theat drama$ stage act$",
    "note": "music muziek song$ lied$ melody theme$ intro$ outro$ drum trommel jingle",
    "bone": "bone bot$ botten",
    "knight": "knight ridder rider paladin cavalry",
    "child": "child kind$ baby kid$ kids",
    "eye": "eye$ oog$ watch$ stealth sneak sluip",
    "moon": "moon maan$ night nacht$",
    "cloud": "cloud wolk fog$ mist$",
    "sprout": "nature natuur plant garden tuin",
    "heart": "heart hart$ love liefde kiss",
    "mic": "mic$ microphone voice stem$",
    "person": "human mens$ man$ woman vrouw old$ oude$ survivor",
    "speaker": "loud$ noise lawaai scream schreeuw shout",
}.items()]


def guess(name: str, other: str) -> str:
    """The icon that fits a name, or `other`."""
    said = re.findall(r"[a-zà-ÿ0-9]+", (name or "").lower())
    for icon, words in WORDS:
        for w in words:
            if any(s == w[:-1] if w.endswith("$") else s.startswith(w) for s in said):
                return icon
    return other
