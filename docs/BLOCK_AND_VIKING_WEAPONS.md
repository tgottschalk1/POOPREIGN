# Minecraft and Valheim weapons (requested 2026-12-26, starts after the Nightwatch gun fixes are installed)

Private mod; models, textures and sounds are read from the owner's own installed games (Minecraft 26.3 jar, Valheim), like the
monsters (`tools/minecraft`, `tools/valheim`). Nothing is redistributed.

## What he asked for
- Every Minecraft sword, wood to netherite, without enchantment versions (wood, stone, copper, iron, gold, diamond, netherite).
- Bow, crossbow, trident: a few versions with rising enchantment levels = rising rarity. The trident always has Loyalty (comes back).
- A few Valheim weapons.
- They attack as in their own game, adapted to Nightreign: the game's own lock-on and dodge roll stay.

## Approach (to be proven with ONE weapon, the iron sword, before anything else is built)
1. The weapon is an ordinary Nightreign row, so walking, rolling, lock-on, flask, menus, death and items stay the game's own.
   This avoids the whole class of problems the guns had (stuck deaths, menus closing).
2. Swords, trident stab and Valheim melee: an own weapon CLASS (new wepmotionCategory section with its own TAE, clips and clip
   generators), the way the ELDEN RING DLC classes were added (WEAPON_IMPORT.md: `clips-selfcontain`, `graph-weapon-merge`,
   TAE entries 5000000 + section). Start from a copy of the straight sword section, replace the attack clips by our own
   (motion rig of tools/nightwatch/motions) and keep the native cancel windows: roll, lock-on, stamina and hits stay native.
   Check first which sections above 62 are free in Daybreak's files and whether the player script needs to know the number.
3. Bow, crossbow, trident throw: native bow/crossbow class for aiming and lock-on if its timing can be changed enough;
   otherwise projectiles from the DLL as on the guns. Only the parts native rows cannot do (attack cooldown, draw strength,
   loaded state, returning trident) go into a small DLL runner.

## Rules of the source games to keep (read from the jar / bytecode before building, not from memory)
| weapon | behaviour |
|---|---|
| swords | one swing per press, attack cooldown with weaker early swings, sweep on a full swing while standing, stronger hit while falling |
| bow | hold to draw, three draw pictures, damage and speed follow the draw, arrow drops; versions = Power levels |
| crossbow | hold to load, stays loaded, press to shoot; versions = Quick Charge / Piercing / Multishot |
| trident | stab on the light button; hold and release throws it; it flies back (Loyalty), hand empty until then |
| Valheim | chain of three with a stronger last hit on light, the weapon's own special on heavy; stamina use |

## Order
1. Iron sword end to end (model, swing, hits, roll out of a swing, lock-on) in the test copy.
2. The other swords (textures + numbers).  3. Bow.  4. Crossbow.  5. Trident.  6. Valheim: pick a sword, a mace/axe, an atgeir or spear, a bow.
7. Drops by rarity, icons, names; full checks; backup; install.

## Minecraft numbers, read from the 26.3 jar on 2026-12-26
- Sword damage = 1 (hand) + 3 + material: wood 4, gold 4, stone 5, copper 5, iron 6, diamond 7, netherite 8. Attack speed 4 - 2.4 = 1.6/s
  (0.625 s until a swing is full again).
- Bow: 20 ticks (1 s) for a full draw, strength (t^2 + 2t) / 3, arrow speed 3 x strength. Power: +1 arrow damage at level I, +0.5 per further level (max V).
- Crossbow: loads 1.25 s, Quick Charge -0.25 s per level (max III), bolt speed 3.15; Piercing goes through 1 more body per level (max IV);
  Multishot +2 bolts, 10 degrees apart.
- Trident: stab 1 + 8 = 9, attack speed 4 - 2.9 = 1.1/s; throw after 10 ticks of holding, speed 2.5, 8 damage; Loyalty I-III: return acceleration = level.
- Free weapon classes: Daybreak uses 53, 55-58, 60-62, 70, 71, 80. Ours: 64 (Minecraft sword), 65 (trident), 66+ (Valheim) - still to be proven free in the TAE and script files.

## State 2026-12-26 10:20
- Done: seven sword models as weapon parts (`tools/weapons/block/models.py --preview --parts` -> extracted/block/models, wp_a_9171-9177); not in any build yet.
- Classes 64-67 are free (test copy's c0000.anibnd has TAEs 53, 55-58, 60-62, 68-72, 80 ...). Straight sword section 23 dumped to extracted/block/work/a23.json:
  30000-30040 = light chain one-handed, 32000-32040 two-handed; "Attack Behavior" event = hit window, Jump Table 87 / 106 = next input.
- Next: section 64 = copy of 23 with our swing clip (0.3 s swing, full again after 0.625 s), a064 clip generators in the graph, weapon rows 9271xxxx, try the iron sword.

## State 2026-12-26 11:05: iron sword works in the TEST COPY (nothing of this is installed)
- Build: `tools/weapons/block/{models.py --parts, motions.py --hkx, stage.py}` -> chain (scratch chain7/chain8) -> round2. stage.py runs nightwatch/stage.py first.
  Hooks: regulation.py STREAMS, chr_shared.py names, bowgun_icons.py, encounters_stream.py awards, lab.cpp list (data/weapons/mc_*.json).
- Class 64 = copy of 23 (tae-section-copy, graph-section-copy in tools/NrTool/NrSectionCopy.cs, built to bin/next). Swing = a000_861010.
- Seen in game: model + icon, one swing every 0.62 s, roll after a swing is native, lock-on holds, two hits on Tancred (61 + 80 damage).
- Open: hit reach and damage against the native straight sword; sweep; stronger falling hit; the heavy / running / rolling / jumping attacks are still the
  native straight sword's; the other six swords not seen in game; no drops yet; swing sound.
- Then: bow, crossbow, trident, Valheim. Test scripts: scratch sword.sh, sword2.sh; lab command `animtrace <s>`.

## 2026-12-26 11:10
- Class 64 now has the sweep (clips 861030 charged, 861040 released) on the heavy attacks and the chop on running / rolling / backstep attacks; jump attacks still native.
- CORRECTION: "roll after a swing is native" above was never tested (the test used a key command that does not exist). sword3.sh tests it.
- Native classes: bow 44 (light + long), greatbow 45, crossbow 46, ballista 52, spear 36. (53 is a two-bladed melee class, not a bow.)
- Bow 44: tap shots 32000 (arrow leaves at 1.0 s = Minecraft's full draw), 32010/32020 0.83, 32030 0.80; heavy 32805 partial / 32806 full draw; roll/run shots 0.33.
  All bows use ammo weapon 47000000, crossbows 47010000 (arrowBoltEquipId): give each version its own arrow. Bow variation 4100, crossbow 4300.
- Crossbow 46: shoots at 0.0 s (loaded), reload animations 37x30. Dumps: extracted/block/work/a44.json, a46.json, a36.tae.

## 2026-12-26 11:25
- sword3.sh in the test copy (landed on the Great Hollow by chance; only the moves were read, no enemies): light swing, jump attack (64031070, native) work.
  Keyboard: 0x20 = jump, 0x10 tap = dodge (27000 backstep), 0x10 hold + W = sprint, shift+click = still the light attack.
  NOT seen yet: roll out of a swing, tap/held heavy (sweep), rolling and running attack. Next round: dodge = shift tap with W held; find the
  heavy key (right mouse, ctrl+click, ...) or play 30500/30505 with the lab command `playeranim`. Require Limveld before testing.
- um win drive verbs: key <vk> [down|up], hold <vk> <ms>, click; there is no press / keydown / keyup.
- Bow model done offline: tools/weapons/block/bow.py --preview --parts -> wp_a_9181(_l): the sprite on the bones + animations of native wp_a_1406
  (NrTool parts-skin, bin/next); extracted/block/models/bow.png = rest / drawn. Not staged yet, not seen in the game.
- Next: stage bow (own class = copy of 44, Power versions as rows, icon, name, own arrow), then crossbow the same way on wp_a_1501.

## 2026-12-26 11:30
- Bows (native class 44, model 9181): Power I / II / III / V = common ... legendary, 92780000-92810000. Crossbows (native class 46, model 9182, bow.py):
  Quick Charge I, Piercing II, Multishot, Quick Charge III + Piercing IV = 92820000-92850000. All rows in tools/weapons/block/stage.py (ITEMS: only append).
- How shots are found: arrows = behaviour variation 5000 + arrowBehaviorOffset, bolts 5200 + offset; the offset comes from a resident SpEffect of the weapon
  (native magic bow 1942 = 10, magic crossbow 1948 = 31). Ours: 5242 / 5243 / 5244 with own Bullet rows 92820001-3 (isPenetrateChr, numShoot 3 + angle 10).
- Quick Charge: src/lab/quick_charge.hpp + QuickTick in gunner.cpp, speeds up the loading clips of class 46 (weapon.reload_speed 1.25 / 2.5).
- Trident model: tools/weapons/block/trident.py -> wp_a_9183 (the game's 3D model). Not staged. Plan: melee = native spear class 36; throw = a native Bullet
  with an own effect mesh (NrTool fx-model, tools/convert/sekiro_vfx.py), comes back with Loyalty; hand empty until then.
- Test: scratch bows.sh (WEAPONS=..., also the roll out of a swing, heavy key search, sweep through playeranim).

## 2026-12-26 11:45
- Trident: class 65 = copy of native spear 36; strong attacks = throw (clips 861050 charged / 861060 tap, no blade hit, event 710 hides it in the hand).
  Flight, hit, Loyalty return: src/lab/trident.hpp (Minecraft's numbers, tested in tests/gunner_test.cpp) + TridentTick in gunner.cpp, drawn by
  mc_fx::Posed("trident"). Versions Loyalty I / II / III / III + Impaling V = 92860000-92890000 (stage.py TRIDENTS). Built, NOT seen in the game yet.
- Valheim: tools/weapons/viking/models.py --export --preview -> extracted/viking/models (raw.npz + textures; raw.png looks right) for Stagbreaker 9191,
  Frostner 9192, Mistwalker 9193, black metal atgeir 9194, Draugr Fang 9195. Plan: native classes (great hammer, hammer, straight sword, halberd, light bow
  on the bones of wp_a_1406 like bow.py) and a matching native skill for Valheim's second attack (atgeir spin, sledge slam, sword thrust, frost).
  Still to do: turn the wide side to y, straighten atgeir and bow, parts, rows, names, icons. Free ids continue after 92890000.

## PAUSED 2026-12-26 11:50 (the owner: three new fighters for Fighters of Cornelius first)
Next here: run bows.sh on a quiet PC (bows, crossbows, trident, sweep, roll out of a swing; none of these seen in game yet), fix findings, then the Valheim five.
Nothing of the Minecraft/Valheim weapons is in the playable version. waitquiet.sh was replaced by a stub, the real one is waitquiet_paused.sh (scratchpad).

## 2026-12-26 evening: Minecraft rework after the owner's play (built and tested offline only, NOT seen in the game)
- Trident: every strong attack of class 65 (both grips, sprint, jump, guard counter, charged ones) is a throw; tap leaves the hand after about 0.46 s, held 0.80 s, in the
  air 0.30 s. Second way in the DLL (`trident::Decide`): pad RT / LT or right mouse button; if the game starts no throw, event 861091 / 861092 (graph aliases of
  AttackRightHeavy1End / AttackBothHeavy1End) is asked for; if that is not answered it flies without an animation. Every press, throw and refusal is a "trident:" log line.
- Why no throw was seen on 2026-12-26 16:50 is NOT proven: files and ids were right for the standing strong attack; sprint, jump, guard counter and the skill button did
  nothing, and nothing logged a press.
- Loyalty III on all four, Impaling I / II / III / V by rarity; ids and the old key names stay. While away: row 66990830 (weapon not drawn, jabs x 0.12).
- Swords: all right-hand and two-handed attacks of class 64 are our chops (861010 stand, 861011 sprint, 861012 air, 861040 flat = strong attack), next one after 0.34 s.
  `src/lab/mc_sword.hpp` + SwordTick: strength rows 66990820-66990825, sweep (1 point of the sword's 4-8) through Deal(), critical hit x 1.5 while falling.
  Own behaviour sets 5246 (all) and 5247 (Netherite, more push). Left-hand and dual attacks (34xxx, 35xxx) are still the native straight sword's.
- Enchanted look: bow, crossbow and trident parts use the native material P[WP_A_6000]_body (glow with a scrolling mask) with a dark violet glow texture (models.SHIMMER);
  needs tools/NrTool/bin/mc (`parts-shimmer`). The flying trident gets violet bands from mc_fx::Posed.
- Offline: `MC_STREAM=<copy of extracted/nightwatch/base with a parts folder> stage.py`; build_mcw/build.bat, then gunner_test.exe with and without the project folder.

## 2026-12-26 21:30: first game round of the rework
- Seen in the game (test copy, 21:13): warp to the large field; Iron Sword chops (64030000), Mistwalker, Frostner, Stagbreaker equip and swing. Not reached: atgeir, bow.
- Trident did NOT throw: donor spear 16000000 has spAtkcategory 203, our row copied it, so its strong attack 203030505 played instead of 65030505. Rows of class 64 / 65
  now set spAtkcategory 0 and the hero fields 0 / 0 / -1. This probably also explains the missing throw at 16:50. Rebuilt, throw not yet seen in the game.
- RULE: a weapon row copied from a native donor must set spAtkcategory, heroID, heroMovesetOverrideID and heroBehaviorVariationID itself (atgeir: Guardian's 271 moves).
- Valheim own move sections (spAtkcategory): 940 Mistwalker, 941 Frostner, 942 Stagbreaker, 943 atgeir; clips 862010-862724 (tools/weapons/viking/moves.py, motions.py).
