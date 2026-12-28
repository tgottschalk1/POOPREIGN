# Guns and strikes, second version (owner's order, 2026-12-26 17:05)

Owner, verbatim: "lets just make guns based on real life guns that shoot bullets. I want a few shotguns of different rarity, a few rifles, a few snipers, one or two
rpgs, a few smgs/pistols. They will all be at least epic though since guns are prolly finna be op. I want them to play just like your playing hd2 tho where you can dive
and stuff which you alr kinda built. Make sure also that there are stratagem like stuff that are single use items that will be found or bought at stores just like other
consumables but they will be pretty rare. ... change the names to be original but keep them cool sounding ... keep the original function of them since its just lasers and
bombs at the end of the day. Make sure any explosions use the explosions found in nightreign via explosive barrels or explosive attacks that you might see in boss
movesets, to keep it in the realm of nightreign."

Replaces the look and roster of docs/NIGHTWATCH_GUNS.md. Its hard rules, movement (aim, dive, prone, roll) and interfaces stay valid.

## Design rules
- Guns: ordinary modern / 20th century firearm TYPES (pump shotgun, bolt-action rifle ...), steel, wood, polymer. Our own designs: no real maker's name, model
  number, logo or exact copy of one real product; no weapon of any other game or film.
- Strikes: only the general function (a bomb, a barrage, a beam). Own names, icons, text, sounds, beacon. No names, logos, icons, input codes, voice lines, ships or
  jets of another game. Do not read extracted/hd2 or use tools/hd2.
- Explosions, fire, smoke, impact dust, debris, scorch and beams: NATIVE Nightreign / Daybreak effects (explosive barrels, boss attacks), with their native sounds.

## Guns (tier 2 = epic, 3 = legendary; nothing lower). Old four keys keep their ids and become the first four marked *.
| key | name | type | tier | behaviour |
|---|---|---|---|---|
| nw_gravebloom * | Marrowgate | pump shotgun | 2 | 6 shells, 9 pellets, shell by shell reload |
| ar_dustwarden | Dustwarden | sawn double barrel | 2 | 2 shells, both in quick succession, huge up close, fast break-open reload |
| ar_tollkeeper | Tollkeeper | automatic magazine shotgun | 3 | 12 shells, 3.5/s, magazine reload |
| nw_cinderhail * | Harrow | assault rifle | 2 | 30 rounds, 10/s |
| ar_palisade | Palisade | semi-automatic battle rifle | 2 | 20 rounds, hard single shots, good at range |
| ar_threshold | Threshold | belt-fed machine gun | 3 | 100 rounds, 12/s, strong recoil, very steady when prone, slow reload |
| nw_longvigil * | Farwarden | bolt-action sniper | 2 | 5 rounds, no charging any more, scope zoom while aiming, pierces 1 |
| ar_stillwater | Stillwater | semi-automatic marksman rifle | 2 | 10 rounds, 3/s |
| ar_lastword | Last Word | heavy anti-armour rifle | 3 | 5 rounds, slow, pierces everything, breaks posture, pushes the shooter back |
| nw_kilnmouth * | Doorbreaker | single-shot rocket launcher | 2 | 1 rocket, 4 m blast, long reload |
| ar_kingsfall | Kingsfall | four-tube rocket launcher | 3 | 4 rockets, light homing to the lock-on target |
| ar_wasp | Wasp | submachine gun | 2 | 32 rounds, 14/s, full walking speed while aiming |
| ar_curfew | Curfew | pistol | 2 | 15 rounds, as fast as you click, quick reload, full movement |
| ar_ironvow | Iron Vow | heavy revolver | 3 | 6 rounds, very hard hits, stagger |
Balance: strong but not a boss deleter: sustained damage 1.1 to 1.4 x a native weapon of the same tier for epic, up to 1.6 x for legendary, reloads included.

Strike damage (the owner, 2026-12-26: "a shit ton", they are used once): each hit deals its plain damage or a part of the target's full HP (`share_hit`), whichever is more. A whole strike takes on average 40 to 55 percent of a boss, in every loop; a hit of a multi-shell strike never takes more than 20 percent. Bosses keep their last HP point.

## Strikes (single-use items; thrown beacon as before; never hurt players)
| key | name | effect after the beacon lands |
|---|---|---|
| st_skylance | Skyfire Lance | orbital laser: a thick beam from the sky for 12 s that walks to the nearest enemies, constant heavy fire damage |
| st_titan | Titan Barrage | about 15 huge shells over 12 s at random in a 20 m circle |
| st_marching | Marching Thunder | rows of shells that walk away from the thrower, 5 rows, 40 m |
| st_judgement | Judgement Spike | one instant shot from the sky at the strongest enemy within 40 m: enormous damage and posture |
| st_ironrain | Iron Rain | rapid fire from the sky for 5 s in a 10 m circle, many small bursts |
| st_widowbell | Widowbell | one very heavy bomb: falls, sticks for 1 s, 14 m blast, the largest explosion |
| st_scatter | Scatterwing | a run of cluster bombs: about 20 small blasts across a wide strip |
| st_talon | Talon Volley | three rockets, homing to the largest enemy near the beacon |
Rarity: about one per expedition found, plus sometimes one in a merchant's stock at a high price. At most 1 of a kind carried. The four old call-ins leave drops, shops and
menu; their rows stay so that saves keep loading.

## Ownership
| agent | owns |
|---|---|
| models | tools/nightwatch/models/*, assets/nightwatch/models/*, extracted/nightwatch/models/*, tools/nightwatch/data/draw_icons.py + assets/nightwatch/icons (guns and strikes) |
| data | tools/nightwatch/data/* (not draw_icons.py), data/weapons/nw_*.json, data/weapons/ar_*.json, data/nightwatch_ids.json, data/nightwatch_callins.json, texts, tools/daybreak/loot_imports.py, loot_check.py, data/daybreak/loot.json, shop rows |
| guns | src/lab/gunner*.{cpp,hpp} EXCEPT the Minecraft parts (TridentTick, QuickTick, Deal: another agent edits them right now), tests/gunner_test.cpp, tools/nightwatch/motions/*, tools/nightwatch/audio/* (gun sounds) |
| strikes | src/lab/callins*.{cpp,hpp}, tests/callins_test.cpp, src/lab/nw_fx.*, data/nightwatch_fx.json (section "native"), research of native effects |
| lead | lab.cpp, CMakeLists.txt, encounters_stream.py, build chain, every game test, install |
data writes data/nightwatch_ids.json FIRST with every id proven free: guns ar_* get model ids, icons, triggers, award events, leaves like the old ones; goods st_* below 2003180-2003999
as docs/NIGHTWATCH_GUNS.md explains. Before that the others work by key. Interface fields stay as in the old files; new ones: "tier", "zoom", "homing", "kind" (strike pattern name = key without st_).

## Interface asked for by the guns agent (2026-12-26, binding for data and models)
**Clip roles**, make_ids.py: append to ROLES in this order (860270 ... 860350): fire_pump fire_bolt fire_revolver prone_bolt prone_pump prone_reload reload_belt reload_break reload_revolver.
OWN / gun_clips: the old Cinderhail set (+1) and Kilnmouth set (+2) go away. Two shared SETS instead, guns of a set carry the SAME ids:
- +1 "pistol" (ar_curfew, ar_ironvow): idle aim walk_f walk_b walk_l walk_r throw_beacon fire_heavy fire_revolver reload_mag reload_revolver dive_f dive_b dive_l dive_r prone_idle prone_fire prone_crawl prone_reload prone_roll_l prone_roll_r prone_up
- +2 "launcher" (nw_kilnmouth, ar_kingsfall): idle aim walk_f walk_b walk_l walk_r throw_beacon fire_heavy reload_mag reload_shell_in reload_shell_one reload_shell_out dive_f dive_b dive_l dive_r prone_idle prone_fire prone_crawl prone_reload prone_roll_l prone_roll_r prone_up

**Weapon json**, new optional fields: "action": semi|auto|bolt|pump|break|revolver|belt|rocket; "one_handed": true (Curfew, Iron Vow); "aim_speed": share of the running speed while aiming (default 0.6, Wasp and Curfew 1.0);
"zoom": magnification while aiming (1 = none, snipers about 4 / 3 / 5); "homing": degrees per second (Kingsfall about 35); "spread_prone": degrees (default 0.4 x spread_aim); "recoil_side": degrees sideways per shot;
"recoil_pattern": optional [[side, up], ...] factors; reload.style: magazine|shells|break|belt|revolver|rocket (all but shells use loaded/free; clips are stretched to "free"). "charge" is null for Farwarden.
Rockets: gravity 0, speed about 45-60. Posture and hit level stay in "native" (judge 100 for every gun).

**Models**: origin = right grip, barrel forward, metres. Long guns: left-hand handle at (0, 0.035, 0.28) left/up/forward of the grip (so all long guns share one set of motions), magazine well near (0, -0.07, 0.11),
bolt / charging handle near (0.04 right, 0.08 up, 0.05 forward), bore 0.07-0.10 above the grip. Launchers: tube axis 0.13 above the grip, running back over the right shoulder, second handle at (0, 0.01, 0.20). Pistols: bore 0.06-0.09 above the grip.

## Native effects (written by strikes; guns uses them for rockets, muzzle flashes and impacts)

Written by tools/nightwatch/strikes/make_native.py from its table; also in nightwatch_fx.json, "native". Found in Daybreak 2.1.9's own param tables (Bullet, AssetEnvironmentGeometryParam).
All of them lie in sfxbnd_commoneffects, which is always loaded: nothing to merge. The sound is part of the effect (a sound node with the id below), so it plays by itself; "-" = silent.

| name | effect (sfx) | sound | found on | radius there | for |
|---|---|---|---|---|---|
| blast_small | 300125 | 300122 | Bullet 13030001: Fire Pot, the thrown pot's blast | 4 m | Iron Rain; a round that bursts |
| blast_flame | 524008 | 524008 | Bullet 100091105: burst of a charged Flame Sling; also an unnamed enemy's fire burst | 2 m | smaller than the pot, no smoke |
| blast_medium | 524028 | 524028 | Bullet 10610051: charged Giantsflame Take Thee (the Fire Giant's flame) | 3.5 m | Scatterwing; a light rocket |
| barrel | 800140 | 800140 | Bullet 87001000: EXPLOSIVE BARREL: AssetEnvironmentGeometryParam 217060, 217062-217065, 568451, 4698 break into bullet 87001000 | 5 m | Marching Thunder, Talon Volley, ring of Widowbell; rockets |
| enemy_fireblast | 800601 | 800601 | Bullet 100911: enemy or trap blast without a name; leaves ground_fire behind | 4 m | alternative to the barrel with burning ground |
| blast_large | 460000 | 460000 | Bullet 30900001: Wylder's charged Onslaught Stake: the largest amber explosion with smoke | 4.5 m | Titan Barrage, Judgement Spike, Widowbell; heavy rockets |
| blast_large_b | 460010 | 460010 | Bullet 30900006: Wylder's uncharged Onslaught Stake | 3 m | same look, two thirds of the size: rockets |
| blast_huge | 450633 | - | Bullet 2116: Devourer of Worlds (Rykard's serpent weapon): burst 10 m wide with a very bright glow | 10 m | centre of Widowbell only: the glow fills the screen when close |
| fire_column | 450342 | 450342 | Bullet 2031: Taker's Flames (Rykard's Blasphemous Blade): pillar of fire about 12 m high, 1.2 s | 1.7 m | foot of Skyfire Lance, Judgement Spike |
| ground_fire | 800602 | 800602 | Bullet 100912: burning ground left by enemy_fireblast | 5 m | burns 3 s with its bullet; then ends by itself |
| ground_magma | 450012 | 524504 | Bullet 2015: Eruption, lava pool | 1.5 m | burns as long as its bullet lives (4 s there) |
| dust_small | 690003 | - | Bullet 205260232: golem stomp: dust ring | 3.5 m | under small blasts |
| dust_medium | 690006 | - | Bullet 4770253: Valiant Gargoyle landing | 5 m | under large blasts |
| dust_large | 690009 | - | Bullet 4510921: Ancient Dragon landing | 8 m | Judgement Spike |
| dust_huge | 690011 | - | Bullet 4450230: Walking Mausoleum stomp | 11 m | Widowbell |
| shell_big | 524027 | 524027 | Bullet 10610050: charged Giantsflame Take Thee in flight: 1.2 m fireball with trail and light | 0.4 m | falling shells; a burning rocket |
| shell_small | 524002 | 524002 | Bullet 10601000: Flame Sling in flight | 0.2 m | small falling shells |
| rocket_flame | 524007 | 524007 | Bullet 10601050: charged Flame Sling in flight | 0.3 m | engine flame of a rocket |
| muzzle | 515000 | - | native muzzle flash, small (already used by the guns) | 0.5 m | guns |
| muzzle_big | 515010 | - | native muzzle flash, large (already used by the guns) | 1 m | guns, launcher |

**How to play them.** Guns: put the effect into your own Bullet rows: `sfxId_Bullet` of the rocket = shell_big or rocket_flame, `HitBulletID` = a blast row copied from the row in "found on" with your own
`atkId_Bullet` (a copy in AtkParam_Pc; stock enemy and barrel attacks exist only in AtkParam_Npc), `isHitBothTeam` 0, `spEffectId0-4` -1. Two effects at once (blast + dust): a second bullet as the blast's own `HitBulletID`, life 0.05.
At any world point without a weapon: `callins::native::Spawn(bullet, point, forward, target)` in src/lab/callins_native.hpp (game's own function at RVA 0x35A460 of nightreign.exe 1.3.3, bytes checked before the first call).
**Kingsfall / Kilnmouth**: blast_large (460000) + dust_medium for the big rocket, barrel (800140) for the small one. Do not use 450633 for a gun: its glow covers the screen.
**Not found**: a native beam from above in amber (1010 is a pale 48 m light shaft that needs 2 s to appear; 450472-450474 is blue; the fire pillars 635742 of c3570 are not in the common effects) and a native camera shake or scorch mark
on a bullet. The beam, the spike's flash, warning rings, the bomb's body, rocket trails and the shake are our own; everything that burns or explodes is native.

| strike | bullets (own rows, nightwatch_strike_rows.json) |
|---|---|
| st_skylance | blast: 9281100, fire: 9281104 |
| st_titan | blast: 9281110, with: [9281111], fire: 9281114, shell: 9281115, shell_speed: 90.0 |
| st_marching | blast: 9281120, with: [9281121], shell: 9281125, shell_speed: 90.0 |
| st_judgement | blast: 9281130, with: [9281131, 9281132] |
| st_ironrain | blast: 9281140, shell: 9281145, shell_speed: 90.0 |
| st_widowbell | blast: 9281150, with: [9281151, 9281152], ring: 9281153, ring_count: 6, fire: 9281154, land: 9281156 |
| st_scatter | blast: 9281160, shell: 9281165, shell_speed: 90.0 |
| st_talon | blast: 9281170, with: [9281171] |

## Damage after defence (measured 2026-12-27)
Nightreign takes part of every native hit away (def_phys 100 on every enemy). Measured at level 15 as the Guardian, still targets: Iron Sword 225 -> 121, Stone Sword 179 -> 96, atgeir 198 -> 107, Frostner 224 -> 121 (table values for the Wylder; the Guardian's attack is 10 % lower). Left: 60 %, the same for weak and strong hits. Guns, Monster Hunter weapons and thrown tridents write health directly and skipped that, so they were 1.67x stronger than the balance table said. `data/daybreak/native_share.json` (0.6) scales all of them; after a change run make_weapons.py --data data and the whole build with MHW=1. Strikes are not touched.

## Found by firing every gun in the game (2026-12-27)
- **Lost clicks and reloads.** The engine cannot start a clip again while the same clip still plays or fades. The second shot of a slow semi-automatic (Iron Vow, Stillwater, Tollkeeper, Farwarden, Last Word) dropped into the game's idle, the code took that for a hit reaction and let go of the gun. A repeated kick now goes through the aim pose for 0.05 s (`kKickAgain`); a slip into idle (id N000000) never lets go.
- **Dead gun at the start of a run.** While the game holds the body (flying in, landing) our clips do not start. After five tries the gun was off "until the next weapon change". It now tries again as soon as the game plays something else, at the latest after five seconds.
- The lab's instant-kill guard ("not a player hit; restored") is off while a strike runs.
- Test: `gun equip:<key>`, then ten clicks 0.2 s apart; shots, hits and the reload clip are in bosslab.log.
