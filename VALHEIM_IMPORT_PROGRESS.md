# Valheim import progress

Started 2026-10-18 (owner's list). Read this first when resuming Valheim work.

## Roster (data/valheim_roster.json)

| Key | Name | dst | Status |
|---|---|---|---|
| troll | Troll | c8600 | installed 2026-10-19 (new AI) |
| troll_log | Troll (log) | c8618 | **new**, installed 2026-10-19: Humanoid random set 2 (log in hand, vertical / horizontal swings) |
| greydwarf | Greydwarf | c8601 | installed 2026-10-19 |
| greydwarf_brute | Greydwarf Brute | c8602 | installed 2026-10-19 |
| greydwarf_shaman | Greydwarf Shaman | c8603 | installed 2026-10-19; heals itself (FriendHurt heal) |
| skeleton | Skeleton (sword) | c8604 | installed 2026-10-19 |
| skeleton_archer | Skeleton (bow) | c8605 | installed 2026-10-19 (first install) |
| rancid_remains | Rancid Remains | c8606 | installed 2026-10-19 |
| ghost | Ghost | c8607 | installed 2026-10-19 (flyer) |
| draugr | Draugr (axe) | c8608 | installed 2026-10-19 |
| draugr_archer | Draugr (bow) | c8609 | installed 2026-10-19 |
| deathsquito | Deathsquito | c8610 | installed 2026-10-19 (flyer) |
| fuling | Fuling (club) | c8611 | staged; **re-install pending** (game was running) |
| eikthyr | Eikthyr | c8612 | **re-install pending** (old config installed) |
| elder | The Elder | c8613 | builds (staged 2026-10-19); **install pending** |
| bonemass | Bonemass | c8614 | builds; **install pending** |
| moder | Moder | c8615 | installed 2026-10-19: flight phases (takeoff / air ice spit / landing / ground melee) |
| blob | Blob | c8616 | builds; **install pending** (Bonemass summon) |
| tentaroot | Root | c8617 | builds; **install pending** (Elder summon) |

**2026-10-19 (afternoon):** all 19 installed, regulation rebuilt, DLL with the MonsterAI port in bin/. Agent spawn
tests (lab_test.sh): Moder takes off, spits ice in the air, lands after 20 s and fights on the ground (taunt, breath,
claws, bite); log troll both swings land (h 287 / v 335 after defence); skeleton archer arrows land; Elder shoots and
spawns 15 roots; Bonemass throws; shaman fights; Eikthyr cycles charge / stomp / antler; Fuling, Greydwarf chase and
hit. Fixes from those tests:
- Moder circled 35 m out (randomMoveRange) past the arena edge and her ground capsule fell: MoveTo goals off the
  walkable mesh are pulled to the nearest walkable point; a creature far below the player and off the mesh is put
  back near its spawn once (one warp, never per frame).
- Vertical swings missed at range: melee hitboxes are now one capsule per Valheim sphere-cast ray across the swing's
  arc (yawed for Horizontal, pitched for Vertical, rays stopped at the ground), up to 9, sharing the origin dummy.
- Eikthyr ended a charge against the tent off the navmesh: BaseAI.MoveAndAvoid's corner escape (no 0.2 m progress
  in 1.5 s while moving -> head away +-20 deg for 2 s) applies to every mover here.
- Moder's ice shard is 30 pierce + 200 frost per shard in Valheim (frost is direct damage): x5 (mountain) = 838 after
  defence for one shard - faithful to an unprepared Valheim player; lower roster `damage_scale` for moder if too harsh.

## Pipeline (one command per creature)

`tools/.venv/Scripts/python.exe tools/valheim/build_valheim_enemy.py <key> --install`, then
`tools/convert/build_sekiro_regulation.py --install` (params) and `tools\build.bat` when DLL code changed. Never install
while `nightreign.exe` runs.

1. **Bundles** (`tools/valheim/vh_index.py` once): `extracted/valheim/bundle_index.json` (asset path -> bundle) and
   `bundle_deps.json` (CAB -> bundle, bundle -> external CABs). `vh_unity.load_for` loads an asset's bundle plus its
   CAB closure; MonoBehaviour fields come from the game's own assemblies (TypeTreeGenerator over valheim_Data/Managed).
2. **Reference lab** (`tools/reflab/valheim`, copy at `C:\GameMashups\ValheimRefLab`, BepInEx + VhRefLab plugin, saves
   blocked): Valheim creatures use Humanoid avatars (muscle clips), which only Unity can turn into bone poses, so the
   lab instantiates the prefab at the main menu and evaluates every controller clip with a PlayableGraph (foot IK off)
   at 30 fps. `vhlab.py batch <prefab>=<key> ...` samples many prefabs in one launch (480x270 muted window, quits).
3. **Extract** (`vh_extract.py <key>`): rig from the lab's bones, skinned meshes (LOD0) posed onto the lab rest pose,
   VisEquipment loadout (held items rigid on the hand / helmet attach points, armour skinned by bone name),
   textures (alpha-tested hair as BC7 sRGB), every clip at its state speed and the clip's own `Speed` events
   (CharacterAnimEvent.Speed: wind-ups slow, strikes fast), "Loco Walk" / "Loco Run" from the Movement blend tree
   (the child nearest Character speed / runSpeed at its time scale, so cadence matches travel), foot plants (step
   sounds), each weapon's clip / hit event / origin joint position, a procedural death fall.
4. **Build** (`build_valheim_enemy.py`): the RoR2 / Minecraft NrTool chain (donor c4600 clone, unity-model FLVER,
   nr-skeleton, fitted ragdoll, nr-anims, pack-anims, tae-json, nr-rig-retarget, nr-graph-remap, param rows).
   Attacks from the weapon items: melee = TAE window at the hit event with an AtkParam capsule along Valheim's sphere
   casts (horizontal fan widens it, vertical swings add a capsule to the ground), area = one sphere, None = clip only,
   projectile = DLL flight + shared impact host (Valheim strikes are appended to the Minecraft roster's `impact` entry
   with `damage_nr`, and the host is rebuilt automatically). Valheim stagger replaces native poise (999).
5. **Sounds** (`vh_audio.py`): Character hit / death, MonsterAI alerted / idle, FootStep (stone / default), weapon
   start / trigger / hit, projectile hit effects -> ZSFX clips decoded by UnityPy -> `mod/audio/<dst>/audio.json`.
6. **Projectile visuals** (`vh_fx.py`): the projectile prefab's mesh baked for the overlay, or a billboard of its
   particle texture.

## DLL controller (src/lab/vh_ai.*, type "valheim")

Port of MonsterAI.UpdateAI / BaseAI / Humanoid.EquipBestWeapon / Attack / Character (decompiled in
`extracted/valheim/decompiled`, read only; Player / SpawnAbility / Aoe added 2026-10-19 with ilspycmd), in the game's
order each frame:

- **Takeoff / landing** (BaseAI.UpdateTakeoffLanding, `randomFly`: Moder) - lands after airDuration when below
  maxLandAltitude, takes off after groundDuration; no attacks for takeoffTime after a takeoff (IsTakingOff).
- **Sleep** (MonsterAI.UpdateSleep): the bosses spawn asleep and wake after the sleep delay (they hunt the player) or
  when hurt / within wakeupRange.
- **Hunt** (enableHuntPlayer: the four bosses): always alerted, FindEnemy falls back to the player within 200 m.
- **UpdateTarget**: every 2 s (6 s beyond 50 m, random first 0-2 s), never during an attack; hearing = within hearRange
  and the player's noise range, sight = viewRange (stealth 1) and viewAngle unless alerted. Give up (alert off, target
  dropped, next search in 5 s) after 30 s unsensed, or - not hunting - 60 s without attacking or beyond maxChaseDistance
  from the spawn (Troll 200 m, Fuling 300 m).
- **Player noise** (Character.AddNoise, decays 4 m/s): moving 15 m, running (> 5.5 m/s) / jumping 30 m, a hit on the
  creature 30 m (Attack.m_attackHitNoise). Nightreign's own player state is not readable, so it is read from motion.
- **Flee** when hurt within 20 s while not having attacked for 30 s (fleeIfHurtWhenTargetCantBeReached; not Ghost,
  Deathsquito, bosses): 25 m away within +-45 deg, a ground point on the navmesh; fleeIfLowHealth (unused by this roster).
- **Circle target** (Fuling: every 8 s for 6 s at 8 m) and **circulate while charging** (Greydwarf, Deathsquito, Fuling,
  Eikthyr; Moder in the air): while the chosen weapon recharges, BaseAI.RandomMovementArroundPoint round the player at
  randomMoveRange (40 deg steps every randomCircleInterval, 90 deg inside half the distance, the side ahead).
- **EquipBestWeapon** every second outside attacks: CanUseAttack (aiWhenWalking / aiWhenFlying + altitude band, health
  window), minimum range, interval, in range / out of range / any, aiPrioritized and aiPrioritizedIfAngleCheckValid;
  no usable item -> unequipped (idle movement). Weapon ready = aiAttackInterval passed, Humanoid time since the last
  attack ended >= minAttackInterval (Eikthyr 2 s, Elder 1 s, Moder 2 s), not taking off.
- **Attack** when in range (3D distance - player radius), seen, alerted and facing within aiAttackMaxAngle
  (aiInvertAngleCheck honoured); m_attackRandomAnimations picks the clip; projectiles / summons / heals at the clip's
  hit event; toggleFlying (none in this roster) switches flight.
- **Shaman heal** (AiTarget.FriendHurt, Greydwarf_shaman_heal -> shaman_heal_aoe -> SE_Greydwarf_shaman_heal):
  BaseAI.HaveHurtFriendInRange counts the caster, so a hurt shaman heals itself - 20 HP x hp_scale over 4 s in 0.5 s
  ticks, every 10 s while hurt (green motes). Other creatures in the lab are not healed (no friend list in the DLL).
- **Rotation** (Character.UpdateRotation): toward the look direction (the path while moving) at turnSpeed /
  runTurnSpeed (the run flag stays set while standing, as Character.m_run) / flyTurnSpeed in the air, x
  sqrt(|delta| / 90 deg) (eased in the air), x the attack's speedFactorRotation - 0 after the clip's "Stop" event
  (Humanoid.OnStopMoving).
- **Smooth movement** (BaseAI.MoveTowards): Valheim scales forward speed by 1 - angle / moveMinAngle; the root-motion
  walk / run clip plays while that factor is >= 0.5, else the creature turns on the spot.
- **Stagger**: Character.AddStaggerDamage (threshold staggerDamageFactor x max HP, decaying a fifth per second); it turns
  to face the hit (RPC_Stagger) and takes double damage while staggered (RPC_Damage: ApplyModifier(2) + crit).
- **MoveTo**: arrive within max(dist, 1 m run / 0.5 m walk) (flyers 1 m), path re-planned at most every 1 s or when the
  goal moves 1 m (BaseAI.FindPath), navmesh route (mc_path), straight off the mesh.
- **Moder flight**: the capsule stays on the ground; vh_extract bakes Movement_Flying (Hover / FlyForward / Glide at
  flySlowSpeed 10 / flyFastSpeed 20 m/s), the takeoff (rising) and the landing (free fall from the altitude, then the
  Land clip) and the flying attacks (dragon_spit_shotgun: AirAttack2) at flyAltitudeMin = 10 m (roster `fly_lift_m`
  overrides). Moder spawns flying (Character.m_flying) and takes off first; in the air only the ice spit (aiWhenFlying),
  on the ground bite / claws / breath / taunt (aiWhenWalking). Projectiles leave from the lifted jaw.

Projectiles: Attack.FireProjectileBurst spawn point, aim at the target's centre (no lead, as Valheim), spread
+-projectileAccuracy, gravity / drag in mc_fx::Ballistic (50 Hz), hit -> mc_host strike. Movement on root-motion clips
along the navmesh route (mc_path).

## Scale

1 Unity unit = 1 m. HP x4.5 (troll 600 -> 2700), damage x7 (troll punch 60 -> 420). Valheim player HP is ~25-200 by
food; a troll punch on a Black Forest player takes ~40 %, here ~30-40 % of 1000 after defence.

## Known gaps / next

- Line of sight is not tested (no raycast in the DLL; a navmesh test would wrongly block sight over ledges): creatures
  see through walls within view range.
- Movement during attacks (Attack.m_speedFactor 0-0.5 x speed toward the target) is not applied - root motion only.
- Status effects (poison, frost, lightning DoT) are folded into the hit (poison: half at once; Bonemass aoe a tenth per
  tick); damage modifiers (resistances, e.g. skeletons weak to blunt) are not mapped to Nightreign resistances.
- Moder's flight altitude is one baked height (10 m); Valheim varies it 10-20 m while circling.

## 2026-12-17 offline check
Troll rock hit at 15 m for 159. Eikthyr charge hit twice for 413 with visible bolts (logs/boltclose17.png). See NIGHTREIGN_REMAINING.md and logs/owner17.log.
