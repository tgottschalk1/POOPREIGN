# Daybreak addon: run design (owner's vision, 2026-12-23)

Read with DAYBREAK_ADDON_CONTRACT.md (places, number ranges, rules) and DAYBREAK_ADDON_PLAN.md. Where they differ, this wins.

## What the owner asked for
1. An import that Daybreak also has is disabled. Daybreak's version is used.
2. Every other enemy type and every encounter must be able to appear in a run: point of interest, camp, field boss, evergaol,
   night boss, or the enemies before a night boss. It has to make sense for that enemy.
3. Hollow Knight / Silksong fights are in runs too: hard ones are night bosses, the few easier ones evergaols.
4. MHW weapons are in the loot pool. Later in MHW = higher rarity.
5. HP and damage are scaled for enemies, bosses and weapons. MHW weapons do more damage overall than normal ones (harder to use).
6. Every boss has boss HP, inside vanilla Nightreign's range (lowest to highest vanilla boss). No fight takes forever.
After his first run: "Giant Slave is not a boss", and he met none of his ordinary enemies. Bazelgeuse as a field boss was good.

## Lead decisions
- Night pool: only fights that are real bosses in their source game (registry kind `boss`). Out of the night pool:
  ds3 giant_slave, massive_giant_slave, pus_of_man, pus_of_man_castle, monstrosity_of_sin, judicator, carthus_sand_worm,
  stray_demon; sekiro mist_noble, shichimen_warrior, blazing_bull, chained_ogre; ror2 claybruiser, lemurianbruiser; mhw great_jagras.
  These become field bosses, camp chiefs or strong camp troops. Weak early source bosses belong to Night 1, never Night 2.
- Ordinary enemies: spawn in three ways, all of them used: (a) new camp / location variations, one source game per camp,
  (b) the opening wave before a night boss, from the boss's own game where it has troops, (c) open-world groups.
  They must be COMMON: a normal run should show imported ordinary enemies on both days. Daybreak's own content stays the majority.
- HD2 units come as patrols / camps and as the wave before a factory or war strider. void jailer only in Voidling's wave;
  long_arm_centipede only in a wave. Child actors, phases, clones, projectile hosts need no spawn of their own.
- Hollow Knight evergaols: paintmaster_sheo, lost_kin, god_tamer, winged_nosk, silksong_savage_beastfly, silksong_moorwing.
  Night 1: hornet_sentinel, failed_champion, watcher_knights, white_defender, soul_tyrant, grey_prince_zote, great_nailsage_sly,
  silksong_widow, silksong_last_judge, silksong_trobbio, silksong_seth.
  Night 2: pure_vessel, nightmare_king_grimm, absolute_radiance, sisters_of_battle, silksong_cogwork_dancers, silksong_karmelita,
  silksong_grand_mother_silk, silksong_lost_lace.
- HP by role, measured from vanilla Nightreign's own bosses of that role: evergaol / field boss, Night 1, Night 2. A whole fight
  (all phases and bodies) gets one budget. Absolute floor / ceiling = lowest / highest vanilla boss. This replaces the old
  "MHW quest HP x1.832" rule (Fatalis 121k) and the Hollow Knight exceptions. Inside a band, order by source progression.
- MHW weapons: about 1.2-1.35x the sustained damage of a native weapon of the same rarity and upgrade state, more on slow classes.

## Who owns what (nobody writes another stream's files)
| Stream | Worker | Files | Output |
|---|---|---|---|
| lead | Claude main | build_addon.py, regulation.py, content.py, chr_*.py, DLL installs, launches | the addon |
| runs | Claude worker | tools/daybreak/encounters_stream.py, new runs_*.py | extracted/daybreak/encounters |
| hk | Claude worker | new tools/daybreak/hk_*.py, src/lab/arena2d.*, src/lab/hollow_knight.*, src/hk, data/arenas | extracted/daybreak/hk |
| balance | Codex Astra | new tools/daybreak/balance_*.py, data/daybreak/balance_targets.json | extracted/daybreak/balance |
| loot | Codex Astra | tools/daybreak/weapons_*.py, new loot_*.py, src/lab/mhw_weapon.*, data/weapons | extracted/daybreak/weapons |

Shared hand-over points:
- Maps: hk owns m48_51-m48_79 except m48_60 and m48_70 (m48_N0 are the game's own arenas) and the evergaol tiles m46_60, m46_70, m46_80 (files and their LotResultSmallBaseAndSpot rows).
  runs owns every other map, common.emevd, common_func and LotResultPlayAreaParam.
- `data/daybreak/hk_arenas.json` (hk writes it FIRST, before building): {"night":[{"map":4850,"night":1,"boss":"pure_vessel","name":"..."}]}.
  runs reads it and gives those arenas the same layout odds as other bosses; missing file = none. `"ready": false` entries are ignored.
- `data/daybreak/balance_targets.json`: {"targets": {"<registry id or hk.<key>>": {"role","fight_hp","actor_hp","attack_multiplier","basis"}}}.
- native manifest: runs writes root/data/poopreign/native_manifest.json; hk writes root/data/poopreign/hk_manifest.json, never the former.
- Merge order of rows.json: chr, weapons, encounters, hk, balance. balance may edit NpcParam rows made by encounters / hk.
- Never delete a stream's existing output before the new one is complete.
