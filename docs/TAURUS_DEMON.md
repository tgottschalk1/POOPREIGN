# Taurus Demon (Dark Souls Remastered) - asset inventory and porting plan

## 2026-11-02 Demon Ruins falling fix

The owner observed Taurus Demons jumping into the ground during the 50-body
Nightlord test. The session log repeatedly requests clip 3008, followed by HP0
at heights near -1000. Source animation purposes identify 3008 as a ledge jump
with about -7.9 m vertical travel; 3009 is its elevation/turn counterpart.
Those source-map acts do not belong in a flat Nightreign arena. The AI config
now excludes both from attack/spacing/leap selection, retaining ordinary ground
attacks and the 3002 -> 3003 combo. The character's physics is not warped.

`tests/test_combat_policy.py` checks the selectable moves and combo. The source
controller eligibility exporter accepts the edited AI. No DLL/character bundle
build, mod installation or in-game automation was performed for this fix while
the owner/Claude session is active. Refresh source configs with Boss Lab F12
before a new test. Enemy damage policy: `docs/ENEMY_COMBAT_POLICY.md`.

Source install: `C:\Program Files (x86)\Steam\steamapps\common\DARK SOULS REMASTERED` (loose files, read-only).
Inventory tools: `tools/inspect_bnd.py`, `tools/hkx_versions.py`, soulstruct 2.6.0 (`soulstruct.darksouls1r`).

## What Taurus Demon is made of (DSR)

| Part | File / data | Format (verified) | Nightreign equivalent | Verdict |
|---|---|---|---|---|
| Model | `chr/c2250.chrbnd.dcx` -> `c2250.flver` (1.23 MB) | FLVER2 (DS1 era) | FLVER2 (ER-era version) | convert: re-write vertex buffers/layouts + materials (DS1 MTD -> NR MATBIN), bones keep names |
| Textures | `chr/c2250.chrtpfbdt` + `c2250.chrtpfbhd` (6.1 MB) | TPF (DDS) split bdt/bhd | `.texbnd.dcx` with TPF | repack (DDS formats are compatible; BC re-encode only if needed) |
| Skeleton | `anibnd/Skeleton.HKX` | Havok tagfile **2015.1** (hkaSkeleton) | Havok **2018** tagfile | convert 2015 -> 2018 |
| Animations | `chr/c2250.anibnd.dcx`: 53 clips a00_0000 ... a00_9062 | Havok 2015.1, **hkaSplineCompressedAnimation** | Havok 2018 animations in `.anibnd.dcx` | convert each clip (decompress -> recompress for 2018) |
| Animation events | `c2250.tae` (in anibnd) | TAE (DS1 TAE3) | TAE (ER-era) | convert: map event types (attack behaviour, sounds, sfx, invincibility, cancel windows) |
| Behaviour graph | none (DS1 drives animations from TAE / code) | - | **required** `.behbnd.dcx` (hkbBehaviorGraph 2018) | create: generic enemy graph from a donor (e.g. c4600 Troll) remapped to Taurus animation IDs |
| Ragdoll / collision | `c2250.hkx` (hkaRagdollInstance, hkaSkeletonMapper), `c2250.hkxpwv` | Havok 2015 physics + DS1 physics weights | Havok 2018 ragdoll / character proxy | convert or borrow donor capsule first |
| Hitboxes | dummy polys in the FLVER + AtkParam_Npc referenced from BehaviorParam | FLVER dummies | same concept | keep dummy polys; port params |
| Stats | NpcParam 225000 (Undead Burg): MaxHP 1215, BehaviorVariationID 22500, HitRadius 1.5, HitHeight 3.5, Weight 500, TurnVelocity 90 | GameParam.parambnd | NR NpcParam | new NR row (scaled to NR player HP), cloned from Troll row |
| Attacks | BehaviorParam (non-player) 140 rows 225000100-2253xxxxx -> AtkParam_Npc | params | NR BehaviorParam / AtkParam_Npc | port rows, rescale damage |
| AI | NpcThinkParam 225000 (battle goal 225000, logic 10000); `script/m10_01_00_00.luabnd.dcx` -> `225000_battle.lua` (16 KB) | **Lua 5.0 bytecode** (`\x1bLuaP`) | HavokScript (Lua 5.1-based) goal scripts | decompile + rewrite against NR's goal API (same Goal/SubGoal design) |
| Sounds | FMOD event banks (`sound/`) referenced from TAE | FMOD | Wwise | not portable directly; later: re-author as Wwise events or reuse NR sounds |
| VFX | `sfx/` ffx referenced from TAE | DS1 FFX | ER-era FXR | not portable directly; later: substitute NR effects |

## Why these conversions (not assumptions)
- Havok versions were read from each file's `SDKV` tag (all 54 hkx = `20150100`). Nightreign's own Havok version still
  has to be read from its archives (Milestone 3, step 1) before choosing the converter; ELDEN RING uses 2018.
- The AI file signature is `1b 4c 75 61 50` = Lua 5.0. It cannot run in Nightreign's HavokScript VM, so the AI is
  rebuilt from the decompiled logic (attack ranges, probabilities, combos) - the behaviour stays Taurus's, the language
  changes.
- DS1 has no Havok Behavior graph: Nightreign enemies cannot play animations without one, so a graph has to be supplied.

## Proposed pipeline (Milestones 3-5)
All outputs go to a me3 **package** folder (`mod/` in this project) that overrides/adds files at load time; vanilla
archives and `regulation.bin` in the game folder are never modified.

1. **Nightreign side unpack (read-only):** get the donor files for c4600 (Troll): chrbnd, anibnd, behbnd, texbnd and
   the param layout, via Smithbox (NR support, decrypts the archives) or me3's decrypted-BHD cache + an Oodle-capable
   unpacker. Record NR's Havok/FLVER/TAE versions.
2. **Milestone 3 - model:** `tools/convert/ds1_flver_to_nr.py` (SoulsFormats via Smithbox's libraries or soulstruct
   FLVER) writes `c2250.flver` in NR's FLVER version with NR materials; textures -> `c2250.texbnd.dcx`. Character uses
   the Troll's behaviour/animations temporarily (T-pose or Troll-driven) only to see the model in the Boss Lab.
   Spawn: boss.json `model: "c2250"` with a cloned Troll NpcParam.
3. **Milestone 4 - skeleton + animations:** convert Skeleton.HKX and the 53 clips 2015 -> NR's Havok version
   (soulstruct-havok / HKLib 2018 tooling; verify with a round trip before trusting it), rebuild the anibnd with
   NR's TAE version, and build a minimal behbnd (idle / move / attack-by-ID / damage / death states) from the donor graph.
4. **Milestone 5 - behaviour:** port NpcParam, BehaviorParam, AtkParam_Npc rows (new id range), dummy-poly hitboxes;
   decompile `225000_battle.lua` and write `225000_battle.hks` for NR with the same attack selection; NpcThinkParam
   row pointing at it. Damage values scaled to Nightreign HP.
5. Register in the Boss Lab: set `status: "playable"` + spawn ids in `bosses/DarkSouls1/TaurusDemon/boss.json`.

Each converter is generic (input: any DS1 `cXXXX`), so boss #2 from DS1 reuses all of it.

## Open questions for Milestone 3
- NR's FLVER / TAE / Havok versions (read from the donor files).
- Whether me3 packages can add a brand-new chr id (expected yes, as in ELDEN RING mods) - first test with a copy of
  c4600 renamed to c2250.
- Smithbox CLI/automation possibilities vs. using its libraries (SoulsFormats/HKLib) from scripts.

---

## Milestone 3 result (2026-10-04): the real Taurus Demon model in Nightreign - DONE

Build: `tools/convert/build_ds1_boss.sh c2250 c2250 c4600` (regenerates `mod/chr/c2250*` from the installs).
Boss Lab -> Dark Souls Remastered -> Taurus Demon -> F2 shows the DSR model, textured, correct proportions, club in
hand, standing in its reference pose (screenshot logs/session_m3_final.png). Kill / despawn / respawn work; no crash.

| Part | Status | How |
|---|---|---|
| Model | **converted** | `NrTool ds1-model`: FLVER2 0x2000C -> 0x20021 (streams, global bone ids, triangle lists, node flags, skeleton set, centre+extent bounds), round-trip checked |
| Materials | **converted (basic)** | every DS1 MTD -> generic `C[AMSN]` matbin with AlbedoMap = g_Diffuse, NormalMap = g_Bumpmap; specular/metallic not mapped (skin looks flat), fur not alpha-tested yet |
| Textures | **repacked** | DSR TPF (BXF3 chrtpfbhd/bdt) -> `c2250_h/_l.texbnd.dcx`; DDS kept as-is (DXT1 / BC5 / BC7) and they load |
| Skeleton | **converted** | `ds1_skeleton_export.py` (soulstruct-havok reads hk2015) -> `NrTool nr-skeleton` (Smithbox HKLib writes hk2018 into a real NR skeleton.hkx template; template round trip content-identical) |
| Bone names | fixed | DS1 bone 41 is Japanese (`master エクストラ01Nub`, Shift-JIS in Havok, UTF-16 in FLVER): both converters map non-ASCII runs to `JP` |
| Animations | none yet (M4) | donor division anibnds removed: Troll clips target 228 bones |
| Behaviour graph | donor c4600 placeholder | renamed strings only |
| Ragdoll / cloth / hkxpwv | removed | Troll versions map Troll bones; Taurus's 2015 ragdoll not converted yet |
| Params / AI | Troll placeholders | NpcParam / NpcThinkParam 46000000 |

Experiments: **E1** Taurus FLVER on the Troll's skeleton/animations -> visible but distorted (bones matched by name,
different rest pose). **E2** + Taurus skeleton, no donor animations/ragdoll/cloth -> correct model, reference pose, stable.

Failed approaches: soulstruct-havok 1.5.0 cannot write hk2018 tagfiles (strings tagged ConstCharArray rejected, then
missing type format flags) - writing moved to HKLib.

### Next (Milestone 4) - done, see below

---

## Milestone 4 result (2026-10-04): Taurus Demon animates with his own DSR animation set - DONE

One command rebuilds everything from the installs:
`tools/convert/build_ds1_boss.sh c2250 c2250 c4600 bosses/DarkSouls1/TaurusDemon` -> `OK - no conversion failures`.

### Results against the success criteria
| # | Criterion | Result | Evidence |
|---|---|---|---|
| 1 | own model + skeleton | yes | M3 (FLVER + 86-bone hk2018 skeleton) |
| 2 | real idle works | yes | spawns in DS1 idle (a00_0000, 4 s), loops; close-up logs/m4_attack3_s.png |
| 3 | root-motion movement | yes | measured on the physics capsule (below) |
| 4 | attack animation | yes | all 14 attacks 3000-3013 + 14 variants play; 3004 lunge measured 1:1 |
| 5 | hit / death | death: yes (kill -> NR death role -> DS1 2200, fades out). Hit reaction clip plays (2000) but cannot be triggered naturally: **no hurtboxes** (see limitations) | logs/stress_run2.json, anim_cycle_full2.json |
| 6 | full set batch-converted | **53/53**, 0 failures, lossless (decode check: identical) | extracted/convert/c2250/verify_nr_anims.txt |
| 7 | reusable pipeline | `build_ds1_boss.sh` (any DS1 chr + per-boss mapping files) | tools/convert, tools/NrTool |
| 8 | repeated spawn/reset stable | yes: 5x spawn/despawn, 3x reset, Taurus<->Troll x2, F12 reload, rapid switching, no crash | logs/stress_run1/2.json |
| 9 | TAE understood for M5 | yes (event map + per-event counts below) | tools/convert/tae_event_map_ds1_nr.json |
| 10 | no Troll animations visible | yes: the package holds only Taurus clips; Troll-only graph roles have no clip | anim cycle 53/53 |

### Animation inventory (all 53 clips; in-game column = Boss Lab animation cycle, logs/anim_cycle_full2.json)
Every clip: hkaSplineCompressedAnimation, 30 fps, 86 tracks, Havok 2015.1 -> 2018.1. DS1 forward = local -Z (same as
Nightreign). "Lab request" = the Nightreign id the Boss Lab sends to play the clip (attack role or event slot).

| ID | Purpose | Conf. | Dur (s) | Frames | Root motion (x, y, z m / yaw) | Loops | TAE events (DS1) | NR graph role(s) | Lab request | In game |
|---|---|---|---|---|---|---|---|---|---|---|
| 0 | idle | confirmed | 4.00 | 121 | - | yes | 5 | idle (battle) - DS1 Taurus has one idle, idle (default) | 20000 | PASS |
| 200 | walk forward | confirmed | 2.00 | 61 | +0.00, +0.00, -4.07 | yes | 11 | walk forward (battle), walk forward (default) | 20002 | PASS |
| 201 | walk backward | confirmed | 2.00 | 61 | +0.00, +0.00, +3.38 | yes | 11 | walk back | 20003 | PASS |
| 202 | walk left | confirmed | 2.00 | 61 | +2.65, +0.00, +0.00 | yes | 11 | walk left | 20004 | PASS |
| 203 | walk right | confirmed | 2.00 | 61 | -2.65, +0.00, +0.00 | yes | 11 | walk right | 20005 | PASS |
| 500 | run forward | confirmed | 1.07 | 33 | +0.00, +0.00, -6.34 | yes | 10 | run | 20006 | PASS |
| 602 | turn left 90 | confirmed | 1.33 | 41 | +0.00, +0.00, +0.00 / -90 deg | no | 11 | turn left 90 (battle), turn left 90 (default) | 20007 | PASS |
| 603 | turn right 90 | confirmed | 1.33 | 41 | +0.00, +0.00, +0.00 / +90 deg | no | 11 | turn right 90 (battle), turn right 90 (default) | 20008 | PASS |
| 604 | turn left 180 | confirmed | 1.67 | 51 | +0.00, +0.00, +0.00 / -180 deg | no | 15 | turn left 180 (battle), turn left 180 (default) | 20009 | PASS |
| 605 | turn right 180 | confirmed | 1.50 | 46 | +0.00, +0.00, +0.00 / +180 deg | no | 15 | turn right 180 (battle), turn right 180 (default) | 20010 | PASS |
| 701 | leap back | confirmed | 2.67 | 81 | +0.00, +0.00, +6.79 | no | 17 | step back | 20011 | PASS |
| 1500 | reaction 1500 (common behaviour 20257) | unconfirmed | 1.33 | 41 | - | no | 2 | event slot only | 20012 | PASS |
| 1750 | stagger (vulnerable) | likely | 4.33 | 131 | - | no | 15 | super armour break (stagger) | 20013 | PASS |
| 2000 | hit reaction (poise break) | likely | 2.83 | 86 | - | no | 11 | damage extra large, damage weak back, damage weak front, damage weak left, damage weak right | 20015 | PASS |
| 2200 | death | confirmed | 5.50 | 166 | - | no | 23 | death | 20016 | PASS |
| 2250 | hidden pose (1 frame) | confirmed | 0.03 | 2 | - | no | 2 | death idle (dead pose) | 20017 | PASS |
| 2520 | plunge / grab victim | likely | 4.67 | 141 | - | no | 19 | thrown / grabbed | 20018 | PASS |
| 2521 | death after plunge | likely | 2.67 | 81 | +0.00, +0.00, -2.44 | no | 24 | death while thrown | 20019 | PASS |
| 2522 | hidden pose after plunge (1 frame) | likely | 0.03 | 2 | - | no | 2 | event slot only | 20020 | PASS |
| 3000 | attack 3000 | unconfirmed | 4.67 | 141 | +0.00, +0.00, -1.92 | no | 30 | attack | 3000 | PASS |
| 3001 | attack 3001 | unconfirmed | 6.13 | 185 | - | no | 29 | attack | 3001 | PASS |
| 3002 | attack 3002 | unconfirmed | 4.53 | 137 | +0.00, +0.00, -3.82 | no | 30 | attack | 3002 | PASS |
| 3003 | attack 3003 | unconfirmed | 5.07 | 153 | - | no | 33 | attack | 3003 | PASS |
| 3004 | attack 3004 | unconfirmed | 5.33 | 161 | +0.00, +0.00, -5.70 | no | 31 | attack | 3004 | PASS |
| 3005 | attack 3005 | unconfirmed | 4.00 | 121 | - | no | 26 | attack | 3005 | PASS |
| 3006 | attack 3006 | unconfirmed | 4.53 | 137 | - | no | 24 | attack | 3006 | PASS |
| 3007 | charge attack | likely | 2.23 | 68 | +0.00, +0.00, -8.50 | no | 10 | attack | 3007 | PASS |
| 3008 | jump attack (up 7.9 m) | likely | 3.83 | 116 | +0.23, -7.95, -9.96 | no | 26 | attack | 3008 | PASS |
| 3009 | jump attack with 180 turn | likely | 7.83 | 236 | -0.49, +7.93, -11.82 / -182 deg | no | 41 | attack | 3009 | PASS |
| 3010 | attack 3010 | unconfirmed | 0.67 | 21 | none (no extracted motion) | no | 4 | event slot only | 20021 | PASS |
| 3011 | attack 3011 | unconfirmed | 2.00 | 61 | none (no extracted motion) | no | 6 | attack | 3011 | PASS |
| 3012 | attack 3012 | unconfirmed | 0.90 | 28 | none (no extracted motion) | no | 4 | attack | 3012 | PASS |
| 3013 | attack 3013 | unconfirmed | 4.00 | 121 | none (no extracted motion) | no | 27 | attack | 3013 | PASS |
| 4000 | attack 4000 (purpose unconfirmed) | unconfirmed | 4.67 | 141 | +0.00, +0.00, -1.92 | no | 28 | event slot only | 20022 | PASS |
| 4001 | attack 4001 (purpose unconfirmed) | unconfirmed | 6.13 | 185 | - | no | 29 | event slot only | 20023 | PASS |
| 4002 | attack 4002 (purpose unconfirmed) | unconfirmed | 4.53 | 137 | +0.00, +0.00, -3.82 | no | 31 | event slot only | 20024 | PASS |
| 4003 | attack 4003 (purpose unconfirmed) | unconfirmed | 5.07 | 153 | - | no | 31 | event slot only | 20025 | PASS |
| 4004 | attack 4004 (purpose unconfirmed) | unconfirmed | 5.33 | 161 | +0.00, +0.00, -5.70 | no | 35 | event slot only | 20026 | PASS |
| 4005 | attack 4005 (purpose unconfirmed) | unconfirmed | 4.00 | 121 | - | no | 25 | event slot only | 20027 | PASS |
| 4006 | attack 4006 (purpose unconfirmed) | unconfirmed | 4.53 | 137 | - | no | 27 | event slot only | 20028 | PASS |
| 4100 | attack 4100 (purpose unconfirmed) | unconfirmed | 4.67 | 141 | +0.00, +0.00, -1.92 | no | 33 | event slot only | 20029 | PASS |
| 4101 | attack 4101 (purpose unconfirmed) | unconfirmed | 6.13 | 185 | - | no | 32 | event slot only | 20030 | PASS |
| 4102 | attack 4102 (purpose unconfirmed) | unconfirmed | 4.53 | 137 | +0.00, +0.00, -3.82 | no | 38 | event slot only | 20031 | PASS |
| 4103 | attack 4103 (purpose unconfirmed) | unconfirmed | 5.07 | 153 | - | no | 38 | event slot only | 20032 | PASS |
| 4104 | attack 4104 (purpose unconfirmed) | unconfirmed | 5.33 | 161 | +0.00, +0.00, -5.70 | no | 35 | event slot only | 20035 | PASS |
| 4105 | attack 4105 (purpose unconfirmed) | unconfirmed | 4.00 | 121 | - | no | 26 | event slot only | 20036 | PASS |
| 4106 | attack 4106 (purpose unconfirmed) | unconfirmed | 4.53 | 137 | - | no | 24 | event slot only | 20037 | PASS |
| 7000 | special 7000 (turn-locked) | unconfirmed | 1.67 | 51 | - | no | 8 | event slot only | 20039 | PASS |
| 9000 | idle (turn-locked event idle) | likely | 4.00 | 121 | - | yes | 5 | event slot only | 20040 | PASS |
| 9001 | event pose (no gravity, invincible) | likely | 0.03 | 2 | - | no | 7 | event slot only | 20041 | PASS |
| 9060 | tower leap landing slam | likely | 4.67 | 141 | +0.00, +0.00, -2.46 | no | 25 | event slot only | 20042 | PASS |
| 9061 | tower leap (fall 11.5 m) | likely | 4.17 | 126 | +0.23, -11.46, -9.96 | no | 20 | event slot only | 20045 | PASS |
| 9062 | tower leap variant (fall 11.5 m) | likely | 4.17 | 126 | +0.23, -11.46, -9.96 | no | 20 | event slot only | 20046 | PASS |

TAE imports (no own hkx, kept as ImportOtherAnim in the new TAE): 1570 <- 2250, 1620 <- 2200, 1751 <- 1750,
2001/2002 <- 2000, 2202-2205/2207/2209 <- 2200, 2252/2253/2255/2257-2259 <- 2250, 7411-7414 <- 602-605.

### How an animation gets from DSR into Nightreign (generic, per step)
1. `ds1_anim_export.py`: soulstruct-havok reads each hk2015 clip; the spline header, raw spline data, binding
   (track -> bone) and extracted motion (root motion samples) are exported **as they are** - Havok's spline block
   format is identical in 2015 and 2018 (fields, maxFramesPerBlock 256, blockDuration 8.5, maskAndQuantizationSize =
   4 x tracks), so nothing is decompressed or re-encoded.
2. `NrTool nr-anims`: HKLib writes hk2018 tagfiles in Nightreign's division layout (variant "Animation Container",
   one spline animation, binding to skeleton `c2250`, hkaDefaultAnimatedReferenceFrame); each file is read back and
   compared field by field. DS1's 86 empty per-bone annotation tracks are dropped (Nightreign clips have none).
3. `verify_nr_anims.py`: decodes the DS1 original and the Nightreign file independently -> all 53 identical
   (translation, rotation, root motion).
4. `NrTool pack-anims`: `c2250_div00.anibnd.dcx` (template: the donor's div00 - div_data.txt, compendium, ver file;
   clips at 1000000000 + id) + `c2250_div00.blf` (BLI3 list, regex `a(\d{3})_(\d{6})`) as entry 6300000 of the main
   anibnd. Our tagfiles are self-contained (HKLib does not write compendium references) - the game loads them.
5. `NrTool nr-tae`: the boss's own TAE in Nightreign format (below).
6. `NrTool nr-rig-retarget` + `nr-graph-remap`: behaviour (below).
7. `ds1_anim_list.py`: Boss Lab `animations.json` (purposes from `anim_purposes.json`, request ids from the graph).

### Root motion (measured in game on the boss's physics capsule, CSChrPhysicsModule +0x70)
| Clip | DS1 root motion | measured | note |
|---|---|---|---|
| 3004 attack (lunge) | -5.70 m z (path +1.53 back then forward) | path tracks the clip 1:1 after the 0.33 s blend: -6.60 -> -5.80 measured vs -5.94 -> -5.12 clip (delta 0.80 vs 0.82) | blend-in absorbs the first 0.66 m |
| 200 walk forward | -4.07 m / 2 s | -3.53 m | blend-in |
| 500 run | -6.34 m / 1.07 s | -4.94 m | short clip, blend-in is 31% of it |
| 701 leap back | +6.80 m | +6.31 m | |
| 602 / 603 / 604 / 605 turns | -90 / +90 / -180 / +180 deg | peak -50 / +56 / -114 / +129 deg | direction right; the placeholder (Troll) AI turns him back to the player during the clip |
| 9062 tower leap | y -11.5, z -10 (gravity off) | carried the boss off the arena | as designed in DS1 (event animation) |
- Coordinate conventions are the same in both games: local forward -Z, up +Y; DS1 strafe 202 (+x) = NR walk-left 2002
  (+x), DS1 602 (yaw -90) = NR TurnBattle_Left90 5000 (yaw -90). Verified on the Troll's own clips.
- The engine applies root motion to the character controller, so collision stays in sync: against a palisade the
  same clips produce 0 m (logs/m4_stuck_s.png).

### TAE (events)
`NrTool tae-dump` (Smithbox templates DS1 / NR) dumps both formats: DS1 TAE (format DS1, 74 entries, 1189 events, 15
event types) vs the Troll's NR TAE (SoulsFormats format SDT, bank 38, 279 entries, 38 event types incl. Wwise sounds,
behaviour masks, twist modifiers, event groups). Mapping layer: `tools/convert/tae_event_map_ds1_nr.json`
(DS1 event -> meaning -> NR event); NR-only bytes (appended fields, event group, Unk04) are the most common values in
the real NR TAE (for jump tables: from events with the same jump table id).

| DS1 event | meaning | NR | converted |
|---|---|---|---|
| 0 Jump Table | state flags / AI cancel windows (ids 7, 8, 12, 19, 23, 24, 27, 39, 41, 51, 67, 69, 78, 79, 86 - same meaning in both templates) | 0 | 208 (ids 28 x1 and 92 x2 dropped: meaning not cross-checked) |
| 16 Blend | transition blend | 16 (no params in NR) | 63 |
| 193 Opacity keyframe | DS1 corpse fade, hidden poses | 193 | 23 |
| 224 Turn speed | turn speed windows | 224 | 47 |
| 1 Attack Behavior | hitbox (BehaviorParam judge ids 2250xxxxx) | TODO M5 | 78 - converting now would use the placeholder NpcParam's (Troll) attack rows |
| 5 Common Behavior, 66 SpEffect, 231 EzState | params / effects / ESD | TODO M5 | 34 |
| 96/109/110/112 FFX | DS1 effects | TODO VFX | 294 |
| 128/129 Sound | DS1 FMOD ids (NR: Wwise) | TODO audio | 389 |
| 144 Rumble | camera shake | TODO polish | 50 |
Consequences seen in game: the DS1 death clip's Death State event (jump table 12) really kills the boss in Nightreign;
the opacity events fade the corpse and hide the 1-frame poses exactly as in DS1.

### Behaviour graph (how Nightreign plays the clips)
- Nightreign's enemies share one Havok behaviour graph (Behaviors\c9997.hkx, a per-character copy in each behbnd).
  It selects clips through FromSoftware's `CustomManualSelectorGenerator` (CMSG): each CMSG has a TAE id (`animId`)
  and clip generators named `a00N_XXXXXX`; ids follow the ELDEN RING enemy convention (0 idle, 20 battle idle,
  2000-2003 walk, 2100 run, 5000-5013 turns, 6000-6003 steps, 3000-3039 attacks, 8xxx damage, 10000 death,
  11050 thrown, 20000+ scripted "Event" slots).
- `nr-graph-remap` + `graph_map.json` (per boss): every CMSG with an NR role id gets the boss id + clip
  (150+ CMSGs incl. ride variants); boss clips that no *requestable* role reaches get a generic Event slot (40 used of
  40); unmapped donor roles whose clip number collides with a boss clip of another meaning are disabled (NR 7000
  falling, NR 1750 idle transition). Unmapped donor roles (guard, ride, sleep, Troll attacks 3014-3039, ...) keep
  clip names that do not exist in the package -> they play nothing.
- `nr-rig-retarget` + `rig_map.json`: the donor's Characters\ and Behaviors\c2250.hkx hold rig-specific bone
  indices (Troll: 228 bones). Mapped by bone name; NR `Root` = DS1 `Pelvis` (explicit rig map); NR IK helper bones
  (`*_Target*`, `Root_Sencer`) do not exist on DS1 rigs -> 4 of 6 foot-IK legs, the foot-target handles, the hand-IK
  "feet" controls and the root bone-fix modifier are removed (report: extracted/convert/c2250/rig_report.json).
  Without this step the graph does not run at all (E2/E3: reference pose).
- What triggers what (verified): idle / walk / run / turn / step / damage / death roles are driven by the graph and
  the engine (AI movement variables, hits, HP 0); forced requests (CSChrEventModule) reach only attack (30xx) and
  Event (20xxx) ids - hence the event slots for the Boss Lab.

### Boss Lab animation test mode
Home / End = previous / next (select only), Insert = play, Delete = loop on/off; on-screen line: selected clip
(id, purpose, duration) + what the game reports as playing (TAE id, time / length); every base-layer state change is
logged (`anim: ... now playing <id> (length ...)`, loop restarts too). The selection survives fight resets.
`tools/anim_cycle.py` plays the whole list and checks the log (53/53 PASS) + contact sheet
(logs/anim_cycle_full2_sheet.png); `tools/stress_test.py` runs the spawn / reset / switch / reload / loop / rapid
switching / death phases.

### Remaining Troll (c4600) dependencies of c2250
| What | Status |
|---|---|
| NpcParam / NpcThinkParam 46000000 | Troll stats (HP 3003) and **Troll AI**: it picks attacks by Troll ids - 3000-3009/3011-3013 now play Taurus's attacks, 3014-3039 have no clip (he holds the idle) |
| Behaviour graph structure (c9997 copy, Characters\, Behaviors\ c2250.hkx, project file) | Nightreign's generic enemy graph from the Troll's behbnd, re-pointed / retargeted; HKS scripts c9997.hks / modifier.hks referenced (c2250.hks does not exist) |
| TAE header, event groups, NR-only event fields | taken from the Troll's TAE as the format template (no Troll events or animations) |
| Division support entries (div_data.txt, compendium, ver) + blf header | from the Troll's div00 / blf (the compendium is unused by our self-contained clips) |
| Binder layouts (chrbnd / anibnd / behbnd) | Troll's, contents replaced |
| Animations | **none** - only Taurus clips exist in the package |

### Known problems / limitations
- **No hurtboxes**: the player's hits pass through (the M3 package has no ragdoll - the Troll's maps Troll bones).
  Inferred, not proven: automated mouse attacks did not register even on the Troll in this session.
- No attack hitboxes, sounds or effects (TAE TODOs above); foot IK disabled (feet do not adapt to slopes).
- AI is the Troll's: Taurus stands in idle while the AI tries Troll attacks he does not have; turns get corrected
  by the AI mid-clip.
- The death clip kills (DS1 Death State event) - in the animation test mode playing 2200 / 2521 ends the fight
  (F4 resets).
- Boss Lab: havok space re-centres mid-session (40 m shifts seen); a reset to a stale anchor dropped the player into
  the void twice before this was detected - now any >10 m one-frame jump clears the anchor and resets refuse anchors
  >150 m away. Spawning along world +Z can put the boss inside scenery (palisade); placement should use the
  player's facing (M5).
- Materials: specular / metallic not mapped (skin looks flat) - unchanged since M3.

### Failed approaches / dead ends in M4
- SoulsFormats' TAE template reader cannot read Smithbox's TAE template XML (different layout) -> own parser.
- HKLib's type registry is ELDEN RING's: Nightreign's `CustomManualSelectorGenerator` added `bool isBasePoseAnim`
  (+198, hash 3571293576 -> 624531992); patching only the hash fails on graphs that set the flag -> registry patched
  in memory + a reflector registered through Krafs.Publicizer (tools/NrTool/NrHavok.cs).
- First root-motion/rotation check reported rotation differences: decoded spline quaternions are not unit length, so
  `1-|q.q|` was the wrong metric; component comparison shows identical data.
- Reading the playing animation with ELDEN RING's time-act layout (16-byte entries) returned floats; Nightreign's
  entries are 0x14 bytes with a base-layer flag.
- Forcing locomotion / damage / death role ids through the event module does nothing; only attack and event ids are
  requestable (-> event slots).
- "Next" auto-playing in the test mode played the death clips on the way and killed the boss -> select-only.

## 2026-10-05 autonomous M5 continuation (runtime validation pending)

Preserved the existing uncommitted M5 implementation: imported attack events, physics
ragdoll/hurtboxes, combat export, parameter conversion, facing-based spawn placement,
combat logging, and data-driven DLL AI. The controller reads Taurus attack distance
bands, combos, turns, movement and recovery from ai.json. Fixed failed animation
requests leaving stale controller state, repeated yaw reads, and invalid/zero-total
AI tables. Native damage/death states retain priority.

The asset build now builds NrTool without an implicit restore and generates combat
params, including Taurus NpcThinkParam 22500000 (logicId/battleGoalID zero). It merges
all bosses/*/*/params.json imports into mod/regulation.bin and rejects duplicate row
IDs. This removes the previous gap where boss.json selected a think row that the
build never generated. Zero native goals are the intended suppression mechanism;
reliable suppression is still UNVERIFIED in a fresh game session.

Validation: DLL compiled and deployed successfully with tools/build.ps1. NrTool
built with zero warnings/errors. Full build_ds1_boss.sh completed; 53/53 animations
decode identically, graph exposes all 53 clips, ragdoll has 19 bodies/18 joints,
TAE retains 419/1189 events. Regulation has 64 imported rows, subsequently re-read
and verified for every explicitly set field. Reserved donor bitfields normalize
on serialization and are excluded from that comparison. Param merge happy-path
and collision rejection checks passed.

Build setup: python -m venv tools/.venv; tools/.venv/Scripts/python.exe -m pip
install -r tools/convert/requirements.txt; dotnet restore tools/NrTool/NrTool.csproj.
Smithbox 2.2.6 and installed source/target games are still required. From Git Bash:
export PATH=/usr/bin:$PATH; bash tools/convert/build_ds1_boss.sh c2250 c2250 c4600
bosses/DarkSouls1/TaurusDemon. Some Soulstruct versions write diagnostic logs under
the user profile and need permission there. tools/build.ps1 normalizes inherited
PATH/Path duplicates before MSBuild. Close the game before deploying the DLL.

Next required validation: restart offline Boss Lab, spawn Taurus, confirm think
22500000 in the log, observe approach/turn/attack/combo/recovery without native
Troll requests, verify player->boss and boss->player damage and natural reactions,
F9 pause/resume, death/reset/despawn/reload. Existing logs predate the new build and
cannot serve as evidence. Sounds/VFX, balancing and IK remain incomplete.

## M5 runtime follow-up: 2026-10-05

Fresh sessions prove outgoing Taurus damage (239/216) and incoming sword damage
(104/87). The third session observed seven attack IDs, 3002->3003 combo, strafe,
approach, one successful 603 turn followed by 3005, F9 pause/resume, reset, reload
and despawn. No unexpected animation IDs appeared. Evidence is local:
logs/taurus_third_runtime.log and logs/taurus_third_report.json. F6 defeat is a
commanded kill, not proof of a complete natural kill or natural hit reactions.

Fixed discovery selecting a sparring NPC as player during loading: no RTTI fallback
for the main-player slot. Added verified wcm_player override. Fixed turning by
retaining controller heading across native quaternion resets. F9 now requests idle.
Approach clips now reconsider an unreachable short-range attack rather than loop
forever at capsule contact. Death explicitly requests configured clip 2200 once at
HP zero, including while paused, because scripted Event idle can block native death.

The staged Python importer completed all 32 steps from fresh inputs. Use
build_boss.py for isolated builds with diagnostics and package backups; the legacy
shell pipeline also passed. Natural hit reaction/poise, balance, sound/VFX and full
mission certification remain pending. OVERNIGHT_TAURUS.md remains absent.

Final death regression passed: F9 off + HP zero requested 2200 once, and the
runtime reported its 5.50-second duration (logs/taurus_final_runtime.log).
The old runtime-tool block is resolved via tools/bosslab_drive.py; the installed
adapter works. OVERNIGHT_RESULT.md now records IN_PROGRESS and remaining work.
