"""DARK SOULS III params in the field names of the Sekiro row builder (tools/convert/sekiro_params.py).

    tools/.venv/Scripts/python.exe tools/ds3/ds3_params.py        # normalise extracted/ds3/params -> params/sekiro_names

Smithbox's DS3 paramdefs name most fields like Sekiro's but with other casing (AtkPhys / atkPhys, Hit0_Radius /
hit0_Radius) and a few different spellings (atkBullet_Id / atkId_Bullet, sfxIdBullet / sfxId_Bullet, homing /
horming). Values are copied unchanged; only names are mapped, so the Sekiro builder reads DS3 rows as they are. Fields
the builder needs and DS3 does not have are listed by check() (none may be silently defaulted).
"""
from contextlib import contextmanager
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "convert"))
import sekiro_params  # noqa: E402
from ds3_common import DS3_ATK_BASE, PARAMS, ROOT, read_json, write_json  # noqa: E402

NAMED = PARAMS / "sekiro_names"
SEKIRO = ROOT / "extracted/sekiro/params/all"
TABLES = ("NpcParam", "NpcThinkParam", "BehaviorParam", "AtkParam_Npc", "Bullet", "SpEffectParam", "SpEffectVfxParam", "ThrowParam")
# Keep this opt-in to DS3: the completed Sekiro roster continues to use its reviewed converter.
_base_bullet_rows = sekiro_params.bullet_rows
DS3_BULLET_FIELDS = (
    "intervalCreateTimeMin", "intervalCreateTimeMax", "intervalCreateWaitTime", "randomCreateRadius",
    "isInheritSpeedToChild", "isInheritSfxToChild", "isHitBothTeam",
    "isPenetrateChr", "isPenetrateObj", "isHitOtherBulletForceEraseA",
    "isHitOtherBulletForceEraseB", "isHitOtherBulletForceEraseC",
    "isHitOtherBulletForceEraseD", "isEnableAutoHoming", "nolockTargetDist",
    "homingAngleX", "targetYOffsetRange", "shootAngleYMaxRandom", "shootAngleXMaxRandom",
    "predictionShootObserveTime", "isSyncBulletCulcDumypolyPos", "isOwnerOverrideInitAngle",
    "bulletSfxDeleteType_byHit", "bulletSfxDeleteType_byLifeDead", "darkDamageDamp",
    "isDisableHitSfx_byChrAndObj", "isCheckWall_byCenterRay", "isHitFlare", "isUseBulletWallFilter",
    "sfxPostureType",
)

# Narrow owner-test candidate, not a blanket change to DS3 spell trajectories.
# 2180110 already had yaw homing/search but missed 7/7 stationary casts. Make
# pitch correction explicit and keep it active through the last 0.3 m rather
# than releasing this 0.1 m projectile 3 m out. NR's -1 pitch fallback and the
# actual target acquisition still need runtime verification; neither is a
# confirmed explanation for the screenshot's vertical sparkle column.
BULLET_AIM_OVERRIDES = {
    2180110: {"homingAngle": 900, "homingAngleX": 900, "homingBeginDist": 0,
              "hormingStopRange": 0.3,
              # 2026-12-14: 0.1 m hit sphere was too thin to register on the player capsule; a normal bolt size
              "hitRadius": 0.4, "hitRadiusMax": 0.4},
}


def apply_bullet_aim_override(row):
    """Reapply only a reviewed source bullet's candidate after source copying."""
    if row.get("source_game") != "DS3":
        return False
    overrides = BULLET_AIM_OVERRIDES.get(row.get("source_bullet"), {})
    before = dict(row["set"])
    row["set"].update(overrides)
    return row["set"] != before


def bullet_rows(source_id, rows, done, visual=None):
    """Preserve DS3's timed emitters as well as impact/expiry children.

    Aldrich's arrow rain and the Judicator's archers are interval children of harmless
    carrier bullets. Dropping intervalCreateBulletId left only their visual effects.
    Marking before recursion also permits the source's cyclic emitter graphs.
    """
    if source_id in done:
        return sekiro_params.ATK_BASE + source_id
    destination = _base_bullet_rows(source_id, rows, done, visual)
    source = sekiro_params.table("Bullet")[source_id]
    row = next(r for r in rows if r["param"] == "Bullet" and r["id"] == destination)
    row["set"].update({k: source[k] for k in DS3_BULLET_FIELDS if k in source})
    # The shared Sekiro converter adds homing to straight shots. Restore DS3's
    # actual trajectory first; aim_bullets separately adapts free aimed releases.
    row["set"].update({k: source[k] for k in ("homingAngle", "hormingStopRange")})
    # DS3's single penetration flag covers characters and objects; NR split it.
    row["set"].update(isPenetrateChr=source["isPenetrate"], isPenetrateObj=source["isPenetrate"],
                      attachEffectType=0)
    # Native visual donors are scaffolding, never DS3 spell replacements. VFX
    # staging fills all three slots from source_sfx, including hit-only effects.
    row["copy_from"] = sekiro_params.VISUALS["emitter"]
    row["set"].update({k: -1 for k in row["source_sfx"]})
    row["source_game"] = "DS3"
    row["source_bullet"] = source_id
    apply_bullet_aim_override(row)
    child = source.get("intervalCreateBulletId", -1)
    if child > 0:
        if child not in sekiro_params.table("Bullet"):
            raise ValueError(f"DS3 bullet {source_id}: missing interval child {child}")
        row["set"]["intervalCreateBulletId"] = bullet_rows(child, rows, done)
    return destination
RENAMES = {
    "Bullet": {"atkBullet_Id": "atkId_Bullet", "hitBulletId": "HitBulletID", "sfxIdBullet": "sfxId_Bullet", "sfxIdHit": "sfxId_Hit",
               "sfxIdFlick": "sfxId_Flick", "autoSearchNpcThinkId": "autoSearchNPCThinkID", "spEffectIdForShooter": "spEffectIDForShooter",
               "homingStopRange": "hormingStopRange", "homingOffsetRange": "hormingOffsetRange", "prevVellocityDirRate": "prevVelocityDirRate",
               "magicDamageDamp": "spelDamageDamp", "IsUseShardHitList": "isUseSharedHitList",
               # These are erase-on-force flags, NOT NR's attachEffectType enum.
               "attachEffectType0": "isHitOtherBulletForceEraseA", "attachEffectType1": "isHitOtherBulletForceEraseB",
               "LaunchType": "sfxPostureType"},
    "NpcParam": {"defPhys": "def_phys", "defMag": "def_mag", "defFire": "def_fire", "defThunder": "def_thunder", "defDark": "def_dark"},
}
# Same byte, other signedness: Smithbox's DS3 def reads these as unsigned, Sekiro / Nightreign as signed; DS3 values
# such as Bullet.shootAngleXZ 241 are -15 degree launch angles (two's complement), so they are reinterpreted.
SIGNED8 = {"Bullet": ("shootAngleXZ",)}
# Fields sekiro_params / ds1_projectile_params read (a missing one is reported, never invented).
REQUIRED = {
    "NpcParam": ["hp", "behaviorVariationId", "superArmorDurability", "turnVellocity", "hitRadius", "hitHeight",
                 *[f"modelDispMask{i}" for i in range(32)]],
    "AtkParam_Npc": ["atkPhys", "atkMag", "atkFire", "atkThun", "atkStam", "atkSuperArmor", "dmgLevel", "isDisableParry",
                     "throwTypeId", "throwFlag", *[f"hit{i}_{k}" for i in range(16) for k in ("Radius", "DmyPoly1", "DmyPoly2")]],
    "Bullet": ["atkId_Bullet", "HitBulletID", "sfxId_Bullet", "sfxId_Hit", "sfxId_Flick", "initVellocity", "maxVellocity",
               "homingAngle", "numShoot", "shootAngle", "shootAngleInterval", "shootAngleXInterval", "hormingStopRange", "life", "dist"],
    "BehaviorParam": ["variationId", "behaviorJudgeId", "refType", "refId"],
}


def rename_map(table, ds3_fields, sekiro_fields):
    lower = {f.lower(): f for f in sekiro_fields}
    explicit = RENAMES.get(table, {})
    out = {}
    for f in ds3_fields:
        if f in explicit:
            out[f] = explicit[f]
        elif f in sekiro_fields:
            out[f] = f
        else:
            out[f] = lower.get(f.lower(), f)
    return out


def normalise():
    NAMED.mkdir(parents=True, exist_ok=True)
    report = {}
    for t in TABLES:
        src = read_json(PARAMS / f"{t}.json")
        sek = read_json(SEKIRO / f"{t}.json")["rows"][0]["fields"]
        names = rename_map(t, src["rows"][0]["fields"], sek)
        rows = [{"id": r["id"], "name": r.get("name"), "fields": {names[k]: v for k, v in r["fields"].items()}} for r in src["rows"]]
        for r in rows:
            for f in SIGNED8.get(t, ()):
                if isinstance(r["fields"].get(f), int) and r["fields"][f] > 127:
                    r["fields"][f] -= 256
        if t == "AtkParam_Npc":
            for r in rows:
                f = r["fields"]
                # DS3 knockback is one field (Sekiro splits direct hit / guard).
                f.setdefault("knockbackDist_DirectHit", f.get("KnockbackDist", 0))
                f.setdefault("directAtkStamDamage", 0)
                # DS3 damage level: dmgLevel_vsPlayer overrides damageLevel against players (0 = not overridden).
                f.setdefault("dmgLevel", f.get("dmgLevel_vsPlayer", 0) or f.get("damageLevel", 0))
        write_json(NAMED / f"{t}.json", {"game": "DS3", "param": t, "renamed_from": "Smithbox DS3 paramdef names",
                                         "source_sha256": src.get("source_sha256"), "rows": rows}, indent=None)
        report[t] = {"rows": len(rows), "renamed": {k: v for k, v in names.items() if k != v}}
    write_json(NAMED / "rename_report.json", report)
    return report


def check():
    missing = {}
    for t, fields in REQUIRED.items():
        have = set(read_json(NAMED / f"{t}.json")["rows"][0]["fields"])
        gone = [f for f in fields if f not in have]
        if gone:
            missing[t] = gone
    return missing


@contextmanager
def source(variant=0):
    """sekiro_params reading DS3 tables in the DS3 attack namespace; restored afterwards. Each variant of a model has
    its own attack / bullet block (DS3_ATK_BASE + variant * 100000000 + source id): variants share source rows but
    not their area scaling (Champion Gundyr hits x2.236 harder than Iudex with the same AtkParam rows)."""
    if not 0 <= variant <= 9:
        raise ValueError("a DS3 model supports at most 10 variants (int32 attack ids)")
    saved = (sekiro_params.PARAMS, sekiro_params.ATK_BASE, dict(sekiro_params._cache), sekiro_params.bullet_rows)
    sekiro_params.PARAMS, sekiro_params.ATK_BASE = NAMED, DS3_ATK_BASE + variant * 100000000
    sekiro_params.bullet_rows = bullet_rows
    sekiro_params._cache.clear()
    try:
        yield sekiro_params
    finally:
        sekiro_params.PARAMS, sekiro_params.ATK_BASE = saved[0], saved[1]
        sekiro_params.bullet_rows = saved[3]
        sekiro_params._cache.clear()
        sekiro_params._cache.update(saved[2])


def table(name):
    return {r["id"]: r["fields"] for r in read_json(NAMED / f"{name}.json")["rows"]}


if __name__ == "__main__":
    normalise()
    gone = check()
    print("missing required fields:", json.dumps(gone, indent=1) if gone else "none")
