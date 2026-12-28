"""The Nexus cover: five in-game screenshots in slanted panels under the POOPREIGN title -> docs/nexus/screenshots/cover.png"""
import sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/codex"))
import title_poop
W, H, Q = 1920, 1080, 2
SHOTS = ROOT / "docs/nexus/screenshots"
SLANT = 130                                   # px the cuts lean over the full height
# name, left and right cut at mid height, focus x / y in the shot (0-1), zoom, where the focus lands vertically, brightness
PANELS = [("iron_golem", -80, 330, .385, .47, 1.35, .40, 1.25, .075), ("hollow_knight_2d", 330, 660, .425, .42, 1.05, .37, 1.15, 0),
          ("nergigante", 660, 1290, .53, .47, .88, .36, 1.0, .092), ("pursuer", 1290, 1640, .485, .52, 1.3, .36, 1.3, .075),
          ("troll_day", 1640, 2000, .65, .30, 1.12, .33, 1.3, 0)]      # last: share of the shot's top to skip (compass)


def panel(name, x0, x1, fx, fy, zoom, ty, bright, skip):
    im = Image.open(SHOTS / f"{name}.png").convert("RGB")
    s = zoom * H / im.height
    im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    half = SLANT / 2
    dx = min(max((x0 + x1) / 2 - fx * im.width, min(W, x1 + half) - im.width), max(0, x0 - half))   # the shot must fill its own panel
    dy = min(ty * H - fy * im.height, -skip * im.height)
    out = Image.new("RGB", (W, H))
    out.paste(im, (round(dx), round(dy)))
    return ImageEnhance.Color(ImageEnhance.Contrast(ImageEnhance.Brightness(out).enhance(bright)).enhance(1.08)).enhance(1.18)


def quad(x0, x1, g=0):
    a = SLANT / 2
    return [((x + d) * Q, y * Q) for x, d, y in ((x0 + g, a, 0), (x1 - g, a, 0), (x1 - g, -a, H), (x0 + g, -a, H))]


def text(canvas, s, font, xy, top, bottom, edge, glow=None):
    m = Image.new("L", canvas.size); ImageDraw.Draw(m).text(xy, s, font=font, fill=255)
    fat = Image.new("L", canvas.size); ImageDraw.Draw(fat).text(xy, s, font=font, fill=255, stroke_width=edge, stroke_fill=255)
    if glow:
        canvas.paste(glow, (0, 0), fat.filter(ImageFilter.GaussianBlur(34)).point(lambda v: int(v * .75)))
    canvas.paste((0, 0, 0), (6, 9), fat.filter(ImageFilter.GaussianBlur(7)))
    canvas.paste((24, 14, 6), (0, 0), fat)
    x0, y0, x1, y1 = m.getbbox()
    t = np.clip((np.arange(H) - y0) / (y1 - y0), 0, 1)[:, None, None]
    ramp = (np.array(top) * (1 - t) + np.array(bottom) * t) * np.ones((H, W, 1))
    canvas.paste(Image.fromarray(ramp.astype(np.uint8)), (0, 0), m)


c = Image.new("RGB", (W, H), (8, 6, 10))
for p in PANELS:
    m = Image.new("L", (W * Q, H * Q)); ImageDraw.Draw(m).polygon(quad(p[1], p[2], 4), fill=255)
    c.paste(panel(*p), (0, 0), m.resize((W, H), Image.LANCZOS))
line = Image.new("L", (W * Q, H * Q)); d = ImageDraw.Draw(line)
for p in PANELS[1:]:
    d.line([((p[1] + SLANT / 2) * Q, 0), ((p[1] - SLANT / 2) * Q, H * Q)], fill=255, width=5 * Q)
line = line.resize((W, H), Image.LANCZOS)
c.paste((255, 170, 60), (0, 0), line.filter(ImageFilter.GaussianBlur(12)).point(lambda v: min(255, int(v * 1.6))))
c.paste((255, 224, 160), (0, 0), line)
y = np.arange(H) / H                          # dark floor for the title
k = 1 - .95 * np.clip((y - .52) / .20, 0, 1) ** 1.3
c = Image.fromarray((np.asarray(c, float) * k[:, None, None]).astype(np.uint8))

F = "C:/Windows/Fonts/"
sticker = title_poop.picture(); sticker = sticker.crop(sticker.getbbox())
sw = 930; sticker = sticker.resize((sw, round(sticker.height * sw / sticker.width)), Image.LANCZOS)
big = ImageFont.truetype(F + "palab.ttf", 268)
rw = big.getlength("REIGN"); x = (W - (sw + rw - 14)) / 2
text(c, "REIGN", big, (x + sw - 14, 640), (255, 240, 196), (206, 140, 52), 5, (255, 140, 30))
c.paste(sticker, (round(x), 612), sticker)
small = ImageFont.truetype(F + "palab.ttf", 58)
s = "BOSSES FROM 15 OTHER GAMES IN NIGHTREIGN"
text(c, s, small, ((W - small.getlength(s)) / 2, 968), (255, 255, 255), (226, 214, 190), 3)
c.save(SHOTS / "cover.png")
c.resize((385, 217), Image.LANCZOS).save(sys.argv[1])
