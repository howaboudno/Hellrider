r"""Key images for the Ulanzi plugins, in two looks.

  generic   a plain line icon for what the key does, on charcoal; lit keys
            are filled with the key's colour
  dnd       the same icons in gold on dark leather inside a gilt frame, a
            serif label, and a d20 where the key is about the D&D session;
            lit keys glow ember red

Everything is drawn with PIL here, so the repository still carries no
binary assets. install_ulanzi_plugin.py decides which look the manifest's
images get and puts the other one into the plugin as data: URLs, so the
deck can switch without a reinstall.

Each glyph is a function of (draw, cx, cy, r, colour, w): centre, half the
size of the box it may use, stroke colour and stroke width, all in the
supersampled pixels of the tile being drawn.
"""

import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import icon as app_icon  # noqa: E402

KEY = 196
S = 3                                      # supersampling
THEMES = ("generic", "dnd")


def _font(names, size):
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


SANS = ("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf")
SERIF = ("georgiab.ttf", "constanb.ttf", "timesbd.ttf", "DejaVuSerif-Bold.ttf")


# ---------------------------------------------------------------- glyphs

def _line(d, pts, c, w):
    d.line(pts, fill=c, width=w, joint="curve")
    for x, y in (pts[0], pts[-1]):          # round caps
        d.ellipse([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=c)


def _arc(d, cx, cy, rr, a0, a1, c, w):
    d.arc([cx - rr, cy - rr, cx + rr, cy + rr], a0, a1, fill=c, width=w)


def _dot(d, x, y, rr, c):
    d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=c)


def g_mic(d, cx, cy, r, c, w):
    d.rounded_rectangle([cx - .32 * r, cy - .95 * r, cx + .32 * r, cy + .25 * r],
                        radius=.32 * r, outline=c, width=w)
    _arc(d, cx, cy - .1 * r, .6 * r, 0, 180, c, w)
    _line(d, [(cx, cy + .5 * r), (cx, cy + .85 * r)], c, w)
    _line(d, [(cx - .35 * r, cy + .88 * r), (cx + .35 * r, cy + .88 * r)], c, w)


def g_hold(d, cx, cy, r, c, w):
    """push to talk: the mic, and a ring that says 'while held'"""
    g_mic(d, cx, cy, r * .78, c, w)
    _arc(d, cx, cy, r * 1.02, 200, 340, c, max(2, w // 2))
    _arc(d, cx, cy, r * 1.02, 20, 160, c, max(2, w // 2))


def g_wave(d, cx, cy, r, c, w):
    """the voice changer: a voice's waveform"""
    hs = [.35, .7, 1.0, .55, .85, .4]
    step = 1.7 * r / (len(hs) - 1)
    for i, h in enumerate(hs):
        x = cx - .85 * r + i * step
        _line(d, [(x, cy - h * .85 * r), (x, cy + h * .85 * r)], c, w)


def g_speaker(d, cx, cy, r, c, w, waves=True):
    x0 = cx - .85 * r if waves else cx - .55 * r
    body = [(x0, cy - .3 * r), (x0 + .35 * r, cy - .3 * r), (x0 + .8 * r, cy - .72 * r),
            (x0 + .8 * r, cy + .72 * r), (x0 + .35 * r, cy + .3 * r), (x0, cy + .3 * r)]
    d.polygon(body, outline=c, width=w)
    if waves:
        ox = x0 + .8 * r
        _arc(d, ox, cy, .38 * r, -45, 45, c, w)
        _arc(d, ox, cy, .72 * r, -50, 50, c, w)


def g_scene(d, cx, cy, r, c, w):
    """a clapperboard"""
    d.rounded_rectangle([cx - .85 * r, cy - .3 * r, cx + .85 * r, cy + .8 * r],
                        radius=.12 * r, outline=c, width=w)
    top = [(cx - .85 * r, cy - .45 * r), (cx + .8 * r, cy - .85 * r)]
    _line(d, top, c, w)
    for t in (.25, .55, .85):
        x = cx - .85 * r + t * 1.65 * r
        y = cy - .45 * r - t * .4 * r
        _line(d, [(x - .14 * r, y + .42 * r), (x, y)], c, w)
    _line(d, [(cx - .85 * r, cy - .45 * r), (cx - .85 * r, cy - .3 * r)], c, w)


def g_person(d, cx, cy, r, c, w):
    d.ellipse([cx - .32 * r, cy - .9 * r, cx + .32 * r, cy - .26 * r], outline=c, width=w)
    _arc(d, cx, cy + .75 * r, .7 * r, 180, 360, c, w)
    _line(d, [(cx - .7 * r, cy + .75 * r), (cx + .7 * r, cy + .75 * r)], c, w)


def g_stop(d, cx, cy, r, c, w):
    d.rounded_rectangle([cx - .62 * r, cy - .62 * r, cx + .62 * r, cy + .62 * r],
                        radius=.14 * r, outline=c, width=w)
    d.rounded_rectangle([cx - .3 * r, cy - .3 * r, cx + .3 * r, cy + .3 * r],
                        radius=.06 * r, fill=c)


def g_morph(d, cx, cy, r, c, w):
    """crossfade: two voices overlapping"""
    for dx in (-.32, .32):
        d.ellipse([cx + (dx - .55) * r, cy - .55 * r, cx + (dx + .55) * r, cy + .55 * r],
                  outline=c, width=w)


def g_headphones(d, cx, cy, r, c, w):
    _arc(d, cx, cy + .05 * r, .75 * r, 180, 360, c, w)
    _line(d, [(cx - .75 * r, cy + .05 * r), (cx - .75 * r, cy + .35 * r)], c, w)
    _line(d, [(cx + .75 * r, cy + .05 * r), (cx + .75 * r, cy + .35 * r)], c, w)
    for sx in (-1, 1):
        x = cx + sx * .62 * r
        d.rounded_rectangle([x - .2 * r, cy + .1 * r, x + .2 * r, cy + .8 * r],
                            radius=.12 * r, fill=c)


def g_gate(d, cx, cy, r, c, w):
    """the noise gate: quiet bars under a threshold line, loud ones through it"""
    hs = [.2, .3, .85, .7, .25, .15]
    step = 1.6 * r / (len(hs) - 1)
    base = cy + .75 * r
    for i, h in enumerate(hs):
        x = cx - .8 * r + i * step
        _line(d, [(x, base), (x, base - h * 1.5 * r)], c, w)
    y = cy + .15 * r
    x = cx - .95 * r
    while x < cx + .95 * r:
        _line(d, [(x, y), (min(x + .2 * r, cx + .95 * r), y)], c, max(2, w * 2 // 3))
        x += .34 * r


def g_note(d, cx, cy, r, c, w):
    _dot(d, cx - .38 * r, cy + .55 * r, .3 * r, c)
    _dot(d, cx + .5 * r, cy + .35 * r, .3 * r, c)
    _line(d, [(cx - .1 * r, cy + .55 * r), (cx - .1 * r, cy - .7 * r)], c, w)
    _line(d, [(cx + .78 * r, cy + .35 * r), (cx + .78 * r, cy - .9 * r)], c, w)
    d.polygon([(cx - .1 * r - w / 2, cy - .7 * r), (cx + .78 * r + w / 2, cy - .9 * r),
               (cx + .78 * r + w / 2, cy - .62 * r), (cx - .1 * r - w / 2, cy - .42 * r)], fill=c)


def g_playlist(d, cx, cy, r, c, w):
    for i, ln in enumerate((1.25, 1.25, .75)):
        y = cy - .7 * r + i * .48 * r
        _line(d, [(cx - .9 * r, y), (cx - .9 * r + ln * r, y)], c, w)
    d.polygon([(cx - .9 * r, cy + .5 * r), (cx - .9 * r, cy + .95 * r), (cx - .5 * r, cy + .72 * r)], fill=c)
    _dot(d, cx + .5 * r, cy + .7 * r, .24 * r, c)
    _line(d, [(cx + .72 * r, cy + .7 * r), (cx + .72 * r, cy - .2 * r)], c, w)
    _line(d, [(cx + .72 * r, cy - .2 * r), (cx + .98 * r, cy - .05 * r)], c, w)


def g_nowplaying(d, cx, cy, r, c, w):
    d.polygon([(cx - .55 * r, cy - .7 * r), (cx - .55 * r, cy + .7 * r), (cx + .1 * r, cy)], fill=c)
    for i, h in enumerate((.45, .9, .6)):
        x = cx + .35 * r + i * .28 * r
        _line(d, [(x, cy + .65 * r), (x, cy + .65 * r - h * 1.2 * r)], c, w)


def g_dial(d, cx, cy, r, c, w):
    d.ellipse([cx - .75 * r, cy - .75 * r, cx + .75 * r, cy + .75 * r], outline=c, width=w)
    a = math.radians(-125)
    _line(d, [(cx, cy), (cx + .5 * r * math.cos(a), cy + .5 * r * math.sin(a))], c, w)
    for k in range(7):
        a = math.radians(135 + k * 45)
        if k in (5,):
            continue
        x, y = cx + .98 * r * math.cos(a), cy + .98 * r * math.sin(a)
        _dot(d, x, y, w * .45, c)


def g_session(d, cx, cy, r, c, w):
    """the session routines: a checklist"""
    d.rounded_rectangle([cx - .7 * r, cy - .85 * r, cx + .7 * r, cy + .9 * r],
                        radius=.12 * r, outline=c, width=w)
    for i in range(3):
        y = cy - .38 * r + i * .5 * r
        _line(d, [(cx - .42 * r, y), (cx - .28 * r, y + .14 * r), (cx - .05 * r, y - .14 * r)], c, max(2, w * 3 // 4))
        _line(d, [(cx + .1 * r, y), (cx + .45 * r, y)], c, max(2, w * 3 // 4))


def g_bot(d, cx, cy, r, c, w):
    d.rounded_rectangle([cx - .75 * r, cy - .4 * r, cx + .75 * r, cy + .75 * r],
                        radius=.22 * r, outline=c, width=w)
    _line(d, [(cx, cy - .4 * r), (cx, cy - .75 * r)], c, w)
    _dot(d, cx, cy - .82 * r, .13 * r, c)
    _dot(d, cx - .32 * r, cy + .1 * r, .13 * r, c)
    _dot(d, cx + .32 * r, cy + .1 * r, .13 * r, c)
    _line(d, [(cx - .28 * r, cy + .45 * r), (cx + .28 * r, cy + .45 * r)], c, w)


def g_sliders(d, cx, cy, r, c, w):
    for i, at in enumerate((.3, -.35, .1)):
        x = cx - .6 * r + i * .6 * r
        _line(d, [(x, cy - .85 * r), (x, cy + .85 * r)], c, max(2, w * 2 // 3))
        y = cy + at * r
        d.rounded_rectangle([x - .2 * r, y - .12 * r, x + .2 * r, y + .12 * r], radius=.06 * r, fill=c)


def g_restart(d, cx, cy, r, c, w):
    _arc(d, cx, cy, .7 * r, 300, 600 - 20, c, w)        # most of a circle, open top right
    a = math.radians(300)
    x, y = cx + .7 * r * math.cos(a), cy + .7 * r * math.sin(a)
    t = .32 * r
    d.polygon([(x + t * .9, y - t * .2), (x - t * .5, y - t * .75), (x - t * .1, y + t * .8)], fill=c)


def _slash(d, cx, cy, r, c, w, bg):
    _line(d, [(cx - .85 * r, cy - .85 * r), (cx + .85 * r, cy + .85 * r)], bg, w * 2)
    _line(d, [(cx - .85 * r, cy - .85 * r), (cx + .85 * r, cy + .85 * r)], c, w)


def g_mute(d, cx, cy, r, c, w, bg=None):
    g_mic(d, cx, cy, r, c, w)
    _slash(d, cx, cy, r, c, w, bg)


def g_deafen(d, cx, cy, r, c, w, bg=None):
    g_headphones(d, cx, cy, r, c, w)
    _slash(d, cx, cy, r, c, w, bg)


def g_camera(d, cx, cy, r, c, w):
    d.rounded_rectangle([cx - .9 * r, cy - .5 * r, cx + .3 * r, cy + .5 * r],
                        radius=.14 * r, outline=c, width=w)
    d.polygon([(cx + .35 * r, cy - .05 * r), (cx + .9 * r, cy - .42 * r),
               (cx + .9 * r, cy + .42 * r), (cx + .35 * r, cy + .05 * r)], fill=c)


def _door(d, cx, cy, r, c, w):
    _line(d, [(cx + .1 * r, cy - .85 * r), (cx + .8 * r, cy - .85 * r),
              (cx + .8 * r, cy + .85 * r), (cx + .1 * r, cy + .85 * r)], c, w)


def g_leave(d, cx, cy, r, c, w):
    _door(d, cx, cy, r, c, w)
    _line(d, [(cx + .35 * r, cy), (cx - .85 * r, cy)], c, w)
    _line(d, [(cx - .5 * r, cy - .35 * r), (cx - .85 * r, cy), (cx - .5 * r, cy + .35 * r)], c, w)


def g_join(d, cx, cy, r, c, w):
    _door(d, cx, cy, r, c, w)
    _line(d, [(cx - .9 * r, cy), (cx + .4 * r, cy)], c, w)
    _line(d, [(cx + .05 * r, cy - .35 * r), (cx + .4 * r, cy), (cx + .05 * r, cy + .35 * r)], c, w)


def g_volume(d, cx, cy, r, c, w):
    g_sliders(d, cx, cy, r, c, w)


def g_d20(img, cx, cy, r, filled):
    die = app_icon.d20(int(r * 2))
    if filled:
        import numpy as np
        a = np.array(die)
        a[..., :3] //= 3
        die = Image.fromarray(a, "RGBA")
    img.alpha_composite(die, (int(cx - die.width / 2), int(cy - die.height / 2)))


def g_next(d, cx, cy, r, c, w):
    d.polygon([(cx - .7 * r, cy - .75 * r), (cx - .7 * r, cy + .75 * r), (cx + .35 * r, cy)], fill=c)
    _line(d, [(cx + .6 * r, cy - .7 * r), (cx + .6 * r, cy + .7 * r)], c, w)


def g_previous(d, cx, cy, r, c, w):
    d.polygon([(cx + .7 * r, cy - .75 * r), (cx + .7 * r, cy + .75 * r), (cx - .35 * r, cy)], fill=c)
    _line(d, [(cx - .6 * r, cy - .7 * r), (cx - .6 * r, cy + .7 * r)], c, w)


def g_heart(d, cx, cy, r, c, w):
    _dot(d, cx - .42 * r, cy - .3 * r, .48 * r, c)
    _dot(d, cx + .42 * r, cy - .3 * r, .48 * r, c)
    d.polygon([(cx - .82 * r, cy - .04 * r), (cx + .82 * r, cy - .04 * r), (cx, cy + .9 * r)], fill=c)
    d.rectangle([cx - .42 * r, cy - .35 * r, cx + .42 * r, cy], fill=c)


def _head(d, x, y, r, c):
    d.polygon([(x, y - .3 * r), (x, y + .3 * r), (x + .42 * r, y)], fill=c)


def g_shuffle(d, cx, cy, r, c, w):
    for s in (-1, 1):
        _line(d, [(cx - .95 * r, cy + s * .5 * r), (cx - .45 * r, cy + s * .5 * r),
                  (cx + .2 * r, cy - s * .5 * r), (cx + .6 * r, cy - s * .5 * r)], c, w)
        _head(d, cx + .6 * r, cy - s * .5 * r, r, c)


def g_repeat(d, cx, cy, r, c, w):
    d.rounded_rectangle([cx - .9 * r, cy - .55 * r, cx + .9 * r, cy + .6 * r], radius=.4 * r, outline=c, width=w)
    _head(d, cx - .12 * r, cy - .52 * r, 1.3 * r, c)


# key name -> glyph. One table for both plugins.
GLYPHS = {
    "hold": g_hold, "voice": g_wave, "sound": g_speaker, "scene": g_scene,
    "bypass": g_person, "stop": g_stop, "morph": g_morph, "preview": g_headphones,
    "gate": g_gate, "music": g_note, "playlist": g_playlist, "nowplaying": g_nowplaying,
    "nowdial": g_dial, "session": g_session, "bot": g_bot, "volume": g_volume,
    "restart": g_restart,
    "music_next": g_next, "music_previous": g_previous, "music_like": g_heart, "music_shuffle": g_shuffle,
    "music_repeat": g_repeat, "music_mute": g_speaker,
    # the standalone Discord plugin
    "mute": g_mute, "deafen": g_deafen, "video": g_camera, "leave": g_leave, "join": g_join,
}
NEEDS_BG = {"mute", "deafen"}            # the slash cuts a gap in the glyph
DND_D20 = {"session"}                    # in the D&D look these are the die itself


# ---------------------------------------------------------------- tiles

GEN_BACK = (30, 32, 36)
GEN_INK = (238, 240, 243)
DND_GOLD = (212, 175, 96)
DND_PARCH = (238, 222, 184)


def _radial(n, inner, outer):
    import numpy as np
    yy, xx = np.mgrid[0:n, 0:n]
    dd = np.clip(np.sqrt((xx - n / 2) ** 2 + (yy - n * .42) ** 2) / (n * .75), 0, 1)[..., None]
    rgb = (np.array(inner, np.float32) * (1 - dd) + np.array(outer, np.float32) * dd).astype(np.uint8)
    return Image.fromarray(np.dstack([rgb, np.full((n, n), 255, np.uint8)]), "RGBA")


def _layout(n, room):
    """-> glyph centre y, glyph half-size, label baseline-ish y. "room"
    leaves the lower third empty because UlanziDeck writes the key's own
    text there - the volume reading, the track title, the playlist name."""
    if room:
        return n * .25, n * .15, n * .44
    return n * .37, n * .22, n * .68


def generic_key(name, label, accent, lit, room):
    n = KEY * S
    back = accent if lit else GEN_BACK
    img = Image.new("RGBA", (n, n), back + (255,))
    d = ImageDraw.Draw(img)
    if not lit:
        d.rounded_rectangle([0, 0, n - 1, n - 1], radius=n * .08, outline=accent + (255,), width=2 * S)
        d.rectangle([n * .3, n - 7 * S, n * .7, n - 3 * S], fill=accent + (255,))
    ink = (20, 20, 22, 255) if lit else accent + (255,)
    cy, r, ly = _layout(n, room)
    glyph = GLYPHS[name]
    w = int(n * .036)
    if name in NEEDS_BG:
        glyph(d, n / 2, cy, r, ink, w, back + (255,))
    else:
        glyph(d, n / 2, cy, r, ink, w)
    _label(d, n, ly, label, SANS, (20, 20, 22, 255) if lit else GEN_INK + (255,))
    return img.resize((KEY, KEY), Image.LANCZOS)


def dnd_key(name, label, accent, lit, room):
    n = KEY * S
    img = _radial(n, (150, 48, 22) if lit else (64, 34, 22), (58, 14, 8) if lit else (20, 11, 8))
    d = ImageDraw.Draw(img)
    gold = (255, 214, 120) if lit else DND_GOLD
    # a gilt frame: thick outer rule, thin inner rule, diamonds in the corners
    m1, m2 = 5 * S, 12 * S
    d.rectangle([m1, m1, n - 1 - m1, n - 1 - m1], outline=gold + (255,), width=3 * S)
    d.rectangle([m2, m2, n - 1 - m2, n - 1 - m2], outline=gold + (150,), width=S)
    for x, y in ((m1, m1), (n - 1 - m1, m1), (m1, n - 1 - m1), (n - 1 - m1, n - 1 - m1)):
        k = 7 * S
        d.polygon([(x, y - k), (x + k, y), (x, y + k), (x - k, y)], fill=gold + (255,))
    # a touch of the key's own colour, as a gem at the top
    gy = m1 + 1.5 * S
    d.polygon([(n / 2, gy - 5 * S), (n / 2 + 6 * S, gy), (n / 2, gy + 5 * S), (n / 2 - 6 * S, gy)],
              fill=accent + (255,), outline=gold + (255,))
    cy, r, ly = _layout(n, room)
    if name in DND_D20:
        g_d20(img, n / 2, cy, r * 1.15, False)
    else:
        ink = (255, 236, 190, 255) if lit else DND_GOLD + (255,)
        w = int(n * .036)
        if name in NEEDS_BG:
            GLYPHS[name](d, n / 2, cy, r, ink, w, (45, 22, 14, 255) if not lit else (120, 36, 16, 255))
        else:
            GLYPHS[name](d, n / 2, cy, r, ink, w)
    _label(d, n, ly, label, SERIF, (255, 240, 205, 255) if lit else DND_PARCH + (255,))
    return img.resize((KEY, KEY), Image.LANCZOS)


def _label(d, n, y, label, fonts, colour):
    size = .16 if len(label) <= 5 else .125
    font = _font(fonts, int(n * size))
    while d.textlength(label, font=font) > n * .84 and size > .08:
        size -= .01
        font = _font(fonts, int(n * size))
    w = d.textlength(label, font=font)
    d.text(((n - w) / 2, y), label, font=font, fill=colour)


def key_image(theme, name, label, accent, lit, room):
    return (dnd_key if theme == "dnd" else generic_key)(name, label, accent, lit, room)


def plugin_icon(theme, size=KEY):
    """the plugin's own picture in UlanziDeck's action list"""
    if theme == "dnd":
        return app_icon.d20(size)
    n = size * S
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, n - 1, n - 1], radius=n * .2, fill=GEN_BACK + (255,))
    g_sliders(d, n / 2, n / 2, n * .34, GEN_INK + (255,), int(n * .05))
    return img.resize((size, size), Image.LANCZOS)
