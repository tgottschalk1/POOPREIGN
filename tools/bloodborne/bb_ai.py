"""Controller table (ai.json) from a Bloodborne battle goal, using the Sekiro deriver (tools/convert/sekiro_ai.py) for
acts, chains, approach distances, Activate weights and clip timing.

    tools/.venv/Scripts/python.exe tools/bloodborne/bb_ai.py <key> [--roster FILE] [--fixture]

Bloodborne-lineage goals (shared with DARK SOULS III) register their act functions as globals
('<Prefix>_<goal>_Act01' via SETGLOBAL) rather than Goal table fields; they are normalised to Act01.. here.
Locomotion comes from data, never from Sekiro id conventions, in this order, and every role records its evidence:
  1. the boss's MoveParam row (NpcParam.moveAnimId; bb_identify.py): stayId, walkF/B/L/R, dashF, turnL/trunR, largeTurnL/R
  2. reviewed roster overrides ("loco": {...})
  3. TAE evidence: the clip flagged 'Death State' (jump table) is the death clip
Missing roles stop the build with the list to review; nothing is guessed.
"""
import argparse
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "convert"))
import sekiro_ai  # noqa: E402
from bb_common import OUT, model, read_json, write_json  # noqa: E402

MOVE_ROLES = {"idle": "stayId", "walk": "walkF", "back": "walkB", "left": "walkL", "right": "walkR", "run": "dashF"}
MOVE_TURNS = {"left90": "turnL", "right90": "trunR", "left180": "largeTurnL", "right180": "largeTurnR"}


def functions(listing):
    """{'Activate': body, 'Act01': body, ...} from a lua50_dis listing (SETTABLE or SETGLOBAL closures)."""
    blocks = re.split(r"^(\s*)== function", listing, flags=re.M)
    main, protos = None, []
    for indent, body in zip(blocks[1::2], blocks[2::2]):
        depth = len(indent.replace("\n", "")) // 2
        if depth == 0:
            main = body
        elif depth == 1:
            protos.append(body)
    names = {}
    # Files that register several table goals (DS3 Massive Giant Slave: a switch + Default + Cathedral) also get every
    # method under 'GOAL_name:Method' and every act under '<prefix>:ActNN'; the plain names keep the first definition.
    registrations = [(r.start(), r[1]) for r in re.finditer(
        r"GETGLOBAL r\d+ 'RegisterTableGoal'\s*\n\s*\d+ \[\?\] GETGLOBAL r\d+ '(GOAL_\w+)'", main or "")]
    # a closure that captures upvalues is followed by MOVE / GETUPVAL pseudo-instructions before its assignment
    for m in re.finditer(r"CLOSURE r\d+ = proto (\d+)\s*\n(?:\s*\d+ \[\?\] (?:MOVE|GETUPVAL)[^\n]*\n)*"
                         r"\s*\d+ \[\?\] (?:SETTABLE r\d+\['(\w+)'\]|SETGLOBAL r\d+ '(\w+)')", main or ""):
        raw = m[2] or m[3]
        act = re.search(r"(?:^|_)(Act|Kengeki)(\d+)$", raw)
        name = f"{act[1]}{int(act[2]):02d}" if act else raw
        body = protos[int(m[1])]
        names.setdefault(name, body)
        if act:
            names.setdefault(f"{raw[:act.start()]}:{name}", body)
        elif m[2]:
            goal = next((g for pos, g in reversed(registrations) if pos < m.start()), None)
            if goal:
                names.setdefault(f"{goal}:{name}", body)
    return names


def tae_flags(tae):
    flags = {}
    for anim in tae:
        flags[anim["id"]] = {str(e["params"].get("Jump Table ID", "")) for e in anim["events"] if e["type"] == 0}
    return flags


def locomotion(clips, identity, overrides, tae):
    loco, evidence = {"turn": {}}, {}
    move = identity.get("move") or {}
    for role, field in MOVE_ROLES.items():
        v = move.get(field, -1)
        if isinstance(v, int) and v >= 0 and v in clips:
            loco[role], evidence[role] = v, f"MoveParam {identity.get('npc_param')}.{field}"
    for role, field in MOVE_TURNS.items():
        v = move.get(field, -1)
        if isinstance(v, int) and v >= 0 and v in clips:
            loco["turn"][role], evidence[f"turn.{role}"] = v, f"MoveParam.{field}"
    if "death" not in loco:
        deaths = sorted(a for a, f in tae_flags(tae).items() if a in clips and any("Death State" in x for x in f))
        if deaths:
            loco["death"], evidence["death"] = deaths[0], f"TAE 'Death State' jump table on {deaths}"
    for role, v in overrides.items():  # reviewed roster values win
        if role == "turn":
            loco["turn"].update(v)
            evidence.update({f"turn.{k}": "reviewed roster override" for k in v})
        else:
            loco[role], evidence[role] = v, "reviewed roster override"
    for role, fallback in (("run", "walk"), ("back", "walk"), ("left", "walk"), ("right", "walk"), ("dead", "death"),
                           ("posture_break", None)):
        if role not in loco and fallback and fallback in loco:
            loco[role], evidence[role] = loco[fallback], f"no source clip: uses {fallback}"
    for half, full in (("left180", "left90"), ("right180", "right90")):
        if half not in loco["turn"] and full in loco["turn"]:
            loco["turn"][half], evidence[f"turn.{half}"] = loco["turn"][full], f"no source clip: uses {full}"
    required = ["idle", "walk", "death"] + [f"turn.{t}" for t in ("left90", "right90")]
    missing = [r for r in required if (loco["turn"].get(r[5:]) if r.startswith("turn.") else loco.get(r)) is None]
    if "posture_break" not in loco:
        loco["posture_break"] = loco.get("idle")
        evidence["posture_break"] = "Bloodborne has no posture: stagger uses the source stagger clip set in the roster, else idle"
    return loco, evidence, missing


def build(key, roster_path=None, fixture=False):
    m = model(key, roster_path)
    base = OUT / ("fixture" if fixture else "")
    identity = read_json(base / "identity.json")["models"].get(m["key"], {})
    src = base / "src" / m["source"]["chr"]
    manifest = src / "export/clips/manifest.json"
    tae = read_json(src / "tae.json")
    clips = {c["anim_id"] for c in read_json(manifest)["clips"] if c["status"] == "ok"}
    goal = identity.get("battle_goal")
    dis = next((src / "ai").glob(f"*{goal}_battle_dis.txt"), None) if goal else None
    if dis is None:
        raise FileNotFoundError(f"{key}: battle goal {goal} not extracted (run bb_identify.py and bb_extract.py)")
    funcs = functions(dis.read_text(encoding="utf-8"))
    loco, evidence, missing = locomotion(clips, identity, m.get("loco", {}), tae)
    if missing:
        raise ValueError(f"{key}: locomotion roles without source evidence {missing}: add reviewed values as roster 'loco'")
    ai, loco = sekiro_ai.build(goal, manifest, 0, tae=tae, size=m["size"], funcs=funcs, loco=loco, source="tools/bloodborne/bb_ai.py")
    attack_clips = {a["id"] for a in tae if any(e["type"] in (1, 2, 304) for e in a["events"])}
    roles = {loco["idle"], loco["walk"], loco["run"], loco["death"], *loco["turn"].values()}
    # Reactions: clips the roster names, else non-attack, non-locomotion source clips outside the attack range.
    ai["reactions"] = sorted(m.get("reactions") or (c for c in clips if c not in attack_clips and c not in roles
                                                    and not 3000 <= c % 1000000 < 4000 and c % 1000000 >= 7000))
    ai["locomotion_evidence"] = evidence
    ai["source_functions"] = sorted(funcs)
    out = src / "ai.json"
    write_json(out, ai)
    heads = [k for k in ai["attacks"] if k.startswith("9")]
    print(f"{key}: goal {goal}: {len(heads)} acts, {len(ai['attacks'])} actions, {len(ai['reactions'])} reactions -> {out}")
    return ai, loco


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("key")
    p.add_argument("--roster")
    p.add_argument("--fixture", action="store_true")
    a = p.parse_args()
    build(a.key, a.roster, a.fixture)


if __name__ == "__main__":
    main()
