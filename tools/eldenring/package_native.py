"""Assemble a PARTIAL original-native-AI import for every requested encounter.

This does not claim complete phase/event/audio integration. Existing native
combat rows are preserved; every imported NPC and behavior variation is isolated
from other rosters. Source attack rows absent from NR are translated and added.
No generic AI, animation table, replacement model or substitute VFX is used.
"""
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import struct

from archive import regulation
from convert_assets import convert_binder
from param_codec import schema_for, Table
from source_data import SourceParams
from lua50 import relocate_goals
from archive import dictionary
from soulstruct.containers import Binder
from binder_layout import aligned_bytes
from lua_bindings import build_bundle
from repair_combat import project_row
from effect_relocation import rules as effect_rules, project_effect

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "extracted/eldenring/integration"
SOURCE = ROOT / "extracted/eldenring/source/files"
PACKAGE = OUT / "package"
NPC_BASE = 1100000000


def sha(data):
    return hashlib.sha256(data).hexdigest()


def main():
    conversion = json.loads((OUT / "assets.json").read_text())
    if conversion["failures"]:
        raise ValueError("Character conversion failures must be resolved before packaging")
    models = conversion["model_map"]
    translated = json.loads((OUT / "params.json").read_text(encoding="utf-8"))
    base = Path(translated["base_regulation"])
    if sha(base.read_bytes()) != translated["base_sha256"]:
        raise ValueError("Combined regulation changed; refresh source parameter translation")
    binder = Binder.from_bytes(regulation(base.parent,"NR"))
    entries = {e.stem:e for e in binder.entries}
    source = SourceParams((ROOT / "extracted/eldenring/inspection/regulation.parambnd.dcx").read_bytes(),ROOT)
    tables, additions, retained = {}, [], []
    def table(name):
        if name not in tables:
            tables[name] = Table(entries[name].get_uncompressed_data(),schema_for(ROOT,"NR",name,int(binder.signature)))
        return tables[name]
    # Import only absent rows from the translated source. Never replace an
    # existing Nightreign/Sekiro/RoR2/Valheim row, even if ER used that ID first.
    for row in translated["rows"]:
        if row["param"] in ("NpcParam","BehaviorParam"):
            continue
        t = table(row["param"])
        if row["id"] in t.rows:
            raise ValueError("Append delta unexpectedly collides with the preserved base")
        body = bytes.fromhex(row["native_row_hex"])
        if len(body) != t.schema.size:
            raise ValueError("Translated parameter row has an invalid native size")
        t.rows[row["id"]] = body
        t.names[row["id"]] = b""
        t.unknown[row["id"]] = 0
        additions.append((row["param"],row["id"]))
    recipes = json.loads((ROOT / "content/eldenring/encounters.json").read_text(encoding="utf-8"))["encounters"]
    entry_ids = json.loads((ROOT / "content/eldenring/entry_actors.json").read_text())
    npc_donor = table("NpcParam").rows[46000000]
    behavior_donor = table("BehaviorParam").rows[0]
    variation_map, npc_map, think_map, unresolved_actors = {}, {}, {}, []
    used_goals = set()
    source_thinks = set()
    for info in translated["encounters"].values():
        for actor in info["actors"]:
            think = actor["think_param"]
            if think in source.table("NpcThinkParam").rows:
                source_thinks.add(think)
                goal = source.fields("NpcThinkParam",think)["battleGoalID"]
                if 100000 <= goal <= 999999:used_goals.add(goal)
    identities = json.loads((ROOT / "content/eldenring/runtime_ids.json").read_text())
    goal_map = {int(k): v for k, v in identities["battle_goals"].items()}
    logic_map = {int(k): v for k, v in identities["logic_goals"].items()}
    required_logics = {source.fields("NpcThinkParam", i)["logicId"] for i in source_thinks}
    if used_goals - goal_map.keys() or required_logics - logic_map.keys() - {0, -1}:
        raise ValueError("Source AI dependency has no reserved runtime ID")
    occupied_scripts = set(dictionary(ROOT, "NR"))
    for kind, mapping in (("battle", goal_map), ("logic", logic_map)):
        if any(f"/script/{new:06d}_{kind}.luabnd.dcx" in occupied_scripts for new in mapping.values()):
            raise ValueError("Reserved ER AI bundle collides with a native resource")
    logic_goal = logic_map[10000]
    ai_reports=[]
    for old,new,suffix in ([*( (a,b,"battle") for a,b in goal_map.items()),
                            *( (a,b,"logic") for a,b in logic_map.items())]):
        path=SOURCE / "script" / f"{old:06d}_{suffix}.luabnd.dcx"
        if not path.exists():raise FileNotFoundError(f"Original AI bundle missing: {path}")
        raw, edits = build_bundle(path, old, new, suffix, goal_map, logic_map)
        target=PACKAGE / "script" / f"{new:06d}_{suffix}.luabnd.dcx"
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(raw)
        ai_reports.append({"source_goal":old,"native_goal":new,"kind":suffix,"relocations":edits,
                           "original_instruction_bytes_retained":True})
    for old_id in sorted(source_thinks):
        if old_id<=1:continue
        fields=source.fields("NpcThinkParam",old_id)
        t=table("NpcThinkParam")
        values={n:v for n,v in fields.items() if n in t.schema.fields and t.schema.fields[n].kind!="dummy8"}
        values["battleGoalID"]=goal_map.get(fields["battleGoalID"],fields["battleGoalID"])
        values["logicId"] = logic_map.get(fields["logicId"], fields["logicId"])
        new_id=NPC_BASE+old_id
        if new_id in t.rows:raise ValueError("Reserved ER think ID already occupied")
        t.rows[new_id]=t.schema.encode(values,original=t.rows[46000000])
        t.names[new_id],t.unknown[new_id]=b"",0
        think_map[old_id]=new_id
        additions.append(("NpcThinkParam",new_id))
    for recipe in recipes:
        key = recipe["id"].split(".")[1]
        info = translated["encounters"][key]
        for actor in info["actors"]:
            if actor["model"] not in models:
                continue
            old_id = actor["npc_param"]
            if old_id not in source.table("NpcParam").rows:
                unresolved_actors.append({"encounter":recipe["id"],"actor":actor,
                                          "reason":"Original MSB refers to an absent source NPC row; no substitute created"})
                continue
            if old_id in npc_map:
                continue
            raw_source = source.fields("NpcParam",old_id)
            fields = {k.split("[")[0]:v for k,v in raw_source.items()}
            npc = table("NpcParam")
            values = {n:v for n,v in fields.items() if n in npc.schema.fields
                      and npc.schema.fields[n].kind != "dummy8" and not n.startswith(("unknown","unk_","pad","reserve"))}
            variation = fields["behaviorVariationId"]
            if variation not in variation_map:
                candidate = int(models[actor["model"]][1:]) // 10 * 100
                while candidate in variation_map.values() or any(
                        200000000+candidate*1000 <= i < 200000000+(candidate+1)*1000 for i in table("BehaviorParam").rows):
                    candidate += 1
                variation_map[variation] = candidate
            values["behaviorVariationId"] = variation_map[variation]
            # Map/world and character collision capsules are distinct fields
            # in BOTH ER and NR. Preserve each source field by its own name.
            for field in ("normalChangeTexChrId","normalChangeResouceId","normalChangeModelId","ghostModelId"):
                if field in values and f"c{values[field]:04d}" in models:
                    values[field] = int(models[f"c{values[field]:04d}"][1:])
            new_id = NPC_BASE + old_id
            if new_id in npc.rows:
                raise ValueError(f"Reserved ER NPC ID already occupied: {new_id}")
            npc.rows[new_id] = npc.schema.encode(values,original=npc_donor)
            npc.names[new_id],npc.unknown[new_id] = b"",0
            npc_map[old_id] = new_id
            additions.append(("NpcParam",new_id))
    for old_id,source_row in source.table("BehaviorParam").items():
        fields = source.fields("BehaviorParam",old_id)
        if fields["variationId"] not in variation_map:
            continue
        values = {n:v for n,v in fields.items() if n in table("BehaviorParam").schema.fields}
        values["variationId"] = variation_map[fields["variationId"]]
        # Some original aliases have a descriptive behaviorJudgeId that differs
        # from the lookup ID suffix. Preserve the actual row offset rather than
        # collapsing those distinct source bindings onto one metadata judge.
        row_id = old_id + (values["variationId"]-fields["variationId"])*1000
        target = table("BehaviorParam")
        body = target.schema.encode(values,original=behavior_donor)
        if row_id in target.rows:
            if target.rows[row_id] != body:
                raise ValueError(f"Behavior variation/judge collision: {row_id}")
            continue
        target.rows[row_id],target.names[row_id],target.unknown[row_id] = body,b"",0
        additions.append(("BehaviorParam",row_id))
    throw_rows=[]
    throws=table("ThrowParam")
    throw_donor=throws.rows[next(iter(throws.rows))]
    for old_id,_ in source.table("ThrowParam").items():
        fields=source.fields("ThrowParam",old_id)
        attacker,defender=f"c{fields['AtkChrId']:04d}",f"c{fields['DefChrId']:04d}"
        if attacker not in models and defender not in models:continue
        values={n:v for n,v in fields.items() if n in throws.schema.fields and throws.schema.fields[n].kind!="dummy8"}
        changed_id=old_id
        for field,model in (("AtkChrId",attacker),("DefChrId",defender)):
            if model in models:
                replacement=int(models[model][1:])
                changed_id+=(replacement-fields[field])*100
                values[field]=replacement
        if changed_id in throws.rows:raise ValueError(f"Imported throw key collides with an existing receiver: {changed_id}")
        throws.rows[changed_id]=throws.schema.encode(values,original=throw_donor)
        throws.names[changed_id],throws.unknown[changed_id]=b"",0
        additions.append(("ThrowParam",changed_id))
        throw_rows.append({"source":old_id,"destination":changed_id,"attacker":values["AtkChrId"],
                           "defender":values["DefChrId"],"original_animations_and_alignment":True})
    # ER receivers live in shared c0000 TAEs/divisions, not per-boss binders.
    # Stage them with player_receivers.py; never replace the shared player here.
    # Keep original character effects in their own relocated character banks.
    # Shared common-effect banks and existing character banks remain unchanged.
    fx_files = []
    for source_model,target_model in models.items():
        for path in (SOURCE / "sfx").glob("sfxbnd_"+source_model+"*.ffxbnd.dcx"):
            target = PACKAGE / "sfx" / ("sfxbnd_"+target_model+path.name[len("sfxbnd_"+source_model):])
            raw = path.read_bytes()
            converted,changes = convert_binder(raw,models)
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(converted)
            fx_files.append({"source":path.name,"destination":target.relative_to(PACKAGE).as_posix(),
                             "sha256":sha(converted),"source_effect_ids_retained":True})
    # Store the append delta as unencrypted native row bodies. The combined
    # regulation installer below can apply it to a fresh, unchanged base.
    combat = json.loads((ROOT / "content/eldenring/combat_ids.json").read_text())
    attack_map = {int(k): v for k, v in combat["attacks"].items()}
    bullet_map = {int(k): v for k, v in combat["bullets"].items()}
    for name, mapping in (("AtkParam_Npc", attack_map), ("Bullet", bullet_map)):
        target = table(name)
        for old, new in mapping.items():
            if new in target.rows:
                raise ValueError("Reserved ER combat row already occupied")
            values = project_row(source, target, name, old, attack_map, bullet_map)
            donor = target.rows.get(old, target.rows[next(iter(target.rows))])
            target.rows[new] = target.schema.encode(values, original=donor)
            target.names[new], target.unknown[new] = b"", 0
            additions.append((name, new))
    for name, key in additions:
        if name not in ("BehaviorParam", "Bullet"):
            continue
        target = table(name)
        values = target.schema.decode(target.rows[key])
        changed = {}
        if name == "BehaviorParam":
            mapping = attack_map if values["refType"] == 0 else bullet_map if values["refType"] == 1 else {}
            if values["refId"] in mapping:
                changed["refId"] = mapping[values["refId"]]
        else:
            for field, mapping in (("atkId_Bullet", attack_map), ("HitBulletID", bullet_map)):
                if values[field] in mapping:
                    changed[field] = mapping[values[field]]
        if changed:
            target.rows[key] = target.schema.encode(changed, original=target.rows[key])
    # Preserve reviewed source effect/VFX collisions without changing native
    # rows. The paired TAE caller relocation is applied by convert_binder.
    effects = effect_rules()
    for name, key in (("SpEffectParam", "effects"), ("SpEffectVfxParam", "vfx")):
        target = table(name)
        for old, new in effects[key].items():
            old = int(old)
            if new in target.rows:
                raise ValueError("Reserved original effect row already occupied")
            values = project_effect(source, target, name, old, effects)
            target.rows[new] = target.schema.encode(values, original=target.rows[old])
            target.names[new], target.unknown[new] = b"", 0
            additions.append((name, new))
    # DebugChrCreator does not carry the original MSB's permanent placement
    # SpEffectSets. Preserve the two reviewed sets in unused private NPC slots.
    for rule in json.loads((ROOT / "content/eldenring/map_effects.json").read_text())["actors"].values():
        target=table("NpcParam")
        npc=npc_map[rule["source_npc"]]
        current=target.schema.decode(target.rows[npc])[rule["field"]]
        if current not in (-1,rule["effect"]):
            raise ValueError("Original placement effect's private NPC slot is occupied")
        target.rows[npc]=target.schema.encode({rule["field"]:rule["effect"]},original=target.rows[npc])
    row_delta = [{"param":name,"id":key,"body":table(name).rows[key].hex()}
                 for name,key in sorted(set(additions))]
    (OUT / "native_delta.json").write_text(json.dumps({"base_sha256":translated["base_sha256"],
        "version":binder.signature,"rows":row_delta},indent=1)+"\n")
    catalog = []
    for recipe in recipes:
        key = recipe["id"].split(".")[1]
        info = translated["encounters"][key]
        actor = next(a for a in info["actors"] if a["entity_id"] == entry_ids[key])
        folder = Path("bosses/EldenRing") / key
        known = ["Original phase/event execution, cutscenes, arena-dependent helpers and Wwise audio are not integrated.",
                 "Existing shared native combat rows are retained where ER IDs collide; source differences are recorded.",
                 "Original AI/HKS common-function compatibility and native VFX/material loading are untested."]
        definition = {"id":recipe["id"],"display_name":recipe["name"],"source_game":recipe["category"],
            "kind":"boss","origin":"import","status":"PARTIAL_NATIVE_AI_UNTESTED","spawnable":False,
            "source_chr":actor["model"],"health_bar_name":recipe["name"],
            "spawn":{"model":models[actor["model"]],"npc_param":npc_map[actor["npc_param"]],
                     "think_param":think_map.get(actor["think_param"],actor["think_param"]),"chara_init_param":-1},
            "source_encounter":{"entry_entity":actor["entity_id"],"actors":info["actors"],
                 "npc_map":{str(a["npc_param"]):npc_map.get(a["npc_param"]) for a in info["actors"]},
                 "behavior_variations":variation_map},
            "notes":" ".join(known),"limitations":known,
            "test_arena":{"spawn_distance_m":max(12,source.fields("NpcParam",actor["npc_param"])["hitRadius"]*3)}}
        destination = PACKAGE / folder
        destination.mkdir(parents=True,exist_ok=True)
        (destination / "boss.json").write_text(json.dumps(definition,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
        catalog.append({"id":recipe["id"],"definition":(folder / "boss.json").as_posix(),
                        "spawnable":False,"status":"PARTIAL_NATIVE_AI_UNTESTED"})
    (OUT / "catalog.json").write_text(json.dumps({"entries":catalog},indent=2)+"\n")
    report = {"state":"PARTIAL_NATIVE_AI_PACKAGE_NOT_INSTALLED","npc_map":npc_map,"variation_map":variation_map,
              "think_map":think_map,"ai_goal_map":goal_map,"logic_goal":logic_goal,"logic_goal_map":logic_map,"original_ai":ai_reports,
              "source_throw_rows":throw_rows,"original_player_receivers":[],
              "player_receiver_dependency_manifest":"extracted/eldenring/integration/player_receivers.json",
              "unresolved_source_actors":unresolved_actors,
              "added_rows":len(row_delta),"effects":fx_files,"entries":catalog,
              "remaining":"No playable-complete status: original event phases, audio and conflict relocation remain incomplete"}
    (OUT / "native_package.json").write_text(json.dumps(report,indent=2)+"\n")
    print(f"Packaged {len(catalog)} partial encounter definitions, {len(row_delta)} native rows, {len(fx_files)} original effect banks",flush=True)


if __name__ == "__main__":
    main()
