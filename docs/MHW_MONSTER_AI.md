# MHW monster AI inside Nightreign (think mode, 2026-11-05)

Owner brief (2026-11-05): stop building "a new enemy that looks like Rathalos"; put MHW's monster AI system itself
into Nightreign. A monster is already a boss; only the health bar and lock-on are Nightreign's. MHW's knock-down
(topple / stun) and exhaustion replace Nightreign poise: a Nightreign poise break plays MHW's knock-down.

## 1. How the two engines run a big enemy

| | MONSTER HUNTER: WORLD (MT Framework) | Nightreign (FromSoftware) | What the import does |
|---|---|---|---|
| Who decides | **Think tables** (`.thk`, one per context, `.thklst` maps context -> file): a node graph of conditions, weighted chance blocks, calls into a shared Global library (thk55) and **actions**. The think runs until it issues an action, waits for the action to end, then continues with the next segment (combos = consecutive actions in one node). | NpcThinkParam + Lua-like goal scripts pick an attack by distance / angle / cooldown; the behaviour graph plays TAE-driven animations. | The THK files run **unchanged** in the DLL (`src/lab/mhw_think.cpp`). The native think is not used (DLL-driven NPC). |
| Contexts | Combat_Main (0) loops; Discover (3: the roar on first sight), Combat_Enter (1), Rage_Enter (7), Exhaust_Enter / End (9 / 10) run once on their event. Interrupts (flinch, topple, status) and context switches restart at the landing context's **first node**; no return to the old position. | Bosses have phases at HP thresholds; no enter / rage contexts. | Same contexts and restart rules: a fight starts in 3 -> 1 -> 0; rage pushes 7, exhaustion 9, recovery 10, reactions restart 0. |
| Memory | 24 registers per monster (counters, timers) the tables read and write: Rathalos's take-off / landing comes from them (r1 counts ground actions, r0 air actions weighted by distance: take off after 8-20 ground actions, land after 14-45 air points). | Goal-script locals, cooldown timers. | Registers implemented (unary ++ |- -- ## #- ||, binary compare / assign / timers, unit 1/100 s). Flight timing is now MHW's, not the old 25-45 s timer. |
| What an action is | Engine code + LMT motions + collision (`.col`), shells (`.shlp`), timeline (`.timl`). The action code moves the monster (bites move ~1 m though the clip carries 8 m) and ends on its own conditions (moves: "until within N cm", "max N s", "until N cm away"). | One TAE animation per attack; root motion moves the character; TAE events open hitboxes, spawn bullets, set turn windows. | Each action = the motion sequence the reference lab recorded MHW playing (chains, cut points, blends from `.mbd`, MHW's travel and turn windows, all from v1-v7). Moves are real MHW moves: walk / run / glide loops until the action's own parameters say stop. |
| Turning | Turns are actions (QUICK_TURN etc.) whose motion is angle-corrected to the target inside a window; attacks have their own correction windows. | Turn-in-place states + continuous turn speed while tracking. | Clip-driven turning (v5): MHW's windows. The tables now decide *when* to turn (they call turn nodes before bites); the controller no longer turns on its own. |
| Flight | A state: flying() conditions pick a separate set of actions; altitude held by the engine (~4 m). | No flying bosses (only animation height). | Flight = a second locomotion table; take-off / landing actions switch it when they end. Vertical checks add the 4 m altitude (the capsule stays on the ground). |
| Damage reactions | Engine-side, outside the think: per-part **flinch** HP (head 240, wings 220, tail 200, legs 160, body 300 on Rathalos), part **breaks** / tail sever, **topple** (leg flinch, flash, KO), **KO / stun** from head impact build-up, **exhaust** damage draining stamina. All interrupt the current action. | **Poise** (super armor): damage reduces it; at 0 the boss staggers (damage state); criticals on stance breaks. | MHW's system replaces poise: per-part flinch / break by where the hunter stands (head in front, tail behind, wings at the sides, legs under it); a **Nightreign poise break plays MHW's topple** (DAMAGE_DOWN on the ground, DAMAGE_DROP_TO_GROUND out of the air) and drains stamina like MHW's exhaust hits. |
| Rage | Anger builds with damage (Rathalos: 650 damage, x HP-tenth multiplier), enraged for 100 s: Rage_Enter roar, enraged-only branches in every table (faster, more aggressive picks), x1.1 speed / damage. | Phase changes at HP thresholds. | Anger, duration and HP multipliers from `em002.dtt_agr`; Rage_Enter runs; the tables' `enraged()` branches apply. Speed / damage x1.1 not applied yet. |
| Stamina | Drains in combat (Rathalos HR: 750-850 s), then **tired** 50 s (drools, tired idle / walk / bite, refresh after): `fatigued()` branches. | None. | From `em002.dtt_sta` High Rank; Exhaust_Enter / End run; tired branches apply. Poise breaks drain 120 stamina (Nightreign has no exhaust damage). |
| Health bar / lock-on | None / free camera | Boss bar, lock-on targets (dummies 220+) | Nightreign's (unchanged from v7: lock-on head / chest / tail). |

## 2. Implementation

- `tools/mhw/mhw_think.py`: THK -> runtime JSON (`bosses/MHW/<Name>/think.json`, **gitignored**: it is MHW's own AI
  data), readable dump with node indices (`extracted/mhw/thk_dump/<em>/think_dump.txt`), and the Python reference
  interpreter. Local calls are node INDICES, Global calls node IDs (the old `mhw_thk.py` dump mixed them up).
- `tools/mhw/mhw_think_sim.py`: offline simulation (action mix, unknown condition call sites) and the parity trace.
- `src/lab/mhw_think.cpp`: the C++ interpreter; `tests/mhw_think_test.cpp` (CTest `mhw_think_parity`) checks that it
  picks the same 1,000 actions as Python with the same rolls (incl. context switches).
- `src/lab/boss_ai.cpp` (`MhwDecide` / `MhwDamage` / `MhwCondition` / `MhwMoveDone` / `MhwReact`): the monster
  runtime in `BossController` when `ai.json` has an `"mhw"` block. Offline: `BossControllerTests --mhw-sim bosses
  mhw.rathalos 300` (moving hunter, steady damage, a poise break at 90 s).
- `tools/mhw/build_mhw_enemy.py` `think` config: rank (HR path of Combat_Main), contexts, move / turn / skip action
  classes, reactions, part / rage / stamina data. Every action the tables can reach becomes a recorded chain in both
  locomotion tables; graph request slots are full (110 / 110).

### Condition functions (Leviathon `default.fexty` names)

Implemented against the Nightreign world: distances 2D / 3D / vertical, above / below target, cw / ccw angle windows,
in combat, enraged, fatigued, rage / fatigue time left, HP %, flying, part broken (wings = THK parts 2 / 3), quest rank
(HR), target selection (true for hunter targets 1 / 2 / 13 / 49 / 50 / 66, false for "nearest monster" etc.), area
targets (true: the hunter stays the move target). Everything about other monsters, maps, quests, mounting and hunter
status (helpless, poisoned, on a part) answers **false**; unnamed functions (0x2E sub-checks, 0x30, 0x57, 0x5A, 0x5D,
0xB9, 0xBF, 0xC3...) answer false. On the HR Combat_Main path that skips the predator / turf-war / sniff branches.

### Dropped actions (owner brief or no Nightreign equivalent)

Grabs (CATCH_*), turf wars, mounting, sniff / search / ecology, wall jumps (need walls), REFRESH_FLY (no clip slot);
the think simply continues when it reaches one.

## 3. Fidelity status and open points

Measured: interpreter parity (CTest), offline controller sim, two in-game agent runs (2026-11-05): Discover roar ->
Combat_Enter -> ground loop (dash in, bites, tail spins, turns) -> MHW's own take-off after the ground counter ->
flight loop (glides, snake turns, up-steps, breaths, talon attacks) -> landing from the air counter; head flinches,
air flinches and a head break in game.

Not yet verified (owner test):
- **Native poise break -> topple**: the graph's damage roles now play the topple's first clip (3:14) and NpcParam
  poise is 100 (native boss scale); the controller takes over when that clip appears unrequested. The offline sim
  covers the takeover; whether Nightreign's poise break fires that role for this DLL-driven boss is unproven (automated
  swings did not break it).
- Move parameters: kind 1 = approach to N cm, 2 = time limit, 6 = back off to N cm, read from the tables; a move with
  only a time limit ends within 6 m (ground) / 10 m (air) of the hunter: **estimate**.
- Register timer unit 1/100 s: estimate (Rathalos's HR path uses counters, not timers).
- Part breaks at 2 flinches (head, wings) / tail sever at 3: **estimates** (the break values are in the encrypted
  `.dtt_epg`); the severed tail does not detach. Part hit = the hunter's position relative to the body.
- Body speed (2026-12-24, NOT seen in game): `BossController::MhwRate` = enraged (`rage.speed`, .dtt_agr) x tired (`stamina.tired_speed`,
  last value of .dtt_sta) x the clip's own rate (`rates`, tools/mhw/mhw_rates.py). It writes CSChrBehaviorModule + 0x1818, a PREDICTED offset;
  the DLL checks that the clip clock follows and switches itself off otherwise (log "mhw playback rate"). Rage damage = the SpEffect.
- Legs trip the monster on every second flinch, 25 s apart; in flight the second flinch or a part break drops it: **estimates**.
- The tired fireball fizzle is not applied.
- Rathalos's tables never call DASH / DASH_TIGHT from any context or rank (the two DASH nodes in its Global library
  are unreferenced): the old charge was a lab-forced action, so it is gone. Its approach is DASH_NO_HIT (a run).

## 4. Roster generalisation (2026-11-05, Deviljho + 17 prepared monsters)

- Ground-only monsters: no `air_table`; actions never switch the flight state. Flying monsters keep the Rathalos setup.
- `IDLE` / `WAIT` (no parameters in any table): action kind `wait`, the idle clip for one loop (0.6-2 s), then think.
- Rage / stamina come from each monster's own `.dtt_agr` (record 0 = LR / HR) and `.dtt_sta` (HR record); a monster
  without an anger table (Leshen) never enrages, elder dragons (stamina kind 0) never tire, as in MHW.
- Parts: poedb's part table (`tools/mhw/mhw_poedb.py`); unnamed rows are named by part order and kinsect colour
  (estimate). Break thresholds stay estimates (2 flinches; tail sever = poedb's cleave value).
- Engine follow-up actions (Deviljho's `*_TO_SEARCH_BYTE_*` after NEW_DEMPSEY_BITE_3 / _5) are not issued by the
  tables: the issued action's chain includes them (config `follow` / stitched `explicit_chains`).

## Free fights (2026-12-24)

`tools/mhw/reflab/free_fight.py` records 9 min per monster without forcing an action; `tools/mhw/mhw_fight.py [em]` puts them beside our controller
(attacks / min, time shares, distances, moves, attack mix). Findings so far:
- 0x10: 0 = the target is above the monster, 1 = below (was read the other way round).
- An approach ends when the monster is near and comes no closer (bodies in contact), not only at the table's distance.
- Jyuratodus 0x104 p1=0 = "there is mud here".
- **0x2E(p1) = the target hunter's own state; 5 and 6 = thrown down or getting up** (6: all 7 LARGE_BITEs of Deviljho). 22 of 23 PUNCH2 of Nergigante (guarded by it) came during the hunter's
  actions 263-266 / 429-447. Ours answers it from the player's knockdown clips (c0000 5400-5499, 5600-5719). Other values stay false (0 / 14 / 29 look
  like walls and ledges, 31 = mudded).
- Behemoth 0x110(stage, area) sets his phase (register 0x82 / 0x96) and 0x108(0, s) / 0x109(s, 0) test / set the MAELSTORM timer: ours maps the four areas to
  quarters of his health (`areas`, `timer` in ai.json). Unanswered he never cast it.
- Fatalis 0x10E(0) = the wide breath is not available (mode, 60-90 s estimate; em013 free fight 2026-12-25 03:13, only 2.2 min: it appears ~8 min after the quest starts).
- Xeno'jiiva recoils ~12 m per straight laser and relies on the arena wall: `arena_wall_m` (25) fades out movement away from the target.
- Tobi-Kadachi 0x104 = his fur charge (0x107 = the Master Rank super charge, 0 here). DISCHARGE does not spend it: one charge lasted from 78 s to the end.
- Fatalis 0x103(n) = phase n (77 % / 49 %), 0x106(0) = not in the last phase yet (`phases` in ai.json). The stage breaths themselves stay with `gates`.
- Behemoth 0x103 is false in a solo fight too (true would remove MAELSTORM, which was recorded).
- 0xAF(5000, 0) = "ground below to come down on" (true), not a register: the registers end at 0xAB. 0x2D(0) = the target is a hunter (true), (1) a monster.
  Before, Bazelgeuse never used FALL_PRESS / KAMIKAZE_ATTACK. One simulated fight varies a lot between runs: compare at least three.
- Nergigante 0x102 is false in base-game fights (its moves never appear). `mhw_fight.py` cannot judge pass-through charges (Jyuratodus SWIM_RUSH): its
  player blocks the body.
