# Terraria fights: real scenery (2026-12-27)

Owner's verdict: "the terraria stuff is awful, that needs work, the map is invisible, make it good". Until now: a flat stone floor, three
rows of wood platforms, a two-colour sky. Goal: every fight looks and feels like a well built Terraria boss arena in the right biome, on
the owner's own installed Terraria pictures (unpacked on this PC by the worker, never shipped).

## Contract between the worker (C#) and the DLL (C++)
- The DLL starts the worker with env `NR_BOSS=<npc id>`; the worker builds that boss's arena BEFORE it reports Idle and writes into NR_CACHE:
  - `arena.bin` (unchanged format): tiles, walls, frames, solidity, slopes.
  - `scene.json` (new; written completely, then renamed), all lengths in source pixels (16 = one tile, y grows downwards, world coordinates as in arena.bin):
```
{"schema":1,"boss":4,"theme":"forest","day":false,"floor_y":..,"centre_x":..,"half_width":..,
 "sky":{"top":[r,g,b],"bottom":[r,g,b],"stars":true,"body":{"sheet":"Moon_0","src":[x,y,w,h],"x":0.7,"y":0.2,"scale":1.0}},   // body x,y = share of the view
 "light":{"ambient":[r,g,b],"glow":[{"x":..,"y":..,"radius":..,"color":[r,g,b],"flicker":0.1}]},
 "backgrounds":[{"sheet":"Background_7","src":[x,y,w,h],"parallax":0.15,"base_y":..,"scale":2.0,"repeat":true,"color":[r,g,b,a]}],  // far to near; parallax 0 = fixed to the view, 1 = with the arena; base_y = world y of the picture's bottom edge at parallax 1
 "props":[{"sheet":"Tree_Tops_0","src":[x,y,w,h],"x":..,"y":..,"layer":"back"|"front","color":[r,g,b,a],"sway":0.0}],         // x,y = top left in world pixels
 "liquid":[{"x":..,"y":..,"w":..,"h":..,"kind":"water|lava|honey"}],
 "ambient":[{"kind":"leaves|snow|embers|spores|bubbles|dust|rain|petals","rate":1.0}]}
```
  - every sheet named there is asked for through LocalCache.Texture, so `textures/<sheet>.etdi` appears.
- A missing or broken scene.json must never stop a fight: the DLL then draws the old sky and the tiles.
- Collision comes only from arena.bin.

## Who owns which file (nobody edits another owner's file; ask for changes in your report)
| owner | files |
|---|---|
| ARENAS (worker) | `tools/terraria/NightreignBridge/Arena.cs`, `LocalCache.cs`, new `Scenes*.cs`; BuildArena / Environment_ in `Bridge.cs` |
| SCENE (drawing) | new `src/lab/terraria_scene.cpp/.hpp`; in `src/lab/terraria.cpp` only BuildTiles, the sky/tile part of Draw, Publish's tile lines, and env NR_BOSS in Launch/Folders |
| BOSSES (sprites) | `src/lab/terraria_core.cpp/.hpp` (BuildSprites ...), PartsOf requests go to ARENAS |
| FEEL (player, hits, balance) | in `src/lab/terraria.cpp`: ServiceJump, PlaceReceivers, ServiceHurts, ReadHits, SupportHeight, CommitMotion, ProxyVelocity; `tools/terraria/arena_configs.py`, `data/arenas/terraria_*.json` |
| EFFECTS | new `src/lab/terraria_fx.cpp/.hpp` (damage numbers, hit dust, boss bar with icon, death burst, gores) |
| PREVIEW | new `tools/terraria/preview.py` (offline pictures of arena + scene + recorded fight), `tools/terraria/scene_check.py` |

Compile only through `bash tools/terraria/build_locked.sh [target]` (one at a time, waits for its turn). Reports: `.agent-reports/terra27/<owner>.md`.
