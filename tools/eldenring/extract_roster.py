"""Extract all 21 original ER encounters into ignored local staging.

This is asset/data processing only. It never launches a game, executes an
encounter, builds the DLL, writes mod/, or changes the shared Boss Lab catalog.
Source resources are not considered Nightreign-compatible merely because they
can be extracted. See the emitted per-encounter blockers before installation.
"""
import argparse
from collections import defaultdict, deque
import json
from pathlib import Path
import re

from archive import Archive, dictionary, regulation
from source_data import SourceParams, character_records, json_value, row_fields
from soulstruct.eldenring.events.emevd import EMEVD

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "extracted/eldenring"


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(json_value(value), indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


def scan_maps(archive, paths, models):
    """Inspect source map placements, including outdoor DLC arenas."""
    result, failures = {}, []
    for path in sorted(set(paths)):
        if not re.fullmatch(r"/map/mapstudio/m\d\d_\d\d_\d\d_\d\d\.msb\.dcx", path) or path.endswith("_99.msb.dcx"):
            continue
        cache = OUT / "map_index" / (Path(path).name + ".json")
        try:
            cached = json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else None
            if isinstance(cached, dict) and cached.get("archive_headers") == archive.header_hashes:
                records = cached["characters"]
            else:
                records = character_records(archive.read(path))
                write_json(cache, {"archive_headers": archive.header_hashes, "characters": records})
            if any(r["model"] in models for r in records):
                result[Path(path).name.split(".")[0]] = records
        except Exception as exc:
            failures.append({"path": path, "error": str(exc)})
    return result, failures


def event_graph(raw, characters, seed_models):
    """Read original instructions and conservatively trace actor dependencies.

    Full original EMEVD remains staged. The selected graph is an inspection
    aid, not a rewritten/relocated script or an interpreter.
    """
    script = EMEVD.from_bytes(raw)
    actors = {r["entity_id"]: r for r in characters
              if r["entity_id"] not in (0, 0xffffffff) and not 10000 <= r["entity_id"] < 10010}
    entities = {e for e, r in actors.items() if r["model"] in seed_models}
    selected = set()
    changed = True
    while changed:
        changed = False
        for key, event in script.events.items():
            values = {arg for ins in event.instructions for arg in ins.args_list if type(arg) is int}
            if key not in (0, 50) and (key in selected or values & entities):
                before = len(selected), len(entities)
                selected.add(key)
                selected.update(c for ins in event.instructions
                                if (c := ins.get_called_event()) in script.events and c not in (0, 50))
                entities.update(values & actors.keys())
                changed |= before != (len(selected), len(entities))
    event_rows = {}
    for key in sorted(selected):
        event = script.events[key]
        event_rows[key] = {
            "restart_type": int(event.on_rest_behavior),
            "instructions": [{"bank": ins.category, "index": ins.index,
                              "format": ins.display_args_fmt, "args": ins.args_list,
                              "layers": repr(ins.event_layers) if ins.event_layers is not None else None,
                              "parameter_replacements": [
                                  {"write_offset": x.write_offset, "read_offset": x.read_offset,
                                   "size": x.size, "unknown": x.unknown}
                                  for x in ins.event_arg_replacements]}
                             for ins in event.instructions],
        }
    return {"actors": [actors[e] for e in sorted(entities)], "events": event_rows,
            "all_event_ids": list(script.events)}, script


def dependency_rows(params, roots):
    """Follow explicit PARAMMETA references, retaining unresolved references.

    Dynamic TAE/Lua/EMEVD references are tracked separately; PARAMMETA closure
    alone is not a claim of complete attack dependencies.
    """
    pending = deque(sorted(roots))
    exported, unresolved, seen = defaultdict(dict), [], set()
    while pending:
        table, row_id = pending.popleft()
        if (table, row_id) in seen:
            continue
        seen.add((table, row_id))
        try:
            row = params.table(table)[row_id]
            fields = row_fields(row)
        except Exception as exc:
            unresolved.append({"table": table, "id": row_id, "reason": str(exc)})
            continue
        exported[table][row_id] = {"name": row.Name, "fields": fields}
        normalized = {k.split("[")[0]: v for k, v in fields.items()}
        meta = params.metadata(table)
        if meta is None:
            unresolved.append({"table": table, "id": row_id, "reason": "No PARAMMETA reference schema"})
            continue
        for node in meta:
            if "Refs" not in node.attrib or node.tag not in normalized:
                continue
            value = normalized[node.tag]
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                continue
            for ref in node.attrib["Refs"].split(","):
                match = re.fullmatch(r"(\w+)(?:\((\w+)=(-?\d+)\))?", ref)
                if match is None:
                    unresolved.append({"table": table, "id": row_id, "field": node.tag,
                                       "reference": ref, "reason": "Unsupported reference expression"})
                    continue
                target, condition, expected = match.groups()
                if condition is not None and normalized.get(condition) != int(expected):
                    continue
                if table == "BehaviorParam" and target == "AtkParam_Pc":
                    continue  # Same refType=0 encoding; this is the NPC table.
                if target not in params.entries:
                    unresolved.append({"table": table, "id": row_id, "field": node.tag,
                                       "reference": ref, "reason": "Referenced table not present"})
                    continue
                try:
                    exists = value in params.table(target).rows
                except Exception as exc:
                    unresolved.append({"table": target, "id": value, "reason": str(exc)})
                    continue
                if exists:
                    pending.append((target, value))
                elif value != 0:  # zero commonly encodes an absent reference
                    unresolved.append({"table": table, "id": row_id, "field": node.tag,
                                       "target": target, "value": value, "reason": "Source row absent"})
    return dict(exported), unresolved


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game-dir", type=Path, default=Path(
        "C:/Program Files (x86)/Steam/steamapps/common/ELDEN RING/Game"))
    args = parser.parse_args()
    recipes = json.loads((ROOT / "content/eldenring/encounters.json").read_text(encoding="utf-8"))["encounters"]
    source = Archive(args.game_dir, "eldenring.exe", OUT / "archives")
    paths = sorted(set(p for p in dictionary(ROOT) if source.has(p)))
    native_paths = set(dictionary(ROOT, "NR"))
    params = SourceParams(regulation(args.game_dir), ROOT)
    all_models = {m for r in recipes for m in r["models"]}
    maps, scan_failures = scan_maps(source, paths, all_models)
    write_json(OUT / "source/map_scan_failures.json", scan_failures)
    print(f"Source placements: {len(maps)} maps; {len(scan_failures)} map records could not be read", flush=True)

    # Index by the actual behavior variation field, not an assumed ID prefix.
    behaviors = defaultdict(list)
    for row_id, row in params.table("BehaviorParam").items():
        behaviors[row_fields(row)["variationId"]].append(row_id)
    extracted = {}
    tae_index_path = OUT / "source/tae/index.json"
    tae_index = ({r["model"]: r for r in json.loads(tae_index_path.read_text(encoding="utf-8"))["models"]}
                 if tae_index_path.exists() else {})

    def extract(path):
        if path not in extracted:
            item = source.extract(path, OUT / "source/files")
            item["native_path_collision"] = path in native_paths
            extracted[path] = item
        return extracted[path]

    summaries = []
    for recipe in recipes:
        key = recipe["id"].split(".", 1)[1]
        folder = OUT / "source/encounters" / key
        model_set = set(recipe["models"])
        chosen_maps = {m: records for m, records in maps.items()
                       if any(r["model"] in model_set for r in records)}
        event_data, event_failures, actors, event_effects, cutscenes = {}, [], [], set(), set()
        for map_id, records in chosen_maps.items():
            extract(f"/map/mapstudio/{map_id}.msb.dcx")
            seed_actors = [r for r in records if r["model"] in model_set]
            actors.extend(seed_actors)
            event_maps = {map_id} if source.has(f"/event/{map_id}.emevd.dcx") else set()
            # Outdoor bosses can be placed in a coarse _01/_02 MSB while their
            # scripts use the full-resolution tile encoded in the entity ID.
            for actor in seed_actors:
                entity = actor["entity_id"]
                if entity // 100000000 in (10, 20):
                    world = 60 if entity // 100000000 == 10 else 61
                    event_maps.add(f"m{world}_{entity // 1000000 % 100:02d}_{entity // 10000 % 100:02d}_00")
            if not event_maps:
                event_failures.append({"map": map_id, "reason": "No source EMEVD located"})
            for event_map in sorted(event_maps):
                ep = f"/event/{event_map}.emevd.dcx"
                if not source.has(ep):
                    event_failures.append({"map": event_map, "reason": "No source EMEVD located"})
                    continue
                raw = source.read(ep)
                extract(ep)
                try:
                    graph, script = event_graph(raw, records, model_set)
                    event_data[event_map] = graph
                    actors.extend(graph["actors"])
                    for event in graph["events"].values():
                        for ins in event["instructions"]:
                            if ins["bank"] == 2002 and ins["args"] and type(ins["args"][0]) is int and ins["args"][0] > 0:
                                cutscenes.add(ins["args"][0])
                            if ins["bank"] == 2004 and ins["index"] in (8, 21) and len(ins["args"]) >= 2:
                                effect = ins["args"][1]
                                if effect in params.table("SpEffectParam").rows:
                                    event_effects.add(effect)
                    (folder / "events").mkdir(parents=True, exist_ok=True)
                    (folder / "events" / f"{event_map}.numeric.txt").write_text(script.to_numeric(), encoding="utf-8")
                except Exception as exc:
                    event_failures.append({"map": event_map, "reason": str(exc)})
        write_json(folder / "events.json", event_data)
        write_json(folder / "event_failures.json", event_failures)
        actors = list({(a["model"], a["entity_id"], a["name"]): a for a in actors}.values())
        model_set.update(r["model"] for r in actors)
        model_set.update(recipe.get("resource_models", []))
        roots = set()
        npc_ids = {r["npc_param"] for r in actors if r["npc_param"] > 0}
        think_ids = {r["think_param"] for r in actors if r["think_param"] > 0}
        # Retain all source variants as well as the precise placed rows. Variants
        # are source data, not automatically new playable phases.
        for name, ids in (("NpcParam", npc_ids), ("NpcThinkParam", think_ids)):
            ids.update(i for i in params.table(name).keys()
                       if i >= 10000 and f"c{i // 10000:04d}" in recipe["models"])
            roots.update((name, i) for i in ids)
        roots.update(("SpEffectParam", i) for i in event_effects)
        for model in model_set:
            roots.update(("SpEffectParam", i) for i in tae_index.get(model, {}).get("speffect_ids", [])
                         if i in params.table("SpEffectParam").rows)
        for row_id in npc_ids:
            if row_id not in params.table("NpcParam").rows:
                continue
            variation = params.fields("NpcParam", row_id)["behaviorVariationId"]
            roots.update(("BehaviorParam", i) for i in behaviors[variation])
            for field in ("normalChangeTexChrId", "normalChangeModelId", "normalChangeResouceId"):
                resource_id = params.fields("NpcParam", row_id).get(field, -1)
                if 0 < resource_id <= 9999:
                    model_set.add(f"c{resource_id:04d}")
        for actor in actors:
            roots.update(("SpEffectSetParam", i) for i in actor["special_effect_set_ids"] if i > 0)
        rows, unresolved = dependency_rows(params, roots)
        write_json(folder / "params.json", rows)
        write_json(folder / "unresolved_param_references.json", unresolved)
        goals, logics = set(), set()
        for row_id in think_ids:
            if row_id in params.table("NpcThinkParam").rows:
                fields = params.fields("NpcThinkParam", row_id)
                goals.add(fields["battleGoalID"])
                logics.add(fields["logicId"])
        resources = []
        scene_stems = {f"s{str(c).zfill(8)[:2]}_{str(c).zfill(8)[2:4]}_{str(c).zfill(8)[4:]}" for c in cutscenes}
        for path in paths:
            member = Path(path).name
            character_resource = (path.startswith("/chr/") and member[:5] in model_set
                                  and len(member) > 5 and member[5] in "._")
            action_resource = path.startswith("/action/script/") and member in {m + ".hks" for m in model_set}
            sfx_resource = path.startswith("/sfx/") and any(
                member.startswith("sfxbnd_" + m + ".") or member.startswith("sfxbnd_" + m + "_") for m in model_set)
            ai_resource = (path.startswith("/script/") and member in
                           {f"{i:06d}_battle.luabnd.dcx" for i in goals} |
                           {f"{i:06d}_logic.luabnd.dcx" for i in logics})
            cutscene_resource = path.startswith("/cutscene/") and any(
                member.startswith(s + ".") or member.startswith(s + "_") for s in scene_stems)
            if character_resource or action_resource or sfx_resource or ai_resource or cutscene_resource:
                resources.append(extract(path))
        missing_resources = [f"/chr/{m}.{suffix}.dcx" for m in sorted(model_set)
                             for suffix in ("chrbnd", "anibnd", "behbnd")
                             if not source.has(f"/chr/{m}.{suffix}.dcx")]
        collisions = [r["path"] for r in resources if r["native_path_collision"]]
        manifest = {**recipe, "state": "SOURCE_STAGED_NOT_INTEGRATED", "models_including_event_dependencies": sorted(model_set),
                    "source_maps": sorted(chosen_maps), "actors": actors,
                    "source_archive_headers": source.header_hashes,
                    "source_event_maps": sorted(event_data), "source_cutscene_ids": sorted(cutscenes),
                    "ai_goals": sorted(goals), "ai_logic": sorted(logics),
                    "param_counts": {k: len(v) for k, v in rows.items()},
                    "param_reference_issues": len(unresolved), "event_decode_failures": event_failures,
                    "resources": resources, "missing_character_binders": missing_resources,
                    "native_path_collisions": collisions,
                    "blocking_requirements": [
                        "NR parameter schema translation, collision comparison and reference relocation",
                        "TAE/HKS/Lua dynamic parameter and shared function dependency reconciliation",
                        "Original EMEVD entity/flag/region binding and phase/cutscene execution in Boss Lab",
                        "Source Havok graph, TAE event, FLVER/material and FXR compatibility adaptation",
                        "Wwise event/bank/media dependencies and source music routing",
                        "Conflict-safe shared registry and combined regulation integration"
                    ]}
        write_json(folder / "manifest.json", manifest)
        summaries.append({k: manifest[k] for k in ("id", "name", "state", "source_maps", "models_including_event_dependencies",
                                                   "param_counts", "param_reference_issues", "native_path_collisions",
                                                   "event_decode_failures", "missing_character_binders")})
        print(f"{key}: {len(resources)} original resources; {sum(map(len, rows.values()))} parameter rows; "
              f"{len(chosen_maps)} source maps; staged only", flush=True)
    common_paths = [p for p in paths if (p.startswith("/script/aicommon") and p.endswith(".dcx"))
                    or p.startswith("/sound/")
                    or p in ("/event/common.emevd.dcx", "/event/common_func.emevd.dcx",
                             "/sfx/sfxbnd_commoneffects.ffxbnd.dcx", "/material/allmaterial.matbinbnd.dcx",
                             "/action/script/c9997.hks", "/action/script/modifier.hks")]
    for path in common_paths:
        extract(path)
    write_json(OUT / "source/manifest.json", {"state": "SOURCE_STAGED_NOT_INTEGRATED", "encounters": summaries,
                                              "source_archive_headers": source.header_hashes,
                                              "map_scan_failures": scan_failures,
                                              "resources": list(extracted.values()),
                                              "total_bytes": sum(v["bytes"] for v in extracted.values())})
    print(f"Staged {len(extracted)} distinct source resources; no game/mod/catalog files written", flush=True)


if __name__ == "__main__":
    main()
