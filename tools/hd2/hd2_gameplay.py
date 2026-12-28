"""HELLDIVERS 2 enemy gameplay -> extracted/hd2/<key>/gameplay.json: the systems the Helldivers 2 enemy runs on, from
the game's own entity component data (tools/hd2/hd2_datalib.py, layouts from the data's type library).

    tools/.venv/Scripts/python.exe tools/hd2/hd2_gameplay.py trooper

- Health: main health and the damage zones (HealthComponent / DamageableZoneInfo): per zone health, armour value,
  durable-damage resistance, share of the damage that reaches main health, fatal (death of the zone kills the
  entity), the physics actors (bones) that make the zone.
- Weapons (Inventory items): projectile weapons (rounds per minute, magazine, spread in mrad, projectile type ->
  ProjectileInfo speed / drag / gravity / lifetime -> DamageInfo damage, durable damage, armour penetration, stagger,
  push), throwables (ExplosiveComponent fuse -> ExplosionInfo inner / outer / stagger radius -> damage), melee
  (the melee damage type of the faction's light units, DamageInfo 605 for the Automaton conscript).
- AI (AiEnemyComponent and friends): sight / hearing ranges, the AI state settings (guard, patrol, investigate,
  combat with strafe / reposition, flank, retreat, charge) with movement speeds and timers, squad spacing, the
  behaviour id and task cooldown.

Field offsets inside the stripped (unnamed) structs were identified on known values (wiki: Trooper main 125, head 40;
SMG 35 / 6 damage, 450 RPM, 150 mrad spread; HE grenade 200 damage, 1.2 / 6 / 8 m; Devastator 750) and are listed
in ZONE_FIELDS / AI_FIELDS with that evidence.
"""
import argparse
import json
from pathlib import Path
import struct
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import hd2_archive as ar  # noqa: E402
import hd2_datalib as dl  # noqa: E402

OUT = ar.OUT

# DamageableZoneInfo (456 bytes in this data): offsets found on the Devastator / Trooper zones against the wiki
ZONE_FIELDS = {"name": (96, "name"), "on_dead_event": (108, "name"), "on_dead_locomotion": (184, "name"),
               "durable_resistance": (204, "f"), "armor": (216, "I"), "health": (232, "i"), "fatal": (244, "B"),
               "main_share": (248, "f")}


def _get(b, o, kind, thin):
    if kind == "name":
        v = struct.unpack_from("<I", b, o)[0]
        return thin.get(v, f"{v:08x}") if v else ""
    v = struct.unpack_from("<" + kind, b, o)[0]
    return round(v, 4) if kind == "f" else v


def health(entity, thin):
    tl = dl.typelib()
    b = dl.component("HealthComponentData", entity)
    if b is None:
        return None
    hc = tl[dl.dl_hash("HealthComponent")]["members"]
    zones_off = hc[15]["offset"]
    zsize = tl[dl.dl_hash("DamageableZone")]["size"]
    zinfo = tl[dl.dl_hash("DamageableZoneInfo")]["size"]
    out = {"main": struct.unpack_from("<i", b, 0)[0], "zones": []}
    for k in range(hc[15]["array_len"]):
        o = zones_off + zsize * k
        z = {f: _get(b, o + off, kind, thin) for f, (off, kind) in ZONE_FIELDS.items()}
        actors = [struct.unpack_from("<I", b, o + zinfo + 4 * a)[0] for a in range(24)]
        z["actors"] = [thin.get(a, f"{a:08x}") for a in actors if a]
        if not z["actors"] and not z["name"]:
            continue
        z["fatal"] = bool(z["fatal"])
        out["zones"].append(z)
    return out


def records(blob, root, rec):
    d = dl.blob(blob)
    off, _ = dl.instance(d, root)
    ao, cnt = struct.unpack_from("<QQ", d, off)
    size = dl.typelib()[dl.dl_hash(rec)]["size"]
    return d, [off + ao + size * k for k in range(cnt)]


def damage(dtype):
    d, offs = records("damage_settings", "DamageSettings", "DamageInfo")
    for o in offs:
        t, dmg, dur = struct.unpack_from("<Iii", d, o)
        if t == dtype:
            ap = struct.unpack_from("<4I", d, o + 12)
            demo, stagger, push, elem = struct.unpack_from("<4I", d, o + 28)
            return {"type": t, "damage": dmg, "durable": dur, "armor_penetration": list(ap), "demolition": demo,
                    "stagger": stagger, "push": push, "element": elem}
    return None


def projectile(ptype):
    d, offs = records("projectile_settings", "ProjectileSettings", "ProjectileInfo")
    for o in offs:
        if struct.unpack_from("<I", d, o)[0] == ptype:
            f = lambda x: round(struct.unpack_from("<f", d, o + x)[0], 4)
            u = lambda x: struct.unpack_from("<I", d, o + x)[0]
            return {"type": ptype, "calibre_mm": f(24), "count": u(28), "speed": f(32), "mass": f(36), "drag": f(40),
                    "gravity": f(44), "lifetime": f(52), "damage": damage(u(60))}
    return None


def explosion(etype):
    d, offs = records("explosion_settings", "ExplosionSettings", "ExplosionInfo")
    for o in offs:
        if struct.unpack_from("<I", d, o)[0] == etype:
            f = lambda x: round(struct.unpack_from("<f", d, o + x)[0], 4)
            return {"type": etype, "inner_radius": f(16), "outer_radius": f(20), "stagger_radius": f(24),
                    "audio": struct.unpack_from("<I", d, o + 64)[0], "damage": damage(struct.unpack_from("<I", d, o + 4)[0])}
    return None


def weapon(entity, thin):
    """An inventory item entity -> its weapon data (projectile weapon or throwable)."""
    names = ar.known_names()
    comps = {n for n, _ in dl.components_of(entity)}
    w = {"entity": entity if isinstance(entity, str) else names.get(entity, f"0x{entity:016x}")}
    unit = dl.component("UnitComponentData", entity)
    if unit:
        uh_ = struct.unpack_from("<Q", unit, 0)[0]
        w["unit"] = names.get(uh_, f"0x{uh_:016x}" if uh_ else "")  # unnamed units kept by hash (the roster does the same)
    eq = dl.component_json("EquipmentComponentData", entity, thin) if "EquipmentComponentData" in comps else None
    if eq:
        w["attach"] = str(eq.get("0:6", "")).lstrip("#")
    if "ProjectileWeaponComponentData" in comps:
        b = dl.component("ProjectileWeaponComponentData", entity)
        ptype = struct.unpack_from("<I", b, 0)[0]
        rpm = struct.unpack_from("<3f", b, 4)
        w.update(kind="projectile", rpm=round(rpm[1], 2), projectile=projectile(ptype))
        mag = dl.component("WeaponMagazineComponentData", entity)
        if mag:
            w["magazine"] = struct.unpack_from("<I", mag, 136)[0]
        wd = dl.component("WeaponDataComponentData", entity)
        if wd:
            w["spread_mrad"] = [round(x, 2) for x in struct.unpack_from("<2f", wd, 84)]
    if "SprayWeaponComponentData" in comps:  # flamethrowers: a stream of short-lived particles
        b = dl.component("SprayWeaponComponentData", entity)
        w.update(kind="spray", projectile=projectile(struct.unpack_from("<I", b, 196)[0]))
        mag = dl.component("WeaponMagazineComponentData", entity)
        if mag:
            w["magazine"] = struct.unpack_from("<I", mag, 136)[0]
        wd = dl.component("WeaponDataComponentData", entity)
        if wd:
            w["spread_mrad"] = [round(x, 2) for x in struct.unpack_from("<2f", wd, 84)]
    if "ExplosiveComponentData" in comps:
        b = dl.component("ExplosiveComponentData", entity)
        w.update(kind="throwable", fuse_s=round(struct.unpack_from("<f", b, 12)[0], 3),
                 explosion=explosion(struct.unpack_from("<I", b, 36)[0]))
    return w


# AiEnemyComponent: the state settings (type-named sub-structs; floats placed on Trooper values, see module doc)
DEFAULT_AI = {  # entities without the AiEnemy / sensor components (turrets, emplacements, the Gunship)
    "behavior_id": 0, "task_cooldown": 0, "sight_range": 80.0, "sight_eye": "", "hearing_range": 60.0,
    "guard": {"speed": 0.0, "locomotion": "", "idle_ability": 0, "idle_interval": 0, "look_interval": 0},
    "patrol": {"speed": 0.0, "locomotion": ""}, "investigate": {"speed": 0.0, "locomotion": "", "interval": 0, "duration": 0},
    "combat": {"speed": 0.0, "locomotion": "", "strafe": {"min": 0.0, "max": 0.0, "speed": 0.0, "locomotion": ""},
               "reposition": {"distance": [0.0, 0.0], "interval": [4.0, 8.0], "max_range": 0.0},
               "engage": [0.0, 80.0, 30.0], "aim_time": 0.5, "suppressed_accuracy": 1.0, "close_range": 0.0},
    "retreat": {"range": 0.0, "distance": 0.0, "duration": 0.0}, "flank": {"min": 0.0, "max": 0.0, "distance": 0.0, "interval": 0.0},
    "abilities": [0, 0, 0], "squad": {"follow": 0.0, "spread": 0.0}, "default": True}


def ai(entity, thin):
    try:
        return _ai(entity, thin)
    except (TypeError, KeyError):
        import copy
        return copy.deepcopy(DEFAULT_AI)


def _ai(entity, thin):
    j = lambda t: dl.component_json(t + "ComponentData", entity, thin)
    e, eye, ear, beh, squad = j("AiEnemy"), j("SensorEye"), j("SensorEar"), j("Behavior"), j("AiSquadMember")
    mv = lambda s: {"speed": s["0:8"], "locomotion": str(s["4:6"]).lstrip("#") if s["4:6"] else ""}
    combat = e["100:AiEnemyCombatSettings"]
    strafe = combat["16:AiEnemyCombatStrafeLocomotionSettings"]
    rep = combat["68:AiEnemyRepositionSettings"]
    return {
        "behavior_id": beh["0:BehaviorId"], "task_cooldown": beh["4:8"],
        "sight_range": eye["0:8"], "sight_eye": str(eye["20:6"]).lstrip("#"), "hearing_range": ear["0:8"],
        "guard": {**mv(e["0:AiEnemyGuardSettings"]["0:AiEnemyStateMovementSettings"]),
                  "idle_ability": e["0:AiEnemyGuardSettings"]["16:AbilityId"],
                  "idle_interval": e["0:AiEnemyGuardSettings"]["20:8"], "look_interval": e["0:AiEnemyGuardSettings"]["28:8"]},
        "patrol": mv(e["36:AiEnemyPatrolSettings"]["0:AiEnemyStateMovementSettings"]),
        "investigate": {**mv(e["60:AiEnemyInvestigateSettings"]["0:AiEnemyStateMovementSettings"]),
                        "interval": e["60:AiEnemyInvestigateSettings"]["24:8"], "duration": e["60:AiEnemyInvestigateSettings"]["32:8"]},
        "combat": {**mv(combat["0:AiEnemyStateMovementSettings"]),
                   "strafe": {"min": strafe["0:8"], "max": strafe["4:8"], **mv(strafe["8:AiEnemyStateMovementSettings"])},
                   "reposition": {"distance": [rep["0:8"], rep["4:8"]], "interval": [rep["8:8"], rep["12:8"]], "max_range": rep["16:8"]},
                   "engage": [combat["100:8"], combat["104:8"], combat["108:8"]], "aim_time": combat["116:8"],
                   "suppressed_accuracy": combat["132:8"], "close_range": combat["136:8"]},
        "retreat": {"range": e["244:AiEnemyRetreatSettings"]["16:8"], "distance": e["244:AiEnemyRetreatSettings"]["20:8"],
                    "duration": e["244:AiEnemyRetreatSettings"]["28:8"]},
        "flank": {"min": e["468:AiEnemyFlankSettings"]["0:8"], "max": e["468:AiEnemyFlankSettings"]["4:8"],
                  "distance": e["468:AiEnemyFlankSettings"]["8:8"], "interval": e["468:AiEnemyFlankSettings"]["12:8"]},
        "abilities": [e["388:AbilityId"], e["396:AbilityId"], e["400:AbilityId"]],
        "squad": {"follow": squad["0:8"], "spread": squad["4:8"]},
    }


def gameplay(key):
    cfg = json.loads((ar.ROOT / "data/hd2_roster.json").read_text())["units"][key]
    thin = dl.thin_names()
    ent = cfg.get("entity") or cfg["unit"] + "_base"
    inv = dl.component("InventoryComponentData", ent)
    names = ar.known_names()
    items = [struct.unpack_from("<Q", inv, 8 * k)[0] for k in range(6)] if inv else []
    # MountComponent: weapons built onto the body (Devastator arms): MountInfo = entity u64, attach node, side, ...
    mount = dl.component("MountComponentData", ent)
    mounts = {}
    if mount:
        size = len(mount) // 5
        for k in range(5):
            h, node = struct.unpack_from("<QI", mount, size * k)
            if h:
                items.append(h)
                mounts[h] = thin.get(node, "")
    weapons = []
    for h in items:
        if not h:
            continue
        w = weapon(names.get(h, h), thin)  # unnamed entities are looked up by their hash
        if h in mounts:
            w["mounted"] = True
            w["attach"] = mounts[h] or w.get("attach", "")
        weapons.append(w)
    # a turret / emplacement is its own weapon (TurretComponent + ProjectileWeaponComponent on the entity, no inventory)
    own = {n for n, _ in dl.components_of(ent)}
    if not any(w_.get("kind") in ("projectile", "spray") for w_ in weapons) and ("ProjectileWeaponComponentData" in own or "WeaponDataComponentData" in own):
        w_ = weapon(ent, thin)
        if w_.get("projectile"):
            w_.setdefault("kind", "projectile")
            weapons.insert(0, w_)
    melee = cfg.get("melee_damage_type")
    pkg = dl.component("EnemyPackageComponentData", ent)
    banks = [names.get(v, f"{v:016x}") for v in (struct.unpack_from("<Q", pkg, o)[0] for o in (8, 16, 24)) if v] if pkg else []
    g = {"entity": ent, "health": health(ent, thin), "weapons": weapons, "ai": ai(ent, thin),
         "audio_banks": [b_ for b_ in banks if b_],
         "melee": damage(melee) if melee else cfg.get("melee_damage")}
    out = OUT / key
    out.mkdir(parents=True, exist_ok=True)
    (out / "hd2_gameplay.json").write_text(json.dumps(g, indent=1))
    return g


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("key")
    a = ap.parse_args()
    print(json.dumps(gameplay(a.key), indent=1))
