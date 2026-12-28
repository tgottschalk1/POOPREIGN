# Start here (AI agents working on a public clone)

1. Read `README.md`, then `docs/COLLABORATING.md` (setup, exact versions) and `docs/IMPORT_ARCHITECTURE.md`.
2. C++ mod DLL: `src/`. Import and build tools: `tools/`. Creature definitions: `bosses/`, `data/`. The Daybreak version is
   assembled by `tools/daybreak/build_addon.py`. Tests: `tests/`.
3. Never commit game files, converted game files, Daybreak's files, decompiled code or save files. `extracted/`, `mod/`,
   `bin/` and `backups/` stay out of Git.
4. Play offline or with Daybreak's own co-op, with Easy Anti-Cheat off. Never connect to the official servers.
5. Some scripts still contain the original folder `C:/GameMashups/NightreignBossMashup`. Clone there, or adjust them.
6. A fresh clone builds with `tools\build.bat`. Four CTest tests (boss_registry_load, loop_tables, codex, finales) fail until the
   import tools have generated their data from your own games; the others should pass.
7. Say in your pull request what you tested in the game and what you did not.

Everything below is the original agents' handoff log, newest first. It is history, not instructions.

---

# Agent handoff: Nightreign Boss Mashup

**2026-12-13 (Claude) DS1 / DS2 / DS3 owner-note pass, NOT INSTALLED: launches are blocked until it is.** The owner
asked to finish every DS note without testing (they test other games meanwhile). Data fixes (ai.json / boss.json,
c95xx + c6338 roster specs, `data/poopreign/ds3_owner_fixes_amendments.json`) and DLL source changes (AI effect kind
`speffect`, boss.json `lab_hidden`) are done and checked offline (registry 1125 definitions with a rebuilt
BossControllerTests, roster assets, staged regulation `regulation-20261213-142111` with the new rows verified). The
edited ai.json files are hashed native-package inputs, so `launch_bosslab.bat` refuses to start until
`bash tools/install_owner_fixes_20261213.sh` runs (game closed: DLL, regulation + native reinstall with the plan
preserved, checks). Per-entry table and open items: `docs/OWNER_NOTES_DS_STATUS.md` "2026-12-13". Key finding: DS3
variant enemies (1003xxx / 2003xxx clips) never had working cooldowns (`tools/ds3/fix_variant_cooldowns.py`). Codex
side job ds2-transitions (Pursuer / Demon of Song / Najka / Mytha handoffs) is in IMPORT_PROGRESS.md; its OPEN list
names `BossController::Tick` changes (idle-based turns, interrupted locomotion, combo range checks) not yet done.

**2026-12-08 (Claude) owner test phase + Claude -> Codex delegation.** Owner is play-testing every enemy to
make the mod a playable game; their notes come first, weapons resume after. Claude coordinates and hands
self-contained fixes to Codex via `tools/codex/delegate.sh` (rules in `tools/codex/PREAMBLE.md`, logs in
`.codex-tasks/`): read `docs/CODEX_DELEGATION.md`. Delegated Codex tasks never launch games and never install
unless their task says `INSTALL: allowed`; Claude serializes installs. Owner notes sheet (304 imported Lab entries):
`docs/OWNER_ENEMY_TEST_NOTES.txt`.
Owner then (same day): Claude does the main work, Codex only side jobs. Installed 2026-12-08 (game closed, owner asked
for no game launch): new HP formula (role tier x similar-enemy anchor x source progression; read
`docs/SCALING_FORMULA.md`), receipt `balance-20261208-155055`, 857 choices preserved, preflight passes; DLL rebuilt
(10/10 CTest): stagger threshold now >= a share of max HP (boss .2 / miniboss .15), and **`SoulsTable()` now includes
"Dark Souls 1"** - the original DS1 catalog name never matched, so every DS1 import ran the non-souls path (walk cycle
held its last frame each loop = the owner's "pause thing"). 18 newer DS1 imports moved from "Dark Souls Remastered"
to "Dark Souls 1" (one Lab tab). Codex side job running: DS2 broken models (`.codex-tasks/ds2-models/`). Open from the
owner notes: DS3/DS1 magic + homing, attacks out of reach, models, mechanics (O&S duo, Four Kings, LGK summons...).
Later the same day: 48 of 71 DS2/DS3 roster specs had never received the current `aim_bullets` rules
(`nolockTargetDist` stayed -1 = the row's dist; every DS2 bullet has dist 0, so DS2 homing/aim was dead) - reapplied
with `tools/ds3/refresh_bullet_aim.py`, regulation reinstalled (receipt `balance-20261208-155614`, preflight passes).
DS1 imports played at audio gain 1 (no "Dark Souls 1" source_gain) vs 0.3 for the other FromSoftware games: added.
Lead for "breath/fire goes UP" (Jailer Handmaid, Demon): their DS3 rows carry shootAngle -95 / shootAngleXZ -23..-75,
i.e. angles in the source dummy-poly frame; check that the converted dummy orientation matches DS3 before touching the
angles. Codex side jobs: ds2-models, ds1-models (`.codex-tasks/`).
Installed later (16:15-16:25, game closed): Codex's DS2 model repair (missing weighted helper bones; 13 packages incl.
Pursuer; `tools/ds2/install_owner_models.py --install`, backup under extracted/ds2/owner_test_20261208/) and DS1 visual
repairs (Quelaag/Gwyndolin skin-index truncation, Edge/alpha materials made opaque on Bell Gargoyles wings, Balder cape,
Gwyn hair; `tools/ds1/install_visual_repairs.py --install`); see DS1_OPTIMIZATION_PROGRESS.md 2026-12-08: Humanity
Phantom's source FLVER has NO mesh (its body is effects 14260/14261) and Nito's shroud / Gwyn's sword fire / Quelaag's
fire are DS1 FXR1 effects (TAE100/109) - they need an FXR1 port, not model work. Native package rehashed (receipt
`balance-20261208-161523`). Agent test (muted, closed): Lost Sinner model intact, Barbarian hits land, Jailer Handmaid
fired 3012 five times in a row without a hit -> DLL: after two uses in a row the in-reach-only filter is lifted
(`recent_` also cleared by ResetAll); DLL rebuilt, 10/10 CTest. Codex hit its ChatGPT usage limit at 16:11 (back 18:44).
Installed 16:30-17:00 (game closed; regulation receipt `balance-20261208-165835`, 857 choices, preflight passes; DLL
rebuilt, 10/10 CTest; registry 1124 definitions load). New registry fields (registry.hpp, all data-driven):
`duo` (Ornstein/Smough: Lab "Spawn duo" button; survivor gets SpEffect 99990800/99990801 = DS1 super rows' HP/attack
rates from `data/poopreign/ds1_duo_amendments.json`, healed to new max; super models/lightning clips NOT imported),
`reinforcements` (Four Kings: +1 King every 40 s up to 4, emerge 6200, pending Kings count on the shared bar),
`dormant` (DS3 Mimic chest 2000020 until approached -> 2003000 lunge / hit -> 2020000), `weak_rear` (DS1 Tusk: 1/3
damage outside its rear 120 deg = DS1 weakPartsDamageRate 3), `arrival` (summon placed behind its summoner + owned
intro clip: Pontiff phantom 3039 per m37 event 13705880; all summons now drop from +0.5 m). Controller: AI waits while a
style-change clip plays (Corvian 1600 re-chosen forever). Bonewheels roll: DS3 c6343 rebuilt with
`attack_followups` 3001 -> a001_006000 -> a001_003000 (builder now chains follow-ups; death mist rerun), DS1 ai.json
chains 3001 -> 3 x 1000700 -> 1003000. Bullet target-search rows 69990100/101/103 now see 180 deg vertically (breaths
fired at -95 deg missed the old +-45 cone). DS3 Bullet spEffectId status build-ups (frost / curse / poison / bleed)
were zeroed by the shared converter: `apply_bullet_statuses` + `tools/ds3/refresh_bullet_status.py` (20 specs).
Still open: DS1 FXR1 magic (Seath, Firesage, Manus, Gwyndolin, Sanctuary Guardian, Nito shroud, Gwyn sword, Quelaag,
Humanity Phantom body), Pinwheel clones (NpcParam 332001, 1 HP, think 332001), Judicator archer phantoms, Friede
invisibility, Gwyndolin teleport, Ruin Sentinels trio AI, Lud breath (DS2 0.1 m pieces, no aim rules), DS2
transitions / Guardian Dragon leg spam, Giant Slave ranges, Undead Assassin backstab fling, Lycanthrope Hunter side
backstab, Hydra push, DS3 capes / necklace / Pus of Man legs / flamberge / chain models.
Evening 2026-12-08 (owner: "keep working, feel free to test"; muted agent tests, own sessions closed): **`um` needs
`tools/pyshim`** (python3 on this machine is the Store alias stub, no uv) - `tools/game_window.sh` now prepends it, so
lab_test screenshots / keys / menus work again. Agent-verified in game: O&S duo power-up (3764/3764), Four Kings 2nd King
at 40 s with 6200, Mimic chest -> wakes on hit, Pontiff phantom 3039 arrival + mirroring, Corvian 1600 once, Bonewheels
roll, Pinwheel hit escape -> teleport + 2 clones. New: `hit_escape` in ai.json (source INTERUPT_Damaged; optional
`within_m` / `enter_m` = Gwyndolin's 3 m / 15 m observe area), Pinwheel clone `ds1.pinwheel_clone` (NpcParam 95240010 =
DSR 332001 1 HP, `data/poopreign/ds1_pinwheel_amendments.json`, scaling follow_parent + old_hp 1) and its 30 % split
phase (3004, +4 clones); Gwyndolin 3002 teleport (not yet seen in game: test stood at 16 m). **Melee "misses"
root cause measured** (combat log hit rates): attacks started below their own minimum because `close_ok` allowed any
closer distance; now only down to 55 % of min (`tooClose` in boss_ai.cpp). Giant Slave 0/5 -> 3/7, Worker Hollow 4/8
-> 8/10; Iron Golem 0/5 -> 4/6 after its ranged 3012 got `ranged: true` (it was the only "reaching" attack >= 12 m).
Lud & Zallen + c6405 / c6406 rebuilt: their DS2 timed children (breath eruptions) were still HitBulletID-on-a-static-
carrier from the 10-30 build. Open: DS2 melee misses at the edge of AttackRange max (Lud 1.8-2.0 of 2.0), Friede
invisibility (SpEffects 5404/5406/5407 + sideways act, not a clip), Judicator archers (needs the DS3 phantom archer
import), DS1 FXR1 effects, Ruin Sentinels, backstab fling. Receipt `balance-20261208-211738`, 10/10 CTest, preflight OK.

**2026-11-30 (Codex) arena style correction: Infernum world REJECTED.** Owner
wants an attractive, brighter, more natural arena with less visual clutter.
Do not keep recommending Altraxia's dark/busy arena. New visual candidate:
Sydorow's Gaia / Abandoned Shrine of the Arch Terrarian (daylight, overgrown
stone/vines, open centre). Actual original screenshot inspected and public
author download verified. World is downloaded under
`extracted/terraria/arena_candidates/natural/gaia/Gaia.wld` (format 194);
preview `natural/gaia.png`; receipt `natural/gaia/candidate.json`.
Primary post: `https://www.reddit.com/r/Terraria/comments/c0jmcg/abandoned_shrine_of_the_arch_terrarian_boss/`.
This is a visual recommendation, NOT an owner-approved target or a game-tested
conversion. No game launched or saves/mod configuration changed. Broader
candidate manifest and `docs/TERRARIA_IMPORT_PLAN.md` updated with the preference.

**2026-11-30 (Codex) public boss arena found and downloaded for Terraria research.**
Owner asked to find an existing public arena instead of building one. Read the
`Public arena worlds checked` section of `docs/TERRARIA_IMPORT_PLAN.md`.
Recommended source candidate: Altraxia's Infernum Arena, publicly linked by Myra
at `https://steamcommunity.com/sharedfiles/filedetails/?id=2976456433`.
Downloaded archive + original .wld/.twld are under
`extracted/terraria/arena_candidates/altraxia/`; receipt `../candidates.json`.
World name Infernum Arena 1.9, Expert, 8400x2400, format 248 (older than installed
tML format 279). Tile/wall references: CalamityMod/Music, InfernumMode, CalValEX,
ColoredCalRelics. Not every utility-mod save reference is an arena dependency;
do not tell owner to install them all. Old names/assets need compatibility work;
not loaded or converted yet. Little's public Bossfight Practice Master Drunk/FTW
files were also downloaded and inspected: format 325, too new to assume current
tML compatibility. Owner need not build/download anything now. No game launched,
no saves installed, no Steam subscriptions or active mod configuration changed.

**2026-11-30 (Codex) owner spawn decisions applied; Terraria/Calamity feasibility researched.**
Void Jailer is exclusively the approved existing two-actor pre-boss approach
before Voidling (`pre_night_reserves`, encounter/approach JSON, placement
workbook); the curated night design remains deferred. Sulyvahn's Beast is now
approved in Frozen Court CASTLE HEAVY slots, quarter relative weight and max one
per layout (`world_spawns.py` supports explicit per-theme `member_weights`). Sif
has a persistent FIELD BOSS override + updated review workbook; source remains
PARTIAL, with its experimental test route retained. No new forest association.
Installed daytime receipt `daytime-201030-20261130-155233`, seed 201030, 478 deferred
records / 36 map-event pairs preserved; preflight passes; audit workbook updated.
Grandparent ruins block is a broad area-category rule, NOT absent ruins import
support or measured geometry failure. Major ruins remain assigned; investigate
site-specific clearance before overriding the open-arena rule.
Read `docs/TERRARIA_IMPORT_PLAN.md`: same side-plane/native-combat strategy is
feasible but HK's PlayMaker runtime cannot run Terraria C#. Local tML is
2026.09.3.1 / Terraria 1.4.4.9, vanilla 1.4.5.8, local Calamity 2.2.4 versus public
source 2.2.2. Build owner arena in tML; preserve .wld + .twld. Read-only source
inventory `tools/terraria/source_inventory.py`; compiled/officially packaged
arena exporter `tools/terraria/NightreignArenaExporter`, staged .tmod under
`extracted/terraria/exporter_build/Mods/`; rebuild `tools/terraria/build_exporter.ps1`.
Exporter is NOT enabled in the owner's mod set and has NOT been gameplay-tested.
It exports selected tile/frame/platform/liquid/paint/coating data, stable mod
identities and entry, not a working Nightreign import. No Terraria runtime or
bosses activated; 2D fights remain excluded from expedition spawning. 59 focused
spawn checks + 8 placement checks + 5 Terraria parser checks, 10 CTest and launch
preflight pass. No gameplay launched; only isolated tML CLI packaging.

Additional reservation guard in `universal_pools.py` excludes all four pre-boss
reserves from general lotteries, including Void Jailer. Regression passes;
staged candidate `daytime-201030-20261130-160458`. Another agent subsequently
installed `balance-20261130-160207`; its spawn compositions match the guarded
candidate and contain zero ordinary Void Jailers. No redundant live replacement
is needed; the compiler guard applies to subsequent rebuilds. Do not close or
control the other agent's running Nightreign session or install over it.

**2026-11-30 (Codex) complete roster/group/spawn audit and routing fixes installed.** Read
`docs/SPAWN_COVERAGE_AUDIT.md`; workbook `docs/Nightreign_Spawn_Coverage.xlsx`
(`Placement decisions` and `Flagged imports`); refresh with
`tools/poopreign/audit_spawn_coverage.py`. Audited 1,124 registry identities.
2D fights excluded at owner's request (HK/Silksong must stay out of this audit
and spawning work for now). Fixed independent ordinary Imps/Jellyfish/Charred Loyce
Knights, Crystal Sage clone self-dependency rejection, Serpent alias field-role
loss, and missing phase-entry summons in registry eligibility export. Installed
daytime seed 201030 receipt `daytime-201030-20261130-153740`; 478 deferred records /
36 deferred map-event pairs preserved; 857 total records; preflight passes.
Needs placement decisions: unassigned held Sif (test route retained), Void Jailer
(theme removed), Sulyvahn's Beast (Frozen Court castle list explicitly excludes
it), Grandparent/Parent (Major-ruins-only conflicts with open-arena requirement).
35 Automatons invasion-reserved; 3 pre-night reserves; 32 imported roots have
designs only; 17 PARTIAL imports have experimental test routes only. Do not
claim these are active automatic encounters. 56 focused Python / 10 CTest pass;
four existing workbook fixture failures documented. No game launched.

**2026-11-30 (Claude) MHW owner-test fixes + MHW HP/damage + 13 more MHW weapons started.** GS fixes (True Charged
Slash cancelled by a mid-move free flag, lock-on = camera only via TAE JT 7 Disable Turning, MHW's own damage from the
DLL, MHW's own motion values from wpNN.col ATK, stored per-device mute cleared, death mist ending inside the clip -
rerun `tools/death_mist.py` after chrbnd/anibnd rebuilds) and MHW monster HP = real quest HP x 1.832 (Radobaan = Magma
Wyrm) are installed + agent-checked: read the 2026-11-30 section of `docs/MHW_GREATSWORD.md`. The other 13 tier-1
weapons: `docs/MHW_WEAPONS.md`.

**2026-11-30 (Codex) runtime invasion director and editable workbook built.** Read
`docs/INVASIONS.md`. Owner requested event checks independent of the map seed,
with more frequent checks later in a run, and an easy invasion authoring sheet.
Workbook: `docs/Nightreign_Invasions.xlsx`; root helpers `Edit Invasions.bat` and
`Apply Invasions.bat`; authoring/compiler `tools/poopreign/invasions.py`; data
`data/poopreign/invasions.json` / `invasions_runtime.json`. Only READY + enabled
recipes roll. One disabled two-wave Pillager example ships; zero automatic
invasions enabled. Enemy dropdowns, explicit counts/waves, relative weights,
days/loop windows, repeat limits/cooldowns, editable day/loop scheduling, exact
notes round-trip and incomplete-draft preservation. Mechanics/reward notes are
ideas, not executable scripts or custom reward grants.
`src/poopreign/event_director.*` persists independent runtime randomness/check
receipts; `invasion_runtime.*` integrates solo actor waves with the existing lab
creation/controller path. Native solo flags required; co-op deliberately blocked
until a replicated adapter exists. Original seeded vanilla events and Shifting
Earth tables unchanged. Native-event/boss/ground/late-day gates, one active
invasion, checkpoint-before-spawn, wave/member budgets, source-phase death
accounting, debug-slot retirement, current-wave shared HUD, timeout/leash/night
cleanup. Restart interrupts an active debug invasion without replay or victory.
Source graphs share `NightlordPreview` through an isolated invasion instance;
default Nightlord behavior remains covered by its regression tests. F1 Invasions
tab provides status/reload/stop/check; opening F1 does not permanently suspend
events when it closes (lab testMode is sticky and must not be used as that gate).
10/10 CTest and 15 workbook checks pass; native launch preflight passes. Final
installed DLL matches the rebuilt DLL; another agent's MHW session log confirms
invasion definitions load at boot (15:00:49) and on idle reload. Codex did not
launch/control that session. Actual invasion spawning/combat, terrain placement,
and live solo-state eligibility are still unverified. No regulation/assets or
MHW weapon sources changed. `tools/build.bat` now refuses a running Nightreign.

**2026-11-29 evening (Claude) MHW Great Sword: MHW button guide HUD, MHW combo graph, blend-ins / input buffer, MHW sounds, slash trail + charge glints** - read the evening section of `docs/MHW_GREATSWORD.md`.

**2026-11-29 afternoon (Claude) weapon owner-test fixes (owner plays on an Xbox pad).** Read the 2026-11-29 afternoon
sections of `docs/WEAPON_IMPORT.md` and `docs/MHW_GREATSWORD.md`. Give now awards a real item and equips it through
`EquipGameData::SetEquip` (Equipment menu, icon, weapon skill on Q, survives reload); paired weapons get the game's
own two-hand style; the Buster Sword reads the pad, no longer leaves the player stuck in idle, is at MHW's 1:1 scale,
never hangs on the back (WepAbsorpPos row 9100) and uses MHW's own Great Sword icon. ELDEN RING DLC weapon dummies
are added to the player body (`mod/chr/c0000.chrbnd.dcx`); SpEffectVfx playCategory >= 8 crashes Nightreign (8-slot
stack array) and is clamped by the regulation builder. The 0x74 handle offset below is wrong (it is 0x80).
Agent-checked in game except the physical pad.

**2026-11-28/29 (Claude) WEAPONS: ER weapon import + MHW Great Sword playable as MHW; owner asleep, "keep working".**
Read `docs/WEAPON_IMPORT.md` and `docs/MHW_GREATSWORD.md`. ER weapons (`tools/weapons/er_weapons.py`, list
`data/weapons/er_weapons.json`, Boss Lab F1 "Weapons" tab) have models / names / captions / icons / effects; the
owner's 35-weapon Shadow of the Erdtree list is installed (ids 91030000+; every weapon agent-checked: renders + swings; Give converts a right-slot item). MHW Great Sword (Buster Sword I, MHW's
`wp/two/bs_two001` - `wp/swo` is the LONG sword) runs MHW's own Great Sword moveset from the DLL (`src/lab/mhw_weapon.cpp`,
MHW PC controls). Owner rule: never on the back (equip = MHW draw, switching away = vanish + the next weapon's own
equip clip). Engine facts found: new behavior events / states must also be listed in `action/eventnameid.txt` /
`statenameid.txt`; a slot's attacks follow its item handle (0x74 before the param-id array), not the param id;
Nightreign characters face -Z. Agent-tested in game: draw, moves, chain, damage on test targets, switching.

**2026-11-20 day (Claude) owner test fixes: death mist on every import, no snap-turning, Voidling, RoR2 attack sounds.**
Read "2026-11-20 day: fixes 43-48" in `docs/ROR2_SOURCE_RUNTIME_PLAN.md`. Fix 43: the effect root signature was over
D3D12's 64-DWORD limit (no RoR2 particles at all). Death mist: `tools/death_mist.py` gives 247 imported models
Nightreign's own dissolve (FFX 203 on new dummy-960 points + an opacity fade that must END INSIDE the death clip - the
TAE stops at the clip's end); **rerun it after any rebuild that replaces chrbnd / anibnd** (RoR2's
`tools/ror2/rebuild_all.sh` does). RoR2 turning: attacks track only until the first strike, standing bodies walk
around instead of spinning, Voidling's body never faces the player (eye aims, `aim_full_yaw`). Voidling's charge /
indicator effects and all RoR2 effect / impact / animation-event sounds are now extracted and played. Kill script
unmutes before closing (owner's session came up muted).

**2026-11-20 night (Claude, owner asleep: "work until I tell you to stop") RoR2 depth / HUD / legs / Voidling + ELDEN RING
models restored; MHW full-moveset pass next.** RoR2: read the 2026-11-20 section of `docs/ROR2_SOURCE_RUNTIME_PLAN.md`
(fixes 37-42: body effects moved from the old no-depth sprite overlay to RoR2's particle runtime, HUD mask via a pre-UI
frame copy, leg lines exempt from the 20 s effect cap, `lab::ground` depth-readback ground probe, Voidling = flyer).
**ELDEN RING "models gone"**: the shared `mod/material/allmaterial.matbinbnd.dcx` lost all 538 ER private materials when
the Hollow Knight owner-install (2026-11-11 15:21) and the Silksong install (11-13) copied their package bundle over it
(meshes without materials draw nothing; the ER folder deletion was not the cause, all ER chr files were intact).
Restored with the new `tools/merge_materials.py` (backup `backups/material_merge_20261120_005738/`); every HK / Silksong
installer path now merges instead of overwriting. All built + installed, DLL rebuilt, CTest 9/9, registry +
validate_roster pass. Regulation reinstalled the next morning (seed 201030, 857 choices, receipt `balance-20261120-091334`), launch
preflight passes; nothing from this night is verified in game yet.
MHW (same night): new `tools/mhw/mhw_states.py` maps think condition 0x101 values to the actions they gate - the DLL
pinned 0x101 at 0, so state kits never ran. Modes added (new DLL triggers `set_every_s`/`set_value`, `hp_below`):
Nergigante dive bomb, Vaal Hazak effluvial state, Xeno'jiiva charge cycle, Fatalis L2/L4 stance switching, Deviljho
pumped-up dragon breath (0x103, 70 % HP), Teostra supernova (0x102 pair mode); targeted lab
re-records (`record_roster.py --only`, `accept_rerecord.py`). Read "Owner 2026-11-20" in `MHW_IMPORT_PROGRESS.md`.

**2026-11-19 (Claude) RoR2 motion pass after owner test ("walking / attacking / turning not real, hovering; particles misplaced").**
Read the 2026-11-19 section of `docs/ROR2_SOURCE_RUNTIME_PLAN.md` (fixes 31-35). Hovering = bodies sliding in standing
attack poses: gestures now baked over all four walk directions and the DLL motor holds the travel of the clip a step
plays; SmoothDampAngle turning; Beetle Queen / Grandparent turn clips (root yaw opposite sign to SetYaw); stop
transitions; effect tracks for directional copies, requested-clip dummies, Reset kills leftover effects / shots. All 22
re-extracted (backup `backups/ror2_motion_20261119/`) + rebuilt + installed, regulation reinstalled (seed 201030, 857
choices as before), DLL rebuilt, CTest 9/9, validate_roster passes (now accepts source effect-world names), preflight
passes. Not tested in game yet.
Later the same night (fix 36): Clay Dunestrider legs are now RoR2's procedural StriderLegController (world-planted
feet, replant arcs) + bezier leg lines drawn by the DLL (`Ror2Controller::UpdateLegs`, effect `StriderLeg`); the old
skinned tubes are gone. c8300 rebuilt + installed, DLL rebuilt, CTest 9/9. Not tested in game yet.

**2026-11-16 evening (Claude) MHW: Radobaan rolls, Paolumu balloon, rage = second phase; build only, no testing.**
Read "Owner 2026-11-16" at the top of `MHW_IMPORT_PROGRESS.md`. Radobaan's roll restarts were gated by undecoded engine
checks 0x102 / 0xB9 (new ai.json `mhw.chances`); Paolumu's inflated mesh was never shipped (now a draw-mask state mesh:
`mhw_extract.STATE_MASKS` + TAE 233 events from `build_mhw_enemy.state_mesh_events`); rage for all 19 is a one-time
second phase at 70 % HP with MHW's attack multiplier (`tools/mhw/mhw_rage.py`, SpEffect 99990700+). Paolumu + Radobaan
rebuilt, DLL rebuilt, regulation reinstalled (seed 201030), CTest 9/9, preflight passes. Lab-recording gaps listed there.

**2026-11-16 (Claude) DS1 planned roster built + integrated; owner said build only, no testing.**
Read the "2026-11-16 roster import" section of `DS1_OPTIMIZATION_PROGRESS.md`. 17 new DS1 imports installed
(c9523-c9540: Kalameet, Pinwheel, Quelaag, Sanctuary Guardian, Four Kings, Gwyndolin, Seath, Bonewheel, Skeleton
Beast, Mushroom Parent/Child, Armored Tusk, Giant Skeleton, Hydra, Humanity Phantom, Serpent Soldier/Mage) via
`tools/ds1/install_staged.py`; Kalameet/Pinwheel/Quelaag/Guardian agent-tested, the rest untested. Havel not done
(multipart c0000). Owner-delegated integration: roles in `encounter_rework.json` role_overrides; four new night
designs (Sanctuary Guardians duo N1, Witch and Dragon N1, The Four Kings N2, Archives of Anor Londo N2) in
night_encounters.json (planning, like all night designs); daytime themes darkroot_basin + sens_fortress added and
crypt_spectres extended, installed seed 201030 (receipt daytime-201030-20261116-134914), preflight passes.

**2026-11-16 (Claude, overnight) RoR2 effects: scene depth + source shaders.**
Read the "2026-11-15/16 overnight" section of `docs/ROR2_SOURCE_RUNTIME_PLAN.md` (fixes 18-26). The effect pass now
reads Nightreign's scene depth (hooks at DLL start; effects occluded by bodies / terrain; lab `ror2depth on|off`),
ports Cloud Intersection Remap and Deferred Standard FRESNEL_EMISSION from the decompiled shaders, lights the
deferred smoke with the effects' own lights, uses RoR2 particle gravity (-30) and floor collision, aims the Elder
Lemurian's flame breath, puts hit effects on the body surface, and fixes per-config dummy tracks never loading.
Later the same night (fixes 27-30): per-vertex effect lighting on lit meshes (+ back-face culling of lit mesh
particles), renderer pivot + 3D start size (162 / 122 systems: RoR2 starbursts drew as flat discs), and
animation-event effects (AnimationEvents.CreateEffect prefabs were dropped: the Parent's slam had no impact).
All 23 effect worlds re-exported + installed; parent / golem / brother / brotherhurt / falsesonboss / grandparent /
lemurianbruiser rebuilt; regulation reinstalled (seed 201030, 858 choices); DLL rebuilt; CTest 9/9. Agent-checked
in game against new RefLab captures (muted, own sessions closed). Slow-motion screenshots:
`tools/ror2/slow_burst.sh <id>`; shader disassembly: `tools/ror2/shader_disasm.py <material>`.

**2026-11-15 (Claude) RoR2 perfection pass after the owner's test; mostly installed, final re-sweep pending.**
Read the last section of `docs/ROR2_SOURCE_RUNTIME_PLAN.md`. Owner: effects in the wrong place / size, attacks
not landing / aimed wrong, Lemurian rubberbanding. Root causes fixed: dummies measured in a mismatched prefab pose
(mouths 0.6-1.3 m off, Grandparent palms 2.8 m), gesture-over-run composites drifting a stride ahead, effect scale
ignoring Unity scalingMode, Addressables GUID state fields unresolved, per-chain effect duplication. New systems:
RoR2 CharacterMotor via the Havok proxy hook (`arena2d::SetNpcVelocity`), RoR2 hit runtime (roster
`source_attacks`, ror2.json step `hits`) delivered by the new `minecraft.impact_ror2` host (c8518). All 22 + host
rebuilt, regulation reinstalled (seed 201030, 858 choices), CTest 9/9; sweep 2 showed every strike damaging. DLL
fixes for aim parallax / aim confirmation / obstruction are built but not re-swept. Agent testing allowed this
session when the owner is not playing. Evening (after owner check: projectiles misplaced / missing, damage with
nothing visible): effect worlds re-exported with hit ghosts / hit / blast effects, MeshRenderer + TrailRenderer +
lit (Deferred Standard) mesh and mesh-particle drawing, ghost liveness / DestroyOnTimer, 3D particle rotation, RoR2
hitEffectPrefab on strikes. Compared against RefLab captures (tools/reflab/ror2/fxcap.py); agent hit screenshots via
tools/ror2/hit_shots.sh. All rebuilt + reinstalled (seed 201030), CTest 9/9, HK validate_encounters passes.

**2026-11-13 (Claude) RoR2 effects rebuilt on RoR2's own systems; ready for owner test.**
Read the last section of `docs/ROR2_SOURCE_RUNTIME_PLAN.md`. All 22 RoR2 effect
characters (`source_fx` in `data/ror2_roster.json`) run their effect prefabs on
the shared Unity runtime (src/hk ParticleSystem, LineRenderer, RoR2 Tracer /
OmniEffect ports) and draw through a D3D12 world pass with Hopoo's Cloud Remap
and Opaque Cloud Remap shaders decompiled from the owner's RoR2 install
(`src/lab/ror2_fx.*`, `platform/d3d12_overlay.cpp`); no FXR. Unity's
maxParticleSize clamp applied. Projectile ghosts fly their native bullet's
motion (all 99 events linked); hit delivery stays native by design. False Son
stays PARTIAL (`lab_partial`). Regulation reinstalled (seed 201030), DLL
rebuilt, CTest 9/9; all 22 agent-checked in game (muted, closed after).

**2026-11-13 (Claude) Silksong: all ten bosses installed, ready for owner test.**
Read the latest section of `SILKSONG_IMPORT_PROGRESS.md`. Seth, Lost Lace,
Widow, Cogwork Dancers, Karmelita, Last Judge, Trobbio, Moorwing, Savage
Beastfly and Grand Mother Silk complete in HkSim with 0 warnings and are
installed (Lab -> Hollow Knight tab, "(Silksong)"). Runtime gained Unity tag
ids, PlayMaker cast variables, Mecanim clip events, deferred component build
for Silksong scene loads. Regulation reinstalled preserving seed 201030 (858
choices); DLL rebuilt; CTest 9/9, validators and preflight pass; 15 HK fights
unchanged. Agent in-game check of GMS/Beastfly/Moorwing passed (muted).
Next task from the owner: rebuild the RoR2 roster on its own systems.

**2026-11-12 (Claude) Silksong import: Seth installed and agent-tested in game.**
Read `SILKSONG_IMPORT_PROGRESS.md`. Silksong runs on the shared HK source
runtime with a Silksong-only action registry (`World::silksong`), Hornet's own
wound FSM on the hero stand-in, and keys `silksong_<key>` through the HK arena
tooling. Seth: Lab -> Hollow Knight tab -> "Seth (Silksong)". Other nine bosses
exported, not yet simulated/installed. Regulation reinstalled preserving seed
201030 (858 choices). All 15 HK fights still complete offline with 0 warnings.

**2026-11-11 Hollow Knight owner-playtest repairs installed.**
Read the latest section of `HOLLOW_KNIGHT_OVERNIGHT_PROGRESS.md`.
Owner rejected percentage/mask health conversion: source damage now costs a
fixed 180 native HP per mask unit (two units = 360); health upgrades help.
All 56 receivers have native status immunity. Twenty-five private c8440-c8464
models supply real measured Havok weapon receivers mapped to Master. The old
proxy idle disabled hurtboxes (TAE action 39); that flag is removed, retaining
map/body noncollision and no gravity. NPC movement dimensions alone are not
weapon hurtboxes. Contact is captured before projectile/hitter callbacks.
Nosk's disappearing adds were an incorrect AutoRecycleSelf enum: level unload
is 2, audio completion is 3. Scenery is anchored vertically, foreground and
Godseeker are in the native backdrop, Hornet's mesh emitter uses its source
Plane geometry, and Nosk enters inside the main deck. Executor skill movement
does not clear the sky arena or permanently change its coordinate frame.
Watcher/Sisters budgets use all seven Balancer bodies: 10,080 native fight HP.
All 15 source simulations complete with zero warnings; nine CTest checks,
native receiver audits, asset validation and launch preflight pass. Owner
closed Nightreign and retains gameplay testing. No agent game launch. Receipts:
`extracted/hollow_knight/build/20261111-145932-query/`,
`extracted/hollow_knight/build/20261111-152156-owner-install/`, and native
`extracted/poopreign/native_package/balance-20261111-151131/` (858 choices,
seed 201030 preserved). Live validation of the reported interactions is pending.

**2026-11-10 Hollow Knight repairs installed for owner testing.**
Read the latest section of `HOLLOW_KNIGHT_OVERNIGHT_PROGRESS.md`.
Movement turns with A/D or left-stick X. Source Knight hurt geometry, source
mask damage, 56 measured native hurt profiles and 29 source-driven native
terrain controls cover all 15 arenas. Sisters/Nosk have physical floor gaps,
and Radiance begins on its opening floor with source platform activation.
All 15 source simulations complete with zero warnings. Native weapon-query
capsules still require live checks against pose-dependent source shapes.
The owner explicitly chose to do gameplay testing and asked to be told when
the package is ready. No agent game launch. Installed receipts are listed in
the progress file. Perfect parity is pending the owner's live tests.

**2026-11-10 (Codex) expedition playtest fixes installed.**
Seed 201030 receipt `extracted/poopreign/native_package/daytime-201030-20261110-193845/`.
Flask churches use their native map and events. Daytime boss replacement keeps
native grace, quest and reward hooks, and retires only the replaced boss's
completion, music and HUD calls. Readiness belongs to the individual actor.
Daytime group bars use nearby members and native readiness, and close enemies
can engage from any direction. The 50-Fuling and 50-Taurus fights each have one
imported layout. In the native placement table, 589 duplicate copies use
another existing variation of the same piece. Reused pieces with a single
compatible variation use their vanilla encounters. No expedition Automatons
until the invasion system. The remaining 20 experimental placements are in
`docs/Nightreign_Vanilla_Scaling.csv`. Asset validation, launch preflight, eight
CTest checks and binary audits passed. Live retest pending.

**Weapon direction agreed.** Wielded weapons provide active buffs. The owner
will design separately collected stackable passive items. Brainstorming includes
Monster Hunter weapons, the Valheim Abyssal Harpoon and TUNG's nail bat.

**2026-11-10 (Codex) vanilla matchup scaling and spawn tests installed.**
Read `tools/scaling/README.md` and `docs/Nightreign_Vanilla_Scaling.csv`.
478 identities have visual/moveset pairings. 321 have applied scaling,
including the 35 active Automatons, seven archived Automaton stat rows and
15 Hollow Knight arenas. 157 prospective identities have prepared targets.
Phase-count HP budgets use native health pools and count carried pools once.
TUNG is 1 base HP. Granny keeps 46,134 effective HP and 900 authored damage.
Seed 201030 has 55 dedicated daytime test placements for 18 experimental
imports, solo Capra, Granny and the 35 active Automatons. False Son and original
Morgott are back in the Lab as PARTIAL. The CSV lists test piece, slot and
coordinates. Existing Night and Nightlord encounter choices are used with the
new stats. Receipt `extracted/poopreign/native_package/daytime-201030-20261110-175140/`.
Launch preflight, asset validation and eight CTest checks pass. Four existing
Python Nightlord workbook/count checks still fail. No game launched.

Read this first. Written 2026-10-12 when the owner switched from Claude Code to Codex for a while. It summarises where
the whole project stands, the rules that are not negotiable, and where each detailed progress file lives.

**2026-11-09 latest (Codex) completed owner workbook applied; castle strength fixed:**
Read `docs/PLACEMENT_REVIEW_APPLIED.md`. Owner's `suggested` means the visible
suggested POI types; `suggested add cathedral` and case/slash variants normalize
without rewriting raw text. Runtime restrictions: `poi_placement_rules.json` /
`tools/poopreign/placement_rules.py`. Raw cells/notes: `spawn_review_choices.json`.
All original cells/notes preserved; backup `backups/placement_acceptance_20261109_170142/`.
Workbook now has **26 imported group/castle rows** (after fire split), 99 vanilla
setups, 44 unchanged Night review rows; Applied placements and Castle slot roles
show the resolved rules. Blank Night/vanilla choices retain existing behavior.
**Castle guards now follow original slot strength:** common, knight (Banished
Knight/Elder Lion), heavy (Troll c4600 / Crucible Knight c2500). Evokers only in
heavy spots, max one per alternative layout; Fire Witch/Judicator/Mimic also
capped. Themes lacking common troops retain original native foot soldiers.
Seed 201030's MC castle goes from 36 Evokers across alternatives to **two total**,
one in Troll layout and one in alternate Crucible layout; none in ordinary slots.
All castle pieces use the shared castle preset roll. Owner's explicit leaders:
Frozen Court->Pontiff, royal court->Aldrich, fallen knights->Dragonslayer Armour.
Minecraft/Ashina remain independent elite field choices without those bound
leaders. Shared native boss pieces use that preset wherever reused by the game.
**Notes applied:** Sif removed from forest association, preserved as unassigned
held source; Elder remains. Fiery pool split: DS1 Taurus guards -> Firesage (still
content-held) OR exact 50-Taurus Demon Ruins recipe; RoR2 Lemurian/Imp/Wisps ->
Elder Lemurian boss, excluded from this fire guard roster. Source recipes retained;
50-Taurus no longer also a separate unrelated global rare vote. Fire row had no
placement choice: DS1 defaults to original suggested ruins/fort; new RoR2 group
defaults ruins/roaming, explicitly marked defaults in workbook. Cathedral/roaming
additions, Major-ruins-only Petrichor elders and four explicit woodland types applied.
Installed receipt `extracted/poopreign/native_package/daytime-201030-20261109-171330/`:
86 map/event pairs, 1,614 records; 1,698 replaced parts, 4,625 intentionally native
supported parts, zero unexplained gaps. All 478 night/final records, 36 binary
map/event pairs and 518 actor rows unchanged. Shifting Earth stays vanilla;
approach proposals remain review-only. 110 Python checks, all six real castle
scenarios, two seed audits (201030/17), installed-choice reproduction and launch
preflight pass. No game launch, DLL rebuild or source import changes in this pass.

**2026-11-09 earlier (Codex) placement review, small approaches and perception fix:**
Owner wants to assign each grouping to POI/encampment types. Give them
`docs/Nightreign_Enemy_Placement_Review.xlsx`: 25 imported theme/castle rows,
99 vanilla setups (89 POI variants + seven roaming + three castle layouts),
44 Night approach proposals covering 52 boss identities. Yellow POI-type cells
support dropdowns or comma-separated types; notes and Night lineup/count/decision
cells round-trip exactly. Blank keeps current placement. Review helper:
`tools/poopreign/spawn_review_workbook.py export [--refresh]` / `import`.
Import writes planning choices ONLY; it does not activate them. Workflow:
`docs/SPAWN_REVIEW_WORKFLOW.md`; readable list `docs/ENEMY_PLACEMENT_REVIEW.md`.
New approaches are explicit **2–4 total actors** each, stored in
`data/poopreign/night_approach_proposals.json` and mirrored into draft night plans.
Original boss stages, HP, holds and owner notes remain. Margit's native approach
is retained; its three-soldier review suggestion is optional, not activated.
**Looking Glass phantoms are fight-only shield summons**: removed from crypt
roster, universal lotteries and all draft approaches; source/helper dependencies
remain. All 26 old standalone phantom placements are gone from installed maps.
**Perception/HUD fixes installed**, seed 201030; DLL rebuilt, receipt
`extracted/poopreign/native_package/daytime-201030-20261109-154611/`.
Old omnidirectional 30 m AI / 25 m HUD / 60 m damaged/retention HUD replaced by
12 m acquisition cap (original native template eye distance may shorten), 120-deg
forward cone, 0.25 s sight delay, 5 m height gate, immediate close-contact/hit
retaliation, and 4 s escape timeout around 20 m. New world engagement receipt
SpEffect 99991003 gates bars: show at 10–12 m typical / 20 m damaged, hide at 24 m
or disengagement. No custom LOS raycast is claimed. Arena bosses retain arena
aggression; native scripted HUD contracts stay native. Existing night/final
content (478 records, 36 binary map/event pairs, 518 actor NPC rows) unchanged;
global world-awareness also affects ordinary wave actors. New Night lineups and
placement choices remain review-only. Shifting Earth stays vanilla.
102 Python + eight CTest checks pass, native binary/regulation checks pass,
seed 201030 reproduces installed picks, launch preflight passes. No game launched.
Backup including prior DLL: `backups/spawn_review_20261109_153317/`.

**2026-11-09 earlier (Codex) all eight POI decisions resolved and installed:**
Read `docs/POI_LEADER_CHOICES.md`. Source: `data/poopreign/poi_leaders.json`;
compiler variants: `tools/poopreign/poi_leaders.py`. Deep cult promotes Massive
Giant Slave out of guards into its leader. Endermen have three elite leaders at
1.5x HP (1,500 base; ordinary source remains 1,000). **Pontiff/Frozen Court is
CASTLE-ONLY**, explicitly confirmed; Pontiff joins independent castle elite
leaders without changing his Night 1 design. Fuling camp uses the existing exact
50-Fuling Silly Goblin Time recipe/formation/rating, replacing its separate
unrelated global rare vote; the 500-Fuling Nightlord is unchanged. Minecraft
settlement guards are Pillager/Vindicator only; leader is exactly one Evoker and
one Ravager, with source Vex summons. Iron Golems stay out of settlement guards
but remain approved castle guards; Overworld leader is three Iron Golems.
Petrichor swarm leader is Beetle Queen; her field role remains. Void Incursion is
removed from daytime themes, not deleted from source/night content.
Owner confirmed all numeric counts/HP. There are **20 roster rows: 19 POI themes
and one castle-only Frozen Court reference; zero unresolved choices**. Workbook
has exact chat notes, Owner leader recipes and Removed themes sheets. Old workbook
and planning data backed up in `backups/poi_leaders_20261109_133901/`.
Existing global boss-review rows/notes are byte-for-byte unchanged; these are
local leader recipes, not new global role votes. Legacy content/Granny HP holds
remain. Multi-body leaders use full native group/HUD/completion contracts and
are rejected by single-actor script adapters.
**Installed seed 201030**, receipt:
`extracted/poopreign/native_package/daytime-201030-20261109-134723/`.
123 map/event pairs, 2,631 records; 2,750 source parts replaced, 3,573 intentionally
native supported parts, zero unexplained supported gaps. All 478 Night/Nightlord
records, 36 binary map/event pairs and 518 actor NPC rows remain unchanged.
Shifting Earth/changed-world maps remain vanilla. 92 focused Python tests and
real-template scenarios for all six new POI recipes pass; native binary/HUD
round trips, regulation preservation and launch preflight pass. No game launched,
no DLL rebuild or source-game import changes. Use the daytime migration wrapper.

**2026-11-09 earlier (Codex) daytime theme system installed:** Owner approved
castle options 1/2/4/5/6 plus all existing vanilla castle and POI setups. Read
`docs/WORLD_ENEMY_SPAWNING.md`. **Installed seed 201030** now selects coherent
site rosters with their reviewed POI leaders, retains whole vanilla compositions
as options, and ignores ratings for ordinary guards/accepted POI roles. Castle
leaders are independent reviewed elite field bosses; normal/elite candidates
split at rating 6.5 (normal 1..<6.5, elite 6.5..10). Three castle layouts and the
central world tile share one guard theme roll; this seed uses Minecraft mansion
(147 guard slots across alternative layouts/world tile, not simultaneous actors).
Chained Ogre has a castle-only guard alias while retaining its POI-leader role.
Unapproved castle option 3 remains excluded; its previous ordinary POI pool is
unchanged. Eight unresolved boss-or-bossless groups and existing source holds
remain held; Granny's weaker POI HP variant still needs authoring.
**Night 1/2, waves and Nightlord are deferred:** all 478 existing encounter records,
36 map/event pairs (binary copies), 518 actor NPC rows, HUD names and controller
helper contracts preserved. No new night designs activated. **Shifting Earth
and changed-world variants are vanilla**, conservatively including Forsaken
Hollows world variants and dedicated Rotted Woods pieces; shared base POI pieces
can still carry their themes outside those authored maps. Global rare TUNG and
explicit authored rare POI recipes retain their separate rolls/contracts.
Receipt: `extracted/poopreign/native_package/daytime-201030-20261109-124835/`.
121 map/event pairs total (85 daytime + 36 preserved); 2,565 encounter records;
coverage: 2,682 replaced placements, 3,641 intentionally native supported slots,
zero unexplained supported gaps. Regulation append preserved all 18,269 existing
rows and 250 untouched entries. 83 focused Python checks pass; all five imported
castle themes plus vanilla exercised on real castle templates. Launch preflight
passes after install. In-memory seed audits 201030/17 pass; regenerating 201030
reproduces all installed choices exactly. No game launched, DLL/source imports
unchanged. Use
`tools/poopreign/build_world_spawns.py [--seed N] --install` to regenerate daytime
choices while retaining nights; the historical full-universal rebuild changes
nights and is not this workflow. Planning workbook/data `runtime_enabled: false`
labels are authoring snapshots; installed activation evidence is the manifest's
`world_spawns` receipt. Owner workbooks and their exact notes were not rewritten.

**2026-11-08 latest (Codex) owner POI consolidation and boss corrections:**
Supersedes the strict source-area grouping and counts below. POI workbook now has
**21 broader theme pools (was 67), eight needing boss/encampment choices (was 42)**;
all 26 selected POI boss identities remain covered. Owner authorized compatible
cross-game sharing: Rotten/Bonemass use one Draugr/swamp pool; Burg/Parish/asylum
troops and both Ogres share one garrison; Minecraft village/mansion merged.
Long-arm Centipede, Crystal Lizard and Angel Pilgrim become pre-night reserves;
Endermen/Void Jailer retain one-type themes. Bossless dropdown and exact notes
round-trip unchanged. Source holds and per-boss requirements remain (Capra needs
two source dogs; that does not block Granny in their shared pool).
**Putrescent Knight, Commander Gaius, God-Devouring Serpent = FIELD BOSSES;
Margit = existing vanilla NIGHT 1**, no imported duplicate. Five relevant review
rows corrected at owner's request; unrelated choices/notes preserved. Persistent
`review.role_overrides` in `encounter_rework.json` survives reimport. Serpent's
body aliases its complete selected encounter; imported Margit aliases native
`native.encounter.5ab75ed06e85`. Night workbook now 52 identities / 44 rows:
18 Night 1 (includes retained vanilla Margit), 26 Night 2. Native Margit approach,
health, scripting and HUD retained; do not compile another lottery vote.
Placement exceptions: `data/poopreign/enemy_placement_exceptions.json`.
Revised workbook/data/docs: `docs/POI_GROUP_WORKFLOW.md`.
Original workbooks/data backed up in `backups/poi_theme_revision_20261108_203620/`.
Planning changes only; no build/install/game launch. Runtime grouping migration
remains pending; do not claim the new pools or corrected roles are installed.
Verification: 37 existing night-health/rare-policy/universal checks pass. Real-data
review smoke checks cover all 26 POI bosses, eight choice rows, exact note
round-trips, persistent corrected roles, native-only Margit, and preservation of
every unrelated boss-review row and every existing night-workbook row.

**2026-11-08 earlier (Codex) POI roster review + global rare TUNG:**
`docs/Nightreign_POI_Enemy_Groups.xlsx` / `docs/POI_ENEMY_GROUPS.md` now list 67
source-area families and all 26 selected POI boss identities. **Needs a boss**
contains 42 unmatched families (37 with available enemies, five future/held).
Owner will author missing leaders and can instead choose **Bossless encampment**;
that resolves the choice and requires no boss. Yellow columns preserve the
placement decision, boss idea and exact notes. **Bosses needing mobs** is a
different gap: leader chosen, source guard roster missing. Do not pad families
with unrelated enemies or field/night-only bosses. MHW has no selected POI boss
or imported small-monster roster; HD2 excluded; unfilled vanilla stays separate.
Workflow: `docs/POI_GROUP_WORKFLOW.md`; export/import:
`tools/poopreign/poi_group_workbook.py`; specs: `poi_group_specs.py`;
data: `data/poopreign/poi_groups.json` / `poi_group_choices.json`.
**TUNG latest owner preference overrides its old favorite/common weight:** global
super-rare enemy, no regular theme family, never a POI boss. Separate tunable
1/10,000 roll per compatible ordinary enemy slot across any area/game/theme;
`data/poopreign/rare_enemies.json` / `rare_enemies.py` and native compiler.
Normal draws exclude it, rating bands do not block the rare roll, source/geometry
constraints and explicit authored counts remain. One base HP and first-hit swap
retained. Group rosters are not installed; rare-roll source is ready for the next
native package generation. No build/install/game launch in this grouping pass.

**2026-11-08 (Codex) health-led nights + scaling correction:** Owner requested weak
night bosses become duos, with health weighted above source progression. Read
`docs/NIGHT_ENCOUNTER_DESIGNS.md` and `docs/Nightreign_Night_Encounters.xlsx`:
51 unique selected bosses -> 17 Night 1 + 26 Night 2 designs, eight duo designs
(including existing Ornstein/Smough), five explicit content/phase holds.
Gwyn + Manus is Night 2; source holds remain. Ratings: 70% corrected known fight
HP, 20% source-progression reference, 10% independent editorial mechanics.
Shared-HP phases counted once; declared permanent HP effects included; native
stat variants are alternatives. Proposed night-only HP caps 10k/18k are DATA ONLY.
**Installed stat fix:** generic inherited 7740 template x1.58 HP/x1.5 attack is
removed for affected imports; genuine ER source-area/DLC effects preserved.
TUNG is 1 base HP (shared-NPC alias override fixed); lethal first-hit replacement
is retained. HD2's 35 existing stat records unchanged. Reapplied exact existing
native plan: all 6,191 choices, seed 201030 and final DLC Exam preserved, launch
preflight passes. Receipt: `extracted/poopreign/native_package/balance-20261108-173647/`.
No game launched; DLL unchanged. Original owner selection workbook preserved.
New night designs/waves/caps are not activated; full pool/area migration remains
separate. Do not mistake the stat-fix install for installation of the new designs.

**Concurrent importer note (after the stat-fix preflight passed):** two external
`build_mhw_enemy.py` jobs continued rebuilding MHW. Later Radobaan/Fatalis/catalog
edits invalidated the installed registry hashes again. Do not claim the current
launch preflight still passes without rerunning it after that importer finishes.
The owner was asked who owns its final regulation/native reinstall; do not
overwrite or rehash another active importer's partially built files. Stat-fix
receipt remains valid for its installation time; the night designs are separate.

**2026-11-08 (Codex) owner encounter-organization revision:** Read
`docs/ENCOUNTER_REWORK.md`. New planning groups: Night 1 (enemies then boss),
Night 2 (enemies then boss), Nightlord, field boss, POI boss with source-area enemy
groups. **Elden Ring + DLC + Nightreign count as one game.** Include MHW, exclude
HD2. Keep existing enemy spawn locations; group by game then original area/biome,
without equalizing group sizes/variety. **Owner review is complete:** 60 Nightboss,
47 Field boss, 24 POI boss selections. **Unfilled imports become enemies (48);
unfilled vanilla entries retain their role/placement (112).** Origin, not the
merged ER/NR game label, determines which blank rule applies. Ignore ratings for
enemy grouping and accepted roles; use them only for unspecified night tiers. Workbook:
`docs/Nightreign_Boss_Field_Review.xlsx`; plain list: `docs/BOSS_FIELD_REVIEW.md`;
export/import: `tools/poopreign/boss_review.py`. Policy/choices:
`data/poopreign/encounter_rework.json`. Workbook review now lets the owner choose
**Nightboss / Field boss / POI boss** and write **Encounter notes**; these choices
override ratings. Nightboss does not imply a specific night unless notes say so.
Raw choices/notes and effective roles are in `review.boss_choices` and
`review.resolved_choices`. Read `docs/ENCOUNTER_REVIEW_RESULTS.md` for multi-role
requests, Artorias's native-version preference, Nameless King's phase duplicate,
duos/summons, and Granny's weaker POI variant. The owner workbook is preserved.
Existing authored recipes, technical/content holds and stat scaling are preserved. Planning only:
runtime pools and installed package have not been migrated.

**Final wrap-up requested by owner:** Stop new imports; save remaining work for
later. 44/58 lab tests now available: 32 complete contracts + 12 experimental PARTIAL
imports; 14 explicit blockers. Nito c9522 basic model/melee/audio/death/respawn
passed a controlled offline check; original shroud, spells and skeleton encounter
are still missing. Nito stays PARTIAL, outside native expedition selection.
Optional-helper cleanup DLL built; six CTest checks pass. Owner closed the game
again; agent-owned Nito test session was closed. Restore native seed 201030 after
Nito's combined-regulation append; run launch preflight before final handback.
Full current state: final section of `docs/NIGHTLORD_PLAYTEST_REVISION.md`.

**2026-11-07 midday (Claude) HD2 lock-in pass after the owner's test ("lasers look awful", awkward movement, models off):** bolts are now native Bullets carrying FXR rebuilt from HD2's own thruster particle data (`tools/hd2/hd2_fx.py`, `hd2_fxr.mjs`; glow + bloom + light + impacts + muzzle flashes), fired from the real muzzle on fire variants of the aim/walk clips so bots shoot on the move; `hd2_ai.cpp` weapon state machine + held movement intents with hysteresis; material bake ports HD2's lut.frag. All 14 rebuilt/installed, regulation cycle (seed 201030); same afternoon: native grenades / flares / Rocket Devastator rockets / Jet Brigade leaps + jetpack explosions, turn-in-place, bot-drop arrivals, metallic maps, eye glow, shield, offline simulator `Hd2Sim` (CTest 8/8). NOT tested in game. Read `HD2_IMPORT_PROGRESS.md` "lock in" and the rounds after it.

**2026-11-07 night (Claude, owner asleep) HELLDIVERS 2 import started:** own Stingray readers + the game's entity data (`tools/hd2/`, `HD2_IMPORT_PROGRESS.md`); **14 Automatons installed (c6800-c6813: Trooper family, Devastators, Berserker, Hulks, Scout Strider)** with a new DLL controller type `hd2` (`src/lab/hd2_ai.*`: HD2 AI states, burst fire / magazine, grenades, flare bot drops, damage zones). Regulation cycle (seed 201030), validator, CTest 7/7. Not tested in game (owner's go). **Never launch HELLDIVERS 2** (online + GameGuard); ids c6800-c6899.

**2026-11-06 evening (Claude, owner away)**: MHW second/third round installed (shell breaths / beams, Vaal scarlet rot, lunges scaled to the target, flight fixes, 17/19 music, lab retry pass -> all 17 rebuilt; Leshen blocked: its quest copy never animates). **Vanilla Nightlords now usable in the owner's custom designs** (native bodies, arena scripting not carried): `docs/NIGHTLORD_ADAPTERS_PLAN.md`; DLC Straghess / Balancers added 2026-11-07 (the DLC IS installed; `NrTool list` hides dlc01 paths, extract by path), 50/59 designs ready. Regulation cycle (seed 201030), validator, CTest 7/7. Nothing committed, not tested in game.

**2026-11-06 afternoon (Claude) MHW import-wide fixes from the owner's test of all 19:** MHW's own attack collision (.col + timeline 0x38FF82EA, `tools/mhw/mhw_col.py`) replaces estimated hit windows; roar / wind / tremor 0 damage; engine modes (DLL `mhw.modes`: Jyuratodus mud anywhere, Paolumu balloon) and an out-of-reach guard; mesh / hair / eye fixes; MHW music source (`tools/mhw/mhw_music.py`, 8 own themes). All 19 rebuilt + installed, regulation cycle done (seed 201030), validator passes, CTest 7/7. Not re-tested in game. Open list: `MHW_IMPORT_PROGRESS.md` "Owner test 2026-11-06".

**2026-11-06 overnight (Claude) MHW roster:** the lab batch recorded 16 of 17 (Leshen frozen in its only quest); all
16 + Barioth's fixes are DRAFTED (`tools/mhw/mhw_autocfg.py`), installed (c6702-c6719), offline-simulated and
spawn-tested in game (all spawn, think tables run). Regulation cycle redone (seed 201030; the new monsters joined the
universal pool), validator passes, CTest 7/7. Open: retry pass for empty recordings, Leshen, Tobi-Kadachi's walk.
Read `MHW_IMPORT_PROGRESS.md` "Overnight lab batch".

**2026-11-05 later (Claude) MHW roster (20 monsters, owner list):** Deviljho finished in think mode (installed,
not tested in game). The other 17 (Great Jagras ... Barioth, dst c6702-c6719, `tools/mhw/mhw_roster.py`) are prepared
offline; each still needs ONE reference-lab recording (MHW's action -> motion link is in the encrypted exe), which
launches MHW: `tools/mhw/reflab/record_roster.py` (owner's go only, unattended ~5 h). Read `MHW_IMPORT_PROGRESS.md`
"Roster import". Regulation cycle done again (seed 201030, validator passes), DLL rebuilt, CTest 7/7.

**2026-11-05 (Claude) MHW Rathalos v8 = MHW's own AI:** Rathalos's `.thk` think tables run in the DLL
(`src/lab/mhw_think.cpp`, ai.json `mhw`), with MHW's flinch / part break / rage / stamina systems; a Nightreign poise
break plays MHW's topple. Read `docs/MHW_MONSTER_AI.md` and `MHW_IMPORT_PROGRESS.md` "Rathalos v8". Graph forced slots
are full (110/110). Regulation rebuilt and native package reinstalled (seed 201030, same forced fights; validator
passes). Owner asked for **no agent game testing** until further notice; owner tests.

**2026-11-02 latest owner play-test revision:** Read
`docs/NIGHTLORD_PLAYTEST_REVISION.md`. Owner reported Nightreign closed and Claude
stopped, authorizing builds/installation and controlled offline checks. 58 authored
designs: 48 final, 6 Night 2, 2 Night 1, 2 rare POI. 41 lab graphs ready (32 complete
contracts, 9 existing PARTIAL DS1 experimental tests), 17 explicit content holds.
Goblin Party live-checked 500 Fulings + 9 fixed Tungs; second wave AI works. Native
debug pool 76 -> 256 with completed-family slot recycling; 150-body Granny Party and
128-demon frontier passed live. Sif relocated c5210->c9521; native Dancing Lion
restored. DS3 Stray Demon and distinct original-AI Margit added and combat-checked.
MHW/Rathalos files untouched. All agent-owned test games closed; native final
activation remains off pending expedition gameplay/completion checks. Older
running-game/setup-only statements below are historical for this work.

**2026-11-02 owner gameplay fixes / running-game continuation (latest):** owner
delegated unspecified Nightlord counts/timing and explicitly asked to continue
preparation while Nightreign runs and Claude works on Rathalos. Do not interrupt
that session or touch MHW files. Taurus source-map ledge clips 3008/3009 are
disabled in `bosses/DarkSouls1/TaurusDemon/ai.json`. Shared regulation builder now
enforces one hostile faction, NPC friendlyTarget=0 and Bullet isHitBothTeam=0 on
full/append/targeted builds. See `docs/ENEMY_COMBAT_POLICY.md`.
All 50 custom designs now have explicit counts/timing; **24 lab graphs ready**
(16 complete contracts, 8 experimental existing PARTIAL imports; native admission
unchanged), 26 named content/mechanic/collision holds. **All 16 complete-contract
native previews passed map/event/message round trips**, including Performance
Test's 448 reserved source actors. Entry conditions inline into start events to
save persistent flags. No DLL build, live mod installation, game launch/control
in this continuation. Native activation remains off. Sif shadows native c5210
(Dancing Lion), so Lion fights are blocked until private-slot relocation.
84 focused Python checks and the existing NightlordPreviewTests executable pass;
the small lab warning-text source change awaits a later DLL build.
Read `docs/NIGHTLORD_IMPLEMENTATION_STATUS.md` and
`docs/NIGHTLORD_ENCOUNTER_CHOICES.md`; refresh lab data/workbook after imports.

**2026-11-02 Nightlord spawn-list testing (latest):** F1 -> Boss Lab -> Nightlords
now lists all 50 custom designs, with Spawn / Stop and selected-entry F2 / F3.
Separate lab preview runtime consumes exported shared choreography; genuine
death observations, branch siblings, source successors, full waves and per-phase
bars supported. Batch AI waits until all requested roots are created. No native
expedition completion flags/rewards are written by this test mode. Refresh test
data using `tools/poopreign/nightlord_lab.py`, then F12. Demon Ruins is currently
ready; other 49 show actual import/count/timing blockers. DLL built, six CTest
checks pass; no game launched. Native final gameplay/installation still pending.

**2026-11-02 custom Nightlord implementation (latest):** owner requested real
systems plus shared bars for simultaneous bosses and fresh secret bars for each
gauntlet phase. Native graph/final-arena/HUD/menu/completion systems now exist in
`tools/poopreign/nightlord_graph.py`, `nightlord_native.py`, `native_encounters.py`
and the DLL native bridge. DLL built; 5 CTest checks and custom/native/universal/
preflight checks pass. Real Demon Ruins final preview (50 Taurus Demons) passed
MSB/EMEVD round trips; 49 other approved designs remain on actor/count/timing
holds. **Not installed or gameplay-verified; custom activation remains off.**
No game launched, no regulation build or mod installation in this implementation
pass. This supersedes earlier setup-only/no-testing/adapter-absent statements for
the custom systems; vanilla Nightlord general-roster adapters remain pending.
Read `docs/CUSTOM_NIGHTLORDS.md` and `docs/NIGHTLORD_IMPLEMENTATION_STATUS.md`.

**2026-11-02 approved ideas -> final Nightlords:** owner requested the accepted v8
workbook ideas become final fights. `docs/Nightreign_Custom_Nightlords.xlsx` and
`data/poopreign/custom_nightlords.json` now hold **50 APPROVED designs**: all 49
APPROVED/SELECTED Night Boss ideas plus approved Demon Ruins. Source workbook is
unchanged; full source rows/recipes, unknown counts, branching/repeat rules and
original ratings are preserved. New scores cap at 10. Legacy source IDs are
archived outside selectable entries and reserved by the metadata generator and
universal Night selector; these ideas no longer belong to ordinary Night/POI
selection. Other Night 1/2/POI entries stay separate. This supersedes the earlier
empty-design/unchanged-Night-planning statements below. **None are playable yet:**
custom activation stays off, zero runtime entries, final arena/menu/completion
adapter missing. No tests/builds/game launches/installation. See
`docs/CUSTOM_NIGHTLORDS.md` for transfer details and backups.

**2026-11-02 final Nightlord design policy:** read `docs/CUSTOM_NIGHTLORDS.md`.
Owner will author ALL final/day-3 fights in the separate
`docs/Nightreign_Custom_Nightlords.xlsx`; reserved pool `custom_nightlord`, empty,
custom-only, no vanilla fallback. Vanilla Nightlords instead have 18 rated
complete-fight planning entries in the GENERAL BOSS roster
(`data/poopreign/vanilla_nightlord_bosses.json`), disabled pending full adapters.
Night 1/2 are separate and unchanged. Custom activation stays off until a real
final-arena/menu/completion adapter exists; compiler/preflight refusal is prepared.
All 1,042 current catalog identities have numeric ratings, but unknown/support
reference scores and incomplete imports remain on explicit integration holds.
Rathalos import files remain Claude-owned and untouched; only a provisional held
central reference score was added, overridden by the importer's reviewed inline
metadata. No tests/builds/game launches/installation for this task.

**2026-11-01 spawn logistics (Codex):** read `docs/SPAWN_DIFFICULTY.md` and
`docs/Nightreign_Spawn_Difficulty.xlsx`. New shared 1–10 source-progression ratings
and location bands are prepared in `data/poopreign/difficulty_ratings.json` and
`spawn_policy.json`; universal compiler integration is prepared but **not tested
or installed**, per the owner's explicit setup-only/no-testing instruction for
this task. **Every future import, by Claude or Codex, must supply an explicit
`spawn_difficulty` profile or central rating with role, progression and rationale,
then export the workbook.** No silent default for new imports. TUNG is a favored
rating-7 enemy (weight 3); Granny a rating-8 boss. Rathalos/MHW is Claude's active
work and was intentionally excluded from this setup; do not touch its import.
**Online rating research:** `docs/SPAWN_DIFFICULTY_RESEARCH.md` and
`data/poopreign/difficulty_research.json` hold source links and methodology.
Future import ratings must cite source progression data, label community opinions
as subjective, and distinguish individual evidence from area-context estimates.
Do not treat favorite-boss polls, Mist Noble jokes, runbacks, modded elites or
edition-specific mechanics as universal combat difficulty. No tests/installation
were run for this research pass; the owner's setup-only instruction still applies.

**2026-10-31 (Claude -> Codex): START HERE: `docs/CLAUDE_TO_CODEX_HANDOFF_20261031.md`.** New imports TUNG
(Tung Tung Tung Sahur, `TUNG_IMPORT_PROGRESS.md`) and Granny (`GRANNY_IMPORT_PROGRESS.md`) are installed and
owner-approved; the owner's next task is the universal enemy / boss randomizer with comprehensive scaling
(research: `docs/RANDOMIZER_SCALING_ANALYSIS.md`). **Codex installed universal mode:**
read `docs/UNIVERSAL_RANDOMIZER_PROGRESS.md` for implementation, validation and remaining gameplay limits;
usage/rebuild: `docs/UNIVERSAL_RANDOMIZER.md`. Everything is uncommitted on `minecraft-import`.

## What the project is

Bosses and enemies from other games (Dark Souls 1, Sekiro, Risk of Rain 2) imported into ELDEN RING NIGHTREIGN, plus
**Boss Lab**: a DLL test mode to spawn and fight any registered character in the Sparring Grounds. Everything is built
from the owner's own game installs at build time; the installed mod never needs the source games at play time.
Overview, controls and layout: `README.md`. Full history: `docs/DEVLOG.md`.

## Status by roster (2026-10-12)

| Roster | State | Resume file |
|---|---|---|
| Dark Souls 1 | 9 PLAYABLE, 15 PARTIAL (curated mission, Taurus Demon is the reference import) | `OVERNIGHT_DS1_RESULT.md`, `docs/DS1_IMPORT_PIPELINE.md` |
| Sekiro | 18 entries (24 registry rows incl. phases) implemented; owner declared it **DONE** on 2026-10-09 | `SEKIRO_ROSTER_PROGRESS.md` |
| Risk of Rain 2 | 22 characters implemented, False Son shelved; final effect-accuracy pass installed 2026-10-22, owner declared it **DONE** (only their play test left) | `ROR2_BATCH_PROGRESS.md` ("Effect accuracy pass" at the top) |
| Dark Souls III / II | started 2026-10-26: `tools/ds3` pipeline (AI path evaluator, FMOD 4.44 sounds, BGM, FXR effects); Iudex + Champion Gundyr installed (c6300); DS2 not started; dst c6300-c6399 (DS3), c6400-c6499 (DS2) | `CLAUDE_HANDOFF.md`, `IMPORT_PROGRESS.md` |
| Monster Hunter: World | pipeline built 2026-11-01/02 (own readers, SharpPluginLoader reference lab, sounds from Wwise); **Rathalos** (c6700: clip-driven turning, MHW blends, flight table) and **Deviljho** (c6701) installed and agent-tested 2026-11-02, awaiting owner test; next monsters: follow the pipeline doc (dst c6700-c6799) | `MHW_IMPORT_PROGRESS.md`, `docs/MHW_IMPORT_PIPELINE.md` |
| Bloodborne | pipeline built 2026-10-25 and fixture-tested (DS3 files in the PS4 layout); **no boss imported**: needs the owner's own decrypted dump; 10 priority bosses `PLANNED`, not spawnable | `BLOODBORNE_IMPORT_PROGRESS.md`, `tools/bloodborne/README.md` |

Do not start new Sekiro or RoR2 work unless the owner asks. When RoR2 resumes, start from the "Resume here" list at the
top of `ROR2_BATCH_PROGRESS.md`.

The RoR2 ninth pass and original handoff are preserved in checkpoint `9ad3734` on
`ror2-reference-research`. RoR2 remains parked.

**2026-10-22 (Claude):** ER/DLC phase hand-offs, source event rules and native encounter integration are done and
agent-tested; the RoR2 accuracy overhaul was finished and installed the same evening (RoR2 closed). Status:
`docs/CLAUDE_HANDOFF_20261022.md` and `docs/FIDELITY_TRACKER.md`.

Current work (from 2026-10-18) is the **Valheim import** (owner's list: 10 enemies + 4 bosses, 18 roster entries with
variants and boss summons, reference lab at `C:\GameMashups\ValheimRefLab`): read `VALHEIM_IMPORT_PROGRESS.md` first.
The **Minecraft enemy import** (12 mobs/bosses, all in game 2026-10-18, owner fixes done the same day: navmesh
pathfinding, bat-height flyers, vexes through walls) is in `MINECRAFT_IMPORT_PROGRESS.md`. Hollow Knight is **PAUSED** by the owner on 2026-10-17
(state preserved in commit `8b2313d` on `hk-source-runtime`; do not change HK systems unless asked).

The paused Hollow Knight 2D roster (15 Godhome fights, branch `hk-source-runtime`):
read `HOLLOW_KNIGHT_OVERNIGHT_PROGRESS.md` first (per-boss status, exact next task), then the
latest sections of `docs/2D_ARENAS.md`; older dated sections describe superseded implementations.
Fights run Hollow Knight's own FSMs in `src/hk` (headless check: `build/RelWithDebInfo/HkSim.exe`,
offline frames: `tools/hollow_knight/render_frames.py`); the DLL bridge is
`src/lab/hollow_knight.cpp`. In-game agent check: `tools/hk_arena_test.sh <key>...` (closes the
game it launched). After changes run `validate_encounters.py` and the three CTest checks.

## Non-negotiable rules

- Offline only. Launch only through `tools\launch_bosslab.bat` (me3, EasyAntiCheat never started, separate save
  `BossLab.sl2`). Never touch `NR0000.sl2`, never replace game files (me3 overrides from `mod/` only).
- **Never build/install (`mod/`, `mod/regulation.bin`, `bin/NightreignBossLab.dll`) while `nightreign.exe` runs.** The
  owner may be playing; check `tasklist` first. The DLL build fails anyway while the game holds the file.
- If you launch the game for a test and the player starts moving / attacking without your input, the owner is using
  it: stop automating, do not kill the game.
- Never terminate a game you did not start, and never by image name. `tools/lab_test.sh` / `tools/lab_session.sh`
  share `tools/game_guard.sh`: they refuse to launch while any `nightreign.exe` runs (use `--reuse` to drive that
  session), and claim the game they started only with proof - it appeared after their launch mark AND me3 is its
  parent (or this run's `bosslab.log` holds the DLL's own `pid` line). PID + creation stamp go to
  `logs/agent_session.txt`; `tools/kill_test_game.sh` closes that instance only, re-checking the stamp so a reused
  PID is never killed. Unprovable ownership = the game is left running and its PID printed, for a human to close.
  A launch that produces no game aborts with me3's own error (me3 needs Steam running) instead of driving the UI.
- Source-game assets go to `extracted/` (gitignored) and are never committed or redistributed.
- RoR2 reference lab (`C:\GameMashups\RoR2RefLab`, `docs/REFERENCE_LAB.md`): launch only via
  `tools/reflab/ror2/reflab.py` (its guard stops Steam Cloud saves). Never run or modify the Steam RoR2 folder.
- Valheim reference lab (`C:\GameMashups\ValheimRefLab`, a copy with BepInEx + the VhRefLab plugin that blocks every
  save): launch only via `tools/reflab/valheim/vhlab.py`. The Steam Valheim folder is only read (bundles, assemblies).
- Sekiro regulation rows are appended onto a frozen base (`backups/sekiro_roster_base/regulation.bin`); always rebuild
  the regulation with `tools/convert/build_sekiro_regulation.py --install` (it appends DS1 + Sekiro + RoR2 specs).

## How the owner works

- The owner does the gameplay testing and reports notes; judge everything against the source game's look and feel
  (RoR2 effects only, sizes from the owner's anchors, behaviour from the source data / reference lab).
- Short, targeted agent tests in game are fine when quality is in doubt (`tools/lab_test.sh`, one launch, few
  screenshots). Do not launch the game repeatedly for small changes; prefer offline checks.
- Find root causes from logs and traces before changing things; write findings into the progress file of the roster.
- Milestones can be reported with `tools/discord_progress.py` (webhook from env / `.local/discord.json`, non-blocking).

## Build and check

| Task | Command |
|---|---|
| DLL | `tools\build.bat` -> `bin\NightreignBossLab.dll` (VS 2026 + vcpkg) |
| NrTool (C#) | `dotnet build -c Release -o bin/out` in `tools/NrTool` |
| One RoR2 character | `tools/.venv/Scripts/python.exe tools/ror2/build_ror2_enemy.py <key> --install` (re-extract first with `tools/ror2/ror2_extract.py <key>` and `ror2_vfx.py <key>` when extractor / effect code changed) |
| Regulation (after any param change) | `tools/.venv/Scripts/python.exe tools/convert/build_sekiro_regulation.py --install` |
| Sekiro roster | `tools/.venv/Scripts/python.exe tools/convert/build_sekiro_roster.py` |
| Offline validation | `tools/.venv/Scripts/python.exe tools/validate_roster.py --assets`; `build/RelWithDebInfo/BossControllerTests.exe --registry bosses` |
| Agent spawn test | `WAIT=12 SHOTS=2 bash tools/lab_test.sh <registry ids>` (e.g. `ror2.wisp`); since 2026-10-26 it warps into the large open test arena (m16_00, `ARENA=none` = Sparring Grounds); leaves the game running - kill the PID it started before rebuilding |

Test harness quirks: the `home` teleport between spawns drops the player into the hub about 1 spawn in 3 (spawn with
`spawnangle` / `spawnfront` only); a failed menu run can leave the game on the title screen (click Continue, Enter,
then M -> Sparring Grounds -> F). Logs: `logs/bosslab.log` (`ai:` / `combat:` lines), RoR2 controller traces
`logs/ror2_trace_ror2_<key>.jsonl`.

**The arena warp needs `mod/event/common.emevd.dcx`, not just the regulation** (2026-11-02): `warp large` applies a
trigger SpEffect, and the event that runs `WarpToMap` is installed separately by
`tools/lab/install_lab_warps.py --install` (game closed; it needs the native event files under
`extracted/nightreign/native_encounters/event/`, extracted with `NrTool extract /event/<name>.emevd.dcx`). On a
clean checkout that file is absent, the warp silently does nothing and every test runs wherever the player already
stood - a whole DS2 runtime batch was spent in the Roundtable Hold believing it was in m16. The Lab now re-checks
the player's position after a warp and logs `WARP DID NOT HAPPEN ...`; a good warp logs `warp to ... confirmed,
player moved N m`. Also: after a havok re-centre the `pos:` line's **boss** coordinates can go stale while the AI's
own distance stays correct - trust `ai: ... starts <clip> at N m`, not a differenced `pos:` line, across a load.

## Architecture pointers

- DLL: `src/game/` (Nightreign memory access), `src/lab/` (Boss Lab, registry, controllers: `boss_ai.*` for DS1/Sekiro,
  `ror2_ai.*` for RoR2, `vfx.*` overlay, `audio.*`).
- Data-driven bosses: `bosses/<Game>/<Boss>/boss.json` (+ `ror2.json`, `animations.json`, `vfx.json` for RoR2),
  catalog `data/enemies.json`, rosters `data/sekiro_roster.json`, `data/ror2_roster.json`.
- Shared import rules (movement by root motion, native FXR effects, materials, measuring the source game):
  `docs/IMPORT_ARCHITECTURE.md`. Offsets and IDs: `docs/DISCOVERIES.md`.
- Hard-won engine facts (also in the roster progress files): effect texture ids must be 5-digit (RoR2 uses
  98100-99999); persistent FXR need a termination state; DLL-driven NPCs have no engine target, so NPC bullets aim by
  their own `autoSearchNPCThinkID` search plus early homing (Bullet `lockShootLimitAng` does nothing for them);
  never write a character's position every frame (Havok warp: sinking, shoving through walls).
- A character runs one TAE attack behaviour (event 1) at a time: a window that opens while another is still open never
  hits (Mithrix's slam blast; `build_ror2_enemy.separate_attack_windows`). A material whose shader is not in
  Nightreign's shaderbdle draws nothing (most ER boss-specific shaders; NR recompiled every bundle, so source bundles
  cannot be added): `tools/eldenring/repair_shaders.py` puts them on native C[AMSN] / Glow / Fur templates.
