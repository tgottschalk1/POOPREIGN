# Nightreign Boss Mashup - development log

Goal: bosses from the Dark Souls trilogy, Sekiro, Risk of Rain 2, Monster Hunter World ... inside ELDEN RING
NIGHTREIGN, through a reusable import pipeline and a Boss Lab test mode. Offline only (me3, EasyAntiCheat never
started, matchmaking blocked), separate save (`BossLab.sl2`), no game files modified, nothing extracted is committed.

---

## 2026-10-04 - Milestone 1: installs, workspace, Taurus Demon inventory, pipeline

### Installs (read-only checks)
- Nightreign: `Game\nightreign.exe` 1.3.3.0 (TimeDateStamp 0x69E0DC2A), EasyAntiCheat present, Arxan present, RTTI kept.
  `um scan` mis-detects "Unity" from the bundled ArtbookOST - the game is FromSoftware's own engine.
- Dark Souls Remastered, Dark Souls III, Dark Souls II SotFS installed (`um scan --list` missed them).
- me3 0.13.0 (copied from EldenTD, `tools/me3-0.13.0`, gitignored) supports `-g nightreign`.
- `Game\SeamlessCoop\` holds only 2025 crash dumps (mod not installed).
- Saves backed up before any launch: `backups/saves/NR0000.{sl2,co2}.pre-bosslab` (sha256 prefixes 4f516a04 / d579e857).

### Tools set up (project venv `tools/.venv`, Python 3.13)
soulstruct 2.6.0 (DS1R formats), capstone 5.0.9, pefile 2024.8.26, numpy. Smithbox reference data (NR character
aliases, NpcParam / NpcThinkParam row names, map names) downloaded from github.com/vawser/Smithbox into
`extracted/reference/` (gitignored). Smithbox itself not installed yet (needed in Milestone 3 for NR archives).

### Taurus Demon
c2250: FLVER2 model, TPF textures, Havok 2015.1 skeleton + 53 spline-compressed animations + TAE, Havok 2015 ragdoll,
NpcParam 225000 (1215 HP), 140 BehaviorParam rows, AI = Lua 5.0 bytecode (`225000_battle.lua`). Full table and the
proposed pipeline: `docs/TAURUS_DEMON.md`.

### Offline analysis of nightreign.exe (tools/)
- `pe_rtti.py`: RTTI class -> vtable; validated on eldenring.exe against EldenTD's known vtables (exact match).
- RegisterTask found by masked pattern of ER's (unique hit 0xFEC580, calls the same FD4 get_name).
- `translate_offsets.py`: ER offset -> NR offset by matching the same function in both exes. Low yield (most
  functions differ too much): gave WCM main player 0x174E8 (right) and ChrIns debug flags 0x548 (wrong).
- Static RE of CSDebugChrCreator stalled on Arxan-wrapped constructors -> switched to runtime discovery (below).

### Failed / abandoned approaches
- Reading the creator's stepper functions statically (Arxan stubs).
- Finding struct offsets purely by cross-exe pattern matching (too few unique matches).
- Using a Nexus cheat table for offsets (download needs a login; not needed in the end).

---

## 2026-10-04 - Milestone 2: Boss Lab test mode with vanilla enemies - **DONE**

### What was built
`bin/NightreignBossLab.dll` (C++20, me3 native, `src/`):
- version guard (exe TimeDateStamp + SizeOfImage), singleton scan, game-thread task (RegisterTask, prologue-checked)
- `game/rtti` runtime vtable lookup; `game/discovery` measures WorldChrMan / ChrIns / module offsets by RTTI on the live
  player and logs them; `data/layout.json` overrides (F12 reload)
- `game/spawner`: WorldChrMan's CSDebugChrCreator (fill init data, set spawn flag, LastCreated)
- `lab/registry`: data-driven `bosses/**/boss.json`
- `lab/lab`: test mode, arena anchor, controls, ImGui menu + boss HP bar, combat log lines
- EldenTD's log / hotkeys / D3D12 ImGui overlay / memory / singleton scanner reused (namespaces renamed)

### In-game proof (driven by the agent, logs/bosslab_run1.log + logs/bosslab.log)
1. me3 launch, title shows OFFLINE; Continue -> Roundtable Hold; discovery COMPLETE within a second of load.
2. F1 Boss Lab (menu + anchor), PgUp/PgDn select, F2 spawn: Marionette (c3850) and Troll (c4600) spawn in 2 frames;
   the Troll's model is loaded on demand in the hub.
3. Hub blocks combat -> warp to the Sparring Grounds (map M -> Sparring Grounds -> F).
4. Troll there: hostile, walks to the player, melee + thrown rocks, player took 87-239 per hit (invincibility refilled
   HP); player hits landed (Troll 3003 -> 2916 -> 2829 -> 2777).
5. F6 kill (2777 -> 0, DEFEATED), F4 reset (player back to anchor, fresh Troll 3003/3003), F5 heal, F3 despawn,
   PgUp + F2 Marionette, F4 again - 4 spawns in one session without restarting.
6. Real saves verified unchanged afterwards (hashes match the backups).

### Bug found and fixed during testing
Run 1: after a death the hold reloaded and havok space re-centred; Reset Player teleported to the old anchor = into
the void (death), and the Troll spawned there fell too. Fix: anchor tied to the current player object, cleared on
loads and >50 m jumps; spawn re-anchors at the player.

### Limitations now
- Boss AI toggle does nothing yet: ChrIns debug-flags offset unknown in NR (writes are blocked until verified).
- Boss health bar is the overlay's, not the game's (CSFeMan boss bar offsets not mapped yet).
- Arena anchor = where you open the Lab / press F10 (session-only). Map-anchored arenas need the PlayerIns block-position
  offsets.
- No input isolation: with the menu open the mouse still also controls the game (use the hotkeys).
- "Despawn" = move 300 m down + HP 0 (no true unload yet); the game cleans up the dead character later.
- Player invincibility = HP refilled every frame (a single hit larger than max HP can still kill).
- Unrelated enemies: none in the Sparring Grounds; nothing actively suppresses spawns elsewhere.

---

## 2026-10-04 - Milestone 3: Taurus Demon visible in Nightreign - **DONE**

Commit c86c02a holds Milestones 1-2. Then:
- **Smithbox 2.2.6** (official GitHub release, zip sha256 9a147c31...b3d7) unpacked to `tools/smithbox` (gitignored),
  used as a library: `tools/NrTool` (C#, .NET 10) references its DLLs (Andre.IO VFS + archive keys, SoulsFormats,
  HKLib + `Res/HavokTypeRegistry20180100.xml`). Commands: list, extract, inspect, flver-info, flver-vertex, matbin,
  matbin-list, tpf-info, api, clone-chr, binder-replace/remove, ds1-model, nr-skeleton.
- **Step 1 (donor formats)**: c4600 Troll read from the real archives - full table in DISCOVERIES.md. Nightreign:
  FLVER2 0x20021 (multi-stream), Havok 2018.1 everywhere, TAE 0x1000D, animations in division anibnds with a
  compendium, behbnd with the shared c9997 graph, MATBIN materials, TPF with DX10 DDS, DCX_KRAK BND4.
- **Step 2 (new id)**: Troll cloned to c2250 in the me3 package `mod/` -> spawned and fought as c2250 (outcome A).
- **Step 3 (Taurus)**: model + textures + skeleton converters; experiments E1 (distorted on the Troll skeleton) and
  E2 (correct, reference pose, stable through kill/despawn/respawn). Reproducible build
  `tools/convert/build_ds1_boss.sh c2250 c2250 c4600`; Taurus registered as playable (Troll params as placeholders).
- Failed: writing hk2018 with soulstruct-havok 1.5.0 (string tag + type-flag gaps) -> HKLib.
- Automation: `tools/lab_session.sh <boss index> <label>` restarts the game and spawns a boss in the Sparring Grounds.

Game files changed: none. Package: `mod/` (gitignored). Saves: `BossLab.sl2` only (NR0000.sl2 hash unchanged).
Details and next steps: docs/TAURUS_DEMON.md.

---

## 2026-10-04 - Milestone 4: Taurus Demon skeleton + animation system - **DONE**

Commit 0c8bed3 = Milestone 3 (rollback point). Then:
- **Inventory**: 53 clips (all spline, 30 fps, 86 tracks) + 21 TAE imports; purposes from TAE events, root motion
  and comparisons with the Troll's own clips (`anim_purposes.json`, confidence per clip). `NrTool tae-dump` with
  Smithbox's templates (own XML parser).
- **One animation first**: E3 (Taurus clips + Troll graph) -> still reference pose; cause: the Troll's rig data
  (bone indices up to 183 on an 86-bone skeleton) -> `nr-rig-retarget` -> E4: idle plays. E5: attack 3000 plays.
- **Lossless conversion**: DS1 hk2015 spline data re-wrapped as hk2018 (same block format) - 53/53 decode identical.
- **Packaging**: own division anibnd + blf; own TAE in NR format (`nr-tae`, event map with TODOs instead of guesses).
- **Graph**: `nr-graph-remap` re-points Nightreign's shared enemy graph at Taurus's ids (roles + event slots); HKLib
  extended for NR's changed CMSG type (Krafs.Publicizer, in-memory registry patch).
- **Boss Lab**: animation test mode (Home/End/Insert/Delete, on-screen state, logged state changes, loop), NR
  time-act / event module layouts, position trace, re-centre detection, stale-anchor guard.
- **Tests (driven in game)**: anim cycle 53/53 PASS; root motion measured (3004 tracks the clip 1:1 after blend);
  natural death (kill -> 2200); stress: spawn/despawn x5, reset x3, Taurus<->Troll x2, F12 reload, loop, rapid
  switching - no crash. Natural hit reactions blocked: no hurtboxes (no ragdoll yet).
- **Pipeline**: `build_ds1_boss.sh c2250 c2250 c4600` does all of it from the installs, reports every failure.

Failed approaches: see docs/TAURUS_DEMON.md "Failed approaches / dead ends in M4". Game files changed: none.

## 2026-10-05 - M5 autonomous continuation, validation pending

Preserved uncommitted M5 work; wired combat and inert native think params into the
asset build, merged all boss specs with collision rejection, added param round-trip
field verification, hardened DLL AI failures/configuration, and repaired inherited
PATH/Path build failures. Full Taurus asset build and DLL deployment passed; all
53 animations decode identically and 64 combat/think rows verify. Runtime suppression
and the fight still require a fresh session. OVERNIGHT_TAURUS.md is missing and um
input automation is unavailable. See OVERNIGHT_RESULT.md and TAURUS_DEMON.md.

## 2026-10-05 - M5 functional combat runtime continuation

Four focused fresh-game checks verified damage in both directions, seven Taurus
attack IDs and 3002->3003 combo, a completed side turn, F9 pause/resume, reset,
reload, despawn and explicit death while paused. Fixed main-player discovery
selecting sparring NPCs, native quaternion resets preventing accumulated turning,
scripted idle blocking death, and approach decisions sticking at capsule contact.
Fresh staged import completed all 32 steps; final DLL and NrTool builds passed.
Evidence and remaining natural reaction/balance work are in OVERNIGHT_RESULT.md.
