# DARK SOULS II + III import: test results

Only real results. Agent spawn tests use `tools/lab_test.sh` (offline Boss Lab, Sparring Grounds, game muted at the
owner's request 2026-10-26). Screenshots are in `logs/`, log lines in `logs/bosslab.log`.

## Offline checks (every install)

2026-10-26 after Gundyr: `validate_roster.py --assets` 503 unique entries OK; `BossControllerTests --registry bosses`
503 definitions OK; `BossControllerTests`, `PoopreignTests`, `Arena2DTests` pass; `validate_native_package.py` OK
(package reinstalled with seed 201030).

## Iudex Gundyr (ds3.iudex_gundyr, c6300)

- 2026-10-26 11:20 first spawn: AI selected source acts (900010 leap 3000, combo 3012 -> 3013 -> 3014), HP 2458.
  **Owner: "the model for gundyr was completely broken"**: screenshots showed huge dark spikes from the body.
  Root causes found: (1) armour / arm meshes skinned to bones 264-273 went through the 16-bit bone index stream, which
  Nightreign does not honour; (2) the physics-driven 'XXX_' armour bones have no animation track in any clip and
  Nightreign collapses untracked bones. Fixes: bone budget reorder (247 skinned bones < 256) and constant
  reference-pose tracks for untracked bones (5108 tracks over 126 clips, decode-validated).
- 2026-10-26 11:42 retest: **my reading of these screenshots was wrong**: the armoured figure in the centre of every
  Boss Lab screenshot is the player character, not Gundyr. The owner reported again at 12:50 "all the models im seeing
  rn are completely broken". The AI part stands (combo 3012 -> 3013 -> 3014, `combat: player took 162 damage`).
- 2026-10-26 15:30 real root cause, found offline: `ModelRig` re-parented every bone to the animation skeleton's parent
  but kept its FLVER-local transform. DS3 FLVERs parent bones differently (Spine under Master, the HKX under Root), so
  whole limbs moved by metres. New offline gate `NrTool flver-skin-check` (vertices posed at the skeleton reference
  pose with the converted bind): installed Yhorm build 4.605 m (broken), original DS3 model 0.261 m, rebuilt with the
  world-preserving rig 0.26 m. Every DS3 build now fails above 0.35 m. Offline posed renders: `tools/ds3/render_pose.py`.

## Champion Gundyr (ds3.champion_gundyr, c6300)

- 2026-10-26 11:20 spawned before the model fix (HP 11747, action 900010 / 3000). Needs a retest with the fixed model.

## 2026-10-26 evening: full DS3 roster build + test arenas

- Full rebuild of all 49 DS3 models (17 bosses' entries + 29 enemy types): all built through the offline gates and
  installed; regulation (9707 rows), native package 201030, music reinstalled; `validate_roster.py --assets` (576
  entries), `BossControllerTests` (+ `--registry`: 207 spawnable, none blocked), `PoopreignTests`, `Arena2DTests` pass.
  A dangling-reference bug in my new cooldown parser (iterating `.items()` of a temporary) briefly blocked 14 DS3
  entries in the registry check; fixed before install.
- Agent spawn run (muted, Sparring Grounds harness): AI and hits seen in the log (Ringed Knight greatswords combos
  3026 / 3030 / 3010, player took 683 / 432). Screenshots show the player had dropped out of the Sparring Grounds
  into the hub's outer area (known harness quirk) and the bosses were off screen among the ruins. **Owner: "shits all
  getting stuck", asked for a Nightlord arena.**
- Test arenas (new): Boss Lab F1 menu "Test arena" buttons / lab command `warp <key>` apply a lab-only SpEffect; an
  event in `mod/event/common.emevd.dcx` (tools/lab/install_lab_warps.py) runs `WarpToMap`. Verified in game:
  Sparring Grounds -> m13 landed at (-4, 966, 4) (an autumn chapel area, not a Nightlord arena); m13 -> m16 (the Night
  Aspect battlefield, dark open field) landed. The owner then picked Heolstor's arena: m16_10 (Heolstor c7610 placed)
  staged, installs once the game is closed. Boss spawning inside the arenas not yet verified.
- Correction: m16_10 is Traitorous Straghess's arena (c7610, live and hostile in the test: his boss bar appeared and he
  attacked while Vordt spawned and fought normally there); Heolstor (c7580) is in m18_00. Arena buttons now: Large open
  field m16_00 (recommended, only inert placeholders), Heolstor m18_00, Straghess m16_10, chapel m13, Roundtable.
- **Owner: no Heolstor music in the large arena.** The arena warps set event flag 7599; m16_00 / m16_10 / m16_11 /
  m18_00 scripts (`mod/event`, `tools/lab/install_lab_warps.py`, NrTool `nr-lab-quiet`) skip every music-setting
  common event / map event while 7599 is on; the Roundtable warp clears it, so real expeditions are unchanged. Warp
  re-verified after the change (m16_00 landing); the silence itself is for the owner to confirm (agent runs are muted).
- Owner: the large field is the arena they meant; Straghess's arena is also OK to use. `tools/lab_test.sh` now warps
  into the large field by default (ARENA=none for the Sparring Grounds). First run there: Crystal Sage teleports work
  as designed (3010 vanish -> `ai: teleport to (7.6, 1.3, 14.0)` -> 20003 fade-in, repeated at another random spot);
  Soul of Cinder renders with textures and ember effects and runs combos (3000, 3004, 3015 -> 3014 -> 3013).

## Owner test 2026-10-26 night: status of every note

Evidence: `logs/bosslab.log` (owner session, thread 38248; per boss attacks started vs `combat: player took`), a
controlled stationary-player run (new `ai: <id> starts <clip> at <m> (range ...)` log line) and the source data.
"Fixed (pending test)" = code + data changed, staged; not yet seen in game.

| Note | Root cause found | Status |
|---|---|---|
| Attacks push instead of damaging (general) | (1) attacks started from the outer edge of their measured reach: a moving player walks out (Pontiff 3011 at 10.0 of 3.5-10 m hit only a standing target); (2) the controller tracked at a flat 120 deg/s until a fixed time, DS3 turns 180-360 deg/s up to the hit (TAE 224); (3) some pushes are DS3's own 0-damage stamina hits (Cathedral Knight shield bash bullet 1190170, Darkwraith kick 3170040: atkPhys 0 in DS3) | (1)(2) fixed (pending test): attacks start at 60 % of their reach, attacks turn on the clip's own TAE 224 windows; (3) faithful, kept |
| Projectiles miss / don't home (Angel, Sage, Pontiff Knight, Evangelist, Elder Ghru, Fire Witch, Gael) | DLL-driven NPCs have no engine target: only "single straight" shots got launch homing, the 40 m search row was too short (the Angel shoots from the sky) | fixed (pending test): every moving DS3 bullet searches 150 m and turns onto the player early (fans gently) |
| Soul of Cinder magic does no damage | his spells live in the style tables; bullet rows were built only for the root table's clips: 0 bullets converted | fixed (pending test) |
| Walking: two steps, pause | every re-decision restarted the walk loop from its first frame | fixed (pending test): a running walk / run loop is kept |
| Weapons invisible (Ghru curved sword / dagger / mad, Storyteller, Cathedral Knight greatsword, Man-Grub staff) | DS3 shows a weapon variant by scaling the other weapons' bones to 0 per clip group; every variant was built on group 0 (the spear Ghru's) | fixed (pending test): `tools/ds3/ds3_groups.py` picks each variant's group (Ghru 0/1/2, mad 3/4, greatsword knight 1, crossbow knight 2, Storyteller 2) |
| Floating armour (Champion Gundyr, Boreal Outrider) | the physics-bone fix looked for bones without tracks, but every clip now carries reference tracks: it found nothing | fixed (pending test): bones static relative to the root while the body moves are re-bound (Gundyr shoulders / waist / arm guards, Outrider hips / shoulders) |
| Only Aldrich's head hittable; Midir's head, Ariandel's bowl, Sand Worm unhittable | hurtboxes were a humanoid donor ragdoll matched by bone name | fixed (pending test): `tools/ds3/mesh_ragdoll.py` fits capsules to the model's skin (Aldrich 16 bodies incl. tail / under-spine, Midir 18 incl. head / neck / wings) through nr-ragdoll |
| Angel blinding | (a) her always-on halo (652521) was re-spawned every clip without an end state; (b) **main cause, found 2026-10-27:** her wing emissive map is 5x brighter than any other DS3 emissive map (mean 0.36 linear, 64 % of texels bright) and Nightreign's Glow[Int] blooms it white; (c) her translucent wing glow layer (C[ARSN]_em_al_Glow) was drawn as opaque full-bright planes | (a) halo ends + fades with its clip; (c) every DS3 `_al` material now uses Nightreign's blended C[AMSN]_Alpha (agent test 2026-10-27: still blinding, so not the cause alone); (b) roster `emissive_gain` {c6250_Wings_em: 0.2} scales the map inside bb-model - installed, **not yet seen in game** |
| Friede keeps moaning | her walk / turn clips fire voice 008000 every cycle | fixed (pending test): locomotion voices play 1 in 4 at half volume |
| Corvian wing loop | 1600 (wings out, SpEffect 5405) was a repeatable "attack" | fixed (pending test): one-way style switch to the winged table |
| Massive Giant Slave curl loop | 3023 only adds a rest state (12340) but was picked like an attack | fixed (pending test): non-hitting state picks capped (5 %) with a 20 s cooldown |
| Sand Worm sits | stationary, but its attacks were fitted to close hitbox reach: it "approached" forever | fixed (pending test): stationary actors keep source ranges |
| Lorian teleport | DS3's warp = 3002 + sub-goal WarpAttack1, dropped by the converter | fixed (pending test): 3002 teleports behind the target, then 3016 |
| Pontiff clone | the phantom ran its own AI | fixed (pending test): it replays Pontiff's attack clips 0.6 s after him |
| Pontiff misses when you are behind him | the slow fixed tracking above | fixed (pending test) |
| Pontiff attacks before turning to the player (owner 2026-10-27, likely every import) | DS3 goals list ordinary forward attacks under 'target behind' (the engine turned the NPC first); the controller plays rear attacks without its turn clip, so they swung into empty air (Pontiff: 11 rear attacks, 3002 jump weight 174); combo follow-ups also started with the target behind | fixed, agent-tested 2026-10-27 (every logged start had facing error 0-7 deg; Pontiff 14 hits on a standing player): rear tables keep only clips that come round themselves (turn-around root yaw > 2 rad or TAE 224 windows worth >= 120 deg before the first hit; Pontiff 11 -> 5, Oceiros 13 -> 3, Deep Accursed 14 -> 3, ...); DS3 combo follow-ups never start with the target > 120 deg behind unless they are such a rear attack |
| Aldrich BLOCKED after the turn-schedule change | his arrow volleys use DS3's 'instant' turn rate 9999 deg/s, over the controller's 2000 limit | fixed: rates clamp to 1800 deg/s |
| Skip-phase feature | - | added: F1 "Next phase" button / lab command `nextphase` |
| Lothric T-poses on Lorian, fight stops at Lorian's death | Lothric only exists riding Lorian (map event moves him to dummy 50); no gravity control / revive loop yet | open |
| Grabs (Champion Gundyr, Mimic, Evangelist, Monstrosity 3010 / 3003) | DS3 throws (TAE 304 + ThrowParam) not converted; the Sekiro grab pipeline is the template | open |
| Gael ring attacks | bullet chains (6200900 -> 6200901 -> 6200902 -> 6200903 explosion) may need the child on expiry | open (needs an in-game check) |
| Aldrich magic behaviour | to re-check after the projectile changes | open |
| Ariandel's bowl does no damage | to check (bowl attacks' hit dummies) | open |
| Lorian "repos too easy" | likely the controller poise break opening criticals | open |

## 2026-10-27 install + agent test (large arena, muted)

All 49 DS3 models installed from their staged builds (rear-attack filter applied to every payload), Angel / Pilgrim /
Friede rebuilt (new `_al` materials), DLL rebuilt (DS3 combo facing guard), regulation cycle, `validate_roster --assets`
OK, `BossControllerTests --registry bosses` 0 BLOCKED. Agent test (stationary player): Pontiff 14 hits, Soul of Cinder
10, Ghru curved sword 49, Cathedral Knight mace 4, Angel 0 (still blinding, before the emissive gain); all attack starts
facing error 0-7 deg. The owner took over the open test session afterwards (Pontiff, 08:54-08:57).

## 2026-10-27 DS2: first boss in game (The Pursuer, ds2.pursuer, c6400)

Agent test, large arena, muted, standing player: spawned (EnemyParam 318020, 5740 HP -> 9069 with Nightreign spawn
scaling), approached with his own walk (37001), every attack started facing the player (error 0 deg), hits landed on
the single attacks (65121010 281, 65131010 121, 65201010 222, 65111010 238) and on all three stages of a combo
(65101010 -> 65101020 -> 65101030: 179 / 208 / 259). Model, cape, shield and sword render correctly; the sword's emissive
blade glowed white at full Glow strength -> dimmed to 0.15 (DS2 weapon glow is state driven). Player position changes
after the test script were his knockback (stopped when the boss AI was paused), not the owner. Shots, sounds and
effects not checked yet (no DS2 audio / effect conversion yet).


## 2026-10-27 afternoon: all DS2 models installed + smoke test

Smoke test (muted, large arena, all 19 DS2 entries): every boss spawned with its correct model / textures (Last Giant,
Guardian Dragon, Burnt Ivory King + Charred Loyce Knights, Sir Alonne, Mytha checked in screenshots). Only the Pursuer
moved and attacked normally: every other DS2 model kept its walk / jog travel only in the morpheme clip's trajectory
block (the Pursuer also animates his 'Character' channel), so their locomotion had no root motion and they jogged in
place. Fixed: `nsa.trajectory()` decodes the block (packed 11/11/10 positions after a 0x58 offset), `ds2_extract.py`
uses it as root motion. Third build pass of every model finished and installed (regulation + native encounters +
registry 599 definitions, 0 BLOCKED); the pass's `build_music.py --install` step failed because `tasklist` failed while
the machine was low on memory (Claude Code stopped the background job afterwards) -> rerun
`tools/.venv/Scripts/python.exe tools/poopreign/build_music.py --install` and `tools/lab/install_lab_warps.py --install`,
then repeat the smoke test. Not built: the Looking Glass phantoms c7300 / c7310 (their materials name DS2 parts
textures `AM_7210_M` / `FG_2001_A` ... -> a parts-texture step in bb-model is needed); until then the Looking Glass
Knight's phase summons spawn nothing.

## 2026-10-27 evening: DS2 stopping point (all installed)

Fixes after the smoke test: walk / jog loops are requested again once they end (a forced request slot plays a clip once
and holds its last frame: the Ogre / Last Giant "walked" on the spot) - DLL `BossController::Play` keep rule; stale
converted-clip caches are rebuilt; Darklurker sounds from the family bank frpg2_c5060 (87.5 %); Charred Loyce Knight
animates on c6880 with TAE set c688010 (EnemyParam.animId); Looking Glass phantoms built from their DS2 part binders
(t_dummy_* textures -> the part's own, FaceGen face -> stock fc_8110_m) with weapon draw masks (only the variant's own
weapon; halberd phantom fights with weapon set 2 = its defaultEquipWeapon); weapon-set phases only where the roster says
the source switches (Last Giant's arm). Agent smoke test (muted, standing player): every DS2 roster entry spawns,
walks in, starts attacks and lands hits (Ruin Sentinels 10, Ogre 6, Najka 6, Charred Loyce 6, ...), the halberd
phantom 3 hits; the UGS phantom rebuilt after its cache fix (not re-tested in game). Final state: DLL rebuilt,
regulation cycle, 601 definitions, validator OK, 0 BLOCKED.
# Codex repair verification — 2026-10-28

70 DS2/DS3 model packages (100 registry entries) installed. Package manifest: `logs/codex_installed_repairs_20261028.json`; install output: `logs/codex_install_repairs.log`.

- DLL build passed; installed `bin/NightreignBossLab.dll` matches the build output SHA-256.
- Four CTest checks passed: arena plane, controller recovery, registry loading, encounter engine (`logs/codex_ctest_final.log`).
- Final installed registry: 601 definitions, 228 spawnable, 16 multi-phase, 14 companions (`logs/codex_registry_final.log`).
- Roster asset validation: 601 entries, no errors (`logs/codex_roster_final.log`).
- Two projectile graph regression tests passed (`logs/codex_projectile_tests.log`).
- Combined regulation built and installed: 11,600 roster rows (`logs/codex_regulation_install.log`). Existing frozen-base rows preserved by the regulation builder.
- Native encounter seed 201030 restored after the rebuild: 242 maps, 8,970 encounters, 11,137 members (`logs/codex_native_reinstall.log`).

No new in-game test has been completed for this batch. In particular, a successful native paired-animation conversion is not proof that a grab connects in game. Cloth simulation and bowl collision remain unresolved. See the current section in `IMPORT_PROGRESS.md`; earlier gameplay results below must not be attributed to this batch.


## 2026-10-30 agent tests (Claude, muted, large arena, standing invincible player)

**Smoke test of the 2026-10-28 Codex batch (before this pass)**, 43 entries, ~22 s each: DS3 melee bosses hit (Gael 16,
Watchers 20, Cinder 12, Friede 8, Pontiff 8, Iudex 14); 0 hits: Angel, crossbow knight, Elder Ghru, Lorian phase 2,
Massive Giant Slave, Monstrosity of Sin, and the DS2 Pursuer, Covetous Demon, Mytha, Najka, Rotten, Darklurker, Guardian
Dragon (all from their shots). No DS2 boss had music. Pontiff: turn + two back-steps (2.4 s) before most attacks.

**After the 2026-10-30 install** (stopped by the owner after 15 of 32 spawns, ~28 s each; DS3 part not reached):

| Entry | Attack starts | Hits (damage) | Before |
|---|---|---|---|
| Pursuer | 7 | 9 (2206) | 0 |
| Mytha | 6 | 10 (3150) | 0 |
| Covetous Demon | 8 | 6 (1990) | 0 |
| Demon of Song | 3 | 3 (2207) | 4 |
| Darklurker | 9 | 5 (3275) | 0 |
| Last Giant | 4 | 4 (1540) | 2 |
| Looking Glass Knight | 9 | 10 (3666) | 14 |
| Lud & Zallen | 16 | 3 (1738) | 2 |
| Burnt Ivory King (+ Loyce) | 27 | 22 (6784) | 26 |
| Sir Alonne | 10 | 9 (4313) | 12 |
| Najka | 9 | 8 (1648) | 0 |
| Rotten | 6 | 7 (2920) | 0 |
| Giant Lord | 5 | 2 (1434) | 4 |
| Lost Sinner | 8 | 8 (1718) | 2 |
| Ruin Sentinels | 15 | 5 (1874) | 4 |

Every tested DS2 boss engaged its original music (log: `audio: source music engaged registry=ds2.<boss>`, e.g.
m101000002 Pursuer, m101700001 Mytha). **Not verified**: the look of the converted DS2 effects (the Steam overlay
covered the screenshots), the dragon-flight check, and every DS3 change (Angel / crossbow / Elder Ghru / Lorian aim,
Pontiff close-range attacks, grabs) - the DS3 half of the run did not start.
