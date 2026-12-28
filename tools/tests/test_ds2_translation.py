"""Regressions for the DARK SOULS II combat translation (tools/ds2), against the owner's own DS2 params.

    tools/.venv/Scripts/python.exe tools/tests/test_ds2_translation.py

Each check states a gameplay fact that was wrong before 2026-10-30 and names the boss it broke. They read
`extracted/ds2/params/` (NrTool ds2-regulation + ds2-param-json); the two that need a converted character are skipped
with a message when that character has not been extracted, so the file is useful on a fresh clone.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/ds2"))
sys.path.insert(0, str(ROOT / "tools/convert"))
import ds2_attacks  # noqa: E402
import ds2_params  # noqa: E402
from ds2_common import ROOT as DS2_ROOT, SRC, params  # noqa: E402

assert DS2_ROOT == ROOT

FAILURES, SKIPPED = [], []


def check(name, condition, detail=""):
    print(f"{'PASS' if condition else 'FAIL'} {name}{(' - ' + detail) if detail else ''}")
    if not condition:
        FAILURES.append(name)


def skip(name, why):
    print(f"SKIP {name} - {why}")
    SKIPPED.append(name)


def damage_of(row_id, adjust=1.0):
    chain = ds2_attacks.damage_chain(row_id)
    values, _, _, _ = ds2_params.attack_row(chain, adjust, set(), {})
    return values


def test_chain_head_without_damage():
    """The Looking Glass Knight's sword combos put the damage on the child row; taking only the head gave 0."""
    for row in (150400111, 150400221, 150400311, 130000811):
        values = damage_of(row)
        total = sum(values[k] for k in ds2_params.DAMAGE_FIELDS)
        check(f"chain {row} converts with damage", total > 0, f"total {total}")


def test_dark_is_dark_and_status_is_not_physical():
    """DS2 attribute 4 is Dark (Nightreign has atkDark); 6/7/9/11 are status build-up, not physical damage."""
    dark = damage_of(150610510)  # Darklurker dark blast
    check("dark damage lands in atkDark", dark["atkDark"] > 0 and dark["atkPhys"] == 0, str(dark["atkDark"]))
    curse = params("EnemyDamageParam")[131801100]  # Pursuer orb: 210 physical + 65 curse (attribute 9)
    values, statuses = ds2_params.row_damage(curse, 1.0)
    check("curse is not added to physical", values.get("atkPhys") == 210 and "curse" in statuses,
          f"{values} {statuses}")


def test_timed_children_are_not_hit_children():
    """DS2 isChildeLife spawns the damaging child when the parent's life ends. Mapped onto HitBulletID the child never
    appeared, because the parent is stationary and does no damage: Najka's ground spears, Lud & Zallen's eruptions."""
    bullets = params("EnemyBulletParam")
    for parent in (150301210, 167900810):
        b = bullets[parent]
        check(f"{parent} is a timed-child bullet in DS2", bool(b["isChildeLife"]) and not b["isChildeExplosion"])
        child = ds2_attacks.damage_chain(b["childeDamageId"])
        check(f"{parent}'s child damages", bool(child) and sum(child[0][1].get(f"damage0{k}", 0) for k in (1, 2, 3)) > 0)


def test_bullet_row_range_and_damping():
    """dist 0 meant 'no target' for nolockTargetDist -1 and started the donor's damage damping at the muzzle."""
    b = params("EnemyBulletParam")[150610411]
    row = ds2_params.bullet_row(b, 1)
    check("bullet gets a real range", row["dist"] >= 60, str(row["dist"]))
    check("bullet damping is explicitly off",
          all(row[f] == 0 for f in ("damageDamp", "spelDamageDamp", "fireDamageDamp", "thunderDamageDamp", "darkDamageDamp")))
    check("repeat volleys are kept", row["numShoot"] == 2 and row["shootInterval"] == 0.8,
          f"numShoot {row['numShoot']} interval {row['shootInterval']}")


def test_backward_shot_is_not_straightened():
    """A deliberate 180 deg launch used to be silently replaced by 'straight ahead'."""
    b = dict(params("EnemyBulletParam")[121201210])
    row = ds2_params.bullet_row(b, 1)
    check("180 deg launch keeps its yaw", abs(row["shootAngle"]) == 180, str(row["shootAngle"]))


def test_combo_stage_exposes_its_bullet():
    """A 2300 shot inside a combo-claimed motion group resolved to no bullet and was dropped (Giant Lord, Sir Alonne)."""
    bullets = params("EnemyBulletParam")
    found = []
    for behaviour in (309700, 680000):
        combo = params("EnemyComboBehaviorParam").get(behaviour, {})
        for k in range(16):
            motion = combo.get(f"combo{k}AttackMotionId", -1)
            for stage in range(1, 5):
                bid = combo.get(f"combo{k}BulletId{stage:02d}", -1)
                if bid and bid > 0 and motion is not None and motion >= 0:
                    anim = 65000000 + motion * 10000 + 1010
                    r = ds2_attacks.resolve(behaviour, anim, {"type": 2300, "params": {"ID": str(stage - 1), "f0": "0"}})
                    found.append((behaviour, bid, r.get("bullet")))
    if not found:
        return skip("combo stages expose a bullet", "no combo bullet ids in these behaviours")
    check("combo stages expose a bullet", all(b == got or got in bullets for _, b, got in found), str(found[:3]))


def test_per_variant_damage_adjust():
    """Two variants of one model that share a damage row but not damageAdjustRate must not share one attack row
    (the strong Ogre 300002, adjust 1.029, was hitting for the ordinary Ogre's 0.534)."""
    enemies = params("EnemyParam")
    weak, strong = enemies[300000]["damageAdjustRate"], enemies[300002]["damageAdjustRate"]
    check("the two Ogres really differ in DS2", abs(weak - strong) > 0.01, f"{weak} vs {strong}")
    if not (SRC / "c3000" / "tae.json").exists():
        return skip("ogre variants get private attack rows", "c3000 not extracted (ds2_extract.py c3000)")
    report = ds2_params.translate("c3000")
    check("ogre variants get private attack rows", bool(report["per_variant_attack_rows"]),
          f"{len(report['per_variant_attack_rows'])} private rows")


def test_sekiro_params_keeps_dark():
    import sekiro_params
    values = sekiro_params.attack_values({"atkDark": 1142, "atkPhys": 0}, False)
    check("the shared row builder writes atkDark", values.get("atkDark") == 1142, str(values.get("atkDark")))


def test_status_buildup_becomes_a_speffect():
    """DS2 poison / bleed / curse / toxic must arrive as native build-up, not as extra physical damage."""
    import build_ds2_enemy as builder
    if not (SRC / "c3180" / "tae.json").exists():
        return skip("status build-up becomes a SpEffect", "c3180 not extracted")
    ds2_params.translate("c3180", (318020,), imported=(318020,))
    src = SRC / "c3180"
    rows = {r["id"]: r["fields"] for r in __import__("json").loads((src / "params/AtkParam_Npc.json").read_text(encoding="utf-8"))["rows"]}
    spec = [{"param": "AtkParam_Npc", "id": builder.DS2_ATK_BASE + i, "copy_from": 0, "name": "x", "set": {}} for i in rows]
    out = builder.apply_statuses(spec, src)
    curse = [v for v in out["applied"].values() if "curse" in v]
    check("the Pursuer's curse becomes a build-up SpEffect", bool(curse), str(curse[:1]))
    applied = [r for r in spec if r["param"] == "AtkParam_Npc" and r["set"].get("spEffectId0", 0) > 0]
    check("the SpEffect is written to the attack row", bool(applied), f"{len(applied)} row(s)")
    check("no status is left unmapped for this model", not out["no_nightreign_equivalent"],
          str(out["no_nightreign_equivalent"]))


def test_emitter_is_a_dummy_the_model_has():
    """A Dummy Poly ID the FLVER does not contain makes the shot leave from nowhere."""
    if not (SRC / "c5030" / "mesh_dump.json").exists():
        return skip("shot emitters exist on the model", "c5030 not extracted")
    report = ds2_params.translate("c5030", imported=(503000,))
    dump = __import__("json").loads((SRC / "c5030" / "mesh_dump.json").read_text(encoding="utf-8"))
    have = {d["id"] for d in dump["dummies"]}
    bad = [e for e in (report.get("emitters") or {}).values() if e["emitter"] not in have]
    check("every shot emitter is a dummy the model has", not bad, str(bad[:3]))
    check("pick_emitter never invents dummy 1", ds2_params.pick_emitter(999, {7, 9})[0] in {7, 9},
          str(ds2_params.pick_emitter(999, {7, 9})))


def test_private_variation_keys_on_the_behaviour():
    """Two behaviour tables of one model with the same rate list must not collapse onto one variation."""
    if not (SRC / "c3000" / "tae.json").exists():
        return skip("private variations are per behaviour", "c3000 not extracted")
    report = ds2_params.translate("c3000", imported=(300000, 300002))
    rows = __import__("json").loads((SRC / "c3000" / "params/BehaviorParam.json").read_text(encoding="utf-8"))["rows"]
    private = {r["fields"]["variationId"] for r in rows if r["fields"]["variationId"] >= 199000000}
    judges = {}
    for r in rows:
        judges.setdefault(r["fields"]["variationId"], set()).add(r["fields"]["behaviorJudgeId"])
    check("the strong Ogre gets its own variation", len(private) >= 1, str(sorted(private)))
    check("no variation lost judges to another", all(len(v) > 0 for v in judges.values()))
    check("per-variant rows were emitted", bool(report["per_variant_attack_rows"]),
          f"{len(report['per_variant_attack_rows'])}")


def test_no_fallback_for_rows_nobody_imports():
    """The empty-variation fallback used to double the behaviour table for param rows the roster never spawns."""
    if not (SRC / "c5030" / "tae.json").exists():
        return skip("no fallback for unimported rows", "c5030 not extracted")
    report = ds2_params.translate("c5030", imported=(503000,))
    check("no behaviour fallback for c5030", not report.get("behaviour_fallback"),
          str(report.get("behaviour_fallback")))


def test_negative_bullet_life_is_not_clamped():
    """DS2 and Nightreign both read a negative life as 'no limit'; only an exact 0 needs a floor."""
    b = dict(params("EnemyBulletParam")[167900000])
    check("source bullet really has life -1", b["bulletLife"] < 0, str(b["bulletLife"]))
    row = ds2_params.bullet_row(b, 1)
    check("bullet_row keeps the negative life", row["life"] < 0, str(row["life"]))


def test_bullet_radius_is_the_source_radius():
    """A DS2 bullet's hit sphere is its damage row's own `radius`. It used to be read back off the converted attack
    row's hit shapes, so a row whose `hitDummyPolyId` is DS2's 0 sentinel (no roster FLVER has a dummy 0) lost its
    shape and fell to the 0.3 default: the Giant Lord's 130970621 shipped 0.3 for a source 1.5 (a 5x shrink on a
    911-damage interval child), Najka's 150301220 0.3 for 0.2."""
    damage = params("EnemyDamageParam")
    for row_id in (130970621, 150301220):
        src = damage[row_id]
        chain = ds2_attacks.damage_chain(row_id)
        _, shapes, missing, radius = ds2_params.attack_row(chain, 1.0, {1, 2, 3}, {})
        check(f"{row_id} is a dummy-0 row no model anchors", src["hitDummyPolyId"] == 0 and not shapes and missing == [0],
              f"dummy {src['hitDummyPolyId']}, {len(shapes)} shape(s)")
        check(f"{row_id} still reports its source radius {src['radius']}", radius == src["radius"], str(radius))
    # end to end: the Bullet row gets that radius and the stripped shot is not reported as a model dummy gap
    table = {196641100: {"hitRadius": 0, "atkId_Bullet": 130970621}}
    attacks = {130970621: {f"hit{i}_Radius": 0 for i in range(16)}}
    report = {"missing_dummies": {130970621: [0]}, "attacks_without_hit_shape": [130970621]}
    radii = ds2_params.bullet_collision(table, attacks, {130970621}, {}, {130970621: 1.5}, report)
    check("the bullet row carries the source radius", table[196641100]["hitRadius"] == 1.5,
          str(table[196641100]["hitRadius"]))
    check("the report states the source radius", radii["130970621"] == 1.5, str(radii))
    check("a bullet-only root is not reported as missing a dummy",
          not report["missing_dummies"] and not report["attacks_without_hit_shape"], str(report))
    check("a source row with no radius is reported, not silently defaulted",
          ds2_params.bullet_collision({}, {7: {}}, {7}, {}, {7: 0}, (r2 := {}))["7"] == 0.3
          and r2.get("defaulted_bullet_radii") == [7], str(r2))


def test_balance_is_on_the_native_effective_scale():
    """HP targets must be solved against the tier that will actually multiply them in game."""
    path = ROOT / "data/ds2_balance.json"
    if not path.exists():
        return skip("balance targets use the native effective scale", "run tools/ds2/ds2_balance.py --export")
    data = __import__("json").loads(path.read_text(encoding="utf-8"))
    tiers = data["tiers"]
    check("the chosen boss tier is not the donor's field tier", "7740" not in tiers, str(sorted(tiers)))
    for t, info in tiers.items():
        check(f"tier {t} carries the NpcParam fields that hook the engine scaling",
              {"spEffectID3", "multiPlayCorrectionParamId", "day2SpEffectID"} <= set(info["npc_fields"]),
              str(info["npc_fields"]))
    boss = next(e for e in data["encounters"] if e["lead"] == "ds2.lastgiant")
    check("the weakest boss encounter lands on the native night-boss median",
          abs(boss["target_effective_hp"] - data["band"]["boss_effective"][0]) <= 1,
          f"{boss['target_effective_hp']} vs {data['band']['boss_effective'][0]}")
    king = next(e for e in data["encounters"] if e["lead"] == "ds2.burntivoryking")
    check("repeated companions are counted as separate actors", king["actors"] == 3, str(king["counts"]))
    lgk = next(e for e in data["encounters"] if e["lead"] == "ds2.lookingglassknight")
    check("the mirror phantoms share the Looking Glass Knight's budget", lgk["actors"] == 3, str(lgk["counts"]))
    ogre = data["overrides"]["ds2.ogre"]
    check("an ordinary Ogre is not on a boss tier", ogre["tier"] == 7730, str(ogre))


def test_source_attack_weights():
    """The Pursuer's EzState battle loop must produce its documented roll ranges, not a flat weight.

    IMPORT_BLOCKERS.md recorded the bytecode: the near machine rolls 1-100 and branches on 2-9, 12-24, 27-34,
    37-49, 52-69, 72-99. Action ids 50-53 are EnemyComboBehaviorParam combos 0-3 (they were read as 'step actions'
    before), so 2-9 + 12-24 = 21 on the first combo's motion group and 27-34 + 37-49 = 21 on the second's."""
    import logging
    logging.disable(logging.ERROR)
    try:
        import ds2_esd_eval
    except ImportError as error:
        return skip("source attack weights", str(error))
    table = ds2_esd_eval.weights("c3180", 318000)
    bands = table.get("bands") or []
    check("the Pursuer's EzState table resolves into bands", len(bands) >= 3, f"{len(bands)} band(s)")
    if not bands:
        return
    near = min(bands, key=lambda b: b["min_dist"])
    w = {int(k): v for k, v in near["weights"].items()}
    check("near band: combos 0-1 carry 21", w.get(10) == 21, str(w))
    check("near band: combos 2-3 carry 21", w.get(11) == 21, str(w))
    check("near band: motion 12 carries 18 (rolls 52-69)", w.get(12) == 18, str(w))
    check("near band: motion 13 carries 28 (rolls 72-99)", w.get(13) == 28, str(w))
    far = max(bands, key=lambda b: b["min_dist"])
    check("the far band surfaces the ranged motion 20", 20 in {int(k) for k in far["weights"]}, str(far["weights"]))
    if not (SRC / "c3180" / "tae.json").exists():
        return
    import ds2_ai
    import ds2_params
    ds2_params.translate("c3180", (318020,), imported=(318020,))
    ai, _ = ds2_ai.build("c3180", 318020, "large", 1)
    check("ai.json carries more than one distance band", len(ai["bands"]) >= 3, str(len(ai["bands"])))
    check("weights are not all equal", len({v for b in ai["bands"] for v in b["weights"].values()}) > 1)
    check("every attack head is selectable in some band",
          all(any(k in b["weights"] for b in ai["bands"]) for k in ai["attacks"] if k.startswith("9")))


def test_outside_window_tracking_is_opt_in_and_ds2_only():
    """The controller change that lets track_until apply between a clip's TAE 224 windows is opt-in.

    `AiConfig::trackOutsideTurnWindows` defaults to false, so every shipped table keeps the old exclusive behaviour
    unless it asks for the new one. DS2 asks (its windows cover only part of the clip and ds2_ai sets track_until
    deliberately); DS3 and every other roster must not, because their tables were tuned against the old behaviour.
    The source windows themselves are untouched - a rate-0 window is still a commitment."""
    import json
    import logging
    logging.disable(logging.ERROR)
    key = "track_outside_turn_windows"
    if (SRC / "c3180" / "tae.json").exists():
        import ds2_ai
        ds2_params.translate("c3180", (318020,), imported=(318020,))
        ai, _ = ds2_ai.build("c3180", 318020, "large", 1)
        check("the DS2 generator opts in", ai.get(key) is True, str(ai.get(key)))
    else:
        skip("the DS2 generator opts in", "c3180 not extracted")
    others, ds2_shipped, committed = [], [], 0
    for path in sorted((ROOT / "bosses").rglob("ai*.json")):
        table = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(table, dict):
            continue
        rel = path.relative_to(ROOT).as_posix()
        if table.get(key):
            (ds2_shipped if "/DarkSouls2/" in rel else others).append(rel)
        if "/DarkSouls2/" in rel:
            committed += sum(1 for a in (table.get("attacks") or {}).values()
                             for w in (a.get("turn_schedule") or []) if w[2] == 0)
    check("no non-DS2 table opts in", not others, str(others[:4]))
    check("DS2 rate-0 turn windows are still present (commitment semantics intact)", committed > 0,
          f"{committed} committed window(s) across the shipped DS2 tables")


def main():
    for fn in (test_chain_head_without_damage, test_dark_is_dark_and_status_is_not_physical,
               test_timed_children_are_not_hit_children, test_bullet_row_range_and_damping,
               test_backward_shot_is_not_straightened, test_combo_stage_exposes_its_bullet,
               test_per_variant_damage_adjust, test_sekiro_params_keeps_dark,
               test_status_buildup_becomes_a_speffect, test_emitter_is_a_dummy_the_model_has,
               test_private_variation_keys_on_the_behaviour, test_no_fallback_for_rows_nobody_imports,
               test_negative_bullet_life_is_not_clamped, test_bullet_radius_is_the_source_radius,
               test_balance_is_on_the_native_effective_scale,
               test_source_attack_weights, test_outside_window_tracking_is_opt_in_and_ds2_only):
        fn()
    print(f"\n{len(FAILURES)} failed, {len(SKIPPED)} skipped")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
