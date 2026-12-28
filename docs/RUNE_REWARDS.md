# Difficulty-based rune rewards

Expedition enemies now pay for the combatant you defeat. A replacement never
inherits the old placement's rune budget. The same actor earns the same base
reward in a camp, a Night wave, a boss slot or a custom final fight.

The build reads the owner's unmodified Nightreign `NpcParam.getSoul` values and
the existing explicit difficulty ratings. Eligible native encounters identify
the actual combatants; zero-rune/script-only references are excluded. Each native
model/phase-chain identity gets one calibration vote. Variants use their median
runes per rating point, then the median across identities establishes a separate
enemy and boss rate. Spawn weights and how often a model occurs on maps do not
increase its calibration weight.

The current native reference set has 131 enemy identities and 78 boss identities:
53.846153846 runes per enemy rating point and 462.760416667 per boss rating point.
These are measured Nightreign base rewards, not source-game currencies or a
claim that the existing difficulty ratings themselves were measured in combat.

`base runes = max(1, floor(actor rating * role rate + 0.5))`

| Difficulty | Enemy base runes | Boss base runes |
|---|---:|---:|
| 1 | 54 | 463 |
| 3 | 162 | 1,388 |
| 5 | 269 | 2,314 |
| 7 | 377 | 3,239 |
| 10 | 538 | 4,628 |

Each independently defeated required combatant earns its own award, including
companions and repeated enemies in large authored groups. Successor phases pay
once on their terminal body, using the highest rating and combat role in that
phase chain. Optional helpers and controller summons remain runeless. Group
ratings do not replace each constituent actor's own profile. Missing/held ratings
are refused rather than silently assigned a reward. Custom final-arena actors
now earn rewards too; their native completion/result tail is retained.

Native contextual and player rune bonuses remain engine-owned. Item/weapon loot,
enemy stats, level costs, encounter choices and completion flags are unchanged.
This changes compiled expedition actors; source NPC rows used by manual Boss Lab
spawns and explicitly unsupported placements are not rewritten.

Implementation: `tools/poopreign/rune_rewards.py`, shared native compiler and
`nightlord_native.py`. Tuning: `data/poopreign/rune_rewards.json` role multipliers
(both 1.0). Each package manifest stores the complete native calibration evidence,
and each encounter records every paid combatant's rating, role, terminal body and
base runes. Policy-file changes invalidate the launch hash receipt, requiring the
normal ownership-journal uninstall/rebuild/install cycle. No DLL rebuild is needed.

Validation: 89 focused reward/native/universal/final/preflight tests pass. The full
custom-authoring suite also exposes three pre-existing failures: it expects 58
designs while the current data has 59, and the added Kai Cenat design lacks the
historical `source` field expected by two workbook/archive checks. Running the
unmodified HEAD authoring tests reproduces all three; authored designs were not
edited for this reward change. Offline tests and binary readback do not establish
live reward/balance behavior.

Installed on 2026-11-04 with seed 201030 and the existing Night/final selections.
An independent comparison against the previous staged package verifies identical
maps, event choreography, labels and every non-rune parameter assignment. All
6,191 encounter budgets were reconciled with their per-combatant payments, and
the installed regulation's exported binary values match all 6,489 actor rewards.
All 749 controller/helper variants still pay zero. Recovery inputs, previous
package, rebuild log and audit are under
`extracted/rune_rewards/20261104-212038/`. No game was launched for this change.
