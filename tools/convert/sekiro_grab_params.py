"""Stage original Ogre catch/damage rows and explicitly adapted native pairs.

No installation. Apply only with param-append onto current mod regulation.
Receiver alignment, grouped owner selection and release need gameplay checks.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COMBAT = ROOT / "extracted/sekiro/c5020/combat"


def main():
    def load(name):
        return json.loads((COMBAT / f"{name}.json").read_text())["rows"]
    attacks = {r["id"]: r["fields"] for r in load("attacks")}
    result = []
    for row in load("behavior"):
        fields = row["fields"]
        if fields["behaviorJudgeId"] not in (510, 520, 540, 550, 581, 590):
            continue
        attack = attacks[fields["refId"]]
        if fields["refType"] != 0 or attack["throwFlag"] not in (1, 2):
            raise ValueError("Expected original catch or paired damage behavior")
        values = {k: attack[k] for k in ("atkPhys", "atkMag", "atkFire", "atkThun", "atkStam", "dmgLevel",
                   "isDisableParry", "throwFlag", "atkThrowEscape", "throwDamageAttribute")}
        values.update(atkSuperArmor=attack["directAtkStamDamage"], knockbackDist=attack["knockbackDist_DirectHit"])
        # Normalize source catch family IDs explicitly to native owner families.
        source_family = attack["throwTypeId"]
        if source_family not in (0, 1):
            raise ValueError(f"Unsupported original catch family {source_family}")
        values["throwTypeId"] = 4100 if source_family == 0 else 4110
        for index in range(16):
            radius = attack.get(f"hit{index}_Radius", 0)
            values[f"hit{index}_Radius"] = radius
            for suffix in ("DmyPoly1", "DmyPoly2"):
                values[f"hit{index}_{suffix}"] = attack.get(f"hit{index}_{suffix}", -1) if radius else -1
        result.extend([
            {"param": "BehaviorParam", "id": row["id"], "copy_from": 246000350,
             "set": {k: fields[k] for k in ("variationId", "behaviorJudgeId", "refType", "refId")}},
            {"param": "AtkParam_Npc", "id": fields["refId"], "copy_from": 4600350, "set": values}
        ])
    for row in load("ogre_grabs"):
        fields = row["fields"]
        family = fields["atkAnimId"]
        if family not in (4100, 4110):
            raise ValueError("Unexpected source paired owner family")
        values = {k: fields[k] for k in ("AtkChrId", "DefChrId", "Dist", "DiffAngMin", "DiffAngMax",
                  "upperYRange", "lowerYRange", "diffAngMyToDef", "isTurnAtker", "atkSorbDmyId", "defSorbDmyId",
                  "throwFollowingType", "adsrobModelPosInterpolationTime")}
        # Sekiro's unrestricted angular interval is unsigned 0..180; native
        # paired throws use signed -180..180. Copying zero as the native lower
        # bound rejects catches from one side of an otherwise valid approach.
        if fields["DiffAngMin"] == 0 and fields["DiffAngMax"] == 180:
            values["DiffAngMin"] = -180
        values.update(throwTypeId=family, atkAnimId=family,
                      defAnimId=70980 if family == 4100 else 70990, escHp=0,
                      selfEscCycleTime=0, selfEscCycleCnt=0, isSkipSphereCast=0,
                      isEnableThrowFollowingFallAssist=1)
        # Native lookup keys encode attacker model*100 and family displacement.
        # Arbitrary unique IDs pass regulation validation but are not selected.
        result.append({"param": "ThrowParam", "id": 34000000 + 5020 * 100 + family - 4100,
                       "copy_from": 34463000, "set": values})
    if len(result) != 14:
        raise ValueError(f"Incomplete original grab row set: {len(result)}")
    output = COMBAT / "grab_spec.json"
    output.write_text(json.dumps({"rows": result}, indent=2))
    print(f"Staged {len(result)} source-derived catch/damage/pair rows: {output}")


if __name__ == "__main__":
    main()
