"""Minecraft swords as Nightreign weapon parts (docs/BLOCK_AND_VIKING_WEAPONS.md).

    tools/.venv/Scripts/python.exe tools/weapons/block/models.py [--preview] [--parts]

Reads the sprites from the owner's own Minecraft install (tools/minecraft/mc_env.py). The model is the sprite one pixel thick, like
ItemModelGenerator's; every opaque pixel is a block with a flat colour. Third-person size: the item is 0.85 blocks wide.
Author frame as in tools/nightwatch/models: x right, y up, z forward along the blade, right hand at the origin."""
import json, sys, zipfile
from pathlib import Path
import numpy as np
from PIL import Image
ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT/"tools/minecraft"), str(ROOT/"tools/nightwatch/models")]
from mc_env import ENV  # noqa: E402
from mc_items import sprite  # noqa: E402
OUT = ROOT/"extracted/block/models"
MODEL = {"mc_sword_wood": 9171, "mc_sword_stone": 9172, "mc_sword_copper": 9173, "mc_sword_iron": 9174, "mc_sword_gold": 9175,
         "mc_sword_diamond": 9176, "mc_sword_netherite": 9177}
SPRITE = {k: "item/" + {"wood": "wooden", "gold": "golden"}.get(k[9:], k[9:]) + "_sword" for k in MODEL}
PIXEL = 0.85/16                 # metres per texture pixel in the third-person hand
HAND = 3.0                      # pixels along the diagonal's x (and y) from the lower left corner to the middle of the grip
METAL = {"wood": 20, "stone": 25, "copper": 170, "iron": 190, "gold": 210, "diamond": 120, "netherite": 150}


def build(img):
    """{field: array} of one mesh; faces only between an opaque and a transparent pixel, normals flat"""
    a = np.array(img); on = a[..., 3] > 127; h, w = on.shape
    pos, nor, tan, uv, tri = [], [], [], [], []
    r = np.sqrt(.5)
    def world(px, py, t):       # sprite plane (px right, py up, pixels) -> blade along +z, edges up and down
        u, v = px-HAND, py-HAND
        return (t*PIXEL, (v-u)*r*PIXEL, (u+v)*r*PIXEL)
    def quad(c, n, x, y):
        base = len(pos); s = 0.35; n = np.array(n, float)
        cc = [(x+.5-s, y+.5-s), (x+.5+s, y+.5-s), (x+.5+s, y+.5+s), (x+.5-s, y+.5+s)]
        p = [np.array(world(*q)) for q in c]
        if np.dot(np.cross(p[1]-p[0], p[2]-p[0]), n) < 0: p, cc = p[::-1], cc[::-1]
        t = p[1]-p[0]; t /= np.linalg.norm(t)
        for q, (cx, cy) in zip(p, cc): pos.append(q); nor.append(n); tan.append((*t, 1.0)); uv.append((cx/w, cy/h))
        tri.extend([(base, base+1, base+2), (base, base+2, base+3)])
    for y in range(h):
        for x in range(w):
            if not on[y, x]: continue
            lo, hi = h-1-y, h-y
            for t, n in ((.5, (1, 0, 0)), (-.5, (-1, 0, 0))): quad([(x, lo, t), (x+1, lo, t), (x+1, hi, t), (x, hi, t)], n, x, y)
            for dx, dy, e in ((1, 0, [(x+1, lo), (x+1, hi)]), (-1, 0, [(x, lo), (x, hi)]), (0, -1, [(x, hi), (x+1, hi)]), (0, 1, [(x, lo), (x+1, lo)])):
                xx, yy = x+dx, y+dy
                if 0 <= xx < w and 0 <= yy < h and on[yy, xx]: continue
                n = np.array(world(HAND+dx, HAND-dy, 0)); n /= np.linalg.norm(n)
                quad([(*e[0], -.5), (*e[1], -.5), (*e[1], .5), (*e[0], .5)], n, x, y)
    return dict(positions=np.array(pos), normals=np.array(nor), tangents=np.array(tan), uvs=np.array(uv), triangles=np.array(tri))


def main():
    tex = {}; (OUT/"textures").mkdir(parents=True, exist_ok=True); groups = {}
    with zipfile.ZipFile(ENV.jar) as z:
        for key, name in SPRITE.items():
            img = sprite(z, name); g = build(img); mat = key; groups[key] = {mat: g}
            rgb = np.array(img); rgb[rgb[..., 3] < 128] = rgb[rgb[..., 3] >= 128].mean(0); rgb[..., 3] = 255
            big = Image.fromarray(rgb[..., :3]).resize((256, 256), Image.NEAREST)
            metal = METAL[key[9:]]
            roles = {"a": big, "n": NORMAL, "m": Image.new("L", (64, 64), metal), "e": None}
            for r, im in roles.items():
                if im is not None: im.save(OUT/"textures"/f"{mat}_{r}.png")
            tex[mat] = roles
            d = OUT/key; d.mkdir(exist_ok=True); np.savez_compressed(d/"mesh.npz", **{f"{mat}.{k}": v for k, v in g.items()})
            p = g["positions"]; tip = float(p[:, 2].max())
            pts = {"muzzle": (0, 0, tip), "butt": (0, 0, float(p[:, 2].min()))}
            (d/"points.json").write_text(json.dumps({"points": pts, "triangles": len(g["triangles"]), "vertices": len(p), "min": p.min(0).round(4).tolist(), "max": p.max(0).round(4).tolist()}))
            print(key, len(g["triangles"]), "triangles, blade to", round(tip, 3), "m, pommel", round(float(p[:, 2].min()), 3))
    if "--preview" in sys.argv:
        from preview import render, sheet_of
        sheet_of([render(groups[k], tex, (620, 260), yaw=-70, pitch=10) for k in groups]).save(OUT/"swords.png")
    if "--parts" in sys.argv:
        import convert; convert.OUT = OUT
        for k, i in MODEL.items(): convert.convert(k, i, False)


NORMAL = Image.new("RGB", (64, 64), (128, 128, 255))
SHIMMER = Image.new("RGB", (64, 64), (60, 24, 92))       # glow of the enchanted ones: a dark violet; a native material moves two layers of its mask over it


def shimmer(part):
    """the converted part with a glow texture -> the native weapon material whose glow moves (tools/NrTool/NrPartsShimmer.cs)"""
    import subprocess
    r = subprocess.run([str(ROOT/"tools/NrTool/bin/mc/NrTool.exe"), "parts-shimmer", str(part), str(part)], capture_output=True, text=True); print((r.stdout or r.stderr).strip()[-200:]); assert r.returncode == 0
if __name__ == "__main__": main()
