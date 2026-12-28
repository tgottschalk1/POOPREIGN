# RoR2 effects and animation diagnosis

Audit begun 2026-11-04, completed 2026-11-05. Owner requested diagnosis and a
repair-ready handoff. No import rebuild, DLL build, installation or game launch
was performed. The rune-reward work and all other rosters were left in place.

The current pipeline converts selected Unity data into a smaller representation;
it does not reproduce Unity's renderer or Animator. Several losses are deliberate
approximations, but there are also concrete exporter bugs. These are separable
problems with specific repair points, not one general engine incompatibility.

## Evidence and scope

- All 22 active roster keys inspected, including injured Mithrix; False Son
  remains shelved. Source files were read from the owner's installs/caches only.
- **220/220 installed file checks match** the latest installed build receipts:
  character archives, effect binders, animation metadata and controller/VFX JSON.
  Reinstalling those same builds will reproduce the same deficiencies.
- **146 character/effect references** from the actual installed FX jobs, including
  body effects. Counts deduplicate duration/scale variants of a job and exclude
  inactive IR subtrees. Shared effects on different characters count separately.
  This denominator differs from the older string-reference audit; changes from
  its counts must not be interpreted as fixes or regressions.
- Current source bundle inspection matches 528 particle/effect-node records by
  hierarchy suffix. Shared dependency bundles are not all traversed, so confirmed
  source-to-export mismatch counts are lower bounds, not complete coverage.
- **7 timing/import checks + 4 mesh-bake checks pass**. These check sampled clip
  clocks, selected state schedules and projected mesh bakes, not full Unity pose,
  particle simulation, shaders, interruption behavior or visual equality.
- Reproducible inventory and numeric probe:
  `tools/ror2/fidelity_diagnostics.py --source`. It writes local metadata only to
  `extracted/ror2/fidelity_audit_20261104/inventory.json` and two assembly scans.
  `body_shader_cross_version.json` in that directory additionally records the
  targeted old/new material comparison. None of those source-derived artifacts
  are committed or needed at play time.

## Concrete exporter and configuration defects

### E01 — World-space particles are exported in local space

**Cause:** `unity_fx.py:496` reads `InitialModule.simulationSpace`, then top-level
`simulationSpace`, then defaults to zero/local. The actual serialized field in
the inspected RoR2 particle systems is **top-level `moveWithTransform`**. Neither
queried field exists in those source records. Unity's own editor maps that field
to the Local/World/Custom selector. See
[Unity's field mapping](https://github.com/Unity-Technologies/UnityCsReference/blob/master/Modules/ParticleSystemEditor/ParticleSystemModules/InitialModuleUI.cs#L160)
and [simulation-space semantics](https://docs.unity3d.com/ScriptReference/ParticleSystem.MainModule-simulationSpace.html).

**Confirmed impact:** 141 world-space source emitter records with usable IR
materials/render modes, across 19 characters, are marked local in installed job
IR. Some also suffer the separate one-shot deletion in E02; these are overlapping
diagnoses, not additive counts of independently visible particles. Examples: Magma Worm body
fire/burrow dust, Titan warning/fist particles, Void Jailer dart/charge particles,
Lemurian fireball flames, Mithrix ground-wave dust. World trails and debris can
move/rotate with the carrier instead of remaining behind it.

**Fix:** export the actual enum, handle custom simulation transforms explicitly,
and preserve that ownership through `ParticleAttributes.attachment`. The native
builder already has local/world branches; the missing information is upstream.
**Acceptance:** a moving/turning source emitter leaves the same world-space
particle history after birth, while a local emitter continues following its owner.

### A01 — Animated scale is discarded before animation compression

**Cause:** `Rig.nr_locals()` in `ror2_extract.py:132` normalizes every world matrix's
columns before reconstructing local tracks. That removes animated scale along
with static unit/armature scale. `additive_over()` at line 1124 and the override
compositor also keep the base scale rather than applying the animated scale delta.

**Evidence:** cached metadata flags >1% scale change in **125 of 653 clip records,
on 16 characters**. Examples: Titan FireFist 0.711 / RetractFist 0.648; Imp
DoubleSlash override 0.804; Vagrant PostNova 1.573; Voidling Flee2 0.841; Mithrix
SmashForward 0.763. These values are maximum deviation of a determinant-derived
world-scale ratio, not direct screen-space size errors. They include auxiliary
bones, and volume-preserving nonuniform scale can evade this metric altogether.

**Independent probe:** `[2, 0.5, 1]` becomes `[1, 1, 1]` through `nr_locals()`, while
the existing Havok encoder round-trips `[2, 0.5, 1]` correctly. The loss occurs
before encoding; the encoder is not inherently limited to unit scale. Child
translations retain some consequences of source scaling, so simply restoring
scale without revisiting the bind-space conversion could double-apply parts of it.

**Fix:** separate static rest/unit normalization from animated relative scale,
including additive reference-scale ratios. Validate skinned vertices and anchors,
not just bone positions. **Acceptance:** compare source and converted skinned
poses over the full attack/death cycle after accounting for approved body size.

### E02 — One-shot particles inside projectile ghosts are silently discarded

**Cause:** `fxr_build.mjs:106` returns immediately for a non-looping particle system
when the job is persistent. Projectile ghosts/tracers are persistent jobs. The
branch does not add a skipped-part diagnostic.

**Confirmed impact:** 12 otherwise renderable emitter records: Titan PreFist dust
(1), Mithrix SunderWave infection/dust/water (3), Voidling triple-beam rings/small
particles (5), Void Jailer dart flash (1), Beetle Guard Sunder initial spikes/dust
(2). A ghost can need both a once-at-spawn burst and continuous emitters.

**Fix:** retain finite emitters inside the owner-terminated root, emitting them
once per ghost creation. **Acceptance:** initial flash/rings occur once, continuing
particles last for the projectile, and both terminate when their owner ends.

### E03 — Effect anchors lose source orientation

**Cause:** `build_ror2_enemy.py:955` replaces the forward/up vectors of every dummy
100–299 with fixed vectors before model conversion. This was an aiming workaround
for native NPC bullets. It also changes anchors used by attached effects.

**Evidence:** 208 source anchors differ by more than 5 degrees; 25 are explicitly
referenced by installed effect events. Examples include Imp SwipeRight (~91°),
Greater Wisp MuzzleLeft (~90°), and Titan's fist anchors. Camera-facing sprites
may hide the change; oriented emitters, rings, slashes and beams may not.

**Fix:** separate bullet-alignment anchors from source-oriented VFX anchors. Check
the transformed orientation in the built FLVER; do not restore the old bullet
aiming defect. **Acceptance:** the same local-space slash/cone/beam points along
its source bone axes throughout the attack, with correct projectile targeting.

### A02 — Voidling head-spin support exists but is not configured

`ror2_extract.py` supports `scrubbed_layers`, and `ror2_controller.py:397` can select
those composites. However, the current Voidling roster has **no `scrubbed_layers`
entry**, and its extracted `composites.json` has an empty `scrubbed` table.

The installed SpinBeamAttack uses clip 3041, `FireSpinBeamLoop (loop for 8s)`, plus
the roster's `kind: spin, amount: 2` effect. `Ror2Controller::RunEffects()` rotates
the **entire actor**, linearly, rather than scrubbing the head's animation using
the source revolutions curve. This is not a double-spin diagnosis: the promised
head-spin bake is inactive in these artifacts. Older comments describing that
support must not be treated as evidence that it was configured or installed.

**Fix:** capture the correct build's head/eye normalized-time curve, configure the
scrubbed layer and its bone mask, and remove the whole-body substitute only once
the beam's visual and damage endpoints follow the same head motion. **Acceptance:**
head, body, eye direction and beam contact point match independently over 8 seconds.

## Missing rendering and animation behavior

### E04 — Important body-shader features never enter the model export

The body-material exporter at `ror2_extract.py:803` carries albedo, normal,
ordinary `_EmTex` emission, culling and cutout. It does not carry the source's
flow-emission or Fresnel-ramp programs into the native material.

Two specific owner-visible examples are confirmed in **both** the older RefLab
assets and the current Steam assets, so these findings are not just version drift:

- **Magma Worm:** `matMagmaWorm` has `_FlowmapOn=1`,
  `_FlowEmissionStrength≈4.61`, `_FlowSpeed≈13.86`, flow/height/ramp textures, and
  `_EmPower=0`. The exported material uses `texMagmaWormDiffuseOff` with
  **`emissive: null`**. Its flowing luminous magma surface is absent independently
  of the added fire particles. Adding more particles alone cannot restore it.
- **Jellyfish:** `matJellyfish` enables `_FEON=1`, a Fresnel ramp and
  `_FresnelPower≈2.8`. The export contains plain diffuse/normal and no emissive
  texture. Its view-dependent rim/glow is absent. The inspected source material
  does not justify repeating the older blanket claim that this is merely an
  unsupported transparent material.

**Fix:** reconstruct these specific shader functions using reviewed native
materials/features, then address remaining particle differences. A static emission
bake is an intermediate approximation for flow and cannot reproduce view-dependent
Fresnel. Unity shader binaries themselves are not a native Nightreign material.

### E05 — Cloud Remap, distortion and 3D effect meshes are approximated or omitted

- **435 part observations:** Cloud Remap colour is looked up once during texture
  baking (`unity_fx.py:242`); scrolling cloud noise becomes a static modulation.
  The native effect uses alpha-threshold erosion and an adjusted alpha curve
  (`fxr_build.mjs:130`). The original shader's per-frame ramp lookup and colour
  evolution therefore cannot remain identical through fading/noise motion.
- **32 part observations:** distortion materials are explicitly skipped
  (`unity_fx.py:218`). Their contribution is absent, not merely lower resolution.
- **180 mesh-part observations:** real mesh geometry becomes projected sprites,
  shell/chunk silhouettes, or special straight beam quads. Even the improved
  crescent/ring bake remains a projection; volume, parallax, lighting, per-axis
  size and behavior from other camera angles are lost. Dunestrider alone has 31
  such observations. Three textures remain downscaled; resolution is not the
  dominant general explanation after the 512-pixel change.

**Fix:** retain original geometry/UVs and shader inputs in the IR, distinguish
actual 3D particles from inherently flat meshes, and validate a native model/
distortion path before replacing projections. The installed FXR library already
exposes `Model`, `RichModel`, `Distortion`, `MultiTextureBillboardEx`, `Tracer` and
other actions that this builder does not use. API availability is a promising
route, not proof every action/resource layout already works in Nightreign.

### E06 — Particle motion, geometry and emission are simplified

Current installed-job exposures include:

| Source behavior | Current conversion | Part observations |
|---|---|---:|
| Distance-based emission | Extracted `rate_distance`, never consumed | 14 |
| Orbital / radial velocity | Extracted, never consumed | 21 / 28 |
| Spatial noise | Random direction changes, not the source noise field | 48 |
| Particle ribbons | A straight streak, or omitted for mesh particles | 8 |
| Mesh emission surface | Bounding box | 18 |
| Hemisphere emission | Full sphere | 23 |
| Partial shape arc | Arc ignored | 6 |
| Emission-rate curve | One mean rate over the emission window | 27 |
| Random burst count/probability | Rounded expected count, minimum one | 17 |
| Textured LineRenderer | Straight untextured quad; interior points discarded | 16 (3 with interior points) |
| `simulationSpeed != 1` | Some clocks scaled, movement/window incomplete | 4 |

The source-bundle subset also confirms enabled modules with no IR representation:
rotation-by-speed (55), particle collision (27), sub-emitters (20), particle lights
(10), and triggers (5), among renderable matched nodes. These are character/effect
observations, not globally unique asset counts. Some source features exist in
extractor code but have no active exposure here; they should not be promoted to
primary explanations just because the code can lose them.

Code: `unity_fx.py:470`, `fxr_build.mjs:77`, `:165`, `:193`, `:231`, `:294`.
For the partial simulation-speed case, the source emits/moves on a scaled
simulation clock; the builder divides particle lifetimes and adjusts emission
rate but leaves several movement/window quantities on the unscaled clock.
Voidling's `Glows` (3x) and `MuzzleRayParticles` (2x) are concrete examples.

**Fix:** preserve the missing parameters first; use equal-distance emitters,
native acceleration/forces, real ribbon history and keyed emission where supported.
The FXR library has `EqualDistanceEmitter`, `ParticleAcceleration`, `TurbulenceForce`
and collision actions worth testing. Native noise equivalence still needs measured
trajectories; replacing one approximation with another is not an exact port.

### E07 — Body effects restart with clips instead of owning a character lifetime

`ror2_fxr.py:305` generates a finite effect for each clip, lasting that clip's
duration plus 0.25 seconds, and starts it through TAE 96 at time zero. There are
9 resident attachment entries for Magma Worm, 3 for Grandparent, and others for
wisps, Titan, Imp Overlord, Dunestrider and Vagrant.

This guarantees a new emitter history at clip entry. Intrinsic particle tails
extend beyond the emission window, so neighboring clips can overlap. An early
interrupt is not represented as the source object's disable/detach lifecycle by
this scheduling scheme. The exact visible density/continuity error still needs
an interruption capture; it was not measured live in this audit.

**Fix:** character/state-owned persistent effects with explicit start, stop,
detach and clear semantics. Preserve the verified external termination path used
for projectiles. **Acceptance:** idle/run/attack transitions and interrupts do not
restart body fire, stack old copies, or leave charge effects after cancellation.

### A03 — The original Animator graph is reduced to clip selection and composites

`parse_controller()` at `ror2_extract.py:1317` keeps state names, speeds, clip lists
and additive flags. It drops transition conditions/durations, layer weights and
skeleton masks, synchronization, most parameter-driven timing, and blend-tree
geometry (the exported blend position is literally `None`).

The gesture exporter bakes over just idle and forward run, at full contribution,
using the first frame as the additive reference. It does not recreate the full
runtime layer state. AimYaw/AimPitch exist in cached controllers for 18 characters;
there is no generic equivalent applying their live pose blend to the imported rig.
Jellyfish's Pivot layers, tail/crouch/turn/weapon layers need separate review too.
Body yaw tracking is not a substitute for head/torso aim blending.

Locomotion is selected by clip-name heuristics and four cardinal directions
(`ror2_controller.py:565`; `ror2_ai.cpp:473`), rather than evaluating the original
continuous blend tree. Moving gesture composites use a forward-run base even when
the actor strafes. Source footfall phase, blend weights and transition timing are
not preserved by an on-demand full-body animation request.

**Fix:** export the missing graph/mask/reference-pose information; reproduce the
layers required by each actor, with direction/phase synchronization. **Acceptance:**
sample a continuous movement circle plus aim elevation and attack interruption;
compare bone/anchor matrices, not just selected clip names and attack duration.

### A04 — State clocks, motor adaptations and procedural poses differ

- `StartStep()` calls `RequestAnimation()` but its return is not used to gate
  step progression; `stepTime_` advances on DLL time (`ror2_ai.cpp:210`, `:445`).
  Native TAE events follow animation time while controller effects/step changes
  follow this other clock. Clock drift/rejected requests are possible; their
  contribution to the owner's exact visual cases remains unmeasured.
- Contact guards deliberately end blinks and moving gestures early
  (`ror2_ai.cpp:458`, `:462`). They solve Nightreign collision problems but can
  truncate recovery/poses relative to RoR2. Motor movement is baked into clip root
  motion and uses measured/fallback dash assumptions, not the source live motor.
- **Magma Worm** has designed sine/dive/leap clips in `ror2_worm.py`; its original
  body follows the live head's delayed path. There is no complete source body
  animation asset to transfer. Steering/segment history must be reproduced to
  approach the original motion.
- **Clay Dunestrider** legs are skinned tubes along a rest-pose Bezier, driven by
  reference foot bones (`ror2_extract.py:218`), rather than runtime source feet,
  Bezier control points and terrain placement. This is another real substitute.
- Extraction is fixed at **30 Hz**. Matching current source clips are authored at
  60 Hz for 17 roster keys. Downsampling/linear spline encoding can lose short
  features between samples, though source-version drift complicates interpreting
  current clips against old caches. This is secondary to demonstrated scale/layer
  loss; numeric codec round trips do not show that all original frames survived.

**Fix:** observe request acceptance and actual animation phase, preserve the
source's cancellation rules independently of physics adaptations, and implement
the procedural systems as such. Capture before making another timing tweak.

## R01 — Source version alignment is also broken

The cached IL scan has 1,661 entity-state types and is **identical** to a fresh scan
of the isolated RefLab's older RoR2.dll. The current Steam DLL has 2,305 types:
561 shared types differ, 647 are new, and 3 cached types disappeared. Some changes
are unrelated DLC/damage plumbing; not every changed class establishes a visible
regression. The inventory identifies changed types reachable from each actor's
cached skill chains instead of blaming every changed type on every character.

The source DLLs have different SHA-256 hashes:

- Steam: `48f2758cccbe1a5e…` (7,759,872 bytes).
- RefLab: `0497a902a7aaf3c9…` (5,888,512 bytes).

The FX catalog cache stamp matches the current Steam catalog, while the clip/model
caches generally predate that FX refresh. The system therefore combines an older
gameplay/animation/reference baseline with newer effect assets. Voidling's current
`animVoidRaidCrab` has 20 layers; the cached controller has 9. Fresh assembly scans
also show new current spin-beam transform/distance logic absent from the cached
scan. This is concrete provenance drift, not a reason to discard valid old-build
captures or assume all old-state timings are wrong.

**Fix first:** select one source build, align RefLab and extraction with it, and
record assembly/bundle hashes, clip identity and capture version in every receipt.
Re-extraction alone does not repair the representation losses above. Keep the
owner-approved sizes and intentional gameplay adaptations explicit.

## Per-character repair map

Numbers are source-feature observations in installed jobs, not a visual-quality
score. World→local is the partial raw-source match lower bound; zero does not
prove absence in shared dependency bundles. Scale is the existing >1% proxy.

| Roster key | Confirmed world→local | Scale-loss clips | Mesh parts projected | Cloud remap | Distortion omitted |
|---|---:|---:|---:|---:|---:|
| lemurian | 2 | 3 | 5 | 17 | 1 |
| beetle | 0 | 0 | 3 | 4 | 1 |
| golem | 3 | 1 | 5 | 14 | 1 |
| wisp | 2 | 0 | 3 | 15 | 0 |
| greaterwisp | 3 | 0 | 6 | 14 | 1 |
| lemurianbruiser | 2 | 16 | 4 | 20 | 2 |
| claybruiser | 5 | 2 | 6 | 22 | 2 |
| titan | 19 | 2 | 13 | 33 | 2 |
| beetlequeen | 3 | 4 | 5 | 18 | 4 |
| impboss | 9 | 14 | 9 | 29 | 4 |
| clayboss | 8 | 5 | 31 | 32 | 0 |
| grandparent | 9 | 0 | 15 | 31 | 1 |
| brother | 8 | 5 | 12 | 28 | 3 |
| vagrant | 8 | 9 | 18 | 32 | 2 |
| magmaworm | 24 | 1 | 5 | 8 | 1 |
| voidraidcrab | 6 | 29 | 14 | 41 | 2 |
| voidjailer | 13 | 4 | 5 | 23 | 1 |
| brotherhurt | 9 | 19 | 5 | 23 | 0 |
| parent | 3 | 0 | 4 | 10 | 1 |
| jellyfish | 0 | 8 | 2 | 8 | 0 |
| beetleguard | 5 | 0 | 9 | 6 | 1 |
| imp | 0 | 3 | 1 | 7 | 2 |

Character-specific starting points:

- **Magma Worm:** E01 + E04 + E07, then its procedural body (A04). Missing surface
  flow emission and missing world particle history are distinct fire problems.
- **Voidling:** A01 + A02 + A03, then ghost one-shots, beams, missing sub-emitters
  and simulation-speed handling. Do not try to tune the whole-body spin to imitate
  a parameter-scrubbed head.
- **Imp:** A01 + A03 + E03. The DoubleSlash arm scale and swipe orientation are
  concrete omissions even though its corrected 1.2-second timing test passes.
  Whether they explain the historical zero-damage result still needs a hit/pose
  capture; that combat failure was not reproduced here.
- **Titan:** E01 + A01 + E02: warning/fist particle history, fist scaling, and the
  discarded initial warning dust. This does not prove the old eruption-hit issue
  is fixed or has only one cause.
- **Dunestrider:** A01 + E01 + E05, with procedural leg reconstruction (A04).
  Many shatter parts remain projections, not a transferred 3D destruction effect.
- **Jellyfish:** E04 + A01 + A03: Fresnel body appearance, scale changes, and Pivot/
  Swim layering are separate issues. More particles will not fix its material.
- **Mithrix:** A01 + A03 + E02 + R01: pose scale/blends, missing ground-wave
  particles, and explicit source-build alignment before further attack tuning.
- **Void Jailer:** E01 + E06 + E02: 13 confirmed rendered world/local mismatches,
  orbital/radial motion loss, and discarded dart flash.

## Repair order and completion criteria

1. **Pin reference provenance and build a pose/effect capture baseline.** Existing
   RefLab notes say bodies were invisible in its FX screenshots. Its recorder
   captures Animator layer/clip weights but not generic per-bone pose matrices;
   only the worm gets explicit bone-position sampling. Extend that recorder and
   restore visible source-body captures before using screenshots to certify poses.
2. **Repair E01 and A01**, with targeted export/skin regression checks. They are
   demonstrated data-loss bugs with broad impact and do not require inventing
   replacement art. Then restore E02's ghost one-shots and separate E03's anchors.
3. **Repair the major actor-specific gaps:** Worm flow emission, Jellyfish Fresnel,
   Voidling head-spin configuration. Validate them before another full-roster build.
4. **Restore controller layers/blends and FX lifetime ownership.** Test moving
   attacks, direction changes, interruptions, death and phase hand-offs.
5. **Expand native FX representation** for 3D meshes, distortion, real ribbons,
   emission curves/distance and the source particle modules. Prototype native
   actions with one known effect; passing serialization alone is insufficient.
6. **Then address residual pixel/behavior differences:** camera, lighting, tone
   mapping, particle random seeds, source noise, collision and procedural motion.

For a representative attack, retain a source/converted contact sheet over the
whole timeline with the same source build, normalized body size, viewing angle,
state/clip phase, aim and particle seed where possible. Measure skinned landmark
error, emitter orientation, world/local particle trails, event counts, emission
envelopes, colour/brightness and cleanup after interruption. Exported bytes,
successful launch and one attractive screenshot establish different things.

Deliberate adaptations remain separate: approved character sizes, global
projectile speed scale 0.85, added large-area telegraph rings, modified damage/tick
balance and collision accommodations. They should not be silently undone as part
of a fidelity repair. The residual overlay renderer is globally scoped and only
loaded by Boss Lab, but **this audit found zero remaining overlay skill events or
body residents in the active installed configs**. That architecture is a latent
future limitation, not an established explanation for these current effects.
