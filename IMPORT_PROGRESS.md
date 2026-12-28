# DARK SOULS II + III import: progress

## 2026-12-13 night (Codex ds-leftovers): final DS notes staged, no install

Resumed `.codex-tasks/ds-leftovers`; no game/reference-lab launch or writes to
`src/`, `mod/`, or `bin/`. Full source evidence, limitations and exact coordinator
commands: `docs/OWNER_NOTES_DS_STATUS.md`, `2026-12-13 night (Codex ds-leftovers)`.
Staging/evidence: `extracted/ds_leftovers_20261213/`.

Gundyr's human c6300 removes11 generated Soul_* serpent bodies; physics/PWV retain
9 human entries. Source uses RagdollParam collision-mask0, not PWV damage groups.
Hidden c6398 retains the original full physics and uses the existing55%HP successor
adapter plus owned intro1500/group1 AI. Same NPC/think66300000 preserves one HP
budget. Catalog and scaling anchor are included; no DLL edits. The old speculative
TAE500/PWV-group30 patch is discarded. Transition/collision parity needs owner testing.

Castle Pus of Man109110 is the source wyvern-foot parasite (mask23 only), so no
humanoid legs are missing. Fixed group0->1 from resident effect5404 offset1000000;
staged its missing1003007 spit chain and matching graph/request maps. Retained
the walking variant's AI, existing rows, FLVER and both deaths' opacity events.
Pontiff c6344/Gael c6310 capes use animated-ancestor binding (1,504/12,741 influences),
not simulated cloth; Gael loses local mant flex. Covetous65201010 is nine damaging
vomit globs, not suction: source403 physical, non-homing30degree scatter restored,
donor damping removed, AI range15.5m. Serialized assets/param schemas/registry and
a narrow copied-regulation append were checked offline; no live verification.

## 2026-12-13 (Codex): Man-Grub launch-frame follow-up, staged candidate; vertical cause unresolved

Delegated `ds3-launch-aim`, **no install, game/reference-lab launch, or writes to
mod/ or bin/**. The previous 900 pitch / 0.3 m stop candidate failed Claude's
19:56 stationary test; it is not a completed fix. This follow-up does not claim
to have established the exact cause of the reported upward projectile path.

**New evidence:** source 2003000 enables twist modifier 0 (TAE 700); the installed
TAE drops it. The imported graph does not reproduce the source twist/aim system.
At 2.5 s, the source and converted dummy 10 both point
(0.951846, -0.283158, -0.117523): **83.25 degrees from actor-forward**, mostly
sideways, not upward. Source/live vectors, follow/use-up flags and placement
match; the **installed cast HKX is SHA256-identical** to the source-derived NR
export. No Y/Z conversion swap or different installed clip was found. The
reference pose calculation does not reproduce source IK or measure NR's actual
release frame; this remains a source aim dependency, not proof that the dropped
twist specifically causes the vertical column.

**Working comparison:** `logs/bosslab_160902.log:7418` has Fire Witch 3000 at
5.1 m (2026-12-08 14:38:56.117), followed by 245 player damage at
14:38:58.759 (`:7422`, same fight). Its posed release dummy 50 is almost forward
(0.049 degrees), versus Man-Grub's 83.25 degrees. Sage 3000 dummy 12 is
18.68 degrees from forward; its installed release payload matches Man-Grub's
attachment 0, enabled byte, offset -1, byte 18 = 1 and Source 0. Thus attachment
0 alone is **not** an established general failure. Do not use the Nov 1 Sage
start followed by a later player death as Sage hit evidence: that session
replaced Sage with Tung/Radahn before the alleged hit.

NR's local Bullet definition describes lockShootLimitAng as a limit on facing
the lock direction; it is not target acquisition. Forward is the launch axis
(the HD2 pipeline records a gameplay A/B confirming it). `isAttackSFX` means
sticking in a victim, not choosing the launch axis. This spell has FollowType 0,
EmittePosType 0, ballisticCalcType 0, zero shoot angles and **homingBeginDist 0**;
no delayed homing or donor ballistic override was found. Behavior 263291110 has
refType 1 and the right bullet reference; donor heroPoint is zero. NR's behavior
definition has no condition or dummy field. Changing these blindly is unwarranted.

**Narrow candidate staged:**
`extracted/ds3/man_grub_launch_20261213/patch/` contains model/TAE, `audit.json`,
`investigation.json`, the 50-row inventory and a deferred `install.ps1`.
`tools/ds3/stage_man_grub_launch.py` appends private dummy **9410**, an oriented
copy of staff dummy 10 on the **same parent/attach bones and position**. It faces
actor-forward at emission and stays within 4.85 degrees through 2.5-2.6 s.
Only 2003000/judge 110 changes: dummy 10 -> 9410 and attachment 0 -> 1 (the
project's empirically successful Pinwheel recipe). The original staff point,
charge effects, all other dummies/events, death mist, mesh, materials, animations,
damage and existing homing remain intact. Attachment 1's effect here and hits
still need gameplay confirmation. This is an explicit adaptation around the
missing source aim system, not a source-exact twist implementation.

New NrTool command `flver-launch-dummy` verifies that removing the added dummy
reproduces the original serialized model, and checks binder resources on readback.
`NR_SMITHBOX_DIR` permits the isolated tool build under extracted/; normal tool
paths keep their default. The staging script checks exact installed animation
bytes, seven release poses (zero staff-tip error), full model equality except
the new dummy, all TAE event signatures except the two selected fields, headers,
and unchanged hashes for live model/TAE/division/spec/regulation/DLL.
Build: 0 warnings/errors; staging assertions and three existing Man-Grub tests
pass; installer syntax parses (not executed). No runtime targeting/hits verified.

**Inventory:** still 50 rows across c6305/c6310/c6312/c6315/c6317/c6323/c6325/
c6328/c6329/c6330/c6348/c6350. **Zero Bullet/spec rows changed**: a general axis,
attachment or field fault was not established. Only Man-Grub sorcerer's release
candidate changes. Judicator and its arrow chain remain untouched.

**Install needed (Claude only, game closed):**
`powershell -NoProfile -File extracted/ds3/man_grub_launch_20261213/patch/install.ps1`
No regulation rebuild needed for this candidate. Installer checks prerequisite
model/TAE/division hashes, verifies both staged hashes and backs up both targets
before copying. Restage after any c6329 rebuild/change with
`tools/.venv/Scripts/python.exe tools/ds3/stage_man_grub_launch.py` (isolated
NrTool with the new command must exist). Old build packages do not contain this
candidate and will overwrite it. Definitive closure requires observing actual
projectile travel/acquisition and stationary hits, not just charge FX.

## 2026-12-13 (Codex): Man-Grub spell aim candidate staged, cause not closed

Delegated task, **no install or game/reference-lab launch**. The installed
regulation really contains Bullet 1202180110 with homing 900, pitch override -1,
begin distance 0, stop distance 3, search 69990103, auto homing enabled and
no-lock range 150. FollowType/EmittePosType are 0. The search row has both
vertical/horizontal cones at 180. `isHomingTargetIsSelf` is absent from NR's
Bullet definition; the donor does not supply such a flag. There is no static
evidence that homingBeginDist or FollowType suppresses this particular spell.

Installed TAE 2003000 has **one enabled** type-2 release, judge 110, dummy 10,
2.5-2.6 s, attachment 0, offset -1, Source 0. Behavior 263291110 resolves to
Bullet/AtkParam 1202180110 (274 magic); the shot has its converted bullet/hit
effects. No missing-row or disabled-release fix was established. Attachment 0
and offset -1 also occur in the comparison casters; no speculative TAE remap.

Dummy 10 is attached to L_Weapon001 (source index 36 -> NR 38). Using the
project's attack_reach bind/pose convention at 2.5 s, source and installed models
give position (0.06328, 2.47786, -1.67641) m and normalized forward
(0.95185, -0.28316, -0.11752), up (-0.28121, -0.95906, 0.03345).
Source/live position difference is **0.00000045 m**. This estimates a mostly
sideways release, not a conversion that turned a source-forward dummy upward.
It does not simulate DS3's target-driven twist/IK or prove NR's actual launch
frame. The screenshot's sparkle column alone cannot distinguish projectile
travel from charge/release FX. Evidence: `extracted/ds3/man_grub_aim_20261213/`
(`live_tae.json`, source/live mesh dumps, `dummy_evidence.json`).

**Candidate only:** c6329 roster spec changes exactly two Bullet 1202180110
fields: homingAngleX -1 -> 900 and hormingStopRange 3 -> 0.3 m. Explicit pitch
correction plus a later release removes two possible aim limitations without
changing source launch angles, speed, life, radii, effects, damage or behavior.
`ds3_params.BULLET_AIM_OVERRIDES` reapplies this one source-id adaptation after
source copying on future builds; no general trajectory rule changed. The -1
pitch fallback is **not proven faulty**, and shortening the stop radius does
**not establish why all seven earlier shots missed**. Source lockShootLimitAng
is launch correction toward an engine target, not a substitute for acquiring
one on DLL actors (see local NR paramdef and
[parameter reference](https://soulsmodding.wikidot.com/param:bullet)). Working
X6 recipes use bullet search/auto homing/no-lock range; these were already present
here. A target-acquisition or release-position runtime issue remains possible.

**Audit repaired:** bullet_chain_audit previously returned a000_003000's melee
judge 10 before seeing the exact a002_003000 spell judge 110. Exact variants now
win, with group-zero fallback retained. The corrected spell audit has no issues,
one damaging bullet and 45.1 m static reach versus AI max 30 m.
`--launch-aim` inventories **50 imported rows / 47 unique source bullets** with
source lockShootLimitAng > 0 / homingAngle 0, in
`logs/ds3_launch_aim_audit.json` (also copied beside the evidence). These are aim
dependencies, **not 50 confirmed broken projectiles**. Other source ids:

| Model | Source Bullet ids (private destination ids are in the JSON) |
|---|---|
| c6305 Aldrich | 5150720 |
| c6310 Gael | 6200721, 6200722 |
| c6312 Sage + illusion | 1320050 (following), 1320160, 1320161 (stationary) |
| c6315 Cinder | 5280240, 5280255, 5280310, 5280535 (following) |
| c6317 Ariandel | 6010700 |
| c6323 Demon | 3060700, 3060701, 3060710 |
| c6325 Judicator | 6280315 (child), 6280320, 6280321 (child) |
| c6328 Massive Giant Slave | 3021200 |
| c6329 melee Man-Grub | 2180040 |
| c6330 Angel | 6250100/101/103, 6250110/111/113, 6250200/201/203, 6250210/211/213, 6250300/301/302/303, 6250310/311/312/313, 6250750 |
| c6348 Corvian Knight | 6070700, 6070710, 6070730, 6070740, 6070750 |
| c6350 Deacon | 5200700 |

All moving rows except melee Man-Grub 1102180040 already have some configured
homing/search. That exception is a **4-shot gravity lob**, speed 4, pitch 30,
yaw -17, lock limit only 2; it retains a deliberate source ballistic pattern,
so it was not converted into a guided fan. Homing configuration alone does not
prove acquisition or sufficient correction on the other rows.

**Offline checks:** three focused tests pass (source-id isolation and repeat
application, exact variant judge selection, missing/inert aim inventory).
Shared aim refresh preserves the candidate in memory. NrTool param-check reports
no native-row collisions. Direct param-build initially rejected an existing
duplicate search row 69990100; an isolated spec deduplicating **identical rows
only** compiles to `candidate_regulation.bin`, 24 rows verified field-by-field,
252 params re-read. Authored duplicate rows were left alone. Scope diff whitespace
checks pass. No gameplay, hit rate or actual native targeting was verified.
Watched live regulation/model/anibnd/DLL hashes stayed unchanged.

**Install needed (Claude only, game closed):**
`bash tools/ror2/reinstall_regulation.sh`. This consumes the edited roster spec;
do not install the isolated native-base candidate regulation. No DLL/model/TAE
install needed. An older c6329 staged build's spec remains unchanged: do not
reinstall that stale spec over this candidate. Confirm stationary hits at 5.3 m
and distinguish charge FX from projectile travel before calling the repair done.

## 2026-12-13 (Codex): Judicator archers release repair staged, placement unresolved

Delegated scope: converter/data only, **no install or game/reference-lab launch**.
Full source rebuild (animated FX enabled) passed at
`extracted/ds3/build/c6325-20261213-191523/`. For installation use the narrow
`archer_release_patch/` below, not the full build's installer: the owner's current
AI/ranges/cooldowns, graph, model and death mist must be retained.

**What is established:** installed clip 1003025 contains all 27 source bullet
events (judge 310), with Attachment Type 2, Enable=False, Offset=-1,
Source=0. The converter neither drops nor maps type 2 to a weapon source; NR's
separate Source byte remains 0. Source DS3 uses the same flags. NR c4350 and a
freshly extracted native c4810 use attachment type 0; both True and False Enable
values occur natively. Thus force-enabling is a staged repair candidate, based
on the earlier DS1 release fix, **not gameplay proof that False alone caused this
failure**. Type 2 / offset -1 semantics remain unverified; no speculative global
attachment remap was made.

All 27 dummy ids used by 1003025 exist in source, installed and staged models;
conversion preserves their positions. They are unanimated, fixed gallery points
under Dummy_JP_JP with AttachBoneIndex=-1, about 43-134 m from Judicator, at
Y=-1.7 to -4.2 m. This source map layout is inappropriate to assume works on a
flat arena near a player 7 m away. Other source rituals reference absent ids:
1003010 -> 105/106, 1003011 -> 162, 1003013 -> 105. Those are source omissions,
not lost conversion dummies. No invented local ghost formation was substituted.

The installed behavior 263250310 -> bullet 1106280310 and every hit/interval
descendant exist, including 313 -> hit 317 / interval 314, 317 -> hit 316 /
interval 314, and 314 -> arrow 315. Source carrier lifetimes (1 s, 2.61 s,
0.33 s), 0.18/1.1 s emission intervals, 40 m/s arrow, homing 2400 and arrow
attack 328 physical are intact. The installed sfx binder is **SHA256-identical**
to the fresh build with all 31 effects and seven animated model resources,
including ghost FX 880500012-16. A separate phantom NPC import is not required
to supply these models. Carrier expiry/hit-child execution is still a runtime
question, not an absent-row finding.

**Staged change:** `NrProjectileEvents.cs` adds opt-in `replace_existing` for
selected animation/judge pairs plus replacement/force-enable counts. Default
duplicate rejection remains. `tools/ds3/stage_judicator_archers.py` copies the
installed anibnd, replaces only the 138 archer judge-310 releases across eight
ritual clips using the existing force-enable option, and verifies the complete
event multisets/animation headers equal the installed data except Enable=True.
All death-mist events and unrelated releases stay intact. It audits dummy
coverage, arrow-chain rows and prerequisite hashes, and writes a reviewed,
single-file installer without executing it. Existing spec, AI, mod and DLL files
were not written. Evidence: `archer_release_patch/audit.json`, `before.json`,
`after.json`, `conversion.json`; full build `build_report.json` and `vfx/` reports.

Reproduce staging:
`tools/.venv/Scripts/python.exe tools/ds3/stage_judicator_archers.py extracted/ds3/build/c6325-20261213-191523`.
NrTool Release build passed; an isolated build at `tools/NrTool/bin/judicator/`
also passed with zero warnings/errors (the normal output initially waited for
another worker's NrTool process; that worker was left alone). Set `NRTOOL_PATH` to
that executable to reproduce with the isolated build.
Incremental replacement reapplied with an identical archive SHA256. Default
duplicate rejection still raises its existing error and leaves the archive
unchanged (the intentional negative test then needed its own isolated NrTool
process stopped after Windows held it on the exception). Python compilation,
PowerShell installer parsing/path resolution and scoped diff whitespace checks
pass. Installer was never executed; all watched live prerequisite hashes remain
unchanged. No runtime/CTest claim is made for this C#/asset-only task.

**Install needed (Claude only, game closed):**
`powershell -NoProfile -File extracted/ds3/build/c6325-20261213-191523/archer_release_patch/install.ps1`.
It checks the game is closed, validates staged/live prerequisite hashes, saves
the current anibnd beside the patch, and copies only c6325.anibnd.dcx.
No regulation, DLL, native-package, model, effect or definition install is needed
for this narrow candidate. If prerequisites changed, restage instead of forcing
the install. Never use the full rebuild's `--install-staged` for this patch.

**Verification / open:** trigger 1003025 and confirm `now playing 1003025`.
Inspect the source gallery direction as well as the nearby player: the first
ghost carriers should begin around release+1 s; arrow delivery is expected no
earlier than about release+3.99 s (1+2.61+0.18+0.2, before travel), continuing
after the controller's 2.667 s cancel. Look for actual ghost bodies/arrows and
combat damage; a clip log alone proves neither. There is no promised new bullet
spawn log. Nearby-arena placement and attachment/expiry semantics remain open.
Also bullet 1106280314 retains source EmittePosType=5 (target-relative placement):
DLL-driven actors lack an engine target, so that placement may need a native
target bridge in `src/` or a separately reviewed data adaptation. No src edits
were authorized. Runtime success is **not verified** and this task is partial.

## 2026-12-13 owner test (Codex): DS2 transition tables repaired, no install

Scoped to Pursuer, Demon of Song, Najka and Mytha. No game/reference lab launched;
no `mod/`, `bin/`, regulation or other boss definitions written. These are registry
JSON changes, requiring a coordinated definitions reload, **no asset/DLL install**.
The original four AI/animation files and offline evidence are under
`extracted/ds2/transitions_20261213/`. Existing range fitting, turn schedules,
dash stops, magic aiming, weights (except Mytha's erroneous forward tail sweep),
reactions and other hand tuning were preserved, with snapshot comparisons.

**Confirmed common cause:** EnemyComboBehaviorParam's stage order was imported,
but no stage had `cancel_at`. Every stage played its complete return-to-idle tail
before jumping into the next stage's windup. Model-space bone-position comparisons
reproduce large discontinuities without running either game. `ds2_ai.fit_transitions`
now fits the next stage's opening pose *after every source hit/shot window*, using
the worst outgoing branch when a stage has several continuations. It also examines
middle stages stored in the controller's queue, not just attack heads. Only a
greater-than-50% reduction in mean bone displacement is accepted. Explicitly
authored cancel times are retained. This is a measured approximation, **not a
decoded Morpheme transition window or a claim of source-exact timing**.

| Boss | Data cause / change | Remaining limits |
|---|---|---|
| Pursuer | Four handoffs: 65101010 at 1.5 s; 65101020 at 2.466667 s; 65111010 at 1.333333 s; 65111020 at 1.2 s. Worst-branch mean bone jumps fall from 0.66-0.95 m to 0.12-0.23 m. Strafe finishes its 2 s cycle. | Existing melee bands already use measured reach and an inner 60% maximum; no arbitrary further shrink. The controller still permits follow-ups below minimum and up to 1 m past maximum. |
| Demon of Song | Six handoffs, reducing mean bone jumps from 0.92-2.49 m to 0.33-1.23 m. Its side crawl is 2.65 s in the exported animation, previously interrupted at 1.2 s; now finishes a cycle. | 37001/47001 are the actual source walk/jog, with 8 m/15 m root travel per cycle, not attack aliases or missing-motion clips. Offline renders show a large real pose difference between closed idle and extended-limb locomotion; source blending/entry-exit behavior is missing. 65081010 had no sufficiently better post-hit junction and retains its tail. |
| Najka | 65101010 hands off at 1.066667 s instead of 2.666667 s; mean jump 0.64 -> 0.21 m. Side walk finishes its 1.5 s cycle. | Two other stage junctions did not meet the improvement gate; left unchanged. Walk/jog root travel is present (2 m/4 m). |
| Mytha | Four handoffs, mean jumps 1.29-1.66 -> 0.27-0.28 m. Strafe finishes its 1.666667 s cycle. Removed 65161010 (90010) from forward weights: source action 16 is a rear tail sweep, not a forward melee attack. | Source ai501000 machine 2147483642 state 2 routes to states 11/13 only at target angle >=110 degrees; those reach state 19 -> action 16. Converted hitboxes reach only 0-0.1 m forward but 0-5.3 m rearward. Definition retained, rear counter not yet restored. 65121020 has no hit against the measured standing capsule in either direction. Magic appearance remains unverified and unchanged. |

All four tables now have `recover_time: [0, 0]`: terminal clips retain their full
recovery, so the additional random 0-150 ms hold is unnecessary. Dash clips still
hand off by `dash_to`; no dash travel or attack/hit/effect data was shortened.
`animations.json` and clip exports needed no edits. Selected walk/strafe loops
already close and have root motion; idle/turn aliases are a separate issue.

**Source comparison / unresolved semantics:** dumped all four lower EzState
scripts, checked EnemyComboBehaviorParam routes and the raw `_pl` TAE, and posed
the exported NSA clips. TAE 120200 often spans the *entire* clip (including dashes
and terminal stages), so treating its end as a generic cancel time is unsupported.
The Smithbox template leaves it and 110600 unnamed. NSA does not provide the
Morpheme network's blend-in/out settings. Demon of Song's upper ai602010 still
fails the existing Soulstruct UTF-16 name parser; its lower ai602000 loads and its
distance/choice bands resolve. Duplicate NSA ids exist in Demon/Mytha, but the
selected weapon walk/jog clips are unique; no speculative duplicate-selection or
extractor/model change was made.

**DLL / shared builder follow-up (read only here):**

- `src/lab/boss_ai.cpp`, `BossController::Tick`: normal `Phase::Turn` plays the
  configured idle alias and cannot finish before half its duration, even after
  facing settles. Mytha's 6 s idle therefore imposes at least 3 s of fake turning.
  Add a facing-driven completion policy for aliased turns, or proper directional
  source turn/mirror support. `turning: "clip"` is not a safe substitute: it also
  changes movement, yaw-curve, recovery and loop handling and needs valid yaw data.
- Same function, approach completion and attack selection: finishing approach can
  interrupt a crawl mid-stride; no walk-entry/stop or source blend policy is read
  by `LoadAi`. Add movement handoff/stop support independent of MHW clip turning,
  especially for Demon of Song. `game::RequestAnimation` only writes a request id;
  there is no per-transition blend-in/out field in the current AI schema.
- Same function, queued-combo/`attack.combo` range checks: enforce next-stage min
  and max using the same spacing policy as normal selection, instead of checking
  only `distance <= next.max + 1`. This affects Pursuer/Mytha misses. Also apply
  pose-fit cancels only when a continuation is actually accepted, retaining the
  authored tail when a combo aborts; current `cancel_at` ends the stage either way.
- Same function, rear selection: rear dispatch uses a fixed >120-degree gate and
  normal TAE turn schedules can still rotate a rear-only attack toward the player.
  Support explicit rear-facing strikes/angle gates. Shared
  `tools/ds3/build_ds3_enemy.py::rear_turn_filter` also rejects non-turning rear
  strikes, so Mytha cannot be faithfully restored with the current generator path.
  Her rear counter is withheld rather than firing it into empty space ahead.
- Mytha's magic visuals/parameters and 65121020 receiver geometry need separate
  investigation; no regulation/effect/geometry edits were authorized in this task.

**Offline checks:** `validate_roster.py --assets` passes (684 unique entries).
Requested `BossControllerTests.exe --registry bosses` loads 1,125 definitions but
fails on three out-of-scope Friede tables: existing executable reports unknown
AI attack effect `speffect`, then companion/controller errors. A copied DS2-only
registry passes (25 definitions, 21 spawnable, 2 multi-phase, 5 companions).
`test_ds2_translation.py`: 0 failed / 0 skipped. `check_transitions.py` verifies
all 15 cuts are after the final hit/shot, improve the measured pose jump, preserve
existing hand tuning, reproduce through `ds2_ai.build`, and survive reapplication
unchanged. Nothing here verifies combat or rendered transitions in Nightreign.

## 2026-12-08 owner test (Codex): DS2 model repair staged

Model side task only; nothing installed and no game/reference lab launched. The
owner's "broken model(s)" reports share a confirmed rig omission: the exporter
kept Morpheme animation channels but omitted vertex-weighted FLVER procedural
helpers (mostly arm/leg twist bones) from the Havok skeleton. Those vertices had
no animation pose. The shared `SkinCheck` hid this error by substituting identity
skinning for absent bones, so the old bind-pose gate passed. An offline source-NSA
pose reproduces Burnt Ivory King's stretched limbs; the actual repaired staged
model removes that distortion at the same frame.

All 20 installed DS2 packages audited: zero missing material, shader or texture
references. All reported broken models have missing weighted bones; seven of the
eight unreported packages have none. Pursuer is the exception (four helpers,
940/10,208 affected vertices), and is repaired too. Installed and previous staged
builds have matching material/layout/mesh descriptions; death-mist dummies account
for their differing binder hashes. This is not the ER shared-material overwrite:
**no material merge, texture replacement, shader repair or regulation rebuild is needed.**

| Model / shared variants | Destination | Helpers restored | Affected vertices |
|---|---|---:|---:|
| Pursuer (additional finding) | c6400 | 4 | 940 |
| Last Giant | c6401 | 8 | 2,430 |
| Ruin Sentinels (all three) | c6402 | 8 | 2,949 |
| Lost Sinner | c6403 | 8 | 1,579 |
| Rotten | c6407 | 4 | 1,133 |
| Looking Glass Knight | c6408 | 6 | 4,304 |
| Giant Lord | c6411 | 8 | 1,649 |
| Sir Alonne | c6413 | 7 | 1,460 |
| Burnt Ivory King | c6415 | 8 | 2,843 |
| Ogre / Ogre (Forest) | c6416 | 8 | 1,148 |
| Charred Loyce Knight | c6417 | 6 | 2,744 |
| Looking Glass Phantom UGS | c6419 | 6 | 1,592 |
| Looking Glass Phantom Halberd | c6420 | 10 | 3,309 |

`ds2_extract.py` and `build_ds2_enemy.py` append each weighted helper and required
ancestor using the source FLVER local bind, preserving every authored NSA track
index. A new build gate rejects weighted indices outside the animation rig.
`stage_owner_models.py` incrementally rebuilds current installed binders under
`extracted/ds2/owner_test_20261208/models/`, retaining existing death mist, TAE,
animation division binders, effects and graph slots. Physics receives the same
appended animation bones, unmapped-bone entries and expanded hkxpwv bone table;
existing body shapes and mappings remain. The normal native relative-array/type
repair is applied after HKLib serialization. Child Python builds now use the
existing workspace-log wrapper instead of failing on AppData log permissions.

Evidence: `model_audit.json`, `models/manifest.json`, each model's
`contents_check.json`, `model_report.json`, `skin_check.json`, `physics_fix.log`
under that staging directory; pose comparison
`c6900/pose_7001_15.png` versus `c6900/pose_7001_15_staged.png`.
ModelStage builds without warnings; seven helper regressions pass; DS2 translation
checks report zero failures/skips. All 13 incremental packages pass weighted-index
coverage, original reference-pose prefix, binder-payload preservation, geometry /
topology / weighted-bone identity and live/staged SHA256 checks. Worst reference
skin error is 0.0002892 m. The install helper's read-only check reports 13 packages
and 26 changed binders; shared material SHA256 is unchanged.
The broader runtime-dependency suite has one
unrelated existing cache failure: the newest `build/player-grabs-*/grabs.json`
lacks `verified.slots` / graph fields. No player-grab assets or reports changed.
A full source-model Burnt Ivory King build also stages successfully at
`extracted/ds2/build/c6415-20261208-155537/` (the existing alternate-donor rig
fallback succeeds). Use the incremental packages for installation to preserve
the current death mist and owner-tested combat setup.

Claude installation, with Nightreign closed:
`tools/.venv/Scripts/python.exe tools/ds2/install_owner_models.py --install`.
Without `--install`, this command only verifies hashes and prints the planned
package/file count; it refuses changed live/staged files and backs up changed
binders under `extracted/ds2/owner_test_20261208/install_backup/` before copying.
No DLL build is needed. Gameplay remains unverified; helper inheritance is
restored, while DS2's procedural twist/cloth solvers remain unported.

## 2026-11-02: DS2 shared runtime dependencies (grab receivers, critical receivers, effects) installed

Three dependencies that belong to no single model, so every per-model gate passed while all three were broken.
Full detail, evidence and limits: [docs/DS2_FIDELITY_AUDIT_20261030.md](docs/DS2_FIDELITY_AUDIT_20261030.md)
addendum E.

- **Paired grabs had no victim side.** The four installed attacker rows (`34640000` / `34640400` / `34640900` /
  `34641600`) name c0000 clip families 78010 / 78030 / 78000 / 78020, and `mod/chr` had no `c0000*` archive at all;
  `tools/ds2/build_ds2_grabs.py` could not restore them either (it read a Sekiro-workspace rig and patched archives
  that do not exist on a clean checkout, and a rebuild would have shifted the families). The prerequisites are now
  rebuilt from the owner's own Nightreign archive (`extracted/ds2/native_player/skeleton.json`,
  `extracted/ds2/player_base`), the staged archives are *verified* (clips in the bank, TAE records, graph slots,
  nothing dropped) and **installed**; the rebuild reproduces `data/ds2_grabs.json` exactly, so the installed rows
  stayed valid. The seven unconverted grabs are still unconverted - `IMPORT_BLOCKERS.md` item 4 records what was
  checked and what is not reviewed.
- **No critical receiver could play.** `defAnimId` was hardcoded to 12000 / 12100 (in no DS2 TAE, with no
  import-other alias) or inherited 11050 / 11060 (also absent, roles unmapped on all 20 models). Receivers are now
  resolved against each character's own DS2 group-a79 victim motions (`CatchBackStab*`, `CatchParryBreakSlash`,
  `CatchGuardBreakSlash`), which must have both a converted clip and a record in the model's own timeact; the native
  receiver states are mapped as graph roles + native states. 18 rows over 9 models; 11 models are **explicitly
  unsupported** and get no row rather than a frozen receiver.
- **The effect pipeline reported "ok" having built nothing.** `extracted/ds2/fx_dlse*` / `fx_tex*` had never been
  extracted and the native FFX template path pointed at a deleted build directory. New
  `tools/ds2/ds2_fx_extract.py` builds all of it from the owner's installs (2382 definitions, 210 textures) and the
  template is resolved without that directory. **16 binders, 108 FXR, 103 textures installed** under `mod/sfx`;
  counts and the `boss.json` effects sentence are now derived per model instead of asserted.

Installed: 20/20 models rebuilt, `mod/regulation.bin` rebuilt from the frozen base (1547 rows; the base is
byte-identical). Checks: `tools/ds2/ds2_validate_globals.py` **0 problems**,
`tools/validate_roster.py --assets --game "Dark Souls II"` clean, `test_ds2_runtime_dependencies.py` and
`test_ds2_translation.py` 0 failed / 0 skipped, `logs/ds2_build_coverage.json` regenerated after the installs.
Nothing was run in game: these mechanics are now *reachable*, not play-tested.

## 2026-11-02: DS2 Nightreign-style boss health bars

Owner request: make the DS2 boss bars look like Nightreign's. The lab was drawing its plain ImGui developer meter
(fixed 10 px height, default menu font, HP totals) instead of native artwork. A second defect placed that meter in
the top-left part of the render target when the test window was resized without resizing the swap chain.

DS2 lab fights now have a dedicated presentation using Nightreign's own `01_000_fe.gfx` geometry: a 1000 x 11 bar at
(461,855) on a 1920 x 1080 canvas, native red/yellow/background textures and a fixed-width moving endpoint highlight.
The original `MenuFont_01` (Agmena W1G For Bandai Regular) is rebuilt from its 910 DefineFont3 vector glyphs; labels
use the original 24 px em size and #cccccc color. Recent damage has a yellow trail and a temporary damage number;
healing/reset clear that state, death fades the bar. HP totals live in the F1 panel. Existing shared encounter HP
is retained. Expedition EMEVD bars continue to be native engine registrations. The overlay now uses the actual
back-buffer dimensions, with mouse coordinates mapped from the client window into that surface.

Rebuild artwork/font from the owner's Nightreign install with
`tools/.venv/Scripts/python.exe tools/lab/build_boss_hud.py --install` (requires `fonttools` from
`tools/requirements.txt`), then build the DLL with `tools/build.bat`, **with the game closed**. Source assets and
all generated font/texture files stay in ignored `extracted/` and `mod/`; no game assets are committed.

Verification: actual `boss_hud.cpp` ImGui draw data rendered offline with native textures/font at 1920 x 1080,
1280 x 720 and 2560 x 720; full HP, recent hit, drained trail, heal, death fade, group label and 1% HP cap clipping
checked visually. The Pursuer label measures 115 px at native size. Font parser/roundtrip checks: 3/3 passing.
Previews: `extracted/nightreign/hud_preview/contact.png` and `full.png`.
**Installed after the other test session closed:** `tools/build.bat` succeeded; CTest 4/4 and font checks 3/3 pass.
All five installed HUD assets match their staging manifest, and `bin/NightreignBossLab.dll` matches the built DLL
(SHA256 `7a009f2771f590b23f2ec421b2a2a7cf58e40a4e1f3bf46916ac04e35e0ab613`). No game was launched for this change;
visual verification is offline, and the owner's next launch provides the in-game check.

## 2026-10-30 late: DS2 repair pass 2 (not built, not installed, not play-tested)

Full report: **[docs/DS2_FIDELITY_AUDIT_20261030.md](docs/DS2_FIDELITY_AUDIT_20261030.md)** (rewritten; its first
balance section was wrong and is replaced). Headline, and it affects DS3 too: **every import inherits the donor
Troll's difficulty tier 7740**, so every imported boss has been running at x1.58 HP / x1.5 attack with only
+10 % / +20 % co-op HP, where a native night boss gets x1.83 / x1.75 and **x2 / x3 in co-op**. That is the
unexplained "~x1.58 spawn scaling". DS2 now writes the correct tier; DS3 is deliberately left for its own pass.
Also: real status build-up through native SpEffects, **source-derived EzState attack weights** (action id 50+k is
EnemyComboBehaviorParam combo k - the old reading as "step actions" was the blocker), emitter dummies that exist,
dropped phantom root hitboxes, no invented reach bands, projectile ranges no longer crushed to melee contact,
Lud & Zallen 40 -> 135 deg/s turn, dash travel bounded by `fAttackTimeOut`, a bone-budget build gate, stale phase
files removed. An independent read-only review contributed 5 further fixes. 42 regression assertions pass.
**Nothing was built or installed** (no MSVC, no frozen base, and the owner launched the game mid-session); 7 of 20
models were extracted, so the other 13 are audited at parameter level only.

## 2026-10-30 evening: DS2 fidelity audit + repair (not built, not installed, not play-tested)

Full report: **[docs/DS2_FIDELITY_AUDIT_20261030.md](docs/DS2_FIDELITY_AUDIT_20261030.md)** (root causes, per-boss
coverage matrix, balance tables, what is NOT verified). Headline: the owner's two symptoms are explained and fixed in
the converter - `Bullet.dist = 0` made `nolockTargetDist = -1` resolve to "no target" so no DS2 shot ever aimed, and
DS2's timed child bullets (`isChildeLife` / `isChildeContinue`) were converted as hit children so the damaging half
of many magic attacks never spawned. 15 further confirmed defects fixed (zero-damage chain heads on the Looking
Glass Knight's combos, `atkDark` dropped by the shared row builder, status damage faked as physical, combo-stage
shots dropped, repeat volleys lost, the two Ogres sharing one damage rate, merged windows deleting elemental damage,
180 deg shots straightened, projectile reach crushed to melee contact, the Last Giant's phase-2 walk not looping, ...).
Balance is now measured: `tools/ds2/ds2_balance.py` reads Nightreign's own NpcParam bands and writes
`data/ds2_balance.json` (encounter HP budgets, poise off DS2's 21978 "cannot be stunned" sentinel). 18 regression
assertions pass against the owner's own DS2 params. **This pass built nothing**: the machine had no MSVC, no `mod/`
and no frozen regulation base, so the DLL change is uncompiled and no entry has been seen in game.

## 2026-10-30 Claude pass (DS2 effects / shots / music, DS3 + DS2 aim and close-range attacks)

Started from an agent smoke test of the 2026-10-28 Codex batch (muted, large arena, 43 entries, standing player):
DS3 melee bosses landed hits (Gael 16, Cinder 12, Watchers 20, Friede 8, Pontiff 8); zero hits for the Angel, crossbow
knight, Elder Ghru, Lorian (phase 2), Massive Giant Slave, Monstrosity of Sin and for every DS2 projectile attack
(Pursuer, Covetous Demon, Mytha, Najka, Rotten, Darklurker, Guardian Dragon). No DS2 boss had music.

| Change | Where | Why (evidence) |
|---|---|---|
| DS2 visual effects converted: DLsE effect trees (templates 2101 / 2032 / 2023, billboards 15001 / 70 / 15000 / 71 / 59, point lights 11001, emitters 28-32 / 45, acceleration 55 / 84 / 105, transform 35) -> effect IR -> native FXR (tools/fx/fxr_build.mjs); TAE _sfx 2104 events -> TAE 96 (fx-events); bullet flight / impact effects | `NrTool ffx-dlse`, `tools/ds2/dlse.py`, `tools/ds2/ds2_vfx.py`, build_ds2_enemy `stage_vfx` | owner: "no magic", no DS2 effects at all. Field layouts measured over all 1776 DS2 effects + the DS1 FFX reference sheets; DS3 kept DS2's low action numbers (35, 55, 84, 105, 75). Ids 890000000 + 1000 x (dst - 6400); textures 46100-49999 (data/ds2_fx_textures.json) |
| DS2 effect sounds: FFX 75 actions -> FMOD s<id:09d> events, cued at the effect's TAE event / the shot's release | ds2_audio.py | Demon of Song 54 cues, Pursuer 12, Last Giant 49 |
| DS2 boss music (16 bosses): MSB2 type-1 sound regions named per boss -> FMOD m<id> -> stream of frpg2_sm<area>.fsb | `NrTool ds2-msb-sounds`, extracted/ds2/identify/sound_regions.json, roster `music`, build_music.py 'ds2' | log: "engaged but has no installed verified source music" for every DS2 boss |
| DS2 bullets: hit sphere = the damage row's radius on Bullet.hitRadius, shapes removed from bullet-only attack rows | ds2_params.bullet_collision | the shapes sat on the shooter's dummies (201 / 907): no DS2 shot could hit |
| DS2 bullet angles: shootAngle = pitch, shootAngleXZ = yaw of the first bullet, centred for Nightreign fans | ds2_params.bullet_row | Covetous Demon lobs (+30 / +32 / +34 with gravity), Pursuer orbs -65 / 0 / +65 |
| Aim of every DS2 / DS3 shot: strong early homing (900 deg/s until 3 m, 40 m/s+ 2400 until 0.3 m, fans pitch-only) | build_ds3_enemy.aim_bullets, tools/ds3/refresh_bullet_aim.py | RoR2's measured rule (0 -> 5-29 hits); 360 deg/s cannot turn the Angel's 65 m/s bolt |
| Close-range attacks: reach also measured with the attacker stopped against the target ('close'); `close_ok` attacks start nearer than their lunge minimum instead of a back-step | attack_reach.py, fit_reach, boss_ai (closeOk), tools/ds3/refresh_close_reach.py | Pontiff stepped back twice (2.4 s) before most attacks (owner: "bosses need to be more aggressive") |
| DS2 shots no longer shut out approach + melee (attack `ranged`) | ds2_ai.py, boss_ai | Covetous Demon / Mytha only ever shot from 8 m |
| Najka capsule on a missing dummy (0) skipped | ds2_params.attack_row | flver-dummies refused the build |
| DS2 one-shot effect events (TAE 2100) | build_ds2_enemy.stage_vfx | Looking Glass Knight's shield effects |

Installed 2026-10-30 ~11:00: all 21 DS2 models rebuilt and installed, DS3 tables (close_ok) and specs (bullet aim)
patched in place (no model rebuild), DLL rebuilt, regulation cycle (11671 roster rows; native seed 201030 restored),
music (16 DS2 themes decoded and installed). `validate_roster.py --assets` 601 entries OK, `BossControllerTests
--registry bosses` 601 definitions, CTest 4/4. In-game results: IMPORT_TEST_RESULTS.md "2026-10-30".


## 2026-10-28 Codex repair batch installed

Installed 70 model packages covering 100 DS2/DS3 registry entries, plus the paired-player animation archives and rebuilt DLL. Exact package versions: `logs/codex_installed_repairs_20261028.json`. The combined regulation was rebuilt from the frozen base with 11,600 roster rows. Native encounter seed 201030 was restored afterwards (242 maps, 8,970 encounters, 11,137 native members); installation evidence: `logs/codex_native_reinstall.log` and `data/poopreign/native_manifest.json`.

Implemented repairs include source cooldown weights and movement recovery; Corvian's held transformation; DS3 interval projectile descendants and dark damage; no-lock projectile targeting; DS2 direct attack/projectile events, overlapping hit windows, normal maps and common-bank sound lookup; enemy team assignment; paired grabs; Last Giant's arm draw-mask transition; Looking Glass Knight's ritual summon; separate Watchers fire-phase model; Ravenous Crystal Lizard replacement; Pontiff source attack-leader cues; linked Lorian defeat handling; Gundyr reflectance and Cinder chest emissive adjustments. Judicator's animated effect models now convert in its installed package.

Validation: all four CTest checks passed; final registry load passed (601 definitions, 228 spawnable); roster asset validation passed (601 entries); projectile-chain regression tests passed. DLL build and installed DLL hashes match. **This batch has not been gameplay-verified.** Original source assets remain under ignored `extracted/`.

Still open: DS3 cloth solver conversion (Sage cloak/Gael cape), Ariandel bowl collision, full DS2 source visual effects and EzState decision weights/dragon flight, source-exact Twin Princes attachment/revival and Pontiff synchronization, and gameplay confirmation of grabs, targeting, melee reach and materials. Do not mark the owner's entire checklist complete. The older dated tables below describe earlier builds.

Started 2026-10-26 (Claude). Owner's request: every listed DS3 / DS2 boss and enemy as a faithful Nightreign
encounter, DS3 bosses first. Continuation: [CLAUDE_HANDOFF.md](CLAUDE_HANDOFF.md). Blockers: [IMPORT_BLOCKERS.md](IMPORT_BLOCKERS.md).
Test evidence: [IMPORT_TEST_RESULTS.md](IMPORT_TEST_RESULTS.md). Tools: `tools/ds3/` (DS3), DS2 not started.

Status words: Not started / Assets located / Assets converted / Integrated / AI functional / Effects functional /
Audio functional / Runtime tested / Complete / Blocked. "Runtime tested" = an agent spawn test in Boss Lab, not the
owner's play test. Nothing is "Complete" until the owner has played it. "Installed" = built through every offline gate
(texture, pose, dummy, parameter range checks) and copied into `mod/`; it says nothing about how it plays.

## Pipeline status (shared, DS3)

| Stage | State |
|---|---|
| Source access (BDT archives, regulation, loose FMOD banks) | done: `ds3_source.py` (mirror under `extracted/ds3/game`) |
| Identity (map placement -> NpcParam -> think -> goal, names) | done: `extracted/ds3/identify/all.json`, `summary.txt`, Smithbox row names |
| Model (FLVER2 0x20014, textures, MTD) | done (`bb-model`): world-preserving rig, bone budget for >256-bone rigs, skin / dummy gates vs the source model, physics-bone reassignment (floating armour), textures from other characters' binders added automatically, DS3 `systex` (hole materials), case-insensitive names, dangling secondary maps dropped |
| Animations (hk2014) | done: unbound tracks pruned, reference-pose tracks for untracked bones, TAE motion aliases |
| TAE events | done for reviewed types; **opacity 193 converted (2026-10-26)**: Sage teleports, Friede's invisibility; grabs (304) pending |
| AI | done: `ds3_goal_eval.py` evaluates every Activate / act path per variant + phase; context includes the NpcParam's resident SpEffects (minus reviewed `exclude_effects`); same-file multi-goal switches, upvalue closures, region-dispatch helpers (`*_NormalBattle`) resolved; **source cooldowns (`SetCoolTime`) now enforced by the controller** |
| Attack range | `attack_reach.py` measures where each clip's hitboxes connect on the converted model (turn-around attacks against a target behind) and `fit_reach` sets the controller's min / max |
| Controller features added for DS3 | phase summons, weapon **styles** (Soul of Cinder), random-direction **teleport** effect (Crystal Sage), attack follow-up clips (Sage reappears), per-attack cooldowns |
| Params | done: DS3 rows via the Sekiro builder, area scaling on HP and damage, private variation / attack ids per variant |
| Effects | FXR effects (`ds3_vfx.py`); **static effect models now converted (NrTool `fx-model`, ids 52100-53999)**; resident body / weapon effects (NpcParam SpEffects + roster `resident_speffects` from the map scripts) as per-clip TAE effects; animated effect models (anibnd) still skipped |
| Sounds | done: FMOD 4.44 RIFF parser `tools/audio/fev44.py` (out-of-range definition references reported, not fatal) |
| Music | done: MSB BGM sound regions -> `fdp_sm*.fev` events -> streams (`build_music.py` source `ds3`) |
| Encounters | registry entries only; no workbook ratings for DS2/DS3 (owner input needed, see blockers) |

## DS3 bosses (priority 1)

| # | Boss | Source | Dst | Status / mechanics |
|---|---|---|---|---|
| 1 | Iudex Gundyr (+ Pus of Man phase) | c5110 511000 | c6300 | Installed; phase 2 group a001; Pus of Man goo = effect models (now converted) |
| 2 | Champion Gundyr | c5110 511100 | c6300 | Installed; phase 2 at 65 %; floating shoulder pads / belt fixed (physics bones reassigned); grab (TAE 304) pending |
| 3 | Vordt | c2240 224000 | c6301 | Installed; enrage at 60 %; **resident frost (body mist 622400 @ 200, mace frost 622402 @ 10)**; reach fitted (he ran on top of the player) |
| 4 | Curse-Rotted Greatwood | c5180 518000 | - | **Blocked**: weak-point part system + floor collapse (see blockers) |
| 5 | Crystal Sage | c1320 132000 (+ illusions 132010) | c6312 | Built 2026-10-26: teleports 3010 / 3011 / 3012 fade out (TAE 193), warp to a random spot 11 m round the target, fade back in with 20003; split at 60 % (3011, group a001); 3012 brings 3 one-hit illusions back; music 330000002 -> 3 |
| 6 | Abyss Watchers | c3040 304000 (+304001, 304002) | c6311 | Installed: adds at 80 % / 60 %, fire phase = successor (think 304010); infighting not reproduced |
| 7 | Pontiff Sulyvahn | c5140 514000 (+ phantom 514010) | c6307 | Installed; **burning / dark swords (map event 13705886: 10640 / 10641)**; phase 2 at 60 % now summons his phantom (own goal 514010) |
| 8 | Aldrich | c5150 515000 | c6305 | Installed; ranged acts now selectable from their Activate distance window (up to 30 m), aim until release |
| 9 | Yhorm | c5260 526000 | c6306 | Installed; heat-up at 40 %; Storm Ruler substitute = hp_scale 0.5; reach fitted (turn-around slams measured against a target behind) |
| 10 | Dragonslayer Armour | c3160 316000 | c6304 | Installed; phase 2 at 70 %; Pilgrim Butterflies not imported (entities 3010801/2 not in the placement survey) |
| 11 | Twin Princes | c5250 525000 -> 525001 + c5251 525100 | c6313 / c6314 | Built 2026-10-26: Lorian -> (death) Lorian heat-up with Lothric as companion; music 340000004 -> 5. **Not reproduced**: Lothric riding on Lorian's back, the revive loop |
| 12 | Soul of Cinder | c5280 528000 | c6315 | Built 2026-10-26: 4 weapon styles (LargeSword a000 root / PiercingSword a001 / CurvedBlade a002 / Magician a004) switched by the source style-change acts 20001-20004; Gwyn phase (a005, 5408) at 5 % with 20005, full HP; music 410000000 -> 1 |
| 13 | Sister Friede / Ariandel / Blackflame | c6020 602000 / 602001, c6010 601001 | c6316 / c6317 | Built 2026-10-26: Friede (invisibility via TAE 193) -> Ariandel with Friede as companion -> Blackflame Friede (5404); music 450000001 -> 2. Shared HP of phase 2 (ReferDamageToEntity) not reproduced |
| 14 | Oceiros | c2090 209000 | c6302 | Installed; HU at 70 %; music 300100005 / 6 |
| 15 | Darkeater Midir | c6211 621100 | c6308 | Installed; darkness phase at 50 % |
| 16 | Slave Knight Gael | c6201 620100 -> c6200 620000 | c6309 / c6310 | Installed: 3 phases; cloak effects use effect models (now converted) |
| 17 | Old Demon King | c3050 305000 | c6303 | Installed; **flame body set from the map script (10507 / 10508 / 12250-12254 / 12611 / 12618)**; weakened state at 15 % not reproduced |

## DS3 enemies (priorities 3-4)

Roster `data/ds3_roster.json`, dst c6318-c6348 (one model per source character, variants share it). Variant identities
from map placements + Smithbox names (`extracted/ds3/identify`).

| Enemy | Source | Variants |
|---|---|---|
| Deep Accursed | c3110 | 311000 |
| Sulyvahn's Beast | c2250 | 225000 (AI from `Thindarosu_NormalBattle`: the m37 Activate only dispatches by bridge region) |
| Boreal Outrider Knight | c1310 | 131000 |
| Carthus Sand Worm | c2200 | 220000 (stationary: no walk / turn clips) |
| Pus of Man | c1090 | 109000 High Wall, 109110 Lothric Castle (goal 109010); textures from c1109 |
| Demon | c3060 | 306000 |
| Ringed Knight | c6260 | sword + shield 626000, spear + greatshield 626010, paired greatswords 626020 |
| Judicator | c6280 | 628000 |
| Crystal Lizard | c2150 | 215000 |
| Giant Slave | c3020 / c3021 | Giant Slave 302000 (Irithyll); Massive Giant Slave 302100 (Default branch of its same-file switch) |
| Man-Grub | c2180 | melee 218000, sorcerer 218010 |
| Angel + Pilgrim | c6250 / c6240 | angel 625000 (airborne group a001); pilgrim 624000 with the angel as companion |
| Winged Knight | c1290 | halberd 129000, twinaxes 129510 |
| Mimic | c2120 | 212000 (fight state without the chest-disguise SpEffect 5405) |
| Worker Hollow (= Hollow Slave) | c1200 | axe 120000, pick 120010, flamberge 120020 |
| Cathedral Evangelist | c1230 | 123000 |
| Corvian / Corvian Storyteller | c2210 | 221000 / 221020 |
| Lycanthrope / Lycanthrope Hunter | c1360 / c1370 | 136000 / 137000 |
| Cathedral Knight | c1190 | mace 119000, greatsword 119010, crossbow 119020 |
| Ghru (six) | c1210 + c3120 | spear 121000, curved sword 121010, dagger + talisman 121020, mad horned 121030, mad bearded 121040, Elder Ghru 312000 |
| Darkwraith | c3170 | 317000 |
| Skeleton Wheel | c1470 | 147000 |
| Pontiff Knight | c2030 | curved sword 203001, scythe 203010 |
| Fire Witch | c5240 | 524000 |
| Monstrosity of Sin | c2040 | 204000 |
| Jailer Handmaid | c2230 | 223010 |
| Corvian Knight | c6070 | rapier 607000, talons 607010 |

Build state per model: see the latest section of [IMPORT_TEST_RESULTS.md](IMPORT_TEST_RESULTS.md).

## DS2 (priorities 2 and 5)

Owner's list (2026-10-26, verbatim names). Bosses (16): The Last Giant; The Pursuer; Ruin Sentinels (all three, with
coordinated multi-boss behaviour); The Lost Sinner; Covetous Demon; Mytha, the Baneful Queen; Scorpioness Najka; The
Rotten; Looking Glass Knight; Demon of Song; Guardian Dragon; Giant Lord; Darklurker; Sir Alonne; Lud & Zallen, the
King's Pets; Burnt Ivory King. Enemies: Ogre (large bulky greenish) and Cyclops / Hippopotamus Ogre (verify in data
whether they are one family; then import its meaningful variants instead of a duplicate).

**2026-10-27: pipeline started (`tools/ds2`).** Source facts verified on the owner's install (Pursuer c3180 as the
probe):

| Piece | Where / format | State |
|---|---|---|
| Character ids | Smithbox DS2S aliases (`tools/smithbox/Assets/Aliases/DS2S/Characters.json`): Last Giant c3096, Pursuer c3180, Ruin Sentinels c3250, Lost Sinner c6260, Covetous Demon c5000, Mytha c5010, Najka c5030, Rotten c3260, Looking Glass Knight c5040 (+ phantoms c7300 / c7310), Demon of Song c6020, Guardian Dragon c2120, Giant Lord c3097, Darklurker c5061 (+ clone c5062), Sir Alonne c6800, Lud & Zallen c6790 (+ Aava c6791), Burnt Ivory King c6900 (+ Charred Loyce Knight c6890), Ogre c3000 | mapped; Ogre / "hippo ogre" identity still to verify in placements |
| Model | `/model/chr/cNNNN.bnd` (BND4: `.flv` FLVER2 0x20010, `_Ragdoll.hkx` / `_h.hkx` hk_2014), `.texbnd` (TPF per map) | readable (flver-bind / mesh dump) |
| Animations | morpheme 4: `/morpheme4/chr/cNNNN.anibnd.dcx` = `.nsa` clips + `cNNNN.nmb` (network + rig) | **decoded** by `tools/ds2/nsa.py` (clean-room): header, unchanging / sampled channels, pos 11/11/10 bits, quats tan-quarter-angle 3x u16 + u8 means + per-axis quantisation sets; all 124 Pursuer clips; rig = NMB parent table @0x130 + names @0x388, anim channel c = rig bone c + 1, frame conversion t' = (x, z, y), q' = (-x, -z, -y, w) (bone lengths match the FLVER exactly); root motion = `Character` channel (forward -Z, Master / Root cancel it) |
| Clip id | NSA name `aSS_GG_IIII_...` = TAE id SS*1000000 + GG*10000 + IIII | verified (TAE format SOTFS, Smithbox template `TAE.Template.SOTFS.xml`) |
| TAE | `/timeact/chr/cNNNN00_pl.tae` (turn rate 280100, attack 2200 ID = EnemyBehaviorParam action, bullet 2300), `_sfx.tae`, `_snd.tae` | readable (`NrTool tae-dump ... SOTFS`, run from tools/smithbox) |
| Params | `Game/enc_regulation.bnd.dcx` -> `NrTool ds2-regulation` (228 files) -> `NrTool ds2-param-json` (205 params, all matched to DS2S paramdefs) into `extracted/ds2/params/` | done. EnemyParam (hp, weapons, anim / move / common ids), EnemyBehaviorParam (actions: damage ids, bullet ids, range), EnemyMoveParam (walk 3.5 / dash 8 m/s), EnemyDefaultLogicParam (upper / lower logic -> `/ezstate/aiNNNNNN.esd`), LogicComParam, BossParam |
| Combat data | EnemyBehaviorParam / EnemyBehaviorSecondParam / EnemyBehaviorThirdParam (id = EnemyParam behaviour id): per action `actionN` DamageId00-02, GrabDamageId, BulletId00-02, AttackWalkMoveAttack (EnemyAttackMoveParam id), AttackRange, invincibility, reload min / max; EnemyComboBehaviorParam: combos by motion group (combo0AttackMotionId 10 -> clips 6510xxxx) with an AttackId (damage row) per hit stage, attack-move id, range per stage; EnemyDamageParam id 1_cccc_nnnn: damage01 (phys), stamina / knockback / stiff, hitDummyPolyId + hitModelType (1 = capsule radius + length along the dummy), childDamage chain, traceSfx; EnemyAttackMoveParam: attack dash speed / turn (Pursuer 1500: 6.8 m/s lunge) | read and understood on the Pursuer; DS2 TAE event semantics (2200 / 2300 / 110600 / 120200 ...) are unnamed in Smithbox and still to be derived from the data |
| AI | `/ezstate/aiNNNNNN.esd` (EzState, not Lua); EnemyDefaultLogicParam upper / lower logic ids pick the scripts (Pursuer ai318010 + ai318000) | not started |
| Extractor | `tools/ds2/ds2_extract.py <chr>`: files, textures (bb-tpf), FLVER bind, skeleton.json + every clip as a Havok spline clip with root motion (DS3 layout), merged tae.json | **done**, Pursuer 124/124 clips, round trip checked through tools/ds3/render_pose.py |
| Builder | `tools/ds2/build_ds2_enemy.py <key> [--install] [--install-staged]`, roster `data/ds2_roster.json` (all 16 bosses + Ogre, dst c6400-c6416, boss rows from `extracted/ds2/identify/placements.json`); translation `tools/ds2/ds2_params.py` (DS2 combat data in Sekiro field names + DS3-schema TAE, judges per TAE hit / shot, capsule far-end dummies), `NrTool tae-synth` (binary DS3 TAE), AI `tools/ds2/ds2_ai.py` (attack heads from TAE hits, combos from EnemyComboBehaviorParam, ranges / reload cooldowns, DS2 clip roles), reach / finalize / install shared with DS3 | **Pursuer installed and agent-tested 2026-10-27** (large arena, muted): spawns, walks, attacks facing the player, every combo stage hits (179 / 208 / 259 on a standing player); blade glow dimmed (roster emissive_gain) |
| Model | `bb-model` accepts DS2 FLVER 0x20010: Pursuer converts (6 materials: DS2 `_Alp_1bit` -> alpha test, `Em[Ibl][DSB]` -> Glow, specular maps dropped), 70 animated bones + 2 synthetic | converts; not yet in game |
| Sound / effects | `/sound/frpg2_cNNNN.bnd` (FMOD), `Game/sfx/*.ffxbnd` | not started |


**DS2 roster (data/ds2_roster.json):**

| Model | dst | Variants (EnemyParam) | Notes |
|---|---|---|---|
| c3180 | c6400 | ds2.pursuer (318020) | emissive gain {'c3180_02_em': 0.15} |
| c3096 | c6401 | ds2.lastgiant (309600) | arm weapon set as phase 2 (50 %) |
| c3250 | c6402 | ds2.ruinsentinels (325000), ds2.ruinsentinels_b (325000), ds2.ruinsentinels_c (325000) | companions: ds2.ruinsentinels_b, ds2.ruinsentinels_c |
| c6260 | c6403 | ds2.lostsinner (626000) |  |
| c5000 | c6404 | ds2.covetousdemon (500000) |  |
| c5010 | c6405 | ds2.mytha (501000) |  |
| c5030 | c6406 | ds2.najka (503000) |  |
| c3260 | c6407 | ds2.rotten (326000) |  |
| c5040 | c6408 | ds2.lookingglassknight (504000) | phase summons: 75% ds2.lookingglassphantomugs, 40% ds2.lookingglassphantomhalberd |
| c6020 | c6409 | ds2.demonofsong (602000) |  |
| c2120 | c6410 | ds2.guardiandragon (212000) |  |
| c3097 | c6411 | ds2.giantlord (309700) |  |
| c5061 | c6412 | ds2.darklurker (506100) | phase summons: 50% ds2.darklurkerclone |
| c6800 | c6413 | ds2.siralonne (680000) |  |
| c6790 | c6414 | ds2.ludzallen (679000), ds2.zallen (679002) | companions: ds2.zallen |
| c6900 | c6415 | ds2.burntivoryking (690000) | companions: ds2.charredloyceknight, ds2.charredloyceknight |
| c3000 | c6416 | ds2.ogre (300000), ds2.ogre_strong (300002) |  |
| c6890 | c6417 | ds2.charredloyceknight (689000) |  |
| c5062 | c6418 | ds2.darklurkerclone (506200) |  |
| c7300 | c6419 | ds2.lookingglassphantomugs (730000) |  |
| c7310 | c6420 | ds2.lookingglassphantomhalberd (731010) |  |

Do not use the public "Morpheme4" GitHub repo: it is NaturalMotion's confidential SDK.

Original recon note: install present (`Dark Souls II Scholar of the First Sin`). Recon 2026-10-26: `NrTool game-list DS2S
<Game folder> <regex>` reads every archive (16290 files, listing in `extracted/ds2/identify/all_files.txt`): models
`/model/chr/cNNNN.bnd` + `.texbnd` (194 characters; `/model_lq` = low-quality copies), animations
`/morpheme4/chr/cNNNN.anibnd.dcx` (173, morpheme 4 + Havok), TAE `/timeact/chr`, params `/param` (370), sounds
`/sound`. DS2 formats differ (FLVER 0x2001x, older Havok, DS2 TAE / AI, FXR2 effects): a separate pipeline is needed.
