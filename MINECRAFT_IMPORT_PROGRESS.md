# Minecraft import progress

Started 2026-10-17 (owner directive: 12 Minecraft mobs/bosses with original look, animation, AI, attacks,
projectiles, particles and sounds). Hollow Knight is paused (commit 8b2313d, `HOLLOW_KNIGHT_OVERNIGHT_PROGRESS.md`).
Branch: `minecraft-import` (from `hk-source-runtime`, keeps every current DLL system).

## Reference

- **Minecraft Java Edition 26.3** from the owner's install (`%APPDATA%\.minecraft\versions\26.3`), the newest
  release present (profile last used 2026-10-10). The jar is **unobfuscated** (class / field / method names), so the
  game's own code is the reference: models, animations, entity data and AI are read from it, not guessed.
- JDK: the launcher's Java 25 runtime (`java-runtime-epsilon`, full JDK: javac, javap, jshell).
- Sounds: launcher asset index 34 (`assets/objects`), textures: inside the jar.
- Assets are read at build time and written to `extracted/minecraft/` (gitignored); never committed.

## Tools

| Tool | What |
|---|---|
| `tools/minecraft/mc_env.py` | locates jar, libraries (classpath), JDK, asset objects |
| `tools/minecraft/lab/src/McLab.java` + `mc_lab.py` | runs the game's client code headless: `layers`, `model <layer>` (baked part tree, cube polygons with exact UVs), `anim <layer> <model> <state> <frames>` (the model's own `setupAnim` per frame -> part poses), `entity <id>` (registered size + default attributes) |
| `tools/minecraft/lab/src/McRefLab.java` + `mc_lab.py reflab` | **live reference lab**: the game's own dedicated server in-process (isolated superflat world `extracted/minecraft/reflab`, offline, spawning off, midnight), a fake survival player the mobs target as a real one, per-tick recorder (mob pose / velocity / goals / targets / swing / hurt / named private fields, player damage + knockback, new entities) |
| `mc_reference.py <mob> [--record]` | recordings -> `data/reference/minecraft/<mob>.json` (speed, target time, hits: damage / distance / interval, swing, knockback, goal timeline) |
| `mc_extract.py <key>` | model.json / skeleton.json / textures (x16 nearest, BC7 sRGB + alpha) / clips sampled from setupAnim, RoR2 source format |
| `build_minecraft_enemy.py <key> [--install] [--extract]` | native build (RoR2 pipeline steps), boss.json + minecraft.json + animations.json, audio |
| `mc_audio.py` | sound events from the game's sounds.json -> WAV (vgmstream), footsteps per block, controller voices |
| `mc_particles.py` | the game's 115 particle types / 297 sprites -> `mod/vfx/minecraft` (lab::mc_fx) |
| `mc_preview.py <key> <anim>` | offline textured render of an encoded clip |
| `mc_javap.py <class> [method]` | cached bytecode disassembly for reading the original logic |
| DLL `src/lab/mc_ai.*` | controller type `minecraft`: Mob.serverAiStep / GoalSelector port + per-mob goals |
| DLL `src/lab/mc_fx.*` | Minecraft particle ports (poof, explosion, explosion emitter so far), overlay quads |
| `tools/lab_test.sh` | `AFTER="cmd;sleep:s;shot:name"` steps; `tools/to_sparring.sh` after a manual Continue (the scripted title-screen Continue is flaky) |
| lab commands | `kill`, `hurtboss <n>`, `mcfx <particle>` |

Reference lab note: the server folder holds `eula.txt` (eula=true) - running the game's server locally is covered by the
owner's Minecraft licence; nothing leaves the machine (offline mode, port 25599 unused by clients).

Verified 2026-10-17: all roster layers exist (`extracted/minecraft/layers.txt`, 361 layers); zombie model dump
(8 parts, hat inflated 0.5 px) and walk/aggressive sampling (arms xRot -2.09 rad when aggressive).

### Coordinate conversion (Minecraft model -> builder source format)

Minecraft model space: pixels, Y down, right handed, entity renderer applies scale(-1,-1,1), translate 1.501 and a
180 deg yaw. The RoR2 source format (consumed unchanged by the native pipeline) is metres, Y up, facing -Z, Unity
left handed. Combined: `json = A * mc` with `A = [diag(1,-1,1)/16 | (0,1.5,0)]` (the y mirror is the handedness
change); part matrices are conjugated by A, triangle order is kept (mirror turns MC CCW fronts into Unity CW fronts).

## Roster and IDs

Model ids c8500+ (checked against native /chr at build time), NpcParam `68` + last three digits + `000`.

| # | Mob | dst | Model layer | State |
|---|---|---|---|---|
| 1 | Zombie | c8500 | minecraft:zombie#main | **in game**: model/texture/8 clips, ZombieAttackGoal/stroll/look/targets, measured speed 2.33 b/s, sounds, death poof + removal. Verified in game: spawn, wander, target, chase speed, arms, poof. Not yet verified: hit landing (player invincible in tests), hurt flash, sunlight burning (not implemented) |
| 2 | Creeper | c8501 | minecraft:creeper#main | **in game** (commit b236c93): SwellGoal / fuse, swell + white flash, tiered native blast, explosion particles |
| 3 | Skeleton | c8502 | minecraft:skeleton#main | **in game**: RangedBowAttackGoal (strafe, draw 20 / interval 40), bow item model, arrows in mc_fx steered onto the player, native hit by the impact host. Verified 2026-10-18: 21 of 21 arrows hit a still player (owner: "misses every time" before) |
| 4 | Iron Golem | c8510 | minecraft:iron_golem#main | **in game**: MeleeAttackGoal(1.0) / stroll 0.6 / look; neutral - fights a player only after being hurt (HurtByTarget); 10-tick two-arm smash (attackTicksRemaining), crackiness skins below 75 / 50 / 25 % (health variants "<clip>Crack1-3"). Verified: provoked by hurtboss, hits 495 every second, ChaseCrack2 at 44 % HP |
| 5 | Spider | c8503 | minecraft:spider#main | **in game**: LeapAtTargetGoal(0.4) (leap clip from the simulated arc), SpiderAttackGoal (arena counts as dark), stroll 0.8, eyes layer, 180 deg death flip. Verified: chases, hits 68 every 20 ticks |
| 6 | Pillager | c8505 | minecraft:pillager#main | **in game**: RangedCrossbowAttackGoal (approach beyond 8, charge 25 with pull stages + loading sounds, hold 20-39, shoot), crossbow item variants, bolts in mc_fx -> impact host. Verified: 7 of 7 bolts hit from 8 m every ~3.2 s |
| 7 | Vindicator (Illager) | c8506 | minecraft:vindicator#main | **in game**: MeleeAttackGoal, CROSSED / ATTACKING arm poses, iron axe only while aggressive (McLab holdingItem). Verified: 13-damage hits (444) every 20 ticks |
| 8 | Evoker (+ Vex c8513, fangs) | c8507 | minecraft:evoker#main | **in game**: CastingSpell / AvoidEntity(Player 8) / summon (3 vexes, 340 ticks) / fangs (line of 16 or the two rings, 100 ticks), spellcasting pose + coloured spell particles, EvokerFangs in mc_fx (baked bite frames, damage at warmup -8 -> impact host). Verified: fangs hit a still player each cast; vex waves spawn. Vex c8513 (c8508 collided with Sekiro c5089's behaviour ids): VexChargeAttack / VexRandomMove, held 1 m up, charging skin, limited life; verified strikes |
| 9 | Ravager | c8509 | minecraft:ravager#main | **in game**: MeleeAttackGoal(1.0), stroll 0.4, 10-tick bite, 12 damage, strong knockback. Verified: 410 per hit. Not ported: stun + roar (only after a shield block) |
| 10 | Ender Dragon (+ End Crystal c8514) | c8512 | minecraft:ender_dragon#main | **in game**: phase machine (holding pattern -> strafe + fireball -> breath cloud / landing approach -> landing -> scanning -> roar -> flaming x4 -> takeoff -> charging), flight heights by clip, crystal healing + beams, head / wing contact via the impact host, 10 s death rise. Verified: holding, strafe, fireball cloud damage, landing, roar, flaming, death. End Crystal: explodes (power-6 tiers) on its first damage; verified |
| 11 | Wither | c8511 | minecraft:wither#main | **in game**: 220-tick invulnerable spawn (grows, blue flicker), power-7 blast tiers, rise, hover 5 m / armour + low hover at half health, main head every 40 ticks, side heads 40-60, WitherSkull hurting projectiles (mc_fx) -> impact host. Verified: 22 skull hits in ~20 s |
| 12 | Enderman | c8504 | minecraft:enderman#main | **in game**: stare test on the game camera (0.025 / distance), EndermanLookForPlayer (aggro, teleport away when stared at inside 4, teleportTowards beyond 16), FreezeWhenLookedAt, creepy anger (+0.15 speed), portal particles + teleport trail, eyes layer. Verified via HurtByTarget: charges, 7-damage hits. The stare path is not verified in game |

## Plan (shared systems first, Zombie as the reference import)

1. `mc_extract.py`: model (cubes -> skinned mesh, one bone per ModelPart), skeleton, textures (nearest-neighbour
   upscale so Nightreign's filtering keeps the pixels), clips sampled from setupAnim (idle, walk loop with root
   motion, attack swing, hurt, death flop from LivingEntityRenderer) in the RoR2 source format.
2. `build_minecraft_enemy.py`: reuses the RoR2 builder's native steps (FLVER, skeleton, physics, anims, TAE, graph,
   params, install); Minecraft attack windows / damage from entity data.
3. DLL controller `minecraft` (`src/lab/mc_ai.*`): port of the mob's goal selector (target selector, goals,
   MoveControl/LookControl, attack cooldowns) per mob, driving root-motion clips (never writing positions).
4. Reference lab (live): the game's dedicated server in-process (isolated dir, offline, fake player) with a tick
   recorder -> measured speeds, ranges, cooldowns, projectile paths; compare with Nightreign traces.
5. Particles / projectiles: Minecraft sprites through the Boss Lab overlay (lab::vfx) or native FXR where it fits.

## Projectile damage: the impact host (2026-10-18)

Owner report: "the skeleton misses every time". Root cause, measured in five agent runs (still player):
- The arrow's damage was a native bullet fired by the release clip. A DLL-driven NPC's bullet does not leave along the
  body's facing that SetYaw writes: hits came only when the shot went the way the first shot of the run went (all
  first shots hit, later ones only when the bearing matched within ~5 deg). Homing never engaged: the magic donor row
  (Bullet 10653000) has `nolockTargetDist 0` (= no target unless locked on); with 40 m, `isPenetrateMap 1`, pitch
  homing and the emitter-donor values the result stayed 1-2 of 11. A muzzle at chest height also changed nothing.
- `headingscan` / `headingdump` (lab commands kept for later engine work) found no separate heading that SetYaw
  misses; the candidate block at [[chr+0x50]+0x100] holds 4x4 matrices, not a heading. RoR2 straight shots that
  "hit" have blast children (HitBulletID) - their hits do not prove homing works for DLL NPCs either.

Fix (shared by every Minecraft projectile): the projectile flies in the DLL with the game's own physics (lab::mc_fx,
AbstractArrow drag 0.99 / gravity 0.05, steered toward the player's body at `homing_deg_s` until `homing_stop_m` -
the owner asked for very good accuracy) and its hit is delivered natively where it meets the player:
- `minecraft.impact` (c8519, roster key `impact`, `tools/minecraft/mc_impact_host.py`): an invisible host (zombie
  rig, every vertex collapsed onto one point, NpcParam: no lock-on, 0.001 capsules, hp 999999) with one strike clip
  per projectile type (StrikeArrow / StrikeBolt / StrikeFang / StrikeWitherSkull), each a TAE attack window with
  that projectile's AtkParam on a dummy 1.6 m in front of its chest.
- `lab::mc_host`: the lab spawns one host after a Minecraft mob whose controller has `impacts`; on an impact the host
  stands 1.6 m back along the flight, faces along it and plays the strike (rolls / i-frames still apply, no HP
  writes), then parks 8 m behind the mob (offset relative to the mob: Havok re-centres move absolute positions).
  Standing it on the player shoved the player (its fitted 0.3 m capsules).
- Roster: a mob's projectile is an attack `{"kind": "impact", "impact": "<host attack name>"}`; adding a projectile
  type = a new host attack + rebuilding `impact`.

## Shared systems added 2026-10-18 (rest of the roster)

- Speed rule fitted to every recording: ground velocity = 2.204 x (movement_speed x goal modifier)^2 blocks / tick
  (zombie 0.1166, skeleton 0.1378, enderman angry 0.446, illagers 0.27 all match); recordings' medians include stops.
- McRefLab scripts `angry` / `angrykite` (neutral mobs provoked by the player); all new mobs recorded
  (data/reference/minecraft/*.json).
- McLab: `holdingItem` pseudo-field (models that branch on ItemStackRenderState.isEmpty - illager ATTACKING, vex).
- mc_extract: eye layers (`eyes`), skins (`skins`: texture swaps shown by clips), health skins (`health_skins`),
  `render_scale` (Wither x2), `death_flip`, jump arcs (`leap_arc`), hover masters; bind pose ignores part visibility.
  New plans: spider, enderman, illager (vindicator / pillager / evoker), vex, golem, ravager, wither, dragon, crystal.
- mc_particles: animated baked models (evoker fangs bite frames, wither skulls), billboards (dragon fireball).
- mc_fx: portal particles + teleport trail, spell / dragon breath colours, EvokerFangs, hurting projectiles
  (AbstractHurtingProjectile), AreaEffectCloud, beams.
- mc_ai: goal pointers re-pointed when a controller moves (companion vectors reallocate - the third summoned vex
  crashed the game, null McConfig in Selector::Tick, dump symbolised with llvm-symbolizer); the heading is the
  controller's own (reading it back let the engine's stale native heading beat slow turners - the dragon flew off the
  arena); summons through the lab (Evoker vexes, dragon crystals: `summon_ring`); crystals off the boss bar.
- builder: `loco` role names (flyers), `capsule_width` / `capsule_height`, `health_bar: false`, `summons` passed on,
  impacts keyed by impact type.
- tools/mc_test.sh: lab_test.sh with the title-screen recovery (mc_session.sh + --reuse); tools/kill_test_game.sh
  closes only a game that took agent lab commands.
- lab commands: `headingscan` / `headingdump` (diagnostics from the bullet investigation).

## Known limitations (shared)

- Head look (LookControl) is not animated: Nightreign drives the bones from clips; the body turns instead.
- Hurt red flash (LivingEntityRenderer overlay) not reproduced yet.
- Particles draw over everything (overlay, no depth test), lit full bright.
- No pathfinding: bodies walk straight at their goal; scenery can stop them (a Pillager spawned behind the tents
  stayed there). The dragon hops 4 m toward its fountain when blocked for 3 s (Minecraft's flies through blocks).
- Flyers (Vex, Wither, Ender Dragon) keep their capsule on the ground and lift the model in their clips: hover
  heights are discrete (Wither 5 m / 1.5 m, dragon 14 m / 5 m / perched); their hurt capsules rise with the bones.
- The dragon's neck and tail do not bend along its flight (the renderer's flight history is not reproduced); its
  holding pattern is 12 m around its spawn point (60 blocks in Minecraft) to stay inside the Sparring Grounds field.
- Player knockback from repeated hits can push a still test player off the arena edge (Vindicator / Ravager runs).
- The harness's `home` teleport still drops the player into the hub about one spawn in three; test one id per launch
  when a result matters.

## Exact next task

All 12 roster mobs (+ Vex, End Crystal, impact host) are in game and pending the owner's gameplay test (2026-10-18).
Open: the Enderman stare path in game, Ravager stun / roar (needs a shield block), Wither blue skulls from idle heads,
dragon neck / tail bending, iron golem flower / villages (not in the arena). Wait for the owner's notes.
