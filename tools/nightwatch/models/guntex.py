"""Material sheets of the firearms: blued steel, worn edges, walnut, checkering, polymer, scroll engraving (all drawn here)."""
import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

import textures as T
from textures import mix, noise, pack, scratches


def steel(n=512, lo=(25, 27, 30), hi=(52, 55, 61), wear=0.35, metal=0.9):
    a, b, s = noise(n, 5), noise(n, 20, 4), scratches(n, 90, 60)
    brushed = noise(n, 128, 2, (1, 24)); alb = mix(lo, hi, np.clip(a * 0.45 + b * 0.3 + brushed * 0.25, 0, 1))
    w = np.clip((noise(n, 9, 5) - 0.70) * 5, 0, 1) * wear; brown = np.clip((noise(n, 6, 5) - 0.74) * 5, 0, 1) * 0.5
    alb = alb * (1 - w[..., None]) + w[..., None] * np.array([98, 97, 95]) + s[..., None] * 34
    alb = alb * (1 - brown[..., None]) + brown[..., None] * np.array([64, 45, 33])
    grit = noise(n, 128, 2); pit = np.clip((noise(n, 90, 3) - 0.70) * 6, 0, 1) * np.clip(noise(n, 6) * 1.6 - 0.4, 0, 1)
    alb = alb * (0.80 + 0.40 * grit[..., None]) * (1 - 0.45 * pit[..., None])
    return pack(alb, b * 0.35 + brushed * 0.22 + grit * 0.25 - s * 0.35 - pit * 0.7, 1.2, metal - brown * 0.5 - pit * 0.2)


def worn(n=256):
    a, b = noise(n, 8, 4, (1, 3)), noise(n, 5); t = np.clip(a * 0.55 + b * 0.55, 0, 1)
    return pack(mix((43, 45, 49), (88, 88, 87), t), a, 0.7, 0.95)


def bright(n=256):
    a, b = noise(n, 64, 2, (1, 16)), noise(n, 6)
    return pack(mix((82, 82, 83), (136, 134, 129), a * 0.5 + b * 0.5), a * 0.5, 0.8, 0.95)


def wood(n=1024, lo=(21, 13, 9), hi=(84, 56, 37)):
    """old oiled walnut: long crisp grain, open pores, dark hand grime, dents"""
    warp = noise(n, 3, 3) * 1.7 + noise(n, 7, 2) * 0.25; v = np.arange(n)[:, None] / n
    ring = 0.5 + 0.5 * np.sin((v * 13 + warp) * 2 * math.pi); fine = noise(n, 48, 3, (1, 16)); hair = noise(n, 256, 2, (1, 32)); grit = noise(n, 256, 2)
    pores = np.clip((noise(n, 200, 2, (1, 20)) - 0.62) * 5, 0, 1); grime = np.clip((noise(n, 4, 5) - 0.5) * 2.2, 0, 1); dent = scratches(n, 70, 60)
    t = np.clip(ring * 0.16 + fine * 0.26 + hair * 0.58 - pores * 0.34 - 0.04 + (grit - 0.5) * 0.18, 0, 1)
    alb = mix(lo, hi, t) * (1 - 0.38 * grime[..., None]) + dent[..., None] * 22
    return pack(alb, fine * 0.3 + hair * 0.55 - pores * 0.9 - dent * 0.5, 1.5, 0.0)


def checker(n=512):
    """diamond checkering, 40 lines per repeat"""
    y, x = np.mgrid[0:n, 0:n] / n * 40; a, b = np.abs((x + y * 0.5) % 1 - 0.5) * 2, np.abs((x - y * 0.5) % 1 - 0.5) * 2; h = np.minimum(a, b)
    return pack(mix((15, 9, 7), (60, 38, 25), np.clip(h * 0.8 + noise(n, 8) * 0.35, 0, 1)), h * 2.2, 1.4, 0.0)


def polymer(n=512):
    f, a = noise(n, 128, 2), noise(n, 5); s = scratches(n, 50, 50)
    return pack(mix((21, 21, 23), (39, 39, 41), a * 0.6 + f * 0.4) + s[..., None] * 18, f * 0.25 - s * 0.15, 0.5, 0.0)


def stipple(n=512):
    y, x = np.mgrid[0:n, 0:n] / n * 44; r = np.floor(y); u = (x + 0.5 * (r % 2)) % 1 - 0.5; h = np.clip(1 - np.hypot(u, y - r - 0.5) / 0.42, 0, 1) ** 0.6
    return pack(mix((14, 14, 16), (42, 42, 44), np.clip(h * 0.8 + noise(n, 6) * 0.25, 0, 1)), h * 2.0, 1.3, 0.0)


def rubber(n=256):
    y = np.arange(n)[:, None] / n * 32; g = np.abs(y % 1 - 0.5) * 2; g = np.broadcast_to(np.clip(g * 2.2 - 0.4, 0, 1), (n, n))
    return pack(mix((10, 10, 11), (30, 29, 29), g * 0.7 + noise(n, 12) * 0.3), g * 1.6, 1.0, 0.0)


def paint(n=512, lo=(36, 38, 30), hi=(56, 57, 45)):
    """drab field paint, chipped down to dark steel"""
    a, b = noise(n, 5), noise(n, 28, 3); chip = np.clip((noise(n, 11, 5) - 0.73) * 12, 0, 1); s = scratches(n, 70, 70); c = np.maximum(chip, s * 0.6)
    alb = mix(lo, hi, a * 0.6 + b * 0.4); alb = alb * (1 - c[..., None]) + c[..., None] * np.array([58, 57, 56])
    return pack(alb, b * 0.3 - c * 0.7, 1.1, c * 0.8)


def leather(n=512):
    a, b = noise(n, 24, 3), noise(n, 5); return pack(mix((25, 17, 13), (58, 38, 27), a * 0.5 + b * 0.5), a * 0.6, 1.0, 0.0)


def flat(n, lo, hi, metal, cells=8):
    a = noise(n, cells, 4); return pack(mix(lo, hi, a), a * 0.4, 0.6, metal)


def spiral(d, x, y, r, a0, turn, w, S):
    """one engraved scroll with leaves on its back"""
    t = np.linspace(0, 1, 46); a = a0 + turn * t * 2 * math.pi * 1.45; q = r * (1 - t * 0.9)
    P = [((x + c * math.cos(b)) * S, (y + c * math.sin(b)) * S) for c, b in zip(q, a)]; d.line(P, fill=255, width=w, joint="curve")
    for k in range(3, 34, 4):
        b, c = a[k], q[k]; l = r * 0.34 * (1 - k / 46); e = (b + turn * 0.5)
        base = np.array([x + c * math.cos(b), y + c * math.sin(b)]); tip = base + l * np.array([math.cos(e), math.sin(e)]); m = (base + tip) / 2 + l * 0.22 * np.array([-math.sin(e), math.cos(e)])
        d.line([tuple(v * S) for v in (base, m, tip)], fill=255, width=max(1, w * 2 // 3), joint="curve")


def scroll(n=1024):
    """satin steel with restrained scrollwork: a panel on the upper 62 %, a running band below"""
    S = 2; N = n * S; im = Image.new("L", (N, N)); d = ImageDraw.Draw(im); H = int(n * 0.62); w = 7
    for k, lw in ((16, 7), (30, 3)): d.rounded_rectangle((k * S, k * S, N - k * S, (H - k) * S), 26 * S, outline=255, width=lw)
    for sx in (-1, 1):
        X = lambda v: n / 2 + sx * v
        for x, y, r, a0, t in ((120, 0.36, 92, math.pi, 1), (120, 0.70, 78, math.pi, -1), (268, 0.60, 108, math.pi * 1.1, 1), (300, 0.24, 66, math.pi * 0.8, -1), (404, 0.36, 82, math.pi * 1.1, 1), (404, 0.74, 74, math.pi, -1)):
            spiral(d, X(x), H * y, r, a0 if sx > 0 else math.pi - a0, t * sx, w, S)
        d.line([(p[0] * S, p[1] * S) for p in ((X(10), H * 0.52), (X(150), H * 0.50), (X(330), H * 0.46), (X(462), H * 0.52))], fill=255, width=w, joint="curve")
    c = [(n / 2 + (54 if k % 2 == 0 else 20) * math.cos(k * math.pi / 8), H * 0.51 + (54 if k % 2 == 0 else 20) * math.sin(k * math.pi / 8)) for k in range(16)]   # plain eight-pointed star in the middle
    d.polygon([(a * S, b * S) for a, b in c], fill=0, outline=255, width=w); d.ellipse(((n / 2 - 10) * S, (H * 0.51 - 10) * S, (n / 2 + 10) * S, (H * 0.51 + 10) * S), outline=255, width=4)
    y0, y1 = n * 0.65, n * 0.97                                   # band: running wave of scrolls, tiles in u
    for y in (y0, y1): d.line([(0, y * S), (N, y * S)], fill=255, width=6)
    for k in range(-1, 9):
        spiral(d, (k + 0.5) * n / 8, (y0 + y1) / 2 + (20 if k % 2 else -20), n / 8 * 0.62, math.pi * (0.5 if k % 2 else 1.5), 1 if k % 2 else -1, w, S)
    cut = np.asarray(im.resize((n, n), Image.LANCZOS), float) / 255; soft = np.asarray(Image.fromarray((cut * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(3)), float) / 255
    g = np.clip(cut * 0.9 + soft * 0.45, 0, 1); a = noise(n, 6); alb = mix((56, 56, 57), (94, 92, 89), a); alb = alb * (1 - g[..., None]) + g[..., None] * np.array([17, 16, 17])
    return pack(alb, noise(n, 32, 3) * 0.25 - np.maximum(cut, soft * 0.6) * 2.0, 1.5, 0.92 - g * 0.6)


def build():
    T.RNG = np.random.default_rng(77)                             # own dice: the old sheets stay as they are
    return {"steel": steel(), "matte": steel(512, (22, 23, 25), (42, 43, 46), 0.18, 0.55), "worn": worn(), "bright": bright(), "walnut": wood(), "checker": checker(), "polymer": polymer(),
            "stipple": stipple(), "rubber": rubber(), "paint": paint(), "case": flat(256, (98, 72, 36), (146, 110, 58), 0.95), "hull": flat(256, (52, 15, 13), (78, 24, 20), 0.0),
            "black": flat(64, (6, 6, 7), (11, 11, 12), 0.0), "glass": flat(256, (14, 18, 32), (48, 40, 74), 0.35, 3), "scroll": scroll(), "wrap": leather(), "warhead": flat(256, (48, 45, 32), (68, 62, 43), 0.1)}
