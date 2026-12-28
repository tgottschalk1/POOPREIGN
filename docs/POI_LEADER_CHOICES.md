# Owner POI leader choices — 2026-11-09

All eight outstanding decisions are resolved. Seven leader recipes were authored;
six are POI leaders and Pontiff is castle-only. Void Incursion is removed from
daytime theme selection. Source actors remain available to their other authored
encounters; no source import or night design was deleted or rebuilt.

| Theme | Ordinary enemies | Leader |
| --- | --- | --- |
| Deep cult/cathedral | Cathedral Knights (mace/greatsword/crossbow), Man-Grubs and sorcerers, Deep Accursed, Evangelists | One Massive Giant Slave, removed from the guard list |
| Endermen | Normal Endermen, unchanged stats | Three Enderman elites, each at 1.5x normal HP (1,500 base HP versus 1,000) |
| Frozen/profaned court | Approved castle guards remain unchanged | Pontiff Sulyvahn, castle-only; no ordinary Frozen Court POI |
| Fuling raiders | Fulings and Deathsquitos | Existing Silly Goblin Time formation of exactly 50 Fulings |
| Occupied village/mansion | Pillagers and Vindicators | One Evoker plus one Ravager; Evoker retains its own Vex summons |
| Overworld monsters | Zombies, Skeletons, Creepers and Spiders | Three Iron Golems |
| Petrichor wandering swarms | Beetles, Beetle Guards, Jellyfish, Lesser and Greater Wisps | Beetle Queen, with her source summons |
| Void Incursion | Removed from daytime themes | None |

The owner explicitly confirmed three tougher Endermen at 1.5x HP, three Iron
Golems, and castle-only Pontiff. These decisions are stored in
`data/poopreign/poi_leaders.json`; editable workbook choices/exact notes are in
`poi_group_choices.json` and the workbook's **Needs a boss** sheet (now all chosen).
**Owner leader recipes** shows compositions and scope; **Removed themes** archives
Void Incursion. The original workbook/data are backed up in
`backups/poi_leaders_20261109_133901/`.

Castle guard rosters are separate from ordinary POI guard lists. The approved
Minecraft castle roster still includes Evokers and Iron Golems. Pontiff joins
the independent castle elite-leader pool, subject to the same rating/geometry
checks, without requiring matching guards. His planned Night 1 role is unchanged;
Beetle Queen's existing field role is unchanged. Existing global boss-review rows
and original custom-night designs were preserved.

The 50-Fuling POI fight is now assigned to its matching theme instead of also
being a separate unrelated global rare leader vote. Its exact actors/formation
and rating are copied from the existing authored POI. The separate 500-Fuling,
ten-wave Silly Goblin Party Nightlord and its intermissions are untouched. The
50-Taurus authored rare POI and global rare TUNG remain separate.

Leader HP is applied only to generated NPC rows for the Enderman leader variant.
The original Enderman NPC row, normal guard draws, and night/final actor rows are
unchanged. Multi-body leaders use the complete native group completion/HUD path;
they cannot enter scripted single-actor replacement slots. Original native
scripted actors that cannot support the group's contract remain explicitly native.

Validation includes 92 focused Python tests, exact workbook choice/note round
trips, real-template compilation of all six POI recipes, and preservation checks
for existing Night/Nightlord records, binaries, helper contracts and stat rows.
These checks do not certify gameplay; no game was launched.

Regeneration and installation use
`tools/.venv/Scripts/python.exe tools/poopreign/build_world_spawns.py --install`.
Current installed receipts are recorded in `native_manifest.json -> world_spawns`
and the native staging directory's `audit.json`.

Installed seed **201030**:
`extracted/poopreign/native_package/daytime-201030-20261109-134723/`.
123 map/event pairs, 2,631 encounter records. All 478 existing night/final records,
36 deferred map/event pairs and 518 actor NPC rows are preserved. The regulation
append preserved every existing source row and untouched entry. Installed HP
inspection confirms 24 generated Enderman elite rows at 1,500 base HP and the
original Enderman row still at 1,000. These totals include alternative native
variations; they are not simultaneous spawn counts. Seed audits 201030/17 have
zero unexplained supported gaps, and 201030 reproduces every installed choice.
Launch preflight passes. No game launched.
