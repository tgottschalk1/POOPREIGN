# Nightwatch guns and call-ins: shared contract (2026-12-25)

> 2026-12-26: replaced by the 14 real-world style guns and 8 strikes of docs/GUNS_V2.md (owner's wish). They are live in the repo data and in the test copy since 21:25, not in the playable version. The table below describes the first four guns, which the playable version still has.

Owner's wish: guns that change how the character moves and dodges (like a third-person squad shooter) and rare consumables that
call in support. We make ORIGINAL content: own names, shapes, colours, animations, sounds, icons and text.

## Hard rules
- Do not use, extract, trace or imitate assets of HELLDIVERS or any other game: no names, logos, weapon silhouettes, arrow-code
  input, voice lines, music, armour or colour schemes. Do not read extracted/hd2 or use tools/hd2 for this. General genre mechanics
  (shoulder aim, dive, prone, stagger, thrown beacon, airstrike, turret) are fine.
- Nightreign's own native effects and the player's own skeleton may be used. Never edit or redistribute Daybreak's files. Limveld only.
- NEVER launch, close or touch the game. NEVER write to C:/GameMashups/PoopreignTest or C:/GameMashups/PoopreignDaybreak.
  Do not run rebuild_streams.sh or build_addon.py, and do not build in build_hk. The lead does all of that.
- No git commits, stashes, checkouts or resets: the tree holds hundreds of uncommitted files that belong to the owner.
- No downloads and no installs. No outside services. Never delete files you did not create.
- Only write the files your part owns. Need a change elsewhere? Put the exact patch in your report.
- Commands under 2 minutes each; at most 4 parallel compile jobs per agent (`--parallel 4`), below normal priority where easy.
- Report honestly: what is tested, what is not, what is a guess. Work in small finished steps: partial but working beats broad but broken.

## Look
"Nightwatch": instruments of a lamplighters' guild that guards the night. Blackened iron, worn brass, smoked amber glass,
engraved moths. Gothic clockwork, not military sci-fi. Accent colour amber (255, 176, 64); call-in beacons pale teal (120, 220, 210).

## Weapons (key, name, role)
| key | name | behaviour |
|---|---|---|
| nw_cinderhail | Cinderhail | automatic carbine: 40 rounds, 9/s, small recoil climb, short range falloff after 30 m |
| nw_gravebloom | Gravebloom | scattergun: 6 shells, 9 pellets, 1.1/s, loads shell by shell (interruptible), strong stagger under 8 m |
| nw_longvigil | Longvigil | lens rifle: hold up to 1.2 s to charge, pierces, 5 rounds, high damage when fully charged |
| nw_kilnmouth | Kilnmouth | kiln mortar: 4 lobbed canisters, 3 m blast, hurts posture; no self damage, pushes the user back |
Damage: comparable to the existing bowguns (data/weapons/mhw_lbg.json, mhw_hbg.json) per second at the same upgrade level.

## Movement while a Nightwatch gun is in the active right hand
- Aim (hold): shoulder view, strafing, 0.6 x speed. Fire from the hip is allowed but spreads wider.
- Dodge input = DIVE in the stick direction: 0.55 s flight, about 4.5 m, ends lying down (prone). Invulnerable 0.05-0.35 s only. Costs
  the native stamina of a roll. No direction = dive backward.
- PRONE: can aim and fire (spread x 0.4, recoil x 0.5), crawl at 1.2 m/s, move input held 0.25 s or a jump gets up (0.45 s). A second
  dodge while prone = side roll 0.45 s, invulnerable 0.05-0.30 s.
- Sprint into dive goes 1.3 x as far. Being hit hard while diving gives the native knockdown.
- Swapping weapon, healing, dying, grabbed, cutscene, menu open, riding: controller releases the player at once and cleanly.

## Call-ins (rare consumables; key, name, effect)
| key | name | effect after the beacon lands |
|---|---|---|
| ci_fallingstar | Falling Star | 2.5 s warning ring, one 6 m blast, very high damage |
| ci_ploughline | Ploughline | 2 s, seven 3 m blasts in a 24 m line away from the thrower, 0.12 s apart |
| ci_lantern | Watchful Lantern | a standing lamp for 25 s shoots the nearest enemy within 25 m, 3/s, small damage |
| ci_hearth | Hearth Cache | a brazier for 12 s: slow healing in 5 m for players, refills Nightwatch ammo |
Use: ordinary use-item input throws the beacon at the lock-on target or 12 m ahead, on the ground. Never hurts players. One active
call-in per player; at most 2 of a kind carried. Rarity: about one per expedition day from strong enemies and chests.

## Files and ownership
| part | owns |
|---|---|
| A gunner | src/lab/gunner.hpp, gunner.cpp, gunner_rules.hpp (pure logic), tests/gunner_test.cpp, build_gunner/ |
| B callins | src/lab/callins.hpp, callins.cpp, callins_rules.hpp (pure logic), tests/callins_test.cpp, build_callins/ |
| C models | tools/nightwatch/models/, assets/nightwatch/models/, extracted/nightwatch/models/ |
| D motions | tools/nightwatch/motions/, extracted/nightwatch/motions/ |
| E data | tools/nightwatch/data/, data/weapons/nw_*.json, data/nightwatch_ids.json, data/nightwatch_callins.json, extracted/nightwatch/data/, icons in assets/nightwatch/icons/ |
| F sound + fx | tools/nightwatch/audio/, assets/nightwatch/audio/, data/nightwatch_fx.json |
| lead | CMakeLists.txt, lab.cpp, mhw_weapon.*, rebuild chain, build_addon, everything in tools/daybreak, all game tests |

## Interfaces
- `data/nightwatch_ids.json` (E writes it FIRST, within minutes): {"weapons": {key: {"weapon": id, "model": id, "sort": n}}, "goods": {key: id},
  "bullets": {...}, "effects": {...}, "clips": {role: id}} ; every id proven free against the staged tables and used by nobody else.
- Clip roles (D makes, A plays): idle, aim, walk_f, walk_b, walk_l, walk_r, fire_auto, fire_heavy, reload_mag, reload_shell_in, reload_shell_one,
  reload_shell_out, charge_loop, dive_f, dive_b, dive_l, dive_r, prone_idle, prone_fire, prone_crawl, prone_roll_l, prone_roll_r, prone_up, throw_beacon.
- `data/weapons/nw_*.json`: fields clip, rate, damage, pellets, spread_hip, spread_aim, recoil, range, falloff, speed, reload times, charge, blast, clips, sounds, fx.
- `data/nightwatch_fx.json`: {"sounds": {name: file relative to mod/}, "fx": {name: native effect id}} ; names: shot/hit/reload/empty per weapon,
  dive, land, beacon_throw, beacon_land, warning, blast_small, blast_big, lantern_shot, hearth_loop.
- C++ entry points: `nbl::lab::gunner::{Tick(float dt, bool menuOpen, const std::wstring& root), Draw(), Active(), Refill(), Describe(), Inject(input, seconds)}` and
  `nbl::lab::callins::{Tick(float dt, bool menuOpen, const std::wstring& root), Draw(), Describe(), Inject(key)}`. Both do nothing at all when
  their data files are missing, so the DLL stays safe before the data is staged.
- Every pure-logic header compiles without game headers and is covered by its test program.

## State 2026-12-25 23:50 (all parts delivered, nothing in game yet)
Done offline: gunner + callins code and tests, 4 models, 26 motions, rows/texts/icons, 60 sounds. Join order AFTER the LotF install: scratch script nw_integrate.py (CMake, lab.cpp, regulation.py, chr_shared.py, encounters_stream.py, bowgun_icons.py) -> tools/nightwatch/data/stage_rows.py -> tools/nightwatch/motions/stage.py -> tools/nightwatch/stage.py -> rebuild_streams.sh -> build_addon.py -> checks. First game tests: `gun equip:nw_cinderhail`, `gun state`, `callin fallingstar`, `speffect 92650000`.
Known limits: normal camera with crosshair, shots pass walls, no native bullet while walking with Cinderhail, call-in props not placeable (drawn shapes).

## State 2026-12-26 02:15 (nothing joined or tried in the game yet)
- Reviewed before the join. Fixed: guns hurt only who is on the addon's enemy list (`callins::MayHurt`, set with `gunner::SetFoe`); the map and the menu keep the game's turn until they are closed; a held D-pad press no longer skips a gun; hands off in 2D arenas; own playback speed given back after a lost player pointer. gunner_test 1499 + 8 checks.
- `integrate.py` writes all backups to tools/nightwatch/nwbak first. `stage.py` replaces files instead of writing into them (some are hard links into another backup), survives an interrupted run, `--undo` proven on a copy; `--fresh` after the weapon stream was rebuilt following an interrupted run.
- Open: backing out of a submenu with dodge gives the turn back too early. goodsUseAnim 3 against 26: decide with the real item.
- Walls: `patches/ray.diff` (apply with `git -c core.autocrlf=false apply`) wraps the game's own CSPhysWorld ray cast, RVA 0xDAC330 (1.3.3), 7 arguments, found offline, log-only lab command `ray [all]`. First try: flat ground, then a wall, open air, an enemy. Only if walls stop it and bodies do not: use it in ShotsTick (one cast per shot and frame, with a cap; a few per blast).

## State 2026-12-26 04:10 (first game tests, test copy only)
- All four guns work in the game: equip, aim, fire, reload, walk, strafe, dive, prone fire, get up. Kills and damage confirmed on Tancred, Ruiner, Pureblade.
- New: shoulder camera (`arena2d::SetCameraShift`, `Shoulder()` in gunner.cpp, stops at walls, undoes the camera's sideways lag while aiming); shots and blasts stop at walls
  (`game::ray`, calibrated at the player's feet); real enemy sizes (`data/nightwatch_bodies.json`, `make_bodies.py`, run after build_addon); small aim assist (0.45 m);
  both hands on the gun (`mhw_weapon::HoldStyle`: the shield goes to the back); effects in the depth-tested world pass (`nw_fx.cpp`, textures from `fx/make_textures.py`,
  joined with other effects through `overlay::AppendWorld`); call-in blasts find the ground with the ray cast.
- Damage: SCALE 0.65 in make_weapons.py (about 1.15-1.45 x an uncommon greatsword); call-ins 2500 / 900 / 25.
- Fixed: gun stayed idle after travelling from the map (waited up to 60 s for the map to be closed).
- `test_run.sh` now sees the arrival in the Hold after ~35 s; before, every start waited about 9 minutes.

## State 2026-12-26 05:00 (test copy only)
- **Call-in items have the ids 2003900/10/20/30.** Goods ids of 9 million and more get a slot, but stay blank and unusable, even as a full copy of a working item (820). Real usable goods end at 2003180.
- Lab: `callin give:<fallingstar|ploughline|lantern|hearth>` hands out the real item (award events 9990765-68, triggers 66990765-68). `gun foes` lists the bodies within 40 m and whether they can be hurt.
- **Buttons, read from the game's own settings pages:** use item = D-pad up / G (H = at once), switch item = D-pad down / 2, flask = X / 1, dodge and dash = B / Shift, jump = A / Space, surge sprint = L3 / Alt,
  right-hand weapon = D-pad right / wheel up (Ctrl + wheel = two hands), lock-on = R3 / middle mouse, skill Q, character skill E, ultimate R, interact Y / F, close a menu Q. gunner.cpp and mhw_weapon.cpp follow these now;
  before, both passed on only the flask (X), so D-pad up did nothing with a gun or a hunter weapon in hand. With a gun R also reloads.
- One can walk with a menu open: walking no longer ends the wait for the menu; aiming for 0.5 s while moving does.
- Code review fixes: a body beside or behind the player no longer takes the shots; canisters no longer burst in mid-air downhill; no shot through a wall one leans on; the camera leaves a wall slowly;
  1-HP leftovers die although the gun was put away; no dead second after drawing the gun again; both-hands state let go with retries.

## INSTALLED 2026-12-26 07:00
PoopreignDaybreak = the tested build (252/252 tables, dll, bosses, data, file count equal to the test copy; check_addon 0, registry 0, gunner 1508 + 8, call-ins ok). Save and progress file unchanged. Backup before it: `backups/PoopreignDaybreak_20261226_before_guns` (mod files are hard links; regulation, bin, bosses, data, state and the save are real copies). It was not started itself.
Fixed in the last round, for the guns AND the Monster Hunter weapons (both faults were in the older installed build's code):
- **Death hang:** our looping stance is an Event state; on some deaths (no killing hit reaction) the game could not start its death and the player stood at 0 HP for good. Now the equip clip (700920-923) is requested, native idle follows, then 17002 / 18002 / respawn / 63000. The weapon returns when neither 17xxx/18xxx nor 63xxx plays.
- **Menus:** `game::NativeMenuOpen()` = CSMenuMan (0x3C149D8) +0x48 != 0 (map, equipment, shop incl. its boxes). The weapon stays away while it is set. Before: 5 s (hunter) / 6 s (gun, interact), then the menu went dead.
- D-pad up / G uses the item once with a hunter weapon too. The click that closes a menu is no shot.
Seen working in game: all call-ins as real items, flask with both kinds, lock-on fights (Tancred, Anjanath), an invasion, death and respawn with both.
Open: real controller (D-pad up, menu button); steep downhill mortar; big shield stays on the back; left hand ~8 cm off on Cinderhail / Kilnmouth; damage only judged by numbers.
Test traps: the Hold never lets HP fall below 1 (no death there); F in the shop buys things (test save only).

07:1x follow-up install: guns use SwordArtsParam 10 ("No Skill"); only EquipParamWeapon changed. Backup (regulation, bin, bosses, data, state, save): `backups/PoopreignDaybreak_20261226_before_noskill`.

08:00 soak test (test copy, same build as installed): 400 s, 23 rounds of shooting, diving, reloading, weapon switches, map, call-ins and invasions with an invincible player: no crash, 0 "clips missing", 16.74 ms average frame (43 frames over 25 ms, worst 45), memory 11.3 -> 11.6 GB and level after the first minutes. Cinderhail and Gravebloom only; the mortar downhill is still untested. Script: scratch soak.sh.

09:20 (TEST COPY ONLY, not installed): mortar tried in 8 directions at 9 places, 69 shots. Downhill works (bursts up to 102 m below the shooter on contact, none on the 6 s timer). New rule in gunner.cpp Fire(): when a chest-high ledge blocks the barrel but the line from 1.85 m is clear, the shot starts there; tests 1512 + 8 ok; in game it fired once ("over the ledge", burst 2.6 m on), the other bursts at the barrel were at a rock or an enemy in front. Log line "canister burst" added. Install with the next build after one more look.

09:4x (TEST COPY, not installed): award lots of our 37 imported weapons (menu "Give" / award events, not normal loot) held four leftover chest items, 240 of 1240 draws gave something else. regulation.py clears them after all streams; only ItemLotParam_map differs from the playable copy, check_addon 0. Waiting for install together with the ledge rule, which needs one more look in the game.

10:20 (TEST COPY, not installed): three more fixes wait for one look in the game together with the ledge rule and the award lots.
- Left hand: Cinderhail (standing motions) and Kilnmouth (all motions) have their own clips, ids shared + 1 / + 2 (`gun_clips` in nightwatch_ids.json,
  `for_gun` in motions/make.py): hand 0.0 cm from the handle instead of 8. First version seen running in game 10:04; Kilnmouth's own magazine reload came after that.
- Spinning on the spot when the camera is squeezed against the gunner (seen 10:05 at a cliff): the walking direction follows a squeezed camera with at most
  2.5 rad/s. Simulation: 3.8 m sideways in a second instead of 0.6. Checks 1513 + 8 ok, registry 0, check_addon 0.
Look: scratchpad hand.sh (motions, reload_mag 860092, weapon change) and mortar.sh (ledge). Then backup, install, cmpreg.py.

**INSTALLED 10:41** (backup backups/PoopreignDaybreak_20261226_before_handfix: the 10 changed files, profiles, state, save): left hand on the handles, squeezed
camera, award lots, ledge rule, and the real cause of the shells bursting at the barrel: ShotsTick asked `ground::Height` (screen depth) for the ground while the
shell flew downward, and the screen also shows the gun and the shoulder. With working rays it is not asked any more. The "ledge" explanation above was wrong;
that rule stays as a harmless extra. In game afterwards: 17 of 17 bursts have a real wall. Tests 1514 + 8, call-ins 219 + 19 + 1, registry 0, check_addon 0.
Playable = test copy (252 tables, all files); the playable version itself was not started.

## Loot since 2026-12-26 (all imported weapons and the call-ins)
Numbers: `data/daybreak/loot.json`. Build step: `tools/daybreak/loot_imports.py`, last step of `regulation.py`; it replaces the small entries the weapon,
bowgun and gun streams put into 34 general pools with one entry in all 268 general weapon tables, and sets the size of the call-in slots.
Check: `tools/.venv/Scripts/python.exe tools/daybreak/loot_check.py <folder with regulation.bin>` (what a player gets round to is an assumption in loot.json).
`regulation.py --out <folder>` builds somewhere else. The Great Hollow has no lots of ours, but it draws from the same shared weapon tables.
