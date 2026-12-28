# Import architecture: movement, effects, materials (shared by every imported game)

Written 2026-10-11 after the Risk of Rain 2 test report (rubber-banding, gliding, sinking through floors, players
shoved through walls, poor / placeholder effects, flat materials). These are the rules every importer follows; the RoR2
pipeline (tools/ror2/) is the reference implementation.

## 1. Who owns a character's position: the engine, always

**Root cause found in the RoR2 test log (logs/bosslab.log, 2026-10-11 12:41-13:08).** The RoR2 controller (src/lab/ror2_ai.cpp)
moved bodies by writing `CSChrPhysicsModule +0x70` every frame. That write is a warp of the Havok character proxy:

- the proxy loses its ground support each frame. Measured: the Beetle sank 0.03 -> 1.5 -> 3.8 m below the player and then
  fell 720 m; the Lemurian ended 1.3 m under the floor with the player 0.9 m above it;
- a warp into another capsule is resolved by Havok's depenetration, which shoves the *other* body out with no regard for
  walls (the player pushed through walls, player standing on a sunk Beetle). The DLL also wrote the *player's* position
  for attack forces (push effects), straight through walls;
- the visible model and gameplay-side positions (lock-on point) were updated at different times, so the white lock-on
  dot trailed the body and positions snapped back;
- travel speed was RoR2's absolute speed x 0.85 while the bodies were shrunk (Beetle 0.21x): the Beetle glided at
  5.1 m/s with legs animating 1.1 m/s, Voidling 38 m/s, Mithrix / Elder Lemurian / Imp Overlord 11-13 m/s.

Sekiro and DS1 imports never had these symptoms: they move by **animation root motion**, which the engine feeds to the
character controller (collision, slopes, ground, other characters). Rule:

| Concern | Owner | How |
|---|---|---|
| Translation | engine | root motion of the playing clip (hkaDefaultAnimatedReferenceFrame) |
| Rotation | DLL controller | yaw toward the target / travel at the source's turn speed (orientation write; no warp) |
| Which clip plays | DLL controller | forced event-slot requests (Event2xxxx CMSGs) |
| Knockback on the player | engine | AtkParam `knockbackDist` (from the source's force: v = F / m, d = v^2 / 2a) |
| Teleports (blink skills) | DLL | one warp per use, onto the target's ground height - never per frame |

Sources whose locomotion clips play in place (Unity character motors, most games with code-driven movement) get root
motion **baked at build time** (tools/ror2/ror2_controller.py `set_root_motion`):

- travel speed = source move speed x the body's size factor (legs and travel agree at any import scale);
- playback rate = the source animator's state speed x its multiplier parameter (RoR2 `walkSpeed` = move speed;
  `mainRootPlaybackRate` bodies keep the clip's own root motion);
- one clip per direction (forward / back / left / right) and per movement variant the AI uses (input scale, sprint);
  a direction without its own cycle makes the controller turn the body and run forward;
- gesture-while-running composites get forward root motion; code-driven dashes (slides, sprint bashes) become root
  motion of the step's clip for the dash time.

The DLL (ror2_ai.cpp) refuses a ror2.json without `"root_motion": true`; tools/validate_roster.py flags it too.
Capsules have a floor of 0.3 m radius / 0.9 m height (a 0.15 m capsule was stood on and pressed into the floor).

## 2. Effects: source effect data -> native FXR, not overlay sprites

The RoR2 effects used to be ImGui overlay quads: no depth test (visible through walls), alpha-only blending, drawn a
frame apart from the scene (lagging), 128 px sprites, particle systems reduced to "start values", and projectiles
simulated separately from the gameplay bullets. Replacement pipeline (generic: only the first step is Unity-specific):

1. **Effect IR** - tools/ror2/unity_fx.py reads an effect prefab completely: every GameObject transform, ParticleSystem
   modules (main, emission + bursts, shape, velocity / limit / force, colour / size / rotation over life, texture sheet,
   noise, trails), renderer mode (billboard / stretched / horizontal / vertical / mesh), LineRenderer, TrailRenderer,
   Light, and RoR2's timing scripts (DestroyOnTimer, ObjectScaleCurve, AnimateShaderAlpha, LightIntensityCurve,
   EffectComponent.applyScale). Curves are evaluated as Unity does (Hermite with key slopes). Materials are baked to
   <= 256 px textures: Cloud Remap shaders keep the ramp colour with alpha = intensity (so fading is erosion, as in
   the source), additive / alpha / multiply blend from _SrcBlend / _DstBlend, tint + boost, mesh particles classified
   as plane / shell / rock chunk.
2. **IR -> FXR** - tools/fx/fxr_build.mjs (@cccode/fxr 32.1.0, Game.Nightreign, binary round-trip checked) maps the IR
   onto native actions: BasicNode + StaticNodeTransform (Unity's Z-X-Y euler order is FXR's), PeriodicEmitter per
   emission source, Sphere / Disk+CircularSpread / Cylinder / Box shapes, ParticleSpeed (+ dampening, gravity),
   BillboardEx (size / colour keyed over particle age, alpha-threshold erosion, texture sheet frames, blend modes,
   soft depth), QuadLine for stretched particles, Tracer for trails, PointLight with intensity curves, textured
   cylindrical billboards for LineRenderer beams. Each *use* of an effect is its own FXR at the scale of that use
   (body-sized vs world-sized, x blast radius for applyScale effects, looping systems bounded by the use's duration).
3. **Packing** - BC7 DDS in TPF format 102 (as Nightreign's own effect textures), 5-digit texture ids from a roster-wide
   registry (data/ror2_fx_textures.json: 98100..99999), `NrTool fx-pack-dds` -> mod/sfx/sfxbnd_<chr>.ffxbnd.dcx.
4. **Attachment** - state effects: TAE event 96 on the clip at the source time and dummy (follow unless the source leaves
   the effect in the world); projectiles: Bullet sfxId_Bullet / sfxId_Hit / sfxId_Flick (the visual *is* the gameplay
   projectile); persistent body effects: resident SpEffect (TAE 66 on every clip but death) whose SpEffectVfxParam
   midst effect is the FXR (one living copy, never stacked per animation).
5. The overlay remains only for what a static effect cannot express: beams that must end at the live target, effects
   placed at the aim point, Clay Dunestrider's ground-reaching legs (`"native": false` in ror2.json / vfx.json).

Known gaps: screen-space distortion materials are skipped; Unity noise, orbital velocity and sub-emitters are approximated
or dropped; velocity-over-lifetime combined with a start speed becomes a vertical pull; random texture-sheet rows use the
first row.

## 3. Materials

FLVER materials use Nightreign's AMSN family (tools/NrTool/Ds1Model.cs):

- C[AMSN] (albedo + normal; metallic map default) for opaque surfaces;
- C[AMSN]_e (alpha test) for source cut-out materials (Unity _EnableCutout) - previously drawn as solid cards;
- C[AMSN]_Glow[Int] with `C_AMSN__Glow_Int__snp_Texture2D_1_EmissiveMap` for source emission (RoR2 _EmTex x _EmColor x
  _EmPower baked in linear light) - previously dropped (unlit eyes, cores, magma);
- two-sided face sets for source materials with culling off (cloth, armour plates, wings) - previously back-face culled.

Albedo stays BC1 sRGB, normals BC7 (XY in RG). Source-shader looks that a plain albedo cannot carry (RoR2 Hopoo splat
maps, vertex colour tints) are baked into the albedo in UV space; dark albedos are lifted because the source lights them
with wrap diffuse + rim light that Nightreign does not have.

## 4. Measure the original (reference lab)

Since 2026-10-11 the source game is run as a live reference (docs/REFERENCE_LAB.md). Rules learned from it, for every
importer: remove extracted root motion from the pose (never bake it twice); concurrent state machines do not block
locomotion; honour interrupt windows; calibrate dashes and timings from measured runs; verify each import with the
Nightreign trace vs the reference (tools/reflab/ror2/compare.py) before the play test.

Further rules (2026-10-12, whole RoR2 roster): summons come from recorded spawns; death effects come from the body's
death state; a state's animation chain and hit time come from the recorded clip timeline; AI distance bands that
coincide in the source must scale together; every body needs a lock-on dummy (220); native receivers (crit death,
stagger) only ever map to real death / stagger clips.
