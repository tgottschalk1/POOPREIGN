# 2026-11-09: completed placements and castle strength installed

Owner workbook imported with `suggested` expansion, additions and exact notes;
runtime groups now obey accepted POI types. Sif's forest association removed.
Mixed fire roster split into DS1 Demon Ruins (Firesage held or exact 50-Taurus
recipe) and RoR2 fire creatures (Elder Lemurian leader). Explicit castle leaders
bound to presets: Frozen/Pontiff, royal/Aldrich, fallen/Dragonslayer Armour.
MC/Ashina remain independent elite choices without those bound leaders.

Castle guards follow common/knight/heavy source positions. Evoker/Golem only
replace original Troll/Crucible heavy spots; Evoker maximum one per alternative
layout. Seed 201030 reduces 36 castle Evokers across alternative templates to two
(one each in Troll/Crucible alternatives), none in ordinary or knight slots.
Royal/Frozen/Fallen keep native basic troops where no common imported troop was
approved. All six real castle scenarios pass, including named-leader matching.

Installed `extracted/poopreign/native_package/daytime-201030-20261109-171330/`:
86 map/event pairs; 1,614 records; zero unexplained supported gaps. 478 night/final
records, 36 binary pairs and 518 actor rows unchanged. 110 Python checks and seed
audits 201030/17 pass; installed choices reproduce; launch preflight passes.
No game launched; no DLL/source imports rebuilt. Full decisions, preserved raw
notes, defaults for the newly split groups and workflow:
[PLACEMENT_REVIEW_APPLIED.md](PLACEMENT_REVIEW_APPLIED.md).

# 2026-11-09 earlier: perception/phantom corrections and placement review

Installed seed 201030, receipt
`extracted/poopreign/native_package/daytime-201030-20261109-154611/`.
DLL rebuilt: local 12 m capped, front-facing acquisition replaces 30 m omni
acquisition. Original placement eye distances can shorten the cap. New engagement
SpEffect 99991003 gates nearby custom HUD bars; 25/60 m bar triggers become 12/20 m
and bars release by 24 m or disengagement. Native scripted HUD and arena boss
contracts remain; custom controllers do not gain an unimplemented LOS raycast.
Both Looking Glass phantoms are shield-summon-only; 26 standalone placements
removed, source Knight summon dependencies retained. 102 Python + eight CTest
checks, native round trips/regulation preservation, seed reproduction and launch
preflight pass. No game launched.

Owner review workbook: `docs/Nightreign_Enemy_Placement_Review.xlsx`, with 25
imported groupings, 99 vanilla setups and 44 small Night-wave proposals covering
52 boss identities. Yellow columns let the owner select one/multiple POI types,
write exact notes and accept/change proposed Night lineups/counts. Every proposal
has 2–4 total actors; no shield phantoms. Original night boss stages/HP/holds and
all workbook cells except the draft wave descriptions were preserved. New Night
lineups and placement edits are not installed automatically. All 478 existing
night/final records, 36 binary map/event pairs and 518 actor stat rows unchanged.
Workflow/details: `docs/SPAWN_REVIEW_WORKFLOW.md`. Source/worksheet/DLL backup:
`backups/spawn_review_20261109_153317/`.

# 2026-11-09 earlier: owner leader choices installed

All eight pending decisions are resolved; see
[POI_LEADER_CHOICES.md](POI_LEADER_CHOICES.md). Six new POI leader recipes,
castle-only Pontiff/Frozen Court, Void Incursion removed. Minecraft settlement
guards are now Pillager/Vindicator only. Enderman leader trio has 1.5x HP; normal
Endermen remain at 1,000 base HP. Fuling camp uses the exact existing 50-Fuling
recipe and formation; the 500-Fuling Nightlord is unchanged. Boss-review rows and
notes remain byte-for-byte unchanged. Original workbook/data backup:
`backups/poi_leaders_20261109_133901/`.

Installed seed 201030; receipt
`extracted/poopreign/native_package/daytime-201030-20261109-134723/`.
123 map/event pairs; 2,631 encounter records; 2,750 original hostile parts replaced,
3,573 intentionally native supported parts and zero unexplained supported gaps.
All 478 night/final records, 36 binary map/event pairs and 518 actor NPC rows are
unchanged. Shifting Earth remains vanilla. Native MSB/event/message round trips
and regulation preservation pass. 92 focused tests and real-template scenarios
for all six POI recipes pass; complete audits for seeds 201030/17 pass, including
reproduction of every installed 201030 choice. Launch preflight passes. No game
launched, DLL rebuilt or source-game import changed.

# 2026-11-09 earlier: daytime themes installed, nights deferred

Owner approved castle options 1/2/4/5/6 and retained all vanilla castle/POI setups
as complete composition choices. Implementation and regeneration:
[WORLD_ENEMY_SPAWNING.md](WORLD_ENEMY_SPAWNING.md).

Installed seed **201030**, receipt
`extracted/poopreign/native_package/daytime-201030-20261109-124835/`.
One theme per POI; castle layouts/world tile share one roll. This seed has the
Minecraft mansion castle. Ordinary guard selection ignores ratings; POI leaders
follow reviewed roles and matched themes. Castle leaders independently draw from
reviewed elite field bosses. Field tiers share one approved roster, split at 6.5
(normal below, elite at/above, up to 10), subject to source/geometry compatibility.
Explicit open-arena restrictions also cover older DS2/DS3 dragon/giant imports
whose registry definitions lacked that clearance metadata.

The 36 deferred map/event pairs were copied byte-for-byte; all 478 night/final
encounter records and 518 actor NPC rows are unchanged, with HUD/controller/helper
checks. No newly authored night waves, duo designs or night HP caps activated.
Changed-world/Shifting Earth overrides are removed through the ownership journal
to restore vanilla; dedicated Rotted Woods pieces are also retained. This
conservatively leaves DLC/Forsaken Hollows world variants vanilla too.

121 total map/event pairs; 2,565 encounter records. Coverage reconciles all 6,455
hostile source parts: 2,682 replaced, 3,641 intentionally native supported slots,
132 unsupported native parts, **zero unexplained supported gaps**. Counts include
mutually exclusive native variations/layouts, not simultaneous active actors.
Shared regulation append preserved all 18,269 pre-existing rows and 250 untouched
entries (9,517 appended rows include carried-forward night/helper allocations).

83 focused Python tests pass. Each of the five imported castle themes and the
vanilla choice passed real-template scenario checks. Native map/event/HUD round
trips and regulation preservation passed. Install and launch preflight passed.
Full in-memory audits for seeds 201030 and 17 have zero unexplained supported
gaps; seed 201030 regenerates every installed choice exactly. Audit:
`extracted/poopreign/universal_seed_audit.json`.
Eight unresolved POI choice pools, individual source holds, Capra's two dogs and
Granny's uncalibrated weaker POI variant remain held. Owner workbook choices and
notes are read without rewriting the workbooks. No game was launched. The DLL
and source-game imports were unchanged.

# 2026-11-08: health-led night designs and import-stat correction

See `docs/NIGHT_ENCOUNTER_DESIGNS.md` / `docs/Nightreign_Night_Encounters.xlsx`.
The 51 unique selected ordinary night bosses form 17 Night 1 and 26 Night 2
designs, with eight duos and five retained content/phase holds. Every chosen boss
is covered once. New waves, duos and 10k/18k night-only neutral-HP caps are authoring
data only. The owner's original review workbook and separate Nightlords remain.
Revised night ratings use 70% corrected HP, 20% progression reference, and 10%
independent editorial mechanics; actual gameplay calibration remains pending.

Installed general correction removes the inherited 7740 x1.58 HP/x1.5 attack
template bonus from affected imports, retains genuine ER source conversion, and
fixes the shared-NPC TUNG override to 1 base HP. Later nonselectable source phases
are normalized too. HD2's 35 existing stat records are unchanged. The exact old
plan was reapplied: seed 201030, all 6,191 encounter choices and every map/event/
message hash retained; existing final DLC Exam retained. No game or DLL build.
28 focused Python checks and eight CTest checks pass. Installation receipt:
`extracted/poopreign/native_package/balance-20261108-173647/balance_receipt.json`.

Launch preflight passed at the stat-fix install. Subsequent active MHW builds
changed Radobaan/Fatalis/catalog files and made their registry hashes stale again.
Those concurrent builds need their final regulation/native-package refresh;
do not bypass the validator or rehash incomplete importer output. Owner was
asked who owns that final reinstall. Night encounter design is complete and
does not depend on that install coordination.

# 2026-11-02 (Codex): complete rating catalog and custom final Nightlord design pool

See `docs/CUSTOM_NIGHTLORDS.md`. Both workbooks regenerated:
`Nightreign_Spawn_Difficulty.xlsx` (1,042 numerically rated identities; provisional
reference items remain held), `Nightreign_Custom_Nightlords.xlsx` (empty owner
design template with whole-fight, stages, actor reference and readiness sheets).
18 complete vanilla final-fight planning rows, including DLC/enhanced variants,
are assigned to the GENERAL BOSS roster, not the owner's `custom_nightlord` pool.
Their whole-encounter adapters remain pending; original exclusions retained.

New custom design JSON, empty reserved pool, import/export tools and custom-only /
no-fallback policy are prepared. C++ recognizes the reserved pool; Python compile
and preflight gates refuse activation until the final-arena/menu/completion
adapter exists. Activation is off. Night 1/2 unchanged. Rating completeness does
not auto-approve unknown models or incomplete imports. A held central Rathalos
reference fills its rating gap; its import files and importer metadata untouched.
No tests, validator runs, game launches, builds or installs. Backups:
`backups/nightlord_pool_setup_20261102_000626/`.

# 2026-11-01 (Codex): source-progression ratings and spawn location bands — setup only

**Online research follow-up:** `docs/SPAWN_DIFFICULTY_RESEARCH.md`. 52 sources;
81 numeric rating revisions; workbook now exposes progression/adjustment,
community notes, clickable citations, change log and evidence scope. Coverage:
92 named encounter reviews, 517 area-context estimates, 53 unresolved identities,
2 preserved owner exceptions. No tests, builds, game launch or installation.
Rathalos/MHW unchanged. Backups: `backups/spawn_difficulty_research_20261101_230541/`.

Owner requested revised difficulty/spawn logistics, then explicitly **no testing**.
See `docs/SPAWN_DIFFICULTY.md` and `docs/Nightreign_Spawn_Difficulty.xlsx` (664 rows).
New `difficulty_ratings.json` + `spawn_policy.json`, workbook round-trip tools,
universal compiler selection/band receipts and future weighted audit are prepared.
AGENTS.md now requires both agents to rate future imports. TUNG is an enemy at 7
with weight 3 and a bounded successor; Granny remains a boss at 8. RoR2 normal
director minibosses have explicit enemy roles. Nights use 6–7.5 / 8.5–10 bands.

No tests, validators, launches, package generation, DLL/regulation builds or
installs were performed. Installed seed/choices are unchanged. Old forced Night 1
Wither is outside the new band and must be omitted from future rebuilds. Source
progression is initially estimated; unresolved rows and map geometry estimates
remain explicit. Existing uniform-selection regression expectations need revision
when testing is authorized. Rathalos/MHW work and metadata were not modified.

# 2026-11-01 (Claude): Night wave + arrival, first phases only, workbook hook, level cap

Owner requests: Night boss must not spawn instantly (native wave first, then the boss
through the particle arrival); only first phases in pools; prepare the custom Night
boss workbook (add none); uncap the level with naturally scaling costs and bonuses.

- **Night sequence**: `Compiler.compile_night_wave` + `compile_encounter(wave=,
  boss_gate=, arrival_sfx=)`. Mirrors common 90055000/90055001/90065910 (details in
  UNIVERSAL_RANDOMIZER.md). Seed 201030 offline plan: 70 Night boss records (35 arenas x 2
  days), 400 wave slots, 0 wave fallbacks, coverage unchanged (6,130 / 6,455, 0 supported
  retained), role audit clean. Non-wave picks are identical to the pre-change code.
- **Phases**: `build_pools` now excludes every registry successor ("later phase of X"),
  not only those whose parent loads. Current data had no leak (0 new exclusions); native
  Night contracts were checked by hand (first-arriving bodies, e.g. c7910 before c7900).
- **Workbook hook**: `universal_pools.custom_night_bosses`, config
  `universal.custom_night_bosses` (off, empty), `build_encounters.py --workbook`.
- Tests: +3 (wave/gate/arrival bytecode, later phase, custom Night gating); 55 Python pass.
- **Seed drift (pre-existing):** the installed 201030 package differed from what today's
  data produce in 2,021 ordinary/POI slots, with the old code as well (eligibility export
  unchanged; cause not identified). The reinstall therefore reshuffled those slots;
  Wither / Mithrix are forced and unchanged. Pools are now 212 enemy / 220 boss /
  219 per Night (old code gives the same on today's data).
- **Installed 2026-11-01**: seed 201030, 6,183 encounters (400 `night_wave`, 70
  `night_boss`), `validate_native_package.py` hashes OK, `validate_universal.py --seeds
  201030` passed (0 supported retained, roles 230 boss / 5,953 enemy). Not yet seen in game.
- **Level cap: done (same day, owner go-ahead).** Cap 999 via PlayerCommonParam 0x6E; costs are the
  engine's own formula (already the vanilla curve continued); stats continue each hero's slope to 127; HP/FP/
  stamina/weapon-scaling curves and the engine's 99 attribute clamp raised to 127 (DLL patch, byte-verified).
  Verified in game: live cap 999, HP +40/level past Vigor 99 (2,060 -> 2,620). Grace level-up past 15 is the
  owner's test. Full write-up: [LEVELING.md](LEVELING.md).

# Universal randomizer implementation, 2026-10-31

Universal mode is implemented and installed for offline play: seed **201030**,
Night 1 Wither, Night 2 Mithrix. Work is uncommitted on `minecraft-import`.
Usage/rebuild: [UNIVERSAL_RANDOMIZER.md](UNIVERSAL_RANDOMIZER.md).
The game is closed and the prevalidation dedicated BossLab save is restored.

## Installed package

- 243 maps, 5,783 encounter records, 5,863 native members.
- Independent inventory: 6,455 hostile parts; 6,130 replaced; 325 retained in
  explicitly unsupported special-map contracts. **Zero retained hostile parts
  in supported expedition/world maps**, including the Mountaintop alias map.
- 432 canonical encounters: 213 enemy, 219 boss, 218 eligible in each Night
  pool. Weight exactly 1 per encounter; phases/companions do not add votes.
- Generated native registry: 420 entries, including 119 complete source boss
  contracts. Runtime: 1,023 definitions, 650 spawnable, 16 multiphase,
  55 companions. Individual native boss bodies require a full encounter
  contract; 29 unsafe native source contracts have explicit exclusions.
- Exact coverage, exclusions, hashes and selections:
  `data/poopreign/universal_report.json`, `data/poopreign/native_manifest.json`.
  Staging: `extracted/poopreign/native_package/universal-201030`.
  Rollback: `extracted/poopreign/native_owned.json`.

## Boss/normal separation correction after owner playtest

The original row-label classifier admitted 67 boss/elite/unsupported variants
to the enemy pool, including unlabelled Godrick, Astel and Godskin rows. The
earlier role-separation claim did not catch that metadata error. Native candidates
now use combat correction tiers as well as role labels: 7740-7769 is boss/elite,
7700-7739 is normal enemy. Major-boss models stay boss-only across staged variants;
neutral/unknown/helper tiers are not ordinary candidates. Existing complete source
boss contracts remain the boss pool, rather than isolated boss bodies.

Destination roles still follow source encounter/placement contracts: a roaming
elite's correction alone must not promote a normal mob slot to a random boss.
Every universal encounter emission now rejects role mismatches. The independent
seed audit checks both every enemy-pool member and every source/destination role.
Regression suite is now 15 universal tests plus 26 native adapter tests.
Same seed 201030 and forced Wither/Mithrix preserved. Install/audit evidence:
`extracted/scaling/universal_role_fix_install.txt`,
`extracted/scaling/universal_role_fix_audit.txt`.

## Implementation

- `data/scaling.json` and `tools/scaling/{profile,build}.py` centralize source
  conversion and final NPC role normalization. Frozen-base builds divide out
  inherited correction before replacing it, avoiding stacked scaling. Initial
  effective balance is retained; Granny's explicit HP anchor is 46,134.
  225 imported NPC rows normalized, 12 generated conversion effects.
- Full `build_sekiro_regulation.py --install` installs
  `data/scaling_runtime.json` and refreshes installed availability metadata.
  Append/amend package builds do not normalize twice.
- `src/lab/scaling.*` captures stat-related effects from the attacking actor;
  `mc_host` queues that snapshot, applies it for the hit, and restores baseline
  afterwards. Unreadable sources skip strikes. Native melee/bullets retain
  their engine owner. No extra mod-side day/party multiplier.
- Live testing caught Minecraft passing a projectile ownership token as an
  actor pointer. All three impact sites now pass `boss`. The regression test
  executes the real Minecraft controller and checks the forwarded actor.
  Valheim's `id_` already is its character pointer.
- `universal_pools.py` derives native NPC/think choices from hostile source
  placements and canonicalizes eligible phases/companions. Full source boss
  groups retain their bodies/offsets. Unsafe ride/shared-health/staged contracts
  are explicitly excluded, rather than approximated by one body.
- `native_encounters.py --mode universal` selects uniformly within roles,
  bakes one choice per slot, resolves forced-night aliases, independently audits
  every hostile part, and rejects supported-map gaps. Shifting Earth aliases
  derive flag namespaces from original actor IDs.
- Tung/Granny have world-adoption controllers. Tung's native marker 99991002
  and creation receipt gate a reserved successor, including lethal hits.
  Parent/successor HUD groups are separate; native events own phase/death/reward.

## Verification

- Five final CTest checks passed: arena plane, controller recovery (including
  Minecraft impact owner), registry load, POOPREIGN engine, scaling impact bridge.
- Python: 26 native adapter, 15 universal pool/scaling, 10 recorder and 3
  preflight checks passed. Package dependency/hash preflight passed.
- Seeds 201030, 17, 20261101 passed coverage/distribution audits with stable pool
  counts: `extracted/scaling/universal_group_seeds.txt`,
  `extracted/poopreign/universal_seed_audit.json`.
- Targeted offline game checks used the authorized launcher and BossLab save.
  Granny spawned at 46,134 HP, chased and hit for 615. Highwayman rendered,
  animated and hit for 45/52. Azula Beastman pair spawned both members.
  Tung's one-point hit triggered a lab replacement.
- Final skeleton build produced repeated impact-host strikes and 119-damage
  hits without unreadable-source warnings. Screenshot:
  `logs/scaling_universal_skeleton_fixed.png`; final `logs/bosslab.log`.
- Actual solo expedition loaded universal native/imported replacements with
  native adoption/animation receipts. Fuling and log Troll rendered and attacked.
  Screenshots: `logs/scaling_universal_landing.png`,
  `logs/scaling_universal_combat.png`; prior session archived in
  `logs/bosslab_before_scaling_*.log`; `logs/poopreign_census.json`.
- One restart exited before title with previously recorded engine exception
  `nightreign.exe+0x214E298`. The subsequent launch completed the final checks.

## Limits / next gameplay checks

- Day 1 has live evidence. Day 2, active Night fights, area/depth differences,
  party sizes 2/3 are not comprehensively measured. Context inheritance is
  implemented; those conditions are not all experimentally verified.
- Multiplayer synchronization is **not implemented or verified** by this adapter.
- Native Tung marker/phase/HUD logic has structural checks, but its expedition
  transition was not triggered live. Lab replacement passed. Tung's angel screen
  and Granny's glowing eyes still need the owner's separate visual approval.
- 325 source placements remain in unsupported special maps, with exact reasons
  reported. Native Nightlord contracts requiring dedicated adapters are excluded.
  Selection is baked per seed, not rerolled on Continue.
- Initial source conversion values include estimates; normal-expedition balance
  still needs owner playtesting. Eligibility is not per-character approval.
- Older DS1 working-tree files were left alone. Hollow Knight remains paused.

Old workbook staging and earlier backups remain in
`extracted/poopreign/native_package/201030`, `backups/scaling_survey_20261031`.
Prevalidation dedicated save: `backups/universal_agent_20261031/BossLab.before_validation.sl2`.
