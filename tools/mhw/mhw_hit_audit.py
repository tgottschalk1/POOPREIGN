"""Source attack / hurt data of every MHW monster against a built package (fid24): one line per monster.

    tools/.venv/Scripts/python.exe tools/mhw/mhw_hit_audit.py [em ...] [--detail]    # newest build of each
"""
import collections
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mhw_col  # noqa: E402

ROOT = mhw_col.ROOT
LEVEL = {16: 3, 17: 4, 18: 7, 19: 4, 20: 7, 21: 7, 2: 3, 0: 1}   # mhw_hits.HUNTER_REACTION


def builds(only=()):
    best = {}
    for p in (ROOT / "extracted/mhw/build").glob("*/build_report.json"):
        r = json.loads(p.read_text(encoding="utf8"))
        if r.get("status") == "staged" and (not only or r["model"] in only):
            if r["model"] not in best or os.path.getmtime(p) > best[r["model"]][0]:
                best[r["model"]] = (os.path.getmtime(p), p.parent, r)
    return {em: v[1:] for em, v in sorted(best.items())}


def audit(em, work, report, detail=False):
    spec = json.loads((work / "spec.json").read_text(encoding="utf8"))["rows"]
    atk = {r["id"] % 1000: r["set"] for r in spec if r["param"] == "AtkParam_Npc"}
    melee = [h for h in report["hits"] if h.get("source") == "mhw collision" and h.get("groups")]
    rows, wrong_level, double = [], 0, 0
    for h in melee:
        recs = [a for a in (mhw_col.attack(em, g) for g in h["groups"]) if a]
        if not recs or h["judge"] not in atk:
            continue
        best = max(recs, key=lambda a: a["power"])
        row = atk[h["judge"]]
        ours = sum(row.get(k, 0) for k in ("atkPhys", "atkFire", "atkMag", "atkThun"))
        rows.append((best["power"], ours, h, best))
        wrong_level += LEVEL.get(best["reaction"], 1) != row["dmgLevel"]
    hot = [(p, o) for p, o, _, _ in rows if p > 1]
    k = sum(o for _, o in hot) / max(1e-6, sum(p for p, _ in hot))
    err = sorted(abs(o / (p * k) - 1) for p, o in hot)
    ghost = sum(1 for p, o, _, _ in rows if p <= 1 and o > 1)
    by_clip = collections.defaultdict(list)
    for _, _, h, best in rows:
        by_clip[h["clip"]].append((h, id(best)))
    for hs in by_clip.values():
        for i, (a, ra) in enumerate(hs):
            for b, rb in hs[i + 1:]:
                double += ra == rb and any(abs(x[1] - y[0]) < 0.06 or abs(y[1] - x[0]) < 0.06 for x in a["windows"] for y in b["windows"])
    if detail:
        for p, o, h, best in rows:
            print(f"   {h['clip']} {h['action'][:28]:28} power {p:5} ours {o:4} = {o / k:6.1f}  reaction {best['reaction']:2} windows {h['windows']}")
    return {"melee": len(rows), "power_err_median": round(err[len(err) // 2] * 100) if err else 0, "power_err_max": round(err[-1] * 100) if err else 0,
            "wrong_reaction": wrong_level, "hurts_without_source_power": ghost, "same_blow_twice": double}


if __name__ == "__main__":
    only = [a for a in sys.argv[1:] if a.startswith("em")]
    for em, (work, report) in builds(only).items():
        print(em, work.name, audit(em, work, report, "--detail" in sys.argv))
