# Nightreign enemy pass, December 19

All 23 Risk of Rain 2 mesh heights match the per-model targets. Clay Templar and Lemurian measure 1.75 m. See ROR2_BATCH_PROGRESS.md and logs/ror2_heights_after18.csv. Installed balance-20261219-023340 retains seed 201030 and 6,191 encounter choices. The earlier December 17 morning report predates the later fixes tested in logs/fights17.log. Keep the installed Man-Grub spell controller and Ogre grab changes.

## Verified

- December 19 in m16, the Beetle immediately closed and hit five times. Stone Golem lasers, Worm breaches, summoned Guard slams and Jellyfish novas dealt damage. The Queen also landed spit. The Jellyfish passed the player and turned back. See logs/heading_fights19.log.
- In the same log the Barrager and Firebomber engaged at zero degrees. The Gunship engaged at 35 m, dropped five units and flew off. Its approach and drop animations still need a visual review.

- In logs/fights17.log the Man-Grub sorcerer released three bolts from casts started at 9.2, 9.7 and 10.1 m. Each dealt 91 damage. The installed controller handles the projectile at 2.5 seconds. Keep the old dummy 9410 candidate out of this build.
- The same log shows Chained Ogre 100003013 at 2.7 m entering 100004110 and dealing 334 damage. The log does not identify the receiver clip.

- Sparring Grounds arrival at 09:53:51. Commissar spawned on the arena floor at 18 m, engaged at 0 degrees on its first tick, fired a flare and called reinforcements. This spawn did not require the alternate-angle fallback.
- Large field warp confirmed at 09:54:38. Troll rock hit a stationary player at 15 m for 159 damage at 09:54:56. Its punch also hit for 184.
- Eikthyr charge dealt 413 damage twice. Blue bolts and sparks are visible in logs/boltclose17.png at 09:55:54. Thunderclap and antler sparks still need separate checks.
- December 16 logs also show Granny landing five consecutive 410-damage swings, Ruin Sentinel hits and a Judicator hit. The Judicator hit alone does not establish arrow tracking.
- Fixed tools/lab_test.sh to require the requested arena's warp confirmation. The December 16 follow-up scripts used a literal pipe in grep and missed a successful warp. Use the shared harness going forward. Tests passed with bash tests/lab_warp_test.sh, the recorded m16 log, 10/10 CTests and the registry check (1,133 definitions, 758 spawnable).

## Bigger work to revisit

1. **Dark Souls** — Revisit DS2 turns and combo ranges, and DS1 effect-only bodies and shrouds. See docs/OWNER_NOTES_DS_STATUS.md.
2. **Valheim and Minecraft** — Check Moder's airborne hurtboxes against the visible body. Rework arrow visuals for Skeleton Archer and Pillager. The Troll ground slam at 5.4 m had no recorded hit in this run. Reproduce on level ground first.
3. **Sekiro and Elden Ring** — Finish Owl spirit effects, Rykard's weapon drop and projectile sounds.
4. **Helldivers 2 and Monster Hunter** — Independent turret tracking while driving straight, Anjanath fins, Bazelgeuse bomb visuals and missing theme searches.
5. **Risk of Rain 2** ? Review the Templar muzzle from the side, the dark Worm breach cloud and the Jellyfish rim lighting. The Jailer still lacks a persistent source tether graphic. Check both Mithrix forms in combat.
6. **Hollow Knight and Silksong** — Separate 2D fight review. Keep weapon work parked until the enemy pass is done.

## Short checks still open

- Exercise the Sparring Grounds wall fallback and check the Gunship approach. Check tank and Factory Strider sound and motion with audio on.
- Check Eikthyr Thunderclap, antlers, Elder chest brightness, Behemoth paws and Rathalos flight. Listen to the changed audio across games.
- Verify Judicator arrows at 8 and 20 m, Rennala summons, Messmer spears, Putrescent horse and the Bayle and Messmer grab releases.
- The December 18 and 19 runs covered selected encounters. Track the rest against docs/OWNER_ENEMY_TEST_NOTES.txt. logs/hd_death19.json records 24 animation read errors outside the rebuilt imports.
