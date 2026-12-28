# POI group review

**2026-11-09 latest:** all eight owner decisions are resolved and installed.
There are 19 POI themes plus a castle-only Frozen Court reference. Pontiff is
castle-only; Void Incursion is removed. Exact leaders/counts/HP:
[POI_LEADER_CHOICES.md](POI_LEADER_CHOICES.md). Individual source/variant holds
remain excluded. Whole vanilla setups remain included. See
[WORLD_ENEMY_SPAWNING.md](WORLD_ENEMY_SPAWNING.md) for runtime scope, receipts and
regeneration. The workbook and generated roster remain authoring documents; their
historical planning-only labels are not the installed activation switch.

Open [Nightreign_POI_Enemy_Groups.xlsx](Nightreign_POI_Enemy_Groups.xlsx).
**POI rosters** places each broader theme beside its possible ordinary
enemies, selected boss alternatives, held imports and source-owned summons.
There are 20 roster rows and all 26 original owner-selected POI boss identities
remain represented, plus seven explicit leader recipes (six POI, one castle).
Enemy lists are alternatives, not simultaneous spawn counts.
One-type camps are valid; compatible bosses can share the same enemy pool.
The original 67-pool workbook is backed up under
`backups/poi_theme_revision_20261108_203620/`; it had no owner assignments yet.

**Needs a boss** retains the seven completed chat decisions and exact notes.
There are zero unresolved choices. Yellow columns remain available:

- **Your placement choice:** Assign a boss, Bossless encampment, or blank.
- **Your boss idea:** the boss/encounter you want if you choose to assign one.
- **Your notes:** composition, timing, counts, or other changes you want.

**Bossless encampment** resolves the placement decision without a boss. It does
not create a boss reward or promote one of the regular enemies to a leader.
Blank remains undecided. **Assign a boss** with a text idea records the owner's
design; unavailable actors and incomplete recipes still need their normal import
and encounter checks before gameplay.

The seven decisions are Deep cult/cathedral, Endermen, castle-only Frozen Court,
Fuling raiders, Occupied village/mansion, Overworld monsters and Petrichor swarms.
**Owner leader recipes** lists exact source actors/counts; **Removed themes**
archives Void Incursion. Import holds remain visible; a choice never enables a
held actor. Typed recipes live in `data/poopreign/poi_leaders.json`; changing a
free-text boss idea alone does not create a different compiled recipe.

**Boss requirements** lists per-boss gaps, including Capra's two requested DS1
dogs. That requirement holds Capra's option, not Granny's alternative in the
shared village pool. A compatible borrowed guard pool never repairs a boss's
missing source mechanics, summons or phases.
**Unavailable imports** keeps unported Bloodborne, paused Hollow Knight and
shelved actors outside active 3D groups. **Vanilla unchanged** retains the native
baseline separately; ER/DLC/Nightreign share one game group.

MHW remains in scope. Its reviewed monsters have field/night assignments and no
ordinary small-monster roster or selected POI bosses, so there is no invented
MHW guard group. **Game overview** explains this explicitly. Existing authored
50-Taurus and 50-Fuling rare POIs remain separate with their exact counts.

```powershell
# Save owner decisions and exact notes; updates planning data only
tools/.venv/Scripts/python.exe tools/poopreign/poi_group_workbook.py import

# Refresh while preserving all editable choices/ideas/notes
tools/.venv/Scripts/python.exe tools/poopreign/poi_group_workbook.py export --refresh
```

Canonical roster specs: `tools/poopreign/poi_group_specs.py`.
Resolved roster data: `data/poopreign/poi_groups.json`.
Owner decisions: `data/poopreign/poi_group_choices.json`.
Readable list: [POI_ENEMY_GROUPS.md](POI_ENEMY_GROUPS.md).
These theme rosters are review data, not installed map replacements.

## Consolidation and corrections

Source areas are references rather than separate mandatory pools. Burg, Parish
and asylum troops now share an Undead garrison pool with the two Ogre variants.
Minecraft village guards and mansion forces share one Occupied village/mansion
pool. Bonemass, The Rotten and Demon of Song share the swamp/rotten-undead pool.
Cross-game sharing follows explicit visual/combat themes; species keep their
original identities and are not balanced to equal numbers of enemy types.

**Pre-night reserves** lists Long-arm Centipede, Crystal Lizard and Angel Pilgrim
with its registered Angel companion. They no longer create narrow POI pools;
these are available design reserves, not automatically inserted into every night.
Endermen and Void Jailers retain their distinct one-type themes.

**Boss corrections** records Putrescent Knight, Commander Gaius and God-Devouring
Serpent as field bosses, and Margit as the existing vanilla Night 1 fight. Their
imported bodies are excluded from ordinary enemies. Serpent and Margit aliases
do not add duplicate encounters. These corrections are also saved in the boss
review workbook and effective role data. Margit is visible in the night workbook
as a retained vanilla encounter, without a replacement approach or HP cap.

## Global rare TUNG

Owner instruction: TUNG should be super-rare and able to appear at any location.
`data/poopreign/rare_enemies.json` specifies a tunable 1-in-10,000 chance per
compatible ordinary hostile enemy slot. It is a separate global roll across
POIs, encampments, fields and Night waves, independent of game/area themes and
difficulty bands. It does not replace a boss or friendly/safe-area NPC.

`rare_enemies.py` / the native compiler remove TUNG and its aliases from normal
weighted draws, so the old favorite weight cannot make it common. The separate
seeded roll retains collision/arena checks and source script ownership. A slot
that cannot support its first-hit successor contract is not forced to accept it.
Explicit authored encounter recipes retain their exact actors/counts.

The one-base-HP correction and first-damaging-hit replacement remain. New rarity
takes effect in a freshly generated native package; it is not a DLL per-frame
spawn chance, and continuing the same baked seed does not reroll it. The workbook
shows whether the installed manifest has recorded this new policy. No native
package or game was changed during this grouping pass; concurrent importer work
remains separate.
