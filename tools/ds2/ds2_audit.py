"""Source-data audit of the DARK SOULS II roster: what the owner's own DS2 params say every imported enemy does.

    tools/.venv/Scripts/python.exe tools/ds2/ds2_audit.py            -> logs/ds2_audit/*.json + a summary on stdout
    tools/.venv/Scripts/python.exe tools/ds2/ds2_audit.py c5010      -> one model

Reads only `extracted/ds2/params/` (NrTool ds2-regulation + ds2-param-json, no TAE / model needed) so it runs before
any build and is reproducible. For every roster variant it reports:

  * EnemyParam stats used for balance: hitPoint (+ NG+ bands), stunMaxValue (poise), damageAdjustRate, staminaPoint,
    poiseRecoveryValue, and the move / common rows (speeds, body capsule).
  * every behaviour action and every EnemyComboBehaviorParam stage reachable from the variant's equipped weapons,
    with the EnemyDamageParam chain behind it resolved to a damage split by DAMAGE_ATTRIBUTE, and the
    EnemyBulletParam behind every BulletId slot.
  * the aggregate the balance pass needs: melee / magic damage range per enemy, how much of its output is elemental,
    and which attacks are projectiles.

Nothing here is defaulted: a slot that does not resolve is reported as unresolved rather than skipped.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import ds2_attacks  # noqa: E402
from ds2_common import ROOT, params, read_json, write_json  # noqa: E402

# DS2 Smithbox DAMAGE_ATTRIBUTE (tools/smithbox/Assets/PARAM/DS2S/Param Enums/DAMAGE_ATTRIBUTE.json)
ATTRIBUTE_NAME = {0: "physical", 1: "magic", 2: "lightning", 3: "fire", 4: "dark", 5: "special", 6: "poison",
                  7: "bleed", 8: "durability", 9: "curse", 10: "burn", 11: "toxic", 12: "petrification"}
ELEMENTAL = {"magic", "lightning", "fire", "dark"}
STATUS = {"poison", "bleed", "curse", "burn", "toxic", "petrification"}
OUT = ROOT / "logs/ds2_audit"


def damage_split(chain):
    """{attribute: amount} of a damage chain, per channel, as ds2_params.attack_row converts it.

    Every row of a childDamage chain can carry its own damage; the converter takes the per-channel MAXIMUM over the
    chain (summing would double-count shapes that are alternatives of the same hit, and taking only the head row -
    the rule before 2026-10-30 - produced 0-damage attacks wherever DS2 uses a shape-only head)."""
    out = {}
    for _, row in chain or []:
        rate = row.get("damageRate", 1)
        rate = 1 if rate is None else rate
        for k in (1, 2, 3):
            amount = row.get(f"damage0{k}", 0)
            if amount:
                name = ATTRIBUTE_NAME.get(row.get(f"damageType0{k}", 0), f"unknown{row.get(f'damageType0{k}', 0)}")
                out[name] = max(out.get(name, 0), amount * rate)
    return out


def shapes(chain):
    return [{"damage_row": did, "dummy": r.get("hitDummyPolyId", -1), "model": r.get("hitModelType", 0),
             "radius": r.get("radius", 0), "length": r.get("length", 0), "weapon": r.get("hitDummyPolyType", 0) == 1}
            for did, r in chain]


def describe_damage(did):
    chain = ds2_attacks.damage_chain(did)
    if not chain:
        return {"damage_id": did, "resolved": False}
    first = chain[0][1]
    return {"damage_id": did, "resolved": True, "split": damage_split(chain), "shapes": shapes(chain),
            "stamina": first.get("staminaDamage", 0), "stiff": first.get("stiff", 0),
            "knockback": first.get("knockBackPower", 0), "grab": first.get("grabParamId", -1),
            "spEffectIdWhenHit": first.get("spEffectIdWhenHit", 0), "traceSfx": first.get("traceSfx", 0)}


def describe_bullet(bid):
    bullets = params("EnemyBulletParam")
    if bid not in bullets:
        return {"bullet_id": bid, "resolved": False}
    b = bullets[bid]
    return {"bullet_id": bid, "resolved": True,
            "speed": b.get("initialVelocity", 0), "max_speed": b.get("maxSpeed", 0), "accel": b.get("acceleration", 0),
            "life": b.get("bulletLife", 0), "gravity": b.get("gravityValue", 0),
            "num": b.get("simultaneouslyNum", 1), "auto_num": b.get("automaticShootNum", 1),
            "auto_interval": b.get("automaticInterval", 0),
            "angle_pitch": b.get("shootAngle", 0), "angle_yaw": b.get("shootAngleXZ", 0),
            "fan_pitch": b.get("simultaneouslyAngleY", 0), "fan_yaw": b.get("simultaneouslyAngleXZ", 0),
            "auto_pitch": b.get("automaticAngleY", 0), "auto_yaw": b.get("automaticAngleXZ", 0),
            "offset": [b.get("shootOffsetX", 0), b.get("shootOffsetY", 0), b.get("shootOffsetZ", 0)],
            "auto_homing": b.get("enableAutoHoming", 0), "homing_angle": b.get("homingAngle", 0),
            "homing_start": b.get("homingStartTime", 0), "homing_stop_dist": b.get("homingStopTargetDistance", 0),
            "correct_ud": b.get("upDownCorrectAngle", 0), "correct_lr": b.get("rightleftCorrectAngle", 0),
            "estimate_ud": b.get("upDownEstimateFuture", 0), "estimate_lr": b.get("rightLeftEstimateFuture", 0),
            "children": [[b.get(f"childeBulletId{s}", 0), b.get(f"childeDamageId{s}", 0)] for s in ("", "02", "03")],
            "child_delay": b.get("childeDelay", 0), "child_interval": b.get("childeInterval", 0),
            "child_on": {"explosion": b.get("isChildeExplosion", 0), "life": b.get("isChildeLife", 0),
                         "area": b.get("isChildeArea", 0), "continue": b.get("isChildeContinue", 0)}}


def variant_entry(enemy_id):
    enemies, weapons = params("EnemyParam"), params("EnemyEquipWeaponParam")
    move, common = params("EnemyMoveParam"), params("EnemyCommonParam")
    e = enemies[enemy_id]
    mv, cm = move.get(e["moveId"], {}), common.get(e["commonId"], {})
    slots = []
    for k in range(6):
        wid = e.get(f"equipWeaponAId0{k}", 0)
        slots.append({"slot": k, "weapon": wid, "behaviour": weapons[wid]["behaviorId"]} if wid in weapons else None)
    return {"enemy_param": enemy_id, "model": e["modelId"], "hp": e["hitPoint"],
            "hp_ng": [e.get(f"hitPoint0{k}") for k in range(2, 9)],
            "poise": e.get("stunMaxValue", 0), "poise_recovery": e.get("poiseRecoveryValue", 0),
            "stamina": e.get("staminaPoint", 0), "damage_adjust": e.get("damageAdjustRate", 1),
            "souls": e.get("getSoul", 0), "walk": mv.get("fWalkSpeedMax"), "dash": mv.get("fDashSpeedMax"),
            "turn_deg": mv.get("fWalkRotationSpeedOnHighSpeed"),
            "capsule": [cm.get("fHitRadius"), cm.get("fHitHeight")], "weapons": slots}


def behaviour_actions(behaviour):
    """Every action slot of the three behaviour tables and every combo stage of one behaviour id."""
    out = []
    for table_index, table in ds2_attacks.TABLES.items():
        row = params(table).get(behaviour)
        if not row:
            continue
        for a in range(10):
            fields = {k[len(f"action{a}"):]: v for k, v in row.items() if k.startswith(f"action{a}")}
            fields |= {k.replace(f"Action{a}", ""): v for k, v in row.items() if k.startswith(f"fAction{a}")}
            if not fields:
                continue
            damages = [describe_damage(fields[f"DamageId{i:02d}"]) for i in range(3)
                       if fields.get(f"DamageId{i:02d}", -1) > 0]
            grabs = [describe_damage(fields[f"GrabDamageId{i:02d}"]) for i in range(3)
                     if fields.get(f"GrabDamageId{i:02d}", -1) > 0]
            shots = [{"slot": i, "bullet": describe_bullet(fields[f"BulletId{i:02d}"]),
                      "damage": describe_damage(fields.get(f"DamageId{i:02d}", -1))}
                     for i in range(3) if fields.get(f"BulletId{i:02d}", 0) > 0]
            if not (damages or grabs or shots):
                continue
            out.append({"kind": "action", "table": table, "motion_group": table_index * 10 + a,
                        "range": fields.get("AttackRange"), "invincible": fields.get("AttackInvincible", 0),
                        "reload": [fields.get("ReloadTimeMin", 0), fields.get("ReloadTimeMax", 0)],
                        "attack_move": fields.get("AttackWalkMoveAttack", 0),
                        "damages": damages, "grabs": grabs, "shots": shots})
    combo = params("EnemyComboBehaviorParam").get(behaviour, {})
    for k in range(16):
        motion = combo.get(f"combo{k}AttackMotionId", -1)
        if motion is None or motion < 0:
            continue
        stages = []
        for s in range(1, 10):
            did = combo.get(f"combo{k}AttackId{s:02d}", -1)
            if did is None or did <= 0:
                continue
            stages.append({"stage": s, "damage": describe_damage(did),
                           "range": combo.get(f"combo{k}AttackRange{s:02d}"),
                           "attack_move": combo.get(f"combo{k}AttackMoveId{s:02d}", 0)})
        if stages:
            out.append({"kind": "combo", "combo": k, "motion_group": motion, "stages": stages})
    return out


def aggregate(entries):
    """Damage totals the balance pass uses: per attack the attribute split x the enemy's damageAdjustRate."""
    totals, per_attack = {}, []
    for v in entries:
        adjust = v["damage_adjust"] or 1
        for act in v["actions"]:
            buckets = []
            if act["kind"] == "combo":
                buckets = [s["damage"] for s in act["stages"]]
            else:
                buckets = act["damages"] + act["grabs"] + [s["damage"] for s in act["shots"]]
            for d in buckets:
                if not d.get("resolved"):
                    continue
                split = {k: round(x * adjust) for k, x in d["split"].items()}
                per_attack.append({"enemy": v["enemy_param"], "damage_row": d["damage_id"], "split": split,
                                   "total": sum(split.values()), "projectile": act["kind"] == "action" and bool(act["shots"])})
                for k, x in split.items():
                    totals[k] = totals.get(k, 0) + x
    hits = [p["total"] for p in per_attack if p["total"] > 0]
    elemental = sum(x for k, x in totals.items() if k in ELEMENTAL)
    status = sum(x for k, x in totals.items() if k in STATUS)
    # status build-up is not damage (ds2_params routes it to SpEffects, not atk*), so the elemental share is taken
    # over damage channels only - otherwise Sir Alonne's 1082 bleed skewed his "elemental" figure
    damage_total = sum(x for k, x in totals.items() if k not in STATUS) or 1
    return {"attacks_with_damage": len(hits), "min_hit": min(hits, default=0), "max_hit": max(hits, default=0),
            "median_hit": sorted(hits)[len(hits) // 2] if hits else 0, "by_attribute": totals,
            "elemental_share": round(elemental / damage_total, 3),
            "status_buildup_vs_damage": round(status / damage_total, 3),
            "per_attack": per_attack}


def audit_model(model):
    enemies = params("EnemyParam")
    rows = sorted(i for i, e in enemies.items() if e["modelId"] == int(model["chr"][1:]))
    extra = [v["npc"] for v in model["variants"] if v["npc"] not in rows]
    out = {"key": model["key"], "chr": model["chr"], "dst": model["dst"], "size": model.get("size"), "variants": []}
    for v in model["variants"]:
        if v["npc"] not in enemies:
            out["variants"].append({"id": v["id"], "npc": v["npc"], "error": "EnemyParam row missing"})
            continue
        entry = variant_entry(v["npc"])
        entry["id"] = v["id"]
        entry["name"] = v["name"]
        entry["kind"] = v.get("kind")
        seen, actions = set(), []
        for s in entry["weapons"]:
            if not s or s["behaviour"] in seen:
                continue
            seen.add(s["behaviour"])
            for a in behaviour_actions(s["behaviour"]):
                a["behaviour"] = s["behaviour"]
                a["weapon_slot"] = s["slot"]
                actions.append(a)
        entry["actions"] = actions
        out["variants"].append(entry)
    out["model_enemy_rows"] = rows
    out["offmodel_rows"] = extra
    out["aggregate"] = aggregate([v for v in out["variants"] if "actions" in v])
    return out


def main(only):
    roster = read_json(ROOT / "data/ds2_roster.json")
    OUT.mkdir(parents=True, exist_ok=True)
    summary = []
    for model in roster["models"]:
        if only and model["chr"] not in only and model["key"] not in only:
            continue
        data = audit_model(model)
        write_json(OUT / f"{model['chr']}.json", data)
        agg = data["aggregate"]
        for v in data["variants"]:
            if "actions" not in v:
                continue
            summary.append({"id": v["id"], "chr": model["chr"], "dst": model["dst"], "hp": v["hp"], "poise": v["poise"],
                            "adjust": v["damage_adjust"], "actions": len(v["actions"]),
                            "shots": sum(len(a.get("shots", [])) for a in v["actions"]),
                            "grabs": sum(len(a.get("grabs", [])) for a in v["actions"])})
        print(f"{model['chr']} {model['dst']} attacks={agg['attacks_with_damage']} "
              f"hit={agg['min_hit']}-{agg['max_hit']} (median {agg['median_hit']}) "
              f"elemental={agg['elemental_share']:.0%} status_buildup={agg['status_buildup_vs_damage']:.0%} "
              f"{agg['by_attribute']}")
    write_json(OUT / "summary.json", summary)
    print(f"\n{len(summary)} variants -> {OUT}")


if __name__ == "__main__":
    main(set(sys.argv[1:]))
