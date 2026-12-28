"""Offline check of the MHW readers (no game): pose a mod3 skeleton with one LMT motion frame, skin the mesh and
splat it front / side / top into a PNG. A wrong decode (bit order, matrix convention, bone remap) shows as a torn mesh.

    tools/.venv/Scripts/python.exe tools/mhw/mhw_preview.py <mod3> <lmt> <motion> <out.png> [--frames 0,30,60]
"""
import argparse
from pathlib import Path
import sys

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mhw_lmt  # noqa: E402
import mhw_mod3  # noqa: E402


def quat_rows(q):
    """Row-vector rotation matrix (v' = v @ R) of an (x, y, z, w) quaternion."""
    x, y, z, w = q / (np.linalg.norm(q) or 1)
    col = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                    [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                    [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    return col.T


def pose(skeleton, remap, motion, frame):
    tracks = {}
    for t in motion.tracks:
        tracks.setdefault(t.bone, {})[t.usage % 3] = t
    world = {}
    for b in skeleton:
        local = b.local.copy()
        tr = tracks.get(b.function, {})
        if 0 in tr:
            local[:3, :3] = quat_rows(mhw_lmt.sample(tr[0], frame))
        if 1 in tr:
            local[3, :3] = mhw_lmt.sample(tr[1], frame)[:3]
        world[b.index] = local if b.parent < 0 else local @ world[b.parent]
    root = np.eye(4)
    rt = tracks.get(-1, {})
    if 0 in rt:
        root[:3, :3] = quat_rows(mhw_lmt.sample(rt[0], frame))
    if 1 in rt:
        root[3, :3] = mhw_lmt.sample(rt[1], frame)[:3]
    return {i: w @ root for i, w in world.items()}


def skin(meshes, skeleton, world):
    skin_m = {b.index: b.inverse_bind @ world[b.index] for b in skeleton}
    out = []
    for m in meshes:
        p = np.c_[m.positions, np.ones(len(m.positions))]
        if m.weights.shape[1] == 0:
            out.append(m.positions)
            continue
        acc = np.zeros((len(p), 4))
        for k in range(m.weights.shape[1]):
            mats = np.stack([skin_m.get(int(i), np.eye(4)) for i in m.bone_ids[:, k]])
            acc += m.weights[:, k:k + 1] * np.einsum("ni,nij->nj", p, mats)
        out.append(acc[:, :3])
    return np.concatenate(out)


def draw(points, size=360):
    img = Image.new("RGB", (size * 3, size), (24, 24, 28))
    d = ImageDraw.Draw(img)
    lo, hi = points.min(0), points.max(0)
    span = float((hi - lo).max()) or 1
    for panel, (a, b) in enumerate(((0, 1), (2, 1), (0, 2))):  # front (x,y), side (z,y), top (x,z)
        u = (points[:, a] - lo[a]) / span * (size - 20) + 10 + panel * size
        v = size - 10 - (points[:, b] - lo[b]) / span * (size - 20) if b == 1 else (points[:, b] - lo[b]) / span * (size - 20) + 10
        for x, y in zip(u[::3], v[::3]):
            d.point((float(x), float(y)), fill=(220, 160, 90))
    return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mod3")
    ap.add_argument("lmt")
    ap.add_argument("motion", type=int)
    ap.add_argument("out")
    ap.add_argument("--frames", default="0")
    a = ap.parse_args()
    skeleton, remap, _, meshes = mhw_mod3.read(a.mod3)
    _, motions = mhw_lmt.read(a.lmt)
    motion = motions[a.motion]
    frames = [float(f) for f in a.frames.split(",")]
    rows = [draw(skin(meshes, skeleton, pose(skeleton, remap, motion, f))) for f in frames]
    sheet = Image.new("RGB", (rows[0].width, rows[0].height * len(rows)))
    for i, r in enumerate(rows):
        sheet.paste(r, (0, i * r.height))
    sheet.save(a.out)
    print(f"motion {a.motion}: {motion.frames} frames -> {a.out}")


if __name__ == "__main__":
    main()
