"""Hit shapes of the BUILT packages (their own clips, skeleton, dummies, rows): touching distances straight ahead of a standing person.
  built_reach.py key ..."""
import json, sys, glob
import numpy as np
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent)); from lotf_extract import ROOT, world
sys.path.insert(0, str(ROOT / "tools/convert")); from hk_spline import decode_clip
from reach_audit_seg import seg
R = json.load(open(ROOT / "data/lotf_roster.json", encoding="utf8"))["units"]
def qrot(q, v): u = q[:3]; t = 2 * np.cross(u, v); return v + q[3] * t + np.cross(u, t)
def qinv(q): return np.array([-q[0], -q[1], -q[2], q[3]])
for k in sys.argv[1:] or R:
    u = R[k]; d = Path(sorted(glob.glob(str(ROOT / f"extracted/lotf/build/{u['dst']}-*")))[-1]); sk = json.load(open(d / "skeleton.json"))["bones"]; par = [b["parent"] for b in sk]
    arr = lambda n, c: np.array([b[n][:c] for b in sk], float); bw = world(par, arr("t", 3), arr("r", 4), arr("s", 3)); D = {x["id"]: x for x in json.load(open(d / "model.json", encoding="utf8"))["dummies"]}
    rows = {r["id"] % 1000: r["set"] for r in json.load(open(d / "spec.json"))["rows"] if r["param"] == "AtkParam_Npc"}; ev = json.load(open(d / "tae_events.json"))["animations"]; tot = [0, 0]
    for a in u["attacks"]:
        cid = str(u["clips"][a["clip"]]["id"]); w = [e for e in ev[cid]["events"] if e["type"] == 1]
        if not w: continue
        clip = json.load(open(d / f"clips/{cid}.json")); n_ = clip["spline"]["numFrames"]; caps = []
        def pose(f):
            z = decode_clip(clip, f); g = lambda i: np.array([z[b][i] for b in range(len(sk))], float); return world(par, g(0)[:, :3], g(1), g(2)[:, :3])
        for e in w:
            j = next(x["i32"] for x in e["set"] if x["offset"] == 8); r = rows[j]
            for f in range(int(e["start"] * 30), min(int(np.ceil(e["end"] * 30)) + 1, n_)):
                P, Q, S = pose(f)
                for i in range(16):
                    if (r.get(f"hit{i}_Radius") or 0) <= 0: continue
                    pts = []
                    for n in (r[f"hit{i}_DmyPoly1"], r[f"hit{i}_DmyPoly2"]):
                        if n < 0: continue
                        b = D[n]["bone"]; loc = qrot(qinv(bw[1][b]), np.array(D[n]["position"]) - bw[0][b]); pts.append(P[b] + qrot(Q[b], loc))
                    caps.append((pts[0], pts[-1], r[f"hit{i}_Radius"]))
        near = {}
        for x in np.arange(0.5, a["range"][1] + .3, .25): near[x] = min(seg(p, q, np.array([0, .35, -x]), np.array([0, 1.45, -x])) - r - .35 for p, q, r in caps)
        ok = [x for x, g in near.items() if g <= 0]; allp = np.array([p for c_ in caps for p in c_[:2]])
        print(f"{k:14}{a['clip'][:30]:32}AI {a['range']} touches {min(ok, default=0):.2f}-{max(ok, default=0):.2f} | y {allp[:,1].min():.1f}..{allp[:,1].max():.1f} forward {-allp[:,2].max():.1f}..{-allp[:,2].min():.1f} side {allp[:,0].min():.1f}..{allp[:,0].max():.1f}")
