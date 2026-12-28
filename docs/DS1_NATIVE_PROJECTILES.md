# DS1 projectiles with Nightreign visuals

Existing imports can opt into `params.json.projectiles`. Each source Bullet
row maps to independent destination Bullet and AtkParam_Npc rows, with native
donors for target-only fields and visuals. DS1 BehaviorParam refType 1 retains
its original judge ID and points to the new projectile row. Existing critical
rows are preserved by the normal combined parameter build.

`tools/convert/ds1_projectile_params.py` transfers reviewed physics, projectile
collision settings, physical/elemental damage, poise damage and knockback.
Source SFX IDs are deliberately never copied. Visuals come from the selected
native Bullet donor. Source child bullets require explicit mappings; source
status effects and shooter AI references currently reject conversion.

`NrTool tae-projectiles` preserves release timing and the first 16 source
bytes of explicitly configured type 2 events. DS1 and NR share dummy ID,
attack index, judge, attachment, enable and state-info fields. NR adds an
offset/source suffix, taken from a reviewed real native event. Zero offset
and body-dummy source are required. Exact times and payloads are checked after
serialization. The ordinary event converter does not globally enable type 2.

The first configured existing enemy is Undead Assassin:

- Source character c2520, clip3006, judge160, hand dummy11.
- Release window0.93333334–0.96666664 seconds, from original DS1 TAE.
- Source Bullet25200 and attack25200, native visual donor Bullet10170000
  referenced by Nightreign EquipParamGoods1700.
- Destination Bullet92520000 and AtkParam_Npc92520000.
- Native suffix from c4350 clip3024 judge301, body source and zero offset.
- Original ranged selection weights restored:65 at distance8+,20 at5+;
  original attack range5–15m, no post-attack spacing.

Parameter collision checks and field-by-field regulation roundtrip pass.
Focused gameplay verified two87-damage hits at roughly7.5m with original
5-15m attack limits. Temporary knife-only selection was restored afterward.
Close-range diagnostic throws also dealt87 damage; they are separate evidence
because that diagnostic temporarily relaxed the minimum attack distance.

`aim_tolerance_deg` is an optional per-attack controller gate. Existing attacks
default180 degrees and retain their behavior. Assassin knife uses5 degrees:
the controller finishes facing the target before beginning the locked-facing
windup, retaining the chosen action while turning. This is a runtime adaptation,
not a source AI value. Moving-target/terrain coverage and audio remain pending.

Manus dark magic and other projectile chains require their own visual donors
and mapping; this tool does not make those attacks complete.

## 2026-10-05 roster rollout
Native visual donors are chosen from bullets whose `sfxId_Bullet` is in
`/sfx/sfxbnd_commoneffects` (always loaded), e.g. Lightning Spear 10690000/10690050,
Darkness 10653000, Gravity Stone Chunk blast 10307004, Dragonfire 10700000,
Shattering Crystal 10450000, Fire Pot blast 10030001, Magic Pot blast 10066001,
Great Glintstone Shard 10400100, Rock Blaster slam 10411000; invisible emitters copy
10301000 (no sfx). Release template for c4600-behaviour imports: c4600 anim 3000 judge 101.

| Character | Source bullets -> destination | Clips (judges) |
|---|---|---|
| Ornstein | 52700->95270000, 52701->95270100 | 3011 (210), 3016 (250) |
| Manus | 45000/45009/45010/45011/45020/45021 -> 99450000..99450500 | 3012 (500), 3013 (510, 511), 3014 (520) |
| Artorias | 41500/41501/41510 -> 99410000..99410200 (5510 shooter buff dropped) | 3012 (500), 3013 (510) |
| Bell Gargoyles | 53500/53501 -> 95350000/95350100 | 3011 (400), 3026 (330) |
| Crystal Golem | 27100-27104 -> 92710000..92710400 (SpEffect5295 dropped) | 3004 (140) |
| Golden Crystal Golem | 27110-27114 -> 92711000..92711400 | 3004 (140) |
| Demon Firesage | 22310-22313 -> 92231000..92231300 | 3006 (160), 3007 (170) |
| Stray Demon | 22300/22301/22305/22306 -> 92230000..92230300 | 3006 (160), 3007 (170) |
| Iron Golem | 23200 -> 92320000 | 3012 (220) |

Not converted: Armored Hollow firebomb (source weight 0 in normal Activate), Smough 13008
and Balder/Soldier crossbow variants (clips belong to other variants/phases), Engorged
Zombie 3006/13003/13004, Asylum Demon 22320 (source row missing).
Build-time checks pass for all; in-game, only Gargoyle breath selection was observed (smoke run).
Per-attack visual/aim/damage checks remain pending.

## 2026-11-16: aimed projectiles for new imports (Pinwheel)
A DLL-driven NPC has no engine target or attack direction, so a converted DS1 bullet leaves along an arbitrary launch
direction: Pinwheel's fireballs flew up / sideways and never hit beyond 3 m (Kalameet's breath works only because its
streams spawn wide at the mouth). Four independent problems, each with an opt-in fix:

| Problem | Symptom | Fix (config) |
|---|---|---|
| DS1 release events with Enable = 0 (all of Pinwheel's) - DS1 still fires them, NR skips them | no bullet at all | `projectile_events.json` `"force_enable": true` |
| DS1 attachment type 0 | bullet not placed on the dummy | `"attach_type": 1` (as Kalameet's working events) |
| Release dummy on a twisting bone points away from the target at release | search never locks | `"release_dummy": {"<judge>": <dummy>}` - use a root-aligned fixed dummy or a forward torso dummy per clip, chosen by test |
| No target / launch direction | misses | `params.projectiles.<id>.aim`: RoR2 recipe - target search 69990101 + lockShootLimitAng 90; straight single shots home at 360 deg/s and release 0.5 m out (`homing_stop`); source-homing shots keep their rate |

Player-spell donors (Flame Sling) carry player-only flags: put their resident effects on the 10301000 emitter with
`sfx_bullet` / `sfx_hit` instead. Tools: `tools/ds1/native_bullet_donors.py [name filters]` lists resident-effect
donors with Smithbox row names; `tools/ds1/source_summary.py <chr> <goal>` shows clips, TAE melee/bullet judges,
bullets and the battle script's act weights. Pinwheel agent results: 3000 3/4 at 8 m, 3001 3/4 at 10 m, 3006 3/3 at
6 m, 3007 2/3 at 7 m (fast 20 m/s shots are outrun at 12 m: 1/5).
