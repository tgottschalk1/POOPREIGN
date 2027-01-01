# Custom Nightlord content readiness - 2026-11-02

**50/59 Boss Lab graphs ready**: 32 use available complete contracts; 18 include existing PARTIAL imports and are explicitly experimental manual tests. 9 remain blocked by named actors or source encounter mechanics. No partial import was promoted into the native expedition pool.

Owner play-test revisions include shorter approach groups and explicit Night/POI placements. See [NIGHTLORD_ENCOUNTER_CHOICES.md](NIGHTLORD_ENCOUNTER_CHOICES.md) and the custom workbook. Boss Lab data refreshes with F12. The owner authorized closed-game builds and controlled offline checks. Custom final activation stays off, and native gameplay/completion verification is pending.

| Approved design | Placement | Boss Lab readiness / first blocker |
|---|---|---|
| The Ape Convention | custom_nightlord | READY |
| Troll Toll | custom_nightlord | READY |
| Pillager Raid | night2 | READY |
| Black Forest Army | night2 | READY |
| Dragon Party | custom_nightlord | unresolved actor: Kalameet |
| Ornstein & Smough | custom_nightlord | unresolved actor: Super Ornstein / Super Smough (survivor power-up) |
| Bell Gargoyles | night2 | READY (experimental): ds1.bell_gargoyles |
| Headless Ape Duo | custom_nightlord | READY |
| The Four Kings | custom_nightlord | unresolved actor: Four Kings |
| The Monkey Business | custom_nightlord | READY |
| The Undead Union | custom_nightlord | READY (experimental): ds1.gravelord_nito |
| Bugged Out | night2 | READY (experimental): native.c7520.boss, native.c7530.boss |
| Lightning Round | custom_nightlord | READY |
| The Worm Problem | night2 | READY |
| The Swordmasters | custom_nightlord | READY (experimental): ds1.black_knight_sword, ds1.gwyn |
| The Abyss | custom_nightlord | READY (experimental): ds1.artorias, ds1.manus |
| The Worst Zoo | custom_nightlord | READY (experimental): ds1.sif |
| The Fire Department | custom_nightlord | READY |
| The Skeleton Olympics | custom_nightlord | READY (experimental): ds1.gravelord_nito |
| The Royal Rumble | custom_nightlord | READY (experimental): ds1.black_knight_sword, ds1.gwyn |
| The Bug Kingdom | night1 | READY (experimental): native.c7520.boss, native.c7530.boss |
| The Clay Army | custom_nightlord | READY |
| Impocalypse | night2 | READY |
| Solar Catastrophe | night1 | READY |
| The Flying Circus | custom_nightlord | unresolved actor: Sanctuary Guardian |
| The Final Exam | custom_nightlord | unresolved actor: ds2.nashandra |
| Ashina Palace Army | custom_nightlord | READY |
| Eat My Butthole | custom_nightlord | unresolved actor: ds2.nashandra |
| Demon Princes | custom_nightlord | unresolved actor: Demon in Pain + Demon from Below -> Demon Prince complete source encounter |
| The Monkey Industrial Complex | custom_nightlord | READY |
| Oops! All Malenias | custom_nightlord | READY |
| The Fire Nation Attacks | custom_nightlord | READY |
| The Skeleton War | custom_nightlord | READY (experimental): ds1.gravelord_nito |
| The Elden Ring Experience | custom_nightlord | READY |
| The Abyss Watches Back | custom_nightlord | unresolved actor: Four Kings |
| The Family Reunion | custom_nightlord | READY (experimental): ds1.black_knight_sword, ds1.gwyn, ds1.ornstein, ds1.sif, ds1.smough |
| Performance Test | custom_nightlord | READY |
| Fat Cuck Nesting Doll | custom_nightlord | READY (experimental): ds1.demon_firesage, ds1.stray_demon |
| Silly Goblin Party! | custom_nightlord | READY |
| Messmer's Birthday Party | custom_nightlord | READY (experimental): ds1.black_knight_sword |
| Radahn's Daycare | custom_nightlord | READY |
| The Snake Pit | custom_nightlord | READY |
| The Ultimate Gank Squad | custom_nightlord | READY |
| Furnace of Nightmares | custom_nightlord | READY |
| Silly Circus | custom_nightlord | READY (experimental): ds1.sif |
| The DLC Final Exam | custom_nightlord | READY |
| The Lord of Frenzied Flame | custom_nightlord | READY |
| Tickle My Toes | custom_nightlord | READY |
| Finger Your Butthole | custom_nightlord | READY |
| Demon Ruins | poi | READY |
| Silly Goblin Time | poi | READY |
| My Favorite Game | custom_nightlord | READY |
| Granny | custom_nightlord | READY |
| Granny Party | custom_nightlord | READY |
| Thanksgiving in Limveld | custom_nightlord | READY (experimental): native.c4900.boss, native.c7500.boss, native.c7510.boss, native.c7520.boss, native.c7530.boss, native.c7540.boss, native.c7560.boss, native.c7580.boss, native.c7600.boss, native.c7610.boss |
| Don't eat too many chocolates! | custom_nightlord | READY (experimental): native.c7580.boss, native.c7610.boss |
| Sex Party! | custom_nightlord | READY (experimental): ds1.smough |
| The Dragon Breeding Program | custom_nightlord | unresolved actor: Kalameet |
| Kai Cenat Gaming Marathon | custom_nightlord | READY (experimental): native.c4900.boss, native.c4901.boss, native.c7500.boss, native.c7510.boss, native.c7511.boss, native.c7520.boss, native.c7521.boss, native.c7530.boss, native.c7540.boss, native.c7560.boss, native.c7561.boss, native.c7580.boss, native.c7600.boss |

The first blocker can hide further dependencies; the workbook keeps the complete missing/held list. Full source recipes and original rows remain in Source Archive. A ready test graph certifies installed actor/controller availability and choreography, not gameplay fidelity or native final completion.

Sif was relocated from native c5210 to private c9521; original Dancing Lion assets are accessible again. Rathalos/MHW files remain untouched. Goblin Party completed a controlled live check: 500 Fulings and nine fixed Tungs; this checked spawning/transitions, not combat balance. See extracted/poopreign/goblin_party_live_check.json.

## Claude: Boss Lab test + actor mapping (2026-11-02 03:00)

**In-game Boss Lab test (Nightlord tab, command file `nightlord <id>` / `kill` / `stopnightlord`), large open field:**
- Demon Ruins: all 50 Taurus Demons spawned in one batch (~33 ms apart, 1.7 s total), engaged, one shared "Demon Ruins"
  bar; the phase kill cleared every actor and the bar.
- Impocalypse (temporary test counts 6 imps + 2 greater wisps / Imp Overlord + 4 imps): pre-boss wave -> kill -> main
  stage; each stage gets a fresh shared "Impocalypse" bar; the Overlord's own imp summons join.
- Pillager Raid (test counts 4 pillagers / 3 vindicators / 1 ravager -> 3 pillagers / 1 ravager / Evoker): pre-boss ->
  main transition correct. The test then cancelled because the agent harness had toggled player invincibility off,
  the player died and respawned 47 m away (lab tests cancel on warps, by design; the cancel itself is not logged).
- Seen: individual enemy HP bars still float over actors in the lab preview (designs ask `suppress_individual`).
- Test counts were only in the design file for the test run; the file was restored byte-identical afterwards.
- Not tested: the native final-arena package (needs CRUDREIGN reinstalled with the custom pool enabled).

**Actor mapping**: 88 design actors that were text labels now point at existing registry imports (exact labels only:
Minecraft zombies/spiders/skeletons/pillagers/vindicators/ravagers, RoR2 beetles/lemurians/Elder Lemurians/imps/greater
wisps/Clay Templars, Valheim greydwarfs/brutes/shamans/skeletons/trolls/draugr/fulings, DS1 undead soldiers/Balder
knights/Sentinels/Black Knights, DS3 Darkwraiths/Bonewheels, Sekiro Ashina swordsmen/gunners/Chained Ogres, and the
imported named bosses er.* Malenia, Maliketh, both Radahns, Godfrey, Radagon, Rennala, Rykard, Fire Giant, Placidusax,
Messmer, Rellana, Bayle, Midra, Metyr, Romina, ds3.midir). Each keeps its original text in `label`. Group counts stay
unset (owner's call); a single named boss without a number counts 1 (Metyr x5 / Malenia x3 keep the given numbers).
Now blocked only by counts: Silly Goblin EXTREME (Fuling raiding party), Impocalypse (imps, greater wisps),
Pillager Raid (pillagers, vindicators, ravagers), Ashina Palace Army (split of the 30 troops, ogre count, and when
the main stage enters). Still not imported: Sekiro small monkeys, Valheim drakes / wolves / surtlings, Minecraft
phantoms, Clay Apothecaries, DS1 Nito / Four Kings / Kalameet / Silver Knights / skeletons, most vanilla ER enemies.

## Claude: 2026-11-02 first live night-3 custom arena crash

The owner's first real night-3 run (seed 201030, The DLC Final Exam) crashed 0.3 s after the
goop warp into `m19_00_00_00` (`logs/bosslab.log` 16:34:33, dump
`%LOCALAPPDATA%/CrashDumps/nightreign.exe.11404.dmp`). The fault `nightreign.exe+0x214E298` is the engine
panic routine; the dump text is `[...Panic] EneDatMan.cpp(168)`. Panic caller `+0x4D8926`: after a map
lookup miss, EneDatMan allocates a new entry and scans a **fixed 64-slot table** (`[mgr+0x30]`, 64 x 8 bytes)
for a free slot; none free -> panic. Every installed NPC/think row and model exists (checked against the
installed regulation), so the cause is capacity, not missing data.

The custom arena places all 13 bodies of every round in the MSB at map creation (10 distinct models,
13 distinct NPC rows: Dancing Lion, Rellana, Messmer x2, Romina, Midra, Bayle, Putrescent Knight and others),
while the randomized field had 44 distinct enemy models active in the last five minutes (109 for the
session). A vanilla Nightlord creates about three. Fix direction: create only the current round's
bodies (or stream later rounds at runtime), or cap distinct models per final design. Not yet changed.
