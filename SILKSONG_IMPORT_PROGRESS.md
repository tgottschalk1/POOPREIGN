# Silksong source-runtime import

Owner requested ten bosses on 2026-11-11, using the same original-scene/FSM
approach as Hollow Knight: Grand Mother Silk, Last Judge, Seth, Trobbio,
Moorwing, Widow, Savage Beastfly, Cogwork Dancers, Karmelita and Lost Lace.
Roster: `data/silksong_roster.json`. Gameplay testing stays with the owner.
Do not launch either game.

The local Steam install is present. Its measured engine version is
6000.0.50f1-uum-100966-branch1; its Addressables bundle headers strip that
version to 0.0.0. Assets are read from the installed files without editing
the source game. Generated exports, decompiled references and asset indices
stay in ignored `extracted/silksong/`.

## 2026-11-12 (Claude) runtime pass: Seth completes headlessly

Codex (2026-11-11) built the lazy CAB resolver (`tools/silksong/sources.py`),
scene discovery and the export of all ten scenes. Nothing simulated, built or
installed. Continued from there:

**Tools** (`tools/silksong/`):
- `audit_runtime.py` lists FSM actions / behaviours the runtime lacks (reads
  `HkSim --list-actions`). At the start: 545 action types, ~440 behaviours.
- `fsm_dump.py <key> <object> [--fsm F] [--params] [--states ...]` prints FSMs.
- `export_hero.py` dumps all 47 of Hornet's own FSMs (reference only) to
  `extracted/silksong/hero/hero_fsms.json`.
- `export_scenes.py` now also embeds Hornet's **Roar and Wound States** FSM in
  each world (`hero_components`) and drops her prefab hierarchy from the queue.

**Exporter** (`tools/hollow_knight/export_world.py`, shared): Silksong data
ScriptableObjects (`DATA_ASSETS`: RandomAudioClipTable, CameraShakeProfile,
hit/death effect profiles, ...) are exported into `world["assets"]` with
references resolved (their audio clips export too). HK worlds have none of
these classes, so HK output is unchanged.

**Runtime** (`src/hk`):
- `World::silksong` (world.json `source_game`) selects a **Silksong-only
  action registry** (`RegisterSilksongAction`) for same-named actions whose
  source differs from HK. HK worlds keep the HK ports untouched.
- Shared-action diff: 113 of the 224 actions both games ship differ in the
  decompiled source; most are API renames. Ported Silksong overrides so far
  (`hk_actions_silksong_overrides.cpp`): PlayAudioEvent (finishes; HK's never
  did), Tk2dPlayAnimationWithEvents (completes if the clip is replaced or
  missing; removes its delegates on exit), Tk2dWatchAnimationEvents,
  Tk2dPlayAnimation, NextFrameEvent (true next frame), PlayParticleEmitter(InState),
  SetCollider (all colliders) / SetPolygonCollider / SetCircleCollider with
  resetOnExit, DecelerateXY / DecelerateV2 brakeOnExit, SetInvincible
  resetOnStateExit, GetVelocity2d (fixed update), AudioStop, CallMethodProper
  (all args + return value). **Still to review/port:** CheckAlertRangeByName
  (new params), CheckCollisionSide(Enter) and Collision2dEvent (rewritten),
  ReceivedDamage (rewritten), GetAngleToTarget2D (pause), CheckTargetDirection
  (offsets), ObjectJitter (limitFps), FaceDirection, FaceAngle, ChaseObjectGround,
  IdleBuzzV3, ListenFor*, EaseFloat start value, RunFSM output events, and the
  rest of the 113 (list: rerun the diff in the session notes below).
- New Silksong ports (`hk_actions_silksong_ai.cpp`): FaceObjectV2, position
  checks, SetPositionToObject2D, AnimatePositionTo, MovePosition2dV2,
  GetVelocityAsAngle, DecelerateXYConditional, ClampVelocity2D, RayCast2dV2,
  CheckIsCharacterGrounded, WaitBool, SetBoolValueAtTime, ConvertBoolTo*,
  BoolTestV2, SendRandomEventV4, SendEventByNameUpwards, ActivateAllChildrenV2,
  Tk2dPlayAnimationWait, GetCurrentTk2dClipName, PreventInvincibleEffect,
  DirectionalInvincibility, CompareHP, DamageHeroDirectly, CanHeroTakeDamage,
  GetHeroCState, HeroControllerMethods, audio-table playback, camera shakes,
  roar emitter timing. Scene stand-ins (`hk_actions_silksong_scene.cpp`):
  interaction prompts, boss title card, Hornet input/gravity/cutscene moves,
  Needolin reactions (never triggered: the native player cannot perform).
- **Hero side.** Multi-hit attacks (Seth's slashes) deal 0 contact damage;
  Hornet's own *Roar and Wound States* FSM applies 1 quick mask + 1 final hit
  and sets `PlayerData.isInvincible`, which cancels follow-up slashes. That
  FSM now runs on the hero stand-in; `HeroControllerC::Invoke` answers
  CanTakeDamage (host invulnerability + isInvincible), TakeQuickDamage,
  WillDoBellBindHit etc. `World::heroCanTakeDamage` is the host's hit
  invulnerability (HkSim models 1.3 s for Silksong worlds; **the DLL bridge
  must set it**).
- HkSim: `--pd name=value` PlayerData presets.

**Seth** (`seth`, scene `shellwood_22`): refight path
(`--pd encounteredSeth=true`), hero inside the relocated Battle Range
(`--hero 104 6.2`). Wakes, roars, uses slash combos (multi-hit), dives,
shield throws, teleports, stuns, all three phases, dies. Seeds 1-3 with a
13-damage hit every second: death at 126-131 s, **zero warnings**, 89-95
states visited.

```
build/RelWithDebInfo/HkSim.exe extracted/silksong/seth/world/world.json --seconds 240 \
  --hit-every 1.0 --damage 13 --seed 1 --pd encounteredSeth=true --hero 104 6.2
```

### Seth installed and agent-tested in game (2026-11-12, owner away, testing authorized)

Pipeline (reusable for the other nine; keys are `silksong_<key>` so the shared
2D tooling, NrTool arena-map/material/events and the DLL treat them like HK rooms):
1. `tools/silksong/export_scenes.py <key>` (world + Hornet wound FSM + data assets).
2. Fight settings in `data/silksong_roster.json` `fight`: `hero` (source entry
   inside the wake trigger), `player_data` presets, `bosses` (completion),
   `actors` (excluded from the bake, drawn live), optional `frame` [centre, width].
3. `tools/silksong/arena.py <key>` bakes scene.json/arena.png through the
   generalized `extract_arena.py` (explicit spawn, Silksong output dir).
4. `tools/silksong/arena_configs.py <key>` -> `data/arenas/hollow_knight_silksong_<key>.json`
   (scenery models c8470..c8479; follow camera when wider than the view).
5. `tools/hollow_knight/hurt_proxies.py --profiles`, `build_query_models.py --install`
   (receivers skip c8470..c8479), `build_arena.py --arena silksong_<key>` (staged;
   install chr + material by hand, spec -> roster_specs), `install_world.py silksong_<key>`.
6. `data/scaling_matches.txt` + `data/scaling_fights.json` (`hk.silksong_<key>`),
   `build_sekiro_regulation.py` (staged), `tools/scaling/reinstall_current.py <build>`.
7. Lab list `src/lab/lab.cpp` kHollowKnightArenas; DLL bridge reads `player_data`,
   `source_entry`/`spawn_x`, `source_bosses` (scene ends 3 s after all are dead)
   and sets `World::heroCanTakeDamage` from the native hit invulnerability.

Seth: scenery c8470, receiver c8465 (NpcParam 68440056), arena x=72.24..158.98
(Flower Gate to corridor wall), matchup c7720/Smelter 3 phases, 1185 source HP,
5.76 native HP per source HP. Regulation receipt
`extracted/poopreign/native_package/balance-20261112-175424/` (seed 201030, 858
choices preserved). Arena build `extracted/hollow_knight/build/20261112-175055/`,
receivers `.../20261112-174743-query/`. Backups `backups/silksong_seth_20261112_174728/`.
Checks: 15 HK completion sims unchanged (0 warnings), 9/9 CTest, encounter
validation, roster assets, launch preflight.

In-game agent test (`WAIT=10 SHOTS=5 ATTACK=1 PROXIES=1 KEEP=1 tools/hk_arena_test.sh silksong_seth`,
muted, closed by PID afterwards): the room loads (1481 objects, 120 textures),
Seth wakes, body/dive/shield-projectile contacts and multi-hit wounds strike the
native player (26 strikes, 1 mask = 180 HP each), native weapon hits reach
Seth's receiver (1185 -> 922 source HP in ~90 s of scripted swings).
Screenshots `logs/hk_silksong_seth_*.png`. First attempt failed on a dangling
JSON temporary in the bridge (fixed). Not yet seen in game: kill/completion,
phase 3, lighting fidelity (the bake is darker than Silksong's lit scene).

### Lost Lace and Widow installed; batch test (2026-11-12 evening)

New runtime pieces: tk2d sprite-definition colliders (Team Cherry tk2d builds
pose-dependent hurtboxes per frame; exporter writes `collider_vertices` /
`polygon_colliders`, `Tk2dSprite::UpdateCollider` generates them in Silksong
worlds, `hurt_proxies.py` measures the idle sprite box when no authored
collider exists), NestedFadeGroup alpha (draw alpha multiplies down the
hierarchy; FadeNestedFadeGroup V1-3), TestGameObjectActivator (PlayerData
world-variant switch), Silksong-only missing-clip rule for Hornet's cutscene
animations on the hero stand-in, ~45 more action ports
(`hk_actions_silksong_motion.cpp`). TeamCherry.NestedFadeGroup / SharedUtils /
TK2D decompiled into `extracted/silksong/decompiled/`.

Tools: `tools/silksong/install_boss.py <key>` runs arena config, receivers,
staged scenery build (refuses if the shared map/event files would change),
chr/material install, world install and scaling rows. Then rebuild the
regulation (staged) and `reinstall_current.py`. `sweep.py`, `senders.py`
help find each fight's start path. The Lab's Hollow Knight tab now lists every
installed `hollow_knight_silksong_*.json` arena automatically.

- **Lost Lace** (`EncounteredLostLace`; hero x=28): re-emerges after 1 s
  (Lab entry counts as starting in the scene), all phases, mid-fight cocoon
  death, dies. Seeds 1-3: 0 warnings. Scenery c8479, receiver from her idle
  sprite box (0.37 x 1.15 m). Dreglord budget 17,219 native HP.
- **Widow** (`encounteredSpinner`; hero x=50 on the y=7 floor): battle starts
  when the hero stands below y=9.8; dies at ~44 s in the sim; 0 warnings.
  Her Bind finisher (ListenForCast) cannot be performed natively; completion
  uses SetIsDead at the death stagger. Scenery c8475. Artorias 2-phase 7,776.
- Regulation receipt `balance-20261112-183726` (seed 201030, 858 choices).
  All HK fights unchanged; 9/9 CTest; validators and preflight pass.
- In-game batch test (Lace, Widow, Seth): all three rooms load and fight; Lace
  renders in her silk cocoon, takes native hits. The harness's retry toggled
  Lab invincibility OFF, so the player died to boss damage and each arena
  ended early (harness artefact, damage path confirmed). To check: a single
  `ignored 524287 native damage on Spinner Boss's proxy` at receiver spawn.

### Cogwork Dancers in progress (stopped at usage limit, 2026-11-12 night)

- Fixed a real bug: Silksong `Trigger2dEvent`/`Collision2dEvent` listen on their
  `gameObject` parameter (e.g. "Start Range"); HK's only watch the owner.
  Silksong overrides added. Silksong worlds also keep the hero off-stage for
  0.5 s (`World::SilksongArrival`, sim + DLL) so trigger *enters* fire as when
  Hornet walks in. EventRegister gained Silksong alias/setFsmBool options.
  New ports in `hk_actions_silksong_misc.cpp`. All seven remaining scenes were
  re-exported with tk2d collider data.
- Dancers (hero `--hero 40 4.4`, no PlayerData needed): wake on Start Range,
  fight through phases, reach `Dancer Control/Control -> End` at 145 s (HP is
  parked at 99999 for the finale, so completion must use that FSM state, not
  isDead: add a `complete_state` option to the roster/arena config and the DLL
  completion check). Still unported: ArrayGetNext, ArrayShuffle,
  PlayAudioEventRandomBool (sources read; PlayMaker FsmArray Values).
  Not yet baked/installed.
- **Not started:** Karmelita, Last Judge, Trobbio, Moorwing, Savage Beastfly,
  Grand Mother Silk. Use `sweep.py`/`senders.py` to find each start path, then
  the per-boss flow above. The DLL with the arrival delay and trigger fix is
  NOT yet rebuilt/installed (sim only); rebuild with Nightreign closed, rerun the
  15 HK completion sims, CTest, validators and preflight.

**Not done:** the remaining bosses; arena extraction/bake, hurt profiles,
native receivers, roster registration and installation; DLL bridge support
(PlayerData presets, entry position, `heroCanTakeDamage`, completion when the
boss dies since Silksong has no BossSceneController). Nothing installed; the
repaired Hollow Knight build remains the installed baseline.

## 2026-11-13 (Claude, overnight) All ten Silksong bosses installed: ready for owner test

All ten roster fights run Silksong's own scene FSMs in the shared runtime and
complete in HkSim with **0 warnings** (seeds 1-2, 400 s, nail every 0.8 s):

| Boss | Completion (sim) | Arena / scaling |
|---|---|---|
| Seth | Seth isDead | c8470, c7720 smelter 3 / 1185 |
| Lost Lace | Lost Lace Boss isDead | c8479, c7720 dreglord 3 / 1800 |
| Widow | Spinner Boss isDead | c8475, c7720 artorias 2 / 360 |
| Cogwork Dancers | Dancer Control/Control -> End (86 s) | c7620 balancers 1 / 810 |
| Karmelita | Hunter Queen Boss isDead (after her waves) | c7720 smelter 3 / 1500 |
| Last Judge | Last Judge isDead | c3910 smelter 3 / 720 |
| Trobbio | Trobbio/Control -> Faked Death (~71 s) | c7540 libra 2 / 700 |
| Moorwing | Vampire Gnat isDead (~48 s) | c8474, c7720 artorias 2 / 600 |
| Savage Beastfly | Bone Flyer Giant isDead | c8476, c7720 smelter 3 / 650 |
| Grand Mother Silk | Silk Boss/Phase Control -> Disappear (117 s) | c8471, c7540 dreglord 3 / 1224 (six pools 100/192/240/110/242/340) |

Fight notes live in `data/silksong_roster.json` (`fight.notes`). New starts:
Moorwing uses the refight state the source boss room needs
(`VampireGnatBossInAltLoc` loads Greymoor_05_boss and switches the farmer
enemies off); Savage Beastfly is the hunt-quest rematch in the Song Golem lava
arena (`defeatedSongGolem`); Grand Mother Silk starts from the Challenge Region
(INTERACT after 1.5 s, like Karmelita), plays the cocoon beat/burst, rise,
roar and title, fights through all six pools (stagger + background break before
P4) and ends at Death Hit -> Disappear. Her Bind/Needolin ending choice needs
Hornet inputs and is not played.

Runtime fixes found on the way (all Silksong-gated unless noted):
- **Unity tags**: Silksong exports tag ids (20000 + TagManager index); every
  object loaded as Untagged before, so FindClosest/FindWithTag came back empty
  (Beastfly's stomp points, Trobbio's tornado path...). Now mapped.
- **PlayMaker cast variables**: a typed parameter bound to a same-named
  variable of another type reads it converted (Silksong `NamedVariable.CastVariable`;
  Beastfly's float compare against the int `Stun Hit Max` stun-locked it).
- HealthManager stun damage: `ApplyStunDamage` sets `Stun Damage` (1 per hit)
  before STUN DAMAGE, and skips it when zero.
- Silksong scene loads build every object before any component, so forward
  references resolve to scene objects (GMS's EventRegister otherwise built
  recursive prefab copies of the whole Boss Scene: stack overflow).
- Mecanim: the exporter writes each Animator's layer-0 states (clip length,
  speed, loop, AnimationEvents); `AnimatorC` plays them and delivers events as
  SendMessage; `CaptureAnimationEvent` + `ListenForAnimationEvent` and
  `AnimatorPlayStateWait` use them (GMS cocoon FireEvent at 7.93 s).
- CheckAlertRange tests the range object itself (Beastfly detaches its Arena
  Range from its body).
- Self-space RayCast2dV2 directions follow a mirrored (negative) scale:
  Trobbio's tornado wall ray must bounce off both battle gates (otherwise the
  FSM loops 1000 times at one gate and is disabled, and he sticks at the other).
- iTween PunchPosition (shared code path, unused by HK), ~45 more ports
  (`hk_actions_silksong_misc.cpp`, `..._motion.cpp`, `..._overrides.cpp`).
- Silksong bakes join touching collinear floor plates (Song Golem floor pieces).
- HkSim keeps hitting 0-HP Silksong bosses (special deaths such as Beastfly's
  killable X range need a further hit); `HKSIM_FSMTRACE=<object>` traces every
  state entry including same-frame chains.

Install/verification receipts: all ten worlds re-exported (Animator data),
arenas installed (latest GMS build `extracted/hollow_knight/build/20261113-031107`),
regulation rebuilt and reinstalled with the native plan preserved
(`extracted/poopreign/native_package/balance-20261113-031931`, seed 201030,
858 choices). DLL rebuilt; CTest 9/9; `validate_encounters.py`,
`validate_roster.py --assets` and the launch preflight pass. All 15 Hollow
Knight fights still run with 0 warnings.

In-game agent check (owner allowed testing overnight; muted, unmuted before
closing): Grand Mother Silk, Savage Beastfly and Moorwing load, render
(GMS with finger blades on the Cradle bridge, Beastfly over the lava, Moorwing
in the Greymoor fog with feather particles), play their music, and take native
nail hits (Silk Boss 100 -> 86, Vampire Gnat 600 -> 572); boss strikes hit the
player. `tools/hk_arena_test.sh` now polls up to 15 s for arena entry (GMS
loads in ~4 s; the old fixed 4 s check retried and was refused). Lab message
"Pure Vessel arena is already active" now reads "A 2D arena ...".

Open / for the owner's test: Moorwing's room keeps its ambient Miteflies (off
screen above); one received a large native damage logged as a nail hit
(208742) and died - worth checking whether off-frame ambient receivers should
exist. Widow/GMS log one `ignored 524287 native damage` at receiver spawn
(filtered). Hollow Knight worlds still load numeric tags as Untagged (left
unchanged because the owner tested HK; same fix would apply).
