"""Random-input pass over one MHW weapon in the reference lab (docs/MHW_WEAPONS.md), after weapon_explore.py.

The breadth-first explorer only extends a recipe through links it can identify exactly, so gauge / mode gated parts of
the graph (Long Sword spirit combo, Switch Axe sword mode ...) stay unreached. This pass presses random sequences of
the weapon's own inputs (taps and holds of several lengths, at random gaps) and keeps everything the log shows: the
motion(s) every action plays and, for consecutive actions A -> B joined by an FSM link gated by the last input pressed,
the shortest time seen from A's start (an upper bound of MHW's combo point; the explorer's spammed value wins).
Results merge into extracted/mhw/hunter/<wp>_explore.json.

    tools/.venv/Scripts/python.exe tools/mhw/reflab/weapon_fuzz.py <wpNN> [--tests 60] [--seed 1]
"""
import argparse
import json
from pathlib import Path
import random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import weapon_explore as wx  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("wp")
    ap.add_argument("--tests", type=int, default=60)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    rnd = random.Random(a.seed)
    fsm = json.loads((wx.HUNTER / f"{a.wp}_fsm.json").read_text(encoding="utf-8"))
    nodes = {n["id"]: n for n in fsm["nodes"]}
    vocab = {}
    for n in fsm["nodes"]:
        for l in n["links"]:
            st = wx.pad_of(l["cond"]["props"]) if l["cond"] else None
            if st is not None and not st["release"]:
                vocab.setdefault(wx.key_of(st), st)
    vocab = list(vocab.values())
    s, plan = wx.Script(), {}
    for i in range(a.tests):
        name = f"fz{a.seed}_{i}"
        s.lines.append("drawn")
        s.wait(0.8)
        s.lines.append(f"label {name}")
        steps, t = [], 0.0
        for _ in range(rnd.randint(5, 9)):
            st = rnd.choice(vocab)
            hold = rnd.choice((0.6, 1.2, 2.0, 3.0)) if st["hold"] else 0.06
            s.press({**st, "hold": False, "release": False}, hold)
            steps.append((round(t, 3), wx.key_of(st)))
            gap = rnd.uniform(0.15, 0.9)
            s.wait(gap)
            t += hold + gap
        s.wait(2.0)
        s.lines.append("end")
        s.wait(0.4)
        plan[name] = steps
    print(f"{len(plan)} random sequences over {len(vocab)} inputs")
    seqs = wx.sequences(wx.run_lab(s.lines, f"{a.wp}_fz{a.seed}"))
    path = wx.HUNTER / f"{a.wp}_explore.json"
    res = json.loads(path.read_text()) if path.exists() else {"actions": {}, "edges": {}, "tests": {}}
    by_action = {}
    for nid, n in nodes.items():
        fa = next((p["action"] for p in n["procs"] if p["kind"] == "action"), None)
        if fa is not None and fa < 1000:
            by_action.setdefault(fa, []).append(nid)
    fz = res.setdefault("fuzz_edges", {})
    for name, seq in seqs.items():
        res.setdefault("tests", {})[name] = {"steps": plan[name], "seq": seq}
        for t, act, mot, frame in seq:
            if act[0] != 3:
                continue
            ms = res["actions"].setdefault(str(act[1]), {"set": act[0], "motions": []})["motions"]
            if [list(mot), round(frame)] not in ms and len(ms) < 8:
                ms.append([list(mot), round(frame)])
        changes = [e for i, e in enumerate(seq) if e[1][0] == 3 and (i == 0 or seq[i - 1][1] != e[1])]
        for (ta, aa, _, _), (tb, ab, mb, fb) in zip(changes, changes[1:]):
            pressed = [k for t, k in plan[name] if t <= tb + 0.02]
            if not pressed:
                continue
            key = pressed[-1]
            for na in by_action.get(aa[1], []):
                for l in nodes[na]["links"]:
                    if l["to"] not in by_action.get(ab[1], []) or not l["cond"]:
                        continue
                    st = wx.pad_of(l["cond"]["props"])
                    if st is None or wx.key_of({**st, "hold": False, "release": False}) != key.replace("/hold", ""):
                        continue
                    ek = f"{na}->{l['to']}"
                    if ek not in fz or tb - ta < fz[ek]["at"]:
                        fz[ek] = {"input": key, "at": round(tb - ta, 3), "motion": list(mb), "frame": fb}
                    res.setdefault("node_actions", {}).setdefault(str(l["to"]), ab[1])
                    res.setdefault("node_motions", {}).setdefault(str(l["to"]), [list(mb), round(fb)])
    path.write_text(json.dumps(res, indent=1))
    print(f"  {len(res['actions'])} actions seen, {len(fz)} fuzz-timed links")


if __name__ == "__main__":
    main()
