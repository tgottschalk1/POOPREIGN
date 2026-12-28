# Spawn difficulty and encounter logistics — 2026-11-01

**2026-11-02 coverage and final-fight setup:**
[CUSTOM_NIGHTLORDS.md](CUSTOM_NIGHTLORDS.md). The main workbook now covers 1,042
rated identities, including reference-only identities and 18 complete vanilla
Nightlord planning rows. Unknowns and unfinished imports have explicit held
provisional scores; they do not gain combat eligibility. The owner will author
final/day-3 fights in the separate `Nightreign_Custom_Nightlords.xlsx`, reserved
pool `custom_nightlord`, with no vanilla fallback. Night 1/2 remain separate.
Activation and complete vanilla Nightlord transfer adapters are still pending.
The sections below describe the original 664-row setup and subsequent research.

**Online research update:** see [SPAWN_DIFFICULTY_RESEARCH.md](SPAWN_DIFFICULTY_RESEARCH.md).
The workbook now includes 52 online sources, per-row citations, progression and
combat-pressure components, and an 81-value rating revision. Individual research
and region-level context are explicitly distinguished; uncertain rows remain
provisional. This remains setup only, with no testing or installation.

**Prepared only. Owner explicitly requested no testing. No tests, validators, game
launches, DLL/regulation builds, native package compilation or installs were run.**
The installed seed and its Wither/Mithrix choices remain unchanged. Rathalos/MHW
files, catalog entries and import metadata were left to Claude; this workbook
intentionally omits MHW until its importer supplies the new metadata.

## Design workbook and authority

Open [Nightreign_Spawn_Difficulty.xlsx](Nightreign_Spawn_Difficulty.xlsx).
It has 664 roster rows, including disabled/planned entries and phase/support rows
for reference. These rows are **not** 664 independent spawn choices: existing
availability checks, canonical encounter grouping, phase chains and companions
still determine eligibility.

The new workbook replaces the **difficulty/spawn logistics** portion of the old
v8 workbook. The v8 file remains unchanged because it also describes authored
enemy groups and custom Night encounters. Those custom Night designs stay off.

Authoritative inputs:

- `data/poopreign/difficulty_ratings.json`: per-registry rating, role, weight,
  source progression, rationale and confidence.
- `data/poopreign/spawn_policy.json`: destination bands, explicit piece mappings,
  world-area estimates and map/slot overrides.
- Optional `spawn_difficulty` in an import's `boss.json`: takes precedence over
  the central rating. Workbook import refuses conflicting inline edits.

The workbook contains Ratings, Location Tiers, Map Pieces, Map Overrides, Slot
Overrides, Needs Review, Sources and Read Me. Filters, frozen columns, rating
colors and Excel input limits make it usable as a review/edit surface. Map Pieces
is a reference sheet; edit its assignments in `spawn_policy.json`.

## Rating scale

All ratings are on the same **1–10** planning scale: 1–2 opening/common, 3–4
early-mid, 5–6 middle, 7–8 late/high tier, 9–10 finale/endgame/DLC. Intended source
progression matters more than speedrun access or the first technically possible
encounter. Optional branches use typical progression, with their uncertainty
recorded. An early boss can rate below a late ordinary enemy.

These are initial design estimates, **not measured combat equivalence**. Ratings
control eligible encounters and selection probability. They do not rewrite HP,
damage, rune rewards, day/party effects or `data/scaling.json`. Matching the actual
difficulty of vanilla Night 1 or Nightlords will require a later balance pass.

Confidence is explicit: `owner_directed`, `estimated`, `provisional`,
`source_verified`, `researched` or `unrated`. `researched` indicates online
evidence reviewed, not measured Nightreign difficulty. Unresolved names/areas are listed in Needs Review;
provisional enemies initially rate 5 and bosses 6 rather than being treated as
opening fodder. Planned/unavailable/support rows do not become spawnable merely
because they have ratings. `source_verified` describes source progression evidence,
not gameplay certification in Nightreign.

Risk of Rain 2 uses earliest normal stage/route plus director credit pressure:
Stage 1 basics are low, Stage 3/4 enemies higher, Stage 5/final routes higher
again. Source miniboss tags on Clay Templar, Elder Lemurian and Void Jailer do not
make them independent major bosses; they are enemy-role profiles here. There is
no invented fixed spawn minute. Workbook columns expose `source_first_stage`,
`source_min_stage_clears` and `source_route`; unknown gates remain blank. Initial
stage assignments are estimates and must be refined for DLC alternative stages
and special/loop cards. Read-only inspection of the owner's generic/Golemplains
director data confirmed stage-clear gate fields, but a complete card/scene audit
was **not** performed.

Minecraft follows the owner's rarity policy: zombie/spider 1, skeleton/creeper
1.5, enderman/pillager 2.5, golem/vindicator 3.5, evoker/vex 5, ravager 5.25.
Wither is 9 and Ender Dragon 9.5. These are chosen design numbers; the source
boss distinction is also described by Mojang's
[Wither article](https://www.minecraft.net/en-us/article/meet-wither).

TUNG is explicitly an **enemy, rating 7, weight 3**. Triple weight applies within
its eligible tiers; it cannot leak into starter churches/camps. Its existing hit
replacement is preserved as a reserved dependency, with the replacement limited
to a rating 6–7 complete boss fight. Clearance checks now include dependencies so
a large replacement cannot bypass an indoor restriction. TUNG still needs a full
encounter slot; a script-preserved one-body slot cannot contain its successor.

Granny is explicitly a **boss, rating 8**, reflecting the owner's health/damage
exception. Her existing 46,134 HP and attacks were not changed.

## Destination bands

| Destination | Eligible rating | Preferred rating |
|---|---:|---:|
| Basic camps and flask churches | 1–3 | 2 |
| Mausoleums, great churches, small forts/castles | 3–5 | 4 |
| Ruins and swamp/rotted castles | 5–7 | 6 |
| Central castle enemies | 7–10 | 8 |
| Affected Shifting Earth enemies | 7–10 | 8.5 |
| Ordinary open-field enemies | 1–5 | 3 |
| Easy-site boss | 1–4 | 2.5 |
| Small castle / mausoleum leader | 3–6 | 4.5 |
| Normal field boss | 4–6 | 5 |
| Elite field / evergaol / strong ruin boss | 6.5–8 | 7.25 |
| Central castle / Shifting Earth boss | 8–10 | 9 |
| Night 1 boss | 6–7.5 | 7 |
| Night 2 boss | 8.5–10 | 9.5 |
| Pre-Night 1 / pre-Night 2 waves | 2–4 / 4–6 | 3 / 5 |

Night 1 is anchored to vanilla Night 1 in the design. Night 2 uses a vanilla
Nightlord anchor, intentionally above vanilla Night 2. An old forced Night 1
Wither pick is outside the new band and will be rejected on a future rebuild;
it does not silently override the owner's new target.

Basic encampment pieces and churches are explicitly mapped to the easiest tier.
Siege/large alternate camps are tier 2. Great Church/mausoleum pieces are tier 2;
small flask churches are tier 1. The Fort piece is tier 2, the small swamp Castle
piece tier 3, and central Castle layouts tier 4. Enemy/boss destination contracts
remain separate. A boss's correction effect alone cannot promote an ordinary
enemy placement into a boss slot.

Piece identities come from existing `map_m60.json` and the local Smithbox NR map
aliases. The **central castle world-tile bounds, Shifting Earth grid bounds and
elite classification are planning estimates pending map review**. They are not
claimed as measured engine area volumes. Only the estimated affected geography
of a Shifting Earth variant becomes hard, not every tile in that variant.
An explicit `map_overrides` or `slot_overrides` record can correct a particular
map or `map/part-name` / `map/entity-id`. Unknown sites use the open-field band.

## Selection and implementation

Universal compilation now annotates canonical fights with these profiles. All
selection paths supply a destination: scripted single actors, full encounters,
POIs, field slots, Night waves and Night bosses. A whole encounter uses the
highest member/phase rating, plus modest pressure for simultaneous root actors;
phases/companions remain one draw. Custom Night designs, if enabled later, use
the same profiles and bands.

Inside a strict band, draw weight is
`profile_weight * exp(-abs(rating - target) / 1.5)`. Normal profile weight is 1;
TUNG is 3. Empty compatible bands stop package generation with a named error;
they are not widened to late enemies. The compiler still rejects incomplete
controller/assets/phase contracts. Each emitted record carries its destination,
band, effective rating, confidence and profile weight. Rating/policy hashes are
captured in the future package's registry receipts.

Relevant code: `tools/poopreign/difficulty.py`, `difficulty_workbook.py`,
`initial_difficulty_ratings.py`, `native_encounters.py`. The future universal
audit was updated to check bands and weighted distributions, but **was not run**.
Existing tests asserting the old uniform-selection behavior have not been
updated or run in this no-testing task.

## Editing without testing or installing

```powershell
# Refresh the spreadsheet from JSON and current registry metadata.
tools/.venv/Scripts/python.exe tools/poopreign/difficulty_workbook.py export

# Apply spreadsheet edits to the authoritative design JSON only.
tools/.venv/Scripts/python.exe tools/poopreign/difficulty_workbook.py import --workbook "docs/Nightreign_Spawn_Difficulty.xlsx"

# Discover new entries with held provisional numbers; review before use.
tools/.venv/Scripts/python.exe tools/poopreign/difficulty_workbook.py sync
```

`seed-existing` is a one-time initial-data convenience; it adds estimates only
for missing rows and never overwrites existing profiles. Do not use it to bless
new imports. Import/export/sync do not run the compiler or game and do not
install files. An inline profile remains authoritative over the spreadsheet.

To activate later, close the game and use the documented uninstall/package cycle
in `UNIVERSAL_RANDOMIZER.md`, without the old forced Night 1 Wither argument.
The current instruction is **setup only**: activation, structural checks, seed
audits and gameplay testing are deferred until requested. No current installed
package result should be presented as evidence for this new policy.

## Required for every future import — Claude and Codex

Before offering a character to the universal randomizer, add a central entry or
put this profile in its `boss.json` (example numbers only):

```json
"spawn_difficulty": {
  "rating": 6.5,
  "role": "boss",
  "weight": 1,
  "source_progression": "Source game's mid-to-late main route; name the area/milestone",
  "basis": "Explain first intended appearance, optional-route caveats and any owner exception",
  "confidence": "estimated"
}
```

For RoR2 also record first eligible stage/route, known stage-clear gate and
credit-cost pressure, with evidence. Add source links and evidence scope for all
imports; distinguish progression facts from community opinions and editorial
numeric adjustments. For Minecraft use commonness/rarity while
keeping its two bosses high. A role must reflect independent source combat:
summons, later phases and support objects remain dependencies. Weight stays 1
unless the owner requests a preference. Export the workbook after adding the
profile. Missing/invalid profiles are excluded with a named reason rather than
silently receiving a default rating. Never change availability or install an
unfinished import just to fill a band.
