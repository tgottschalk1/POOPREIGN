# Bloodborne import

Imports Bloodborne bosses into Nightreign by converting the owner's own game files, the same way as the DS1 / Sekiro
imports (no emulator, no PC runtime). Status, blockers and per-boss state: [BLOODBORNE_IMPORT_PROGRESS.md](../../BLOODBORNE_IMPORT_PROGRESS.md).

**Source:** a decrypted dump of the owner's own copy (title folder with `eboot.bin`, `sce_sys/param.sfo`,
`dvdroot_ps4/`; CUSA03173 v1.09 includes The Old Hunters). Configure it with `--game-dir`, env `BB_GAME_DIR` or
`.local/bloodborne.json` `{"game_dir": "..."}`. The tools only read it; nothing here decrypts or downloads anything.
Without a dump every tool reports exactly which files it needs.

## Run order (one boss)

```
tools/.venv/Scripts/python.exe tools/bloodborne/bb_source.py status            # dump found? version / DLC
tools/.venv/Scripts/python.exe tools/bloodborne/bb_source.py catalog           # REQUIRED_FILES.md per boss
tools/.venv/Scripts/python.exe tools/bloodborne/bb_identify.py                 # placements -> NpcParam -> goal
tools/.venv/Scripts/python.exe tools/bloodborne/bb_extract.py cleric_beast     # model / textures / clips / TAE / AI
tools/.venv/Scripts/python.exe tools/bloodborne/build_bb_enemy.py cleric_beast # staged package (review it)
tools/.venv/Scripts/python.exe tools/bloodborne/build_bb_enemy.py cleric_beast --install     # game closed
tools/.venv/Scripts/python.exe tools/convert/build_sekiro_regulation.py --install            # param rows
tools/.venv/Scripts/python.exe tools/bloodborne/bb_register.py                 # catalog for unbuilt bosses
```

Keys are the `key` fields of `data/bloodborne_roster.json`. Never install while `nightreign.exe` runs.

## Files

| File | Does |
|---|---|
| `bb_common.py` | dump location, PSF (`param.sfo`) reader, Smithbox BB file dictionary / aliases, NrTool runner |
| `bb_source.py` | dump validation, per-boss dependency catalog (`extracted/bloodborne/catalog.json`, `REQUIRED_FILES.md`) |
| `bb_identify.py` | NrTool `bb-identify`: every map placement of the boss models joined to NpcParam / NpcThinkParam / MoveParam / names |
| `bb_extract.py` | copies + converts one boss's sources into `extracted/bloodborne/src/<chr>/` |
| `bb_havok.py` | hk_2014 packfile reading with the PS4 (Clang) or PC (MSVC) class layout, chosen by invariants |
| `bb_anim_export.py` | skeleton + lossless spline clips for NrTool `nr-skeleton` / `nr-anims` |
| `bb_tae_map.py` | generates `tae_event_map_bb_nr.json` from Smithbox's BB / NR TAE templates (reviewed types only) |
| `bb_ai.py` | `ai.json` from the original battle goal (Sekiro deriver + Bloodborne act names + MoveParam locomotion) |
| `bb_params.py` | param rows in the Bloodborne namespace (Sekiro row builder; BB knockback, part damage / rally / status report) |
| `bb_audio.py` | original FMOD Ex cues -> WAV (vgmstream) + `audio.json` for the Boss Lab audio player |
| `build_bb_enemy.py` | the whole build; `--install` writes mod/, bosses/Bloodborne/, catalog, roster spec |
| `bb_register.py` | catalog entries (PLANNED, not spawnable) for bosses without an installed build |
| `make_fixture.py`, `test_pipeline.py` | DARK SOULS III files in the Bloodborne layout + end-to-end check (never installable) |

NrTool commands added for this import (`tools/NrTool/BbTools.cs`, `BbIdentify.cs`, `ModelRig.cs`): `bb-tpf`,
`bb-tpf-synth`, `bb-model`, `bb-identify`, `game-list`, `game-extract`, `ds3-gameparam`; `source-param-export` accepts
the BB / DS3 schemas; `nr-tae` reads per-type `copy_bytes` from generated maps.

## Checks

```
tools/.venv/Scripts/python.exe -m unittest tools/tests/test_bloodborne_import.py
tools/.venv/Scripts/python.exe tools/bloodborne/test_pipeline.py [--rebuild-fixture]
tools/.venv/Scripts/python.exe tools/validate_roster.py
```
