"""Translate original encounter rows to the installed NR PARAMDEFs.

The result is an append-only import delta. Conflicting existing IDs are
reported rather than overwritten or arbitrarily renumbered: Lua/TAE/event
references must be relocated together before such rows can be installed.
"""
from collections import defaultdict
import hashlib
import json
from pathlib import Path

from archive import regulation
from source_data import SourceParams, json_value, row_fields
from extract_roster import dependency_rows
from param_codec import schema_for, Table
from soulstruct.containers import Binder

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "extracted/eldenring"


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(json_value(data), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def prepare(base=None):
    base = Path(base) if base else ROOT / "mod/regulation.bin"
    if not base.is_file():
        raise FileNotFoundError("The preserved combined regulation is required")
    base_hash = hashlib.sha256(base.read_bytes()).hexdigest()
    binder = Binder.from_bytes(regulation(base.parent, "NR"))
    native_entries = {e.stem: e for e in binder.entries}
    source = SourceParams((OUT / "inspection/regulation.parambnd.dcx").read_bytes(), ROOT)
    native_tables, native_decoded = {}, {}
    recipes = json.loads((ROOT / "content/eldenring/encounters.json").read_text(encoding="utf-8"))["encounters"]
    tae_index = {r["model"]: r for r in json.loads((OUT / "source/tae/index.json").read_text())["models"]}
    variation_index = defaultdict(list)
    for key, row in source.table("BehaviorParam").items():
        variation_index[row_fields(row)["variationId"]].append(key)
    deltas, records = {}, {}
    for recipe in recipes:
        key = recipe["id"].split(".")[1]
        manifest = json.loads((OUT / "source/encounters" / key / "manifest.json").read_text(encoding="utf-8"))
        # Restrict explicit legacy-map recipes to the requested fight. Gurranq,
        # Margit and Godfrey's Golden Shade are not alternate phases of these
        # requested encounters, despite sharing their source model.
        allowed_maps = set(recipe.get("maps", []))
        actors = manifest["actors"]
        if allowed_maps:
            allowed_entities = set()
            for map_id in allowed_maps:
                cache = json.loads((OUT / "map_index" / (map_id + ".msb.dcx.json")).read_text())
                allowed_entities.update(r["entity_id"] for r in cache["characters"])
            actors = [a for a in actors if a["entity_id"] in allowed_entities]
        roots, variations = set(), set()
        for actor in actors:
            for table, field in (("NpcParam", "npc_param"), ("NpcThinkParam", "think_param")):
                if actor[field] in source.table(table).rows:
                    roots.add((table, actor[field]))
            # c1000 is a map/event dummy, not a combat behavior donor.
            if actor["model"] != "c1000" and actor["npc_param"] in source.table("NpcParam").rows:
                variation = source.fields("NpcParam", actor["npc_param"])["behaviorVariationId"]
                variations.add(variation)
                roots.update(("BehaviorParam", i) for i in variation_index[variation])
            roots.update(("SpEffectSetParam", i) for i in actor["special_effect_set_ids"] if i > 0)
        for model in {a["model"] for a in actors} | set(recipe.get("resource_models", [])):
            roots.update(("SpEffectParam", i) for i in tae_index.get(model, {}).get("speffect_ids", [])
                         if i in source.table("SpEffectParam").rows)
        event_graphs = json.loads((OUT / "source/encounters" / key / "events.json").read_text())
        for map_id, graph in event_graphs.items():
            if allowed_maps and map_id not in allowed_maps:
                continue
            for event in graph["events"].values():
                for ins in event["instructions"]:
                    if ins["bank"] == 2004 and ins["index"] in (8,21) and len(ins["args"]) >= 2:
                        effect = ins["args"][1]
                        if effect in source.table("SpEffectParam").rows:
                            roots.add(("SpEffectParam", effect))
        rows, unresolved = dependency_rows(source, roots)
        translation, collisions, losses, adaptations = [], [], [], []
        for table_name, source_rows in rows.items():
            try:
                if table_name not in native_tables:
                    schema = schema_for(ROOT, "NR", table_name, int(binder.signature))
                    native_tables[table_name] = Table(native_entries[table_name].data, schema)
                native = native_tables[table_name]
                source_schema = schema_for(ROOT, "ER", table_name, source.regulation_version)
            except Exception as exc:
                losses.append({"table": table_name, "reason": str(exc)})
                continue
            for row_id, row in source_rows.items():
                fields = {n.split("[")[0]: v for n,v in row["fields"].items()}
                donor = 46000000 if table_name in ("NpcParam", "NpcThinkParam") and 46000000 in native.rows else 0
                if donor not in native.rows:
                    donor = next(iter(native.rows))
                original = native.rows[donor]
                neutral = native.schema.decode(original)
                values = {}
                for name, value in fields.items():
                    if name.startswith(("unknown", "unk_", "pad", "reserve", "disableParamReserve")):
                        continue
                    if name in native.schema.fields:
                        if native.schema.fields[name].kind == "dummy8":
                            continue
                        # ER uses additive integer defense/projectile damping
                        # here; NR uses float multipliers. Only the neutral
                        # value can be translated exactly without a new engine
                        # mechanic. Do not turn NR's neutral 1 into zero.
                        changed_meaning = ((table_name == "SpEffectParam" and name in
                            ("physicsDiffence", "magicDiffence", "fireDiffence", "thunderDiffence")) or
                            (table_name == "Bullet" and name in ("staminaDamp", "knockbackDamp")))
                        if changed_meaning:
                            if value != 0:
                                losses.append({"table": table_name, "id": row_id, "field": name,
                                    "value": value, "reason": "Additive source field replaced by a native multiplier"})
                            values[name] = neutral[name]
                            continue
                        if table_name == "SpEffectParam" and name == "vitalSpotChangeRate" and value == -1:
                            values[name] = neutral[name]
                            continue
                        values[name] = value
                    elif name == "GameClearSpEffectID":
                        adaptations.append({"table":table_name,"id":row_id,"field":name,
                                            "reason":"ER New Game Plus bonus has no NR game-clear equivalent"})
                    elif not isinstance(value, bytes) and (name not in source_schema.fields or value != source_schema.fields[name].default):
                        losses.append({"table": table_name, "id": row_id, "field": name,
                                       "value": value, "reason": "Source field absent from the native schema"})
                # ER and NR both distinguish map and character collision.
                # Their same-named fields were projected independently above.
                try:
                    body = native.schema.encode(values, original=original)
                except Exception as exc:
                    losses.append({"table": table_name, "id": row_id, "reason": str(exc)})
                    continue
                token = (table_name, row_id)
                if row_id in native.rows:
                    if token not in native_decoded:
                        native_decoded[token] = native.schema.decode(native.rows[row_id])
                    different = {n: {"source": v, "native": native_decoded[token].get(n)}
                                 for n,v in values.items() if native_decoded[token].get(n) != v}
                    if different:
                        collisions.append({"table": table_name, "id": row_id, "fields": different})
                    continue
                encoded = {"param": table_name, "id": row_id, "name": row["name"], "fields": values,
                           "native_row_hex": body.hex()}
                if token in deltas and deltas[token] != encoded:
                    raise ValueError(f"Conflicting ER source row {token}")
                deltas[token] = encoded
                translation.append({"param": table_name, "id": row_id})
        records[key] = {"id": recipe["id"], "actors": actors, "behavior_variations": sorted(variations),
                        "append_rows": translation, "collisions": collisions, "unmapped_fields": losses,
                        "adaptations": adaptations,
                        "source_reference_issues": unresolved,
                        "state": "ROW_TRANSLATION_REQUIRES_RELOCATION" if collisions or losses else "ROW_DELTA_PREPARED"}
        write(OUT / "integration/encounters" / key / "params.json", records[key])
        print(f"{key}: {len(translation)} append rows, {len(collisions)} conflicting native IDs, {len(losses)} schema issues", flush=True)
    result = {"base_regulation": str(base), "base_sha256": base_hash, "regulation_version": binder.signature,
              "rows": list(deltas.values()), "encounters": records,
              "state": "TRANSLATED_NOT_INSTALLED", "note": "No existing native row or active regulation was changed"}
    write(OUT / "integration/params.json", result)
    return result


if __name__ == "__main__":
    prepare()
