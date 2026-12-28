# Melty research (2026-10-09)

## What Melty is (verified)

- **Melty** is a Windows launcher (launched early October 2026) that installs "game mashups" of games the user
  owns. The mashups are written by coding agents (Claude Code / Codex) following Melty's instructions.
  Sources: developersdigest.tech "Melty Game Mashups: How Claude Code Builds Them", dealroom "Melty - just founded",
  the YouTube coverage "This New Modding Tool Claims to Let you MASH TOGETHER ANY TWO VIDEO GAMES".
- The agent-side toolkit is **universal-modder** (github.com/rehan-remade/universal-modder, MIT). It is already
  installed in this environment as the `universal-modder` Claude Code plugin (v0.2.0). Its source and docs were read:
  `skills/mashup-mods/SKILL.md`, `knowledge/`, `examples/`, `um/` (Python CLI).
- No Melty launcher source is public; the launcher itself only installs published mashups. All transferable
  technique lives in universal-modder.

## How its cross-game technology works (from the actual skill/source)

`mashup-mods` documents four patterns:

1. **Port the content** - recreate the guest enemy as host content; convert assets from the user's install with a
   converter script; never ship guest files.
2. **Passthrough** - both games run at once; the guest process simulates and streams state (shared memory /
   UDP / named pipes on 127.0.0.1) and optionally GPU frames (DXGI shared handles, Spout2); a host plugin draws the
   guest inside the host's render pass and feeds host collision back. Worked example: real Minecraft inside GTA V
   (Fabric mod + ScriptHookV ASI + ReShade add-on). No FromSoftware example exists.
3. **Embed a decomp as a library** (libsm64 style).
4. **Reimplement then fuse** (IW4L / Skate 3 Rust engines).

The knowledge base has field notes only for Age of Empires II DE, GTA V and Terraria. There are **no FromSoftware
asset converters** (FLVER/HKX/TAE/FXR/FMOD) in universal-modder; its asset tooling is fal-generated 2D/3D art,
sprites and Blender rendering.

## Does it help Sekiro -> Nightreign?

| Question | Finding |
|---|---|
| Models/animations/skeletons/textures | Not transferred by Melty/universal-modder. Pattern 1 says "convert from the user's install" - exactly what this project's NrTool/Smithbox converters already do, losslessly (original spline tracks, FLVER, DDS). |
| AI, attacks, hitboxes, effects | Not transferred. Passthrough would run Sekiro's own AI in a second process; this project instead derives AI tables from the original battle Lua (sekiro_ai.py) and converts the original params/TAE/FXR, which needs no second process. |
| Running Sekiro alongside Nightreign during development | Not needed for extraction: Sekiro's archives are read directly (NrTool sekiro-extract). The one place the installed Sekiro *is* used is audio: FMOD events are rendered headlessly through Sekiro's own fmod_event64.dll at build time (no game launch). Live dual-process memory reading could only help verify runtime AI/state, which is not on the critical path. |
| Final mod independence | Passthrough contradicts the requirement that players need no Sekiro installed/running. Pattern 1 (port/convert at build time) satisfies it, and is what the project uses. |
| Generalizable to other games | The project-level pipeline (source extractor -> lossless converters -> source-derived AI/params -> native packages, frozen-base param append) generalizes to any FromSoftware title Smithbox reads (DS1 and Sekiro are done; DS3/ER/BB share formats). |

## Techniques adopted

- Melty/universal-modder workflow conventions already present and kept: converters that run on the user's files,
  game assets never committed (`extracted/`, `mod/` gitignored), evidence logs per run, scripted in-game oracle
  (`tools/bosslab_drive.py` uses the universal-modder input adapter).
- New, in its spirit: a **single data-driven batch importer** (`tools/convert/build_sekiro_roster.py` +
  `data/sekiro_roster.json`) replacing the per-enemy hand-written scripts used for the Ogre, so the remaining 17
  roster entries are built in minutes.

## Not adopted (and why)

- Passthrough / two live processes: violates the standalone requirement and would not move FromSoftware assets.
- fal-generated assets: the request is for the original Sekiro enemies; placeholders are disallowed.
- The `fal` MCP server failed to connect (expired token) in this session; it is not needed.

## Risk of Rain 2 (Unity) follow-up (2026-10-10)

Question: can Melty / universal-modder speed up importing Unity characters (Risk of Rain 2) into Nightreign?

| Question | Finding |
|---|---|
| Asset access | universal-modder ships no Unity readers or FromSoftware writers. Its "port the content" pattern again means "convert from the user's install", which this project now does with UnityPy (Addressables bundles + MonoScript typetrees) and the Addressables catalog. |
| Runtime hooks / memory | Passthrough would run RoR2 next to Nightreign and stream state; the finished mod must not need RoR2, so this was not used. Running both games was not needed for extraction either: animator curves, AI tables (AISkillDriver), entity-state code (RoR2.dll IL scan) and Wwise banks are all readable offline. |
| Animations / behaviour transfer | Not provided by Melty. Implemented here: Mecanim curve decoder -> Havok spline encoder, AI tables from AISkillDrivers, attack timings from animator `*.hitBoxActive` curves. |
| Batch automation | The batch is driven by `data/ror2_roster.json` + `tools/ror2/build_ror2_enemy.py` (one command per character; reviewed per-boss overrides). |

Tools compared for Unity extraction: AssetRipper (exports a full Unity project through its GUI/web service; heavy
for scripted batch reads), AssetStudio (FBX export; animation curves would still need re-encoding), UnityPy (chosen:
scriptable, reads Addressables bundles and typetrees directly), wwiser + vgmstream for Wwise audio.
