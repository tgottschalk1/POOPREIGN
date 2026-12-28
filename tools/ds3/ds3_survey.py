"""Evidence survey for adding a DARK SOULS III boss to data/ds3_roster.json (read-only; prints, writes nothing but caches).

    tools/.venv/Scripts/python.exe tools/ds3/ds3_survey.py <chr> [<chr>...]

Per character: placements (map, entity, NpcParam, think, goal, HP, area scaling), the goal chain (switch branches),
the Activate's HP / own-SpEffect / think conditions, clips whose TAE adds SpEffects (phase transitions), and the
placement map's event lines for the entity: HealthRatio triggers, boss bar, sound regions -> BGM ids.
"""
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bloodborne"))
import bb_ai  # noqa: E402
import ds3_ai  # noqa: E402
import ds3_extract  # noqa: E402
import ds3_params  # noqa: E402
from ds3_common import MIRROR, OUT, read_json  # noqa: E402


def evs(map_name):
    path = OUT / f"{map_name}.evs.py"
    if not path.exists():
        from soulstruct.darksouls3.events import EMEVD
        from soulstruct.darksouls3.events.emevd import decompiler, emedf
        from soulstruct.darksouls3.maps import constants
        original = constants.get_map_variable_name

        def safe_map_name(source):  # soulstruct 2.x knows no DLC maps (m51_01 cutscene moves): plain name instead of failing
            try:
                return original(source)
            except ValueError:
                return "m" + "_".join(f"{int(x):02d}" for x in source)
        decompiler.get_map_variable_name = emedf.get_map_variable_name = constants.get_map_variable_name = safe_map_name
        path.write_text(EMEVD.from_path(MIRROR / f"event/{map_name}.emevd.dcx").to_evs(), encoding="utf-8")
    return path.read_text(encoding="utf-8").splitlines()


def conditions(listing):
    """'GetHpRate <= 0.55'-style lines: each condition call followed by its comparison (constants resolved)."""
    lines = [l.split("] ", 1)[-1] for l in listing.splitlines() if "[?]" in l]
    out = []
    for i, l in enumerate(lines):
        m = re.match(r"SELF r(\d+) = r\d+\['(GetHpRate|HasSpecialEffectId|GetNpcThinkParamID|GetEventRequest|GetNumber)'\]", l)
        if not m:
            continue
        arg = next((re.match(r"LOADK r\d+ (.*)", x)[1] for x in lines[i + 1:i + 4] if x.startswith("LOADK")), "")
        cmp = next((x for x in lines[i + 1:i + 6] if re.match(r"(EQ|LT|LE|TEST) ", x)), "")
        out.append(f"{m[2]}({arg}) {cmp}")
    return sorted(set(out))


def survey(chr_id):
    ident = read_json(OUT / "identify/all.json")
    sounds = read_json(OUT / "identify/sound_regions.json")
    names = read_json(OUT / "identify/npc_names.json")
    npc = ds3_params.table("NpcParam")
    sp = ds3_params.table("SpEffectParam")
    places = [p for p in ident["placements"] if p["chr"] == chr_id]
    print(f"===== {chr_id}: {len(places)} placements")
    goals, maps = {}, set()
    for p in places:
        th = ident["think_params"].get(str(p["think_param"]), {})
        n = npc.get(p["npc_param"], {})
        scale = [(e, sp[e].get("maxHpRate")) for k, e in n.items() if k.lower().startswith("speffectid") and 7000 <= e < 8000 and e in sp]
        print(f"  {p['map']} {p['part']} entity {p['entity_id']} npc {p['npc_param']} '{names.get(str(p['npc_param']), '?')}' think "
              f"{p['think_param']} goal {th.get('battleGoalID')} hp {n.get('hp')} scaling {scale}")
        if th.get("battleGoalID"):
            goals.setdefault(th["battleGoalID"], p["map"])
        maps.add(p["map"])
    src = ds3_extract.extract(chr_id, sorted(goals))
    tae = read_json(src / "tae.json")
    for goal, gmap in goals.items():
        try:
            branches = ds3_ai.resolve(goal, gmap)
        except Exception as ex:  # noqa: BLE001
            print(f"  goal {goal}: {ex}")
            continue
        for name, path, why in branches:
            listing = ds3_ai.disassemble(path)
            print(f"  goal {goal} -> {name} ({path.parent.name}/{path.name}, {why})")
            funcs = bb_ai.functions(listing)
            print("     Activate conditions:", conditions(funcs.get("Activate", "")))
            special = sorted({int(float(x)) for x in re.findall(r"LOADK r\d+ (1[0-9]{3}\.0)\b", funcs.get("Activate", ""))})
            if special:
                print("     Activate 1xxx clip constants:", special)
    print("  clips adding SpEffects (66/67) at t<=2s:")
    for a in tae:
        effs = sorted({(str(e["params"].get("SpEffect ID")), round(e["start"], 2)) for e in a["events"] if e["type"] in (66, 67) and e["start"] <= 2})
        if effs and (a["id"] % 1000000 < 3000 or a["id"] % 1000000 >= 20000):
            print(f"     {a['id']}: {effs[:6]}")
    entities = {p["entity_id"] for p in places}
    for m in sorted(maps):
        if not (MIRROR / f"event/{m}.emevd.dcx").exists():
            continue
        lines = evs(m)
        regions = {r["entity_id"]: r["sound_id"] for r in sounds if r["map"] == m and r["sound_type"] == "6"}
        for i, line in enumerate(lines):
            if any(str(e) in line for e in entities) and re.search(r"HealthRatio|EnableBossHealthBar|ForceAnimation|SetSpEffect|AddSpEffect", line):
                print(f"  {m}:{i}: {line.strip()[:150]}")
            for rid, sid in regions.items():
                if str(rid) in line and ("SoundEvent" in line or "BossMusic" in line or "RunCommonEvent" in line):
                    print(f"  {m}:{i}: {line.strip()[:150]}   [region {rid} -> BGM {sid}]")


if __name__ == "__main__":
    for c in sys.argv[1:]:
        survey(c)
