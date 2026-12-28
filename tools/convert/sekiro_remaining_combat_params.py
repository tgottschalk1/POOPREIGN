"""Stage uncovered original melee bindings; never overwrite installed rows.

Reads the source audit and the two already reviewed specs. Projectile bindings
remain explicit omissions; this only completes actual melee attack references.
"""
import json
from sekiro_params_spec import COMBAT, ordinary_attack_values


def build_rows():
    load = lambda name: json.loads((COMBAT / f"{name}.json").read_text())
    covered = {(row["param"], row["id"]) for name in ("ordinary_spec", "grab_spec") for row in load(name)["rows"]}
    audit = load("audit")["timed_bindings"]
    used = {entry["behavior_id"] for entry in audit if entry["ref_type"] == 0}
    attacks = {row["id"]: row["fields"] for row in load("attacks")["rows"]}
    result = []
    for row in load("behavior")["rows"]:
        if row["id"] not in used or ("BehaviorParam", row["id"]) in covered:
            continue
        fields = row["fields"]
        if fields["refType"] != 0:
            raise ValueError("Unreviewed non-melee binding")
        result.append({"param": "BehaviorParam", "id": row["id"], "copy_from": 246000350,
                       "set": {key: fields[key] for key in ("variationId", "behaviorJudgeId", "refType", "refId")}})
        key = ("AtkParam_Npc", fields["refId"])
        if key not in covered:
            result.append({"param": key[0], "id": key[1], "copy_from": 4600350,
                           "set": ordinary_attack_values(attacks[key[1]])})
            covered.add(key)
    return result


if __name__ == "__main__":
    rows = build_rows()
    (COMBAT / "remaining_spec.json").write_text(json.dumps({"rows": rows}, indent=2))
    print(f"Staged {len(rows)} uncovered source melee rows")
