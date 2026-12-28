# Encounter organization revision — 2026-11-08

**2026-11-09 latest owner choices:** all eight pending decisions are resolved.
The six new POI leader recipes, castle-only Pontiff/Frozen Court and removal of
Void Incursion are installed on seed 201030. Exact rosters/counts/HP are in
[POI_LEADER_CHOICES.md](POI_LEADER_CHOICES.md). Global review rows and night/final
designs are unchanged; these are local leader variants. There are 19 POI themes
and one castle-only roster reference, with zero undecided themes.

**2026-11-09 earlier runtime update:** the daytime POI/castle migration is now installed
on seed 201030; [WORLD_ENEMY_SPAWNING.md](WORLD_ENEMY_SPAWNING.md) supersedes the
planning-only runtime status below for that scope. All vanilla POI/castle
compositions remain options. Existing Night/Nightlord fights are preserved and
their planned revisions remain deferred. Shifting Earth content is vanilla.

POI rosters have been consolidated from 67 narrow area groups to **21 broader
theme pools**, with **eight** needing a boss or bossless-encampment choice.
All 26 selected POI boss identities remain represented. Explicit compatible
cross-game sharing is authorized: Rotten/Bonemass share Draugrs and swamp undead;
Ogres support the combined Burg/Parish/asylum garrison. Long-arm Centipede,
Crystal Lizard and Angel Pilgrim are pre-night reserves rather than separate POIs.
Putrescent Knight, Commander Gaius and God-Devouring Serpent are field bosses;
Margit retains its vanilla Night 1 fight with no imported duplicate.

The revised rosters are ready for owner review:
[Nightreign_POI_Enemy_Groups.xlsx](Nightreign_POI_Enemy_Groups.xlsx) and
[POI_GROUP_WORKFLOW.md](POI_GROUP_WORKFLOW.md). **Needs a boss** includes the
owner's option to choose **Bossless encampment** instead of adding a leader.
TUNG is a separate global super-rare exception across all ordinary enemy themes,
not an ordinary member of any source-area group. These groupings are not installed.

Night 1/2 encounter design is now in
[NIGHT_ENCOUNTER_DESIGNS.md](NIGHT_ENCOUNTER_DESIGNS.md) and
[Nightreign_Night_Encounters.xlsx](Nightreign_Night_Encounters.xlsx): 18 Night 1
(including the retained vanilla Margit),
26 Night 2, eight duo designs, five source-content/phase holds. Health-led
ratings and proposed night-only HP caps are new authoring data, not activated
runtime encounters. The separate generic import-stat correction and 1-HP TUNG
were installed while preserving the exact existing native encounter choices.
Concurrent MHW rebuilding after that installation requires its own final
regulation/package refresh before launch preflight is current again.

Owner direction supersedes the older three-pool design and rating-led placement
policy for this revision. The owner completed the encounter review and supplied
the blank-row rules. Choices and notes have been imported. Runtime pools and the
installed package have not been migrated. Accepted results:
[ENCOUNTER_REVIEW_RESULTS.md](ENCOUNTER_REVIEW_RESULTS.md).

The five boss groups are Night 1 (enemies then boss), Night 2 (enemies then boss),
Nightlord, field boss, and POI boss. POI bosses have associated enemy groups from
their source areas or an explicitly compatible theme. Existing enemy spawn positions remain; the new
selection should produce coherent themed groups instead of independent random
enemy replacements. Groups need not have similar numbers of enemy types; a POI
containing mostly or entirely one enemy type is allowed.

Elden Ring, its DLC, and Nightreign count as **one game** for grouping. Distinct
original and native-reworked boss versions remain distinguishable in the review.
Native DS1/DS2/DS3 crossover bosses belong to their original source games.
Monster Hunter: World is included. Helldivers 2 is excluded for the owner's later
system. Hollow Knight is inventory-only and remains paused in its separate 2D
arena runtime. Existing custom encounter recipes and placements are preserved.

After the later explicit corrections, the review has 62 Nightboss, 50 Field boss,
and 24 POI boss selected rows (aliases are not extra encounter votes). Notes can
request multiple roles and specify Night 1, Night 2, or Nightlord. These explicit
roles override ratings. For the completed review, an unfilled import becomes an
ordinary enemy; an unfilled vanilla Nightreign entry retains its existing role
and placement. This resolves 44 remaining blank imports to enemies and preserves 111 blank
vanilla entries. Imported ER versions are imports for this rule, even though ER
and Nightreign share a game group. Do not use source-game labels to infer origin.

Ignore difficulty ratings for enemy grouping. Remaining unspecified night tiers
may use ratings provisionally; do not reassign the owner's explicit choices or
blank-row defaults by rating. The owner plans to redesign ratings later. This
does not discard HP/damage scaling, content holds, phase/companion contracts,
physical clearance requirements, or other technical readiness checks.

The owner's Black Forest creatures + The Elder example describes the desired
source-area relationship, not an automatic field/POI assignment for The Elder.
Do not invent missing enemies. Compatible themes may share guards across games;
missing boss-specific actors still need an explicit plan later.

## Owner review

Open [Nightreign_Boss_Field_Review.xlsx](Nightreign_Boss_Field_Review.xlsx), **Bosses**
tab. Choose **Nightboss**, **Field boss**, or **POI boss** in **Encounter type**;
describe the encounter in **Encounter notes**. The owner has finished this review:
blank imports are enemies and blank vanilla entries stay unchanged. Nightboss
leaves the exact night unassigned; specify Night 1, Night 2, or Nightlord in notes
if desired. Notes can describe enemy types, counts, waves, phases, timing, area
themes, companions, and other details. The owner can alternatively
send names grouped by game in chat. Original/native versions and separate group
compositions can be selected independently.

[BOSS_FIELD_REVIEW.md](BOSS_FIELD_REVIEW.md) is a plain list of the same review
entries. The workbook has an **Actor reference** tab for every boss/miniboss
catalog row, including later phases, helpers, aliases and native stat variants.
**Authored fights** lists all existing custom designs with their current placement.
Partial, planned, shelved, body-only and paused entries are explicitly visible;
choosing one never enables it or claims it is ready.

Native contracts with the same named model composition share one review choice;
their exact registry IDs remain in the workbook. Different duos/groups remain
separate. Native compositions are existing encounter records, not newly assigned
area groups. This inventory does not certify complete source encounter mechanics.

```powershell
# Initial export (refuses to overwrite an existing workbook)
tools/.venv/Scripts/python.exe tools/poopreign/boss_review.py export

# Save edited choices to the planning JSON; never touches runtime pools
tools/.venv/Scripts/python.exe tools/poopreign/boss_review.py import

# Only after the owner explicitly finishes review: accept blank-row defaults
tools/.venv/Scripts/python.exe tools/poopreign/boss_review.py import --complete

# Refresh while preserving and validating workbook choices and notes
tools/.venv/Scripts/python.exe tools/poopreign/boss_review.py export --refresh
```

Planning policy and imported choices live in
`data/poopreign/encounter_rework.json`, under `review.boss_choices`. Exact notes
are preserved. `review.resolved_choices` records effective roles, source provenance,
readiness holds, and the reason for each assignment. `choices_complete` is now
true on the owner's explicit "done". The workbook's SHA-256 is recorded and the
original completed file was backed up before the five explicit owner corrections;
unrelated rows and notes were verified unchanged. If imports change during review,
reconcile any changed checklist identities before importing/refreshing; the tool
rejects missing, repeated, or unknown review IDs instead of losing choices.

The roles permit the overlap expressly requested in notes: The Pursuer is both
field and POI, Midir is field and Night 2, Rathalos/Nergigante/Vaal Hazak are field
and Night 1, and Granny is Nightboss plus a much weaker POI variant. Freja adds
field placement while retaining its native Night fight. No numeric Granny HP
multiplier was specified. The owner's eight selected Everdark/special vanilla
Nightlord rows are explicit Nightlord candidates, not automatic fallback entries.

Artorias's imported/native duplicate is resolved to the native Nightreign DLC
contract by the owner's note. Nameless King and King of the Storm must likewise
be treated as the one native fight, not two independent boss entries. Original
notes about two Capra dogs, the Ornstein/Smough duo, all three Ruin Sentinels and
Looking Glass Knight's shield summons remain encounter requirements. The source
game of Looking Glass Knight is DS2; the original note is retained verbatim.

Next: owner reviews the eight unmatched theme pools and chooses a boss or
bossless encampment. Native site-level theme selection and activation remain pending.
Existing authored recipes are separate; individual selections do not rewrite them.
