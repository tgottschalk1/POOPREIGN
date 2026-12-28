"""Software z-buffer preview (numpy): textured, normal mapped, lit by a warm key, a cool rim and the glow materials."""
import math

import numpy as np
from PIL import Image

from meshkit import rot


def sample(img, uv):
    h, w = img.shape[:2]
    return img[(np.floor(uv[:, 1] * h).astype(int)) % h, (np.floor(uv[:, 0] * w).astype(int)) % w]


def render(groups, tex, size=(1200, 640), yaw=-55, pitch=12, ss=2, zoom=1.0, cull=True, light=(-0.35, 0.75, 0.55), alpha=False):
    """groups: finish() output in the AUTHOR frame. Back faces are culled, so a flipped surface shows as a hole.
    Camera looks along -z of the turned scene; yaw 90 shows the right side with the muzzle to the right."""
    W, H = size[0] * ss, size[1] * ss
    M = rot("x", pitch) @ rot("y", yaw)
    P = {m: g["positions"] @ M.T for m, g in groups.items()}
    allp = np.concatenate(list(P.values()))
    lo, hi = allp.min(0), allp.max(0)
    k = min(W * 0.92 / (hi[0] - lo[0]), H * 0.9 / (hi[1] - lo[1])) * zoom
    c = (lo + hi) / 2
    zb = np.full((H, W), -1e9)
    yy = np.linspace(0, 1, H)[:, None, None]
    img = np.array([34, 37, 44.]) * (1 - yy) + np.array([62, 60, 60.]) * yy
    img = np.broadcast_to(img / 255, (H, W, 3)).copy() ** 2.2
    L = np.array(light, float); L /= np.linalg.norm(L)
    R = np.array([0.6, 0.25, -0.55]); R /= np.linalg.norm(R)
    F = np.array([0.5, -0.1, 0.8]); F /= np.linalg.norm(F)
    tx = {m: {r: (np.asarray(i, float) / 255 if i is not None else None) for r, i in tex[m].items()} for m in groups}
    culled = 0
    for m, g in groups.items():
        p = P[m]
        s = np.c_[(p[:, 0] - c[0]) * k + W / 2, H / 2 - (p[:, 1] - c[1]) * k, p[:, 2]]
        n, t = g["normals"] @ M.T, g["tangents"][:, :3] @ M.T
        hand = g["tangents"][:, 3]
        for tri in g["triangles"]:
            a, b, d = s[tri]
            area = (b[0] - a[0]) * (d[1] - a[1]) - (b[1] - a[1]) * (d[0] - a[0])
            if area >= 0 and cull or area == 0:    # y is down on screen: front faces have negative area
                culled += 1
                continue
            x0, x1 = max(0, int(min(a[0], b[0], d[0]))), min(W - 1, int(max(a[0], b[0], d[0])) + 1)
            y0, y1 = max(0, int(min(a[1], b[1], d[1]))), min(H - 1, int(max(a[1], b[1], d[1])) + 1)
            if x0 > x1 or y0 > y1:
                continue
            X, Y = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
            w1 = ((X - a[0]) * (d[1] - a[1]) - (Y - a[1]) * (d[0] - a[0])) / area
            w2 = ((b[0] - a[0]) * (Y - a[1]) - (b[1] - a[1]) * (X - a[0])) / area
            w0 = 1 - w1 - w2
            z = w0 * a[2] + w1 * b[2] + w2 * d[2]
            sub = zb[y0:y1 + 1, x0:x1 + 1]
            ok = (w0 >= 0) & (w1 >= 0) & (w2 >= 0) & (z > sub)
            if not ok.any():
                continue
            sub[ok] = z[ok]
            w = np.c_[w0[ok], w1[ok], w2[ok]]
            uv = w @ g["uvs"][tri]
            nn, tt = w @ n[tri], w @ t[tri]
            nn /= np.linalg.norm(nn, axis=1, keepdims=True)
            bb = np.cross(nn, tt) * hand[tri[0]]
            nm = sample(tx[m]["n"], uv) * 2 - 1
            nn = tt * nm[:, :1] + bb * nm[:, 1:2] + nn * nm[:, 2:3]
            nn /= np.maximum(np.linalg.norm(nn, axis=1, keepdims=True), 1e-9)
            alb = sample(tx[m]["a"], uv) ** 2.2
            met = sample(tx[m]["m"], uv)[:, None]
            view = np.array([0, 0, 1.0])
            col = np.zeros_like(alb)
            for d_, c_, pw in ((L, np.array([1, 0.88, 0.7]) * 3.4, 38), (R, np.array([0.5, 0.65, 1]) * 2.2, 24), (F, np.array([0.8, 0.85, 1]) * 0.9, 16)):
                h_ = d_ + view; h_ /= np.linalg.norm(h_)
                df = np.clip(nn @ d_, 0, 1)[:, None]
                sp = np.clip(nn @ h_, 0, 1)[:, None] ** pw
                col += c_ * (alb * df * (1 - met * 0.45) + sp * df * (0.05 * (1 - met) + alb * met * 2.6))
            refl = 0.35 + 0.65 * np.clip(nn[:, 1:2] * 0.5 + 0.5, 0, 1)
            col += alb * refl * np.array([0.30, 0.31, 0.36]) * (1 + met)
            if tx[m]["e"] is not None:
                col += sample(tx[m]["e"], uv) ** 2.2 * 1.1
            img[y0:y1 + 1, x0:x1 + 1][ok] = col
    img = img / (1 + img * 0.35)
    out = Image.fromarray((np.clip(img, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8))
    if alpha:  # without the backdrop
        out.putalpha(Image.fromarray(((zb > -1e8) * 255).astype(np.uint8)))
    return out.resize(size, Image.LANCZOS)


def sheet_of(images, cols=2):
    w, h = images[0].size
    out = Image.new("RGB", (w * cols, h * math.ceil(len(images) / cols)))
    for i, im in enumerate(images):
        out.paste(im, (i % cols * w, i // cols * h))
    return out
