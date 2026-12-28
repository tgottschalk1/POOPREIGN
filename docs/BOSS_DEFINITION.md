# Boss definitions

Every boss is a folder `bosses/<SourceGame>/<Boss>/` with a `boss.json`. The Boss Lab discovers them at startup and
on **F12 (reload)** - no code changes for a new boss. Comments (`//`) are allowed.

```jsonc
{
  "id": "ds1.taurus_demon",                 // unique, stable
  "display_name": "Taurus Demon",           // menu name
  "source_game": "Dark Souls Remastered",   // menu group
  "status": "playable",                     // playable | in-progress | planned (only playable can spawn)
  "spawn": {
    "model": "c2250",                       // Nightreign character id (imported bosses get their own)
    "npc_param": 225000000,                 // NpcParam row in Nightreign's regulation
    "think_param": 225000000,               // NpcThinkParam row (AI); 0 = no AI
    "chara_init_param": -1
  },
  "health_bar_name": "Taurus Demon",
  "test_arena": { "spawn_distance_m": 16.0 },  // in front of the arena anchor (+Z)
  "source": { },                            // free-form: original ids/files in the source game
  "notes": "shown in the menu"
}
```

## Per-boss pipeline files (next to boss.json, Milestone 4)
| File | Written by | Used by | Content |
|---|---|---|---|
| `anim_purposes.json` | hand (with evidence) | `ds1_anim_list.py` | purpose of each source animation + evidence + confidence (confirmed / likely / unconfirmed) |
| `rig_map.json` | hand | `NrTool nr-rig-retarget` | donor bone name -> boss bone name, only where names differ beyond case/space/underscore |
| `graph_map.json` | hand | `NrTool nr-graph-remap` | Nightreign graph role id (CMSG animId) -> boss animation id; optional `requestable_ranges`, `event_slot_prefix` |
| `animations.json` | `ds1_anim_list.py` (generated) | Boss Lab animation test mode | id, name, duration, loop, source file, category, `request` (the NR id the Lab sends to play it) |

Planned extensions (added when the pipeline needs them, all optional): `assets` (converted files in the me3
package), `animation_set`, `ai` (script file), `stats` (HP / damage scaling), `boss_bar` (game boss bar text id),
`arena` (named arena per boss).

## M5 import and controller configuration

A DSR boss can declare `"import": {"donor":"c4600", "params":"params.json",
"graph_map":"graph_map.json", "rig_map":"rig_map.json",
"animation_purposes":"anim_purposes.json"}`. Build it with
`tools/.venv/Scripts/python.exe tools/convert/build_boss.py <boss folder>`.
The builder uses fresh intermediates, validates animation coverage and combat
rows, backs up previous generated files, and writes build_report.json under
extracted/build. DS1_GAME_DIR is the DSR installation; NR_GAME_DIR is Nightreign's
Game directory. All configured imports are merged into a single regulation.
Duplicate imported rows and implicit replacement of vanilla rows are rejected.
NrTool permits deliberate vanilla edits only with row `allow_existing: true`.

`"controller": {"type":"ds1-table", "config":"ai.json"}` selects the DLL
controller. ai.json supplies movement/turn IDs, weighted distance bands, attack
ranges/combos, recovery/reposition rules, reaction IDs, and required `death` clip
ID. Every referenced clip must have a positive duration in animations.json.
The dedicated NpcThinkParam disables native logic and battle goals; F9 controls
the DLL controller. The controller preserves a commanded heading across native
quaternion resets, reconsiders unreachable attacks after each approach clip,
and requests its death clip once at HP zero even when paused.

Spawn placement uses the arena anchor plus the configured distance along world
Havok +Z. Use F10 on clear ground before spawning; scenery can obstruct this spot.
Discovery waits for the
verified controlled-player slot; an arbitrary PlayerIns RTTI match can be an NPC.
`tools/combat_report.py <boss folder> <log> <output.json>` reports observed combat
from the newest log session without inferring full encounter success.

## Controller extensions (ai.json, 2026-10-05)
All optional; omitted keys leave existing behaviour unchanged. Loaded and validated by `src/lab/boss_ai.cpp`.

| Key | Meaning |
|---|---|
| `attacks.<id>.aim_tolerance_deg` | Finish turning to within this angle before starting the clip (ranged casts). Default 180. |
| `stagger` `{threshold, clips, reset_time}` | Controller poise. Non-lethal damage accumulates; reaching `threshold` (HP damage, convention DS1 poise x4) plays a source reaction. `clips` is one clip or four (front/back/left/right). Hits taken during a reaction do not count. Needed because Nightreign's native damage path does not start imported reaction clips. |
| `rear_attacks` `{weights, max_dist, chance}` | When the target is behind (>120 deg) and within `max_dist`, roll `chance` once and play a weighted rear attack without turning (no target tracking during it). Weights reference `attacks`. |
| `heal` `{clip, below_hp, chance, amount, cooldown, at}` | Self-heal action (source item use). Below `below_hp` x max HP, roll once per `cooldown`; restores `amount` x max HP at `at` seconds into `clip` (must be in `attacks`). |
| `low_hp_variant` `{below_hp, offset}` | Below the HP ratio, every clip `id` with a requestable `id+offset` variant is replaced (Sif limp, offset 1000000); only attacks with a variant are selected and running becomes walking. |

## Import extensions (boss.json `import`, params.json)
| Key | Meaning |
|---|---|
| `import.projectile_events` | `projectile_events.json`: source TAE type-2 bullet releases copied with a native template suffix (`tools/NrTool/NrProjectileEvents.cs`). |
| `params.projectiles.<srcBullet>` `{id, donor_bullet, attack_id, donor_attack, drop_effects}` | Source bullet physics/damage on a native visual donor (see DS1_NATIVE_PROJECTILES.md). Pure emitters (no source attack) need only `id`/`donor_bullet`. `drop_effects` lists reviewed source SpEffect fields to zero. |
| `import.dummy_copies` | `{"copies": {"<new id>": <existing id>}}` - add native-convention dummies (e.g. 300+ enchant points) copied from source dummies (`NrTool flver-dummies`). |
| `params.resident_effects` | SpEffectParam (+ optional SpEffectVfxParam) rows and an NpcParam `spEffectID*` slot. NOTE: Lab spawns do not apply NpcParam resident slots. |
| `import.resident_speffects` | `resident_speffects.json`: TAE event 66 keeps listed SpEffects active in every animation except excluded ones (`NrTool tae-speffect`). Visual result for Gwyn's flame NOT achieved yet (see ledger). |

## Sekiro roster extensions (2026-10-09)

Generated by `tools/convert/build_sekiro_enemy.py` from `data/sekiro_roster.json`; do not hand-edit generated
`ai*.json` / `animations.json` (rebuild instead).

- `boss.json` `companions`: `[{"id": "sekiro.brown_ape", "offset_m": [6, 2]}]` - registry entries spawned after this
  one (offset from its spawn point), each with its own controller, despawned with it (Headless Ape Duo). A
  companion-only entry has `"spawnable": false`.
- `ai.json` `phases`: `[{"below_hp": 0.5, "transition": [12001, 100021000], "config": "ai_phase2.json"}]` - one HP
  pool; when HP falls below the threshold (and no critical receiver is active) the transition clips play as owned
  reactions, then the phase table (same schema, no nested phases) replaces the active controller table. Used by
  Guardian Ape (headless revival) and Isshin (spear/gun/lightning).
- Action ids `9000NN` are source acts (`ActNN` of the original battle goal), `8xxxxxx` their combo follow-ups;
  `source_acts` in `ai.json` records the original act chains, approach distances and Activate weights.
