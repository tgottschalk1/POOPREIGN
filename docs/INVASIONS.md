# Runtime invasions

Create and edit invasions in `docs/Nightreign_Invasions.xlsx`. The runtime makes
chance checks during daytime gameplay, using saved randomness independent of
the map seed. Returning to the same map seed does not prescribe its invasions.

## Author an invasion

1. Open `Edit Invasions.bat`, or open the workbook directly.
2. Add a row in **Invasions**. Choose a unique Short ID such as `goblin_ambush`,
   a name, days, loop range, relative weight, repeat limit and cooldown.
3. Add enemies in **Waves**, using that Short ID. Choose an enemy from the
   dropdown and give its count. Repeat a wave number for simultaneous enemies;
   increment it for reinforcements after the previous wave is cleared.
4. Keep unfinished ideas as **DRAFT**. When the recipe is complete, set
   **Status = READY** and **Enabled = Yes**.
5. Save and close Excel, then run `Apply Invasions.bat`. Errors identify fields
   to fix. An invalid recipe does not replace the compiled runtime file.

The shipped Pillager example is a disabled draft. It supplies a two-wave editing
example without introducing an automatic encounter. **Enemy Reference** lists
the source roster and explains held actors. Source-owned helpers, later phases,
unavailable imports, Nightlord bodies and fights requiring special adapters are
not independent invasion choices.

Use **Mechanics notes**, **Reward notes**, and **Notes** to record ideas in plain
language. These fields are preserved; they do not implement mechanics, change
enemy stats or grant additional rewards. Source combat remains the actor's own.

## Scheduling

**Schedule** controls the interval and chance per check. Rules are selected by
day and minimum loop: the highest applicable loop rule wins. A loop is one full
three-day expedition followed by Continue. The starting schedule is:

| Day | Loops | Check interval | Base chance per check |
|---|---|---|---|
| 1 | 1 to 3 | 4 to 5 gameplay minutes | 15% |
| 2 | 1 to 3 | 3 to 4 gameplay minutes | 25% |
| 1 | 4 onward | 2.5 to 3.5 gameplay minutes | 30% |
| 2 | 4 onward | 2 to 3 gameplay minutes | 35% |

**Settings** controls the opening grace, chance cap, failed-check bonus, global
cooldown, daily/expedition event limits, and conservative wave actor budget.
The default failed-check bonus adds five percentage points after a failed roll,
up to a 65% cap; starting an invasion resets the bonus. A relative invasion
weight is used only after the overall chance check succeeds.

Checks defer while an invasion or known native special event is active, near a
native boss, during loading/death, after the late-day cutoff, or when grounded
spawn positions cannot be found. Opening F1, an active developer fight, or 2D
mode suspends checks; closing F1 resumes them. There are no catch-up bursts after a blocked interval. Night
transitions, death, leaving the invasion area and timeouts interrupt active
invasions and cancel their remaining actors without counting a victory.

## Runtime support

The first adapter supports **solo custom enemy waves**. It requires native
single-player state; debug-created actors are not a proven replicated co-op
adapter. Co-op remains blocked. Original seeded vanilla events and Shifting
Earth selection remain separate; this system does not rewrite their tables.

Every wave waits for actual observed deaths of its required source members,
including registered phases and companions. An absent or unloaded live body
does not clear a wave. Completed families release their debug slots. One
aggregate health bar covers the current wave and excludes future waves.

Placement uses visible scene-depth ground probes or the existing test-ground
navigation mesh. It requires limited height variation and defers without a
ground result. This is not a native wall-clearance sweep; terrain placement and
the native single-player state gate still require gameplay verification.

Runtime state is `state/invasions.json`: the random stream, check outcome,
timers, occurrence counts and active-event receipt. A process restart interrupts
an active debug invasion rather than recreating it or granting completion.
The scheduler checkpoints a successful selection before issuing spawn requests.
Definitions reload automatically while idle; F1 **Invasions** has status,
reload, stop and developer check controls. A developer check still obeys chance
and eligibility; it does not force an event.

## Files and checks

- Authoring source: `data/poopreign/invasions.json`.
- Compiled definitions: `data/poopreign/invasions_runtime.json`.
- Workbook helper: `tools/poopreign/invasions.py` (`export`, `import`, `compile`,
  `apply`, `validate`). Existing workbook export requires `--refresh`, which
  imports edits and backs up the workbook first.
- Scheduler: `src/poopreign/event_director.*`.
- Live adapter: `src/poopreign/invasion_runtime.*` and the existing lab actor
  creation/controller path. Actor choreography shares the tested graph runner
  with Boss Lab previews, using an isolated invasion namespace and instance.
- Backups of authoring/runtime changes: `backups/invasions/`.
- Runtime diagnostics: `logs/bosslab.log`, prefix `invasions:`.

Validation commands:

```powershell
tools/.venv/Scripts/python.exe tools/poopreign/invasions.py validate
tools/.venv/Scripts/python.exe -m unittest discover -s tests -p test_invasions.py
build/RelWithDebInfo/EventDirectorTests.exe C:/GameMashups/NightreignBossMashup
```

Applying the workbook changes data only; it does not rebuild or install a DLL,
rewrite native encounter assets, or alter the existing imported weapon work.

## Invasions of the endless run (Daybreak addon)

A second, separate system for the endless run. It is on only where
`data/poopreign/invasions_active.json` exists, and only the addon ships that
file; without it everything above works as before.

- Authoring source: `data/poopreign/invasions_run.json`. After an edit run
  `tools/.venv/Scripts/python.exe tools/daybreak/invasion_stream.py`, then
  assemble the addon. If units were added or removed, run
  `encounters_stream.py` too: its coverage check reads the same file.
- Rules: `src/poopreign/raid_director.*` (no game code, tested by
  `RaidDirectorTests <repo>`, which also prints a simulated 3 hour run).
- Live side: `src/poopreign/raid_runtime.*`, handed over to by
  `invasion_runtime.cpp`. State: `state/endless_invasions.json`.
- Never starts: at night, on the Nightlord's day, with other players, while
  loading or dead, in the Great Hollow (`poopreign::InGreatHollow()`), during a
  native raid event, or within 25 m of a boss. It then waits; a check is not lost.

### Curves

`[[c, value], ...]` is read at `RunProgress.coefficient` (1 at the start, about
3 after loop 1, 6 after loop 2, 9 after loop 3, 14 after loop 4), straight
lines between the points, held past the ends. A plain number is constant.

### `pressure`

| Field | Meaning |
|---|---|
| `first_check_s` | play time before the first check of a run |
| `interval_s`, `chance` | time between checks, chance of each (0 to 1) |
| `miss_bonus` | added to the chance after every failed check |
| `cooldown_s` | quiet time after an invasion has started |
| `max_active` | invasions at once |
| `body_budget` | performance limit: all bodies of invasions, ships included, and other DLL-made actors |
| `min_bodies` | smaller squads do not start |
| `leash_m`, `leash_s` | leaving the last invaders behind ends it, no reward |
| `corpse_s` | time until a body is removed |

### One entry of `invasions`

| Field | Meaning |
|---|---|
| `id`, `name`, `enabled`, `weight`, `cooldown_s` | identity; share among the invasions; own cooldown |
| `warning` | `title`, `text`, `seconds` on screen, `sound` (a WAV below the addon folder), `lead_s` before the first arrival |
| `defeated` | text when it is beaten |
| `arrival` | `kind` `ground` (`waves`, `wave_gap_s`) or `transport` (`count` ships, `stagger_s`, `transports`); `distance_m` from the player |
| `arrival.transports[]` | `id`, `from`, `weight`, `capacity` in slots, `drop_at_s` and `gone_at_s` after the ship appears, `drop_height_m`, `drop_radius_m`, `drop_gap_s` |
| `credits`, `bodies` | budget to buy units with, and the most units |
| `units[]` | `id` (any spawnable registry id), `cost`, `from` (earliest coefficient), `weight`, `max` at once, `slots` in a ship, `hp` (loop scaling comes on top) |
| `reward` | `quality` (0 to 1) and number of `drops`, if at least `min_killed` of the units were killed |
| `timeout_s` | gives up after this long |

With many credits left per free place the cheapest units are skipped, so late
squads get heavier instead of only larger. Runes are 80 per cost point.

A new ground invasion needs only a new entry. A new transport also needs a
model whose flight is baked into its clips: `flight` in `data/hd2_roster.json`
(see `dropship`), because a character moved through the air is thrown around by
the physics.

Test in game: F1, Boss Lab, tab Invasions, or `invasions force automatons` /
`invasions force pillagers` in the command file. Placement, budget and the
"never starts" list still count.
