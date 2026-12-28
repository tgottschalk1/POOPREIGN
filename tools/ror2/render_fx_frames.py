"""Render HkSim frame dumps of RoR2 effects with Hopoo's Cloud Remap shader
(decompiled from the owner's RoR2 install, docs/ROR2_SOURCE_RUNTIME_PLAN.md),
for offline comparison with RefLab captures.

    build/RelWithDebInfo/HkSim.exe extracted/ror2/<key>/effects/world.json --seconds 1 --hero 0 0 \
        --effect LemurianChargeFire --frames extracted/ror2/<key>/frames --frame-every 0.1
    tools/.venv/Scripts/python.exe tools/ror2/render_fx_frames.py <key> [--scale 120]

Side view (Unity X right, Y up), orthographic, dark RoR2-like backdrop.
Writes extracted/ror2/<key>/frames/*.png and a contact sheet.
"""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
W, H = 640, 480
BACKDROP = np.array([0.13, 0.15, 0.24], np.float32)


def load_tex(cache, base, world, tid):
    if tid not in cache:
        e = world["textures"].get(tid) if tid else None
        p = base / e["file"] if e and e.get("file") else None
        cache[tid] = np.asarray(Image.open(p).convert("RGBA"), np.float32) / 255 if p and p.exists() else None
    return cache[tid]


def sample(tex, u, v):
    """Bilinear, wrap. u/v arrays in texture space (v up as in Unity)."""
    h, w = tex.shape[:2]
    x = (u % 1.0) * w - 0.5
    y = ((1 - v) % 1.0) * h - 0.5
    x0 = np.floor(x).astype(int); y0 = np.floor(y).astype(int)
    fx = (x - x0)[..., None]; fy = (y - y0)[..., None]
    x0 %= w; y0 %= h; x1 = (x0 + 1) % w; y1 = (y0 + 1) % h
    a = tex[y0, x0] * (1 - fx) + tex[y0, x1] * fx
    b = tex[y1, x0] * (1 - fx) + tex[y1, x1] * fx
    return a * (1 - fy) + b * fy


def ramp(tex, x):
    h, w = tex.shape[:2]
    i = np.clip((np.clip(x, 0, 1) * (w - 1)).astype(int), 0, w - 1)
    return tex[h // 2, i]


def materials_by_path(world):
    objs = world["objects"]
    def path(oid):
        names = []
        o = objs.get(oid)
        while o:
            names.append(o["name"])
            o = objs.get(o["parent"]) if o.get("parent") else None
        return "/".join(reversed(names))
    out = {}
    for oid, o in objs.items():
        for c in o["components"]:
            if c.get("type") == "ParticleSystemRenderer" and c.get("materials") and c["materials"][0]:
                out[path(oid)] = world["materials"].get(c["materials"][0])
    return out


def shade(mat, cache, base, world, uv, vcol, t):
    """Cloud Remap fragment (USE_CLOUDS / VERTEXCOLOR / DISABLEREMAP aware). Returns rgb, a, additive."""
    f = mat.get("floats", {}); col = mat.get("colors", {}); tx = mat.get("textures", {})
    tint = np.array([col.get("_TintColor", {}).get(k, 1.0) if isinstance(col.get("_TintColor"), dict) else 1.0 for k in "rgba"], np.float32) \
        if isinstance(col.get("_TintColor"), dict) else np.array(col.get("_TintColor", [1, 1, 1, 1]), np.float32)
    def tex_uv(slot):
        e = tx.get(slot) or {}
        s = e.get("scale", [1, 1]); o = e.get("offset", [0, 0])
        return load_tex(cache, base, world, e.get("texture")), uv[:, 0] * s[0] + o[0], uv[:, 1] * s[1] + o[1]
    main, mu, mv = tex_uv("_MainTex")
    a = (sample(main, mu, mv)[:, 3] if main is not None else np.ones(len(uv), np.float32))
    a = a * tint[3] * vcol[:, 3]
    scroll = col.get("_CutoffScroll", {"r": 0, "g": 0, "b": 0, "a": 0})
    scroll = [scroll[k] for k in "rgba"] if isinstance(scroll, dict) else scroll
    if f.get("_CloudsOn", 0) >= .5:
        c1, u1, v1 = tex_uv("_Cloud1Tex")
        c2, u2, v2 = tex_uv("_Cloud2Tex")
        tt = t / 20.0  # Unity _Time.x
        if c1 is not None: a = a * sample(c1, u1 + tt * scroll[0], v1 + tt * scroll[1])[:, 3]
        if c2 is not None: a = a * sample(c2, u2 + tt * scroll[2], v2 + tt * scroll[3])[:, 3]
    x = ((a * 4) * f.get("_AlphaBoost", 1) + f.get("_AlphaBias", 0)) * f.get("_ExternalAlpha", 1) * f.get("_Fade", 1)
    remap = load_tex(cache, base, world, (tx.get("_RemapTex") or {}).get("texture"))
    if remap is not None and f.get("_DisableRemapOn", 0) < .5:
        c = ramp(remap, x) * tint
    else:
        c = np.concatenate([np.repeat(tint[None, :3], len(uv), 0), np.clip(x, 0, 1)[:, None] * tint[3]], 1)
    rgb = c[:, :3] * vcol[:, :3] * f.get("_Boost", 1)
    additive = f.get("_DstBlend", 10) == 1
    return rgb, np.clip(c[:, 3], 0, 1), additive


def raster(img, tri, uvs, cols, cb):
    """Fill one triangle; cb(uv, col) -> rgb, alpha, additive."""
    (x0, y0), (x1, y1), (x2, y2) = tri
    minx, maxx = int(max(0, np.floor(min(x0, x1, x2)))), int(min(W - 1, np.ceil(max(x0, x1, x2))))
    miny, maxy = int(max(0, np.floor(min(y0, y1, y2)))), int(min(H - 1, np.ceil(max(y0, y1, y2))))
    if minx > maxx or miny > maxy:
        return
    area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
    if abs(area) < 1e-6:
        return
    ys, xs = np.mgrid[miny:maxy + 1, minx:maxx + 1]
    px, py = xs.ravel() + .5, ys.ravel() + .5
    w0 = ((x1 - px) * (y2 - py) - (x2 - px) * (y1 - py)) / area
    w1 = ((x2 - px) * (y0 - py) - (x0 - px) * (y2 - py)) / area
    w2 = 1 - w0 - w1
    inside = (w0 >= 0) & (w1 >= 0) & (w2 >= 0)
    if not inside.any():
        return
    w = np.stack([w0[inside], w1[inside], w2[inside]], 1)
    uv = w @ uvs
    col = w @ cols
    rgb, a, additive = cb(uv, col)
    ix, iy = xs.ravel()[inside], ys.ravel()[inside]
    dst = img[iy, ix]
    img[iy, ix] = dst + rgb * a[:, None] if additive else dst * (1 - a[:, None]) + rgb * a[:, None]


def render(key, scale):
    base = ROOT / "extracted/ror2" / key / "effects"
    world = json.loads((base / "world.json").read_text(encoding="utf-8"))
    mats = materials_by_path(world)
    cache = {}
    frames_dir = ROOT / "extracted/ror2" / key / "frames"
    outs = []
    for fp in sorted(frames_dir.glob("frame_*.json")):
        fr = json.loads(fp.read_text(encoding="utf-8"))
        img = np.tile(BACKDROP, (H, W, 1)).astype(np.float32)
        cx, cy = fr["hero"]
        for m in fr["meshes"]:
            mat = mats.get(m.get("name", ""))
            if not mat or not m["pos"]:
                continue
            pos = np.array(m["pos"], np.float32)
            scr = np.stack([(pos[:, 0] - cx) * scale + W / 2, H * 0.62 - (pos[:, 1] - cy) * scale], 1)
            uvs = np.array(m["uv"], np.float32) if m["uv"] else np.zeros((len(pos), 2), np.float32)
            col = np.tile(np.array(m["color"], np.float32), (len(pos), 1))
            cb = lambda uv, c, mat=mat: shade(mat, cache, base, world, uv, c, fr["t"])
            idx = m["idx"]
            for i in range(0, len(idx) - 2, 3):
                a, b, c = idx[i], idx[i + 1], idx[i + 2]
                raster(img, [scr[a], scr[b], scr[c]], uvs[[a, b, c]], col[[a, b, c]], cb)
        out = fp.with_suffix(".png")
        Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8)).save(out)
        outs.append(out)
    if outs:
        thumbs = [Image.open(p).resize((W // 2, H // 2)) for p in outs[:12]]
        cols = 4
        sheet = Image.new("RGB", (cols * W // 2, ((len(thumbs) + cols - 1) // cols) * H // 2))
        for i, t in enumerate(thumbs):
            sheet.paste(t, ((i % cols) * W // 2, (i // cols) * H // 2))
        sheet.save(frames_dir / "sheet.png")
    print(f"{key}: {len(outs)} frames -> {frames_dir}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("key")
    ap.add_argument("--scale", type=float, default=120)
    a = ap.parse_args()
    render(a.key, a.scale)


if __name__ == "__main__":
    main()
