"""More building blocks for the firearms (guns.py), on top of meshkit: rounded slabs with holes, lofted stocks, swept grips and
magazines, rails, scopes, cartridges. Author frame as in meshkit: x right, y up, z forward, metres; outlines are (z, y)."""
import math

import numpy as np
from scipy.interpolate import PchipInterpolator

from meshkit import Mesh, TAU, _planar, box as _box, lathe, rot, tube


def box(size, mat="steel", bevel=0.002, edge="worn", **kw):
    return _box(size, mat, bevel, edge, **kw)


def bez(*c, n=12):
    c = np.array(c, float); t = np.linspace(0, 1, n)[:, None]
    if len(c) == 3:
        return (1 - t) ** 2 * c[0] + 2 * (1 - t) * t * c[1] + t ** 2 * c[2]
    return (1 - t) ** 3 * c[0] + 3 * (1 - t) ** 2 * t * c[1] + 3 * (1 - t) * t ** 2 * c[2] + t ** 3 * c[3]


def yz(p, x=0.0):
    p = np.array(p, float)
    return np.c_[np.full(len(p), x), p[:, 1], p[:, 0]]


def fillet(poly, r, k=4):
    """outline with rounded corners; r = one radius or one per corner"""
    p = np.array(poly, float); n = len(p); rr = np.broadcast_to(r, (n,)); out = []
    for i in range(n):
        a, b, c = p[i - 1], p[i], p[(i + 1) % n]
        u, v = a - b, c - b; lu, lv = np.linalg.norm(u), np.linalg.norm(v); u, v = u / lu, v / lv
        ang = math.acos(np.clip(u @ v, -1, 1))
        if rr[i] <= 0 or ang > 3.05:
            out.append(b[None]); continue
        t = min(rr[i] / math.tan(ang / 2), lu * 0.48, lv * 0.48)
        out.append(bez(b + u * t, b, b + v * t, n=k + 1))
    return np.concatenate(out)


def _area(p):
    q = np.roll(p, -1, 0)
    return 0.5 * (p[:, 0] * q[:, 1] - q[:, 0] * p[:, 1]).sum()


def inset(poly, d):
    """outline moved inward by d with the same number of points; corners rounder than d close up to one point"""
    p = np.array(poly, float); n = len(p); e0 = np.roll(p, -1, 0) - p; L = np.linalg.norm(e0, axis=1, keepdims=True); e = e0 / np.maximum(L, 1e-12)
    N = np.c_[-e[:, 1], e[:, 0]]; good = np.ones(n, bool)          # edge i runs from i to i + 1

    def meet(i, j):                                                # crossing of the moved edges i and j
        a, b = p[i] + N[i] * d, p[j] + N[j] * d; c = e[i][0] * e[j][1] - e[i][1] * e[j][0]
        if abs(c) < 0.02:
            return (p[(i + 1) % n] + N[i] * d + b) / 2
        t = ((b[0] - a[0]) * e[j][1] - (b[1] - a[1]) * e[j][0]) / c; return a + e[i] * t
    for _ in range(n):
        idx = np.flatnonzero(good); q = np.empty((n, 2))
        if len(idx) < 3:
            raise ValueError("bevel too wide for the outline")
        for a, b in zip(idx, np.roll(idx, -1)):
            x = meet(a, b); k = (a + 1) % n
            while True:
                q[k] = x
                if k == b: break
                k = (k + 1) % n
        back = ((np.roll(q, -1, 0) - q) * e).sum(1); bad = good & (back < -1e-9)
        if not bad.any():
            return q
        good[np.argmin(np.where(bad, back / np.maximum(L[:, 0], 1e-9), 0))] = False
    return q


def triangulate(outer, holes=()):
    """ear clipping with holes (joined by bridges). Returns points and index triples, counter-clockwise."""
    P = [np.array(outer, float)]; loop = list(range(len(outer)))
    holes = sorted((np.array(h, float) for h in holes), key=lambda h: -h[:, 0].max()); base = len(outer); hid = []
    for h in holes:
        P.append(h); hid.append(list(range(base, base + len(h)))); base += len(h)
    pts = np.concatenate(P)
    cross = lambda o, a, b: (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    def hits(a, b, c, d):
        return cross(a, b, c) * cross(a, b, d) < -1e-18 and cross(c, d, a) * cross(c, d, b) < -1e-18
    for k, h in enumerate(hid):
        pairs = sorted(((np.sum((pts[i] - pts[j]) ** 2), a, b) for a, i in enumerate(loop) for b, j in enumerate(h)))
        for _, a, b in pairs:
            A, B = pts[loop[a]], pts[h[b]]
            edges = list(zip(loop, loop[1:] + loop[:1])) + [e for g in hid[k:] for e in zip(g, g[1:] + g[:1])]
            # the bridge has to leave the loop corner into the inside
            p0, p1 = pts[loop[a - 1]], pts[loop[(a + 1) % len(loop)]]
            inside = (cross(p0, A, B) > 0 or cross(A, p1, B) > 0) if cross(p0, A, p1) < 0 else (cross(p0, A, B) > 0 and cross(A, p1, B) > 0)
            if inside and not any(hits(A, B, pts[i], pts[j]) for i, j in edges):
                loop = loop[:a + 1] + h[b:] + h[:b + 1] + loop[a:]
                break
    out, idx = [], [i for k, i in enumerate(loop) if np.abs(pts[i] - pts[loop[k - 1]]).max() > 1e-8]
    while len(idx) > 3:
        best = None; q = pts[idx]; n = len(idx)
        for k in range(n):
            a, b, c = q[k - 1], q[k], q[(k + 1) % n]
            cr = cross(a, b, c)
            if cr <= 1e-13:
                continue
            s1 = (b[0] - a[0]) * (q[:, 1] - a[1]) - (b[1] - a[1]) * (q[:, 0] - a[0])
            s2 = (c[0] - b[0]) * (q[:, 1] - b[1]) - (c[1] - b[1]) * (q[:, 0] - b[0])
            s3 = (a[0] - c[0]) * (q[:, 1] - c[1]) - (a[1] - c[1]) * (q[:, 0] - c[0])
            bad = (s1 >= -1e-12) & (s2 >= -1e-12) & (s3 >= -1e-12)
            for w in (a, b, c):
                bad &= np.abs(q - w).max(1) > 1e-9
            if bad.any():
                continue
            quality = cr / (((a - b) ** 2).sum() + ((b - c) ** 2).sum() + ((c - a) ** 2).sum())
            if best is None or quality > best[0]:
                best = (quality, k)
        if best is None:  # only flat rests are left
            flat = [k for k in range(n) if abs(cross(q[k - 1], q[k], q[(k + 1) % n])) <= 1e-13]
            if not flat:
                raise ValueError("outline crosses itself")
            idx = idx[:flat[0]] + idx[flat[0] + 1:]
            continue
        k = best[1]; out.append((idx[k - 1], idx[k], idx[(k + 1) % n])); idx = idx[:k] + idx[k + 1:]
    out.append(tuple(idx))
    return pts, out


BOXES = {"scroll": (0.0, 0.0, 1.0, 0.62)}  # the engraving art's part of its sheet (u0, v0, u1, v1), top edge at v0


def slab(poly, width, mat="steel", r=0.004, edge="worn", k=2, holes=(), face=None, uvs=4.0, warp=None, hole_mat=None, sides=(1, -1)):
    """outline in (z, y) extruded along x, rims rounded in k steps, optional through holes. face: material of the two flat sides
    ("scroll" maps the engraving over the bounding box). warp(points) bends the finished shape."""
    p = np.array(poly, float)
    if _area(p) < 0:
        p = p[::-1]
    hs = [h[::-1] if _area(np.array(h, float)) > 0 else np.array(h, float) for h in (np.array(h, float) for h in holes)]
    r = min(r, width * 0.48); h = width / 2
    # inset and x, from the flat side to the full outline
    st = [(r * (1 - math.sin(a)), h - r * (1 - math.cos(a))) for a in np.linspace(0, math.pi / 2, k + 1)] if r > 0 else [(0, h)]
    rows = st + [(d, -x) for d, x in reversed(st)]
    loops = [p] + hs
    pts, tri = triangulate(inset(p, r) if r > 0 else p, [inset(q, r) if r > 0 else q for q in hs])
    at = lambda q, x: np.c_[np.full(len(q), x), q[:, 1], q[:, 0]]
    T, B = at(pts, h), at(pts, -h); out = Mesh()
    cap_t = np.array([[T[a], T[c], T[b]] for a, b, c in tri]); cap_b = np.array([[B[a], B[b], B[c]] for a, b, c in tri])
    lit = {len(st) - 2, len(st)} if k < 3 else {k // 2, 2 * k - k // 2}       # only one narrow strip of a rim is rubbed bare
    rims, side = [], []
    for li, q in enumerate(loops):
        R = [at(inset(q, d) if d > 1e-9 else q, x) for d, x in rows]; n = len(q); j = np.roll(np.arange(n), -1)
        for s in range(len(R) - 1):
            a, b = R[s], R[s + 1]; quad = np.concatenate([np.stack([a, a[j], b[j]], 1), np.stack([a, b[j], b], 1)])
            (side if s == len(st) - 1 else rims).append((quad, li, s in lit))
    sgn = 1 if np.cross(cap_t[0][1] - cap_t[0][0], cap_t[0][2] - cap_t[0][0])[0] > 0 else -1
    fix = lambda t: t if sgn > 0 else t[:, ::-1]
    W = (lambda t: warp(t.reshape(-1, 3)).reshape(-1, 3, 3)) if warp else (lambda t: t)
    f = face or mat
    for cap, s in ((fix(cap_t), 1), (fix(cap_b), -1)):
        m = f if s in sides else mat
        if m in BOXES:
            u0, v0, u1, v1 = BOXES[m]; lo, hi = p.min(0), p.max(0); uv = (cap[:, :, [2, 1]] - lo) / (hi - lo)
            uv = np.stack([u0 + (uv[..., 0] if s > 0 else 1 - uv[..., 0]) * (u1 - u0), v1 - uv[..., 1] * (v1 - v0)], -1)
        else:
            uv = _planar(cap, uvs)
        out.tris(W(cap), uv, m, 0)
    # outward test of the outer wall decides the order of rims and sides
    t0 = side[0][0]; nn = np.cross(t0[:, 1] - t0[:, 0], t0[:, 2] - t0[:, 0]); e = np.roll(p, -1, 0) - p
    want = np.c_[np.zeros(len(p)), -e[:, 0], e[:, 1]]; flip = (nn[:len(p)] * want).sum() < 0
    for lst, e_ in ((side, None), (rims, edge)):
        for q, li, on in lst:
            m = e_ if e_ and on else mat
            q = q[:, ::-1] if flip else q
            out.tris(W(q), _planar(q, uvs), (hole_mat or mat) if li and hole_mat else m, 0)
    out.parts = 1
    return out


def ring_xy(hw, hh, shape, m):
    """closed curve; shape >= 2: superellipse exponent, shape < 1: rounded rectangle with that share of the smaller half as radius"""
    if shape >= 2:
        a = (np.arange(m) + 0.5) / m * TAU; c, s = np.cos(a), np.sin(a)
        return np.c_[hw * np.sign(c) * np.abs(c) ** (2 / shape), hh * np.sign(s) * np.abs(s) ** (2 / shape)]
    r = max(1e-5, shape * min(hw, hh)); q = m // 4; out = []
    for i, (sx, sy) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
        a = np.linspace(0, math.pi / 2, q) + i * math.pi / 2
        out.append(np.c_[sx * (hw - r) + r * np.cos(a), sy * (hh - r) + r * np.sin(a)])
    return np.concatenate(out)


def skin(rings, mat, uvs=4.0, cap0=0.003, cap1=0.003, mats=None, capmat=None):
    """closed body through rings (n, m, 3); caps get a rounded rim. mats(i / (n-1), j / m) -> material or None"""
    R = [np.array(r, float) for r in rings]

    def cap(r, prev, c):
        ce = r.mean(0); d = ce - prev.mean(0); d /= np.linalg.norm(d); out = []
        size = np.linalg.norm(r - ce, axis=1); c = min(c, size.min() * 0.7)
        for a in (30, 60, 90):
            a = math.radians(a); out.append(ce + (r - ce) * (1 - c * (1 - math.cos(a)) / size)[:, None] + d * c * math.sin(a))
        return out
    pre = cap(R[0], R[1], cap0)[::-1] if cap0 else []; post = cap(R[-1], R[-2], cap1) if cap1 else []
    n0 = len(pre); body = len(R); A = np.array(pre + R + post); n, m = A.shape[:2]
    ln = np.r_[0, np.cumsum(np.linalg.norm(np.diff(A, axis=0), axis=2).mean(1))] * uvs
    per = np.linalg.norm(np.roll(A[n // 2], -1, 0) - A[n // 2], axis=1); vv = np.r_[0, np.cumsum(per)] * uvs
    G = {}
    for i in range(n - 1):
        for j in range(m):
            k = (j + 1) % m; f = np.clip((i - n0) / max(1, body - 1), 0, 1); mm = (mats(f, j / m) if mats else None) or mat
            if capmat and (i < n0 or i >= n0 + body - 1): mm = capmat
            P, U = G.setdefault(mm, ([], []))
            P += [[A[i, j], A[i + 1, j], A[i + 1, k]], [A[i, j], A[i + 1, k], A[i, k]]]
            U += [[(ln[i], vv[j]), (ln[i + 1], vv[j]), (ln[i + 1], vv[j + 1])], [(ln[i], vv[j]), (ln[i + 1], vv[j + 1]), (ln[i], vv[j + 1])]]
    P, U = G.setdefault(capmat or mat, ([], []))
    for i, s in ((0, 1), (n - 1, -1)):
        c = A[i].mean(0)
        for j in range(m):
            t = [c, A[i, j], A[i, (j + 1) % m]]; P.append(t if s > 0 else t[::-1]); U.append([(q[2] * uvs, q[1] * uvs) for q in t[::s]])
    every = np.concatenate([np.array(p) for p, _ in G.values()]); c = every.mean((0, 1)); e = every - c
    flip = np.einsum("ij,ij->i", e[:, 0], np.cross(e[:, 1], e[:, 2])).sum() < 0
    out = Mesh()
    for mm, (P, U) in G.items():
        P, U = np.array(P), np.array(U) * FINE.get(mm, 1); out.tris(P[:, ::-1] if flip else P, U[:, ::-1] if flip else U, mm, 0)
    out.parts = 1
    return out


FINE = {"checker": 2.2, "stipple": 1.9}                              # these sheets are used at a smaller scale


def smooth(rows, n):
    """key rows -> n rows on a smooth curve through them"""
    k = np.array(rows, float); d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(k[:, :3], axis=0), axis=1) + 1e-6)]
    return PchipInterpolator(d, k, axis=0)(np.linspace(0, d[-1], n)) if len(k) > 2 else k[0] + (k[1] - k[0]) * np.linspace(0, 1, n)[:, None]


def loft(rows, mat="walnut", shape=2.6, n=18, m=28, x=0.0, **kw):
    """body along z from rows (z, y top, y bottom, half width[, half width at the bottom]): stocks, fore-ends"""
    k = np.array([list(r) + [r[3]] * (5 - len(r)) for r in rows], float); out = []
    for z, yt, yb, w, wb in smooth(k, n):
        q = ring_xy(1, 1, shape, m) if shape >= 2 else ring_xy(w, (yt - yb) / 2, shape, m) / [w, (yt - yb) / 2]
        f = (q[:, 1] + 1) / 2; out.append(np.c_[x + q[:, 0] * (wb + (w - wb) * f), (yt + yb) / 2 + q[:, 1] * (yt - yb) / 2, np.full(m, z)])
    return skin(out, mat, **kw)


def sweep(rows, mat="polymer", shape=2.6, n=14, m=24, x=0.0, up=False, **kw):
    """body along a path in the (z, y) plane from rows (z, y, half depth in the plane, half width in x): grips, magazines, guards"""
    s = smooth(rows, n); t = np.gradient(s[:, :2], axis=0); t /= np.linalg.norm(t, axis=1, keepdims=True); out = []
    for (z, y, d, w), (tz, ty) in zip(s, t):
        if up: tz, ty = 0.0, -1.0
        q = ring_xy(w, d, shape, m); out.append(np.c_[x + q[:, 0], y + q[:, 1] * tz, z - q[:, 1] * ty])
    return skin(out, mat, **kw)


def pin(r=0.004, h=0.0016, mat="worn", slot=True):
    m = lathe([(0, 0), (0, r), (h * 0.6, r), (h, r * 0.8), (h, 0)], 14, mat)
    if slot:
        m.add(box((r * 1.35, r * 0.24, 0.0005), "black", 0.0001, "black"), rot("z", 25), (0, 0, h))
    return m


def pins(out, places, x, r=0.004, mat="worn", slot=True):
    """pin heads on both sides at half width x"""
    for z, y in places:
        out.add(pin(r, mat=mat, slot=slot), rot("y", 90), (x - 0.0002, y, z)); out.add(pin(r, mat=mat, slot=slot), rot("y", -90), (-x + 0.0002, y, z))


def cyl(out, z0, z1, r, y, mat="steel", x=0.0, c=0.0015, seg=24, **kw):
    """plain round part along the barrel, rims broken"""
    c = min(c, r * 0.4, (z1 - z0) * 0.4)
    out.add(lathe([(z0, 0), (z0, r - c), (z0 + c, r), (z1 - c, r), (z1, r - c), (z1, 0)], seg, mat, mats={1: "worn", 3: "worn"} if mat == "steel" else None, **kw), None, (x, y, 0))


def barrel(out, prof, bore, y, mat="steel", x=0.0, seg=28, depth=0.05, crown=0.0016, end="worn", **kw):
    """profile [(z, r) ...] breech to muzzle with an open bore"""
    z, r = prof[-1]
    p = [(prof[0][0], 0)] + list(prof[:-1]) + [(z - crown, r), (z, r - crown), (z, bore + 0.0008), (z - 0.001, bore), (z - depth, bore), (z - depth, 0)]; k = len(prof)
    out.add(lathe(p, seg, mat, mats={k: end, k + 1: end, k + 2: "black", k + 3: "black", k + 4: "black"}, **kw), None, (x, y, 0))


def rail(out, z0, z1, y, mat="steel", w=0.021, pitch=0.010):
    """toothed accessory rail, y = its foot"""
    prof = np.array([(-w * 0.36, 0), (-w * 0.36, 0.003), (-w / 2, 0.0052), (-w / 2, 0.0064), (-w * 0.42, 0.0078), (w * 0.42, 0.0078), (w / 2, 0.0064), (w / 2, 0.0052), (w * 0.36, 0.003), (w * 0.36, 0)])
    base = np.array([(-w * 0.36, -0.002), (-w * 0.36, 0.004), (w * 0.36, 0.004), (w * 0.36, -0.002)])
    out.add(slab(base, z1 - z0, mat, 0.0006, None, 1), rot("y", -90), (0, y, (z0 + z1) / 2)); n = max(2, int((z1 - z0) / pitch))
    tooth = slab(prof[[1, 2, 3, 4, 5, 6, 7, 8]], pitch * 0.56, mat, 0, "worn", 1)
    for k in range(n):
        out.add(tooth, rot("y", -90), (0, y, z0 + (k + 0.5) * (z1 - z0) / n))


def guard(out, z0, z1, y0, drop, mat="steel", w=0.0095, t=0.0017, y1=None):
    """trigger guard strap from (z0, y0) down and up again to (z1, y1)"""
    y1 = y0 if y1 is None else y1; b = min(y0, y1) - drop
    p = fillet([(z0, y0), (z0 + 0.003, b), (z1 - 0.004, b), (z1, y1)], [0, 0.012, 0.016, 0], 5)
    out.add(sweep([(z, y, t, w / 2) for z, y in p], mat, 0.5, 20, 12, cap0=0.0004, cap1=0.0004))


def trigger(out, z, y, length=0.024, mat="worn", w=0.0055):
    p = bez((z - 0.003, y), (z + 0.007, y - length * 0.35), (z - 0.003, y - length * 0.75), (z + 0.004, y - length), n=9)
    out.add(sweep([(a, b, 0.0026 - 0.001 * i / 8, w / 2) for i, (a, b) in enumerate(p)], mat, 0.6, 10, 12, cap0=0.0005, cap1=0.0008))


def pistol_grip(out, mat="polymer", tex="stipple", top=0.052, length=0.105, tilt=17, d=0.0225, w=0.0155, hump=0.003):
    """hand grip through the origin, textured in the middle of both sides"""
    a = math.radians(tilt); L = np.array([-math.sin(a), -math.cos(a)])       # (z, y) down the grip
    s0 = top / math.cos(a); at = lambda s: L * s
    rows = []
    for s, dd, ww in ((-s0, d * 1.12, w * 0.92), (-s0 * 0.55, d * 0.93, w * 0.94), (0, d * 1.02, w * 1.06), (length * 0.32, d * 1.0, w * 1.02), (length - s0 * 0.98, d * 1.14, w * 1.04)):
        z, y = at(s); rows.append((z - (hump if abs(s) < s0 * 0.4 else 0) * 0.5, y, dd, ww))
    tx = (lambda f, j: tex if 0.26 < f < 0.93 and (abs((j % 0.5) - 0.0) < 0.13 or abs((j % 0.5) - 0.5) < 0.13) else None) if tex else None
    out.add(sweep(rows, mat, 2.7, 22, 32, mats=tx, cap1=0.004, cap0=0.001))
    return at(length - s0 * 0.98)


def magazine(out, z, y0, y1, depth, width, mat="steel", curve=0.0, lean=0.0, ribs=3, foot=0.006, footmat=None):
    """box magazine from the well (z, y0) down to y1; curve = how far its foot swings forward"""
    n = 13; t = np.linspace(0, 1, n); zz = z + lean * t + curve * t ** 2; yy = y0 + (y1 - y0) * t
    P = np.c_[zz, yy]
    out.add(sweep([(a, b, depth / 2, width / 2) for a, b in P], mat, 0.28, 16, 28, cap0=0.0006, cap1=0.001, mats=lambda f, j: "worn" if mat == "steel" and f > 0.97 else None))
    d = P[-1] - P[-2]; d /= np.linalg.norm(d); q = P[-1]
    out.add(sweep([(*(q - d * foot * 0.2), depth / 2 + 0.0022, width / 2 + 0.0018), (*(q + d * foot * 0.4), depth / 2 + 0.0026, width / 2 + 0.002), (*(q + d * foot), depth / 2 + 0.0022, width / 2 + 0.0018)], footmat or mat, 0.35, 4, 28, cap0=0.0008, cap1=0.0016))
    for k in range(ribs):                                       # pressed ribs run down both sides
        o = (k - (ribs - 1) / 2) * depth / (ribs + 0.6)
        g = np.gradient(P, axis=0); g /= np.linalg.norm(g, axis=1, keepdims=True); L = P + np.c_[-g[:, 1], g[:, 0]] * o
        for s in (-1, 1):
            out.add(tube(yz(L[2:-1], s * width / 2 * 0.985), 0.0017, 6, mat, squash=(1.5, 0.55) if True else None))


def round_(L=0.07, r=0.006, neck=0.0042, case="case", tip="bright", tl=0.3):
    """rifle cartridge along +z, middle at the origin"""
    h = L / 2; b = h - L * tl
    m = lathe([(-h, 0), (-h, r * 0.95), (-h + 0.0012, r), (-h + 0.0022, r * 0.86), (-h + 0.0034, r), (b - L * 0.12, r * 0.97), (b - L * 0.05, neck), (b, neck), (b, 0)], 12, case)
    return m.add(lathe([(b - 0.001, 0), (b - 0.001, neck * 0.94), (b + L * tl * 0.45, neck * 0.86), (h - 0.001, neck * 0.25), (h, 0)], 12, tip))


def shell(L=0.066, r=0.0102):
    """shotgun shell along +z: brass head at -z"""
    h = L / 2
    return lathe([(-h, 0), (-h, r * 1.08), (-h + 0.0016, r * 1.08), (-h + 0.0022, r), (-h + 0.017, r), (-h + 0.0172, r * 0.96), (h - 0.002, r * 0.96), (h, r * 0.82), (h - 0.0015, r * 0.5), (h - 0.0015, 0)], 14, "hull", mats={0: "case", 1: "case", 2: "case", 3: "case"})


def scope(out, z0, z1, y, r=0.0145, bell=0.026, eye=0.0205, mounts=(), foot=None, turret=None, x=0.0):
    """telescopic sight, eyepiece at z0"""
    L = z1 - z0
    p = [(z0, 0), (z0 + 0.004, eye * 0.78), (z0 + 0.001, eye * 0.84), (z0, eye * 0.95), (z0 + 0.003, eye), (z0 + 0.034, eye), (z0 + 0.037, eye * 0.93), (z0 + 0.052, eye * 0.93), (z0 + 0.066, r), (z1 - 0.10, r), (z1 - 0.062, bell * 0.94), (z1 - 0.058, bell),
         (z1 - 0.003, bell), (z1, bell * 0.96), (z1, bell * 0.86), (z1 - 0.012, bell * 0.82), (z1 - 0.012, 0)]
    out.add(lathe(p, 32, "matte", mats={0: "glass", 1: "black", 3: "worn", 12: "worn", 14: "black", 15: "glass"}), None, (x, y, 0))
    for a in range(18):                                         # knurled eyepiece ring
        out.add(box((0.0016, 0.0016, 0.012), "matte", 0.0004, None), rot("z", a * 20), (x + math.cos(math.radians(a * 20)) * eye, y + math.sin(math.radians(a * 20)) * eye, z0 + 0.017))
    t = turret if turret is not None else (z0 + z1) / 2 - 0.012
    cyl(out, t - 0.018, t + 0.018, r * 1.16, y, "matte", x)
    knob = lathe([(0, 0), (0, 0.0085), (0.007, 0.0085), (0.0075, 0.0105), (0.017, 0.0105), (0.0185, 0.009), (0.0185, 0)], 20, "matte", mats={4: "worn"}, shape=None)
    out.add(knob, rot("x", -90), (x, y + r * 0.9, t)); out.add(knob, rot("y", 90), (x + r * 0.9, y, t))
    for z in mounts:
        cyl(out, z - 0.009, z + 0.009, r + 0.0036, y, "matte", x, 0.001)
        for s in (-1, 1):
            out.add(box((0.007, 0.007, 0.017), "matte", 0.0012, "worn"), None, (x + s * (r + 0.0052), y, z)); out.add(pin(0.0022, 0.0012), rot("x", -90), (x + s * (r + 0.0055), y + 0.0034, z))
        h = y - r - foot
        out.add(box((0.022, h + 0.010, 0.017), "matte", 0.0015, "worn"), None, (x * 0.5, foot + h / 2 + 0.002, z))
        out.add(pin(0.0048, 0.004), rot("y", -90), (-0.010 + x * 0.5, foot + 0.004, z))


def bipod(out, z, y, length=0.20, open_=False, spread=24, back=True):
    """two legs on a yoke under the barrel; folded they lie along it"""
    out.add(box((0.030, 0.014, 0.022), "steel", 0.002, "worn"), None, (0, y, z)); cyl(out, z - 0.008, z + 0.008, 0.009, y + 0.006)
    for s in (-1, 1):
        leg = Mesh()
        leg.add(tube([(0, 0, 0), (0, 0, length * 0.62)], 0.0058, 12, "steel")); leg.add(tube([(0, 0, length * 0.55), (0, 0, length)], 0.0042, 10, "bright"))
        leg.add(lathe([(length * 0.60, 0), (length * 0.60, 0.0078), (length * 0.66, 0.0078), (length * 0.66, 0)], 14, "steel", mats={1: "worn"}))
        leg.add(lathe([(length - 0.012, 0), (length - 0.012, 0.0062), (length - 0.002, 0.0088), (length + 0.004, 0.0072), (length + 0.004, 0)], 12, "rubber"))
        m = rot("z", s * spread) @ rot("x", 78) if open_ else rot("y", 180 + s * -2.0) if back else rot("y", s * 2.0)
        out.add(leg, m, (s * 0.0165, y, z)); out.add(pin(0.0065, 0.003), rot("y", 90 * s), (s * 0.0205 if not open_ else s * 0.015, y, z))


def slots(out, places, x, w, h, mat="black", axis="x"):
    """dark flush slots on both sides (z, y): narrow pills on a flat side at half width x"""
    pill = slab(fillet([(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)], min(w, h) * 0.5, 4), 0.0012, mat, 0.0002, mat, 1)
    for z, y in places:
        for s in (-1, 1):
            out.add(pill, None, (s * x, y, z))


def post_sight(out, z, y, h=0.022, hood=True, mat="steel"):
    out.add(box((0.012, 0.008, 0.016), mat, 0.0015, "worn"), None, (0, y + 0.002, z)); out.add(box((0.0024, h, 0.005), mat, 0.0005, "worn", taper=(1, 1)), None, (0, y + h / 2, z))
    if hood:
        for s in (-1, 1):
            out.add(slab([(z - 0.007, y), (z + 0.007, y), (z + 0.004, y + h * 1.12), (z - 0.004, y + h * 1.12)], 0.0022, mat, 0.0007, "worn", 1), None, (s * 0.0072, 0, 0))


def rear_sight(out, z, y, h=0.020, mat="steel"):
    out.add(box((0.022, 0.007, 0.020), mat, 0.0015, "worn"), None, (0, y + 0.002, z))
    notch = np.array([(-0.0095, 0), (0.0095, 0), (0.0095, h), (0.0028, h), (0.0028, h * 0.62), (-0.0028, h * 0.62), (-0.0028, h), (-0.0095, h)])
    out.add(slab(notch, 0.004, mat, 0.0007, "worn", 1), rot("y", -90), (0, y, z))


def swivel(out, z, y, x=0.0):
    a = np.radians(np.linspace(200, 520, 14)); out.add(tube(np.c_[np.cos(a) * 0.0095 + x, np.sin(a) * 0.0085 + y - 0.008, np.full(14, z)], 0.0014, 6, "worn"))
