# Enemy placement and Night approach review

**Completed review applied:** see [PLACEMENT_REVIEW_APPLIED.md](PLACEMENT_REVIEW_APPLIED.md).
The workbook now includes 26 imported group/castle rows after the fire split,
plus **Applied placements** and **Castle slot roles**. All original filled cells
and notes are preserved. `suggested`, optional `add ...`, case variants and
`fort/small castle` are accepted. The approved POI rules and castle strength fix
are installed on seed 201030; blank Night/vanilla cells retain current behavior.

Open [Nightreign_Enemy_Placement_Review.xlsx](Nightreign_Enemy_Placement_Review.xlsx).
The readable companion is [ENEMY_PLACEMENT_REVIEW.md](ENEMY_PLACEMENT_REVIEW.md).

**Group placements** lists all 20 current imported theme/reference rows and five
approved castle rosters. **Vanilla setups** lists 89 native POI variations,
seven roaming groups and three castle layouts. **Night approaches** covers all
44 planned Night 1/2 fights (52 boss identities). These lists include held
bosses with their actual content blockers; a proposal does not clear a hold.

Edit yellow cells:

- **Your POI types:** choose a type from the dropdown, or type multiple exact
  labels separated by commas. For example: `Fort / small castle, Large encampment`.
  Blank or `Keep current` retains the current policy. `Disabled` requests removal.
- **Your notes:** composition, location, exceptions or other preferences.
- On **Night approaches**, choose **Accept proposal**, **Change lineup**, or
  **Keep vanilla approach**. For changes, enter your lineup and total alongside
  your notes. Leaving a row blank keeps it pending review.

**POI types** explains the real layout families. Central castle is separate from
ordinary forts/small castles. Native compositions remain geometry-bound; a
relocation request is recorded for review, not blindly copied to another map.
**Reserved and removed** explains optional pre-night reserves, the removed Void
Incursion daytime theme, and Looking Glass Knight's fight-owned phantoms.

All proposed Night approaches have **2–4 total enemies**, not 2–4 per spawn point
or repeated waves. Heavier elites use smaller groups. Missing MHW small monsters,
unimported DS2 retainers and other gaps are labeled as explicit borrowed thematic
groups rather than invented imports. Margit's optional three-soldier suggestion
does not replace its existing native encounter or approach. No Nightlord designs
were changed. The revised Night workbook's Enemy wave cells were updated while
preserving every other cell, including owner notes, boss designs and HP plans.

Save the workbook and tell Codex when your choices are ready. The helper can
store or refresh them without changing the installed game:

```powershell
tools/.venv/Scripts/python.exe tools/poopreign/spawn_review_workbook.py import
tools/.venv/Scripts/python.exe tools/poopreign/spawn_review_workbook.py export --refresh
```

Import saves exact text to `data/poopreign/spawn_review_choices.json`; it is a
planning operation. Missing/unknown/duplicate rows and invalid types/counts are
rejected. Refresh preserves yellow-cell choices and exact notes. No review
choices or new Night lineups are activated automatically by editing the file.

## Installed perception and phantom fixes

Installed package: seed **201030**, receipt
`extracted/poopreign/native_package/daytime-201030-20261109-154611/`.
The DLL was rebuilt. No game was launched.

The previous world AI gate was an omnidirectional 30 m acquisition radius with
15 m height tolerance, long pursuit retention and no sight delay. Custom bars
could open at 25 m (damaged targets at 60 m) and stay visible to 60 m. This is why
distant or upstairs imports could react before comparable native placements.

The new acquisition cap is **12 m**, shortened by the original placement's native
`NpcThinkParam.eye_dist` and shorter source-game view/follow ranges. Native source
examples are 10 m for Exile Soldiers, 14 m for Imps and 15 m for Banished Knights.
World actors need 0.25 s in a forward cone (120 degrees total), with 5 m vertical
tolerance. Close contact and damage still trigger retaliation. They lose a
sustained escape after 4 s beyond roughly 20 m or 10 m vertical separation.

Custom world bars additionally require a real engagement receipt and appear at
the actor's acquisition distance, capped at **12 m**; damaged engaged targets may
show a bar within 20 m. Bars release on disengagement or beyond 24 m, as well as
on death/unload/player death. Native scripted HUD contracts remain native.
Actual arena bosses retain arena aggression and their existing HUD behavior.
This is a source-informed approximation, not an implemented wall/terrain raycast
for custom controllers; native-AI actors still have their own engine sensing.

Both Looking Glass phantom identities are excluded from ordinary/independent
lotteries, crypt guards, all proposed approaches and generic DS2 approaches.
Their source definitions, helper NPC rows and Knight shield-summon dependencies
are retained. All 26 old standalone phantom placements were replaced; there are
zero independent phantom encounters in the installed manifest.

All 478 existing night/final encounter records, 36 deferred map/event pairs and
518 actor NPC rows were carried forward. New Night lineups remain proposals;
the global world-awareness correction also applies to existing ordinary wave
actors. Shifting Earth remains vanilla. 102 focused Python tests, eight CTest
checks, native binary/regulation checks, installed-seed reproduction and launch
preflight pass. Owner gameplay verification remains pending.

Original workbooks, plans, sources and DLL were backed up in
`backups/spawn_review_20261109_153317/`.
