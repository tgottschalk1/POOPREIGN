# Risk of Rain 2 batch import (18 characters) - progress

## 2026-11-13 REBUILD ON RoR2's OWN SYSTEMS (owner request) - in progress

Owner: "completely rework the ror2 enemies ... i want the ror2 system rebuilt
into nightreign so that it doesnt look janky ... I need the particles to look
good as well in the system that ror2 uses." Plan, decompiled Cloud Remap
shader and live status: **docs/ROR2_SOURCE_RUNTIME_PLAN.md**. Eight characters
already draw their effects with RoR2's ParticleSystem + Hopoo's Cloud Remap
(world pass in the overlay); attacks still use the old native hits.

## 2026-11-04/05 owner-requested fidelity diagnosis (no repairs installed)

The owner explicitly reopened RoR2 for an effects/animation root-cause audit.
Start with **[docs/ROR2_FIDELITY_DIAGNOSIS.md](docs/ROR2_FIDELITY_DIAGNOSIS.md)**,
which supersedes the older "only accepted approximations remain" interpretation.
The 2026-10-22 install remains the actual installed RoR2 asset baseline.

Confirmed: wrong serialized simulation-space field (141 matched rendered emitters
become local instead of world); animated scale removed before encoding (125 cached
clip records flag >1% deviation); 12 non-looping projectile-ghost emitters discarded;
source orientations overwritten on shared bullet/VFX anchors; omitted material
functions (Worm flow emission, Jellyfish Fresnel); lossy Animator graph/layer/blend
export; and Voidling head-spin support present in code but unconfigured in the
actual roster/composite cache. Unity mesh/shader/particle approximations and
procedural Worm/Dunestrider substitutes are catalogued separately with repair and
acceptance criteria. The cached IL scan exactly matches the older RefLab assembly,
while current Steam/effect sources differ: reference provenance needs alignment.

`tools/ror2/fidelity_diagnostics.py --source` is a read-only, repeatable audit;
local receipts are under `extracted/ror2/fidelity_audit_20261104/`. All 220 checked
installed assets/configs match their latest installed build outputs; all 11
existing RoR2 timing/mesh tests pass despite these fidelity gaps. No game launch,
asset/DLL/regulation build, installation, source-game modification or gameplay
certification in this diagnosis. Other rosters and the rune-reward work preserved.

## Effect accuracy pass (2026-10-22, Claude) - RoR2 CLOSED

**Final state (owner: "finish it all up so I can move on from RoR2"):** all 22 characters rebuilt and installed
(`build_ror2_enemy.py <key> --install`, 29/29 steps each; this carries Codex's 10-21 batch too). Regulation: native
package uninstalled -> `build_sekiro_regulation.py --install` (RoR2 row changes only: c8250 2 AtkParam, c8270 +1 Bullet
/ BehaviorParam and homing, c8280/c8290/c8300/c8320/c8350 Bullet homing / life / speed / visual; everything else
identical, `regulation_spec_status.py`) -> `index_installed_content.py` -> `native_encounters.py --seed 201030 --install`
(242 maps, 8,973 alternatives, Night 1 Wither / Night 2 Mithrix) -> `validate_native_package.py` passed.
`validate_roster.py --assets`, `BossControllerTests --registry bosses` (491 definitions), controller recovery,
`tests/test_ror2_import.py` + `tests/test_ror2_fx_bake.py` (11) passed. Agent game check: Lemurian charge flame / fireball
/ bite play and hit via `playanim` (see docs/FIDELITY_TRACKER.md). Remaining known gaps (accepted): distortion
materials skipped, Cloud Remap erosion approximation, per-particle ribbons drawn as streaks, noise as random turns,
the four originally missed-hit cases below were not re-tested. Nothing else is queued for RoR2.

**The Steam RoR2 update of 2026-10-16 had broken every re-extraction silently.** The cached Addressables index
(`extracted/ror2/catalog_index.json`, 10-09) and CAB index (`cab_index.json`, 10-10) named bundles that no longer
exist: `ror2_vfx.py` found no prefabs (and wiped the vfx folder first), or found prefabs whose cross-bundle textures
fell back to the untextured sprite. Projectile ghosts also moved: `ProjectileController.ghostPrefab` is now empty and
the link is `ghostPrefabAddress` (Addressables GUID). Fixes: both caches now self-invalidate (catalog stamp =
catalog.json size + mtime; CAB index rebuilt when a bundle it names is gone), `ror2_vfx.prefab_field` resolves
`<field>Address` / `<field>Reference`. Proof: the unchanged converter on the updated game reproduces the 10-12
Lemurian extraction byte for byte (IR, effects.json, every texture). The old caches are kept as `*.pre_20261016.json`,
the 10-12 vfx folders in `extracted/ror2/_vfx_backup_20261012/`.

Static audit `tools/ror2/fx_fidelity_audit.py` (-> `logs/ror2_fx_audit.json`): which converter approximations hit the
effects each character's ror2.json actually uses. Before this pass (22 characters incl. False Son): 102 mesh parts baked
as a round "sphere" sprite, 24 as rock chunks, 348 textures at the 256 px cap, 87 noise modules and 39 particle trails
dropped, 39 distortion materials skipped, 521 Cloud Remap ramps. Converter changes:

- **Meshes are drawn, not guessed** (`unity_fx._raster_mesh`): mesh particles / mesh renderers whose thinnest axis is
  <= 0.6 x the largest are rasterised UV-textured along that axis and laid in that plane. Open bands (swing trails:
  a cylinder wall, edge-on along its axis) are unrolled into an annulus. Lemurian bite: four slashes in a round blob
  -> the four-claw crescent the reference capture shows; smoke rings / portal edges are rings. Bakes are cached per
  material AND mesh (the bite trail and the smoke ring share one mesh with different materials).
- **Unity built-in meshes** (`Library/unity default resources`, in no bundle: they resolved to nothing and became 1 m
  spheres): Quad / Plane / Cylinder synthesised (`_builtin_mesh`), Sphere / Capsule / Cube keep the shell bake. Golem
  and Titan muzzle rings and smoke beams are Quads.
- `fxr_build.mjs`: X-thin planes turn about Y; mesh renderers follow the bake's `mesh_shape`; **noise** ->
  ParticleSpeedRandomTurns (slow particles random-walk at ~strength, fast ones wiggle by atan(strength/speed));
  **particle trails** -> the particle becomes a streak as long as its ribbon (speed x trail lifetime x life).
- Texture cap 256 -> 512 (`src_size` recorded in the IR).
- Tests: `tests/test_ror2_fx_bake.py` (band -> annulus, UV follows texture, flat disc, built-in Quad orientation).

Harness: `lab_cmd` verb `playanim <anim id | name part>` (Boss Lab test mode): faces the player, pauses the controller
and plays one clip so its TAE effects / bullets render for side-by-side shots against RefLab `fxcap.py`. Use with
`AFTER="playanim 3043;sleep:0.2;shot:a" tools/lab_test.sh ror2.lemurian`.

RefLab capture fixes: `spawn ai=0` only disabled BaseAI, the master's "AI" EntityStateMachine kept steering (an "AI-less"
Lemurian walked up and bit the player) - Lab.Spawn now disables the master's state machines and clears the inputs;
`face` reports which camera path turned (instanceData) instead of silently doing nothing; `fxcap.py` spawns at an explicit
point at the player's height (the spawn ground raycast put it on golemplains' arches) and waits 3.5 s past SpawnState.
New references: `RoR2RefLab/recordings/cmp_lem_charge_*` (charge flame 0.1-0.5 s, muzzle burst 0.65 s) and
`cmp_lem_bite_*` (thin orange 2-3 stroke crescent + yellow hit spark at 0.6 s). **Known lab limitation: character bodies
render invisible in these captures** (effects render fine; the player shows as a noisy blue blob) - judge effects only.

After the pass (all 22 re-extracted, same effect sets as 10-12, Mithrix gains BrotherUltLineProjectile, Vagrant's two
fallback textures now real): downscaled textures 348 -> 3, mesh "sphere" bakes 102 -> 82 (the rest are real spheres /
built-in Sphere meshes plus Dunestrider's 3D shatter cells), noise 87 and particle trails 39 now converted
(approximations), distortion 39 still skipped, Cloud Remap 521 unchanged. All 22 staged builds passed (29 steps each).

Regulation check: `tools/convert/regulation_spec_status.py` compares every roster spec row with mod/regulation.bin.
2026-10-22: 93/95 specs installed exactly, none pending; c5101 / c5402 differ only by the documented "first model
wins" shared Sekiro bullets. So a full `build_sekiro_regulation.py --install` reproduces the installed rows plus the
rebuilt RoR2 rows (run the status tool after the RoR2 installs to see exactly which rows change).

## Fidelity continuation (2026-10-21 afternoon)

**Owner update:** RoR2 is parked again pending the owner's test notes. Work has
switched back to Elden Ring. The earlier test game is closed; the staged RoR2
batch remains uninstalled. The owner requested no testing while using the PC.

First repair batch is **built and staged across all 22 active entries**; False Son
stays shelved. **The installed RoR2 roster has not been changed.** The earlier
agent PID 25396 is closed. The batch is parked pending owner notes; no further
RoR2 game controls, installation or testing are authorized by this continuation.

Source-backed repairs in `tools/ror2`:

- Retimed clip metadata no longer applies the time scale twice. Sampled/encoded
  clip durations, rather than unquantized Unity durations, drive scheduling.
- Sustained states get one duration budget and a baked repeating pose with their
  full event schedule. Previously Voidling SpinBeamAttack occupied 56 seconds,
  VacuumAttack 80 seconds, and Dunestrider Recover 135 seconds before its exit.
  Source budgets are 8, 10, and 1.5 + 15 seconds respectively. These changes do
  not certify their other mechanics or damage coefficients as source-faithful.
- Voidling FireMissiles now schedules five six-missile waves at 0/.5/1/1.5/2 s,
  then three seconds of recovery. It uses the projectile's source 70 m/s speed
  (existing import scale .85) and 360 deg/s steering instead of overrides 30/30.
  The empty FireEyeBlast animator dispatcher now resolves a captured firing
  substate instead of reusing the previous wind-up. The full source alternation
  and animation restart on each wave still need reproduction/visual checking.
- Different skills sharing one source clip get independent native event tracks
  and gesture copies, preventing eye missiles and multibeams firing each other's
  attacks. Existing source-clip/sound selection has further unresolved cases.
- Imp DoubleSlash's playback-rate lookup now respects its specific animator
  layer: the additive clip previously lost its rate because the override layer
  was found first. It now lasts 1.2 s, with strikes matching the captured .467/
  .657 s overlap receipts within one sampled frame.

Seven asset-backed regression checks pass across the 22 active local extractions
(`tests/test_ror2_import.py`): physical/metadata durations, loop pose/bindings,
late siphon damage events, exact state budgets, missile counts/times/steering,
independent eye attack events, and Imp's layered clock. Tests only write temporary
files. Native builds stage into ignored `extracted/ror2/build/`; batch receipts
are in `logs/ror2_fidelity_batch.json`.

All 22 full native builds passed their parameter/graph checks, all native FX
stages succeeded, and no controller clips were dropped. Final staged validation
checked physical clip/manifest/animation metadata and controller references with
zero errors. The DLL's own registry loader accepted all 22 staged definitions
(21 independently spawnable, plus the configured injured Mithrix successor;
five companion records). Evidence: `logs/ror2_fidelity_stage_validation.json`.
Each build retains `boss.json`, `animations.json`, `audio_events.json`, configs
and its package/spec, so installation can use the exact reviewed output.
Before/staged skill timing totals: `logs/ror2_fidelity_timing_comparison.json`.
The installed native regulation still matches hash prefix `46c39fa6508e53c4`.

The short **old installed build** Imp test reproduced repeated animated slashes
with zero logged player damage at surface gaps about .5-.9 m. The player was
displaced during the test, so live commands were stopped; that game was later
closed before ER work resumed. This is not evidence the new hit detection works.
The complete fidelity pass and the four original missed-hit cases remain open.

Installation must preserve the existing normal POOPREIGN seed 201030 (Wither /
Mithrix): uninstall its owned package before changing regulation, apply only the
reviewed RoR2 updates/new rows through the combined regulation builder, refresh
the content index, and regenerate that seed. Do not enable pending ER/DS1 specs
as a side effect of an unrestricted full regulation rebuild. Keep source assets
under ignored `extracted/` and do not stage/commit the mixed working tree.

## Resume here (owner queued a full fidelity pass on 2026-10-21) - superseded by the 2026-10-22 pass above

The owner requested a review and polish of **every Risk of Rain 2 character** against
the base game, after the current POOPREIGN integration repair and its regression
tests are finished. This authorizes resuming the parked roster at that point.
Compare source data and guarded reference-lab evidence for movement, targeting,
skill selection/timing, damage, phases, summons, effects and audio. Track remaining
differences explicitly; do not claim exact parity from compilation or static data.
The unfinished ninth-pass issues below are the starting checklist, not the full scope.

State: ninth pass built and installed for all 22 characters (False Son shelved), not yet committed. Details and test
numbers: "Ninth pass" below. Open work, most important first:

1. **Attacks that still dealt 0 damage to a standing player in the agent tests** (diagnose with a burst of screenshots
   while the attack fires, spawned with `spawnangle`, no `home` teleport):
   - Imp DoubleSlash: arms now swing (override layer baked), per-hand hit windows (right 0.57-0.63 s, left 0.80-0.90 s,
     hit-box dummies 300-303 on hand.l / hand.r, radius 0.88) - still no hit at 0.35-0.9 m. It hit 9x in the owner's
     session when the arms were frozen at the sides. Check where the hand dummies really are during the swing.
   - Clay Dunestrider bombardment (ClayPotProjectile): 0 of 15; the Dunestrider itself lost HP during the bombardment -
     check whether the pots burst on its own body (the new leg tubes also got hurt capsules).
   - Stone Titan FireFist: bullet born at the target (`EmittePosType 3`), eruption child via `intervalCreateBulletId`
     after 1 s - neither the warning nor the eruption was confirmed in game.
   - Voidling eye missiles (fan of 6, homing 90 + `homingAngleX` 900): 0 hits.
2. Owner notes not addressed yet: Magma Worm "not fully on fire like RoR2"; Jellyfish texture (RoR2's translucent
   fresnel shader has no Nightreign equivalent - consider an emissive / tint bake); Void Jailer "needs refining";
   Voidling "needs a big rework" (it should walk around - glide clips fixed, unverified - leg stomps, the big SpinBeam
   only below 80 % HP); Grandparent projectiles ("I don't know what's going on") never looked at in game.
3. Unverified in game: telegraph rings (Vagrant nova, Grandparent sun, any blast >= 8 m), Parent's one-frame slam window,
   Magma Worm resurfacing on its own side, Mithrix heading lock and ground-sliding waves, Beetle Guard forward run,
   Lemurian bite in place, Jellyfish swim pulses, Greater Wisp body fire visibility (its test spawn landed in the void).
4. Titan big laser: RoR2 rule (below 95 % HP and 17 m+ away) kept on purpose - tell the owner if they ask again.

Started 2026-10-09. Source: the user's Steam install (`Risk of Rain 2_Data`, Unity Addressables bundles in
`StreamingAssets/aa/StandaloneWindows64`, game code `Managed/RoR2.dll`, Wwise banks in `StreamingAssets/Audio`).
Build-time only; the installed mod never needs RoR2. Nothing here is gameplay-verified: the user tests in game.
Status words: EXTRACTED / STAGED / IMPLEMENTED_PENDING_USER_TEST / BLOCKED.

## Pipeline decision (research)

- **Melty**: researched earlier (docs/MELTY_RESEARCH.md). Its toolkit (universal-modder) has no Unity -> FromSoftware
  converters and its passthrough pattern needs both games running at play time (violates the standalone rule). Not
  used. Running RoR2 alongside Nightreign is not needed: every asset and value is read from the installed files.
- **Unity extraction: UnityPy** (Python) reads the Addressables bundles directly, incl. MonoBehaviour typetrees when
  `calmwater_monoscripts_*.bundle` is loaded. Chosen over AssetRipper (exports a whole Unity project through a GUI/web
  service; nothing it adds is needed for scripted reads) and AssetStudio (FBX export; curves are decoded here instead).
- **Addressables catalog** (`tools/ror2/ror2_catalog.py`): GUID -> asset path -> bundle dependencies (skins,
  controllers, avatars, materials in shared bundles).
- **Gameplay code**: `tools/ror2/Ror2Scan` (Mono.Cecil) scans `RoR2.dll` entity states -> `extracted/ror2/il_entitystates.json`
  (animator state names via `Animator.StringToHash` literals, field defaults, calls: OverlapAttack/BlastAttack/
  BulletAttack/FireProjectile, child-locator muzzles, next states).
- **Audio**: wwiser (event -> TXTP) + vgmstream-cli (decode) on the installed banks (tools/vgmstream, downloaded,
  not committed). Random containers -> variants the Boss Lab player picks at random.

## Pipeline (built, all scripted)

| Stage | Tool | Notes |
|---|---|---|
| Extract | `tools/ror2/ror2_extract.py <key>` | skeleton (Master root at the feet, 180 deg about Y, per-bone unit scale), skinned meshes (bind pose), skin materials (SkinDefParams via catalog), BC1-sRGB/BC7 DDS (native formats), dummies (ChildLocator 100+, HitBox capsule ends 300+), controller states, clips, gameplay (CharacterBody, skills, AISkillDrivers, EntityStateConfiguration, projectiles) |
| Clips | `unity_anim.py` + `hk_spline_encode.py` | Mecanim streamed/dense/constant curves decoded (matches Unity's stored start/stop values to 1e-11), FK -> Nightreign locals, degree-1 B-spline Havok encoding verified by decoding every frame; generic root motion kept |
| Worm | `ror2_worm.py` | Magma Worm travel/idle/leap/blink/spawn/death clips baked from a designed head path (segments follow at arc length) |
| Model | `NrTool unity-model` | FLVER2 via the proven DS1 conversion path, Euler round trip checked, donor winding matched, texbnd |
| Physics | `ror2_ragdoll.py` + `nr-ragdoll` | hurtbox capsules fitted to skinned vertices (RoR2 has no ragdoll) |
| Events | `NrTool tae-json` | native template payloads; type 1 hit windows from animator `*.hitBoxActive` curves; type 2 projectile releases; resident native FX (tae-ffx) |
| AI | `build_ror2_enemy.py` | AISkillDrivers (priority -> weights, distance bands, HP gates -> controller phases), skill state chains (prep/loop/exit), continuous fire ticks, fans, reviewed `attack_overrides` / `extra_attacks` per boss in data/ror2_roster.json |
| Params | `build_ror2_enemy.py` | NpcParam/think/BehaviorParam/AtkParam_Npc/Bullet (+ explosion children, fans, homing via bullet target search), ThrowParam receivers; damage = state coefficient x level-8 damage stat |
| DLL | `src/lab/boss_ai.*`, `lab.cpp` | new attack effects: teleport, summon, pull; shared health bar for companions |
| Audio | `ror2_audio.py` | entity-state sound strings at state start, Footstep clip events, spawn/death sounds |
| Install | `build_ror2_enemy.py --install` | mod/chr/c82xx-c83xx, bosses/RiskOfRain2/<Folder>/, data/enemies.json, regulation spec (build_sekiro_regulation.py appends all specs) |

Previews without the game: `tools/ror2/preview_model.py <key>` (texture-coloured point views), `preview_anim.py <key> <clip>`
(skins the mesh with the *encoded* Havok clip). `inspect_skills.py <key>` lists drivers/skills/state chains.

## Characters

| # | Character | dst | Status | Implemented behaviour (summary) |
|---|---|---|---|---|
| 1 | Lemurian | c8200 | installed | bite (hitbox window), charge + fireball |
| 2 | Beetle | c8210 | installed | headbutt lunge (root motion) |
| 3 | Stone Golem | c8220 | installed | clap blast, 3 s laser charge + aimed blast |
| 4 | Lesser Wisp | c8230 | installed | hover 1.8 m, ember volley (hitscan), resident flame |
| 5 | Greater Wisp | c8240 | installed | hover 3 m, twin cannons (explosive), flames |
| 6 | Elder Lemurian | c8250 | installed | 10-tick flame breath, 5-fireball fan |
| 7 | Clay Templar | c8260 | installed | minigun bursts (4 replays), sonic-boom knockback |
| 8 | Stone Titan | c8270 | installed | fist eruption, 3 s mega laser (24 ticks), rock barrage |
| 9 | Beetle Queen | c8280 | installed | spit fan, acid ward orbs, summons Beetles (DLL summon) |
| 10 | Imp Overlord | c8290 | installed | void-spike swipes + spike fan, blink teleport + blast, ground pound |
| 11 | Clay Dunestrider | c8300 | installed | tar seekers, pot bombardment, siphon drain + self heal (<30%) |
| 12 | Grandparent | c8310 | installed | ground swipe + boulder, gravity sphere, solar sun hazard (12 s, 30 m) |
| 13 | Mithrix | c8320 + c8321 | installed | weapon slam + sunder waves, sprint bash, sky leap ring, ult waves and lunar shards below 80% HP; phase 4 successor (BrotherHurt) |
| 14 | Wandering Vagrant | c8330 | installed | hover, jelly barrage, tracking bomb, charged mega nova |
| 15 | Magma Worm | c8340 | installed | baked burrow/breach locomotion, leap impact blast + meatballs, burrow-teleport eruption |
| 16 | Voidling | c8350 | installed | 3 phases (66/33%), eye missiles, multi beams, spin beam, gravity bump, vacuum pull, ward wipe |
| 17 | Void Jailer | c8360 | installed | 12-dart volley, capture tether pull, death implosion |
| 18 | False Son | c8370 | installed | 3 phases with transition clips, fissure slam + pillars, lunar rain, corrupted-paths dash, tainted offering, lunar gaze laser, prime devastator |
| 19 | Parent | c8380 | installed | ground slam (blast), looming-presence blink next to the target (PhaseOut + teleport, 13 m+) |

## Fix pass after the first user test (2026-10-10)

User report: AI not working, models glitched / not connected, everything far too big, sounds too loud, Parent missing.

- **Models**: the FLVER bind pose came from the mesh bindposes, normalized to unit scale. Bones whose bind scale
  differs from the rest scale (Beetle Queen x0.5, Mithrix hammer/cloth x1.46-2) then offset their vertices by the
  wrong amount (detached parts). The mesh is now posed onto the rest pose exactly as Unity skins it (bone world incl.
  scale x bindpose, weights normalized) and the FLVER bind pose is the normalized rest pose (dummies were already in
  rest space). Animated bone scale is still dropped (clips.json `scale_dev`: Mithrix hammer squash up to 0.76).
- **Size**: roster `world_scale` 0.65 (Lemurian 2.35 m -> 1.53 m) applied to geometry (extractor) and every gameplay
  distance/speed (builder: AI ranges, move speed, capsules, projectile speed/range, blasts, effects, spawn distance).
  `model_scale` now shrinks gameplay too; Grandparent and Voidling get 0.4 on top (54 m / 40 m -> ~22 m / ~16 m).
- **AI**: (1) nothing moved the bodies: RoR2 run clips are in place (a character motor moves the body) and the root
  motion that was present did not carry them; the DLL controller now translates the boss along its heading at
  `controller_move_speed` (RoR2 baseMoveSpeed x scale) while approaching, run clips play in place (worm keeps its baked
  root motion). (2) idle fallbacks listed as (critical) reactions froze the controller whenever the boss idled
  (Magma Worm, Clay Dunestrider, Mithrix, Vagrant): locomotion poses are filtered in the builder and the DLL loader.
  (3) no turn clips: bosses rotate in place at turn speed and attack once roughly facing (rotateInPlace).
  (4) single-frame run/walk poses no longer replace a real cycle (Stone Titan run = idle).
- **Audio**: data/import_audio.json `source_gain` (Sekiro 0.3, RoR2 0.25) on top of master 0.8.
- Mithrix phase 1 died 0.24 s after spawn in the test (pushed 3 m up out of the floor by its 2 m x 9 m capsule;
  not DLL damage). Capsules are 0.65x now; recheck.

## Second pass: RoR2 behaviour, RoR2 effects, reviewed sizes (2026-10-10)

User report after the first fix pass: sizes still wrong (Beetle ~ rat, Lemurian ~ player, Mithrix ~ Morgott/Mohg), enemies
must act exactly like in RoR2 instead of a Nightreign-style AI, no Nightreign effects (Golem/Voidling lasers must be lasers).

- **Controller `ror2`** (src/lab/ror2_ai.*, data bosses/RiskOfRain2/*/ror2.json from tools/ror2/ror2_controller.py): a port
  of RoR2's BaseAI. AISkillDrivers in priority order every ~0.2 s (driver update override, no-repeat, max times, HP and
  distance bands, require-skill-ready), driver movement (chase / strafe / flee / stop, move input scale, sprint) at the
  body's move speed, SkillDef cooldowns and stocks, the activation state's chain with the states' own durations (clips
  played with a playbackRate parameter are retimed to them), SetStateOnHurt hit stun, spawn / phase-transition clips.
- **Animation layers**: RoR2 plays attacks on additive Gesture layers over whatever the legs do. The extractor bakes every
  Gesture clip over the idle pose and over the forward run cycle (Unity additive: base x ref^-1 x clip), plus a breathing
  idle (Idle + "Idle, Additive"); Gesture states keep moving, Body-layer states stop. Strafe / back cycles from the run
  blend tree.
- **Effects**: tools/ror2/ror2_vfx.py reads each effect prefab the states reference (charge, laser, muzzle flash, tracer,
  hit/explosion, projectile ghost + impact, body particle systems such as the wisp flames) and reduces it to sprite / line /
  trail / glow layers with baked RoR2 sprites (Cloud Remap shaders, additive -> coverage). The DLL (src/lab/vfx.*) runs
  them on the skill steps and draws them with the game camera (CSCamera, ELDEN RING CSPersCam layout) as overlay quads;
  dummy positions follow the playing clip (model-space tracks per clip). Native bullets only carry damage: no FXR, no SE.
- **Sizes**: roster `height_m` per character (rest-pose height in Nightreign metres); model.json `nr_scale` is the
  resulting RoR2 -> Nightreign factor; ranges and radii scale with it, speeds with max(nr_scale, 0.5).
- **Textures**: dark Hopoo-shader albedos are lifted (linear mean toward 0.16, at most x4): RoR2 lights them with wrap
  diffuse + rim, Nightreign does not (the Stone Golem rendered black).
- Agent test loop: tools/lab_test.sh <ids> (one launch; logs/lab_cmd.txt `spawnfront <id>` puts the enemy in front of
  the camera; screenshots logs/test_<id>_<n>.png).

## Third pass: user test notes (2026-10-10 evening), no agent testing (user on the PC)

Root causes found offline and fixed:
- **Upside-down / sideways rigs and broken animations** (Stone Golem, Parent, Titan and every Blender-authored rig): Unity
  Euler rotation curves carry their own rotation order (binding customType = UnityEngine.RotationOrder, 0 = XYZ); the
  decoder assumed Unity's default ZXY. unity_anim.euler_to_quat now honours the order (verified: Golem stomach decodes
  to its rest orientation; previews upright).
- **Enemies never attacking / glued to the player**: AI bands were scaled with the shrunken body, so melee bands fell
  inside the stopping distance (Beetle headbutt 0.42 m < 0.75 m contact). Bands are now surface gaps at player scale
  (RoR2 centre distance - RoR2 radius - 0.5 survivor radius); chase stops at a 0.25 m gap; melee hit radius >= 0.45 m.
- **Grandparent / Voidling standing still**: `noRepeat` is RoR2's "not the current driver" (their 4 s rotate / 2 s back-up
  drivers hand over to attacks); also nextHighPriorityOverride, requiredSkill (phase kits), buttonPressType abstain,
  activationRequiresAimConfirmation are now extracted and honoured.
- **Missing parts**: rigid MeshRenderer parts on bones (Mithrix head / shoulder armour and eye, from the skin's mesh
  replacements) and skinned parts that only the body prefab holds (Voidling eye + brain).
- **Dunestrider legs**: RoR2 draws them as FakeFoot LineRenderers; they are persistent "leg" effects (socket -> ground).
- **Textures**: Hopoo standard splatmap (_SplatmapOn: triplanar _Green/_BlueChannelTex by _SplatmapTex or vertex colour
  weights) and vertex colour tint (_ColorsOn) are baked into the albedo in UV space (Golem, Titan, Grandparent, Beetle
  Queen, Voidling).
- **Effects**: texture sheet animation (flipbooks), colour over lifetime, size over lifetime curves, start rotation and
  spin; persistent body effects keep continuous emitters only; world-sized events (projectiles, explosions, beams).
- **Hurt reactions**: additive Flinch / Impact clips are baked over idle instead of playing as absolute poses.
- Sizes: Vagrant 8 m, floats 10 RoR2 m; Jellyfish (c8390) added and spawned as three Vagrant escorts.
- Speeds 0.85 x RoR2 (move and projectile), ranges / blasts at RoR2 player scale.

## Fourth pass: movement, dashes, aiming, worm fire, with short agent tests (2026-10-10 night)

- Body-centred blasts (Parent GroundSlam, Imp Overlord GroundPound) now range like melee: the body-scaled gap
  (Parent 0-4.3 m, Imp 0-3.3 m) instead of the 10-14 m world gap, so they walk up instead of slamming from afar.
  In-game: both chase, slam/pound, Imp blinks and fires void spikes.
- Mithrix code-driven dashes: SlideIntro/SlideForward slide at 2x move speed for <= 0.5 s along the AI's move input
  (strafe slides sideways); SprintBash / Dash / Lunge run at sprint speed (1.45x) for <= 1.2 s; never into the target.
  In-game: sprint bash closes from ~10 m, slides, weapon slam.
- Muzzle dummies (100-299) point along the model's forward axis, so bullets launch toward the faced target.
- Magma Worm fire: its opaque emissive cloud material (matMagmaOpaqueLarge) bakes as dark crust -> _EmissionColor
  orange with alpha cutoff (was flat yellow from the HDR tint). Mesh-mode particles (rock debris) bake as rough round
  chunks (were black squares); distortion materials are skipped.
- Verified in game: Titan walks + FireFist, worm travels/burrows/resurfaces, Void Jailer strafes and fires
  (RoR2 strafes at 0-41.5 m), Parent upright.
- Test tool: the title menu takes a click on Continue *then* Enter (tools/lab_test.sh updated). The arena `home`
  teleport sometimes drops the player out of the world ("world reloaded"); those spawns are void, not enemy bugs.

## Fifth pass: shared infrastructure repair (2026-10-11) - movement authority, native effects, materials

User report (2026-10-11 test, logs/bosslab.log 12:41-13:08): rubber-banding, gliding without animation, absurd speeds,
a lagging white dot, bodies snapping back / sinking / falling through floors, the player shoved through walls, poor
placeholder effects, flat materials. Full write-up: docs/IMPORT_ARCHITECTURE.md.

Root causes (from the log, not guessed):
- **The DLL teleported every body every frame** (CSChrPhysicsModule position write = Havok proxy warp). Measured: the Beetle
  sank 0.03 -> 1.5 -> 3.8 m under the player and fell 720 m; the Lemurian ended 1.3 m under the floor with the player
  standing 0.9 m up on it. Warps into the player's capsule were resolved by Havok depenetration (shoves through walls);
  attack forces also wrote the player's position directly. Model and gameplay position updated at different times
  (the lock-on dot trailing the body).
- **Speeds ignored body size**: RoR2 speed x 0.85 on shrunken bodies - Beetle 5.1 m/s with legs at 1.1 m/s, Voidling 38,
  Mithrix 12.75, Elder Lemurian / Imp Overlord 11 m/s.
- **Effects were overlay quads**: no depth, alpha-only, 128 px, projectiles simulated apart from the gameplay bullets.
- **Materials dropped emission, alpha cut-out and two-sidedness** that the extractor had already read.

Fixes (all shared, all 21 entries rebuilt and installed):
- Root-motion locomotion: the builder bakes travel into forward / back / left / right (+ move-scale / sprint variants)
  at RoR2 move speed x body size and RoR2's animator playback rate; gesture-over-run composites and dashes get root
  motion too. The DLL only picks clips and turns the body; it never writes the boss's or the player's position (blink
  teleports excepted). Attack forces -> AtkParam knockbackDist. Capsule floor 0.3 m / 0.9 m. The approach stops at the
  body's measured reach (limbs), never short of the closest melee band.
- Native effects: unity_fx.py (effect IR) -> tools/fx/fxr_build.mjs (FXR) -> NrTool fx-pack-dds -> mod/sfx/sfxbnd_<chr>;
  TAE 96 on the state clips, Bullet sfxId_Bullet / sfxId_Hit, resident SpEffect midst effects for body particles.
  Wind-up states that show effects get an idle-hold clip to carry their events (Golem laser charge).
- Materials: C[AMSN]_Glow[Int] with the emission map (x _EmColor x _EmPower), C[AMSN]_e for cut-out, two-sided face sets.
- Extractor: animator speed parameters resolved by hash (Clay Dunestrider's walkSpeed), OmniEffect impact groups enabled.

| dst | character | travel m/s (was) | native FXR | effect events native / overlay | resident body FX |
|---|---|---|---|---|---|
| c8200 | Lemurian | 4.47 (5.95) | 5 | 4 / 0 | - |
| c8210 | Beetle | 1.25 (5.10) | 0 | - | - |
| c8220 | Stone Golem | 2.40 (5.61) | 5 | 4 / 0 | - |
| c8230 | Lesser Wisp | 3.21 (5.10) | 6 | 8 / 0 | 1 |
| c8240 | Greater Wisp | 2.87 (5.95) | 4 | 2 / 0 | 1 |
| c8250 | Elder Lemurian | 4.62 (11.05) | 5 | 9 / 0 | - |
| c8260 | Clay Templar | 2.08 (5.10) | 5 | 18 / 0 | - |
| c8270 | Stone Titan | 2.22 (4.25) | 13 | 33 / 9 | 2 |
| c8280 | Beetle Queen | 1.60 (5.10) | 5 | 5 / 1 | - |
| c8290 | Imp Overlord | 3.48 (11.05) | 6 | 5 / 0 | 2 |
| c8300 | Clay Dunestrider | 3.14 (7.65) | 8 | 20 / 0 | 2 (legs stay overlay) |
| c8310 | Grandparent | 0 (teleports) | 6 | 5 / 4 | 3 |
| c8320 | Mithrix | 7.06 (12.75) | 10 | 58 / 4 | - |
| c8321 | Mithrix phase 4 | 1.88 (3.40) | 5 | 26 / 0 | - |
| c8330 | Wandering Vagrant | 1.94 (5.10) | 12 | 9 / 0 | 1 |
| c8340 | Magma Worm | 8.27 (baked) | 5 | 5 / 1 | 9 |
| c8350 | Voidling | 8.75 (38.25) | 20 | 24 / 1 | - |
| c8360 | Void Jailer | 2.51 (5.95) | 7 | 6 / 1 | - |
| c8370 | False Son | 4.93 (11.90) | 16 | 48 / 1 | - |
| c8380 | Parent | 2.95 (9.35) | 1 | 1 / 0 | - |
| c8390 | Jellyfish | 5.05 (8.50) | 2 | 2 / 0 | - |

Overlay leftovers are beams that must end at the live target, effects placed at the aim point and the Dunestrider legs.

Agent check (short, 2026-10-11): Stone Golem walked by root motion at 1.9-2.9 m/s (baked 2.4) with no position writes and
stayed on the ground; its emissive eye now glows. The game ran through Golem / Lemurian / Lesser Wisp spawns without a
crash with the new FXR binders loaded. The Lemurian spawn was void (the `home` teleport dropped the player to y -48).
Found in the same run: the Golem's limbs shoved the idle player while the AI still chased -> reach-based stop (above).
NOT yet verified in game: how each converted effect looks next to RoR2, beams, bullet-borne projectile visuals.

## Ninth pass: user test 2026-10-12 afternoon (logs/bosslab.log 13:53-14:17)

Baseline from that log (player hits per enemy): Lesser Wisp 0 of 6 volleys, Greater Wisp 0 of 9, Clay Dunestrider 0 of 14
bombardments, Beetle Queen 0 of 11 spits, Voidling 0 missile hits, Elder Lemurian 3 of 34 flame ticks, Mithrix 0; the
Beetle took no damage at all.

| Report | Measured cause | Fix (shared unless named) |
|---|---|---|
| Projectiles never disappear; Templar tracers stop mid-air and drift | persistent FXR (projectile ghosts) were built without a termination state (`new FXR(id, false)`): they outlived their bullets; the drifting QuadLine is the orphaned tracer | `new FXR(id, true)` + FadeTermination 0.15 s; RoR2 bullets also delete their ghost on hit / expiry / erase (`bulletSfxDeleteType_* = 1`) |
| Attacks miss (wisps, Golem laser, Templar, Beetle Queen, Dunestrider, Elder Lemurian flames straight ahead) | NPC bullets launch along the muzzle dummy; `lockShootLimitAng` was 0 and the DLL-driven NPCs had no target (think eye_dist 0); hitscan bullets (340 m/s) cannot be steered by homing | bullets `lockShootLimitAng 90`; think rows see the player (eye 80 m, 180 deg) but keep logicId / battleGoal 0; hitscan bullets no longer home |
| Mithrix turns 90 deg mid-attack and hits nothing; Beetle Guard slams miss | traces: after a step's tracking window the engine turned the body back to a stale native heading at ~180 deg/s (Mithrix yaw -> -4.6 deg every slam / bash) | DLL holds the controller's heading for the rest of every step |
| Beetle Guard runs diagonally | its forward cycle was `RunLeftForward` (first name containing "forward") | single-direction clip names beat diagonals |
| Lemurian runs through the player while biting, then back | moving gesture steps carried the full run (4.5 m per bite) even at 1.2 m | chasing steps play in place when the target is closer than the step's travel |
| Imp hits with its shoulders | RoR2 plays DoubleSlash on two layers (override = arms, additive = body); only the additive half was baked | gesture composites apply the override layer (bones its clip animates) then the additive one; override-only gestures (Vagrant, Imp Overlord, Elder Lemurian) get composites too |
| Greater Wisp: no body; projectiles only light (Elder Lemurian fireball too) | Cloud Remap bake multiplied the intensity in twice and by the cloud noise: ramps transparent below 60 % (matGreaterWispFire) baked to alpha 5/255 | bake = ramp(intensity) colour and alpha, cloud as mild texture |
| Clay Dunestrider: no legs, a thing floating to the side | legs are runtime bezier LineRenderers (overlay, invisible); ClayBossLidMesh is an authoring leftover only in the standalone prefab (12 m beside the body) | 8 skinned tar tubes socket bone -> animated Foot.00N bone (`strider_legs`); rigid parts only from the body's model or skin |
| Stone Titan fully white | texture name `c8270_matTitan_TitanMesh.001`: the `.001` reads as an extension | texture names sanitised to [A-Za-z0-9_] |
| Titan ground attack does nothing visible | FireFist was a bullet flying from the hand | RoR2 TitanPreFistProjectile: bullet born at the target (`EmittePosType 3`), warning glow, 1 s fuse, 7 m eruption blast child with the fist effect |
| Titan big laser never seen | by RoR2's drivers: only below 95 % HP and with the player 17 m+ away | unchanged (faithful) |
| Vagrant in the ground, no animation, does not fly | flyers were lifted by hover_m relative to the body centre (tentacles still in the floor); idle = one frame, its sway is two additive layers (Legs, Hull) that were never baked | `hover_bottom_m` (lowest rest point 1.5 m up; Greater Wisp 1.2, Jellyfish 1.3); every always-on additive idle layer is baked into the idle loop, which is also the travel cycle when there is no run state |
| Vagrant / Grandparent: show where the big AoE hits | no telegraph | ground ring of glow dots at the damage radius (FXR on a harmless bullet that follows the attacker's feet, `FollowType 2`) from the skill start until a blast of 8 m+, and around the Grandparent's sun while it burns |
| Jellyfish flies at you at a constant speed | travel = a frozen frame gliding | travels on its swim cycle (Swim + Idle additive layers) with one thrust per stroke (`swim_pulse`) |
| Voidling does not walk | glide clips copied a 0.03 s idle frame: almost no travel per loop (0.3 m/s of 8.75) | glide clips are at least 1 s long; Voidling travels on its additive idle loop |
| Voidling projectiles do nothing | fans dropped RoR2 steering (eye missiles) | seeking fans keep homing |
| Parent's hitbox persists | blasts used the hit-box curve window (0.5 s) | RoR2 BlastAttack = one 0.07 s window |
| Beetle cannot be hit | 4-10 cm hurt capsules near the floor | bodies under 1.2 m: capsules at least 30 % of the body height |
| Magma Worm teleport disorienting | BlinkState warped onto the player (distance 0) | resurfaces 10 m from the player on its own side (negative teleport distance) |
| Mithrix / Beetle Guard waves | ground waves flew straight | RoR2 CharacterController projectiles slide along the ground (`FollowType 4`) |
| False Son | user: fine with scrapping | shelved (`shelved` in the roster, not spawnable; files kept) |

Aiming, measured in three agent runs (player standing still, invincible; hits per enemy):
- `lockShootLimitAng` alone did nothing (the DLL-driven NPC has no engine target even with eye perception): Golem laser,
  flame, pots still 0. Kept (harmless) but the working fix is the bullet's own target search + early homing: hitscan =
  200 m/s bullets homing 2400 deg/s until 0.3 m; straight shots 900 deg/s until 3 m; fans 15 deg/s yaw + 900 deg/s pitch
  (`homingAngleX`) so the spread survives.
- Results after the fix: Lesser Wisp 5 of 5 volleys hit at 15-21 m (0 of 6 before), Greater Wisp 3 (0), Elder Lemurian 9
  (0 at point blank before; RoR2's flame is a 3 m thick BulletAttack -> bullet hitRadius = the state's radius + a 1.5 m sphere
  at the mouth), Beetle Queen 8, Clay Templar 29, Golem 7. The Beetle took hits from the harness's clicks (0 before).
- Still 0 in the agent runs: Imp DoubleSlash (17 swings beside the player, arms now visibly swinging - hand hit boxes are
  per-group windows now, still no damage: open), Clay Dunestrider bombardment, Stone Titan fist at the target, Voidling
  missiles. Not diagnosed further: the user started playing in the test session (16:00), so testing stopped there.
- Seen in screenshots: Dunestrider legs reach the ground, no floating lid; Stone Titan textured (grey stone, red eye);
  Vagrant floats above the player; Imp arms swing; Elder Lemurian flames were blown out white by the first remap fix ->
  additive remap materials keep ramp alpha x intensity, alpha-blended ones (wisp bodies) the full ramp alpha.

Harness notes: the `home` teleport between spawns drops the player into the hub ~1 in 3 spawns; round three spawned
without it (spawnangle only) and stayed in the arena. A crashed menu run left the game on the title screen (cursor on
SYSTEM): click Continue, Enter, then M -> Sparring Grounds.

Not fixed: Jellyfish texture (RoR2 draws it with a translucent fresnel shader Nightreign has no equivalent for), Void Jailer
refinement, Voidling's big rework (leg stomps, the big laser = SpinBeam only below 80 % HP).

## Eighth pass: whole roster from the reference lab + Beetle Guard and Imp (2026-10-12)

Every roster character plus Beetle Guard (c8400, 1.3 m: the Beetle Queen's scale) and Imp (c8410, 1.6 m) captured in
the RoR2 lab (approach / orbit / kite; bosses 2.2x longer) -> data/reference/ror2/*.json; the builder consumes them.
New shared rules (all characters rebuilt):

- **Summons from the original**: the lab records DirectorCore / MasterSummon spawns; Beetle Queen SummonEggs spawns
  2 Beetle Guards 1 s apart (was: regular Beetles). Verified in game: two Guards spawn during SummonEggs.
- **Imp Overlord + Imps**: RoR2's ImpBossMonster has no summon state (Blink / FireVoidspikes / GroundPound only).
  Two Imps spawn *with* the Overlord as encounter companions (as the Vagrant's Jellyfish) - a documented deviation,
  not an RoR2 ability. Verified: both spawn.
- **Death effects**: CharacterDeathBehavior.deathState's effect prefabs (Wisp burst, Golem explosion, Vagrant / Imp /
  Greater Wisp deaths ...) are converted and fire on the death clip; bodies without a death animation get a death copy
  of the hurt / idle pose so a flinch never fires them.
- **Measured clip chains**: a Body state whose RoR2 animator chains clips (False Son slam: enter -> windup -> slam;
  Titan fist: prep -> fire -> retract) plays the measured chain with measured segment times and hit time.
- **Windups without animation** keep their measured duration (False Son FissureSlamWindup 0.5 s).
- **Paired AI bands**: a driver boundary equal to a melee driver's boundary scales with it (Beetle Guard strafed at
  5.6 m forever: its slam band shrank, the "strafe while slam recharges" band did not).
- **Lock-on dummy 220 on every body** (was large bodies only: the Beetle could not be locked on).
- **Blinks** (Imp 25 m / 0.3 s) are measured directional dashes; true teleports (Imp Overlord, Magma Worm) stay warps.
- **Projectile visuals**: projectiles named in any *ProjectilePrefab field (Mithrix ult waves, Titan fist), spawned
  objects (Grandparent sun, False Son lunar rain) or the state's tracer + explosion (Voidling finale) supply the
  visual; secondary sprays (worm meatballs) get their ghosts.
- **False Son swat**: FalseSonBossStateHelper's reactive swat (player within 15 m in front, 2 s cooldown) is an extra
  attack.
- Aim lines / per-clip body effects no longer fall back to the overlay (their effect ids were not recorded).

Engine limitations (documented, not silently replaced):
- Clay Dunestrider legs are LineRenderers between moving bones: FXR cannot connect two moving points; the overlay
  still draws them.
- Imps turn invisible while blinking in RoR2; the import blinks visibly (no model-hide TAE mapping for these meshes).
- Mithrix phase 4 item steal (SpellChannel) has no Nightreign counterpart (no items).
- Void Jailer's Capture2 tether has no projectile visual (RoR2 draws a runtime tether); the pull itself works.
- False Son LightningStrikeInstance prefabs are empty spawners in RoR2 (a script spawns the impact, which converts);
  FissureSlamInAirExplosion converts to nothing and keeps the overlay sprite fallback.
- Long-cooldown boss skills not seen in the capture window (Titan laser, Vagrant nova, Voidling beams) keep their
  static-analysis timings.

## Seventh pass: user test 2026-10-11 night (Beetle stuck, no Golem laser, Wisp, Mithrix freezes)

| Report | Measured cause | Fix |
|---|---|---|
| Beetle stops after its first attack | after a headbutt the knockback left it 0.58 m away: outside its 0.35 m headbutt band but inside the "reached the target, hold" zone, which only released 0.65 m further out - a deadlock | DLL: the hold releases before the target leaves the closest attack band. In-game trace: 14 headbutts in 29 s, never idle |
| Mithrix stops moving and attacking | no death clip -> death fell back to his idle (3000); the critical-death native receiver (a011011) copied its "Death State" jump table onto that idle: whenever it played > 0.06 s he entered the death state (frozen, requests ignored) | builder: death / stun receivers only map to real death / stun clips (shared: any character without one); also request slots shared with the donor's ride selectors go last |
| No Golem laser | the converted LineRenderer beam never rendered (billboards laid along an axis do not draw in Nightreign) and its width came from the C# default | beams are QuadLines (the stretched-particle action) on short-lived non-damaging bullets fired at the target every 0.1 s (the engine aims them, so the line follows the player like RoR2's damped aim), 3 width steps over the charge + 30 Hz strobe in the last 0.5 s, measured RoR2 width/colour (x2 width for missing bloom). Verified in game: thin red line from the head to the player |
| Wisp shoots multiple times, misses | RoR2 fires ONE BulletAttack with 3 pellets (0-4 deg) at state entry; the builder spaced 3 shots over 0.6 s, as travelling 127 m/s bullets | measured volley -> one 3-pellet fan at entry; hitscan BulletAttacks / laser blasts are 340 m/s bullets |
| Wisp does not look like a wisp; worm fire only underground | resident SpEffect midst effects never draw | body particle systems are TAE 96 effects on every clip (clip length + 0.25 s) |

Tools: `lab_test.sh` ANGLE=<deg> spawns off to the side (beams cross the view); traces are per-spawn numbered and
shared per file (two controllers clobbered one file before).

## Sixth pass: RoR2 reference lab + measured fixes (2026-10-11 evening)

Isolated modded RoR2 copy (`C:\GameMashups\RoR2RefLab`, BepInEx + RefLab recorder, see docs/REFERENCE_LAB.md);
15 recordings (beetle, golem, wisp, magmaworm, brother x approach / orbit / kite) -> data/reference/ror2/*.json; DLL
trace + tools/reflab/ror2/compare.py for the Nightreign side.

| Finding (measured) | Fix |
|---|---|
| Walk clips drift a full stride ahead of the body and snap back (Golem 3.45 m / cycle; RoR2 keeps the chest within 0.4 m) | extractor removes RootT / RootQ from the pose; Beetle, Golem, Lemurian, Beetle Queen, Titan, Voidling re-extracted |
| Lesser Wisp attacks on the Weapon machine and keeps moving (94% moving while kited); import froze during attacks | non-Body attacks keep locomotion via per-direction moving clips (verified in game: "FireEmbers (moving back)") |
| Mithrix bash / slam interrupted at 0.5 / 1.2 s (`durationBeforePriorityReduces`) -> combos; import played 4 s each | `interrupt_after` + DLL interrupt (verified: bash -> slam -> slide chains in the log) |
| Mithrix slides 22 m in 0.3 s in four directions; import: forward only, heuristic distance | directional slide copies at the measured distance (verified: 8.8-9.2 m of the expected 10.4 m) |
| Golem aiming laser: thin red line muzzle -> aim point, width ramps 0 -> 0.02 m, strobes 30 Hz in the last 0.5 s; shot = instant blast at the locked point + tracer | not yet: still a static native beam (width from the C# default) - see open items |
| Lesser Wisp ember volley = one 3-pellet bullet, 2-3 hits in the same frame (5.25 each) | not yet: decide how a volley should register in Nightreign |

Compared in game (approach scenario): Beetle travel 1.41 m/s vs 1.21 expected, no position snaps; Golem 2.88 vs 2.40
(base) with one unexplained 35.8 m warp during a clap; Mithrix walking 7.07 vs 7.06.

Open (needs play test or a focused session): Mithrix froze after ~5 s in one run (IdleForLogbook at clip end, later
requests ignored, boss on top of the player); Golem laser visibility (harness camera looks along the beam); Wisp and
Magma Worm body fire (resident SpEffect FXR not visible: Wisp is a grey mask); Beetle lock-on / collision; worm
movement not yet compared in depth (RoR2 worm is procedural: 20 m/s segment chain, no root motion).

## Known limitations (honest)

- Most VFX are native FXR now; the overlay (no depth test) remains for beams to the live target, aim-point effects and
  the Dunestrider legs. Distortion shaders, noise, orbital velocity and sub-emitters are not converted.
- Animated bone scale (squash/stretch, Mithrix hammer) is dropped; aim layers (AimYaw/AimPitch) are not applied.
- Mesh replacements of skins (e.g. Mithrix phase-4 broken head armour) are not applied.
- Voidling leg stomps (separate leg state machines) are not reproduced.
- Code-driven dashes are baked as constant-speed root motion for a capped time, not RoR2's speed curves; a slide that
  RoR2 steers by the move input always slides forward.
- In-game checks are short agent spawn tests; the user's gameplay pass is the real verification.

## Validation (2026-10-10, offline only)

- All 19 entries (18 characters + Mithrix phase 4) built and installed: `mod/chr/c8200..c8370`, `bosses/RiskOfRain2/*`.
- Regulation rebuilt: 1703 import rows from 39 models (DS1 + Sekiro + RoR2) on the frozen base.
- DLL registry check: 422 definitions, 66 spawnable, none blocked; controller unit tests 2/2; validate_roster --assets passes.
- Audio: every character has resolved Wwise events; unresolved: Void Jailer 13, False Son 6, Grandparent 3, others <= 1.
- NOT verified in game: model appearance, animation playback, hit detection, projectiles, phases, effects.

## Next steps

1. User gameplay pass (Boss Lab -> Risk of Rain 2 section). Logs: `logs/bosslab.log` (`ai:` / `combat:` lines).
2. Tune in data/ror2_roster.json (`attack_overrides`, `hp_scale`, `hover_m`, `model_scale`) and rebuild one model:
   `tools/.venv/Scripts/python.exe tools/ror2/build_ror2_enemy.py <key> --install`, then
   `tools/.venv/Scripts/python.exe tools/convert/build_sekiro_regulation.py --install` (never while Nightreign runs).
3. Re-extract only when extractor code changes: `tools/ror2/ror2_extract.py <key>`.

## 2026-12-14 (Codex): owner polish, staged only

Preserved the earlier `ror2` / `ror2-heavy` worker changes. No games or reference labs launched, no installs,
no `src/` edits. Receipts: `extracted/ror2/polish_audit/`.

- **Templar head muzzle:** built FLVER dummy 104 attaches to `CannonBase`, as expected. The actual defect was in
  generated `ror2.json`: native hitscan used 104, but `MinigunFire` flashes/tracers and `MinigunSpinUp` charge used
  fallback **Head 107**. Those states have no parsed ChildLocator muzzle. Explicit roster `muzzle: Muzzle` on both
  states now aligns charges, flashes, tracers and hitscan at 104. No dummy geometry was moved.
- **Imp Overlord circle drift:** source turn rate 40 deg/s with the port's heading-locked moving gestures gives
  the sideways arcs identified in `ror2-heavy`. Added controller support for existing roster `turn_speed_deg` and
  set this character to 180. This compensates for the port's motor/facing coupling; it is not the source turn rate.
  Generated controller verified at 180; the owner's movement retest remains necessary.
- **Jellyfish dark facets:** exported normals have lengths 0.999994..1.000006, and vary smoothly across triangles;
  no evidence for replacing/smoothing the source mesh. Source `matJellyfish` enables `_FEON=1`, power 2.8, boost 1,
  `texRampTritoneReversed`; the body exporter omitted that shader function. Opt-in `bake_fresnel_average` now bakes
  the source formula's angle-averaged albedo multiplier in linear light (RGB gain 1.5865/1.5856/1.6384). Original
  normals/normal texture retained. **Partial:** this static brightness adaptation does not reproduce the moving
  Fresnel rim or prove the owner's black-facet complaint resolved. Native shader/lighting parity and owner look
  remain open. It does not invent an emissive map (`_EmPower=0` in the source).
- **Imp intermittent particles:** configured flash/blink references resolve to extracted source effects; no clear
  additional static cause found. Left unchanged, including the earlier worker's runtime effect-lifetime fixes.

Re-extracted Jellyfish; staged builds: `c8390-20261214-191039`, `c8260-20261214-190820`,
`c8290-20261214-190831` under `extracted/ror2/build/`. All finish staged with zero dropped clips. Overlord uses
the builder's existing skeleton-compendium fallback on retarget (second attempt succeeds). Existing checks:
`test_ror2_import.py` 7/7 and `test_ror2_fx_bake.py` 4/4 pass. Soulstruct's external log path is sandbox-denied;
offline runs redirected only that log via `extracted/tooling/polish_python/sitecustomize.py`.

Coordinator install, game closed: `bash tools/ror2/rebuild_all.sh jellyfish claybruiser impboss`.
Jellyfish extraction is already done; rebuild_all does not re-extract models. This task adds no DLL change or new
controller contract; retain the earlier workers' DLL/full-native install requirements. Group owner retests for all
three (muzzle alignment, Overlord chase/gestures, Jellyfish appearance); no agent gameplay verification performed.

## December 18, 2026 ground chase and Clay Templar

- Ground chases now cap commanded speed by remaining stopping distance and heading alignment. Forward gestures previously overrode the chase hold and drove around the player while turning. Keep flying, swimming, strafing and root motion separate. The previous Imp Overlord trace ended with multiple roughly 110 degree arcs per FireVoidspikes attack. In logs/chase18_impboss.jsonl the three FireVoidspikes segments turned under 3 degrees each and two closed from 9.2 to 3.7 and 8.3 to 2.7 m. Earlier tuning also raised the turn speed, so this is a comparison across builds. See logs/fights18.log for damage and Lemurian bites. The Templar in that log still had its old size.
- Pinned Clay Templar c8260 to player height. Measured mesh extent went from 6.63 to 1.75 m, capsule radius from 1.92 to 0.507 m and height to 1.603 m. The build checks the actual cached mesh against pinned height. Re-extract when changing a pin. Minigun effects and hits use the animated muzzle 104, with the head at 107. Original data under backups/templar18. Rebuild c8260-20261218-122736, death mist patched, balance-20261218-122908 preserves 6,191 encounters with seed 201030. Eight import tests, ten CTests and registry passed.
- logs/ror2_heights18.csv compares extracted rest extents with roster entries. Extents include the full mesh, including appendages. Most rows use uniform_scale and ignore height_m. Legacy notes printed the roster value even for those rows.
- Resized Templar in m16 recorded 32 hitscan contacts and five blast contacts across the test spawns (logs/fitfight18.log), including 11 and 16 damage. The initial resize exposed an overbright body. The generic flow-map branch had baked the lava shader into clay. Restricted the lava bake to magmaworm and restored the prior diffuse/normal material on the resized mesh. Installed model and both texture bundles from c8260-20261218-123307 after comparing the full spec, controller, effects data and animations. Death dummies reapplied, package verified. Final material checked offline only. Future builds report measured rest height.

## December 18 afternoon roster rebuild

The installed roster uses each model's reviewed rest height. The uniform 0.96 setting and skip list are removed. The player-height targets are 1.75 m for Templar and Lemurian. Beetle is 1.0 m for visibility and faster movement after feedback that 0.55 m was too small. Grandparent uses its own capsule at the smaller scale again. Mithrix, its hurt form and False Son retain their reviewed heights. Rest height means the total mesh extent, including appendages, rather than the actor's height in every pose.

- Installed 19 changes in addition to the Templar. Six were re-extracted with the hover or procedural gait logic. Thirteen came from uniform rescaling of the local source conversions, including skeleton translations, spline bounds and static positions, root motion, sockets, clips, dummy tracks and melee boxes. Build from source with ror2_extract.py for future roster changes. The builder checks cached heights before installation.
- The resized Imp Overlord has a 4.5 m pound and 5 m blink blast. The destination flash fires at impact. Worm breach blasts are 6 m, and its lava shader remains enabled. Elder Lemurian starts its flame at phase entry with 0.45 seconds before damage. Void Jailer only pulls after its current Capture2 projectile makes contact. A dodge or an older projectile cannot activate the pull. The source capture projectile still has no persistent tether graphic.
- The package installer retained seed 201030 and 6,191 encounter choices. Receipt balance-20261218-125911. See logs/ror2_heights_after18.csv for all 23 measurements, logs/install_fit18.log for staged builds and death effects, logs/roster_tests18.log for 12 tests, and logs/ctest_fit18.log for 10 CTests. Prior extractions, spec copies and registry inputs are under backups/ror2_fit18. The character package installer also wrote per-build backups under backups/ror2_roster.

## December 19 movement retest

The first Beetle chase used to wait for an attack to set its heading. Initialize the heading from the actor yaw or target direction on the first non-motor movement tick. The controller tests cover startup and braking at 30, 60 and 120 fps. All 10 CTests passed in logs/heading_tests18.log.

In m16 the Beetle closed from a 4.40 m gap to 2.21 m in one second and 0.52 m in two seconds, then landed five headbutts. The Golem registered three laser contacts and two damage events. The Magma Worm hit three times for 34 each. Its lava glow is visible in logs/test_ror2.magmaworm_2.png, but the breach cloud looks flat and dark in the first shot. The Queen summoned Guards that closed and hit for 58. See logs/heading_fights19.log. Templar clay is visible in logs/test_ror2.claybruiser_1.png from the previous run.

Jellyfish crossed the player, reached a 3.21 m gap and turned back to 0.85 m in one second. All three novas dealt 72 each in logs/heading_fights19.log. The bell still appeared black in logs/jelly_before19.png even though the sampled albedo averaged roughly 195/208/211 over its vertices. The second test uses a static ambient reflection approximation through the additive texture slot, derived from 4% of the source Fresnel contribution. The original disabled emission texture remains off. This is a lighting approximation and cannot reproduce the moving rim. The installed texture uses the decoded albedo from the previous build. Fresh extractions use the same calculation before compression. Original character and textures are in backups/jelly19/prior.
The m16 retest shows the pale blue bell in logs/jelly_after19.png. Some facets remain visible during the nova in logs/test_ror2.jellyfish_2.png. Damage remained 72 per nova.

## December 22 boss music

RoR2 teleporter bosses have no theme of their own: the stage's `SceneDef.bossTrack` plays with `bossStatus=alive`.
`tools/ror2/stage_bosses.py` reads which stage lists which boss. Eight bindings were added with
`tools/poopreign/build_music.py --only <ids>`: titan and beetlequeen Song05, clayboss and lemurianbruiser Song22, impboss
and magmaworm Song16, grandparent Song23, voidjailer DLC1_Song10. The other 151 bindings are unchanged. Decoded and
installed, not listened to. The "UNASSIGNED" note in docs/POOPREIGN_INTEGRATION_AUDIT.md predates this.

## 2026-12-23 Daybreak Voidling, Mithrix and False Son (Codex)

Daybreak only, staged under extracted/daybreak/ror2, no install or gameplay. See .agent-reports/ror2.md for the three audits, integration diff and exact checks. Regenerate with tools/ror2/stage_daybreak_raids.py --effects and validate with tools/ror2/check_daybreak_raids.py. The lead must include the stream and merge raids.json status and night in the builders (tools/ror2/daybreak_lead.patch). Standalone remains unchanged.

SkillDef baseMaxStock is not a count of complete casts. SkyLeap consumes all five, Tainted Offering all three and both club variants and Lunar Rain both stocks. MiniVoidRaidCrabBodyPhase2/3 gain Vacuum under 40% of each phase, Gravity Bump and Ward Wipe belong to the full body. Clip 3042 dummy 400 never rotates on its own. Staged muzzle/end tracks now rotate twice and share the sweep with collision. Mithrix gets a contextual ultimate and real passive stack theft/return. False Son has a staged Night 2 entry and distinct Gaze Plus. Open items include Lunar Chimeras, full environment and shrine mechanics, precise cover and live damage/visual/audio checks. Private build and 13/13 CTest passed.
