# Hollow Knight overnight progress

> **Resumed 2026-11-10** for the owner's 2D movement, combat and arena feedback. See the latest section below.
> The earlier checkpoint is commit `8b2313d` on `hk-source-runtime`.

Resume file for the Nightreign x Hollow Knight roster. Read this first, then
`docs/2D_ARENAS.md` (latest section) for engine details.

## Approach (decided 2026-10-16)

Each fight runs Hollow Knight's own scene in `src/hk` (PlayMaker FSM
interpreter, tk2d animator, particles, Unity 2D physics subset, HK
behaviours). `tools/hollow_knight/export_world.py <key>` exports the Godhome
scene; `tools/hk_sim.cpp` (HkSim.exe) runs it headless; the DLL bridge
`src/lab/hollow_knight.cpp` runs it in the 2D sky arena, draws its draw list on
the arena plane, and routes damage through native c8421 proxies (engine keeps
i-frames, guard, Deflect). Boss AI/timing/movement are therefore the source
FSMs, not approximations.

## Master roster

Status legend: NS not started, IP in progress, IU implemented/unverified,
TK tested with known issues, FV fully verified (in game).

| Key | Boss | Source scene | Export | Sim (headless) | Arena (native map) | In game |
|---|---|---|---|---|---|---|
| pure_vessel | Pure Vessel | GG_Hollow_Knight | yes | dies, scene ends | yes | TK |
| nightmare_king_grimm | Nightmare King Grimm | GG_Grimm_Nightmare | yes | dies, scene ends | yes | TK |
| absolute_radiance | Absolute Radiance | GG_Radiance | yes | stops at Abyss Up (hero climb) | yes (static platforms) | TK |
| hornet_sentinel | Hornet Sentinel | GG_Hornet_2 | yes | dies, scene ends | yes | TK |
| sisters_of_battle | Sisters of Battle | GG_Mantis_Lords_V | yes | all four die, scene ends | yes | TK |
| watcher_knights | Watcher Knights | GG_Watcher_Knights | yes | dies, scene ends | yes | TK |
| failed_champion | Failed Champion | GG_Failed_Champion | yes | armour/head phases, dies, scene ends | yes (Y=26, 35.1 wide) | TK |
| soul_tyrant | Soul Tyrant | GG_Soul_Tyrant | yes | both phases die, scene ends | yes (Y=28, 34 wide) | TK |
| lost_kin | Lost Kin | GG_Lost_Kin | yes | dies, scene ends | yes (Y=27.04, 23.2 wide) | IU |
| white_defender | White Defender | GG_White_Defender | yes | dies, scene ends | yes (Y=6, 32 wide) | IU |
| grey_prince_zote | Grey Prince Zote | GG_Grey_Prince_Zote | yes | dies, scene ends (zotelings/balloons run) | yes (Y=5, 41 wide) | IU |
| winged_nosk | Winged Nosk | GG_Nosk_Hornet | yes | dies, scene ends | yes (block top Y=12, 25 wide; side pits not reproduced) | IU |
| great_nailsage_sly | Great Nailsage Sly | GG_Sly | yes | rage, death launch/land, scene ends | yes (Y=4, 29.5 wide) | TK |
| paintmaster_sheo | Paintmaster Sheo | GG_Painter | yes | dies, scene ends | yes (Y=4, 29.5 wide) | IU |
| god_tamer | God Tamer | GG_God_Tamer | yes | lobster dies, scene ends | yes (Y=5.02, 35 wide) | TK |

Pure Vessel, NKG, Absolute Radiance and Sisters of Battle are both existing and
requested; they are not duplicated.

## Log

- 2026-10-16: runtime fixes (see docs/2D_ARENAS.md "Source runtime bridge").
  Checkpoint commit 23de0d8 on branch hk-source-runtime.
- 2026-10-17: roster expanded to 15; progress file created.
- 2026-10-17: nine new scenes exported; 30 action ports (hk_actions_extra.cpp),
  BossSceneController port, edge sweep (continuous collision for edges),
  invincible-first hit selection in HkSim. All 15 run headless with zero
  unsupported actions; 14 end their boss scene (Radiance waits for the climb).
  Commit 58160ee.
- 2026-10-17: arenas for the nine new fights: extract_arena.py "spawn" mode
  (floor under heroSpawn, clipped by walls and camera lock), arena_configs.py
  writes data/arenas configs (models c8427..c8435), lab UI lists all 15.

## In-game checks (agent, 2026-10-17, tools/hk_arena_test.sh, test mode invincible)

Entered each arena, 3-6 screenshots, strafing, forwarded hits via "hkhit".
Verified: world loads, hazard/hurt proxies spawn, source music cue starts,
boss sprites/attacks/effects draw on the arena plane, forwarded hits reduce
source HP (Pure Vessel 1600 -> 1216 over 16 hits).
- pure_vessel: darts, slashes, stomp plumes, focus visible (after 4096 cap fix).
- nightmare_king_grimm: flame bats, balloon, pillars, music (2 channels).
- absolute_radiance: halo, nail walls, orbs; climb not exercised in game.
- great_nailsage_sly, god_tamer, hornet_sentinel, sisters_of_battle,
  watcher_knights, failed_champion, soul_tyrant: boss + attacks render.
Hero damage (NOINV=1 run, Pure Vessel): strikes from Pure Vessel's body NPC
idle contact hit land through the engine ("hero hit for 164 native", then
repeated hits every ~1.3 s HK invulnerability); the player's HP bar drops and
the arena returns to 3D normally. The first striker (projectile host flight
window) never damaged the player - replaced.
Winged Nosk: forwarded hits defeated the boss and the boss scene ended.
Not verified in game: real weapon swings on hurt proxies (automation clicks
open menus) - forwarded via the same HP path as "hkhit".

### Grey Prince Zote freeze (02:36), investigation

The game thread stopped logging during forwarded hits on Zotelings and the game
crashed 9 minutes later (BEX64 executing a corrupted game-code address). Dump
analysis (tools in the job scratchpad: minidump + dbghelp StackWalk64) showed
the game thread blocked in WaitForSingleObjectEx called from relocated
(Arxan) game code; no unwind info beyond that. HkSim cannot reproduce a hang
(GPZ, 3 seeds, hits on every enemy). Mitigations applied in the bridge:
exposure hysteresis (0.4 s) so proxies are not teleported many times a
second for flickering adds, animation re-requests limited to every 0.5 s, and
native HP drops > 3000 (engine acting on the proxy, e.g. Winged Nosk's
airborne proxy lost 6780 at once) are not forwarded as nail hits. GPZ retest
after the mitigations: see log below.

## Owner feedback fixes (2026-10-17 morning)

Owner notes: broken hitboxes, an invisible object in some arenas, player below
the visual ground, Radiance platforms unreachable; later: pits/edge spikes
should cost a third of HP and return the player to safe ground.
Root causes (from logs/bosslab.log of the owner's 09:02-09:17 sessions and agent runs):

- Floors: Hornet and Watcher Knights used tile edges (Y=24/66); the bosses stand
  on GG_Arena_Prefab "Floor Saver" boxes (Y=27.00/68.99). Native floor sat
  1.35 m under the drawn ground and the hurt proxies floated above the
  player's reach (0 hits). Both now use the measured "spawn" floor; re-baked.
- Hurt proxies did not follow their bosses: idle logic-free NPCs rarely get
  native motion, so the velocity hook never ran (NKG's proxy hung 7 m up while
  Grimm moved; parked proxies kept targets from before a havok re-centre).
  FollowTargets places any proxy > 0.25 m off its target, max 15 Hz. Verified:
  native position == target in every arena; hits land on Hornet, Watchers,
  NKG, Winged Nosk. Diagnostics overlay ("Encounter diagnostics" / hkdebug)
  outlines the source hurtbox (red) and native proxy (green): aligned on PV.
- Invisible ceiling: Radiance's platform boxes were baked at the warp point for
  every arena (+-25 m deep), first one 2.63 m up: jumps in flat arenas capped
  at 0.37-0.98 m. Moved 120 m east (platform_offset_x), +-6 m deep.
- Radiance platforms: native_center was in live coordinates, which re-centre
  in 8 m steps (after the first arena of a session the plane landed 32/24 m
  from the boxes, partly inside their end faces -> the 15 m depth shove).
  arena2d tracks re-centres from the Sparring Grounds warp arrival
  (always live 31.70, 9.31, 26.80) and enters at centre + shift. Verified:
  entry lands on platform 1 after other arenas. Jump: Nightreign's jump is root
  motion (scales linearly): 1.52 m native, jump_scale 2.6 -> 3.95 m apex;
  largest Radiance gap 7.95 units (3.58 m).
- Pits / edge spikes: native floor with no source ground under the Knight
  (World::GroundBelow) or a source hazardType >= 2 collider costs max HP / 3
  and returns the player to HK's hazard respawn (HazardRespawnTrigger ported)
  or the nearest source floor. Pits found offline (HkSim --pits): Sisters
  16.25-20.75 / 39.25-42.75 (spike beds), Radiance outside 48-73 (abyss),
  Winged Nosk outside the block (play width +1.5 units each side). Verified in
  game in all three. A respawn teleport was once read as a -8 m re-centre
  (plane walked away); NoteTeleport now resyncs the physics-hook observation.
- Pure Vessel's hurt proxy uses its own Grimm-variant row 68437000
  (hurt_npc in combat.json); agent runs could not get next to PV to confirm a
  real hit (proxy alignment confirmed visually) - owner check needed.

## Known issues / blockers

- Hero damage amount comes from Pure Vessel's contact AtkParam (240 physical)
  for every source hazard; HK's 1 vs 2 mask distinction is not mapped.
- Overlay draws over the Nightreign player and the baked room (no depth
  interleave); deep background multiply haze is skipped.
- Watcher Knights' orange dust particles look heavier than in HK.
- Radiance platform collision is static: platforms that appear/vanish in the
  source are always solid natively.
- Pit damage writes player HP directly (max/3); it can kill.
- Some capsule sizes fall back to 0.56 x 1.8 m (PV, Sly, Sheo: no root hurt
  collider found by hurt_proxies.py).

## Exact next task

Owner retest of the feedback fixes (PV real hits, Radiance climb, Sisters/Nosk/
Radiance edge pits). Tool: tools/hk_arena_test.sh <keys> with ATTACK/JUMP/EDGE/PROXIES.

## 2026-11-10 repair and owner test handoff

The owner resumed this roster and explicitly confirmed that they will do the
Nightreign gameplay testing. Keep game launches and gameplay automation with the
owner. The earlier dated status and issue lists above describe the old build.

Movement now turns with A/D or left-stick X. Independent J/L and right-stick
facing were removed. Depth recovery returns to the actual plane. The source
Knight body and HeroBox now use the measured `resources.assets` dimensions and
offsets. Contact damage is sampled at each source physics step, with immediate
terrain hazards and the source distinction between ordinary contact and buffered
type-zero contact. Disabled Rigidbody simulation and ignored collision pairs
are respected.

The contact bridge now uses a dedicated, low-damage native strike from the
source collision side. Native dodge, guard and Executor defense checks run
before the source mask loss is applied. Damage uses a fully upgraded nine-mask
Knight budget mapped onto native maximum HP. One- and two-mask hits retain
their source amounts, normal hit invulnerability is 1.3 seconds, and terrain
respawn grants 2.6 seconds. The previous one-third-HP pit penalty was replaced
with source mask damage. This nine-mask conversion is an implementation choice
for the owner's gameplay review. Native weapon damage still converts through
the installed matchup's `native_per_source_hp` into original source boss HP.

`data/hollow_knight_hurt_profiles.json` measures 56 source health owners across
the 15 scenes, including phases, adds and source helper prefabs. Native proxies
use their own measured dimensions and a large refillable HP pool. Authored
intro-disabled colliders are measured, removing the old generic PV/Sly/Sheo
fallbacks. Proxy roots follow the active source hurt bounds every frame and
native motion hooks consume the same targets. Exposure switches immediately,
accepted hits are read before the next source step can close a hit window,
and native weapon damage is no longer capped at 600 per hit for measured
profiles. Source health owners receive their own reusable proxy profiles.

The native weapon query remains a capsule fitted to the actor's primary/idle
source geometry. Source pose changes update its position. Polygon corners and
pose-dependent changes in width or height require particular attention in the
owner's live tests. Incoming source attacks use the original 2D collider shapes.

Sisters of Battle and Winged Nosk now have native raised floors with physical
gaps. Winged Nosk includes its measured entrance platform and a wider scenery
bake. Entrances use source spawn markers with supported footing. Absolute
Radiance starts on the opening floor. Twenty-nine native map events enable
collision from source terrain state through dedicated player marker effects.
The 26 Radiance platforms and Nosk entrance platform follow the source's
activation and disappearance. The common sky slab is disabled during Radiance,
whose opening floor and lower recovery floor have dedicated collision.
The source geometry controls these changes through native `2003[6]` Map Hit
Enable State. The native event instructions were checked against the NR EMEDF.
[Nightreign EMEDF](https://soulsmods.github.io/emedf/nr-emedf.html)

The foreground overlay now leaves the native player visible above their feet.
It still uses overlay compositing, so live visual alignment remains an owner
test item.

Installed evidence is in
`extracted/hollow_knight/build/20261110-233103/installed_assets.json` and
`extracted/poopreign/native_package/balance-20261110-233245/`.
The native package retains seed 201030 and its 858 encounter choices.
The DLL build log is `logs/hk_roster_repair_build.log`. Source completion
results and per-scene traces are under `logs/hk_roster_repair/`. All 15 source
scenes reach completion with zero warnings, including the Radiance climb.
Native collision toggles and original map-event preservation pass binary
round trips. The 56 installed NPC rows match the measured profile dimensions.
Eight CTest checks, encounter validation, roster asset validation and native
launch preflight pass. Nightreign combat and footing remain awaiting owner tests.

Test Pure Vessel first, then Sly, Sisters of Battle, Winged Nosk and Absolute
Radiance before completing the remaining roster. Check movement reversals,
ordinary weapon hits, source contact damage, Executor deflections, edge pits
and platform appearances/disappearances. Perfect parity remains unverified
until those live interactions pass.

## 2026-11-11 owner playtest repairs installed

The owner reported missed player hits on Pure Vessel, Absolute Radiance,
Sisters and White Defender; non-damaging Grimm bats and Champion's hammer;
excessive Watcher/Lost Kin vulnerability; collision pushing, Executor leaving
the arena, foreground/HUD problems, falling Radiance scenery, Hornet's white
particle line, Zote footing and Nosk entrance/add/spectator problems. The owner
closed Nightreign before installation. Gameplay testing remains owner-owned;
no game was launched or controlled by the agent.

Owner policy replaces the previous nine-mask percentage conversion. One source
mask unit now costs **180 normal native HP**, two cost **360**, independent of
maximum HP. This applies to contact and terrain recovery. Native strike checks
still precede contact HP loss; source invulnerability timings remain. These
numbers are an initial fixed-damage calibration for the next owner test.

The old `projectile_idle` used for every receiver contained native action 39:
"Disable Character Ragdoll Collision (includes Hurtboxes)". Removing it fixes
an explicit hit-disable condition. Actions 19/27/50 retain no map collision,
no gravity and no character-capsule blocking. The previous 56 NPC measurements
only changed movement/query parameters; they did not rebuild the actual weapon
receivers. Twenty-five distinct measured sizes now have private invisible
models **c8440-c8464**, with real Havok damage capsules mapped to **Master** and
centered on the live source hurt bounds. Wider shapes use horizontal capsules.
The installed binaries are read back and checked for dimensions, centering,
mapping and animation flags by `NrTool hk-query-audit`. Parked proxies now sit
40 metres behind and above the plane, outside the player's reach. All 56 hurt
NPC rows and the contact NPC have zero character-collision dimensions and
SpEffect 66990300, explicitly disabling bleed, poison, rot, frost, sleep,
madness and death blight. This prevents percentage damage against the refill
pool from becoming enormous source hits. It also removes the old reachable
parked receiver from the middle of White Defender's arena.

Grimm bats and short-lived hammer contacts are captured **before** physics
callbacks can disable their colliders, zero their damage or recycle them.
`HkSim --verify-contact-lifecycle` reproduces both cases and tests their damage
receipt. Nosk's disappearing balloons had a separate source-runtime bug:
`AutoRecycleSelf.afterEvent=2` means **LEVEL_UNLOAD**, not audio completion.
The source enum makes audio completion **3**. The runtime and regression now
preserve level-lifetime adds while still recycling audio-lifetime effects.

Radiance's scenery carrier previously fell when the sky slab was disabled.
Scenery now retains its authored height through native motion hooks and a
vertical fallback, while allowing real horizontal origin rebases. This also
keeps raised Sisters/Nosk art aligned with their collision decks. Static
foreground art is composited into the native backdrop, leaving native HUD
weapons and the player visible without the moving rectangular cutout. Godseeker
is baked in the spectator position instead of drawn over gameplay sprites;
that spectator currently uses its authored static pose. Zote's floor artwork
is included in the same native composition. Source edge pits are retained;
the Sisters' middle deck is continuous. Nosk's entrance is two source units
inside its measured main platform instead of on the remote intro platform.
Existing source-controlled Radiance platforms and their event contracts remain.

Hornet's white line was reproduced in offline rendered frames. Its Blizzard
particle system uses a **mesh emitter**, previously unimplemented and therefore
emitting everything from one point. The exporter and runtime now use the actual
Unity Plane mesh (121 vertices), sample its triangle areas, and apply the
emitter transform. Before/after images:
`logs/hk_playtest_hornet_sheet.png` and `logs/hk_playtest_hornet_fixed.png`.
The line is absent in the repaired offline frames.

Executor transformation/root motion now remains under the arena's depth,
horizontal and upper bounds. The general load watcher lets the arena recover
large skill displacements in the sky instead of releasing its restrictions.
Only a matching stationary-host translation commits a coordinate rebase;
player-only movement cannot permanently translate this arena or later arena
entrances. Physics callbacks can use a provisional translated frame until the
host receives the same real native shift. These paths still need a live ult
test, including transformation and return.

Watcher Knights' earlier 196-native hit became 286 source damage because the
full encounter inherited one Balancer body's 1,440 HP. Watchers and Sisters now
use the complete seven-body native Balancer budget: **10,080 fight HP**. Watcher
conversion is 4.8 native HP per source HP; the individual 350-HP Knight therefore
has a 1,680-native-HP budget before runtime modifiers. Existing unrelated
matchups and expedition choices are retained. Lost Kin's requested immunity is
implemented without changing its authored source health.

Installed receipts:

- Native receiver models and patched c8421 idle:
  `extracted/hollow_knight/build/20261111-145932-query/installed_assets.json`.
- Fifteen rebuilt arenas and source world mesh metadata:
  `extracted/hollow_knight/build/20261111-152156-owner-install/installed_assets.json`.
- Regulation/native preservation:
  `extracted/poopreign/native_package/balance-20261111-151131/balance_receipt.json`.
  Seed **201030**, all **858** installed choices preserved.
- Source/code backup: `backups/hk_owner_playtest_20261111_145425/`.

Validation: all **15** source scenes complete with **zero warnings**, including
the Radiance climb; commands are saved in
`logs/hk_playtest_repair/completion_summary.json`. Nine CTest checks pass,
including contact/recycle lifecycle and plane/Executor constraints. All 25
installed Havok receivers pass binary audits. All 56 installed NPC rows match
the measured dimensions, zero body collision and status-immunity effect; the
seven immunity flags were read from the installed regulation. Encounter
validation, complete roster asset validation and the actual launch preflight
pass. The installed DLL matches the final build. Logs use the
`logs/hk_playtest_*` prefix.

Ready for owner retest. Prioritize Pure Vessel, White Defender, Radiance,
Sisters, Nosk and an Executor ult; then Grimm bats, Champion's hammer and
Watcher/Lost Kin damage. Native damage receivers remain capsule approximations
of source polygons and pose changes. Offline completion and binary readback do
not establish in-game combat, collision, HUD or platform parity.
