"""Nightwatch icons, drawn from scratch with PIL: assets/nightwatch/icons/<key>.png (512 px) + sheet.png to look at them.
    tools/.venv/Scripts/python.exe tools/nightwatch/data/draw_icons.py [--dds]
--dds also writes extracted/nightwatch/data/icons/menu/mhw_icon_<id>_{hi,low,atlas}.dds + _atlas.png, the names bowgun_icons.py reads."""
import json, math, sys
from pathlib import Path
from PIL import Image, ImageChops, ImageDraw, ImageFilter
ROOT = Path(__file__).resolve().parents[3]; OUT = ROOT/"assets/nightwatch/icons"
S = 2; N = 512*S                                       # drawn at 1024, saved at 512
IRON, EDGE, DARK = (62, 60, 64), (128, 124, 124), (27, 26, 30)
BRASS, SHINE, SHADE = (164, 122, 62), (232, 196, 120), (88, 60, 30)
AMBER, TEAL = (255, 176, 64), (120, 220, 210)


class Pic:
    def __init__(self, accent=AMBER):
        self.im = Image.new("RGBA", (N, N)); self.glow = Image.new("RGBA", (N, N)); self.accent = accent
    def shape(self, draw, top, bottom, edge=None, width=3):
        """a filled shape with a vertical shade, a soft bevel and a dark outline"""
        m = Image.new("L", (N, N)); draw(ImageDraw.Draw(m)); box = m.getbbox()
        if not box: return
        g = Image.linear_gradient("L").resize((N, max(1, box[3]-box[1]))); ramp = Image.new("L", (N, N)); ramp.paste(g, (0, box[1]))
        fill = Image.composite(Image.new("RGB", (N, N), bottom), Image.new("RGB", (N, N), top), ramp)
        blur = m.filter(ImageFilter.GaussianBlur(4*S)); off = 3*S
        lit = ImageChops.subtract(m, ImageChops.offset(blur, 0, off)); low = ImageChops.subtract(m, ImageChops.offset(blur, 0, -off))
        fill = Image.composite(Image.new("RGB", (N, N), edge or EDGE), fill, lit.point(lambda v: int(v*.8)))
        fill = Image.composite(Image.new("RGB", (N, N), (10, 9, 12)), fill, low.point(lambda v: int(v*.7)))
        rim = ImageChops.subtract(m.filter(ImageFilter.MaxFilter(width*S+1-(width*S) % 2)), m)
        self.im.paste((8, 7, 10, 255), (0, 0), rim); self.im.paste(fill.convert("RGBA"), (0, 0), m)
    def poly(self, pts, metal="iron"): self.shape(lambda d: d.polygon([(x*S, y*S) for x, y in pts], 255), *TONES[metal])
    def bar(self, x0, y0, x1, y1, r=6, metal="iron"): self.shape(lambda d: d.rounded_rectangle((x0*S, y0*S, x1*S, y1*S), r*S, 255), *TONES[metal])
    def disc(self, x, y, r, metal="brass", ry=None): self.shape(lambda d: d.ellipse(((x-r)*S, (y-(ry or r))*S, (x+r)*S, (y+(ry or r))*S), 255), *TONES[metal])
    def line(self, pts, w, metal="brass"):
        def f(d):
            q = [(x*S, y*S) for x, y in pts]; d.line(q, 255, int(w*S), joint="curve")
            for x, y in (q[0], q[-1]): d.ellipse((x-w*S/2, y-w*S/2, x+w*S/2, y+w*S/2), 255)
        self.shape(f, *TONES[metal])
    def light(self, f, colour=None, blur=0, alpha=255, halo=True):
        lay = Image.new("RGBA", (N, N)); f(ImageDraw.Draw(lay), (*(colour or self.accent), alpha))
        if blur: lay = lay.filter(ImageFilter.GaussianBlur(blur*S))
        self.im.alpha_composite(lay)
        if halo: self.glow.alpha_composite(lay)
    def glass(self, x, y, r, ry=None, colour=None):
        c, ry = colour or self.accent, ry or r
        self.disc(x, y, r+7, "brass", ry+7)
        for k, a, t in ((1, 255, .28), (.8, 200, .55), (.55, 190, .85), (.3, 220, 1.15)):
            col = tuple(min(255, int(v*t)) for v in c)
            self.light(lambda d, q: d.ellipse(((x-r*k)*S, (y-ry*k)*S, (x+r*k)*S, (y+ry*k)*S), q), col, 0 if k == 1 else 4, a, k < .6)
        self.light(lambda d, q: d.ellipse(((x-r*.55)*S, (y-ry*.68)*S, (x-r*.05)*S, (y-ry*.32)*S), q), (255, 246, 222), 3, 150, False)
    def moth(self, x, y, k, colour=None):
        """engraved moth: the guild's mark"""
        c = colour or SHINE
        for s in (-1, 1):
            up = [(x, y-4*k), (x+s*13*k, y-15*k), (x+s*27*k, y-13*k), (x+s*23*k, y-2*k), (x+s*9*k, y+3*k)]
            lo = [(x, y+1*k), (x+s*11*k, y+4*k), (x+s*17*k, y+11*k), (x+s*9*k, y+17*k), (x+s*2*k, y+9*k)]
            for w in (up, lo): self.light(lambda d, q, w=w: d.polygon([(a*S, b*S) for a, b in w], q), c, 0, 235, False)
            self.light(lambda d, q: d.ellipse(((x+s*18*k-3*k)*S, (y-9*k-3*k)*S, (x+s*18*k+3*k)*S, (y-9*k+3*k)*S), q), (40, 28, 16), 0, 255, False)
            self.light(lambda d, q: d.line(((x*S, (y-9*k)*S), ((x+s*7*k)*S, (y-20*k)*S)), q, max(1, int(1.6*k*S))), c, 0, 235, False)
        self.light(lambda d, q: d.ellipse(((x-2.8*k)*S, (y-10*k)*S, (x+2.8*k)*S, (y+13*k)*S), q), c, 0, 255, False)
    def turn(self, deg):
        self.im, self.glow = (i.rotate(deg, Image.BICUBIC, center=(N/2, N/2)) for i in (self.im, self.glow))
    def save(self, key):
        a = Image.new("RGBA", (N, N), (0, 0, 0, 0)); box = self.im.getbbox(); k = min(N*.9/(box[2]-box[0]), N*.9/(box[3]-box[1]))
        def fit(i):
            c = i.crop(box); c = c.resize((int(c.width*k), int(c.height*k)), Image.LANCZOS); o = Image.new("RGBA", (N, N)); o.paste(c, ((N-c.width)//2, (N-c.height)//2)); return o
        body, light = fit(self.im), fit(self.glow)
        back = Image.new("RGBA", (N, N), (15, 14, 18, 255)); y = Image.radial_gradient("L").resize((N, N)).point(lambda v: max(0, 150-v))
        back.paste(tuple(int(v*.30+12) for v in self.accent)+(255,), (0, 0), y.point(lambda v: int(v*1.1)))
        shadow = Image.new("RGBA", (N, N)); shadow.paste((0, 0, 0, 200), (0, 0), body.getchannel("A")); back.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(12*S)), (0, 0))
        halo = light.filter(ImageFilter.GaussianBlur(16*S)); back.alpha_composite(halo); back.alpha_composite(body)
        back = Image.composite(ImageChops.screen(back.convert("RGB"), halo.convert("RGB")), back.convert("RGB"), halo.getchannel("A").point(lambda v: v//2)).convert("RGBA")
        m = Image.new("L", (N, N)); ImageDraw.Draw(m).rounded_rectangle((10*S, 10*S, N-10*S, N-10*S), 40*S, 255); back.putalpha(m.filter(ImageFilter.GaussianBlur(7*S)))
        back = back.resize((512, 512), Image.LANCZOS); OUT.mkdir(parents=True, exist_ok=True); back.save(OUT/f"{key}.png"); return back


TONES = {"iron": ((84, 81, 86), DARK, EDGE), "brass": (BRASS, SHADE, SHINE), "wood": ((92, 58, 38), (38, 22, 16), (150, 104, 70)), "black": ((44, 42, 47), (16, 15, 18), (92, 90, 94))}


def cinderhail():
    p = Pic()
    p.poly([(40, 262), (128, 240), (142, 292), (62, 338), (40, 330)], "wood"); p.bar(36, 256, 50, 336, 4, "brass")      # stock with a butt plate
    p.bar(128, 226, 300, 296, 12); p.poly([(168, 290), (206, 290), (194, 364), (154, 364)], "wood")                      # body, grip
    p.bar(296, 236, 452, 262, 5); p.bar(300, 268, 414, 284, 5, "brass")                                                  # barrel, gas tube
    for x in range(316, 430, 24): p.disc(x, 249, 5, "black")
    p.poly([(446, 226), (482, 232), (482, 266), (446, 272)], "brass")
    p.glass(252, 326, 48); 
    for k in range(8):                                                                                                    # drum ribs over smoked glass
        a = k*math.pi/4+.2; p.line([(252+22*math.cos(a), 326+22*math.sin(a)), (252+50*math.cos(a), 326+50*math.sin(a))], 5)
    p.disc(252, 326, 12); p.moth(172, 262, 1.05); p.line([(206, 226), (214, 200), (290, 200), (300, 226)], 9, "brass")   # carry loop
    p.line([(204, 300), (214, 330)], 6); p.turn(24); return p


def gravebloom():
    p = Pic()
    p.poly([(36, 288), (150, 238), (168, 284), (74, 356), (44, 350)], "wood"); p.bar(140, 222, 280, 292, 16)
    p.bar(274, 226, 404, 252, 6); p.bar(274, 258, 404, 284, 6); p.bar(292, 286, 376, 312, 11, "wood")                    # two stacked tubes, pump
    for a in (-52, -27, 0, 27, 52):                                                                                      # five petals round the muzzle
        r = math.radians(a); c, s = math.cos(r), math.sin(r); q = [(0, -12), (34, -22), (72, 0), (34, 22), (0, 12)]
        p.poly([(398+x*c-y*s, 255+x*s+y*c) for x, y in q], "brass")
    p.glass(404, 255, 17); p.moth(208, 258, 1.25); p.line([(182, 292), (186, 326), (222, 326), (228, 292)], 7)
    for x in (172, 194, 216): p.bar(x, 200, x+15, 226, 4, "brass")                                                      # spare shells on the body
    p.turn(24); return p


def longvigil():
    p = Pic()
    p.poly([(24, 270), (122, 246), (150, 250), (150, 284), (86, 296), (30, 330)], "wood"); p.bar(140, 240, 268, 286, 9)
    p.bar(262, 250, 478, 266, 4); p.bar(262, 270, 372, 282, 4, "brass"); p.bar(470, 243, 494, 273, 4, "brass")
    for x in (302, 346, 390, 434): p.bar(x, 246, x+8, 270, 2, "brass")
    p.bar(166, 194, 300, 218, 9, "brass"); p.line([(190, 218), (190, 242)], 8, "iron"); p.line([(272, 218), (272, 242)], 8, "iron")  # sight tube
    p.glass(312, 206, 24, 30); p.disc(164, 206, 15, "iron", 19); p.moth(206, 264, .95)
    p.poly([(162, 284), (194, 284), (182, 344), (152, 340)], "wood"); p.line([(396, 270), (374, 338)], 7, "iron"); p.line([(400, 270), (424, 338)], 7, "iron")
    p.turn(24); return p


def kilnmouth():
    p = Pic()
    p.poly([(52, 282), (132, 246), (150, 296), (84, 348), (56, 342)], "wood")
    p.poly([(124, 218), (330, 196), (330, 330), (124, 308)]); p.bar(322, 180, 372, 346, 14, "brass")                     # flared barrel, kiln ring
    p.disc(390, 263, 34, "iron", 84); p.glass(394, 263, 22, 62)
    for y in (216, 247, 278, 309): p.line([(376, y), (412, y)], 7, "iron")                                              # furnace grate
    for x in (170, 226, 282): p.line([(x, 215-(x-170)*.1), (x, 311+(x-170)*.1)], 9, "brass")
    p.moth(198, 262, 1.0); p.poly([(170, 312), (210, 316), (200, 386), (160, 382)], "wood"); p.line([(254, 326), (254, 372)], 16, "wood")
    p.turn(20); return p


def beacon(p, x, y, k):
    """the beacon every call-in shares: a squat brass lamp with a teal pane"""
    p.poly([(x-34*k, y+40*k), (x+34*k, y+40*k), (x+46*k, y+58*k), (x-46*k, y+58*k)], "brass"); p.bar(x-28*k, y-26*k, x+28*k, y+42*k, 8*k)
    p.glass(x, y+8*k, 17*k, 23*k, TEAL); p.poly([(x-36*k, y-24*k), (x, y-54*k), (x+36*k, y-24*k)], "brass"); p.disc(x, y-58*k, 9*k)


def fallingstar():
    p = Pic(TEAL); sx, sy = 306, 164
    for w, a, l in ((58, 60, 1), (34, 110, .85), (14, 200, .7)):
        p.light(lambda d, q: d.polygon([((sx-w*.7)*S, (sy-w*.7)*S), ((sx+w*.7)*S, (sy+w*.7)*S), ((sx+190*l)*S, (sy-150*l)*S)], q), AMBER, 5, a)
    pts = [(sx+(74 if i % 2 == 0 else 24)*math.cos(i*math.pi/7-.4), sy+(74 if i % 2 == 0 else 24)*math.sin(i*math.pi/7-.4)) for i in range(14)]
    p.light(lambda d, q: d.polygon([(a*S, b*S) for a, b in pts], q), AMBER, 1); p.light(lambda d, q: d.ellipse(((sx-26)*S, (sy-26)*S, (sx+26)*S, (sy+26)*S), q), (255, 244, 214), 5)
    for r, w in ((190, 7), (140, 4)): p.light(lambda d, q: d.ellipse(((230-r)*S, (430-r*.27)*S, (230+r)*S, (430+r*.27)*S), q[:3]+(0,), q, w*S), TEAL, 1, 230)
    beacon(p, 230, 368, 1.15); return p


def ploughline():
    p = Pic(TEAL)
    p.poly([(120, 452), (170, 452), (452, 128), (436, 116)], "black")
    for i in range(7):                                                                                                    # furrow of bursts, growing towards the viewer
        t = i/6; x, y, r = 440-t*212, 118+t*220, 12+t*32
        for s in range(9):
            a = math.pi+s*math.pi/8; h = r*(1.75 if s % 2 else 1.15)
            p.light(lambda d, q: d.polygon([((x+r*.34*math.sin(a))*S, (y-r*.34*math.cos(a))*S), ((x-r*.34*math.sin(a))*S, (y+r*.34*math.cos(a))*S), ((x+h*math.cos(a))*S, (y+h*math.sin(a))*S)], q), AMBER, 1, 235)
        p.light(lambda d, q: d.ellipse(((x-r*.55)*S, (y-r*.5)*S, (x+r*.55)*S, (y+r*.3)*S), q), (255, 240, 200), 3)
    beacon(p, 132, 384, 1.15); return p


def lantern():
    p = Pic(TEAL)
    for a in (-38, 0, 38): p.line([(256, 330), (256+a*2.5, 466)], 13, "iron")                                            # tripod
    p.bar(247, 236, 265, 360, 5, "brass"); p.disc(256, 334, 17); p.bar(196, 110, 316, 232, 14)
    p.glass(256, 172, 44, 48, TEAL); p.poly([(180, 112), (256, 48), (332, 112)], "brass"); p.disc(256, 44, 13); p.bar(186, 228, 326, 246, 6, "brass")
    for x in (232, 280): p.line([(x, 124), (x, 222)], 6, "brass")
    for s in (-1, 1):                                                                                                     # embers it spits
        for i, y in enumerate((142, 178, 214)):
            x = 256+s*(98+i*16); p.light(lambda d, q: d.polygon([(x*S, (y-7)*S), ((x+s*62)*S, (y+(i-1)*12)*S), (x*S, (y+7)*S)], q), AMBER, 1, 240)
    p.moth(256, 288, 1.3); return p


def hearth():
    p = Pic(AMBER)
    for w, h, c, a in ((104, 230, (214, 92, 34), 235), (74, 180, AMBER, 245), (40, 118, (255, 236, 176), 250)):
        key = [(-1, 0), (-.96, .3), (-.62, .5), (-.5, .74), (-.12, 1), (.04, .78), (.3, .62), (.5, .72), (.66, .5), (.94, .3), (1, 0)]
        f = []                                                                                                            # rounded through the points
        for i in range(len(key)-1):
            q = [key[max(0, min(len(key)-1, i+j))] for j in (-1, 0, 1, 2)]
            for u in (n/10 for n in range(10)):
                f.append(tuple(.5*(2*q[1][k]+(q[2][k]-q[0][k])*u+(2*q[0][k]-5*q[1][k]+4*q[2][k]-q[3][k])*u*u+(3*q[1][k]-q[0][k]-3*q[2][k]+q[3][k])*u**3) for k in (0, 1)))
        f = [(256+w*x, 300-h*y) for x, y in f]+[(256+w, 300)]
        p.light(lambda d, q: d.polygon([(x*S, y*S) for x, y in f], q), c, 5, a)
    p.poly([(116, 288), (396, 288), (352, 396), (160, 396)]); p.bar(100, 274, 412, 304, 10, "brass")
    for x in (176, 336): p.line([(x, 392), (x+(-34 if x < 256 else 34), 462)], 15, "iron")
    for x in (166, 211, 301, 346): p.glass(x, 340, 9, 20, TEAL)
    p.moth(256, 342, 1.45); return p


DRAW = {"nw_cinderhail": cinderhail, "nw_gravebloom": gravebloom, "nw_longvigil": longvigil, "nw_kilnmouth": kilnmouth,
        "ci_fallingstar": fallingstar, "ci_ploughline": ploughline, "ci_lantern": lantern, "ci_hearth": hearth}


def main():
    pics = {k: f().save(k) for k, f in DRAW.items()}
    sheet = Image.new("RGBA", (4*320, 2*320+90), (30, 30, 34, 255))
    for i, im in enumerate(pics.values()):
        sheet.alpha_composite(im.resize((310, 310), Image.LANCZOS), (i % 4*320+5, i//4*320+5)); sheet.alpha_composite(im.resize((72, 72), Image.LANCZOS), (i*90+10, 650))
    sheet.save(OUT/"sheet.png")
    if "--dds" in sys.argv:
        sys.path[:0] = [str(ROOT/"tools/daybreak")]; import weapons_common, weapon_mhw  # noqa: E401,F401
        ids = json.loads((ROOT/"data/nightwatch_ids.json").read_text(encoding="utf-8")); icon = {k: w["icon"] for k, w in ids["weapons"].items()} | ids["goods_icons"]
        to = ROOT/"extracted/nightwatch/data/icons/menu"; to.mkdir(parents=True, exist_ok=True)
        for k, im in pics.items():
            for tag, px in (("hi", 1024), ("low", 512), ("atlas", 160)):
                q = im.resize((px, px), Image.LANCZOS); weapon_mhw.bc7_dds(q, to/f"mhw_icon_{icon[k]}_{tag}.dds", mips=tag != "atlas")
                if tag == "atlas": q.save(to/f"mhw_icon_{icon[k]}_atlas.png")
        print("dds ->", to)


if __name__ == "__main__":
    main()
