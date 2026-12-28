# Lords of the Fallen (2023) -> Nightreign import

For the owner's own private mod, read from the owner's own Steam install. Never redistribute the extracted files.

## Pipeline (tools/lotf)
1. `lotf_mappings.py`: rebuilds the class layouts from the exe FILE (game never started) -> `extracted/lotf/lotf.usmap`.
   Pitfall: ClassParams counts are four int32 in this build, not packed bits; usmap type 16 = AssetObject, SoftObject = 17.
2. `LotfExport/` (dotnet, CUE4Parse NuGet, owner approved 2026-12-25): `ls <regex>`, `json <regex>`, `char <key> <mesh;mesh> <anim regex>`.
   Git Bash rewrites arguments that start with `/`: never start a regex with it.
3. `lotf_extract.py <key>`: raw -> model.json / skeleton.json / textures / clips. Space: p' = (-y, z, -x) / 100, a proper rotation.
4. `lotf_preview.py <key> out.png Clip:seconds ...`: poses the finished intermediate (check of the conversion).
5. `build_lotf_enemy.py <key>`: STAGES a native package in `extracted/lotf/build/`; installs nothing.
Roster: `data/lotf_roster.json`, ids c9840-c9899.

6. `lotf_auto.py <key>`: roster entry from the game's own montages, hit boxes and damage tables (all but the hand-made bellman and visage).
7. `lotf_audio.py key ...`: the clips' own Wwise events -> `extracted/lotf/audio/<key>/` (level matched to the other imports; cues marked "ours" were placed by us).
8. `batch.sh [-b] key ...`: 6 + 3 + 5 in one go. `-b` = clips unchanged.
9. `tools/daybreak/lotf_stream.py` stages all built creatures; `lotf_overlay.py` feeds them to encounters / balance / regulation; `rebuild_streams.sh` runs the chain.
   Waves, camps and open-world groups: `tools/daybreak/runs_themes.py`. Nothing of LotF is written to mod/, bosses/ or data/enemies.json.

## Pitfalls found
- A damage row without percentages uses its MotionValue (was read as 0 damage); Pieta's motion values are 0 too, there the row name decides.
- Some clips start metres off their origin (bell boss right diagonal 2.6 m, Hushed Saint idle 5 m): the extractor centres them.
- Strider: the game walks its stilts by physics. Its on-foot clips are raised 4.65 m; poke and tumble are the real stilt clips; the kick is left out.
- lightreaper, hushed and tancred meshes already hold their weapons.
- Camps 3210 and 3410 have no free raid slots; 3230 and 3420 are used.
- Combos: follow_ups / combo_at / combo_only / weights in valheim.json (src/lab/vh_ai.cpp), only read when present.

## Animation and model repair (night of 2026-12-26/27)
- Turning clips carry the turn in the root: the controller now turns the body by the clip's own curve (`valheim.json` -> `moves`: turn_left/right, left/right/back, close, yaw, staggers). Near a target whose attacks recharge it circles or steps back.
- `cloth.py`: what the source moves with cloth simulation is baked into the clips. Capes (bellman, hallowedbrother, venatorix, tancred) get 30 new bones behind the source's own; hair, bells, skulls, chains and belts swing in every clip that leaves them still. Raise `VERSION` there when it changes.
- A body that left its own root (Putrid Child stagger 2.1 m, Spurned death 3.8 m, Reinhold stagger 1.6 m) jumped back at the clip's end: the root follows the body in clips that end more than 0.3 m off. Raise `FORM` in `lotf_extract.py` when `one_clip` changes.
- Staggers have two levels. Long stun (`Stunned`): at 30% (boss) / 60% (enemy) of the health at most, the source values were above 100% for most enemies, so they never reacted. Short knock-back (`moves.light`, enemies only): 22% of the health dealt quickly, the clip that throws the body away from the hit, no snap round, no double damage, 4 s pause. Test: `BossControllerTests --registry <bosses>`.
- Two-sided materials are drawn from both sides, glow maps use the material's own colour.

## Roster (state 2026-12-25 16:50: all 21 assembled into PoopreignTest, offline checks pass; NOT run in any game yet, NOT in PoopreignDaybreak)
| Key | Who | Id | Attacks |
|---|---|---|---|
| bellman | The Sacred Resonance of Tenacity | c9840 | 8 |
| visage | Mendacious Visage | c9841 | 6 |
| hallowedbrother | Crimson Rector | c9842 | 15 |
| umbralassassin | Bringer of Stillness | c9843 | 11 |
| plagueknight | Carrion Knight | c9844 | 6 |
| rhogarhound | Rhogar Hound | c9845 | 4 |
| brotherknight | Pureblade | c9846 | 8 |
| marauder | Ruiner | c9847 | 8 |
| axesthrall | Raw Mangler | c9848 | 9 |
| venatorix | Sanctified Huntress | c9849 | 9 |
| radiantwitch | Abbess | c9851 | 3 |
| charredspirit | Seared Soul | c9852 | 5 |
| umbralmama | Womb of Despair | c9853 | 1 |
| strider | Shuja Strider | c9854 | 2 |
| putrid | Shuja Warrior | c9850 | 7 |
| pieta | Pieta, She of Blessed Renewal | c9860 | 5 |
| tancred | Tancred, Master of Castigations | c9862 | 14 |
| spurned | Spurned Progeny | c9861 | 11 |
| reinhold | Reinhold the Immured | c9863 | 10 |
| hushed | The Hushed Saint | c9864 | 15 |
| lightreaper | The Lightreaper | c9865 | 16 |

## State 2026-12-25 18:30
- Spells, projectiles, beams, pools and shockwaves for all 21 (tools/lotf/lotf_saa.py reads them, lotf_spells.py builds them); every attack has sound.
- Chain OK, test copy built, check_addon 0 real problems, registry 788. The playable copy is unchanged.
- First live run (Visage, night 1): model, size, bar, jumps, headbutts, shockwave, a projectile and charge start seen; 60 fps. Stopped because the owner came back.

## State 2026-12-25 20:00
- Effect colours measured from the native effect files instead of guessed: wide dark bursts were orange-red (450642) and small ones gold (450622); now blue 526278 / 523804 / 462261 / 462701. Large poison pools were orange (300132), now green 440661. Mid-size physical slams were cyan (523833), now neutral 690001 / 690006.
- Rebuilt: visage, umbralassassin, umbralmama, plagueknight, strider, tancred, charredspirit; all staged, bullet check clean.
- Wind-ups checked: no standalone attack hits before 0.45 s; only follow-ups of charges and dashes do. Tancred's 20 m ring is intended (expands over 1.35 s).

## State 2026-12-25 22:10
- Seen in the test copy as night 1 bosses, about 60 fps: visage, lightreaper, hushed, pieta, tancred, reinhold, bellman. Spurned attacked but was hidden by a cliff (rerun started 22:10).
- Fixed: a player standing inside a big body was never attacked (vh_ai.cpp used a negative distance; test added to boss_controller_test.cpp, fails on the old code). Reinhold now attacks.
- Fixed: Lightreaper's fire wall set off five big explosions at once and hid the screen; small impacts now. Seen in game.
- Test notes: night 2 cannot be skipped to while the night 1 boss lives, so test every boss in the night 1 slot. Input every exact 50 s while the game runs is a program, not the owner.

- 22:35: all 8 night bosses seen fighting. Spurned (row 4749): its arena is about 55 m from where test_night.py puts the player; enemies stop at the night wall, so the player must be moved in first (tprel 34 60 -45 worked once). Earlier runs that looked stuck were this, not only the boss.
- Spurned also changed: walk clip at double rate (1.18 -> 2.36 m/s, it has no run), long swipes start at 4.8-5.2 m.

## Open
- Camps 3010, 3230, 3420, 3830 not visited; never seen attacking in game: plagueknight, venatorix, radiantwitch, umbralmama, strider, putrid. No boss music. Damage, loudness and difficulty not judged (test player is invincible and still). Then back up and install.
- Large single fire bursts (647622) still fill much of the view at point-blank range.

## 2026-12-25 23:50
- All four camps visited in game (tools/daybreak/test_camps.sh, forced with test_rows/camps_all.json): every creature exists, every kind attacks except umbralassassin and hallowedbrother in the camps (seen fighting elsewhere). The six never-seen ones now seen: strider, plagueknight, putrid, umbralmama, radiantwitch, venatorix.
- umbralmama UmbralBurst (5.5 m box from the head) missed 3 of 4 from 2.5-3 m, cause not found; now `beams=` in lotf_auto.py turns it into a visible dark beam. To confirm in game.
- White flash next to the Womb = charredspirit SelfSacrifice (fire r3) at point-blank; it also survives its own blast.
- tools/lotf/reach_audit.py: rough reach check, too strict for turning / scaled creatures (Spurned's swipes "miss" there but hit in game): hints only.
- Camp / wave creatures notice the player only within 12 m, so 18-28 m attacks never open a fight (acquisition_range_m, encounter_tracking.hpp).
- 3010's planned centre is ~170 m off; test_camps.py hops to the live creatures.

## 2026-12-26 00:40: hit points were frozen (all 21 creatures)
- Cause: `model["dummy_follow"]` was not set, so NrTool wrote FollowAttachBone = false and every dummy stayed at its bind pose (same trap as MHW and HD2). Swings hit by luck, thrusts and the whole Shuja Warrior never (0 of 7 in game; 6 of 7 with a sphere on the root). Fixed in build_lotf_enemy.py, all rebuilt.
- "It attacks" is not "it hits": from now on a creature counts as working only after hit_rates.sh + hits3.py (solo, hits inside its own windows).
- putrid WalkF / Run started turned by 90 degrees and moved sideways: one_clip() turns such loops back.
- TO CHECK LATER: ror2, valheim, minecraft, hollow_knight builders use unity-model without dummy_follow. Do not flip it blind: measure hits first, some may be tuned around it.

## 2026-12-26 02:10: flying attacks and the fair test
- Test on the Sparring Grounds, not in the open field: `tools/daybreak/test_run.sh hold`, `tools/lotf/sparring.sh`, `tools/lotf/hit_rates.sh 40 key...`, `hits3.py key...` (`-s` drops storm ticks, only for the open field). Never use the lab command `home` there: the game re-centres its coordinates and the player falls through the floor.
- With dummy_follow a launch point turns with its bone, and a DLL-driven enemy's bullet leaves along the dummy's forward axis. `aim_shots()` in build_lotf_enemy.py therefore gives every shot / beam a dummy on the root, placed where the bone is at the release, pointing where the body faces. Hands throw from at most 1.4 m; the strider (6 m up) aims down at several distances. The game's own lobbing (ballisticCalcType) needs a target and never hit: lobs are now fast throws with light gravity.
- Solo results: see the scratch copies of the logs; most creatures land 60-100 % on a still player.
- Older imports checked (RoR2, Valheim, Minecraft, Hollow Knight, Granny, Tung): their hits do not depend on dummy_follow, leave them. Doubt: Minecraft Vex strike sits 1 m low. Magma Worm: two blasts and a spray start from the rest position (no track for its attack clips).

## INSTALLED 2026-12-26 03:00
PoopreignDaybreak = the tested build (all 252 tables, dll, bosses, data identical to the test copy; check 0, registry 0). Backup before it: backups/PoopreignDaybreak_20261226_before_lotf (big files are hard links, everything the installer overwrites and the save are real copies).
Solo hits on a still player, last fair round: brotherknight 10/10, charredspirit 8/8, radiantwitch 11/12, lightreaper 10/11, venatorix 10/11, rhogarhound 11/12, axesthrall 9/10, hallowedbrother 9/9, bellman 9/10, putrid 8/9, umbralassassin 7/8, marauder 13/16, tancred 8/10, umbralmama 6/8, visage 9/12, pieta 11/15, hushed 8/12, plagueknight 2/3, reinhold 5/8, spurned 5/9, strider 7/14.
Open: the strider's spit, fan and throw almost never hit (its poke always does); swept beams of the Abbess fly straight.

Strider after the level shots, 60 s, still player: 14 attacks, 29 hits (installed 2026-12-26).

### Seen in the game (2026-12-27, large open field, 16 s each)
- **Bones above 255.** Nightreign reads a vertex's bone index as 8 bits, so bone 285 moved with bone 29. Six creatures were hit: Marauder (axe hanging in the air, zigzag tail), Pieta (legs), Reinhold, Spurned Progeny, Lightreaper, Venatorix (cape). The previews of look.py never pass that limit and looked fine. `fit_bones` in lotf_extract.py puts skinned bones and their ancestors first (at most 250) and folds the ones with the least skin (hair tips, eyelids, twist helpers) into their parents. Any new import with more than 255 bones must do the same.
- **Wedged.** Three creatures spawned on one spot of the field and never moved; the "stuck" rule only turned them round. After the second time at the same spot they are set down on open ground 2.5 to 5 m away (vh_ai.cpp, "was wedged").
- Film in the large open field (`warp large`, `spawnfront`, lock-on); the Sparring Grounds are too dark to judge a model.
- Dark Souls 1: Bell Gargoyles and Armored Tusk had black metal (colour only in the specular map): tools/ds1/metal_color.py. Black Knight and Engorged Zombie froze on the last frame of a clip: watchdog in boss_ai.cpp ("stands on the last frame").
- **Cause of the Dark Souls freeze (fixed in boss_ai.cpp).** An attack with weight 0 in a distance band ("never here") still counted as "in reach" and shut out all others, so nothing could be chosen at that distance. Nine tables: Sif (7.7 to 13.4 m), Crystal Golem, Golden Crystal Golem, Engorged Zombie, Assassin, Black Knight Sword, Demon Firesage, Sentinel, Balder Knight. The watchdog stays as a safety net.
- Textures: a character has `_h` AND `_l` texbnd; the game used `_l` for the Armored Tusk. Change both.
