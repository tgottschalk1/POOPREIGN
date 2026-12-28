"""A Valheim creature's weapons: Humanoid default items / random weapon / random sets -> ItemDrop shared data (attack
animation trigger, damage, range, cone, AI ranges and intervals, projectile). Used by vh_extract.py (gameplay.json).

    tools/.venv/Scripts/python.exe tools/valheim/vh_items.py Assets/Characters/Troll/Troll.prefab
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vh_unity as vu  # noqa: E402

SHARED = ("m_name", "m_itemType", "m_aiAttackRange", "m_aiAttackRangeMin", "m_aiAttackInterval", "m_aiAttackMaxAngle", "m_aiPrioritized",
          "m_aiTargetType", "m_aiWhenFlying", "m_aiWhenWalking", "m_aiWhenSwiming", "m_aiInDungeonOnly", "m_aiInMistOnly",
          "m_aiPrioritizedIfAngleCheckValid", "m_aiInvertAngleCheck", "m_aiMaxHealthPercentage", "m_aiMinHealthPercentage",
          "m_aiWhenFlyingAltitudeMin", "m_aiWhenFlyingAltitudeMax", "m_attackForce", "m_damages", "m_blockable", "m_dodgeable",
          "m_attackStatusEffect")
ATTACK = ("m_attackType", "m_attackAnimation", "m_attackRandomAnimations", "m_attackChainLevels", "m_loopingAttack", "m_attackRange",
          "m_attackHeight", "m_attackOffset", "m_attackAngle", "m_attackRayWidth", "m_attackRayWidthCharExtra", "m_maxYAngle",
          "m_hitTerrain", "m_hitFriendly", "m_projectileVel", "m_projectileVelMin", "m_projectileAccuracy", "m_projectileAccuracyMin",
          "m_projectiles", "m_projectileBursts", "m_burstInterval", "m_destroyPreviousProjectile", "m_lowerDamagePerHit",
          "m_speedFactor", "m_speedFactorRotation", "m_attackStartNoise", "m_damageMultiplier", "m_forceMultiplier",
          "m_staggerMultiplier", "m_attackOriginJoint", "m_resetChainIfTargetOutOfRange", "m_requiresReload", "m_randomVelocity",
          "m_launchAngle", "m_useCharacterFacing", "m_attackHeightChar1", "m_attackHeightChar2", "m_chargeAnimationBool", "m_toggleFlying",
          "m_attackKillsSelf")


def deref_go(reader_owner, ptr):
    if not ptr or not ptr.get("m_PathID"):
        return None
    af = reader_owner.assets_file
    if ptr["m_FileID"] == 0:
        obj = af.objects.get(ptr["m_PathID"])
    else:
        ext = af.externals[ptr["m_FileID"] - 1].path.rsplit("/", 1)[-1]
        target = next((f for n, f in af.environment.cabs.items() if n.lower() == ext.lower()), None)
        obj = target.objects.get(ptr["m_PathID"]) if target else None
    return obj.read() if obj is not None else None


def item(owner, ptr):
    go = deref_go(owner, ptr)
    if go is None:
        return None
    idr = vu.script_reader(go, "ItemDrop")
    if idr is None:
        return {"prefab": go.m_Name, "error": "no ItemDrop"}
    sh = idr.read_typetree()["m_itemData"]["m_shared"]
    out = {"prefab": go.m_Name, **{k[2:]: sh.get(k) for k in SHARED if k in sh}}
    a = sh.get("m_attack", {})
    out["attack"] = {k[2:]: a.get(k) for k in ATTACK if k in a}
    proj = a.get("m_attackProjectile")
    if proj and proj.get("m_PathID"):
        pgo = deref_go(idr, proj)
        out["attack"]["projectile"] = projectile(pgo) if pgo is not None else None
    sa = sh.get("m_secondaryAttack", {})
    if sa.get("m_attackAnimation"):
        out["secondary"] = {k[2:]: sa.get(k) for k in ATTACK if k in sa}
    return out


def spawn_ability(go):
    """SpawnAbility fields + the prefab names it spawns (Elder roots, Bonemass skeletons / blobs)."""
    sa = vu.script_reader(go, "SpawnAbility")
    if sa is None:
        return None
    t = sa.read_typetree()
    names = []
    for ptr in t.get("m_spawnPrefab", []):
        g = deref_go(sa, ptr)
        if g is not None:
            names.append(g.m_Name)
    return {"prefabs": names, "min": t.get("m_minToSpawn"), "max": t.get("m_maxToSpawn"), "max_spawned": t.get("m_maxSpawned"),
            "radius": t.get("m_spawnRadius"), "at_target": bool(t.get("m_spawnAtTarget")), "delay": t.get("m_spawnDelay")}


def status_effect(name):
    """A status effect asset by name (Assets/GameElements/StatusEffects/<name>.asset): its health-over-time fields."""
    if not name:
        return None
    path = f"Assets/GameElements/StatusEffects/{name}.asset"
    try:
        env = vu.load_for(path)
    except KeyError:
        return {"name": name}
    for o in env.objects:
        if o.type.name != "AssetBundle":
            continue
        for p, info in o.read().m_Container:
            if p == path:
                t = info.asset.deref().read_typetree()
                return {"name": name, **{k[2:]: t.get(k) for k in ("m_ttl", "m_healthUpFront", "m_healthOverTime", "m_healthOverTimeDuration",
                                                                    "m_healthOverTimeInterval", "m_healthPerTick", "m_tickInterval") if k in t}}
    return {"name": name}


def projectile(go):
    pr = vu.script_reader(go, "Projectile")
    if pr is None:
        sp = spawn_ability(go)
        if sp is not None:  # the attack sets down a spawner (spawn_roots)
            return {"prefab": go.m_Name, "spawn": sp}
        aoe = vu.script_reader(go, "Aoe")
        if aoe is not None:  # an area the attack sets down (bonemass_aoe)
            t = aoe.read_typetree()
            out = {"prefab": go.m_Name, "aoe_radius": t.get("m_radius"), "aoe_ttl": t.get("m_ttl"), "aoe_interval": t.get("m_hitInterval"),
                   "aoe_dodgeable": t.get("m_dodgeable"), "aoe_use_attack": t.get("m_useAttackSettings"),
                   "aoe_hit_enemy": t.get("m_hitEnemy"), "aoe_hit_friendly": t.get("m_hitFriendly"), "aoe_hit_owner": t.get("m_hitOwner")}
            se = status_effect(t.get("m_statusEffect"))
            if se:
                out["status_effect"] = se  # shaman_heal_aoe: SE_Greydwarf_shaman_heal (health over time)
            return out
        return {"prefab": go.m_Name}
    t = pr.read_typetree()
    keep = ("m_damage", "m_aoe", "m_gravity", "m_drag", "m_rayRadius", "m_ttl", "m_hitNoise", "m_stayAfterHitStatic", "m_attackForce",
            "m_spawnOnHit", "m_spawnOnTtl")
    out = {"prefab": go.m_Name, **{k[2:]: t.get(k) for k in keep if k in t}}
    soh = t.get("m_spawnOnHit")
    sgo = deref_go(pr, soh) if soh and soh.get("m_PathID") else None
    if sgo is not None and spawn_ability(sgo):
        out["spawn"] = spawn_ability(sgo)  # bonemass_throw_projectile -> bonemass_spawn
    return out


def weapons(prefab_path, env=None):
    env = env or vu.load_for(prefab_path)
    root = vu.prefab(env, prefab_path)
    hum = vu.script_reader(root, "Humanoid")
    if hum is None:
        return {"error": "no Humanoid"}
    t = hum.read_typetree()
    res = {"default": [item(hum, p) for p in t.get("m_defaultItems", [])],
           "random_weapon": [item(hum, p) for p in t.get("m_randomWeapon", [])],
           "sets": [{"name": s["m_name"], "items": [item(hum, p) for p in s["m_items"]]} for s in t.get("m_randomSets", [])]}
    return res


if __name__ == "__main__":
    print(json.dumps(weapons(sys.argv[1]), indent=1, default=str)[:20000])
