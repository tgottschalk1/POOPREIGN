# Daybreak addon: shared contract for the parallel work (2026-12-22)

Goal: POOPREIGN runs on top of Daybreak 2.1.9 Hotfix-1 as a dependency. Background: DAYBREAK_IMPORT_METHOD.md,
DAYBREAK_ADDON_PLAN.md, DAYBREAK_OVERLAP.md. The existing standalone POOPREIGN must keep working unchanged.

## Places
- `DB` = `C:\GameMashups\Daybreak\Daybreak 2.1.9 Hotfix-1\mod`: READ ONLY. Never edit it, never commit its content.
- Original game files: `extracted/nightreign/native_encounters` (maps/events), the game folder's regulation.bin (READ ONLY).
- Our package: `mod/` and `data/`: READ ONLY for this work (standalone build). Do not run any existing `--install` tool.
- Tools: `tools/daybreak/`. Each stream owns its own files there and writes only to `extracted/daybreak/<stream>/`:
  - `files/...` files relative to the package root (`mod`), full merged files ready to load
  - `root/...` files relative to the addon root (e.g. `root/data/poopreign/native_manifest.json`)
  - `rows.json` `{"rows":[{"param","id","copy_from","from":"ours|daybreak","set":{field:value}}], "edit":[{"param","id","set":{}}],
    "drop":[{"param","id"}]}`; ids and fields are final values
  - `REPORT.md` what was done, checks and their real output, open problems
- Lead only: `tools/daybreak/build_addon.py` assembles `C:\GameMashups\PoopreignDaybreak` (bin, data, bosses, mod, profiles).
  me3 loads Daybreak's `mod` first, then ours; a file of ours replaces the whole file of Daybreak's, so merge first.
- `data/daybreak/content.json` (`tools/daybreak/content.py`): kept and dropped imports. Dropped ones are never packaged.

## Streams
| Stream | Owns |
|---|---|
| lead | regulation merge, data/, DLL params fingerprints, assembly, launcher, every game launch, every DLL build |
| `chr` | renumber kept models whose number Daybreak uses; merge shared binders (msg, allmaterial, commoneffects sfx, menu, action name lists, common event if needed) |
| `encounters` | arenas, events, layouts, native manifest |
| `weapons` | c0000 files, weapon parts, weapon rows (MHW kept; the Elden Ring imports are dropped, except the Greatsword of Damnation if it is cheap) |

## Number ranges
- Renumbered characters: c6900-c6999 (verify free in DB, ours and the game); rows follow the character number.
- New night arenas: free m47_NN then m48_NN; field / camp maps: free m46_NN. Entity ids follow the map number.
- New table ids must be free in the game's, Daybreak's and our regulation.

## Rules
- Never launch, close or attach to Nightreign, never touch %APPDATA%\Nightreign, never commit or push, never build the DLL.
- No substitutes: source animations, effects and sounds stay as they are; keep every reference (TAE, AI, FXR, boss.json) consistent.
- Do not spawn further agents. Stay in your files; if you need a change elsewhere, put it in REPORT.md.
- Windows: `export PYTHONUTF8=1`, `tools/.venv/Scripts/python.exe`. Keep commands short (split and parallelise, max ~5 processes).
- Daybreak's regulation.bin: DCX KRAK level 9; set the byte at (offset of "KRAK" + 8) to 6 before reading with soulstruct.
  Working readers: the start of `C:\Users\you\AppData\Local\Temp\claude\s\237862609297\scratchpad\dbnames.py` / `dbcmp.py`.
- Its events have readable `.emevd.dcx.js` sources next to most binaries.
