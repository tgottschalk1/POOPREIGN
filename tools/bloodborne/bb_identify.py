"""Confirm each roster boss's source identity from the owner's dump: map placements -> NpcParam -> NpcThinkParam ->
battle goal, the English name, and (Bloodborne) the MoveParam locomotion animations.

    tools/.venv/Scripts/python.exe tools/bloodborne/bb_identify.py [keys...] [--game-dir DIR] [--roster FILE]

Writes extracted/bloodborne/identity.json {"models": {key: {...}}}. Per model the chosen placement is the one whose
NpcParam name matches the roster name (else the highest-HP placement), and the choice is labelled with its evidence;
every other placement stays listed. Alias-only roster ids become 'confirmed' only when a placement name matches.
"""
import argparse
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).parent))
from bb_common import OUT, characters, is_fixture, locate, nrtool, read_json, roster, write_json  # noqa: E402


def words(text):
    return {w for w in re.findall(r"[a-z]+", text.lower()) if len(w) > 2 and w not in ("the", "of", "and")}


def identify(m, raw, name_override=None):
    npcs = raw["npc_params"]
    thinks = raw["think_params"]
    wanted = words(name_override or m["name"])
    rows = []
    for p in raw["placements"]:
        npc = npcs.get(str(p["npc_param"]), {})
        names = [n.split(": ", 1)[-1] for n in (npc.get("name") or [])]
        think = thinks.get(str(p["think_param"]), {})
        rows.append({**p, "names": sorted(set(names)), "hp": npc.get("fields", {}).get("hp"),
                     "behavior_variation": npc.get("fields", {}).get("behaviorVariationId"),
                     "logic": think.get("logicId"), "battle_goal": think.get("battleGoalID"),
                     "name_match": bool(wanted and any(wanted <= words(n) or len(wanted & words(n)) >= 2 for n in names)),
                     "move": npc.get("move")})
    if not rows:
        return {"status": "NOT_PLACED", "placements": [], "note": f"no map places {characters(m)}"}
    matched = [r for r in rows if r["name_match"]]
    pool = matched or rows
    chosen = max(pool, key=lambda r: (r["chr"] == m["source"]["chr"], r["hp"] or 0))
    return {"status": "CONFIRMED" if matched else "UNCONFIRMED_NAME",
            "evidence": f"placement {chosen['map']}/{chosen['part']} named {chosen['names']}" if matched
                        else "no placement name matches the roster name; highest-HP placement chosen, review",
            "chr": chosen["chr"], "npc_param": chosen["npc_param"], "think_param": chosen["think_param"],
            "battle_goal": chosen["battle_goal"], "logic": chosen["logic"], "behavior_variation": chosen["behavior_variation"],
            "hp": chosen["hp"], "entity_id": chosen["entity_id"], "map": chosen["map"], "move": chosen["move"],
            "areas": sorted({r["map"][1:3] for r in rows}), "placements": rows}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("keys", nargs="*")
    p.add_argument("--game-dir")
    p.add_argument("--roster")
    a = p.parse_args()
    title, data = locate(a.game_dir)
    game = read_json(title / "FIXTURE.json").get("param_schema", "DS3") if is_fixture(title) else "BB"
    r = roster(a.roster)
    target = OUT / ("fixture/identity.json" if is_fixture(title) else "identity.json")
    result = read_json(target) if target.exists() else {"models": {}}
    result.update(source=str(data), schema=game)
    for m in r["models"]:
        if a.keys and m["key"] not in a.keys:
            continue
        raw_path = OUT / "identify" / f"{m['key']}.json"
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        nrtool("bb-identify", game, data, ",".join(characters(m)), raw_path, log=raw_path.with_suffix(".log"))
        info = identify(m, read_json(raw_path), m.get("identify_name"))
        result["models"][m["key"]] = info
        print(f"{m['key']}: {info['status']} {info.get('chr', '')} npc {info.get('npc_param', '-')} goal {info.get('battle_goal', '-')} "
              f"map {info.get('map', '-')} ({len(info['placements'])} placements)")
    write_json(target, result)
    print(f"-> {target}")


if __name__ == "__main__":
    main()
