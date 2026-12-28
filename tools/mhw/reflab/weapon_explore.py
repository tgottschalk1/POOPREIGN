"""Explore one MHW weapon's action graph in the reference lab with the virtual pad (docs/MHW_WEAPONS.md).

MHW's action -> motion link lives in the encrypted exe (and ActionController.DoAction on the hunter crashes MHW), so the
graph is driven through inputs, breadth first, in rounds:
  round 1: from drawn idle, every input of the idle node's links (taps spammed, holds of several lengths);
  round n: every node reached in round n-1 is replayed by its recipe (the exact taps that reached it, each tapped just
           before the observed transition so MHW's input buffer carries it to the combo point) and then every input of
           ITS links is spammed.
Each test logs the hunter's action / motion / frame per frame ("hframe"); transitions observed give, per FSM node, the
action id, the motion it plays (bank, motion, entry frame) and, per link, the earliest time it fires.

    tools/.venv/Scripts/python.exe tools/mhw/reflab/weapon_explore.py <wpNN> [--rounds 5] [--weapon-id N]
The lab must be running in a quest (mhwlab.py start; mhwlab.py boot 533). Results: extracted/mhw/hunter/<wp>_explore.json
"""
import argparse
import json
from pathlib import Path
import re
import sys
import time

ROOT = Path(__file__).resolve().parents[3]
LAB = Path("C:/GameMashups/MHWRefLab")
HUNTER = ROOT / "extracted/mhw/hunter"
Y, B, A, X, RB, LB = 0x8000, 0x2000, 0x1000, 0x4000, 0x0200, 0x0100
UP = 32000
BUTTON = {"△": ("b", Y), "○": ("b", B), "×": ("b", A), "□": ("b", X), "回避": ("b", A), "R": ("rt", 255),
          "R2": ("rt", 255), "L2": ("lt", 255), "R1": ("b", RB), "L1": ("b", LB)}
STICK = {"レバー": (0, UP), "↑": (0, UP), "↓": (0, -UP), "←": (-UP, 0), "→": (UP, 0), "ノーレバー": (0, 0)}
SKIP = re.compile(r"スリンガー|クロー|壁|坂道|スライディング|段差|落下|敵踏み|マント|パイル")


def pad_of(props):
    """FSM condition props -> pad state {b, rt, lt, lx, ly, hold, release} or None (not an input / skipped)"""
    st = {"b": 0, "rt": 0, "lt": 0, "lx": 0, "ly": 0, "hold": False, "release": False}
    found = False
    for p in props:
        if SKIP.search(p):
            return None
        if p in ("溜め解放", "Rリリース", "L2_Type2リリース"):
            st["release"] = True
            found = True
            continue
        hold = p.endswith("キープ")
        q = p[:-3] if hold else p
        if q.startswith("レバー") and hold:          # レバー前キープ ... stick held
            d = {"前": (0, UP), "後": (0, -UP), "左": (-UP, 0), "右": (UP, 0)}.get(q[3:4], (0, UP))
            st["lx"], st["ly"] = d
            found = True
            continue
        toks = q.split("+")
        if not all(t in BUTTON or t in STICK for t in toks):
            continue  # a state flag (phase, mode, gauge ...): not an input
        for t in toks:
            if t in BUTTON:
                k, v = BUTTON[t]
                st[k] = st[k] | v if k == "b" else v
            else:
                st["lx"], st["ly"] = STICK[t]
        st["hold"] |= hold
        found = True
    return st if found else None


def key_of(st):
    return f"{st['b']:04x}/{st['rt']}/{st['lt']}/{st['lx']}/{st['ly']}" + ("/hold" if st["hold"] else "") + ("/rel" if st["release"] else "")


class Script:
    def __init__(self):
        self.lines = []

    def press(self, st, sec=0.05):
        self.lines.append(f"{st['b']:04x} {st['lt']} {st['rt']} {st['lx']} {st['ly']} {sec:.3f}")

    def wait(self, sec):
        if sec > 0.001:
            self.lines.append(f"wait {sec:.3f}")


def play_recipe(s, recipe):
    """recipe: [(t, pad, sec)] absolute times from the test start; returns the end time"""
    now = 0.0
    for t, st, sec in recipe:
        s.wait(t - now)
        s.press(st, sec)
        now = t + sec
    return now


def add_test(s, name, recipe, arrive, inp, holds):
    s.lines.append("drawn")
    s.wait(0.8)
    s.lines.append(f"label {name}")
    now = play_recipe(s, recipe)
    s.wait(max(0.0, arrive - now))
    if inp is None:
        s.wait(3.0)
    elif inp["hold"] or inp["release"]:
        s.press({**inp, "hold": False, "release": False}, holds)
        s.wait(3.0)
    else:
        for _ in range(28):
            s.press(inp, 0.05)
            s.wait(0.05)
        s.wait(1.5)
    s.lines.append("end")
    s.wait(0.4)


def run_lab(script_lines, tag):
    path = LAB / f"explore_{tag}.txt"
    path.write_text("\n".join(script_lines) + "\n")
    session = max((LAB / "records").glob("session-*.jsonl"), key=lambda p: p.stat().st_mtime)
    start = len(session.read_text(encoding="utf8").splitlines())
    (LAB / "reflab_cmd.txt").write_text(f"padfile {path}\n")
    expect = sum(float(l.split()[1]) for l in script_lines if l.startswith("wait")) + \
        sum(float(l.split()[-1]) for l in script_lines if re.match(r"^[0-9a-f]{4} ", l))
    deadline = time.time() + expect * 1.5 + 120
    while time.time() < deadline:
        time.sleep(5)
        lines = session.read_text(encoding="utf8").splitlines()[start:]
        if any('"ev":"padend"' in l for l in lines):
            return [json.loads(l) for l in lines]
    raise SystemExit(f"lab padfile {tag} did not finish")


def sequences(records):
    """label -> [(t from label, (set, id) action, (bank, motion), frame)] at each action / motion change"""
    out, label, t0, prev = {}, None, 0, None
    for r in records:
        if r["ev"] == "hlabel":
            label, t0, prev = r["label"], r["t"], None
            out[label] = []
        elif r["ev"] == "hframe" and label is not None and r.get("l") == label:
            k = (tuple(r["a"]), tuple(r["m"]))
            if k != prev:
                out[label].append((round(r["t"] - t0, 3), tuple(r["a"]), tuple(r["m"]), r["f"]))
                prev = k
    return out


def node_action(n):
    acts = [p["action"] for p in n["procs"] if p["kind"] == "action"]
    return (acts[0] % 1000) if acts else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("wp")
    ap.add_argument("--rounds", type=int, default=5)
    ap.add_argument("--holds", default="0.6,1.6,3.2")
    a = ap.parse_args()
    fsm = json.loads((HUNTER / f"{a.wp}_fsm.json").read_text(encoding="utf-8"))
    # The hunter must already hold the weapon type: Player:ChangeWeapon crashes MHW inside a quest (2026-11-30), so
    # the swap is done in Astera first: mhwlab.py boot 0; mhwlab.py cmd hunterweapon <type> 1; mhwlab.py cmd quest 533
    (LAB / "reflab_cmd.txt").write_text("padhook\n")
    time.sleep(2)
    nodes = {n["id"]: n for n in fsm["nodes"]}
    holds = [float(x) for x in a.holds.split(",")]
    result_path = HUNTER / f"{a.wp}_explore.json"
    res = json.loads(result_path.read_text()) if result_path.exists() else {"actions": {}, "edges": {}, "tests": {}}
    # node id -> (recipe, arrival time)
    reached = {fsm["initial"]: ([], 0.0)}
    done = set()
    for rnd in range(1, a.rounds + 1):
        s, plan = Script(), {}
        for nid, (recipe, arrive) in sorted(reached.items()):
            if nid in done:
                continue
            done.add(nid)
            inputs = {}
            for l in nodes[nid]["links"]:
                st = pad_of(l["cond"]["props"]) if l["cond"] else None
                if st is not None:
                    inputs.setdefault(key_of(st), st)
            for k, st in inputs.items():
                for h in (holds if (st["hold"] or st["release"]) else [0]):
                    name = f"r{rnd}_n{nid}_{len(plan)}"
                    plan[name] = (nid, st, h)
                    # a held button must not land before the move it follows has begun (it would replace it)
                    add_test(s, name, recipe, arrive + (0.2 if recipe and (st["hold"] or st["release"]) else 0), st, h)
        if not plan:
            break
        print(f"round {rnd}: {len(plan)} tests from {len({p[0] for p in plan.values()})} nodes")
        seqs = sequences(run_lab(s.lines, f"{a.wp}_r{rnd}"))
        for name, (nid, st, h) in plan.items():
            seq = seqs.get(name, [])
            res["tests"][name] = {"from": nid, "input": key_of(st), "hold": h, "seq": seq}
            recipe, arrive = reached[nid]
            # the logged action the replay is in at "arrive" (FSM action numbers 1000+ are not the logged ids)
            known = res.get("node_actions", {}).get(str(nid))
            before = [e for e in seq if e[0] <= max(arrive - 0.01, 0.0)]
            here_id = known if known is not None else (before[-1][1][1] if before else None)
            # entry into this node in this replay: its action seen around the planned arrival
            entry = next((i for i, e in enumerate(seq) if e[1][1] == here_id and e[0] >= arrive - 0.3), None)
            if entry is None:
                continue
            t_in = seq[entry][0] if arrive > 0 else 0.0
            after = seq[entry:]
            for t, act, mot, frame in after:
                res["actions"].setdefault(str(act[1]), {"set": act[0], "motions": []})
                ms = res["actions"][str(act[1])]["motions"]
                if [list(mot), round(frame)] not in ms and len(ms) < 6:
                    ms.append([list(mot), round(frame)])
            # first action change after arriving = the link this input took
            nxt = next((e for e in after if e[1][1] != here_id and e[1][0] == 3), None)
            if not nxt:
                continue
            t, act, mot, frame = nxt
            # the link that input took: links of this node gated by the same pad input; several = disambiguated by
            # an FSM action number that is the logged id (< 1000) or one learned before
            cands = [l["to"] for l in nodes[nid]["links"] if l["cond"] and pad_of(l["cond"]["props"]) is not None
                     and key_of(pad_of(l["cond"]["props"])) == key_of(st)]
            learned = res.setdefault("fsm_action_ids", {})
            def logged_id(to):
                fa = next((p["action"] for p in nodes[to]["procs"] if p["kind"] == "action"), None)
                if fa is None:
                    return None
                return fa if fa < 1000 else learned.get(str(fa))
            def link_motion(c):  # a motion-only link node: known by the motion it plays
                return next((p["motion"] for p in nodes[c]["procs"] if p["kind"] == "link"), None)
            exact = [c for c in cands if logged_id(c) == act[1] or (logged_id(c) is None and link_motion(c) == mot[1])]
            # a candidate whose action number is known but differs is NOT the link taken (a gated move, e.g. a spirit
            # slash without gauge, falls back to another action); only an unknown-id candidate may be learned
            unknown = [c for c in cands if logged_id(c) is None and link_motion(c) is None]
            targets = exact or (unknown[:1] if len(unknown) == 1 else [])
            for tgt in targets:
                fa = next((p["action"] for p in nodes[tgt]["procs"] if p["kind"] == "action"), None)
                if fa is not None and fa >= 1000:
                    learned.setdefault(str(fa), act[1])
                res.setdefault("node_actions", {}).setdefault(str(tgt), act[1])
                res.setdefault("node_motions", {}).setdefault(str(tgt), [list(mot), round(frame)])
            for tgt in targets:
                ek = f"{nid}->{tgt}"
                prev = res["edges"].get(ek)
                if not prev or t - t_in < prev["at"]:
                    res["edges"][ek] = {"input": key_of(st), "at": round(t - t_in, 3), "motion": list(mot), "frame": frame,
                                        "hold": h}
                taps = [x for x in (t - 0.22, t - 0.12, t - 0.04) if x >= arrive + 0.02] or [arrive + 0.02]
                if st["hold"] or st["release"]:
                    new = recipe + [(arrive, {**st, "hold": False, "release": False}, h)]
                else:
                    new = recipe + [(x, st, 0.04) for x in taps]
                reached.setdefault(tgt, (new, t))
                # what follows by itself: a link node's successor; after a hold also the release (hammer charge)
                cur, last = tgt, (act, mot)
                for e in [e for e in after if e[0] > t]:
                    if (e[1], e[2]) == last or e[1][0] != 3:
                        continue
                    linked = link_motion(cur) is not None
                    nxt_nodes = [l["to"] for l in nodes[cur]["links"]]
                    if linked and len(nxt_nodes) == 1:
                        hit = nxt_nodes
                    elif st["hold"] or st["release"]:
                        hit = [c for c in nxt_nodes if logged_id(c) == e[1][1] or (link_motion(c) == e[2][1])]
                        if not hit and e[1][1] != 0:
                            open_ = [c for c in nxt_nodes if logged_id(c) is None and link_motion(c) is None]
                            ends = [l["to"] for l in nodes[cur]["links"] if (l["cond"] or {}).get("props") == ["アクション終了"]]
                            hit = [c for c in open_ if c in ends][:1]
                    else:
                        break
                    if not hit:
                        break
                    cur, last = hit[0], (e[1], e[2])
                    fa = next((p["action"] for p in nodes[cur]["procs"] if p["kind"] == "action"), None)
                    if fa is not None and fa >= 1000:
                        learned.setdefault(str(fa), e[1][1])
                    res.setdefault("node_actions", {}).setdefault(str(cur), e[1][1])
                    res.setdefault("node_motions", {}).setdefault(str(cur), [list(e[2]), round(e[3])])
                    if cur not in reached:
                        reached[cur] = (new, e[0])
        result_path.write_text(json.dumps(res, indent=1))
        print(f"  reached {len(reached)} of {len(nodes)} nodes, {len(res['actions'])} actions, {len(res['edges'])} edges")
    res["reached"] = {str(k): {"arrive": v[1], "recipe": [[t, key_of(st), sec] for t, st, sec in v[0]]} for k, v in reached.items()}
    result_path.write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
