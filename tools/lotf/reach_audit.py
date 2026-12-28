"""Does each melee attack touch a standing person (radius 0.35, 1.8 m) at every distance the AI may start it from? Lists the ones that miss.
  reach_audit.py [key ...]      gap in m from the attacker's root to the person, straight ahead, both standing where they were when it began"""
import json, sys
import numpy as np
sys.argv, keys = sys.argv[:1], sys.argv[1:]
import lotf_auto as A
R = json.load(open(A.ROOT / "data/lotf_roster.json", encoding="utf8"))["units"]
def seg(p1, q1, p2, q2):   # distance between two segments
    d1, d2, r = q1 - p1, q2 - p2, p1 - p2; a, e, f = d1 @ d1, d2 @ d2, d2 @ r
    if a < 1e-9: s, t = 0, np.clip(f / e, 0, 1)
    else:
        c, b = d1 @ r, d1 @ d2; den = a * e - b * b; s = np.clip((b * f - c * e) / den, 0, 1) if den > 1e-9 else 0; t = (b * s + f) / e
        if t < 0: t, s = 0, np.clip(-c / a, 0, 1)
        elif t > 1: t, s = 1, np.clip((b - c) / a, 0, 1)
    return np.linalg.norm(p1 + d1 * s - p2 - d2 * t)
for k in keys or R:
    u = R[k]; pose = A.Pose(k); sc = u.get("scale", 1.0); clips = u["clips"]
    for a in u["attacks"]:
        if not a.get("hits"): continue
        anim = clips[a["clip"]]["anim"]; segs = clips[a["clip"]].get("segs")
        def when(t):
            if not segs: return t
            for a0, rate, secs in segs:
                if t <= secs: return a0 + t * rate
                t -= secs
            return a0 + secs * rate
        P0 = pose.world(anim, when(0))[0][0]; caps = []
        for h in a["hits"]:
            for t in np.linspace(*h["t"], 9):
                P, Q = pose.world(anim, when(t))
                for b1, o1, b2, o2, r in h["boxes"]:
                    w = [(P[pose.low[b.lower()]] + A.rot(Q[pose.low[b.lower()]], o) - P0) / 100 * sc for b, o in ((b1, o1), (b2, o2))]; caps.append((w[0], w[1], r))
        lo, hi = a["range"]; got = []
        for d in np.arange(0.5, hi + 0.31, 0.25):
            best = min(seg(p, q, np.array([d, 0, .35]), np.array([d, 0, 1.45])) - r - .35 for p, q, r in caps); got.append((d, best))
        hit = [d for d, b in got if b <= 0]; far = max(hit, default=0); lowz = min(min(p[2], q[2]) - r for p, q, r in caps)
        miss = [d for d, b in got if lo <= d <= hi and b > 0]
        if miss and len(miss) * .25 >= .5: print(f"{k:16}{a['clip'][:34]:36}AI {lo}-{hi}  touches {min(hit, default=0):.2f}-{far:.2f}  lowest point {lowz:.2f} m, nearest miss {min(b for d, b in got if d in miss):.2f}")
