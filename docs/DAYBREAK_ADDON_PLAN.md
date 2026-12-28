# Plan: our mod as a Daybreak addon (decided 2026-12-22, built the same day)

Evidence: placements in Daybreak's 201 maps against the extracted original maps, and its regulation against the game's.

## How Daybreak adds enemies

- 86 maps of its own (1,916 placements); most original maps keep their enemies.
- Night bosses: one arena map each, with helper enemies placed in the same map.
- Field boss tiles (m46): one tile holds several bosses. Each has its own variation number and event calls;
  LotResultSmallBaseAndSpot picks the variation. 29 of 31 existing tiles changed.
- Camps / locations: new tiles registered in SmallBaseMapVariationParam (3010, 3020, 3040, 3230, 3440, 3450, 3820, 3830,
  4010, 4080, 524x, 525x) and placed by LotResultSmallBaseAndSpot; small group maps 4931-4938 and 4991-4998.
- Open world (m60): direct edits, 27 swaps and 19 additions in 32 of 46 maps.
- Invaders: 50 new SmallbaseInvationNpcParam rows. Deep of Night: 5,568 mutation rows.
- Most added ordinary enemies are Elden Ring / Nightreign ones. Models new to the game are mainly bosses and their helpers.

## Decision

1. Base = Daybreak's own files, read from the user's install at build time. Our output is a second me3 package loaded
   after it, with its own save. Daybreak's files are never edited or shipped. A Daybreak update means a rebuild.
2. Where both mods have a boss, theirs is used and ours is left out of the package (sources kept).
3. Night bosses: one arena map per boss (as Daybreak does), replacing our "one seed, one Night 1 and one Night 2 boss
   baked into every arena". m47 / m48 / m45 have about 280 unused map numbers together. Equal chance per boss.
4. Field bosses: more variations on the m46 tiles, or new tiles. Never replace a Daybreak boss.
5. Ordinary enemies: whole new camp variations / tiles, one source game per camp.
6. RoR2, MHW, Valheim, Minecraft and Helldivers actors keep our DLL controllers, which already adopt enemies placed in maps.
7. common_func / common events: append our own ids to Daybreak's copy, never replace theirs.

## Problems to solve

- 6,034 table rows use the same new id with different contents (Bullet 2,801; AtkParam_Pc 1,681; AtkParam_Npc 785;
  SpEffectParam 463; BehaviorParam 161; NpcThinkParam 42; NpcParam 9...). Dropping duplicate bosses removes some; the
  rest of ours must be renumbered together with every reference (TAE, AI, FXR, DLL configs).
- 18 character numbers with different contents (DAYBREAK_OVERLAP.md).
- Our DLL checks tables against exact row counts: params.json must be regenerated for the combined regulation.
- The 520 layouts are shared: each added boss lowers the others' odds. Whether more layouts can be added is untested.
- Our endless loop, custom Nightlords and invasions edit the same tables; they stay off until the basics work.

## Order

1. Proof: one RoR2 and one MHW boss on Daybreak's regulation, spawned in the arena.
2. The same two as real night bosses in their own arenas, played through to the next day.
3. Batch tool: all unique bosses, then field bosses, then camps.
4. Weapons, then loop / Nightlords / invasions.

## State (2026-12-22, 23:55)

Rebuild, game closed, from the project folder with `tools/.venv/Scripts/python.exe` and PYTHONUTF8=1:
`tools/daybreak/weapons_stream.py`, `chr_stream.py`, `encounters_stream.py`, `chr_stream.py shared`, `build_addon.py`, `check_addon.py`.
`build_addon.py --proof` forces Stone Titan (Night 1) and Rathalos (Night 2). check_addon lists 23 boss.json of dropped bosses: expected.

Content: 95 night arenas (m47), 38 field boss variations, 5 camps, 31 MHW weapons, 25 characters renumbered to c69xx.

Proven in game: proof run Night 1 -> Day 2 -> Night 2 -> Day 3 portal; 26 bosses/enemies in the arena (6 of them renumbered);
long sword and lance on Daybreak's player files; guard (646 -> 40, held past 6 s). Full build: hub and arena only.
Not tested in game: a run on the full build, field bosses, camps, wave soldiers dying with the boss, Gundyr's phase 2, the other nine MHW classes here.
One crash (nightreign.exe+0x211FAC0) before the merged menu icons were packaged; not seen in the 4 launches since.
Known gap: a raid can start in one of our camps after it was cleared.
Off then: endless loop, custom Nightlords, invasions (loop and invasions are on since 2026-12-23, see the end).

## Owner's first run (2026-12-23) - open points, wait for the owner's vision first

- Full build ran Night 1 -> Night 2 -> Nightlord without a logged crash. Log: PoopreignDaybreak/logs/bosslab.log from 23:53.
- ds3.giant_slave (m47_31) was Night 1 boss: not a boss. ds3.massive_giant_slave (m47_35) is in the pool the same way. Review the whole night list with him.
- No imported ordinary enemies seen: they exist only in the 5 camp variations, never in the open world or Daybreak's own camps.
- Bazelgeuse field boss slot (m46_63 variation 5) was adopted and active: he liked it.

## State 2026-12-23, 15:15: run design built, NOT launched (owner: "dont test yet")

Design: DAYBREAK_RUN_DESIGN.md. Assembled into C:\GameMashups\PoopreignDaybreak; the build before it is C:\GameMashups\PoopreignDaybreak_before_1223.
Rebuild order (game closed): content.py, chr_stream.py, weapons_stream.py, hk_stream.py, encounters_stream.py, balance_stream.py + balance_check.py,
`chr_stream.py shared`, build_addon.py, check_addon.py, check_final.py. DLL: build_hk (only the addon gets it, bin/ is unchanged).
- Lead changes after the workers: damage aims at vanilla's uncapped raw role median (Astra's cap gave a third of it); Pure Vessel and Watcher Knights moved
  from m48_50 / m48_60 (the game's own arenas) to m48_69 / m48_71; TUNG's jumpscare kill kept (Astra's override is not packaged).
- First in-game tests, in order: .agent-reports/hk.md test A (does the sky floor exist in a run), then .agent-reports/runs.md list, then weapon drops and upgrades.
- If Hollow Knight's sky floor is missing, the DLL ends the host after two tries: the night passes WITHOUT a fight and pays.

## State 2026-12-24: first play tests of the full build (test copy C:\GameMashups\PoopreignTest, solo, Limveld)

Works in game: open-world RoR2 / Valheim / DS3 / Sekiro / Minecraft troops, both raid kinds (pillagers, HD2 dropships, reward), Hornet Sentinel and Sisters of
Battle (2D fight, one payout), Fatalis, Radobaan, Bazelgeuse, Voidling, Mithrix (steals the items in phase 4, gives them back), False Son (three phases),
losing a run (reset), beating a Nightlord -> loop 2 with items, weapon and runes, also over a restart, 11 MHW weapon classes, item HUD, 20 native-effect items.

Fixed:
- Crash seconds after landing (nightreign.exe+0x280A0AA): payloads in 7 chr archives were not on 16-byte boundaries. `binder_layout.py`; check_addon.py tests it.
- Raids: never started solo (a placeholder player counted as company), then found no ground (no depth image without RoR2 enemies near).
- A Hollow Knight night could pay early: native item effects killed the invisible stand-in. Claim effect 99991010 now cuts all damage to 0.
- Items ignored teams 7, 9, 24 and 33, so every Nightlord and many bosses. items_stage.py.
- False Son died at 66 % HP: his phase clip carried a Death State event. `check_death_clips.py` tests all RoR2 actors for it.
- Voidling's beam, charge effects and warning areas stayed up to 20 s after their state ended. ror2_ai.cpp (destroyed as in the source).

- An MHW weapon in hand could pull the player off the arrival hawk (7 of 17 arrivals, 2 into the sea): the hand-back timer of a map or interact press ran out in
  flight. mhw_weapon.cpp `CarriedTick`: hands off while something carries the player. 7 of 7 arrivals fine since. Spirit tree hawks use the same rule, not tried.

Not seen in game: items from chests (the flags are checked offline only), picking up a raid's reward orb, multiplayer, Page's Bell companion (switched off).
Test traps: test_run.sh turns `invincible` on itself; the same boss on both nights never starts (0 of 520 real layouts have that);
a night-2 arena used on night 1 ends the run's nights at once.

Installed in C:\GameMashups\PoopreignDaybreak 2026-12-24 10:20 (13/13 CTest, check_addon, check_final, check_death_clips clean). Build before it and the save: backups/PoopreignDaybreak_20261224.

## State 2026-12-24, 21:20 (evening session, installed)
- Characters spawned by the DLL sit in ChrSet 17 in Limveld (76 slots). Only set 15 was released, so after 76 spawns raids and 2D night bosses stopped appearing.
  chars.cpp `kCreatorSets`. Proof: 109 spawns in one session, 0 failed, slots reused.
- Terraria: a whole night 1 played (Eye of Cthulhu: start, floor, win, one payout, return, day 2; damage by `terrahit`). HUD over the backdrop = alpha of the game's HUD layer
  (d3d12_overlay.cpp). One boss bar in an expedition. Empress colours in terraria_core.cpp (ray strength estimated).
- MHW: Teostra's 16.5 m supernova, Xeno'jiiva's eruptions, Nergigante's spike bursts (`mc_fx::Shards`) seen in game. RoR2 hurt boxes: 32 outliers -> 0 offline, not fought.
- test_run.sh measures the window before each click (the title resizes it).

Open: the player's body looks sunk into the 2D floor for a moment in some poses (feet position correct); Diablos' no-hit flag while buried is refused by the layout guard
(`chrDebugFlagsVerified`), his body is 15 m down anyway; rare crash nightreign.exe+0x211FAC0 on opening the expedition menu (12-22, 12-24), the log now prints "called from:".
Installed in C:\GameMashups\PoopreignDaybreak 2026-12-24 21:17 (17/17 CTest, all three checks clean). Build before it and the save: backups/PoopreignDaybreak_20261224_evening.

## State 2026-12-25, night (see "Installed" at the end of this section)
- 2D fights, performance. Hollow Knight: world, textures and sounds are read on workers while the player falls to the deck (`hollow_knight::Prepare/Ready`), the combat core no longer
  copies json. Real Widow night: fight opens 0.4 s after landing, 0 of 1200 frames over 25 ms. Terraria: the music was decoded whole on the game thread (1 s per MB, 3-10 s
  freeze in every fight); `audio::StreamVoice` streams it. The eight 2D hooks are enabled in one go (0.27 s hitch at the session's first 2D fight).
- `perf:` log line every 10 s in 2D fights and test mode: frame / overlay / tick, avg / p99 / max.
- Testing: `arena2d <id>` has no sky deck, Hollow Knight fights then end with "missing ground support". Use a real night (`test_regulation.py --night1 <map digits>`, logs/f24/round16.sh).
  Monsters need open ground: `test_night.py N --no-skip` first, the expedition's start point is walled in by ruins.
- MHW decisions: docs/MHW_MONSTER_AI.md "Free fights". Xeno'jiiva had no wing membranes (groups 1, 2; also 7, 10, 19): mhw_extract.py `LAYERS`.
- A 2D night opens within 100 m of its invisible host (was 45 m; the map ends an unclaimed host after 45 s, so a player at the circle's edge skipped the boss).
- Fatalis: wide breath on a 60-90 s mode (0x10E).

Installed in C:\GameMashups\PoopreignDaybreak 2026-12-25 04:07 (17/17 CTest, all three checks clean, save untouched). Build before it and the save:
backups/PoopreignDaybreak_20261225_before_night.

### 2026-12-25 08:40: DLL replaced (Grand Mother Silk, Absolute Radiance)
- Backup: backups/PoopreignDaybreak_20261225_dll_before_silk. Details: docs/2D_ARENAS.md, last section.
- The rare crash nightreign.exe+0x211FAC0 is the GAME'S reaction to an NVIDIA driver reset (nvlddmkm 153 / LiveKernelEvent 117 about 20 s earlier; 12-22 23:17, 12-24 20:16, 12-25 08:22). Not tied to a menu or boss. Open: whether our overlay triggers the hang (DRED breadcrumbs in the test build would tell). The PC also had driver faults (141) in October.

## 2026-12-26: Boss Lab arenas and Weapons page (built offline, not seen in game yet)
- The arena buttons did nothing: the trigger effects (669901xx) were in the regulation, but `award_events` wrote `warps=[]`, so Daybreak's common.emevd had no warp event.
  `encounters_stream.py` now adds WARPS / CLEARS / QUIET from `tools/lab/install_lab_warps.py` (m16_00, m16_10, m16_11, m18_00 without fight music while flag 7599 is on; back in the Hold the flag goes off).
- `encounters/root/data/weapons/awards.json` lists the items this build hands out; the Weapons page offers only those (before, 35 Elden Ring weapons the addon does not have stood on top).
- New weapon files `data/weapons/{nw,mc,vh}_*.json` with a `weapon` entry get their award event and menu line by themselves; optional `plain` = the menu's short description.
