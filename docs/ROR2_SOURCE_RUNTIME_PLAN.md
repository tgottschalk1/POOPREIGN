# RoR2 rebuilt on its own systems (plan, started 2026-11-13)

Owner request (2026-11-13): "completely rework the ror2 enemies. Right now it is
clearly trying to map the attacks to the nightreign system. Instead i want the
ror2 system rebuilt into nightreign so that it doesnt look janky as it does now.
I need the particles to look good as well in the system that ror2 uses."

## What is janky today, and why

The RoR2 controller (`src/lab/ror2_ai.*`) already follows RoR2's AI skill
drivers and entity-state timings (`bosses/RiskOfRain2/*/ror2.json`). The jank is
in how its output is delivered through Nightreign systems:

| Today | Problem |
|---|---|
| Effects converted to FXR (`unity_fx.py` -> `fxr_build.mjs`) | Unity's ParticleSystem is approximated (docs/ROR2_FIDELITY_DIAGNOSIS.md E01-E07: wrong simulation space, dropped one-shots, Cloud Remap baked into a few sprites, meshes guessed, noise/trails approximated) |
| Hits = TAE attack behaviours + AtkParam | Nightreign hit capsules and timing windows instead of RoR2's BlastAttack / OverlapAttack / BulletAttack |
| Projectiles = native Bullets | Bullet aiming/homing tricks instead of RoR2 ProjectileController / ProjectileSimple / impact explosions |
| Animator reduced to clip picks | (A03) layers/blends lost; clips still come from RoR2 |

## Target architecture (same approach as Hollow Knight / Silksong)

RoR2's own data runs in our runtime; Nightreign only provides the body, the
player and the screen.

1. **Effects = real Unity ParticleSystems.** `tools/ror2/export_effects.py`
   exports every effect prefab a character's skills use through the shared
   Unity exporter (`tools/hollow_knight/export_world.py`, RoR2 CAB loader) into
   `extracted/ror2/<key>/effects/world.json`. The DLL loads it as an
   `hk::World` (no scene, prefab templates only) and instantiates effects at the
   character's dummy points (`vfx::DummyWorld`, clip-baked tracks) when the
   source state fires them. `hk_particles` simulates Unity's modules.
2. **Rendering = a D3D12 world-effects pass** in the overlay
   (`platform/d3d12_overlay`): own pipeline, camera view-projection from
   `game::MainCamera`, per-material blend from `_SrcBlend/_DstBlend`, and a
   port of Hopoo's **Cloud Remap** pixel shader (main texture x cloud noise ->
   ramp lookup driven by the particle's colour alpha, `_Boost`, `_AlphaBoost`,
   `_AlphaBias`, `_TintColor`, soft fade). Billboards face the 3D camera.
   Limitation to accept/solve later: no game depth buffer (effects draw over
   geometry).
3. **Attacks = RoR2 attack classes in the DLL**: BlastAttack (radius, falloff,
   damage coefficient), OverlapAttack (hitbox group boxes on the body),
   BulletAttack (ray/radius), projectiles (ProjectileController + Simple /
   Steer / Impact explosion, ghost = effect prefab). Hits tested against the
   player's capsule, damage applied through the existing native hero-damage
   path; RoR2 damage coefficients scaled by the shared scaling matchups.
   TAE attack behaviours and RoR2 Bullet rows are dropped for migrated
   characters.
4. **Animation**: native clips stay (they are RoR2's clips), played on RoR2's
   state clocks; later restore Animator layers/blends (A03) where they matter.

## Steps

1. [x] Effect export for Lemurian (6/6 prefabs, 23 particle systems, 31 textures).
2. [x] HkSim `--effect NAME --effect-every S` spawns effect prefabs; frames dump.
3. [x] Offline renderer `tools/ror2/render_fx_frames.py` (Cloud Remap model):
       Lemurian charge fire matches the RefLab capture (crisp blob, orange rim).
4. [x] DLL: effects runtime per RoR2 character (`src/lab/ror2_fx.*`) + D3D12
       world pass (`platform/d3d12_overlay.cpp`, runtime-compiled HLSL port of
       Cloud Remap, 4 blend pipelines, per-channel exp tonemap for RoR2's HDR
       cores). Lab command `ror2fx <key> <effect> [dist] [scale] [period]`.
5. [ ] DLL: attack runtime (blast/overlap/bullet/projectile) for Lemurian; drop
       its TAE hits/Bullets; agent test; then roll out roster-wide.
6. [ ] Remaining characters, RefLab comparisons, owner test.

## Cloud Remap, decompiled from the owner's RoR2 install (2026-11-13)

`Hopoo Games/FX/Cloud Remap` ships as D3D11 bytecode (1,984 keyword variants,
LZ4 blob; segment table entries are 12 bytes: offset, length, segment). The
USE_CLOUDS + VERTEXCOLOR pixel program (matGenericFire), disassembled with
d3dcompiler (`extracted/ror2/shaders/*.asm`, local only):

    a  = Main.a * _TintColor.a * vcol.a              (t2 Main  @ uv  Main_ST)
    a *= Cloud1(uv1 + _Time.x * _CutoffScroll.xy).a  (t0)
    a *= Cloud2(uv2 + _Time.x * _CutoffScroll.zw).a  (t1)
    x  = ((a * 4) * _AlphaBoost + _AlphaBias) * _ExternalAlpha * _Fade
    c  = Remap(x, 0.5) * _TintColor                  (t3 RemapTex)
    out.rgb = c.rgb * vcol.rgb * _Boost; out.a = c.a

Props cbuffer byte offsets: _TintColor 0, _ExternalAlpha 16, _Fade 24,
_Boost 28, _AlphaBoost 32, _AlphaBias 36, _CutoffScroll 48. Blend from the
material's _SrcBlend/_DstBlend (matGenericFire: DstBlend One = additive). The
crisp RoR2 look comes from the remap ramp's hard steps, so the ramp lookup must
happen per pixel (the old FXR bake could only approximate it).


## Status 2026-11-13 ~05:00 (Claude, overnight)

Installed and agent-checked in game: Lemurian, Elder Lemurian
(lemurianbruiser), Greater Wisp, Void Jailer, Imp, Imp Overlord (impboss),
Jellyfish, Parent run their skill-step effects on RoR2's own particle system
(`data/ror2_roster.json` `source_fx: true`: the builder skips the FXR stage,
`tools/ror2/export_effects.py` + `install_effects.py` provide the effect world;
the controller spawns flashes at their dummy, attaches follow it, projectile
ghosts fly speed/life and burst into the impact effect, blasts at the body or
target). Native damage (TAE / Bullets) is unchanged for now, so a ghost and
the invisible native bullet can drift apart for arcing/homing shots: those
characters (Beetle Queen, Beetle Guard, Vagrant, Grandparent, Clay Dunestrider,
Magma Worm, Mithrix) wait for the attack runtime; beam/tracer users (Golem,
Wisp, Titan, Clay Templar, Voidling, False Son) wait for LineRenderer/Tracer.
Regulation reinstalled (seed 201030, 858 choices), CTest 9/9, preflight OK.

Seen in game: Elder Lemurian mega fireballs with flame trails and white-yellow
impact bursts, Greater Wisp green cannon charge, Lemurian charge/muzzle/ghost/
explosion. Open: Cloud Intersection Remap / Opaque Cloud Remap / legacy
Particles/Additive need their own paths (rings drew white); Distortion and
deferred decals should not draw; mesh particles (bite trail) need mesh export;
no game depth buffer (effects draw over bodies).

Next: shader variants (decompile Intersection/Opaque like Cloud Remap), mesh
particles, then the attack runtime (blast/overlap/bullet/projectile hit tests
replacing TAE hits and Bullets), then the remaining characters.

## Attack runtime design (decided 2026-11-13)

Keep native hit delivery (rolls, guards, i-frames, poise stay the engine's),
but take geometry and timing from RoR2:

- **Projectiles** fly in the DLL with RoR2's motion components
  (ProjectileSimple speed/lifetime, Rigidbody gravity arcs, ProjectileSteerTowardTarget
  homing, ground-following "sunder" waves, ProjectileImpactExplosion blast radius),
  their ghosts are RoR2 effect prefabs (lab/ror2_fx), and the hit is delivered
  natively where they meet the player by an invisible RoR2 impact host that plays
  a strike clip carrying the AtkParam (the proven Minecraft pattern:
  `src/lab/mc_host.*`, `tools/minecraft/mc_impact_host.py`). Damage tiers =
  strike clips per RoR2 damage coefficient band. The builder (`source_attacks`
  roster flag) then drops the projectile Bullet TAE events.
- **Melee / OverlapAttack and BlastAttack on the body** already come from RoR2
  hitboxes and timings through native TAE windows; they stay native.
- Beams (LineRenderer) and tracers (RoR2 Tracer component) get world-pass
  support (ribbon quads) before Golem / Wisp / Titan / Clay Templar / Voidling /
  False Son switch to `source_fx`.

## Status 2026-11-13 ~11:00

- 16 characters on the source effect runtime (`source_fx`): lemurian, lemurianbruiser,
  greaterwisp, voidjailer, imp, impboss, jellyfish, parent, beetlequeen, beetleguard,
  vagrant, grandparent, clayboss, magmaworm, brother, brotherhurt. Still on FXR (beams /
  tracers): golem, wisp, titan, claybruiser, voidraidcrab, falsesonboss; beetle has no effects.
- Projectile ghosts now fly their native bullet's motion: the builder records each bullet's
  final motion (`BULLET_MOTION`: speed, life, homing yaw/pitch deg/s, stop range, fan count /
  spread, ground waves, at-target fuses) into the matching `ror2.json` projectile event
  (`motion`), and `Ror2Controller::UpdateSourceFx` mirrors it, so the RoR2 ghost and the
  invisible native bullet that deals the hit stay together. States with more projectile
  effects than bullet sources (Mithrix 8/29 linked, Magma Worm 0) fall back to the event's
  speed/life without homing: link them by projectile name next.
- Shader paths: Cloud Remap (decompiled), Opaque Cloud Remap (cutout), legacy
  Particles/Additive; Distortion, decals and Cloud Intersection Remap (needs scene depth)
  are not drawn. Per-channel exp tonemap (2.2) stands in for RoR2's HDR.
- Regulation reinstalled (seed 201030, 858 choices), preflight, registry, CTest 9/9 and
  roster asset validation pass. In-game agent check covered the first eight; the second
  eight are offline-checked only (owner may be using the PC).

## Status 2026-11-13 ~13:20 (all 22 effect characters on the source runtime)

- Every RoR2 character with effects is `source_fx` (the six beam/tracer users joined after
  LineRenderer ribbons, RoR2 `Tracer` head/tail/beamObject, `BeamPointsFromTransforms`,
  `OmniEffect` radius selection and `EffectComponent.applyScale` were ported). The builder
  links every projectile event to its native bullet's motion (all 99 projectile events across
  15 characters carry `motion`), so ghosts and the invisible damage bullets fly together.
- Screen-filling fixes from the in-game sweep:
  - Unity's `ParticleSystemRenderer.maxParticleSize` is now applied to billboards (a
    particle never exceeds that fraction of the view height). RoR2's 12-20 m flashes
    (Imp Overlord ground slam, Clay Dunestrider tarballs/death, Grandparent) depend on it.
  - **Opaque Cloud Remap** follows the decompiled `matOpaqueDust` program exactly:
    alpha = main x cloud1 x cloud2 x vertex alpha squared x tint.a, cutout at `_Cutoff`
    after `_AlphaBoost`, albedo = ramp x tint x vertex colour, clamped to 8-bit (GBuffer),
    normal from `_NormalTex` (world pass now has a fifth texture slot, t4). Vertex alpha
    (colour over lifetime) dissolves the Titan/Grandparent dust and beetle goo the way
    RoR2 does; before this they drew as solid discs.
- Attack delivery stays native by design (rolls, guards, i-frames and poise remain the
  engine's): melee/blast windows come from RoR2 hitboxes and timings through TAE, projectiles
  are native bullets whose motion the builder derives from RoR2's projectile components and
  whose visible ghost is the RoR2 prefab. The impact-host variant (DLL-flown projectiles,
  hit delivered by an invisible strike host) remains an option if a specific projectile's
  path can't be expressed as a Bullet.
- Agent sweeps (muted, game closed after): all 22 characters spawned and attacked in the large
  test arena; Imp Overlord, Clay Dunestrider, Titan, Beetle Queen, Grandparent, Mithrix and
  Vagrant re-checked after the fixes. DLL rebuilt, CTest 9/9.
- Known limits: no game depth buffer (effects draw over bodies/terrain; Cloud Intersection
  Remap shockwave spheres are skipped because they only show where geometry cuts them);
  Distortion is not drawn; opaque dust uses a fixed sun direction for its lighting.

## 2026-11-15 owner test -> perfection pass (Claude, in progress)

Owner (after testing all 22): "MUCH better, but far from perfect. Many particle effects are in the wrong
place / wrong size, lots of the attacks are not landing, many attacks are aimed wrong or the enemy rubberbands
(mainly Lemurian / Elder Lemurian). Keep perfecting, sourced directly from RoR2." Agent testing (Nightreign +
RoR2 RefLab) allowed for this session. RoR2's code is decompiled locally for reference
(`ilspycmd -p -o extracted/ror2/decompiled/full RoR2.dll`; gitignored, never committed).

Root causes found (owner log 15:28-15:34 + agent tests + offline probes):

1. **Dummies measured in the wrong pose (effects "in the wrong place", bites missing).** `ror2_extract.py`
   read ChildLocator / hit-box objects through the standalone model prefab (`full()`), whose pose differs
   from the body rig / mesh bind pose. Lemurian: head straight there, turned 90 deg in the rig, so
   MuzzleMouth and the Bite hit box sat 0.6 m beside the head in every clip - in the FLVER dummies and the
   DLL's clip tracks alike (charge flame at the cheek). Fix: `posed()` - the object's local chain below its
   nearest bone, on that bone's rig rest world. Offline check: skin the encoded clip and overlay the tracks
   (scratch `probe_dummies.py`, same math as `tools/ror2/preview_anim.py`).
2. **Gesture-over-run composites carried the run's root travel in the bones** (`bake()` sampled the raw
   run clip; ordinary clips undo RootT/RootQ). Mouth 3 m ahead after 0.8 s: the model ran ahead of its
   capsule and snapped back each loop (the Lemurian rubber-banding), its ragdoll shoved the player at
   6-13 m/s, mouth effects flew ahead. Fix: `bake(base_clip=)` removes the base clip's extracted motion.
3. **Locomotion by baked root motion** could not express RoR2's CharacterMotor: StrafeAndShoot played the
   forward fire composite, so "strafing" Lemurians walked straight at the player between stops. Fix: RoR2
   motor in the DLL - velocity = MoveTowards(velocity, moveVector x walkSpeed, acceleration x dt) fed to the
   NPC's Havok proxy through the verified ProxyMotion hook (`arena2d::SetNpcVelocity`, vertical stays
   native, entries expire after 300 ms without refresh); facing = CharacterDirection (aim while the aim
   timer runs, else the move vector); walk clip from the velocity relative to the facing. Strafe direction
   follows `EntityStates.AI.Walker.Combat` (Random.Range(0, 1) is always 0 -> -1, flips when obstructed).
   ror2.json `motor` / `acceleration` (builder); root-motion bodies (rootMotionInMainState) keep root motion.
4. **Hits through native TAE windows / bullets** (aim tricks, ghosts drifting from their bullets, melee
   windows on drifting bones). Fix: RoR2 hit runtime (`source_attacks` roster flag): the builder writes each
   step's hits (OverlapAttack box ends tracked per frame, BlastAttack sphere, beam, hitscan BulletAttack with
   its radius / spread, projectiles with RoR2's ProjectileSimple speed, SteerTowardTarget homing, Rigidbody
   gravity (RoR2 Physics.gravity -30 x SPEED^2), collider radius, impact blast, sequential volleys) and strips
   TAE types 1/2 from the body's clips. The DLL runs them against the player's capsule with BaseAI aim
   (SmoothDamp, aimVectorDampTime / aimVectorMaxSpeed from the master's BaseAI) and the shared impact host
   (`minecraft.impact`) strikes with each attack's damage / element / level / knockback (`host_strikes`).
   Projectile ghosts fly with their hits (one motion). Lab command `ror2dummy <id> [effect] [s]` probes a
   dummy track in game.

Verified in game so far (muted, agent sessions closed): Lemurian motor at 4.47 m/s with no lurches; hits
land via the host (Lemurian bite 26, Elder Lemurian mega fireballs 36, flame breath 11 per tick).
Open: Elder Lemurian mega-fireball impact draws screen-filling brown/white blobs (opaque dust size, no depth);
re-extract + rebuild the whole roster with fixes 1-2; source_attacks + motor for the other 20; RefLab
side-by-side; vfx dummy tracks are one global set (companions use the main boss's tracks).

Further root causes fixed the same day:

5. **Effect scale ignored Unity's scalingMode.** EffectComponent.applyScale sets the root to the blast radius;
   RoR2 explosions mix "Scaled" (Hierarchy) and "Unscaled" (Shape / Local) systems on purpose. The world pass
   scaled all of them (Elder Lemurian impact x6: its unscaled smoke filled the screen). `ror2_fx` now keeps the
   body factor for every system and applies the effect scale per mode (Hierarchy: size + shape, Shape: shape,
   Local: none).
6. **RoR2's 2025+ build stores many state prefabs as Addressables GUIDs** (Beetle Queen FireSpit projectile and
   muzzle flash, Grandparent GroundSwipe / sun beam, Voidling charges, Mithrix walls, many death / spawn
   effects): the builder saw no projectile / effect. `ror2_extract.py` resolves them (`ror2_catalog.asset_name`),
   `tools/ror2/resolve_config_guids.py` patches existing extractions.
7. **Every clip of a state chain repeated the state's effects** (Titan FireFist: three fist ghosts, two without a
   hit; Elder Lemurian: 8 flamethrower instances in the prep clip). Entry effects (charges) now go on the state's
   first clip, firing effects on the clip that fires; the flamethrower prefab is one attached instance for
   flamethrowerDuration. Hits only on the steps of the state that fires them (Clay Templar spin-down replays the
   minigun clip).
8. **Timing from RoR2's own phase fields**: entry / main / exit states (baseEntryDuration, flamethrower / beam
   duration, baseExitDuration) get exactly those clip lengths, ticks from the main phase (Flamebreath 0.3 / 1.3 /
   1.0 s, 8 ticks/s); FixedUpdate volleys (FireMegaFireball) start at 0 with fireDuration / count spacing.
9. **Lobs** (Trajectory.CalculateInitialYSpeed: Beetle Queen spit, Clay Dunestrider bombardment, Grandparent
   swipe) solve the arc onto the aim point; Golem FireLaser's blast at the ray's end; ground waves, fused
   eruptions at the target (Titan fist) and the Grandparent's sun as a repeating hazard.
10. **Host strike spacing**: the shared host dropped strikes within 0.5 s (Minecraft invulnerability); RoR2
    strikes pass 0.1 s so ticking attacks land each tick.
11. **Impact hosts**: one host's animation graph only plays strikes from ~57 event slots (role slots 3500+ play
    no attack window: Parent / Jellyfish / Beetle Guard strikes did nothing). RoR2 strikes live on their own host
    `minecraft.impact_ror2` (c8518, `data/minecraft_roster.json` impact_ror2, `mc_impact_host.py impact_ror2`) and
    attacks share a strike when damage (8 % steps), element, level and knockback (0.5 m steps) match: 56 strikes
    for the roster. `lab::mc_host` holds several hosts and routes each strike to the host carrying its clip; the
    Lab spawns each host an encounter needs. Scaling lists it as a noncombat impact host.
12. **AI details from BaseAI**: aim confirmation uses the AI's aim vector (Void Jailer strafes facing its travel
    and never fired), shots aim at the aim ray's point from their own muzzle (a 9 m-high Dunestrider muzzle lobbed
    9 m over the player), melee bands pair with strafe bands within 20 % (Imp: Slash 9 m / strafe 10 m - it
    circled forever), obstruction judged over 0.5 s windows (heavy bodies flipped their strafe before moving).

Sweep 2 (all 22, 18 s each, after fixes 1-11): every strike that fired damaged the player (21/21 Lemurian bites,
42/42 Elder Lemurian, 33/33 Imp ...). Fixes 12 are built but not yet re-swept (the owner started ELDEN RING; Steam
runs one game at a time). Tools: `tools/ror2/sweep_summary.py` (per spawn: skills, hits, strikes, strikes that
damaged, projectile misses, travel), `tools/ror2/audit_hits.py`.

Open: re-sweep fixes 12 (Clay Dunestrider pots, Void Jailer, Imp); projectiles never meet terrain (no world query:
level shots like Imp Overlord voidspikes fly to their lifetime); effects draw over geometry (no scene depth);
RefLab side-by-side for effect sizes; False Son stays PARTIAL.

Owner check 2026-11-15 evening ("projectiles not in the places they should be / not scaled; damage with nothing
visibly there"). Agent hit screenshots (`tools/ror2/hit_shots.sh`: shots at launches / hits) and RoR2 RefLab
references (`fxcap.py`: Imp Overlord GroundPound, Clay Dunestrider FireBombardment, Titan FireFist) found:

13. **Effect worlds were stale**: export_effects.py runs separately from the build and had not been rerun - every
    ghost only referenced by the new hits was missing (Imp Overlord voidspikes, Grandparent boulder, Mithrix sunder
    wave, False Son pillars: invisible projectiles that hurt). It now exports hit ghosts / impacts / hit / blast
    effects; rerun export + install after every rebuild.
14. **Meshes and trails were never drawn**: projectile ghosts are often a MeshRenderer model + TrailRenderers (Clay
    pot, Titan rocks); the exporter wrote only the mesh name. Now MeshFilter geometry (`mesh_asset`) and
    TrailRenderer settings export; the runtime has TrailRendererC (path history) and mesh data on MeshRendererC;
    ror2_fx draws trails as ribbons (Unity head-to-tail width / colour) and meshes - RoR2's lit Deferred Standard
    materials as albedo x a fixed sun's Lambert term (back faces culled, triangles far to near), mesh particles with
    lit materials too (pot shards, the Titan's rising fist, pebbles).
15. **Ghosts died after 0.1 s**: effect liveness counted only particle systems; a ghost whose flames had not started
    was destroyed right after launch. Meshes / trails keep an effect alive; RoR2 DestroyOnTimer (49 prefabs) ends it.
16. **3D particle rotation** (rotation3D, separate-axes rotation over lifetime) for mesh particles: the Imp Overlord's
    slam claws were edge-on / flat. Verified against the RefLab capture: claws, black dust with pink rims, streaks.
17. RoR2 hitEffectPrefab spawns on the player at each strike; blast effects (Mithrix slamImpactEffect, False Son
    fissures) where blasts fire; Imp Overlord blink / destination effects.

Remaining visual gaps seen: Titan dust is grey where RoR2's stage lighting tints it blue; particle "Trail" render
mode (5) not drawn; no scene depth.

## 2026-11-15/16 overnight (Claude): scene depth, Intersection Remap, fresnel, aimed breath

18. **Scene depth for the effect pass** (`platform/d3d12_overlay.cpp`). Hooks installed at DLL start, before the
    renderer exists (`InstallDepthHooks`, app.cpp): `ID3D12Device::CreateDepthStencilView` records screen-shaped
    depth views, `OMSetRenderTargets` picks the largest bound one (Nightreign: 1920x1080
    `R32G8X24_TYPELESS`, a **planar** depth-stencil), and `ResourceBarrier` copies the depth plane when the game
    moves subresource 0 from DEPTH_WRITE to a read-only state - on the game's own command list, once per presented
    frame, touching plane 0 only (the first attempt transitioned ALL subresources out of a state only plane 0 was in
    and killed the game at the first copy). The copy texture is keyed by shape (the game alternates two equal
    buffers). The world pixel shader fades effects within 0.4 m in front of geometry and discards behind it
    (reversed Z, infinite far: viewZ = near / d). Lab command `ror2depth on|off` for A/B.
    Verified: the Elder Lemurian's fireball explosion is cut by the player's body; no device removal over the runs.
19. **Hit effects on the collider surface**: hitEffectPrefab now spawns `kPlayerRadius` toward the attacker from the
    chest (RoR2 raycast / overlap point), otherwise the new depth test hid it inside the player.
20. **Flamebreath aims** (`"aim": true` on flamethrower attaches): RoR2's UpdateFlamethrowerEffect sets the effect's
    forward to aimRay.direction every frame; ours followed body yaw only and the Elder Lemurian's breath went
    horizontally over the player (the head pitch comes from an aim layer Nightreign does not have).
21. **Cloud Intersection Remap** (decompiled matJellyfishLightningSphere = matNullifierExplosionAreaIndicatorSoft):
    a = main.a x tint.a x vcol.a x cloud1.a x cloud2.a x 4 x _AlphaBoost x _ExternalAlpha;
    soft = pow(saturate((sceneZ - z) x _InvFade), _SoftPower); rim = pow(1 - |N.V|, _RimPower) x _RimStrength;
    x = saturate((rim - soft + 1) x a x _IntersectionStrength); out = Remap(x) x tint, rgb x _Boost.
    $Globals order = the pass's m_NameIndices order (cb0[4] _TintColor .. cb0[8].z _AlphaBoost). Blend reads
    _SrcBlendFloat/_DstBlendFloat. Rim is per vertex (vertex red; mesh normals, or the centre direction for mesh
    particles, which carry no normals). Vagrant lightning spheres / nova sphere.
22. **Deferred Standard FRESNEL_EMISSION** (decompiled matVagrantCannonRed, `_FEON`): it is NOT emission - GBuffer
    albedo = albedo x _Color x (1 + _FresnelBoost x _FresnelRamp(pow(N.V x _FresnelMask, _FresnelPower))), 8-bit
    saturated. The Vagrant cannon ghost now reads as a pale fresnel orb (was flat lavender / dark).
    Shader tool: `tools/ror2/shader_disasm.py <material>` (multi-chunk LZ4 blobs: entry field 3 = chunk).
23. Dummy tracks per config never loaded ("type must be number, but is null"): `.items()` of the temporary
    `vj.value("rest", ...)` dangled (C++20 range-for). All configs had silently used the global vfx tracks.

Not a bug: the Vagrant's tentacle bulbs are dark in RoR2's own diffuse (the extractor flips V; sampling the DDS
with model.json UVs gives (36,28,25)); RoR2 adds a FRESNEL_EMISSION rim the native C[AMSN] material cannot express.
24. **Effect lights light the deferred smoke**: each frame's effect Lights (LightIntensityCurve, positions scaled
    around the effect root, **LightScaleFromParent**: range x lossy scale x the applyScale blast radius - explosion
    lights were 5x too small) light Opaque Cloud Remap draws per pixel: Unity point attenuation 1/(1+25 r^2) (faded
    to 0 at the range) x N.L of the normal-mapped camera-facing normal, strongest light per draw (its position in
    b2's spare float4, rgb x intensity + range in material[28..31]). Smoke in front of its own explosion stays dark
    (the Clay pot's black goo, verified against the RefLab capture), smoke beyond it lights (the Greater Wisp's
    pink-white cloud turns mint under its green flash). Lit meshes add the CPU-averaged term on top of the old look.
25. **Particle gravity is RoR2's** -30 (Physics.gravity; hk::World::particleGravity, Hollow Knight keeps -9.81) and
    **CollisionModule (World)** bounces particles on the floor under the fight (bounce / dampen / lifetime loss;
    floor = the player's feet, mapped into each system's simulation space). The Clay pot shards fell through the
    ground (hidden since scene depth); they now land around the impact as in RoR2.
26. Capture tool `tools/ror2/slow_burst.sh <id>`: lab `ror2fxspeed 0.1` slows only the effect clock, then shots after
    the first hit / landing. A window capture takes 0.3-0.5 s, longer than RoR2's 0.05-0.25 s flash / flame
    particles: full-speed screenshots after a hit show nothing even when the effect is right.
27. **Lit surfaces per vertex**: lit MeshRenderers and lit mesh particles take the sun term plus each effect light's
    attenuation x N.L per vertex (mesh normals; mesh particles have none - the centre direction), instead of one
    flat per-draw colour (the Titan's fist was washed uniformly red by its glow). Lit mesh particles cull back faces
    like Standard (Cull Back): a camera inside the rising fist sees out. RefLab check: RoR2's fist is a near-black
    silhouette too; its dust is purple-blue from the stage ambient (ours neutral grey - scene lighting not ported).
28. **Renderer pivot + 3D start size** (162 renderers / 122 systems roster-wide): `ParticleSystemRenderer.m_Pivot`
    (offset in particle sizes, in the particle's rotated frame) and InitialModule size3D (x / y / z) are exported and
    drawn for billboards and mesh particles (stretched billboards: unchanged, axis convention unverified). RoR2 builds
    starbursts from wide quads offset radially and rotated randomly - the Grandparent's gravity sphere drew one flat
    6 m disc. Alignment is exported (`alignment`); View / Facing are drawn as view billboards, Local mesh particles
    already follow the transform. All 23 effect worlds re-exported + installed.
29. RefLab references added (golemplains, `tools/reflab/ror2/fxcap.py`): `cmp_jellynova_*` (charge = mostly
    transparent blue lightning-net dome cut by the ground, the nova itself only white sparks), `cmp_flamebreath_*`,
    `cmp_vagrantbarrage_*` (pale-cyan glowing cannon orbs, bright blue explosion) - ours match the cannon orbs and
    the isolated charge-nova ring. After the pivot / size3D re-export the Jellyfish nova matches (blue lightning
    net + white sparks). The Jellyfish body reads black from below at night: its RoR2 look adds a FRESNEL_EMISSION
    rim the native material cannot express (RefLab's magenta jellyfish is Unity's missing-shader colour, not data).
30. **Animation-event effects** (`AnimationEvents.CreateEffect` / `CreatePrefab`, 47 events roster-wide): the clip
    events carry the prefab in `objectReferenceParameter`, which the extractor dropped - the Parent's slam had no
    impact at all (its GroundSlam state declares slamImpactEffect but never spawns it), likewise the Golem's clap,
    Mithrix's leap dust, the False Son's Devastator explosion. ror2_extract resolves the reference to the prefab
    name (`events[].object`); ror2_controller adds a flash at the event time (retimed) on the named child
    locator. Rebuilt: parent, golem, brother, brotherhurt, falsesonboss, grandparent.

## 2026-11-19 owner test: "walking / attacking / turning not real, lots of hovering; particles sometimes misplaced"

Owner played all 22 (19:53-20:03, traces `logs/ror2_trace_*.jsonl`). Trace analysis (30 Hz: body speed, yaw rate,
playing clip vs the step's standing / moving copies) found the root causes:

31. **Attacks slid in standing poses ("hovering").** RoR2 plays attacks on Gesture layers over the Body layer's walk
    blend tree; we bake one composite per base, but only over idle and the forward run. A step chose its clip once at
    its start, and the motor kept moving the body afterwards: Beetle Queen summoned eggs / planted wards / spat while
    gliding 2 m/s sideways and backwards, Imp DoubleSlash at 3-5 m/s, strafing bodies in the standing copy. Fixes:
    the extractor bakes every gesture over the back / left / right cycles too (`loco_clip` run_back / run_left /
    run_right: a direction-named clip beats a diagonal), the builder writes `move_clips` [forward, back, left, right]
    for gesture steps, and the DLL motor holds the travel of the copy the step plays (`stepDir_` /
    `stepLocksMotor_`: standing copy = the body decelerates and stands; a direction copy = it travels that way relative
    to its facing). Bodies whose blend tree has no cycle for a direction (Mithrix: RunForwardReady everywhere) stand.
32. **Turning was a constant-rate spin.** RoR2 CharacterDirection smooth-damps the yaw
    (`SmoothDampAngle(yaw, target, ref v, 360 / turnSpeed x 0.25)`); `Ror2Controller::Face` is now Unity's SmoothDamp.
    New extraction fields (`ror2_extract.motion_components`, patch tool `tools/ror2/extract_body_motion.py`):
    `direction` (CharacterDirection: turnSpeed, driveFromRootRotation) and `aim_animator` (AimAnimator: all bodies are
    aimType Direct except False Son = Smart, so facing the aim during attacks is source-faithful).
33. **Turn-in-place clips never played and had lost their rotation.** Beetle Queen / Grandparent turn by root rotation
    (driveFromRootRotation; CharacterDirection.PickIndex: > 22.5 deg -> TurnLeft / Right 45 / 90 / 135). The extractor
    kept root motion only with travel, so the pure-yaw turn clips spun the mesh and snapped back; nothing requested
    them (the Queen rotated rigidly at 20 deg/s, the Grandparent at a fallback 360). Body-layer Turn* clips now have
    the root yaw removed from the bones and exported as `turn_yaw`; the builder writes `turns` (root motion stripped,
    the curve **negated**: root yaw is the opposite sign of game::SetYaw - verified against the old extraction whose
    bones still turned: TurnRight90 = +90 deg in DLL yaw, root yaw -90) and the true turnSpeed (Grandparent 0). The DLL
    (`UpdateTurn`) plays the bucket's clip and drives the facing along its curve; the motor stands meanwhile.
34. **Stops popped**: the walk cycle kept running in place 0.3 s (anti-flicker hold) then cut to idle. RoR2's stop
    transitions (Lemurian WalkToIdle = RunToWalk, Elder Lemurian / Clay Templar / Mithrix IdleIn = RunToIdle, Void
    Jailer WalkToIdle) are exported as `stop` and play once after >= 0.4 s of travel.
35. **Effects at the rest pose / previous pose.** (a) Directional and slide copies were missing from `used_clips`, so
    vfx.json had no dummy tracks for them (Lesser Wisp embers, Mithrix slides, Imp blink, Imp Overlord voidspikes):
    effects fell back to the rest pose. (b) The engine reports a requested clip a frame or two late: effects spawned at
    a step's start were placed by the previous clip's pose; `Dummy()` samples the requested clip until the engine plays
    it. (c) `Ror2Controller::Reset` kept the previous body's attached effects / beams / projectiles: they followed the
    next spawn's dummy ids and kept striking under its name (owner log: False Son lunar spikes "hit" as the
    Grandparent). Reset kills them.

All 22 re-extracted (identical tracks for existing clips, checked on the Lemurian by clip name; ids of composites
shift because new composites are inserted). Backup of the previous extraction metadata:
`backups/ror2_motion_20261119/`.

### 2026-11-19 late: Clay Dunestrider legs (owner: "its legs are not at all the legs from the game")

36. **The Dunestrider's legs were never animated legs.** RoR2 drives them with `StriderLegController`
    (decompiled `RoR2/StriderLegController.cs`): eight FakeFoot transforms stay planted in **world space**; when a
    foot's reference (bone `Foot.00N`, carried by the body and moved by Spawn / PrepTarBall / Death) drifts more than
    `stabilityRadius` (6 RoR2 m = 2.98 m here) from the plant, the foot replants over `replantDuration` 0.5 s along
    `lerpCurve` with a `sin` arc of `replantHeight` and lands `overstepDistance` past the reference; the foot's height
    comes from a ground raycast sampled `footRaycastFrequency` (2 Hz) and blended; the drawn foot trails by a
    `Vector3.SmoothDamp` (0.1 s). Each leg is a `MultiPointBezierCurveLine` LineRenderer (16 points, width 2,
    `matGooTrailLegs` = Opaque Cloud Remap tar, assigned by the skin) from the pot's `TentacleCenter` through the
    foot's `Midpoint` child to its `FootEnd` child. Its walk clips are single-frame poses: all leg motion is this
    controller. Our import had skinned tar tubes glued to the reference bones, so the feet slid along with the body
    and never stepped.
    Now: `ror2_extract.strider_legs` exports the controller settings (Nightreign metres), the bezier offsets and
    tangents per foot, and dummies for the socket (740) and the reference feet (741-748), so their clip tracks are
    baked (no tube meshes any more). `export_effects.strider_leg` adds the leg LineRenderer + its skin material to the
    effect world as `StriderLeg`. The builder copies `strider_legs` into ror2.json. The DLL
    (`Ror2Controller::UpdateLegs`) ports both scripts, spawns one `StriderLeg` per foot and sets its points every frame
    (`ror2fx::SetLinePoints`). Ground = the body's floor height (no world raycast available), sampled at 2 Hz as RoR2
    does. Not ported: the foot step sounds (`Play_clayboss_step` / `_legMove`, no runtime sound path for RoR2 events).
    Offline simulation of the port at the Dunestrider's 4.47 m/s: each foot replants about every 1.5 s, feet stay on
    the ground between steps, peak lift 0.86 m. Rebuilt + installed c8300, effect world reinstalled, DLL rebuilt,
    CTest 9/9, validate_roster / BossControllerTests pass. Not seen in game yet. Backup: `backups/ror2_strider_20261119/`.

## 2026-11-20 night (owner asleep, "work until I tell you to stop"): effects over models / HUD, legs vanish, ground, Voidling

Owner (after the Dunestrider legs): "all ror2 effects appear in front of all models and ui even when its physically
behind them (the fire on the wisps is fully visible even when the mask should be covering it)"; "the dunestrider's legs
disappear at some point"; "work on the procedural legs' ability to detect where the ground is"; "voidling just sits
there, not a real fight".

37. **Body effects drew on the old sprite overlay.** The always-on body particle systems (Lesser / Greater Wisp fire,
    Dunestrider ear fires, Titan eye glow + particles, Imp Overlord dust / ring, Vagrant lightning, Grandparent
    connectors, Magma Worm magma) were vfx.json "persistent" events drawn by lab::vfx - flat ImGui sprites with no depth,
    over everything including the HUD. The depth pass itself was fine: in game the depth copy's pass 0 holds terrain AND
    character bodies (`ror2depth view`, 2026-11-20 screenshots). Now `export_effects.body_effects` exports each body
    object's subtree (rest rotation / scale relative to the body under an identity wrapper, the skin's material on
    empty renderers) as effect "body:<name>"; the builder marks those persistent events `source` (lab::vfx skips them)
    and lists them in ror2.json `body_fx`; `Ror2Controller::UpdateBodyFx` spawns them on RoR2's particle runtime at
    their dummy on every body (not only the Lab boss) and respawns them if the world dropped them.
38. **Depth pass instrumentation.** The game writes the scene depth ~70 times per frame (DEPTH_WRITE -> read
    transitions; log "scene depth passes this frame"). Lab `ror2depth <n>|last|view|noview|preui|hud|nohud`. Copying
    every transition (last executed wins, `ror2depth last`) is far too expensive (70 x 8 MB per frame); pass 0 holds
    the characters, so the default stays pass 0 (as before).
39. **HUD.** The world pass draws at Present, after the game's HUD. New hooks (CreateRenderTargetView, DrawInstanced /
    DrawIndexedInstanced, swap-buffer tracking per recording thread) copy the back buffer at the game's first draw
    into it each frame (the scene composite, before any HUD); the world pass compares that pre-UI copy with a copy of
    the finished frame and fades effects where they differ (`uiInfo`, t6 / t7). Not verified in game yet (`ror2depth
    preui` shows the copy).
40. **Dunestrider legs vanished after 20 s**: ror2fx removes every effect older than 20 s (safety cap); the leg lines
    (and now body effects) are `persistent`. Leg lines / body effects dropped by the world are spawned again
    (`ror2fx::Alive`).
41. **Ground probe** (`platform::overlay::GroundProbe`, `lab::ground::Height`): every 4th frame while probes are
    wanted, the depth copy is read back to the CPU (half resolution) with its own camera; a probe marches a vertical
    ray through it and returns the visible surface (hidden / off-screen -> nullopt), then the Sparring Grounds navmesh,
    else the caller's fallback. The Dunestrider feet raycast through it at RoR2's footRaycastFrequency. Reusable by any
    procedural feature (Ror2FxHooks.ground).
42. **Voidling**: the roster body is MiniVoidRaidCrabBodyPhase1, the Planetarium Voidling - a RigidbodyMotor flyer
    (QuaternionPID / VectorPID steering, baseMoveSpeed 45), not the legged VoidRaidCrab (whose leg stomps are dead code
    in the current build: LegController.RequestStomp has no caller, CentralLegController.TryNextStompAuthority is
    empty). Its weapon skills (missiles, multi-beam) run on the Weapon state machine while the AI keeps moving it; fix
    31's "standing attacks lock the motor" froze it for every missile volley (it had no directional move clips). New
    ror2.json `flyer` (roster `flyer` or `hover_m`): weapon steps never lock a flyer's travel. Wisps, Greater Wisp,
    Vagrant, Jellyfish, Voidling rebuilt. At > 90 % HP RoR2's drivers only allow missiles (MultiBeam < 90 %, SpinBeam
    < 80 %, phase 2/3 skills by phase) - faithful.

Status: all built (DLL, 8 body-effect characters + 5 flyers, effect worlds installed), CTest 9/9, registry and
validate_roster pass. **Not verified in game**: the regulation reinstall (`tools/ror2/reinstall_regulation.sh`) was
refused by the permission system this session, so the launcher's preflight blocks launching until the owner runs it
(or allows it). Then check: wisp fire behind its mask, `ror2depth preui` (must show the scene without HUD; if it is
black or partial, the first back-buffer draw is not the composite -> disable with `ror2depth nohud`), effects under the
boss bar, Dunestrider legs past
20 s and on slopes, Voidling strafing while firing.

### 2026-11-20 morning: fix 43, no RoR2 effects at all (owner)

The HUD-mask refinement (fix 38) grew b2 to 12 constants: 16 (b0) + 32 (b1) + 12 (b2) + 8 descriptor tables = 68
DWORDs, over D3D12's 64-DWORD root signature limit. `overlay: world root signature failed`, so the effect pass never
drew. The HUD flag now rides in the unused `lightPos.w` (per draw only xyz is set), so b2 is 8 constants and the
signature is exactly 64. Adding any root parameter now needs a merge elsewhere (e.g. t5-t7 as one table). The failure
log now prints D3D12's error text. DLL rebuilt, CTest 9/9.

### 2026-11-20 day: fixes 44-48 after the owner's test

Owner: "when enemies die their bodies freeze right on the last position ... including particle effects"; "enemies /
bosses still are doing that no animation turn to look at you when idle or in an attack ... you can dodge stuff without
i frames"; Voidling "always turned to face you", "projectiles ... absolutely no indicator when they spawn", "its eye
should be glowing purple"; "a lot of ror2 enemies/bosses have no sound effects when attacking (Mithrix)".

44. **Death mist on every import** (`tools/death_mist.py`, NrTool `tae-death-mist` / `flver-death-dummies`). Vanilla
    death clips (Troll c4600 a000_010000) play Spawn One Shot FFX 203 (resident common effect) on dummy 960 - 18
    dummies over the body's bones - then Set Opacity Keyframe 1 -> 0 and a held 0. Imports had neither. The tool adds
    up to 16 dummy-960 points on the most-weighted bones and the events on every death entry (Death State jump table
    entries + the controller's death clip). Checked in game on the Elder Lemurian: **the TAE timeline stops at the clip's
    end** (a fade placed after it never ran), so the fade ends just before the clip ends (last min(1.6 s, 45 %)), the
    mist ~1.5 s earlier. 247 models; ELDEN RING imports (c87xx-c89xx: our TAE reader fails on them) keep their own ER
    death clips. The RoR2 controller removes body effects / Dunestrider legs / attached effects halfway through the
    fade (`dissolved_`). A RoR2 rebuild replaces chrbnd / anibnd: rerun death_mist.py (rebuild_all.sh does).
45. **Turning** (Ror2Controller): a standing attack tracks only until its first strike (hit / projectile / beam /
    tracer / blast, at most 240 deg/s) - it used to face the target through every gesture (`|| !step.root`). Gestures
    whose legs walk keep steering. Standing bodies no longer rotate in place: under 40 deg off they hold, beyond it they
    walk around (slow forward step + walk clip) until within 10 deg (`UpdateShuffle`); flyers drift-turn at a quarter
    speed (<= 60 deg/s) past 25 deg. A standing ground body starts a skill only within 45 deg of facing the target.
46. **Voidling never faces the player**: MiniVoidRaidCrabBodyPhase1 has no CharacterDirection and an AimAnimator with
    full +-180 deg yaw - RoR2 turns its eye, not its body. New ror2.json `aim_full_yaw` (builder writes it when
    direction is null and fullYaw = 1): the body only drifts toward its travel (<= 40 deg/s).
47. **Voidling indicators**: its effects were extracted before Addressables GUID fields resolved, so ChargeMissiles'
    `VoidRaidCrabChargeEyeMissiles` (the purple eye charge, 2 s before the missiles), Gravity Bump's charge-up +
    indicator + explosions, Ward Wipe's charge-up / muzzle flash, the vacuum loop were never exported (13 -> 24
    effects). Re-extracted + rebuilt + world reinstalled.
48. **Attack sounds**: RoR2 plays most hit / slam / impact / muzzle sounds from the effect prefabs (EffectComponent
    .soundName, Wwise AkEvent components -> WwiseEventReference.objectName) and from OverlapAttack / bullet
    NetworkSoundEventDefs (impact sounds), plus AnimationEvents.PlaySound - none were read. ror2_vfx.py now records
    `sounds` / `hit_sounds`; ror2.json gets `fx_sounds` + per-hit `sound`; the audio pack gets `events` (rendered from
    the banks); the DLL plays them on every spawn of the effect (`SpawnWithSound` wraps the fx spawn hook) and when a
    hit lands (`audio::PlayEvent`). Loop events (flight loops) stay unrendered. All 23 rebuilt with
    `tools/ror2/rebuild_all.sh` (vfx -> build -> world -> death mist -> regulation).
    Note: `for (x : j.value(...).items())` dangles (the temporary dies): the first build rejected Mithrix's config.
49. **Voidling moves while attacking**: its Weapon-machine gestures (eye missiles, multi-beam) play "over idle" with no
    run composite, so they got no moving copies, and during a clip without root motion the engine applied none of the
    motor's velocity (trace: 0.00 m/s through every attack). Such gestures now get the Weapon-machine moving copies.
    Checked in game: Voidling circles the arena at 2-4 m/s while charging (purple eye charge) and firing; effect
    sounds log as played (`audio: event Play_voidRaid_m1_shoot plays`); the Elder Lemurian's death mist removes the
    body and its effects.

## 2026-12-22: world pass matched to RoR2's own programs and lab footage

Shots: `C:\GameMashups\RoR2RefLab\recordings\ref22*`, `cmp_pslam_*`, `cmp_gslam_*`. Compare against these.

- **Linear light.** All `_MainTex` / `_RemapTex` / ramps are sRGB. FX `_TintColor` / `_EmissionColor` are HDR (linear already);
  legacy additive `_TintColor` and deferred `_Color` are sRGB. Output goes through an ACES fit (+0.74 EV) and an sRGB RTV.
- **Unset FX texture slots are Unity grey** (measured 0.2119 linear, alpha 0.498), not white.
- **Cloud Remap, 13 disassembled variants** (`tools/ror2/shader_disasm.py`):
  - vertex alpha always multiplies, whatever `_VertexAlphaOn` says (`VERTEXALPHA` means x *= vertex RED);
  - x4 only with `USE_CLOUDS` and without `CLOUDOFFSET`;
  - `CLOUDOFFSET` (59 materials, 21 enemies): v += (2 * cloud1.a * cloud2.a - 1) * `_DistortionStrength`, and the warped
    and plain samples multiply (so tint.a and vertex alpha count twice);
  - without `VERTEXCOLOR` / `VERTEXALPHA` the cloud clock is `_Time.x` + vertex r + g + b;
  - `FRESNEL`: x *= pow(1 - N.V, p) for p > 0, pow(N.V, -p) for p < 0 (vertex field `s`);
  - `DISABLEREMAP` always takes the vertex colour. `FADECLOSE` changes nothing in the compiled programs.
- **Unity's v runs from the bottom.** Tiling, offset, scroll and warp are computed in Unity's space and flipped at the sample;
  vertical scroll used to run backwards.
- **Stretched billboards**, measured with Unity's `BakeMesh` (lab command `bakebillboard`): head on the particle, tail behind,
  u = 0 at the head, pivot y moves along the motion in LENGTHS, pivot x sideways in sizes, zero speed draws nothing.
- **Haze** on dark opaque effects is a fit to two lab colours (Titan fist 7,13,32 near; Beetle Guard spikes 35,33,44 at 8 m),
  not RoR2's RampFog itself.
- Genuine, leave alone: Voidling's black shapes with pink edges, near-black slam dust, Imp Overlord's strong red glow
  (`_EmPower` 10).
- Not drawn yet: deferred decals, distortion, Solid Parallax, `VERTEXOFFSET` (3 materials).
