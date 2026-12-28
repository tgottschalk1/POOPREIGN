# Claude -> Codex handoff: POOPREIGN

**2026-10-20 update:** start with `docs/POOPREIGN_NATIVE_REPLACEMENT.md` and the
new top section of `POOPREIGN_PROGRESS.md`. The owner reauthorized all needed
agent testing. Native map/event ownership supersedes the spatial holding design
below. The package installer is implemented; gameplay tests exposed a mount-link
crash, a missing Night 2 day gate, scripted-death detection, aggregate HUD and
cached-Hold-NPC tracking errors, all repaired. The final offline session verified
Guardian Ape's headless phase, all three Isshin phases, shared native bars and
the tracked Day 1 -> Night 1 -> Day 2 -> Night 2 -> Day 3 sequence. The game is
closed and the package remains installed. Next: verify reused POI template
adoption and full reward/grace clears; whole-expedition coverage remains partial.

Written 2026-10-19 by Claude.
**Last updated:** 2026-10-19, expedition replacement rework after the owner's Guardian Ape/Centipede and unchanged
POI report. Start with `docs/POOPREIGN_EXPEDITION_REWORK.md` and the new top section of `POOPREIGN_PROGRESS.md`.
This pass is implementation only; the complete intended expedition is not claimed achieved or gameplay-verified.

Read in this order:

1. this file;
2. `POOPREIGN_PROGRESS.md` (status table, verified facts);
3. `docs/POOPREIGN.md` (gamemode design, encounter system, config reference);
4. `docs/POOPREIGN_ENCOUNTER_STATUS.md` (dependency report).

The rules in `AGENTS.md` still apply:

- never build or install while `nightreign.exe` runs;
- offline only;
- launch only through `tools\launch_poopreign.bat` / `launch_bosslab.bat`.

## START HERE - NEXT TASK FOR CODEX

**Latest task section 15 permits static validation and compilation; gameplay remains owner-only.** No game, unit
test, simulation or test harness was run in the expedition rework pass. Only source-data readers, workbook/data
generation, static syntax/reference checks and the DLL compilation target were used. Check `nightreign.exe` is
closed before every build/install. Older offline test results below do not establish correctness of the rework.

Current implementation and owner-facing controls: see `docs/POOPREIGN_EXPEDITION_REWORK.md`. In particular:

- Centipede row 77100010 and five other unnamed Souls Night rows are explicitly covered. The source role export
  previously omitted them. The log proves Guardian Ape was selected but ends before a Night takeover/fight record;
  don't claim the complete observed substitution chain was captured.
- POI groups now replace spatial native hostile ensembles; authored leaders and configured thematic boss links
  share completion/reward lifetimes. This is not yet a true MSB enemy-group/event interception layer.
- F1 has Force Night 1/2 and Expedition Time Controls. Commands are `poopreign force1 night.guardian_ape`,
  `force2 <encounter>`, `force1 random`, `normal`, `2x`, `5x`, `10x`, `skipnight`. UI forces are session-only.
- Clock rates: WorldAreaTime static 0x3C125D8 +0x38 and WorldPlayAreaManager static 0x3C13158 +0x118, exact native
  opcode checks, existing 1.3.3 version guard, normal owned-write restoration. Native circle calendar at +0x100.
  Skip is bounded rapid traversal, not a one-frame skip. It needs settled landing and normal native transitions.
- Final DLL compilation succeeded with the game closed; the target installed the DLL/PDB into `bin/`.
  No gameplay or automated tests were run.
- Re-run read-only `tools/poopreign/index_installed_content.py` after regulation installations, then rebuild pools.
  Runtime eligibility checks loaded BossDefs, installed rows/bundles, controllers and successors/companions.
- Next technical blockers: real POI membership/event hooks; safe native holding without kill-plane/unload risk;
  universal Limveld navigation; a native Night boss state/HUD signal; owner observation of clock/rewards/phases.
  HK remains excluded by the workbook ON HOLD sheet. No new source-game import/controller changes were made.

The following owner-fix notes are historical context from the earlier 20:55 session:

The owner tested the original encounter build and reported Great Hollow, Wither/bar at landing, and a distant
Blazing Bull. Root causes were established from the 20:55 log session before edits:

- The saved seed `7727350530692276892` selected Harmonia. The exporter/planner now restrict Nightlords to Limveld
  menu rows 0..7 and 10..16, omit Great Hollow attach points, and preserve the anonymous menu/unlock behavior.
  **Base Nightlords can also select Great Hollow in chaos mode:** both weights of every pattern 1004..1094 (step 10)
  are suppressed in `data/poopreign/limveld_amendments.json`, already installed into the combined regulation and
  mirrored by runtime Apply(). This static part matters because MapPatternSet is copied at boot.
- At 20:58:31, the first landing census saw two night-boss-class actors while `sinceLanding == -1`. It bypassed the
  day-event guard, replaced NPC 79301010 with Wither and jumped directly to Night1; four seconds later reclassification
  removed the actors and incorrectly advanced Day2. The new pure `ExpeditionTracker` seeds the baseline first, tracks
  instances rather than NPC rows, preserves a 90 s landing grace and requires fresh nearby night actors. Missing census
  entries are not deaths. A DLL takeover advances only when the director wins; paired actors are held/killed together.
- At 20:58:46, the POI Bull spawned 64 m away. World controllers inherited unconditional Boss Lab targeting. New
  `WorldAwareness` gates world actors only: 30 m acquisition cap (source Minecraft/Valheim ranges can shorten it), damage
  retaliation, height bounds and finite chase memory. Night encounters remain arena fights. POI, field and roaming
  encounters now wait for landing grace; POI scans then wait their 15 s timer. Regular Boss Lab targeting is unchanged.

Files for this pass: `src/poopreign/encounter_tracking.hpp`, `game.cpp/.hpp`, `planner.cpp`, `src/lab/lab.cpp`,
`tests/poopreign_test.cpp`, `tools/poopreign/export_vanilla.py`, `data/poopreign/{config,map_m60,params}.json`,
`pools/vanilla.json`, `limveld_amendments.json`, `tools/convert/build_sekiro_regulation.py`, distributions/design docs,
progress file and this handoff. Existing uncommitted work was preserved; no Elden Ring imports were enabled or installed.

The regulation builder's new `--amend-only data/poopreign/limveld_amendments.json --install` snapshots and preserves
the CURRENT combined regulation, applies only the ten explicit map amendments, guards concurrent changes, keeps a backup,
and refreshes POOPREIGN fingerprints. It avoids installing pending import specs. Full builds also include authored
`data/poopreign/*_amendments.json`, so they retain the map fix.

Offline results obtained before the no-testing instruction: DLL compilation succeeded; PoopreignTests passed,
including new landing/phase/awareness/map regressions and refreshed distributions; BossControllerTests registry passed
(481 definitions, 102 spawnable). Roster validation exited 1 solely for the 21 existing ER `PARTIAL_BLOCKED` unknown
status labels. It did not report POOPREIGN asset failures. Do not label that validator result a pass.

Next owner observations that would help:

1. Fresh launch: Limveld expedition, secret menu unchanged, Day1 logged on landing, no immediate night boss/bar.
2. Real night: Day1 -> Night1 -> Day2 -> Night2, with night advancement after encounter victory rather than actor unload.
3. POI: none during the 90 s grace; an actor stays idle outside acquisition range, wakes when approached/damaged.
   Source combat and phase/companion/summon grouping should still operate after acquisition.

Read the owner's next `poopreign:` log lines before further changes. No agent testing or launches. Known remaining
risks: below-arena holding can encounter a kill plane; no new native visibility/stealth query was added; native-AI pause
still relies on already-verified layout flags. None of the updated behavior has been observed in game by an agent.

## 1. Work completed (this session)

- **Workbook -> encounter specs.** `tools/poopreign/encounter_specs.py` is a hand-checked structured reading of every
  approved row in:
  - Night Bosses;
  - Field Bosses;
  - Regular Enemies;
  - Enemy Groups and POI Bosses.

  The Special Encounter Rules and DLC Approved Encounter Specs sheets are folded into the matching Night Bosses rows.
  Brainstorm "NOT SELECTED" rows and Hollow Knight are excluded.

- **Dependency validation and report.** `tools/poopreign/build_encounters.py`:
  - stops if an approved row has no spec;
  - checks every actor against the catalog `data/enemies.json` (statuses compared case-insensitively);
  - writes `data/poopreign/pools/encounters.json`, `data/poopreign/encounter_status.json` and
    `docs/POOPREIGN_ENCOUNTER_STATUS.md`.

- **Difficulty-weighted selection (section 9).** Each pool has its own curves (`target_difficulty.<pool>`,
  `difficulty_spread.<pool>`, `easy_floor.<pool>`) and uses the owner's Laplace kernel
  `floor + (1-floor)·exp(-|d-target|/spread)`. The exponent is capped, and the floor is greater than 0.
  - No cutoffs and no clamping; ratings above 10 are used as given.
  - Night 1 and Night 2 use separate pools. The Nightlord has its own stream.
  - Non-IMPLEMENTED encounters have zero probability (`Entry::EligibleInLoop`).
  - Probabilities are checked and generated by `PoopreignTests --distribution`.

- **Encounter director** (`src/poopreign/director.*`). Reusable primitives, game-independent:
  - stages;
  - triggers (start / previous_cleared / health_below / delay);
  - pre-boss phase;
  - on_death branches;
  - repeat waves with random intermission encounters (never meta, never recursive);
  - staggered entrances;
  - victory;
  - shared health bar.

- **Simulated-world tests** (`tests/poopreign_test.cpp`):
  - Fat Cuck Nesting Doll gives exactly 1 Asylum, 2 Stray and 4 Firesage, then victory.
  - Silly Goblin EXTREME gives 500 Fulings (10×50) plus intermission bosses.
  - Demon Ruins gives 50 Taurus Demons at once, no stacking, and one "DEMON RUINS" bar with maxHp 50×.
  - health_below fires only under the threshold.
  - The pre-boss wave runs before the boss.

- **Integration** (`src/poopreign/game.cpp`):
  - Night 1/2 arena takeover by the director (vanilla boss held 60 m below, killed on victory).
  - Field boss takeover (plan's DLL share; reward via the vanilla boss's own death).
  - POI encounters at census-anchor cells (`poi_encounter_chance`).
  - Roaming through the director with exact counts.
  - The encounter bar is published in `View`.

- **Lab world actors** (`src/lab/lab.cpp`):
  - phase successors, registry companions and controller summons join the same group;
  - per-actor report (`ReportWorld(std::vector<WorldActor>)`), with queued spawns and fallen phases awaiting a
    successor marked as pending;
  - the POOPREIGN encounter bar is drawn above the Boss Lab bar.

## 2. Files (this session's POOPREIGN work; all uncommitted on `minecraft-import`)

**New:**

- `src/poopreign/director.{hpp,cpp}`
- `tools/poopreign/{encounter_specs,build_encounters,patch_engine_encounters}.py`
- `data/poopreign/pools/encounters.json`
- `data/poopreign/encounter_status.json`
- `docs/POOPREIGN_ENCOUNTER_STATUS.md`
- `docs/POOPREIGN_DISTRIBUTIONS.md`
- this file

**Changed:**

- `src/poopreign/{content,selector,planner,game}.{hpp,cpp}`
- `data/poopreign/curves.json`
- `tools/poopreign/export_vanilla.py` (vanilla night entries disabled)
- `tests/poopreign_test.cpp`
- `CMakeLists.txt` (director in lib `Poopreign`)
- `src/lab/lab.cpp`
- `docs/POOPREIGN.md`
- `POOPREIGN_PROGRESS.md`

**Earlier POOPREIGN framework (same branch, also uncommitted):**

- `src/poopreign/*`
- `src/game/{params,chars}.*`
- `data/poopreign/*`
- `tools/poopreign/*`
- `tools/poopreign_*.sh`
- `tools/launch_poopreign.bat`
- `tools/NrTool/{NrParams,Program}.cs`
- `tools/convert/build_sekiro_regulation.py`
- `tools/kill_test_game.sh`
- `data/layout.json`
- `README.md`
- `src/app.cpp`

**Not Claude's** (Codex's concurrent DS1 / Elden Ring work, left untouched):

- `bosses/DarkSouls1/*/ai.json`
- `bosses/EldenRing/`
- `content/`
- `src/lab/ds1/`
- `tools/ds1/`
- `tools/eldenring/`
- the DS1 / ER progress and report docs
- probably the `data/enemies.json` changes

Nothing was committed: the tree mixes both agents' work. Stage by path when committing.

## 3. Architecture

```
workbook (xlsx) --hand-read--> encounter_specs.py --build_encounters.py--> pools/encounters.json + status report
                                                                                 |
data/poopreign/pools/*.json --Registry (content.*)--> Planner (planner.*, selector.* weighting, curves.*) --> LoopPlan
                                                                                 |
game.cpp: Track() census phases --> night / field takeovers --+--> Director (director.*) --SpawnOrder--> spawnQueue
          PoiEncounters(), Roam() ----------------------------+          ^                                   |
                                                                         | ReportWorld(per-actor)            v
                                                     lab.cpp world actors (controllers, successors, companions, summons)
```

- Run tags are `kind#N`, groups are `tag.N`, and an intermission is `tag/iN`. An actor belongs to a run if its group
  starts with `tag.`.
- Deaths per id = spawned − alive. That drives the branches, so it works even after corpses unload.
- `Director` stores `const Entry*` into the registry vector. Never reload `g.reg` while runs are active.

## 4. Encounter status

There are 120 approved encounters:

| Status | Count |
|---|---|
| IMPLEMENTED | 56 |
| PENDING_DEPENDENCIES | 41 |
| PENDING_VERIFICATION | 12 (DS1 `PARTIAL` actors) |
| PENDING_DESIGN | 11 (a wave named without a count) |

The per-sheet tables are in `docs/POOPREIGN_ENCOUNTER_STATUS.md`. The selectable pools as of now:

- **Night 1:** 8 entries, mean rating 6.7 at loop 1 and 7.4 at loop 8.
- **Night 2:** 3 entries (Mithrix, Voidling and Isshin, all rated 10).
- **Field, POI and roaming:** see `docs/POOPREIGN_DISTRIBUTIONS.md`.

## 5. Missing dependencies (top of the ranking; the full list is in the report)

| Actor | Encounters waiting |
|---|---|
| Promised Consort Radahn | 6 |
| Sekiro monkeys | 5 |
| Messmer | 5 |
| Midra | 5 |
| Bayle | 4 |
| Gravelord Nito | 4 |
| Malenia | 4 |
| Fire Giant | 4 |
| Divine Beast Dancing Lion | 4 |
| Placidusax, Darkwraiths, Four Kings, Runebear, Surtlings, Godfrey, Radagon / Elden Beast, Rellana, Fire Knights, Messmer Soldiers, ... | 3 each |

Never import these as part of the encounter task, and never substitute other actors.

## 6. Known issues and limitations

- **Vanilla night bosses cannot be chosen.** MapPatternSet is copied at boot, so runtime writes don't control them.
  Only DLL night encounters (takeover) control the night. Vanilla night entries are disabled in the pools.
- **The takeover flow is untested in game:**
  - The vanilla boss held 60 m below could fall to a kill plane and die early, which would end the night too soon. If
    that happens, freeze it in place instead (e.g. disable its gravity or AI); that is not implemented.
  - Spawned actors can only appear where the arena geometry is loaded.
- **Field boss takeover:**
  - Takeovers follow a share-based roll per vanilla field boss met, not the planned slot: attach positions are
    tile-local, so they can't be matched.
  - Planned DLL "extra" field bosses (empty spots) also only take over existing ones.
- **POI encounters:**
  - They anchor on cells where the game placed ordinary enemies, not on true POI identities.
  - There is no POI reward API.
- **Spawn failures:** a spawn that fails ("did not spawn") counts as a death for branches and victory.
- **Not built in the director:**
  - Performance Test's `roster` gauntlet (pending anyway);
  - Eat My Butthole (pending);
  - Silly Goblin EXTREME's "Fuling raiding party" pre-boss count (PENDING_DESIGN).
- **Interpretation** (marked `interpreted` in the specs): "joins midfight / later" is read as the first boss falling
  under half health.
- **Not working or untested from the earlier framework:** fast_days, Continue carry-over, the level cap and elites (see
  `POOPREIGN_PROGRESS.md`).

## 7. Remaining tasks (priority order)

1. Apply the owner's in-game findings for the takeovers, POI and roaming (see START HERE).
2. Get the owner's counts for the 11 PENDING_DESIGN encounters. Never invent them. Put them in `encounter_specs.py` and
   re-run the builder.
3. Director `roster` gauntlet (Performance Test) once its dependencies exist.
4. Vanilla night boss control via a static regulation experiment.
5. Continue carry-over, the level cap and elites.

## 8. Design decisions (keep)

- Exact counts always. An encounter that does not fit `max_dll_actors` is not picked; it is never shrunk.
- Weighting, not cutoffs. The hardest eligible entry is possible on loop 1. Rarity (`weight`) is separate from rating.
- Status gates selection: only IMPLEMENTED is selectable.
- Crystal Guardians, Stone Formation and Black Knight's Retinue stay plain groups (no bar, not POI bosses).
- Silly Goblin Time and Demon Ruins are rare (weight 10). The Demon Ruins bar is named "DEMON RUINS".
- No Hollow Knight content.

## 9. Testing status

**Owner policy now: no further agent testing, offline or in-game.** Results in this section are historical. The new
owner-fix pass and its pre-restriction offline results are recorded in START HERE above.

**Offline, all passing (17:26):**

- PoopreignTests: distributions plus the director simulations;
- BossControllerTests `--registry bosses` (481 definitions, 102 spawnable);
- `validate_roster.py --assets` (only the `er.*` notes from Codex's untracked work);
- the DLL build (`bin/NightreignBossLab.dll`, 17:26).

**In game:** the owner's 20:55 first encounter session exposed the three issues fixed in START HERE. The updated
implementation has not been observed in game. Verified earlier:

- param writes;
- field boss pieces;
- the secret Nightlord;
- the census;
- one roaming spawn (old code path).

## 10. Current working state

- Branch `minecraft-import`; HEAD `89c46c7`; everything above is uncommitted.
- The owner-fix DLL is built and installed at `bin/NightreignBossLab.dll`; check the process before any later build/install.
- `data/poopreign/config.json`:
  - `dev.fast_days.enabled = false`;
  - `nightlord.hidden_unlock_flag = 999999000` (verified; keep).
- The run state is `state/poopreign_run.json`. The plan is re-derived from the seed at load, so pool and curve edits
  apply immediately.
