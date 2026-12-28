# Online difficulty research — 2026-11-01

The workbook now includes a research pass using **52 online sources** across
Dark Souls I/II/III, Sekiro, Bloodborne, Risk of Rain 2, Valheim, Minecraft and
Elden Ring. **81 rating values changed**; other rows gained references or clearer
evidence labels. TUNG's rating-7 enemy/weight-3 preference and Granny's rating-8
boss preference remain unchanged. Rathalos/MHW remains excluded and untouched.

No tests, validators, game launches, builds or installations were performed.
These are design-data edits. The installed encounter package is unchanged.

## How the numbers are chosen

Source-game progression supplies the base. Mechanics and player experiences can
adjust it, usually by at most 1.5 points in either direction:

`rating = clamp(progression_rating + challenge_adjustment, 1, 10)`

The numbers are **our editorial design choices**, not published wiki ratings,
poll averages, measured cross-game equivalence or Nightreign playtest results.
Progression remains the main input. Mist Noble is an explicit weak-encounter
exception: midgame access should not make a nearly defenseless enemy hard.

The spreadsheet exposes the base, adjustment, community notes, sources, review
date and evidence scope. The final `rating` column remains authoritative for
later manual balancing; the historical components do not recalculate it.

Player opinions are useful context, with limits:

- Use difficulty responses, rather than favorite-boss votes. The Bloodborne
  survey contains separate categories, and those categories tell different stories.
- A subreddit discussion or convenience poll does not establish universal
  consensus. Disagreement and build dependence remain visible.
- Do not count joke responses about Mist Noble as evidence of difficulty.
- Separate the fight from its runback, source arena, preparation, summons,
  equipment, elite aspects and modded variants. Transfer only the pressure that
  plausibly belongs to the imported encounter.
- Keep editions and patches distinct. Bedrock Wither reports do not directly
  describe a Java-derived import. Early access to a DLC does not automatically
  make its intended challenge an opening tier.

## Examples of changes

| Entry | Before | After | Reason |
|---|---:|---:|---|
| Mist Noble | 5.5 | 1.5 | Midgame location, exceptionally weak direct fight |
| DS3 Mimic | 7.5 | 4 | Already appears on the High Wall; early optional elite |
| Clay Templar | 7 | 5.5 | Earlier normal routes than Stage 4, with strong but counterable ranged pressure |
| Magma Worm | 4.5 | 6 | Correct baseline Stage 3 environment instead of Stage 2 |
| Parent | 8 | 6.75 | Expanded pools mean Sky Meadow is not an exclusive first-appearance gate |
| Gwyn | 10 | 9.25 | Final progression remains high; source parry dependence tempers the ceiling |
| Covetous Demon | 5 | 3.5 | Mid-route placement with unusually low reported combat challenge |
| Ludwig | 9 | 9.75 | Late DLC plus strong difficulty responses, distinct from popularity |
| Moder | 8 | 7.5 | Fourth-biome position retained; preparation/counterplay moderates pressure |
| Deathsquito | 8.5 | 8 | Dangerous Plains encounter, but fragile and counterable in an informed duel |

Mist Noble's weak combat is documented by
[Gamepressure](https://www.gamepressure.com/sekiro-shadows-die-twice/mist-noble/zfc0ff)
and the [chronological Sekiro guide](https://www.powerpyx.com/sekiro-shadows-die-twice-boss-guide-all-bosses/).
The [High Wall walkthrough](https://www.neoseeker.com/dark-souls-iii/walkthrough/High_Wall_of_Lothric)
places the Mimic early. The
[DS2 community ranking](https://www.reddit.com/r/DarkSouls2/comments/hu0xbt/)
and [Bloodborne survey](https://www.reddit.com/r/bloodborne/comments/gzam2a/)
inform bounded challenge adjustments; neither supplies this mod's numeric scores.

There are also source-label corrections: Stray Demon is an Asylum return fight,
The Rotten belongs to Black Gulch, Smelter Demon belongs to Iron Keep, Corvian
Knights belong to Ariandel, and the imported multi-life Monk is True Monk.
Maliketh's successor now shares its endgame encounter context instead of being
misclassified by the generic “Black Blade” name match.

## Risk of Rain 2: route, time and credit pressure

The online [director table](https://riskofrain2.wiki.gg/wiki/Director) describes
map-specific cards, costs and stage conditions. The
[older table](https://riskofrain2.fandom.com/wiki/Directors) helps distinguish
baseline pools from newer expansion changes. Greater Wisp can appear early:
[its high cost](https://riskofrain2.wiki.gg/wiki/Greater_Wisp) and
[Stage 1 player reports](https://www.reddit.com/r/riskofrain/comments/1mzsagi/)
contradict a universal Stage 2 lock.

`source_first_stage` is not always `source_typical_stage`. A Queen summon can
produce a Beetle Guard before ordinary director pools do. Earlier expansion
routes can coexist with a monster's familiar late-stage baseline. Special Void
encounters and alternate finales do not have a universal numbered-stage unlock.
There is no invented fixed minute at which every run begins spawning a monster.

The workbook records known credit costs and separates earliest/typical stages,
stage-clear gates and route caveats. Current online expansion tables are **not
claimed to match every card in the owner's installed version**. Void Jailer has
no invented stage number. Parent, Imp and Elder Lemurian retain explicit earlier
expansion-route caveats rather than being labeled exclusively Stage 5/3/4.

Direct wiki.gg/Fandom page access was restricted for some pages; their visible
search-index excerpts were used where they contained the needed facts. Source
Catalog marks those records `search_excerpt`. No unavailable text was invented.

## Coverage and remaining uncertainty

| Evidence scope | Rows | What it means |
|---|---:|---|
| Individual or encounter | 92 | Named subject reviewed; final rating still an inference |
| Area context | 517 | Source route/region context consulted; specific actor variant not individually audited |
| Identity unresolved | 53 | Source identity/area unresolved; explicitly provisional |
| Owner override | 2 | TUNG and Granny preferences retained |

Many rows are native variants, companions, phase bodies or unavailable planned
imports. They are not 664 independent playable encounters. A region-level
reference does not verify every model variant's first placement. Unknown numeric
IDs stay provisional rather than being given invented source identities.

This research does not resolve the provisional geographic bounds in the spawn
policy or prove that a chosen Night 1/2 rating equals its vanilla target in actual
combat. No map, controller, availability or stat scaling changes were made here.

## Where the evidence lives

- Workbook: **Source Catalog** has clickable references and access notes.
- **Row Citations** maps each rating row to its references.
- **Research Changes** records previous/new values and reasons, including
  source-label corrections with unchanged numeric scores.
- **Research Coverage** distinguishes individual review from area estimates.
- `data/poopreign/difficulty_ratings.json` contains the row metadata.
- `data/poopreign/difficulty_research.json` contains methodology, sources,
  coverage and change records.

The pre-research JSON and workbook are preserved in
`backups/spawn_difficulty_research_20261101_230541/`. No saved workbook rating
edits differed from JSON at the start of this pass.

`tools/poopreign/research_difficulty.py --apply` reproduces this curated pass;
**do not rerun it over later owner balance edits**. Normal workbook exports keep
the research columns and citation sheets without recomputing ratings. Future
imports should cite relevant source data and, when used, clearly labeled player
opinions, while retaining the same evidence-scope distinction.
