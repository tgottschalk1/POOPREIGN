# Daybreak overlap (from a partial download of 2.1.9 Hotfix-1, 2026-12-22)

Source: `C:\GameMashups\DaybreakRef\partial.zip` (first 4.76 GB; read only). Complete: action, asset, chr, event, map,
param. Missing: part of `parts`, then `regulation.bin`, script, sfx, sound. Nothing of theirs is copied into this project.

Method: animation id sets in their anibnd files against ours (`IoU`); 0.86 and up is listed as the same enemy. A model
file does not prove the enemy can be met in Daybreak; that needs regulation.bin and the map placements.

| Daybreak | Ours | Enemy |
|---|---|---|
| c2030 / c2031 | c8700 / c8701 | Rennala |
| c2110 | c8720 | Maliketh |
| c2120 | c8730 | Malenia |
| c2190 | c8750 | Radagon |
| c4720 / c4721 | c8820 / c8821 | Godfrey / Hoarah Loux |
| c4730 | c8830 | Starscourge Radahn |
| c5000 | c8850 | Gaius |
| c5020 | c8860 | Putrescent Knight |
| c5030 | c8870 | Romina |
| c5050 / c5051 | c8880 / c8881 | Midra |
| c5130 | c8900 | Messmer |
| c5200 | c8930 | Metyr (earlier note "keep Metyr" is superseded) |
| c5230 | c8950 | Scadutree Avatar |
| c5300 | c8960 | Rellana |
| c5105 | c5089 | Gyoubu |
| c7020 | c7020 | Demon of Hatred |
| c1310 | c6320 | Boreal Outrider Knight |
| c2240 | c6301 | Vordt |
| c2250 | c6319 | Sulyvahn's Beast |
| c3110 | c6318 | Deep Accursed |
| c3120 | c6341 | Elder Ghru |
| c6210 | c6348 | Corvian Knight |
| c6220 | c6323 | Demon (DS3) |
| c6260 | c6324 | Ringed Knight |
| c8200 / c8201 | c6326 | Crystal Lizard |
| c8300 | c6304 | Dragonslayer Armour |
| c8330 | c6303 | Old Demon King |

From the mod page only, or a weaker match: Gael (c6200, 0.74), Champion Gundyr, Fortissax (c4511 by id), Burnt Ivory
King, Darklurker, Lost Sinner, Sir Alonne, Manus. Possible: Isshin (c5400 by id, animations differ).

Shared chr numbers with different contents (must be renumbered on our side or checked): c2240, c2250, c2710, c5000, c5020,
c5060, c5400, c8200, c8300, c8320, c8330, c8360, c8400, c8410, c8500, c9525, c9526, c9527. Other files both mods replace:
125 event, 109 map, 30 parts, 2 menu, 2 action, 1 material, besides regulation.bin.

## Update, full archive (2026-12-22)

- Method, spawning and the night boss list: `DAYBREAK_IMPORT_METHOD.md`.
- Also covered by in-game name: Gael (both phases), Champion Gundyr, Fortissax, Burnt Ivory King, Darklurker, Lost Sinner,
  Sir Alonne ("Samurai of the Iron Keep"), Manus ("Father of the Abyss"). c5400 is Moon Presence, not Isshin.
- Weapons: 34 of our 35 imported Elden Ring weapons are in Daybreak (not "Greatsword of Damnation").
- No Risk of Rain 2, Monster Hunter, Valheim or Minecraft enemies were found.
- Nothing has been removed on our side yet.
- Plan and decision: `DAYBREAK_ADDON_PLAN.md`.

## Update 2026-12-23: placements checked

- Also theirs, now dropped on our side: Najka (c9518, material number c5030), Seath (c8530 / c8531, c5290), Taurus Demon (c9600, c2250).
- Shipped but placed in no map of Daybreak or the game, so ours is kept: Deep Accursed (c3110), Putrescent Knight (c5020), Scadutree Avatar (c5230),
  Ringed Knights (c6260), Crystal Lizard (c8200), Yhorm (c8410). Limit: characters created only by scripts or bullets are not seen by this check.
- Not the same: their c2710 is not Dark Souls 1's Crystal Golem (skeleton, animations and textures differ).
