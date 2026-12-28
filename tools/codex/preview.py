"""Contact sheets of .pmdl files: tools/codex/preview.py <out.png> <id glob,...> [--yaw 25] [--cell 220] (numpy rasteriser)."""
import argparse
import fnmatch
from pathlib import Path
import struct

import numpy as np
from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[2] / "extracted/codex/models"


def read(path):
    d = Path(path).read_bytes()
    magic, ver, nv, ni, w, h = struct.unpack_from("<4s5I", d)
    assert magic == b"PMDL" and ver == 1 and len(d) == 48 + nv * 32 + ni * 2 + w * h * 4, path
    v = np.frombuffer(d, "<f4", nv * 8, 48).reshape(nv, 8)
    f = np.frombuffer(d, "<u2", ni, 48 + nv * 32).reshape(-1, 3).astype(int)
    return v, f, np.frombuffer(d, np.uint8, w * h * 4, 48 + nv * 32 + ni * 2).reshape(h, w, 4)


def draw(path, cell, yaw):
    """Seen from +Z, x to the right, turned by yaw degrees."""
    v, f, tex = read(path)
    a = np.radians(yaw); c, s = np.cos(a), np.sin(a)
    p = v[:, :3] @ np.array([[c, 0, -s], [0, 1, 0], [s, 0, c]])
    n = v[:, 3:6] @ np.array([[c, 0, -s], [0, 1, 0], [s, 0, c]])
    lo, hi = p.min(0), p.max(0)
    k = (cell - 12) / max(hi[0] - lo[0], hi[1] - lo[1], 1e-3)
    x = (p[:, 0] - (lo[0] + hi[0]) / 2) * k + cell / 2
    y = cell - 6 - (p[:, 1] - lo[1]) * k
    light = np.clip(.45 + .6 * (n @ np.array([.3, .55, .78])), .3, 1.15)
    img, zb = np.full((cell, cell, 3), 46, np.float32), np.full((cell, cell), -1e9)
    H, W = tex.shape[:2]
    for t in f:
        X, Y = x[t], y[t]
        x0, x1, y0, y1 = max(0, int(X.min())), min(cell - 1, int(X.max()) + 1), max(0, int(Y.min())), min(cell - 1, int(Y.max()) + 1)
        det = (Y[1] - Y[2]) * (X[0] - X[2]) + (X[2] - X[1]) * (Y[0] - Y[2])
        if abs(det) < 1e-6 or x1 < x0 or y1 < y0: continue
        gx, gy = np.meshgrid(np.arange(x0, x1 + 1) + .5, np.arange(y0, y1 + 1) + .5)
        a0 = ((Y[1] - Y[2]) * (gx - X[2]) + (X[2] - X[1]) * (gy - Y[2])) / det
        a1 = ((Y[2] - Y[0]) * (gx - X[2]) + (X[0] - X[2]) * (gy - Y[2])) / det
        a2 = 1 - a0 - a1
        z = a0 * p[t[0], 2] + a1 * p[t[1], 2] + a2 * p[t[2], 2]
        q = (a0 >= 0) & (a1 >= 0) & (a2 >= 0) & (z > zb[y0:y1 + 1, x0:x1 + 1])
        if not q.any(): continue
        bar = np.stack([a0[q], a1[q], a2[q]], 1)
        uv = bar @ v[t, 6:8]
        c4 = tex[np.clip((uv[:, 1] * H).astype(int), 0, H - 1), np.clip((uv[:, 0] * W).astype(int), 0, W - 1)]
        keep = c4[:, 3] > 110
        yy, xx = np.nonzero(q); yy, xx = yy[keep] + y0, xx[keep] + x0
        img[yy, xx] = c4[keep, :3] * (bar[keep] @ light[t])[:, None]
        zb[yy, xx] = z[q][keep]
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)), len(f), hi - lo


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out"); p.add_argument("ids"); p.add_argument("--yaw", type=float, default=25); p.add_argument("--cell", type=int, default=220)
    p.add_argument("--cols", type=int, default=8)
    a = p.parse_args()
    fs = [f for f in sorted(OUT.glob("*.pmdl")) if any(fnmatch.fnmatch(f.stem, x.replace(".", "_")) for x in a.ids.split(","))]
    from multiprocessing import Pool
    with Pool(8) as pool: cells = pool.starmap(draw, [(f, a.cell, a.yaw) for f in fs])
    rows = -(-len(fs) // a.cols)
    sheet = Image.new("RGB", (a.cols * a.cell, rows * (a.cell + 26))); d = ImageDraw.Draw(sheet)
    for i, (f, (im, n, size)) in enumerate(zip(fs, cells)):
        x, y = i % a.cols * a.cell, i // a.cols * (a.cell + 26)
        sheet.paste(im, (x, y)); d.text((x + 3, y + a.cell), f"{f.stem}\n{n} tris  {size[1]:.1f} m high", fill=(230, 230, 230), spacing=0)
    sheet.save(a.out); print(len(fs), "models ->", a.out)


if __name__ == "__main__":
    main()
