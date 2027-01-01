# Working on CRUDREIGN / Nightreign Boss Lab together (Windows)

This guide is for a new collaborator. It assumes Windows 10/11 x64 and no prior game-modding experience.

## 1. What this repository is (and is not)

- It is **our own work only**: the C++ DLL (`src/`), the build and conversion tools (`tools/`), the boss / roster
  definitions (`bosses/`, `content/`, `data/`), tests (`tests/`) and documentation.
- It is **not** a game and contains **no game files**. ELDEN RING NIGHTREIGN and every source game (Dark Souls,
  Sekiro, Risk of Rain 2, Valheim, ...) are commercial; their files are never committed. Everything taken from them is
  extracted on your own PC from your own copies into folders Git ignores: `extracted/` (raw game data), `mod/` (the
  converted characters the game loads), `bin/` (built DLL), `backups/`, `logs/`.
- Consequence: a fresh clone builds and runs the **Boss Lab / CRUDREIGN DLL**, but the imported bosses only exist
  after you run the converters against your own game installs (section 5). Without them you can still work on the
  DLL, the AI controllers, the tools and the data.

Status of each roster: `AGENTS.md` (table at the top). DS2 / DS3 work in progress: `IMPORT_PROGRESS.md`.

## 2. Install the tools (exact versions this project is built with)

| Tool | Version | Notes |
|---|---|---|
| Git for Windows | any recent (2.4x+) | includes **Git Bash**, needed for the `.sh` scripts |
| Git LFS | not needed | the repository holds no large binaries |
| Visual Studio 2026 Community (v18) | with the **Desktop development with C++** workload | `tools\build.bat` calls `C:\Program Files\Microsoft Visual Studio\18\Community\Common7\Tools\VsDevCmd.bat`; edit that path if you use another edition |
| CMake | 3.25+ | the one inside Visual Studio is fine |
| vcpkg | the one bundled with Visual Studio (component "vcpkg package manager", part of the C++ workload); baseline `3aea538b2bb21a586502c67b00eb474fdd2e3098` in `vcpkg.json` | nothing to install separately: `tools\build.bat` opens Visual Studio's developer environment, which sets `VCPKG_ROOT`. Packages (minhook, imgui dx12/win32, nlohmann-json, static) download and compile on the first build (a few minutes) |
| .NET SDK | 10.0 (10.0.301 used) | for `tools/NrTool` |
| Python | 3.13 | for the converters in `tools/` |
| Node.js | 24.x (24.21.0 used) | only for effect conversion |
| ELDEN RING NIGHTREIGN | **1.3.3** exactly (Steam) | the DLL checks the exe (TimeDateStamp `0x69E0DC2A`) and refuses other versions; offsets must be updated in `data/layout.json` / `src/game` for a new patch |
| me3 (mod loader) | **0.13.0** | unpack to `tools\me3-0.13.0\` (ignored by Git) |
| Smithbox | **2.2.6** | unpack to `tools\smithbox\` (ignored); NrTool links its libraries |
| vgmstream-cli | any recent release | unpack to `tools\vgmstream\` (only for importing sounds / music) |

Python packages, once Python 3.13 is installed (in the repository folder):

```
py -3.13 -m venv tools\.venv
tools\.venv\Scripts\python.exe -m pip install -r tools\requirements.txt
```

Effect library (only for effect conversion):

```
npm install --prefix extracted/tooling/fxr-runtime --ignore-scripts @cccode/fxr@32.1.0
```

## 3. Get the code

```
git clone https://github.com/<owner>/<repository>.git
cd <repository>
```

(GitHub Desktop works too: File -> Clone repository.)

## 4. Build and launch the DLL

1. `tools\build.bat` -> `bin\NightreignBossLab.dll` (first build downloads and compiles the vcpkg packages: slow once).
2. `cd tools\NrTool` then `dotnet build -c Release -o bin/out` (needs Smithbox in `tools\smithbox`).
3. Close Nightreign, then `tools\launch_bosslab.bat`. It starts the game **offline** through me3 (EasyAntiCheat is not
   started, a separate save `BossLab.sl2` is used; your normal save `NR0000.sl2` and the game's own files are never
   touched).
4. In game: Continue -> Roundtable Hold -> map (M) -> Sparring Grounds -> F. **F1** opens the Boss Lab menu.

Never play online with this loaded, and never build or install while `nightreign.exe` is running (the build replaces
files the game has open).

## 5. Import bosses from your own games (optional, per roster)

Each roster's converter reads your own install (default Steam paths below; most tools accept an environment variable
override). Install only the games for the rosters you want to work on.

| Roster | Game you need | Default path / override |
|---|---|---|
| Dark Souls 1 | DARK SOULS REMASTERED (some tools: Prepare to Die Edition) | `...\steamapps\common\DARK SOULS REMASTERED` / `DS1_GAME_DIR` |
| Sekiro | Sekiro: Shadows Die Twice | `...\steamapps\common\Sekiro` |
| Dark Souls II | Dark Souls II: Scholar of the First Sin | `...\steamapps\common\Dark Souls II Scholar of the First Sin\Game` / `DS2_GAME_DIR` |
| Dark Souls III | DARK SOULS III (+ DLCs for Gael / Midir / Friede) | `...\steamapps\common\DARK SOULS III` |
| Elden Ring | ELDEN RING (+ Shadow of the Erdtree) | `...\steamapps\common\ELDEN RING` |
| Risk of Rain 2 | Risk of Rain 2 | Steam folder (read only); reference lab rules in `docs/REFERENCE_LAB.md` |
| Valheim | Valheim | `VALHEIM_DIR` |
| Nightreign itself | ELDEN RING NIGHTREIGN 1.3.3 | `...\steamapps\common\ELDEN RING NIGHTREIGN` / `NR_GAME_DIR` |

The commands per roster are in `AGENTS.md` ("Build and check") and the roster's progress file (e.g. DS2:
`tools\.venv\Scripts\python.exe tools\ds2\build_ds2_enemy.py c3180 --install`, then rebuild the regulation:
`tools\.venv\Scripts\python.exe tools\convert\build_sekiro_regulation.py --install`).

Offline checks (no game needed):

```
tools\.venv\Scripts\python.exe tools\validate_roster.py --assets
build\RelWithDebInfo\BossControllerTests.exe --registry bosses
```

## 6. Where to make changes

| You want to change | Look in |
|---|---|
| How imported bosses think / move / attack | `src/lab/boss_ai.*` (DS1 / DS2 / DS3 / Sekiro), `src/lab/ror2_ai.*`, `vh_ai.*`, `mc_ai.*` |
| The Boss Lab menu, spawning, commands | `src/lab/lab.cpp`, `src/lab/registry.*` |
| A specific boss's tuning (ranges, weights, phases) | `bosses/<Game>/<Boss>/ai.json`, `boss.json` (generated by the builders: change the builder or the roster file `data/*_roster.json` and rebuild, or the change is lost) |
| Conversion of models / animations / effects | `tools/<game>/` (Python) and `tools/NrTool/` (C#) |
| The CRUDREIGN game mode | `docs/POOPREIGN.md`, `data/poopreign/`, `src/lab/poopreign*` |

## 7. Day-to-day Git workflow

1. Update first: `git checkout main` then `git pull`.
2. Make a branch for your change: `git checkout -b yourname/short-topic` (e.g. `sam/ds2-mytha-ranges`).
3. Change files, check them (build + the offline checks above).
4. Commit: `git add <files>` then `git commit -m "What changed and why"`.
5. Push: `git push -u origin yourname/short-topic`.
6. On GitHub, open a **Pull Request** from your branch into `main`; the owner reviews and merges.
7. Do not push directly to `main`, and never force-push shared branches.

## 8. Files that cannot be merged

Almost everything here is text (code, JSON, Markdown), so Git merges it normally. The exceptions:

- `docs/*.xlsx` (the encounter rating workbook) and any image: Git cannot merge two people's edits. Tell the other
  person before editing one, keep the change small, and commit it quickly.
- Large generated JSON (`bosses/**/ai.json`, `animations.json`, `vfx.json`, `data/enemies.json`) is rewritten by the
  builders: if both of you rebuild the same boss, keep one side and rebuild after merging rather than hand-merging.
- Game files and `mod/` are never committed, so they never conflict; each person rebuilds them locally.

## 9. Coding assistants

`AGENTS.md` is the project's rule book and handoff for AI coding assistants (Claude Code, Codex ...): rules
(offline only, never install while the game runs), commands, and where each roster stands. `CLAUDE_HANDOFF.md` is the
DS2 / DS3 handoff. Start a new assistant session by asking it to read `AGENTS.md` and `docs/HANDOFF_COLLABORATOR.md`.
