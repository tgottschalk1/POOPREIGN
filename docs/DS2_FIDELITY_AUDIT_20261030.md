# DARK SOULS II import: fidelity audit and repair pass, 2026-10-30 (Claude)

> **Second pass, same day.** Sections 1.3, 2, 3, 4 and 6 were rewritten after a second round of repairs and an
> independent read-only review. The balance section in particular was **wrong in its first form** and is replaced:
> it compared authored `NpcParam.hp` across roles that Nightreign multiplies by different amounts, and it did not
> know that every import inherits the donor Troll's difficulty tier. Both are fixed below.


Owner's report: **magic attacks do no damage** and **projectiles are not aimed at the player**. This pass found the
causes of both, audited the whole DS2 roster for further defects, fixed what the evidence supported, and put the
balance of the roster on measured Nightreign numbers instead of a guess.

Everything below is checked against the owner's own installs: DS2 params via `NrTool ds2-regulation` +
`ds2-param-json`, Nightreign's params via `NrTool param-json` / `param-dump`, and the Smithbox 2.2.6 paramdefs for
both games. Where a claim could not be checked offline it says so.

> **This pass was not built, installed or play-tested.** See "Environment and what is NOT verified" at the end - that
> section is the most important part of this document.

## 1. What was wrong, and what the fix is

### 1.1 Projectiles were never aimed: `dist = 0` means "no target"

`tools/ds2/ds2_params.py::bullet_row` wrote `"dist": 0` on every DS2 bullet, and
`tools/ds3/build_ds3_enemy.py::aim_bullets` set `nolockTargetDist = -1`. Nightreign's own paramdef
(`Bullet.nolockTargetDist`, 非ロック時ターゲット射程距離) reads:

> `-1`: 「射程距離」を参照する, `0`: ターゲットなし

「射程距離」 is the `dist` field. With `dist = 0` the no-lock target range resolved to **0 m**, so a DLL-driven NPC's
bullet had no target at all: `autoSearchNPCThinkID` (the 150 m search row), `isEnableAutoHoming`, `homingAngle`
900/2400 and `homingAngleX` - the whole aim pass installed on 2026-10-30 - were inert, and every shot left along the
muzzle axis. This is DS2-only: DS3 bullets copy a real `dist` from their source rows, which is why the same pass
visibly helped DS3 and not DS2.

The same `dist = 0` also started the **donor's** damage damping at the muzzle. The physical visual donor
(`Bullet 10170000`, used for any DS2 shot whose dominant element is physical and whose own effect did not convert)
carries `damageDamp = 100`, i.e. 100 % of the physical attack power lost per second of flight.

**Fixed:** `bullet_row` now writes a real range (`max(60, speed x life)` m) and explicitly zeroes all five damp
fields; `aim_bullets` writes `nolockTargetDist = 150.0` (the search row's `eye_dist`) so the target range no longer
depends on `dist` at all.

### 1.2 Magic did no damage: DS2's timed children were converted as hit children

DS2 fires many attacks as a **carrier** bullet that spawns the damaging child later. `EnemyBulletParam` says when:
`isChildeExplosion` (on hit), `isChildeLife` (when the parent's life ends), `isChildeContinue` (every
`childeInterval`), `isChildeArea`. The converter mapped **every** `childeBulletId` onto Nightreign's `HitBulletID`,
which only fires **on hit**. The carriers of the timed kind are stationary (`initialVelocity 0`) and carry no damage
of their own, so they never hit anything and **the child never appeared** - the attack did nothing at all.

Measured over the roster's own TAE shot events (`tools/ds2/ds2_tae_audit.py`, `tools/ds2/ds2_bullet_audit.py`):

| boss | shot events whose damage row is empty | mechanism |
|---|---|---|
| Lud & Zallen (c6790) | **14 of 15** | `167900810/812-815` -> `167900811`, 681 magic, at 2.6-3.8 s |
| Guardian Dragon (c2120) | 11 of 43 | breath carriers -> 756/864 fire |
| The Rotten (c3260) | 9 of 16 | |
| Darklurker (c5061) | 7 of 12 | |
| Scorpioness Najka (c5030) | 5 of 41 | `150301210-214` -> `150301220`, 631 magic, at 4.7-8.35 s |
| Giant Lord (c3097) | 1 (an `isChildeContinue` trail, every 0.06 s) | |

28 of the roster's reachable bullets use `isChildeLife` and 1 uses `isChildeContinue`.

**Fixed:** `add_bullet` now reads the flags and uses Nightreign's timer (`intervalCreateBulletId`,
`intervalCreateWaitTime`, `intervalCreateTimeMin/Max`) for life/interval children and `HitBulletID` only for
explosion children, extending the parent's life past its own wait so the creation tick happens.
`tools/convert/sekiro_params.py::bullet_rows` previously forced `intervalCreateBulletId = -1`; it now passes a
source-supplied value through and converts that child too (sources that do not set it - DS1, Sekiro, RoR2 - are
unchanged).

**Verified on real data** (converted with the fix, `extracted/ds2/src/<chr>/params/Bullet.json`):

```
c5030  196503012 life=8.55 wait=8.35 -> child 196503013  atkMag 631      (five staggered spears)
c6790  196679000 life=4.00 wait=3.80 -> child 196679001  atkMag 681
c6790  196679012 life=1.70 wait=1.50 -> child 196679013  atkMag 1021
c5061  196506106                      -> HitBulletID 196506107 atkDark 1142   (explosion child, correct before)
```

### 1.3 Further confirmed defects fixed in this pass

| # | Defect | Evidence | Fix |
|---|---|---|---|
| 3 | **Attack damage was read only from the head of a `childDamage` chain.** DS2 gives every chained row its own damage; a shape-only head converts to a 0-damage attack. | 13 roster chains have a zero head with a damaging child - **12 are the Looking Glass Knight's sword combos** (`150400111/221/231/311/321/331/411/421/441/451/611/711`, 441-599 damage) and 1 the Ogre's `130000811` (656). 23 more have a weaker head (Guardian Dragon, the Rotten). | `attack_row` takes the per-channel **maximum** over the chain and takes stagger/knockback from the row that carries the damage; differences are recorded in `report["damage_notes"]`. |
| 4 | **`atkDark` was dropped by the shared row builder.** `sekiro_params.attack_values` wrote only Phys/Mag/Fire/Thun. | Nightreign's `AtkParam_Npc` has `atkDark` ("NPCのみ。闇攻撃の追加ダメージ"); donor row 4600350 has `atkDark 0`, so adding it changes nothing for other rosters. | `atkDark` is written like the other elements. |
| 5 | **DS2 attribute 4 (Dark) was converted to `atkMag`; attributes 5-12 (Special, Poison, Bleed, Durability, Curse, Burn, Toxic, Petrification) were silently added to `atkPhys`.** | Smithbox DS2S `DAMAGE_ATTRIBUTE`. Pursuer orb `131801100` = 210 physical + **65 curse** -> 275 physical; Najka 250 toxic; Sir Alonne 1082 bleed; Ogre 156 bleed. | Dark -> `atkDark`. Status attributes are no longer damage: poison, toxic (carried as disease/rot, the closest Nightreign has), bleed and curse become **real build-up** through native SpEffects (`build_ds2_enemy.apply_statuses`, reusing the DS3 importer's `status_effect`); burn, petrification, special and durability have no Nightreign analogue and are reported, never silently turned into damage. The Ogre's bleed 100 reuses native SpEffect 22009; the Pursuer's curse 65 / 200 clone to 66040065 / 66040200. |
| 6 | **A shot inside a combo-claimed motion group resolved to no bullet and the event was dropped.** `ds2_attacks.resolve` never set `"bullet"` in its combo branch, although `EnemyComboBehaviorParam` has `combo<k>BulletId01-04`. | Giant Lord `65101120`, `65111030`; Sir Alonne `65121010`. | The combo branch now returns the stage's `BulletId` (and its `AttackId` as the shot's damage). |
| 7 | **A bullet whose damage id did not resolve became a projectile with `atkId_Bullet -1` and `hitRadius -1`** - it flew and did nothing, and nothing reported it (it is not an "unresolved" event). | `tools/ds2/ds2_bullet_audit.py` "damageless_root": 40 entries. | The action's damage slot matching the bullet slot is tried first, then any other filled slot; a bullet that still resolves nothing is recorded in `report["bullets_without_damage"]`. |
| 8 | **Repeat volleys were dropped.** DS2 `automaticShootNum` / `automaticInterval` fire a burst; neither field was read. | Demon of Song `160201110` 5 shots 0.15 s apart, Darklurker `150610411` 2 x 0.8 s (1071 fire), Lud & Zallen `167901330/340` 4 x 0.4/0.6 s, Charred Loyce `168903320` 5 x 0.2 s. | `numShoot` x the volley count with `shootInterval` = the DS2 interval. |
| 9 | **`merge_hit_windows` kept only the strongest row's damage**, deleting the elemental half of any window where DS2 pairs a physical weapon row with an elemental one. | Code: `row = deepcopy(sources[0])` after sorting by total damage. | Each damage channel (and stamina / poise / damage level) is merged with `max` across the sources. |
| 10 | **A deliberate 180 deg launch became "straight ahead".** The `abs(yaw) < 180` guard replaced the angle with 0. | 47 rows are exactly +-180; roster-relevant: Guardian Dragon `121201210/310/410`, Darklurker `150610210`. Pitch: 37 rows outside +-90, e.g. the Rotten `132600320` at -170. | Yaw wraps instead of zeroing; pitch clamps to Nightreign's +-90 and is reported. |
| 11 | **Variants of one model shared one attack row, so only the first variant's `damageAdjustRate` applied.** | The ordinary Ogre (EnemyParam 300000, **0.534**) and the strong Ogre (300002, **1.029**) share model c3000 and behaviour 300000: the strong Ogre was hitting for 52 % of its damage. | Attack rows are private per (damage row, adjust); a second rate gets its own behaviour variation (`199000000 + model*100 + n`) and its own rows. Verified: c3000 now emits **36** private rows, c6790 42. |
| 12 | **Reach fitting crushed projectile ranges to melee contact.** `attack_reach` measures `hit*_Radius` spheres on the model, but a projectile's volume lives on `Bullet.hitRadius` and its attack row's shapes are deliberately stripped. | Pursuer `65201010` 4-30 m -> **0.81-1.11 m**; Looking Glass Knight's phantom-summon ritual `65011050` 4-8 m -> **1.5-1.8 m**; Guardian Dragon `65251010` -> 0-0.3 m; 11 attacks in total. | `fit_reach` skips attacks marked `ranged` and keeps the source band. |
| 13 | **A `turn_schedule` silently disabled `track_until`.** The controller's `if / else if` chain never reached the tracking branch once an attack had any TAE 224 window. | **279 of 334** committed DS2 attacks carry both. Shots locked their facing one third into a 2-3 s windup; the DS2 attack dash (where `ds2_ai` deliberately sets `track_until` = the whole lunge) stopped homing at the source's last window - the Ogre's `65111011` at 0.333 s of 1.0 s. | `src/lab/boss_ai.cpp`: outside every window the table's own tracking applies again, **behind the opt-in `track_outside_turn_windows` (default off), which only `ds2_ai` emits** - DS3 and every other roster keep the shipped behaviour. Inside a window the source rate still rules and a rate-0 window is still a commitment. **Needs a DLL rebuild (not done here).** |
| 14 | **A variant whose behaviour id resolves nothing shipped as a harmless prop** (no `BehaviorParam`, no `AtkParam`). | Mechanism confirmed in code. The Darklurker's clone (506200) was the suspected case; with the owner's data it resolves 8 judges of its own, so it was **not** affected - the guard is a safety net, not a fix for an observed bug. | `translate` falls back to the model's populated variation and records it in `report["behaviour_fallback"]`; it raises if nothing resolved at all. |
| 15 | **Attack clips were flagged as looping.** `60011 <= id % 100000 <= 77014` catches any DS2 attack clip whose motion group ends in 6 or 7, plus death and hit reactions. | 44 attack clips across 21 of 25 entries (Sir Alonne's grab `65171010`, Burnt Ivory King's `65161010-030`, Pursuer `65261010`, ...). | The band now excludes the 65 / 16 / 17 clip families, and the loop set is the union of **every** table's locomotion - which also fixes the Last Giant's phase-2 walk (`7002 / 37002 / 47002` were not in the set, so after the arm came off he walked one cycle and froze). |
| 16 | **`reposition_odds` was dead after any combo**: it is keyed by the attack head, but after a combo the controller's current attack is the last follower. | 125 of 334 attacks have `combo_branches`; `reposition_from_root` is supported by the controller and was never emitted. | `ds2_ai` emits `"reposition_from_root": true`. |
| 17 | **`merged_note` was bound inside the variation loop** and consumed outside it: a latent `UnboundLocalError` and a stale `omitted_auxiliary_shapes` attributed to the wrong animation. | Code. | Reset per group. |

### 1.4 Second round of fixes

| # | Defect | Evidence | Fix |
|---|---|---|---|
| 18 | **Imports fought at the donor Troll's difficulty tier.** See section 2.1 - this is the biggest single finding of the whole pass. | `NpcParam 46000000` carries `spEffectID3 7740`; the importer writes 45 fields and none is a scaling field. | `build_ds2_enemy.apply_tier` writes the tier chosen per encounter, with the field set measured from native rows of that tier. |
| 19 | **Status build-up was dropped** after the first round stopped faking it as physical damage. | Pursuer curse 65 / 200, Ogre + Sir Alonne bleed 35-100, Najka toxic 250. | Real native SpEffects (item 5 above). Najka's toxic row `150300520` turns out to be unreachable in her own TAE - a source gap, not a conversion one. |
| 20 | **Hit shapes anchored to a dummy the model lacks were emitted anyway**, which Nightreign reads as the character master: an invisible sphere at the boss's feet that `attack_reach` could not measure either. | ~78 attacks across the roster had no measured reach as a result. | Dropped and reported (`report["missing_dummies"]`, `attacks_without_hit_shape`). Synthetic capsule dummies also no longer overwrite an id the model already has. |
| 21 | **Shot emitters could name a dummy the FLVER does not contain.** The fallback chain ended in a bare `1` that was never checked; DS2's `255` sentinel appears on the Demon of Song and the Guardian Dragon. | `ds2_params.pick_emitter`. | Falls back only to dummies the model has, records why, and records each emitter's reference-pose forward vector for a later runtime check. |
| 22 | **Unusable reach bands were invented.** `max(0.5, reach - body_radius)` turned "every hit sphere stays inside my own capsule" into a usable `[0, 0.3]` band for 55 attacks, 10 of 16 fitted Guardian Dragon attacks among them (his body radius is 8 m). | `fit_reach`. | The source `AttackRange` is kept and the case is recorded in `ai["reach_inside_capsule"]`. |
| 23 | **Projectile ranges were crushed to melee contact.** | Pursuer `65201010` 4-30 m -> **0.81-1.11 m**; the Looking Glass Knight's phantom-summon ritual 4-8 m -> 1.5-1.8 m; 11 attacks. | `fit_reach` skips attacks marked `ranged` (DS2-only key, so DS3 is untouched). |
| 24 | **Lud & Zallen could never finish turning.** The controller's single turn rate came from DS2's *walking* rotation, 40 deg/s - slower than a player strafing at 3 m. | `EnemyMoveParam 679000`: `fWalkRotationSpeedOnHighSpeed` 40, `quickTurnRotateSpeed` **135**. | `turn_speed_deg` = max(walk, quick-turn), because the import aliases away the turn clips and rotates in place. Lud & Zallen 40 -> 135, Darklurker 120 -> 180; the Ogre (280) and the phantoms (360) are unchanged. |
| 25 | **The attack dash over-travelled.** `fAttackTimeOut` was read and ignored, so the dash speed was baked across the whole clip (Sir Alonne's 3.0 s `65171011` at ~8 m/s = ~24 m of baked travel). | `ds2_extract`. | Travel stops at the timeout; the baked distance is recorded per clip. |
| 26 | **Attack and reaction clips were flagged as looping**, and the Last Giant's phase-2 locomotion was not. | The `60011 <= id % 100000 <= 77014` band catches any DS2 attack clip whose motion group ends in 6 or 7 (44 clips); the loop set only held the *first* variant's locomotion, so after the arm came off he walked one cycle and froze. | The band excludes the 65 / 16 / 17 clip families and the loop set is the union of every table's locomotion. |
| 27 | **`reposition_odds` was dead after any combo** (it is keyed by the attack head; after a combo the controller's current attack is the last follower). 125 of 334 attacks have combos. | `boss_ai` already supported `reposition_from_root`; nothing emitted it. | `ds2_ai` emits it. |
| 28 | **Attack ranges were re-resolved with a hardcoded slot 0**, so a combo's stage-1 range and the wrong damage slot were used, and a missing `AttackRange` silently became 2 m. | 82 attacks sat at exactly `[0, 2]`. | The per-event range `ds2_params` already stored is used; a genuinely missing range is recorded as a limitation. |
| 29 | **Four models carried a "grab not converted" limitation for a grab that is wired**, because the check compared a `grabParamId` against `data/ds2_grabs.json`'s `owner` clips. | Pursuer, Ogre, Covetous Demon, Demon of Song. | Compared against the wired owner clips. The grab builder can also now **append** a family instead of refusing when the receiver block is occupied. |
| 30 | **Stale `ai_phase*.json` files shipped** from an earlier roster; one would fail clip validation if it were ever loaded. | Five files across the Looking Glass Knight, Charred Loyce Knight and both phantoms. | `install_package` removes phase files the current build does not produce. |
| 31 | **DS2 builds never checked the bone budget.** Nightreign ignores the 16-bit bone index stream that `ModelRig` switches to above 255 skinned bones - the Iudex Gundyr spikes. | `NrTool` reports `wide_bone_indices`; the DS2 builder read only `materials`. | A hard build gate. Untriggered so far (no DS2 model has been rebuilt). |
| 32 | **Attack selection was uniform.** | See section 5. | DS2's own EzState distance bands and roll weights, for the models whose table resolves. |

## 2. Balance: on Nightreign's own effective scale

> This section replaces the first version of itself. That version compared authored `NpcParam.hp` across role groups
> and set a ceiling from a row that turned out to be an Everdark rank. Both mistakes are corrected here, and the
> cause of the second one - the difficulty tier - turned out to be a live bug in every import this project has ever
> shipped.

### 2.1 Authored HP is not what you fight

Every native Nightreign row carries a **difficulty tier** in `NpcParam.spEffectID3`, with the same id repeated in
`multiPlayCorrectionParamId` and `chaosMatchingCorrectParamId` and a paired id in `day2SpEffectID`.
`SpEffectParam.maxHpRate` of the tier multiplies max HP and `physicsAttackPowerRate` multiplies damage;
`MultiPlayCorrectionParam` of the same id supplies the co-op multipliers. Measured from the installed regulation
(`NrTool param-json` / `param-dump`):

| tier | maxHpRate | attack rate | 2 players | 3 players | used by |
|---|---|---|---|---|---|
| 7700 | 1.00 | 1.00 | - | - | unscaled |
| 7730 | 1.47 | 1.33 | x1.1 | x1.2 | ordinary POI enemies |
| **7740** | **1.58** | **1.50** | **x1.1** | **x1.2** | field trash - **the Troll, i.e. the import donor** |
| 7743 | 1.88 | 1.90 | x1.3 | x1.6 | field bosses |
| 7755 | 1.83 | 1.75 | **x2.0** | **x3.0** | night bosses |
| 7756 | 2.70 | 2.80 | x2.0 | x3.0 | night bosses (the harder half) |
| 7767 | 3.54 | 3.36 | x2.0 | x3.0 | nightlords |

**Every DS2 and DS3 import has been fighting at tier 7740.** `tools/convert/sekiro_params.py::variant_rows` writes 45
fields onto a `copy_from` clone of `NpcParam 46000000` (the Troll) and none of them is a scaling field, so the clone
keeps the Troll's `spEffectID3 7740 / multiPlayCorrectionParamId 7740 / day2SpEffectID 7440 /
chaosMatchingCorrectParamId 7740`. Consequences:

- An imported boss got **x1.58 HP and x1.5 attack** where a native night boss gets x1.83/x1.75 and a nightlord
  x3.54/x3.36.
- In **co-op** an imported boss gained **+10 % / +20 % HP** for the second and third player, where a native boss
  gains **+100 % / +200 %**. A three-player party was fighting a boss with 1.2x solo HP.
- This is also the unexplained "~x1.58 Nightreign spawn scaling" recorded in `IMPORT_TEST_RESULTS.md`: the Pursuer's
  authored 5740 became 9069, and 5740 x 1.58 = 9069.2 exactly. A second data point from the same file:
  Champion Gundyr's 11747 = 4957 (source) x 1.5 (the importer's boss factor) x 1.58.

Fixed: `tools/ds2/build_ds2_enemy.py::apply_tier` writes the tier fields chosen by `ds2_balance.py` onto each
imported `NpcParam` row. The field values are **measured per tier**, not derived from a formula: for every native row
with that `spEffectID3`, the modal `multiPlayCorrectionParamId`, `chaosMatchingCorrectParamId` and `day2SpEffectID`.

### 2.2 The native reference, filtered and corrected

The first version of this section took every row in each `data/poopreign/npc_roles.json` group. That let helpers,
phase bodies, duplicate statblocks and the Everdark ranks into the bands - the nightlord group's `min 160` was the
14 Weapon-Bequeathed Harmonia weapon bodies and its `max 8320` was Maris's Everdark phase 2. `ds2_balance.py` now
excludes, and reports counts for: rows wired to no difficulty axis at all; rows whose Smithbox name marks them a
helper / part / clone / summon / Everdark / test row; repeated statblocks; and `poi_enemy` rows that are really a
boss body filed under the catch-all group.

Effective HP = authored x the row's own tier rate:

| role | n (was) | effective HP min / p25 / **median** / p75 / max | poise min / **median** / p75 / max |
|---|---|---|---|---|
| nightlord | 12 (39) | 566 / 11328 / **11724** / 13027 / 13140 | 30 / **140** / 150 / **160** |
| night boss | 42 (48) | 703 / 2793 / **4246** / 5600 / 7965 | 65 / **92** / 120 / 150 |
| field boss | 25 (27) | 119 / 2166 / **3405** / 5198 / 6907 | 30 / **80** / 120 / 120 |
| POI enemy | 273 (1845) | 28 / 219 / **493** / 973 / 13922 | -1 / **55** / 65 / 240 |

Best single comparators (`native_comparators` in the report): nightlord **Fulghor - Champion of Nightglow**
(authored 3360, poise 155, tier 7767, effective 11894); night boss **Golden Hippopotamus** (1600 / 80 / 7746 /
4320); field boss **Grafted Scion** (1811 / 80 / 7743 / 3405).

Note the poise ceiling: the real native maximum is **160** (a nightlord), not the 600 the first version used - that
600 was Maris's Everdark row.

### 2.3 The scheme

- An **encounter** is the lead plus everyone who fights beside it: roster companions (counted with multiplicity -
  the Burnt Ivory King has **two** Charred Loyce Knights), phase summons, and attack-effect summons (the Looking
  Glass Knight's two mirror phantoms come from a model-level `attack_effects` block and belong to **his** budget).
  Members share one HP budget, split by their DS2 share.
- Encounter **effective** totals are stretched across the native boss band by a single affine map, so DS2's own
  toughness order is preserved exactly: floor = the native night-boss effective median **4246**, ceiling = the
  native nightlord effective median **11724**.
- Every DS2 boss encounter is put on tier **7755** (night boss): x1.83 HP, x1.75 attack, **x2 / x3 HP in co-op**.
  `hp_scale` is then solved so `authored x 1.83` lands on the target.
- **Ordinary enemies are not bosses.** The Ogre variants and the mirror phantoms when spawned on their own go on
  tier **7730** (x1.47, co-op x1.1 / x1.2) and are placed on the native POI band (median 493 to p75 973).
- **Poise** comes off DS2's stun pool onto the native scale: a DS2 "cannot be stunned" sentinel (21978) becomes the
  native nightlord ceiling 160, ordinary DS2 values map linearly onto the native boss range, companions and summons
  take a share of their lead's value. The old flat 400 floor for every large actor is gone, as is the 32967 that
  x1.5 of the sentinel used to ship.

Every one of those choices is a single constant at the top of `tools/ds2/ds2_balance.py`, and any variant can
override `hp_scale`, `poise` or `difficulty_tier` from `data/ds2_roster.json`.

### 2.4 Encounter budgets

| encounter | actors | DS2 total | authored target | **effective (solo, day 1)** |
|---|---|---|---|---|
| Burnt Ivory King + 2 Charred Loyce | 3 | 12320 | 6407 | **11724** (= a nightlord) |
| Darklurker + clone | 2 | 12040 | 6290 | 11510 |
| Sir Alonne | 1 | 10140 | 5497 | 10059 |
| Lud & Zallen | 2 | 10140 | 5497 | 10059 |
| Looking Glass Knight + 2 phantoms | 3 | 8720 | 4904 | 8974 |
| The Rotten | 1 | 7080 | 4219 | 7721 |
| Ruin Sentinels x3 | 3 | 6990 | 4182 | 7653 |
| Demon of Song | 1 | 6180 | 3844 | 7034 |
| Giant Lord | 1 | 5970 | 3756 | 6874 |
| Scorpioness Najka | 1 | 5910 | 3731 | 6828 |
| The Pursuer | 1 | 5740 | 3660 | 6698 |
| Guardian Dragon | 1 | 5270 | 3464 | 6339 |
| Covetous Demon | 1 | 4440 | 3117 | 5705 |
| Mytha | 1 | 3570 | 2754 | 5040 |
| Lost Sinner | 1 | 3560 | 2750 | 5033 |
| The Last Giant | 1 | 2530 | 2320 | **4246** (= a median night boss) |
| Ogre / strong Ogre / mirror phantom (standalone) | 1 | 1300 / 2760 / 1090 | 376 / 662 / 335 | 553 / 973 / 493 |

Poise after the change: sentinel bosses **160**; Burnt Ivory King, Lud & Zallen **160**; Sir Alonne **140**;
Pursuer, Darklurker, Najka, Lost Sinner **108**; Mytha and the Ruin Sentinels **92**; Charred Loyce **80**; Ogres and
phantoms **64**.

### 2.5 Level and party scenarios - what is measured, what is not

`logs/ds2_balance/report.json` -> `scenarios` is generated, not hand-written:

| encounter | 1p day1 | 2p day1 | 3p day1 | 3p day2 | attack rate |
|---|---|---|---|---|---|
| The Last Giant (weakest DS2 boss) | 4246 | 8492 | 12738 | 15286 | x1.75 |
| The Pursuer | 6698 | 13396 | 20094 | 24113 | x1.75 |
| Burnt Ivory King (hardest) | 11724 | 23448 | 35172 | 42206 | x1.75 |
| *NATIVE night boss (Golden Hippopotamus)* | 4320 | 8640 | 12960 | 15552 | x2.8 |
| *NATIVE nightlord (Fulghor)* | 11894 | 23788 | 35682 | 42818 | x3.36 |

Stated assumptions, because they are not all verified:

1. The party SpEffect **multiplies** the tier rate rather than replacing it. Replacement cannot be right - it would
   make a 7740 enemy weaker in co-op (x1.1 against a solo x1.58) - but the engine behaviour has not been observed.
   **One in-game max-HP reading with two players settles it.**
2. Deep of Night is left out of the table; it is a further x1.30-x1.72 on top, inherited from the same tier.
3. **There is no enemy-side Nightreign-level axis at all.** No `NpcParam` field and no scaling table keys enemy HP or
   damage to the Nightfarer's level; Nightreign's difficulty tracks day, party size and Deep-of-Night depth only.
   Hit counts therefore fall as the player levels purely because the player's own output rises - exactly as they do
   against Nightreign's own bosses. That equivalence is the claim this document makes, and it is the strongest one
   the data supports.
4. **No player damage-per-hit is assumed anywhere**, so no hits-to-kill number is stated. The project has never
   measured one.

**What still needs playtest calibration, explicitly:** the attack rate. A DS2 boss at tier 7755 hits with x1.75 of
its DS2 damage, against x2.8 for a native night boss and x3.36 for a nightlord. Whether that lands as "difficult but
fair" against the owner's actual gear cannot be decided offline - DS2's own authored damage numbers are already in
the attack rows and the only in-game sample is one agent run at the old x1.5 (the Pursuer dealt 179-281 per hit to a
player of unrecorded level). Moving a boss to tier 7756 is a one-line roster override once there is a play test.

### 2.6 Scaling pathways: one layer each, no double-scaling

| layer | effect | verdict |
|---|---|---|
| DS2 source | `hitPoint`, `stunMaxValue`, `damageAdjustRate` | the baseline |
| `ds2_params` | `damageAdjustRate` applied **once**, now private per variant | correct |
| `sekiro_params.variant_rows` | `hp_scale` and `poise` from `data/ds2_balance.json` | one layer |
| `build_ds2_enemy.apply_tier` | the engine tier fields (**new**) | one layer, and it replaces the donor's |
| `build_sekiro_regulation` | concatenates rows, no multipliers | none |
| DLL spawn | writes only the NpcParam id; `SetHp` only sets *current* HP | none |
| Nightreign engine | the tier above - no longer an unexplained x1.58 | accounted for |
| POOPREIGN loop | `stat_scale` is a flat 1.0 and is never consumed | none |

One consequence worth stating: the non-boss `ai.stagger` threshold in `build_ds3_enemy.finalize` is an **absolute**
HP amount taken from the authored HP, while the actor's real maximum is authored x the tier rate. It is recomputed
from the new authored HP by this pass, but it is still off by the tier rate (1.47 for the Ogres). Converting it to a
fraction of max HP needs a controller change.

**DS3 is left alone and is still on the donor tier 7740.** The same fix applies to it and is a small change to
`build_ds3_enemy`, but DS3 also applies its own `HP_SCALE[kind]` and area scaling, so re-tiering it without
re-deriving those would double-count. That is a deliberate out-of-scope decision, not an oversight.

## 3. Coverage matrix

**What "AUDITED" means here, precisely:** the entry's own DS2 params (EnemyParam, the three behaviour tables,
EnemyComboBehaviorParam, EnemyDamageParam, EnemyBulletParam) and its `_pl` TAE were read and checked against the
converter's rules. **It does not mean the model, skeleton, animations or effects were verified** - that needs the
per-character extraction, and only **7 of 20 models** (c3000, c3096, c3180, c3250, c5030, c5061, c6790) were
extracted and run through `ds2_params.translate` in this session. For the other 13 the parameter-level findings are
derived from the shared code paths and the roster's own data, not from a converted model. **Nothing in this table
has been seen in game since these changes.**

| # | Entry | src -> dst | params + TAE audited | translate run | magic / shots | melee chains | balance |
|---|---|---|---|---|---|---|---|
| 1 | ds2.pursuer | c3180 -> c6400 | yes | **yes** | FIXED (aim, 180 deg, status) | AUDITED | 5740 -> 3660, tier 7755, poise 108 |
| 2 | ds2.lastgiant | c3096 -> c6401 | yes | **yes** | AUDITED | AUDITED | 2530 -> 2320, tier 7755, poise 160 |
| 3-5 | ds2.ruinsentinels (+_b,_c) | c3250 -> c6402 | yes | **yes** | AUDITED | AUDITED | 3 x 1412, one budget, poise 92/64 |
| 6 | ds2.lostsinner | c6260 -> c6403 | yes | no | AUDITED (3 shot slots name bullets absent from the param - source gap) | AUDITED | 3560 -> 2750, poise 108 |
| 7 | ds2.covetousdemon | c5000 -> c6404 | yes | no | FIXED (aim) | FIXED (chain) | 4440 -> 3117, poise 160 |
| 8 | ds2.mytha | c5010 -> c6405 | yes | no | FIXED (aim, children, volleys) | AUDITED | 3570 -> 2754, poise 92 |
| 9 | ds2.najka | c5030 -> c6406 | yes | **yes** | **FIXED (5 timed spears, 631 magic)** | AUDITED | 5910 -> 3731, poise 108 |
| 10 | ds2.rotten | c3260 -> c6407 | yes | no | FIXED (aim, children, pitch) | FIXED (chain) | 7080 -> 4219, poise 160 |
| 11 | ds2.lookingglassknight | c5040 -> c6408 | yes | no | FIXED (aim) | **FIXED (12 zero-damage combos)** | 6540 -> 3678 + 2 phantoms in budget, poise 160 |
| 12 | ds2.demonofsong | c6020 -> c6409 | yes | no | FIXED (aim, 5-shot volley) | AUDITED | 6180 -> 3844, poise 160 |
| 13 | ds2.guardiandragon | c2120 -> c6410 | yes | no | FIXED (aim, children, 180 deg) | FIXED (chain) | 5270 -> 3464, poise 160 |
| 14 | ds2.giantlord | c3097 -> c6411 | yes | no | **FIXED (combo-stage shots, interval child)** | AUDITED | 5970 -> 3756, poise 160 |
| 15 | ds2.darklurker | c5061 -> c6412 | yes | **yes** | FIXED (aim, volleys, atkDark) | AUDITED | 5770 -> 3070, poise 108 |
| 16 | ds2.darklurkerclone | c5061 -> c6412 | yes | **yes** | FIXED (explosion child 1142 dark) | AUDITED | 6270 -> 3336, poise 112 |
| 17 | ds2.siralonne | c6800 -> c6413 | yes | no | **FIXED (combo-stage shot)** | AUDITED | 10140 -> 5497, poise 140; bleed now a build-up |
| 18 | ds2.ludzallen | c6790 -> c6414 | yes | **yes** | **FIXED (14 of 15 shots)** | AUDITED | 5070 -> 2795, poise 160; **turn 40 -> 135 deg/s** |
| 19 | ds2.zallen | c6790 -> c6414 | yes | **yes** | as above | AUDITED | 5070 -> 2795, poise 112 |
| 20 | ds2.burntivoryking | c6900 -> c6415 | yes | no | FIXED (aim) | AUDITED | 8040 -> 4181 + 2 knights, poise 160 |
| 21 | ds2.ogre | c3000 -> c6416 | yes | **yes** | AUDITED (2 shot slots name absent bullets - source gap) | FIXED (chain 130000811) | 1300 -> 376, **tier 7730**, poise 64 |
| 22 | ds2.ogre_strong | c3000 -> c6416 | yes | **yes** | AUDITED | **FIXED (own 1.029 damage, not 0.534)** | 2760 -> 662, **tier 7730**, poise 64 |
| 23 | ds2.charredloyceknight | c6890 -> c6417 | yes | no | AUDITED (volleys fixed on 168903320) | AUDITED | 2140 -> 1179 (x2 in budget), poise 80 |
| 24 | ds2.lookingglassphantomugs | c7300 -> c6419 | yes | no | AUDITED | AUDITED | 1090 -> in LGK budget, poise 64 |
| 25 | ds2.lookingglassphantomhalberd | c7310 -> c6420 | yes | no | AUDITED | AUDITED | as above |

Evidence: `logs/ds2_audit/`, `logs/ds2_tae_audit/`, `logs/ds2_bullet_audit/`, `logs/ds2_balance/report.json`,
`logs/ds2_grab_candidates.txt`.

## 4. Open items

### 4.1 Needs a build, a runtime observation, or an owner decision

1. **The `boss_ai.cpp` tracking fix is uncompiled.** No MSVC on this machine. Until it is built, 279 of 334 DS2
   attacks still stop tracking early. It is **scoped to DS2 only**: `AiConfig::trackOutsideTurnWindows` defaults to
   false and is parsed from `track_outside_turn_windows`, which only `tools/ds2/ds2_ai.py` emits, so the 92 DS3
   `ai.json` files that carry a `turn_schedule` keep exactly the behaviour they were tuned against. Extending it to
   DS3 is a separate, validated pass. The source windows themselves are untouched: inside a window the clip's own
   rate still applies and a rate-0 window is still a commitment (659 such windows across the shipped DS2 tables).
2. **Per-attack armour does nothing yet.** DS2's `action<N>AttackInvincible` is really `NON_INTERRUPTIBLE_TYPE`
   (1 Super Armor / 2 Hyper Armor / 3 Invincible / 4 Damage Immunity - 482 / 23 / 2 / 4 rows across all of DS2, so
   it is overwhelmingly hyper-armour, not i-frames). It is now carried into `ai.json` as `ds2_armor` per attack, but
   the controller has no armour concept, so it needs a `boss_ai` change to take effect.
3. **Grab coverage.** The builder can now append families instead of refusing (it used to need a full re-install to
   add a fifth), and the stale "grab not converted" limitation on four already-wired models is gone. The seven
   unconverted grabs are **not** added: `REVIEWED` needs a verified (GrabParam, success clip, c0001 victim clip
   group) triple per model and the build cannot run without `mod/`. The candidates are derived and written to
   `logs/ds2_grab_candidates.txt` with each model's actual victim clip groups, so the review is now a short job:
   Lost Sinner (group 17), Mytha (13), Najka (13), the Rotten (15), Sir Alonne (16 **and** 17 - the first model
   needing two), Lud & Zallen (16), Burnt Ivory King (12), plus the Covetous Demon's second grab and the Ogre's
   dash grab.
4. **The party multiplier is inferred, not observed** (section 2.5). One two-player HP reading settles it.
5. **Attack-rate calibration** (section 2.5) - needs a play test.
6. **DS2 EzState attack weights** remain uniform. A dedicated investigation ran in this session; its outcome is in
   the handoff.
7. **DS3 is still on the donor tier 7740** (section 2.6) - deliberate, needs its own `HP_SCALE` re-derivation.

### 4.2 Known-remaining conversion gaps

8. **Burn, petrification, special and durability** have no Nightreign analogue and are reported, not applied. Poison,
   toxic (as disease/rot), bleed and curse now convert to real build-up.
9. **A fourth bullet child** would still be dropped. Slot 1 goes to the matching link (hit or timer), slot 2 to the
   other, slot 3 is chained onto the second child's free link; a bullet with four would report one dropped.
10. **Shot emitters are not re-oriented.** Existence is now guaranteed and each emitter's reference-pose forward
    vector is recorded in the build report. Forcing an axis (as the RoR2 roster does) is **not** indicated: RoR2
    synthesises its dummies from Unity data, whereas DS2 FLVER dummies carry FromSoft's own convention - the same
    one the DS3 import leaves untouched and that works in game after the aim fix. If a DS2 fan still leaves at the
    wrong angle after a build, the recorded forwards are the evidence to act on.
11. **`merged_ids` counts (variation, group) pairs**, so merged-attack ids run ahead of the number of distinct rows
    (c3000 reaches offset 36 for 24 rows). Harmless at 100 per model today.
12. **`report["bullets_without_damage"]` only catches an unresolvable damage id**, not a resolvable row that is
    all zeroes. Those are faithful to DS2 (the source row is zero too), but the gate is narrower than its name.
13. **DS2 `damageRate == 0`** zeroes a row's damage. One roster row is affected (162600710, 76 physical).
14. **Bone budget** is now a hard gate for DS2 builds (`wide_bone_indices`), so a model that would draw Gundyr-style
    spikes fails the build instead of shipping. **Untriggered so far** - no DS2 model has been rebuilt since.
15. **Clip names** still carry the truncated `_untit` hash suffix, and `animations.json` is not monotonically
    sorted after the grab states are appended. Cosmetic.

### 4.3 Corrected claims from the first pass

- **The Darklurker clone was never a "harmless prop".** The first pass suspected its behaviour variation resolved
  nothing; against the owner's real data it resolves 8 judges of its own. The guard that was added for it now only
  fires for rows the roster actually imports, and **no roster row currently triggers it**.
- **`AttackInvincible` is not invincibility** (item 2 above).
- **The mirror phantoms' names are not contradictory data to fix.** The display names were swapped deliberately
  after the owner's 2026-10-28 in-game test; the blade-length measurement in `mask_note` was the earlier guess. The
  note now records that the observation supersedes the measurement instead of contradicting it.
- **The first balance section's native bands and its `HP_CEILING`** were wrong (section 2.2).

## 5. Tools added (all data-driven and re-runnable)

| tool | what it answers |
|---|---|
| `tools/ds2/ds2_audit.py` | every roster variant's source stats and every behaviour action / combo stage with its damage split by DS2 attribute and its bullets. `logs/ds2_audit/` |
| `tools/ds2/ds2_tae_audit.py` | which TAE hit / shot events actually resolve, and what each row of a damage chain carries. Needs only the `_pl` TAE, so it runs before any build. `logs/ds2_tae_audit/` |
| `tools/ds2/ds2_bullet_audit.py` | the whole bullet descendant graph with spawn kind, volleys and the aim fields DS2 sets. `logs/ds2_bullet_audit/` |
| `tools/ds2/ds2_balance.py` | Nightreign's native effective-HP and poise bands (filtered), the difficulty tiers and their co-op multipliers, and the DS2 encounter budgets. Writes `data/ds2_balance.json`. |
| `tools/ds2/ds2_esd_eval.py` | **extended**: `weights(chr_id, behaviour)` reads the character's own EzState battle loop into distance bands and per-attack roll weights. The old Monte-Carlo sampler is kept behind `--sample`. |
| `tools/tests/test_ds2_translation.py` | 48 behaviour assertions against the owner's own DS2 params, one group per defect. |

### The EzState breakthrough

Attack selection is no longer uniform. The blocker was a mis-reading: DS2's battle loop requests **action ids**, and
`50 + k` is `EnemyComboBehaviorParam` **combo k**, not a "step action" as `IMPORT_BLOCKERS.md` recorded. Once that is
right, the loop reads cleanly: dispatch on target distance, roll 1-100, branch by roll range onto an action, and the
width of the range is the weight.

Verified against the bytecode ranges already documented for the Pursuer (2-9, 12-24, 27-34, 37-49, 52-69, 72-99):
near band = combos 0-1 at 21, combos 2-3 at 21, motion 12 at 18, motion 13 at 28, 12 % re-roll. The far band
surfaces his ranged motion 20 at weight 33, which the old sampler had found only as "one shot".

Of the 7 extracted models, **5 produce real tables** (Pursuer 3 bands, Ruin Sentinels 4, Najka 3, Darklurker 3,
Lud & Zallen **7** - their long-range option climbs from 5 % at 5 m to 65 % past 25 m) and **2 fall back to uniform
with a stated reason** (the Last Giant's `ai309610.esd` does not load in soulstruct; the Ogre has no
distance-dispatch-to-roll table). Branches behind game-state tests that could not be decoded (`5004`, `5093`,
`5014`, `5207`) are counted at full width and listed per attack in the band's `conditional_on`, never guessed.

## 6. Checks run

| check | result |
|---|---|
| `tools/tests/test_ds2_translation.py` | **48 assertions, 0 failed, 0 skipped** |
| `ds2_params.translate` on all 7 extracted models | all convert; 0 behaviour fallbacks, 0 bullets without damage, 1 reported shape-less attack (Najka's known dummy-0 row) |
| `ds2_ai.build` on all 7 | 5 with source EzState bands, 2 uniform with a recorded reason |
| `ds2_balance.py --export` | native bands from 3016 NpcParam rows, tier rates and co-op multipliers from SpEffectParam / MultiPlayCorrectionParam; `data/ds2_balance.json` written |
| `ds2_audit.py`, `ds2_tae_audit.py`, `ds2_bullet_audit.py` | 25 variants, 1142 hit/shot events, 189 bullets classified |
| `py_compile` on every changed Python file | OK |
| independent read-only review (second Opus session) | 5 supported findings, all fixed (section 4.3 and the items below) |
| `BossControllerTests` (recovery), `--registry bosses`, `Arena2DTests`, `PoopreignTests` | **2026-11-01: all four pass** on a user-local GCC 16.2 (no MSVC, no CMake, no vcpkg). Registry: **601 definitions, 228 spawnable, 16 multi-phase, 14 companions**. This compiles `src/lab/boss_ai.cpp`, so the controller change is **no longer uncompiled** - but it does not exercise the MSVC-only code and is not the DLL |
| DS2 model builds | **2026-11-01: the pipeline runs end to end again**; models staged and their reports inspected (see `docs/DS2_CLEAN_CHECKOUT_RECOVERY.md`). Nothing installed |
| DLL build, regulation install, `validate_roster.py --assets`, in-game test | **NOT RUN** - no C++ toolchain for the DLL, and no frozen base yet |

Findings from the independent review, all fixed and covered by a regression: private behaviour variations keyed only
by a rate index (three behaviours of one phantom model collapsed onto one variation); the empty-variation fallback
firing for param rows the roster never spawns (it doubled c5030's BehaviorParam table); `bulletLife -1` clamped to
0.1 s when both games read a negative life as "no limit"; the Looking Glass Knight's two mirror phantoms missing
from his encounter budget (the roster's `attack_effects` block is a model-level **list** keyed `ids`); and the Burnt
Ivory King's **two** Charred Loyce Knights counted once, under-budgeting that fight by 21 %.

## 7. Environment, and what is NOT verified

This session ran on a checkout that contained **only the repository**: no `extracted/`, `mod/`, `bin/`, `build/`,
`backups/` or `logs/`, no `tools/.venv`, no Smithbox, no NrTool build, and the machine had **no Python, no .NET SDK,
no CMake and no Visual Studio**. The source games (DS2 SotFS, Nightreign 1.3.3) *were* installed.

Bootstrapped user-locally, all into gitignored paths, nothing installed system-wide: Python 3.13.18 +
`tools/requirements.txt` into `tools/.venv`; Smithbox 2.2.6 into `tools/smithbox`; .NET SDK 10.0.403 into
`%TEMP%/nrboot/dotnet`; **NrTool builds and runs** (set `DOTNET_ROOT` to that path). DS2 params and **7 of 20**
characters were extracted from the owner's install.

**Still impossible here, and therefore not done:**

- **The DLL.** No MSVC / CMake / Windows SDK / `ml64.exe`, so `bin/NightreignBossLab.dll` cannot be built. The
  tracking fix is therefore not live in game. It **does** now compile: on 2026-11-01 all four CTest checks were
  built and run with a user-local GCC (`docs/DS2_CLEAN_CHECKOUT_RECOVERY.md` section 7).
- **`mod/` and the regulation.** There is no `mod/` and no frozen base (`backups/sekiro_roster_base/regulation.bin`
  is gitignored and absent). Creating a new frozen base here would diverge from the owner's, so nothing was built or
  installed. `validate_roster.py --assets` needs `mod/` and was not run.
- **Any in-game test.** No me3, no installed mod, no DLL. The owner launched Nightreign part-way through this
  session, after which no build, install or extraction was attempted.

**Consequently: no DS2 entry has been seen in game since any of these changes.** Everything is verified at the level
of the converted parameters against the source data and the Nightreign paramdefs - which is what caught both
reported bugs and the difficulty-tier bug - but a parameter that reads correctly can still play wrong. Nothing in
this document should be read as "tested".

### Exact next actions, on a machine with the full environment

1. `tools\.venv\Scripts\python.exe tools\ds2\ds2_balance.py --export` (regenerates `data/ds2_balance.json` from the
   installed regulation).
2. Extract the remaining 13 models (`tools\ds2\ds2_extract.py <chr> ...`), then rebuild all 20:
   `tools\ds2\build_ds2_enemy.py <key> --install`. Read each `build_report.json` for the new sections:
   `difficulty_tier`, `statuses`, `balance`, `bullets_without_damage`, `damage_notes`, `per_variant_attack_rows`,
   `emitters`, `chained_bullet_children`, `wide_bone_indices` (a **hard gate** now - a model over 255 skinned bone
   indices will fail the build rather than ship Gundyr-style spikes).
3. `tools\build.bat` for the controller change, then the regulation cycle from the **owner's** frozen base:
   `tools\poopreign\native_encounters.py --uninstall`, `tools\convert\build_sekiro_regulation.py --install`,
   `tools\poopreign\native_encounters.py --seed 201030 --install`.
4. `tools\validate_roster.py --assets`, `BossControllerTests.exe --registry bosses`, the four CTest checks, and
   `tools\tests\test_ds2_translation.py`.
5. One agent batch in the large arena against a **moving** player (the standing-player runs are what hid the
   tracking defect): Najka, Lud & Zallen, Darklurker, Guardian Dragon, Giant Lord, Sir Alonne, Looking Glass Knight,
   both Ogres. Watch for shots turning onto the player, Najka's delayed spears landing, the Looking Glass Knight's
   combos dealing damage, and Lud & Zallen actually facing a strafing player.
6. **Two measurements that close the open assumptions**: a boss's max HP with two players in the party (settles
   whether the co-op SpEffect multiplies or replaces the tier rate, section 2.5), and one weapon's damage per hit at
   a known Nightreign level (turns section 2.5's equivalences into real hits-to-kill numbers).
7. The tracking change is DS2-opt-in, so **no DS3 re-check is required** by it. If a later pass decides DS3 wants
   it too, add `track_outside_turn_windows` to `tools/ds3/ds3_ai.py` and re-check Iudex and Champion Gundyr then.

---

# Addendum, 2026-11-02 (Claude Opus): environment restored, review fixes installed, first real runtime batch

Everything the 2026-10-30 pass listed as "impossible here" is now done on the owner's machine. This addendum
**supersedes** the "Environment and what is NOT verified" section above wherever they disagree.

## A. Environment and installed state (actually verified, this session)

| Item | State |
|---|---|
| Toolchain | VS 2026 / MSVC / Windows SDK / MASM / CMake / vcpkg installed |
| `bin/NightreignBossLab.dll` | built natively; **4/4 CTest** pass (`arena2d_plane`, `boss_controller_recovery`, `boss_registry_load`, `poopreign_engine`) |
| DS2 models | **20/20 built and installed**, **25/25 variants** have assets |
| Combined regulation | installed, **1478 rows** (1467 appends + 11 amend/allow-existing) |
| Frozen base | `backups/sekiro_roster_base/regulation.bin` sha256 `61963a1059fcd33f...`, **unchanged** by this session |
| `validate_roster.py --assets` | **0 problems for DS2**; 602 missing-asset lines are the other 7 rosters, absent on this clean checkout (not certified installed, not newly broken) |
| `BossControllerTests --registry bosses` | 601 definitions, 228 spawnable, 16 multi-phase, 14 companions |
| `tools/tests/test_ds2_translation.py` | **56 assertions, 0 failed, 0 skipped** |

## B. The four review findings, all fixed and installed

1. **Bullet source radius (real regression, now corrected).** `bullet_collision` derived a bullet's `hitRadius`
   from the *converted* attack row's hit shapes. DS2 names a dummy-`0` sentinel on bullet damage rows and no roster
   FLVER has a dummy 0, so the shape was dropped and the radius fell to the `0.3` default. `attack_row` now returns
   the chain's own `EnemyDamageParam.radius`, independent of the anchor test, and a bullet-only root is no longer
   reported as a missing dummy. A source row with genuinely no radius is reported in `defaulted_bullet_radii`
   instead of passing as source data. Swept **all 20 models**: exactly the two rows the review named were wrong.
   Verified in the *installed* `mod/regulation.bin`:
   - Giant Lord `Bullet 1896309704` -> `atkId 1830970621`, `hitRadius` **0.3 -> 1.5** (source `130970621` = 1.5)
   - Najka `Bullet 1896503013` -> `atkId 1850301220`, `hitRadius` **0.3 -> 0.2** (source `150301220` = 0.2)
2. **Freeze/rebase contamination guard.** `--rebase` only checked that pre-roster rows were *present*, which the
   combined regulation also satisfies, so a rebase would have frozen a poisoned base and broken every later build.
   `roster_rows_present()` now rejects any candidate that already contains rows a full build appends, before the
   presence checks and **not** bypassable by `--freeze-allow-missing`. 8/8 checks pass: the real combined
   regulation is rejected (1467 rows across 8 params), the real frozen base is still accepted, the refusal writes
   nothing, and the real base is byte-identical afterwards.
3. **False EzState limitation.** The build report hardcoded "EzState AI weights not read" even where real source
   bands shipped. It is now derived per table from what `ds2_ai.source_bands` actually produced; the genuine
   uniform-fallback cases keep their precise recorded reason. Across the shipped roster: **18 bosses carry real
   source bands** (Lud & Zallen and Zallen 7 each, Pursuer 3, ...) and **6 are genuine fallbacks** (both Ogres,
   Covetous Demon, Last Giant, Looking Glass Knight, Giant Lord).
4. **Portable me3 profile.** `profiles/bosslab.me3` is committed, so its absolute OneDrive paths broke every other
   checkout. Now `'..\bin\NightreignBossLab.dll'` / `'..\mod'`, resolved against the `--profile-dir` that
   `tools/launch_bosslab.bat` already passes. Proved at runtime: me3 logged
   `override=...\profiles\..\mod\regulation.bin`. `start_online = false`, `savefile = BossLab.sl2`, one native and
   one package are unchanged; the title screen reported **OFFLINE**.

## C. Harness defect found and fixed (it is why the first launches produced nothing)

`powershell -File ...` is refused by this machine's execution policy, so `tools/game_procinfo.ps1` and
`tools/game_window.ps1` failed **silently**: the guard got no process timestamps and refused to claim ownership of a
game that *was* running, and window placement / size / mute never happened. The mocked guard suite stubbed
`powershell` on PATH, so 45/45 passing never exercised it. `tools/game_guard.sh` and `tools/game_window.sh` now call
through a `ps_script` helper (per-call `-ExecutionPolicy Bypass`, `pwsh` preferred); no machine setting is changed.
Re-verified: **45/45** guard mocks and **7/7** failed-launch e2e, with a `pwsh` stub added so the mocks still
intercept, and a `sleep` stub so the e2e runs in 5 s instead of ~5 min.

`tools/hk_arena_test.sh` and `tools/poopreign_session.sh` remain at their committed state (HK stays paused); they
carry the same `powershell -File` bug and the pre-existing image-wide kill, deliberately left alone as out of scope.

`um` / the universal-modder plugin that `lab_test.sh` uses for keys, clicks and screenshots is **not installed on
this machine**, so that script's input is a no-op here. This batch was driven through `logs/lab_cmd.txt` plus a
temporary local Win32 helper kept in the task temp directory (not added to the repo).

## D. Runtime batch - what was actually observed, and what it does NOT prove

One offline session (`start_online=false`, EAC never started, separate `BossLab.sl2`, `NR0000.sl2` never read,
hashed, copied or modified), launched through `tools/launch_bosslab.bat`, ownership proved by creation stamp +
`me3-launcher.exe` ancestry (PID 9584, created 20261102092335).

**Observed (logs in `logs/bosslab.log`, screenshots `logs/rt_*.png`, `logs/ctl_*.png`, `logs/mv_*.png`):**

- Version guard OK (NR 1.3.3), all 6 POOPREIGN params verified, 601 catalog entries, overlay up.
- **Spawn + named health bar + rendered model**: Najka, Giant Lord (`c6411 / NpcParam 66411000`), Pursuer,
  Last Giant (`c6401 / NpcParam 66401000`).
- **Source-driven attack selection inside the source ranges**, e.g. Najka `65131011` at 5.0 m (range 2.9-5.0),
  `65101011` at 2.4 m (1.4-2.4), `65211010` at 0.0 m (0.0-2.0); Giant Lord `65151010` at 7.7 m (4.0-26.4) and
  `65171010` at 7.0 m (2.8-7.4); Pursuer `65201010` ten times at 19.7-27.1 m (far band 4.0-30.0).
- **Damage lands** for Najka, Giant Lord and Pursuer (`combat: player took ...` / `lab: player took ... (invincible refill)`).
- **Projectiles connect at range.** Najka's `65201010` against a *stationary* player at 15.5 m: **5 starts -> 5 hits**,
  each at a repeatable **~3.92 s** flight time (09:38:37.566->41.483, :46.749->50.667, :54.817->58.751,
  09:39:03.033->06.967, :12.217->16.134). This is the clearest confirmation that DS2 bullets now carry a real hit
  volume and deal damage.
- **They do not lead a moving player.** Same boss, same clip, player strafing in long legs (46.4 m of path):
  **10 starts at 13.6-23.3 m -> 0 hits**, including shots at 13.6/13.9/16.0 m that overlap the band which hit 5/5
  while stationary. Consistent with the known engine limit (a DLL-driven NPC has no engine target; `lockShootLimitAng`
  does nothing for it) - the aim/homing work is **not** closed by this session.

**Explicitly NOT proved:**

- **Exact damage numbers.** The test character has 220 max HP, so every DS2 boss hit saturates as
  `219 damage (220 -> 1)`. This proves a hit connected and was lethal-scale; it says nothing about per-attack damage
  fidelity. Re-measure on a high-HP character to check real values.
- **Hitbox fidelity.** Spawning, animating and connecting is not the same as source-accurate hit volumes. No hitbox
  was measured in game; the radius fix is verified at param level and by the fact that shots now land, not by
  geometry.
- **The new Giant Lord 1.5 m radius specifically.** His interval-trail child was not isolated in this batch; his
  observed damage came from `65151010` / `65171010`.
- **Last Giant melee / phase hand-off.** He only ever played `approach` - the player kept retreating and he is slow.
  No attack, no arm-tear phase transition observed.
- **Grabs, armour, per-attack damage branches, audio and VFX** - unchanged and still open. Both bosses logged
  `audio: ... engaged but has no installed verified source music; no substitution`.
- The warp arena used was enclosed ruins, and the Giant Lord visibly clips into the geometry; that is a test-arena
  placement issue, not evidence about the model.

### Correction to an earlier claim in this session

Player movement, map warps and 5x/10x expedition clock changes seen around 09:16-09:17 were **the owner playing the
session**, which they confirmed. They are not evidence of AI jank, physics instability or a crash, and an earlier
note in this session that read them that way was wrong.

### Next actions this addendum leaves open

1. Projectile **aim at a moving target** (the one reported bug not closed): NPC bullets need their own homing /
   `autoSearchNPCThinkID` search tuned, since `lockShootLimitAng` is inert for DLL-driven NPCs.
2. Re-run damage measurement on a **high-HP character** so values are not saturated at the 220 HP cap.
3. A Last Giant run in an **open** arena, close quarters, to reach his attacks and the arm-tear phase.
4. Isolate the Giant Lord interval trail (`130970620/621`) to confirm the 1.5 m radius in play.
5. Grabs, per-attack armour, DS2 audio/VFX - unchanged from the original audit's open list.

---

# Addendum E, 2026-11-02 (Claude Opus): the shared runtime dependencies no per-model gate owned

A read-only audit of the paired grabs and their ThrowParam links found three dependencies that belong to no single
model, which is why `validate_roster.py --assets` reported **0 DS2 problems** while all three were broken. All three
are now repaired, installed and checked against the real binders.

## E.1 Every wired grab's victim side was missing, and the installer could not run

`mod/regulation.bin` carried four correct, fully installed attacker-side grabs - `34640000` (Pursuer c6400 <- c3180,
defAnim 78010), `34640400` (Covetous Demon c6404 <- c5000, 78030), `34640900` (Demon of Song c6409 <- c6020, 78000),
`34641600` (Ogre c6416 <- c3000, 78020) - whose `defAnimId` is a **c0000 player clip family**. `mod/chr` held 120
files, all `c6400`-`c6420`: no `c0000.anibnd.dcx`, no `c0000.behbnd.dcx`, no `c0000_a00_hi.anibnd.dcx`,
no `backups/ds2_grabs/`. `data/ds2_grabs.json` was the committed artefact of the lost `C:\GameMashups` workspace.

`tools/ds2/build_ds2_grabs.py` could not restore it: it read a Sekiro-Ogre `native_player/skeleton.json` that does
not exist here, patched `mod/chr/c0000*` archives that do not exist here, `copy2()`d a non-existent destination into
`backups/` on a first install, counted a rebuilt model's own family as taken (so every rebuild shifted 78000-78030 to
78040-78070 and would have orphaned the four installed rows), and reserved 3 of the 5 slots each family actually
uses. Fixed, all from owned archives - the full Sekiro Ogre model is **not** needed, only the vanilla player base
plus the native rig:

| prerequisite | now |
|---|---|
| native player rig | `extracted/ds2/native_player/skeleton.json`, rebuilt with `binder-get c0000.anibnd.dcx 4000000` + `skeleton-export` (150 bones). The old `extracted/sekiro/c5020/native_player/skeleton.json` is still tried **first**, so existing workspaces keep the rig they were validated against |
| player archives | an installed `mod/chr/c0000*.dcx` always wins, so a rebuild **appends** to whatever is installed; otherwise the vanilla archives come from the owner's own Nightreign install, cached in `extracted/ds2/player_base`. `--from-vanilla` rebuilds the reviewed block once a previous run is installed (without it the tool now refuses with the colliding families named, instead of silently reallocating) |

Staging happens under `extracted/`; the game guard now blocks only `--install`. `verify()` proves the staged
archives rather than stat-ing them: 12 receiver clips present in the bank, all 20 TAE records present with +0..+2
naming their own clip and that clip present in the bank, nothing dropped (bank 1195 -> 1207 entries, TAE 1553 ->
1573 animations), 20 graph slots added and the staged behbnd byte-compared with the graph `nr-receiver-graph`
verified (3969 pre-existing slots preserved). Honest limitation recorded, not asserted away: `NrReceiverTae` names
every slot `a000_<id>.hkt` while `NrReceiverGraph` binds +3 to the native player recovery clip and +4 back to the
family's own clip, so the escape / hold TAE records name files that are not in the bank - the graph, not the TAE
name, selects the clip there.

**Installed** 2026-11-02 11:17 (`extracted/ds2/build/player-grabs-20261102-111704`). The rebuild reproduces
`data/ds2_grabs.json` exactly - same families, owner clips and source `def` entries - so the four installed rows
stayed valid and needed no param change. `tools/ds2/ds2_validate_globals.py` resolves all four against the installed
player TAE **and** animation bank.

**The seven unconverted grabs are still unconverted** - see `IMPORT_BLOCKERS.md` item 4 for the evidence gathered
(all seven source bundles and candidate owner clips exist) and for exactly what is still unreviewed.

## E.2 No DS2 critical receiver could ever play

`build_ds2_enemy.py:428` hardcoded `{"backstab": 12000, "riposte": 12100}`. Those ids are genuinely unreachable, not
merely absent from a file list: the installed `mod/chr/<dst>_div00.anibnd.dcx` carries **only** converted clips (no
donor clip survives `clone-chr` + `pack-anims`) and the installed TAE has no 12000/12100 record and **no
import-other alias at all** - every record is `from -1`. The 14/17 rows set no `defAnimId` and inherited the donor's
native 11060 / 11050 (`NrTool param-dump` of 14460000 / 17460000); `a000_011050` / `a000_011060` are in no DS2
archive, and `graph_report.json` listed 11000, 11001, 11010, 11011, 11012, 11050, 11051, 11060, 11061, 11070, 11071
under *"unmapped NR roles (no boss animation, play nothing)"* on all 20 models. Both halves were dead.

DS2 does ship the victim motions, in clip group **a79** of each character's own bundle (source entry names):

| source clip | what it is | native receiver states |
|---|---|---|
| `a79_02_0010..0050` | `CatchBackStab{Slash,Thrust,Wide,Strike,Hard}` | 11000 / 11070 (+ lethal 11001 / 11071) |
| `a79_03_0010` | `CatchParryBreakSlash` | 11010 / 11060 (+ lethal 11011 / 11061) |
| `a79_04_0010` | `CatchGuardBreakSlash` | 11050 / 11060 (+ lethal 11051 / 11061) |

`build_ds2_enemy.critical_receivers()` resolves them from the model's **own** converted clips by exact id - never
through the shared `first_clip(clips, group, ...)` group-0 fallback, which would have matched the unrelated
`a000_020010` that every model has - and requires the animation to have a record in the model's own timeact too,
because otherwise there is no native receiver protocol to retime onto it (`c3000` and `c3250` convert the clips but
their timeact does not list them; `ds2_validate_globals.py` caught exactly that after the first install round). It
maps the native states as graph roles + native states and adds them to `critical_reactions` so the controller yields
while the engine plays the receiver. `defAnimId` names the converted clip, which is correct because
`nr-graph-remap` rewrites the `ThrowDef<native>_CMSG` `m_animId` to it (`NrGraph.cs:49`) and `tae-native-states`
copies the donor's protocol events byte-for-byte onto that clip's TAE record - the same chain `tools/ds3` uses.
`sekiro_params.receiver_rows()` now **omits** a row whose receiver is None instead of advertising one the model
cannot play; Sekiro / DS3 callers pass real ids so their rows are byte-identical (regression-checked).

Installed result - 18 rows over 9 models, 11 models explicitly unsupported:

| models | receivers |
|---|---|
| c6403 c6413 c6417 c6419 c6420 | backstab `79020010` + riposte `79030010` (exact source motions) |
| c6408 | stance-break `79040010` (`CatchGuardBreakSlash`, exact) |
| c6405 | stance-break `79030010` (`CatchParryBreakSlash`) |
| c6400 | stance-break `79020010` (`CatchBackStabSlash`) - recorded as **not** the exact motion; this actor has no guard-break/parry-break victim clip, and the shared non-human logic already falls back across critical kinds |
| c6401 c6402 c6404 c6406 c6407 c6409 c6410 c6411 c6412 c6414 c6415 | **unsupported**: no usable a79 victim motion. Their rows are omitted (c6412 Darklurker is the only one that previously shipped a human receiver row, `13641200` -> 12100) and each `boss.json` states it |

## E.3 The effect pipeline reported "ok" having built nothing

`extracted/ds2/fx_dlse*` and `fx_tex*` had never been created, and `ds2_vfx.NATIVE_VFX` pointed at
`extracted/build/c5370-20261005-121429-200198/native_vfx`, which is gone (the same dead constant is in `ror2_fxr`,
`ds3_vfx` and `sekiro_vfx`). 16 of 20 models reported `vfx "ok"` with 0 jobs and every wanted effect skipped as
"not in the DS2 effect binders", and all 20 `boss.json` files claimed "DLsE billboards / lights converted".

New `tools/ds2/ds2_fx_extract.py` builds every prerequisite from the owner's own installs, idempotently (each output
directory keeps a `(name, bytes)` stamp of its sources), all under the ignored `extracted/` tree:

```
<DS2>/sfx/sfx9999.ffxbnd.dcx         -> extracted/ds2/fx_dlse          1776 definitions
<DS2>/sfx/sfx9999_Append.ffxbnd.dcx  -> extracted/ds2/fx_dlse_append    295
<DS2>/sfx/sfx9999res.ffxbnd          -> extracted/ds2/fx_tex             206 DDS (s%06d.dds)
/sfx/sfx5035|5036|5037{,_append}     -> extracted/ds2/fx_dlse_<n>     82 / 117 / 112
/sfx/sfx503Nres{,_append}            -> extracted/ds2/fx_tex_<n>        0 / 0 / 4
/sfx/sfxbnd_c7500.ffxbnd.dcx         -> extracted/ds2/native_vfx/template_binder
/sfx/sfxbnd_commoneffects.ffxbnd.dcx -> extracted/ds2/native_vfx/source_binder
```

The empty 5035/5036 resource binders are why `TEXTURE_DIRS` names only `fx_tex` and `fx_tex_5037`: that constant was
right and is unchanged. `ds2_vfx.native_binders()` tries the legacy workspace **first**, then any other build's
`native_vfx`, then this cache. `translate()` now raises when nothing was ever extracted instead of reporting an
effect as undefined - the two cases were indistinguishable. Counts are honest: `wanted` (distinct source effects),
`converted_sources` and the native effect count are reported separately (one source effect used with two durations
is two native effects - the first draft read "17 of 13 converted"), `report.json` is written even when nothing
converts, packing is skipped when `fxr_build` produced no usable effect, and the emitted links (FXR file plus the
5-digit native texture ids per effect) and the binders used are recorded. `stage_vfx` reports `"ok"` only when
there are jobs **and** the binder file exists, and the `boss.json` effects sentence is derived per model.

One further missing prerequisite, installed from the project's own documented command
(`docs/COLLABORATING.md`): `npm install --prefix extracted/tooling/fxr-runtime --ignore-scripts @cccode/fxr@32.1.0`.

**Installed: 16 binders under `mod/sfx`, 108 FXR effects, 103 textures**, every FXR with its `.ffxreslist`
(spot-checked: `f890000002.ffxreslist` -> `s46106_a.tif`, `s46111_a.tif`, matching the links report), FXR magic
`FXR\0`, texture magic `TPF\0`, and all 39 allocated native texture ids 5-digit (46100-46138). Unsupported source
nodes stay explicit: effect 1632 reports "no appearance", 5010 an unconverted tracer, c6402's effect a model
particle.

## E.4 Validation that would have caught all three

| tool | what it now proves |
|---|---|
| `tools/ds2/ds2_validate_globals.py` **(new)** | resolves every installed ThrowParam row against the real binders - grabs against the shared player TAE + bank, criticals against the victim's own TAE + clips - resolving an inherited `defAnimId` through its `copy_from` donor in the installed regulation rather than giving up; checks each installed build report recorded a real `mod/chr` stat for the shared receivers, and that a model claiming converted effects has FXR entries. Exits non-zero, writes `logs/ds2_globals.json` |
| `tools/validate_roster.py` | `ds2_shared_asset_errors()` gates the shared grab receivers and the claimed-effects-without-a-binder case (3 + 22 errors on the pre-repair state); `--game "<source_game>"` scopes a run to one roster, because `--assets` raises 602 errors here for rosters that are simply not installed on this checkout |
| `tools/ds2/ds2_build_coverage.py` | `recv` / `grab+R` / `vfx converted-of-wanted` columns, a `shared_dependency_gaps` section, and `--no-write` (regenerating the log mid-run is how it came to claim nine never-built models while all 20 were installed) |
| `tools/tests/test_ds2_runtime_dependencies.py` **(new)** | 38 checks, **0 failed, 0 skipped** - receiver omission vs frozen receivers, Sekiro/DS3 rows unchanged, a79 resolution and native-state mapping, the group-0 look-alike trap, the clip-without-a-timeact-record case, the large fallback staying inside the critical family, every installed model's resolution, effect-count honesty, effect-source reproducibility, native template resolution without the lost workspace, player rig/base recovery, families stable across a rebuild, and the ThrowParam prefix classification |

## E.5 Installed state and checks

| item | result |
|---|---|
| `mod/chr/c0000{.anibnd,.behbnd,_a00_hi.anibnd}.dcx` | installed; `backups/ds2_grabs/player-grabs-20261102-111704` (empty - nothing existed before, recorded as `backup: null`) |
| DS2 models | 20/20 rebuilt and installed (two needed a second run for a missing import, two more after E.2's timeact finding) |
| `mod/sfx` | 16 binders, 108 FXR, 103 textures |
| `mod/regulation.bin` | rebuilt from the frozen base, **1547 rows** (1455 roster rows). `backups/sekiro_roster_base/regulation.bin` still sha256 `61963a1059fcd33f...`, untouched |
| `tools/ds2/ds2_validate_globals.py` | **0 problems**; 18 critical rows + 4 grab rows resolved, 0 unreachable |
| `tools/validate_roster.py --assets --game "Dark Souls II"` | 25 entries, no errors |
| `tools/tests/test_ds2_runtime_dependencies.py` | 0 failed, 0 skipped |
| `tools/tests/test_ds2_translation.py` | 0 failed, 0 skipped |
| `logs/ds2_build_coverage.json` | regenerated after the final installs; no shared-dependency gap remains |

**Not proved by any of this:** nothing was run in game. A grab that now has a receiver animation, a critical that now
has a graph role and a protocol, and an effect binder that now exists are all *reachable* - whether the paired
alignment, the receiver timing and the effect look match DS2 needs the owner's play test. No DLL rebuild was needed
(no `src/` change). No save was read or touched.
