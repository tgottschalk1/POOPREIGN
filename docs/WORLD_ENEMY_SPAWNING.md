# Daytime enemy spawning

**Latest installed update:** the owner's completed POI placement review and notes
are applied; castle slots now separate common troops, knights and Troll/Crucible
replacements, with capped specialist casters. Exact changes and receipt:
[PLACEMENT_REVIEW_APPLIED.md](PLACEMENT_REVIEW_APPLIED.md).

**Latest owner review/fixes:** use
[Nightreign_Enemy_Placement_Review.xlsx](Nightreign_Enemy_Placement_Review.xlsx)
to assign groupings to POI types and review 2–4-enemy Night approaches. See
[SPAWN_REVIEW_WORKFLOW.md](SPAWN_REVIEW_WORKFLOW.md). Shorter world perception and
boss-bar distances plus fight-only Looking Glass phantoms are installed on seed
201030, receipt `daytime-201030-20261109-154611`. New placement choices and Night
lineups remain review-only; existing night/final map content is preserved.

Owner revision: 2026-11-09. The daytime compiler selects a coherent enemy theme
for each POI, preserves the game's original spawn positions, counts and native
variation gates, and selects that theme's reviewed POI leader. Species are
alternatives within a roster; they do not have to occur in equal numbers.
Difficulty ratings do not filter ordinary guards or accepted POI leaders.

**Installed:** seed 201030, Minecraft mansion castle. Receipt:
`extracted/poopreign/native_package/daytime-201030-20261109-134723/audit.json`.
92 focused Python tests, real-template scenarios for all six POI leader recipes
and all six castle options,
native binary round trips, regulation preservation and launch preflight pass.
Full in-memory audits passed for seeds 201030 and 17, preserving the installed
night/final fights in both. Regenerating 201030 reproduced every installed choice.
No game was launched; expedition gameplay remains for the owner to test.

The original vanilla composition is a whole-site pool option at every supported
site. Selecting it retains its actual actors, variations, scripts, leader and
rewards. It does not assemble a substitute group from a generic native-enemy
pool. Every existing native variation can still be chosen by the game's own
layout/variation lottery. Native compositions stay at their compatible locations.

All eight owner decisions are resolved: six new POI leader recipes, castle-only
Pontiff/Frozen Court, and removal of Void Incursion. See
[POI_LEADER_CHOICES.md](POI_LEADER_CHOICES.md) for exact guards, counts and HP.
The workbook now contains 19 POI theme rows plus the castle-only Frozen Court
reference. Exact chat choices/notes were saved after backing up the original.
Later choices in the yellow columns are consumed on generation. Bossless themes can use genuinely bossless
sites; they do not erase a native leader's completion or reward contract.
Individual import holds and boss-specific requirements remain enforced. Granny's
POI option remains held until its requested much weaker HP variant is authored.
This does not block other leaders or their shared guard rosters.

## Castle

The three castle layouts and fixed central-world-tile guards share one theme
roll. The approved alternatives are:

| Approved option | Theme | Ordinary guards |
| --- | --- | --- |
| 1 | Minecraft mansion | Pillagers, Vindicators, Evokers, Minecraft Iron Golems |
| 2 | Ashina fortress | Sword soldiers, gunners, Taro mallet/bell troops, Chained Ogres |
| 4 | Corrupted royal castle | Both Winged Knights, greatsword Cathedral Knights, Mimics, both Pus of Man variants |
| 5 | Frozen court | Both Pontiff Knights, Fire Witches, Giant Slaves, Boreal Outrider Knights |
| 6 | Fallen knight fortress | Charred Loyce Knights, all three Ringed Knight loadouts, Judicators |
| Vanilla | Original native castle setup | The game's existing Banished Knight, Troll or Crucible Knight layout |

Chained Ogre's guard exception is castle-only. Its reviewed POI-leader option
remains separate. Unapproved garrison option 3 is not a castle theme; its
previously reviewed POI roster remains available outside the castle.

Castle leaders use the reviewed **field-boss** pool independently of the guard
theme. Normal field candidates have rating **1 <= rating < 6.5**; elite candidates
have **6.5 <= rating <= 10**. Castle and existing elite destinations select the
elite band. The 6.5 boundary retains the earlier elite-band starting point;
the upper bound includes the strongest reviewed field bosses. Pontiff's local
castle-only leader recipe is an additional explicitly approved castle option;
his Night 1 design remains unchanged. No field boss is
promoted/demoted by game, species or guard theme. Physical/source compatibility
still applies. The shared native rooftop boss pieces also serve field locations;
those shared pieces use the same elite tier wherever the game attaches them.

## Deferred scope and existing exceptions

Existing installed Night 1/2 fights, approaches, waves and the final Nightlord
are carried forward. Their map/event binaries, encounter records, HUD names,
controller contracts, helper mappings and actor NPC rows are checked against the
previous package. This pass does not activate the newly planned night designs.

Shifting Earth content remains vanilla. The compiler conservatively preserves
all changed-world map variants, including Forsaken Hollows world variants, plus
the dedicated Rotted Woods pieces. It does not infer their identity from actor
entity IDs, which can retain another tile's namespace. Shared base-game POI and
castle pieces can still carry themes outside those authored changed-world maps.

TUNG retains the independent 1-in-10,000 roll on compatible ordinary slots,
including sites whose normal theme roll selected vanilla. Scripted single-body
slots cannot accept its multi-body successor contract. Deferred maps receive no
rare overlay. The authored 50-Taurus rare POI remains separate. The exact
50-Fuling formation now leads its matching Fuling camp; its separate global rare
vote is removed. The 500-Fuling Nightlord design is unchanged.

## Generate and install

Use the migration wrapper while an owned native package exists:

```powershell
# Stage, round-trip and audit without replacing the installed package
tools/.venv/Scripts/python.exe tools/poopreign/build_world_spawns.py

# Stage and then install after all checks; refuses a running game
tools/.venv/Scripts/python.exe tools/poopreign/build_world_spawns.py --install

# Optional new daytime seed; installed Night choices are still preserved
tools/.venv/Scripts/python.exe tools/poopreign/build_world_spawns.py --seed 201031 --install

tools/.venv/Scripts/python.exe tools/poopreign/validate_native_package.py
```

The wrapper reads the clean combined regulation and availability index from the
existing ownership journal. It stages through the shared regulation builder,
including the hostile-faction policy. It does not rebuild source imports, rebase
the frozen regulation, or install unrelated pending import specifications. The
old package remains installed until staging succeeds. Installation uses the
normal uninstall/install journal and restores the previous package on failure.

Selection is baked into the package. Continue/new expedition does not reroll the
same installed seed. Locations that reuse the same native site template share
its baked theme; original layout/variation selection still belongs to the game.
Review policy: `data/poopreign/world_spawns.json`. Planning
roster/workbook files remain authoring inputs; their old `runtime_enabled: false`
labels are not runtime switches. Actual installation evidence is
`native_manifest.json -> world_spawns`, plus the staged `audit.json` receipt.
Coverage distinguishes selected/deferred native content from unexplained gaps.
No gameplay test is performed by this build or this migration.
