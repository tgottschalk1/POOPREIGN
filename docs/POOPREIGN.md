# POOPREIGN - the gamemode

**Current implementation (2026-10-20):** see [Native encounter replacement](POOPREIGN_NATIVE_REPLACEMENT.md).
It supersedes the additive/spatial takeover prototypes below. Map/event packages now own encounter actors and
progression; source controllers adopt the native actors. Night choices are prepared with the game closed.
Read `POOPREIGN_PROGRESS.md` for actual gameplay evidence and remaining limitations.

POOPREIGN turns Nightreign's expedition into an endless roguelike: every three-day cycle draws its Nightlord, its two
night bosses, its field bosses, its POI enemy sets and its roaming groups from configurable pools, and every loop
draws harder ones. Boss Lab (F1 -> "Boss Lab (developer tools)") stays the developer tool for testing imported
characters. Progress / what is verified: `POOPREIGN_PROGRESS.md`.

## How it works (the pieces)

| Piece | Where | What it does |
|---|---|---|
| Content registry | `src/poopreign/content.*`, `data/poopreign/pools/*.json` | every enemy / boss / group / encounter / Nightlord as one entry format |
| Difficulty curves | `src/poopreign/curves.*`, `data/poopreign/curves.json` | one independent curve per scaling dimension + hard performance budgets |
| Selection | `src/poopreign/selector.*` | deterministic per-purpose random streams, weighted + difficulty-biased picks |
| Loop planner | `src/poopreign/planner.*`, `data/poopreign/map_m60.json` | everything one loop contains, decided up front (a pure function, unit-tested) |
| Run state | `src/poopreign/run_state.*`, `state/poopreign_run.json` | loop, phase, seed, plan, history, player progression; survives restarts |
| Game integration | `src/poopreign/game.*` | applies the plan to the game's own expedition tables, tracks the phases, the Continue / Conclude decision |
| Live params | `src/game/params.*`, `data/poopreign/params.json` | finds + verifies the regulation tables in memory, writes rows, restores vanilla |
| Character census | `src/game/chars.*`, `data/poopreign/npc_roles.json` | every live character with its NpcParam: what the expedition really spawned, where the run is |

POOPREIGN supports **Limveld only**. The Nightlord pool/planner allow native menu rows 0..7 and 10..16; DLC and random
expeditions are excluded. Great Hollow attach points are omitted from the planner. Both ordinary and chaos weights
of the ten Great Hollow MapPatternSet variants are disabled by `data/poopreign/limveld_amendments.json`, installed
statically as well as set at runtime because the engine caches the map table at boot. Secret menu behavior is retained.

Generated data (re-run after a game patch): `tools/poopreign/export_vanilla.py` (vanilla pools + map context),
`tools/poopreign/gen_params.py` (param layouts / fingerprints), `tools/poopreign/export_roles.py` (NpcParam roles).

### The game's own expedition structure (what POOPREIGN rewrites)

Verified by reading the regulation and by expeditions with the rewritten tables (field bosses on the map = the plan):

- `NightBossMenuParam`: one row per Nightlord expedition (+ row 100, The Deep of Night).
- `MapPatternSet`: per Nightlord x map variant (standard, Shifting Earth, DLC). `night1BossModifier1..16` /
  `night2BossModifier1..16` are the night boss candidates (ids 400-449, 11000+).
- `LotResultSmallBaseAndSpot`: 520 precomputed patterns. Each row places a small-base piece (`smallBaseMapId`: a POI
  tile, a field boss / castle / night horde encounter piece) with an enemy `variationId` at an attach point.
- `SmallBaseMapVariationParam`: the pieces (`Field Boss - X`, `Basement Boss - X`, `Night Boss - X`...).
- `SmallBaseAndSpotAttachPoint`: the attach points with world positions. The DLC map repeats every point at id + 2000:
  `map_m60.json` merges them into one physical slot with `aliases`.

POOPREIGN never moves geometry. A POI keeps its tile and gets a new enemy set valid for that tile. A field boss slot gets
any field boss piece the game accepts there. The validity rules come from the game itself: only combinations some
vanilla pattern uses (`map_m60.json` `pieces`).

## Adding content

All content lives in `data/poopreign/pools/*.json` (every file is read; `overrides.json` last). One entry:

```json
{
  "id": "valheim.field.troll_pair",          // unique; reusing an id in a later file overrides only the given fields
  "name": "Two Valheim Trolls",
  "source": "Valheim",
  "pools": ["field_boss"],                    // nightlord | night1 | night2 | poi | roaming | field_boss (any number)
  "difficulty": 6,                            // the rating (any number scale; 1-10 is the convention)
  "weight": 100,                              // relative chance among equally fitting entries
  "min_loop": 2, "max_loop": null,            // loop window (optional)
  "locations": ["field_boss"],                // allowed attach point types (optional = anywhere in its pools)
  "size": "large", "flags": ["flying"],       // arena / spawn requirements (optional)
  "elite_capable": true,                      // may be rolled elite (optional, default true)
  "enabled": true,
  "spawn": {"type": "registry", "actors": [{"id": "valheim.troll", "count": 1, "offset": [-4, 0]},
                                           {"id": "valheim.troll_log", "count": 1, "offset": [4, 0]}]},
  "settings": {}                              // passed through to the encounter (optional)
}
```

`spawn.type`:

| type | fields | meaning |
|---|---|---|
| `nightlord` | `menu_row` | a NightBossMenuParam Nightlord |
| `night_boss` | `modifier` | a vanilla night boss id (MapPatternSet candidates) |
| `vanilla_piece` | `small_base_map` | a vanilla encounter piece (field boss, night horde) |
| `vanilla_variation` | `small_base_map`, `variation` | a vanilla POI enemy set (that tile only) |
| `registry` | `actors` or `stages` | DLL-spawned Boss Lab registry characters (imported or vanilla NpcParam entries) |

Multi-stage encounters (waves, a group then a boss): `"stages": [{"actors": [...], "trigger": "start"},
{"actors": [...], "trigger": "previous_cleared", "delay_s": 3}]` (triggers: `start`, `previous_cleared`, `previous_half`,
`delay`).

"Add these 20 bosses to the field boss pool with these ratings" = 20 entries like the one above in a new file (e.g.
`pools/imported_field.json`); nothing else changes. Changing a vanilla entry (rating, weight, loop window, disabling it)
is an `overrides.json` entry with the same id and only those fields. `pools/examples_imported.json` has disabled examples
(a duo, a wave encounter, a patrol, a flying boss with a loop window).

Every vanilla rating is a **placeholder** (`"rating": "placeholder"`): night 1 bosses 3, night 2 bosses 6, field bosses 4,
POI sets 3, hordes 4, Nightlords 7, Everdark Sovereigns 9 (from loop 2). Rate them in `overrides.json`.

## Difficulty rating and selection

A rating is not a stat multiplier. Harder loops pick naturally harder entries; stats stay as authored
(`stat_scale` exists as an optional curve, flat 1.0).

Weight of an eligible entry in loop L:

    weight x (floor + (1 - floor) x exp(-((rating - target) / spread)^2 / 2)) x repeat x duplicate

- `target = target_difficulty(L)`, `spread = difficulty_spread(L)`, `floor = easy_floor(L)` (curves). The bell centres
  on the target: early loops on easy ratings, later loops on hard ones. The floor keeps every eligible entry possible,
  so easy entries never vanish.
- `repeat` = `selection.repeat_penalty` when the entry was this pool's pick in the previous loop.
- `duplicate` = `selection.duplicate_penalty` for a field boss / group already placed this loop.
- Eligibility: in the pool, enabled, inside its loop window, allowed at the location, valid for the slot (vanilla piece
  / tile compatibility).

Measured with the unit test's 1-10 rated pool (default curves, 400 seeds): mean field boss rating 3.9 (loop 1), 4.8
(3), 6.4 (6), 7.4 (12), and easy (<= 2) picks still occur at loop 12.

**Per-pool curves (the workbook encounters).** When `target_difficulty.<pool>` exists in `curves.json`, that pool uses
its own target, spread and floor (`difficulty_spread.<pool>`, `easy_floor.<pool>`). The pools with their own curves are
night1, night2, field_boss, poi and roaming. With `kernel_laplace` (on), the kernel is the owner's formula:

    floor + (1 - floor) x exp(-|rating - target| / spread)

The exponent is capped at 60, so no weight underflows to zero. The floor stays above zero, so the hardest eligible
encounter is possible on loop 1. Ratings above 10 are used as given; they are never clamped.

Every pool's exact probabilities at loops 1 / 2 / 3 / 5 / 8 are generated into `docs/POOPREIGN_DISTRIBUTIONS.md` by:

    build/RelWithDebInfo/PoopreignTests.exe . --distribution docs/POOPREIGN_DISTRIBUTIONS.md

The same run checks that only IMPLEMENTED entries are eligible, that the hardest entry is possible on loop 1 and gets
likelier, that easy entries stay possible, and that night 1 and night 2 picks stay in their own pools.

Every decision draws from its own stream `Rng(run seed, loop, purpose)`. Night 1, Night 2, the Nightlord, field bosses,
POIs and hordes are independent. The only link: Night 2 never repeats Night 1's boss (`avoid_same_night_boss`). The
same seed always reproduces the same loop.

## Loop scaling (`data/poopreign/curves.json`)

Each curve is `{"points": [[loop, value], ...], "after": "clamp" | "linear" | "soft", "min", "max"}`: linear between
points, then held (clamp), extended (linear) or levelling off toward `max` (soft).

| curve | default | effect |
|---|---|---|
| `target_difficulty` | 2.5 -> 4.5 (3) -> 7 (6) -> 8.5 (10), soft to 10 | where selection centres |
| `difficulty_spread` | 1.5 -> 2.0 | bell width |
| `easy_floor` | 0.05 -> 0.03 | minimum share of every eligible entry |
| `enemy_quantity` | 1.0 -> 1.6 (5) -> 2.2 (10), soft to 3 | DLL-spawned group sizes |
| `poi_extra_groups` | 0 -> 1 (2) -> 2 (6) | extra DLL groups per POI |
| `roaming_interval_s` | 300 -> 150 (5) -> 90 (10), min 60 | roaming spawn interval |
| `roaming_max_active` | 1 -> 3 (4) -> 6 (10) | roaming groups alive |
| `field_boss_extra` | 0 -> 1 (3) -> 3 (6) -> 6 (10) | field bosses beyond the map's own slots |
| `elite_chance` | 0 -> 0.03 (2) -> 0.12 (6) -> 0.25 (12), soft to 0.35 | elite roll per elite-capable pick (slow, capped) |
| `stat_scale` | 1.0 | optional flat multiplier |

Priorities as asked: quantity (`enemy_quantity`, `poi_extra_groups`, roaming) and field bosses grow first, harder
picks follow `target_difficulty`, elites grow slowly to a cap. `config.json` `performance` sets hard budgets
(`max_dll_actors`, `max_roaming_groups`, `max_extra_field_bosses`, `max_poi_extra_groups`). Past them, loops get harder
only through harder picks.

## Design-workbook encounters (`spawn.type: "encounter"`)

The owner's workbook (`docs/Poopreign_Encounter_Ratings_and_Enemy_Groups_v8 (1).xlsx`) is the design source. It is read
by hand into `tools/poopreign/encounter_specs.py`. `tools/poopreign/build_encounters.py` checks every approved row
against the registry and writes:

- `data/poopreign/pools/encounters.json`;
- `data/poopreign/encounter_status.json`;
- the dependency report `docs/POOPREIGN_ENCOUNTER_STATUS.md`.

Statuses:

- `IMPLEMENTED`: every actor is registered and usable. Only these can be selected.
- `PENDING_DEPENDENCIES`: an actor or mechanic is missing. The full composition is kept.
- `PENDING_VERIFICATION`: a DS1 `PARTIAL` actor.
- `PENDING_DESIGN`: a wave is named without its count.

Re-run the builder after every import.

An encounter is a list of stages, run by the encounter director (`src/poopreign/director.*`). The director is
game-independent and unit-tested against a simulated world:

| Stage field | Meaning |
|---|---|
| `actors` | registry ids with exact counts, spawned together (spiral spacing 3.5 m, never stacked) |
| `trigger` | `start` (with the previous stage), `previous_cleared`, `health_below` (`of`, `fraction`; default: the previous stage's first actor at half health), `delay` |
| `phase` | `pre_boss` stages run first; `main` stages wait until the pre-boss waves are cleared |
| `branches` | `on_death`: every death of `parent` spawns `spawn` where it fell (Fat Cuck Nesting Doll: 1 -> 2 -> 4) |
| `repeat` / `intermission` | the same wave N times, each after the previous is cleared; between waves one random eligible, non-meta boss encounter runs to completion |
| `staggered` | entrances one after another (3 s; the design gives no spacing) |
| `roster` / `batch` | gauntlet over the whole roster (Performance Test); **not run by the director yet**, and the entry is pending anyway |

Victory comes when every stage, wave, branch and intermission is done and nothing of the run is alive. An encounter
with `health_bar` (POI minibosses), or any night / field / intermission run, shows one shared bar named after it, summed
over every actor it spawned. Plain groups (Crystal Guardians, Stone Formation, Black Knight's Retinue) have no bar.

Actors keep their registry behaviour as lab world actors (`src/lab/lab.cpp`):

- a phase successor rises where the fallen phase lies, counted as alive until it has spawned;
- registry companions come along;
- controller summons join the same group (Boss Lab caps: 4 summons, Minecraft 8, Valheim 16).

World actors now acquire the player locally: `config.json` `encounters.world_aggro_range_m` caps acquisition at 30 m
(Minecraft follow_range and Valheim viewRange may shorten it). Damage wakes an actor from farther away; aggro persists
while nearby and is forgotten after a 10 s escape beyond the chase range. Height bounds prevent acquisition across
large vertical gaps. This open-world gate is applied before source controllers; it is not an exact recreation of all
source visibility/stealth senses. Actual night takeovers remain arena fights. Regular Boss Lab targeting is unchanged.

Where encounters run in an expedition (`src/poopreign/game.cpp`):

- **Night 1 / Night 2** (pools `night1` / `night2`, separate curves): the game spawns its own night boss at the arena.
  A DLL pick takes the fight over: the vanilla boss is moved 60 m below, kept alive, and the encounter starts at its
  position. When the encounter is won, the vanilla boss is killed, so the game's own night-end flow runs. The vanilla
  night entries are disabled: MapPatternSet is copied at boot, so runtime writes do not choose night bosses.
- **Field bosses** (pool `field_boss`): attach-point positions are tile-local and cannot be matched to live positions.
  Each vanilla field boss met within 100 m is therefore decided once. With the plan's share of DLL picks, it is taken
  over by the next planned DLL pick (same hide / kill-on-victory flow, so its reward drops); otherwise it stays.
- **POIs** (pool `poi`): every 80 m cell where the game placed ordinary enemies 40-110 m from the player is rolled once
  per expedition against `poi_encounter_chance`. On success, the plan's next extra POI pick (otherwise a fresh weighted
  pick) runs there, next to the camp's own enemies. At most 2 POI encounters run at once.
- **Roaming** (pool `roaming`): every `roaming_interval_s`, while fewer than `roaming_max_active` roaming encounters run,
  one appears 50-120 m from the player at a spot where the game placed an ordinary enemy.

POI, field and roaming encounters wait for the 90 s landing baseline to settle; their timers reset at landing. POIs
then wait the normal 15 s scan timer. Night-boss-class actors in the first census/grace are remembered by instance and
excluded as day events. The real night begins only with a fresh nearby actor from Day1/Day2; disappearance alone does
not prove death. A DLL-owned night advances after director victory, with held paired participants defeated together.

Counts are exact everywhere. An encounter that does not fit `max_dll_actors` is not picked; it is never shrunk.

## Loops, phases and the decision

Phases (tracked from the census, `data/poopreign/npc_roles.json`): `roundtable` -> `day1` -> `night1` (a night boss
appears) -> `day2` (it died) -> `night2` -> `day3` -> `nightlord` (a Nightlord appears) -> `decision` (it died).

At `decision` the overlay shows "CONTINUE / CONCLUDE" (F1 opens the buttons). `multiplayer.decision_policy: "host"`: the
host's choice applies to the whole group (the host's DLL plans and applies; every player needs the same POOPREIGN
data).

- CONTINUE: loop + 1, a new plan (new secret Nightlord, new night bosses, harder curves) written into the tables.
- CONCLUDE: the run ends; the next embark starts a new run.

Returning to the hold before the Nightlord falls = the expedition failed: the run ends and a new one starts. See
`POOPREIGN_PROGRESS.md` for what the prototype's Continue does with the expedition and what is not done yet.

## Levels past 15 (`config.json` `leveling`)

The run state keeps each player's level. Past the vanilla cap:

    cost(L -> L+1) = base x growth^(L - 15) x (1 + linear x (L - 15))

with `base` 0 = the game's own 14 -> 15 cost x growth. Stats keep each hero's own HeroStatusParam level 12 -> 15 slope
x `stat_scale`: `tools/poopreign/gen_levels.py` appends two keyframes per hero (rows hero x 10000 + 4 / + 5:
where the first stat reaches the table's limit of 127, and level `keyframe_level` = 99) through the regulation build.
The engine side of the uncapped level is in `POOPREIGN_PROGRESS.md`.

## Developer options (`config.json` `dev`)

- `fast_days`: the circle timeline (PlayAreaCreateCommonParam row 0: first circle start / end, second circle start)
  moved earlier in the in-game day so a whole loop can be played in minutes. Off by default.

## Testing

**Current owner policy: no agent testing, including offline checks.** The commands below document available tools;
do not execute them without a new explicit request. The owner does the gameplay testing.

- `build/RelWithDebInfo/PoopreignTests.exe <repo>` (CTest `poopreign_engine`): data loads; determinism; independence;
  vanilla compatibility; difficulty trend; easy floor; budgets; level costs; run state.
- `tools/poopreign_session.sh`: launch into the Roundtable Hold. `tools/poopreign_expedition.sh`: commence a solo
  expedition and take a census. `tools/poopreign/check_census.py`: field bosses on the map vs the plan.
  `tools/poopreign/watch_night.py`: wait for a night boss.
- Lab command file (`logs/lab_cmd.txt`): `poopreign newrun | continue | conclude | defeated | reapply | restore |
  toggle | census`.
