"""Join actual Ogre TAE/behavior/attack data without installing guessed combat rows.

Requires source-param-export outputs in extracted/sekiro/c5020/combat and tae.json.
Reports missing references explicitly; this report is investigation, not gameplay certification.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "extracted/sekiro/c5020"


def load(path):
    return json.loads(path.read_text())


def main():
    combat = SOURCE / "combat"
    npc = load(combat / "npc.json")["rows"]
    variations = {r["fields"]["behaviorVariationId"] for r in npc}
    behaviors = load(combat / "behavior.json")["rows"]
    attacks = {r["id"]: r["fields"] for r in load(combat / "attacks.json")["rows"]}
    bindings = {}
    for r in behaviors:
        f = r["fields"]
        key = (f["variationId"], f["behaviorJudgeId"])
        if key in bindings:
            raise ValueError(f"Ambiguous source behavior {key}")
        bindings[key] = (r["id"], f)
    clips = {c["anim_id"]: c for c in load(SOURCE / "export/clips/manifest.json")["clips"]}
    rows = []
    missing = []
    for animation in load(SOURCE / "tae.json"):
        for event in animation["events"]:
            if event["type"] not in (1, 2, 304):
                continue
            params = event["params"]
            judge_keys = [k for k in params if "judge" in k.lower()]
            if event["type"] == 304 and not judge_keys:
                # Actual SDT template exposes this reviewed 16-byte structure as
                # four s32 fields. NR names its second word Behavior Judge ID.
                if set(params) != {"f0", "f1", "f2", "f3"} or any(int(params[k]) != 0 for k in ("f0", "f2", "f3")):
                    raise ValueError(f"Unsupported source throw behavior layout: {params}")
                judge_keys = ["f1"]
            if len(judge_keys) != 1:
                raise ValueError(f"Unknown behavior judge schema: {params}")
            judge = int(re.match(r"-?\d+", str(params[judge_keys[0]]))[0])
            for variation in sorted(variations):
                binding = bindings.get((variation, judge))
                row = {"animation": animation["id"], "clip_present": animation["id"] in clips,
                       "start": event["start"], "end": event["end"], "event_type": event["type"],
                       "behavior_judge": judge, "variation": variation, "event_params": params}
                if binding:
                    behavior_id, fields = binding
                    row.update(behavior_id=behavior_id, ref_type=fields["refType"], ref_id=fields["refId"])
                    if fields["refType"] == 0:
                        row["source_attack"] = attacks.get(fields["refId"])
                        if row["source_attack"] is None:
                            missing.append({"reason": "attack not exported", "id": fields["refId"]})
                else:
                    missing.append({"reason": "behavior not exported", "variation": variation, "judge": judge})
                rows.append(row)
    report = {"status": "SOURCE_INVESTIGATION_ONLY", "npc_variations": sorted(variations),
              "source_behavior_rows": len(behaviors), "source_attack_rows": len(attacks),
              "timed_bindings": rows, "missing_references": missing,
              "limitations": ["Source-specific throws/bullets/SpEffects not yet adapted",
                              "AI action IDs require source animation-group selection",
                              "This does not certify native attacks or damage"]}
    out = combat / "audit.json"
    out.write_text(json.dumps(report, indent=2))
    print(f"{len(rows)} timed source bindings; {len(missing)} missing references; {out}")


if __name__ == "__main__":
    main()
