"""Summarize a DS1 character's extracted source evidence for import authoring (read-only).

    tools/.venv/Scripts/python.exe tools/ds1/source_summary.py <cXXXX> [battle goal id]

Reads extracted/ds1_expansion/source/<chr>/ (combat.json, tae.json, clips.json) and the battle script listing
extracted/ds1_expansion/source/<goal>_battle.txt. Prints: NPC rows (HP), clip list with durations / root motion,
TAE melee (type 1) and bullet (type 2) judges per clip with their windows, the source bullets (physics, sfx,
children), and per Act function the attack clips it plays plus the Activate distance thresholds / weight writes.
"""
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "extracted/ds1_expansion/source"


def main(chr_id, goal=None):
    base = SRC / chr_id
    combat = json.loads((base / "combat.json").read_text(encoding="utf-8"))
    print("== NPC variants")
    for vid, v in (combat.get("npc_variants") or {}).items():
        print(f"  {vid}: hp {v.get('hp')} think {v.get('aiThinkId')} behVar {v.get('behaviorVariationId')} "
              f"radius {round(v.get('hitRadius', 0), 2)} height {round(v.get('hitHeight', 0), 2)} poise {v.get('superArmorDurability')}")
    clips = json.loads((base / "clips.json").read_text(encoding="utf-8"))
    clips = clips if isinstance(clips, list) else clips.get("clips", [])
    print("== clips (id duration rootmotion)")
    print("  " + "  ".join(f"{c['id']}:{round(c['duration'], 2)}" + (f"/rm{[round(x, 1) for x in c['root_motion_delta'][:3]]}" if c.get('root_motion_delta') and any(abs(x) > .05 for x in c['root_motion_delta'][:3]) else "") for c in clips))
    tae = json.loads((base / "tae.json").read_text(encoding="utf-8"))
    print("== TAE attack events (clip: type judge start-end dummy enable)")
    for a in tae:
        evs = []
        for e in a["events"]:
            if e["type"] in (1, 2):
                p = e["params"]
                j = p.get("Behavior Judge ID")
                if j is None:
                    continue
                evs.append(f"{'M' if e['type'] == 1 else 'B'}{j}@{round(e['start'], 2)}-{round(e['end'], 2)}"
                           + (f"/d{p.get('Dummy Poly ID')}" if p.get('Dummy Poly ID') not in (None, '-1') else "")
                           + ("" if str(p.get("Enable", "True")) == "True" else "(off)"))
        if evs:
            print(f"  {a['id']}: {' '.join(evs)}")
    deps = combat.get("projectile_dependencies", {})
    if deps.get("bullets"):
        print("== bullets")
        for k, v in sorted(deps["bullets"].items()):
            print(f"  {k}: atk {v['atkId_Bullet']} sfx {v['sfxId_Bullet']}/{v['sfxId_Hit']} life {round(v['life'], 2)} "
                  f"v {v['initVellocity']} r {round(v['hitRadius'], 2)}->{round(v.get('hitRadiusMax', -1), 2)} n {v['numShoot']} "
                  f"int {round(v['shootInterval'], 3)} child {v['HitBulletID']} grav {v['gravityInRange']} homing {v['homingAngle']} "
                  f"pen {v['isPenetrate']} map {v['isPenetrateMap']} sp {[v.get(f'spEffectId{i}') for i in range(5) if v.get(f'spEffectId{i}')]}"
                  f"{' shooterSp ' + str(v['spEffectIDForShooter']) if v.get('spEffectIDForShooter') else ''}")
    behaviors = combat.get("behaviors", {})
    refs = defaultdict(list)
    for b in behaviors.values():
        refs[b["behaviorJudgeId"]].append(f"{'atk' if b['refType'] == 0 else 'bullet' if b['refType'] == 1 else 'sp'}{b['refId']}")
    print("== behavior judges -> refs")
    print("  " + "  ".join(f"{j}:{','.join(r)}" for j, r in sorted(refs.items())))
    goal = goal or (next(iter(combat.get("npc_variants", {}).values()), {}).get("aiThinkId"))
    listing = SRC / f"{goal}_battle.txt"
    if not listing.exists():
        print(f"(no battle listing {listing.name})")
        return
    text = listing.read_text(encoding="utf-8", errors="replace")
    print(f"== battle {goal}: functions")
    for m in re.finditer(r"constants: (\[.*?\])\n", text):
        consts = m.group(1)
        nums = [float(x) for x in re.findall(r"(?<![\w'])(\d{4}\.0)(?![\w'])", consts)]
        attacks = sorted({int(x) for x in nums if 3000 <= x < 4000})
        name = re.findall(r"'([A-Za-z0-9_]+_(?:Act\d+|Activate|Turn|ActAfter\w*|Interupt|Update))'", consts)
        goals = re.findall(r"'(GOAL_COMMON_\w+)'", consts)
        if attacks or goals:
            print(f"  attacks {attacks} goals {sorted(set(goals))[:6]} timers {'SetTimer' in consts}")
    act = re.search(r"Battle_Activate.*?(?=\n\s*function|\Z)", text, re.S)
    sets = re.findall(r"SETTABLE r2\[(\d+)\.0\] = (\d+)\.0", text)
    lts = re.findall(r"LE not ([\d.]+) vs r\d+|LT not ([\d.]+) vs r\d+", text)
    print(f"== Activate weight writes (act index = weight), in order: {' '.join(f'{a}={w}' for a, w in sets[:120])}")
    print(f"== distance thresholds seen: {sorted({float(a or b) for a, b in lts})[:30]}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
