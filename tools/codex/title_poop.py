"""The brown, crooked "POOP" sticker over the NIGHT of the title logo -> data/codex/title_poop.etdi (drawn by src/lab/title_logo.cpp).

    tools/.venv/Scripts/python.exe tools/codex/title_poop.py [--preview <title screenshot.png> <out.png>] [--probe <title screenshot.png>] [--score <pictures>]
Everything here is drawn by this script. The canvas is BOX, K pixels per unit; it lies at SCREEN in a 1920x1080 picture (kSticker in
title_logo.cpp). --probe prints the reference grid of the REIGN lettering that title_logo.cpp compares the screen with (a clean picture of
the untouched game's title); --score judges pictures with the grid and the rule in title_logo.cpp: 0 = no sticker."""
import math
from pathlib import Path
import random
import re
import struct
import sys

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data/codex/title_poop.etdi"
BOX = (636, 232, 336, 144)           # x, y, w, h of the drawing; the word it covers is x 667-954, y 283-342 there
SCREEN = (195, 281, 823, 353)        # BOX on the title: NIGHT is x 271-974, y 404-552, the R of REIGN starts at 995
K, SS = 5, 2                         # file pixels per unit, supersampling
F = K * SS
W, H = BOX[2] * F, BOX[3] * F
PROBE, GRID = (1000, 396, 656, 160), (64, 10)   # kProbe, kCols x kRows in title_logo.cpp
rng = random.Random(7)


def turn(points, deg, cx, cy):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [((cx + x * c - y * s) * F, (cy + x * s + y * c) * F) for x, y in points]


def mask(draw):
    m = Image.new("L", (W, H))
    draw(ImageDraw.Draw(m))
    return m


def grow(m, units):
    """round outline: blur and cut"""
    r = units * F
    return m.filter(ImageFilter.GaussianBlur(r)).point(lambda v: 255 if v > 18 else 0).filter(ImageFilter.GaussianBlur(F * 0.25))


def paint(image, m, colour, alpha=1.0):
    layer = Image.new("RGBA", image.size, colour + (0,))
    layer.putalpha(m.point(lambda v: int(v * alpha)))
    image.alpha_composite(layer)


def shadow(image, m, dx, dy, blur, alpha):
    paint(image, ImageChops.offset(m, int(dx * F), int(dy * F)).filter(ImageFilter.GaussianBlur(blur * F)), (0, 0, 0), alpha)


def edge(x0, y0, x1, y1, rough, n):
    return [(x0 + (x1 - x0) * i / n + rng.uniform(-rough, rough), y0 + (y1 - y0) * i / n + rng.uniform(-rough, rough)) for i in range(n)]


def paper(cx, cy, w, h, deg):
    a, b = w / 2, h / 2                # torn left and right, cut above and below
    pts = edge(-a, -b, a, -b, 0.35, 16) + edge(a, -b, a, b, 1.5, 16) + edge(a, b, -a, b, 0.35, 16) + edge(-a, b, -a, -b, 1.5, 16)
    return mask(lambda d: d.polygon(turn(pts, deg, cx, cy), fill=255))


def stroke(d, pts, width):
    d.line(pts, fill=255, width=int(width * F), joint="curve")
    for x, y in pts:
        r = width * F / 2
        d.ellipse((x - r, y - r, x + r, y + r), fill=255)


def letter(kind, cx, cy, deg, size):
    """fat brush letters, `size` units high"""
    r = size / 2
    fat = size * 0.31
    inner = r - fat / 2
    arc = lambda x, y, rx, ry, a, b: [(x + rx * math.cos(math.radians(t)), y + ry * math.sin(math.radians(t))) for t in np.linspace(a, b, 40)]
    if kind == "O":
        return mask(lambda d: stroke(d, turn(arc(0, 0, inner * 0.93, inner, 0, 360), deg, cx, cy), fat))
    x = -inner * 0.72
    bowl = [(x, -inner)] + arc(inner * 0.12, -inner * 0.40, inner * 0.72, inner * 0.60, -90, 90) + [(x, inner * 0.20)]
    return mask(lambda d: (stroke(d, turn([(x * 1.04, -inner), (x * 0.96, inner)], deg, cx, cy), fat), stroke(d, turn(bowl, deg, cx, cy), fat * 0.92)))


def picture():
    image = Image.new("RGBA", (W, H))
    x0, y0 = BOX[0], BOX[1]
    sheet = paper(808 - x0, 314 - y0, 294, 74, -2.2)
    shadow(image, sheet, 1.5, 3.5, 3, 0.75)
    noise = np.random.default_rng(3)
    grain = Image.fromarray(noise.normal(128, 26, (H // 5, W // 5)).clip(0, 255).astype(np.uint8)).resize((W, H), Image.BICUBIC)
    g = np.asarray(grain, float)[..., None] / 255 - 0.5
    ramp = np.linspace(1.03, 0.90, H)[:, None, None]
    rgb = (np.array([232, 216, 180.]) * ramp + g * 34).clip(0, 255).astype(np.uint8)
    layer = Image.fromarray(rgb).convert("RGBA")
    layer.putalpha(sheet)
    image.alpha_composite(layer)
    rim = ImageChops.subtract(sheet, sheet.filter(ImageFilter.GaussianBlur(F * 1.6)).point(lambda v: 255 if v > 200 else 0))
    paint(image, rim, (150, 122, 82), 0.45)
    for cx, cy, deg in ((672, 284, -42), (938, 278, 36)):      # tape
        t = paper(cx - x0, cy - y0, 46, 15, deg)
        shadow(image, t, 0.6, 1.2, 1, 0.35)
        paint(image, t, (246, 236, 196), 0.80)
    for kind, cx, cy, deg, size in (("P", 703, 316, -9, 78), ("O", 772, 309, 6, 74), ("O", 842, 316, -7, 77), ("P", 915, 305, 10, 78)):
        m = letter(kind, cx - x0, cy - y0, deg, size)
        out = grow(m, 2.0)
        shadow(image, out, 2.2, 3.4, 1.6, 0.6)
        paint(image, out, (44, 22, 8))
        paint(image, m, (122, 72, 30))
        soft = m.filter(ImageFilter.GaussianBlur(F * 2.4))      # light from above, dark below
        up = ImageChops.multiply(ImageChops.subtract(m, ImageChops.offset(soft, 0, int(F * 4))), m)
        down = ImageChops.multiply(ImageChops.subtract(m, ImageChops.offset(soft, 0, int(-F * 4))), m)
        paint(image, down, (70, 36, 12), 0.75)
        paint(image, up, (178, 116, 58), 0.85)
        # wet glint on the upper left
        core = ImageChops.multiply(m, ImageChops.invert(ImageChops.offset(m, int(F * 3.2), int(F * 3.6)))).filter(ImageFilter.GaussianBlur(F * 0.7))
        inside = m.filter(ImageFilter.GaussianBlur(F * 1.6)).point(lambda v: max(0, (v - 200) * 4) if v > 200 else 0)
        paint(image, ImageChops.multiply(core, inside), (240, 196, 140), 0.65)
    return image.resize((BOX[2] * K, BOX[3] * K), Image.LANCZOS)


def grid(path):
    im = Image.open(path).convert("RGB")
    s = min(im.width / 1920, im.height / 1080)
    ox, oy = (im.width - 1920 * s) / 2, (im.height - 1080 * s) / 2
    x, y, w, h = PROBE
    red = np.asarray(im, float)[..., 0]
    out = np.zeros((GRID[1], GRID[0]))
    for r in range(GRID[1]):
        for c in range(GRID[0]):
            v = [red[int(oy + (y + h * (r + (j + .5) / 5) / GRID[1]) * s), int(ox + (x + w * (c + (i + .5) / 5) / GRID[0]) * s)] for j in range(5) for i in range(5)]
            out[r, c] = np.mean(v)
    return out


def score(path):
    """LogoStrength() of title_logo.cpp on a picture file"""
    source = (ROOT / "src/lab/title_logo.cpp").read_text(encoding="utf8")
    shape = np.array([[int(c, 16) / 15 for c in row] for row in re.findall(r'^    "([0-9a-f]+)",$', source, re.M)])
    assert shape.shape == GRID[::-1], shape.shape
    alike = float(re.search(r"kAlike = ([0-9.]+)f", source)[1])
    cells, weakest, match = grid(path) / 255, 1., 1.
    for a, b in zip(np.hsplit(shape, 4), np.hsplit(cells, 4)):
        va, vb, cov = ((a - a.mean()) ** 2).sum(), ((b - b.mean()) ** 2).sum(), ((a - a.mean()) * (b - b.mean())).sum()
        match = min(match, cov / math.sqrt(va * vb) if vb > 0 else 0)
        if vb < a.size * 0.0004 or cov < alike * math.sqrt(va * vb): weakest = 0
        else: weakest = min(weakest, cov / va)
    return max(0, min(1, weakest * 2)), match


if __name__ == "__main__":
    if "--score" in sys.argv:
        for f in sys.argv[sys.argv.index("--score") + 1:]: print("%.2f  match %.2f  %s" % (*score(f), f))
        sys.exit()
    if "--probe" in sys.argv:
        for row in grid(sys.argv[sys.argv.index("--probe") + 1]):
            print('    "' + "".join("0123456789abcdef"[min(15, int(v / 16))] for v in row) + '"')
        sys.exit()
    im = picture()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(b"ETDI" + struct.pack("<II", *im.size) + im.tobytes())
    print(OUT, im.size)
    if "--preview" in sys.argv:
        i = sys.argv.index("--preview")
        shot = Image.open(sys.argv[i + 1]).convert("RGBA")
        s = min(shot.width / 1920, shot.height / 1080)
        q = im.resize((round(SCREEN[2] * s), round(SCREEN[3] * s)), Image.LANCZOS)
        shot.alpha_composite(q, (round((shot.width - 1920 * s) / 2 + SCREEN[0] * s), round((shot.height - 1080 * s) / 2 + SCREEN[1] * s)))
        shot.convert("RGB").save(sys.argv[i + 2])
