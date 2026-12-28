# Granny import (DVloper, Steam) - progress

Owner request 2026-10-30: Granny with the base game's exact AI, as an **environmental hazard** rather than a regular
enemy: attacking her stuns her (like the shotgun in Granny), her hit is an instant jumpscare + death, her background /
hunt music plays while she is in the area, and she speaks her lines ("you wanna play hide and seek" ...) now and then.
Source: the owner's Steam copy (`C:\Program Files (x86)\Steam\steamapps\common\Granny`), read only. Extracted data goes to
the ignored `extracted/granny/`.

## Recon (2026-10-30)

| Item | Finding |
|---|---|
| Engine | Unity **6000.0.58f2**, **IL2CPP** (`GameAssembly.dll`, `global-metadata.dat` v31); scripts in Assembly-CSharp (621 classes), Unity Visual Scripting also present |
| Content | 853 textures, 385 meshes, 226 AnimationClips (legacy `Animation` components), 310 AudioClips, 3 game scenes (level1-3) with an `EnemyAIGranny` each |
| Granny AI scripts | `EnemyAIGranny` (state flags + waypoints nav1-16, NavMeshAgent; serialized: attackDistance 3.5, speed 10, offScreenDot 0.2, blindTimer 30, bastu timers), `EnemyEye` (seeRange 200, layer-masked sight rays to the player's centre / left / right), `GrannyHear` (noise triggers, cooldownDuration 3, player sound clip), `GrannyCloseSensor`, `GrannyFreeze` (FreezeSound), `GrannySounds` (voice clips), `GrannyFootstep`, `LastPlayerSighting` + `FadeHuntMusic` (hunt music fade) |
| Runtime values | walk / chase speeds and animation speeds are 0 in the scenes (level3: walkSpeed 2.3, walkAnimSpeed 0.9): set in code at start (difficulty) -> need the method bodies |
| Voice lines | `GrannySounds`: clips `1`-`7` (8 slots, one repeated) |
| Footsteps | `GrannyFootstep`: `W1_3`-`W5_3` + floor creaks |
| Music / stingers | `GrannyHuntMusic1` (hunt), `IG_Musik3` / `BackgroundNoice1-2` (ambient candidates), `GrannyJumpscare`, `GrannyHitJumpscare`, `GrannyJumpscare3`, `hitCamera`, `FreezeSound` |

Tools: type layouts from IL2CPP via the venv's `TypeTreeGeneratorAPI` (`load_il2cpp`), values via UnityPy
`read_typetree`. Outputs: `extracted/granny/recon/` (scripts.txt, assets.json, granny_values.json).

## Blocked

The behaviour (state machine, timings, chase / search rules, difficulty speeds) is compiled native code. Reading it
needs an IL2CPP method map (Cpp2IL or Il2CppDumper-equivalent) + disassembly; running a downloaded Cpp2IL executable
was refused by the session's permission check (2026-10-30). Owner decision pending.

## 2026-10-31: owner's new spec + code readable

Owner request (replaces the hazard design): Granny as a **killable boss** with Granny's own AI (follows and attacks
you), her voice lines and Granny's music in the background, **46,134 HP** (one Consort Radahn phase in this project),
attacks do a LOT of damage but are not instant kills; when her hit kills you -> Granny's own jumpscare with the camera
shifted to the POV angle (TUNG's camera override, `arena2d::SetCameraOverride`).

Cpp2IL (owner approved 2026-10-31) built from source in `C:\GameMashups\GrannyRefLab\src\Cpp2IL` (net10.0) ->
`C:\GameMashups\GrannyRefLab\out\{diffable-cs,isil}` from the Steam files (read only). `tools/granny/isil_compact.py`
-> `extracted/granny/code/<Class>/<method>.txt` (ISIL without disassembly / Nops).

Findings (EnemyAIGranny):
- `Start`: chase speed by PlayerPrefs `DiffData`: 1 Easy 2.5 m/s (anim 1.25, howLongFollow 6 s), 0/4 Normal 3.8
  (1.9, 8 s), 2 Hard 5 (2.5, 10 s), 3 Extreme 8.5 (4.25, 12 s). Patrol: NavMeshAgent at `walkSpeed` along nav1-16.
- `followPlayer`: agent speed grannysFollowSpeed, stoppingDistance 2, "Walk" at grannysAnimFollowSpeed, target = player.
- `OnTriggerStay` (tag Player, not hiding) -> playerNearGranny, GrannyGonnaSmack; `GrannyDecisions`: smack within 4-6 m
  -> facePlayer (RotateTowards); every behaviour is skipped while hitByArrow / hitByGun / bastuKilled / hitByCar /
  pepper / freeze (her stun states). `FixedUpdate`: "Hit" (the swing), "idle", "Walk", "freezeTrap", "arrowHit".
- Catch: `playerGetCaught` flag; jumpscare in `playerCaught.faceGranny` (player camera `playerEye` turns to
  `grannyEye` at `speed`, FirstPersonController_Egen.PlayerGetsCaught, UI off, `soundHolder` sounds (NightMareOnOff
  variant), WaitForSeconds 0.2 / 0.75; `Update` drives a FOV change on MainCam (startFOV / stopFOV / timer)).

Next: scene values of playerCaught / EnemyAIGranny (speed, clips, FOV), Granny's catch animation (EnemyAIGranny
Playercaught coroutine), GrannySounds timing, FadeHuntMusic; then model / clip / audio extraction (UnityPy), build,
DLL controller "granny".
- Scene values (`tools/granny/gr_unity.py values <Script>...`: UnityPy + IL2CPP type trees; MonoScript refs read from
  the raw MonoBehaviour header, nodes from TypeTreeGenerator.get_nodes with the bare assembly name - UnityPy's
  get_nodes_up appends ".dll", which the IL2CPP-loaded generator rejects):
  playerCaught (level3, Player): speed 6 (camera turn), grannyEye, MainCam, soundHolder "SoundEffects".
  `playerCaught.Update`: while startFOV the camera FOV changes at 100 deg/s until 30 deg (stopFOV).
  GrannySounds (GrannyEyes, levels 1-3): Glaugh = clips 2,1,4,5,6,3,7 (voice lines), skratt = clip 6 (laugh).
- EnemyAIGranny.Playercaught (4318 lines ISIL) uses virtual calls only (IndirectCall, unnamed): its animation /
  sound names come from the scene (SoundEffects clips) and the "Hit" clip.
- Model (`tools/granny/gr_extract.py` -> `extracted/granny/granny`, c6610): 73 bones (GrannyTest6 rig, Bip01), skinned
  body + rigid eyes / hair / teeth / eyelids / BatBloody; seasonal props skipped. The scene pose is tiny (GrannyTest6
  x0.0204, every legacy clip carries per-bone scale curves): rig and skin from idle t=0. World scale 0.7347 (her
  player's CharacterController is 2.45 units -> 1.8 m; Granny 4.6 units = 1.88 x the player) -> 3.28 m tall, soles
  grounded. Clips: Idle, Loco Patrol (Walk x1.15, 1.69 m/s), Loco Chase (Walk x1.9, 2.79 m/s), Hit (2.43 s), Look,
  Death (procedural fall). Rules: `tools/granny/granny_rules.json`.

## Status 2026-10-31 (evening): installed, offline-checked, not yet tested in game

- c6610 installed (`tools/granny/build_granny.py --install`), registry `granny.granny` (`bosses/Granny/Granny`), 46,134
  HP, swing = TAE window at 0.633 s (bat's fastest frame) with a 1.6 m sphere 1.29 m ahead (covers attackDistance
  2.57 m), 900 physical (owner rule: heavy, not instant; tune `owner.damage` in granny_rules.json).
- Sounds `mod/granny/sounds` (`tools/granny/gr_audio.py`): 7 voice lines, laugh, 5 footsteps, hunt music, 3
  background tracks, 4 stingers.
- DLL `src/lab/granny_ai.*` + `granny_config.cpp`, controller type "granny"; jumpscare camera through
  `arena2d::SetCameraOverride` (now with pitch + an explicit vertical FOV).
- Approximations: voice-line trigger (not in her IL2CPP code - Visual Scripting / scene event), sight without walls
  (no trace in the DLL), patrol on random navmesh points (no house waypoints).
- Regulation rebuilt through the POOPREIGN cycle (seed 201030): encounter picks identical to the previous install.
- 2026-10-31 owner notes fixed: idle now the Animation component's default clip (two clips are named "idle"; the other
  one's R Finger01 jumped ~75 deg at the loop); loop clips with a seam are blended back to frame 0 over their last
  frames. Eyes bright white and glowing: `granny_Eye` gets white albedo + white emissive -> Ds1Model's
  C[AMSN]_Glow[Int] (verified in flver-info). Param rows unchanged (no regulation cycle).
