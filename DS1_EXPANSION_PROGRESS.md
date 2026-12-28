# DS1 expansion — 2026-10-19

**PARTIAL IMPLEMENTATION. Nothing built, installed, compiled, tested, or launched.**
The requested full-fidelity expansion is unfinished. No new character has been
made playable or added to the live interface.

The owner authorized DS1 expansion alongside Claude's Valheim work and forbade
all tests/builds/process interaction. This supersedes the old DS1 freeze for
scope purposes, but `data/ds1_mission.json` still contains the old machine-readable
freeze. It has not been changed during parallel development.

Read [the implementation report](docs/DS1_EXPANSION_REPORT.md) for per-character
status, source evidence, exact changes and deferred integration.

## Changes present

- Existing DS1 data fixes in Artorias, Capra, Manus, Ornstein and Smough `ai.json`.
  Queued source combos no longer acquire extra DLL range cancellation at their
  openers/intermediate steps. Capra's missing 80%3003→3005 branch restored.
- Nine **staged, unbuilt creature definitions** in `content/ds1_expansion`:
  Four Kings, Nito, Pinwheel, Kalameet, Sanctuary Guardian, Bonewheel, Skeleton
  Beast, Mushroom Parent and Mushroom Child. These contain supported source
  combat subsets, not complete implementations of the requested encounters.
- Solaire hostile source/loadout record; no NPC import implementation.
- Dormant encounter policy in `src/lab/ds1/encounter.*` for Four Kings' shared
  health/spawn pool, Pinwheel clone/teleport lifecycle, and Nito's initial guard
  wave. No lab adapter, source signal transport, damage hook or build wiring.
- Read-only source readers in `tools/ds1`; original data lives only in ignored
  `extracted/ds1_expansion/source`.

## Resume in this order

1. After concurrent edits finish, reconcile `catalog.pending.json` with the latest
   `data/enemies.json`; update the old DS1 mission freeze using the owner's new
   scope. Recheck destination range **c8700–c8709** against the then-current tree.
   Source IDs c2270/c3320/c3471/c4510 collide with unrelated native characters.
2. Keep staged definitions out of `bosses/*/*/boss.json` until their parameter and
   conversion paths are ready. The legacy DS1 collector scans that glob even for
   unspawnable definitions and rebuilds from vanilla; it must not replace the
   currently combined regulation and erase other rosters.
3. Finish new creature models/clips using the existing DS1 converter, with staged
   outputs only and explicit request coverage. Do not enable unsupported magic,
   grabs or flight merely because clips are present.
4. Implement DS1 **FXR v1** conversion/dependency handling. The current
   `@cccode/fxr` Sekiro adapter does not support this format. Direct source effect
   IDs for all five bosses were located; nested resources are not resolved.
5. Connect the encounter policy through a dedicated DS1 lab adapter, including
   exact source231 signals, spawn success/failure acknowledgements, generation
   ownership, source NPC/think→registry mapping, and reset/death cleanup.
6. Implement source statuses, native paired grabs, aerial decision state and
   Solaire's multipart/player-motion pipeline. Preserve all listed limitations.
7. Only when the owner permits it: build/install with the game closed and perform
   the appropriate checks/gameplay testing. None of that happened in this task.

## Source findings to preserve

- Four Kings: MSB1603000 interval**40s**, four reusable actors; Npc539000
  shared baseHP4320 versus539001 individual baseHP1080. Base rows precede source
  map scaling. Actual damage, including overkill, must reach the fixed shared pool.
- Pinwheel: fourteen clone slots with seven ordinary pairs. Below30%HP, dismiss
  existing copies, then spawn **one eight-clone wave** with four different region
  pairs. Seven teleport destinations; maximum5s acknowledgement wait then3s.
  Source requests600/700/710 come from **TAE231**, not native TAE300.
- Nito: six initially placed guards, not unlimited timed skeleton summons;
  wake0/.3/.8/1/1.3/2s. Sword Dance3006 uses ESD700/710 at2.867/2.933s.
  Simply converting its TAE hitboxes cannot implement it.
- Bonewheel:3001 applies5401, then original offset10700 roll steps and13000
  stopping attack. 10700 has five alternating hit-index windows; a permanently
  self-chaining3001 attack would be inaccurate.
- Solaire: source entity6004 uses c0000, CharaInit6004 and think6000; real
  Sunlight Sword/Shield/Talisman, Sunlight Maggot, NPC Lightning Spear15500 and
  Great Heal15010. Source NPC_ATK actions need player motion groups, not creature
  attack IDs. Familiar iron helm is a distinct appearance variant.
