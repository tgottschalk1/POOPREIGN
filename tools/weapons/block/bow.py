"""Minecraft's bow and crossbow as Nightreign weapons that bend: the sprite one pixel thick, on the bones and animations of a native one.

    tools/.venv/Scripts/python.exe tools/weapons/block/bow.py [--preview] [--parts]
Weapon frames (measured on wp_a_1406 / wp_a_1501), hand at the origin:
  bow:      y along the bow (upper limb = -y), string at x = +0.172
  crossbow: shoots along -y, limbs along z (lower limb = +z), x = up / down; nocking point at y = -0.526"""
import json, subprocess, sys, zipfile
import numpy as np
from PIL import Image
import models as M
ROOT, OUT = M.ROOT, M.OUT
R2 = 2**.5


class Bow:
    key, sprite, number, native, thin = "mc_bow", "item/bow", 9181, "wp_a_1406", .3
    PIXEL, STRING_X, TIP = .053, .20, .446
    line = staticmethod(lambda x, y: x-y == 2)          # string pixels, y up
    @classmethod
    def world(c, px, py, t):
        return np.array((c.STRING_X+(px-py-2)/R2*c.PIXEL, -(px+py-16)/R2*c.PIXEL, t*c.PIXEL))
    @classmethod
    def bones(c, p, string):
        y = abs(p[1]); side = "Upper" if p[1] < 0 else "Lower"
        if string: w = min(1., y/c.TIP); return {"NockingPoint": 1-w, f"{side}String_3": w}
        w = float(np.clip((y-.16)/.08, 0, 1)); return {"Body": 1-w, f"{side}Limb": w}
    @staticmethod
    def drawn(b, p, bind): return p+np.array((.45, 0, 0)) if b == "NockingPoint" else turn(p, 1, 0, .1, -1 if b.startswith("Upper") else 1, 14) if b != "Body" else p


class Crossbow:
    key, sprite, number, native, thin = "mc_crossbow", "item/crossbow_standby", 9182, "wp_a_1501", .3
    PIXEL, BUTT, TIP = .050, .20, .27
    line = staticmethod(lambda x, y: x == y)
    @classmethod
    def world(c, px, py, t):
        return np.array((-.015+t*c.PIXEL, c.BUTT-((py-px)/R2+10.5)*c.PIXEL, (px+py-16)/R2*c.PIXEL))
    @classmethod
    def bones(c, p, string):
        z = abs(p[2]); side = "Lower" if p[2] > 0 else "Upper"
        if string: w = min(1., z/c.TIP); return {"NockingPoint": .6*(1-w), "Body": .4*(1-w), f"{side}Limb": w}      # our string sits nearer to the hook: a shorter pull
        w = float(np.clip((z-.09)/.07, 0, 1)); return {"Body": 1-w, f"{side}Limb": w}
    @staticmethod
    def drawn(b, p, bind): return p+np.array((0, .32, 0)) if b == "NockingPoint" else turn(p, 2, 1, .077, 1 if b.startswith("Lower") else -1, 12) if b != "Body" else p


def turn(p, along, back, pivot, sign, deg):
    """a limb bending back about its root (preview only)"""
    a = np.radians(deg); q = p.copy(); u, v = p[along]*sign-pivot, p[back]; q[along] = sign*(pivot+u*np.cos(a)-0*v); q[back] = v+u*np.sin(a); return q


def build(img, c):
    a = np.array(img); on = a[..., 3] > 127; h, w = on.shape
    string = on & (np.ptp(a[..., :3].astype(int), axis=2) < 12) & np.array([[bool(c.line(x, h-1-y)) for x in range(w)] for y in range(h)])
    g = {k: [] for k in ("positions", "normals", "tangents", "uvs", "triangles")}; skin = []; o = c.world(0, 0, 0)
    def quad(q, n, x, y):
        base = len(g["positions"]); q = [c.world(*v) for v in q]; n = n/np.linalg.norm(n); s = .35
        uv = [(x+.5-s, y+.5-s), (x+.5+s, y+.5-s), (x+.5+s, y+.5+s), (x+.5-s, y+.5+s)]
        if np.dot(np.cross(q[1]-q[0], q[2]-q[0]), n) < 0: q, uv = q[::-1], uv[::-1]
        t = (q[1]-q[0])/np.linalg.norm(q[1]-q[0])
        for v, (u, r) in zip(q, uv):
            b = {k: round(float(q_), 4) for k, q_ in c.bones(v, bool(string[y, x])).items() if q_ > 0}
            skin.append(dict(p=v.round(6).tolist(), b=list(b), w=list(b.values()))); g["positions"].append(v); g["normals"].append(n); g["tangents"].append((*t, 1.)); g["uvs"].append((u/w, r/h))
        g["triangles"] += [(base, base+1, base+2), (base, base+2, base+3)]
    for y in range(h):
        for x in range(w):
            if not on[y, x]: continue
            lo, hi = h-1-y, h-y; k = c.thin if string[y, x] else .5       # the string is thinner than the wood
            for t in (k, -k): quad([(x, lo, t), (x+1, lo, t), (x+1, hi, t), (x, hi, t)], c.world(0, 0, t)-o, x, y)
            for dx, dy, e in ((1, 0, [(x+1, lo), (x+1, hi)]), (-1, 0, [(x, lo), (x, hi)]), (0, -1, [(x, hi), (x+1, hi)]), (0, 1, [(x, lo), (x+1, lo)])):
                xx, yy = x+dx, y+dy
                if 0 <= xx < w and 0 <= yy < h and on[yy, xx] and string[yy, xx] == string[y, x]: continue
                quad([(*e[0], -k), (*e[1], -k), (*e[1], k), (*e[0], k)], c.world(dx, -dy, 0)-o, x, y)
    return {k: np.array(v) for k, v in g.items()}, skin, int(string.sum())


def to_author(v): return np.stack([v[..., 0], v[..., 2], -v[..., 1]], -1)       # the inverse of convert.to_part


def main():
    shots = []
    for c in (Bow, Crossbow):
        with zipfile.ZipFile(M.ENV.jar) as z: img = M.sprite(z, c.sprite)
        g, skin, n = build(img, c); key = c.key; print(key, len(g["triangles"]), "triangles,", n, "string pixels, extent", g["positions"].min(0).round(3), g["positions"].max(0).round(3))
        clash = {}
        for s in skin: clash.setdefault(tuple(s["p"]), set()).add(str((s["b"], s["w"])))
        assert all(len(v) == 1 for v in clash.values()), "one position with two weights: parts-skin works by position"
        d = OUT/key; d.mkdir(exist_ok=True); rgb = np.array(img); rgb[rgb[..., 3] < 128] = rgb[rgb[..., 3] >= 128].mean(0)
        tex = {"a": Image.fromarray(rgb[..., :3]).resize((256, 256), Image.NEAREST), "n": M.NORMAL, "m": Image.new("L", (64, 64), 20), "e": M.SHIMMER}
        for r, im in tex.items():
            if im is not None: im.save(OUT/"textures"/f"{key}_{r}.png")
        a = dict(g, positions=to_author(g["positions"]), normals=to_author(g["normals"]), tangents=np.c_[to_author(g["tangents"][:, :3]), g["tangents"][:, 3:]])
        np.savez_compressed(d/"mesh.npz", **{f"{key}.{k}": v for k, v in a.items()}); (d/"points.json").write_text(json.dumps({"points": {"muzzle": (0, 0, .5), "butt": (0, 0, -.5)}}))
        (d/"skin.json").write_text(json.dumps(skin))
        if "--preview" in sys.argv:
            from preview import render
            q = np.array([sum(w*c.drawn(b, p, None) for b, w in zip(s["b"], s["w"])) for p, s in zip(g["positions"], skin)]); T = {key: tex}
            flat = lambda m: dict(m, positions=m["positions"][:, [1, 2, 0]], normals=m["normals"][:, [1, 2, 0]]) if c is Crossbow else m
            for m, yaw, pitch in ((a, -90, 89), (dict(a, positions=to_author(q)), -90, 89), (a, -50, 30)): shots.append(render({key: flat(m)}, T, (620, 420), yaw=yaw, pitch=pitch))
        if "--parts" in sys.argv:
            import convert; convert.OUT = OUT; convert.convert(key, c.number, True)
            for s in ("", "_l"):
                f = OUT/f"wp_a_{c.number}{s}.partsbnd.dcx"
                r = subprocess.run([str(ROOT/"tools/NrTool/bin/next/NrTool.exe"), "parts-skin", str(f), str(next((ROOT/"extracted/block/donor").rglob(f"{c.native}{s}.partsbnd.dcx"))), str(d/"skin.json"), str(f)], capture_output=True, text=True)
                print((r.stdout or r.stderr).strip()[-300:]); assert r.returncode == 0; M.shimmer(f)
    if shots:
        from preview import sheet_of
        sheet_of(shots).save(OUT/"bow.png")


if __name__ == "__main__": main()
