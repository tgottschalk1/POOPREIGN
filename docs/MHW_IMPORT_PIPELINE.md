# MONSTER HUNTER: WORLD -> Nightreign import pipeline

First import: Rathalos (`mhw.rathalos`, c6700), 2026-11-01/02. Status and history: `MHW_IMPORT_PROGRESS.md`.
Everything is read from the owner's own MHW install at build time; extracted files stay in `extracted/` (gitignored),
generated game files in `mod/` (local). All readers are our own (GPL community tools were documentation only).

## Tools

| Step | Tool | Output |
|---|---|---|
| Archive index / extract | `tools/mhw/mhw_chunk.py index` / `extract <regex>` | `extracted/mhw/files/...` (Oodle via Nightreign's oo2core) |
| Model + skeleton + textures | `tools/mhw/mhw_extract.py <em> --dst cXXXX` (mod3, tex; materials auto-matched) | `extracted/mhw/<em>/model.json`, `skeleton.json`, `textures/` |
| Motions | `tools/mhw/mhw_clips.py` (LMT -> clips, 60 -> 30 fps; root turn carried in the Master pose + `yaw_curve`) | clip JSON |
| AI tables (reference) | `tools/mhw/mhw_thk.py` (THK dump) | `extracted/mhw/thk_dump/<em>/` |
| Think mode (MHW's AI in the DLL) | `tools/mhw/mhw_think.py <em> --dump`, `mhw_think_sim.py <em>` (config `think` in `build_mhw_enemy.MONSTERS`; design `docs/MHW_MONSTER_AI.md`) | `bosses/MHW/<Name>/think.json` (gitignored), ai.json `mhw` |
| Roster ids / difficulty | `tools/mhw/mhw_roster.py` (20 monsters, dst c6700-c6719) | - |
| Offline prep (all monsters) | `tools/mhw/mhw_prepare.py [em ...]` | `extracted/mhw/prep/<em>.json`, previews |
| Rage / stamina tables | `tools/mhw/mhw_dtt.py <em>` | think config `rage` / `stamina` |
| Part data | `tools/mhw/mhw_poedb.py [em ...]` (cached poedb pages) | think config `parts`, `hp_base` |
| Batch lab recording | `tools/mhw/reflab/record_roster.py [--plan]` (owner only, unattended ~5 h) | `extracted/mhw/reflab/<em>_actions.json` |
| Reference lab | `tools/mhw/reflab/mhwlab.py start / boot <quest> / cmd ... / stop` (SharpPluginLoader + MhwRefLab plugin, save backed up and restored) | `C:\GameMashups\MHWRefLab\records\session-*.jsonl` |
| Action recordings | `tools/mhw/reflab/record_actions.py --names <table>`, `record_hits.py --names <table>`, `summarize.py --names <table>` | `extracted/mhw/reflab/<em>_actions.json` |
| Config draft | `tools/mhw/mhw_draft.py <em> --dst cXXXX --name <Name>` | a `MONSTERS` entry to paste and tune |
| Hits / dummies / fireballs | `tools/mhw/mhw_hits.py` (called by the builder) | TAE windows, AtkParam / Bullet rows, FLVER dummies |
| Sounds | `tools/mhw/mhw_audio.py` (called by the builder) | `mod/audio/<dst>/audio.json` + wav |
| Timeline reader | `tools/mhw/mhw_timl.py <lmt> <motion>` (debug dump) | - |
| Build + install | `tools/mhw/build_mhw_enemy.py <em> --install` | `mod/chr/<dst>*`, `mod/sfx/sfxbnd_<dst>.ffxbnd.dcx`, `bosses/MHW/<Name>/`, spec for the regulation |

After any install: `tools/.venv/Scripts/python.exe tools/convert/build_sekiro_regulation.py --install` (game closed).
Then `build/RelWithDebInfo/BossControllerTests.exe --registry bosses` and, for the randomizer, the workbook export
(`tools/poopreign/difficulty_workbook.py export`).

## Adding a monster

1. **Pick ids**: the monster's `em` id (MHW `em/emXXX/00`), a free Nightreign character id (`c67xx`; the builder
   refuses one Nightreign already uses), its Leviathon action table (`extracted/mhw/thirdparty/Leviathon/common/
   ActionDumps/emXXX.txt`; a monster may share its sibling's, as Rathalos uses Rathian's `em001`) and its sound set
   (`sound/em/<set>.wwev` + `sound/wwise/Windows/<set>_se.nbnk` / `_vo.nbnk`; Rathalos uses `em001`).
2. **Extract**: `mhw_chunk.py extract '^em/emXXX/00/' '^sound/em/<set>' '^sound/wwise/Windows/<set>_'`, then
   `mhw_extract.py emXXX --dst cXXXX`. Check the printed material map (shadow / wound / eye-sphere materials are
   skipped; add a `MONSTERS` entry in `mhw_extract.py` to override).
3. **Record in the lab** (owner OK for the modded lab, 2026-11-01): `find_quests.py <monster type> --solo` (type =
   SharpPluginLoader `MonsterType`, not the em number: Rathalos 1, Deviljho 20), `mhwlab.py start`, `mhwlab.py boot
   <quest id with the monster>` (Rathalos: 533, Deviljho: 63108), `mhwlab.py cmd target <type>`, then (one command
   at a time: back-to-back commands overwrite the command file) `mhwlab.py cmd dumpactions` when Leviathon's dump has
   only the shared group-1 actions: the recorder logs every action's MHW class name (`nActEm043::QuickTurn`);
   convert them to `Leviathon/common/ActionDumps/<em>_lab.txt` (`ACTION::QUICK_TURN`) and use `--names <em>_lab`, `record_actions.py --names <table>` (every action forced
   and recorded; mounts, traps, area moves, eating, etc. dropped), `record_hits.py --names <table>` (hunter in front,
   hits logged with their motion frame), `summarize.py --names <table> --out extracted/mhw/reflab/<em>_actions.json`,
   `mhwlab.py stop`. `mhw_hits.summarize_hits` reads every session in the records folder: move a finished monster's
   sessions to `records/<em>/` first.
4. **Draft the config**: `mhw_draft.py` -> paste into `build_mhw_enemy.MONSTERS`, then review:
   - `attacks`: action id -> (min m, max m, weight), centre distances (no capsule offset). Remove follow-up actions
     that are part of another chain (put them in `follow`).
   - `air` (flying monsters): flight `loco` (idle / walk / run / back) and `turn` motions, air `attacks` and the
     `landing` chains; a "TAKE_OFF" explicit chain on the ground switches to the flight table (ai_air.json).
   - `explicit_chains`: chains the lab could not record whole, as action ids and `(bank, motion, seconds)` tuples.
   - Angle-variant families, turn profiles, blends and flight altitude are automatic (`mhw_turns.py`, from the LMT
     and the lab recordings); check `build_report.json` `families` / `turns` / `blends` / `flight_lift`.
   - `spawn_difficulty`: required by the randomizer (docs/SPAWN_DIFFICULTY.md "Required for every future import").
5. **Build**: `build_mhw_enemy.py <em> --install`, regulation, registry check, then an agent fight test
   (Boss Lab, damage on, `logs/bosslab.log` `combat: player took` lines against the clip log).

## Engine facts learned on Rathalos (apply to every MHW import)

- **FLVER dummies need `FollowAttachBone = true`** (every native Nightreign dummy is). `model.json "dummy_follow":
  true` (set by `mhw_hits.add_dummies`); without it every hit point stays at its bind spot.
- **Turning is clip-driven** (ai.json `"turning": "clip"`, `BossController::ClipTurn`): poses carry no root yaw; each
  clip's animations.json `turn` drives the heading. `aim`: MHW's angle-correction window (from the lab's per-frame
  rotation), scaled to the target and tracked until the window ends; `fixed`: the LMT root curve (spins that always
  turn the same). Turn clips end at MHW's recorded cut. Root travel is written in the turning frame.
- MHW turn clips (QUICK_TURN) carry 20-30 m of root travel that MHW does not apply: they play in place.
- **Blends**: every clip starts with TAE event 16 (Nightreign's graph transition takes its length), from the `.mbd`
  interpolation frames: max(new motion 'in', previous motion 'out').
- **Angle variants**: families of two triples [0,-90,-180][0,+90,+180] of consecutive motions; the controller plays
  the member nearest the bearing. Triples in different flight states are split (Rathalos shots 0:58-60 / 0:61-63).
- **Flight altitude** lives in MHW's world position, not in most flying motions: lift = recorded lowest world height
  - root lowest height for air-chain motions only ever played airborne (hits and muzzles include it).
- **Hit windows from the motion** (`mhw_hits.SHAPES`: a part is live while it moves faster than a threshold and is
  low enough to reach a player) plus the recorded MHW contacts; body slams / charges hit once per clip.
- **Hit points**: reviewed per monster in `mhw_hits.DUMMIES`, otherwise `auto_dummies` (front-most bone = mouth,
  back-most chain = tail, lowest per side = feet, outermost = wings). Check them in `build_report.json`.
- **Projectiles**: DLL-driven NPC bullets fly along the dummy's forward axis; yaw homing works but pitch needs
  `homingAngleX`. Each breath clip gets its own muzzle dummy on Master aimed at the ground `AIM_RANGE` m ahead at
  its release frame. Bullet rows clone the emitter donor 10301000 (other donors burst for 0 damage); impact blasts
  sweep (1 m over 0.5 s). Fire visuals: Nightreign's c4660 fireball / blast FXR, copied into the monster's own
  `sfxbnd_<dst>` (`fx-subset`).
- Release frames: recorded hit frame minus 12; without a recorded hit, the jaw opening (lower jaw <-> head top
  distance) marks each shot.
- **Sounds**: LMT motions embed timelines (TIML). Event types hold MHW sound request ids in constant "slot" tracks;
  trigger tracks fire them (interp 5: N-th non-zero slot, interp 6: bit mask). `.wwev` maps request -> Wwise event
  (129-byte entries, u16 id, event at +4); events are rendered with wwiser + vgmstream. Gain: `data/import_audio.json`
  `"Monster Hunter: World": 0.3`.
- Out of scope by owner decision: area changes / fleeing, environment stuns and traps, mounting (and grabs such as
  Rathalos's CATCH_ATTACK).
