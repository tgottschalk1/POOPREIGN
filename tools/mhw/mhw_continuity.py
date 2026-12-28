"""Measure how well a monster's installed (or staged) action chains hang together, from its own LMT poses. Offline.

For every chain of ai.json: the stance its first clip starts in and its last clip ends in (nearest of the reference
idles), against the locomotion table the controller stands in before / after it; the pose jump (mean bone rotation, deg)
and the height jump (m, flight lift included) at every joint; and the MHW collision / shell names of its clips.
Weighted by how often MHW's think tables pick the action (mhw_think_sim).

    tools/.venv/Scripts/python.exe tools/mhw/mhw_continuity.py em013 [--registry bosses] [--clips extracted/mhw/em013/clips.json] [-v]
"""
import argparse
from functools import lru_cache
import json
import math
from pathlib import Path
import re
import subprocess
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import mhw_clips  # noqa: E402
import mhw_col  # noqa: E402
import mhw_lmt  # noqa: E402

FPS = 60.0
BONES = 200  # above: helper / cloth functions


def bm(cid):
    return divmod(cid - 10000, 1000) if cid < 100000 else None


@lru_cache(None)
def pose(em, bank, motion, frame):
    mot = mhw_clips._lmt(em, "00", bank).get(motion)
    if mot is None:
        return None
    f = min(float(mot.frames), max(0.0, frame))
    out, root = {}, None
    h = 0.0
    for t in mot.tracks:
        if t.bone == -1 and t.usage % 3 == 1:
            h = float(mhw_lmt.sample(t, f)[1]) / 100
        elif t.bone == -1 and t.usage % 3 == 0:  # pitch / roll only
            q = mhw_clips.nr_quat(tuple(mhw_lmt.sample(t, f)))
            y = mhw_clips.yaw_of(q)
            root = np.array(mhw_clips.qmul((0.0, -math.sin(y / 2), 0.0, math.cos(y / 2)), q))
        elif t.usage % 3 == 0 and 0 <= t.bone < BONES:
            q = np.array(mhw_lmt.sample(t, f))
            out[t.bone] = q / (np.linalg.norm(q) or 1)
    if root is not None:
        out[-1] = root / (np.linalg.norm(root) or 1)
    return out, h


def gap(a, b):
    ks = [k for k in a if k in b]
    return float(np.mean([2 * math.degrees(math.acos(min(1.0, abs(float(a[k] @ b[k]))))) for k in ks])) if ks else 0.0


def frames(em, b, m):
    mot = mhw_clips._lmt(em, "00", b).get(m)
    return float(mot.frames) if mot else 0.0


def names(em, b, m):
    hit = sorted({w["name"] for w in mhw_col.attack_windows(em, b, m)})
    sh = [i for _, i in mhw_col.shell_spawns(em, b, m)]
    return "|".join(hit) + (f" shells{sorted(set(sh))}x{len(sh)}" if sh else "")


def picks(em, registry):
    out = subprocess.run([sys.executable, str(ROOT / "tools/mhw/mhw_think_sim.py"), em, "--actions", "1500", "--registry", str(registry)],
                         capture_output=True, text=True, encoding="utf8").stdout
    n = {}
    for k, _, name in re.findall(r"^\s+(\d+) (air|gnd) (\S+)", out, re.M):
        n[name] = n.get(name, 0) + int(k)
    return n


def audit(em, registry, clips=None, extra=(), verbose=False):
    folder = next(p.parent for p in (registry / "MHW").glob("*/boss.json") if json.loads(p.read_text(encoding="utf8"))["source"]["em"] == em)
    ai = json.loads((folder / "ai.json").read_text(encoding="utf8"))
    air = json.loads((folder / "ai_air.json").read_text(encoding="utf8")) if (folder / "ai_air.json").exists() else None
    meta = json.loads(Path(clips or ROOT / f"extracted/mhw/{em}/clips.json").read_text())
    tables = {"gnd": ai}
    if air:
        tables["air"] = air
    stances = ai["mhw"].get("stances", {})  # ai.json "stances": {"tables": {"1": file}}
    for v, f in stances.get("tables", {}).items():
        if v != "0":  # stance 0 = the ground table itself
            tables["st" + v] = json.loads((folder / f).read_text(encoding="utf8"))
    lift = {int(k): v.get("lift_m", 0.0) for k, v in meta.items()}

    def at(cid, frame):
        b, m = bm(cid)
        p = pose(em, b, m, frame)
        n = frames(em, b, m)
        lf = lift.get(cid, 0.0)
        if isinstance(lf, list):
            lf = lf[0] + (lf[1] - lf[0]) * min(1.0, frame / max(1.0, n) / (lf[2] if len(lf) > 2 else 1.0))
        return p[0], p[1] + lf
    ref = {k: at(t["idle"], 0) for k, t in tables.items()}

    def cls(p):
        d = {k: gap(p[0], r[0]) for k, r in ref.items()}
        k = min(d, key=d.get)
        return k, d[k]
    weight = picks(em, registry)
    rows = []
    fn = stances.get("fn")
    for aid, act in ai["mhw"]["actions"].items():
        if act["kind"] != "chain":
            continue
        seq, k = [], act["attack"]
        first = ai["attacks"][str(k)]
        ids = [k, *(first.get("combo_branches") or [{"clips": []}])[0]["clips"]]
        for i in ids:
            a = ai["attacks"][str(i)]
            b, m = bm(a["animation"]) or (0, 0)
            seq.append((a["animation"], a["cancel_at"] * FPS if a["cancel_at"] else frames(em, b, m)))
        if any(bm(c) is None or pose(em, *bm(c), 0) is None for c, _ in seq):
            continue
        start, end = at(seq[0][0], 0), at(*seq[-1])
        joints = [(gap(at(*seq[i])[0], at(seq[i + 1][0], 0)[0]), abs(at(*seq[i])[1] - at(seq[i + 1][0], 0)[1])) for i in range(len(seq) - 1)]
        s, e = cls(start), cls(end)
        after = "air" if act.get("air") else "gnd"
        # table the controller stands in when it issues the action
        before = "air" if re.match(r"FLY(?!ING_ATTACK)|.*_FLY(?!_START)", act["name"]) and "TAKE_OFF" not in act["name"] or act["name"].endswith("LANDING") else None
        if fn is not None and after == "gnd":
            v = {str(k): mo["on_action"].get(aid) for mo in ai["mhw"].get("modes", []) for k in [mo["fn"]]}.get(str(fn))
            v = v if v is not None else {"L2": 0, "L4": 1}.get(act["name"][:2], 0)
            after = f"st{v}" if f"st{v}" in tables and v else "gnd"
        if fn is not None and before is None:
            v = {"L2": 0, "L4": 1}.get(act["name"][:2], 0)
            before = f"st{v}" if f"st{v}" in tables and v else "gnd"
        rows.append(dict(id=int(aid), start_h=start[1] - ref["gnd"][1], name=act["name"], w=weight.get(act["name"], 0), clips=[c for c, _ in seq], start=s, end=e, before=before, after=after,
                         enter=gap(start[0], ref[before or ("gnd" if s[0] != "air" else "air")][0]), leave=gap(end[0], ref[after][0]),
                         leave_h=abs(end[1] - ref[after][1]), joints=joints, what=" ; ".join(names(em, *bm(c)) for c, _ in seq)))
    tot = sum(r["w"] for r in rows) or 1
    print(f"{em} {folder.name}: {len(rows)} chains, picks {tot}")
    bad_end = [r for r in rows if r["end"][0] != r["after"] and not (r["end"][0].startswith("st") and r["after"] == "gnd")]
    # posed on the ground but metres up, or the reverse: the monster pops up / down with the first frame
    pop = [r for r in rows if r["start"][0] != "air" and r["start_h"] > 1.5 and r["before"] != "air"]
    bad_start = [r for r in rows if r["before"] and r["start"][0] != r["before"]]
    j = [x for r in rows for x in r["joints"]]
    share = lambda rs: 100 * sum(r["w"] for r in rs) / tot  # noqa: E731
    out = {"start_state_wrong_pct": share(bad_start), "end_state_wrong_pct": share(bad_end),
           "enter_deg": sum(r["w"] * r["enter"] for r in rows) / tot, "leave_deg": sum(r["w"] * r["leave"] for r in rows) / tot,
           "leave_height_m": sum(r["w"] * r["leave_h"] for r in rows) / tot,
           "pop_up_pct": share(pop), "height_jumps_gt_1m": sum(r["leave_h"] > 1 for r in rows) + sum(x[1] > 1 for x in j),
           "joint_deg_max": max([x[0] for x in j], default=0), "joints": len(j)}
    print("  " + ", ".join(f"{k} {v:.1f}" for k, v in out.items()))
    if verbose:
        for r in sorted(rows, key=lambda r: r["id"]):
            print(f"  {r['w']:4d} {r['id']} {r['name']} {'>'.join('%d:%d' % bm(c) for c in r['clips'])} start {r['start'][0]} ({r['start'][1]:.0f}) end {r['end'][0]} ({r['end'][1]:.0f})"
                  f" -> {r['after']} leave {r['leave']:.0f} deg {r['leave_h']:.1f} m joints {[(round(a), round(b, 1)) for a, b in r['joints']]} {r['what'][:170]}")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("em", nargs="+")
    ap.add_argument("--registry", type=Path, default=ROOT / "bosses")
    ap.add_argument("--clips")
    ap.add_argument("-v", action="store_true")
    a = ap.parse_args()
    for e in a.em:
        audit(e, a.registry, a.clips, verbose=a.v)
