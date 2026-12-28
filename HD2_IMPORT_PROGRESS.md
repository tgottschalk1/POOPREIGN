# HELLDIVERS 2 -> Nightreign import (started 2026-11-07, owner asleep: "creating a helldivers 2 to nightreign port ...
the first enemy I want to see is the trooper automaton enemy. I plan on eventually getting every single automaton so
i can make an army." + "make sure you are porting the system of which enemies in helldivers 2 operate on, not just
the assets and animations")

Owner has 0 hours in the game: irrelevant, only the installed files are read. Helldivers 2 is online-only with
nProtect GameGuard: **it is never launched** (no reference lab possible); everything is read from the install
(`C:\Program Files (x86)\Steam\steamapps\common\Helldivers 2`, the "prod_slim" 23 GB build).

## Route (research 2026-11-07)

- Community tool: **filediver** (xypwn/filediver, BSD-3-Clause, Go): extracts units (GLB), textures, Wwise audio,
  animations, and ships the game's gameplay tables (`datalibrary/generated_*.dl_bin`, dumped from the packed exe).
  Running its exe was refused by the agent's safety check; as for MHW, **our own Python readers** are written from
  its source (cloned read-only to `extracted/hd2/thirdparty/filediver-src`, never run or linked).
- Gameplay numbers: filediver's datalibrary dumps (exact game data: health zones, weapons, projectiles, damage,
  explosions, AI settings) - verified against the community wiki (helldivers.wiki.gg) on every value checked.

## Tools (`tools/hd2/`)

| Tool | What |
|---|---|
| `hd2_archive.py index / find <re> / extract <name> <type>` | prod_slim DSAR bundles (`bundles.nxa` DSAA table, LZ4 chunks) -> Stingray archives (72 B header, 32 B types, 80 B files) -> any file's main / stream / GPU data; murmur64a names (filediver's `hashes.txt`); index `extracted/hd2/index.json` (81 683 files) |
| `hd2_unit.py dump <unit>` | unit (joints = bind matrices, skeleton maps, mesh layouts, meshes, materials), geometry_group, bones, animation (packed quats, compressed keys), state_machine (layers, states, animations, event transitions), material (texture slots, settings), texture (DDS = main[0xC0:] + stream + GPU) |
| `hd2_extract.py <key> [--list]` | unit -> `model.json` / `skeleton.json` / `textures/*.dds` / `clips/*.json` / `clips.json` (the Valheim / MHW intermediate); LUT material bake (id masks -> material LUT row colour, metal darkened, red lights -> emissive); clips sampled at 30 fps, root travel -> root motion; `--list` = state machine with every animation's length / travel |
| `hd2_datalib.py` | datalibrary reader: instances ("LDLD"), the type library (sizes / offsets / array lengths; member names are stripped), component tables (hash map + components), generic type-library decoder |
| `hd2_gameplay.py <key>` | `extracted/hd2/<key>/hd2_gameplay.json`: health zones, weapons (projectile -> damage), throwables (explosion), melee damage, AI state settings |
| roster | `data/hd2_roster.json` (dst c6800-c6899) |

Space: Stingray right-handed Z up, characters face +Y (`facing "+y"`) -> Nightreign (x, y, z) = (-x, z, -y)
(reflection; triangles flipped, tangent sign flipped).

## Automaton names in the files (for the army)

`content/fac_cyborgs/`: **cha_conscript** = Trooper / Raider family (entities `cha_conscript_base` 125 HP, `_melee`,
`_jump` / `_jetpack_standard` (Jet Brigade), `_flamer` (Pyro), `_shotgun`, `_scout`, `_scout_walker_rider`,
`_tier_1..3`, ivory legion / iron fleet skins), `cha_conscript_commander` (Commissar?), **cha_soldier** = Devastator
family (750 HP: `_rpg` rocket, `_mg` heavy, `_jetpack_standard`, `_shotgun_ivory_legion`, ...), **cha_berserker**
(750), **cha_cyborg_elite** (750, `_rusher`, female variants), **cha_lieutenant** (1800: `_assault`, `_suppressor`,
`_artillery`, jumppack = Hulk-class?), `vehicles/` (93 names: tanks, striders, dropships), `turrets/`,
`emplacements/`.

## Trooper (`hd2.trooper`, c6800) - data found (all from the game data)

- Unit `cha_conscript`: 112 joints, LOD0 `g_body_LOD0` 31 655 verts, one LUT material `m_conscript`
  (`cha_conscript__array` id masks RGBA8 x2 layers, `conscript_00` material LUT 8 rows x 23 columns float16,
  `cha_conscript_nac` normal / AO / cavity BC7). Height 1.85 m (head), 2.0 m (antenna).
- Health (HealthComponent / DamageableZoneInfo, 456-byte zones; offsets in `hd2_gameplay.ZONE_FIELDS`): main 125;
  head 40 fatal 100 %; chest 100 fatal 100 % (chest / boss / pelvis / collars); arms 65 not fatal 50 %; legs 90
  fatal 65 %; armour 0 everywhere. = wiki.
- SMG (`conscript_smg`): 425 RPM, magazine 30, spread 150 x 150 mrad, projectile 65 (10 mm, 250 m/s, drag 1.5,
  gravity 1, life 6 s) -> damage 15: 35 / durable 6, AP 2/2/1/0, demolition 10, stagger 10, push 15. = wiki.
- Flare gun (`conscript_flaregun`, left hand): projectile 333 (40 mm, 40 m/s) -> 20 damage, stagger 30.
- HE grenade (`conscript_grenade_he`): fuse 5 s, explosion 329: inner 1.2 / outer 6 / stagger 8 m -> damage 454:
  200, AP 4, demolition 30, stagger 50, push 40. = wiki.
- Melee: DamageInfo 605: 35 / 15, AP 2, stagger 10, push 10 (= wiki "Steel Fist").
- AI (AiEnemyComponent): behaviour 36, task cooldown 20 s; sight 50 m (eye `attach_fx_eye`), hearing 40 m; guard
  3.5 m/s (locomotion "guarding", idle ability every 5-15 s), investigate 5.2 m/s for 20 s, combat 5.2 m/s, strafe
  3.5 m/s within 10 m, reposition 3-6 m every 4-8 s (max 30 m), engage values 5 / 20 / 10 m, aim time 0.25 s,
  suppressed accuracy 0.4, close range 15 m; retreat 50 / 10 m for 20 s; flank 10-30 m; squad spacing 21 / 17 m.
- Animations (state machine `cha_conscript`, 17 layers): guarding / combat idle, combat walk in 16 directions
  (2.0 m/s), run 8 m/s, turns in place, Aim, Reload (smg, 3.33 s), Grenade_Throw (2.17 s), two melee lunges
  (1.33 s, 1.36 / 1.06 m), four directional staggers, Stunned, flight (Jet Brigade), spawn / drop-pod states.
  Death is a ragdoll in HD2 (`Dead_1`): a fall-back clip is synthesised (stagger + tip over).

## Status (2026-11-07 03:25)

- [x] Readers (archive, unit, animation, state machine, material, texture, datalibrary) - tested on the Trooper.
- [x] Model + baked texture + SMG (rigid on attach_r_hand) + 19 clips extracted; previews rendered
  (`extracted/hd2/trooper/preview_3000.png` idle, `3002` aim with the SMG, `3019` death fall).
- [x] Gameplay JSON (health zones, weapons, grenade, melee, AI).
- [x] Builder `tools/hd2/build_hd2_enemy.py` + DLL controller **"hd2"** (`src/lab/hd2_ai.*`, config loader
  `hd2_config.cpp`; registry / lab / poopreign check / tests wired like "valheim"); `mc_fx::Beam` takes a colour.
- [x] **Installed `hd2.trooper` (c6800)**: HP 500 (125 x4), bolt 175 (35 x5), grenade 1000 / 550 / 250 tiers, melee 175;
  impact host rebuilt with the strikes (`StrikeHd2TrooperBolt`, `StrikeHd2TrooperGrenade0..2`); regulation cycle
  (seed 201030), validator passes, registry 1073 definitions OK, CTest 7/7, difficulty workbook exported (rating 2,
  weight 2). Scaling profile `data/scaling.json` pipeline `hd2` (hp 4, attack 5).
- [ ] **In-game test** (owner's go - no agent launches without it).
- [ ] Sounds: banks found (`content/audio/weapons_bots`, `env_bots`, `gore_bots`, ...; 18 980 Wwise events indexed in
  `extracted/hd2/wwise_events.json`), but the entity audio fields are not Wwise event ids nor known names: the
  event -> sound mapping is still to be found (AnimationEventTriggerSettings / FoleySound components are the lead).
- [ ] Hit zones are assigned by weight (chest 45 %, legs 16 % each, arms 8 %, head 7 %); exact per-part hits need
  Nightreign's hit-part ids on the ragdoll capsules (NpcParam partsDamageRate) - RE needed.
- [ ] Flare: no flare animation is used yet (the Aim pose + a red flare beam rising); bot drop = 2-4 `hd2.trooper`
  round it after 4 s, once per session per 45 s.

## The army so far (2026-11-07 04:15) - 13 installed, regulation cycle done, validator / registry (1085) / CTest 7/7

| Registry id | dst | Unit / entity | HP (x4) | Weapons (data) | Notes |
|---|---|---|---|---|---|
| `hd2.trooper` | c6800 | cha_conscript / _base | 125 | conscript_smg 425 RPM 30 rd, flare gun, HE grenade | hand-checked config |
| `hd2.devastator` | c6801 | cha_soldier | 750 | soldier_standard_rifle (arm mount) 350 RPM 12 rd | armour AV1-3; punch / stomp |
| `hd2.berserker` | c6802 | cha_berserker | 750 | twin soldier_chainsaw | melee only; chainsaw damage estimated (70) |
| `hd2.rocket_devastator` | c6803 | cha_soldier_rocket / _rpg | 750 | rifle; **rocket barrage not ported** (ability code) | |
| `hd2.heavy_devastator` | c6804 | cha_soldier_heavy_weapon / _mg | 750 | soldier_machinegun + shield | bursts of 10 |
| `hd2.commissar` | c6805 | cha_conscript_commander | 125 | conscript_handgun, flare, grenade, blade (estimated 50) | |
| `hd2.hulk` | c6806 | cha_lieutenant / _base | 1800 | twin lieutenant_cannon 100 RPM 3 rd, 80 dmg AP5 | Hulk Bruiser; swat estimated |
| `hd2.hulk_scorcher` | c6807 | cha_lieutenant_assault | 1800 | lieutenant_saw | named "Hulk Assault (saw)"; flamethrower not ported |
| `hd2.claw_trooper` | c6808 | cha_conscript / _melee | 125 | twin conscript_melee_claw, flare, grenade | melee only; claw damage estimated (50) |
| `hd2.shotgun_trooper` | c6809 | cha_conscript_tier_2 / cha_conscript_shotgun | 125 | shotgun (unnamed entity): 6 pellets x 40, 55 RPM, 150 m/s, 0.1 s | 6 shells per reload (override) |
| `hd2.scout_trooper` | c6810 | cha_conscript / _scout | 125 | conscript_smg, flare, grenade | |
| `hd2.pyro_trooper` | c6811 | cha_conscript_ivory_legion / _flamer | 125 | conscript_flamer (SprayWeapon -> projectile 51: 60 m/s, drag 10, 0.6 s, 60 fire) | stream 300 RPM, hits x0.5, engage 2-6 m |
| `hd2.jet_trooper` | c6812 | cha_conscript_iron_fleet / _jump | 125 | conscript_smg + jumppack, flare, grenade | jetpack leaps not ported |

Army pipeline: `tools/hd2/hd2_autocfg.py <key> <entity> --dst c68NN --name X --write` drafts the roster entry (unit,
weapons from Inventory + MountComponent with their attach joints, clips picked from the state machine by travel /
loop / state names, staggers by travel direction, death synthesised), then add `spawn_difficulty` (+ overrides:
`melee_damage`, `burst`, `burst_delay`, `stagger_fraction`, `capsule_*`, `flare`) and
`build_hd2_enemy.py <key> --install --extract`; previews `tools/minecraft/mc_preview.py <key> 3002 0 --root
extracted/hd2`; then the regulation cycle. Meshes: LOD0 = most triangles per LOD parent node; each material group
compacted to its own vertices. Zone hit weights by region (head 7 %, torso 45 %, arms 16 %, legs 30 %); armour:
player AP 3 (AV < 3 full, = 65 %, > 25 %).

Not ported yet (ability code, not in the data): rocket barrages, flamethrowers, the Hulk's / Berserker's / Commissar's
melee damage (estimates marked in the roster comments), Jet Brigade flight, vehicles (striders, tanks, dropships,
gunships), turrets / emplacements, fabricators.

## Controller "hd2" (src/lab/hd2_ai.cpp) - what runs

Guard at the post until it sees (50 m, 120 deg), hears (40 m x the player's speed) or is hit (or the player is
within 8 m); combat: holds the engage band 5-20 m (backs away inside 5 m with WalkB facing the player, walks in
beyond 20 m, runs beyond 30 m, strafes left / right in random 1-2.5 s bursts every 4-8 s); aim 0.25 s, burst of 5 at
425 RPM, 3.2 s burst delay standing (x0.85-1.15), 30-round magazine -> Reload clip; bolts 250 m/s inside the 150 mrad
cone, red tracers (mc_fx::Beam), segment vs player capsule -> impact host strike; grenade every 25 s (35 % per
check, 8-30 m) thrown on an arc, blinking until its 5 s fuse, explosion tiers by distance (inner 1.2 m -> outer
6 m); punch under 2.4 m (TAE window at the strike frame from the clip: 0.67 / 0.70 s); damage zones (fatal head /
chest / legs kill when their zone health is gone; arms take 50 % to main and the right arm's loss = melee only);
stagger clip by hit side for hits >= 20 % of max HP; death clip, corpse 8 s.

## Status 2026-11-07 ~05:40 (owner asleep)

- **14 units installed** (the 13 above + `hd2.scout_strider` c6813: cyborg_walker_scout 500 HP, hull gun on `gun_pitch`
  300 RPM 60 dmg AP4 bursts of 8, stomps as melee, the pilot = cha_conscript posed in the combat idle at
  `attach_pilot` 0.5 m down - new "posed attachments": `attachments[].pose` (animation) + `offset`, CPU-skinned in
  hd2_extract). Muzzle from the gun's attach joint (`build_hd2_enemy.muzzle_of`, roster `muzzle_joint`).
- Regulation cycle (seed 201030), validator, registry 1086, CTest 7/7, difficulty workbook exported.
- Controller fixes: alert remembers where the player was (a hit from out of sight no longer sends it to the origin),
  grenade throws need a grenade config, hd2.json without ai / weapon is refused at load (BLOCKED, not a crash).
- **Audio ported (2026-11-07 ~06:30)**: the entity fields hold **Wwise event ids directly** (weapon component audio
  fields, HealthComponent DeathSoundIDs, AiEnemyComponent VO idle / alert, AnimationEventTriggerSettings sound
  events: 758 / 766 are event ids). `extracted/hd2/wwise_events.json` = event id -> every bank holding it (they are
  all in `content/audio/bots_interceptor` for the units so far). Banks: HD2 XOR-scrambles BKHD version / id
  (version ^= 0x8c ^ 0x9211bc20, id ^= 0x50c63a23 ^ 0xf3d64a1b; filediver / Hellextractor #25) - undone, then wwiser +
  vgmstream (`tools/hd2/hd2_audio.py`, renders via `mhw_audio.render`). Every installed unit has `mod/audio/<dst>/`
  + hd2.json `sounds`: fire (10 units; the shotgun and flamer fire events are not found yet), death (13), idle radio
  chatter (12, played every 10-20 s guarding / 6-12 s in combat), alert (Hulks). Gain `data/import_audio.json`
  "HELLDIVERS 2": 0.3. Footsteps: FootstepEvent / Foley components hold no event ids (surface switches) - silent.
  `project.wwise_metadata` = per event (id, radius, max / min duration) - the SMG shot: 80 m, 3.9 s (shot + tail).
- Next: in-game test (owner's go), footsteps / shotgun / flamer sounds, rocket barrages / Jet Brigade leaps (ability code), tanks /
  turrets / gunships / dropships (no walker clips - need their own handling).

## Owner test 2026-11-07 midday -> "lock in" pass (Claude, owner at the PC: no game launches)

Owner: "REALLY BAD ... the port needs to be 1to1 ... the lasers look awful, they need to look and glow like the lasers
in hd2 ... the movement ai is really awkward and some of the models dont look quite right". Log of that test
(`logs/bosslab.log` 11:44-11:46): melee units flickered Run (3008) <-> CombatIdle (3001) every 30-100 ms at the melee
boundary; gun units stood in the Aim pose through aim + burst + a 3.2 s delay (never fired on the move).

### Lasers: native bullets carrying HD2's own bolt (tools/hd2/hd2_fx.py + hd2_fxr.mjs)
- Root cause of the look: bolts were ImGui overlay strokes (`mc_fx::Beam`): flat, no glow, no depth (through walls),
  no light, no impact.
- HD2 data found: ProjectileInfo field names from filediver `datalibrary/projectile_settings.go`; the bolt is the
  projectile's **ParticleThrusterEffectPath**. Two families in the bot arsenal: light `c75505f2761236a5` (Trooper SMG,
  Devastator rifle, Heavy Devastator MG, Commissar pistol, shotgun pellets; colours (255, 25.65, 15.3) + (255, 20.4,
  20.4), intensity 4.5, widths 0.033 / 0.052, length 0.025) and heavy `c5d62d29ca3b2eef` (Hulk / Strider cannons,
  350 m/s; (255, 0, 0) / (255, 44, 44) / (255, 45, 36), widths 0.18 / 0.15 + a 1.0 glow, length 0.05). Bolt sprite
  `e50821f14a4df1fc` (4-frame elongated glow) extracted to `extracted/hd2/fx/`.
- Native FXR per unit (`mod/sfx/sfxbnd_<dst>.ffxbnd.dcx`, ids 860000000 + (dst-6800)*1000 + n, texture 56000 in
  `data/hd2_fx_textures.json`): **bolt** = white-hot core / red-orange glow / faint red halo QuadLines with native bloom
  + head glow + red PointLight (lights the ground it passes); **impact** = flash, spark streaks, embers, light (on
  walls and bodies: Bullet sfxId_Hit / Flick); **muzzle flash** = flash + light (TAE 96 per shot); flamer = a
  continuous stream of growing, cooling fire billboards + light.
- Every shot is a native Bullet (AtkParam + Bullet + BehaviorParam, judge 20): HD2 speed, spread = half the weapon's
  mrad cone as `shootAngleY/XMaxRandom`, weak yaw homing (20) + strong pitch homing (600) via the bullet's own target
  search (DLL NPCs have no engine target), pellets = numShoot. Fired by TAE type 2 events on **fire variants** of
  Aim / WalkF / WalkB / WalkL / WalkR (id + 100, one event per RPM interval through the cycle) from **muzzle dummies
  120/121 at the real barrel**: the gun unit's `attach_muzzle` joint posed by the HD2 Aim clip (twin guns = two
  muzzles, alternating). The overlay path stays only for `overlay_bolts: true` in the roster.

### Movement / combat AI (src/lab/hd2_ai.cpp)
- The gun is its own state machine beside the movement: Ready -> Aiming (aim time) -> Firing (burst at RPM; the
  fire variant of whatever clip the unit is in, so it fires while advancing / strafing / backing off) -> Cooling
  (burst delay, still moving) -> Ready.
- Movement intents are held: Advance beyond the engage max (directional walk clip of the navmesh path while facing
  the player, 4 sectors with 20 deg hysteresis), Back inside the engage min, Run beyond 30 m (released at 22.5 m),
  and in the band HD2's reposition rhythm: hold for the 4-8 s interval, then a 3-6 m strafe / advance. Intents freeze
  during a burst. Melee units chase with hysteresis (start beyond 1.15 x melee range, stop inside 0.85 x; run beyond
  9 m, walk inside 6 m): the flicker is gone.
- Standing turns are 25 % slower; the log line now shows move / weapon state and the clip.

### Models: HD2's LUT shader ported (tools/hd2/hd2_extract.py lut_colour)
- The old bake used only the LUT base colour and let the last matching id-mask channel win. Now: filediver lut.frag's
  row rule (first channel per layer) and its colour path - base -> detail colour (lut_2) by detail intensity -> worn
  colour (lut_6) and edge colour (lut_5) by detail roughness, driven by base_data wear / occlusion and by the global
  material detail tiler (`.../detail_tilers/customization_detail_tiler_array`, sampled per row: its x -15..26
  coefficients and non-zero means change whole parts). Compared with the wiki renders: Hulk now dark gunmetal + maroon
  (was brown), Trooper dark limbs + worn red plates (was flat light grey), Devastator darker.
- Not done: a metallic map (Nightreign's C[AMSN] `_m` is single-channel BC4; NrTool's unity-model leaves it empty) -
  the Trooper's skull is HD2 dark chrome (LUT base 0.08, metallic 1) and reads near-black without reflections.

### Still overlay / not ported
Grenade (blinking dot + Minecraft explosion sprites) and the flare are still `mc_fx` overlay; rocket barrages, Jet
Brigade leaps, turn-in-place clips (HD2 has them; bodies rotate in place for now).

### Installed 2026-11-07 ~13:10 (game closed throughout; NOT tested in game - owner at the PC)
- All 14 rebuilt with `--extract` (new bake) and installed; native fire on 12 (light bolt: Trooper, Devastator, Rocket /
  Heavy Devastator, Commissar, Shotgun (6 pellets), Scout, Jet; heavy bolt: Hulk (twin muzzles, data: 500 RPM x 3),
  Scout Strider; flame: Pyro Trooper, Hulk Scorcher); Berserker / Claw Trooper melee only.
- Regulation cycle (uninstall -> build_sekiro_regulation --install -> universal seed 201030, Night 2 Mithrix ->
  validate_native_package: verified). DLL built, CTest 7/7, registry 1086 definitions.
- `tools/validate_roster.py` had no `hd2` controller branch (it read hd2.json as a DS1 ai.json and crashed with
  KeyError 'attacks'): `hd2_controller_errors` added (clips + request slots, fire clips, muzzles, effects binder,
  sounds under mod/audio/<chr>). HD2 passes; the 7 remaining errors are pre-existing `encounter.*` identity issues.
- What to look at in the owner test: bolt brightness / width / length (hd2_fx.bolt_layers), bolts actually reaching
  the player (aim = weak yaw / strong pitch homing - if shots sail past, raise `homingAngle`), muzzle flashes at the
  barrel, impacts on walls, flame stream look, units walking + shooting, strafing rhythm.

### Second round (same afternoon, owner: "keep working on it, dont stop until i say")
- **Grenades native**: four distance bands (8-12.5 / -17.5 / -23 / -30 m), each a copy of the throw clip (3200-3203)
  whose TAE throws its own bullet at a 40 deg lob with the band's ballistic speed (9.5-15.9 m/s) from dummy 130 at the
  real release point. The release is now found from the clip (fastest forward hand speed): the Trooper throws overhand
  with its LEFT hand, 2.0 m up at 1.45 s - the old fixed 1.05 s release was mid wind-up. Landing -> fuse bullet
  blinking red for the rest of HD2's 5 s -> three chained explosion bullets (1.2 / 2.9 / 6 m) summing HD2's falloff
  (1000 / 550 / 250 at x5). Explosion FXR uses HD2's own HE colours (ExplosionInfo 329 -> 14d9885739b3a77f: deep reds,
  warm grey smoke (0.45, 0.38, 0.35)): flash, fireball, sparks, embers, smoke, 14 m light.
- **Flare native**: FireFlare clip (3210, Aim copy) fires the flare bullet up at 40 m/s for 0.5 s (projectile 333),
  then a red flare hangs and drifts down for 6 s (red smoke, 30 m red light) while the DLL calls the bot drop.
- **Rocket Devastator rockets** (were not ported): the entity itself carries the pods' weapon (cha_soldier_rpg
  ProjectileWeaponComponent -> projectile 250: 45 m/s, 30 dmg, explosion 91: 0.65 / 1.65 m, 70 dmg; 12 rockets, 350
  RPM). FireRockets clip (3220) fires a 6-rocket salvo alternating the l_ / r_missile_pod3 dummies (140/141); rocket
  FXR from its thruster colours (exhaust flame, red streak, grey smoke trail); controller: salvo at 10-60 m, 60 % roll,
  7 s cooldown, 12 rockets total (HD2's pods run dry).
- **Turn in place**: HD2's state-machine turn clips found automatically (`hd2_extract.py <key> --turns`: no travel,
  root heading change >= 50 deg) and matched to the combat stance (first frame closest to CombatIdle): TurnL/TurnR
  ~90 deg/s, TurnLFast/TurnRFast ~180 deg/s (Devastators only have fast, Hulks / Strider only slow). Clip synth
  `strip_yaw` counter-rotates the Master node so the steps play in place; the controller yaws the body at the clip's
  own rate while standing and > 35 deg off the player.
- **HD2 locomotion rules**: run only if the AI combat speed reaches 60 % of the run clip (Devastators / Hulks walk at
  2 m/s, never run), strafe only if the strafe speed > 0 (Devastators never strafe).
- **Metallic maps**: NrTool unity-model / Ds1Model take an optional `metallic` texture (BC4, as native `_m`); the HD2
  bake writes HD2's per-texel metallic (lut_6.w + detail) and no longer darkens metal in the albedo. Roster
  `metallic_map: false` restores the old albedo-only look if Nightreign's metal reads wrong.
- **Damaged meshes dropped**: material groups named damaged / destroyed (the Rocket Devastator's broken pods) were
  drawn over the intact ones.
- Footsteps still silent: walk clips carry no beats and HD2's FootstepEvent components hold surface switches only.

### Third round (same afternoon)
- **Bot drops arrive by drop**: HD2's `Actions/Spawn_Falling` / `Spawn_Landing` (found by state name for 12 units;
  Hulks have none) -> clips 3024 / 3025. The flare's controller records the drop points; a unit spawning on one
  within 6 s is set 4 m up once, falls in the falling pose until its height stops changing, then plays the landing
  crouch with a dust ring + sparks (TAE 96 on ground dummy 150), already in combat.
- **Metal hit material**: NpcParam materialSe / Sfx = the Crucible Knight's plate set (NpcParam 25000000: 140 / 114,
  weak 112 / 115, 139 / 112) instead of the donor's flesh 109 - player hits clang and spark. Roster
  `hit_material: false` keeps the donor's.
- **Death sparks / smoke**: every unit's death clip spawns a spark burst, flash and 3 s of smoke from the chest
  (x2 for large units).
- **Squad spacing**: live HD2 units share their positions; a holding unit with a squadmate inside 6 m repositions by
  strafing away from it (inside 2 m at once) - bot-drop squads no longer stack on one spot.
- **Strafe safety**: strafes / back-steps probe the navmesh 1.5 m ahead (off-mesh or > 1.2 m drop / climb: flip or
  hold).

### Fourth round (same afternoon)
- **Jet Brigade jetpack**: the leap is HD2's `Actions/Rocket_Jump` (2.75 s; the hop to a 5.8 m pelvis height is in
  the skeleton, so the bone-attached hit capsules go up with it) as clip 3026 with an 8 m forward root-motion override
  (roster `travel_override`); thrust flames + fiery trail + light from a backpack-bone dummy (152) while airborne
  (0.5 - 2.4 s). Controller: leap at 12-35 m, a 40 % roll every 8-14 s. Death: HD2's jumppack explodes
  (ExplosiveComponent: 3 s fuse, explosion 133: 2 / 3 m, 130 dmg -> 650): a still bullet where the body lies
  (dummy 151) sparks and blinks for the fuse, then the two-radius explosion.
- **Timed sounds** for native events the DLL does not see (grenade explosion after band flight + fuse, rocket
  launches / impacts, the jetpack blowing) - wired, but HD2's ExplosionInfo audio ids (2318801351, 2075843085,
  2134349368) are in none of the 447 Wwise banks (a different id space, not resolved yet) and the rpg entity's weapon
  component carries no bank event: those roles stay silent until the mapping is found.
- Build speed: `posed_joint` cached the Character and `pose_skin` the parsed bones / animations (the release search
  posed ~170 frames: ~4.5 min -> ~40 s per unit without `--extract`).
- Scout Strider's `turret` mount is a damageable part (no weapon); the only body-mounted rocket weapon in the army
  is the Rocket Devastator's.
- **Heavy Devastator shield**: the held soldier_shield's own HealthComponent (800 HP x4 = 3200, armour 4) now blocks
  hits taken from within +-70 deg of the facing (HD2 armour rule vs the player's AP 3: 25 %); the body takes nothing
  until the shield's health is gone (logged "SHIELD DESTROYED"). The shield mesh stays (no detach yet).
- Real hit zones (head / limbs by where the blow lands) would need Nightreign's ragdoll part ids (NpcParam
  partsDamageRate1-8 / weakPartsDamageRate address parts encoded in the physics bodies; our ragdoll builder writes
  none) - not done, zones stay weighted by area.
- Evidence for the bolt streak orientation: the RoR2 Golem laser (QuadLines riding native bullets) was verified in
  game as a line along the flight (ROR2_BATCH_PROGRESS.md), and the "lines fell back to up" bug was the
  InitialDirection fix hd2_fxr.mjs uses.
- **Red eyes**: every clip but the death spawns (TAE 96, following the `attach_fx_eye` bone, dummy 153) a steady red
  glow + small red light for the clip's length + 0.25 s (one FXR per distinct length, effect ids base + 100..; the
  RoR2 body-effect route - resident SpEffect midst effects never drew in Nightreign). Derived clips (fire / throw /
  flare / rockets) get it too. Roster `no_eye_glow: true` turns it off.
- Dropship: the Automaton dropship (`fac_cyborgs/vehicles/cyborg_dropship`) flies by code (its only clip is
  engine_pitch); a DLL-moved character in the air is not possible (Havok warps). Idea for later: the dropship mesh as
  an FXR model particle carried by the flare's bullet.
- 2026-11-07 ~17:05: all 14 reinstalled, regulation cycle (seed 201030), native package verified, validator (no HD2
  errors), CTest 7/7, registry 1086. Still not tested in game.

### Offline controller simulator (tests/hd2_sim.cpp, CTest `hd2_controller_sim`)
`build/RelWithDebInfo/Hd2Sim.exe bosses [hd2.<unit> ...] [--seconds N] [--verbose]` runs the real Hd2Controller on
stubbed engine calls: the body plays the requested clip (registry durations), moves by the clip's root motion
(hd2.json speeds, direction from the clip name, the leap's override) at the controller's yaw; a scripted player
circles at 15 m, closes to 3 m, backs off to 40 m, circles fast, and hits the unit every 3-6 s; killed units respawn.
It reports clip switches, the shortest stay in a looping clip, flicker (A-B-A-B with every stay < 0.25 s: fails the
test), bursts and how many on the move, turns, deaths, melee / grenades / rockets / leaps / flares, time per clip.
Bugs it found and fixed (DLL only, no reinstall needed):
- **Hulks never fired again after their first burst** - no reload clip, magazine 3 -> never refilled. Now a unit with
  no reload clip (or on the move) refills over the reload time while it keeps walking.
- **Reloads planted Devastators for ~30 % of the fight** (4 s clip each 12 rounds): reloads on the move no longer stop
  the body (HD2 reloads on an upper-body layer); the reload clip plays only when holding position.
- **Berserkers died to the first leg hit**: HD2 zone health -1 (no zone health; x4 = -4) was clamped to 1, so a leg
  hit "destroyed" a fatal zone. Now such zones never break and pass the hit to main health (6 deaths / 300 s, like
  the others, instead of 28).
- A one-frame walk-clip glitch when a strafe turned into an advance (direction hysteresis kept the strafe clip).
- Heavy Devastator shield took 25 % (AV 4 vs AP 3) - near-unbreakable in Nightreign's melee range: 65 % now
  (`shield.player_factor`).
Result (300 s per unit): no flicker; Devastators fire 68 / 68 bursts on the move, Hulks 86 / 86, Pyro 78 / 81,
Troopers ~2 / 3; Jet Brigade leaps ~8, Rocket Devastator salvos ~11 (pods run dry at 12 rockets).
- **Preferred range / strafe range from the data**: the reposition rhythm closes to HD2's preferred range (engage[2]:
  10 m for Troopers, was the band's midpoint) and strafes only inside the strafe range (10 m); Devastators (strafe
  speed 0) advance steadily while firing.
- **Mixed bot drops**: a flare now brings a weighted squad (roster `reinforcements`, repeats = weight;
  `reinforcement_count`): Troopers x3, Shotgun, Claw, Devastator, Berserker (Commissars: + Heavy Devastator, 4-6
  bots); Jet Brigade: Jet Troopers + a Devastator; Incineration Corps (Pyro): Pyros, Troopers, a Hulk Scorcher. Before,
  every flare called copies of the unit that fired it (Commissars summoning Commissars). 2026-11-07 ~17:20: 7 flare
  units reinstalled, regulation cycle, package verified, CTest 8/8.
- **Footfalls**: each walk / run clip (and its fire variants) fires Nightreign's floor-determined effect (TAE 112, the
  surface's own dust / splash, as native walkers do) at the foot plants found in HD2's animation (the frame a foot
  drops into its floor band after lifting; WalkF 1 per foot, Run 2 strides per cycle), on foot-bone dummies 160 / 161.
  Footstep *sounds* stay out: native footsteps come from each character's own sound bank (Crucible Knight 250001000
  = c2500's), which imported bodies do not have, and HD2's FootstepEvent holds surface switches only.
- **Zone hit shares from the body**: each HD2 zone's hit bodies (bone names) matched to the capsules fitted to the
  model's skin; share = half the capsule surface area, half the old regional share (pure area gave a Devastator's
  long legs half the hits, while Nightreign's blows land mostly at torso height). Trooper e.g. chest 0.36 / legs
  0.20 + 0.19 / head 0.064 (was 0.45 / 0.15 / 0.07).
- 2026-11-07 ~17:48: all 14 reinstalled (footfalls + zone shares), regulation cycle, package check, CTest.

## In-game test loop (2026-11-07 evening, owner: "the lasers ... some of the shots are sideways ... test it")
Agent test sessions (tools/lab_test.sh, muted, own PID) + `tools/hd2/hd2_rec_test.sh <id> <angle> <seconds> <tag>`:
spawns the unit off-axis, wakes it, records the window (um win record, ~29 fps at the quarter window), extracts the
frames and sheets the red-heavy ones (logs/rec/<tag>_sheet.png); prints player hits and the unit's log.
Findings and fixes:
1. **Bullets launch along the dummy's FORWARD vector** (A/B, rebuilt 2026-11-07 ~20:00): with the direction put in
   Upward the Trooper's bolts and the Rocket Devastator's rockets went straight up (blob track: x constant, y -150 px
   in 4 frames = 45 m/s climb); the Devastator, direction in Forward, shot level and hit. `launch_dummy` now puts the
   direction in Forward and a tilted-up perpendicular in Upward, for every unit (the `launch_axis` switch is gone).
   The first upward rockets were the bind-pose dummies (fixed by 7).
2. The visual donor bullet 10301000 **penetrates characters, objects and the map**: HD2 bullets now don't (grenades
   fell through the ground, so their fuse never started).
3. **Off-centre guns missed** (Heavy Devastator: 0 hits at 5 m): the controller turns so the muzzle line crosses the
   player (12 hits after); twin guns (Hulk) toe in to cross 12 m out.
4. **Eye lights bathed the bots red** (clip-long copies stacked): no light, a 0.6 s glow every 0.5 s.
5. Bolt / muzzle / impact **lights too strong** (the shooter lit red through a burst, the ground flooded at the
   player): all toned down; colours kept under clipping (the 0.55 x 10 core read yellow).
6. **Tracer trails render nothing** at 250 m/s (heavy devastator test: impacts, no streaks); QuadLine streaks render
   and are aligned once the orphan fade is gone (instant termination with the bullet).
7. Dummies did not follow their bones (`FollowAttachBone` false by default in unity-model): `dummy_follow` on.
8. **Missed bolts climbed over the player** (Jet Brigade / Devastator side views): a bolt that passed the player kept
   pitch-homing (600 deg/s) on a target now behind it and swung upward past the camera. `hormingStopRange` 2 -> 5 m
   (bolts and rockets): homing ends for good 5 m out, the rest is flown straight.
9. **Bolt look**: the 0.2 x 4.5 core tonemapped orange-yellow at the muzzle (and yellow-green behind the HUD panels);
   bolts passing the camera were hard-edged slabs (QuadLine is an untextured quad). Redder / dimmer core, four widths
   with falling alpha, every line fades to its tail (QuadLine endColor alpha, layer key `tail`).
10. **Rocket explosions flooded the field red** (a salvo = six 14 m x 8 lights): the explosion light scales with the
   blast (rocket 1.65 m: ~6 m x 2.4; grenade 6 m: 9 m x 3).
11. Jet Brigade leap chance 0.4 -> 0.6, cooldown 6-11 s (estimate; HD2's jump AI is not in the files read). In a 12 s
   test at 18 m no leap was rolled.
12. **Bolts hit the ground at the player's feet** (side views, round 3): the bullets' pitch homing aims at the
   character origin (the feet). Muzzle dummies are now pitched down to cross chest height (1.2 m) 15 m out and pitch
   homing is weak (8 deg/s, terrain only). Trooper side test: 11 hits of ~15 shots.
13. **Bolts grazing the third-person camera were screen-filling slabs**: QuadLine / BillboardEx `minDistance` /
   `minFadeDistance` (layer key `near`, bolts [0.5, 4] m) fade them out near the camera; heavy bolts x1.8 wide (was 2.4).
14. **Rocket**: its Tracer streak rendered nothing -> QuadLine exhaust; smoke darker (invisible against fog / snow).
15. **Flamers were isolated dots** (5 shots / s, per-bullet trails): the fire is now a muzzle burst per shot (layer
   `jet`: world-space fire particles out along the barrel, keyed speed 22 -> 4 m/s, growing, ramp white-yellow ->
   orange -> red -> smoke, + dark smoke), overlapping into one jet; the bullet only carries damage + a soft glow.
16. Seen right in game: Berserker (skulls, chainsaws, red eye, melee), Trooper flare -> mixed bot drop -> grenade
   throw, Jet Brigade jet hop (8 m, flame on the pack), Rocket Devastator rockets level and on target.
17. **Player blood geysers on every bolt** (owner 22:05: "looks ass"): the HD2 attacks copied the melee donor
   AtkParam 4600350 (atkMaterial 3, Strike) -> Nightreign blood sprays. Every HD2 shot / rocket / grenade / jetpack
   explosion now uses `ENERGY_HIT` (atkMaterial 6, atkAttribute 3 Standard, spAttribute 11 Fire = what most native
   Nightreign bullets use): fire sparks, no blood. Melee keeps the donor (blood fits chainsaws / punches).
18. **Flamers**: world-space particle emitters (`stream` / `jet`) never rendered as a jet (a keyed ParticleSpeed left
   them standing; with a keyed multiplier still nothing visible) - the fire is now 3 bullets per HD2 shot (15 / s, a
   third of the damage each), each carrying persistent glows whose size / colour are keyed over the particle's age
   (`grow` / `ramp`): fireballs growing 0.2 -> 1.8 m and cooling white-yellow -> orange -> red -> smoke. In game: a
   billowing fire cloud rolls from the gun to the player.
19. **Devastator hugged the player and only slapped** (HD2 data: engage 0-2 m, but the gun only started beyond melee
   range 2.4 m; melee every 1 s; advance held into the player): gunners now fire point-blank while the melee recovers,
   melee every 2.5-4.5 s, advance stops at 0.8 x melee range.
20. Eye glow 0.2 -> 0.12 m, x4 -> x2.2 (bloomed into a red blob over the face); bolt light dimmer (lit the ground red
   along every burst); bolt core x3.5 -> x2.5 (orange-yellow up close); lab: a companion still being created when its
   boss is despawned is removed (bot drops mid-flight were left AI-less and survived every despawn).
21. **Devastator never fired point-blank** even after 19: at 1 m the barrel-aim turn (0.6 m muzzle offset / 1 m) swung
   the body ~40 deg off the player and the gun's "within 20 deg" check failed. The gun now checks against the aimed
   direction (`angleGun`), the turn uses >= 3 m. Devastators have no walk-back clip in HD2's set; a punch's lunge left
   it inside the player -> roster `melee_knockback` (Devastators 2.8 m, Berserker 2.5, Hulks 3.5, dmgLevel 3): the
   punch throws the player clear, as HD2's. In game: distance cycles 1.8 m (firing in your face) -> 0.8 (punch) -> 2.4.
   (`capsule_radius` 0.75 for the Devastators did not change NPC-player collision: that is the model's physics.)
22. Regression of 19 fixed: the advance stand-off used engageMax (Troopers 20 m) and froze them at 18 m; it is melee
   distance only. In game after: Trooper flares at once, a squad drops, they advance 18 -> 13 m, strafe, burst on the
   move, throw grenades; 106 hits on the (invincible) player in 20 s from the squad.
23. Impact flashes smaller / shorter (a squad's hits stacked into a red blob on the player).
24. **Squads stun-locked the player** (every bolt a Short / Medium stagger): light bolts (< 120) are now Minimum
   Stagger (dmgLevel 8, HD2's flinch), heavy ones Short (1), poise damage halved (dmg / 12).
Confirmed working in game: native bolt hits (player took 119 per bolt), bursts on the move, Devastator / Hulk march
in and melee (HD2 engage 0-2 m), flares -> bot drops with mixed squads landing, grenades thrown (native), rocket salvos
(direction fix pending), Berserkers / Devastators dark gunmetal with red eyes once the eye lights were removed.

## Owner test 2026-11-08 (night) -> round 4
Owner: lasers can still be sideways; run animations terrible; they hover-turn without animation; grenade explosions and
pyro fire; Commissar's gun invisible; Devastators limp; shooting interrupts the walk; Hulk Bruiser spins and does not
attack; rockets fly off; Shotgun Trooper invisible but for the gun's red dot.
1. **Lasers** -> Tracer ribbons (style "trail", now the default). The Tracer had rendered nothing because its default
   orientation (LocalZ) laid the ribbon along the bullet's own axis - edge-on, zero width; orientation Travel faces the
   camera across the real flight path, so it can never read sideways. QuadLines (oriented by the effect frame) are gone
   from bolts and rockets.
2. **Shotgun Trooper invisible**: its body unit cha_conscript_tier_2 ships no LOD0 (g_body_LOD1..4) and the extractor
   dropped every "_LODn" mesh; the Commissar's handgun likewise (g_body_LOD1 only). Now a "_LODn" mesh is skipped only
   when the same mesh exists at a finer LOD. (The shotgun trooper's weapon IS conscript_smg's unit in the data.)
3. **Devastators limped**: their WalkF was HD2's limp_left_leg walk (state 3; the drafter's "limp" name filter never
   matched hashed names). Devastators now use the normal aim locomotion (state 40 / walk_fast 44), the Berserker its
   melee-stance locomotion (state 24, saws forward). hd2_autocfg now rejects clips only reachable through limp / crawl /
   flight transitions and clips outside layer 0.
4. **Runs**: six Trooper-family units ran with 0x95dcad77b76a17d2, a clip in no locomotion state (another layer). Now the
   stance's own run state (rifle 12 / pistol 39 / flamer 23; the steady 1 s variant).
5. **Shooting broke the stride**: the walk -> fire-walk switch restarted the legs mid-step. Bursts on the move now start
   on the walk clip's loop seam and end on the fire clip's seam (the controller reads the clip time); moving fire
   variants carry just one burst from their start, so the wait adds no shots.
6. **Hover turning**: turns under 35 deg pivoted at 180 deg/s with no steps, and a turn clip was cut at < 8 deg. Now turn
   clips from 20 deg, played whole at the rate that covers the angle over the clip; small corrections a slow 60 deg/s
   aim pivot.
7. **Hulk spinning**: the barrel-aim turn (1.4 m off-centre arm) swung ~44 deg at 1 m and the bearing to a player inside
   its radius flips every shove. Facing is held within 1.2 m, the aim offset uses >= 3 m (round 3), melee within 60 deg.
8. **Explosions**: every multi-particle glow with a life range used the range itself as a key time -> fireballs, embers
   and smoke never drew (only flash + sparks). Fixed; fireballs / smoke now use procedural fire / smoke puff textures
   (hd2_fire 56002 / hd2_smoke 56003) with spin. Flamer fireballs use the fire puff too.
9. **Rockets**: pods pitched to chest height at 15 m (level from 2.5 m they flew over), yaw homing 15 -> 45 deg/s;
   exhaust + a grey smoke ribbon as Tracers.
10. **Hulk did nothing up close**: it has no melee clip in the draft (HD2's are named: melee_stomp, melee_attack_left /
   _right_saw / _smash), and the gun waited at melee range for a melee that never came, so it strafed round the
   player. Melee clips added (Bruiser: stomp + left swing; Scorcher: saw + stomp); the gun fires at any range when a
   unit has no melee; no strafing inside 1.5 x melee range.
11. **Explosions only flashed**: every explosion bullet (0.12 s) had bulletSfxDeleteType 1 = Deletion, which killed its
   effect with the bullet - fireballs, embers and smoke never lived past 0.12 s. Explosion bullets now use 0 (Emitter
   Stopped): the particles play out (`SFX_PLAY_OUT`). Seen with a test build (HD2_FX_TEST=explosion makes the
   Trooper's muzzle effect the explosion).
12. **Player burned at every laser hit**: spAttribute 11 (Fire) shows Nightreign's burn glow on the body; (6, 0) brought
   the blood geysers back. Bolts now use atkMaterial 254 (no native hit effect: only our spark pop; 5 native bullet
   attacks use it), Standard, no attribute - in game: 44 hits, no blood, no burn. Flamers / explosions keep Fire.
13. Lab: `hd2 grenade|rockets|leap` forces the HD2 unit's next chance to take that action (test hook).
14. Verified in game this round: Tracer bolts lie along the flight; Devastators walk upright and fire on the move from
   the walk seam (20 -> 2 m); Shotgun Trooper body and Commissar handgun render; a rocket salvo lands beside the player
   (the rising "column" seen head-on was the ribbon in perspective). NOT verified: grenade explosion close-up (a bot
   drop's Berserkers blocked every attempt), Hulk melee in game, the pyro fire puffs, run clips in motion.

## Full Automaton roster (owner 2026-11-08: "import the rest of the automatons ... every enemy type that can spawn in
## automaton missions ... the giant walker things are considered bosses")
All 79 fac_cyborgs entities listed (HealthComponent; `logs/hd2_bots.txt`), weapons per entity compared to separate
real enemy types from skins (iron fleet / assassinate variants skipped). New units c6814-c6841:
- Batch A (characters): Hulk Bruiser (cha_lieutenant_suppressor: cannon + arm rocket pod - the old "Hulk Bruiser" c6806
  is the twin-cannon base = **Hulk Annihilator**, renamed), Hulk Obliterator (artillery: twin rocket launchers), Hulk
  Firebomber (Incineration Corps: lobbed firebombs + flamer), Jet Brigade Berserker / Devastator / Commissar / Claw
  Trooper / Hulk Bruiser / Hulk Scorcher, Incineration Corps Trooper (incendiary grenades), Conflagration Devastator
  (flame machinegun + shield), Incineration Corps Shield Devastator (scatter rifle + shield), Cyborg Elite / Rusher
  (cha_cyborg_elite: rifle / scattergun + grenades, 750 HP). Units sharing a template's state machine take its tuned
  clips (non-limp walks, runs, turns, Hulk melees).
- Batch B (vehicles): Rocket Strider (walker scout tier 2), **War Strider (boss**, cyborg_assault_walker 3500 HP, legs:
  walk / strafe / stomps, explosive cannons), **Factory Strider (boss**, cyborg_siege_engine 9000 HP - it moves on four
  tracked arms, HD2 has only an idle for it: held pose + travel; deploys Devastators / Troopers from its factory bay),
  Annihilator / Shredder / Barrager Tanks (tread loop + travel, turret mounted, held idle), Gunship (hovers 10 m up:
  `lift_m` lifts the model and its launch dummies, the capsule stays on the ground as the Minecraft flyers).
- Batch C (static): Cannon Turret, Mortar Emplacement (high-arc lob), Anti-Air Emplacement, Autocannon Turret, HMG / MG
  Emplacements, Bunker HMG Turret: `stationary` (the whole emplacement turns to aim), each entity is its own weapon.
- Not imported: the Dropship (no clips, no weapons - it only carries bot drops), fabricators / spawners (buildings).
Pipeline additions: Bruiser melee timing (strike_time_speed: the fastest limb's impact - the Hulks have no wrists),
units / weapons known only by hash ("0x..." in attachments), exploding mounted weapons on the rocket path
(`mounted_rockets`: arm pods, launchers, cannons that are ExplosiveComponent + ProjectileWeapon; lobbed with gravity),
`rocket_range` / `rocket_salvo` / `rocket_chance` per unit, `synth: hold`, `travel_override` locomotion for tanks,
controller `stationary` and `factory`, `lift_m` for flyers.
Built and installed 2026-11-08 (all 28 new units, c6814-c6841): registry 1114 definitions, regulation cycle (seed 201030)
verified, validator clean for HD2, CTest 8/8, difficulty workbook re-exported (1132 rows). War Strider / Factory Strider
are kind "boss" (boss pools). Build fixes on the way: per-model `euler_tolerance` (NrTool UnityModel: cyborg elite 0.018,
War Strider 0.0021 - slightly sheared rigs), grenades without a damage record skipped (rusher smoke), `hold` synth frame
count, AI defaults for entities without AiEnemy / sensors (turrets, Gunship), stationary units get a held Walk clip.
NOT tested in game - the owner tests ("let me do the tests").

## Owner test 2026-11-08 (full roster) -> round 5
From the owner's notes + the session log (logs/bosslab.log from 14:27):
1. **Sound**: looping Wwise fire events rendered as huge files (Hulk cannon 1172 s, Obliterator 1326 s, Factory Strider
   1832 s, Heavy Devastator 23 s ...) and were played once per shot -> "a really loud machine gun sound constantly".
   hd2_audio.trim_wav: the fire sound is cut to one shot (1.3 x the shot interval + tail, faded), every other sample to
   6 s. HD2 source gain 0.3 -> 0.6 (median -24 dB RMS vs MHW -21 at the same 0.3: "super quiet"). Footfall plants
   >= 0.3 s apart, at most two per foot per cycle ("the walking sound is just getting spammed").
2. **Melee did nothing** for every big unit: the strike sphere sat 0.85 m out (0.75 m radius) while Devastators / Hulks
   stand 0.8 x melee range off (1.9 / 2.6 m). Now ~0.6 x melee range out, radius ~0.45 x, at ~0.45 x body height.
3. Gun / rocket split: rockets = slow (<= 150 m/s) exploding rounds or launcher rounds <= 80 m/s; fast explosive rounds
   stay guns (the Cyborg Elite's rifle was filed as a rocket: it stood in its idle "firing"); throwables that fire at a
   rate (War Strider cannons) can be guns (fire from their own muzzles: "projectiles don't shoot from gun"). Missing
   explosion records (Barrager) take the Rocket Devastator's (91). Rockets leave from the launcher's own muzzle.
4. Gunless units without a melee (Obliterator, Barrager) hold at their range (they chased the player: "pushes me for no
   damage"); rocket launchers reload (`rockets.reload`, 6 s; the Rocket Devastator keeps HD2's finite 12).
5. Barrel-aim body turn capped at 15 deg + every off-centre muzzle toed in to cross 10 m out (the Bruiser faced 17-30 deg
   away, "spins around"); a standing unit breaks its burst to step-turn (> 35 deg); tanks 35 deg/s, Factory 18 deg/s.
6. Spread x0.6 ("misses a lot"), rockets x0.6 spread with homing 30 / 200 deg/s; flamers 27 m/s for 0.9 s (~12 m
   reach) and their launch point follows the hand (the Aim-pose point floated mid-body).
7. War Strider stomps = Stomp_Left_0 / Right_0 (the draft took the 90 deg side stomp); Cyborg Aim = base/idle_aim;
   the Scorchers' flamethrower arm restored (unit known only by hash); c6806 rebuilt as "Hulk Annihilator".
8. Gunship = troop carrier (controller `carrier`): flies in 10 m up, hovers, drops 4-6 bots by bot drop, flies off and
   vanishes; never fights (owner: "their whole purpose is to swoop in and drop in enemies then fly off").
9. Turrets / emplacements removed (owner: Helldivers units will come as invasions); registry folders moved to
   extracted/hd2/removed_*.
Not changed: tanks / Factory Strider have no HD2 animation beyond treads / an idle (HD2 drives them in code).
Rebuilt: all 35 units `--install` (cyborgs / War Strider / Scorchers re-extracted; per-model NrTool `euler_tolerance`
for the cyborgs 0.03 and the War Strider 0.01). The removed turrets' installed files (c6834-c6840, 65 files) moved
to `extracted/hd2/removed_mod/` (one untrimmed 40 s loop came from them). NOT tested in game (owner tests).
Still open: IC Shield Devastator close-range misses, the Hulk Bruiser "stuck walking in place", tank / Factory
Strider movement animation (HD2 has none: procedural tread / leg motion would be new work).

## Owner test 2026-11-08 (evening): "all of the tanks still have no animations" -> procedural vehicle clips
HD2 has only the tread loop (Group_State/wheels_moving) for the tanks and an idle for the Factory Strider: turret,
recoil and suspension are code. `hd2_extract.procedural` (roster clip key `proc`: yaw / pitch about the model axes
through a bone, model-space offsets, vertical vibration, keyframed) now builds them: tanks Idle = engine shake + slow
turret scan, Aim / CombatIdle = engine shake, **AimRecoil** = the fire variant's source (builder: `<Base>Recoil`
replaces the base for its fire clip): cannon kick 0.35 m + hull rock / autocannon & rocket salvo shake, Walk = treads
+ hull rumble, **TurnL / TurnR** (turn-in-place clips, +-35 deg/s) = treads with the turret leading into the turn,
Death = jolt, slump, turret drift. Factory Strider: Walk / Turn = suspension bob on the four track arms + rumble
(turn 18 deg/s), AimRecoil = cannon kicks. Turret rotation checked offline (22.0 deg about the vertical, pivot fixed).
All four rebuilt (`--extract --install`); regulation cycle done; not tested in game.

## 2026-12-17 offline check
Commissar engaged at 18 m and 0 degrees on spawn, fired a flare and called reinforcements. See NIGHTREIGN_REMAINING.md and logs/owner17.log.

## December 19, Barrager and Hulk Firebomber

In logs/heading_fights19.log the stationary player took no damage from the Barrager at 39.9 m over three launches. Five bands in the 10–120 m range meant up to 11 m of error before spread and muzzle offset. The first Firebomber hit was during melee, so the old ranged attack was unconfirmed.

- Installed c6833-20261219-022858 and c6816-20261219-022945. The lob calculation uses the horizontal distance from the actual launch socket. Each clip uses a socket pointing toward the middle of its band. The Barrager has 22 bands and the Firebomber 15. New judges start at 60 to avoid the jet pack slots. tests/test_hd2_lobs.py checks every release against the installed specs and generated animation events on level ground with no random spread.
- The tank has no chest or dummy 100. Applied lock-on 220 from the hull centre socket 110 and fixed the builder after the warning in logs/hd_build19.log. Firebomber audio generation now treats omitted melee_sound as the default bank selection. Re-exported 20 samples, including two melee events. Playback quality remains unchecked.
- Balance receipt balance-20261219-023340 retains seed 201030 and all 6,191 encounter choices. logs/hd_death19.json records the two patched death animations and 24 separate read errors on c87xx through c89xx. Backups are in backups/hd2_aim19, backups/hd2_roster and backups/death_mist_20261219_023024.
Retest in logs/aim_fights19.log, m16 with a stationary player. The Barrager fired from 40.0 m and dealt 3 plus 20 damage. The second salvo at 39.2 m missed. The third was still in flight at despawn. The Firebomber launched from 18.8 m and dealt 5 plus 39 before reaching melee range. First shots in logs/test_hd2.barrager_tank_1.png and logs/test_hd2.hulk_firebomber_1.png show the impacts.

## 2026-12-24 (Codex) Daybreak raid fidelity, staged only

The slow-projectile classifier swallowed type 51 sprays and sent six-pellet 294 through the lob path. Restored Pyro, Scorcher, Jet Scorcher, Firebomber and Shotgun primary fire. Five staged packages plus 15 weapon rows in extracted/daybreak/invasions. After any invasion_stream.py refresh rerun tools/.venv/Scripts/python.exe tools/hd2/stage_raid_weapons.py before merging. No standalone install. Controller reads source reposition and engagement bands, tracks repeated unseen hits, corrects close muzzle parallax and plants before a walking burst overruns melee. Tank rear plate uses attacker bearing approximation and 1.5x transfer. See .agent-reports/fid24/hd2.md for 35 x 300 s comparison, staged ships, checks and open work. No gameplay test.
