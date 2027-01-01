# Claude -> Codex handoff (2026-10-31, evening)

Read `AGENTS.md` first (rules), then this file. Everything below is **uncommitted** on `minecraft-import`.

**Codex implementation installed (2026-10-31):** read
`docs/UNIVERSAL_RANDOMIZER_PROGRESS.md` before the historical audit below.
Universal seed 201030, Wither/Mithrix retained; central scaling and native/imported
pools are implemented, offline and targeted live checks passed. See that file
for exclusions and unverified Night/party conditions. Usage/rebuild:
`docs/UNIVERSAL_RANDOMIZER.md`. The audit below describes the earlier state.

## 0. Codex continuation (2026-10-31; read before the original plan)

The read-only scaling recorder is implemented, built and tested in game:
`src/lab/scaling_survey.{hpp,cpp}`, `game::ActiveSpEffects`,
`tools/scaling/survey.py`, `tools/scaling/README.md` and
`tests/test_scaling_survey.py`. Command: `scalingsurvey start|once|stop [label]`
in `logs/lab_cmd.txt`. Off by default; no stat/effect writes.

**Read section 0 of `docs/RANDOMIZER_SCALING_ANALYSIS.md` before implementing
central scaling.** The original plan had several material assumptions wrong:

- 114 candidate effects have static NPC references; the whole family is not runtime-only.
- 194 of 224 audited imports already declare 7740. Adding 7750 alongside it risks double scaling.
- DS1 final conversion ratios already include 7750; divide out its rate when generating base stats.
- DS3 DLC has three crossover references (Nameless King, Storm, Dancer), with different HP conversions.
- The actual installed plan has **one recorded fallback**, not the old 2,267 snapshot:
  242 maps / 8,970 encounters / 11,135 members. Still audit all native hostile placements,
  rather than equating the compiler's fallback count with complete coverage.
- Active effect-list membership does not establish a contributing stat multiplier.
  7440 has `bGameClearBonus=1`; observed HP did not include its nominal HP rate.

Two offline sessions yielded 45,072 modded-map and 15,290 native-map actor
samples, with no unreadable effect lists. Native-map capture had CRUDREIGN
disabled and zero live param writes. Day 1 observed; **Day 2, active Night fights,
area/depth controls and party sizes 2/3 remain unverified**. A 23:59 circle clock
did not activate Night 1 while the player stayed outside the final area.

**Restored and closed:** the game is not running. The exact staged seed 201030
package was reinstalled after the native capture, without rerolling or rebuilding
parameters. All **489 installed file hashes match** the pre-test state; Wither /
Mithrix, config and run state preserved; dedicated BossLab save restored to its
pre-native-test snapshot. Backups: `backups/scaling_survey_20261031/`. Launch
preflight passes. DLL build, all four CTest checks, ten Python survey checks and
`validate_roster.py --assets` pass. Original DS1 edits were not touched.

Central scaling, universal pools/mode and multiplayer implementation are still
pending. Tung/Granny last owner-facing fixes were not gameplay-retested here.
The numbered original handoff below is retained for history; use the corrected
facts above and the analysis file for subsequent work.

## 1. Work done this session

| Item | State | Resume file |
|---|---|---|
| **TUNG** (Tung Tung Tung Sahur, UE 5.8), c6600, registry `tung.tung_tung_tung_sahur` | Installed, **owner-tested and approved**. Last fix (angel death screen drawn on every Draw path) built, awaiting owner retest | `TUNG_IMPORT_PROGRESS.md` |
| **Granny** (DVloper, Unity IL2CPP), c6610, registry `granny.granny` | Installed, **owner-tested and approved**. Last fixes (default idle clip + loop seam blend, white glowing eyes via C[AMSN]_Glow[Int]) installed, awaiting owner retest | `GRANNY_IMPORT_PROGRESS.md` |
| **Universal randomizer + scaling** (owner brief, pasted 2026-10-31) | Priority 1 static research done; **nothing implemented** | `docs/RANDOMIZER_SCALING_ANALYSIS.md` |

### Files this session (all uncommitted)
- New: `src/lab/tung_ai.{hpp,cpp}`, `tung_config.cpp`, `granny_ai.{hpp,cpp}`, `granny_config.cpp`, `tools/tung/*`,
  `tools/granny/*`, `bosses/TUNG/`, `bosses/Granny/`, `TUNG_IMPORT_PROGRESS.md`, `GRANNY_IMPORT_PROGRESS.md`,
  `docs/RANDOMIZER_SCALING_ANALYSIS.md`, this file.
- Modified: `src/lab/lab.cpp` (Tung / Granny controllers, `tung_screen` tick + draw via an RAII guard at the top of
  `Draw()`, Tung hit -> random boss swap), `src/lab/arena2d.{hpp,cpp}` (public `InstallHooks`, `SetCameraOverride`
  with pitch + explicit vertical FOV, applied in ComposeHook when no 2D arena runs), `registry.{hpp,cpp}` (types
  "tung", "granny"), `CMakeLists.txt`, `tools/validate_roster.py` (tung / granny branches), `.gitignore`,
  `data/enemies.json`, `data/poopreign/installed_rows.json` (CRUDREIGN reinstall).
- **Not from this session** (pre-existing uncommitted, leave as found): `data/ds1_mission.json`,
  `tools/game_window.sh`, `tools/lab_test.sh`, `DS1_OPTIMIZATION_PROGRESS.md`, `tools/convert/ds1_bosses_a_source.py`,
  `tools/ds1/dsr_params_dump.py`.
- Lab folders outside the repo: `C:\GameMashups\TungRefLab` (TUNG copy, Dumper-7 + CUE4Parse-Natives builds, saves
  backup), `C:\GameMashups\GrannyRefLab` (Cpp2IL build + ISIL / diffable-cs output). Steam installs were only read.

## 2. Hard-won facts (also in the progress files)

- **Regulation rebuilds with CRUDREIGN installed**: `build_sekiro_regulation.py --install` refuses while
  `extracted/poopreign/native_owned.json` exists. Do the full cycle, in this order:
  1. `tools/poopreign/native_encounters.py --uninstall`
  2. `tools/convert/build_sekiro_regulation.py --install`  (skipping this left Tung's rows out: he spawned at 39 HP)
  3. `tools/poopreign/native_encounters.py --install --seed 201030 --force-night1 night.wither --force-night2 night.mithrix_king_of_nothing`
  Then diff `extracted/poopreign/native_package/201030/plan.json` against a copy taken before. The first reinstall
  this session reshuffled 8968/8970 picks (registry changed since Oct 30); later ones were identical. Old plan kept in
  `extracted/poopreign/native_package/plan_201030_before_tung.json` (owner informed).
- New imports are excluded from CRUDREIGN automatically ("runtime registry rejected combat controller").
- `lab::Draw()` returns early when the F1 menu is closed: anything that must draw in normal play goes before that
  return (Tung uses a scope guard at the top).
- Camera control: `arena2d::SetCameraOverride` (verified CSPersCam compose hook RVA 0x372800; hooks install lazily).

## 3. Next task: the owner's universal randomizer brief

Owner priorities (verbatim brief is in the conversation; the summary and data are in
`docs/RANDOMIZER_SCALING_ANALYSIS.md` section 5):
1. **Finish Priority 1** (Day 1 recorder/capture now done; see section 0): runtime survey of which SpEffect families (7100-7900, 19300/19500, 610/620, 4410, 8040)
   the game applies to vanilla enemies by day / night / area / party size - DLL logging via `game::HasSpEffect` on
   vanilla field enemies and bosses in one short agent session (`tools/lab_test.sh`). Also look for DS3 crossover
   characters in Nightreign's DLC rows.
2. Central scaling (`data/scaling.json` + generator) replacing the per-pipeline scales (RoR2 / Sekiro / Minecraft /
   Valheim / DS3 / Granny constants listed in the analysis section 4); attach the role SpEffects (7750 for bosses)
   so Nightreign's own progression applies once; scale every attack source (AtkParam, bullets, impact host hits).
3. Unified pools from registry + catalog (vanilla included), duos / companions and phase chains as one entry,
   Night 1 = entries with a boss health bar, weight 1 per encounter.
4. CRUDREIGN "universal" mode in `native_encounters.py`: replace every supported native placement from the pools
   instead of the workbook; report each remaining fallback (last seed: 2,267) with its reason. Owner: camps / POIs
   must not stay vanilla.
5. Validation offline (coverage, distribution over seeds), then in-game; multiplayer synchronization is **not**
   provided by the current adapter - say so rather than claim it.

The owner does gameplay testing; short agent tests are fine when quality is in doubt. Never build/install while
`nightreign.exe` runs.
