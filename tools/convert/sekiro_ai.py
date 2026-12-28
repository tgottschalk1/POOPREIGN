"""Derive an import-table controller config from an actual Sekiro battle goal (Lua 5.0 bytecode).

    python sekiro_ai.py <goal id> <clip manifest.json> <group> <out ai.json> [--extra-groups 100,200]

Sekiro battle goals are regular: Activate() writes act weights (SETTABLE weights[n] = w) in distance/HP
branches, and each ActNN() approaches to a constant distance ("K - GetMapHitRadius(SELF)") then issues an
ordered chain of attack animations (AttackTunableSpin -> ComboRepeat -> ComboFinal). This reads those facts from
the disassembly (lua50_dis.py), never guesses animation ids, and only keeps clips that were actually converted.
Static weights are the maximum each act receives in any Activate branch: the runtime HP/flag conditions of the
source script are approximated, which is recorded in the output comment.
"""
import argparse
from collections import defaultdict
import glob
import json
from pathlib import Path
import math
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
AI_DIR = ROOT / "extracted/sekiro/ai_all"


def disassemble(goal):
    out = AI_DIR / f"{goal}_dis.txt"
    if not out.exists():
        matches = sorted(glob.glob(str(AI_DIR / f"*/{goal}_battle.lua")))
        if not matches:
            raise FileNotFoundError(f"battle goal {goal} not found in extracted/sekiro/ai_all (run sekiro_extract.py --ai)")
        subprocess.run([sys.executable, str(ROOT / "tools/convert/lua50_dis.py"), matches[0], str(out)], check=True)
    return out.read_text()


def functions(listing):
    """main + depth-1 protos in order (proto index == order of appearance at depth 1)."""
    blocks = re.split(r"^(\s*)== function", listing, flags=re.M)
    main, protos = None, []
    # re.split with a group yields [pre, indent, body, indent, body, ...]
    for indent, body in zip(blocks[1::2], blocks[2::2]):
        depth = len(indent.replace("\n", "")) // 2
        if depth == 0:
            main = body
        elif depth == 1:
            protos.append(body)
    names = {}
    for proto, name in re.findall(r"CLOSURE r\d+ = proto (\d+)\s*\n\s*\d+ \[\?\] SETTABLE r\d+\['(\w+)'\]", main or ""):
        names[name] = protos[int(proto)]
    return names


def parse_act(body):
    anims = []
    for value in numbers(r"LOADK r\d+ (-?\d+\.\d+)\s*$", body.replace("\r", "")) if False else \
            [float(v) for v in re.findall(r"LOADK r\d+ (-?\d+(?:\.\d+)?)\s*$", body, re.M)]:
        if 3000 <= value < 4000 and value == int(value):
            if not anims or anims[-1] != int(value):
                anims.append(int(value))
    distance = None
    match = re.search(r"SUB r\d+ = (-?\d+(?:\.\d+)?) , r\d+", body)
    if match:
        distance = float(match[1])
    return anims, distance


def parse_weights(body):
    weights = defaultdict(float)
    per_register = defaultdict(int)
    rows = re.findall(r"SETTABLE (r\d+)\[(\d+)\.0\] = (-?\d+(?:\.\d+)?)", body)
    for register, _, _ in rows:
        per_register[register] += 1
    if not per_register:
        return {}
    table = max(per_register, key=per_register.get)
    for register, act, weight in rows:
        if register == table:
            weights[int(act)] = max(weights[int(act)], float(weight))
    return dict(weights)


def clip(clips, group, logical, extra_groups=(), fallback=True):
    # Locomotion may fall back to group 0; attacks never cross weapon groups (a missing clip there is a TAE alias).
    for g in (group, *extra_groups, *((0,) if fallback else ())):
        if g * 1000000 + logical in clips:
            return g * 1000000 + logical
    return None


def first(clips, group, logicals, extra_groups=()):
    # The variant's own group wins over every fallback logical id (Taro bell: its group-200 walk, not group-0 run):
    # cross-group clips leave group-specific props (the bell rope) at their reference pose.
    for g in (group, *extra_groups, 0):
        for logical in logicals:
            if g * 1000000 + logical in clips:
                return g * 1000000 + logical
    return None


def clip_timing(manifest_dir, tae_by_id, anim, size):
    """(reach, first hit time, AI cancel time) from the original clip: root-motion travel until the first hit plus
    weapon reach; cancel = Sekiro's 'AI Attack Anim Cancel' jump table (86) or continuation flag (23)."""
    events = tae_by_id.get(anim, {}).get("events", [])
    hits = [e["start"] for e in events if e["type"] in (1, 2, 304)]
    first_hit = min(hits) if hits else None
    cancel = [e["start"] for e in events if e["type"] == 0 and str(e["params"].get("Jump Table ID", "")).split("(")[0] in ("86",)]
    cont = [e["start"] for e in events if e["type"] == 0 and str(e["params"].get("Jump Table ID", "")).split("(")[0] in ("23",)]
    travel = 0.0
    try:
        data = json.loads((manifest_dir / f"{anim}.json").read_text())
        samples = data.get("root_motion", {}).get("samples", [])
        if samples:
            t = first_hit if first_hit is not None else data["duration"]
            i = min(len(samples) - 1, int(round(t / max(data["duration"], 1e-3) * (len(samples) - 1))))
            travel = math.hypot(samples[i][0] - samples[0][0], samples[i][2] - samples[0][2])
    except FileNotFoundError:
        pass
    weapon = 2.0 if size == "human" else 3.5
    return travel + weapon, first_hit, (min(cancel) if cancel else (min(cont) if cont else None))


def locomotion(clips, group, extra=()):
    f = lambda *ids: first(clips, group, ids, extra)
    loco = {
        "idle": f(400000, 0, 200000),
        "walk": f(405000, 5000, 105000, 205000),
        "run": f(205000, 405010, 405000),
        "back": f(405001, 405000),
        "left": f(405002, 405000),
        "right": f(405003, 405000),
        "turn": {"left90": f(405400, 5400, 105400), "right90": f(405401, 5401, 105401),
                 "left180": f(405402, 5402, 105402), "right180": f(405403, 5403, 105403)},
        # Bosses have no ordinary death: they fall to their final deathblow receiver clip.
        "death": f(10000, 10010, 12900, 12110, 12001, 12000),
        "dead": f(10001, 10000, 12900, 12110, 12001, 12000),
        "posture_break": f(8300, 8301, 8400, 8000),
    }
    # Mounted/creature rigs (Gyoubu: 5000/5010 + turns only) have no run/back/strafe: reuse the forward walk.
    for key in ("run", "back", "left", "right"):
        if loco[key] is None:
            loco[key] = loco["walk"]
    missing = [k for k, v in loco.items() if v is None] + [k for k, v in loco["turn"].items() if v is None]
    if missing:
        raise ValueError(f"group {group}: no source clip for {missing}")
    return loco


def build(goal, manifest, group, extra_groups=(), distance_offset=0.0, tae=None, size="human", funcs=None, loco=None, source="sekiro_ai.py"):
    """funcs / loco: another source's goal functions ({'Activate': body, 'Act01': body, ...}) and reviewed locomotion
    (tools/bloodborne/bb_ai.py); by default the Sekiro goal is disassembled and Sekiro clip conventions are used."""
    clips = {c["anim_id"] for c in json.loads(Path(manifest).read_text())["clips"] if c["status"] == "ok"}
    manifest_dir = Path(manifest).parent
    tae_by_id = {a["id"]: a for a in (tae or [])}
    if funcs is None:
        funcs = functions(disassemble(goal))
    weights = parse_weights(funcs.get("Activate", ""))
    if loco is None:
        loco = locomotion(clips, group, extra_groups)
    attacks, heads, evidence = {}, {}, {}
    for name, body in sorted(funcs.items()):
        m = re.fullmatch(r"(Act|Kengeki)(\d+)", name)
        if not m:
            continue
        number = int(m[2]) + (500 if m[1] == "Kengeki" else 0)
        anims, distance = parse_act(body)
        chain = [c for c in (clip(clips, group, a, extra_groups, fallback=group == 0) for a in anims) if c is not None]
        # Many Activate weights are computed into registers (weights[n] = r13); a zero parse is not "unused".
        weight = weights.get(number, 0) if m[1] == "Act" else 0
        if weight <= 0:
            weight = 60 if m[1] == "Act" else 30  # deflect-response (Kengeki) moves: less frequent
        evidence[name] = {"anims": anims, "distance": distance, "weight": weight, "converted": chain}
        if not chain:
            continue
        rm_reach, first_hit, cancel = clip_timing(manifest_dir, tae_by_id, chain[0], size)
        reach = max(1.0, min(max(distance or 0.0, rm_reach), 30.0))
        head = 900000 + number * 10
        attacks[str(head)] = {"animation": chain[0], "min": round(reach * 0.35, 2) if rm_reach >= 6 else 0, "max": round(reach, 2)}
        if first_hit is not None:
            attacks[str(head)]["track_until"] = round(min(first_hit, 1.5), 3)
        if cancel is not None:
            attacks[str(head)]["cancel_at"] = round(cancel, 3)
        if len(chain) > 1:
            follow = []
            for c in chain[1:]:
                key = str(800000 + (c % 1000000) + (c // 1000000) * 10000)
                follow_attack = {"animation": c, "min": 0, "max": 99}
                _, fh, fc = clip_timing(manifest_dir, tae_by_id, c, size)
                if fh is not None:
                    follow_attack["track_until"] = round(min(fh, 1.0), 3)
                if fc is not None:
                    follow_attack["cancel_at"] = round(fc, 3)
                attacks.setdefault(key, follow_attack)
                follow.append(int(key))
            # Source ComboRepeat/ComboFinal always continue unless interrupted; one branch with the full chain.
            attacks[str(head)]["combo_branches"] = [{"chance": 100, "clips": follow}]
            attacks[str(head)]["combo_require_range"] = False
        # Source "forced" acts use weights up to 1e9; cap so band totals stay within the controller's int32 range.
        heads[head] = (int(min(weight, 1000)), reach)
    if not heads:
        raise ValueError(f"goal {goal}: no act with converted attack clips and positive weight")
    bands = []
    for minimum in (10.0, 6.0, 3.0, 0.0):
        band = {str(h): w * (3 if minimum > 0 and reach >= minimum else 1) for h, (w, reach) in heads.items()}
        bands.append({"min_dist": minimum, "weights": band})
    reactions = sorted(c for c in clips if c // 1000000 in (group, 0) and 8000 <= c % 1000000 < 9000)
    ai = {
        "comment": f"Generated by {source} from original battle goal {goal}: act chains/approach distances/Activate weights "
                   "(max over branches; source HP/flag/target-state conditions, guard, deflect and interrupts approximated).",
        "source_goal": goal, "source_group": group,
        "idle": loco["idle"], "death": loco["death"], "walk": loco["walk"], "run": loco["run"],
        "run_distance": 9.0, "turn_speed_deg": 120.0, "turn": loco["turn"],
        "attacks": attacks, "bands": bands,
        "reposition_odds": {str(h): 8 for h in heads},
        "reposition": {"step_back": loco["back"], "step_back_weight": 10, "strafe_left": loco["left"], "strafe_right": loco["right"],
                       "strafe_weight": 20, "strafe_time": 1.2, "leave": loco["back"], "leave_weight": 0, "leave_time": 1.0},
        "track_time": 0.5, "recover_time": [0.0, 0.25],
        "reactions": reactions,
        "distance_offset_m": distance_offset,
        "source_acts": evidence,
    }
    return ai, loco


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("goal", type=int)
    p.add_argument("manifest")
    p.add_argument("group", type=int)
    p.add_argument("out")
    p.add_argument("--extra-groups", default="")
    a = p.parse_args()
    extra = tuple(int(x) for x in a.extra_groups.split(",") if x)
    ai, _ = build(a.goal, a.manifest, a.group, extra)
    Path(a.out).write_text(json.dumps(ai, indent=2))
    print(f"{a.out}: {len([k for k in ai['attacks'] if k.startswith('9')])} source acts, {len(ai['attacks'])} actions")
