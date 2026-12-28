# Nightwatch call-ins: rows and data the DLL expects (part B -> part E)

Flow: use item -> the good applies its **marker SpEffect** to the user -> `lab::callins` sees the marker on the main player,
removes it, and runs the call-in. The marker itself does nothing. No emevd event is needed. The DLL does not use the reserved
bullets 9265100 / 9265110 / 9265120 or the heal effect 92650031: damage and healing are HP writes.

## Marker SpEffectParam (4 rows, one per call-in)
Copy a free row from Daybreak `SpEffectParam` 5255 (the neutral donor items_stage.py uses), then set:

| field | value | why |
|---|---|---|
| effectEndurance | 0.5 | seen by a per-frame poll; gone before a second use can finish. Never -1, never 0 |
| stateInfo, vfxId, iconId | 0, -1, -1 | no behaviour, no picture |
| spCategory | 0 | does not replace or get replaced by food / grease |
| saveCategory | -1 | never saved |
| bGameClearBonus | 0 | as our other rows |
| vowType0..15 | 1 | as our other rows |
| effectTargetSelf, Friend, Enemy, Player, AI, Live, Ghost | 1 | as our other rows |
Every rate stays 1 and every change-HP field 0 (true for 5255).

## EquipParamGoods (4 rows)
Copy from Daybreak goods **820** (a stock food consumable: refCategory 2 = SpEffect, consumed on use), then set:

| field | value |
|---|---|
| refId_default, level2RefId, level3RefId | the marker id, all three (bag upgrades use level2/3; a stock id there would give the donor's food effect) |
| refCategory | 2 |
| goodsUseAnim | 26 (stock value for refCategory 2). 3 is the pot throw, but every stock row with 3 is refCategory 1: whether that clip also applies a SpEffect is UNTESTED |
| isConsume | 1 |
| maxNum | 2 |
| bagcraftMaxNum | 2 (820 has 4; the contract says at most 2 carried) |
| itemConferBulletId, level2_itemConferBulletId, level3_itemConferBulletId | -1 (else allies get the donor's food effect) |
| castSfxId, fireSfxId, effectSfxId | -1 (820 has a food effect) |
| aiUseJudgeId | -1 |
| autoReplenishType | 0 (820 has 2; assumed to mean no refill from storage, UNTESTED) |
| iconId, sortId, rarity, texts | part E |

`useLimitSpEffectType` stays as in 820 (609). A use while a call-in runs is not lost: the DLL queues it.

## data/nightwatch_ids.json
The DLL reads `goods.<key>` (log only) and the marker id from the first that exists:
`effects.<key>.use` (what make_ids.py writes: 92650000 / 10 / 20 / 30), a plain number at `effects.<key>`; keys ci_fallingstar, ci_ploughline, ci_lantern, ci_hearth.
A key without a marker id is switched off.

## data/nightwatch_callins.json
`{"callins": {"<key>": {...}}}` (the keys may also sit at the top level). Every field is optional; defaults:

| field | fallingstar | ploughline | lantern | hearth | meaning |
|---|---|---|---|---|---|
| delay | 2.5 | 2.0 | 0.6 | 0.6 | seconds from landing to the effect |
| radius | 6 | 3 | - | 5 | blast / healing radius, m |
| blasts | 1 | 7 | - | - | |
| length | 0 | 24 | - | - | first to last blast centre, m |
| interval | 0 | 0.12 | - | - | seconds between blasts |
| duration | - | - | 25 | 12 | seconds |
| range | - | - | 25 | - | m |
| rate | - | - | 3 | - | shots per second |
| damage | 6000 | 1300 | 60 | - | HP at level 15 |
| edge | 0.5 | 0.6 | - | - | part of the damage left at the blast's edge |
| heal | - | - | - | 0.02 | part of max HP per second |
| throw_range | 30 | 30 | 30 | 30 | farthest target, m |
| throw_ahead | 12 | 12 | 12 | 6 | distance without a target, m |
| hit_effect | 0 | 0 | 0 | - | SpEffect applied to a hit enemy (0 = none): the only way to get a native stagger or hit look |

Optional top level `"level_curve"`: 15 numbers, part of the damage at levels 1-15 (default: the bowguns' own curve).
