"""Source-derived ordinary Ogre attacks for incremental testing; grabs remain pending.

Writes a spec only. Apply with param-append against CURRENT mod/regulation.bin,
never param-build against vanilla. Does not certify the enemy as complete.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COMBAT = ROOT / "extracted/sekiro/c5020/combat"


def ordinary_attack_values(a):
    if a["throwFlag"] != 0:
        raise ValueError("Ordinary conversion cannot consume paired attacks")
    values = {k: a[k] for k in ("atkPhys", "atkMag", "atkFire", "atkThun", "atkStam", "dmgLevel", "isDisableParry")}
    values.update(atkSuperArmor=a["directAtkStamDamage"], knockbackDist=a["knockbackDist_DirectHit"])
    for index in range(16):
        radius = a.get(f"hit{index}_Radius", 0)
        values[f"hit{index}_Radius"] = radius
        for suffix in ("DmyPoly1", "DmyPoly2"):
            values[f"hit{index}_{suffix}"] = a.get(f"hit{index}_{suffix}", -1) if radius else -1
    return values


def main():
    def rows(name):
        return json.loads((COMBAT / (name + ".json")).read_text())["rows"]
    npc = next(r["fields"] for r in rows("npc") if r["id"] == 50200000)
    attacks = {r["id"]: r["fields"] for r in rows("attacks")}
    names = ("hp", "turnVellocity", "hitHeight", "hitRadius", "hitYOffset", "chrHitHeight", "chrHitRadius",
             "weight", "superArmorDurability", "def_phys", "def_slash", "def_thrust", "def_mag", "def_fire", "def_thunder")
    result = [{"param": "NpcParam", "id": 50200000, "copy_from": 46000000,
               "name": "Chained Ogre (combat prototype)", "set": {**{k: npc[k] for k in names},
               "def_blow": npc["def_lightHit"], "behaviorVariationId": 50200,
               "isNoDamageMotion": 0, "isSkipWeakDamageAnim": 0, "toughness": 0}},
              {"param": "NpcThinkParam", "id": 50200000, "copy_from": 22500000,
               "name": "Chained Ogre controlled AI", "set": {}}]
    for row in rows("behavior"):
        f = row["fields"]
        if f["behaviorJudgeId"] not in (100, 101, 110, 120, 130, 600):
            continue
        a = attacks[f["refId"]]
        if f["refType"] != 0 or a["throwFlag"] != 0:
            raise ValueError("Ordinary spec cannot silently convert a grab or projectile")
        result.append({"param": "BehaviorParam", "id": row["id"], "copy_from": 246000350,
                       "set": {k: f[k] for k in ("variationId", "behaviorJudgeId", "refType", "refId")}})
        values = ordinary_attack_values(a)
        result.append({"param": "AtkParam_Npc", "id": f["refId"], "copy_from": 4600350, "set": values})
    path = COMBAT / "ordinary_spec.json"
    path.write_text(json.dumps({"rows": result}, indent=2))
    print(f"{len(result)} source-derived ordinary combat rows: {path}")


if __name__ == "__main__":
    main()
