# POOPREIGN: an AI-made crossover mod for ELDEN RING NIGHTREIGN

**This project is AI-generated.** The code, tools, data and documents were written by AI agents (mostly Claude, some
Codex), directed and play-tested by one person. Expect rough edges.

**Please take it, change it and fix it.** Clone this repository, open it with your own coding agent (Claude Code, Codex
or any other) and tell it what to add or repair. New enemies, new weapons, bug fixes, your own version: all welcome,
no permission needed. Pull requests and issues are welcome too. Agents start at [AGENTS.md](AGENTS.md).

- **Needs [Daybreak](https://www.nexusmods.com/eldenringnightreign)** (2.1.9 Hotfix-1), a separate mod with its own download.
  None of its files are in here.
  Daybreak itself needs the Forsaken Hollows DLC. This project is **not made, approved or supported by the Daybreak team**, who
  use no AI and ask that their work is not included in other mods: do not publish their files or a merged version, and do not
  ask them for help with this.
- **No game files are in here.** Models, animations, textures and sounds from other games are not included. The tools
  read them from your own installed copies and convert them on your PC.
- Setup and building: [docs/COLLABORATING.md](docs/COLLABORATING.md). Credits: [CREDITS.md](CREDITS.md).
  License: [MIT](LICENSE), for this project's own work only.

First things that need help: camps with several bosses, controller pickups, co-op between two real PCs, a rare graphics
freeze, Shifting Earth support, Terraria boss difficulty.

The rest of this page is the working README the agents used.

---

# POOPREIGN

An endless roguelike ELDEN RING NIGHTREIGN: every three-day cycle draws a secret Nightlord, its night bosses, field
bosses, POI enemy sets and roaming groups from configurable pools (vanilla and bosses imported from other games), and
every loop draws harder ones. Gamemode: [docs/POOPREIGN.md](docs/POOPREIGN.md) (pools, ratings, curves),
status: `POOPREIGN_PROGRESS.md`. Offline only. History: `docs/DEVLOG.md`.

**Boss Lab** is POOPREIGN's developer tool (F1 -> "Boss Lab (developer tools)"): spawn and fight any registered boss
in the Sparring Grounds in seconds.

Custom fight testing: **F1 -> Boss Lab -> Nightlords**. Select a ready encounter
and click **Spawn Nightlord encounter** (or F2); **Stop / clear encounter** / F3
removes it. Use the **Large open field** arena for large groups. All 50 designs
are listed, including explicit blockers for unfinished fights. Shared/phase
health bars, readiness and refresh instructions: [custom Nightlords](docs/CUSTOM_NIGHTLORDS.md).

Launch: `tools\launch_poopreign.bat` (the same me3 profile as `tools\launch_bosslab.bat`).

**New collaborator?** Start with [docs/COLLABORATING.md](docs/COLLABORATING.md) (Windows setup, exact tool and game
versions, building, launching, Git branches and pull requests) and [docs/HANDOFF_COLLABORATOR.md](docs/HANDOFF_COLLABORATOR.md)
(architecture, current work, known problems, next tasks). This repository contains no game files: you need your own
copy of ELDEN RING NIGHTREIGN 1.3.3, and your own copies of the source games to import their bosses.

Current expedition development uses [native encounter packages](docs/POOPREIGN_NATIVE_REPLACEMENT.md),
prepared with the game closed. That report includes install/restore commands, test evidence and remaining gaps.

**Installed universal mode (2026-10-31):** seed 201030, Night 1 Wither / Night 2 Mithrix,
equal encounter weights, shared scaling policy. [Usage, coverage and rebuild steps](docs/UNIVERSAL_RANDOMIZER.md);
[implementation and live-test evidence](docs/UNIVERSAL_RANDOMIZER_PROGRESS.md).

## Run the Boss Lab
1. `tools\build.bat` (VS 2026 + vcpkg) -> `bin\NightreignBossLab.dll`
2. Imported bosses: Smithbox 2.2.6 unpacked to `tools/smithbox`, `dotnet build -c Release -o bin/out` in
   `tools/NrTool`, then e.g. `tools/convert/build_ds1_boss.sh c2250 c2250 c4600` (Taurus Demon -> `mod/chr`: model, skeleton, all 53
   animations, TAE, behaviour graph; per-boss mapping files in the boss folder).
   Sekiro roster (all 18 entries, from your own Sekiro install, build time only):
   `tools/.venv/Scripts/python.exe tools/convert/build_sekiro_roster.py` - see `SEKIRO_ROSTER_PROGRESS.md`.
3. `tools\launch_bosslab.bat` - Nightreign via me3: offline, EasyAntiCheat not started, save `BossLab.sl2`
   (your `NR0000.sl2` is never used), this DLL + the `mod/` package; the game's own files are never changed.
4. Continue -> Roundtable Hold -> map (**M**) -> **Sparring Grounds** -> F (combat is only allowed there).
5. **F1** opens the Boss Lab (test mode on, arena anchor = where you stand).

Hollow Knight source prototype: **F1 → Hollow Knight → Pure Vessel** from the clear flat centre of
Sparring Grounds. **Return to 3D** or **Ctrl+Backspace** exits. Build, limitations and test checklist:
[2D arenas](docs/2D_ARENAS.md). Move and face left or right with A/D or the left stick.
Xbox sampling requires the batch launcher above (it starts ArenaPadReader before the game).
Six encounters include source sprites, attack sequences and native damage hosts. Complete source AI,
effects, native music suppression and gameplay parity remain unfinished; see the latest arena notes.

| Key | Action |
|---|---|
| F1 | menu / test mode |
| PgUp / PgDn | select boss |
| F2 | spawn (also Respawn) |
| F3 | despawn |
| F4 | reset fight (player healed + back at the anchor, fresh boss) |
| F5 / F6 | heal / kill boss |
| F7 | reset player |
| F8 | player invincibility |
| F9 | boss AI on/off (Taurus DLL controller; native boss toggle remains unverified) |
| F10 | move the arena anchor here |
| F11 | dump creator / boss / player objects to the log |
| F12 | reload `bosses/` and `data/layout.json` |
| Home / End | animation test mode: previous / next animation of the boss (select only) |
| Insert | play the selected animation |
| Delete | loop the selected animation on / off |

Log: `logs/bosslab.log`.

## Layout
```
bosses/<SourceGame>/<Boss>/boss.json   data-driven boss list (docs/BOSS_DEFINITION.md)
data/layout.json                        struct offset overrides
src/                                    the DLL (game/ = Nightreign access, lab/ = Boss Lab, platform/ = log, input, overlay)
tools/                                  analysis + build scripts (pe_rtti, translate_offsets, inspect_bnd, hkx_versions)
tools/NrTool/                           C# tool on Smithbox's libraries: Nightreign archives, FLVER/TPF/Havok conversion
tools/convert/                          DS1 -> Nightreign converters; build_ds1_boss.sh builds a boss into mod/
tools/lab_session.sh                    agent automation: restart game, Sparring Grounds, spawn boss N, screenshot
tools/anim_cycle.py, stress_test.py     in-game tests: play every animation / spawn-reset-switch-reload stress (log-checked)
mod/                                    me3 package with converted characters (generated, gitignored)
docs/                                   DEVLOG, DISCOVERIES (offsets / IDs), TAURUS_DEMON (pipeline), MODDING_PLAN,
                                        SEKIRO_IMPORT_PIPELINE, MELTY_RESEARCH
data/sekiro_roster.json                 Sekiro roster models/variants (source NPC, battle goal, anim group, phases)
extracted/  backups/  logs/  bin/       local only (gitignored): game-derived files, save backups, output
```

## Rules
Offline only; never matchmaking with modified files. Game files are never replaced (me3 overrides only). Source-game
assets are extracted from your own installs into `extracted/` and never committed or redistributed.
