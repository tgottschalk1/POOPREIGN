# Scaling observation

## Vanilla matchup scaling

[Nightreign_Vanilla_Scaling.csv](../../docs/Nightreign_Vanilla_Scaling.csv) lists
the selected reference for every cataloged import, including dormant DS1
discoveries, planned Bloodborne and Leshen, the archived Automaton emplacements,
and Hollow Knight arenas. The last columns locate the installed experimental
spawns by the original map piece and in-map coordinates. Limveld still chooses
which pieces and variants appear during a given expedition. Boss Lab offers
direct tests for the registered actors.

`data/scaling_matches.txt` records the visual and moveset rationale.
`data/scaling_fights.json` contains the native HP pools for phase comparisons.
All numeric vanilla targets come from the locally extracted Nightreign
regulation. A build applies the reference's effective HP before day, depth or
party modifiers. For separate phase bars it allocates the fight's total HP across
those bars. For a carried health pool it gives each body the same maximum and
charges only the portion of HP fought before and after the handoff. Malenia
shares Artorias's two-phase budget. Isshin uses Artorias for attacks and
Dreglord for the three-phase HP budget.

Attack calibration compares the median nonzero raw attack row, with all damage
channels included. It follows direct attacks, bullets and child bullets, and
the projectile impact host used by Minecraft and Valheim. An Automaton's full
configured burst or rocket salvo is also considered. The actor-level rate
keeps relative attack strength and elemental splits. The CSV records raw
pre-mitigation damage and cannot predict the HP a particular player will lose.
Defense, armor, status mechanics and native contextual modifiers can change
the result. Hollow Knight keeps the source FSM health thresholds and translates
native damage through the encounter's HP budget. Its hazard proxies use their
own native attack rates.

TUNG has one base HP and retains the lethal jumpscare and first-hit replacement.
Granny retains 46,134 effective HP and her authored 900 raw damage. The Capra
Demon test uses the available solo actor, and the Granny test uses her full
strength. Lothric has an HP target and a damage reference, with no damaging
attack row to calibrate in his current standalone actor. Planned characters
receive numeric targets immediately and apply them when combat rows are built.

Build and install through the guarded daytime wrapper to retain the installed
Night and final encounter choices while applying the new stats to their
imported actors. The dedicated daytime spawn test uses existing compatible slots.

```powershell
tools/.venv/Scripts/python.exe tools/convert/build_sekiro_regulation.py
tools/.venv/Scripts/python.exe tools/poopreign/build_world_spawns.py --scaling-build extracted/sekiro/build/regulation-YYYYMMDD-HHMMSS --install
tools/.venv/Scripts/python.exe tools/scaling/report.py
```

Installed seed 201030 on 2026-11-10. The original scaling receipt is
`extracted/poopreign/native_package/daytime-201030-20261110-175140/audit.json`.
The regulation round trip verified 302 import NPC rows, 2,014 expedition copies
of those rows, and 15 Hollow Knight damage hosts. The native package includes
55 daytime test placements. The 18 experimental imports include False Son and
the imported Morgott, and the other test placements cover Capra, Granny and all
35 active Automatons. The roster asset validator, launch preflight and all
eight CTest checks passed. Four separate Python tests still fail on the existing
Nightlord design counts and missing workbook provenance for Kai Cenat Gaming
Marathon. Gameplay testing is pending.

The later playtest fixes retain the scaling and move the Automatons out of
expedition spawning. The current CSV shows the 20 other experimental placements.
The installed package receipt is
`extracted/poopreign/native_package/daytime-201030-20261110-193845/audit.json`.

## 2026-11-08 balance revision

`data/scaling.json` now removes the generic template role correction from most
imports instead of retaining it as authored balance. A typical inherited 7740
added x1.58 HP and x1.50 attack; replacing its role effect had preserved those
bonuses. Corrected normalization keeps authored converted stats and cancels the
replacement role effect once. Genuine ER area/DLC conversion effects remain;
HD2 retains its prior correction. Explicit character HP anchors remain explicit.
TUNG's shared NPC aliases all receive one effective base HP and an ordinary enemy
role, with the existing lethal first-hit replacement behavior unchanged.
Nonselectable phase/summon dependencies receive consistent normalization too.

Build using the combined-regulation builder as usual. To apply an already staged
scaling build while preserving the installed native choices exactly:

```powershell
tools/.venv/Scripts/python.exe tools/scaling/reinstall_current.py extracted/sekiro/build/regulation-YYYYMMDD-HHMMSS
```

This uses the existing ownership journal, restores its combined base, installs
the validated stat build, reapplies the exact saved native rows/maps, reindexes
params, and runs launch preflight. It does not regenerate the encounter lottery.
Do not build/install while Nightreign runs. Installed 2026-11-08 receipt:
`extracted/poopreign/native_package/balance-20261108-173647/balance_receipt.json`.

The new night health ratings, fixed waves, duos and per-encounter health caps are
separate authoring data: `tools/poopreign/night_encounters.py`,
`data/poopreign/night_encounters.json`, `docs/Nightreign_Night_Encounters.xlsx`.
Known fight HP includes permanent effects and phase fractions. Those estimates
do not measure dynamic healing, runtime day/depth/party scaling or actual fight
difficulty. Five incomplete encounter contracts remain held.

## Recorder

Read `docs/RANDOMIZER_SCALING_ANALYSIS.md` before changing balance. This recorder
only reads memory. It does not attach effects, change HP, or simulate party size.
It is off by default and records all active effect IDs, including IDs outside
the original candidate families.

With the DLL built and the game launched through `tools/launch_bosslab.bat`, put
one command in `logs/lab_cmd.txt` (PowerShell `Set-Content` is sufficient):

```
scalingsurvey start solo_day1
scalingsurvey once nearby_boss
scalingsurvey stop
```

Use one command at a time; `once` replaces a continuous capture. Labels are
operator notes, not measurements. A sweep starts every ten seconds, walks up
to eight actors per frame and appends to `logs/scaling_survey.jsonl`. Unknown
effect reads are null. Actor pointers/handles are validated before reuse.
Each actor has its own progression flags and timestamp, because phases can
change while a sweep is underway. HP-positive streamed actors may be dormant
or preloaded; position/distance is included so their presence is not confused
with a nearby, active encounter. Player object counts are **not** party size.

```
tools/.venv/Scripts/python.exe tools/scaling/survey.py static
tools/.venv/Scripts/python.exe tools/scaling/survey.py report
```

The static report lists NPC references and the three DS3 crossover HP pairs.
The runtime report separates declared effects from additional active effects,
excludes imported/replacement actors, and reports missing NPC IDs and unreadable
effect lists. Outputs and extracted source data stay under ignored `extracted/`.
Nominal rate products are arithmetic comparisons, not proof of engine stacking.
Reports also expose `bGameClearBonus`: membership of a conditional effect does
not establish its contribution to maximum HP. The first native Day 1 capture
and remaining observation gaps are documented in section 0 of the analysis.

The installed CRUDREIGN seed is preserved by this workflow. A capture in that
package can inspect remaining native actors but must be labeled as modded.
A clean day/area/party scaling claim needs observations under that actual
context. Offline solo observations cannot establish multiplayer scaling.
