r"""Key images for the Ulanzi plugins: an icon of Lucide or Tabler in the colours
of one of Hellrider's themes, with a word under it.

  static/icons.js            the icons themselves, unchanged (tools/icons/build.py)
  tools/icons/colours.json   the themes' colours (tools/icons/colours.js)

A look is a set and a theme, "lucide-styx". A key that is on is filled with its
colour; one that is off only draws with it. Where on means the opposite of what
the icon shows, it becomes another icon as well (a microphone, struck through).
"""

import json
import math
import re
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
KEY = 196
S = 3                                      # supersampling
SETS = ("lucide", "tabler")
COLOURS = json.loads((ROOT / "tools" / "icons" / "colours.json").read_text(encoding="utf-8"))
THEMES = tuple(COLOURS)
LOOKS = tuple(f"{s}-{t}" for s in SETS for t in THEMES)
FIRST = "lucide-styx"
FILLED = {"music_like_live"}               # a heart you gave is a full one
FONTS = ("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf")


@lru_cache
def icons() -> dict:
    text = (ROOT / "static" / "icons.js").read_text(encoding="utf-8")
    return json.loads(text[text.index("const ICON_SETS = ") + 18:].rstrip().rstrip(";"))


@lru_cache(maxsize=None)
def _font(size: int):
    for name in FONTS:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


# ---------------------------------------------------------------- SVG -> lines

def _curve(points, n=14):
    """A Bezier curve through its control points, as short lines."""
    out = []
    for i in range(1, n + 1):
        t, p = i / n, points
        while len(p) > 1:
            p = [(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for a, b in zip(p, p[1:])]
        out.append(p[0])
    return out


def _arc(a, b, rx, ry, turn, large, sweep):
    """An SVG arc from a to b (the endpoint form of the SVG standard, F.6.5)."""
    if a == b or not rx or not ry:
        return [b]
    c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    dx, dy = (a[0] - b[0]) / 2, (a[1] - b[1]) / 2
    x, y = c * dx + s * dy, -s * dx + c * dy
    grow = math.sqrt(max(1.0, x * x / rx ** 2 + y * y / ry ** 2))
    rx, ry = abs(rx) * grow, abs(ry) * grow
    k = math.sqrt(max(0.0, (rx * ry) ** 2 / ((rx * y) ** 2 + (ry * x) ** 2) - 1)) * (-1 if large == sweep else 1)
    mx, my = k * rx * y / ry, -k * ry * x / rx
    cx, cy = c * mx - s * my + (a[0] + b[0]) / 2, s * mx + c * my + (a[1] + b[1]) / 2
    t0, t1 = math.atan2((y - my) / ry, (x - mx) / rx), math.atan2((-y - my) / ry, (-x - mx) / rx)
    if sweep and t1 < t0:
        t1 += 2 * math.pi
    if not sweep and t1 > t0:
        t1 -= 2 * math.pi
    n = max(3, int(abs(t1 - t0) * 10))
    out = []
    for i in range(1, n + 1):
        t = t0 + (t1 - t0) * i / n
        px, py = rx * math.cos(t), ry * math.sin(t)
        out.append((c * px - s * py + cx, s * px + c * py + cy))
    return out


NUMBER = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
TAKES = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7, "Z": 0}


def _numbers(text: str, arc: bool) -> list[float]:
    """The flags of an arc may stand without a space: "a3 3 0 015 2"."""
    out, i = [], 0
    while True:
        while i < len(text) and text[i] in " ,\t\n":
            i += 1
        if i >= len(text):
            return out
        if arc and len(out) % 7 in (3, 4):
            out.append(float(text[i]))
            i += 1
            continue
        m = NUMBER.match(text, i)
        out.append(float(m[0]))
        i = m.end()


def _path(d: str) -> list[list[tuple]]:
    lines, at, start, last, was = [], (0.0, 0.0), (0.0, 0.0), None, ""
    for letter, rest in re.findall(r"([MLHVCSQTAZmlhvcsqtaz])([^MLHVCSQTAZmlhvcsqtaz]*)", d):
        c, near = letter.upper(), letter.islower()
        nums = _numbers(rest, c == "A")
        if c == "Z":
            if lines:
                lines[-1].append(start)
            at, was = start, "Z"
            continue
        for i in range(0, len(nums), TAKES[c]):
            n = nums[i:i + TAKES[c]]
            ox, oy = at if near else (0.0, 0.0)
            if c == "M" and i == 0:
                at = start = (n[0] + ox, n[1] + oy)
                lines.append([at])
                was = "M"
                continue
            if was == "Z":
                lines.append([at])
            if c == "H":
                new = [(n[0] + ox, at[1])]
            elif c == "V":
                new = [(at[0], n[0] + oy)]
            elif c == "A":
                new = _arc(at, (n[5] + ox, n[6] + oy), *n[:5])
            else:
                p = [(n[j] + ox, n[j + 1] + oy) for j in range(0, len(n), 2)]
                if c in "ST":                       # its first control point mirrors the one before
                    same = was in ("CS" if c == "S" else "QT")
                    p.insert(0, (2 * at[0] - last[0], 2 * at[1] - last[1]) if same and last else at)
                new = p if len(p) == 1 else _curve([at, *p])
                last = p[-2] if len(p) > 1 else None
            lines[-1].extend(new)
            at, was = new[-1], c
    return lines


@lru_cache(maxsize=None)
def outline(which: str, name: str) -> tuple:
    """The icon as lines on its 24 x 24 grid."""
    out = []
    for tag, attrs in re.findall(r"<(\w+)([^>]*)>", icons()["keys"][which].get(name) or icons()[which][name]):
        a = dict(re.findall(r'([\w-]+)="([^"]*)"', attrs))
        f = lambda k, other=0.0: float(a.get(k, other))
        if tag == "path":
            out += _path(a["d"])
        elif tag in ("circle", "ellipse"):
            rx, ry, cx, cy = f("rx", a.get("r", 0)), f("ry", a.get("r", 0)), f("cx"), f("cy")
            out.append([(cx + rx * math.cos(t * math.pi / 32), cy + ry * math.sin(t * math.pi / 32)) for t in range(65)])
        elif tag == "line":
            out.append([(f("x1"), f("y1")), (f("x2"), f("y2"))])
        elif tag in ("polyline", "polygon"):
            n = _numbers(a["points"], False)
            p = list(zip(n[::2], n[1::2]))
            out.append(p + p[:1] if tag == "polygon" else p)
        elif tag == "rect":
            x, y, w, h = f("x"), f("y"), f("width"), f("height")
            r = min(f("rx", a.get("ry", 0)), w / 2, h / 2)
            out += _path(f"M{x + r} {y}H{x + w - r}A{r} {r} 0 0 1 {x + w} {y + r}V{y + h - r}A{r} {r} 0 0 1 {x + w - r} {y + h}"
                         f"H{x + r}A{r} {r} 0 0 1 {x} {y + h - r}V{y + r}A{r} {r} 0 0 1 {x + r} {y}Z")
        else:
            raise ValueError(f"{which} {name}: <{tag}> is not known here")
    return tuple(tuple(line) for line in out)


def draw_icon(d: ImageDraw.ImageDraw, which: str, name: str, cx: float, cy: float, size: float, colour, fill=False) -> None:
    k, w = size / 24, size / 12                      # both sets draw with a line of 2 on 24
    for line in outline(which, name):
        p = [(cx + (x - 12) * k, cy + (y - 12) * k) for x, y in line]
        if fill and len(p) > 2:
            d.polygon(p, fill=colour)
        if len(p) > 1:
            d.line(p, fill=colour, width=max(1, round(w)))
        for x, y in p:                               # round ends and corners
            d.ellipse([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=colour)


# ---------------------------------------------------------------- the keys

def key_image(look: str, name: str, label: str, hue: str, lit: bool, room: bool) -> Image.Image:
    """`room` leaves the lower third empty because UlanziDeck writes the key's own
    text there: the volume, the track title, the playlist name."""
    which, theme = look.split("-")
    c, n = COLOURS[theme], KEY * S
    own = c["hues"][hue]
    on, ink = tuple(own["on"]), tuple(own["ink"])
    img = Image.new("RGB", (n, n), on if lit else tuple(c["back"]))
    d = ImageDraw.Draw(img)
    if not lit:
        d.rectangle([0, 0, n - 1, n - 1], outline=tuple(c["edge"]), width=3 * S)
        d.rounded_rectangle([n * .34, n - 12 * S, n * .66, n - 7 * S], radius=3 * S, fill=on)
    colour = ink if lit else on
    drawn = f"{name}_live" if lit and f"{name}_live" in icons()["keys"][which] else name
    y, size, words = (.25, .34, .45) if room else (.38, .48, .69)
    draw_icon(d, which, drawn, n / 2, n * y, n * size, colour, fill=f"{name}_live" in FILLED and lit)
    _label(d, n, n * words, label, ink if lit else tuple(c["text"]))
    return img.resize((KEY, KEY), Image.LANCZOS)


def _label(d, n, y, label, colour):
    size = .15 if len(label) <= 5 else .125
    while d.textlength(label, font=_font(int(n * size))) > n * .86 and size > .08:
        size -= .01
    d.text((n / 2, y), label, font=_font(int(n * size)), fill=colour, anchor="ma")


def plugin_icon(look: str, name: str = "plugin", size: int = KEY) -> Image.Image:
    """The plugin's own picture in UlanziDeck's action list."""
    which, theme = look.split("-")
    c, n = COLOURS[theme], size * S
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, n - 1, n - 1], radius=n * .2, fill=(*c["back"], 255))
    draw_icon(d, which, name, n / 2, n / 2, n * .62, (*c["hues"]["ember"]["on"], 255))
    return img.resize((size, size), Image.LANCZOS)


def colours(look: str) -> dict:
    """For what a plugin draws itself: Now playing, and the display above a dial."""
    c = COLOURS[look.split("-")[1]]
    mix = lambda t: "#%02x%02x%02x" % tuple(round(a + (b - a) * t) for a, b in zip(c["back"], c["text"]))
    return {"back": mix(0), "track": "#%02x%02x%02x" % tuple(c["edge"]), "dim": mix(.55), "soft": mix(.72), "text": mix(1),
            "play": "#%02x%02x%02x" % tuple(c["hues"]["moss"]["on"]), "warn": "#%02x%02x%02x" % tuple(c["hues"]["amber"]["on"])}
