# Current owner play-test revision ? 2026-11-02

See [NIGHTLORD_PLAYTEST_REVISION.md](NIGHTLORD_PLAYTEST_REVISION.md) for current
scope, installation evidence, live checks and remaining content holds.
**58 designs; 41 Boss Lab graphs ready**, including 9 explicitly experimental
existing PARTIAL imports. 48 final placements, 6 Night 2, 2 Night 1, 2 rare POI.
Custom final expedition activation remains off. Sif's native model collision was
fixed; Goblin Party, 150-body Granny Party and 128-demon splits passed live checks.
The rest of this file records earlier implementation checkpoints.

# Custom final Nightlords — native systems implemented 2026-11-02

The owner will author **all final/day-3 Nightlord fights** in a separate pool.
Vanilla Nightlords instead belong to the **general boss roster**. Night 1 and
Night 2 remain their own boss pools; they are not the custom final Nightlord pool.

The owner subsequently requested implementation of the required systems and
shared health bars. The custom native adapter is now implemented, DLL-built and
offline-tested; a real Demon Ruins final-arena map/event package passed native
file round trips. **Custom activation remains off; no final package was installed
and no game was launched.** The separate adapters for transferred vanilla
Nightlords in the general boss roster are still pending.

## Current implementation and health bars

### Boss Lab spawn-list tab

**F1 -> Boss Lab -> Nightlords** lists all 50 authored fights. Select a ready
entry and click **Spawn Nightlord encounter**, or press **F2** after selecting
it. **Stop / clear encounter** or **F3** cancels queued spawns and removes test
actors. Use **Large open field (m16)** before spawning large groups. The list
shows each unavailable fight's actual content blocker. Currently 24 tests are
ready: 16 use available complete contracts and 8 include existing PARTIAL DS1
imports for experimental manual testing. The remaining 26 need named actors,
source encounter mechanics or model-collision repairs. All 50 now have explicit
counts/timing under the owner's delegated choices.
F5 heals the active test actors; F6 kills the active phase so the test can advance
through its ordinary transition gates. It waits for batch creation before
allowing that skip.

The test runner consumes the same exported graph as the native final adapter.
It handles clear barriers, overlapping joins, individual-parent branches,
repeated waves and intermissions, with one test HUD bar per current phase. It
waits for an entire requested batch before releasing its AI; it does not turn
50 simultaneous actors into smaller waves. Missing/unloaded actors cannot clear
a test. Loading/warping, stopping or switching to a regular boss cancels the test.
This preview does not enable custom expeditions or write run completion flags.
It is a Boss Lab test, not evidence of native expedition reward/completion flow.

Refresh the list after authoring/import changes, then press F12:

```powershell
tools/.venv/Scripts/python.exe tools/poopreign/nightlord_lab.py
```

Output: `data/poopreign/nightlord_lab.json`. Authored-source snapshots prevent
stale recipes from silently spawning after workbook edits. Source encounters
needing linked/mirrored special controllers remain visibly blocked in the lab.
Command-file equivalents: `nightlord custom.nightlord.demon_ruins` and
`stopnightlord`. Preview runtime: `src/poopreign/nightlord_preview.*`.

- `tools/poopreign/nightlord_graph.py`: deterministic clear barriers, overlapping
  joins, per-parent death branches, explicit stagger timing, repeats, independently
  selected non-meta intermissions and complete canonical boss batches.
- `tools/poopreign/nightlord_native.py`: native reserved actors/events in the open
  `m19_00_00_00` final arena. Original boss actors and combat constructor calls are
  removed before map creation. No original/proxy boss is killed to grant victory.
- Native events require observed creation/backread and genuine member deaths.
  Every phase, branch, repeated wave and intermission must complete before the
  original `90075901` final victory/reward tail runs. The source result transition
  from 7512 through the result banner to 7000 is retained. Combat bodies have no
  duplicated currency/loot allocations; this does not certify reward balance.
- The installed manifest owns final menu routing (anonymous base expedition row
  0), custom fight identity and phase tracking. Ordinary selection cannot supply
  a replacement Nightlord when the custom pool has no eligible design.
- **One native HUD slot**, with serialized ownership as anchors die: simultaneous
  bosses, overlapping reinforcements and surviving branch siblings share a bar.
  Cleared gauntlet stages, repeated waves and intermission fights each get a fresh
  bar. A solo boss's death-separated source phases also get separate bars;
  continuous carry-HP transformations preserve their source pool. Future rounds'
  actors are excluded from the current health group; no future names or total
  phase counts are displayed. For the nesting doll, the Asylum opening gets its
  own bar; Strays and the Firesages that overlap surviving siblings share the next.

Native actor budgets are separate from the ordinary 24-actor DLL budget: default
128 per overlapping final round and 1,024 reserved across the full fight. Exact
counts are never reduced to fit. The goblin regression compiles all 500 Fulings
and nine complete intermissions within the native event/flag namespaces.

**Current content readiness:** 24 Boss Lab tests are ready, including Silly Goblin
EXTREME's full 500 Fulings and nine boss intermissions. Eight use existing
experimental PARTIAL imports; their native expedition eligibility stays blocked.
All 16 complete-contract designs passed real map/event/message preview round
trips, including Performance Test's 448 reserved source actors. Stage-entry
conditions are inlined to conserve persistent flags without reducing the roster.
The 26 remaining holds are content/mechanic/collision issues, with exact reasons.
See [NIGHTLORD_IMPLEMENTATION_STATUS.md](NIGHTLORD_IMPLEMENTATION_STATUS.md).
An implemented system does not turn source placeholders into imported bosses.

The owner asked to keep preparing while the game runs and Claude works on
Rathalos. No DLL build, live mod installation, game launch or game control was
performed in this continuation. Native final activation remains off. All staged
packages are noninstallable previews beneath `extracted/`.

```powershell
# Regenerate every available complete-contract preview, without installing.
tools/.venv/Scripts/python.exe tools/poopreign/nightlord_stage.py
```

Explicit choices: [NIGHTLORD_ENCOUNTER_CHOICES.md](NIGHTLORD_ENCOUNTER_CHOICES.md).
Shared damage policy and Taurus fix: [ENEMY_COMBAT_POLICY.md](ENEMY_COMBAT_POLICY.md).

Verification in this continuation: 84 focused Python checks pass (including
all-50 recipe structure, complete workbook rule/count round trip, explicit
survivor joins, unmapped branch refusal, experimental-only admission, model
shadowing, 350-boss flag-budget regression and combat policy). The existing
NightlordPreviewTests executable also passes. The lab's experimental warning
text source change awaits a later DLL build. No new in-game verification is
claimed.

Reproducible isolated preview (no regulation build, install or game launch):

```powershell
tools/.venv/Scripts/python.exe tools/poopreign/native_encounters.py --mode universal --seed 201030 --force-nightlord custom.nightlord.demon_ruins --final-preview
```

Outputs: `extracted/poopreign/custom_nightlord_preview/201030/`, including the
round-tripped map/event/message overrides, plan and pending-design reasons.
Preview packages are explicitly refused by the installer. A complete native
package build can include custom finals via `--force-nightlord <custom ID>` or
the enabled custom-pool configuration; installation additionally requires that
configuration to be enabled. Do not uninstall/rebuild the current package merely
to refresh a design workbook. First perform a dedicated native final HUD/flow
gameplay check before claiming the fights are verified or enabling routine play.

Validation: DLL build succeeded; all six CTest checks passed; 23 custom-final,
27 native adapter/rollback, 18 universal randomizer and three preflight Python
checks pass. The actual Demon Ruins preview passed NrTool's native MSB/EMEVD/message
round trips. This is structural/offline evidence, not an in-game HUD, performance,
multiplayer, reward or completion observation. Rathalos/MHW import files untouched.

## The two workbooks

- [Nightreign_Spawn_Difficulty.xlsx](Nightreign_Spawn_Difficulty.xlsx): all
  ratings, research and general roster integration status. The current catalog
  contains **1,042 identities with numeric ratings**, including discovered
  reference assets, support identities and complete-fight planning rows.
- [Nightreign_Custom_Nightlords.xlsx](Nightreign_Custom_Nightlords.xlsx): the
  owner's custom **final** Nightlord design workbook, now containing **50 approved designs**. Add or edit ideas here.

The original v8 workbook remains intact as historical source material. Its accepted
custom ideas have moved to the final Nightlord design pool; their old Night 1/2
and POI placements no longer apply to future selection.

## Approved idea transfer — 2026-11-02

The owner requested that the approved ideas in
`Poopreign_Encounter_Ratings_and_Enemy_Groups_v8 (1).xlsx` become Nightlord fights.
Transferred **49 Night Boss ideas** (23 marked APPROVED and 26 marked SELECTED),
plus the explicitly approved **Demon Ruins** POI fight: **50 unique designs**.
Proposed-only swarms, ordinary imported single-boss rows, rejected brainstorms,
and the paused Hollow Knight roster were not transferred. The proposed POI
**Silly Goblin Time** remains distinct from approved **Silly Goblin EXTREME**.

All transferred designs have status **APPROVED** as owner-approved compositions,
weight 1 and stable `custom.nightlord.*` IDs. Original scores 11/12 are retained in
the Source Archive; their new numeric scores cap at 10 for the shared 1–10 scale.
This normalization changes neither composition nor the original recorded score.

Names, counts, pre-boss phases, stage order, branching death spawns, overlapping
stages, random intermissions and special rules are preserved. For example:

- **The Elden Ring Experience** retains Margit through Radagon/Elden Beast in order.
- **Silly Goblin EXTREME** retains 10 waves of 50 Fulings, all 50 at once, with nine
  independently selected complete boss encounters between waves and no recursion.
- **Fat Cuck Nesting Doll** retains death-triggered branches and surviving siblings.
- **Demon Ruins** retains all 50 Taurus Demons and its cramped-fight intent.

**Source Archive** retains every original row and exact structured recipe. **Stages**
exposes unresolved actors/counts rather than substituting them. Advanced rules
are retained in `stage_rules_json` and `actor_rules_json` during workbook edits.
Originally unspecified timing is now resolved under the owner's explicit
delegation: named half-health joins, 3/8/15-second stagger intervals, and Ashina's
20-second survivor join. Those choices change executable Stages, while the
Source Archive remains unchanged.

Transferred legacy IDs are archived under `transferred`, outside selectable
`entries`, in `data/poopreign/pools/encounters.json`. The metadata generator and
universal custom Night 1/2 selector reserve those IDs against future reuse.
`MOVED_TO_CUSTOM_NIGHTLORD` rows in the old status report link to their new IDs.
Other Night 1/2 and POI designs remain separate. No installed package was changed.

The authoring pool still has **zero enabled entries**; actual custom runtime
selection is baked into the native package. All 50 designs have readiness
receipts for installation/gameplay verification and missing actors or unresolved
rules. This historical transfer alone did not make the fights playable.

Transfer utility: `tools/poopreign/migrate_nightlord_ideas.py --scope all`.
It preserves existing owner edits on a repeat run. Backups of both source and
destination workbooks/data: `backups/nightlord_idea_transfer_20261102_011800_957621/`.
No tests, validators, game launches, DLL/regulation builds, package compilation
or installation were performed.

## Writing a custom fight

Use **Nightlord Designs** for one row per whole fight: name, difficulty (1–10),
weight, DRAFT/APPROVED/SHELVED status, arena preference, description and special
rules. Stable IDs begin `custom.nightlord.`. Weight defaults to 1. Transferred
entries are real owner-approved designs, with gameplay integration still pending.

Use **Stages** for the composition. Each row names one actor and its count; rows
with the same design ID and stage number appear together. Stage numbers start at
1. Available trigger descriptions are `start`, `previous_cleared`, `health_below`
and `delay`; `of`, `fraction` and `delay_s` specify their conditions. Other rules
can be described in plain language for later implementation.

**Actor Reference** provides registry IDs, ratings, source kind, availability and
integration holds. Prefer the first phase of a complete encounter: successors
and companions remain part of that encounter. A reference row is not permission
to spawn a helper or an isolated body from a complex vanilla fight.

Every saved design gets a numeric rating. Import assigns a clearly provisional
9.5 target if an unfinished DRAFT has no score; APPROVED rows require an explicit
owner score. Approval means design approval, not verified controller/arena support.
The **Design Readiness** sheet names pending dependencies. Special-rules text is
not automatically executable game logic.

```powershell
# Save authored ideas to design JSON and refresh the disabled pool receipts.
tools/.venv/Scripts/python.exe tools/poopreign/nightlord_workbook.py import --workbook "docs/Nightreign_Custom_Nightlords.xlsx"

# Recreate the workbook from saved design data and current actor catalog.
tools/.venv/Scripts/python.exe tools/poopreign/nightlord_workbook.py export
```

These commands perform metadata/workbook operations only. They do not run the
game, tests, controller exports, package compilation or installation. Exporting
recreates the workbook, so import saved workbook edits before exporting it again.

## Separate pool and no fallback

Authoring source: `data/poopreign/custom_nightlords.json`.
Reserved pool: `data/poopreign/pools/custom_nightlords.json`, identity
**`custom_nightlord`**, currently empty. C++ pool parsing recognizes that reserved
identity and requires custom entries to be isolated `custom.nightlord.*`
encounters; a vanilla menu entry cannot be inserted as a custom fight.

`config.json` → `nightlord.custom_pool` records the intended `custom_only` policy
and `allow_vanilla_fallback: false`. **`enabled` remains false.** The compiler now
emits the actual native custom adapter only for a complete eligible design;
forcing an unavailable design refuses compilation without a substitute. Launch
preflight requires the installed adapter receipt, real final map/event hashes,
completion segments, private per-round HUD policy and consistent configuration.
The design importer emits readiness receipts, not installed game content. A
metadata switch alone cannot claim that the native package is installed.

## Vanilla Nightlords move to the general boss roster

`data/poopreign/vanilla_nightlord_bosses.json` catalogs **18 complete vanilla final
fights**, including known DLC and enhanced menu variants. The Deep of Night menu
row is a mode and is not counted as another boss. Whole fights have one planning
entry; source actor and phase references do not add lottery votes.

Each planning row has a numeric rating: standard finale anchor **9.5**, enhanced
anchor **10**. These are explicit source-role estimates, not researched rankings
against one another. Their intended pools are the general boss/field/POI/Night
boss pools, with the existing rating bands and clearance constraints applying.
They are excluded from the owner's custom final Nightlord pool.

Every transferred fight is currently **PENDING_ADAPTER**, disabled for selection.
The universal compiler reports those pending complete-fight identities rather
than pretending a lone Nightlord model is the full fight. Existing native
Nightlord phase/arena exclusions remain. Future adapter work must register a real
canonical full encounter; changing a planning status alone cannot make it eligible.

The custom workbook's **Vanilla Boss Transfers** sheet exposes this list and its
pending reasons. The main difficulty workbook also contains the same rated
complete-fight entries.

## Rating completeness and future imports

`Catalog Coverage` in the difficulty workbook reports the full rating inventory.
Unknown assets and support objects have explicit provisional reference scores and
an **integration hold**. A number does not classify an actor as hostile, establish
progression evidence, or make an incomplete import selectable. Known provisional
combat scores remain clearly labeled; gameplay certification is not implied.

The active Rathalos import files were not modified. Its missing rating is covered
by a **held provisional central reference** pending Claude's importer metadata.
An importer's `boss.json` `spawn_difficulty` profile takes precedence over that
central placeholder. This lets the shared catalog be complete without changing
Claude's assets, controller, import builder or availability.

Both agents must give future imports an explicit reviewed rating and source
rationale. `difficulty_workbook.py sync` now adds visible numeric provisional
records on hold rather than leaving blank ratings; it does not approve them for
combat. Only a deliberately reviewed central profile with the hold released, or
valid importer-supplied inline metadata, can clear that rating gate. Original
controller, phase, status and asset checks still apply.

Pre-expansion workbook/data backups:
`backups/nightlord_pool_setup_20261102_000626/`.
