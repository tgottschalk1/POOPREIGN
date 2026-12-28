# 2D arenas — Hollow Knight framework

The dated sections below record successive development phases. Current builds
include source sprite encounters and native combat proxies; these remain
provisional. The latest combat wrap-up and verification notes are at the end.
Claude's parked RoR2 working tree was preserved in checkpoint `9ad3734` before this work.

The 2026-11-10 movement, source contact, actor profiles and dynamic terrain
repair is documented in the latest section of `HOLLOW_KNIGHT_OVERNIGHT_PROGRESS.md`.
The owner is handling gameplay testing of this build.

## Use

Launch `tools\launch_bosslab.bat` and travel to Sparring Grounds.
Open **F1 → Hollow Knight → Pure Vessel**. Entry remembers your position and rotation,
loads the scenery host, teleports onto the configured play plane and enables the side camera.
Use normal Nightreign combat controls. A/D or controller left-stick X moves and turns the player together.
When movement input is released, the player keeps the last facing.
**F1 → Hollow Knight → Return to 3D**, **Ctrl+Backspace**, or F7 returns to your entry position.
Death, invalidated player/scenery and detected world transitions release the restrictions.
An interrupted world transition does not teleport to stale coordinates.
Streaming origin shifts confirmed against the scenery translate the camera, play plane and return
anchor together.

## Implementation

`src/lab/arena2d.*` owns entry/loading/active/return state and verified native hooks.
The normal player path queues velocity into Havok proxies at native RVA D977F0
(calls at 4702C6/4702DB). The proxy hook projects a local copy of that velocity using the native timestep
before Havok consumes it; this path bypasses the conditional collision solver and
NPC commit below. Native-path counters are logged every two seconds while active.
`arena2d_commit.asm` preserves registers/flags around the NR 1.3.3 native pending-position
commit at RVA 4706C8. This covers motion paths that bypass the conditional collision solver.
The callback edits the pending candidate on the engine stack before native position writes
and Havok synchronization; it never teleports the player per frame.
`arena2d_math.hpp` projects native displacement onto a configurable horizontal axis and clamps
the arena ends while retaining vertical displacement. It corrects depth through native movement,
not repeated character-position writes. Rotation hooks constrain native/interpolated orientation
to two quaternions. Native animation, stamina, combat requests and vertical collision stay active.
Horizontal input remaps native horizontal displacement magnitude onto screen X before collision;
stick/keyboard vertical-only input contributes no horizontal movement. With no directional input,
native combat root motion is projected normally. Holding a movement direction during an action
also directs its horizontal root motion; unusual backward-moving attacks need gameplay review.
The camera composition hook supplies a fixed narrow-perspective side view; original camera
composition resumes on exit. The side-view arena uses an isolated native sky floor
at Y=509.31; the hooks
pass through outside the arena and verify NR 1.3.3 bytes
before installation. They are version-specific and require renewed analysis after game updates.

`data/arenas/hollow_knight_pure_vessel.json` configures model/params, plane yaw, width, entry offset,
spawn position, absolute floor height, camera height/FOV/distance, optional bounded horizontal following, and keyboard
facing keys. `Enter(message, arenaId)` loads another configuration without replacing the movement
system. Future bosses need their own combat implementation; no additional games are implemented.

`tools/hollow_knight/extract_arena.py` locates `GG_Hollow_Knight.unity` using the owner's installed
Hollow Knight BuildSettings, resolves sprite atlases, transforms and tints, and bakes 189 static
scenery layers. Source floor height is y=5; ceiling colliders must not be mistaken for the floor.
`build_arena.py` uses the existing NrTool/native donor pipeline to package this as scenery c8420,
NpcParam/NpcThinkParam 68420000. A tiny noncombat host sits behind the gameplay plane. A black
foreground mesh covers the floor visually. `NrTool/ArenaScenery.cs` attaches both meshes to an
valid native Master animation bone with unchanged model-space vertices. The former weighted Mesh-only node was outside the animation bone palette; arena-sized bone/header culling bounds now cover the entire backdrop.
`NrTool/ArenaMap.cs` appends a 100 x 100 metre native Havok slab at the shared arena plane
in both collision LODs, plus authored Absolute Radiance platforms. Runtime floor support
uses the generated slab; in-game activation must be confirmed after the local-offset fix below.
Every original map part and collision binder member is retained. Existing Sparring combat
regions retain their native ground volumes and union a separate 100 x 100 x 40 metre sky volume, preserving their original event references.
Native inline Havok box layout is preserved while measured vertex/plane/OBB blocks are changed.
Serializing a replacement box with HKLib caused an alignment crash during map load; that approach
was removed after tracing the failure at native RVA 1A11B59. Both LODs use their own native box and
compendium, and generated files are read back before installation.
The required shared regulation builder appends its
two new rows; existing imported character specifications are unchanged.

## Build

Close Nightreign before any DLL or asset build/install.

```powershell
tools/.venv/Scripts/python.exe -m pip install -r tools/hollow_knight/requirements.txt
tools/.venv/Scripts/python.exe tools/hollow_knight/install_roster.py
tools\build.bat
build/RelWithDebInfo/Arena2DTests.exe
build/RelWithDebInfo/BossControllerTests.exe --registry bosses
```

`--source <hollow_knight_Data>` supports a different source installation. Assets are read-only
at source, generated under ignored `extracted/hollow_knight/`, and installed into ignored `mod/`.
Hollow Knight is not needed at runtime. Do not commit or redistribute its generated textures/binders.
The roster installer stages all six arena scenery packages, installs their scenery and the shared
sky collision map, then installs the five combat variants and rebuilds the shared regulation once.
Encounter scenery specs are kept under `extracted/sekiro/roster_specs/` so later regulation rebuilds
retain them. Re-run the roster installer if that extracted directory is cleared.

## Provisional parts and gameplay checks

This first arena adds collision high above the Sparring Grounds map; it is not a separately
streamed Hollow Knight map. Enter from Sparring Grounds so the platform is loaded and entry X/Z
stays over it. Floor/plane escape guards return the player. The source art is flattened static scenery:
original Unity shaders, particles, animated chains, parallax and lighting are not reproduced. A
layered render presentation would be needed for full fidelity.

Movement and facing input read configured keyboard keys and active XInput devices across slots 0-3.
Remapped keys need matching JSON settings; other controller APIs are not yet supported. Native
directional input is adapted at the displacement layer, rather than rewriting game bindings.
Character-specific turning, backsteps, lunges, teleport skills and targeting need hands-on verification.
No specialized 2D enemy targeting exists yet.

Test both keyboard and controller: left/right and release; W/S or stick Y; jumping while moving;
both dodge directions and sprint; light/heavy/jump attacks; skills and character ability; both ends;
mouse/right-stick camera input; return and re-entry; death or travel followed by normal 3D play.
Check that facing never leaves left/right, depth stays fixed, jumps land and camera rotation is blocked.
Report character/weapon, action, input device and screenshot when something fails.

Reference research: [Pure Vessel arena](https://hollowknight.wiki/w/File:Godhome_Arena_Pure_Vessel.png),
[NightReignFarCamera](https://github.com/Evianaive/NightReignFarCamera),
[FromSoftware structure research](https://github.com/KamiyamaShiki0704/fromsoftware-rs).
The actual owner's executable and scene data remain the authority for offsets and scenery.

## Owner feedback corrections, 2026-10-12

The owner reported rapid backdrop blinking, incorrect zoom and a player too small relative to
the arena. The initial bake discarded sprite depth (some pillars are at Z=105). The bake now
projects depth around the arena camera before compositing; the projection distance of 38.1 source
units is provisional and may need matching against a live source capture. Framing covers the
measured 35.951 source-unit floor plus 2 units of margin. Source-to-world scale is now 0.45
(previously 0.75); a normal ~1.8 m Nightreign character corresponds to ~4 source units, targeting
roughly twice the Knight's visual height. This is an approximate visual target, not a measured
Knight sprite height. Camera distance is 22.597 m, height 3.45323 m, and playable half width
8.08906 m. The character model and its native physics are not scaled.

Blinking mitigation replaces the invalid skin palette binding and enlarges culling bounds.
This revision has been built and installed, but temporal stability has NOT been verified in game.
Do not mark blinking resolved from still screenshots. Confirm it while standing still, moving
and attacking. Source scenery remains a static bake with Nightreign emissive presentation;
shader brightness and animated source lighting are provisional.

The Havok proxy hook now treats its argument as velocity, converting through the native timestep
for plane correction and end stops. Tests cover 30/60/120 Hz and unchanged vertical velocity.
Three CTest checks passed after this correction. Earlier live checks confirmed sky-floor standing,
left/right input, depth input suppression, floating-origin recentering and return to ground;
those checks predate the final presentation/velocity revision. Native combat and jumps need
the owner's gameplay pass. No additional game launch was used for the feedback corrections.

## Second owner gameplay feedback, 2026-10-12

The owner confirmed the inverse bind correction made the background sideways. Removed that
second transform: scenery stays in authored model space, weighted to native bone 0, with the
expanded culling bounds retained. Rebuilt and installed c8420 assets. Live orientation and
blinking must still be confirmed; no new agent launch was performed.

Controls now separate translation from facing: left-stick X moves, right-stick X selects only
left/right facing and release holds the last facing. Left-stick movement never changes facing.
Keyboard equivalents are A/D movement and J/L facing (configurable). Controller input checks all
four XInput slots. Foreground checks use the game's process ID instead of an exact HWND, and
opening the lab panel no longer disables input sampling. This imports no Cuphead content.

Logs exposed an eight-metre streaming shift immediately after entry, below WatchLoads' previous
ten-metre threshold. Tick then incorrectly released restrictions without returning. WatchLoads
now checks shifts above four metres and confirms them against the stationary scenery host.
The camera, plane, last player position and original return position receive the same grid shift.
Tests cover +/-8, +/-32, +/-64, reject player-only movement and vertical world transitions, and
verify both movement directions independent of facing. Entry/return coordinates and sampled
movement/facing are now logged. Return to 3D restores the saved entry position and yaw; real
world transitions still release without using stale coordinates.

DLL/NrTool builds and 3/3 CTest checks passed. Gameplay test: stand at a recognizable ground
spot, enter, aim right while walking left, then aim left while walking right; release both sticks,
jump/dodge/attack, walk to both boundaries, and return to confirm the original ground spot.

## Xbox input, rigid scenery and source boss prototype, 2026-10-12

This revision supersedes the bone-0 scenery description above. The backdrop is
now rigid (Dynamic=0, no skin weights) on detached identity mesh node 228, so
the host idle animation cannot sway it. Rebuilt and installed the arena assets.
Xbox polling now uses Nightreign 1.3.3's verified XInputGetState import slot
(RVA D8FC9C), including while another window has focus. Keyboard sampling remains
foreground-only. Facing still uses right-stick X, independent of left-stick movement.
Neither change has been verified in live gameplay.

The scenery's actual initial engine position is captured for streaming-shift
comparison, rather than assuming its requested spawn position was exact. Prior
logs showed an interrupted entry after an approximately 8.5 metre shift; this
remains a specific gameplay regression to check along with returning to the
original ground position.

`tools/hollow_knight/source.py` decodes source managed types, including the
PlayMaker state machine. `extract_boss.py --install` exports Pure Vessel from the
owned installation: 62 named sprite animations, 179 sprite definitions, three
FSMs (125 states in Control), original health/collider metadata and the 86.7-second
GG10-53 Vessel music track. Runtime source assets remain ignored under mod/.

`src/lab/hollow_knight.cpp` displays the source animation prototype inside the
arena. The Hollow Knight tab allows selecting animations; entering starts the
source music, and exiting/interruption stops it. The renderer is a projected
sprite overlay with no depth occlusion. It currently has NO AI, collision,
hurtboxes or attack damage. Do not describe this as a playable boss import.
Native Nightreign background music is NOT suppressed yet; the UI explicitly
reports this limitation. Music loops the complete source track without custom
loop markers. The source state machine is preserved for a subsequent native
combat port rather than replacing its timing with guessed attacks.

Build source prototype assets (game must be closed):
`tools/.venv/Scripts/python.exe tools/hollow_knight/extract_boss.py --install`.

Owner test: enter from a recognizable ground spot, point the right stick left
and right while moving the left stick in the opposite direction, then release
aim and jump/dodge/attack. Watch backdrop stability for several seconds. Check
source sprite orientation/scale and animation selection. Return and verify the
original spot, restored camera and free rotation. Check source music stops on
exit. Report if restrictions release immediately after entry.

## Left input regression, 2026-10-12

Owner confirmed left movement AND right-stick left facing still failed. Latest
log showed move=0/facing=1 during gameplay, followed by 8.6 and 15.8 metre jumps
and interrupted restrictions. A read-only Windows poll confirmed the Xbox pad
was connected in slot 0. Root cause of the neutral in-process samples is not yet
proven. The revision captures actual game XInputGetState results through a hook
(pass-through, no modified return values), with a separate XInput 1.3 poll fallback
when samples are neutral or unavailable. No game XInputEnable state is changed.
Logs now include slot, signed raw LX/RX, movement, facing and position on the plane.

Static disassembly also established that 47025B's solver result at +10 is fed
directly to D977F0 at 4702C6/4702DB: solver input/output are velocity, like the
Havok queue. SolveHook previously treated them as displacement, applying boundary
and depth corrections with inconsistent units. Both stages now use the same
native timestep and velocity conversion. Regression checks exercise left/right
velocity through both stages at 30/60/120 Hz and both boundaries.

Built and installed while the game was closed. Live left-stick/right-stick
verification remains for the owner; no game launch performed for this revision.

## Controller-only failure and physical boundaries, 2026-10-12

Owner confirmed A/D keyboard movement works but Xbox stick movement does not.
Latest owner log records slot=-1 despite an external Python XInput poll detecting
slot 0. A focused agent launch confirmed keyboard J/A sets facing=-1 and move=-1
and moves left on the plane. Do not continue changing signed movement maths as
a substitute for fixing controller acquisition.

Added ArenaPadReader.exe, built/copied to bin with the DLL. This hidden helper
polls hardware XInput at 125 Hz into per-game-process shared memory protected
by a mutex; it accesses no game memory and exits when Nightreign exits. Its
first game-launched instance also returned disconnected: module inspection
found Steam's overlay injected into the helper. Final launch code strips Steam*
and GameOverlay* variables only from the child environment and uses bin as
its working directory. A standalone test with the sanitized environment detected
Xbox slot 0. FINAL GAME-LAUNCHED READER HAS NOT BEEN VERIFIED: owner took over
the focused session, automation stopped, then owner closed the game.

ArenaMap now stages native h084201/h084202 collision walls at X=31.7 +/-8.58906,
40 m high, extending across the floor depth. Both high/low collision archives
contain the walls and the MSB has both parts. Runtime native_center_x is 31.7
to align the arena with that fixed map geometry instead of the entry point's X.
Original ground return coordinates remain separately saved. Map readback passed;
physical edge contact still needs owner verification. Floor/width/depth guards
return the player to the saved ground location if constraints are bypassed.
WatchLoads interruptions at sky height also return a living player, rather than
leaving them unrestrained above the void. Real death/world transitions release
restrictions without using old return coordinates. Native floating-origin
handling remains provisional; unexpected jumps now abort safely.

Final DLL/NrTool builds passed; 3/3 CTest checks passed. One game launch used.
Standalone controller-reader test passed. Launch test: left stick left/right;
right stick left/right while walking opposite; hold movement/dodge into each
edge; jump at both edges; return and verify original position and normal controls.

## Immediate exit / void return root cause, 2026-10-12

Owner trace proves a mid-physics-update origin rebase: player p changes from
(32.106,509.310,27.889) to (0.259,509.310,3.889), i.e. (-32,0,-24) plus
ordinary motion. Before the next task update, stale plane anchors generated
velocity (~659.205,-0.347,677.493). Earlier task-only scenery confirmation
was too late: constraints had already corrupted the rebased movement, and
WatchLoads/exit guards then returned to unshifted ground coordinates. Further
entries captured already-falling return positions (negative Y).

Movement hooks now detect an eight-metre-grid translation from consecutive
player physics positions BEFORE constraining movement, without waiting for
NPC update order. Origin, camera and scenery anchors shift immediately. A
cumulative shift is consumed exactly once by the task/return paths to translate
the saved ground return and previous player sample. Existing NPC confirmation
remains a fallback and shares this accounting. PhysicsShift rejects ordinary
movement, non-grid jumps and vertical transitions. Ground entry now rejects
positions below return-floor minus 0.1 m or above floor plus 2 m.

Regression test uses the actual recorded (-32,-24) rebase and verifies normal
4 m/s motion (rather than hundreds of m/s), preserved vertical velocity and
translated ground return coordinates. Final build and all 3 CTest checks passed.
No new game launch for this revision; in-game entry/return remain unverified.

## Launcher-owned input reader and invisible floor, 2026-10-12

The latest owner log still showed slot=-1 after sanitizing a game-launched
reader. The sanitized-child approach was insufficient. The reader now starts
from tools/launch_bosslab.bat BEFORE me3 launches Nightreign; --watch discovers
the game PID and creates its shared mapping/mutex. The DLL only opens that
mapping. There is no game-parented helper launch. Reader lifetime ends when
the observed game process exits, or after two minutes if no game starts. Use
the official batch launcher; directly launching the me3 profile will leave the
reader unavailable and arena entry reports that prerequisite.

A short startup check used the official launcher: with Nightreign PID 28172
running, the mapping published Xbox slot results [0,1167,1167,1167]. Reader
module inspection found NO Steam overlay. Closed the agent-started game before
gameplay; no player was loaded. This verifies acquisition with the game process
running, not actual controller movement/facing during a fight.

Removed the large black foreground quad and its material from the source
builder. Installed c8420.chrbnd.dcx now contains only the backdrop mesh. The
native floor and wall collision archives were not changed. The mesh covering
the original Hollow Knight floor artwork is gone; do not remove collision to
hide it. Asset backup/build: extracted/hollow_knight/build/20261012-230937-floor-invisible.

DLL/reader build and 3/3 offline checks passed. Owner test: launch with
tools/launch_bosslab.bat, enter arena, check left-stick movement both ways and
right-stick facing both ways independently. Check the original source floor
is visible and standing/jumping/both wall stops still work.

## Pure Vessel native combat pass, 2026-10-12

Pure Vessel now has an invisible native Nightreign combat NPC (c8421) under the
source sprite overlay. Its source idle hurtbox is converted to the NPC body
capsule. Native TAE/AtkParam_Npc records provide contact damage even during the
idle loop and attack hit windows; no player HP or invulnerability state is
written by the mod. The records leave guard, parry/Deflect, and no-damage
(including roll i-frames) enabled, with the native just-guard response field
populated. Executor's Cursed Sword Deflect and dodge i-frames still require
in-game verification.

Current AI is intentionally a first combat pass, not a complete Hollow Knight
port. Phase thresholds and supported attack weights come from the source FSM:
phase 1 selects slash or dash; phase 2 adds Focus; phase 3 adds Tendril. Slash
combos, dash stab, Focus's radial burst, and Tendril use source clips, extracted
colliders and source-state timing. Focus and Tendril hit areas are tessellated
into native capsule hit shapes, so their outlines are approximate. Unsupported
source choices (small shots/projectiles, downstab and plume, teleports/evades,
counter stance and counterattack) are omitted and remaining phase weights are
renormalized across implemented moves. Root-motion movement, physics recovery,
source attack effects/audio, and source AI reactions are incomplete. NPC attack
damage currently uses a provisional Nightreign value, not a measured damage
equivalence to Hollow Knight masks.

The 86.7-second source fight track starts and stops with the encounter. Nightreign's
existing world music is not yet suppressed, so both tracks may be audible. The
sprites remain source-game assets in ignored build/install folders and are not
redistributed in the repository.

The pass was built and installed with `tools/hollow_knight/build_boss.py
--install`; DLL compilation, native asset conversion, NPC/attack parameter
validation and the regulation rebuild completed. No in-game test was run. Owner
test through `tools/launch_bosslab.bat`: enter Pure Vessel; check the NPC appears
and idles; let each phase trigger its implemented moves; confirm hits reduce
player health; dodge through contact and attacks using roll i-frames; use the
Executor's Cursed Sword Deflect during an incoming attack; verify the boss loses
health from Nightreign attacks and dies; then leave/restart and confirm normal
camera, controls, health and world music behavior. Report which attacks, rolls
and Deflects work so damage windows and native response flags can be tuned.

## Pure Vessel combat expansion and recovery fixes, 2026-10-13

Removed the boss's native character-to-character collision capsule while
retaining its independent attack target capsule and TAE contact hitboxes. This
allows the player to cross through the boss and still take native contact
damage. Horizontal/depth boundary violations now clamp back to the arena on the
next arena tick; only a vertical fall/world transition exits to the saved 3D
location. A unit test covers left/right clamp, depth, and preserved height.

The source entrance now plays all nine source FSM stages before the damageable
native proxy is spawned. Intro audio uses extracted source one-shots where the
Unity decoder supports them. Runtime audio now honors each source cue's pitch
range. Twenty-one source WAVs decoded; ten referenced cues fail UnityPy's
`FORMAT` decode and are omitted. Encounter music starts/stops with Pure Vessel;
the game's native Wwise/world music is not muted by the current audio interface.

AI now includes phase-weighted slash, dash, SmallShot/DartShoot, Downstab and
floor plume, Focus, and Tendril plans, plus a short Counter Stance that restores
only damage registered during its active window and then performs the source
counter slash. Native Nightreign hit records keep guarding/Deflect and no-damage
windows enabled so Executor Deflect and dodge-roll i-frames remain engine-owned.
The new moves, counter response, damage, and parry behavior are build-validated
but still require the owner's gameplay test.

The boss HUD is now a top-center, pale segmented meter with the Pure Vessel title
and shell-like trim, driven by the native proxy's health. Damage remains a
provisional Nightreign value (240 per contact/hit record) rather than a verified
conversion from Hollow Knight's mask damage. SmallShot uses source animation and
its extracted native capsule as a near-body damage window; the source's
independent traveling dagger projectiles are not yet emitted as Nightreign
bullets. Downstab's floor plume is represented by a jumpable native floor sweep,
not individually spawned Hollow Knight plume objects. These are the two main
combat-accuracy gaps in this pass.

2026-10-13 offline verification: the installed combat package contains seven
plans and nine intro stages; `chrHitRadius` and `chrHitHeight` are both zero;
21 WAVs are installed across 16 audio event groups. DLL compilation, source
asset conversion, TAE/param checks and regulation rebuild passed. No game was
launched. Gameplay checklist: verify the full entrance and cues; cross through
the boss without being displaced; touch it and test contact damage; walk into
each arena edge without a 3D exit; observe all phase attacks; jump the plume;
test roll i-frames and Executor Deflect; strike during Counter Stance and check
for the counter slash; verify the segmented HP meter falls and the boss dies;
leave/re-enter and check camera, controls, return location, and music restore.

## Effects, projectile loader, and downstab motion follow-up, 2026-10-13

Review of the installed combat manifest found that optional `effect` and
`projectile` fields were serialized as JSON `null`, while the runtime used
`value(key, std::string{})`. In nlohmann JSON, that still attempts a string
conversion for a present null and throws; the encounter loader then stops
before attack visuals and projectile playback. The runtime now treats absent,
null, and string values safely, and the Pure Vessel builder emits empty strings
for unused optional fields. Attack, effect, and projectile clip references are
checked at load time so a bad manifest reports the missing clip directly.

Downstab previously moved the native boss up and back to the floor with
`SetPosition` calls at FSM state boundaries. These writes bypass the character's
grounded/airborne physics transition. They are removed; the attack's generated
vertical extracted-motion curve now supplies the jump and return through the
native animation reference frame. The arena movement hook continues to preserve
vertical velocity while constraining only the horizontal plane.

These source fixes have not yet been rebuilt or installed because the
agent-started Nightreign process is still open. Effects/projectiles, vertical
root motion, and crossing the boss therefore remain unverified in game. The
five additional encounter manifests still use the shared Pure Vessel native
combat host/hit geometry; their source FSMs, attack schedules and sprite clips
are distinct, but they are not one-to-one ports. Do not label those fights
source-exact until each has its own native attack/hazard implementation and a
gameplay pass. Nightreign's internal Wwise music remains unsuppressed.

## Encounter room bounds, 2026-10-13

The five additional arena configs now use source scene widths scaled into
Nightreign units: Grimm 7.65 m, Radiance 8.1 m, Hornet Sentinel 6.885 m,
Sisters of Battle 13.725 m, and Watcher Knights 18 m (half-widths). Sisters and
Watcher cameras follow horizontally within their room bounds. Physical side
walls are at +/-18.5 m, and the movement hook enforces each arena's narrower
configured boundary. Each scene's extracted background is staged separately,
while encounter combat continues to share the Pure Vessel native proxy and hit
data as described above.

The PlayMaker decoder now skips a malformed action rather than dropping the
rest of its FSM, and the encounter extractor walks the boss object's child
hierarchy for one-shot clips. This recovered Grimm's parry cue plus Hornet and
Watcher action cues from local assets. Two Unity SFX still fail UnityPy's
`FORMAT` decoder; Radiance and Sisters currently have no source one-shots in
the extracted boss subtree. Their source music is available. These audio maps
are staged but not installed or verified in game.

Absolute Radiance's source-scene report preserves 26 solid platform colliders
across the upper arena and ascent. The staged Nightreign map now adds those
platforms, starts the player on the lowest measured platform, follows vertical
movement, and uses a tall source-scene backdrop. This package is build-validated
but still needs installation and an in-game traversal check. Boss combat still
uses the shared proxy and hit data.

## Source collider and native variation follow-up, 2026-10-13

The encounter extractor now accumulates child Transform position, rotation and
scale into boss-root space and serializes transformed Box/Polygon/Circle collider
geometry with its DamageHero object. Generated fight manifests keep a source
hitbox catalogue and attach exact/aliased collider references to mapped attack
steps. Each collider now also has a conservative source-scale capsule
approximation in the Nightreign side-plane coordinate convention. Offline
validation currently finds 10 Grimm, 10 Radiance, 15 Hornet, 2 Sisters, and 5
Watcher collider objects; attack mapping still selects only source
`DamageHero` shapes. The native package builder now makes five
distinct NPC/BehaviorParam variations on the shared invisible c8421 host and
emits per-variation AtkParam_Npc capsule rows for mapped attacks. Attack judges
without a mapped source collider are cleared instead of inheriting Pure Vessel
geometry. All variant dummy references and IDs validate offline.
Each generated fight also has its own filtered move-family selection: Grimm uses
slash/dash/firebats/pillars; Radiance uses nails/beams/orbs/spikes/sun/swords;
Hornet uses dashes/needle/jumps/counter/spheres/barbs; Sisters use dash/throw/
downstab families; Watcher Knights use slash/roll families. The weights are
provisional and do not reproduce source FSM recency counters.

The same build exposed and fixed a Pure Vessel model defect: ordinary attack
dummies had reused reserved IDs 220/221, including the native projectile socket
221. The regenerated model has 186 unique dummy IDs, and its TAE package contains
eight native projectile events with resolvable overlay clips. This makes the
projectile socket unambiguous but does not prove the engine spawns or displays
the shots. The overlay renderer now accepts any encounter's configured
projectile clip rather than only the Pure Vessel clip name `Dart`; native TAE
still supplies the shared eight-shot volley and its timing is provisional for
the other source games.

The five fights share Pure Vessel's native animation host, but each has a distinct
NPC variation and target geometry. Their source sprites reuse each encounter's
single extracted atlas and move selection is independently randomized rather than
coordinated through the full source FSM. Unmapped source attacks, exact AI timing,
and native effect/projectile behavior remain incomplete.

The multi-actor runtime has since compiled successfully. Each tracked body now
has its own animation/AI clock, HP contribution, facing and projectile overlay;
Sisters spawn three bodies and Watcher Knights spawn six. The audio event cursor
is now per body, so one actor no longer advances another actor's sound timeline.
The installer also stages each encounter's extracted sound bank and music. The
latest offline package passes the encounter validator, the arena-plane test, and
the C++ compile-only target. Nothing has been installed while Nightreign is
running. The source-effect/projectile presentation, jumping root motion, collision
pass-through, hit reactions, and all five fights therefore remain pending in-game
verification. These are mapped source-atlas encounters on a shared native host,
not 1:1 recreations: complete PlayMaker behavior, original Unity effects,
coordinated group AI, and Nightreign's native Wwise music suppression are still
missing.

The source overlay render path also had a cross-thread read: Present copied its
snapshot under the mutex, then resolved effect frames through the mutable global
clip/sprite arrays. Encounter reloads could invalidate that data while effects
were being drawn. Effect frames are now resolved on the game thread and copied
into the render snapshot; the draw path reads only snapshot-owned visuals. The
restart label likewise uses the copied encounter title. Compile and offline
data checks pass; confirm effect/projectile stability in game after installation.

The source PlayMaker decoder was dropping active random-choice actions because
it treated pooled PlayMaker strings and numbers as inline bytes. It now reads
`stringParams`, `fsmFloatParams`, `fsmIntParams`, and `fsmBoolParams`. All five
encounters are regenerated from freshly extracted source FSMs. Grimm's `Move
Choice`, Radiance's `A1 Choice`/`A2 Choice`, Hornet's `Move Choice A`, Sisters'
`Attack Choice`, and Watcher Knights' `Move Choice` now supply their event
weights and repeat limits to the generated policies. Event-to-native-family
mappings and source values are retained in the manifests; the validator
re-decodes active V2/V3 actions and checks each policy against the extracted
source. Radiance switches from A1 to A2 policy at the configured HP thresholds.
Hornet's alternate `Move Choice B` is now decoded separately and selected using
the source `Can Throw?` X thresholds relative to the extracted scene center.
Watcher Knights' `In Range Double` alternate table is selected from the source
`Other Knights > 1` gate, approximated by the number of living spawned actors;
the branch threshold is covered by the offline arena test. The runtime still
does not execute complete PlayMaker state graphs, other Watcher range gates, or
source-spawned hazards.

The Pure Vessel jump clip animates the Master bone vertically as well as the
source-atlas sprite. Native attack dummies attach to that bone, so the generated
strike capsules now have an airborne trajectory even if the NPC physics root
stays grounded. The offline validator decodes the compressed spline and checks
the bone's start, peak, and landing heights; in-game hit alignment still needs
verification.

Hornet's two weighted move tables and distance gate are included in the latest
combat package. The runtime now picks the source table using player direction
and the transformed scene X thresholds, and logs branch changes for gameplay
diagnosis. This selection path compiles and the generated policy validates
against the original FSM; its in-game attack frequency still needs testing.

The next offline regeneration adds source-atlas effect overlays for Grimm's
dash, Hornet's dash/needle, and Watcher Knights' slash effects. The generator
had been clearing every encounter's optional effect field, so these clips
could never reach the renderer. The native event path also now tolerates JSON
null for optional effect/projectile fields instead of aborting encounter load.
This fixes data loading and supplies visual overlays, but the overlays are not
the original Unity particle systems and need in-game confirmation. The newest
combat package and DLL were installed on 2026-10-13; offline source, collider,
projectile, and compile checks pass.
Combat logs now include source effect/projectile clip names, jump height, and
first/last projectile visual release positions so a gameplay report can tell
whether a failure is in TAE damage or the atlas overlay path.

## Arena entry falls back to 3D, 2026-10-13

Owner testing showed the player falling from the sky arena. Changing the hit
filter to 8 and then changing the MSB template did not fix it (20:03 live trace).
The claimed MSB "mesh versus box" mismatch was not established: these models
have the same metadata structure and contain no such shape-type selector.
See the verified package comparison below for the actual restoration.

Pure Vessel scene framing now uses source world scale 0.9 so the baked room fills
the side camera, while its source sprite stays at 0.45 so the Nightreign character
remains roughly twice its height. Static extraction excludes the scene's `mainglow`
sprite layers, which caused the bright wash absent from the dark Godhome reference.
Projectile overlays now follow the eight source TAE release windows at 15 ms and
then 75 ms intervals. The source PlayMaker FSM advances its dart angle at
220 degrees per second from a downward-facing start; the overlay uses that
low-to-high sweep, source-scaled speed, and rotates each dart to its trajectory.
This visual pass remains pending in-game comparison; original Unity lighting and
projectile motion are still not reproduced exactly.

## Sky-floor retest and streaming delay, 2026-10-13

The next owner run still fell through with the corrected MSB `HitFilterID=8`.
The trace confirms the player reaches Y=509.36, then receives uninterrupted
downward Havok velocity on successive frames; the collision filter correction
alone did not solve runtime floor contact. Entry had been teleporting the player
about 67 ms after requesting the scenery spawn. Arena configs now wait two
seconds by default after scenery creation before teleporting the player, leaving
them at the return point during the wait. This tests whether map/physics streaming
is late; if the next run still falls, the sky collision path needs a different
runtime-supported floor strategy. The delay build is installed, but gameplay
verification is pending.

The scenery actor was also being teleported to its current Y minus 300 m during
`Leave()`, then killed. That placed it around Y=209, where it could visibly fall
onto Sparring Grounds after the player had already triggered arena exit. Cleanup
now targets a point 300 m below the saved return floor, so this teardown motion
does not cross the visible map. This is separate from the unresolved player-floor
collision.

## Isolated sky framing restored, 2026-10-13

A temporary runtime fallback to Y=9.31 showed the practice-ground environment
through the side camera and was reverted. Arena runtime remains at Y=509.31 and
returns to Y=9.31.

## Verified sky-package regression comparison, 2026-10-13

The 2026-10-12 22:50 trace shows the player staying at Y=509.310 over consecutive
physics frames. The preserved `backups/20261012-224646` map package has a local
floor shape spanning (-50,-1,-50)..(50,0,50), positioned by its MSB part at
(31.7,509.31,90.8). Its part is an exact copy of native h000300 except for name,
model name and position; filter 22 and its activation/group metadata therefore
did work. Later builds replaced these settings and baked runtime coordinates
(31.7,509.31,26.8) into the shape. Runtime Z=26.8 already includes the game's
-64 origin shift and is not an authored map coordinate.

ArenaMap now derives the authored anchor from the native Sparring Grounds warp
region, preserves h000300's metadata, and uses local box geometry plus MSB
translation. Read-only `arena-map-report <msb> <collision-directory>` compares
the floor part and decoded Havok payload SHA256 with the saved working package.
The restored floor part is identical and the decoded h084200 payload is byte
identical (35506BDEEA2A72C1CFBDDC6F0AE952E3524987DD67E87E7635AFFB54D64AE9F2).

The scenery extractor had separately substituted NR's 31.7/8.08906 coordinates
into the Hollow Knight source crop, and selected only the three-unit left floor
tile. The source floor is both Chunk 0 0 and Chunk 0 1: X=29..62, Y=5. The bake
now uses those measured source coordinates (center 45.5, half width 16.5), with
source/world scale 0.45. Pure Vessel's runtime half width is 7.425; the fixed
24-degree camera frames the full floor plus two source units of margin at
distance 20.840041 and height 3.0796875. The two-second scenery wait is removed
by default, and entry logs the actual scenery transform to expose host falling.
Live checks after installation confirmed landing and sustained floor contact at
Y=509.31. The player remained in the sky arena for several minutes across tests.
Read-only position samples confirmed a native Space jump rising to Y=510.8303
and landing at Y=509.3100 with unchanged depth. Left/right movement and both
plane boundaries were exercised. Return restored the saved location after a
(-32,-24) origin shift, and repeated exit/re-entry stayed on the sky floor.

Flat arena configs no longer reset X/Z to fixed runtime coordinates: they anchor
above the saved entry position, following any origin shifts already applied in
3D. Absolute Radiance retains its fixed platform configuration and needs its own
live traversal pass; this check does not establish correctness of all boss AI.

The native glow shader also overexposed the source image. GX03 and common
g_GlowScale overrides had no visible effect in the live checks and were removed
or left at native defaults. ArenaMaterial now clones a separate native material
for each scenery model and controls the shader graph's own HDR emission color.
The low test value removed the washout; the configured Pure Vessel value is 0.3.
The generated material binder appends six arena materials and validates that all
17,896 original material names, IDs and payload bytes remain unchanged. Single
arena and roster installers include this package; entry checks that it is present.

Final live check at 21:05 confirmed the 0.3 emission setting: the complete room
is readable, the player remains visible, no practice-ground geometry appears,
and native floor contact remains at Y=509.31. Screenshot:
`logs/pure_vessel_arena_repaired.png`. Testing ended by returning to the saved
ground location and disabling the test-only HP refill. Xbox reader connection
was observed; hands-on stick/dodge/Executor testing remains the owner's pass.

Repair files: `src/lab/arena2d.cpp`, flat arena configs under `data/arenas/`,
`tools/NrTool/ArenaMap.cs`, `ArenaScenery.cs`, new `ArenaMaterial.cs`, CLI routing
in `Program.cs`, and HK `extract_arena.py`, `build_arena.py`, `build_all_arenas.py`,
`install_roster.py`. NPC attack/AI source was not changed by this repair.

## Source runtime bridge (in progress), 2026-10-16

The fights now run Hollow Knight's own FSMs in `src/hk` (PlayMaker interpreter,
tk2d, particles, 2D physics, HK behaviours). Headless `HkSim` fixes this session:
dangling `json::value(...).items()` and component-def pointers (load hang/garbage
FSMs), zero-thickness EdgeCollider2D push-out (bosses fell through floors),
PlayMakerGlobals export/lookup (`Hero`, `CameraParent`, `GameManager`), nail hits
gated by an Enemies-layer hurtbox, exact-shape `World::HeroHazard`. Results: Pure
Vessel, Grimm, Hornet, Sisters and Watcher Knights fight to death and end their
scene; Radiance plays up to `Abyss Up`, which waits for the hero to climb.

`src/lab/hollow_knight.cpp` was rewritten to drive `hk::World` (old native-host
version saved in `extracted/hollow_knight/backups/`). Damage both ways uses
native c8421 proxies (hurt proxies forward HP loss / 10 as nail hits; hazard
proxies strike the player so i-frames/guard stay engine-owned). The DLL builds;
nothing has been installed or tested in game yet.

Resume here:
1. `tools/.venv/Scripts/python.exe tools/hollow_knight/export_world.py all` (adds music cues)
2. `tools/.venv/Scripts/python.exe tools/hollow_knight/install_world.py all` (game closed)
3. One short `lab_test.sh` arena check: proxies spawn, overlay draws, hits register both ways.
4. Radiance climb platforms need native collision for the moving source platforms.

## Fifteen-fight roster on the source runtime, 2026-10-17

The roster is now 15 Godhome fights (the original six plus Failed Champion, Soul
Tyrant, Lost Kin, White Defender, Grey Prince Zote, Winged Nosk, Great Nailsage
Sly, Paintmaster Sheo, God Tamer). Status per fight lives in
`HOLLOW_KNIGHT_OVERNIGHT_PROGRESS.md`.

Pipeline per fight: `export_world.py <key>` (scene, FSMs, assets, PlayMaker
globals, MusicCues) -> `HkSim.exe` headless check -> `extract_arena.py` /
`build_arena.py` (native sky-floor scenery; new fights use the "spawn" floor
mode: highest walkable floor under BossSceneController.heroSpawn, clipped by
standing walls and the camera lock containing the spawn) -> `arena_configs.py`
(data/arenas config, side camera fitted to the measured floor) ->
`install_world.py` (runtime world, ETDI textures with `_add` glow and `_mask`
flash variants, audio).

Runtime additions this pass: continuous collision against edge colliders,
BossSceneController (scene ends after every listed boss's OnDeath), 36 more
action ports, hazard respawn (HeroController.SetHazardRespawn; hazardType > 1
strikes teleport the player there), a hero nail slash trigger ("Nail Attack",
enabled over the struck hurtbox on each forwarded hit; Radiance's final hit
waits for it), a DialogueBox stand-in (conversations finish after 1.5 s), and
HK perspective depth (38.1-unit camera) for overlay sprites at z != 0.

Headless: all 15 run with zero unsupported actions and end their boss scene;
Absolute Radiance needs the hero to climb (simulated with `--hero-at`).
Known differences: Winged Nosk's side pits are not reproduced (flat floor on
the central block); new fights share Grimm's native hurt proxy capsule.

## In-game bridge verification and fixes, 2026-10-17

Agent runs (`tools/hk_arena_test.sh`, see `HOLLOW_KNIGHT_OVERNIGHT_PROGRESS.md`)
entered all 15 arenas: the source world loads, its music cue starts, bosses,
projectiles, particles and effects draw on the arena plane, forwarded hits
reduce source HP, and the player returns to 3D.

Fixes found in game:
- The overlay rejects textures over 4096 px; Pure Vessel's 8192 atlas was
  never drawn. `install_world.py` now downsamples to 4096.
- Unity particle `scalingMode` (Shape mode does not scale size) and
  `maxParticleSize` (fraction of view height) were missing; background smoke
  covered the arena. Multiply materials use `_mul` textures (black at
  a * (1 - luminance)); multiply haze deeper than 5 units is skipped because
  HK's opaque scenery hides it.
- `WaveEffectControl` and 15 other behaviours were unported (black teleport
  rings, static paint balls); see `hk_behaviours_extra.cpp`.
- Foreground scenery (HK z < -0.05) is baked to `front.png` and drawn by the
  overlay after the runtime sprites, so chains/plants/front floor cover the
  boss and player as in HK.
- Hero damage: the projectile host's flight window never damaged the player.
  Strikes now use Pure Vessel's body NPC idle loop (body-contact AtkParam
  684210000), stood on the player while the source HeroBox overlaps a
  DamageHero collider; the engine applies dodge/guard/Deflect rules.
- Hurt proxies: per-fight NpcParam rows for the nine new fights
  (`hurt_proxies.py`, ids 68436100+); exposure changes are rate-limited
  (0.4 s) and native HP drops over 3000 are not forwarded (Winged Nosk's
  airborne proxy lost 6780 at once).
- A freeze/crash during Grey Prince Zote (game thread blocked in relocated game
  code) did not recur after the rate limits; root cause not identified.

## Hitboxes, floors, platforms and pit hazards, 2026-10-17

Details and evidence: HOLLOW_KNIGHT_OVERNIGHT_PROGRESS.md "Owner feedback fixes".
- Hornet / Watcher floors measured from the Floor Saver boxes (spawn mode).
- Bridge places drifted proxies directly (FollowTargets, 15 Hz, 0.25 m slack);
  park targets are recomputed from the current frame every tick.
- Shared sky map: Radiance platforms at platform_offset_x (120 m), +-6 m deep.
- Fixed-centre arenas: centre is in the warp-arrival frame; arena2d accumulates
  havok re-centres (PhysicsShift on the player each frame, mod teleports
  excluded via NoteTeleport) and refuses entry until a warp arrival was seen.
  A probe of PlayerIns 0x400-0xC00 found no field that stays put across a
  re-centre while following the player (no usable block position there).
- jump_scale (arena config) multiplies upward player velocity at the Havok
  queue hook; Nightreign jump height scales linearly (root motion).
- Pits: native floor without source ground (or hazardType >= 2) -> max HP / 3
  and HK hazard respawn (HazardRespawnTrigger port) or nearest source floor.


## Owner playtest repair, 2026-11-11

See the latest section of HOLLOW_KNIGHT_OVERNIGHT_PROGRESS.md for installed
receipts and remaining live tests. Damage is now fixed at 180 native HP per
source mask unit, with status-immune, nonblocking native receivers. Actual
Havok damage bodies (25 measured sizes) replace the shared disabled receiver;
NPC hitRadius/hitHeight alone do not author weapon hurtboxes. Physics damage
is captured before source projectile/hitter callbacks. Native scenery holds
its height; foreground and Godseeker are composited behind the native player
and HUD. Mesh particle emission and the source AutoRecycleSelf enum are
implemented. All 15 simulations, nine CTest checks and installed binary audits
pass. No game launched; owner combat and traversal retests remain pending.

## 2026-12-25: bosses that could not be finished

- Grand Mother Silk stood still and could not be killed. (1) `GetFsmBool` asked her hands for the FSM "Control"; theirs is "Hand Control". `ActionHelpers.GetGameObjectFsm` falls back to the first FSM of the object: `LocateFsmOrFirst` (Get/SetFsm<Type> only). (2) Her phases advance on the hit AFTER hp reached zero, but the bridge removed the hurt proxy at hp <= 0.
- `HealthManager::TakesHits()` is the rule now (bridge and HkSim): at zero a boss stays hittable when none of its own FSMs answers "ZERO HP" (Absolute Radiance, Grand Mother Silk). The others play their death alone; hitting Grimm again would restart it for ever.
- HkSim: `--send OBJECT FSM EVENT AT` (start_events), `--complete OBJECT FSM STATE` (complete_state). All night fights to their end: `logs/f24/zerorun.py`; Radiance needs a climbing hero (`--hero-at` over the arena platforms).
- Night tests: a night-2 boss forced on night 1 moves the expedition to day3, so nothing opens on "night 2" afterwards. Skip to Night often needs a second try after its 90 s timeout.
