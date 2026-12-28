# Owner placement review applied — 2026-11-09

The completed [Enemy Placement Review workbook](Nightreign_Enemy_Placement_Review.xlsx)
was imported, preserving the owner's original choice strings and exact notes.
`suggested` approves the suggestions that were visible in that row;
`suggested add cathedral` adds Cathedral / great church; leading spaces, case and
`fort/small castle` spelling are accepted without rewriting the raw text.

Runtime type rules are in `data/poopreign/poi_placement_rules.json`. Raw reviewed
cells are archived in `spawn_review_choices.json`. The workbook now shows the
normalized rules on **Applied placements**, current placement in the grouping
rows, and the stronger-enemy rules on **Castle slot roles**. It has 26 imported
theme/castle rows after the fire-group split, with 99 vanilla setups and 44
unchanged Night approach review rows. No original filled cell or note was lost.
The original file is backed up in `backups/placement_acceptance_20261109_170142/`.

## Notes resolved

- Removed Sif's association with Ancient forest guardians. The Elder remains
  its leader. Sif is retained as an unassigned held source identity; it is not
  silently reassigned or enabled. The POI workbook lists it under Unassigned leaders.
- Split the old mixed Fiery demon ruins pool. **Demon Ruins** uses only DS1
  Taurus Demons as guards; leaders are Demon Firesage (still on its existing
  source-content hold) or the exact existing **50-Taurus Demon Ruins encounter**.
- **Petrichor fire creatures** uses Lemurians, Imps and Lesser/Greater Wisps,
  led by one Elder Lemurian. Elder Lemurian is removed from this group's guards;
  other explicitly authored groups using that source identity remain unchanged.
- Cathedral was added for Corpulent horrors, Hollow settlement and Swamp/rotten
  undead as requested. Fuling and Overworld groups include roaming. Petrichor
  highland elders are restricted to Major ruins. Twisted woodland uses the four
  explicitly entered types: cathedral, major ruins, village, fort/small castle.
- Pontiff is associated with the Frozen Court castle preset; Aldrich with the
  corrupted royal castle; Dragonslayer Armour with fallen knights. Minecraft and
  Ashina retain independent elite field bosses and do not inherit Pontiff.

The split fire row had no placement entry. Its DS1 half retains the original
suggested ruins/fort siting as a documented default; the new RoR2 half defaults
to ruins/roaming. These are marked as defaults in Applied placements, with the
original blank cell and exact note preserved. They can be changed in the workbook.

Blank vanilla and Night approach cells retain their previous behavior. The new
2–4-enemy Night approaches remain proposals; no Night boss/Nightlord design was
activated. All vanilla setups stay available at their compatible native geometry.
Shifting Earth remains vanilla. Type restrictions only reuse existing hostile
positions; structure-only/special native maps do not acquire invented guard spots.

## Castle strength and density

Castle replacement now distinguishes original common, knight and heavy slots.
Heavy means the original **Troll (`c4600`) / Crucible Knight (`c2500`) positions**;
knight means Banished Knight / Elder Lion positions. Enemy ratings do not turn
ordinary soldier slots into heavy destinations.

| Theme | Common slots | Knight slots | Heavy slots |
| --- | --- | --- | --- |
| Minecraft | Pillagers/Vindicators | Vindicators | Evokers/Iron Golems |
| Ashina | Sword soldiers/gunners | Taro troops | Chained Ogres |
| Corrupted royal castle | Original native troops | Winged/Cathedral Knights, Mimic | Pus of Man variants |
| Frozen court | Original native troops | Pontiff Knights | Fire Witch, Giant Slave, Boreal Outrider Knight |
| Fallen knights | Original native troops | Charred Loyce Knights | Ringed Knights, Judicator |

Evokers are capped at **one per native alternative layout**. Fire Witches,
Judicators and Mimics also have one-per-layout specialist caps. Where an approved
roster has no ordinary soldier type, compatible original native troops remain;
heavy imports are not used to pad the weaker positions. Global rare TUNG retains
its separate compatible-slot exception.

The shared castle layout roll also supplies the attached castle boss-piece
preset, so guard and explicitly named leader presets agree. Shared native boss
pieces still use the same compiled preset wherever the game reuses that piece.
Named castle recipes do not add extra global night/field lottery votes; original
Night designs and source actor stats remain intact.

Seed 201030 keeps Minecraft castle. The old package had **36 Evoker placements**
across castle alternatives. The new package has **two**: one in the Troll layout
and one in the alternative Crucible Knight layout. These two layouts are
alternatives, not simultaneous. There are none in common or knight replacement
slots. The three layouts and fixed world tile still use the original positions.

## Installed and verified

Installed seed **201030**, receipt:
`extracted/poopreign/native_package/daytime-201030-20261109-171330/`.
86 map/event pairs and 1,614 encounter records; coverage independently reconciles
1,698 replaced source parts, 4,625 intentionally native supported parts and zero
unexplained supported gaps. More vanilla sites remain because the owner's allowed
POI types now constrain the imported themes. Native alternatives are not removed
to compensate for these restrictions.

All 478 night/final records, 36 binary map/event pairs and 518 actor NPC rows are
unchanged. Existing perception/HUD fixes and fight-only Looking Glass phantoms
remain. All 110 focused Python checks pass. Real-template checks cover all five
imported castle presets plus vanilla, slot-strength separation, Evoker caps and
the three named castle leaders. Seeds 201030/17 pass full plan audits, with every
installed 201030 pick reproduced. Launch preflight passes. No game was launched;
the DLL and source-game imports were not rebuilt in this pass.
