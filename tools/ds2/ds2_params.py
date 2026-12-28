"""DARK SOULS II combat data in the shape of the Sekiro row builder (tools/convert/sekiro_params.py), per character.

    tools/.venv/Scripts/python.exe tools/ds2/ds2_params.py c3180 [enemy row]   -> extracted/ds2/src/<chr>/params/

DS2 has no BehaviorParam / AtkParam: an attack clip's TAE hit (2200) / shot (2300) event resolves through the enemy's
behaviour tables to EnemyDamageParam / EnemyBulletParam rows (tools/ds2/ds2_attacks.py). This module gives every
distinct damage chain / bullet a behaviour judge and writes, in Sekiro field names:

    NpcParam.json       one row per DS2 EnemyParam row of the model: hp, stun -> superArmorDurability, turn speed
                        (EnemyMoveParam), body capsule (EnemyCommonParam), all draw masks on
    BehaviorParam.json  variationId = the enemy row's behaviour id, judge -> AtkParam (refType 0) / Bullet (refType 1)
    AtkParam_Npc.json   EnemyDamageParam chain -> damage by attribute (x EnemyParam.damageAdjustRate), stamina, knockback,
                        damage level from the stagger time, hit spheres / capsules (hit<i>_DmyPoly1 / 2, Radius)
    Bullet.json         EnemyBulletParam -> velocities, life, homing, fan counts / angles, child bullet, effects
    tae.json            the TAE in the DS3 dump schema: type 1 / 2 events with 'Behavior Judge ID' (+ the DS2 events)
    dummies.json        {"along": {new dummy: [source dummy, metres]}}: far ends of DS2 capsules (NrTool flver-dummies)

Every value is the source's; nothing is defaulted silently (report.json lists what could not be resolved).
"""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import ds2_attacks  # noqa: E402
from ds2_common import SRC, params, read_json, write_json  # noqa: E402

# DS2 damage attribute (Smithbox DS2S DAMAGE_ATTRIBUTE: 0 Physical, 1 Magic, 2 Lightning, 3 Fire, 4 Dark, 5 Special,
# 6 Poison, 7 Bleed, 8 Durability, 9 Curse, 10 Burn, 11 Toxic, 12 Petrification) -> Nightreign attack field.
# 4 Dark maps to Nightreign's own atkDark (it has one); the status attributes are build-up, not damage, and are listed
# in STATUS so they are dropped from the attack and reported instead of being silently added to atkPhys (the Pursuer's
# 65 curse, Najka's 250 toxic and Sir Alonne's 1082 bleed used to convert into extra physical damage).
ATTRIBUTE = {0: "atkPhys", 1: "atkMag", 2: "atkThun", 3: "atkFire", 4: "atkDark"}
STATUS = {5: "special", 6: "poison", 7: "bleed", 8: "durability", 9: "curse", 10: "burn", 11: "toxic",
          12: "petrification"}
# DS2 status -> the Nightreign SpEffectParam build-up field the DS3 importer already uses
# (build_ds3_enemy.STATUS). DS2's own build-up numbers are kept: they sit in the same range as Nightreign's NPC
# attacks (roster values: bleed 35-100 on the Ogre and Sir Alonne, curse 65 / 200 on the Pursuer, toxic 250 on
# Najka). 'toxic' is DS2's stronger poison and has no exact Nightreign counterpart; it is carried as disease
# (scarlet rot), the only other damage-over-time build-up the engine has. burn / petrification / special /
# durability have no Nightreign analogue at all and are reported, never silently turned into damage.
STATUS_FIELD = {"poison": "poizonAttackPower", "toxic": "diseaseAttackPower", "bleed": "bloodAttackPower",
                "curse": "curseAttackPower"}
DAMAGE_FIELDS = ("atkPhys", "atkMag", "atkFire", "atkThun", "atkDark")
FIRST_SYNTHETIC_DUMMY = 900


def damage_level(stiff, knockback):
    """Nightreign damage level from DS2's stagger time [s] and knockback [m]: 1 small, 2 medium, 3 large, 7 blow."""
    if knockback >= 3:
        return 7
    if stiff >= 1.2 or knockback >= 1.5:
        return 3
    if stiff >= 0.5:
        return 2
    return 1 if stiff > 0 else 0


def row_damage(row, adjust):
    """{attack field: amount} and {status: build-up} of ONE EnemyDamageParam row."""
    values, statuses = {}, {}
    rate = row.get("damageRate", 1)
    rate = 1 if rate is None else rate
    for k in (1, 2, 3):
        amount = row.get(f"damage0{k}", 0)
        if not amount:
            continue
        kind = row.get(f"damageType0{k}", 0)
        if kind in STATUS:
            statuses[STATUS[kind]] = statuses.get(STATUS[kind], 0) + round(amount * rate)
            continue
        field = ATTRIBUTE.get(kind)
        if field is None:  # an attribute neither damage nor a known status: report, never silently physical
            statuses[f"attribute{kind}"] = statuses.get(f"attribute{kind}", 0) + round(amount * rate)
            continue
        values[field] = values.get(field, 0) + round(amount * rate * adjust)
    return values, statuses


def attack_row(chain, adjust, dummies, along, notes=None):
    """AtkParam_Npc fields of one DS2 damage chain (several hit shapes).

    Nightreign gives one attack row one damage value for up to 16 hit shapes, while DS2 gives every row of a
    childDamage chain its own damage. Taking only chain[0] (the old rule) silently produced 0-damage attacks wherever
    DS2 uses a shape-only head row: 13 chains of this roster, 12 of them the Looking Glass Knight's sword combos
    (150400111 / 221 / 231 / 311 / 321 / 331 / 411 / 421 / 441 / 451 / 611 / 711) and the Ogre's 130000811, plus 23
    chains whose head is merely weaker than a child (Guardian Dragon, the Rotten). The per-channel maximum over the
    chain keeps the real hit without summing shapes that are alternatives of the same hit."""
    first = chain[0][1]
    values = {k: 0 for k in DAMAGE_FIELDS}
    statuses, per_row = {}, []
    for did, row in chain:
        row_values, row_status = row_damage(row, adjust)
        per_row.append((did, sum(row_values.values())))
        for k, v in row_values.items():
            values[k] = max(values[k], v)
        for k, v in row_status.items():
            statuses[k] = max(statuses.get(k, 0), v)
    # stagger / knockback come from the row that actually carries the damage
    strongest = max(chain, key=lambda c: sum(row_damage(c[1], adjust)[0].values()))[1]
    if statuses:
        # carried on the row for build_ds2_enemy.apply_statuses; sekiro_params.attack_values builds its output from an
        # explicit field list, so this private key never reaches the regulation
        values["ds2_status"] = statuses
    unmapped = {k: v for k, v in statuses.items() if k not in STATUS_FIELD}
    if notes is not None and (len({t for _, t in per_row}) > 1 or unmapped):
        notes.append({"chain": [c[0] for c in chain], "row_totals": per_row, "used": sum(values.values()),
                      "status_without_nightreign_equivalent": unmapped or None})
    values.update(atkStam=round(strongest.get("staminaDamage", 0)), atkSuperArmor=round(strongest.get("staminaDamage", 0) / 4),
                  dmgLevel=damage_level(strongest.get("stiff", 0), strongest.get("knockBackPower", 0)),
                  knockbackDist_DirectHit=strongest.get("knockBackPower", 0), isDisableParry=0, throwFlag=0, throwTypeId=0)
    # The chain's own hit volume, read straight off EnemyDamageParam and independent of which shapes survive the
    # anchor test below. A bullet's sphere is this radius (bullet_collision): deriving it from the emitted shapes
    # instead let a dropped anchor silently replace it with a default (the Giant Lord's 130970621 shipped 0.3 for a
    # source 1.5, Najka's 150301220 0.3 for 0.2, 2026-11-01).
    source_radius = max((row.get("radius", 0) or 0) for _, row in chain)
    shapes, missing = [], []
    for _, row in chain:
        dmy = row.get("hitDummyPolyId", -1)
        second = -1
        # A shape whose anchor the model does not have is dropped, not emitted: Nightreign reads hit<i>_DmyPoly1 -1
        # (and an id the FLVER lacks) as the character master, so the swing became an invisible sphere at the boss's
        # feet that connected on body contact and that attack_reach could not measure either.
        if dummies and dmy not in dummies:
            missing.append(dmy)
            continue
        # a capsule far end only for a dummy the model has (Najka's 150301220 names dummy 0: flver-dummies refused it)
        if row.get("hitModelType", 0) == 1 and row.get("length", 0) > 0 and dmy in dummies:
            key = (dmy, round(row["length"], 3))
            if key not in along:
                nxt = FIRST_SYNTHETIC_DUMMY
                while nxt in dummies or nxt in along.values():  # never overwrite a dummy the model already has
                    nxt += 1
                along[key] = nxt
            second = along[key]
        shapes.append({"dummy": dmy, "dummy2": second, "radius": row.get("radius", 0), "weapon": row.get("hitDummyPolyType", 0) == 1})
    if notes is not None and len(shapes) > 16:
        notes.append({"chain": [c[0] for c in chain], "omitted_chain_shapes": len(shapes) - 16})
    for i in range(16):
        s = shapes[i] if i < len(shapes) else None
        values[f"hit{i}_Radius"] = s["radius"] if s else 0
        values[f"hit{i}_DmyPoly1"] = s["dummy"] if s else -1
        values[f"hit{i}_DmyPoly2"] = s["dummy2"] if s else -1
    return values, shapes, sorted(set(missing)), source_radius


def bullet_collision(bullet_table, attacks, roots, behavior, source_radii, report=None):
    """A DS2 bullet's damage row describes the bullet's own sphere (radius; its hitDummyPolyId is only the shot's emitter,
    already used): Bullet.hitRadius gets that radius and the attack row loses the shapes, which Nightreign would place
    on the shooter's dummies (201 / 907 ...: the projectile itself had no hit volume, every DS2 shot missed, owner
    2026-10-28). Rows also used by a melee judge keep their shapes.

    The radius comes from `source_radii` (EnemyDamageParam.radius, attack_row), never from the emitted hit shapes: a
    bullet row's anchor is the emitter dummy, and DS2 names a 0 sentinel there on rows no model has a dummy 0 for
    (Najka 150301220, Giant Lord 130970621), so the shape is dropped and reading the radius back off the attack row
    returned 0 -> the 0.3 default. `defaulted_bullet_radii` reports the rows where the source itself carries no
    radius, instead of letting the default pass as source data."""
    melee = {ref["refId"] for refs in behavior.values() for ref in refs.values() if ref["refType"] == 0}
    radii = {}
    for root in roots:
        a = attacks.get(root)
        if a is None:
            continue
        r = source_radii.get(root, 0) or 0
        if not r:
            r = 0.3
            if report is not None:
                report.setdefault("defaulted_bullet_radii", []).append(root)
        radii[root] = r
        if root not in melee:
            for i in range(16):
                a.update({f"hit{i}_Radius": 0, f"hit{i}_DmyPoly1": -1, f"hit{i}_DmyPoly2": -1})
            # the dropped anchor was only this shot's emitter, not a lost melee hit volume: a bullet-only root's
            # shapes are stripped here regardless, so it must not be reported as a model missing a dummy
            if report is not None:
                report.get("missing_dummies", {}).pop(root, None)
                without = report.get("attacks_without_hit_shape")
                if without and root in without:
                    without.remove(root)
    for row in bullet_table.values():
        if row.get("hitRadius", -1) <= 0 and row.get("atkId_Bullet", -1) in radii:
            row["hitRadius"] = radii[row["atkId_Bullet"]]
    return {str(k): v for k, v in sorted(radii.items())}


def wrap180(a):
    return ((a + 180) % 360) - 180


def pick_emitter(origin, dummies):
    """The dummy a shot leaves from. DS2 stores none, so the shot's own damage row hit origin is used; the fallbacks
    must be dummies the model actually has. The old chain ended in a bare `1` that was never checked, so a model
    without dummy 1 (DS2's 255 sentinel appears on the Demon of Song and the Guardian Dragon) shipped a Dummy Poly ID
    the FLVER does not contain."""
    if origin in dummies and origin >= 0:
        return origin, "damage row hit origin"
    for candidate in (100, 1, 220, 9):
        if candidate in dummies:
            return candidate, f"fallback {candidate} (DS2 stores no emitter; row origin {origin} is not on the model)"
    if dummies:
        return min(dummies), f"fallback {min(dummies)} (no conventional emitter dummy on this model)"
    return -1, "no dummies on the model: the shot leaves from the character root"


def dummy_forwards(dump):
    """{dummy id: reference-pose forward in model space} from NrTool's mesh dump, for the build report.

    DS2 FLVER dummies carry FromSoft's own orientation convention, the same one the DS3 import leaves untouched and
    that works in game; this is recorded rather than rewritten so a runtime check can confirm it per model instead of
    an axis being forced (the RoR2 roster forces -Z because its dummies are synthesised from Unity data, not FLVERs)."""
    if not dump:
        return {}
    bind = dump.get("bind") or []
    out = {}
    for d in dump.get("dummies", []):
        f = d.get("forward")
        parent = d.get("parent", -1)
        if not f:
            continue
        if 0 <= parent < len(bind):
            m = bind[parent]
            f = [f[0] * m[0] + f[1] * m[4] + f[2] * m[8],
                 f[0] * m[1] + f[1] * m[5] + f[2] * m[9],
                 f[0] * m[2] + f[1] * m[6] + f[2] * m[10]]
        length = math.sqrt(sum(x * x for x in f)) or 1.0
        out[d["id"]] = [round(x / length, 4) for x in f]
    return out


def bullet_row(b, attack_id, notes=None):
    """Bullet fields (Sekiro names) of a DS2 EnemyBulletParam row; angles radians -> degrees.

    DS2 angles (read from the data, the Smithbox labels are guesses): shootAngle is the launch pitch (positive up:
    the Covetous Demon's vomit lobs at +30 / +32 / +34 deg with gravity, simultaneouslyAngleY = 2 deg per bullet) and
    shootAngleXZ the yaw of the FIRST bullet of a fan, simultaneouslyAngleXZ the yaw step (the Pursuer's three curse
    orbs: -65 / 0 / +65). Nightreign's shootAngle (yaw) / shootAngleXZ (elevation) are the centre of a fan that the
    intervals spread symmetrically, so the DS2 start angles are moved to the fan centre.

    `dist` is Nightreign's 射程距離: the distance past which the damp fields attenuate the damage, AND the value
    `nolockTargetDist = -1` refers to. It used to be hard-coded to 0, which means "no target" for an unlocked shooter
    (NR paramdef: 非ロック時ターゲット射程距離, -1 = use 射程距離, 0 = ターゲットなし), so every DS2 bullet flew
    without a target and all the homing the aim pass configures was dead - the owner's "projectiles not aimed at the
    player". It also started the donor's damage damping at the muzzle (the physical visual donor 10170000 has
    damageDamp 100 %/s). Both are fixed here: a real range from the shot's own flight, and the damps explicitly 0."""
    deg = math.degrees
    speed = b.get("initialVelocity", 0)
    top = max(speed, b.get("maxSpeed", 0))
    life = b.get("bulletLife", 0)
    n = max(1, b.get("simultaneouslyNum", 1))
    yaw_step, pitch_step = deg(b.get("simultaneouslyAngleXZ", 0)), deg(b.get("simultaneouslyAngleY", 0))
    yaw = wrap180(deg(b.get("shootAngleXZ", 0)) + (n - 1) / 2 * yaw_step)
    pitch = deg(b.get("shootAngle", 0)) + (n - 1) / 2 * pitch_step
    if abs(pitch) > 90 and notes is not None:  # Nightreign's elevation is an s8 limited to +-90
        notes.append({"clamped_pitch": round(pitch, 1)})
    pitch = max(-90, min(90, pitch))
    # Repeat volleys: DS2 fires automaticShootNum bursts automaticInterval apart; Nightreign expresses that as numShoot
    # with a non-zero shootInterval. Simultaneous fans keep their own spread, so the two counts multiply.
    volleys = max(1, b.get("automaticShootNum", 1))
    if volleys > 1 and n == 1:  # a pure burst: the per-shot angle step is the volley's, not the fan's
        yaw_step, pitch_step = deg(b.get("automaticAngleXZ", 0)), deg(b.get("automaticAngleY", 0))
    row = {"atkId_Bullet": attack_id if attack_id else -1,
           "sfxId_Bullet": b.get("bulletSfxId", 0) or -1, "sfxId_Hit": b.get("explosionSfxId", 0) or -1, "sfxId_Flick": -1,
           "initVellocity": speed, "maxVellocity": top, "minVellocity": 0,
           "accelTime": b.get("acceleStartTime", 0), "accelInRange": b.get("acceleration", 0), "accelOutRange": b.get("acceleration", 0),
           "life": life, "dist": round(max(60.0, top * max(life, 0)), 1), "hitRadius": -1, "hitRadiusMax": -1,
           "damageDamp": 0, "spelDamageDamp": 0, "fireDamageDamp": 0, "thunderDamageDamp": 0, "darkDamageDamp": 0,
           "homingAngle": round(deg(b.get("homingAngle", 0))) if b.get("enableAutoHoming", 0) or b.get("homingAngle", 0) else 0,
           "homingBeginDist": 0, "hormingStopRange": b.get("homingStopTargetDistance", 0),
           "numShoot": n * volleys, "shootInterval": b.get("automaticInterval", 0) if volleys > 1 else 0,
           "shootAngle": round(yaw),
           "shootAngleInterval": round(yaw_step), "shootAngleXInterval": round(pitch_step),
           "shootAngleXZ": round(pitch),
           "gravityInRange": b.get("gravityValue", 0), "gravityOutRange": b.get("gravityValue", 0),
           # DS2's own launch scatter: 方向精度 (upDownAccuracy / rightLeftAccuracy, radians) is the random spread
           # around the aim. Nightreign has the same thing as 発射角度乱数 / 発射仰角乱数 in degrees. Without it every
           # DS2 shot left on an exact line, so a volley that is meant to scatter (141 of 860 source rows set one of
           # these) landed as a single point.
           "shootAngleYMaxRandom": round(deg(b.get("rightLeftAccuracy", 0) or 0), 1),
           "shootAngleXMaxRandom": round(deg(b.get("upDownAccuracy", 0) or 0), 1),
           # 補正角度 (left/right): how far DS2 lets the shot be turned onto the target at launch. Nightreign's
           # equivalent only applies to a shooter with an engine lock-on, which a DLL-driven NPC never has
           # (AGENTS.md), so this is carried for fidelity and the actual aiming is done by the homing in aim_bullets.
           "lockShootLimitAng": round(deg(b.get("rightleftCorrectAngle", 0) or 0))}
    if volleys > 1 and notes is not None:
        notes.append({"volleys": volleys, "interval": b.get("automaticInterval", 0), "simultaneous": n})
    return row


def merge_hit_windows(events, behavior, attacks, model):
    """Native TAE permits one active melee behavior. Union overlapping DS2
    contact/weapon shapes under one judge, retaining the strongest damage row.
    Otherwise a harmless body contact can suppress the actual sword hit.
    """
    from copy import deepcopy
    next_judge = max((j for rows in behavior.values() for j in rows), default=0) + 1
    merged, merged_ids = [], {}
    for anim in events:
        hits = sorted((e for e in anim["events"] if e["type"] == 1), key=lambda e: (e["start"], e["end"]))
        groups = []
        for e in hits:
            if groups and e["start"] < max(x["end"] for x in groups[-1]) - 1e-5:
                groups[-1].append(e)
            else:
                groups.append([e])
        for group in groups:
            if len(group) < 2:
                continue
            if len(merged) >= 100 or next_judge >= 1000:
                raise ValueError(f"{model}: merged hit-window namespace exhausted")
            judge = next_judge
            next_judge += 1
            merged_note = {}  # per group: it used to be bound inside the variation loop below (stale / unbound)
            old = [int(e["params"]["Behavior Judge ID"]) for e in group]
            for variation, refs in behavior.items():
                sources = [attacks[refs[j]["refId"]] for j in old if j in refs and refs[j]["refType"] == 0]
                if not sources:
                    continue
                sources.sort(key=lambda a: sum(a.get(k, 0) for k in DAMAGE_FIELDS), reverse=True)
                row = deepcopy(sources[0])
                # Keep every element the merged windows carried: taking only the strongest row's values deleted the
                # elemental half of any window where DS2 pairs a physical weapon row with an elemental one (max, not
                # sum, so a duplicate body contact of the same hit does not double it).
                for k in DAMAGE_FIELDS + ("atkStam", "atkSuperArmor", "dmgLevel"):
                    row[k] = max(a.get(k, 0) for a in sources)
                statuses = {}
                for a in sources:
                    for k, v in (a.get("ds2_status") or {}).items():
                        statuses[k] = max(statuses.get(k, 0), v)
                row.pop("ds2_status", None)
                if statuses:
                    row["ds2_status"] = statuses
                shapes = list(dict.fromkeys((a[f"hit{i}_DmyPoly1"], a[f"hit{i}_DmyPoly2"], a[f"hit{i}_Radius"])
                                           for a in sources for i in range(16) if a[f"hit{i}_Radius"] > 0))
                if len(shapes) > 16:
                    # Keep every shape of the damaging row before auxiliary body
                    # contacts. The native attack format has sixteen slots.
                    merged_note = {"animation": anim["id"], "omitted_auxiliary_shapes": len(shapes) - 16}
                for i in range(16):
                    d1, d2, radius = shapes[i] if i < len(shapes) else (-1, -1, 0)
                    row.update({f"hit{i}_DmyPoly1": d1, f"hit{i}_DmyPoly2": d2, f"hit{i}_Radius": radius})
                # Variations with identical hit rows share the merged attack; variations that differ (weapon sets, or
                # two variants of a model with different damageAdjustRates) get their own row.
                attack_id = merged_ids.get((variation, len(merged)))
                if attack_id is None:
                    attack_id = next((i for i, r in attacks.items()
                                      if 197000000 + model * 100 <= i < 197000000 + model * 100 + 100 and r == row), None)
                if attack_id is None:
                    if len(merged_ids) >= 100:
                        raise ValueError(f"{model}: merged attack namespace exhausted")
                    attack_id = 197000000 + model * 100 + len(merged_ids)
                merged_ids[(variation, len(merged))] = attack_id
                attacks[attack_id] = row
                refs[judge] = {"refType": 0, "refId": attack_id}
            replacement = {"type": 1, "start": min(e["start"] for e in group), "end": max(e["end"] for e in group),
                           "params": {"Behavior Judge ID": judge}, "ds2": {"merged_judges": old}}
            anim["events"] = [e for e in anim["events"] if all(e is not x for x in group)] + [replacement]
            merged.append({"animation": anim["id"], "judges": old, "merged": judge, **merged_note})
    return merged


def translate(chr_id, extra_enemies=(), imported=None):
    src = SRC / chr_id
    tae = read_json(src / "tae.json")
    dump = read_json(src / "mesh_dump.json") if (src / "mesh_dump.json").exists() else None
    dummies = {d["id"] for d in dump["dummies"]} if dump else set()
    dummy_forward = dummy_forwards(dump)
    model = int(chr_id[1:])
    # ROOT is two levels above extracted/ds2; keep source assets under extracted.
    from ds2_common import ROOT
    grabs_path = ROOT / "data/ds2_grabs.json"
    grabs = read_json(grabs_path)["models"].get(chr_id, []) if grabs_path.exists() else []
    grab_slots = {g["source_row"]: g["slot"] for g in grabs}
    owners = {g["owner"] for g in grabs}
    # the model's own EnemyParam rows plus roster variants placed on it from elsewhere (the Darklurker's clone row 506200
    # names the stub model c5062 but is the Darklurker)
    enemies = {i: r for i, r in params("EnemyParam").items() if r["modelId"] == model or i in set(extra_enemies)}
    weapons, move, common = params("EnemyEquipWeaponParam"), params("EnemyMoveParam"), params("EnemyCommonParam")
    damage_rows, bullets = params("EnemyDamageParam"), params("EnemyBulletParam")
    npc, behavior, attacks, bullet_table, along, report = {}, {}, {}, {}, {}, {"unresolved": [], "missing_dummies": {}}
    bullet_pairs, bullet_roots, source_radii = {}, set(), {}
    attack_ids, first_adjust, adjust_rows, private_variations = {}, {}, [], {}

    def add_damage(did, adjust, chain=None):
        """Destination attack row for a DS2 damage chain under one variant's damageAdjustRate.

        The row used to be cached by the DS2 row id alone, so variants of one model that share a damage row but not
        their damageAdjustRate all got whichever variant was converted first: the strong Ogre (EnemyParam 300002,
        adjust 1.029) was hitting for the ordinary Ogre's 0.534. Rows are now private per (row, adjust)."""
        chain = chain if chain is not None else ds2_attacks.damage_chain(did)
        if not chain:
            return None
        source = chain[0][0]
        key = (source, round(adjust, 4))
        if key in attack_ids:
            return attack_ids[key]
        if key[1] == first_adjust.setdefault(source, key[1]):
            root = source
        else:
            if len(adjust_rows) >= 100:
                raise ValueError(f"{chr_id}: per-variant attack block exhausted")
            root = 198000000 + model * 100 + len(adjust_rows)
            adjust_rows.append({"source": source, "adjust": key[1], "row": root})
        attack_ids[key] = root
        notes = []
        values, shapes, missing, source_radius = attack_row(chain, adjust, dummies, along, notes)
        attacks[root] = values
        source_radii[root] = source_radius
        if not shapes:
            # harmless for a shot (bullet_collision strips a bullet row's shapes anyway), but a melee judge with no
            # hit volume can never connect: the final report lists these against bullet_roots
            report.setdefault("attacks_without_hit_shape", []).append(root)
        if chain[0][1].get("grabParamId") in grab_slots:
            attacks[root].update(throwFlag=1, throwTypeId=0)
        if missing:
            report["missing_dummies"][root] = missing
        if notes:
            report.setdefault("damage_notes", []).append({"row": root, "source": source, "notes": notes})
        return root

    def add_bullet(bid, did, adjust):
        # DS2 supplies projectile physics and damage independently, including in
        # TAE 2301. One physics row can carry several different attacks.
        pair = (bid, did)
        if pair in bullet_pairs:
            return bullet_pairs[pair]
        if len(bullet_pairs) >= 100:
            raise ValueError(f"{chr_id}: synthetic bullet pair block exhausted")
        key = 196000000 + model * 100 + len(bullet_pairs)
        bullet_pairs[pair] = key
        root = add_damage(did, adjust)
        if root:
            bullet_roots.add(root)
        else:
            # A bullet with no damage row becomes a projectile with atkId_Bullet -1 and no hit sphere: it flies and
            # does nothing. That used to pass every offline gate silently, so it is reported here.
            report.setdefault("bullets_without_damage", []).append({"bullet": bid, "damage_id": did})
        b = bullets[bid]
        notes = []
        bullet_table[key] = bullet_row(b, root, notes)
        if bullet_table[key]["life"] == 0:
            # DS2 and Nightreign agree that a negative life means "no limit"; only an exact 0 would expire the bullet
            # before it could do anything, so negatives are passed through (Lud & Zallen's 167900000 is -1).
            bullet_table[key]["life"] = 0.1
        # DS2 decides WHEN a child appears; Nightreign has 'on hit' (HitBulletID) and a timer
        # (intervalCreateBulletId after intervalCreateWaitTime, every intervalCreateTimeMin..Max).
        # Mapping a timed child onto HitBulletID meant a stationary, damage-less parent never hit anything and the
        # child never appeared: Najka's ground spears (150301210-214 -> 150301220, 631 magic), Lud & Zallen's
        # eruptions (167900810/812-815 -> 167900811, 681), the Giant Lord's trail (130970620, every 0.06 s).
        timed = bool(b.get("isChildeLife", 0) or b.get("isChildeContinue", 0))
        children = [(b.get(f"childeBulletId{s}", 0), b.get(f"childeDamageId{s}", 0)) for s in ("", "02", "03")]
        children = [(cb, cd) for cb, cd in children if cb > 0 and cb in bullets]
        bullet_table[key].update(HitBulletID=-1, intervalCreateBulletId=-1)
        if children:
            converted = [add_bullet(cb, cd, adjust) for cb, cd in children]
            if timed:
                wait = b.get("childeDelay", 0) or (b.get("bulletLife", 0) if b.get("isChildeLife", 0) else 0)
                step = b.get("childeInterval", 0) if b.get("isChildeContinue", 0) else 0
                bullet_table[key]["intervalCreateBulletId"] = converted[0]
                bullet_table[key]["intervalCreateWaitTime"] = round(wait, 3)
                # a life child fires once: an interval longer than the parent's remaining life
                bullet_table[key]["intervalCreateTimeMin"] = bullet_table[key]["intervalCreateTimeMax"] = round(step or 99, 3)
                # the parent must outlive its own wait for the timed creation to happen
                bullet_table[key]["life"] = max(bullet_table[key]["life"], round(wait + 0.2, 3))
                if len(converted) > 1:
                    bullet_table[key]["HitBulletID"] = converted[1]
            else:
                bullet_table[key]["HitBulletID"] = converted[0]
                if len(converted) > 1:  # a second simultaneous explosion child: fire it on a zero-wait timer
                    bullet_table[key]["intervalCreateBulletId"] = converted[1]
                    bullet_table[key]["intervalCreateWaitTime"] = round(b.get("childeDelay", 0), 3)
                    bullet_table[key]["intervalCreateTimeMin"] = bullet_table[key]["intervalCreateTimeMax"] = 99
            if len(converted) > 2:
                # Nightreign has two child links per bullet (on hit + on a timer). A DS2 row with three children is
                # chained instead of dropped: the third is attached to the second converted child's free link, so it
                # still appears, one step further down the chain, rather than vanishing.
                extra = converted[2:]
                host = bullet_table[converted[1]]
                for child in extra:
                    free = next((f for f in ("HitBulletID", "intervalCreateBulletId") if host.get(f, -1) <= 0), None)
                    if free is None:
                        report.setdefault("additional_bullet_children", []).append(
                            {"bullet": bid, "dropped": child, "why": "both child links of the host are taken"})
                        continue
                    host[free] = child
                    if free == "intervalCreateBulletId":
                        host["intervalCreateWaitTime"] = round(b.get("childeDelay", 0), 3)
                        host["intervalCreateTimeMin"] = host["intervalCreateTimeMax"] = 99
                    report.setdefault("chained_bullet_children", []).append(
                        {"bullet": bid, "child": child, "attached_to": converted[1], "link": free})
        if notes:
            report.setdefault("bullet_notes", []).append({"bullet": bid, "notes": notes})
        return key
    judges = {}  # (kind, source id) -> judge
    events_out = []
    for enemy_id, e in sorted(enemies.items()):
        behaviour_ids = sorted({weapons[e[f"equipWeaponAId0{k}"]]["behaviorId"] for k in range(6)
                                if e.get(f"equipWeaponAId0{k}", 0) in weapons})
        mv, cm = move.get(e["moveId"], {}), common.get(e["commonId"], {})
        slots = [weapons[e[f"equipWeaponAId0{k}"]]["behaviorId"] if e.get(f"equipWeaponAId0{k}", 0) in weapons else None for k in range(6)]
        npc[enemy_id] = {"enemy_param": enemy_id, "hp": e["hitPoint"], "behaviorVariationId": behaviour_ids[0] if behaviour_ids else 0,
                         "superArmorDurability": e.get("stunMaxValue", 0),
                         "turnVellocity": round(math.degrees(mv.get("fWalkRotationSpeedOnHighSpeed", math.pi))),
                         "hitRadius": cm.get("fHitRadius", 0.5), "hitHeight": cm.get("fHitHeight", 2.0),
                         **{f"modelDispMask{i}": 1 for i in range(32)},
                         "weapon_slots": slots, "ds2": {"behaviour_ids": behaviour_ids, "damage_adjust": e.get("damageAdjustRate", 1),
                                 "walk_speed": mv.get("fWalkSpeedMax"), "dash_speed": mv.get("fDashSpeedMax"),
                                 "stamina": e.get("staminaPoint"), "poise_recovery": e.get("poiseRecoveryValue"),
                                 "hp_ng_plus": [e.get(f"hitPoint0{k}") for k in range(2, 9)]}}
    # One judge per TAE hit / shot event (clip, event): the TAE is shared by every variant of the model, and each
    # variant's behaviour id resolves the same judge to its own damage / bullet row.
    behaviour_ids = sorted({b for n in npc.values() for b in n["ds2"]["behaviour_ids"]})
    # an attack clip a65_GG_WRS0 belongs to weapon slot W - 1: only that slot's behaviour ids resolve its events (the
    # Last Giant's arm attacks a65_GG_2xx0 use his second weapon's behaviour 309610)
    def slot_behaviours(anim_id):
        w = anim_id % 10000 // 1000
        if anim_id // 1000000 != 65 or w < 1:
            return behaviour_ids
        own = sorted({n["weapon_slots"][w - 1] for n in npc.values() if w - 1 < 6 and n["weapon_slots"][w - 1] is not None})
        return own or behaviour_ids

    def adjusts_of(behaviour_id):
        """Every distinct damageAdjustRate among the variants that use this behaviour table."""
        found = sorted({round(n["ds2"]["damage_adjust"], 4) for n in npc.values()
                        if behaviour_id in n["ds2"]["behaviour_ids"]})
        return found or [1.0]

    def variation_for(behaviour_id, adjust):
        """Destination behaviour variation: the DS2 id for the first rate, a private one for each further rate.

        Keyed by (behaviour, rate), not by the rate's index: several behaviour tables of one model can share a rate
        list (the mirror phantoms have three behaviours each with rates [1, 1.045]) and an index-only key collapsed
        them onto one variation, so the last behaviour's judges overwrote the others'."""
        rates = adjusts_of(behaviour_id)
        key = (behaviour_id, round(adjust, 4))
        if not rates or key[1] == rates[0]:
            return behaviour_id
        if key not in private_variations:
            if len(private_variations) >= 100:
                raise ValueError(f"{chr_id}: private behaviour variation block exhausted")
            private_variations[key] = 199000000 + model * 100 + len(private_variations)
        return private_variations[key]

    for anim in tae:
        out = {"id": anim["id"], "header": anim.get("header"), "events": []}
        for index, e in enumerate(anim["events"]):
            ev = dict(e)
            if e["type"] == 280100:  # Set Character Turn Rate (deg/s) -> DS3 TAE 224 turn speed
                ev = {"type": 224, "start": e["start"], "end": e["end"], "params": {"Turn Speed": e["params"].get("Turn Rate", "0")},
                      "ds2": {"type": 280100}}
            elif e["type"] in (2200, 2202, 2300, 2301) or (e["type"] == 2201 and anim["id"] in owners):
                judge, info = None, {}
                # one pass per (behaviour table, damageAdjustRate): variants of a model can share a behaviour and
                # still hit for different amounts (the ordinary Ogre 0.534 vs the strong Ogre 1.029)
                for behaviour_id, adjust in [(b, a) for b in slot_behaviours(anim["id"]) for a in adjusts_of(b)]:
                    variation = variation_for(behaviour_id, adjust)
                    if e["type"] == 2201:
                        r = ds2_attacks.resolve(behaviour_id, anim["id"], {"type": 2200, "params": {"ID": e["params"].get("f0", "0")}})
                        r["damage"] = r.get("grab", [])
                    elif e["type"] == 2202:
                        r = {"damage": ds2_attacks.damage_chain(int(e["params"]["Player Damage ID"]))}
                    elif e["type"] == 2301:
                        r = {"bullet": int(e["params"]["ID 1"]), "damage_id": int(e["params"]["ID 2"])}
                    else:
                        r = ds2_attacks.resolve(behaviour_id, anim["id"], e)
                    ref = None
                    if e["type"] in (2200, 2201, 2202) and r.get("damage"):
                        root = add_damage(r["damage"][0][0], adjust, r["damage"])
                        ref = {"refType": 0, "refId": root}
                        info = {"damage": root, "move": r.get("move"), "range": r.get("range")}
                    elif e["type"] in (2300, 2301) and r.get("bullet", -1) in bullets:
                        bid = r["bullet"]
                        slot = int(e.get("params", {}).get("f0", 0))
                        act = ds2_attacks.action(behaviour_id, anim["id"])
                        did = r.get("damage_id", -1)
                        if did is None or did <= 0:
                            # the action's damage slot that matches the bullet slot, then any other filled slot: DS2
                            # does not guarantee the two slot lists are parallel and an unresolved id leaves an
                            # inert projectile (ds2_bullet_audit.py "damageless_root")
                            fields = act[3] if act and act[0] == "action" else {}
                            did = next((fields[f"DamageId{i:02d}"] for i in (slot, 0, 1, 2)
                                        if fields.get(f"DamageId{i:02d}", -1) > 0), -1)
                        converted = add_bullet(bid, did, adjust)
                        ref = {"refType": 1, "refId": converted}
                        # DS2 stores no emitter for a shot: the hit origin of its own damage row, else the weapon root
                        root = bullet_table[converted]["atkId_Bullet"]
                        origin = attacks.get(root, {}).get("hit0_DmyPoly1", -1) if root and root > 0 else -1
                        emitter, why = pick_emitter(origin, dummies)
                        info = {"bullet": bid, "range": r.get("range"), "emitter": emitter, "emitter_source": why,
                                "emitter_forward": dummy_forward.get(emitter)}
                        report.setdefault("emitters", {})[str(bid)] = info
                    if ref is None:
                        report["unresolved"].append({"anim": anim["id"], "type": e["type"], "start": e["start"], "behaviour": behaviour_id})
                        continue
                    if judge is None:
                        judge = len(judges) + 1
                        judges[(anim["id"], index)] = judge
                    behavior.setdefault(variation, {})[judge] = ref
                if judge is not None:
                    ev = {"type": 304 if e["type"] == 2201 else 1 if e["type"] in (2200, 2202) else 2, "start": e["start"], "end": e["end"],
                          "params": {"Behavior Judge ID": judge, **({"Dummy Poly ID": info["emitter"], "Enable": 1} if e["type"] in (2300, 2301) else {})},
                          "ds2": {"type": e["type"], **info}}
            out["events"].append(ev)
        if anim["id"] in owners:
            for ev in out["events"]:
                if ev["type"] != 304:
                    continue
                judge = ev["params"]["Behavior Judge ID"]
                for refs in behavior.values():
                    if judge not in refs or refs[judge]["refType"] != 0:
                        continue
                    attack = attacks[refs[judge]["refId"]]
                    attack.update(throwFlag=2, throwTypeId=0)
        events_out.append(out)
    report["merged_hit_windows"] = merge_hit_windows(events_out, behavior, attacks, model)
    report["bullet_radii"] = bullet_collision(bullet_table, attacks, bullet_roots, behavior, source_radii, report)
    # Nightreign gives an NPC one behaviour variation: every judge its other weapon slots resolve (judges are unique per
    # TAE event, so they cannot clash) is also listed under the row's own variation
    # Rows the roster actually spawns. A model's param table also carries rows nobody imports, and giving those the
    # fallback below only doubled the BehaviorParam table with judges nothing reads.
    imported_rows = set(imported) if imported is not None else {i for i, n in npc.items() if n["ds2"]["behaviour_ids"]}
    for n in npc.values():
        adjust = n["ds2"]["damage_adjust"]
        if n["ds2"]["behaviour_ids"]:
            n["behaviorVariationId"] = variation_for(n["ds2"]["behaviour_ids"][0], adjust)
        own = behavior.setdefault(n["behaviorVariationId"], {})
        donors = {variation_for(x, adjust) for x in n["weapon_slots"] if x is not None}
        for b in donors:
            for j, ref in behavior.get(b, {}).items():
                own.setdefault(j, ref)
        if not own and n["enemy_param"] in imported_rows:
            # A variant the roster actually imports whose behaviour id resolves nothing would reach Nightreign with no
            # BehaviorParam and no AtkParam at all, i.e. as a harmless prop; the model's populated variation is the
            # faithful stand-in. Restricted to imported rows: a model's param table also carries rows nobody spawns
            # (c5030's row 5030 has no behaviour ids at all) and duplicating the table for those only added junk.
            # NOTE: the Darklurker's clone (EnemyParam 506200) was suspected to need this and does NOT - it resolves
            # 8 judges of its own against the owner's data. No roster row currently triggers the fallback.
            donor = next((b for b in behaviour_ids if behavior.get(b)), None)
            if donor is None:
                raise ValueError(f"{chr_id}: no behaviour table resolved any attack")
            own.update(behavior[donor])
            report.setdefault("behaviour_fallback", []).append(
                {"variation": n["behaviorVariationId"], "donor": donor, "judges": len(own)})
    if len(judges) >= 1000:
        raise ValueError(f"{len(judges)} hit / shot events: BehaviorParam judges must stay below 1000")
    dst = src / "params"
    write_json(dst / "NpcParam.json", {"rows": [{"id": i, "fields": f} for i, f in sorted(npc.items())]})
    write_json(dst / "BehaviorParam.json", {"rows": [{"id": b * 1000 + j, "fields": {"variationId": b, "behaviorJudgeId": j, **ref}}
                                                     for b, rows in sorted(behavior.items()) for j, ref in sorted(rows.items())]})
    write_json(dst / "AtkParam_Npc.json", {"rows": [{"id": i, "fields": f} for i, f in sorted(attacks.items())]})
    write_json(dst / "Bullet.json", {"rows": [{"id": i, "fields": f} for i, f in sorted(bullet_table.items())]})
    write_json(src / "tae_ds3.json", events_out)
    write_json(dst / "dummies.json", {"along": {str(new): [d, length] for (d, length), new in sorted(along.items(), key=lambda x: x[1])}})
    report.update(enemies=sorted(npc), judges=len(judges), attacks=len(attacks), bullets=len(bullet_table),
                  synthetic_dummies=len(along), per_variant_attack_rows=adjust_rows)
    write_json(dst / "report.json", report)
    return report


if __name__ == "__main__":
    for chr_id in sys.argv[1:]:
        r = translate(chr_id)
        print(chr_id, {k: (v if not isinstance(v, (list, dict)) or len(v) < 6 else len(v)) for k, v in r.items()})
