# Terraria and Calamity import feasibility

Terraria can use the same presentation strategy as Hollow Knight: the
Nightreign character fights on a side-view plane inside an imported source
arena. The existing camera, movement hooks and native combat bridge provide a
useful starting point. Terraria's simulation needs a separate backend; its
bosses cannot run on the PlayMaker/Unity runtime used by Hollow Knight.

An arena export helper is built and packaged. No Terraria boss runtime or
Nightreign arena importer is implemented yet. Terraria, Calamity and the
existing 2D fights have not been added to expedition spawning.

## Local versions checked

| Component | Observed version |
| --- | --- |
| Terraria executable | 1.4.5.8 |
| tModLoader | 2026.09.3.1, Terraria 1.4.4.9, .NET 8 |
| Newest locally inspected Calamity package | 2.2.4, built for tModLoader 2026.6.3.4 |
| Public Calamity source snapshot | 2.2.2 at commit `1a8cebd27ec5615316b78f71973446b5528d2b78` |

Older Calamity and music packages are also installed. The source inventory
records each version explicitly; an arbitrary Workshop folder must not be
treated as the active version. The currently enabled mod list contains Unbound,
so installed Calamity files do not mean Calamity is enabled in the player's
current mod configuration. That configuration was not changed.

The installed tModLoader commit is
`4f072c7a2aaad0c35ef7455f5195c526f2a9066a`, matching the inspected stable source.
The public Calamity mirror is useful for understanding the code, but it is not
proof of parity with local 2.2.4. Desert Scourge, Devourer of Gods and Supreme
Calamitas were also inspected from the owner's installed 2.2.4 assembly.
[Public Calamity version metadata](https://raw.githubusercontent.com/CalamityTeam/CalamityModPublic/1a8cebd27ec5615316b78f71973446b5528d2b78/build.txt).

## Importing the owner's arena

Build the arena in **tModLoader**, with the intended mods loaded. This keeps it
compatible with the source runtime used for Calamity and vanilla bosses in
that runtime. The local vanilla world format is 326, while the inspected
tModLoader worlds use 279; a newer vanilla world cannot simply be assumed to
load in the older Terraria engine used by tModLoader.

Keep the original `.wld` and its matching `.twld`. The latter stores modded tile,
container, entity and mod world data. A screenshot would lose collision shapes,
platforms, wall layers and tile identities.
[tModLoader world serialization](https://github.com/tModLoader/tModLoader/blob/4f072c7a2aaad0c35ef7455f5195c526f2a9066a/patches/tModLoader/Terraria/ModLoader/IO/WorldIO.cs).

The import should preserve:

- Foreground tiles, background walls, furniture frames, paint and coatings.
- Solid tiles, one-way platforms, slopes, half blocks and actuated state.
- Liquids and their types, plus arena bounds and the player's entry position.
- Stable mod/tile names and source versions; runtime numeric tile IDs can change
  when a different set of mods is loaded.
- The full original world alongside the selected arena rectangle. Boss AI may
  consult biome, depth, world boundaries and terrain beyond the visible arena.

The exporter preserves tile facts rather than assuming that each block is a
square collision box. Animated tiles, wiring behavior, lighting, shaders and
assets still need conversion/runtime support.

For the first arena, leave a broad floor and useful airspace. Do not depend on a
particular platform spacing in Nightreign until player scale, jumping and
flight are calibrated. A Terraria tile is 16 source pixels; Hollow Knight's
world-unit scale cannot be copied directly. The artwork can be kept while
the player-to-source coordinate scale is calibrated.

### Public arena worlds checked

**Updated owner preference:** the Infernum world was rejected as too dark and
visually busy. Find attractive natural surroundings, brighter lighting and a
clearer fighting area. Do not continue treating Altraxia as the chosen target.

The replacement visual candidate is **Gaia / Abandoned Shrine of the Arch
Terrarian**, by Sydorow. Its source screenshot was inspected: daylight sky,
stone ruins, grass/vines and a large open centre with platforms. It is an
overgrown constructed shrine, rather than untouched natural terrain. The
author's public world download is live and was downloaded successfully to
`extracted/terraria/arena_candidates/natural/gaia/Gaia.wld` (10,834,285 bytes,
world format 194). Original screenshot:
`extracted/terraria/arena_candidates/natural/gaia.png`.
The author supplies a `.wld`; no separate modded sidecar is supplied. Source
header and download inspection do not certify a successful current-game load.
This is a recommendation for visual review, not owner approval or an imported
Nightreign arena.
[Author's showcase and world link](https://www.reddit.com/r/Terraria/comments/c0jmcg/abandoned_shrine_of_the_arch_terrarian_boss/),
[public world download](https://www.mediafire.com/file/9tf3p8op31cm9nt/Gaia.wld/file).

Other screenshots inspected were rejected from the shortlist because they
contain dense architecture, large decorative symbols or bright artificial
rainbow walls. A candidate should be judged from its actual arena image rather
than its description alone.

The earlier **Altraxia's Infernum Arena** candidate was linked by Myra in a
Supreme Calamitas showcase. Its public download contains the original `.wld`
and `.twld`; it remains preserved for reference, not the recommended style.
[Creator credit and download](https://steamcommunity.com/sharedfiles/filedetails/?id=2976456433),
[public world archive](https://drive.google.com/file/d/1OvyH5Q7mB-qQM3S5DS3H_JojdANCe_4k/view).

Local files:
`extracted/terraria/arena_candidates/altraxia/InfernumArenaNew.zip`,
`Infernum_Arena_1_92.wld` and `Infernum_Arena_1_92.twld` in the same directory.
Metadata: world name **Infernum Arena 1.9**, 8,400 × 2,400 tiles, Expert mode,
world format **248**. This is an older world than the installed tModLoader's
format 279; it is an import/conversion candidate, not a verified drop-in save
for the current mod set.

Its modded tile/wall mappings reference CalamityMod, CalamityModMusic, InfernumMode,
CalValEX and ColoredCalRelics. Other saved references include utility mods.
These references are not a proven minimal dependency set for each selected
arena; do not require the owner to install every saved utility mod. Current
Calamity/Infernum/CalValEX files are present locally, but the old names and
assets still need comparison. ColoredCalRelics is not present in the inspected
Workshop install. Missing decorative assets may need extraction from a matching
source version or explicit replacement during import.

Using this scenery does not require selecting Infernum boss AI. Arena geometry
and the encounter's difficulty/backend remain separate choices.

The alternative **Map for Practicing Bossfights** by Little provides seven
vanilla practice arenas. Its current public Master Drunk/FTW world files were
also downloaded from the creator's linked folder and inspected: both are
format **325**, newer than the installed tModLoader. Avoid assuming that a
current vanilla download is compatible with the older modded engine.
[Practice map](https://steamcommunity.com/sharedfiles/filedetails/?id=2460794950).

No owner action is needed to obtain these candidates: the files are already local.
The next work is source-version compatibility and selecting/extracting the
arena region. The owner can optionally preview the showcase for a preferred
style. No downloaded world was placed in the owner's saves, no Workshop
subscription was changed and no source game was launched. Full loading,
geometry export and Nightreign integration remain unverified.

Receipts, hashes, inspected world headers and dependency summaries are in
`extracted/terraria/arena_candidates/candidates.json` and its adjacent folders.

### Arena export helper

Source: `tools/terraria/NightreignArenaExporter/`.
Packaged prototype:
`extracted/terraria/exporter_build/Mods/NightreignArenaExporter.tmod`.
It is **staged, not installed or enabled** in the player's mod set. Compilation
and official tModLoader packaging passed; the commands have not been tested in
a running Terraria session.

To use it when building the arena, copy the staged `.tmod` to the tModLoader
Mods folder, enable it, and load a single-player world. Its only actions are
selection and writing a new JSON snapshot; it does not edit or save the world.

1. Stand at the first corner and use `/nrarena corner1`.
2. Stand at the opposite corner and use `/nrarena corner2`.
3. Stand at the desired player entry and use `/nrarena entry`.
4. Use `/nrarena export my_arena`.

The selection uses the player's feet tile. Include the entire fight area,
floor and headroom between the two corners. Exports go to
`<tModLoader save directory>/NightreignExports/` as timestamped `.arena.json`
files. Existing exports are never overwritten. Keep the world files as well;
the snapshot does not serialize every mod's world state.

Rebuild without touching the active Mods directory:

```powershell
tools/terraria/build_exporter.ps1
```

The helper records bounds, entry, world/time/difficulty facts, mod versions,
stable tile/wall name mappings, collision classification and horizontal runs of
tile/frame/liquid/wire/paint/coating data. It rejects multiplayer export,
incomplete selections, entries outside the rectangle and selections larger
than 1,048,576 tiles. It does not import the result into Nightreign yet.

## Reusing the Hollow Knight bridge

| Existing component | Reuse and required change |
| --- | --- |
| `src/lab/arena2d.*` | Reuse side camera, plane constraints, player entry/return, controller input and Havok recenter handling. Add backend dispatch: it currently calls `hollow_knight::*` directly. |
| Native hurt receivers | Reuse the principle of real native weapon receivers feeding source health. Terraria needs its own exposed geometry, defense and damage conversion. |
| Native hazard hosts | Reuse native strike delivery so dodge, guard and deflect remain meaningful. Terraria damage must not use Hollow Knight's fixed HP-per-mask conversion. |
| 2D draw pass | Reuse world-plane rendering concepts; add Terraria atlases/draw commands, tile layers and effects. Terraria sprites are not tk2d prefabs. |
| Arena terrain | Extend source geometry handling to tiles, slopes, half blocks, platforms, liquids and dynamic changes. A visual backdrop alone is insufficient. |

## Terraria and Calamity simulation

For broad Calamity coverage, the first runtime experiment should evaluate an
**isolated tModLoader source worker**, with the exact installed package versions.
Nightreign would supply the source player position, velocity and accepted hits;
the worker would supply NPC/projectile state, collision events and rendering
data. The presentation and player remain in Nightreign. This is an architectural
proposal, not a working bridge.

Keeping the original runtime is attractive because NPC and projectile behavior
uses global Terraria state, biome/time checks, spawning, tile collision, shared
health and mod hooks. Calling a boss's `AI()` method alone does not reproduce
the complete update lifecycle. NPCs and projectiles also have custom draw and
collision hooks.
[NPC hooks](https://docs.tmodloader.net/docs/stable/class_mod_n_p_c.html),
[projectile hooks](https://docs.tmodloader.net/docs/stable/class_mod_projectile.html).

The worker experiment must prove controlled stepping, pause/reset behavior,
bounded communication latency and rendering extraction. A dedicated server
does not run all client graphics paths; draw capture may require a separate
client-side worker. Starting an independent world and streaming arbitrary
screenshots would not supply reliable native combat or synchronization.

An alternative is porting selected source bosses and supporting Terraria
systems into C++. That avoids a running source worker, but each boss's full
dependency closure needs implementation. It is plausible for a limited roster;
it is not an automatic Calamity importer. Hosting .NET inside the Nightreign DLL
would also require resolving Terraria/FNA initialization and shared process
state, so it should not be assumed to be simpler than a worker.

### Calamity specific requirements

- **Worms:** segment creation/following and `realLife` ownership must retain one
  intended health pool. Multiple native hits on separate receiver proxies must
  not accidentally multiply one weapon hit's damage.
- **Projectiles and lasers:** use source shapes and damage windows. Hundreds of
  bullets cannot each require a full Nightreign character. Investigate pooled
  native hazard hosts with source collision queries.
- **Difficulty and environment:** keep Normal/Expert/Master and
  Revengeance/Death as explicit encounter settings. Reproduce required biome,
  time and progression state; do not indiscriminately enable every biome flag.
- **Authored boss arenas:** some encounters create additional boundaries or
  enforce safe areas. The player's imported arena must coexist with those
  source mechanics. Supreme Calamitas is an example that requires explicit
  handling, not just a sprite and health bar.
- **Movement:** late Calamity attacks are designed around flight and dashes.
  Decide arena-only mobility before calling those fights playable. The existing
  arena supports bounded jump scaling, but that does not implement Terraria
  wings, grappling or sustained flight.
- **Presentation:** preserve telegraphs, afterimages, additive effects, sound
  and custom rendering rather than treating all effects as optional decoration.

The inspected Desert Scourge code demonstrates biome/difficulty checks,
segments and projectile spawning; Supreme Calamitas demonstrates why safe
regions, summoned actors and projectile phases belong to the encounter graph.
The public examples are an older source snapshot; implementation must follow
the matching local version.
[Desert Scourge source](https://github.com/CalamityTeam/CalamityModPublic/blob/1a8cebd27ec5615316b78f71973446b5528d2b78/NPCs/DesertScourge/DesertScourgeHead.cs),
[Supreme Calamitas source](https://github.com/CalamityTeam/CalamityModPublic/blob/1a8cebd27ec5615316b78f71973446b5528d2b78/NPCs/SupremeCalamitas/SupremeCalamitas.cs).

## Practical implementation order

1. Export the owner's arena; build an atlas/tile renderer and collision preview.
2. Add a generic arena backend interface while retaining existing HK behavior.
3. Prove one source NPC moving in sync with the Nightreign player, then one
   native incoming and outgoing hit. Verify pause, death and return cleanup.
4. Complete a simple vanilla boss, then a projectile-heavy boss and a segmented
   worm. This tests the systems before making a large roster commitment.
5. Add a contained Calamity encounter, followed by a worm such as Desert Scourge.
   Treat Devourer of Gods and Supreme Calamitas as later stress cases for
   mobility, segments, projectiles, extra actors and rendering.

Arena conversion is a tractable first milestone. A convincing selected boss is
feasible after the source-runtime bridge is proven. Complete Calamity coverage
is a substantial new runtime project; the current HK implementation removes
some integration work but does not provide Terraria's gameplay systems.

## Evidence and verification

- `tools/terraria/source_inventory.py`: read-only `.tmod` metadata/index and
  world-format inventory. Output: `extracted/terraria/source_inventory.json`.
- `extracted/terraria/research/`: pinned public source metadata, source findings
  and local assembly inspection. Source assemblies/assets stay local.
- Export helper builds with zero warnings/errors against installed tModLoader
  and packages through its official build command into an isolated save folder.
- Five binary-index parser checks pass. No source game gameplay session was
  launched and no arena command was exercised in game.
