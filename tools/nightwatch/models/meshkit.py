"""Small procedural mesh kit for the Nightwatch models (numpy only).

Author frame: x right, y up, z forward (muzzle), metres, grip at the origin. A Mesh is a triangle soup with one material
name and one UV per corner; finish() welds it, makes angle-weighted smooth normals (sharp edges stay sharp) and tangents.
"""
import math

import numpy as np

TAU = 2 * math.pi


def rot(axis, deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return np.array({"x": [[1, 0, 0], [0, c, -s], [0, s, c]], "y": [[c, 0, s], [0, 1, 0], [-s, 0, c]],
                     "z": [[c, -s, 0], [s, c, 0], [0, 0, 1]]}[axis], float)


class Mesh:
    def __init__(self):
        self.p, self.uv, self.mat, self.part = [], [], [], []
        self.parts = 0

    def tris(self, p, uv, mat, part=None):
        """p (n,3,3), uv (n,3,2)"""
        p, uv = np.asarray(p, float).reshape(-1, 3, 3), np.asarray(uv, float).reshape(-1, 3, 2)
        area = np.linalg.norm(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), axis=1)
        ok = area > 1e-10
        if part is None:
            part = self.parts
            self.parts += 1
        self.p.append(p[ok]); self.uv.append(uv[ok])
        self.mat += [mat] * int(ok.sum()); self.part.append(np.full(int(ok.sum()), part))

    def add(self, other, m=None, t=(0, 0, 0)):
        """other mesh, turned by m and moved by t; mirrored transforms keep the winding outward"""
        m = np.eye(3) if m is None else np.asarray(m, float)
        for p, uv, part in zip(other.p, other.uv, other.part):
            q = p @ m.T + np.asarray(t, float)
            if np.linalg.det(m) < 0:
                q, uv = q[:, ::-1], uv[:, ::-1]
            self.p.append(q); self.uv.append(uv.copy()); self.part.append(part + self.parts)
        self.mat += other.mat
        self.parts += other.parts
        return self

    def arrays(self):
        return np.concatenate(self.p), np.concatenate(self.uv), np.array(self.mat), np.concatenate(self.part)

    def count(self):
        return sum(len(x) for x in self.p)


def _planar(p, scale):
    """box-projected UVs, chosen per triangle"""
    n = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    ax = np.abs(n).argmax(1)
    uv = np.empty(p.shape[:2] + (2,))
    for a, (u, v) in enumerate(((2, 1), (2, 0), (0, 1))):
        s = ax == a
        uv[s] = p[s][:, :, [u, v]] * scale
    return uv


def orient(p, centre=None):
    """turn a closed soup outward (signed volume)"""
    v = np.einsum("ij,ij->i", p[:, 0], np.cross(p[:, 1], p[:, 2])).sum()
    return p if v > 0 else p[:, ::-1]


def box(size, mat="iron", bevel=0.004, edge="edge", uvs=4.0, taper=(1, 1)):
    """chamfered box around the origin; taper = x / y factor of the +z end"""
    h = np.array(size, float) / 2
    b = min(bevel, h.min() * 0.6)
    out = Mesh()

    def pt(s, keep):  # corner s, on the face(s) `keep` pulled full, the others pulled in by the bevel
        q = np.array([s[i] * (h[i] if i == keep else h[i] - b) for i in range(3)])
        if s[2] > 0:
            q[:2] *= taper
        return q
    S = [-1, 1]
    main, bev = [], []
    for a in range(3):
        u, v = [i for i in range(3) if i != a]
        for s in S:
            c = []
            for su, sv in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                k = [0, 0, 0]; k[a] = s; k[u] = su; k[v] = sv
                c.append(pt(k, a))
            main += [[c[0], c[1], c[2]], [c[0], c[2], c[3]]]
        for su in S:
            for sv in S:
                k0 = [0, 0, 0]; k0[u] = su; k0[v] = sv
                k0[a] = -1; k1 = list(k0); k1[a] = 1
                q = [pt(k0, u), pt(k1, u), pt(k1, v), pt(k0, v)]
                bev += [[q[0], q[1], q[2]], [q[0], q[2], q[3]]]
    for x in S:
        for y in S:
            for z in S:
                bev.append([pt((x, y, z), i) for i in range(3)])

    def out_facing(t):
        t = np.array(t)
        n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        flip = (n * t.mean(1)).sum(1) < 0
        t[flip] = t[flip][:, ::-1]
        return t
    main, bev = out_facing(main), out_facing(bev)
    out.tris(main, _planar(main, uvs), mat, 0)
    out.tris(bev, _planar(bev, uvs), edge or mat, 0)
    out.parts = 1
    return out


def lathe(profile, seg=32, mat="iron", around=None, vscale=4.0, mats=None, squash=(1, 1), start=0.0, uv01=False, shape=None):
    """Closed profile of (z, r) turned about +z. mats: {segment index: material}. around: texture repeats around.
    shape(angle) -> radius factor (fluted / polygonal bodies)."""
    prof = np.array(profile, float)
    out = Mesh()
    ang = start + np.arange(seg + 1) / seg * TAU
    k = np.ones(seg + 1) if shape is None else np.array([shape(a) for a in ang])
    cs = np.c_[np.cos(ang) * squash[0] * k, np.sin(ang) * squash[1] * k]
    length = np.r_[0, np.cumsum(np.linalg.norm(np.diff(prof, axis=0), axis=1))]
    rep = around if around is not None else max(1, round(prof[:, 1].max() * TAU * vscale))
    groups = {}
    for i in range(len(prof) - 1):
        (z0, r0), (z1, r1) = prof[i], prof[i + 1]
        a = np.c_[cs * r0, np.full(seg + 1, z0)]
        b = np.c_[cs * r1, np.full(seg + 1, z1)]
        v0, v1 = (length[i] / length[-1], length[i + 1] / length[-1]) if uv01 else (length[i] * vscale, length[i + 1] * vscale)
        m = (mats or {}).get(i, mat)
        if m in BANDS:  # one band of the engraving sheet
            v0, v1 = BANDS[m]
        u = np.arange(seg + 1) / seg * rep
        P, U = groups.setdefault(m.split(":")[0], ([], []))
        for j in range(seg):
            P += [[a[j], a[j + 1], b[j + 1]], [a[j], b[j + 1], b[j]]]
            U += [[(u[j], v0), (u[j + 1], v0), (u[j + 1], v1)], [(u[j], v0), (u[j + 1], v1), (u[j], v1)]]
    for m, (P, U) in groups.items():
        out.tris(P, U, m, 0)
    out.parts = 1
    return out


BANDS = {"engrave:feather": (0.52, 0.73), "engrave:rays": (0.77, 0.98), "scroll:band": (0.65, 0.97)}


def ear_clip(poly):
    idx, out = list(range(len(poly))), []
    area = sum(poly[i - 1][0] * poly[i][1] - poly[i][0] * poly[i - 1][1] for i in idx)
    if area < 0:
        idx.reverse()

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    guard = 0
    while len(idx) > 3 and guard < 10000:
        guard += 1
        best = None
        for k in range(len(idx)):
            i, j, l = idx[k - 1], idx[k], idx[(k + 1) % len(idx)]
            a, b, c = poly[i], poly[j], poly[l]
            cr = cross(a, b, c)
            if cr <= 1e-14:
                continue
            if any(cross(a, b, poly[q]) >= -1e-14 and cross(b, c, poly[q]) >= -1e-14 and cross(c, a, poly[q]) >= -1e-14
                   for q in idx if q not in (i, j, l)):
                continue
            la, lb, lc = (np.linalg.norm(np.subtract(p, q)) for p, q in ((a, b), (b, c), (c, a)))
            quality = cr / (la * la + lb * lb + lc * lc)
            if best is None or quality > best[0]:
                best = (quality, k, (i, j, l))
        if best is None:
            break
        out.append(best[2])
        idx.pop(best[1])
    out.append(tuple(idx))
    return out


def inset(poly, d):
    """polygon (counter-clockwise) moved inward by d"""
    p = np.array(poly, float)
    e = np.roll(p, -1, 0) - p
    e /= np.maximum(np.linalg.norm(e, axis=1, keepdims=True), 1e-12)
    n = np.c_[-e[:, 1], e[:, 0]]
    n0 = np.roll(n, 1, 0)
    m = n + n0
    m /= np.maximum(np.linalg.norm(m, axis=1, keepdims=True), 1e-9)
    k = np.clip((m * n).sum(1), 0.35, 1)
    return p + m * (d / k)[:, None]


def plate(poly, width, mat="iron", bevel=0.004, edge="edge", uvs=4.0, face=None, curve=None):
    """2D outline in (z, y), extruded along x by width with chamfered rims. face: material of both sides ("engrave" maps
    the moth plate over the outline's bounding box)."""
    p = np.array(poly, float)
    if sum(p[i - 1][0] * p[i][1] - p[i][0] * p[i - 1][1] for i in range(len(p))) < 0:
        p = p[::-1]
    b = min(bevel, width * 0.45)
    q = inset(p, b)
    h = width / 2
    tri = ear_clip(q)
    out = Mesh()

    def at(pts, x):
        return np.c_[np.full(len(pts), x), pts[:, 1], pts[:, 0]]
    top, topr, botr, bot = at(q, h), at(p, h - b), at(p, -h + b), at(q, -h)
    n = len(p)
    cap = [[top[i], top[k], top[j]] for i, j, k in tri] + [[bot[i], bot[j], bot[k]] for i, j, k in tri]
    side, rim = [], []
    for i in range(n):
        j = (i + 1) % n
        for lst, A, B in ((rim, top, topr), (side, topr, botr), (rim, botr, bot)):
            lst += [[A[i], A[j], B[j]], [A[i], B[j], B[i]]]
    cap, side, rim = np.array(cap), np.array(side), np.array(rim)
    every = np.concatenate([cap, side, rim])
    if np.einsum("ij,ij->i", every[:, 0], np.cross(every[:, 1], every[:, 2])).sum() < 0:
        cap, side, rim = cap[:, ::-1], side[:, ::-1], rim[:, ::-1]
    f = face or mat
    if f == "engrave":
        lo, hi = p.min(0), p.max(0)
        uv = (cap[:, :, [2, 1]] - lo) / (hi - lo)
        uv[..., 1] = 0.49 - uv[..., 1] * 0.48
    else:
        uv = _planar(cap, uvs)
    out.tris(cap, uv, f, 0)
    out.tris(side, _planar(side, uvs), mat, 0)
    out.tris(rim, _planar(rim, uvs), edge or mat, 0)
    out.parts = 1
    return out


def frames(path, closed=False, up=(0, 1, 0)):
    path = np.array(path, float)
    t = (np.roll(path, -1, 0) - np.roll(path, 1, 0)) if closed else np.gradient(path, axis=0)
    t /= np.linalg.norm(t, axis=1, keepdims=True)
    n = np.array(up, float)
    if abs(n @ t[0]) > 0.9:
        n = np.array([1.0, 0, 0])
    N = []
    for d in t:
        n = n - d * (n @ d)
        n /= np.linalg.norm(n)
        N.append(n)
    N = np.array(N)
    return path, t, N, np.cross(t, N)


def tube(path, radius, seg=10, mat="iron", closed=False, vscale=4.0, squash=(1, 1), caps=True):
    """round tube along a path; radius is a number or one per point"""
    path, t, N, B = frames(path, closed)
    n = len(path)
    r = np.broadcast_to(np.asarray(radius, float), (n,))
    a = np.arange(seg + 1) / seg * TAU
    ring = path[:, None] + r[:, None, None] * (np.cos(a)[None, :, None] * N[:, None] * squash[0] + np.sin(a)[None, :, None] * B[:, None] * squash[1])
    ln = np.r_[0, np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))] * vscale
    rep = max(1, round(r.max() * TAU * vscale))
    P, U = [], []
    for i in range(n if closed else n - 1):
        k = (i + 1) % n
        v0, v1 = ln[i], ln[k] if k else ln[-1] + np.linalg.norm(path[0] - path[-1]) * vscale
        for j in range(seg):
            u0, u1 = j / seg * rep, (j + 1) / seg * rep
            P += [[ring[i, j], ring[i, j + 1], ring[k, j + 1]], [ring[i, j], ring[k, j + 1], ring[k, j]]]
            U += [[(u0, v0), (u1, v0), (u1, v1)], [(u0, v0), (u1, v1), (u0, v1)]]
    if caps and not closed:
        for i, s in ((0, -1), (n - 1, 1)):
            for j in range(seg):
                tri = [path[i], ring[i, j], ring[i, j + 1]]
                P.append(tri if s > 0 else tri[::-1])
                U.append([(0, 0), (0.02, 0), (0, 0.02)])
    out = Mesh()
    out.tris(P, U, mat, 0)
    out.parts = 1
    return out


def torus(R, r, seg=32, side=10, mat="brass", arc=None):
    a = np.linspace(0, TAU, seg, endpoint=False) if arc is None else np.linspace(math.radians(arc[0]), math.radians(arc[1]), seg)
    return tube(np.c_[np.cos(a) * R, np.sin(a) * R, np.zeros(len(a))], r, side, mat, closed=arc is None)


def sheet(grid, thick, mat="iron", edge="edge", uvs=4.0, inner=None):
    """thick shell over an (n, m, 3) point grid (petals, wings, canopies)"""
    g = np.array(grid, float)
    du, dv = np.gradient(g, axis=0), np.gradient(g, axis=1)
    n = np.cross(du, dv)
    n /= np.maximum(np.linalg.norm(n, axis=2, keepdims=True), 1e-12)
    a, b = g + n * thick / 2, g - n * thick / 2
    N, M = g.shape[:2]
    lu = np.r_[0, np.cumsum(np.linalg.norm(np.diff(g[:, M // 2], axis=0), axis=1))] * uvs
    lv = np.r_[0, np.cumsum(np.linalg.norm(np.diff(g[N // 2], axis=0), axis=1))] * uvs
    A, B, UA, E = [], [], [], []
    for i in range(N - 1):
        for j in range(M - 1):
            q, w = (i, j), (i + 1, j)
            e, r = (i + 1, j + 1), (i, j + 1)
            for tri in ((q, w, e), (q, e, r)):
                A.append([a[k] for k in tri]); B.append([b[k] for k in tri[::-1]])
                UA.append([(lu[k[0]], lv[k[1]]) for k in tri])
    border = [(i, 0) for i in range(N)] + [(N - 1, j) for j in range(1, M)] + [(i, M - 1) for i in range(N - 2, -1, -1)] + [(0, j) for j in range(M - 2, 0, -1)]
    for k0, k1 in zip(border, border[1:] + border[:1]):
        E += [[a[k0], b[k0], b[k1]], [a[k0], b[k1], a[k1]]]
    out = Mesh()
    out.tris(A, UA, mat, 0)
    out.tris(B, [u[::-1] for u in UA], inner or mat, 0)
    E = np.array(E)
    out.tris(E, _planar(E, uvs), edge, 0)
    out.parts = 1
    return out


def finish(mesh, crease=52):
    """soup -> {material: positions, normals, tangents, uvs, triangles}"""
    p, uv, mat, part = mesh.arrays()
    fn = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    area = np.linalg.norm(fn, axis=1, keepdims=True)
    un = fn / np.maximum(area, 1e-15)
    key = np.c_[np.repeat(part, 3), np.round(p.reshape(-1, 3) * 1e5).astype(np.int64)]
    _, weld = np.unique(key, axis=0, return_inverse=True)
    weld = weld.ravel()
    order = np.argsort(weld, kind="stable")
    cuts = np.r_[np.flatnonzero(np.r_[True, np.diff(weld[order]) > 0]), len(order)]
    normal = np.empty((len(order), 3))
    lim = math.cos(math.radians(crease))
    for s, e in zip(cuts[:-1], cuts[1:]):
        c = order[s:e]
        f = c // 3
        near = (un[f] @ un[f].T) > lim
        normal[c] = near @ fn[f]
    ln = np.linalg.norm(normal, axis=1, keepdims=True)
    normal = np.where(ln > 1e-14, normal / np.maximum(ln, 1e-14), np.repeat(un, 3, axis=0))
    # tangents from the UV gradient
    e1, e2 = p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]
    d1, d2 = uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]
    det = d1[:, 0] * d2[:, 1] - d2[:, 0] * d1[:, 1]
    safe = np.where(np.abs(det) < 1e-12, 1e-12, det)[:, None]
    T = np.repeat((e1 * d2[:, 1:] - e2 * d1[:, 1:]) / safe, 3, axis=0)
    Bt = np.repeat((e2 * d1[:, :1] - e1 * d2[:, :1]) / safe, 3, axis=0)
    T = T - normal * (T * normal).sum(1, keepdims=True)
    tl = np.linalg.norm(T, axis=1, keepdims=True)
    alt = np.cross(normal, np.where(np.abs(normal[:, :1]) < 0.9, [[1.0, 0, 0]], [[0, 1.0, 0]]))
    alt /= np.linalg.norm(alt, axis=1, keepdims=True)
    T = np.where(tl > 1e-9, T / np.maximum(tl, 1e-9), alt)
    hand = np.where((np.cross(normal, T) * Bt).sum(1) < 0, -1.0, 1.0)
    out = {}
    corner_mat = np.repeat(mat, 3)
    for m in sorted(set(mat)):
        s = np.flatnonzero(corner_mat == m)
        P, U = p.reshape(-1, 3)[s], uv.reshape(-1, 2)[s].copy()
        U -= np.floor(U.mean(0))
        k = np.c_[weld[s], np.round(normal[s] * 200), np.round(T[s] * 8), hand[s], np.round(U * 4096)].astype(np.int64)
        _, first, inv = np.unique(k, axis=0, return_index=True, return_inverse=True)
        out[m] = dict(positions=P[first], normals=normal[s][first], tangents=np.c_[T[s][first], hand[s][first]], uvs=U[first],
                      triangles=inv.reshape(-1, 3))
    return out
