# Reference lab: measuring the original game instead of guessing

Written 2026-10-11. The RoR2 imports kept failing play tests in ways that static asset extraction could not explain
(rubber-banding, frozen flyers, Mithrix attacking away from the player). The reference lab runs the **original game**,
spawns its enemies under scripted conditions and records what they actually do; a matching trace from the Nightreign
DLL is compared against it. Pipeline:

    original game -> asset extraction -> behaviour capture (lab) -> conversion (uses the measurements)
                  -> Nightreign integration -> automated comparison (trace vs reference) -> play test

## RoR2 lab (tools/reflab/ror2/)

| Piece | What it is |
|---|---|
| `setup_reflab.py` | Copies the Steam install to `C:\GameMashups\RoR2RefLab\game` (Steam folder only read), installs pinned Thunderstore packages (BepInExPack 5.4.2122 + its RoR2 fixes; UnityExplorer, DebugToolkit for manual inspection), Newtonsoft.Json 12 (BepInEx needs it; this RoR2 build lacks it), builds and installs the guard + plugin. `--plugin-only` rebuilds just the plugin. |
| `RefLabGuard/` | BepInEx **preloader** patcher: rewrites RoR2.dll in memory so every Steam Cloud file operation throws and achievements are no-ops. Fails closed even if the plugin does not load. |
| `RefLab/` | BepInEx plugin: save system redirected to `<lab>/profile` ("RefLab" profile), achievements / lobbies / connects / listen servers refused, `cheats 1`; localhost command server (127.0.0.1:47420); run control (offline `host 0`, Titanic Plains, no director spawns, god-mode player, flat-arena finder, scripted player paths); the recorder. |
| `reflab.py` | Client: `launch` (starts the copy directly with `SteamAppId`, kills it unless the guard and plugin log in), `send <cmd>`, `capture <keys>` (approach / orbit / kite scenarios per roster key), `quit`. |
| `analyze.py` | Recordings -> `data/reference/ror2/<key>.json`: travel speeds, locomotion speed, turn rates, model-vs-body offsets, kept distance, per entity state duration / displacement / direction / turn / event timeline (effects, projectiles, bullets, blasts, overlaps, damage, sounds, attached objects), line renderers (beams), projectiles, AI drivers, skills, hurt/hit boxes. |
| `compare.py` | Nightreign trace (`logs/ror2_trace_ror2_<key>.jsonl`, written by `Ror2Controller::Trace` at 30 Hz) vs reference: speeds at body scale, moving fraction, turn rate, position snaps, per state duration / displacement / turn. |

Recorder fields (one JSON object per line): `body` (static data incl. capsule, AI drivers, skills, animator layers and
parameters, hurt/hit boxes, child locator), `s` (per frame: gameplay position / velocity / root motion / facing, model
transform, main hurt box = lock-on point, aim, move input, AI driver + target, every state machine's state, animator
layers / clips / parameters, skill stocks and cooldowns, line renderer points / widths / colours, worm segments), `p`
(player), `state` (logged before `OnEnter`) / `state_fields` (runtime fields after it) / `state_exit` / `state_statics`,
`anim`, `fx`, `proj` / `proj_start` / `pj` / `proj_end`, `bullet`, `blast`, `overlap`, `dmg`, `snd`, `attach` / `detach`.
RoR2 detaches models from their bodies (`ModelLocator`): both hierarchies are scanned for attached effects.

### Safety

- The Steam install is never modified; BepInEx / doorstop exist only in the copy. Launching RoR2 from Steam is vanilla.
- First launch (2026-10-11 16:24) happened before the guard existed and with every plugin failing on the missing
  Newtonsoft.Json: the copy ran as vanilla RoR2 and loaded / re-saved the real profile exactly as a normal launch
  does (backup of that file: `RoR2RefLab/backups/`). Since then the guard + plugin redirect is verified in the log
  ("RefLabGuard active: 25 ... methods disabled", "save storage -> ...\profile") and the real profile's timestamp is
  unchanged.
- No public multiplayer: only `host 0` (offline); lobby / connect / listen paths are patched out.

### Manual use

`python tools/reflab/ror2/reflab.py launch`, then e.g. `send spawn master=GolemMaster dist=30`, `send record name=x
seconds=20`, `send player path=circle radius=10 speed=6`. UnityExplorer (F7 in game) and DebugToolkit console
commands are installed for interactive inspection.

## What the measurements changed (shared rules, 2026-10-11)

1. **Root motion is removed from the pose.** Unity extracts RootT / RootQ from the root node and the skeleton stays on
   the body. The extractor sampled the raw curves, so Beetle / Golem / Lemurian / Beetle Queen / Titan / Voidling walk
   clips drifted a full stride (Golem 3.45 m / 1.45 s) ahead of the character controller and snapped back every loop -
   the rubber-banding and the lock-on dot "lagging" the model. Lab: Golem chest stays within 0.4 m of its body while
   walking. `ror2_extract.py root_motion_frames()` now subtracts the motion from every bone.
2. **Body and Weapon state machines run side by side.** A Weapon-machine attack (Lesser Wisp embers, Golem laser) no
   longer stops the body; its clip gets a moving copy per direction (`move_clips`). Lab: a kited Lesser Wisp moves 94%
   of the time while attacking every 4 s; the import stood still ~90% of the time.
3. **Interrupt windows.** `durationBeforePriorityReduces` -> `interrupt_after`: another ready skill cuts the state
   short (Mithrix: 4 s sprint bash measured 0.75 s, 4 s slam 2.27 s in RoR2 - he chains slam / bash / slide).
4. **Dashes are calibrated and directional.** Measured distance / time per dash state at body scale; slides get a copy
   per direction chosen by the driver's travel (RoR2 SlideIntroState: strafe -> left / right, flee -> back). Lab:
   every Mithrix slide is ~22 m in 0.3 s in its own direction while facing the player.
5. **Measured state timing and AI data** are in the reference JSON for every captured character; use them before
   heuristics (`ror2_controller.load_reference`).

## Generalising to other games

The lab pattern is engine-agnostic: an isolated modded copy + an in-process recorder that logs the same field set
(gameplay position, visual model, lock-on point, facing, AI decision, state / animation, hits, effects, projectiles)
+ the same Nightreign trace -> one comparison tool. For Unity / Mono games reuse RefLab (BepInEx + Harmony); for
IL2CPP use BepInEx 6; for other engines an injected DLL or a debugger script fills the same JSON-lines schema.
