"""Source hit statuses translated to native status families; no Sekiro SpEffect ids reach the engine."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ds3"))
from build_ds3_enemy import status_effect


def apply(rows, source_table, attack_base=600000000):
    """Owner 2026-12-14: terror -> the same 60 deathblight hit as MHW Vaal/Deviljho.

    Preserve source poison amounts. Only Mist Noble's slurp (13000200 and its
    13000201 hit child) receives the requested extra deathblight.
    Melee enfeeble and unrelated buffs remain independent.
    """
    effects = source_table("SpEffectParam")
    terror_bullet_attacks = {b.get("atkId_Bullet") for b in source_table("Bullet").values()
                            if any(effects.get(b.get(f"spEffectId{i}"), {}).get("stateInfo") == 5 for i in range(5))}
    applied = {}
    for row in list(rows):
        param = row["param"]
        if param not in ("Bullet", "AtkParam_Npc") or not attack_base <= row["id"] < attack_base + 100000000:
            continue
        source_id = row["id"] - attack_base
        src = source_table(param).get(source_id, {})
        # Put buildup on the Bullet or its AtkParam, once. Clear the temporary
        # duplicate from earlier staged specs without disturbing enfeeble/poison.
        if param == "AtkParam_Npc" and (source_id in terror_bullet_attacks or source_id == 13000100):
            for slot in range(5):
                if row["set"].get(f"spEffectId{slot}") == 66040060:
                    row["set"].pop(f"spEffectId{slot}")
        wanted = {}
        for slot in range(5):
            effect = effects.get(src.get(f"spEffectId{slot}"), {})
            if effect.get("stateInfo") == 5 and effect.get("registIllness", 0) > 0:
                wanted["curseAttackPower"] = 60
            if effect.get("poizonAttackPower", 0) > 0:
                wanted["poizonAttackPower"] = effect["poizonAttackPower"]
        if param == "Bullet" and source_id in (13000200, 13000201):
            wanted["curseAttackPower"] = 60
        if param == "AtkParam_Npc" and 10800000 <= source_id < 10810000 and source_id not in terror_bullet_attacks and any(
                src.get(k, 0) > 0 for k in ("atkPhys", "atkMag", "atkFire", "atkThun")):
            wanted["curseAttackPower"] = 60
        # The rematch's alternate dung throw has no poison in the source row;
        # the owner explicitly requests poison for Brown Ape as well.
        if param == "Bullet" and source_id == 51000330:
            wanted["poizonAttackPower"] = 80
        if not wanted:
            continue
        values = row["set"]
        for field, amount in wanted.items():
            native = status_effect(-1, {field: amount}, rows)
            if native not in [values.get(f"spEffectId{i}") for i in range(5)]:
                slot = next((i for i in range(5) if values.get(f"spEffectId{i}", 0) <= 0), None)
                if slot is None:
                    raise ValueError(f"No free status slot: {param} {row['id']}")
                values[f"spEffectId{slot}"] = native
        applied[f"{param}:{source_id}"] = wanted
    return applied


def projectile_visuals(rows, source_table, mapping, base=600000000):
    """Resolve each effect channel independently; an invisible helper never inherits a knife or impact mesh."""
    for row in rows:
        if row["param"] != "Bullet" or row["id"] - base not in source_table("Bullet"):
            continue
        source = source_table("Bullet")[row["id"] - base]
        row["copy_from"] = 10301000  # native invisible emitter; projectile appearance belongs to the source FXR
        for key in ("sfxId_Bullet", "sfxId_Hit", "sfxId_Flick"):
            row["set"][key] = mapping.get(source.get(key), -1)
