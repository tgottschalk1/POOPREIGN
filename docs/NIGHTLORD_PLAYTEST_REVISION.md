# Owner encounter play-test revision - 2026-11-02

44 of 58 authored encounters have installed actors/controllers and a Boss Lab graph.
32 use available complete contracts; 12 include PARTIAL DS1 imports and
remain experimental manual tests. Fourteen designs retain explicit content holds.
Approval and a ready graph do not certify combat balance or expedition completion.

The owner authorized sensible counts/timing, then reported Nightreign closed and
Claude stopped. This supersedes earlier running-game / setup-only restrictions for
this work. MHW/Rathalos asset and import files were left alone. Test launches used
the offline me3 launcher and BossLab.sl2, muted during automation and unmuted before
closing each agent-owned process. Ordinary tabbing is not an owner takeover signal.

## Installed runtime fixes and evidence

- Native debug pool grows from 76 to 256 slots only when empty, using the game's
  allocator and entry initializer. Completed test families return their slots via
  the verified native removal/destructor/free path. Pending successors retain
  ownership. Reused addresses/handles no longer look like stale spawn output.
- Batch AI waits for all requested roots in the overlapping round; the current
  health bar remains visible during assembly. Phase skip waits for queued roots.
  Cleared groups keep health snapshots after their engine slots are released.
- Tung intermission alias disables hit replacement. Normal TUNG retains its usual
  behavior; this encounter requests only the fixed guest alias.
- Sif moved from native c5210 to private c9521, with binders, texture names and
  audio routing relocated. Native Dancing Lion c5210 and Sif coexist and render
  correctly. Backup: backups/sif_private_slot/20261102-133716.
- DS3 Stray Demon c6350 imported from source c5200, with 67 clips, original AI,
  hitboxes, effects and audio. Existing combined rows were preserved; shared
  search rows matched before reuse. Explicit progression rating lives in its
  definition and DS3 roster. Live source attacks damaged the player.
- Margit uses original ER battle 213000 and after-attack 213001 at private goals
  600061/610061, on existing original ER c8740 assets. New source NPC/think rows
  are 1121300014 / 1121300000. Costume/start effects and intro 20000 are sourced from
  Stormveil. Existing er.morgott stays SHELVED; the gauntlet uses native Morgott's
  distinct goal 213005. Source instructions and engine names round-trip intact.
  Live Margit attacks damaged the player. Arena dialogue/cutscene/music flags are
  not copied into the lab. Margit has no installed verified source music yet.
- Shared combined-regulation combat policy persists across full/append/targeted
  builds: hostile team 6, NPC friendlyTarget 0, Bullet isHitBothTeam 0. Ordinary
  player attacks and nonhostile factions remain distinct. Taurus ledge clips
  3008/3009 remain disabled. See ENEMY_COMBAT_POLICY.md.

Controlled live receipts (ignored extracted files; source assets stay local):

| Check | Result | Receipt |
|---|---|---|
| Goblin Party full choreography | 500 Fulings, nine fixed Tungs, all 19 segments | extracted/poopreign/goblin_party_live_check.json |
| Second goblin wave | Live target/chase/attack AI after Tung dies; shared bar visible | extracted/poopreign/goblin_wave2_ai_check.json |
| Granny Party | 50 Grannies + 100 Fulings simultaneously | extracted/poopreign/granny_party_live_check.json |
| Nesting doll | Frontiers1,2,4,8,16,32,64,128; 255 demons created | extracted/poopreign/nesting_doll_live_check.json |
| Sif and Dancing Lion | Both private/native actors coexist; isolated visuals checked | extracted/poopreign/circus_collision_live_check.json |
| DS3 Stray Demon | Original attack clips and real player damage | extracted/poopreign/stray_demon_live_check.json |

These checks use test commands to kill waves and an invincible player. They verify
spawning, transitions, slot reuse and selected combat behavior, not encounter
balance, every attack, multiplayer, or expedition rewards.

## Owner choreography and placement

The workbook and NIGHTLORD_ENCOUNTER_CHOICES.md contain all exact actors/triggers.
Approach groups now total at most four enemies; Performance Test has three short
stress waves of 2 / 3 / 4, then complete boss encounters in batches of five.

- Six designs are Night 2: Pillager Raid, Black Forest Army, Bell Gargoyles,
  Impocalypse, Bugged Out, The Worm Problem. Rating 8.5 fits the configured Night 2
  band. Existing source holds still apply to Bell Gargoyles and Bugged Out.
- Bug Kingdom and Solar Catastrophe are Night 1; Solar adds RoR2 Magma Worm.
  Bug Kingdom still needs the complete Gnoster adapter.
- Demon Ruins and Silly Goblin Time are rare POI bosses: 50 Taurus / 50 Fulings,
  each an explicit 1% chance at compatible ordinary boss contracts (2% combined),
  outside the ordinary rating restriction as the owner requested. They do not
  enter roaming, Night 1/2, or custom final selection. Native main gauges exclude
  already cleared approach troops. General source clearance rules still apply.
- 48 designs retain final placement. Demoted IDs remain reserved against legacy
  row reuse; all 58 stay together in the authoring workbook and lab test tab.
- Swordmasters: Isshin+Genichiro, then Malenia+solo headless sword ape, then
  Soul of Cinder+Gwyn. Exactly two complete root encounters per cleared round.
- Abyss: Manus, Voidling, Artorias, Wither simultaneously.
- Malenias: three complete Malenias, then three more after all first three die.
- Family Reunion: Gwyn, Artorias, Sif, Ornstein, Smough simultaneously.
- Ashina adds Demon of Hatred and Blazing Bull; four approach troops can survive
  the eight-second main entrance. Circus spawns a fixed Tung on each main boss
  family's terminal death, including the second Lion; Tung does not recurse.
- Radahn: one Consort + two Starscourges; each Starscourge's death adds a Consort.
  Frenzied Flame totals seven Midras. Furnace includes ten Smelter Demons.
- Granny: ten Fire Giants at each 10% lost, including the lethal threshold,
  100 giants total; large hits catch up every crossed one-shot threshold.
- My Favorite Game: five currently imported DS2 ordinary enemies followed by
  16 complete boss encounters, one at a time. Charred Loyce Knight gets an explicit
  solo turn because canonical global pools already include it with the Ivory King.
  Phase/helper identities remain within their complete source encounter.
- Final Exam/Eat My Butthole include base/expansion finales, including Manus,
  Ivory King, Friede, Gael, Consort Radahn, Granny, and required Heolstor/Straghess.
  Missing true finales remain explicit; a convenient imported boss never substitutes.

## Remaining content holds

First blockers below can hide additional missing actors; all unresolved actors
remain present in the workbook and authoritative JSON.

| Design | First blocker |
|---|---|
| Dragon Party | unresolved actor: Kalameet |
| Ornstein & Smough | unresolved actor: Super Ornstein / Super Smough (survivor power-up) |
| The Four Kings | unresolved actor: Four Kings |
| The Undead Union | unresolved actor: Gravelord Nito |
| Bugged Out | unresolved actor: Complete Sentient Pest / Gnoster fight adapter |
| The Skeleton Olympics | unresolved actor: Gravelord Nito |
| The Bug Kingdom | unresolved actor: Complete Sentient Pest / Gnoster fight adapter |
| The Flying Circus | unresolved actor: Sanctuary Guardian |
| The Final Exam | unresolved actor: ds2.nashandra |
| Eat My Butthole | unresolved actor: ds2.nashandra |
| Demon Princes | unresolved actor: Demon in Pain + Demon from Below -> Demon Prince complete source encounter |
| The Skeleton War | unresolved actor: Gravelord Nito |
| The Abyss Watches Back | unresolved actor: Four Kings |
| Thanksgiving in Limveld | unresolved actor: Tricephalos / Gladius complete fight adapter |
| Don't eat too many chocolates! | unresolved actor: Heolstor complete fight adapter |
| Sex Party! | unresolved actor: Complete Balancers fight adapter |
| The Dragon Breeding Program | unresolved actor: Kalameet |

Final Exam also needs Nashandra, Aldia, Isshin Ashina, Fader and portable full
Heolstor/Straghess encounters. Dragon Breeding additionally preserves missing
DS2 Ancient Dragon, Dragon Aerie dragons, Sinh, DS3 Ancient/Lothric Wyverns, and
Kalameet; installed Guardian Dragon, Midir, Oceiros, Rathalos, Placidusax and
Fortissax are included. Demon Princes includes existing DS2 Covetous Demon,
Demon of Song and native Smelter plus the new DS3 Stray Demon, but the complete
Demon in Pain/Below -> Prince encounter is still missing. Vanilla Nightlord raw
bodies and phase references were not relabeled as complete portable fights.

Custom final expedition activation remains off. Boss Lab tests do not write
expedition completion/reward flags. Available native final previews are separate
round-trip evidence, not live victory/reward certification.


## Installed package and final checks

Installed universal seed 201030: 243 map/event pairs, 6,183 encounters and 6,476
native actor members. Role/rating audit checks 230 boss and 5,953 enemy contracts,
with zero supported hostile placements left unreplaced. Four rare Goblin Time
POI choices occur in this seed; both 50-body POI recipes remain eligible for
future seed compilation. Selection is baked into the package, not rerolled by
a live spawn. The rollback journal is extracted/poopreign/native_owned.json.

The installed DLL build passed six CTest checks. 96 focused Python checks passed;
installed source dependencies, file hashes, assets and controller receipt passed
launch preflight. 25 available final recipes have native preview round-trip
evidence (24 initial previews plus the new Elden Ring Experience; My Favorite
Game was refreshed after adding the Charred Loyce Knight's solo turn).

## Latest running-game continuation

The owner started another Nightreign process after the installed build was
announced ready. No input, audio, shutdown or game automation was sent to that
session. Nito asset staging was refused by the process guard before conversion.
The following SOURCE changes are prepared after the last installed DLL and
still need a closed-game build and validation:

- Optional controller summons (e.g. End Crystals) are excluded from boss HP and
  completion requirements and removed when the required family dies. Exported
  required-member lists are prepared; the new C++ regression was not built yet.
- Legacy DS1 builder gains --stage-only / --catalog for isolated reviewed input,
  emits only one character's rows and never writes mod/bin in that mode. Unsafe
  vanilla-regulation installation is refused for combined rosters. This path
  has two passing guard regressions and a live process-guard refusal, but no
  successful asset build yet.
- Nito's source definition is copied into
  extracted/ds1_expansion/owner_nito_input, moved away from colliding ER slot
  c8701 to unused private c9522 (NPC/think 95220000), with an explicit progression
  profile. It is not registered, built, installed or counted among the 41 ready
  encounters. Source magic 3006 / explosion 3007 and original FXR1 still require
  implementation; the prepared melee subset is not a complete Nito fight.

Next closed-game staging command:

```powershell
tools/.venv/Scripts/python.exe tools/convert/build_boss.py extracted/ds1_expansion/owner_nito_input --skip-tool-build --stage-only --catalog extracted/ds1_expansion/owner_nito_input/catalog.json
```


## Final wrap-up requested by owner

Owner asked to stop starting new work and save further imports for later.
Nito's experimental import now passed an offline basic-combat check: source
model and original attack animations, actual player damage, death and respawn.
The reference-pose skin check reports 0 m displacement over 173 bones. 109 original
sound cues from 18 samples are installed. Source spell 3006, explosion 3007,
original dark FXR1 shroud, skeleton encounter and verified music remain missing.
Nito stays PARTIAL; its inclusion enables manual experimental tests only.

The Undead Union, Skeleton Olympics and Skeleton War now have test graphs:
44/58 testable = 32 complete contracts + 12 experimental PARTIAL-import fights.
14 remain blocked. Source completeness, combat balance and native expedition
completion are separate from testability. No incomplete actor was promoted to
ordinary/native expedition selection. The optional-helper cleanup DLL was built
and all six CTest checks passed after the owner closed the game again.

Nito's receipt: extracted/poopreign/nito_basic_live_check.json.
The agent-owned Nito test process was unmuted and closed. The same native
encounter seed is being restored after its required temporary uninstall for
new combined regulation rows. No further import work starts in this pass.

Resume with Nito's missing source abilities/shroud and the 14 blocked designs.
Keep the 12 experimental imports clearly labeled. Original owner recipes and
all requested exact counts remain in the authoring JSON/workbook.

## 2026-11-04 launch repair after DS2 merge

Owner could not open the game. `launch_bosslab.bat` refused startup in its
preflight: the installed native manifest preceded merge `2f461c5`, so its
DS2 boss/controller/animation and `data/enemies.json` hashes were stale. Some
recorded phase tables had intentionally been removed by the merged repairs.
No Nightreign process was running; Steam was running with an active user.

Used the ownership-journal uninstall and regenerated/reinstalled the universal
package, preserving seed 201030, Night 1
`universal.native.encounter.d52780f5211b`, Night 2 `universal.ds2.darklurker`,
and the already installed custom final `custom.nightlord.the_dlc_final_exam`.
The existing activation settings were preserved. Both old and new manifests
have 6,191 encounters; the rebuild emits 244 map/event pairs and 6,489 actors.
The combined regulation was preserved through the append-only package build;
no source-game assets, character archives, DLL or frozen base were rebuilt.

The three preflight regression tests pass, and the regenerated installed package
passes the real controller/dependency/asset/hash preflight. Launched once through
`tools/launch_bosslab.bat`: me3 attached, DLL bootstrap completed, ImGui initialized,
and Nightreign had a responding game window. No gameplay input was sent. Left
the game open for the owner (PID 34528, created 2026-11-04 18:19:15 local;
ownership stamp in `logs/agent_session.txt`). Check processes before any install.

Recovery inputs, rebuild command and launch/rebuild logs are local under
`extracted/launch_repair/20261104-181640/`. This verifies startup, not deployment
of every merged DS2 asset repair: the separate DS2 global check still reports
41 issues against the older installed DS2 builds. Those were not the startup
blocker and remain separate work; encounter gameplay/completion is not certified.

## 2026-11-04 difficulty-based rune rewards installed

Owner requested rewards based on the defeated enemy's own difficulty, calibrated
against native enemies/bosses instead of the replaced placement. See
[RUNE_REWARDS.md](RUNE_REWARDS.md). The shared native compiler now assigns each
independent required combatant a linear rating-based reward, with native median
rates of 53.846153846 per enemy rating point and 462.760416667 per boss point.
Successor phases pay once at their highest phase rating; optional helpers remain
runeless. Custom final-arena combatants now receive the same policy.

Installed seed 201030 and existing selected fights preserved. All 6,191 encounter
budgets reconcile; binary readback verifies 6,489 actor rewards and 749 zero-rune
helper variants. Exact map/choreography and non-rune row comparisons pass.
89 focused offline checks pass; three unrelated existing workbook/source-history
tests reproduce their baseline failures against the current 59-design data.
No DLL, imported assets, source/frozen-base regulation, or authored recipes changed.
No game was launched; live reward/balance behavior remains for owner play-test.
Recovery and audit: `extracted/rune_rewards/20261104-212038/`.
