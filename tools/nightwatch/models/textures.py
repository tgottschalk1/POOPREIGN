"""Procedural material sheets of the Nightwatch models: albedo (sRGB), height -> normal, metallic, optional emissive."""
import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

RNG = np.random.default_rng(41)


def noise(n, cells, octaves=5, stretch=(1, 1)):
    """tiling value noise 0..1"""
    out, amp, total = np.zeros((n, n)), 1.0, 0
    for o in range(octaves):
        cy, cx = max(1, cells * 2 ** o // stretch[0]), max(1, cells * 2 ** o // stretch[1])
        if max(cx, cy) > n // 2:
            break
        g = RNG.random((cy, cx))
        y, x = np.arange(n) / n * cy, np.arange(n) / n * cx
        y0, x0 = y.astype(int), x.astype(int)
        fy, fx = (y - y0)[:, None], (x - x0)[None]
        fy, fx = fy * fy * (3 - 2 * fy), fx * fx * (3 - 2 * fx)
        a, b = g[y0][:, x0], g[y0][:, (x0 + 1) % cx]
        c, d = g[(y0 + 1) % cy][:, x0], g[(y0 + 1) % cy][:, (x0 + 1) % cx]
        out += amp * ((a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy)
        total += amp
        amp *= 0.55
    out /= total
    return (out - out.min()) / (out.max() - out.min())


def mix(a, b, t):
    return np.array(a, float) * (1 - t[..., None]) + np.array(b, float) * t[..., None]


def normal_from(height, strength):
    dx = (np.roll(height, -1, 1) - np.roll(height, 1, 1)) * strength
    dy = (np.roll(height, -1, 0) - np.roll(height, 1, 0)) * strength
    n = np.dstack([-dx, -dy, np.ones_like(dx)])
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    return n


def pack(alb, height, strength, metal, emit=None):
    i = lambda a: Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    n = normal_from(height, strength)
    return {"a": i(alb).convert("RGB"), "n": i((n * 0.5 + 0.5) * 255).convert("RGB"),
            "m": i(np.broadcast_to(metal, height.shape) * 255.0).convert("L"), "e": None if emit is None else i(emit).convert("RGB")}


def scratches(n, count, length):
    im = Image.new("L", (n, n), 0)
    d = ImageDraw.Draw(im)
    for _ in range(count):
        x, y = RNG.random(2) * n
        a, l = RNG.random() * math.pi, RNG.random() * length
        d.line([x, y, x + math.cos(a) * l, y + math.sin(a) * l], fill=int(80 + RNG.random() * 150), width=1)
    return np.asarray(im, float) / 255


def iron(n=1024):
    a, b, s = noise(n, 6), noise(n, 24, 4), scratches(n, 260, 90)
    alb = mix((34, 33, 36), (66, 62, 62), a * 0.6 + b * 0.4)
    alb = alb * (1 - 0.0 * s[..., None]) + s[..., None] * 38
    rust = np.clip((noise(n, 5, 5) - 0.68) * 5, 0, 1)
    alb = mix((0, 0, 0), (1, 1, 1), 1 - rust * 0.55) * alb + rust[..., None] * 0.55 * np.array([92, 54, 34])
    return pack(alb, b * 0.7 + noise(n, 64, 2) * 0.5 - s * 0.35, 1.6, 0.85 - rust * 0.6)


def edge(n=256):
    a = noise(n, 8, 4, (1, 4))
    return pack(mix((58, 54, 51), (116, 106, 94), a), a, 1.0, 0.95)


def brass(n=1024):
    a, b, s = noise(n, 5), noise(n, 32, 3), scratches(n, 200, 70)
    alb = mix((72, 48, 23), (150, 108, 56), a * 0.6 + b * 0.4)
    t = np.clip((noise(n, 7) - 0.62) * 4, 0, 1) * 0.5
    alb = alb * (1 - t[..., None]) + t[..., None] * np.array([58, 62, 46]) + s[..., None] * 34
    return pack(alb, b * 0.5 - s * 0.3, 1.2, 0.92 - t * 0.5)


def wood(n=1024):
    warp = noise(n, 3, 3) * 2.2
    v = np.arange(n)[:, None] / n
    ring = 0.5 + 0.5 * np.sin((v * 26 + warp) * 2 * math.pi)
    fine = noise(n, 64, 3, (1, 16))
    alb = mix((30, 18, 13), (76, 46, 29), np.clip(ring * 0.35 + fine * 0.65, 0, 1))
    return pack(alb, fine * 0.8 + ring * 0.12, 1.4, 0.0)


def leather(n=512):
    a, b = noise(n, 24, 3), noise(n, 5)
    v = (np.arange(n)[:, None] / n * 8 + np.arange(n)[None] / n * 2) % 1.0
    seam = np.exp(-((v - 0.5) / 0.07) ** 2)
    return pack(mix((38, 25, 20), (78, 50, 36), a * 0.5 + b * 0.5) * (1 - 0.6 * seam[..., None]), a * 0.6 - seam * 2.2, 2.2, 0.0)


def kiln(n=1024):
    """glazed fire-clay bricks, smoked"""
    rows, cols = 8, 6
    y, x = np.mgrid[0:n, 0:n] / n
    r = np.floor(y * rows).astype(int)
    u = (x * cols + (r % 2) * 0.5) % cols
    c = np.floor(u).astype(int)
    fu, fv = u - c, y * rows - r
    d = np.minimum(np.minimum(fu, 1 - fu) * n / cols, np.minimum(fv, 1 - fv) * n / rows)
    d = d + (noise(n, 32, 3) - 0.5) * 7
    brick = np.clip((d - 4) / 7, 0, 1)
    tone = RNG.random((rows, cols))[r, c]
    g = noise(n, 12)
    alb = mix((78, 42, 30), (122, 74, 52), tone * 0.6 + g * 0.4)
    alb = alb * (0.45 + 0.55 * np.clip(noise(n, 4) * 1.5, 0, 1))[..., None]
    alb = mix((36, 31, 29), (0, 0, 0), brick * 0 + brick) + alb * brick[..., None]
    return pack(alb, brick * 3.0 + g * 0.8, 1.5, 0.0)


def glow(n, lo, hi, core, power):
    """smoked glass / embers with light inside"""
    a, b = noise(n, 6), noise(n, 28, 3)
    t = np.clip(a * 0.7 + b * 0.4, 0, 1)
    return pack(mix(lo, hi, t), b * 0.4, 1.0, 0.0, mix((0, 0, 0), core, np.clip(t * power, 0, 1)))


def moth_art(w, h, scale=4):
    """engraving mask of the guild plate: a moth over a lamp flame, inside a pointed-arch border (white = cut line)"""
    W, H = w * scale, h * scale
    im = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(im)
    lw = max(2, int(H * 0.011))
    X = lambda x: W / 2 + x * H * 0.5
    Y = lambda y: H * 0.47 - y * H * 0.5

    def line(pts, width=lw):
        d.line([(X(x), Y(y)) for x, y in pts], fill=255, width=width, joint="curve")

    def bez(*c, n=30):
        t = np.linspace(0, 1, n)[:, None]
        c = np.array(c, float)
        return (1 - t) ** 3 * c[0] + 3 * (1 - t) ** 2 * t * c[1] + 3 * (1 - t) * t ** 2 * c[2] + t ** 3 * c[3]
    for s in (-1, 1):
        m = lambda p: np.array(p) * [s, 1]
        fore = np.concatenate([bez((0.06, 0.2), (0.35, 0.78), (0.95, 0.72), (1.2, 0.5)), bez((1.2, 0.5), (1.1, 0.25), (0.75, 0.0), (0.06, -0.02))])
        hind = np.concatenate([bez((0.08, -0.04), (0.55, 0.0), (0.85, -0.2), (0.72, -0.44)), bez((0.72, -0.44), (0.5, -0.66), (0.2, -0.4), (0.05, -0.18))])
        line(m(fore)); line(m(hind))
        for k in np.linspace(0.18, 0.92, 7):  # wing veins
            tip = fore[int(k * 30)]
            line(m(bez((0.08, 0.1), (0.25, 0.25 * k + 0.1), tip * 0.7, tip * 0.95)), max(2, lw // 2))
        for k in (0.35, 0.6, 0.85):
            tip = hind[int(30 * k)]
            line(m(bez((0.08, -0.1), (0.25, -0.12), tip * 0.7, tip * 0.94)), max(2, lw // 2))
        for r in (0.13, 0.08, 0.03):  # lamp eye on the wing
            c = [(0.72 + r * math.cos(a), 0.38 + r * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 30)]
            line(m(c))
        line(m(bez((0.03, 0.3), (0.08, 0.5), (0.2, 0.62), (0.34, 0.62))))  # feelers
        for k in np.linspace(0.2, 0.95, 8):
            q = bez((0.03, 0.3), (0.08, 0.5), (0.2, 0.62), (0.34, 0.62))[int(k * 29)]
            line(m([q, q + [0.05, -0.05]]), max(2, lw // 2))
        for k in range(4):  # scroll work in the corners
            t = np.linspace(0, 4.4 * math.pi, 60)
            r = 0.15 * (1 - t / t[-1])
            line(m(np.c_[1.45 + 0.24 * (k % 2) + r * np.cos(t), (0.55 if k < 2 else -0.45) + r * np.sin(t)]), max(2, lw * 2 // 3))
    for k in range(7):  # body rings
        y = 0.22 - k * 0.075
        r = 0.07 - 0.006 * k
        line([(r * math.cos(a), y + 0.035 * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 24)])
    line(np.concatenate([bez((0, -0.42), (0.14, -0.6), (0.1, -0.78), (0, -0.8)), bez((0, -0.8), (-0.1, -0.78), (-0.14, -0.6), (0, -0.42))]))
    e = 0.035
    for k in (e, e * 2.0):
        d.rounded_rectangle([W * 0.0 + H * k, H * k, W - H * k, H * (1 - k)], radius=H * 0.1, outline=255, width=lw)
    return np.asarray(im.resize((w, h), Image.LANCZOS), float) / 255


def band_art(w, h, kind, scale=4):
    W, H = w * scale, h * scale
    im = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(im)
    lw = max(2, int(H * 0.03))
    n = 8
    for k in range(-1, n + 1):
        x0 = k * W / n
        if kind == "feather":  # overlapping moth-wing scales
            for row in range(3):
                for r in (1.0, 0.7, 0.4):
                    cx, cy = x0 + W / n * (0.5 + 0.5 * (row % 2)), H * (0.12 + 0.28 * row)
                    rx, ry = W / n * 0.5 * r, H * 0.36 * r
                    d.arc([cx - rx, cy - ry, cx + rx, cy + ry], 0, 180, fill=255, width=lw if r == 1 else lw // 2)
        else:  # lamp rays between pointed arches
            cx = x0 + W / n / 2
            t = np.linspace(0, 1, 20)
            for s in (-1, 1):
                d.line([(cx + s * W / n * 0.46 * (1 - q ** 2.2), H * (0.86 - 0.72 * q)) for q in t], fill=255, width=lw, joint="curve")
            for a in np.linspace(-0.9, 0.9, 5):
                d.line([(cx, H * 0.84), (cx + math.sin(a) * W / n * 0.26, H * (0.84 - 0.36 * math.cos(a)))], fill=255, width=lw // 2)
    for y in (0.03, 0.95):
        d.line([(0, H * y), (W, H * y)], fill=255, width=lw)
    return np.asarray(im.resize((w, h), Image.LANCZOS), float) / 255


def engrave(n=1024):
    base = brass(n)
    cut = np.zeros((n, n))
    cut[: n // 2] = moth_art(n, n // 2)
    q = n // 4
    cut[n // 2: n // 2 + q] = band_art(n, q, "feather")
    cut[n // 2 + q:] = band_art(n, n - n // 2 - q, "rays")
    soft = np.asarray(Image.fromarray((cut * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(3)), float) / 255
    grime = np.clip(cut * 0.85 + soft * 0.55, 0, 1)
    alb = np.asarray(base["a"], float) * 1.05
    alb = alb * (1 - grime[..., None]) + grime[..., None] * np.array([24, 18, 14])
    return pack(alb, noise(n, 32, 3) * 0.4 - np.maximum(cut, soft * 0.7) * 2.4, 1.6, 0.92 - grime * 0.6)


def build():
    return {"iron": iron(), "edge": edge(), "brass": brass(), "engrave": engrave(), "wood": wood(), "leather": leather(), "kiln": kiln(),
            "amber": glow(256, (52, 25, 8), (168, 92, 26), (255, 168, 58), 0.95),
            "ember": glow(256, (52, 16, 8), (255, 128, 36), (255, 140, 40), 1.25),
            "teal": glow(256, (30, 84, 84), (130, 222, 210), (120, 220, 210), 1.15)}
