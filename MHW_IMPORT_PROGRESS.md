# Monster Hunter: World -> Nightreign import (started 2026-11-01)

Owner brief (2026-11-01): build an MHW -> Nightreign boss pipeline; first monster **Rathalos**; a longer list follows.
Every attack animation and the AI must be there and work as a Nightreign boss. Leave out: running away to another
area, environment stuns / traps, mounting. Everything else Rathalos does in MHW should work.

**State (2026-11-01, after the download):** archive, model and animation readers work on the real files.

- `tools/mhw/mhw_chunk.py`: 171,633 files indexed (13 `chunk/` + 8 `chunkHiPC/` archives, the High Resolution
  Texture Pack overrides textures); Rathalos `em/em002/00/` extracted (254 files) to `extracted/mhw/files/`.
- Running the downloaded GitHub parsers was refused by the permission system ("code from external"), so the
  readers are **our own** (the GPL repos are documentation only): `mhw_lmt.py` (all buffer types; every decoded
  rotation is unit length, mean 1.0000), `mhw_mod3.py` (140 bones, bone-function remap, 21 LOD0 meshes, 34k
  vertices, 52.6k triangles, row-major matrices with translation in the last row, centimetres).
- Rathalos motions: 7 banks `mot/em002_00..06` = **581 motions** (5-928 frames, 30 fps assumed until the lab
  measures it); root tracks carry the move's travel (motion 1: 16.1 units forward over 213 frames).
- `mhw_preview.py` poses + skins the mesh from a motion frame: Rathalos renders intact
  (`logs/mhw_rathalos_preview_m1.png`).
- `.mbd` per bank = blend defaults only (no names); the action -> motion link comes from the reference lab.
- `em002_00_tail.mod3` = the severed tail (part break).
- AI: `tools/mhw/mhw_thk.py` (own THK / THKLST reader + readable dump -> `extracted/mhw/thk_dump/em002/`):
  47 think tables, context list (00 Combat_Main, 01 Combat_Enter, 07 Rage_Enter, 09/10 Exhaust, 55 Global
  library, ...), **132 action ids used, 68 condition types**. The em001 (Rathian) action names fit exactly
  (BITE, NORMAL_BREATH, BACK_STEP_BREATH_TO_AIR, VERTICAL_KICK, KICK_FLY_START, DOUBLE_KICK_FLY2,
  BREATH_NAGIHARAI_FLY_LOW, GLIDE_CHARGE, BREATH_FLY_TRIPLE, ...), so Rathalos uses that table (lab confirms ids).
  Combat_Main = distance bands 400 / 700 / 1200 / 2500 (cm) x enraged / fatigued -> weighted chances into Global
  attack nodes. Plan: a THK interpreter in the DLL running these tables (conditions implemented for Nightreign:
  distance / height / angle, flying, enraged, fatigued, part broken, registers, timers, chance; mount / area /
  turf-war / map checks false), actions -> recorded motion sequences.

## Owner 2026-11-20 (overnight, "work until I tell you to stop"): every move and every state, all 19

Owner: "make sure they are as fully fleshed out as they are in monster hunter world with every move or different state
they can be in. for example, radabaan needs to roll around the arena, bazelgause needs his little bombs, and paulumu
needs to puff up. Those are just examples please do your own research for each one."

**Audit 1 - picks with nothing to play** (`mhw_think_sim.py <em> --actions 1500`, skipped picks / 1500): Fatalis 906
(L2 stance kit), Tobi-Kadachi 622 (JUMP_TO_GROUND: tree state), Xeno'jiiva 424 (LASER_JAB, BACK_STEP), Great Jagras 169
(SIMPLE_BITE + grab), Rajang 133 (STEP_FRONT / BODY_PRESS / HEAD_BUTT), Behemoth 63 (BACK_STEP), Jyuratodus 48 (swim
search / dash), Dodogama 46 (FULL_BURST_LONG), Nergigante 36 (BACK_STEP, TAIL_SLAP), Rathalos / Deviljho / Anjanath
grabs (CATCH_*, by design), Barioth 17, Teostra 18, Paolumu 3. Complete: Radobaan, Bazelgeuse, Diablos, Vaal Hazak.

**Audit 2 - states** (new `tools/mhw/mhw_states.py`: actions issued under each think condition 0x101 value): the DLL
pins 0x101 at ai.json `states` (default 0) unless a `modes` entry drives it, so every branch needing another value never
ran. 0x101's meaning is per monster (Diablos: 1500 / 3000 are not states). Found:
- **Nergigante**: 0x101 1 / 2 / 3 = spike level -> FLYING_ATTACK (the dive bomb, recorded: 7 segments) - never used.
  Now a passive mode: level 2 (black spikes) 40-60 s after the last dive, the dive resets it.
- **Vaal Hazak**: 0x101 = 1 = effluvial state -> SYOUKI_LASER, FACE_SWING, SCRATCH_BITE, TAIL_TO_SCRATCH, GLIDE_COMBAT
  (all recorded) - never used. Now every 45-75 s for 45 s. Sim after the rebuild: SYOUKI_LASER 93, SYOUKI_DRAIN_LASER 62,
  FACE_SWING 46 ... of 1500, 0 skipped.
- **Xeno'jiiva**: Global #37 issues BERSERK_START when 0x101 != 0; 4 = charged (AURA_SCRATCH / AURA_TAIL_SLAP /
  WING_ATTACK). Now: charge requested every 50-80 s, BERSERK_START -> 4, burns out after 45 s.
- Fatalis 0 = L2 kit (48 actions, mostly unrecorded), 1 = L4 kit; Tobi-Kadachi 0 = tree; Dodogama 0-2 = ore level
  (pinned 1); Great Jagras 0 = swallowed / fat (needs prey); Rajang 0 = holding a grabbed hunter (grabs out of scope).
- New DLL mode triggers (`boss_ai` MhwConfig::Mode): `set_every_s` / `set_value` (passive build-up) and `hp_below` /
  `hp_value` (once below an HP fraction); the sim models set_every_s too.

**Lab re-record** (`record_roster.py <em> --only NAMES [--places ...]`, `record_actions.py --retry`: forced again from
several hunter placements until MHW plays it): Xeno'jiiva BACK_STEP / LASER_JAB DID play this time, but their frames
report motions 0:278 / 0:283 that do not exist in em105_00.lmt (89 motions) and the animation hook never announced -
the Deviljho overlay-layer case: these two actions are not played as ordinary LMT motions. Still unresolved.
Same for several other forced actions (record_actions' "PLAYED" only sees the plugin's action event, logged even when MHW
animates nothing the hook reports): Rajang STEP_FRONT / BODY_PRESS / HEAD_BUTT frames show 0:39 / 0:171 / 0:190 / 0:246,
which do NOT exist in em023_00.lmt but ALL exist in em023_02.lmt (and some in _03 / _05 / _07): for these actions the
frame's bank bits read 0 while the motion is elsewhere - a lead for decoding them (the hook never fires for them).
Xeno'jiiva's 278 / 283 exist in no em105 bank. `tools/mhw/reflab/accept_rerecord.py` keeps a re-recorded action only
when a segment is the action itself (else the previous summary entry stays): a wrong sequence would be played as the
move.

**Results (all rebuilt + installed, think sim 1500 picks each):**
- Nergigante: spike mode + [2D] answered true (its only two uses are the dive branches) + level 3 (at High Rank
  [B8] rank != 3 sends Global #50 to the p1=3 test): FLYING_ATTACK 51 / 1477 (~1 dive a minute); TAIL_SLAP re-recorded
  and accepted (18 picks). Skipped: BACK_STEP 23 (re-record rejected: DISCOVER / punches).
- Vaal Hazak: effluvial mode: SYOUKI_LASER 93, SYOUKI_DRAIN_LASER 62, FACE_SWING 46, SCRATCH_BITE 26, TAIL_TO_SCRATCH
  16; 0 skipped.
- Xeno'jiiva: 0x101 = charge requested (every 50-80 s, cleared by BERSERK_START), 0x102 = charged (0) for 45 s or until
  SUPER_LASER spends it (first try: 0x101 = 4 while charged -> BERSERK_START 217 picks; then SUPER_LASER 458): now
  BERSERK_START 31, SUPER_LASER 31, AURA_SCRATCH 45, AURA_TAIL_SWEEP 47, AURA_TAIL_SLAP 22. Still skipped: LASER_JAB /
  BACK_STEP (phantom motions).
- Fatalis: stance mode (L2_SWITCH_L4_* -> 1, L4_SWITCH_L2_* -> 0): the L4 kit now plays (L4_ALL_ANGLE_BREATH(_L) 74,
  L4_FAR_DUST_EXPLOSION_START 33, fire bites, L4_BACK_SWING_BREATH); still 61 % skipped picks (L2 breaths / switches:
  their re-records produced no hooked motion).
- Re-records accepted: Behemoth BACK_STEP (now only RIDE_TIRED skipped, mount = out of scope), Dodogama FULL_BURST_LONG
  (0 skipped), Jyuratodus SWIM_DASH / SWIM_SEARCH / SEARCH (24 left: the search's own hook gap), Nergigante TAIL_SLAP.
  Rejected (no own hooked motion; old entry kept): Rajang STEP_FRONT / BODY_PRESS / HEAD_BUTT, Great Jagras SIMPLE_BITE,
  Barioth TURN_BACK_STEP, Teostra DUST_EXPLOSION_ACTING / QUICK_TURN_REVERSAL, Tobi-Kadachi JUMP_TO_GROUND / SIDE_TURN,
  Xeno'jiiva LASER_JAB / BACK_STEP, all six Fatalis L2 actions. Next: decode the bank of these unhooked frames (Rajang's
  ids all exist in em023_02.lmt) and take the motion from the frames instead of the hook.
- Deviljho: 0x103 p1=0 = pumped up (Global #69 FRONT_STEP_BREATH / BACK_STEP_BREATH, #134 COUNTER_ATTACK_PUMP_UP):
  unknown -> false, so its dragon breath NEVER came (sim 0 / 1476). Mode `hp_below` 0.7 -> pumped for the rest of the
  fight (rage = the 70 % second phase): breaths 17 in the sim's enraged part. (Hand entry in build_mhw_enemy MONSTERS.)
- Teostra: 0x102 is a two-parameter query (p1 = what, p2 = value); p1 = 2 is the nova charge stage (Global #134: at
  (2,2) a counter fires SUPER_NOVA after 13 thinks). New mode option `pair` (condition (p1, p2) == (value / 100,
  value % 100)); stage 1 30-45 s after the last nova, stage 2 25 s later, SUPER_NOVA resets: SUPER_NOVA 11 (airborne,
  as in MHW). Mode timeouts now run only away from the initial value (all existing modes time out to their initial).
- Tobi-Kadachi: 0x101 = 0 means two things in its tables (Combat_Main #2: the distance-band fight; Global #89 / #136 /
  #163-#166: on a tree -> JUMP_TO_GROUND / CLIMB_*). Aliasing the tree actions to ground ones made the sim halt 1343 /
  1500 - reverted. Its charge / discharge kit (recorded) stays unreachable: needs the real state model.
- Signature check (sim): Rathalos breaths / fly, Radobaan rolls, Paolumu balloon kit, Bazelgeuse scale scatters,
  Rajang KIAI_BEAM / bullets, Behemoth PINPOINT_METEOR_MULTI / SPELL_CAST, Dodogama BREATH_LONG / FULL_BURST, Anjanath
  BREATH_CHARGE, Jyuratodus mud cover / swim / BREATH_GIMMICK all present.
- Open (owner decisions / bigger work): grabs (CATCH_* / NEW_CATCH: Deviljho, Rathalos, Anjanath, Great Jagras - ask the
  owner: a damaging lunge + MHW's miss recovery in place of the hold?), Great Jagras's swallowed FAT state (kit recorded,
  but the swallow and the inflated belly mesh are not), Tobi-Kadachi's tree state, Paolumu / Radobaan / Bazelgeuse
  (11-16 / 11-08 work, untested by the owner since).
- Nothing tested in Nightreign tonight (the regulation reinstall was refused by the permission system; the launch
  preflight needs it after these builds).

## Owner 2026-11-16: Radobaan doesn't roll, Paolumu doesn't puff up, rage as a second phase (build only, no testing)

Owner: "Make sure each boss is fully fleshed out. Most importantly radabaan doesnt roller around and paulumu doesnt puff
up. Maybe this has to do with monster enragement? ... make it being enraged be like a second phase so it activates at
70% health". Neither was rage (Paolumu enraged within 10 s in the 11-15 log).

- **Radobaan**: MHW chains its rolls. Global #37-#45: START_TO_STOP, then `if [B9] and [102]` RESTART_TO_STOP, then
  `if [102]` RESTART_TO_(STAMP_)END - roll, stop, re-aim, roll again (lab: 8:84 stop then 8:32 / 8:65 roll attacks).
  0x102 / 0xB9 are engine checks we never decoded -> false -> every roll ended after its first stop (sim: RESTART_*
  never picked). New ai.json `mhw.chances` {fn: percent} (DLL MhwCondition, sim CHANCES): em114 0x102 65 %, 0xB9 50 %.
  Roll loop holds 2.2-3.2 s -> 3.0-4.0 s (TUNE em114). `[101] p1=N` in #49-#51 is a statement (roll length by distance
  band 25/45/65 m), left unused. (The 11-11-dated log that showed the stop clip alone was from 11-08 17:19, before the
  11-08 roll chains were built.)
- **Paolumu**: the balloon mode ran (11-15 log: mode 0x101 0 -> 1, BALLOON_* attacks) but the inflated mesh (mod3
  visibility group 1, a 4.7 m sphere around neck / chest on bones 301-324, no scale tracks anywhere: MHW swaps it in
  code) was dropped by `visible_groups` (smallest of each state cluster). Now `mhw_extract.STATE_MASKS` ships it with
  '#01#' materials (NpcParam modelDispMask1 = 0, hidden), and `build_mhw_enemy.state_mesh_events` adds TAE 233 "Change
  Character Draw Mask" events (`tae-draw-masks`, c4350 template - DS2's part-swap route): show at 10:63 frame 51
  (inflate effect 2077 / sounds 1411-1412) and 10:59 frame 56, show at frame 0 of every BALLOON_* clip, hide at
  10:181 frame 62 (the body press's air burst after its impact shake) and at frame 0 of every other attack; locomotion
  and TAKE_DOWN_PRESS / NEAR_PRESS / MAX_* leave it. TAKE_DOWN_PRESS_START and the topples set mode 0 (the DLL now
  applies mode changes for reactions too). Timeline type 7e9dbb98 = camera shake presets, not a state switch.
  Still missing: the MAX (over-inflated, 0x101 = 2) actions - never recorded.
- **Rage = second phase, all 19**: ai.json `rage.phase_hp` 0.7 + `rage.speffect` (DLL): no anger build-up; at 70 % HP
  the monster enrages once for the rest of the fight (Rage_Enter context = its rage roar, 0x1E true, 0x2B never "rage
  ending"), and SpEffect 99990700 + (dst - 6700) applies MHW's own enraged attack multiplier (.dtt_agr HR mult[1],
  1.05-1.1; `tools/mhw/mhw_rage.py` -> `data/poopreign/mhw_rage_amendments.json`). MHW's speed multiplier has no
  SpEffect field: not applied. The builder emits the phase for future rebuilds.
- **Audit** (think sim, 3000 picks each, after the fixes): no unrecorded picks for Radobaan, Bazelgeuse, Diablos, Vaal
  Hazak; Paolumu 0.3 % (BALLOON_APPROACH). Gaps that need the state-aware lab pass (NEXT SESSION below): Fatalis 59 %
  (L2 stance kit), Tobi-Kadachi 32 % + 776 halts (tree state; 0x101 = 1/2/3 makes it 2,210 halts), Xeno'jiiva 27 %
  (LASER_JAB, BACK_STEP), Great Jagras 11 % (SIMPLE_BITE), Rajang 8 % (STEP_FRONT / HEAD_BUTT / BODY_PRESS), Behemoth 3 %
  (BACK_STEP), Jyuratodus 3 %, Dodogama 3 % (FULL_BURST_LONG), Nergigante 2 %, grabs (CATCH_*) by design.
- Rebuilt + installed: Paolumu, Radobaan; DLL; regulation cycle (seed 201030). CTest 9/9. Not tested in game.

## NEXT SESSION (owner 2026-11-08, after the usage reset): full movesets, MHW's own action system (resume here)

Owner: "I need them to have all of their moves even the rare ones so that it is the full fight not just a summary";
"rebuild them so they have the same exact system the monsters use in mhw so that all moves are recorded properly. I
think this will be a big fix moving forward to new games as well." Also: Radobaan should roll around like Godskin
Noble (long, steering body rolls).

Today a think pick whose action the lab never captured is SKIPPED (Fatalis 55 actions, Xeno'jiiva 9, Tobi 11, ...).
The lab forces actions, so rarity is not the issue; the misses are state / placement / brief:
1. **State-aware recording** (`tools/mhw/reflab/record_actions.py`, `record_roster.py`): before forcing an action, put
   the monster in the state its think branch requires (flying via take-off, Fatalis L2 / L4 stance, Paolumu inflated,
   Jyuratodus mud, enraged), derived from the .thk path that issues it (conditions 0x70 / 0x13 / 0x101 / 0x103 /
   0x106 ... on the branch), hunter IN FRONT at the action's distance band; retry until motions play. Log the
   condition functions' live answers to resolve 0x2E / 0x45 / 0x107 / 0x30 / 0x103 / 0x106 (Tobi, Fatalis).
2. **Completeness gate** in `build_mhw_enemy.py`: every think-reachable action must have motions or the build fails
   with the list (no silent "skip"); the only allowed skips are an explicit owner-approved list.
3. **Grabs**: ask the owner (CATCH_ / GRAPPLE_ are in the skip regex; the brief only excluded mounting, area changes,
   environment traps).
4. **Radobaan roll**: record ROLLING_* with the hunter in front and long holds; the roll loop 8:64 is moved/steered by
   action code (5.5 m/s synthetic now) - match MHW's speed / turn / duration from the recording.
5. Rebuild all 19, regulation cycle, owner tests. Generalise the gate (every think/AI-reachable action has data) for
   future game imports (docs/IMPORT_ARCHITECTURE.md).
Lab = launching MHW (offline, save guard): only with the owner's go, when the PC is free (~a few hours unattended).

## Owner test 2026-11-08 (second) -> Bazelgeuse scales everywhere; Fatalis / Xeno'jiiva / Tobi-Kadachi diagnosed

- **Bazelgeuse**: "his little bombs he shakes off his body that blow up with a delay". The scales are now driven by
  MHW's own shell spawns in EVERY imported motion (`mhw_hits.BOMBS` by shell index: 4 / 40 placed scales, 19 hit
  scales shaken off when hurt / toppled / dying, 5 the tail scatter, 22 tail break, 62 predation, 41 / 16 glide
  companions): 15 clips, 49 scales (drop / fling / shed, 3 shared bullet sources, 3 s fuse, 3.2-3.5 m blast).
- **Fatalis**: the tables pick 906 of 1500 actions that were never recorded (breaths L2_BREATH_SINGLE / MULTI, the
  L4 rush switch, VERTICAL_ESCAPE...; sim) -> it loops L2_SPECIAL_WIDE_RANGE_FIRE_SHOOT. Unknown conditions 0x103 /
  0x106 (stance). Needs a lab recording pass of the 55 skipped actions + those conditions.
- **Xeno'jiiva**: 424 of 1500 picks skipped (LASER_JAB 279, BACK_STEP 145): never recorded. Same lab pass.
- **Tobi-Kadachi**: 0x101 p1=0 is "on a tree / wall" in its tables (Global #136 -> JUMP_TO_GROUND, #137 CLIMB_*). With
  the default state the AI keeps picking tree actions (skipped) and halts ("think issued nothing playable" at
  thk00#0); with false the sim halts 710 / 749. Either way the tables pick DASH ~75 %: its tree also depends on
  unresolved functions 0x2E, 0x45, 0x107, 0x30. Needs condition RE (and the lab to observe them).
- All flyers + Radobaan rebuilt with the first 2026-11-08 fixes (below); regulation cycle (seed 201030), validator
  passes, registry 1107 OK.

## Owner test 2026-11-08 -> flyers rework, Bazelgeuse bombs, Radobaan roll

Owner: "none of [the flyers] really work, for the most part they usually go up in the air for a second then teleport
down and do their flying animation on the ground and never stop. Also bazelguess doesnt do any of its cool bomber
stuff and radabaan doesnt roll around."

Root causes (from the code, the lab recordings and the owner's 2026-11-06/07 session log `logs/bosslab_183813.log`):

1. **Flight altitude came from absolute world heights.** `flight_lift` lifted a flight clip by "recorded lowest world
   height - root height", but the lab's heights are absolute: the roster quests' floors are at -20.7 m (Teostra),
   -115 m (Vaal Hazak), +44 m (Great Jagras), -2.3 m (Xeno'jiiva). Nothing was lifted for those monsters, and even on
   flat floors only the motions the lab recorded got lifted (Bazelgeuse's flight run 1:108, Rathalos's glide 1:104:
   root 0, unlifted). MHW holds a flyer at its altitude in the WORLD position: most flight clips (Teostra's hover 1:1,
   every glide) keep the root on the ground. Result: the take-off clip (root rises to ~5 m) lifted it, then the hover /
   flight clips put it back on the ground.
2. **Flight-state classification by name** (`AIR_NAMES` / `TAKES_OFF` / `LANDS` were Rathalos's names): drafted
   flyers' flight actions were missed (Teostra `RUSH_TO_LANDING`, Bazelgeuse `BOMB_GLIDE_START` ...).
3. **No way down**: think mode lands only when MHW's tables pick a landing; Fatalis re-picked `FLY_ZIGZAG_BREATH`
   every second for minutes at 48 m (log 12:34), flying on the ground.
4. **Bazelgeuse's scales**: the shell spawns are there (8:31 bomb glide: shell 40 設置ウロコ "placed scale" at frames
   5/10/25/45/50 per loop; 8:86/8:88 tail scatter: 7 spawns; 8:26 kamikaze crash: 5), but the hit planner merged each
   clip's spawn frames into ONE fireball shot (clusters, gap 20 frames) flying at the hunter.
5. **Radobaan's roll**: the lab summary kept only the roll's END clips (8:65 / 8:32 / 8:84); the curl-up frames
   (0:215-0:217, not in em114's banks) never fired the animation hook, and the roll loop 8:64 (59 frames, moved by
   MHW's action code: lab 15 m in 2.7 s) was in no chain. `ROLLING_ATTACK` played 8:65 alone (the stop).

Fixes (`tools/mhw/build_mhw_enemy.py`, `mhw_clips.py`, `mhw_hits.py`, `mhw_autocfg.py`, `src/lab/boss_ai.*`):

- **Flight altitude from the animations** (`flight_altitude`): the fly idle's own root height when it carries one
  (Rathalos / Bazelgeuse 4.0 m), else where the take-offs end / landings start (Teostra 5.2 m, Nergigante ~5.3-6 m).
- **Chain-based lift** (`flight_lift`, replaces the recorded-height version, kept as `flight_lift_recorded`): every
  chain played in flight starts at the altitude, a take-off ends there, a landing on the ground; each clip boundary has
  a target height (inside a chain: where the animations put it, never below the altitude in a whole-flight chain), and
  each clip gets a **lift ramp** (start, end) so it meets them; flight locomotion / turns hold the altitude. Lifts can
  be ramps now (`mhw_clips.lift_at`; convert, aimed muzzles and hit tracks use it). A ground chain whose first clip is
  posed high (Bazelgeuse's kamikaze 8:17 at 8.2 m) launches from its own root. Report: `flight_altitude_m`,
  `flight_lift`, `flight_lift_ground_conflicts` (a clip the plain ground fight also plays stays unlifted).
- **Flight state from MHW's own think tables** (`think_flight_sets`): the tables run 6000 picks flying and 6000 on the
  ground; actions picked only in flight start airborne, only on the ground never (names stay the fallback). A chain
  whose animation comes down to the ground lands, one that ends high takes off (root heights); `LANDING$` names land.
- **Landing fallback** (DLL, ai.json `mhw.land_action` / `max_flight_s` 45): after 45 s in the air the controller
  issues the monster's LANDING itself (log: `mhw lands after N s in the air`).
- **Bazelgeuse scale bombs** (`mhw_hits.BOMBS`): every shell spawn frame of its bomb glide / tail scatter / kamikaze
  is a scale bullet (from the chest dummy): the glide drops them (1 m/s, gravity), the scatter / crash fling 2 per
  spawn around it (5-7 m/s, random yaw up to 160-180 deg); a scale lands, lies glowing on a 2.4 s fuse (bullet
  +600, native fire effect), then blasts (3.2-3.5 m, the impact child +500 with the fire blast effect). The bomb
  glide flies at the altitude now (8:31 lifted 4.07 m).
- **Radobaan roll** (TUNE em114, new TUNE key `cfg` = top-level build config): explicit chains for the six ROLLING_*
  actions: the loop 8:64 held 2.2-3.2 s at 5.5 m/s (`travel_synth`), steering at the hunter (`track` -> track_until),
  through the hunter's capsule (`pass_through`), then the recorded ending (8:65 / 8:32 / 8:84). DLL: an MHW attack
  loop whose cut point lies past one cycle is requested again near each cycle's end (it ended after one cycle).

## Owner test 2026-11-06 (all 19 in game) -> import-wide fixes

Owner brief: "don't focus on fixing each one individually ... figure out what could be improved about the import
overall"; every monster needs its own music. Notes per monster -> the shared root cause -> status.

**Fixed in the pipeline (rebuilt + installed for all 19 at 13:40-; not re-tested in game yet):**
- **Hits on the wind-up, hits at the side, misses** (Anjanath kick / bite, Paolumu, Nergigante side hits): hit windows
  were ESTIMATED from part speed (wind-ups move fast too). MHW's own data is now read: `tools/mhw/mhw_col.py` = the
  monster's `.col` (named collision groups + capsule shapes on bones, 72-byte shapes) and the LMT timeline type
  0x38FF82EA (bit masks over the motion's group slots at frames = when each volume is live). `mhw_hits.col_plan`
  turns them into AtkParam capsules (up to 16 per set of live groups, FLVER dummies 400-899 on the bones) at MHW's
  frames. Anjanath BITE_2REN: 0.70-0.92 s (was 0.07 s), SIDE_KICK one window 1.02-1.32 s (was 3 hits). Motions without
  windows get no hit (lead-ins / turns: Anjanath's DISCOVER had a 4.6 s estimated body hit). Coverage: every roster
  monster, 44-358 attack motions each. Fallback (no .col) unchanged.
- **Roar / wind / tremor damage** (Anjanath "took damage as soon as it spawned"): the shared AtkParam writer forced
  >= 1 damage. `reaction_only` sources (roar, take-off wind, MHW 風圧 wind pressure / 地震 tremor groups) are 0 damage,
  stagger only.
- **Attacking nothing** (Barioth's endless TURN_ATTACK_WALL from 18-21 m; Rajang): condition 0x101 is each monster's
  engine MODE and the drafts assumed 0 = default. Barioth 0 = on a wall, Rajang 0 = holding a grabbed hunter -> false
  (`mhw_autocfg.TUNE`). Survey of every monster's 0x101 branches (think dumps): Fatalis
  0 L2 / 1 L4 stances, Deviljho 0 HOLD_EM (hand config: default false), Paolumu 1 inflated, Xeno'jiiva 1-4 phases.
  Plus a DLL guard: a melee chain picked twice in a row with the target beyond its reach (+4 m; reach from the MHW
  collision volumes, ai.json `mhw.reach`) runs in first (`ai: ... out of reach ... runs in first`).
- **Modes** (DLL `MhwConfig::modes`, ai.json `mhw.modes`): Paolumu's balloon (AIR_SUCTION_TRANSITION -> 0x101 = 1,
  the BALLOON_* attacks; deflates after 40 s, estimate); **Jyuratodus dives into any ground** (owner request):
  0x101 / 0x104 = 1 while swimming, STAND_TO_SWIM issued by the DLL every 25-45 s (MHW's engine does it in mud; the
  tables never call it), its own SWIM_TO_STAND / DIVE_TO_STAND exits; the recorded swim kit is no longer skipped.
- **Tobi-Kadachi "teleports up, freezes, roars"**: its draft idle was 0:1, the 3.6 m high tree-cling loop; the idle picker now needs a grounded root (only Tobi was affected). Its 0x101 = 0 is the ground fight (Combat_Main #2), so the overnight "false" is reverted. The sim still halts often (776 / 3000, JUMP_TO_GROUND skipped 836): the DLL now logs `mhw think issued nothing playable` with the node, for the next look.
- **DLL bug found on the way**: iterating `json.value(...).items()` of a temporary read freed memory (every MHW monster failed to load with the new `reach` / `on_action` blocks); named copies now.
- **Deviljho invisible body**: its fixed mesh set left out visibility group 10 (its whole body, 17.8k vertices).
- **Anjanath eyes closed**: groups 90-99 are eye variants (90 open, 95 closed lids); only the lowest is drawn now.
- **Hair / fur broken** (Behemoth, also Rajang, Tobi-Kadachi) and **Xeno'jiiva's white wings**: alpha-tested MHW
  textures (70-93 % transparent texels: fur, the white vessel overlay `kekkan`) were drawn opaque. They now use
  BC7 sRGB with alpha + the alpha-tested material, two-sided (as Valheim / Minecraft hair). Wound textures under a
  plain material name (Behemoth Mt__5 = damage_BM) are not drawn.
- **Music** (`tools/mhw/mhw_music.py`, `build_music.py` source "mhw"): MHW's music hierarchy (bgm_ingame_cmn.nbnk,
  wwiser TXTP) + streams from the AKPK .npck packages; states named by the .wwst files (FNV-1). Own battle themes
  decoded: Rajang, Teostra, Deviljho, Nergigante, Xeno'jiiva, Vaal Hazak, Bazelgeuse, Behemoth.
  **Still missing:** the area large-monster themes (bgm_st_boss: the index -> area order did not hold, Dodogama's
  index shares Paolumu's stream and decodes silent; Ancient Forest's value has no TXTP, maybe among the 238
  trimmed long names) for Rathalos, Great Jagras, Anjanath, Tobi-Kadachi, Jyuratodus, Diablos, Paolumu, Radobaan,
  Dodogama; Barioth (Hoarfrost), Fatalis (event music, bgm_event_slugger) and Leshen not located yet.

**Second round (same day, owner "do all of the not done stuff"; rebuilt + installed all 19, regulation cycle, validator,
CTest 7/7; not tested in game):**
- **Breaths / beams fire** (`mhw_col.shell_spawns` / `shell_info`): timeline type 0x7E9DBB98 = SHELL spawns (slots =
  shell folder indices; Xeno'jiiva BREATH_3WAY fires shell 3 at 78 / 122 / 174, LASER_STRAIGHT shells 4 / 8 / 12 at 147
  with its ビームマズル beam-muzzle group). The .shlp is encrypted; each shell's collision/object.col names the volume
  (ビーム = beam). Shell motions without recorded frames fire at those frames; beams stream a shot every 8 frames over
  the beam's live window (45 % damage each). Elements per monster (`mhw_hits.ELEMENT`); Vaal Hazak's shots build
  scarlet rot (`STATUS`, diseaseAttackPower 60, owner's choice). Shell shots get no distance-aimed copy clips (slots).
- **Leaps land on the target** (DLL `mhw.lunges`: clip -> first hit time, root travel to it, reach; the travel before
  the hit is shortened up to 85 % / stretched up to +60 % + 2 m by SetPosition along the heading, log `clip N lunge`).
- **Flight**: air actions by name now match GLIDE anywhere (Bazelgeuse's BOMB_GLIDE_START ended "on the ground"
  mid-air: the teleport down); flight walk / run come from the flight bank's own loops (the lab played GLIDE_COMBAT on
  the ground = the ground run); Rathalos's flight run = 1:104 (wings-spread glide; was 0:33, a ground run).
- **Music: 17 / 19** (area themes: bgm_st_boss index 2-6 = st101-st105 Ancient Forest, Wildspire, Coral, Rotten Vale,
  Elder's Recess - an inference from MHW's stage order; candidates now matched by the TXTP gamesync header, the longest
  audible one with streams of its own, pinned in the catalog `txtp`). Missing: Fatalis, Barioth (Iceborne event / area
  music: no state names found).
- **Leshen**: lab plugin `target <type> <variant>` (deployed to the lab), `record_roster.VARIANTS` tries variant 1 then
  0 in quest 50910. Needs the lab run (owner's go).
- Tobi-Kadachi: aliasing JUMP_TO_GROUND made the tables halt 2843 / 3000 (they expect the tree state): stays skipped.
- Rajang "teleports up with a fire breath" = JUMP_KIAI_BULLET, a real move (jump + ki blast); the fire look is the
  placeholder c4660 effect.

**Third round (evening, owner away; lab run authorised):** retry pass re-recorded the empty actions of all 17
(Fatalis 50 / 59 actions now have motions, was mostly empty; still missing: FLY_TURN, L2_NEAR_SIDE_SCRATCH and 7
breaths); all 17 rebuilt from the new recordings (offline sim: 0 halts except Tobi-Kadachi), regulation cycle (seed
201030), validator passes, registry 1055 definitions OK, CTest 7/7. **Leshen: blocked** - quest 50910's Leshen does not
animate in either variant, even with a 45 s hunter-in-front wake (`record_actions --wake`, probe 615 frames, 1 distinct
pose); it is a static set piece there. Needs another quest / event quest holding a live Leshen.
Superseded below: leaps (done, `mhw.lunges`), breaths as shells (done, `shell_spawns`).

**Open (root causes found, not done):**
- **Effects**: fire / breath visuals are Nightreign's c4660 fireball (owner: port MHW's own, reuse nothing). Needs an
  MHW `.efx` reader -> FXR (timeline type 0x37CEAB8E fires the effect ids per frame, as sounds); big job.
- **Breaths that do nothing** (Xeno'jiiva, Vaal Hazak, Fatalis, Teostra's fire, Rajang's beam): MHW shoots them as
  SHELLS (`shell/*.shlp` + `shell/collision`), not collision groups; only the jaw-opening estimate exists. Next:
  read .shlp (speed, shape, collision, status: Vaal's effluvium -> scarlet rot / poison by damage, owner choice).
- **Mesh states at run time**: Paolumu's ball, Anjanath's nose / sails, Great Jagras's belly, Nergigante's spikes
  are mesh groups MHW swaps in code; the import shows one fixed set. Needs a run-time mask (NpcParam modelDispMask or
  a DLL mesh toggle) - RE needed. Great Jagras's "floating spikes": not identified yet (group 1 = thin belly kept).
- **Leaps / slams land past the target** (Radobaan chin slam, Rathalos kicks stop short): MHW's action code scales a
  leap's travel to the target; our clips keep the lab's recorded travel (hunter 12 m to the side). Needs travel
  scaling in the DLL.
- **Flight**: Bazelgeuse drops to the ground, Rathalos runs in the air, Rajang / Tobi-Kadachi "teleport" up and
  freeze (Tobi 10001 = 0:1): air/ground table switches and flight altitude; not diagnosed yet.
- **Fatalis** loops 7:371 (L2 stance) and only roars / steps: its stance mode (0x101 L2 / L4) and its breaths
  (never recorded) - needs the retry lab pass and the shell work.
- **Leshen**: lab plugin `target <type> <variant>` (quest 50910 holds two Leshens).
- **Vaal Hazak summons**: MHW's Vaal Hazak does not summon monsters (its effluvium is the mechanic).

## Overnight lab batch (2026-11-06 01:30-, owner asleep)

Owner said "go" at 01:30: record the 17 monsters overnight with the lab, then build / test. Findings and fixes:

- **Leviathon ActionDumps file numbers are NOT the MonsterType** for most monsters (the 2026-11-05 assumption): the
  lab's `dumpactions` (the game's own class names) matches Great Jagras = em007, Jyuratodus (type 29) = **em019**,
  Deviljho = em020, and **no dump fits Anjanath** (em068 Fulgur is shifted: id 18 = Bite there TAIL_WIND; 198 / 214
  names differ). The first batch therefore chose the actions to record (and the attacks for the hit pass) from wrong
  names. Fix: `tools/mhw/mhw_labnames.py` writes `ActionDumps/<em>_lab.txt` from the dump (UPPER_SNAKE class names,
  Leviathon spelling kept where equal); `mhw_roster.action_table()` prefers it (Rathalos / Deviljho keep theirs);
  `record_roster.py` re-plans right after `dumpactions`, before recording.
- **Frozen quests:** quest 241 (Arena challenge, preset gear) held Great Jagras at frame 0-1 for the whole session.
  `record_actions.py` now probes 5 s first (distinct motion frames < 10 -> exit 3 "FROZEN"); `record_roster.py`
  tries up to 4 quests per monster (Special Arena 201 > event Arena 202 id >= 60000 > field 101-109 > other solo >
  fewest monsters), logs frozen ones in `roster_log.json` and writes no summary for a failed run.
- Batch 1 was stopped at 02:40 (Radobaan, mid-run; lab closed with `mhwlab.py stop`, save restored). Its recordings
  are set aside (`*_actions_wrongnames.json`, `em101_actions_frozen_q241.json`, `MHWRefLab/records/<em>_old_20261106`).
  Batch 2 started 02:43 with all 17.
- **Drafted build configs:** `tools/mhw/mhw_autocfg.py` drafts a MONSTERS entry from the recording (locomotion from the
  motions each action really played, turns from the LMT root yaw, engine follow-ups, think classes by name, flight
  table when a flying idle was recorded, the Master Rank branch of Combat_Main left out, HP / damage on the Rathalos /
  Deviljho curve); `build_mhw_enemy.build()` uses it for any roster monster without a hand entry; boss.json notes say
  DRAFTED. `TUNE` holds hand corrections. Gate: `mhw_think_sim.py <em>` (the picks must be real attacks / moves).
- **Fixed condition answers** (ai.json `mhw.conditions`, DLL `MhwConfig::fixedConditions`, sim, builder): for checks
  the world cannot answer. Jyuratodus 0x104 / 0x101 = "out of the mud" -> true (else it only swims / SWIM_TO_STAND).
  DLL rebuilt 02:25.
- **0x101 (p1 = a state value)** is each monster's engine-side state; 0 = its default in the tables read so far
  (Jyuratodus out of the mud, Dodogama jaw empty, Xeno'jiiva not charged, Tobi-Kadachi the combat tree). Drafts set
  ai.json `mhw.states {"257": 0}` (DLL `MhwConfig::fixedStates`: condition = p1 == value). Exceptions in
  `mhw_autocfg.TUNE`: Great Jagras 0 = inflated FAT_* state -> false; Dodogama 1 (ore loaded). Xeno'jiiva never
  enters its charged mode yet (needs a time / damage driven state).
- `mhw_think_sim.py` now reads the installed ai.json: fixed conditions / states, and skipped picks are thought past as
  in the DLL. Helper `extracted/mhw/build_and_check.sh <em>` = build --install + summary + sim.

### Status 05:55 (batch 2 at Bazelgeuse; all builds DRAFTED, installed, sim-checked, not in game)

| Monster | dst | Chains / clips | Sim (skip-aware) | Open |
|---|---|---|---|---|
| Great Jagras | c6702 | 45 / 63 | runs, bites, scratches, tail swipes | SIMPLE_BITE never played in the lab |
| Jyuratodus | c6703 | 11 / 24 | land kit: mud spit, slides, bite, tail | mud mode skipped (no mud); THREAT_SHORT ~25 % |
| Anjanath | c6704 | 36 / 49 | bites, charges, nose fire | own lab name table (no Leviathon dump fits) |
| Radobaan | c6705 | 32 / 37 | rolls, tail spin, jaw slams, gas | - |
| Dodogama | c6706 | 25 / 37 | blast breaths, ore eating | state 1 by hand |
| Nergigante | c6707 | 31 / 50 | jump punches, steps, jabs; dive bomb kept | HEAD_ATTACK empty recording |
| Teostra | c6708 | 41 / 78 | flight table; bites, breaths, Supernova | flight loco mostly the hover idle |
| Xeno'jiiva | c6709 | 40 / 65 | beams, rushes, aura swipes | LASER_JAB empty; no charged mode |
| Behemoth | c6710 | 25 / 41 | meteors, Maelstrom, punches, spins | walk / run from LMT loops (lab saw no walking) |
| Tobi-Kadachi | c6711 | 38 / 58 | side rush bites, glide attacks (close range) | wall actions skipped |
| Diablos | c6712 | 29 / 44 | charges, tail swings, burrow attacks | burrowing into flat ground untested |
| Paolumu | c6713 | 66 / 94 | flight table; balloon tail slaps, air blasts | fly idle 1:1 by hand; flight loco = hover |

| Bazelgeuse | c6714 | 31 / 54 | flight table; scale scatter, tackles, glides | fly idle 1:1 from the bank-1 layout |
| Vaal Hazak | c6715 | 27 / 57 | drain laser, bites, rushes, tackles | - |
| Leshen | c6716 | - | NOT RECORDED: frozen in 50910 (its only quest) | the quest holds 2 Leshens (23 var 0 + var 1); the lab tracks the first of a type -> plugin `target <type> <variant>` needed |

| Fatalis | c6717 | 28 / 41 | L2 / L4 stances; wide fire breath, tail, body press | ~40 breaths never played in the lab (hunter 12 m to the side): retry pass |
| Rajang | c6718 | 44 / 67 | beams, kicks, rushes, steps | punches empty (STEP_FRONT / HEAD_BUTT ...) |
| Barioth | c6719 | 44 / 64 | wall moves aliased (TRIANGLE_FLY -> RUSH_FLY, TURN_ATTACK_WALL -> JUMP_TURN_ATTACK) | repetitive in game; flight state |

**In game 2026-11-06 07:38-08:10 (agent test, muted, `tools/lab_test.sh`, 25-30 s each, closed after):** all 17 spawned with
health bars and their think tables running, no errors. Fixed from the test: Barioth (611 skips in 25 s -> aliases),
Anjanath (Combat_Enter #24 repeated FOX_WALK: moves stopped at exactly the target distance and the 3D check failed;
DLL: approach moves stop 50 cm inside), Tobi-Kadachi (0x101 = on a wall -> false). **Still open: Tobi-Kadachi stops
after its first WALK(2,1;2000,500)** (3 approach clips, then nothing logged; not diagnosed). Models were not judged
(25 s shots, monsters often off-screen). After the fixes: DLL rebuilt, CTest 7 / 7, regulation cycle (16446 roster
rows; seed 201030: 6191 encounters, **6581 native members: the new MHW monsters joined the universal pool**),
validator passes. Next: `record_roster.py --retry 700` (empty recordings, hunter in front), Leshen (plugin target
by variant), Tobi-Kadachi's walk, Xeno'jiiva's charged mode.

Empty recordings (the forced action played nothing, e.g. LASER_JAB, HEAD_ATTACK, SIMPLE_BITE): a retry pass with the
hunter in front (`record_hits`-style placement) is the next lab step. The regulation cycle (NpcParam rows for the new
c67xx) has NOT run yet: until it does, the new monsters cannot spawn.

## Roster import: 20 monsters (2026-11-05)

Owner list 2026-11-05: Rathalos, Great Jagras, Jyuratodus, Anjanath, Radobaan, Dodogama, Nergigante, Teostra,
Xeno'jiiva, Behemoth, Tobi-Kadachi, Diablos, Paolumu, Bazelgeuse, Vaal Hazak, Deviljho, Leshen, Fatalis, Rajang,
Barioth ("rathalos alr finished and deviljho is started but you gotta finish it"). Owner: **no testing** for now (no
Nightreign launches, and the MHW reference lab launches MHW, so no lab either); the owner tests later.

**Deviljho: finished (think mode, installed, not tested in game).** Its own `.thk` tables drive it like Rathalos v8
(Discover roar BIND_VOICE -> Combat_Enter -> Combat_Main). Fixed on the way: Leviathon's ActionDumps file number is the
MonsterType (Deviljho = em020.txt, a full table; the old "Leviathon only has group 1" note read em043.txt, another
monster); the chomp strings NEW_DEMPSEY_BITE_3 / _5 and LARGE_BITE / DASH_BITE are stitched from the follow-up
recordings (v1 played only the first bite of each string: 0.13 s); round / turn bites keep their second bite; real
jump slams (JUMP_ATTACK_2 / _HIGH) no longer fall under the wall-jump skip. Rage 500 / 135 s and stamina 500 / tired
40 s from em043's own tables, parts from poedb (head 350, tail 180 / sever 540, legs 200, body 400 at base HP 4400),
poise 100, a poise break plays DAMAGE_DOWN. No head / tail break clip was recorded: breaks play the flinch. 62 clips /
62 request slots. Offline controller sim (300 s): opening roar, turns, runs, tail swipes, rock throws, chomp strings,
jump slams, rage, head break, poise break -> topple. Regulation rebuilt, native package reinstalled (seed 201030, same
forced fights, 6191 encounters / 6489 members, validator passes), DLL rebuilt, CTest 7 / 7.

**The other 17: everything that needs neither game is done; each still needs one lab recording.** MHW's action ->
motion link is code in the exe, and its `.text` is encrypted on disk (entropy 8.0 throughout, SteamStub `.bind`
section), so it can only be read from a running game: the reference lab. Done offline (`tools/mhw/mhw_prepare.py`):
archive files, models / textures, think tables with each monster's own action names, motion banks, sound sets, lab
quests, rage / stamina tables (`mhw_dtt.py`), part tables (`mhw_poedb.py`), difficulty profiles (`mhw_roster.py`).
**Next step (owner's go needed): `tools/.venv/Scripts/python.exe tools/mhw/reflab/record_roster.py`**, unattended,
about 5.3 h for all 17 (`--plan` prints the list; it drives the MHW window with key presses, so start it when the PC is
free, Nightreign closed). Then per monster: draft the `MONSTERS` entry (as Deviljho's, from the recording), build,
install, regulation cycle.

| # | Monster | em | dst | MHW HP | think actions | to record | lab quest | take-off actions | rage; tired | parts | difficulty |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | Rathalos | em002 | c6700 | 3250 | 120 | done (v8) | - | yes | 650 / 100 s; 750-850 / 50 s | head, tail, wing_l, wing_r, legs, body | 5.5 |
| 2 | Great Jagras | em101 | c6702 | 2200 | 104 | 91 (28 attacks) | 241 | no | 440 / 60 s; 300-450 / 40 s | head, tail, legs, body | 1.5 |
| 3 | Jyuratodus | em108 | c6703 | 2800 | 62 | 55 (11 attacks) | 302 | no | 450 / 60 s; 600-600 / 60 s | head, legs, body | 3.0 |
| 4 | Anjanath | em100 | c6704 | 2990 | 78 | 53 (14 attacks) | 431 | no | 370 / 130 s; 500-500 / 50 s | head, legs, body | 4.5 |
| 5 | Radobaan | em114 | c6705 | 3000 | 69 | 58 (23 attacks) | 434 | no | 370 / 100 s; 500-500 / 60 s | head, legs, body | 4.0 |
| 6 | Dodogama | em116 | c6706 | 3000 | 52 | 49 (14 attacks) | 3033 | no | 550 / 90 s; 600-600 / 60 s | head, tail, legs, body | 5.0 |
| 7 | Nergigante | em103 | c6707 | 3520 | 65 | 62 (14 attacks) | 63034 | yes | 400 / 100 s; 1000-1000 / 30 s | head, tail, wing_l, wing_r, legs, body | 7.5 |
| 8 | Teostra | em027 | c6708 | 4300 | 91 | 87 (16 attacks) | 802 | yes | 860 / 120 s; never tires | head, wing_l, wing_r, legs, body | 7.5 |
| 9 | Xeno'jiiva | em105 | c6709 | 7500 | 51 | 66 (17 attacks) | 804 | yes | 500 / 100 s; never tires | head, tail, wing_l, wing_r, legs, body | 8.0 |
| 10 | Behemoth | em121 | c6710 | 35000 | 40 | 41 (13 attacks) | 50905 | no | 2000 / 120 s; 500-500 / 40 s | head, tail, legs, body | 8.5 |
| 11 | Tobi-Kadachi | em109 | c6711 | 2900 | 80 | 71 (29 attacks) | 333 | no | 550 / 80 s; 500-500 / 60 s | head, legs, body | 3.0 |
| 12 | Diablos | em007 | c6712 | 3250 | 81 | 63 (15 attacks) | 534 | no | 500 / 90 s; 800-800 / 45 s | head, legs, body | 5.5 |
| 13 | Paolumu | em110 | c6713 | 2950 | 129 | 115 (29 attacks) | 433 | yes | 450 / 150 s; 500-500 / 30 s | head, wing_l, wing_r, legs, body | 3.5 |
| 14 | Bazelgeuse | em118 | c6714 | 4550 | 108 | 91 (17 attacks) | 63130 | yes | 400 / 120 s; 800-800 / 40 s | head, wing_l, wing_r, legs, body | 7.0 |
| 15 | Vaal Hazak | em115 | c6715 | 4700 | 55 | 51 (12 attacks) | 803 | yes | 600 / 60 s; never tires | head, tail, wing_l, wing_r, legs, body | 7.0 |
| 16 | Deviljho | em043 | c6701 | 4400 | 147 | done (think mode) | - | no | 500 / 135 s; 500-500 / 40 s | head, tail, legs, body | 7.0 |
| 17 | Leshen | em127 | c6716 | 9000 | 50 | 46 (10 attacks) | 50910 | no | no anger; never tires | head, legs, body | 7.0 |
| 18 | Fatalis | em013 | c6717 | 5500 | 102 | 102 (67 attacks) | 51612 | no | 500 / 180 s; never tires | head, tail, legs, body | 10.0 |
| 19 | Rajang | em023 | c6718 | 2700 | 144 | 99 (40 attacks) | 51601 | no | 350 / 80 s; 800-800 / 40 s | head, tail, legs, body | 9.6 |
| 20 | Barioth | em042 | c6719 | 3000 | 96 | 91 (21 attacks) | 1336 | yes | 300 / 90 s; 500-500 / 60 s | head, tail, wing_l, wing_r, legs, body | 8.5 |

"think actions" = actions reachable from the configured contexts (all ranks); "to record" = those not dropped by the
owner's brief plus locomotion, turns, reactions and death. Part names are derived from poedb's part order and kinsect
colours where poedb leaves them unnamed (estimate).

New / changed tools (all offline):
- `mhw_roster.py`: ids (em, MonsterType = Leviathon dump number, dst c6702-c6719), the shared skip list, spawn
  difficulty profiles (quest tier from poedb on the Rathalos / Deviljho scale). Anjanath (type 0) has no Leviathon
  dump: its subspecies Fulgur Anjanath's table (em068) is used; the lab's `dumpactions` in the batch checks it.
- `mhw_prepare.py`: the offline batch above; reports in `extracted/mhw/prep/<em>.json`, model previews in
  `extracted/mhw/prep/previews/`.
- `mhw_extract.py`: materials from the `.mrl3` bindings (first bound texture = albedo, second = normal; Dodogama's
  `_BM` and Xeno'jiiva's numbered sets broke the name guess), texture format 31 = BC7, visibility: 0 / 90-199 always,
  groups 1-89 are state meshes (Paolumu's balloon, Great Jagras's belly, Anjanath's nose): the smallest of each
  overlapping cluster is kept (calm state, estimate); groups with a wound material are broken parts. Rathalos and
  Deviljho keep their tested selection.
- `mhw_dtt.py`: `.dtt_agr` (anger: record 0 = LR / HR, matches poedb on all 18 pages) and `.dtt_sta` (stamina per
  rank; 0x20-byte records when kind = 2; kind 0 = never tires: Teostra, Xeno'jiiva, Vaal Hazak, Fatalis, Leshen).
- `mhw_poedb.py`: cached poedb pages (`extracted/mhw/poedb/`), base HP and part rows -> think-mode parts.
- `reflab/record_roster.py`: the unattended batch recorder; `summarize.py --hooked-only` (Deviljho lesson).
- Builder: ground-only monsters in think mode (no `air_table`), `waits` (IDLE / WAIT: stand one idle loop, boss_ai
  kind "wait"), rage / stamina / parts filled from the monster's tables, recordings renamed to the Leviathon names.
- DLL (`boss_ai.cpp`): optional flight table, optional rage / stamina (`rages` / `tires`), action kind "wait".

## Rathalos v8: MHW's own AI running in Nightreign (think mode, 2026-11-05)

Owner brief 2026-11-05: deep MHW vs Nightreign comparison; put the MHW monster AI system into Nightreign (only the
health bar and lock-on are Nightreign's); MHW's knock-down / tiredness replaces Nightreign poise. Design and the
engine comparison: `docs/MHW_MONSTER_AI.md`.
- **Think tables interpreted**: Rathalos's own `.thk` files (High Rank path) pick every action, in the DLL
  (`src/lab/mhw_think.cpp`, parity with the Python reference `tools/mhw/mhw_think.py`: CTest `mhw_think_parity`).
  Contexts as MHW: Discover roar -> Combat_Enter -> Combat_Main loop; Rage_Enter / Exhaust_Enter / Exhaust_End.
  MHW's registers time take-off and landing (the v6/v7 25-45 s flight timer, distance bands and cooldowns are gone).
- **Moves are MHW moves**: walk / run / glide until the action's own parameters (approach to N cm, time limit, back off).
- **Monster systems** (`BossController::MhwDamage`): part flinch (poedb values) -> DAMAGE_SMALL / DAMAGE_AIR; part
  breaks (estimated) -> PARTS_BREAK_ACTION / DAMAGE_TAIL_BREAK, wing breaks feed the tables' WING_BREAK_ACTION
  branches; rage from `em002.dtt_agr`; stamina / tired from `em002.dtt_sta`; **Nightreign poise break -> MHW topple**
  (graph damage roles play 3:14, the controller runs DAMAGE_DOWN with its loops, ~11 s; from the air
  DAMAGE_DROP_TO_GROUND). NpcParam poise 999 -> 100.
- 46 recorded actions as chains in both locomotion tables; new clips: tired idle / tired dash bite, roars (THREAT_SHORT,
  THREAT_FLY, INTIMIDATION, INTIMIDATION_FLY), SCRATCH_FLY, short-range kicks, wing breaks, refresh, topple / air drop /
  tail break. Slots 110 / 110: fireball range copies only for airborne shots (3 bands), one 0-degree variant per family.
  Dropped by the tables themselves: the old forced charge (Rathalos never calls DASH in any context).
- Checks: offline sim (`BossControllerTests --mhw-sim bosses mhw.rathalos 300`), two agent runs in game (opening roar,
  ground loop, MHW take-off / flight loop / landing, flinches, head break; 40 hunter hits). Regulation rebuilt; native
  package reinstalled (seed 201030, same forced fights, validator passes). **Owner said 2026-11-05: no more agent
  testing for now; the owner tests.**
- Open for the owner test: native poise break -> topple (automated swings did not break poise), feel of the
  arrival estimate for glides / runs (6 m / 10 m), rage speed x1.1 not applied, break thresholds estimated.

## Rathalos v7: MHW movement, reach, charge, fireballs, flight (2026-11-02 11:40)

Owner test 09:00: "Rathalos still not great; Deviljho completely broken - pause on that. Charge should run through you
and knock you over; bites miss; fireball goes over your head; he doesn't fly around, just up and down. 99 % like MHW
so it's a standard for the other imports." Then: "make it so you can target the head like how dragons are".
Deviljho is paused. Findings and fixes (all generic in the MHW pipeline):
- **MHW moves monsters by action code, not only by animation**: BITE wind-up 0:90 carries 8.1 m of root travel but
  moves ~1 m (we lunged 8 m past the target: bites missed); charge start 4:55 3.5 m -> 0; combat run 0:23 14 -> 7 m/s.
  `mhw_turns.recorded_travel` (lab frames, body frame) + `travel_override`: where no lab play matches the LMT travel
  over the same frames, the clip's root motion is the recorded travel (>= 2 plays).
- **Attack reach from geometry** (`build_mhw_enemy.chain_reach`): the hitting parts' radial distance at MHW's recorded
  contact frames of the chain's main strike, plus the travel before it; median contact +/- radius. BITE 4.5-6.8 m
  (engine calibration: the strike connected at 4 m, not 6-10), dash bite 12.5-14.9, tail spins 3-6, kicks 1.4-3.7.
  New lab commands: `placeplayer <m> [deg]` (player in front of the boss), `attack <clip>` (AI plays that attack).
- **Charge**: TAE jump table 50 (Disable Character Capsule Collision) over 4:55-4:57, AtkParam dmgLevel 4 (big
  launch back = knockdown), the run loop ends 6 m past the target (`pass_by_m`), aim stops chasing a target behind.
  Hit reactions per kind (`mhw_hits.DMG_LEVEL`): body / landing / fireball 4, tail 7, bite / kick 3, roar 3, wind 1.
- **Fireballs** (the hard one): Nightreign launches a DLL NPC's bullet LEVEL whatever the muzzle's pitch, and homing
  never engages (`isOwnerOverrideInitAngle` did not change it). Ground shots (muzzle 1.3 m up) hit at any distance;
  airborne ones (5-6 m up) passed over the hunter. Also a shot spawned inside the tucked-in head / wings burst on
  the spot. Fix: muzzle moved forward at mouth height (`MUZZLE_AHEAD` 9 m, <= 60 % of the aim distance); each
  fireball clip has copies aimed at 6 / 10 / 15 / 22 m (`range_variants`, picked by the target's distance), and
  shots from above get their own Bullet row with launch speed + gravity solved for the drop and distance
  (`BALLISTIC`; bullet gravity is m/s^2). Engine test from the hover: 19 / 22 hits at the design distances.
  Back-step flying breath 2:100 release estimated from the jaw (frame 72). Graph slots: 107 of 110 used.
- **Flight**: glides / back-steps between air attacks (repositions keyed by chain root), landing weight 1 and a
  timed exit: after 25-45 s on the flight table the next action is LANDING (`exit` in ai_air.json).
- **Lock-on**: dummies 22X are the switchable lock targets (NpcParam lockGazePoint docs; Bayle has 220 / 241 on
  the head): Rathalos 220 chest, 221 head, 222 tail. Not verified in game (the agent's Q press did not lock).
- Remaining for "99 %": the THK think tables (action choice, distances, chance tables) still are not interpreted;
  the controller is the generic import table with reach-derived ranges. Next step.

## Deviljho v1 (`mhw.deviljho`, c6701, 2026-11-02 03:50, PAUSED by the owner 09:00: "completely broken")

Owner request 02:40 (before bed): import Deviljho after Rathalos. Installed and agent-tested (200 s AI fight: 50
attacks, 23 different attack clips, 23 player hits, turns land at 0 deg facing error); awaiting the owner's test.
- Lab: quest 63108 (Arena, solo Deviljho; `tools/mhw/reflab/find_quests.py 20 --solo`; MonsterType 20, Diablos is 12).
  Leviathon only lists em043's group-1 actions: the recorder's new `dumpactions` command logged all 329 action class
  names (`nActEm043::...`) -> `Leviathon/common/ActionDumps/em043_lab.txt`. Sessions in `MHWRefLab/records/em043/`.
- **Recorded bank 0 ids that never fired the animation hook are not motions** (e.g. "0:197" for 35 frames before the
  hooked 8:361; no em043 bank holds a matching motion at that index, the loaded list is em043_00/02-08/15). They look
  like an overlay layer during transitions. `em043_actions.json` keeps only hooked motions (raw copy:
  `em043_actions_raw.json`). All 76 hooked motions match the files exactly. Generic lesson for the next monsters.
- Config: idle 0:4, walk 0:10, run 0:36, turns 0:13-0:16 played in place (their 9-13 m walking travel carried him past
  a close target and he alternated turns forever), death 3:50, hurt 3:1. 27 attack chains; `full_last_segment` (the
  recorder moved on after short samples, so a chain's last motion plays to its end). BIND_VOICE = roar stagger.
- Breath: no recorded hit; four estimated shots across the jaw-open window (8:243 frames 64-130, 8:241 56-122) with
  the Rathalos fireball visuals. **Known gap**: Deviljho's breath is a red-black dragon beam (needs its own effect);
  SHOT_ROCK also uses the fireball visual.
- Difficulty 7.0 (High Rank 6-7 star optional quests, HR 13 Special Assignment "The Food Chain Dominator"; sources in
  boss.json). Universal pools: boss / field boss / POI / Night 1 / Night 2, no exclusions. Sounds: 470 events from em043.

## v6: flight state + no idle between actions (2026-11-02 03:00)

Owner test 02:00: "you can still tell when animations begin and end since it goes back into its default pose between
each one" and "when it flies up it just goes back to default pose and falls back down instead of doing its flight ai".
- Default pose: boss_ai went to the idle after every attack and stood 0.8-2.2 s. Clip mode now decides the next action
  the frame the previous one ends (the attack's own recovery tail is the pause), and decides just before any clip's
  last frame (a forced slot that runs out lets the graph slip its native idle in for a frame).
- Flight: the old air "chains" were take-off -> 0.3 s hover -> one attack -> landing. Now a flight table
  (`bosses/MHW/Rathalos/ai_air.json`): take-off's last clip (1:28) switches to it (boss_ai styles; clip mode waits for
  the switch clip to finish), it has its own idle (1:1), moves (1:11 step, 0:33 glide), turns (1:23 / 1:24 snake
  turns), 13 air attacks incl. THREAT_FLY_SHORT, and LANDING / the landing double kick (2:213 -> 2:212) switch back.
  Agent test 4 min: 8 flights of 5-8 air actions each, 51 player hits.
- Request slots: the graph has 60 event + 20 attack request slots before `GoalAction35xx`, which ignore forced
  requests (the native idle played: the ground idle mid-flight). `requestable_ranges` now skips 3500-3599, so the
  ride-shared Attack3010-3039 selectors take the overflow; chain follow-ups use their triple's 0-degree member only
  (83 clips).
- Difficulty: central `difficulty_ratings.json` placeholder replaced by the reviewed 5.5 profile; Rathalos is in the
  universal boss / field boss / POI / Night 1 / Night 2 pools (compiler check, no exclusions).

## v5: MHW turning, blending, flight altitude (2026-11-02 01:40)

Owner test 00:40: "turning animation is nonexistent, it just hovers to look at you, attack animations do not smoothly
transition at all"; keep going until it plays exactly like MHW. Root causes and fixes (installed, agent-tested 2x,
awaiting the owner's retest):

- **No blends**: native NR clips start with TAE event 16 'Blend' (0.17-0.33 s; the graph's DefaultTransition has
  duration 0 and takes the TAE blend). No import wrote one (RoR2 / Valheim / Minecraft / TUNG / Granny hard-cut too:
  ask the owner before touching them). MHW's own blend lengths are in the `.mbd` per LMT bank (per-motion default
  interpolation in / out frames at 60 fps; record id = motion id; VERTICAL_KICK 2:26 -> 2:27 -> 2:28 = (10,0) (0,0)
  (0,10)): `mhw_clips.blend_frames`. Blend into a clip = max(its 'in', the predecessor's 'out'); 72 of 76 clips.
- **Hovering**: boss_ai rotated the body at a constant 120 deg/s in idle, before every attack and for 0.5 s into it.
  The lab shows MHW turns inside a fixed window of each motion, scaled to the target ("angle correction"): QUICK_TURN
  0:28 (90 deg clip) turned 47..162 deg in frames 10-36 and was left at ~frame 35 of 94; BITE 0:90 frames 10-25;
  VERTICAL_KICK wind-up 0:81 14-28. A few always turn the same (rolling tail spins 2:51-2:54 180 deg, 2:181/182, 5:103).
  `tools/mhw/mhw_turns.py` reads the recordings (cache `extracted/mhw/reflab/em002_turns.json`) -> per clip
  animations.json `turn` {mode aim|fixed, yaw_curve, aim_end, cut}. boss_ai `"turning": "clip"` (MHW only; DS / Sekiro
  unchanged): the playing clip's curve drives the heading (`ClipTurn`), aim clips track the target until the window
  ends, turn clips end at the recorded cut; no turning in idle / before / during attacks otherwise; idle is requested
  after every action (the forced slot held the attack's last frame for the 0.8-2.2 s recovery); walk / run loops keep
  playing instead of restarting. Clip poses carry no root yaw any more (it is the heading), root travel is written in
  the turning frame. `CarryClipYaw` removed.
- **Angle variants**: aimed attacks come in families of two triples [0,-90,-180][0,+90,+180] (dash bite 0:39-44,
  air back-step / sweep breath 0:45-50, breath 0:52-57; shots split by altitude: ground 0:58-60, air 0:61-63).
  `mhw_turns.family` finds them from the LMT root turns; ai.json `variants`; the controller plays the member nearest
  the bearing (legs step around), the aim window does the rest.
- **Flight altitude (found on the way)**: MHW holds a flying monster at its altitude in the world position; most
  flying attacks keep the root on the ground (flying breath 0:61, flying bite 0:73, glide 2:151: root 0, recorded world
  height 4.0 m; kicks 2:166-168 root 2.0 / recorded 3.9). Our clips took height only from the root, so Rathalos
  dropped to the ground mid-flight and popped back up. Lift = recorded lowest height - root lowest, for air-chain
  motions MHW only plays airborne (`flight_lift`, cache `em002_heights.json`); hit windows and muzzle aims include it.
- Hit windows = motion-derived windows UNION recorded MHW contacts (2:166 hit 0.15-0.35 s after the feet slowed).
- Agent test (5 min, player standing): turns land the target at 0 deg facing error, then the attack's window corrects
  the rest; 30 hits across bites / kicks / tail spins / charge / breaths / flying bite / glide; air chains run.
  Screenshots useless (the camera faces away from the boss); the owner judges the look.

## v4: Rathalos complete, pipeline generic (2026-11-02 00:15)

Rathalos (`mhw.rathalos`, c6700) installed and agent-tested (4 min fights, damage on): every attack chain plays and
hits - bites 41, tail spins 45, kicks 36, charge (DASH_TIGHT) 49, ground / back-step / flying / sweeping breaths 55,
landing crush 49, roar and take-off wind pressure staggers (1). Sounds: 430 timeline events / 133 wav from MHW's own
banks (sound set em001). Awaiting the owner's play test.

Added since v3:
- Charge (explicit DASH_TIGHT chain), glide charge (take-off -> 2:151 dive -> 2:155 -> landing; its 0:68 run-up is
  in no em002 / em001 bank), air RASH_BITE / LOW_TAIL_ATTACK L/R / KICK_PROGRESS / VERTICAL_KICK_FLY.
- `aim_variants`: the 0-degree siblings of target-angle clips (dash bite 0:41 -> 0:42, breath 0:57 / 0:59 -> 0:55 /
  0:58, sweep wind-up 0:50 -> 0:48). The ground breath went from 0 to 2 of 2 hits.
- Triple fly breath: shots at the three jaw openings (frames 26 / 80 / 124; were estimated 72 / 142 / 212).
  One agent sample, no hit yet: watch it in the owner test.
- Sounds: `tools/mhw/mhw_audio.py` (TIML sound requests -> .wwev -> Wwise -> wav), gain 0.3.
- Difficulty: `spawn_difficulty` 5.5 (boss) in boss.json (Low Rank 5-star 'A Fiery Throne Atop the Forest'),
  `difficulty_workbook.py` roster now includes MHW entries that carry a profile; workbook exported. The universal
  package itself (Codex's spawn-logistics work) is not rebuilt / installed by me.
- Generic pipeline for the next monsters: `docs/MHW_IMPORT_PIPELINE.md` (auto materials, auto hit points,
  `mhw_draft.py` config drafts, recorder scripts take `--names <action table>`, lab sessions per `records/<em>/`).

## v3: hits work (2026-11-01 22:30)

Root causes found and fixed (agent tests with damage on):
- **FLVER dummies must be `FollowAttachBone = true`** (every native c4660 dummy is). NrTool `unity-model` wrote false,
  so the engine kept each hit point at its bind spot; small imports hit by luck (the RoR2 Imp "hit 9x when the arms
  were frozen"), a 14 m dragon never. Now opt-in per model (`model.json "dummy_follow": true`, MHW only).
  **Likely affects every RoR2 / Valheim / Minecraft / TUNG / Granny import built through unity-model: ask the owner
  before switching it on for them (re-test needed).**
- **Root-motion yaw is ignored**: `boss_ai.cpp` re-applies the controller heading every frame. MHW spins / sweeps put
  their turn on the root, so the tail spin never turned. Clips now carry the root rotation on the Master node
  (`mhw_clips.convert`), animations.json `yaw_curve`, and `BossController::CarryClipYaw` hands the reached turn to the
  heading when the clip ends / is replaced. Root turns that MHW scales by the target angle (breath 0:57 holds 180 deg,
  in game 0-77 deg) are stripped (`strip_yaw`: kept only where the lab recording confirms the turn).
- Hit windows from the motion (`mhw_hits.SHAPES`: part speed + height), not from the recorded one-frame contacts.
- Ranges are centre distances (`distance_offset_m` 0): Rathalos stood on the player with the old 3 m offset.
- Result (AI fights, damage on, standing player): tail spins 45, bites / dash bite 41, kicks 36, landing / charge 49,
  fireballs 55 (flying, sweeping, back-step breaths), roar 1 (stagger). Charge = explicit DASH_TIGHT chain (4:55 -> 4:56 -> 4:57);
  air chains added: RASH_BITE_FLY, LOW_TAIL_ATTACK_FLY_L/R, KICK_PROGRESS_FLY_R, VERTICAL_KICK_FLY. Body clips hit once;
  the sweeping fan shares one hit list. Open: NORMAL_BREATH (ground, aim 14 m) and BREATH_FLY_TRIPLE (estimated
  release frames) still miss a standing player most of the time; GLIDE_CHARGE needs motion 0:68 from a shared bank.
- Fireballs: c4660 fireball / blast FXR (646610-646613) packed into `mod/sfx/sfxbnd_c6700.ffxbnd.dcx`
  (`fx-subset`, common-bank textures now skipped as resident). Bullet rows on the emitter donor 10301000 (the
  damaging RoR2 recipe; the fire-visual donor and the native c4660 clone burst on the player for 0). NPC bullets fly
  along the dummy's forward (homing never engages for DLL NPCs), so every breath clip has its own aimed muzzle
  (dummies 150+, on Master, aimed at the ground `AIM_RANGE` m ahead at the release frame).

Note: POOPREIGN package is UNINSTALLED since 21:52: someone else added `data/poopreign/spawn_policy.json` /
`difficulty_ratings.json` (difficulty bands) mid-session and `--force-night1 night.wither` is now outside the band.
Not mine to change; reinstall once that work settles.

## In game: v2 (2026-11-01 18:15)

`build_mhw_enemy.py em002 --install` -> `mhw.rathalos` (c6700) spawns in Boss Lab, walks in, uses bites / tail spins /
vertical kick / breaths / take-off air chains; owner started playing it 18:13.

- Controller: `ai.json` now in the real `boss_ai.cpp` schema (numeric attack ids 900000 + 10 * chain, one combo branch
  per recorded chain, distance bands from chain ranges, closer attacks kept in far bands at a 40 % share so it walks
  in). Loco from LMT loop flags: idle 0:1, walk 0:112, run 0:23, death 3:30, hurt 3:1. Turns QUICK_TURN 0:28 / 0:29 /
  0:30 / 0:31 played **in place** (the root track holds 20-30 m of travel that MHW does not apply; lab: NORMAL_TURN
  moved 0 m while turning 201 deg). Chains are cut at segments of other actions and at motions not in em002's own
  banks (0:68 GLIDE_CHARGE, 0:88 after the back-step breath).
- Hits (`tools/mhw/mhw_hits.py`): FLVER dummies on bones (100 mouth, 101 head, 105 fireball muzzle 0.8 m up / 1.6 m
  ahead of the jaw, 103 chest, 104 hip, 111-114 tail, 120 / 121 feet, 130 / 131 wing tips, 220 / 230 / 242 lock-on);
  windows from the lab hit pass (`extracted/mhw/reflab/em002_hits.json`, frame / 60 = clip seconds); kinds by action
  name: bite / tail / kick (+ poison SpEffect 66000040, build-up 40) / body / fireball (projectile, fire, native
  effects 300125 / 300123, 3.5 m blast). **Estimated** (no recorded hit): 2:34 back-step breath, 6:256 triple breath,
  2:213 double kick.
- **Open bug: no damage reaches the player yet.** Events are in the TAE (tae-dump: Attack Behavior judge 101-118,
  Bullet Behavior dummy 105), rows are in the regulation (AtkParam 6670001xx, BehaviorParam 2670001xx, variation
  67000), dummies are in the FLVER at model-space bone positions like Valheim / RoR2. Fireball: burst shows at the
  mouth then nothing travels. Next: check one window with the lab's `hurtboss`-style probe / a native hit trace,
  compare against a working Valheim melee import's TAE + rows field by field.
- Colour: owner says it looks fine (do not open MHW to check colours again).

## Pipeline plan

| Stage | Source format | Tool | State |
|---|---|---|---|
| Archive | `chunk/chunkG*.bin` (Oodle blocks, Iceborne XOR keys, PKG directory) | `tools/mhw/mhw_chunk.py` (selective; Oodle from the Nightreign install) | written, untested (needs files) |
| Model / skeleton | `em/em002/00/mod/em002_00.mod3` (+ `.mrl3` materials, `.tex` textures) | Mod3-MHW-Importer parsers (read-only, GPLv3, `extracted/mhw/thirdparty`) -> our `model.json` -> NrTool `unity-model` | parsers import with `tools/mhw/shims/mathutils.py` |
| Animations | `em/em002/00/mot/*.lmt` (+ `.timl` timelines) | HyperKinetics `struct/Lmt.py` -> per-frame local TRS -> `tools/ror2/hk_spline_encode.encode_clip` -> NrTool `nr-anims` / `pack-anims` | parser imports |
| AI | `.thk` think tables + `.thklst` (context -> THK) | Leviathon decompiler (AsteriskAmpersand) -> port to a DLL controller | cloned, not run |
| Action names | Leviathon `common/ActionDumps/em001.txt` (Rathian, 286 actions incl. all attacks); `em002.txt` only lists the 58 shared group-1 actions -> Rathalos likely shares the em001 table (verify on its THKs) | | |
| Attacks | `.col` (hitboxes, damage), `.shlp` (fireball shells), `.timl` (event timing) | to research on the files | |
| Effects / sound | `.efx`, Wwise `.nbnk/.npck` | existing FXR / audio paths | to research |

Open question: which LMT motion(s) each action plays. Candidates: per-monster motion tables in the files (to check
after extraction), otherwise a runtime record from MHW (Fexty's `mhw-thk-logger` / SharpPluginLoader expose the
monster action and animation ids). Owner go-ahead (2026-11-01): a modded MHW for testing is fine. Plan: a separate lab folder (hard links to the
chunks, own exe dir for the loader), save backed up first and saving blocked, like the Valheim / RoR2 labs.

## Lab working (2026-11-01 evening, resume here)

- Loader fix: `mhwlab.py start` creates the lab exe suspended, loads the lab's `winmm.dll` into it, then resumes
  (what Steam's overlay injection does; launched directly the SteamStub exe gets System32 winmm). SPL 2.0.0 + the
  recorder load; SPL hot-reloads the plugin when the DLL is replaced (no restart for plugin changes).
- Menus are driven with key presses (F confirm, S down, Esc back): title -> save slot -> Create an Online Session
  with Private Session = "Online Session ID Only" (nobody can join) -> Astera. Then `cmd quest <id>` (addresses read
  from SPL's `NativeAddressCache.json`: the repo's byte patterns are stale), `cmd god on`, `cmd warp 1200 0`.
- Quest 66852 (movie collab, Artemis) holds its Rathalos frozen until a story trigger: unusable. **Quest 533 =
  Special Arena Rathalos**: flat arena, monster active, forced actions play. `cmd abandon` returns to Astera.
- Crash fixed: an `OnEntityAction` hook calling `entity.Is()` read an invalid object on the session screen.
- MHW motions run at **60 frames per second** (30 frames per 0.5 s at speed 1).
- First mappings: BITE = bank 0 motion 90 + bank 2 motion 1; NORMAL_BREATH = 0/57 then action 78 SHOT 0/59;
  VERTICAL_KICK = 2/26 -> 2/27 -> 2/28. Actions chain into follow-up actions.
- `tools/mhw/reflab/record_actions.py` forces every kept em001 action (drop list per the brief) and records until the
  AI returns to neutral behaviour; `summarize.py` -> `extracted/mhw/reflab/em002_actions.json`.
- Always `mhwlab.py stop` afterwards (unmute, close, restore the save).

## Lab status 2026-11-01 14:10 (resume here)

Owner allowed `mhwlab.py` (permission rule). First launch: lab exe ran to the title screen, but SharpPluginLoader
did NOT load. The process had System32 WINMM.dll, not the lab proxy. The exe is SteamStub-wrapped (`.bind`, imports
only KERNEL32). SPL docs: without Steam's injected GameOverlayRenderer64.dll the winmm load order changes; their fix
is launching through Steam (Non-Steam Game shortcut). Next options: (a) launch the lab exe through Steam (shortcut
or steam://), (b) proxy as ucrtbase.dll (SPL's native DLL also exports ucrtbase; not a KnownDLL here), (c) inject.
Lab closed with `mhwlab.py stop`; save restored (backup backups/mhw_save/20261101-140521).

## Reference lab: built, launch needs the owner's permission (2026-11-01)

- Lab folder `C:\GameMashups\MHWRefLab`: own copy of MonsterHunterWorld.exe + DLLs, `steam_appid.txt`, hard links to
  all 21 chunk archives (no extra disk), windowed 960x540 low-settings `graphics_option.ini`, SharpPluginLoader
  2.0.0 release (`winmm.dll` + `nativePC/plugins/CSharp/Loader`), recorder in `nativePC/plugins/CSharp/MhwRefLab`.
- Monster without player work: the recorder's `quest <id>` accepts + departs through the game's own quest manager
  (SPL's AcceptQuest / DepartOnQuest byte patterns), so no menus or story unlocks. Quest files decrypted (Blowfish,
  byte-swapped, the community key); layout: id @10, stage @27, objectives @0x46, 7 large monsters x 65 bytes from
  176 (type, sobj index, ...). Solo Rathalos quests: 66852 (Ancient Forest), 533 / 735 / 1334 (stage 201). Any
  future monster: pick a quest whose monster list holds its type. The literal Training Area has no boss
  placements / monster navigation, so a quest map is used.
- `tools/mhw/reflab/mhwlab.py start | cmd ... | stop`: backs up the whole Steam remote save folder of 582010
  before launch, restores it after closing, mutes + corners the window.
- **Blocked:** the permission system refused to launch the game with the downloaded loader injected
  ("code from external"). Nothing ran. The owner decides: allow `mhwlab.py` in settings, or run
  `! tools/.venv/Scripts/python.exe tools/mhw/reflab/mhwlab.py start` themselves.

## Reference lab (prepared 2026-11-01)

`tools/mhw/reflab/MhwRefLab` (SharpPluginLoader 2.0.0 plugin, builds): logs every action the target monster starts
(`OnMonsterAction`), every animation (`OnEntityAnimation`: LMT bank, motion id, start / blend frames) and, while
recording, per-frame position / rotation / animation frame / speed / HP; command file `reflab_cmd.txt`
(`record on|off <label>`, `force <actionId>`, `speed <x>`, `target <type>`, `snapshot`). This answers the
action -> motion question directly by forcing each action. Still to build: the lab folder + launcher (copy the exe
dir, hard-link the chunks, install SPL 2.0.0 there, back up / restore the save around sessions) and a way to have a
Rathalos present (training area or an Ancient Forest expedition from the owner's save).

## Behaviour scope (from the em001 action table)

Keep: locomotion (walk / run / turns / takeoff / landing / fly moves), threat / roars, every attack (bites, tail
spins, charges, breaths and fireball shots ground + air, flying kicks incl. poison talons, dives), rage, flinches /
knockdowns / part-break reactions from player damage, death.
Drop: `PANIC_RUN*` / area transitions, `CLIMB_*`, `DAMAGE_TRAP_*`, `DAMAGE_IVY*`, `DAMAGE_ROCK*`, `DAMAGE_WATER_SLIDE*`,
`DAMAGE_QUICKSAND*`, `DAMAGE_FLOOR_FALL`, `DAMAGE_DRAGON_CANNON*`, `DAMAGE_CLAWGRAB*`, `DAMAGE_CAPTURE*`,
`DAMAGE_OTOMO_MINE`, flash / sonic bomb reactions (player tools Nightreign has no equivalent of), `RIDE_*`,
`CHARMMOUNT_*`, `DAMAGE_RIDE_*`, `GRAPPLE_*` (turf wars), ecology (`EAT`, `DRINK`, `SLEEP`, `SUNBATH`, `SNIFF*`,
`MARKING*`, `PREDATOR_*`), `DYING_*` (limp-away).

## Reference sources (read-only, gitignored `extracted/mhw/thirdparty`)

- WorldChunkTool (MHVuze): chunk format and keys (`Resources/keyseq.key` is read at runtime).
- MHWNoChunk (JodoZT): selective extraction reference.
- Mod3-MHW-Importer, MHW-Free-HyperKinetics (AsteriskAmpersand, GPLv3): mod3 / mrl3 / lmt / timl / efx parsers, used
  as build-time libraries only, never committed.
- Leviathon (AsteriskAmpersand): THK decompiler + monster action tables; mhw-thk-logger (Fexty): runtime THK log.
- Docs: Ezekial711/MonsterHunterWorldModding wiki (monster AI file survey, Leviathon language reference).

## Next (once the download finishes)

1. `mhw_chunk.py index`, then extract `em/em002/` + shared files Rathalos references.
2. Read the model + skeleton, the LMT motion list, the THK set (Leviathon decompile) and the COL / SHLP / TIML data.
3. Decide the action -> motion source; then the model / animation build and the AI controller.

## 2026-12-14 (Codex): owner elements / breath FX / bombs / audio, staged only

Delegated 2026-12-13 owner notes, lines 495-536. **No game or reference lab launched; no install; no HP or src/
changes.** Actual definition folder is bosses/MHW. No boss.json or AI/controller-contract changes were needed.

Root causes: `mhw_hits.fireball_visuals` overwrote every projectile's visual with c4660 fire, even when its damage
element was correct; unknown elements also defaulted to fire (Great Jagras). Diablos's burrow wind shells became
damaging mouth shots. Shell release trains were clustered into one/two shots, and Fatalis/Anjanath flame shells
were not recognised as sustained breaths. All monsters inherited Rathalos's 7.8 m muzzle-clearance workaround;
after 69 releases the builder reused dummy 218, even on unrelated clips.

`tools/mhw/owner_effects_20261214.py` stages an overlay in `extracted/mhw/owner_fx_20261214/package/` and updates
the corresponding `extracted/sekiro/roster_specs/c67xx.json` projectile rows only. It imports launch dummies into
copies of the current bodies, preserves their geometry/physics, retains AI/animation graphs and existing death mist,
and asserts NPC/HP/think rows are identical. Native parameter checks and TAE/binder serialization run during staging.
`tools/mhw/OwnerEffectTae/` replaces only projectile events in the actual live TAE and verifies every other event's
type, time, group and parameter bytes unchanged, including Paolumu's balloon masks and death opacity. Regenerating
from the old build JSON would have lost those later events; that route is not used in the sealed package.
The seven focused regressions are `tools/mhw/test_owner_effects.py`; the final staged-input audit is
`tools/mhw/check_owner_effects_20261214.py`. Live input hashes and backups protect the later coordinator deployment.

| Monster | Result / roster audit |
|---|---|
| Anjanath | Real mouth; charge tell/fire leak shells no longer become fireballs; native Dragonfire plume and denser visual-only stream for BREATH_SHOOT_RG. Fins remain OPEN below. |
| Barioth | BREATH_NORMAL 12081 / BREATH_FLY 12231 use Icecrag visuals and 60 frost buildup, not fire. |
| Bazelgeuse | Source scale shells 4/40/41/16/22/62/19/5 retained, emitted from head/neck region or tail instead of every mode from chest. Non-elemental blast damage; non-damaging falling carrier -> ground-contact fuse -> 3 s delayed blast. Actual MHW scale mesh/EFX is still represented by a native glowing bomb proxy. |
| Behemoth | Magic visuals replace fire; individual sound-event gain 2x, preserving bank balance. |
| Deviljho | Dragon breath -> owner-requested 60 deathblight buildup and native basilisk mist. |
| Diablos | Burrow wind shells removed from projectile route; no elemental damage/fire shots. |
| Dodogama | BREATH_LONG_ATK_L / BREATH_SHORT_ATK_R emit at the animated mouth, use resident Magma Shot visuals and physical blast damage. |
| Fatalis | Long breaths use a native Dragonfire plume; extra emissions are visual-only, preserving damage cadence. Move variety remains the DLL AI worker's task. |
| Great Jagras | Explicit physical spit mapping fixes missing-element fire default; native physical projectile proxy. |
| Jyuratodus | Physical mud/spit mapping retained; physical proxy replaces fire. |
| Nergigante | Physical spike/projectile mapping replaces magic damage and fire visuals. |
| Paolumu | Physical Storm Blade wind visuals; no fire damage/burn. Balloon state remains the AI/model worker's task. |
| Radobaan | Audited: no projectile changes required; utility-shell exclusion guards future rebuilds. |
| Rajang | Lightning damage retained; native lightning visuals replace fire. |
| Rathalos | Correct fire/poison retained; distinct release muzzles and source shell timestamps preserved. |
| Teostra | Correct fire retained; distinct release muzzles and source shell timestamps preserved. |
| Tobi-Kadachi | Audited: no projectile changes required; utility shells cannot become fireballs. |
| Vaal Hazak | Effluvium -> owner-requested 60 deathblight buildup (replaces previous rot) and native basilisk mist. |
| Xeno'jiiva | Magic/energy retained; native magic visuals replace fire. |

All selected resident FXRs (Icecrag, Storm Blade, Magma Shot, Rock Sling, Dragonfire, magic and lightning) were
verified in the owner's native commoneffects binder. Character frost/wind donors were rejected offline because their
resource lists require SIB dependencies the subset tool cannot package. Curse mist's private bundle passed readback.
An offline sample of twelve PCM files per monster found the other giant elders comparable to the roster; only the
explicit Behemoth request changes gain. This was a level sample, not an in-game listening check.

**OPEN - Anjanath fins:** `rage.phase_hp=0.7` / SpEffect 99990704 already persist; changing their duration is not a fix.
The actual source has an independent twelve-joint fin layer: em100 bank 6 motion 1 opens (49 frames), motion 2 loops
(151 frames, loop_frame 0), motion 3 closes (31 frames), functions 150-155 / 170-175. Ordinary idle / roar clips reset
these joints. `mhw_rage.py --audit-parts` exports source rotations + imported node ids to
`extracted/mhw/owner_fx_20261214/anjanath_fin_layers.json`. Activation requires controller composition during rage,
or phase-specific baked clip variants (48 current clips, so 96 variants fit the existing ~110 request slots).
That runtime/AI handoff is not implemented here; no ignored JSON contract was added. Live appearance, aiming,
blast ground contacts, deathblight delivery and loudness are unverified, as required by the no-launch task.

Coordinator install, game closed, after the staged audit passes:
`tools/.venv/Scripts/python.exe tools/mhw/owner_effects_20261214.py --deploy`
then `bash tools/ror2/reinstall_regulation.sh`.
This MHW package needs a **regulation reinstall, not an additional full native roll**: boss.json/AI contracts are
untouched. Other pending project installs (including the DS owner pass) still need their own coordinator handling.

Final offline result: 17 staged models / 486 release events; Radobaan and Tobi-Kadachi audited without a necessary
projectile/gain edit. All seven focused regressions, staged NPC/HP/think/status/live-input checks, per-model native
parameter checks, non-projectile TAE preservation checks, and `tools/validate_roster.py` pass (690 catalog entries).
Paolumu retains all 204 non-projectile events, including 75 masks and two opacity events. Parameterless Blend events
can acquire native zero padding when serialized; actual parameter payloads remain exact. No live assets installed.

## 2026-12-22 (Codex) MHW fidelity staging

Offline only. Baseline in `extracted/mhw/fidelity22/before.txt` (mhw_think_sim, 1500 decisions, seed 1, rank 1).
**Motion proof.** OnEntityAnimation emits packed direct ids. CurrentAnimation without that event
can instead be a zero-bank **tree index**. Read `mot/emXXX_tree/emXXX_tree.at` v7, 12-byte header,
32-byte rows, leaves at +16 as (bank << 12) | motion. MaxAnimationFrame = LMT frames - 1.
Control in em023 session-20261120-010926, 186.258 s, hooked 2:160 followed by frame 2:160 max 18.
Known WALK 0:12 max 223 is direct, while tree 12 during TURN is 0:49/50/51 max 142.
Never globally remap bank 0. Rajang tree 39 -> 0:110 (95), 171 -> 2:151/153 (60),
190 -> 2:154/155 (143), 244/246 -> 2:455/458 (13/65). Xeno trees 278/283 -> 8:135/156.
The earlier 02:39 theory fails the frame check. At 688.20 s of Fatalis session-20261106-060956
the natural L2_BREATH_SINGLE 88 has tree 118 -> 124 -> 126, max 45/34/54. Many forced takes
show the previous action's stale tree or a frozen clock. Do not accept those.
`tools/mhw/mhw_tree.py` reads existing JSONL only and exports 29 reviewed sequences with timestamps,
all leaves, chosen clip, duration and speed. Builder uses the neutral sample (first of pairs,
centre of triples), no interpolation weights in recordings. These are source motions, not live
directional blends. Original recordings, aliases without replacements and installed registry untouched.

Source TIML checked for all 29 candidates, including Rajang 2:154 (body contact), 2:458
(two attack windows), Jagras 2:93 (two), Xeno 8:156 (shell), Fatalis 7:225/253/275 (two releases each).
Recoverable from the recordings for Fatalis: L2_BIND_VOICE, L2_BREATH_SINGLE, L2_BREATH_MULTI_START_02,
L2_VERTICAL_ESCAPE_DUST_EXPLOSION_START, L4_RUSH_START, L4_SWITCH_L2_RUSH_TURN_START, L4_TAIL_SLAM,
L4_BREATH_SINGLE, FLY_VERTICAL_BREATH, FLY_SWITCH_L2_ASSAULT_START. Check staged reports below for delivery.
**New recordings needed** (a real engaged arena, not frozen/stale takes, capture all engine continuations):
Tobi-Kadachi JUMP_TO_GROUND (only a one-frame glimpse of 6:263/264, needs a climbable tree).
Fatalis remaining aliases:
FLY_BREATH_MULTI_START_01, FLY_BREATH_MULTI_START_02, FLY_BREATH_SINGLE, L2_BREATH_MULTI_START_01,
L2_FAR_SIDE_SCRATCH, L2_FINAL_MODE_STAGE_BREATH_START, L2_HIGH_POWER_THREE_BREATH_MULTI_START,
L2_MULTI_SWING_DUST_EXPLOSION, L2_NEAR_SIDE_SCRATCH, L2_QUICK_BREATH, L2_RUSH_START, L2_RUSH_TURN_START,
L2_STAGE_BREATH_START_02, L2_SWITCH_L4, L2_SWITCH_L4_RUSH_START, L2_SWITCH_L4_RUSH_TURN_START,
L2_UNDER_BREATH, L4_BREATH_MULTI_START_01, L4_BREATH_MULTI_START_02, L4_FINAL_MODE_STAGE_BREATH_START,
L4_FRONT_SWING_BREATH, L4_QUICK_BREATH, L4_QUICK_BREATH_R, L4_RUSH_TURN_START, L4_STAGE_BREATH_START_02,
L4_SWITCH_L2_HIGH_POWER_THREE_BREATH_MULTI_START, L4_SWITCH_L2_ZERO_RANGE_BREATH, L4_ZERO_RANGE_BREATH.
L4_ZERO_RANGE_BREATH has only a partial active take. Exact blend weights would need new telemetry for all trees.

**Anjanath.** `mhw_fins.py` samples em100 6:1 over idle for the 0.8 s transition and 6:2
at every other source tick in every phase-two clip, by model_node (the source track order differs).
Generic AI phases switch the active attack/locomotion table. BossController::Tick retains the
root MHW think state and damage tracker, so the action keys are unchanged and lunge keys duplicated.
Threshold is the next float above 0.7 for the strict < generic check. No DLL change.
Decoded idle 20001 and opener 29001 match source quaternions at start/end within 4e-8 in abs-dot.
Loop clock starts again per clip. Native unrequested poses can briefly return to folded fins.
A generic phase swap can interrupt an attack at threshold. Live transition and appearance unverified.

**Scale bombs.** `tools/mhw/mhw_scale.py` uses em118_00_bomb.mod3 (91 vertices, 152 triangles,
0.417 x 0.778 x 0.522 m), BM and EM baked into one BC7 albedo on native s80201 layout.
The 5-digit model and texture id 96714 passed common and live binder collision checks.
Two attached Model FXRs 96714001/2 (airborne at origin, stationary raised by 0.393 m)
have fade termination. Original c6714 effects retained byte-for-byte inside the merged 14-entry binder.
Only the 3 carriers and 3 fuses change sfxId_Bullet. Param check and FXR roundtrip pass.
Static albedo approximates source emission, no pulsing shader. Ground placement and visibility
need an owner check. This is a separate overlay to reapply after any c6714 rebuild.

### Installed 2026-12-22 (Claude)
All ten changed monsters are built and installed with `tools/mhw/install_fidelity.py` (backup
`backups/mhw/fidelity22-20261222`), regulation reinstalled, 6,191 encounter choices kept. Skipped picks per 1500 decisions:
Xeno'jiiva 393 -> 0, Great Jagras 200 -> 15, Tobi-Kadachi 183 -> 0, Rajang 133 -> 0, Nergigante 23 -> 0, Barioth 17 -> 0,
Teostra 11 -> 0, Fatalis 4 -> 0. Seen in game: Rajang STEP_FRONT / BODY_PRESS, Barioth TURN_BACK_STEP, Tobi SIDE_TURN,
Fatalis L2_VERTICAL_ESCAPE_DUST_EXPLOSION_START, Great Jagras SIMPLE_BITE. Existing attacks kept their tuning (compared by
animation). Not seen in game yet: Xeno'jiiva, Nergigante, Teostra, Anjanath's rage fins, Bazelgeuse's bomb model.
