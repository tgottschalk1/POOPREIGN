# Roguelike layer for the Daybreak addon (owner's vision, 2026-12-23 16:00)

Builds on DAYBREAK_RUN_DESIGN.md and DAYBREAK_ADDON_CONTRACT.md (places, number ranges, rules). Where they differ, this wins.

## The owner's vision
1. **Endless loop like Risk of Rain 2.** Beating the Nightlord loops back to Day 1 with the character kept (level, weapons, items), then another random
   Nightlord. The first comes from the easy pool, the next from a slightly harder one, and so on; hard ones also scale up. A long run ends in a
   "super ridiculously hard fight that you would need a perfect run to defeat".
2. **Time pressure.** The longer the run has lasted (all loops together), the likelier an invasion. The clock keeps running across loops.
3. **Invasions** (like Margit's): events during the day. Helldivers 2 robots exist ONLY as invasions, nowhere else in a run. Dropships fly in and drop groups;
   the number of ships grows with run progress. Second invasion: pillagers, early only pillagers / vindicators, later evokers and ravagers. More will be added later, so new
   invasions must be data only.
0. **Limveld only.** Nothing of ours goes into the Great Hollow, and no tests there: "very different from limveld" (owner, 2026-12-23).
4. **Power.** Player level uncapped. Passive buff items like Risk of Rain: many different effects, all stack. They come from boss drop orbs and, much weaker, from
   chests, so late chests are worth opening. Weapon passives stay as they are. End state: chaos on screen while the player is strong enough that enemies just die.
5. TUNG kills outright: "it's his thing". Do not change it.
6. Bosses with unique mechanics must be right: Fatalis and Voidling above all, then Mithrix, False Son, then Bazelgeuse, Radobaan and the flying MHW monsters.

## Shared contract
`src/poopreign/run_progress.hpp` (stream loop owns it; header is final, implement it in run_progress.cpp):
`struct RunProgress { double seconds; int loop; int day; double coefficient; bool inExpedition; bool solo; };  const RunProgress& Progress();`
seconds = gameplay time since the run began over all loops (not loading, paused, hold or dead). coefficient = one difficulty number, starting at 1.0:
`(1 + 0.045 * minutes) * 1.15^(loop-1)`; constants in data/poopreign/roguelike.json. Everything that grows (invasion odds, ships, enemy HP / damage from loop 2 on, item
quality) reads it. Vanilla feel on loop 1: enemy stats are not scaled by it before loop 2. The state survives a crash or restart of the game.

## Streams and files
| Stream | Worker | Owns |
|---|---|---|
| lead | Claude main | Hollow Knight fights (hk_*, arena2d, hollow_knight), build_addon.py, regulation.py, every launch and install |
| loop | Claude | src/poopreign/{run_progress,run_state,planner,game,director}.*, src/lab/leveling.*, tools/daybreak/loop_*.py, data/poopreign/roguelike.json |
| invasions | Claude | src/poopreign/{event_director,invasion_runtime}.*, src/lab/hd2_*, data/poopreign/invasions*.json, tools/daybreak/{invasion_*,encounters_stream,runs_*}.py |
| mhw | Claude | tools/mhw/*, src/lab/mhw_think.*, bosses/MHW, data/mhw* |
| ror2 | Astra | tools/ror2/*, src/lab/ror2_*, bosses/RiskOfRain2, data/ror2* |
| items | Astra | new src/poopreign/items.*, data/poopreign/items.json, tools/daybreak/items_*.py, tools/daybreak/loot_*.py |
Shared files (lab.cpp, boss_ai.cpp, registry.*, CMakeLists.txt): small surgical edits only, re-read right before editing, never revert others' work.

## Rules
- Only the lead launches the game. Workers put exact test requests (what to do, which log line or picture proves it) at the end of their report.
- Build in build_<stream> with `-p:PostBuildEventUseInBuild=false`. Never write mod/, bin/, C:\GameMashups\PoopreignDaybreak or the user's saves.
- Changed character assets are staged under extracted/daybreak/<stream>/files with the package's relative paths, data under .../root, table rows in .../rows.json. The standalone
  mod keeps working as it is: features are switched on by data that only the addon ships.
- Fidelity first: source animations, effects, sounds and timings; no substitutes without saying so.
- Append findings to .agent-reports/<stream>.md as you go. .agent-reports/RULES.md applies, except that health and damage are in scope for loop, invasions and items.
