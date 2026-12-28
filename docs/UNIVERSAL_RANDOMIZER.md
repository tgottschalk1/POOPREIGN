# Universal enemy and boss randomizer

**Current installation, 2026-11-09:** coherent daytime POI/castle themes are
installed on seed **201030**, with vanilla compositions in the pools. Existing
Night fights/Nightlord remain unchanged; Shifting Earth and changed-world maps
are vanilla. Use [WORLD_ENEMY_SPAWNING.md](WORLD_ENEMY_SPAWNING.md) and
`tools/poopreign/build_world_spawns.py --install` for the current regeneration
workflow. The historical full-universal rebuild below also changes nights and
does not preserve this daytime-only scope. Launch preflight passes; no gameplay
test was run for this migration.

**2026-11-01 prepared change:** [SPAWN_DIFFICULTY.md](SPAWN_DIFFICULTY.md) and
[Nightreign_Spawn_Difficulty.xlsx](Nightreign_Spawn_Difficulty.xlsx) define the new
source-progression/location policy. Compiler source now consumes those ratings
instead of uniform draws, but the change is **not tested or installed**. The
installed package described below still uses the previous choices. A future
rebuild must omit the old forced Night 1 Wither pick, which is outside its new
band. Do not run the rebuild/check instructions during this setup-only task.

Installed offline package: **seed 201030**, **Night 1 Wither**, **Night 2 Mithrix**.
Launch with `tools\launch_bosslab.bat` and start a solo expedition. The installed
package needs no rebuild to play.

Universal mode gives each eligible encounter equal weight within its role:
enemies replace enemies, bosses replace boss slots. Phases and companions form
one encounter. Pools contain 213 enemy / 219 boss encounters, with 218 eligible
for each Night pool. Imported/native entries share the pools; workbook difficulty
weights do not apply. Some scripted single-body slots require compatible entries.

After the owner's boss-density report, native classification also checks combat
correction tiers: elite/boss variants (7740-7769) cannot enter the normal-enemy
pool. Major-boss models remain boss-only across weaker/staged variants. Ordinary
elite placements do not become boss slots solely because of their stat tier;
boss destinations follow the authored encounter/placement contracts.

Choices are baked into maps. Continue/new expeditions do not reroll the package.
Use a different seed and rebuild the package for different choices. With the
prepared rating policy, forced Night arguments must also fit the destination band.

## Night sequence (2026-11-01)

Each Night arena now follows the native contract (common events 90055000 / 90055001 /
90065910) instead of spawning the boss at 23:00:

1. 23:00 inside the circle (or 23:59 anywhere): the native wave sound plays and every
   pre-boss wave placement (MSB group `xxxx5200`) spawns one random ordinary-enemy
   encounter. Wave picks are enemy-pool draws, separate for Night 1 and Night 2.
2. The boss gate opens at 23:59 once the wave is cleared **or** 120 s after it spawned.
3. The boss arrives like a native Night boss: effect 690050 on each root member, 2.5 s,
   the arena's own arrival effect (90065910 X16: 690046-690048; 690047 where the arena
   has none), 4 s, then the boss appears. Not replayed when a spawned boss reloads.

Plan records: category `night_wave` (an enemy slot even where the native wave used
boss-range models such as Gladius's hounds). A map whose event budget cannot hold the
wave keeps the old 23:00 boss start and is listed in `night_wave_fallbacks` (seed
201030: none). `native_replacement.night_pre_boss_wave: false` in config.json turns
waves off. The arrival uses dummy poly 900, as native; an imported model without it
falls back to its root (not yet seen in game).

## Phases

Only a fight's first phase is a lottery entry. Registry successors (`*_phase2`, Isshin
P2/P3, Tomoe, ...) are excluded even when their first phase cannot load. Native Night
contracts were checked: the pooled native bodies are first phases (e.g. King of the
Storm `c7910` arrives first; its `c7900` successor is not pooled). Isshin, the Sword
Saint stays its own fight (registry roster), not Genichiro's later phase.

## Custom Night bosses from the workbook (prepared, none enabled)

`data/poopreign/config.json` → `universal.custom_night_bosses` (`enabled: false`,
`include: []`). When the updated workbook arrives:

1. Update `tools/poopreign/encounter_specs.py` (`NIGHT`) to the new Night Bosses sheet.
2. `tools/.venv/Scripts/python.exe tools/poopreign/build_encounters.py --workbook "<new.xlsx>"`
   (every approved row must have a spec; status report in `docs/POOPREIGN_ENCOUNTER_STATUS.md`).
3. Set `enabled: true` and list the approved ids in `include` (e.g. `"night.the_ape_convention"`,
   or `"*"` for every IMPLEMENTED row), then rebuild the package (below).

Each allowed design is one weight-1 entry (`custom.night.*`) in its Night 1/2 pool only;
it never fills field/POI boss slots. Rows the adapter cannot run (branches, repeats,
2D arenas) are listed in the report's exclusions.

## Scaling

Edit `data/scaling.json` for final HP/attack multipliers by game or character.
Initial calibration preserves authored effective balance and replaces inherited
role correction once. Granny's effective HP is explicitly 46,134. Source-unit
conversion constants also live there and apply on per-character rebuilds;
final multipliers need only the regulation/package cycle below.

Native effects supply day/area/party context. Shared Minecraft/Valheim impact
hosts inherit their attacking actor's stat effects per hit. Day 1 melee/projectile
checks passed; Day 2/Night/party 2/3 still need gameplay calibration.

## Rebuild or change seed

Close Nightreign first; verify with `tasklist`. After a scaling change, run in
project root:

```powershell
tools/.venv/Scripts/python.exe tools/poopreign/native_encounters.py --uninstall
tools/.venv/Scripts/python.exe tools/convert/build_sekiro_regulation.py --install
tools/.venv/Scripts/python.exe tools/poopreign/native_encounters.py --mode universal --seed 201030 --force-night2 night.mithrix_king_of_nothing --install
tools/.venv/Scripts/python.exe tools/poopreign/validate_native_package.py
```

For a seed-only change, uninstall and regenerate/install the package; the middle
regulation rebuild is unnecessary. Include it when scaling/specifications changed:
otherwise stale HP/damage survives. Keep only in-band force arguments; the old
Night 1 Wither force is outside the prepared band. `--uninstall` restores the regulation/overrides that preceded the package;
do not manually delete installed files or its rollback journal.

## Coverage and limits

243 maps / 5,783 encounter records. Independent reconciliation finds 6,130 of
6,455 source hostile parts replaced, with zero uncovered in supported expedition
maps. The other 325 remain in explicitly unsupported special maps, including
native Nightlord arenas and map-event scenes. Unsafe native encounter contracts
have explicit exclusions. Details: `data/poopreign/universal_report.json`.

Offline-only: multiplayer synchronization is not supplied or verified. Broad
coverage does not mean every encounter was individually playtested. Evidence and
remaining checks: [UNIVERSAL_RANDOMIZER_PROGRESS.md](UNIVERSAL_RANDOMIZER_PROGRESS.md).
