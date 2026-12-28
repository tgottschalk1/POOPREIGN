"""Secondary motion for the Lords of the Fallen imports: what the source game moves with its cloth simulation, baked into the clips.

Two things: capes that hang on one or two back bones get a grid of new bones (appended behind the source's own, so no index moves), and
bones that exist but stand still in a clip (hair, bells, skulls, chains, belts) swing. Particles with gravity, a pull toward the animated
pose, fixed lengths, capsules round legs and trunk, the floor. Loops run three times and the last pass is kept, so they close.
Only rotations change; a chain that the clip itself animates keeps the source's motion."""
import re
import numpy as np

VERSION = 1
DYNAMIC = {   # bones by name that hang loose; everything below them comes along
    "venatorix": r"hair_|belt_", "radiantwitch": r"^bell|hair_", "strider": r"[sS]kulls|basket|_bell", "putrid": r"[hH]air|Skull|knife", "reinhold": r"_hair|_belt",
    "hushed": r"^bell_|^chain_", "lightreaper": r"_hair|Chain|_lantern_|_knife_", "marauder": r"^hair_|^chain_|^skull", "brotherknight": r"^rope_|^bag", "hallowedbrother": r"^bag|^book",
    "pieta": r"_skirt", "tancred": r"_ribbon", "bellman": r"^bag"}
CAPES = {"bellman": r"BellBoy_Cape$", "hallowedbrother": r"HallowedBrother_Cape$", "venatorix": r"CapeCloth$", "tancred": r"clothUpper_02$"}
COLS, SEGS = 6, 5
LIMIT, CAPE_LIMIT = 50.0, 115.0   # degrees one joint may leave its pose

def qmul(a, b):
    a, b = np.broadcast_arrays(a, b); x, y, z, w = np.moveaxis(a, -1, 0); X, Y, Z, W = np.moveaxis(b, -1, 0)
    return np.stack([w*X + x*W + y*Z - z*Y, w*Y - x*Z + y*W + z*X, w*Z + x*Y - y*X + z*W, w*W - x*X - y*Y - z*Z], -1)
def qrot(q, v):
    u, w = q[..., :3], q[..., 3:]; t = 2 * np.cross(u, v); return v + w * t + np.cross(u, t)
def conj(q): return q * np.array([-1., -1, -1, 1])
def arc(a, b, limit):
    """shortest rotation from direction a to b, at most `limit` radians"""
    a = a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-9); b = b / np.maximum(np.linalg.norm(b, axis=-1, keepdims=True), 1e-9)
    c = np.cross(a, b); s = np.linalg.norm(c, axis=-1); ang = np.minimum(np.arctan2(s, (a * b).sum(-1)), limit); ax = c / np.maximum(s, 1e-9)[..., None]
    return np.concatenate([ax * np.sin(ang / 2)[..., None], np.cos(ang / 2)[..., None]], -1)

def cape_grid(pos, bi, bw, wt, wq, first, axis):
    """new bones for one cape: returns (bone list [(name, parent, world position)], particle weights, new bone_indices, new bone_weights). bi counts from 0 = first source bone"""
    ang = np.arctan2(pos[:, 0] - axis[0], pos[:, 2] - axis[1]); q = np.quantile(ang, np.linspace(.04, .96, COLS)); q = np.maximum.accumulate(q + np.arange(COLS) * 1e-4)
    span = np.ptp(ang); top, low, grid, src = np.zeros(COLS), np.zeros(COLS), np.zeros((COLS, SEGS + 1, 3)), {}
    for c in range(COLS):
        near = np.abs(ang - q[c]) < span / COLS * .75; y = pos[near, 1]; hi, lo = np.quantile(y, .98), np.quantile(y, .02); top[c] = hi - .15 * (hi - lo); low[c] = lo
    for c in range(COLS):
        for r in range(SEGS + 1):
            y = top[c] + (low[c] - top[c]) * r / SEGS; w = np.exp(-((ang - q[c]) / (span / COLS * .5)) ** 2 - ((pos[:, 1] - y) / (max(.05, top[c] - low[c]) / SEGS * .5)) ** 2) + 1e-12
            w /= w.sum(); grid[c, r] = w @ pos; acc = {}
            for v in np.argsort(-w)[:60]:
                for b, x in zip(bi[v], bw[v]):
                    if x > 0: acc[int(b)] = acc.get(int(b), 0) + x * w[v]
            tot = sum(acc.values()); src[c, r] = {b: x / tot for b, x in acc.items()}
    bones = []
    for c in range(COLS):
        up = max(src[c, 0], key=src[c, 0].get)
        for r in range(SEGS): bones.append((f"cape_{first}_{c}_{r}", up if r == 0 else first + c * SEGS + r - 1, grid[c, r]))
    u = np.interp(ang, q, np.arange(COLS)); c0 = np.minimum(u.astype(int), COLS - 2); fu = u - c0; ni, nw = np.zeros((len(pos), 4), int), np.zeros((len(pos), 4))
    for v in range(len(pos)):
        acc, blend = {}, 0.
        for c, wc in ((c0[v], 1 - fu[v]), (c0[v] + 1, fu[v])):
            t = (top[c] - pos[v, 1]) / max(.05, top[c] - low[c]) * SEGS; k = np.clip(t / .6, 0, 1); k = k * k * (3 - 2 * k); blend += wc * (1 - k); s = np.clip(t - .5, 0, SEGS - 1); r = min(int(s), SEGS - 2); f = s - r
            for rr, wr in ((r, 1 - f), (r + 1, f)):
                if wc * k * wr > 0: b = first + c * SEGS + rr; acc[b] = acc.get(b, 0) + wc * k * wr
        for b, x in zip(bi[v], bw[v]):
            if x * blend > 0: acc[int(b)] = acc.get(int(b), 0) + x * blend
        best = sorted(acc.items(), key=lambda x: -x[1])[:4]; tot = sum(x for _, x in best)
        for j, (b, x) in enumerate(best): ni[v, j], nw[v, j] = b, x / tot
    return bones, grid, src, ni, nw

def capsules(names, wt, pos, main, skip):
    """legs and trunk as capsules, thickness from the skin: [(bone a, bone b, radius)]"""
    at = {n: i for i, n in enumerate(names)}; out = []
    seg = [(f"{s}_leg_hip_jnt", f"{s}_leg_knee_jnt") for s in "lr"] + [(f"{s}_leg_knee_jnt", f"{s}_leg_ankle_jnt") for s in "lr"] + [("spine_pelvis_jnt", "spine_c_jnt"), ("spine_c_jnt", "spine_e_jnt")]
    for a, b in seg:
        if a not in at or b not in at: continue
        A, B = wt[at[a]], wt[at[b]]; ab = B - A; near = pos[~skip]; t = np.clip(((near - A) @ ab) / max(1e-9, ab @ ab), -.1, 1.1); d = np.linalg.norm(near - A - t[:, None] * ab, axis=1); ok = (t > .1) & (t < .9) & (d < (.45 if "spine" in a else .3) * max(.6, np.linalg.norm(ab)))
        if ok.sum() > 20: out.append((at[a], at[b], float(np.quantile(d[ok], .7))))
    return out

class Rig:
    """what the simulation needs, built once per creature; picklable"""
    def __init__(self, names, parents, wt, wq, dynamic, capes, caps):
        n = len(names); self.parents, self.caps = list(parents), caps; dyn = set()
        for i in range(n):
            if parents[i] in dyn or (dynamic and re.search(dynamic, names[i]) and i < n - sum(len(c["bones"]) for c in capes)) or names[i].startswith("cape_"): dyn.add(i)
        self.dyn = sorted(dyn); kids = {i: [j for j in self.dyn if parents[j] == i] for i in self.dyn}; root = {}
        for i in self.dyn: root[i] = root.get(parents[i], i)
        # particles: one per bone, one at the tip of every last bone
        self.P = {b: k for k, b in enumerate(self.dyn)}; self.tips = {}; tip_local = {}; grid_tip = {}
        for c in capes:
            for (col, r), w in c["src"].items():
                if r == SEGS: grid_tip[c["first"] + col * SEGS + SEGS - 1] = c["grid"][col, r]
        m = len(self.dyn)
        for i in self.dyn:
            if kids[i]: continue
            if i in grid_tip: w = grid_tip[i]
            else: up = parents[i]; e = wt[i] - wt[up] if up in dyn else np.array([0., -.12, 0]); L = max(.04, np.linalg.norm(e)); w = wt[i] + e / max(1e-9, np.linalg.norm(e)) * min(L, .3)
            tip_local[i] = qrot(conj(wq[i]), w - wt[i]); self.tips[i] = m; m += 1
        self.kids, self.tip_local, self.count, self.root = kids, tip_local, m, root
        self.up = np.full(m, -1); depth = np.zeros(m, int)
        for b in self.dyn:
            if parents[b] in dyn: self.up[self.P[b]] = self.P[parents[b]]; depth[self.P[b]] = depth[self.P[parents[b]]] + 1
        for b, k in self.tips.items(): self.up[k] = self.P[b]; depth[k] = depth[self.P[b]] + 1
        rest = np.zeros((m, 3)); rest[:len(self.dyn)] = wt[self.dyn]
        for b, k in self.tips.items(): rest[k] = wt[b] + qrot(wq[b], tip_local[b])
        self.len = np.where(self.up >= 0, np.linalg.norm(rest - rest[self.up], axis=1), 0); self.levels = [np.where(depth == d)[0] for d in range(1, depth.max() + 1)] if m else []
        cape = np.array([names[b].startswith("cape_") for b in self.dyn] + [names[b].startswith("cape_") for b in self.tips], bool); self.cape = cape; self.group = np.array([root[b] for b in self.dyn] + [root[b] for b in self.tips])
        self.pull = np.where(cape, .008 * np.clip(1 - depth / SEGS, 0, 1) ** 2, .008)   # per substep, toward the animated pose: gravity alone sags it by 0.07 cm / pull
        self.side = []; at = {names[b]: self.P[b] for b in self.dyn}
        for c in capes:
            f = c["first"]; idx = lambda col, r: at[f"cape_{f}_{col}_{r}"] if r < SEGS else self.tips[f + col * SEGS + SEGS - 1]
            for col in range(COLS - 1):
                A, B = (np.linalg.norm(c['grid'][k, SEGS] - c['grid'][k, 0]) for k in (col, col + 1))
                if min(A, B) < .6 * max(A, B): continue   # a short belt piece beside a long cloth: a tie would lock both
                for r in range(1, SEGS + 1): a, b = idx(col, r), idx(col + 1, r); self.side.append((a, b, float(np.linalg.norm(rest[a] - rest[b]))))
        self.rad = np.zeros((len(caps), m))   # never pushed further out than it hangs at rest
        for k, (a, b, r) in enumerate(caps):
            A, B = wt[a], wt[b]; ab = B - A; t = np.clip(((rest - A) @ ab) / max(1e-9, ab @ ab), 0, 1); self.rad[k] = np.minimum(r * 1.12, .97 * np.linalg.norm(rest - A - t[:, None] * ab, axis=1))
        self.lbs = [(c["first"] + col * SEGS, w, c["grid"][col, 0]) for c in capes for (col, r), w in c["src"].items() if r == 0]; self.rest_wt, self.rest_wq = wt, wq

def world(parents, t, q, s):
    wt, wq, ws = np.array(t, float), np.array(q, float), np.array(s, float)
    for i, p in enumerate(parents):
        if p >= 0: wt[..., i, :] = wt[..., p, :] + qrot(wq[..., p, :], ws[..., p, :] * t[..., i, :]); wq[..., i, :] = qmul(wq[..., p, :], q[..., i, :]); ws[..., i, :] = ws[..., p, :] * s[..., i, :]
    return wt, wq, ws

def bake(rig, T, Q, S, travel, yaw, loop, fps):
    """changes the local rotations of the loose bones in Q (frames, bones, 4) in place, and the place where each cape column hangs in T"""
    if not rig.dyn: return 0
    n = len(T); wt, wq, ws = world(rig.parents, T, Q, S)
    for b, w, at in rig.lbs:   # a cape column hangs where the skin round it goes, not on one bone alone
        tot = np.zeros((n, 3))
        for j, x in w.items(): tot += x * (wt[:, j] + qrot(wq[:, j], qrot(conj(rig.rest_wq[j]), at - rig.rest_wt[j])))
        p = rig.parents[b]; T[:, b] = qrot(conj(wq[:, p]), tot - wt[:, p]) / np.maximum(1e-6, ws[:, p])
    if rig.lbs: wt, wq, ws = world(rig.parents, T, Q, S)
    d = np.array(rig.dyn); own = np.zeros(rig.count, bool); first = Q[:1, d]; moved = np.degrees(2 * np.arccos(np.clip(np.abs((Q[:, d] * first).sum(-1)), 0, 1))).max(0) > 2
    for g in {int(rig.root[b]) for b, m in zip(rig.dyn, moved) if m}: own[rig.group == g] = True   # the clip animates this chain itself
    if own.all(): return 0
    goal = np.zeros((n, rig.count, 3)); goal[:, :len(d)] = wt[:, d]
    for b, k in rig.tips.items(): goal[:, k] = wt[:, b] + qrot(wq[:, b], ws[:, b] * rig.tip_local[b])
    cy, sy = np.cos(yaw), np.sin(yaw)
    def out(p, f): x = p.copy(); x[..., 0], x[..., 2] = p[..., 0] * cy[f] + p[..., 2] * sy[f] + travel[f, 0], -p[..., 0] * sy[f] + p[..., 2] * cy[f] + travel[f, 2]; return x
    def back(p, f): q = p - np.array([travel[f, 0], 0, travel[f, 2]]); x = q.copy(); x[..., 0], x[..., 2] = q[..., 0] * cy[f] - q[..., 2] * sy[f], q[..., 0] * sy[f] + q[..., 2] * cy[f]; return x
    G = np.stack([out(goal[f], f) for f in range(n)]); ends = [(np.stack([out(wt[f, a], f) for f in range(n)]), np.stack([out(wt[f, b], f) for f in range(n)])) for a, b, _ in rig.caps]
    step = np.array([travel[-1][0], 0, travel[-1][2]]) if loop else np.zeros(3); fixed = (rig.up < 0) | own; sub = 4; h = 1 / (fps * sub); fall = np.array([0, -9.8 * h * h, 0]); res = np.zeros_like(G)
    order = [(p, f) for p in range(3 if loop else 1) for f in range(0 if p == 0 else 1, n)]
    if not loop: order = [(0, 0)] * int(fps) + order
    x = G[0].copy(); old = x.copy(); prev = (0, 0); length = np.linalg.norm(G[0] - G[0][rig.up], axis=1) if rig.count else rig.len
    sa, sb, sl = (np.array(v) for v in zip(*rig.side)) if rig.side else (None, None, None); floor = .02; keep, heavy = np.where(rig.cape, .96, .975)[:, None], np.where(rig.cape, 1.6, 1.)[:, None]
    for p, f in order:
        g0, g1 = G[prev[1]] + step * prev[0], G[f] + step * p
        for s in range(1, sub + 1):
            k = s / sub; g = g0 + (g1 - g0) * k; v = np.clip((x - old) * keep, -.12, .12); old = x; x = x + v + fall * heavy; x += rig.pull[:, None] * (g - x); x[fixed] = g[fixed]
            for turn in range(4):
                if sa is not None:
                    e = x[sb] - x[sa]; L = np.linalg.norm(e, axis=1); c = np.where(L > sl * 1.08, L - sl * 1.08, np.where(L < sl * .25, L - sl * .25, 0)); m = (e / np.maximum(L, 1e-6)[:, None]) * (c * .5)[:, None]; np.add.at(x, sa, m); np.add.at(x, sb, -m)
                for j, (a, b) in enumerate(ends):
                    A = a[prev[1]] + step * prev[0] + (a[f] + step * p - a[prev[1]] - step * prev[0]) * k; B = b[prev[1]] + step * prev[0] + (b[f] + step * p - b[prev[1]] - step * prev[0]) * k; ab = B - A
                    t = np.clip(((x - A) @ ab) / max(1e-9, ab @ ab), 0, 1); e = x - A - t[:, None] * ab; L = np.linalg.norm(e, axis=1); hit = (L < rig.rad[j]) & ~fixed; x[hit] += e[hit] / np.maximum(L[hit], 1e-6)[:, None] * (rig.rad[j][hit] - L[hit])[:, None]
                x[:, 1] = np.maximum(x[:, 1], floor); x[fixed] = g[fixed]
                for lv in rig.levels:
                    lv = lv[~fixed[lv]]; u = rig.up[lv]; e = x[lv] - x[u]; e[:, 1] = np.maximum(e[:, 1], np.minimum(floor - x[u][:, 1], 0)); x[lv] = x[u] + e * (length[lv] / np.maximum(np.linalg.norm(e, axis=1), 1e-9))[:, None]
        res[f] = x - step * p; prev = (p, f)
    if loop: res[0] = res[n - 1] - step   # the loop's first and last frame are the same pose
    P = np.stack([back(res[f], f) for f in range(n)]); wt2, wq2 = wt.copy(), wq.copy(); lim = np.radians(LIMIT), np.radians(CAPE_LIMIT)
    for i, b in enumerate(rig.dyn):
        up = rig.parents[b]; wt2[:, b] = wt2[:, up] + qrot(wq2[:, up], ws[:, up] * T[:, b]); base = qmul(wq2[:, up], Q[:, b])
        if own[i]: wq2[:, b] = base; continue
        if rig.kids[b]: a = np.mean([qrot(base, T[:, j]) for j in rig.kids[b]], 0); to = np.mean([P[:, rig.P[j]] for j in rig.kids[b]], 0) - wt2[:, b]
        else: a = qrot(base, np.repeat(rig.tip_local[b][None], n, 0)); to = P[:, rig.tips[b]] - wt2[:, b]
        wq2[:, b] = qmul(arc(a, to, lim[int(rig.cape[i])]), base); q = qmul(conj(wq2[:, up]), wq2[:, b]); Q[:, b] = q / np.linalg.norm(q, axis=-1, keepdims=True)
    return int((~own).sum())
