"""MHW monster HP in Nightreign, relative as in MHW (owner 2026-11-30): Radobaan gets Magma Wyrm (Makar)'s HP and every
other imported MHW monster its MHW quest HP times the same factor. Owner chose real quest HP (each monster's first quest,
solo; tools/mhw/mhw_quest_hp.py -> data/mhw_quest_hp.json) over base HP, accepting the Master Rank extremes.

Writes
  * data/scaling.json characters["mhw.<key>"].effective_hp (the scaling build gives each NPC that pre-context HP);
  * bosses/MHW/<folder>/ai.json mhw.hp_base = the quest HP (the DLL's MHW damage unit = Nightreign damage / factor,
    so MHW's absolute flinch / break / anger values hold) and mhw.part_hp_mult = the quest's PartHP multiplier;
  * data/mhw_hp_scale.json {"factor": k}: MHW damage x k = Nightreign damage, read by the MHW weapon builds so a
    weapon takes as many hits as in MHW.

    tools/.venv/Scripts/python.exe tools/mhw/mhw_hp_scaling.py [--dry]
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/scaling"))
sys.path.insert(0, str(ROOT / "tools/poopreign"))

QUEST = ROOT / "data/mhw_quest_hp.json"
SCALING = ROOT / "data/scaling.json"
OUT = ROOT / "data/mhw_hp_scale.json"
ANCHOR_NPC = 49100120      # Nightreign's Magma Wyrm (Makar) NpcParam row, the scaling reference "Magma Wyrm"
ANCHOR_MONSTER = "radobaan"


def anchor_hp():
    import matches
    params = ROOT / "extracted/nightreign/params"
    table = lambda name: {r["id"]: r["fields"] for r in json.loads((params / f"{name}.json").read_text(encoding="utf-8"))["rows"]}
    return matches.effective_hp(table("NpcParam")[ANCHOR_NPC], table("SpEffectParam"))


def quest_data():
    return json.loads(QUEST.read_text(encoding="utf-8"))["monsters"]


def think_hp(key):
    """(hp_base, part_hp_mult) for build_mhw_enemy's think block, or None when the monster has no quest record."""
    if not QUEST.exists():
        return None
    q = quest_data().get(key)
    return (q["quest_hp"], q["part_hp_mult"]) if q and q.get("quest_hp") else None


def folders():
    out = {}
    for boss in (ROOT / "bosses/MHW").glob("*/boss.json"):
        rid = json.loads(boss.read_text(encoding="utf-8")).get("id", "")
        if rid.startswith("mhw."):
            out[rid[4:]] = boss.parent
    return out


def replace_block(text, name, value):
    """only the named top-level object is rewritten (one line per entry): the file's hand formatting stays"""
    start = text.index(f'"{name}": {{')
    i, depth = text.index("{", start), 0
    for j in range(i, len(text)):
        depth += {"{": 1, "}": -1}.get(text[j], 0)
        if depth == 0:
            break
    rows = [f"    {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}" for k, v in value.items()]
    out = text[:i] + "{\n" + ",\n".join(rows) + "\n  }" + text[j + 1:]
    json.loads(out)
    return out


def main():
    dry = "--dry" in sys.argv
    q = quest_data()
    makar = anchor_hp()
    k = makar / q[ANCHOR_MONSTER]["quest_hp"]
    print(f"Magma Wyrm (NpcParam {ANCHOR_NPC}) effective HP {makar:.1f}; Radobaan quest HP {q[ANCHOR_MONSTER]['quest_hp']} -> x{k:.4f}")
    scaling = json.loads(SCALING.read_text(encoding="utf-8"))
    chars = scaling.setdefault("characters", {})
    dirs = folders()
    for key, rec in sorted(q.items()):
        if key not in dirs or not rec.get("quest_hp"):
            print(f"  {key:14s} not imported - skipped")
            continue
        hp = round(rec["quest_hp"] * k)
        chars[f"mhw.{key}"] = {"effective_hp": hp, "evidence": (
            f"Owner 2026-11-30: Radobaan = Magma Wyrm's HP ({makar:.1f}), the rest relative as in MHW by real quest HP "
            f"(solo, {rec['quest']}: {rec['quest_hp']}) x {k:.4f}. tools/mhw/mhw_hp_scaling.py")}
        ai = dirs[key] / "ai.json"
        text = ai.read_text(encoding="utf-8")
        text, n = re.subn(r'("hp_base":\s*)[\d.]+(,\n)(\s*)(?:"part_hp_mult":\s*[\d.]+,\n\s*)?',
                          lambda m: f'{m.group(1)}{rec["quest_hp"]}{m.group(2)}{m.group(3)}"part_hp_mult": {rec["part_hp_mult"]},\n{m.group(3)}',
                          text, count=1)
        if n != 1:
            raise SystemExit(f"{ai}: no hp_base")
        json.loads(text)
        print(f"  {key:14s} quest {rec['quest_hp']:6d} part x{rec['part_hp_mult']:<5} -> Nightreign {hp:7d} HP")
        if not dry:
            ai.write_text(text, encoding="utf-8")
    if not dry:
        SCALING.write_text(replace_block(SCALING.read_text(encoding="utf-8"), "characters", chars), encoding="utf-8")
        OUT.write_text(json.dumps({"comment": "MHW damage x factor = Nightreign damage (Radobaan quest HP -> Magma Wyrm HP); "
                                              "tools/mhw/mhw_hp_scaling.py", "factor": round(k, 6),
                                   "anchor": {"npc": ANCHOR_NPC, "hp": round(makar, 3), "monster": ANCHOR_MONSTER,
                                              "quest_hp": q[ANCHOR_MONSTER]["quest_hp"]}}, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
