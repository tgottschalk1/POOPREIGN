"""Icons of the fourteen guns (rendered from their models) and the eight strikes (own drawn emblems), 512 px, plus a sheet to look at them.

    tools/.venv/Scripts/python.exe tools/nightwatch/models/make_icons.py [--guns|--strikes|--only-dds] [--out <png folder>] [--models <folder>] [--dds [folder]]
Defaults: PNG assets/nightwatch/icons_v2, models extracted/nightwatch/models_v2, DDS extracted/nightwatch/icons_v2/menu
(mhw_icon_<id>_{hi,low,atlas}.dds + _atlas.png, the names bowgun_icons.py reads; ids from --ids, default data/guns_v2/nightwatch_ids.json)."""
import json
import math
from pathlib import Path
import sys

import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "tools/nightwatch/data")]
import draw_icons as D  # noqa: E402
from draw_icons import AMBER, N, S, Pic  # noqa: E402
from build_guns import folder, load_sheets  # noqa: E402

PALE, FIRE, RED = (255, 236, 196), (255, 138, 48), (214, 74, 34)
D.TONES.update({"shell": ((104, 100, 96), (30, 29, 32), (176, 170, 158)), "drab": ((92, 92, 70), (32, 32, 26), (150, 148, 116)), "steel": ((96, 98, 106), (30, 31, 36), (160, 162, 168))})
LEGEND = {"ar_tollkeeper", "ar_threshold", "ar_lastword", "ar_kingsfall", "ar_ironvow"}


def gun(key, models, tex):
    from hand import groups_of
    from preview import render
    import guns  # noqa: F401
    short = key in ("ar_curfew", "ar_ironvow", "ar_kingsfall", "nw_kilnmouth"); g = groups_of(models / key)
    im = render(g, tex, (1400, 1000), yaw=72 if short else 78, pitch=10, ss=2, light=(-0.2, 0.8, 0.75), alpha=True)
    im = im.crop(im.getbbox()); r = 26 if short else 40; im = im.rotate(r, Image.BICUBIC, expand=True); im = im.crop(im.getbbox())
    k = min(N * 0.94 / im.width, N * 0.94 / im.height); im = im.resize((int(im.width * k), int(im.height * k)), Image.LANCZOS); a = im.getchannel("A")
    c = np.asarray(im.convert("RGB"), float) / 255; c = np.clip(c * 1.25, 0, 1) ** 0.72                   # lifted: these are looked at small
    im = Image.fromarray((np.clip(c, 0, 1) * 255).astype(np.uint8)); im.putalpha(a)
    p = Pic((255, 196, 96) if key in LEGEND else (176, 188, 214)); lay = Image.new("RGBA", (N, N)); lay.paste(im, ((N - im.width) // 2, (N - im.height) // 2)); m = lay.getchannel("A")
    rim = m.filter(ImageFilter.MaxFilter(5)); edge = Image.new("RGBA", (N, N), (196, 190, 176, 255)); edge.putalpha(rim.point(lambda v: int(v * 0.55))); p.im.alpha_composite(edge); p.im.alpha_composite(lay); return p


# ---- strikes: simple emblems, all with fire or light in amber on the dark tile
def poly(p, pts, c, blur=0, a=255, halo=True): p.light(lambda d, q: d.polygon([(x * S, y * S) for x, y in pts], q), c, blur, a, halo)
def oval(p, x, y, rx, ry, c, blur=0, a=255, halo=True): p.light(lambda d, q: d.ellipse(((x - rx) * S, (y - ry) * S, (x + rx) * S, (y + ry) * S), q), c, blur, a, halo)
def ringe(p, x, y, r, w, c=AMBER, a=235, flat=0.28): p.light(lambda d, q: d.ellipse(((x - r) * S, (y - r * flat) * S, (x + r) * S, (y + r * flat) * S), q[:3] + (0,), q, int(w * S)), c, 1, a)


def burst(p, x, y, r, n=9, up=True, seed=0):
    """explosion: ragged star in three heats, flat below"""
    rng = np.random.default_rng(seed)
    for k, c, b in ((1.0, RED, 3), (0.74, FIRE, 2), (0.48, (255, 206, 110), 2), (0.26, PALE, 3)):
        pts = []
        for i in range(2 * n + 1):
            a = (math.pi + i * math.pi / (2 * n)) if up else i * TAU_ / (2 * n + 1); q = r * k * ((1.0 + 0.28 * rng.random()) if i % 2 else 0.62); pts.append((x + q * math.cos(a), y + q * math.sin(a) * 1.05))
        if up: pts += [(x + r * k * 0.5, y + r * k * 0.2), (x - r * k * 0.5, y + r * k * 0.2)]
        poly(p, pts, c, b)


TAU_ = 2 * math.pi


def turn(pts, deg, x, y):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg)); return [(x + a * c - b * s, y + a * s + b * c) for a, b in pts]


def shell(p, x, y, k, deg=0, tone="shell", trail=True):
    """artillery shell, nose down (deg turns it)"""
    if trail:
        for w, c, a in ((26, RED, 150), (17, FIRE, 210), (8, PALE, 240)): poly(p, turn([(-w * k, -40 * k), (w * k, -40 * k), (0, -190 * k)], deg, x, y), c, 6 * k, a)
    p.poly(turn([(-26 * k, -46 * k), (26 * k, -46 * k), (26 * k, 20 * k), (20 * k, 50 * k), (8 * k, 78 * k), (0, 88 * k), (-8 * k, 78 * k), (-20 * k, 50 * k), (-26 * k, 20 * k)], deg, x, y), tone)
    p.poly(turn([(-28 * k, -34 * k), (28 * k, -34 * k), (28 * k, -20 * k), (-28 * k, -20 * k)], deg, x, y), "brass"); p.poly(turn([(-26 * k, 20 * k), (26 * k, 20 * k), (23 * k, 32 * k), (-23 * k, 32 * k)], deg, x, y), "brass")


def skylance():
    p = Pic(AMBER)
    for w, c, b, a in ((86, RED, 14, 170), (56, FIRE, 8, 235), (34, (255, 206, 110), 5, 255), (17, (255, 250, 232), 3, 255)): poly(p, [(256 - w * 0.7, 26), (256 + w * 0.7, 26), (256 + w, 408), (256 - w, 408)], c, b, a)
    for r, w in ((206, 9), (150, 7)): ringe(p, 256, 420, r, w)
    for s in (-1, 1):
        for d, h in ((92, 74), (140, 48), (66, 118)): poly(p, [(256 + s * d - 13, 428), (256 + s * (d + 26), 428 - h), (256 + s * d + 13, 428)], FIRE, 2)
    oval(p, 256, 416, 96, 26, (255, 240, 200), 6); return p


def titan():
    p = Pic(AMBER); ringe(p, 256, 432, 214, 9); burst(p, 256, 438, 96, seed=2)
    shell(p, 122, 286, 1.12); shell(p, 394, 252, 1.12); shell(p, 258, 246, 1.42); return p


def marching():
    p = Pic(AMBER)
    for row, (y, r, k) in enumerate(((150, 34, 3), (264, 50, 3), (416, 70, 3))):
        for i in range(k):
            x = 256 + (i - 1) * (r * 2.35); burst(p, x, y, r, 7, seed=row * 7 + i)
    for y, w in ((50, 58),):
        p.poly([(256, y - 26), (256 + w * 1.6, y + 24), (256 + w * 1.6, y + 44), (256, y - 2), (256 - w * 1.6, y + 44), (256 - w * 1.6, y + 24)], "brass")
    return p


def judgement():
    p = Pic((255, 214, 140))
    ringe(p, 256, 396, 178, 9, flat=0.34); ringe(p, 256, 396, 108, 7, flat=0.34)
    poly(p, [(238, 20), (274, 20), (300, 372), (212, 372)], FIRE, 12, 190); p.poly([(256, 440), (212, 232), (240, 196), (246, 40), (266, 40), (272, 196), (300, 232)], "steel"); poly(p, [(256, 430), (247, 236), (252, 60), (260, 60), (265, 236)], (255, 240, 204), 2)
    for a in range(0, 360, 30):
        r = math.radians(a + 15); x, y = math.cos(r), math.sin(r) * 0.42
        if abs(x) > 0.2: poly(p, [(256 + x * 60 - y * 9, 412 + y * 60 + x * 5), (256 + x * 150, 412 + y * 150), (256 + x * 60 + y * 9, 412 + y * 60 - x * 5)], (255, 206, 110), 1)
    oval(p, 256, 416, 40, 20, (255, 250, 232), 4); return p


def ironrain():
    p = Pic(AMBER); rng = np.random.default_rng(5); ringe(p, 256, 410, 206, 9)
    for i in range(13):
        x = 66 + (i * 5 % 13) * 32; y = 236 + rng.random() * 100; L = 74 + rng.random() * 30; dx = -0.20
        poly(p, turn([(-9, -L), (9, -L), (0, -L * 2.1)], 11, x, y), FIRE, 4, 200); poly(p, turn([(-6, -L * 0.9), (6, -L * 0.9), (8, 0), (0, 20), (-8, 0)], 11, x, y), (255, 214, 130), 1)
    for x, y, r in ((130, 424, 42), (214, 392, 30), (268, 446, 48), (340, 398, 32), (396, 430, 40)): burst(p, x, y, r, 6, seed=int(x))
    return p


def widowbell():
    p = Pic(FIRE); p.im = p.im
    for s in (-1, 0, 1): p.poly([(256 + s * 58 - 12, 52), (256 + s * 58 + 12, 52), (256 + s * 40 + 14, 156), (256 + s * 40 - 14, 156)], "steel")
    p.bar(176, 40, 336, 62, 6, "steel"); p.poly([(206, 146), (306, 146), (330, 196), (346, 262), (340, 330), (314, 392), (278, 440), (256, 452), (234, 440), (198, 392), (172, 330), (166, 262), (182, 196)], "drab")
    p.poly([(170, 236), (342, 236), (346, 266), (166, 266)], "brass"); p.poly([(202, 398), (310, 398), (282, 434), (256, 446), (230, 434)], "brass")
    for w, c in ((1, FIRE), (.6, (255, 220, 140))): poly(p, [(256 - 26 * w, 300), (256, 300 - 26 * w), (256 + 26 * w, 300), (256, 300 + 26 * w)], c, 2)
    for s in (-1, 1):
        for r in (0, 1):
            a = np.radians(np.linspace(-34, 34, 15)); R = 126 + r * 40; q = [(256 + s * R * math.cos(t), 330 + R * math.sin(t)) for t in a]
            p.light(lambda d, c, q=q: d.line([(x * S, y * S) for x, y in q], c, (13 - 4 * r) * S, joint="curve"), AMBER, 1, 240)
    return p


def scatter():
    p = Pic(AMBER)
    for a, far in ((-58, 0), (-29, 0), (0, 0), (29, 0), (58, 0), (-43, 1), (-15, 1), (15, 1), (43, 1)):
        for r, k in (((292, 1.6) if far else (184, 1.35)),):
            t = math.radians(a); x, y = 256 + r * math.sin(t), 100 + r * math.cos(t)
            poly(p, [(256 + 60 * math.sin(t), 100 + 60 * math.cos(t)), (x - 7 * math.cos(t), y + 7 * math.sin(t)), (x + 7 * math.cos(t), y - 7 * math.sin(t))], FIRE, 4, 120)
            p.disc(x, y, 21 * k, "shell"); p.poly(turn([(-23 * k, -5), (23 * k, -5), (23 * k, 5), (-23 * k, 5)], -a, x, y), "brass"); oval(p, x, y + 12 * k, 6 * k, 6 * k, PALE, 2)
    for s in (-1, 1): p.poly(turn([(0, -66), (34, -60), (54, -26), (56, 40), (38, 60), (8, 34)] if s > 0 else [(0, -66), (-34, -60), (-54, -26), (-56, 40), (-38, 60), (-8, 34)], -s * 22, 256 + s * 26, 92), "drab")
    oval(p, 256, 118, 30, 30, (255, 236, 180), 8); return p


def talon():
    p = Pic(AMBER)
    for (x0, y0, bend) in ((92, 66, 40), (420, 66, -40), (256, 26, 0)):                     # curved trails that meet at one point
        x1, y1 = (256 + (x0 - 256) * 0.40, 322 if bend else 286); q = [((1 - t) ** 2 * x0 + 2 * t * (1 - t) * (x0 - bend * 0.6) + t * t * x1, (1 - t) ** 2 * y0 + 2 * t * (1 - t) * (y0 + 150) + t * t * y1) for t in np.linspace(0, 1, 24)]
        for w, c, a in ((34, RED, 150), (20, FIRE, 220), (9, PALE, 240)):
            L, R = [], []
            for i, (x, y) in enumerate(q[:-4]):
                dx, dy = q[i + 1][0] - x, q[i + 1][1] - y; n = math.hypot(dx, dy); h = w * 0.5 * (i / 20) ** 0.7; L.append((x - dy / n * h, y + dx / n * h)); R.append((x + dy / n * h, y - dx / n * h))
            poly(p, L + R[::-1], c, 5, a)
        dx, dy = q[-1][0] - q[-6][0], q[-1][1] - q[-6][1]; deg = math.degrees(math.atan2(dy, dx)) - 90; x, y = q[-3]
        p.poly(turn([(-34, -66), (-15, -30), (15, -30), (34, -66), (15, -58), (-15, -58)], deg, x, y), "brass"); p.poly(turn([(-15, -60), (15, -60), (15, 14), (9, 40), (0, 56), (-9, 40), (-15, 14)], deg, x, y), "steel"); p.poly(turn([(-15, 8), (15, 8), (14, 20), (-14, 20)], deg, x, y), "brass")
    for r, w in ((62, 9), (28, 8)): p.light(lambda d, q, r=r, w=w: d.ellipse(((256 - r) * S, (420 - r) * S, (256 + r) * S, (420 + r) * S), q[:3] + (0,), q, w * S), AMBER, 1)
    for a in range(4): t = a * math.pi / 2 + math.pi / 4; poly(p, turn([(56, -6), (88, -6), (88, 6), (56, 6)], math.degrees(t), 256, 420), AMBER, 1)
    return p


STRIKES = {"st_skylance": skylance, "st_titan": titan, "st_marching": marching, "st_judgement": judgement, "st_ironrain": ironrain, "st_widowbell": widowbell, "st_scatter": scatter, "st_talon": talon}


def main():
    from guns import WEAPONS
    argv = sys.argv[1:]; out = folder(argv, "--out", ROOT / "assets/nightwatch/icons_v2"); models = folder(argv, "--models"); D.OUT = out; out.mkdir(parents=True, exist_ok=True)
    if not {"--strikes", "--only-dds"} & set(argv):
        tex = load_sheets(models / "textures")
        for k in WEAPONS: gun(k, models, tex).save(k)
    if not {"--guns", "--only-dds"} & set(argv):
        for k, f in STRIKES.items(): f().save(k)
    keys = list(WEAPONS) + list(STRIKES); pics = {k: Image.open(out / f"{k}.png") for k in keys if (out / f"{k}.png").exists()}
    sheet = Image.new("RGBA", (7 * 270, 4 * 270 + 170), (30, 30, 34, 255))
    for i, im in enumerate(pics.values()):
        c, r = (i % 7, i // 7) if i < 14 else ((i - 14) % 7, 2 + (i - 14) // 7); sheet.alpha_composite(im.resize((260, 260), Image.LANCZOS), (c * 270 + 5, r * 270 + 5)); sheet.alpha_composite(im.resize((72, 72), Image.LANCZOS), (i % 11 * 84 + 10, 1090 + i // 11 * 80))
    sheet.save(out / "sheet.png")
    if "--dds" in argv:
        sys.path[:0] = [str(ROOT / "tools/daybreak")]; import weapons_common, weapon_mhw  # noqa: E401,F401
        i = argv.index("--dds"); to = Path(argv[i + 1]) if i + 1 < len(argv) and not argv[i + 1].startswith("--") else ROOT / "extracted/nightwatch/icons_v2/menu"; to.mkdir(parents=True, exist_ok=True)
        ids = json.loads(folder(argv, "--ids", ROOT / "data/guns_v2/nightwatch_ids.json").read_text(encoding="utf-8")); icon = {k: w["icon"] for k, w in ids["weapons"].items()} | ids["goods_icons"]
        for k, im in pics.items():
            for tag, px in (("hi", 1024), ("low", 512), ("atlas", 160)):
                q = im.resize((px, px), Image.LANCZOS); weapon_mhw.bc7_dds(q, to / f"mhw_icon_{icon[k]}_{tag}.dds", mips=tag != "atlas")
                if tag == "atlas": q.save(to / f"mhw_icon_{icon[k]}_atlas.png")
        print("dds ->", to)


if __name__ == "__main__":
    main()
