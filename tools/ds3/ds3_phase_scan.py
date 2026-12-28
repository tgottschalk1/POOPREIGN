"""Find a DS3 goal's HP / SpEffect phase transitions by evaluating its Activate over HP slices (read-only).

    tools/.venv/Scripts/python.exe tools/ds3/ds3_phase_scan.py <chr> <goal> <map> [--think N] [--effects a,b] [--name GOAL]

For each HP slice the act shares are printed when they change; acts whose chain plays a clip outside the ordinary attack
ranges (1xxx / 2xxxx, e.g. Vordt's enrage roar 1500) are marked with the SpEffects that clip's TAE adds: those are the
source phase transitions (HP threshold, transition clip, the SpEffect the next phase's context needs).
"""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bloodborne"))
import bb_ai  # noqa: E402
import ds3_ai  # noqa: E402
import ds3_goal_eval as ge  # noqa: E402
from ds3_common import SRC, read_json  # noqa: E402


def scan(chr_id, goal, prefer_map, think, effects, name=None):
    branches = ds3_ai.resolve(goal, prefer_map)
    ctx0 = ge.Context(think=think, effects=effects)
    gname = name or (ds3_ai.select_branch(goal, ctx0, prefer_map) if len(branches) > 1 else branches[0][0])
    path = next(p for n, p, _ in branches if n == gname)
    funcs = bb_ai.functions(ds3_ai.disassemble(path))
    tae = {a["id"]: a for a in read_json(SRC / chr_id / "tae.json")}
    special = {}
    for fname, body in funcs.items():
        if fname.startswith("Act"):
            for p in ge.run(body, ge.Context(think=think, effects=effects))[0]:
                for e in p.events:
                    a = e.get("args", [None, None])
                    if e["call"] == "AddSubGoal" and len(a) > 1 and isinstance(a[1], float) and not 3000 <= a[1] % 1000000 < 4000 and a[1] >= 100:
                        special.setdefault(int(fname[3:]), set()).add(int(a[1]))
    print(f"{gname} ({path.name}); acts playing non-attack clips: {special}")
    for act, clips in sorted(special.items()):
        for c in sorted(clips):
            effs = sorted({str(e["params"].get("SpEffect ID")) for e in tae.get(c, {"events": []})["events"] if e["type"] in (66, 67)})
            print(f"   Act{act:02d} clip {c}: TAE SpEffects {effs}")
    nums = ge.steady_numbers(funcs)
    last = None
    for i in range(100, 0, -5):
        hi, lo = i / 100, (i - 5) / 100
        paths, _ = ge.run(funcs["Activate"], ge.Context(think=think, effects=effects, hp=(lo + 1e-6, hi), numbers=nums))
        share = {}
        for p in paths:
            w = {int(k): v for k, v in (p.weights or {}).items() if isinstance(v, float) and v > 0 and isinstance(k, float)}
            t = sum(w.values())
            for k, v in w.items():
                share[k] = share.get(k, 0) + p.prob * v / t
        tot = sum(share.values()) or 1
        row = {k: round(100 * v / tot) for k, v in sorted(share.items()) if 100 * v / tot >= 1}
        if row != last:
            print(f"   HP {lo:.2f}-{hi:.2f}: {row}")
            last = row


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("chr")
    p.add_argument("goal", type=int)
    p.add_argument("map")
    p.add_argument("--think", type=int)
    p.add_argument("--effects", default="")
    p.add_argument("--name")
    a = p.parse_args()
    scan(a.chr, a.goal, a.map, a.think or a.goal, {int(x) for x in a.effects.split(",") if x}, a.name)
