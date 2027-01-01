# Expedition encounter rework — 2026-10-19

Implementation only. No game launch, gameplay test, unit test, simulation, or test harness was run for this pass.
The owner's latest task authorizes compilation, source-file inspection and static parsing/reference checks. These
do not establish gameplay correctness. This document supersedes the older additive-POI design in POOPREIGN.md.

## Findings before edits

- In the 21:34 session, run `b5cb78cea1196262` was planned at **21:35:16.014** with Guardian Ape for Night 1.
  Its seed is `13099696769998611042`, and the selected encounter is Guardian Ape. The available log ends
  at 21:50:02 without any later `phase day1 -> night1` or Night takeover. It does **not** record the owner's
  Centipede fight, so it cannot prove the complete runtime chain or its precise NPC row.
- A concrete detection bug exists regardless: source NpcParam rows **77100000, 77100010 and 77109000 have empty
  Smithbox names**. `export_roles.py` inferred roles exclusively from names, so **77100010 (reward-bearing
  expedition Centipede Demon) was absent from npc_roles.json**. Track() never recognized it, and the takeover
  could never fire for that row. Five other shipped Souls bosses had the same omission. The new explicit mapping
  adds only the reward-bearing encounter rows, not arms/tails/debug variants.
- MapPatternSet runtime edits are not a dependable Night selection adapter: the engine caches that table at boot.
  The imported encounter's live takeover must execute; displaying its planned name is insufficient. Native
  params-only Night candidates are now ineligible, even if vanilla field/POI content is allowed.
- POI code explicitly spawned additions `in addition to the camp's own enemies`, used an 80 m moving-coordinate
  cell roll, and ignored exact native placement membership. It did not replace POI encounters. The planner's
  normal POI list only selected native variations; `poiExtra` was the separate imported-content path.
- Encounter difficulty was biased by **loop number only**, not the day within the expedition.
- The old `dev.fast_days` moved circle schedule params; it did not accelerate the clock. It is no longer applied.
- Minecraft/Valheim native projectile strikes require `mc_host`. It was created only when the main Boss Lab
  fight requested it, so expedition world actors did not request their essential impact host.

## Implemented execution path

`lab::Init -> poopreign::Init -> LoadRegistry -> SetRoster -> PlanLoop`, followed by the actual expedition's
`lab::Tick -> poopreign::Tick -> Track / PoiEncounters / Roam / Director -> TakeSpawns -> native Spawner`.
This changes the expedition path, not a separate mock environment.

### Night encounters

- Explicit missing native boss-role rows: Gaping Dragon 77000010, Centipede Demon 77100010, Nameless King
  78000010, Smelter Demon 78200010, Dancer 79000010 and Pontiff 79200010, corroborated by the shipped catalog,
  the original NpcParam rows and their native encounter rewards.
- A native play-area calendar/circle window gates Night acquisition. Preloaded landing instances can become
  eligible in that window; the 90 s landing baseline still protects Day 1. This is a calendar/role/proximity
  inference, **not a resolved native boss-HUD/event-state subscription**.
- F1 -> CRUDREIGN run -> **Force Night 1 / Force Night 2**. Choose an eligible encounter or Random (weighted).
  A force can change only a Night that has not begun. Failed force requests retain the existing choice and log
  the rejection. Forces are session settings; config defaults live at `selection.forced_night1/forced_night2`.
  Example: `night.guardian_ape`. No other random pick overwrites an accepted force before spawning.
- Debug commands: `poopreign force1 night.guardian_ape`, `poopreign force2 <encounter-id>`, and
  `poopreign force1 random` / `force2 random`, through the existing command-file reader.
- Logs distinguish requested, selected, resolved registry actors, actual native NPC/model/think rows, and explicit
  spawn failures. Actual row mismatches fail the encounter. A failed/absent spawn or unload cannot count as a kill.
- Registry phase successors and companions remain in the same encounter; failed handoffs are explicit failures.
  Native reward participants are retained and defeated after Director victory, with their death location restored.

### POI replacement and location bosses

- Replaces the previous additive POI loop. Native hostile placements form a local site; native wildlife, friendly
  NPCs, bosses in other roles, and imported actors cannot seed a replacement. Original `teamType` and reward fields
  provide the hostile whitelist. Existing map geometry, loot objects and event scripts are not rewritten.
- Complete eligible workbook **groups** are selected; the regular-enemy singleton pool no longer replaces camps.
  Every authored actor/count/stage stays intact. There are no unrelated individual-enemy rolls.
- Imported actors use distinct native ground positions (3.5 m spacing, bounded height). A site without sufficient
  positions or budget is deferred, never silently reduced. Native members are held out of the fight and released
  at their original positions for native rewards only after the imported group and associated boss clear.
- Later streamed hostile placements close to an existing member are adopted into the same replacement. Site
  identity uses native instance handles rather than moving 80 m cells. Stored positions and queues follow the
  existing Havok 8 m rebase heuristic; native positions are not written every frame.
- Workbook leader metadata is retained, and explicit miniboss groups keep those leaders. When a native field
  boss is close to a group with no workbook leader, `config.poi_bosses` provides explicit compatible links:
  Greydwarf Camp -> Eikthyr/The Elder; Beetle Nest -> Beetle Queen; Stone Formation -> Stone Titan. A site's boss
  reward waits for both its group and its imported boss. An unrelated boss is not appended as a fallback.
- The normal field adapter defers nearby location bosses to the POI adapter. Standalone field and roaming choices
  use the same eligibility, capacity accounting and difficulty-weight implementation as POI choices.
- Failed replacement spawns cancel remaining requests/custom actors and restore native positions without awarding
  a custom victory. Disabling CRUDREIGN also cancels its pending work and restores held native positions.
- World Minecraft/Valheim actors now request the existing impact host, so their projectile controllers have the
  native strike delivery dependency outside Boss Lab. This remains the existing shared-host design/cooldown.

### Difficulty and configuration

The workbook is `docs/Poopreign_Encounter_Ratings_and_Enemy_Groups_v8 (1).xlsx`. Composition specs remain in
`tools/poopreign/encounter_specs.py`; the builder now reads ratings directly from the approved workbook rows rather
than trusting their duplicate literals. Authored mixed-game compositions are retained; unauthored mixing is excluded
when `selection.allow_mixed_encounters` is false. Metadata includes origins, theme and explicit leader.

Every live pool uses `Bias::ForProgress` and `Weigh/PickWeighted`. Its target is the pool's existing loop curve plus
`(day - 1) * day_difficulty_step` (default 2 rating points per day). `difficulty_strength` narrows/broadens the
distribution; `minimum_difficulty_weight` (0.0001) and `maximum_difficulty_weight` (1) bound its positive Laplace
factor. Original ratings, including 11/12, are not clamped. Night 2 uses Day 2 progression; intermissions also receive
the shared progression bias. No difficulty cutoff makes an otherwise compatible encounter impossible on Day 1.

Config defaults: imported POIs/field probability 1, `allow_vanilla: false`, maximum 4 active POIs, existing global
24-actor budget, 38 m spatial grouping radius. When vanilla is forbidden, imported-probability rolls do not authorize
vanilla substitutions. `poi_bosses` controls explicit group-to-boss links. Edit JSON and restart; UI forces/time speed
can change in the current session without rebuilding.

### Expedition Time Controls

F1 -> CRUDREIGN run -> **Expedition Time Controls**: Normal, 2x, 5x, 10x, Skip to Night. Debug equivalents:
`poopreign normal`, `poopreign 2x`, `poopreign 5x`, `poopreign 10x`, `poopreign skipnight`.
Default `config.time.day_speed` is 1. Skip is unavailable during loading, the landing baseline and active Night fights.

Static NR 1.3.3 evidence (no live-memory experiment):

| Purpose | Source disassembly |
|---|---|
| World clock singleton | `EcTestIngameCurrentTime`, 0x5A2420 -> static 0x3C125D8 |
| World clock rate | `WorldAreaTimeImp::Update`, 0x65C1D0; delta multiplied by `self+0x38` at 0x65C426 |
| Circle/calendar singleton | `EcTestPlayAreaCurrentTime`, 0x5A7000 -> static 0x3C13158 |
| Circle clock rate | initialized at 0x68B166/0x68B196 from GameSystemCommonParam+0x1B4; used at 0x69852B (`self+0x118`) |
| Circle calendar | native packed calendar at `self+0xF8`, packed HMS in second word `+0x100`; consumed at 0x696E09 |

Both rate fields are scaled. The DLL's existing executable-version guard plus exact opcode checks and plausible
calendar/rate values guard access. Normal restores only the DLL's own writes, retaining native rate changes and
pause/loading gates. Animation, physics and the global task delta are untouched.

Skip rapidly **traverses** native calendar/circle thresholds (at most 20 calendar seconds per frame) rather than
setting boss-death flags or directly spawning a Night encounter. It requests the normal transition and stops at
the native end/encounter state or after a 90 s timeout. It is not an instantaneous teleport/one-frame skip. Neither
the time scale nor the exact transition behavior has been observed in game for this implementation.

## Availability and static work

- Workbook coverage/parsing: **120 approved specs**; 56 authored IMPLEMENTED, 41 PENDING_DEPENDENCIES,
  12 PENDING_VERIFICATION, 11 PENDING_DESIGN. IMPLEMENTED means dependency metadata, not gameplay verification.
- `index_installed_content.py` read the existing combined regulation: **3208 NPC / 1516 think rows**.
  SHA-256 prefix `bea37c8e5397236e`. No regulation was rebuilt or installed in this pass.
- Runtime `SetRoster` checks the actual loaded BossDefs, allowed status, NPC/think rows, installed model/animation/
  behavior/texture bundles, loaded source controller, phase successors and companions. Entire unavailable groups
  are excluded. Full compositions over budget (including the two authored 50-actor sites) remain excluded.
- Static reference inspection found the enabled actors' model bundles and required NPC/think rows present. Python
  syntax, JSON parsing and workbook generation were checked. The final DLL target compiled successfully with the
  game closed; no test executable was run. Output was installed by the target to `bin/`.
- No new game imports. Disabled ER/DLC partial imports, DS1 PARTIAL actors, missing actors, unspecified compositions,
  unsupported roster gauntlets and incompatible 2D encounters do not enter the eligible pool.

## Remaining limitations and useful owner observations

This is **not a claim that the complete intended expedition has been verified or fully achieved**.

1. Actual POI/MSB enemy-group IDs and their native spawn-event interception are still unresolved. The replacement
   adapter uses spatial native hostile ensembles. Nearby sites can merge; late waves can fall outside its boundary;
   sites with fewer than three spaced anchors, incompatible bosses, missing dependencies or capacity remain native.
   A true native group/event adapter is still needed for guaranteed whole-POI coverage, including interiors/castles.
2. Holding native participants below the map reuses the prior field/Night takeover mechanism. **Kill-plane deaths,
   unloads and native-script side effects are not prevented or verified.** Returning them before a deliberate victory
   death preserves locations by implementation, but reward/door/progression correctness still needs the owner.
3. Positions originate from native ground placements; they are not a full terrain/collision/navmesh proof for the
   replacement creature's dimensions. Imported controllers' existing navigation is unchanged. Minecraft navmesh
   support currently targets the Sparring Grounds; general Limveld obstacle routing is incomplete.
4. Night activation is inferred from native calendar/circle, roles and proximity. Confirm Guardian Ape actually
   replaces Centipede at the Night arena, carries its headless successor, and advances Day 2 only after final death.
5. Confirm time controls move both the map circle and actual Night transition while combat/animations remain normal.
   The backend is based on static disassembly and has not been exercised against a running game.
6. Hollow Knight remains excluded by the workbook's ON HOLD sheet. No expedition-to-2D-arena reward/return adapter
   was invented. ER/DLC blocked imports also remain excluded. No multiplayer synchronization was added or verified.
7. If a future regulation changes, re-run the read-only installed-row index before building pools; runtime checks
   use that installed-row inventory. Effect/audio completeness still depends on existing import status/controllers;
   presence checks cannot establish visual or combat fidelity.

Most useful owner pass: force Guardian Ape, select 10x/Skip after landing settles, approach one logged replacement
POI, clear it and inspect its reward/door, then inspect the actual Night identity/phase transition. Relevant log
markers: `availability excluded`, `REPLACES`, `location boss`, `requested=`, `ACTUAL spawned`, `FAILED`, `native clocks`.

## Files for this pass

- `CMakeLists.txt`, `src/lab/lab.cpp` (target wiring, real spawn/host/UI/command adapter).
- `src/poopreign/content.hpp/.cpp`, `selector.hpp/.cpp`, `planner.hpp/.cpp`, `director.hpp/.cpp`,
  `encounter_tracking.hpp`, `game.hpp/.cpp`; new `expedition_clock.hpp/.cpp`.
- `tools/poopreign/export_roles.py`, `build_encounters.py`; new `index_installed_content.py`.
- `data/poopreign/config.json`, `curves.json`, `npc_roles.json`, new `installed_rows.json`, regenerated
  `pools/encounters.json`, `encounter_status.json`, `docs/POOPREIGN_ENCOUNTER_STATUS.md`.
- `POOPREIGN_PROGRESS.md`, `docs/CLAUDE_TO_CODEX_HANDOFF.md`, `docs/POOPREIGN.md`, this report.
- Build output: `build/RelWithDebInfo/NightreignBossLab.dll` and installed `bin/NightreignBossLab.dll`/PDB.
  Source-param exports are ignored under `extracted/nightreign/`.

No Valheim/Sekiro/RoR2/Hollow Knight controller or import assets were changed. Shared native POI spawn/event patching,
universal navigation and the 2D expedition adapter remain deferred technical work, not completed features.
