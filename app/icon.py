"""The Hellrider icon: an orange d20 (tray, window, favicon).

Drawn with PIL so the app has no binary asset to lose: a hexagonal
icosahedron projection, radial orange gradient, black edges, "20" on the
front face. The tray variant carries a status dot (green / amber / red)
in the corner instead of recolouring the whole icon.
"""

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from . import paths

STATUS_COLORS = {"running": (58, 208, 122), "setup_required": (224, 177, 58),
                 "reconnecting": (224, 177, 58), "error": (224, 82, 82)}


def _font(size: int):
    for name in ("segoeuib.ttf", "arialbd.ttf", "seguisb.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def d20(size: int = 256, test: bool = False) -> Image.Image:
    """`test`: blue with a T, so a test version is never taken for the daily one."""
    S = 4                                   # supersampling for clean edges
    n = size * S
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    cx = cy = n / 2
    R = n * 0.47                            # hexagon radius (pointy top)
    hexa = [(cx + R * math.cos(math.radians(90 + 60 * k)),
             cy - R * math.sin(math.radians(90 + 60 * k))) for k in range(6)]
    # radial gradient fill clipped to the hexagon
    import numpy as np
    yy, xx = np.mgrid[0:n, 0:n]
    d = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) / R
    d = np.clip(d, 0, 1)
    inner = np.array([110, 200, 255] if test else [255, 150, 40], dtype=np.float32)      # warm centre
    outer = np.array([24, 96, 220] if test else [236, 62, 18], dtype=np.float32)         # ember rim
    rgb = (inner[None, None, :] * (1 - d[..., None]) + outer[None, None, :] * d[..., None]).astype(np.uint8)
    grad = Image.fromarray(np.dstack([rgb, np.full((n, n), 255, np.uint8)]), "RGBA")
    mask = Image.new("L", (n, n), 0)
    ImageDraw.Draw(mask).polygon(hexa, fill=255)
    img.paste(grad, (0, 0), mask)

    dr = ImageDraw.Draw(img)
    black = (12, 8, 6, 255)
    lw = max(2, n // 40)
    # inner triangle (front face) - pointing down, like a real d20 seen face-on
    r2 = R * 0.52
    tri = [(cx + r2 * math.cos(math.radians(-90 + 120 * k)),
            cy - r2 * math.sin(math.radians(-90 + 120 * k))) for k in range(3)]
    # spokes: triangle corners to the nearest hexagon corners, and to the centre-lines
    for i, (tx, ty) in enumerate(tri):
        for k in range(6):
            hx, hy = hexa[k]
            ang_h = math.degrees(math.atan2(-(hy - cy), hx - cx)) % 360
            ang_t = math.degrees(math.atan2(-(ty - cy), tx - cx)) % 360
            if abs(((ang_h - ang_t + 180) % 360) - 180) <= 61:
                dr.line([(tx, ty), (hx, hy)], fill=black, width=lw)
    dr.polygon(tri, outline=black, width=lw)
    dr.polygon(hexa, outline=black, width=int(lw * 1.6))
    # number on the front face
    f = _font(int(n * (0.36 if test else 0.22)))
    txt = "T" if test else "20"
    bb = dr.textbbox((0, 0), txt, font=f)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    tcx, tcy = cx, cy + r2 * 0.12
    dr.text((tcx - tw / 2 - bb[0], tcy - th / 2 - bb[1]), txt, font=f, fill=black)
    return img.resize((size, size), Image.LANCZOS)


def with_status(base: Image.Image, status: str) -> Image.Image:
    img = base.copy()
    n = img.size[0]
    c = STATUS_COLORS.get(status, (139, 148, 158))
    dr = ImageDraw.Draw(img)
    r = n * 0.15
    x1, y1 = n - r * 2, n - r * 2
    dr.ellipse([x1, y1, x1 + 2 * r, y1 + 2 * r], fill=(10, 12, 16, 255))
    pad = n * 0.03
    dr.ellipse([x1 + pad, y1 + pad, x1 + 2 * r - pad, y1 + 2 * r - pad], fill=c + (255,))
    return img


_cache: dict = {}


def base(size: int = 64) -> Image.Image:
    if size not in _cache:
        _cache[size] = d20(size, paths.is_test())
    return _cache[size]


def write_files() -> Path:
    """static/icon.png (256), static/icon.ico (multi-size) - once per start."""
    png = paths.STATIC / "icon.png"
    ico = paths.STATIC / "icon.ico"
    if not png.exists() or not ico.exists():
        big = d20(256, paths.is_test())
        big.save(png)
        big.save(ico, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return ico
