"""Offline textured render of an extracted Minecraft mob, posed by its *encoded* Havok clip (decoded again with
tools/convert/hk_spline.py): checks space conversion, UVs, bind pose and clip encoding without the game.

    tools/.venv/Scripts/python.exe tools/minecraft/mc_preview.py <key> <anim id> [frame ...] [--yaw 35]

Writes extracted/minecraft/<key>/preview_<anim>.png (one panel per frame, camera in front of the -Z facing model).
"""
import argparse
import json
import math
from pathlib import Path
import struct
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "convert"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ror2"))
from hk_spline import decode_clip  # noqa: E402
import ror2_unity as u  # noqa: E402
from mc_env import OUT  # noqa: E402


def load_dds(path):
    import texture2ddecoder
    raw = path.read_bytes()
    h, w = struct.unpack_from("<II", raw, 12)
    dxgi = struct.unpack_from("<I", raw, 128)[0]
    data = raw[148:]
    n = max(1, (w + 3) // 4) * max(1, (h + 3) // 4) * (8 if dxgi in (71, 72) else 16)
    dec = texture2ddecoder.decode_bc1 if dxgi in (71, 72) else texture2ddecoder.decode_bc7
    return np.asarray(Image.frombytes("RGBA", (w, h), dec(data[:n], w, h), "raw", "BGRA"))


def bone_worlds(bones, locals_):
    out = []
    for b, (t, q, s) in zip(bones, locals_):
        m = u.trs(t, q, s)
        out.append(out[b["parent"]] @ m if b["parent"] >= 0 else m)
    return out


def render(model, textures, skin, size=360, yaw=35.0, pitch=12.0, span=3.2, centre=1.0):
    """Z-buffered, flat-shaded, nearest-texel raster of every triangle (skin: per-bone 4x4 relative to bind)."""
    img = np.full((size, size, 3), (52, 60, 72), np.uint8)
    zbuf = np.full((size, size), np.inf)
    cy, sy, cp, sp = math.cos(math.radians(yaw)), math.sin(math.radians(yaw)), math.cos(math.radians(pitch)), math.sin(math.radians(pitch))
    view = np.array([[cy, 0, -sy], [0, 1, 0], [sy, 0, cy]]) @ np.eye(3)
    view = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]]) @ view
    light = np.array([0.4, 0.8, -0.45]) / np.linalg.norm([0.4, 0.8, -0.45])
    for me in model["meshes"]:
        tex = textures[me["material"]]
        P = np.array(me["positions"])
        N = np.array(me["normals"])
        B = np.array([b[0] for b in me["bone_indices"]])
        UV = np.array(me["uvs"])
        W = np.stack([skin[b] for b in B])
        Pw = np.einsum("nij,nj->ni", W[:, :3, :3], P) + W[:, :3, 3]
        Nw = np.einsum("nij,nj->ni", W[:, :3, :3], N)
        # camera looks along +Z at the model (model faces -Z); x right, y up
        V = (view @ (Pw - np.array([0, centre, 0])).T).T
        scale = size / span
        X = size / 2 - V[:, 0] * scale
        Y = size / 2 - V[:, 1] * scale
        Z = V[:, 2]
        for t in me["triangles"]:
            xs, ys = X[t], Y[t]
            x0, x1 = max(0, int(xs.min())), min(size - 1, int(xs.max()) + 1)
            y0, y1 = max(0, int(ys.min())), min(size - 1, int(ys.max()) + 1)
            if x1 < x0 or y1 < y0:
                continue
            gx, gy = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
            (ax, bx, cx), (ay, by, cy_) = xs, ys
            den = (by - cy_) * (ax - cx) + (cx - bx) * (ay - cy_)
            if abs(den) < 1e-9:
                continue
            l1 = ((by - cy_) * (gx - cx) + (cx - bx) * (gy - cy_)) / den
            l2 = ((cy_ - ay) * (gx - cx) + (ax - cx) * (gy - cy_)) / den
            l3 = 1 - l1 - l2
            inside = (l1 >= -1e-6) & (l2 >= -1e-6) & (l3 >= -1e-6)
            if not inside.any():
                continue
            z = l1 * Z[t[0]] + l2 * Z[t[1]] + l3 * Z[t[2]]
            uu = l1 * UV[t[0], 0] + l2 * UV[t[1], 0] + l3 * UV[t[2], 0]
            vv = l1 * UV[t[0], 1] + l2 * UV[t[1], 1] + l3 * UV[t[2], 1]
            tx = np.clip((uu * tex.shape[1]).astype(int), 0, tex.shape[1] - 1)
            ty = np.clip((vv * tex.shape[0]).astype(int), 0, tex.shape[0] - 1)
            texel = tex[ty, tx]
            n = Nw[t[0]] / max(np.linalg.norm(Nw[t[0]]), 1e-9)
            shade = 0.55 + 0.45 * max(0.0, float(np.dot(n, light)))
            ys_, xs_ = np.nonzero(inside & (texel[..., 3] > 25))
            for yy, xx in zip(ys_, xs_):
                py, px = y0 + yy, x0 + xx
                if z[yy, xx] < zbuf[py, px]:
                    zbuf[py, px] = z[yy, xx]
                    img[py, px] = (texel[yy, xx, :3] * shade).astype(np.uint8)
    return img


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("key")
    p.add_argument("anim", type=int)
    p.add_argument("frames", type=int, nargs="*")
    p.add_argument("--yaw", type=float, default=35.0)
    p.add_argument("--span", type=float, default=3.2, help="metres across a panel (big mobs)")
    p.add_argument("--centre", type=float, default=1.0, help="height the view centres on (m)")
    p.add_argument("--root", type=Path, default=OUT, help="extraction root (extracted/valheim for Valheim imports)")
    a = p.parse_args()
    d = a.root / a.key
    model = json.loads((d / "model.json").read_text())
    bones = json.loads((d / "skeleton.json").read_text())["bones"]
    clip = json.loads((d / "clips" / f"{a.anim}.json").read_text())
    textures = [load_dds(d / "textures" / f"{m['albedo']}.dds") for m in model["materials"]]
    bind = bone_worlds(bones, [(b["t"][:3], b["r"], b["s"][:3]) for b in bones])
    n = clip["spline"]["numFrames"]
    frames = a.frames or [0, n // 4, n // 2, 3 * n // 4, n - 1]
    panels = []
    for f in frames:
        dec = decode_clip(clip, min(f, n - 1))
        pose = bone_worlds(bones, [dec[i] for i in range(len(bones))])
        skin = [pw @ np.linalg.inv(bw) for pw, bw in zip(pose, bind)]
        panels.append(render(model, textures, skin, yaw=a.yaw, span=a.span, centre=a.centre))
    out = d / f"preview_{a.anim}.png"
    Image.fromarray(np.concatenate(panels, axis=1)).save(out)
    print(out)


if __name__ == "__main__":
    main()
