"""Nightreign param rows for one Sekiro roster variant, from the actual source params (source-param-export).

Rows (independent IDs, appended onto the preserved DS1+Ogre regulation by build_sekiro_regulation.py):
  NpcParam/NpcThinkParam <npc>       donor 46000000 copy; source HP (scaled per kind), posture -> poise,
                                     capsule, turn speed and all 32 model display masks (weapon visibility)
  BehaviorParam 2<var><judge>        every source behavior row of the variation that refers to a converted attack/bullet
  AtkParam_Npc  ATK_BASE+source      source hit spheres/dummies, damage, poise damage, damage level, knockback
  Bullet        ATK_BASE+source      source projectile physics; visuals from a reviewed always-loaded native donor
  ThrowParam                          humans: native humanoid backstab/riposte receivers (DefChrId = model)
                                     large:  Troll-derived throwType 25/24 rows, which the engine only accepts while
                                             the receiver is in the stance-break state (donor SpEffect 36 window)
Source SpEffects/effect IDs belong to another game and are never copied.
"""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scaling.profile import pipeline_profile
from ds1_projectile_params import PHYSICS  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
PARAMS = ROOT / "extracted/sekiro/params/all"
ATK_BASE = 600000000
DONOR_NPC, DONOR_THINK, DONOR_BEHAVIOR, DONOR_ATTACK = 46000000, 46000000, 246000350, 4600350
HP_SCALE = pipeline_profile("sekiro")["hp_by_kind"]
# Always-loaded /sfx/sfxbnd_commoneffects visual donors (docs/DS1_NATIVE_PROJECTILES.md).
VISUALS = {"fire": 10030001, "lightning": 10690000, "magic": 10653000, "physical": 10170000, "emitter": 10301000}
# Converters whose source bullets express a timed child set this (tools/ds2/build_ds2_enemy.source_params).
TIMED_CHILDREN = False
# Bullet fields beyond ds1_projectile_params.PHYSICS that one converter supplies. Opt-in per converter so adding a
# field here cannot silently change DS1 / Sekiro / RoR2, whose source Bullet tables carry some of these names too.
EXTRA_PHYSICS = ()
# Sekiro bullets home on / aim at the shooter's AI target; Boss Lab actors have no native AI. Native Nightreign
# projectiles that pick their own target use Bullet.autoSearchNPCThinkID (perception-only think rows such as 1000100,
# logic 10000 / goal 11000): imported bullets get one wide-sight search row so source homing (Shichimen skulls) and
# aimed shots (Rat darts, arrows) find the player.
SEARCH_THINK, SEARCH_DONOR = 69990100, 1000100
SEARCH_ROW = {"param": "NpcThinkParam", "id": SEARCH_THINK, "copy_from": SEARCH_DONOR, "name": "Sekiro bullet target search",
              "set": {"eye_dist": 40, "eye_angX": 180, "eye_angY": 180, "searchEye_dist": 40, "searchEye_angY": 180, "searchEye_angX": 180,
                      "BattleStartDist": 40, "eye_BeginDist": 0, "eye_BackOffsetDist": 0}}
_cache = {}


def table(name):
    if name not in _cache:
        _cache[name] = {r["id"]: r["fields"] for r in json.loads((PARAMS / f"{name}.json").read_text())["rows"]}
    return _cache[name]


def attack_values(a, parryable):
    # atkDark is written like the other elements: Nightreign's AtkParam_Npc has it (NR paramdef 'NPCのみ。闇攻撃の追加
    # ダメージ') and the donor's value is 0, so rosters without dark damage are unchanged. Without it every DARK SOULS II
    # dark attack (the Darklurker is 83 % elemental, mostly dark) lost its damage here, after ds2_params had resolved it.
    values = {k: round(a.get(k, 0)) for k in ("atkPhys", "atkMag", "atkFire", "atkThun", "atkDark", "atkStam")}
    values.update(atkSuperArmor=a.get("atkSuperArmor", 0) or round(a.get("directAtkStamDamage", 0) / 2),
                  dmgLevel=a.get("dmgLevel", 0), knockbackDist=a.get("knockbackDist_DirectHit", 0),
                  isDisableParry=0 if parryable and not a.get("isDisableParry", 0) else 1)
    for i in range(16):
        r = a.get(f"hit{i}_Radius", 0) or 0
        values[f"hit{i}_Radius"] = r
        values[f"hit{i}_DmyPoly1"] = a.get(f"hit{i}_DmyPoly1", -1) if r else -1
        values[f"hit{i}_DmyPoly2"] = a.get(f"hit{i}_DmyPoly2", -1) if r else -1
    return values


def element(attack):
    if attack is None:
        return "emitter"
    if attack.get("atkFire", 0) > 0:
        return "fire"
    if attack.get("atkThun", 0) > 0:
        return "lightning"
    if attack.get("atkMag", 0) > 0 or attack.get("atkDark", 0) > 0:
        return "magic"
    return "physical"


def aim_settings(bullet):
    """Bullet fields that aim an imported Sekiro shot at the player (source Bullet row in, settings out).

    Without isEnableAutoHoming and an explicit nolockTargetDist the search row is never consulted when nothing is locked
    on, and a DLL-driven NPC never is: 55 of 129 searching Sekiro bullets kept their donor's nolockTargetDist 0 (= no
    target) and flew along the muzzle (owner 2026-12-14: Senpou Rat "projectiles miss even point blank", Genichiro).
    Same fix as DS3 (2026-10-28, build_ds3_enemy.aim_bullets) and DS1 (2026-12-13, ds1_projectile_params)."""
    speed = max(bullet.get("initVellocity", 0), bullet.get("maxVellocity", 0))
    if speed <= 0.5 and bullet.get("homingAngle", 0) <= 0:
        return {}
    out = {"isEnableAutoHoming": 1, "nolockTargetDist": float(SEARCH_ROW["set"]["eye_dist"])}
    # Single straight shots were aimed at launch by the source AI: emulate the aim with fast early homing that releases
    # close to the target (still dodgeable). 360 deg/s could not turn a fast shot (11 m/s dart: 1.75 m turn radius,
    # arrows far more) and a 2 m release let point-blank darts fly past: DS3 rates (900 / 2400 deg/s) and DS1's measured
    # 0.5 m release. Spreads, fans and angled launches keep their source pattern.
    if (speed >= 8 and bullet.get("homingAngle", 0) == 0 and bullet.get("numShoot", 1) <= 1 and not bullet.get("shootAngle", 0)
            and not bullet.get("shootAngleInterval", 0) and not bullet.get("shootAngleXInterval", 0)):
        fast = speed >= 40
        # (the source row does not home, so its own hormingStopRange means nothing here)
        out.update(homingAngle=2400 if fast else 900, hormingStopRange=0.3 if fast else 0.5)
    return out


def bullet_rows(source_id, rows, done, visual=None):
    """Convert a source bullet and its HitBulletID children; returns the destination id."""
    destination = ATK_BASE + source_id
    if source_id in done:
        return destination
    done.add(source_id)
    bullet = table("Bullet").get(source_id)
    if bullet is None:
        raise ValueError(f"source Bullet {source_id} missing")
    attack = table("AtkParam_Npc").get(bullet.get("atkId_Bullet", -1))
    settings = {f: bullet[f] for f in tuple(PHYSICS) + tuple(EXTRA_PHYSICS) if f in bullet}
    child = bullet.get("HitBulletID", -1)
    # A timed child: Nightreign creates it from intervalCreateBulletId after intervalCreateWaitTime, every
    # intervalCreateTimeMin..Max (Max 0 disables it). DARK SOULS II needs it because DS2 spawns many children on a
    # timer rather than on a hit (isChildeLife / isChildeContinue), and a stationary damage-less parent never "hits"
    # (ds2_params.add_bullet). Opt-in per converter (TIMED_CHILDREN) so DS1 / Sekiro / RoR2 keep the previous hard -1:
    # their source Bullet rows carry the field too and converting those children is an untested change.
    timed = bullet.get("intervalCreateBulletId", -1) if TIMED_CHILDREN else -1
    settings.update(atkId_Bullet=ATK_BASE + bullet["atkId_Bullet"] if attack else -1,
                    HitBulletID=bullet_rows(child, rows, done) if child > 0 and child in table("Bullet") else -1,
                    spEffectIDForShooter=0, autoSearchNPCThinkID=0,
                    intervalCreateBulletId=bullet_rows(timed, rows, done) if timed > 0 and timed in table("Bullet") else -1,
                    **{f"spEffectId{i}": 0 for i in range(5)})
    if TIMED_CHILDREN:
        for f in ("intervalCreateTimeMin", "intervalCreateTimeMax", "intervalCreateWaitTime"):
            if f in bullet:
                settings[f] = bullet[f]
    # Stationary helpers / spawners (zero velocity or no source visual) must not show a native projectile model:
    # they used to leave throwing-knife meshes hanging in the air (Giraffe, Owl). The builder later swaps in the
    # converted original Sekiro visuals (source_sfx) when available.
    moving = max(bullet.get("initVellocity", 0), bullet.get("maxVellocity", 0)) > 0.5
    speed = max(bullet.get("initVellocity", 0), bullet.get("maxVellocity", 0))
    if moving or bullet.get("homingAngle", 0) > 0:  # spawner links (0.1 m/s, homing 270) turn toward the target too
        settings["autoSearchNPCThinkID"] = SEARCH_THINK
        if SEARCH_ROW not in rows:
            rows.append(SEARCH_ROW)
    settings.update(aim_settings(bullet))
    donor = VISUALS[visual or element(attack)] if moving and bullet.get("sfxId_Bullet", 0) > 0 else VISUALS["emitter"]
    rows.append({"param": "Bullet", "id": destination, "copy_from": donor, "name": f"Sekiro bullet {source_id}", "set": settings,
                 "source_sfx": {k: bullet.get(k, -1) for k in ("sfxId_Bullet", "sfxId_Hit", "sfxId_Flick")}})
    if attack:
        rows.append({"param": "AtkParam_Npc", "id": ATK_BASE + bullet["atkId_Bullet"], "copy_from": DONOR_ATTACK,
                     "name": f"Sekiro bullet attack {bullet['atkId_Bullet']}", "set": attack_values(attack, False)})
    return destination


def npc_id(model, index):
    """Imported NPC/think rows: 6<model><variant> namespace (source ids collide with native Nightreign rows)."""
    return 60000000 + int(model[1:]) * 1000 + index * 10


def variant_rows(v, model, tae, clips_used):
    """v: roster variant; model: destination cNNNN; tae: source tae.json list; clips_used: animations the AI plays."""
    npc_src = table("NpcParam")[v["npc"]]
    var = npc_src["behaviorVariationId"]
    new_var = v.get("variation", var)
    human = v["size"] == "human"
    hp = round(npc_src["hp"] * v.get("hp_scale", HP_SCALE[v["kind"]]))
    boss = v["kind"] == "boss"
    src_sa = npc_src.get("superArmorDurability", 0)
    if human:
        floor = {"enemy": 60, "miniboss": 120, "boss": 250}[v["kind"]]
        poise = v.get("poise", max(round(src_sa * (1.5 if boss else 1.0)), floor))
    else:  # big enemies shrug off ordinary hits
        poise = v.get("poise", max(round(src_sa * 1.5), 400))
    new_npc = npc_id(model, v["index"])
    # mask_npc: a phase actor that starts in another row's draw state (headless Guardian Ape = duo headless row).
    mask_src = table("NpcParam")[v.get("mask_npc", v["npc"])]
    masks = {i: mask_src.get(f"modelDispMask{i}", 0) for i in range(32)}
    # Sekiro spawns most armed enemies sheathed and reveals the in-hand weapon with a draw clip's
    # "Change Character Draw Mask" events; the Boss Lab starts in combat, so apply the draw state up front.
    group = v.get("group", 0)
    by_id = {a["id"]: a for a in tae}
    candidates = [group * 1000000 + c for c in v.get("draw_clips", (1040, 402))]
    draw = [by_id[i] for i in candidates if i in by_id and any(e["type"] == 233 for e in by_id[i]["events"])]
    for anim in draw[:1]:  # the variant's own group first
        for e in sorted((e for e in anim["events"] if e["type"] == 233), key=lambda e: e["start"]):
            for key, value in e["params"].items():
                if str(value) in ("0", "1"):
                    masks[int(key.split()[1]) - 1] = int(value)
    rows = [{"param": "NpcParam", "id": new_npc, "copy_from": DONOR_NPC, "name": v["name"], "set": {
        "behaviorVariationId": new_var, "hp": hp, "superArmorDurability": poise, "saRecoveryRate": 0.29,
        "isNoDamageMotion": 0, "isSkipWeakDamageAnim": 0 if human and not boss else 1, "toughness": 0,
        "turnVellocity": npc_src["turnVellocity"], "hitRadius": npc_src["hitRadius"], "hitHeight": npc_src["hitHeight"],
        "chrHitRadius": npc_src["hitRadius"], "chrHitHeight": npc_src["hitHeight"],
        **{f"modelDispMask{i}": masks[i] for i in range(32)}}},
        {"param": "NpcThinkParam", "id": new_npc, "copy_from": DONOR_THINK, "name": v["name"] + " DLL controller", "set": {
            "logicId": 0, "battleGoalID": 0, "eye_dist": 0, "ear_dist": 0, "nose_dist": 0, "searchEye_dist": 0,
            "BattleStartDist": 0, "goalAction_ToCaution": 0, "goalAction_ToCautionImportant": 0,
            "goalAction_ToSearchLv1": 0, "goalAction_ToSearchLv2": 0, "goalAction_ToDisappear": 0,
            "rangedAttackId": -1, "idAttackCannotMove": -1}}]
    behaviors = {f["behaviorJudgeId"]: f for f in table("BehaviorParam").values() if f["variationId"] == var}
    # Judges actually emitted by the clips this variant plays (TAE type1 attack / type2 bullet events).
    used = {1: set(), 2: set()}
    projectile_events = {}
    for anim in tae:
        if v.get("grab_slots") and anim["id"] % 1000000 in {s + o for s in v.get("grab_owner_clips", v["grab_slots"]) for o in range(4)}:
            for e in anim["events"]:  # paired throw damage judges live on the owner clip (TAE type 304)
                if e["type"] == 304:  # SDT template names the judge field f1 (bytes 4..7)
                    used[1].add(int(str(e["params"].get("Behavior Judge ID", e["params"].get("f1", "-1"))).split("(")[0]))
        if anim["id"] not in clips_used:
            continue
        for e in anim["events"]:
            if e["type"] in (1, 2):
                judge = int(str(e["params"].get("Behavior Judge ID", "-1")).split("(")[0])
                used[e["type"]].add(judge)
                if e["type"] == 2 and judge in behaviors and behaviors[judge]["refType"] == 1:
                    projectile_events.setdefault(str(anim["id"]), set()).add(judge)
    parry_judges, done, skipped = [], set(), []
    for judge, f in sorted(behaviors.items()):
        if f["refType"] == 0 and judge in used[1]:
            a = table("AtkParam_Npc").get(f["refId"])
            slot = (v.get("grab_type_slots", {}).get(str(a.get("throwTypeId", 0)), 4100 + 10 * a.get("throwTypeId", 0))
                    if a else None)
            if a is None or (a.get("throwFlag", 0) and slot not in v.get("grab_slots", [])):
                skipped.append({"judge": judge, "reason": "paired grab without a converted family" if a else "missing attack"})
                continue
            values = attack_values(a, human)
            if a.get("throwFlag", 0):  # catch (1) / paired damage (2), native owner family
                values.update(isDisableParry=1, throwFlag=a["throwFlag"], throwTypeId=slot,
                              atkThrowEscape=a.get("atkThrowEscape", 0), throwDamageAttribute=a.get("throwDamageAttribute", 0))
            rows.append({"param": "AtkParam_Npc", "id": ATK_BASE + f["refId"], "copy_from": DONOR_ATTACK,
                         "name": f"Sekiro {f['refId']}", "set": values})
            if human and not a.get("isDisableParry", 0):
                parry_judges.append(judge)
            ref = (0, ATK_BASE + f["refId"])
        elif f["refType"] == 1 and judge in used[2]:
            if f["refId"] not in table("Bullet"):
                skipped.append({"judge": judge, "reason": f"source Bullet {f['refId']} absent in source params"})
                continue
            ref = (1, bullet_rows(f["refId"], rows, done, v.get("bullet_visuals", {}).get(str(f["refId"]))))
        else:
            continue
        rows.append({"param": "BehaviorParam", "id": 200000000 + new_var * 1000 + judge, "copy_from": DONOR_BEHAVIOR,
                     "set": {"variationId": new_var, "behaviorJudgeId": judge, "refType": ref[0], "refId": ref[1]}})
    # Optional on-hit status (e.g. Mist Noble's enfeeble): a new SpEffect row applied by every melee attack.
    for effect in v.get("hit_effects", []):
        rows.append({"param": "SpEffectParam", "id": effect["id"], "copy_from": effect.get("copy_from", 2),
                     "name": effect.get("name", "Sekiro status"), "set": effect["set"]})
        for row in rows:
            if row["param"] == "AtkParam_Npc" and row["id"] >= ATK_BASE and row["set"].get("atkPhys", 0) + row["set"].get("atkMag", 0) > 0:
                row["set"]["spEffectId0"] = effect["id"]
    # De-duplicate attack/bullet rows shared by several judges.
    import sekiro_status
    sekiro_status.apply(rows, table)
    unique, seen = [], set()
    for row in rows:
        if (row["param"], row["id"]) not in seen:
            seen.add((row["param"], row["id"]))
            unique.append(row)
    return unique, {"parry_judges": parry_judges, "skipped": skipped,
                    "projectile_events": {k: sorted(s) for k, s in projectile_events.items()}, "hp": hp, "poise": poise,
                    "source_hp": npc_src["hp"], "variation": new_var, "npc": new_npc}


def receiver_rows(model, size, receivers, backstab=True):
    """Critical receivers per destination model (shared by variants of the same model).

    A receiver whose value is None / 0 is OMITTED rather than emitted: the row tells the engine to
    play `defAnimId` on the victim, so a row naming an animation the model does not carry is a
    frozen receiver in game - worse than the native critical simply not applying to that actor.
    Callers that cannot resolve one (DS2 c6412 has no critical victim motion at all) pass None and
    record the limitation. Existing callers pass real ids, so their output is unchanged.

    Non-human: `receivers["critical"]` overrides the stance-break defAnimId; when the key is absent
    the rows keep the donor's native 11050 / 11060, which is the previous behaviour."""
    number = int(model[1:])
    if size == "human":
        rows = []
        if backstab and receivers.get("backstab"):
            rows.append({"param": "ThrowParam", "id": 11000000 + number * 100, "copy_from": 11435000, "name": "Sekiro backstab receiver",
                         "set": {"DefChrId": number, "defAnimId": receivers["backstab"]}})
        if receivers.get("riposte"):
            rows.append({"param": "ThrowParam", "id": 13000000 + number * 100, "copy_from": 13435000, "name": "Sekiro riposte receiver",
                         "set": {"DefChrId": number, "defAnimId": receivers["riposte"]}})
        return rows
    if "critical" in receivers and not receivers["critical"]:
        return []
    crit = {"defAnimId": receivers["critical"]} if receivers.get("critical") else {}
    return [{"param": "ThrowParam", "id": 14000000 + number * 100, "copy_from": 14460000, "name": "Sekiro stance-break critical",
             "set": {"DefChrId": number, **crit}},
            {"param": "ThrowParam", "id": 17000000 + number * 100, "copy_from": 17460000, "name": "Sekiro stance-break critical (alt)",
             "set": {"DefChrId": number, **crit}}]


def grab_pair_rows(model, grabs):
    """Native paired-throw definitions; the engine looks them up by 34000000 + attacker model * 100 + family offset."""
    number, rows = int(model[1:]), []
    for g in grabs:
        values = dict(g["pair"])
        if values["DiffAngMin"] == 0 and values["DiffAngMax"] == 180:  # Sekiro unsigned interval -> native signed
            values["DiffAngMin"] = -180
        values.update(AtkChrId=number, DefChrId=0, throwTypeId=g["slot"], atkAnimId=g.get("owner_state", g["slot"]), defAnimId=g["family"],
                      escHp=0, selfEscCycleTime=0, selfEscCycleCnt=0, isSkipSphereCast=0, isEnableThrowFollowingFallAssist=1)
        rows.append({"param": "ThrowParam", "id": 34000000 + number * 100 + g["slot"] - 4100, "copy_from": 34463000,
                     "name": f"Sekiro paired throw {g['source_row']}", "set": values})
    return rows
