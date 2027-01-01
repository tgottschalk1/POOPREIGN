# Native encounter replacement (2026-10-20)

Current feedback repair status and live evidence:
[Night 1 feedback fixes](POOPREIGN_NIGHT1_FEEDBACK_FIXES.md) and
`POOPREIGN_PROGRESS.md`. Counts and verification below are dated snapshots.

This supersedes the spatial takeover/holding implementation in
`POOPREIGN_EXPEDITION_REWORK.md`. The owner authorized agent gameplay and offline
testing again on 2026-10-20. Tests run only through the offline me3 profile and
its separate `BossLab.sl2` save.

## Ownership

`tools/poopreign/native_encounters.py` compiles workbook groups into native MSB
placements and EMEVD events. Original participants are removed before map
creation. The DLL adopts those native actors to supply their existing source
controllers; it does not spawn a second encounter, move native enemies below
the map, or kill original proxies to release rewards. Source-controller summons
and the shared projectile impact host retain their existing helper path.

Native events own activation, required deaths, phase entrances, the native boss
HUD, POI completion and grace/reward flags. Member death requires both backread
and zero HP after a positive-HP activation sample; an unloaded or never-spawned
actor cannot clear an encounter. Imported scripted actors can reach zero HP
without setting the engine's separate life-state bit.
Phase successors are reserved native actors, enabled after their predecessor's
death and transition delay. The native HUD replaces the expedition ImGui bar.

Imported Night assignments are baked before map creation. The package covers
all 35 inspected dedicated `90055000` Night arena contracts, including seven
m52 pieces missed by the initial compiler's map-number filter. The game retains
its native arena selection; those arenas contain the selected workbook fights.
Attempts to force arena modifiers through MapPatternSet did not reliably select
the requested templates and were removed. Night 2 additionally waits for native
Day 1 completion flag 7505; knowing its arena assignment at landing is
insufficient to activate it. Final encounter deaths release 7502 / 7507 through
EMEVD, never through census inference.

## Build, install and restore

Close Nightreign before every package change. Rebuild NrTool after C# changes.

```powershell
tools/.venv/Scripts/python.exe tools/poopreign/native_encounters.py --seed 201020 --force-night1 night.guardian_ape --force-night2 night.isshin_the_sword_saint --install
tools/.venv/Scripts/python.exe tools/poopreign/native_encounters.py --uninstall
```

Without `--install`, the command stages outputs under ignored
`extracted/poopreign/native_package/<seed>/`. Uninstall the current package before
reshuffling or installing a new combined regulation. F1 Night force controls
cannot change already-created native map parts; configuration/CLI forces apply
at package generation. The generated installed manifest is also gitignored.

The shared regulation builder's `--append-only` mode snapshots the current
combined regulation and applies only this package's new identity rows.
It preserves other rosters and pending
imports. C# reopens every generated MSB/event and checks participant identities,
removed originals and event bytecode. The regulation preservation report checks
existing rows and untouched binder entries.

The install journal at `extracted/poopreign/native_owned.json` records previous
bytes/hashes and installed hashes for every output, including runtime
fingerprints and the installed-row index. Unowned map/event/message overrides
are refused. Uninstall restores previous files and removes newly created
overrides. External edits block restoration before any file is changed.

Seed 201020 stages **160 maps, 817 encounter definitions, 1,563 native members**.
The **2,267 fallback records**
refer to unsupported slots/placements retained as native content, not 2,267
complete POIs. These counts include map variants and both Night assignments;
they are not simultaneous active encounter counts.

## Diagnosis and checks

- Initial expedition crashed at `nightreign.exe+0x4821E0`, inside the update of
  `CSChrRideModule`. The package had retargeted original MSB rider/mount links to
  unrelated imported skeletons. Four affected overridden maps were loaded in
  that session. Packaging now removes a Riding relationship if either original
  participant is removed, and rejects imported mount relationships on reread.
  The next expedition streamed and landed successfully.
- The next test reached native Day 1 and adopted imported map actors, but at
  23:59 incorrectly activated the preloaded Night 2 assignment. The generated
  event omitted the original `90055000` day predicate on 7505. This was repaired;
  a regression checks both Day 1 and Day 2 gates.
- The following run logged native Day 1 -> Night 1 and adopted Guardian Ape in
  `m49_24_00_00` at 09:51:11. It was ended before inspecting the fight; arena
  loading can happen at the Night boundary rather than on landing. A fresh
  phase/completion pass is needed before claiming the complete Night flow.
- Raw flags are shared by mutually exclusive m60 map variants. Native status
  reporting now requires a member of that actual variant in the census before
  reporting its slot active. Census samples identify `main_player` explicitly;
  other PlayerIns objects with NpcParam 0 can be present in expeditions.
- The full ape test exposed that separate life-state condition: the active ape
  remained at HP 0 with its completion flag false, preventing the successor.
  Native events now gate on loaded + HP <= 0 after observed positive HP, with
  the source transition delay retained. The corpse is disabled after the native
  successor copies its floor/position.
- The first ready-NPC bar appeared but followed the dead first phase. Shared
  bars now use a real native **5xxx character-group ID** with every required
  phase member, after the first member is ready. The previous 8xxx value was a
  flag/entity allocation, not the native aggregate-group namespace. The final
  screenshots show the headless ape's remaining half and Isshin's final third.
- Cached Hold NPCs (521010000 / 521020000 / 521060000) appeared in the global
  census during Night 2 and incorrectly forced the run panel to Roundtable.
  Native expedition flags now outrank that census hint. The final run stayed
  on Night 2 through all three phases and changed to Day 3 on final completion.
- DLL and NrTool compilation succeeded. `PoopreignTests` and the registry check
  passed (481 definitions, 102 spawnable). Twelve Python regressions cover
  ownership/rollback, missing/stale outputs, day gates, final-phase completion,
  unloaded actors and ready-NPC HUD registration.
- `validate_roster.py --assets` still fails for the same 21 pre-existing ER
  `PARTIAL_BLOCKED` status labels. It is not a passing check; no CRUDREIGN asset
  error was reported.

## Final gameplay evidence

The sixth offline session is archived as
`logs/native_sixth_verified_20261020.log`:

| Time | Observed result |
|---|---|
| 10:20:03 | Native Day 1 |
| 10:22:30 | Native Night 1; Guardian Ape adopted in m49_29 |
| 10:23:10 | Explicit test damage reduces the active first phase to HP 0 |
| 10:23:50 | Native headless successor activates; Night 1 remains active |
| 10:25:43 | Final ape death releases native completion and tracked Day 2 |
| 10:28:11 | Native Night 2; Isshin adopted in m48_40 |
| 10:29:29 / 10:29:32 | Native second and third Isshin actors adopted after predecessor deaths |
| 10:29:35 | Final Isshin death releases 48400850 / 7507; tracked Day 3 |

Native bars are visible in `logs/native_group_gauge_live.png`,
`logs/native_group_gauge_headless.png` and
`logs/native_isshin_third_gauge.png`; final panel:
`logs/native_final_day3_panel.png`. The game was closed after the check. The
package remains installed with Guardian Ape / Isshin.

These are integration/progression checks with invincibility and explicit test
damage (`nativekill <registry-id>` in developer test mode). Player-only test
warps loaded the selected native arenas. No test set victory/progression flags,
moved original enemies below terrain or substituted a DebugCreator encounter.
This does not establish combat balance, every attack/effect, or all POI rewards.

Gameplay evidence and remaining steps are maintained at the top of
`POOPREIGN_PROGRESS.md`. Logs for the first two experiments are
`logs/native_stream_crash_20261020.log` and `logs/native_day_gate_failure.log`.
The source-game installations were never written.

## Limits

This is a partial native adapter. Unsupported script contracts and compositions
remain explicit native fallbacks. It does not guarantee whole-map replacement,
global navigation/clearance, multiplayer synchronization or a global actor cap
across active native groups. Native selection is installed per package; new
runs/Continue do not yet regenerate it or apply all loop scaling. Branch/repeat
gauntlets and unsupported 2D encounters remain excluded. Native group HUD and
reward behavior need their own gameplay observations; file round trips cannot
establish them. The old thematic spatial location-boss linking is superseded
and is not part of this native adapter.
