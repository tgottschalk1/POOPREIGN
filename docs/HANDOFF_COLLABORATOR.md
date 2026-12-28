# Handoff for a new collaborator (and their coding assistant)

Written 2026-10-30. Setup and Git workflow: `docs/COLLABORATING.md`. Full rules and roster status: `AGENTS.md`.

## Architecture in one page

- **The DLL** (`src/`, C++20, CMake + vcpkg): loaded into ELDEN RING NIGHTREIGN 1.3.3 by the me3 mod loader.
  `src/game/` reads / writes the game's memory (offsets in `data/layout.json`, findings in `docs/DISCOVERIES.md`);
  `src/lab/` is the Boss Lab (ImGui menu, spawning, registry of `bosses/**/boss.json`) and the controllers that drive
  imported characters, because Nightreign's own AI cannot run foreign enemies: `boss_ai.*` (Souls / Sekiro tables),
  `ror2_ai.*`, `vh_ai.*` (Valheim), `mc_ai.*` (Minecraft). `src/hk/` is a Hollow Knight 2D runtime (paused).
- **The converters** (`tools/`): per source game, Python pipelines (`tools/ds2`, `tools/ds3`, `tools/convert` for
  DS1 / Sekiro, `tools/ror2`, `tools/valheim`, `tools/minecraft`, `tools/eldenring`) plus `tools/NrTool` (C#, built on
  Smithbox's libraries) turn the owner's own game files into Nightreign characters: model, skeleton, animations, TAE
  events, params (regulation rows), effects (FXR), sounds and music. Output goes to the ignored `mod/` folder.
- **Data**: `data/*_roster.json` (what to import and how), `bosses/<Game>/<Boss>/` (generated per-boss definitions the
  DLL reads at run time), `data/enemies.json` (catalog), `data/poopreign/` (the POOPREIGN game mode).

## Current work (October 2026)

- Dark Souls II / III import (`IMPORT_PROGRESS.md`, `IMPORT_BLOCKERS.md`, `CLAUDE_HANDOFF.md`): every listed boss and
  enemy is installed. The 2026-10-30 pass added DS2 visual effects, DS2 boss music, working DS2 projectiles and
  stronger projectile aim / close-range aggression for both games. Waiting for the owner's play test.
- Valheim and Minecraft imports: installed, waiting for owner tests (`VALHEIM_IMPORT_PROGRESS.md`,
  `MINECRAFT_IMPORT_PROGRESS.md`). Sekiro and Risk of Rain 2 are finished; Hollow Knight is paused.

## Known problems

- DS2 attack choice weights are not read from DS2's AI scripts (all eligible attacks are equally likely).
- DS3 cloth (Gael's cape, Crystal Sage's cloak) does not simulate: no Havok 2014 cloth converter.
- Father Ariandel's bowl has no collision; Lothric does not ride Lorian; Curse-Rotted Greatwood is not imported.
- Effects converted from DS2 are approximations (field meanings measured from data); their look is unverified.
- Everything depends on Nightreign 1.3.3; a game patch needs the offsets re-checked.

## Useful next tasks

1. Play-test the DS2 / DS3 bosses and record notes in a `docs/OWNER_TEST_NOTES_<date>.md` file.
2. DS2 AI weights: extend `tools/ds2/ds2_esd_eval.py` (EzState scripts, see `IMPORT_BLOCKERS.md`).
3. Compare converted DS2 effects with DS2 itself and refine `tools/ds2/ds2_vfx.py`.
4. Guardian Dragon flight (DS2): check whether vertical root motion plays; if not, bake it into the root bone.

## Rules that matter most

Offline only (`tools\launch_bosslab.bat`); never touch `NR0000.sl2` or the game's own files; never build or install
while `nightreign.exe` runs; never commit anything from `extracted/`, `mod/` or other game files.
