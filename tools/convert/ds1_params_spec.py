"""Nightreign param rows for an imported DS1 character, from its DS1 combat data (ds1_combat_export.py).

    python ds1_params_spec.py <combat_ds1.json> <boss params .json> <out spec.json>

Boss params file (per boss, hand-written): ids for the new rows, the donor rows used as templates (NR-only fields),
and placeholder tuning (HP, poise) - see bosses/DarkSouls1/TaurusDemon/params.json.
Rows produced:
  NpcParam <npc_id>          copy of the donor NpcParam; HP / poise / turn speed / hit capsule / defences / variation
  BehaviorParam 2<var><jdg>  one per DS1 behaviour row (same judge ids as the TAE attack events), refId -> AtkParam_Npc
  AtkParam_Npc <atk_base+j>  copy of a donor attack row; DS1 hit spheres (dummy polys, radius), damage, poise damage,
                             damage level, knockback (scaled by damage_scale)
"""
import json
import sys
from pathlib import Path
from critical_params import validate, attack_parry_flag, receiver_rows
from ds1_projectile_params import build_rows as projectile_rows


def main(combat_path, boss_path, out_path):
    c = json.loads(Path(combat_path).read_text())
    p = json.loads(Path(boss_path).read_text())
    critical = validate(p.get("critical", {}))
    var = p["behavior_variation"]
    rows = []
    npc = c["npc"]
    rows.append({"param": "NpcParam", "id": p["npc_id"], "copy_from": p["donor_npc"], "name": p["name"], "set": {
        "behaviorVariationId": var,
        "hp": p["hp"],
        "superArmorDurability": p["poise"],
        "saRecoveryRate": p.get("poise_recovery_rate", 0.29),
        "isNoDamageMotion": 0,
        "isSkipWeakDamageAnim": 0,
        "toughness": p.get("toughness", 0),
        "parryDefence": npc.get("parryDefence", 0),
        "turnVellocity": npc["turnVellocity"],
        "hitRadius": npc["hitRadius"], "hitHeight": npc["hitHeight"],
        "chrHitRadius": npc["hitRadius"], "chrHitHeight": npc["hitHeight"],
        "def_phys": npc.get("def_phys", 100), "def_mag": npc.get("def_mag", 100), "def_fire": npc.get("def_fire", 100),
        "def_thunder": npc.get("def_thunder", 100),
        # DS1 material names #NN# select equipment via these display bits.
        # Inheriting the Troll's zero masks hides normal-enemy weapons/shields.
        **{f"modelDispMask{i}":npc.get(f"modelDispMask{i}",0) for i in range(16)},
        **{k: v for k, v in zip(["dbgBehaviorR1", "dbgBehaviorL1", "dbgBehaviorR2", "dbgBehaviorL2", "dbgBehaviorRL", "dbgBehaviorRR"],
                                [3000, 3001, 3002, 3003, 3004, 3005])},
    }})
    if "think_id" in p:
        rows.append({"param": "NpcThinkParam", "id": p["think_id"], "copy_from": p["donor_think"], "name": p["name"] + " DLL controller", "set": {
            "logicId": 0, "battleGoalID": 0, "eye_dist": 0, "ear_dist": 0, "nose_dist": 0,
            "searchEye_dist": 0, "BattleStartDist": 0,
            "goalAction_ToCaution": 0, "goalAction_ToCautionImportant": 0,
            "goalAction_ToSearchLv1": 0, "goalAction_ToSearchLv2": 0, "goalAction_ToDisappear": 0,
            "rangedAttackId": -1, "idAttackCannotMove": -1}})
    scale = p.get("damage_scale", 1.0)
    for rid, b in sorted(c["behaviors"].items(), key=lambda kv: int(kv[0])):
        judge = b["behaviorJudgeId"]
        if b["refType"] != 0:
            continue  # bullets / spEffects: not ported yet
        a = c["attacks"].get(str(b["refId"]))
        if a is None:
            continue
        atk_id = p["atk_base"] + judge
        rows.append({"param": "BehaviorParam", "id": 200000000 + var * 1000 + judge, "copy_from": p["donor_behavior"], "set": {
            "variationId": var, "behaviorJudgeId": judge, "refType": 0, "refId": atk_id}})
        s = {"atkPhys": round(a["atkPhys"] * scale), "atkSuperArmor": a["atkSuperArmor"], "dmgLevel": a["dmgLevel"],
             "knockbackDist": a.get("knockbackDist", 0),
             "isDisableParry": attack_parry_flag(critical, judge)}
        # Same named native damage channels; a donor's zero elemental damage
        # must not erase source fire/magic/lightning (e.g. Gwyn's fire hitbox).
        for field in ("atkMag", "atkFire", "atkThun", "atkStam"):
            s[field] = round(a.get(field, 0) * scale)
        for i in range(16):
            r = a.get(f"hit{i}_Radius", 0) or 0
            s[f"hit{i}_Radius"] = r
            s[f"hit{i}_DmyPoly1"] = a.get(f"hit{i}_DmyPoly1", -1) if r else -1
            s[f"hit{i}_DmyPoly2"] = a.get(f"hit{i}_DmyPoly2", -1) if r else -1
        rows.append({"param": "AtkParam_Npc", "id": atk_id, "copy_from": p["donor_attack"], "set": s})
    rows.extend(projectile_rows(c, p))
    # Resident (always-on) native effects, e.g. a weapon flame: NpcParam spEffectID slot -> SpEffectParam -> SpEffectVfxParam.
    for fx in p.get("resident_effects", []):
        if not fx["slot"].startswith("spEffectID"): raise ValueError("resident effect slot must be an NpcParam spEffectID field")
        if "vfx" in fx:
            v = fx["vfx"]
            rows.append({"param": "SpEffectVfxParam", "id": v["id"], "copy_from": v["copy_from"], "set": v.get("set", {})})
        rows.append({"param": "SpEffectParam", "id": fx["id"], "copy_from": fx["copy_from"],
                     "set": {**({"vfxId": fx["vfx"]["id"]} if "vfx" in fx else {}), **fx.get("set", {})}})
        rows[0]["set"][fx["slot"]] = fx["id"]
    rows.extend(receiver_rows(critical))
    Path(out_path).write_text(json.dumps({"rows": rows}, indent=1))
    print(f"{out_path}: {len(rows)} NPC / think / behaviour / attack rows")


if __name__ == "__main__":
    main(*sys.argv[1:4])
