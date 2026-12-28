# DS1 expansion implementation report — 2026-10-19

**This is a partial source implementation, not a completed roster expansion.**
No builds, compilation, automated tests, validation tools, visual tests, game
launches, game interactions, asset installation or regulation changes were run.
No new import is playable, registered in the live catalog, or verified working.

Work consists of original-data inspection, isolated content definitions, dormant
encounter-policy C++ and five existing DS1 combat-data corrections. The new
definitions remain outside active build scans to protect concurrent Valheim work.

## New content, precisely

| Character | Source → proposed destination | Implemented source/data/code | Still incomplete |
|---|---|---|---|
| Four Kings | c5390 → c8700 | Original individual539001 selected; sword actions3000/3001/3002/3004/3005/3006, original20/80 and40/60 combo branches, source distance weights for the available attack-role subset. Dormant policy requests one King then reuses a four-slot pool every40s; accumulates actual forwarded damage into a fixed shared pool; requests source shared-death7000. | All asset conversion; grab3003/3007 receivers; magic3008/3009/3010 and authentic purple/black effects; role/event-request coordination and magic cooldowns; actual damage forwarding, spawn adapter and health-bar wiring; original sound installation. |
| Gravelord Nito | c5220 → c8701 | Source melee3000–3005 with original bands10/6/3.5/0 and their supported weights. Dormant guard policy uses actual source NPC/think rows, six wake times and9061 activation. | Sword Dance3006 ESD700/710 target-placement adapter; explosion3007 projectile52201 and effects; source toxic5263; original skeleton imports, resurrection/divine permanent death and perception; source cosmetics/audio/assets. |
| Pinwheel | c3320 → c8702 | Close flame hitbox action3003 as an explicitly incomplete combat subset. Dormant policy specifies one-HP clones with source think332001, seven normal pairs, an eight-clone low-HP wave, dismissal3009/710, disappearance600, summon700, acknowledgement/teleport delay and emergence7000. | Fireballs3000/3001/3006/3007, original FFX, clone combat table binding/projectiles, native visibility/lock-on handling,231 signal adapter and actor lifecycle adapter; original sound/model/animation packages. Policy alone does not make combat-capable clones. |
| Black Dragon Kalameet | c4510 → c8703 | Ground-fight damaged-wing NPC451001 selected; supported ground melee3003/3004/3005/3006/3009/3010/3011 and75%3004→3014 continuation, original conditional-subset bands. | Breath chains, flying/landing/aerial decisions, signed/rear/side targeting, tail part damage/cut variants, telekinetic grab, Calamity5590, native transitions/effects/audio and all asset conversion. |
| Sanctuary Guardian | c3471 → c8704 | Source3015/3016 starters; source50/50 short/long continuations using3000/3001/3005/3011; supported3006 and3014 attacks and available front-subset weights. | Lightning chains, original poison5520, shockwave, tail selection/cutting, counters/timers, aerial decision callbacks and natural transitions; original effect/audio/model/animation packages. |
| Bonewheel Skeleton | c2930 → c8705 | Original3000 close attack and3001 entry-roll references; source hit timing, dummy and wheel-animation evidence retained locally. | Offset rolling-state adapter for10700/13000, source5401/5400 transition/stop behavior, locked-heading step sequence, close leave/backstep decisions, repeated-hit attack conversion and all assets/audio. Not represented as a fake infinite combo. |
| Skeleton Beast | c2950 → c8706 | All seven source actions3000–3006,40/60 single/double3000 chain; source9/4/2.5/0 bands and distance-dependent Act05 leap3005 versus3004. Four-hit3003 and three-stage3006 reference original timelines/hitboxes. | Exact postaction leave/back/side movement, guard-break interrupts, asset conversion, collision/request coverage and authentic audio. |
| Mushroom Parent | c2270 → c8707 | Source2.5m punch/3.2m heavy reach, source70/30 versus60/40 attack weights;30/60/10 single/double/triple punch strings, with a separate terminal action sharing clip3000 to prevent accidental rebranching. | Source postaction wait/leave behavior and guard-break interrupts; actual model/texture/clip/physics/audio conversion. No invented DLC-specific variant. |
| Mushroom Child | c2280 → c8708 | Source0.6m punch/1.4m falling reach;10/50/25/15 one/two/three/four-punch branches; independent6–8m falling-attack action and original far/mid distance weights. | Below-half-HP morale/flee behavior and its altered combo probabilities; postaction behavior; source asset/audio conversion. Large/small use their distinct original models, not one scaled mesh. |
| Solaire, hostile | c0000 multipart → proposed c8709 | Exact source loadout, NPC/CharaInit/think6004/6004/6000, part asset paths, player weapon motion groups, source attack ranges, Lightning Spear15500 and Great Heal15010 identified in source records. Blocked nonspawnable definition and source manifest. | The NPC implementation itself: multipart assembly, face/body, source player clips, symbolic NPC_ATK mapping, stamina/guard, weapon switching, hostility, miracles, effects/audio, reactions/death. No generic Nightreign humanoid substitution was added. |

All creature `ai.json` files use the existing `ds1-table` schema. Missing abilities
are withheld and recorded; remaining weights describe a **conditional subset**,
not faithful selection probabilities for a complete encounter. Original clips,
TAE hit windows and damage rows are referenced through the established importer;
they were not converted into runnable packages during this work.

## Original assets and behavior inspected

Original DSR installation files were read without modification. Source extracts
and binary/timeline evidence stay in ignored `extracted/ds1_expansion/source`.
No source-game binary assets were added to tracked content or installed in `mod/`.

The creature source inventories contain24 Parent,70 Child,69 Bonewheel,49 Beast,
82 Pinwheel,70 Guardian,43 Kalameet,31 Nito and34 Kings clips. These are source
clip headers, **not successfully converted/requestable animation counts**.

Diffuse/bump dependencies for these nine models were found in their original
packages. The new references preserve the original bodies and embedded weapons;
large and small mushrooms remain separate source assets. Source scale is not
replaced with a generic size multiplier. Ragdoll/graph conversion is unbuilt.

Read-only source parsers were executed, including NrTool's `tae-dump` mode;
no NrTool conversion, build, parameter validation or installation mode was run.
Battle bytecode and original timelines were read for all nine creatures,
Pinwheel's separate clone AI and Solaire. Original EMEVD events and MSB records
provided the multi-actor mechanics and positions. Their source facts, rather
than remembered encounter behavior, informed the implemented policies.

All direct effect references were located for Kings(14), Nito(16), Pinwheel(18),
Guardian(20) and Kalameet(21). Those counts include source timeline and bullet
visual references, with overlaps between bosses. The original `.ffx` resources
have **FXR version1** headers. The existing game-aware Sekiro/NR FXR library does
not support DS1's version. Nested effects, textures, model resources, shaders,
continuous/trailing effects and native attachment remain unresolved. No native
placeholder spells or particles were added for new content.

Original FEV events resolved to wave references for59 Parent,138 Child,289
Bonewheel,275 Beast,911 Pinwheel,362 Guardian,442 Kalameet,109 Nito and60 Kings
timeline events. Unresolved counts respectively1/28/8/6/25/20/32/6/2 remain in
the local resource reports. These are source-reference lookups; samples were
not decoded, installed, played or aurally checked.

## Existing DS1 polish

The shared controller rechecks `combo_require_range` on the **current action**
at every queued step. Setting it only on an opener still allows long source
queues to be discarded midway. Reviewed original acts append those follow-ups
without another distance decision. Changes are limited to needed openers and
intermediate steps; terminal-only metadata edits were removed.

| Existing import | Data change |
|---|---|
| Capra Demon | Restore original Act04:20%single3003,80%3003→3005. Disable extra range veto on3000→3001 and3003→3005. Both follow-up clips already have definitions. |
| Artorias | Preserve configured queued3000 branches through intermediate3001 rather than cutting them off with another range gate. |
| Manus | Preserve3003→3004→3005→3023, independent13003 action's longer alternating chain, and3022→3010. |
| Ornstein | Preserve the configured multi-hit3000 and3008 strings,3013→3014 charge follow-up and3017→3018. |
| Smough | Preserve60%3000→3001 and60%3004→3005 queues. |

All24 existing DS1 `ai.json` definitions were inspected for configured combos
and ranged attacks; existing source listings and controller implementation were
read to identify this issue. That is a static review, not an exhaustive per-attack
fidelity certification. No other existing character was rewritten. Existing
native-donor spell visuals remain a known fidelity limitation. Dynamic source
AI, paired encounters, statuses, original FX and audio require further work.

## Files changed or created

Modified only these pre-existing files:

- `bosses/DarkSouls1/Artorias/ai.json`
- `bosses/DarkSouls1/CapraDemon/ai.json`
- `bosses/DarkSouls1/Manus/ai.json`
- `bosses/DarkSouls1/Ornstein/ai.json`
- `bosses/DarkSouls1/Smough/ai.json`

New source-only files:

- `src/lab/ds1/encounter.hpp`, `src/lab/ds1/encounter.cpp`
- `tools/ds1/inspect_expansion_source.py`: read source combat, clip headers,
  material references, timelines and disassemble original battle scripts.
- `tools/ds1/inspect_expansion_resources.py`: read original effect locations,
  FEV wave references and encounter map positions.
- `tools/ds1/write_expansion_content.py`: author isolated JSON definitions from
  the source evidence; it performs no asset build/install/test.
- `content/ds1_expansion/{FourKings,GravelordNito,Pinwheel,Kalameet,SanctuaryGuardian,BonewheelSkeleton,SkeletonBeast,MushroomParent,MushroomChild}/`
  each contains `boss.json`, `params.json`, `ai.json`, `graph_map.json`,
  `rig_map.json`, `anim_purposes.json` and `fidelity.json`.
- `content/ds1_expansion/SolaireHostile/{boss.json,source.json,fidelity.json}`
- `content/ds1_expansion/encounters.json`, `catalog.pending.json`
- `DS1_EXPANSION_PROGRESS.md`, this report.

Generated local source evidence under `extracted/ds1_expansion` is ignored and
is not part of the distributable mod. No `animations.json` with invented request
IDs or converted flags was created.

## Changes deferred to protect concurrent work

- `data/enemies.json`, `src/lab/registry.*`, `src/lab/lab.cpp`, `CMakeLists.txt`
  and `tools/NrTool/Program.cs` had unrelated changes before this work. None was
  edited. `catalog.pending.json` supplies nine replacements and one Solaire
  addition for a later merge that preserves every unrelated entry.
- Existing build and runtime files for Valheim, Minecraft, RoR2, Sekiro and
  Hollow Knight were left alone. No running game, reference lab or concurrent
  development process was queried, stopped or interacted with; no game, build
  or testing process was launched. No Discord/webhook messages were sent.
- New definitions are outside `bosses/*/*/boss.json` because the legacy DS1
  parameter builder scans every matching definition, including unspawnable ones.
  Putting them there would change another developer's build inputs immediately.
- The old machine-readable DS1 freeze and shared regulation workflow need a
  coordinated follow-up. `build_params.py`/`build_boss.py` rebuild from vanilla;
  running them directly would lose the currently appended rosters. New DS1 rows
  must be reconciled with the preserved combined regulation rather than blindly
  replacing/refreezing it. No regulation/spec/base was touched.
- c8700–c8709 are proposed isolated destinations absent from the inspected
  catalog/inventory and current content. Recheck the latest tree at activation.
  Four original source IDs already collide with unrelated native characters.

## Runtime adapter contract and open engineering work

The new C++ is deliberately not linked. Its commands carry **source** NPC/think
IDs; an adapter must map them to imported registry definitions and independent
native rows. Execute commands within an encounter generation; discard old spawn
callbacks before forwarding success/failure acknowledgements. Slot numbers are
not safe global actor identities. Drain cleanup on stop/reset, cancel pending
spawns and retain dead actors until their death lifecycle finishes.

Kings require an actual damage notification including overkill; polling capped
individual HP cannot reproduce source `ReferDamageToEntity`. Supply fixed shared
maximum HP to the bar from the source shared owner and its chosen scaling. The
existing sum-of-companion-health bar is insufficient. Resolve spawner death/respawn
details and grounded-arena adaptation before claiming encounter fidelity.

Pinwheel requires original231 request crossings exactly once, independent clone
controllers and one-HP rows, two distinct source layouts, ground-safe one-shot
teleports, draw/target/collision ownership while hidden, and prompt clone cleanup
on boss death. The policy does not implement original team-role attack selection,
the source summon-odds counters, or all network/map-handshake behavior.

Nito's policy only supplies initial guard spawning/wake timing. His source guard
AI, resurrection/permanent-death rules and Sword Dance targeting remain missing.
Other major source mechanics are listed in the per-character table above.

The policy files, authored configurations, five data fixes and source-reader
extensions have had **no compilation, runtime, automated validation or gameplay
testing**. No claim of verified behavior or completed full-fidelity imports is made.
