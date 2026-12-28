# TUNG import progress (Tung Tung Tung Sahur)

Started 2026-10-31 (owner's request). Read this first when resuming.

## Global super-rare placement — 2026-11-08

Latest owner direction: super-rare TUNG can appear at any location. This replaces
the older favorite/common weighting. `data/poopreign/rare_enemies.json` now defines
a tunable 1-in-10,000 roll per compatible ordinary enemy slot across POIs, camps,
fields and Night waves. No ordinary theme family owns TUNG and no boss slot is
replaced. The normal compiler draw excludes primary/alias TUNG identities;
the independent rare roll bypasses game/area/rating restrictions while preserving
physical and script/successor contracts. Explicit authored counts are preserved.

Code: `tools/poopreign/rare_enemies.py` and native compiler `select_at`.
Nine focused rare-roll checks and existing universal/native checks pass.
This is source/configuration for a fresh native package generation, not an
installed reroll of the current maps. The previous one-base-HP stat fix remains.

## Owner one-hit correction — 2026-11-08

Owner reported excessive health and requested one-hit TUNG. The old pipeline
explicitly used 9,999 HP, then the retained 7740 template bonus raised neutral
effective HP to about 15,798. The central normalizer processed
`encounter.tung_guest` first, so overrides keyed only to the primary identity
would previously be skipped for this shared NPC.

Pipeline/definition now specify 1 HP. Central scaling applies the primary
character override to every alias sharing NPC 66600000 and uses neutral enemy
role 7700. Installed combined params contain hp=1; the existing first damaging
hit, including lethal-hit, replacement remains intact. Native context effects
still belong to the engine; no per-frame HP writes were introduced.

The same installation removes unintended template HP/attack bonuses from other
affected imports while preserving ER source conversion and HD2 balance.
All 6,191 installed encounter choices were retained. Receipt:
`extracted/poopreign/native_package/balance-20261108-173647/balance_receipt.json`.
Launch preflight passed immediately after this installation; subsequent concurrent
MHW builds invalidated their own source hashes again and need their final package
refresh. Owner tests gameplay. No agent game launch or DLL build.

## Goal (owner's words, condensed)

Tung Tung Tung Sahur from TUNG (Steam app 4341400) in Boss Lab, acting as in TUNG: he chases you; when he reaches
you there is a jumpscare and you die instantly, then TUNG's own death screen plays with its music. He makes TUNG's
Tung sounds. If you land a hit on him before he gets you, he is replaced by a random boss from the registry.

## Source game facts

- Install: `C:\Program Files (x86)\Steam\steamapps\common\TUNG` (read only). UE 5.8 (`++UE5+Release-5.8-CL-58210709`),
  IoStore `TUNG-Windows.utoc/.ucas` + `global`, **not encrypted** (container flags 0x9), Oodle compressed.
- `tools/tung/TungExtract` (C#, CUE4Parse 1.2.2.202610, `EGame.GAME_UE5_8`) mounts the paks; Oodle comes from
  Nightreign's own `oo2core_9_win64.dll`. `raw <outdir> <regex>...` saves package bytes (`extracted/tung/raw`).
- **Packages are unversioned** (PKG_UnversionedProperties): CUE4Parse needs a `.usmap` to read any property
  (MappingException without one). Blocking: mesh, skeleton, animations, textures' metadata, AI values, widget layout.
- Without mappings (`tools/tung/zen_names.py`, zen summary has 9 offsets in 5.5+, name batch at 0x3C):
  name maps and imported package names are readable.
- **Audio works without mappings**: USoundWave = BINKA. The `ABEU` header (0x1C bytes) is inline in the .uasset, the
  data (with `SEEK` chunks) is the .ubulk. header + ubulk saved as `.ueba` decodes with `tools/vgmstream` (r2117).
  Verified: `heaven_tung` 18.2 s stereo 44.1 kHz. `tungjump.ubulk` is byte-identical to `TUNG.ubulk`.

## What the blueprints reference (name maps)

- `SYSTEM/TUNG/BP_TUNG` (Character): AIPerception + AISenseConfig_Sight -> OnTargetPerceptionUpdated sets blackboard
  `Target` (GetActorOfClass BP_Player); `Stop Chasing` timer; `canRoam?`; `MaxWalkSpeed` changes; `TungTimeline`
  (CurveFloat `TungTrack`); `jumpscaros` overlap component -> `jumpscare`: DisableInput, view to the `cam` Camera on
  Tung, `Standing_Melee_Attack_Horizontal`, sound `/Game/SYSTEM/Sounds/TUNG`, `AC_ScreenFade`. Nail bat static mesh
  (`Fab/Nail_Bat_--__Nailed_Nightmare__`) on `RightHand`. Anim BP `ABP_TRIPLET`, controller `AIC_TUNG`.
- `AIC_TUNG`: BeginPlay -> RunBehaviorTree `BT_RandomRoam` (Selector: Blackboard decorator Target -> MoveTo Target;
  else Sequence BTT_RandomRoam (GetRandomReachablePointInRadius + MoveTo) -> Wait).
- `SYSTEM/Widgets/WB_DEAD` (death screen): Image_43 = texture `/Game/SYSTEM/Icons/9c5-933940732`, TextBlocks
  "Don't Worry" / "You're with" / "TUNG" / "Now...", `FadeIn` animation (colour + float tracks), sound
  `/Game/SYSTEM/Sounds/heaven_tung`, achievement ACH_GOD, `canSkip?`, then opens `/Game/ParallaxCamera/Maps/L_Demo`.
- Model: `SYSTEM/TUNG/tuffy` (+ `tuffy_Skeleton`, `tuffy_Anim`), `RUN/Fast_Run_Anim`, `TungBlendSpace`,
  `Dancing_Twerk_Anim`; Fab materials `Tung_Tung_Tung_Sahur_for_Horror_Free_download/.../SahurOpt`.
- Tung sounds: `TUNG`, `TUN3`, `OneTung` / `MS_OneTung`, `tung_dva`, `RunningTUNGFast`, `intenseTUNG`,
  `seetungfirsttime`, `TungScreamsForHelp`, `heaven_tung`, `tungjump`.

## Mappings and extraction (done 2026-10-31)

- `tools/tung/tung_lab.py mappings`: lab copy + Dumper-7 (owner approved). TUNG calls the Steam API unchecked, so the real
  steam_api64 stays with `steam_appid.txt` (TUNG has no Steam Cloud files); saves restored after each run. Dumper-7 needed
  PR #571 (UE 5.8 FFieldClass: +0 is a descriptor pointer, not an FName), applied by hand. Output
  `extracted/tung/TUNG.usmap` (449 KB).
- ACL animations need `CUE4Parse-Natives.dll` (owner approved the CMake build from the CUE4Parse repo, copied next to
  `tools/tung/TungExtract/bin/out`).
- TungExtract: `json` (exports incl. Kismet), `mesh`, `anim`, `tex` -> `extracted/tung/json`, `extracted/tung/export`.
  `tools/tung/kismet_print.py` prints bytecode as pseudocode.

## TUNG behaviour (exact, from the blueprints)

- BP_TUNG: capsule half height 100 (radius 34 default), mesh `T-Pose__1_` (Mixamo, 57 bones) scale 100 yaw -90 z -100,
  material Horror `SahurOpt` (albedo `..._texture_0`, occlusion 1, normal 2). Nail bat on `RightHand` (rel 0.253/-0.124/0.003,
  yaw -180, scale 0.015). MaxWalkSpeed 333 roaming, 500 chasing; RotationRate default; no jump.
- Perception (AISenseConfig_Sight engine defaults: 30 m sight, 35 m lose sight, 90 deg half angle). Sensed -> clear the
  stop timer, Target = player, canRoam false, speed 500, TungTimeline.Play (TUNG loop volume 0 -> 1 over 0.5 s, linear).
  Lost -> 2.5 s timer -> Stop Chasing: Target none, canRoam true, speed 333, timeline reverse.
- BT: Selector[Target set (abort both) -> MoveTo Target (5 cm)], [BTT_RandomRoam: random reachable point within 25 m,
  MoveTo 5 cm -> Wait 3 +- 2 s]. Locomotion BlendSpace1D Speed: Idle 0, Walking 150, Fast_Run 500.
- Sound `TUNG`: looping 3.44 s, AudioComponent volume 0 (timeline-driven), attenuation sphere 1 m + 10 m linear falloff.
- jumpscaros capsule r 50 hh 125 overlapping Pawn == BP_Player -> PlayAnimation(attack), DisableInput, player.jumpscare(),
  Tung destroyed.
- BP_Player.jumpscare: Deaths++, show tuffy/Bat/Plane (children of FirstPersonCamera: tuffy at (150,10,-120) yaw 90 scale
  125 playing `tuffy_Anim`; Plane child of tuffy, HalloweenGround), body-drop 2D, DisableMovement, face Tung, teleport to
  (0,0,5000), flashlight cone 70, camera pitch 0, look locked, FOV 125, `tungjump` 2D (volume 3, start 1.0 s), arm -75;
  Delay 1.2 -> football-tackle-impact, ragdoll, impact-mud-splatter, punch-face-hard; Delay 0.05 -> WB_DEAD, pause.
- WB_DEAD: Delay 2 -> heaven_tung -> Delay 2 -> FadeIn (10 s: image colour + 4 text opacities) -> Delay 17.5 -> menu.
  Image `9c5-933940732` stretched full screen (scale 1.01, starts black). Texts 88 pt Roboto Regular: "Don't Worry"
  (#E4FFE2, (76,96) top-left), "You're with" / "TUNG" (#FFEAB7) / "Now..." centred 500x125 boxes anchored top-right
  at x -609.9, y 120 / 248 / 368.

## Plan

1. `tools/tung/tung_extract.py`: export -> NR intermediate (skeleton/model/textures/clips) like vh_extract.
2. `tools/tung/build_tung.py`: NrTool chain (as build_valheim_enemy) + install; registry `tung.tung_tung_tung_sahur`.
3. Audio WAVs, pre-rendered jumpscare frames (offline rasteriser, exact camera rig), death screen assets.
4. DLL controller type "tung": perception / roam / chase / sound / jumpscare overlay / kill / death screen / first hit ->
   random spawnable boss.

## Status 2026-10-31 (evening)

Installed, offline-checked, **not yet tested in game**:
- c6600 built and installed (`tools/tung/build_tung.py --install`): Idle, Loco Roam (333 cm/s blend), Loco Chase
  (500), Death (procedural fall), Jumpscare (tuffy_Anim, Master scale 1.25). Registry `tung.tung_tung_tung_sahur`
  (`bosses/TUNG/TungTungTungSahur`), catalog entry, `validate_roster.py --assets` clean, registry test loads.
- `mod/tung/`: sounds (chase loop, tungjump from 1.0 s, body drop, tackle, mud, punch, heaven_tung) and the WB_DEAD
  pack (image, 4 Roboto labels, FadeIn curves) from `tools/tung/tung_assets.py`.
- DLL: `src/lab/tung_ai.*` + `tung_config.cpp`, controller type "tung"; `tung_screen` draws WB_DEAD over the HUD.
  The jumpscare is staged in-engine (one warp of Tung 1.5 m ahead of the camera, facing it, Jumpscare clip); the
  player is killed with SetHp 0 at 1.2 s. Sight has no visibility trace (range + angle only). Trigger 0.9 m (see
  tung_rules.json comment). Hit -> random registry boss (kind boss, playable, not Tung) where Tung stood.
- Regulation: rebuilt through the POOPREIGN reinstall (seed 201030, nights wither / mithrix). **The encounter shuffle
  changed** (8968 / 8970 slots): the registry changed since the Oct 30 install, so the same seed no longer gives the
  same picks. The pre-Tung plan is kept in `extracted/poopreign/native_package/plan_201030_before_tung.json`.

Next: one agent spawn test (`WAIT=12 SHOTS=2 bash tools/lab_test.sh tung.tung_tung_tung_sahur`): roam, chase sound,
jumpscare framing (Master scale honoured?), player death, WB_DEAD timing; a hit -> swap. Then the owner's play test.
