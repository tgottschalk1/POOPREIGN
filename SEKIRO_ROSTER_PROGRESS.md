# Sekiro roster progress (persistent; resume from here)

Last update: 2026-10-09. Owner request: finish Chained Ogre first, research Melty, implement the full 18-entry
Sekiro roster as native Boss Lab encounters, keep DS1 intact, standalone (no Sekiro needed at play time).

## Status at a glance

All 18 roster entries are **implemented and installed** (`IMPLEMENTED_PENDING_USER_TEST`): original model, textures,
skeleton, every clip, source-derived AI, source hitboxes/damage, HP/poise, stagger, death/respawn, criticals per
body type, original audio and original VFX where convertible. In-game gameplay testing is the user's next step.
Not certified in gameplay by me beyond the Ogre's earlier evidence and the user's own 11:33 session (Taro/Shichimen/
Rat/Monk/Bull spawned and attacked with source moves; that session predated the full regulation, so HP showed 39).

| # | Entry | Folder / model | Kind / size | Source (NPC / goal / group) | Notes |
|---|---|---|---|---|---|
| 1 | Gyoubu Masataka Oniwa | GyoubuOniwa / c5089 | boss / large | 50800000 / 508000 / 0 | horse+rider rig (284 bones) fitted to 255 via bone budget; stance-break criticals |
| 2 | Genichiro Ashina | GenichiroAshina / c7190 | boss / human | 71000000 / 710000 / 0 | c7100 collides with native NR -> c7190; bow/lightning acts from source goal; variation 87190 |
| 3 | Guardian Ape | GuardianApe / c5100 | boss / large | 51000000 / 510000 / 0 | phase 2 < 50% HP: collapse 12001 + headless revival a100_021000, headless goal 510010 group 100 |
| 4 | Headless Ape Duo | HeadlessApeDuo / c5100 | boss / large | 51000100 / 510010 / 100 | spawns companion Brown Ape (51000010 / 510001 / group 0) 6 m to the side |
| 5 | Corrupted Monk | CorruptedMonk / c5000 | boss / human | 50000000 / 500000 / 0 | complete group-0 table for the whole fight (group 100 duplicates it; a phase table starved request slots) |
| 6 | Owl (Father) | OwlFather / c5060 | boss / human | 50601010 / 506000 / 0 | Hirata Estate placement (father), textures c5069+c5061 |
| 7 | Demon of Hatred | DemonOfHatred / c7020 | boss / large | 70200000 / 702000 / 0 | original fire FX (commoneffects + m11 binder) |
| 8 | Isshin, the Sword Saint | IsshinSwordSaint / c5400 | boss / human | 54000000 / 540000 / 0 | phase 2 < 60%: spear/gun/lightning goal 540010 group 100; textures c5409+c5408 |
| 9 | Chained Ogre | ChainedOgre / c5020 | miniboss / large | 50200000 (Codex pipeline) | complete; backstab disabled, stance-break criticals only (see Ogre section) |
| 10 | Blazing Bull | BlazingBull / c1370 | miniboss / large | 13700000 / 137000 / 0 | synthetic TwistRoot node added for its skeleton |
| 11 | Shichimen Warrior | ShichimenWarrior / c1080 | miniboss / human | 10800000 / 108000 / 0 | spectral projectiles via source bullets on native magic visual donor |
| 12 | Long-arm Centipede Giraffe | LongArmCentipedeGiraffe / c1040 | miniboss / human | 10401000 / 104000 / 0 | Sunken Valley placement (Sen'un is the Senpou c1040) |
| 13 | Mist Noble | MistNoble / c1300 | miniboss / human | 13001000 / 130000 / 0 | one source bullet row absent in source params (skipped) |
| 14 | Ashina Sword Soldier | AshinaSwordSoldier / c1010 | enemy / human | 10100000 / 101000 / 0 | "Ochimusha_katate" goal |
| 15 | Ashina Gunner | AshinaGunner / c1010 | enemy / human | 10100300 / 101030 / 300 | "Ochimusha_hinawaju"; matchlock bullets from muzzle dummy 30 |
| 16 | Taro Troop (Bell) | TaroTroopBell / c1180 | enemy / human | 11801100 / 118020 / 0 | "Genan_Kane" (kane = bell), display mask 2 |
| 17 | Taro Troop (Mallet) | TaroTroopHammer / c1180 | enemy / human | 11800000 / 118000 / 0 | "Genan" default |
| 18 | Senpou Temple Rat | SenpouRatAssassin / c1360 | enemy / human | 13600000 / 136000 / 0 | small agile assassin |

### Build results (latest install)

| Model | Variants (HP, actions, phases) | Physics | VFX effects (skipped) | Audio |
|---|---|---|---|---|
| c1010->c1010 | ashina_sword_soldier (195 HP, 14 act, 1 ph), ashina_gunner (112 HP, 7 act, 1 ph) | source | 15 (1) | 3051 source-timed sound events / 381 clips / 106 rendered samples |
| c1180->c1180 | taro_hammer (765 HP, 22 act, 1 ph), taro_bell (831 HP, 11 act, 1 ph) | native-preview | 15 (1) | 3809 source-timed sound events / 350 clips / 89 rendered samples |
| c1360->c1360 | senpou_rat (396 HP, 30 act, 1 ph) | native-preview | 8 (2) | 1399 source-timed sound events / 175 clips / 79 rendered samples |
| c1300->c1300 | mist_noble (397 HP, 10 act, 1 ph) | source | 11 (0) | 1016 source-timed sound events / 134 clips / 51 rendered samples |
| c1040->c1040 | long_arm_centipede_giraffe (1274 HP, 7 act, 1 ph) | source | 16 (0) | 1035 source-timed sound events / 119 clips / 74 rendered samples |
| c1080->c1080 | shichimen_warrior (1596 HP, 21 act, 1 ph) | source | 19 (1) | 974 source-timed sound events / 106 clips / 54 rendered samples |
| c1370->c1370 | blazing_bull (2232 HP, 18 act, 1 ph) | source | 12 (0) | 220 source-timed sound events / 53 clips / 25 rendered samples |
| c7100->c7190 | genichiro (2397 HP, 24 act, 1 ph) | source | 25 (3) | 2063 source-timed sound events / 155 clips / 102 rendered samples |
| c5000->c5000 | corrupted_monk (3832 HP, 40 act, 1 ph) | source | 35 (1) | 3387 source-timed sound events / 222 clips / 79 rendered samples |
| c5060->c5060 | owl_father (3828 HP, 35 act, 1 ph) | source | 30 (1) | 1194 source-timed sound events / 148 clips / 68 rendered samples |
| c5400->c5400 | isshin_sword_saint (3360 HP, 20 act, 2 ph) | source | 49 (22) | 3046 source-timed sound events / 287 clips / 118 rendered samples |
| c5080->c5089 | gyoubu (3828 HP, 43 act, 1 ph) | native-preview | 11 (2) | 2713 source-timed sound events / 107 clips / 73 rendered samples |
| c5100->c5100 | guardian_ape (5280 HP, 33 act, 2 ph), headless_ape (3360 HP, 14 act, 1 ph), brown_ape (2400 HP, 7 act, 1 ph) | source | 22 (1) | 1206 source-timed sound events / 146 clips / 100 rendered samples |
| c7020->c7020 | demon_of_hatred (4792 HP, 29 act, 1 ph) | source | 16 (5) | 1714 source-timed sound events / 102 clips / 65 rendered samples |

Per-model build reports: `extracted/sekiro/build/<dst>-<time>/build_report.json` (VFX counts, physics source,
dropped actions). Batch log: `logs/sekiro_roster_build.json`.

## How to rebuild / resume

```
tools/.venv/Scripts/python.exe tools/convert/build_sekiro_roster.py            # all models: build+install+audio+regulation
tools/.venv/Scripts/python.exe tools/convert/build_sekiro_roster.py c5100      # one model
tools/.venv/Scripts/python.exe tools/convert/build_sekiro_roster.py --stage-only c5400   # while the game runs
tools/.venv/Scripts/python.exe tools/convert/build_sekiro_regulation.py --install         # params only
tools/.venv/Scripts/python.exe tools/convert/ogre_stance_critical.py --install            # Ogre TAE protocol (once)
tools/.venv/Scripts/python.exe tools/validate_roster.py --assets
tools\build.bat   (DLL)   then   tools\launch_bosslab.bat
```
Installs refuse while nightreign.exe runs. Everything reads the user's Sekiro install (`SEKIRO` Steam folder) at
build time only; the installed mod never needs Sekiro.

## Pipeline (new this session)

- `data/sekiro_roster.json`: models, destination ids, variants (NPC, think, battle goal, anim group), overrides
  (`loco`), `phases`, `companions`, `textures`, `bone_budget`, `variation`.
- `tools/convert/sekiro_extract.py`: cached source extraction + clip export + native clip encode; `apply_bone_budget`.
- `tools/convert/sekiro_ai.py`: controller table from the original battle Lua (Act chains, approach distances,
  Activate weights capped at 1000); locomotion resolution with group fallback (attacks never cross groups).
- `tools/convert/sekiro_params.py`: NPC/think (6<model><variant> ids), behavior, attack (600000000+source), bullet
  rows (native always-loaded visual donors by element), critical receivers by size.
- `tools/convert/sekiro_vfx.py`: original FXR (commoneffects + map binders) -> native, packed per character.
- `tools/convert/build_sekiro_enemy.py` / `build_sekiro_roster.py` / `build_sekiro_regulation.py`.
- `tools/audio/build_sekiro_audio.py --chr cXXXX`: FMOD renders for any character.
- NrTool: `sekiro-msb-enemies`, `flver-skinned`, multi-binder textures, DetailBlend texture slots, synthetic
  skeleton nodes, bone-budget folding, SDT bullet events, open-ended native-state events, size-agnostic protocol
  readback, `amend_existing` param rows, ordered request priority.
- DLL: `phases` (AiPhase, transition clips, per-phase tables), `companions` (multi-actor encounters).

## Criticals (user rules)

- Human-sized: native humanoid backstab (11000000+chr*100, receiver = source rear deathblow 12000/12001) and riposte
  (13000000+chr*100, receiver = source front deathblow 12100/12110/12120), parry stun = source posture break 8300;
  parryable attacks follow source `isDisableParry`.
- Large/giant (Ogre, Gyoubu, apes, Demon, Bull): no backstab rows. Troll-derived throwType 25/24 rows
  (14000000/17000000+chr*100). Native 8700 stance-break state aliased to the source posture-break clip with the
  Troll's protocol events retimed to it (SpEffect 36 window). Controller HP-damage posture break plays the same clip,
  so criticals open only during a genuine break, never on ordinary flinches.

## Chained Ogre (finished)

Codex's verified work kept (see docs/SEKIRO_IMPORT_PIPELINE.md). This session: humanoid backstab row 11502000
disabled via `amend_existing` (DefChrId 5029, Dist 0); stance-break rows 14502000/17502000 -> receiver family
11050/11051 (the gameplay-verified Ogre deathblow receivers); Troll 8700 protocol events injected into 100008300
(time scale 0.559). Spawn distance restored to 6 m. Untested in game: stance-break critical end to end.

## Known limitations / remaining work

- Forced request slots: humanoid graph 56, Troll graph ~81. Isshin's phase-2 table keeps locomotion and the
  highest-weight source acts; lower-weight acts are dropped (listed in `ai_phase2.json` `dropped_unrequestable`).
- Paired grabs other than the Ogre's (e.g. ape grabs) play their animation without damage (`skipped_judges`).
- Source AI conditions (guard/deflect, HP/flag branches, interrupts) are approximated by static weights.
- VFX: effects with model/anibnd resources or unclassified actions are skipped; effect sounds not routed.
  Floor-determined (event 112) and blade trails not converted.
- Physics: source capsules when the ragdoll export succeeds, otherwise native preview shapes (see report).
- Audio: shared-bank and dynamic voice events unresolved (count in each `audio.json`).
- Multiplayer: Boss Lab spawns are local/offline by project rule; no online verification.
- HP: source HP x1.5 for bosses, x1 otherwise; Nightreign applies its own scaling at runtime. Tune after testing.

## Next steps

1. User gameplay pass (Boss Lab -> Sekiro tab). Watch `logs/bosslab.log` for `ai:`/`combat:` lines.
2. Tune per-enemy HP/poise/weights in `data/sekiro_roster.json` (`hp_scale`, `poise`) and rebuild that model.
3. If more slots are needed for phase bosses, extend NrGraph with cloned Event CMSG states.

## 2026-10-09 afternoon: fixes from user test notes (installed, untested in game)

Done (rebuilt + installed all 19 models, regulation 1113 rows, validator + DLL registry test pass):
- Stagger freeze: posture clip was listed as an engine-owned critical reaction; now only receivers are.
- Turning: source turn clips with rotation synced to the clip (>30 deg), no idle sliding; turn speed from source NPC.
- Criticals: all native receiver variants mapped (11070/11071 backstab, 11060-11062 riposte, 8700 stance);
  no backstab for bosses or the Rat; bosses skip weak flinches, higher poise/stagger threshold.
- Props: draw-state masks applied at spawn (soldier Kodachi, Owl sword); mask TAE events 233/711/713 converted;
  Taro bell = group 200, Headless Ape = group 100 (fixes floating bell/head/sword); FLVER hierarchy rebuilt from skeleton.
- Projectiles: static/no-visual bullets invisible (floating knives); bullet visuals from original Sekiro effects;
  ranged attacks track until release (gunner aim). Homing needs an AI target (native AI is off) - not solved.
- Textures: base albedo = slot 7 / normal slot 0 (no generic FC_/tiling maps); Gyoubu horse textures from c5089.
- Successor phase actors (DLL `successor`/`intro`): Guardian Ape -> headless (c5101, death 13700 = head cut),
  Genichiro -> Way of Tomoe (c7110), Isshin P1 -> P2 spear (c5401) -> P3 lightning (c5402), Monk -> P2 (c5001).
  Demon of Hatred: in-model phases at 66%/33% with fire-weighted attacks and roars.
- Gyoubu: mounted mode (gallop 3035, steer, pass-through charges, no turn-in-place), death 12090.
- Bull: resident fire (613700 @ dummies 30/31). Rat/Taro: source capsules (box/convex fitted).
- Taro audio: state-gated sounds per variant (`audio_states`). Mist Noble: enfeeble SpEffect 6013000 on hit
  (stamina drain, -40% attack; no crutch animation - no verified native player anim).

Remaining:
- Paired grabs for Taro, Rat, Mist Noble, Genichiro, Tomoe, Owl, Gyoubu, apes (Ogre-only pipeline today).
  Neither c4350 nor Troll graph has native Throw 4100 owner states; next: scan native graphs (a draft scanner was removed
  compiled) scans native graphs for one with throws + humanoid receivers. Then generalize sekiro_grab_export /
  NrReceiverGraph / NrReceiverTae (hardcoded families 70980/70990).
- Homing projectiles (Shichimen skulls) need an AI target; skull FX may be model-based (skipped).
- Phase models share source bullet rows: later phases keep phase-1 bullet visual ids (regulation warning).


## 2026-10-09 evening: paired grabs for the roster (installed, untested in game)

- Behavior donors switched to native graphs with grab-owner states + all critical receivers (NrTool `graph-caps`
  scan): humans c4351 (Godrick Knight graph, Lordsworn animations/TAE), large c4602 (Snowfield Troll graph, Troll
  TAE). Forced request slots roughly doubled (humanoid 56 -> 115).
- `tools/convert/build_sekiro_grabs_roster.py --install`: one shared player package rebuilt from native originals:
  Chained Ogre families 70980/70990 (unchanged exports) + new families 71000.. for Taro (bell smash), Mist Noble,
  Senpou Rat, Owl (2), Gyoubu, apes (2), Genichiro (2), Way of Tomoe; original Sekiro player receiver clips
  (c0000_<chr>.anibnd a2xx_<D>/<D+1>) retargeted exactly like the Ogre's. Writes data/sekiro_grabs.json.
- NrReceiverGraph / NrReceiverTae take a families file (default = Ogre pair); spline_track_subset handles
  block-relative float offsets (multi-block clips).
- Enemy builder: native throw states 4100-4103/4110-4113 -> original owner clips (state ids kept, TAE aliases),
  original type-304 throw damage events, catch/damage AtkParams (throwFlag 1/2), ThrowParam
  34000000 + model*100 + family offset; controller yields during grabs (critical_reactions).
- Rebuild order: build_sekiro_grabs_roster.py --install, then build_sekiro_roster.py.


## 2026-10-09 final pass (from user test notes)

- Full movesets: every source Act with converted clips is included (weights computed into registers used to parse
  as 0 and were dropped); deflect-response Kengeki acts included at lower weight. Isshin 20 -> 41 actions.
- Lunges/jumps: reach = root-motion travel until the first hit + weapon reach (min = 35% for long lunges); every
  attack tracks the target until its first hit (`track_until`).
- Aggression: attacks end at the source "AI Attack Anim Cancel" time (`cancel_at`, TAE jump table 86/23) and chain
  straight into the next action; recover 0-0.25 s; reposition odds 8%; recently used actions down-weighted.
- Poise: native superArmorDurability humans 60/120/250 (enemy/miniboss/boss), large >= 400; controller posture
  break needs 25/35/50% HP (human enemy/miniboss/boss) or 30% (large).
- Demon of Hatred: phase 1 no fire acts, phase 2 (66%, roar 21001) fire x2, phase 3 (33%, 20001) fire x6.
- Taro bell: own model c1189 (group 200 everywhere); clip lookup prefers the variant group for every fallback.
- Phase hand-offs (Isshin 1->2->3, Genichiro->Tomoe, Monk 1->2): `successor.skip_death`; no kneel between phases,
  short intros (Isshin 100021000 / 100020200). Final deaths unchanged.
- Genichiro/Owl BLOCKED fix: native grab states listed in animations.json.


## 2026-10-09 closing pass (last Sekiro round; installed, pending user check)

- Black particles: Nightreign resolves effect textures only by 5-digit id (every native sfx texture id <= 89877;
  `NrTool sfx-texture-ids` scans all 146 native binders). Imports used 6-digit ids (850000.. Ogre, 870000.. roster).
  Now roster 90000 + 400*ordinal (+index), Ogre 98000.. (`sekiro_vfx.texture_id`, build_sekiro_vfx.py).
  `sekiro_fx_retexture.py --install` renumbered the installed binders in place (NrTool `fx-retexture`: TPF/reslist
  names + int32 field and float32 property references; every effect verified against the game-aware FXR library by
  sekiro_fx_retexture_check.mjs). Backups: backups/sekiro_fx_retexture/.
- Projectile targeting (Shichimen skulls, Rat darts, arrows, gunner): imported bullets get
  `autoSearchNPCThinkID` = 69990100 (wide-sight copy of native bullet search row 1000100), so source homing works
  without a native AI target; single straight shots get homing 360 deg/s released at 2 m (emulates source launch aim).
- Phase intros: Isshin P2 = 20000 (rise from the deathblow kneel; 100021000 was the 3.3 s kneel loop that read as a
  death), Monk P2 = 20015 (revival from lying; 100013700 was a collapse). skip_death successors replace at once (delay 0).
  Pose check: extracted/sekiro/diag/head_height.py <chr> <clips>.
- Headless Guardian Ape: `mask_npc` 51000100 (the duo's headless row = Guardian Ape masks after 13700's mask events).
- Duo: one shared health bar for main actor + companions (empties only when all are dead); kill/heal hit companions.
  Rigs without back/strafe clips (apes, Gyoubu) no longer "back off" by walking forward.
- Variety (Sekiro only, DLL): source weights compressed (sqrt; conditional maxima were 5000 vs 100), last 6 actions
  penalised, imported long combo strings cut at random after the second clip, openers needing more room de-weighted.
- Ignored by request: Mist Noble enfeeble crutch walk.

## 2026-12-14 (Codex): owner status/projectile/visual repairs — staged, NOT installed

Task scope: effects/params/materials only; the coordinating worker owns AI, misses, grabs and phases. No game or
reference lab launched. No `mod/`, live regulation or Boss Lab DLL written. Roster specs were patched directly,
preserving the other worker's current aim fields; no duplicate `amend_existing` rows were added.

- Terror bullets (ape shriek, Shichimen) and Mist Noble's slurp use native SpEffect **66040060**, the exact
  `curseAttackPower=60` clone of native 23003 used by the MHW Vaal/Deviljho fix. Shichimen's damaging staff attacks
  also apply it. Buildup is attached once per hit, not to both a projectile and its attack. Original ape dung retains
  poison 80; the alternate Brown Ape dung throw receives the owner's requested poison 80 too.
- Root cause for skulls/dung/fire/lightning: all model-resource FXRs were skipped. `sekiro_vfx.py` now rebuilds static
  source effect FLVERs on the native effect-model template and packs every referenced texture/model. The gunner's
  600021 and some lightning effects needed the same verified one-pass native canonicalization already used by DS3.
  Bullet flight/hit/flick channels are resolved independently on an invisible emitter: no knife or lingering donor
  impact mesh remains. Both ape bodies carry identical source effect maps so standalone headless spawns work.
- Further measured collisions: installed HD2 c6800 owns f860000000 (the old Sekiro range), and c5370 owns
  s90000..s90051. New Sekiro effects use **865000000 + ordinal*20000**, textures/models **90100 + ordinal*400 + index**
  (index <300). Full installed/native binder collision checks passed for the staged packages; all ids stay five digits
  where the renderer requires them. Only each character's old/new imported FFX events are replaced.
- Resident-effect prefix filtering omitted effects ending in 10..99: restored Shichimen **610850@220**, ape
  **651050@31**, Demon **670260@-1**. Preserve the source dummy, including root -1; resident FXRs now terminate and
  fade when their event ends. Demon's 25 source fire-damage attack rows already carried the correct `atkFire` values.
- White Demon arm: source c7020_arm_a RGB is constant grey; c7020_arm_test.mtd supplies its ghost colors/emission.
  Added a native Glow material with BC7 textures baked from the source tint, emissive color and original alpha mask.
  This is a static material adaptation; procedural scrolling/layered ghost shading is still approximate.
- Shichimen audio includes its actual s000610801/811/814/820/842 FMOD events. Loop renders are bounded and playback
  has source-event/clip cutoffs; no engine sound ids are copied between games. 1,037 cues / 70 rendered samples staged.
  Moving projectile spatial audio, impact-triggered sounds and shared-bank cues remain outside this data-only route.

Staged package: `extracted/sekiro/owner_effects/stage-20261214-184444/manifest.json` (8 models, 90 files, 229 converted
effects, zero skipped). It patches existing native anibnds/chrbnd in isolation, preserving attacks, reactions, physics
and the other worker's JSON. Regeneration: `sekiro_owner_effects.py` (default stage); `--resume <manifest>` refreshes
specs from the current files; `--materials <manifest>` adds the arm bake; `--audio <manifest>` refreshes source audio.
Build the updated NrTool before future conversions. The staged package can be installed without rebuilding models.

Offline verification: `verify_sekiro_owner_effects.py <manifest>` passed 1,255 checks (file hashes, five-digit resource
ids, native FXR readbacks, source geometry, status/no-double-buildup, source fire damage, phase maps, sounds/cutoffs,
and removal of every foreign engine sound id from the 229 converted effects).
Full combined regulation staged as `extracted/sekiro/build/regulation-20261214-185058/`: 26,867 rows verified
field-by-field, 252 params re-read, existing-row/untouched-entry preservation passed. No gameplay claim.

Coordinator install, game closed (no DLL change from this effects task):
```
tools/.venv/Scripts/python.exe tools/convert/sekiro_owner_effects.py --install extracted/sekiro/owner_effects/stage-20261214-184444/manifest.json
bash tools/ror2/reinstall_regulation.sh
```
The second command rebuilds the combined regulation from the latest concurrent specs and reinstalls the current
native plan without rerolling it. The asset installer refuses changed inputs since staging; restage if another worker
has rebuilt those chr/sfx/audio files. **OPEN:** Bull's horn material is not repaired; its source blend shader still
uses a generic native material. Exact visual parity, attachment/scale and source audio behavior await owner testing.

## 2026-12-14 (Codex): Bull horn/straw cutout repair, staged only

The apparent horns/crosspiece include straw cards using `c1370_torch.mtd` and `c1370_torch_nofire.mtd`
(materials 3/4). Both source MTDs specify `g_AlphaRef=[128,0]`; 28.2% of `c1370_torch_a` texels are below that
threshold. Conversion made both materials opaque `C[AMSN]`, exposing dark card backgrounds. The adjacent
`c1370_Blend_AN` mesh is the nose area, not the broad straw crosspiece; no speculative blend bake applied there.

New offline helper `tools/convert/BullMaterial/` exports source material defaults and stages **only** the two
shader names as native cutout `C[AMSN]_e`. Current native FLVER otherwise round-trips byte-identically after
restoring those names; all other binder entries verified byte-identical. Textures, geometry, bones, dummies,
physics and concurrent workers' changes are preserved. Source threshold 128 versus native 50 remains an edge
coverage approximation; original scrolling fire/ember shading is not reproduced by this material-only change.

Staged: `extracted/sekiro/bull_material_stage/manifest.json`. No live files written, no game/reference lab launched.
To restage after any other worker rebuilds Bull (always do this AFTER those rebuilds):
```
dotnet run --project tools/convert/BullMaterial -c Release -- extracted/sekiro/c1370/model/c1370.chrbnd.dcx extracted/sekiro/materials/allmaterialbnd.mtdbnd.dcx extracted/sekiro/bull_material_stage mod/chr/c1370.chrbnd.dcx
```
Coordinator install, game closed:
```
tools/.venv/Scripts/python.exe tools/convert/sekiro_owner_effects.py --install extracted/sekiro/bull_material_stage/manifest.json
```
The existing installer verifies staged/current input hashes before copying. No DLL or regulation row changes from
this repair; retain the coordinating install's native-content refresh. Visual result awaits owner testing.
