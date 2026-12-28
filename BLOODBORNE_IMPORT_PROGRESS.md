# Bloodborne import progress

Started 2026-10-25 (Claude). Goal: Bloodborne bosses as faithful Nightreign Boss Lab / POOPREIGN encounters, converted
from the owner's own game files like the DS1 / Sekiro imports. Tools: `tools/bloodborne/` ([README](tools/bloodborne/README.md)).

## Status in one paragraph

The conversion pipeline is built and passes an end-to-end test on real data in Bloodborne's format family (the owner's
DARK SOULS III files arranged in the Bloodborne PS4 layout). **No Bloodborne boss is imported**: the owner has no
decrypted Bloodborne dump, and every route to Bloodborne's assets needs one. The 10 priority bosses are in the catalog
as `PLANNED`, not spawnable, so nothing missing can be selected by Boss Lab or POOPREIGN. Nothing has been tested in
Nightreign.

## Asset access (research, 2026-10-25)

- **No emulation needed for the import.** The importer converts files offline (model, textures, skeleton, clips, TAE
  events, params, AI bytecode, FMOD sounds) into Nightreign formats; Bloodborne never runs.
- **The files need a decrypted dump of the owner's own copy.** The community PC runtimes,
  [bbport](https://bbport.org/updates) (deadinside28, Linux, 2026-10-01) and its Windows fork
  [Supermedo/bloodborne_pc](https://github.com/Supermedo/bloodborne_pc) (windows-v1.9.4), run the PS4 game's code
  natively but state "No game files are included" and require "your own decrypted dump of Bloodborne (CUSA03173)",
  version 1.09 (the Game of the Year edition includes The Old Hunters). Neither ships asset tools or describes dumping.
- A PS5 cannot produce that dump without exploiting the console to remove PlayStation encryption. That is the owner's
  decision and is outside what this project does; no tool here decrypts, downloads or bypasses anything.
- No legitimately distributed source of Bloodborne models or animations exists (ripped-asset sites redistribute
  copyrighted files and are not used).
- Usable legitimate references, already local: Smithbox's Bloodborne file dictionary (28,803 PS4 paths), character
  aliases, TAE template and paramdefs (`tools/smithbox/Assets/.../BB`); soulstruct 2.6 hk2014 / Bloodborne classes.

## Formats: what is implemented and how it was verified

| Format | Implementation | Verified on |
|---|---|---|
| Dump layout, `param.sfo` | `bb_common.locate`, PSF reader / writer | fixture + unit test (round trip) |
| Per-boss dependencies | `bb_source.py catalog` from Smithbox's dictionary | runs without a dump: `extracted/bloodborne/REQUIRED_FILES.md` |
| PS4 TPF textures | NrTool `bb-tpf` (SoulsFormats Headerize = DrSwizzler PS4 deswizzle, every mip) | DS3 textures tiled as PS4 and back: 6/6 pixel-identical |
| FLVER2 (0x2001x) | NrTool `bb-model`: DS1 geometry writer, Sekiro skeleton ordering (shared `ModelRig`), MTD defaults, `_e` alpha test | DS3 c5030: 291 nodes, 14 meshes, readback checked |
| hk2014 skeleton / clips | `bb_havok.py` + `bb_anim_export.py` (lossless spline payload for `nr-anims`) | DS3 c5030: 57/57 clips, 42 with root motion |
| TAE events | `bb_tae_map.py` map from Smithbox BB / NR templates; NrTool `nr-tae` | DS3 template run: attack, jump table, blend, turn speed, root-motion multiplier converted |
| Map placements / params / names | NrTool `bb-identify` (MSBB; MSB3 for the fixture), `source-param-export` BB schema | DS3: King of the Storm found, NpcParam 503000 -> goal 503000 |
| Battle AI (Lua 5.0) | `lua50_dis.py` (number size from header), `bb_ai.py` | DS3 goal 503000: 19 acts, 7 original combo chains |
| Sounds (FMOD Ex) | `bb_audio.py`: FEV1 / RIFF banks, vgmstream decode to WAV, Boss Lab `audio.json` | DS3 c5030: 889 cues, 96% resolved |
| Params | `bb_params.py` (Sekiro row builder in the Bloodborne namespace) | unit test on synthetic Bloodborne-shaped tables only |
| Effects (sfx) | **not converted**: `bb_extract.py` records effect ids and the container format | blocked (format unknown until a dump is read) |
| Ragdoll / cloth (hk2014) | **not converted**: native capsule preview | no reader for Bloodborne physics classes |

Fixture: `make_fixture.py` + `test_pipeline.py` (10 checks, all passing 2026-10-25, result in
`extracted/bloodborne/fixture/pipeline_test.json`). The fixture can never be installed (`FIXTURE.json` marker, staged
output under `extracted/bloodborne/fixture/`).

## Findings worth keeping

- **hk2014 class layouts depend on the compiler ABI.** `hkReferencedObject` is 12 data bytes padded to 16. PS4 (Clang)
  reuses the tail padding for 4-byte members; PC (MSVC) does not. Measured on DS3 PC: `hkaAnimation.type` @16 and
  `duration` @20, where soulstruct's hk2014 classes use @12 / @16 (the PS4 placement). soulstruct's
  `hkaDefaultAnimatedReferenceFrame` puts `hkVector4`s at 20 / 36, which no ABI allows, so every clip with root motion
  failed (42 of 57). `bb_havok.read_animation` tries PS4 then PC and accepts a layout only if the clip is
  self-consistent. On Bloodborne data the PS4 layout must be chosen; if neither passes, the reason is in the manifest.
- **The "16-bit bone index" path inherited from the Sekiro converter was broken** (never used by a shipped Sekiro build):
  it switched to the donor's `UShort2` stream, which holds two indices (a 4-influence vertex read back as
  212,265,0,0). `ModelRig` now uses a `UShort4` stream (as Nightreign's c4900 does). The readback check caught it.
- **DS3-era FMOD banks are RIFF (`FEV ` + `LGCY` chunk), not DS1's FEV1.** Waves follow `<event>[a-z].wav`. TAE event
  131 (sound at a dummy poly) carries most character sounds; including it raised fixture cues from 242 to 889.
- **Bloodborne's NpcParam has `moveAnimId` -> MoveParam** (stayId, walkF/B/L/R, dashF, turnL/trunR, largeTurnL/R): the
  authoritative locomotion clips. Sekiro / DS3 have no equivalent; their roles came from clip conventions.
- In the DLL registry, `BLOCKED` means a controller failed to load (the `--registry` test fails on it). Unbuilt imports
  are `PLANNED`, `spawnable: false`.
- Many Bloodborne ids collide with existing imports or native characters (c5000, c2710, c4510, c4550 / c4560 ...).
  Bloodborne destinations use the reserved block c6200-c6299 (checked by `validate_roster.py`); attack / bullet rows
  use 720000000 + source id (Sekiro / RoR2 600000000, HK 684217000); `param-check` refuses any collision.

## Priority bosses

All 10: source files missing (owner's dump required). "Ready" means the pipeline has every stage for it; "open" lists
what still needs source data or a decision.

| # | Boss | Source (Smithbox alias, unconfirmed) | Dst | Pipeline | Open |
|---|---|---|---|---|---|
| 1 | Cleric Beast | c5000 | c6200 | ready | part breaks (arm / head) need a controller rule from `partsDamageRate*` |
| 2 | Father Gascoigne | c2710 (+c2711/c2712), beast c2720 | c6201 / c6202 | ready per model | beast transformation = phase hand-off to c2720 (trigger from AI / EMEVD); gunshots (TAE 318, no NR event); music box (item, no equivalent) |
| 3 | Blood-starved Beast | c2090 | c6203 | ready | slow poison: `status_effects` report -> reviewed `hit_effects` |
| 4 | Vicar Amelia | c5020 | c6204 | ready | prayer heal (source SpEffect) |
| 5 | Darkbeast Paarl | c5080 | c6205 | ready | lightning body / discharge (effects blocked; bullets with stand-in visuals) |
| 6 | Martyr Logarius | c2320 (sword c2321) | c6206 | ready | homing skulls (bullets), phase change |
| 7 | Gehrman | c8050 | c6207 | ready | weapon transformation, gun, phases |
| 8 | Ludwig | c4510 (DLC) | c6208 | ready | phase 2 Moonlight sword waves |
| 9 | Lady Maria | c4520 (DLC) | c6209 | ready | blood / fire phases (effects blocked) |
| 10 | Orphan of Kos | c4560? (candidates c4550, c4540-c4542; DLC) | c6210 | ready | boss model unconfirmed until `bb_identify.py` reads the map |

Acceptance checks per boss (from public game knowledge; every number must come from the source files) are the
`verify` lists in `data/bloodborne_roster.json`.

## Blocked / not implemented

- **All Bloodborne content**: no dump. Required files per boss: `extracted/bloodborne/REQUIRED_FILES.md`.
- **Effects**: Bloodborne's sfx binders (`frpg_sfxbnd_*`) follow the DS1 naming. DSR's `.ffx` files were measured
  2026-10-25: `FXR\0` version 1 (FXR1, 64-bit "wide" variant), not DLSE and not FXR3+. Bloodborne most likely uses the
  same version (unconfirmed until real files are read). Reader: SoulsFormatsNEXT's FXR1 sources (GPL-3.0, fetched
  unmodified into ignored `extracted/tooling/SoulsFormatsNEXT-fxr1`) built as the local-only `extracted/tooling/Fxr1Dump`
  (plus a two-method API shim); it reads 1331/1331 DSR common effects and 26/26 of c4500 to XML. Action types in those
  1357 effects (converter priority): ClusterAppearanceBillboard 1517, ClusterEmitterCone 1193, ClusterMovementAcceleration
  1166, ClusterMovementPartialFollow 644, ParticleAppearanceBillboard 423, ClusterEmitterBox 337, MultiTexBillboard 205,
  EmitterCircle 202, EmitterSphere 190, Particle3D (mesh) 158, Tracer 120, Wobbling 119, RadialBlur 75, PointSprite 46,
  Distortion 15. Next: FXR1 -> the project's effect IR -> `tools/fx/fxr_build.mjs`, verified on DSR effects first.
  Until then projectiles use native stand-in visuals (as the DS1 / Sekiro imports did first).
- **Source provenance (2026-10-25)**: packages offered in `Desktop/SUPER SECRET` were originally named
  `[SuperPSX.com]-Bloodborne.GOTY-CUSA03173-EUR-…-PRELUDE.pkg` (a download-site / release-group naming) and later renamed
  with identical sizes. They were not opened and are not used; only a dump of the owner's own copy is.
- **Gunfire** (TAE 318 Gun Behavior): Bloodborne-only event; needs a Bullet-based replacement after reading real rows.
- **Ragdoll / cloth**: Bloodborne hk2014 physics has no reader; native capsule preview.
- **Encounters**: POOPREIGN ratings come from the owner's workbook (no Bloodborne rows yet). Once a boss is installed
  and spawnable, add its workbook row; `build_encounters.py` enables it automatically.
- **Untested**: everything in game (model, animation, hitboxes, AI, sounds, health bar, death, multiplayer).

## What the owner must do

1. Provide the files: a decrypted dump of your own Bloodborne copy (CUSA03173 v1.09 for the DLC bosses), from
   hardware and methods you choose. Point the tools at its title folder: `.local/bloodborne.json`
   `{"game_dir": "D:/Bloodborne/CUSA03173"}`.
2. Run `bb_source.py status` and `bb_source.py catalog`; then ask for the build (or follow the README run order).
3. Play-test each boss when it is installed; notes go into this file.

## Resume here (next agent)

1. `bb_source.py status` (version / DLC warnings), `bb_source.py catalog --hash`.
2. `bb_identify.py`: every roster key CONFIRMED? Review UNCONFIRMED_NAME (Orphan of Kos model, Logarius forms,
   Gascoigne variants). Record the choice in the roster (`identity_reviewed`).
3. `bb_extract.py <key>` and read `extract_report.json`: clip layouts must be `ps4`; check `effects.json` container
   (FFX vs FXR) to plan the effect converter; `tae.json` unnamed event types.
4. Export params once (`bb_params.py export`), build Cleric Beast first, review the staged report, install with the game
   closed, rebuild the regulation, run `validate_roster.py --assets` and `BossControllerTests.exe --registry bosses`.
5. Then a short agent spawn test (`tools/lab_test.sh bloodborne.cleric_beast`), before the owner's play test.
