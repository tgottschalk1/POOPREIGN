# Nightwatch: native bullets of the guns (part E -> parts D and A)

The DLL flies the visible shot and writes the damage. A native bullet leaves with the clip for what only the engine can do: hit reaction,
poise / posture, hit credit and the last hit on a boss. Rows: `tools/nightwatch/data/stage_rows.py`. NOT tested in game.

## TAE event (read by tools/nightwatch/motions/stage.py)
Type 1 "Attack Behavior", copied from the event the staged bowguns use (Nightreign a23, animation 30010, first type-1 event); the judge id
is the int32 at byte 8. The engine looks up BehaviorParam_PC = 100000000 + variation of the weapon in hand * 1000 + judge, so ONE clip
fires the right bullet for every gun.

```json
{"tae_event": {"donor_tae": "extracted/daybreak/weapons/bowgun/work/nr_a23.tae", "donor_anim": 30010, "donor_type": 1, "donor_nth": 0,
               "patch_i32": {"8": 100}, "length": 0.067}}
```

| clip role | judge | times |
|---|---|---|
| fire_auto, fire_heavy, prone_fire | 100 | as in SHOTS of stage.py |
| fire_charged (new id): the motion of fire_heavy | 101 | 0.0 |
| prone_fire_charged (new id): the motion of prone_fire, first kick only, no loop | 101 | 0.0 |

Only Longvigil has a judge 101 row. Never play the charged roles with another gun.

## Rows
| gun | judge | BehaviorParam_PC | Bullet = AtkParam_Pc | reaction (dmgLevel) | posture (% of the weapon's 6.5) |
|---|---|---|---|---|---|
| Cinderhail | 100 | 109261100 | 9261100 | 1 | 8 |
| Gravebloom | 100 | 109262100 | 9262100 (9 pellets) | 2 | 22 each, 198 when all hit |
| Longvigil | 100 | 109263100 | 9263100 | 1 | 60 |
| Longvigil, full charge | 101 | 109263101 | 9263101 | 3 | 200 |
| Kilnmouth | 100 | 109264100 | 9264100 (harmless carrier) -> 9264101 (3 m blast) | 3 | 300 |

For comparison: the stock great hammer attack 300000 has dmgLevel 2 and 185 %. Gravebloom has no hard limit at 8 m: its stagger fades
because fewer of the nine pellets hit farther away.

## Who deals which damage
The native hit carries `atkPhysCorrection` 2. The bowguns' 10 gave 15-16 HP a hit in our logs, so expect about 3 HP (scaled, not measured).
The DLL deals `damage` * `native.dll_share` (0.95 for Cinderhail and Gravebloom pellets, 1.0 for the two big guns, where 3 HP do not matter).
