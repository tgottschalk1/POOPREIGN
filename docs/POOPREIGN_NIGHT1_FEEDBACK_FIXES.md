# Night 1 feedback: integration repair and evidence

Updated 2026-10-21. Current installation is recorded in
`data/poopreign/native_manifest.json`; detailed continuation is in
`POOPREIGN_PROGRESS.md`. No commits or staging were performed.

Installed normal package: seed **201030**, regulation **46c39fa6508e53c4**,
242 maps, 8,973 definitions, 10,705 reserved members, 79 independent registry
roots. Night 1 Wither / Night 2 Mithrix were selected without forced test picks.

## Root causes and changes

| Report | Cause | Repair |
|---|---|---|
| Idle natural imports | Unreachable constructor initializers, unusable activation effect template, incomplete character enumeration, AI enabled after a readiness wait, controllers surviving stale actor instances | Prepend initializers while relocating parameters; neutral persistent self-target receipts; bounded typed character sets; enable native AI before readiness; prune stale/unready instances and initialize controllers on each actual actor |
| Vanilla POI/camp enemies and duplicates | Script-owned actors intentionally bypassed replacement; limited faction/map filters; mutually exclusive MSB variations forced active | Replace script-owned actors one for one while preserving their identities/groups and native contracts; share faction classifier and inventory-wide coverage checks; retain original variations |
| Narrow selection | Registry selection reduced to eight spreadsheet singleton aliases and restrictive difficulty matching | Include 79 implemented independent registry roots, deduplicate aliases, soft difficulty probabilities, recent-selection penalties, day-biased first-visit alternatives |
| Excess runes | Imported NPC rows inherited source reward values rather than native placement budgets | Allocate exact native base reward once across terminal required actors; preserve native loot once; zero rewards on controller summons and faction helper rows |
| Permanent/early bars | Imported UI bypassed engagement and cleanup; shared names linked unrelated actors | Native HUD events and healthbars, engagement/damage/distance/death gates, unique encounter link IDs, live-phase ownership transfer |
| Missing audio | Source audio loaded only for developer-selected actors; incorrect Sekiro sound-type namespace | Load/cache each world actor's source bank, spatial playback and actor following; source-verified music bindings with encounter arbitration/fades; correct Sekiro floor-event namespace |
| Night sequence/progression | Partial boss takeover left competing native encounters; polling death conditions retained false state | Replace the entire Night constructor and original parts, preserve native completion flags, use blocking native death conditions and explicit stage/phase gates |
| Reloaded idle actors | Per-instance effects disappear on rebuilt actors; first persistence implementation used nonexistent 6xxx flag banks | Separate restarting lifecycle watcher and persistent spawn receipts in registered 8xxx/9xxx banks; bounded event/flag allocator, native operand reservation and audit |

## Spreadsheet and eligibility

The workbook currently marks Guardian Ape and Isshin as **Single boss**. The owner
confirmed preliminary enemy definitions will be supplied in a future workbook.
No pre-boss composition was invented. Explicit configured waves must resolve all
actors, counts, combat-controller dependencies and progression gates before they
enter selection. Incomplete themed rows remain excluded with reasons.

Incomplete DS1 entries, False Son, and support-only objects cannot enter the
independent random pool. Functional roster members were not removed to improve
variety. Exact exclusions and source-audio event gaps are listed in the
[generated integration audit](POOPREIGN_INTEGRATION_AUDIT.md).

## Verification

- DLL builds; 26 native Python checks, three launch-preflight checks, two audio
  checks and four CTest checks pass.
- Seed 201029 live: naturally placed Guardian Ape attacked and damaged the agent
  player; test HP damage triggered native phase-one death, headless activation,
  shared native bar and Night 1 completion, followed by native Day 2.
- Fresh Day 2 replacements activated. Isshin's three phases initialized, attacked,
  transitioned and completed through native events. The Spirit Shelter portal
  appeared and normal F interaction traveled to the Shelter. Day 3 flag 7510
  was not yet observed; Shelter travel alone is not proof of the entire final-day
  flow.
- Those tests used invincibility, accelerated time, player-only travel and test
  HP damage. They do not establish normal-run leveling or source-game fidelity.
- Final normal package live: Wither animated/flew, fired skulls and hit the player;
  its test defeat completed Night 1 and reached native Day 2. The initial rune
  payment was 15,600 for the exact native base budget 1,300 with the existing
  engine 12x expedition scale. Later native encounter/progression payouts remain
  separate; this is not a claim that the initial payment is the entire Night reward.
- Mithrix moved and attacked, handed off to the configured injured successor,
  changed from source Song25 phase 1 to phase 4, and completed native Night 2.
  Native bars cleared; the Spirit Shelter portal worked. Normal doorway/F
  interaction then entered the final arena and set actual native Day 3 flag 7510.
  Final Nightlord victory was not tested.
- Final readiness guards: zero driven among 635 graph-uninitialized parts and
  zero driven among 655 inactive living parts in a live census. A prior graph-only
  build similarly drove none of 1,382 uninitialized parts.
- Seed 201030 live: Greater Wisp disappeared from the native census on unload,
  rebuilt at a new actor address, and resumed actual animation/cannon cycles on
  close return. The persistent spawn receipt survived and no death was counted.
  Earlier return attempts used raw map coordinates that ignored per-map offsets;
  their distant animation -1 samples do not establish a broken close reload.
  The current watcher avoids transient-HP exits and retries native activation.
  A second close-return cycle also resumed animation on another rebuilt instance.
  Dormant script-owned parts are additionally gated by actual animation readiness
  before the DLL adopts them for source AI/music; latest live regression pending.
- Full per-enemy/game frequencies, difficulty histograms and zero-selection
  checks are in the [selection simulation](POOPREIGN_SELECTION_SIMULATION.md).
  Simulation is hypothetical selector evidence, not measured fight frequency.

Live log: `logs/feedback_native_nights_pass_reload_bank_failed_20261021.log`.
Final normal-pair log: `logs/feedback_final_normal_pair_verified_20261021.log`;
Day 3 screenshot: `logs/feedback_final_gate_interact.png`.

## Explicit remaining limits

The native adapter covers expedition map families 30–59 and m60 blocks >=40,
including map variants. Tutorial/Hold/remembrance/Nightlord arenas outside that
scope retain their existing integration. Two m50_10 parts have missing original
NPC rows (42900040/42901010) and remain explicitly unclassified.

Source SFX packs and playable PCM files have been audited, but unresolved loops,
dynamic/shared event IDs and Sekiro terrain-dependent surface switching remain.
Five Sekiro miniboss music associations are unverified: Blazing Bull, Chained Ogre,
Long-arm Centipede Giraffe, Mist Noble and Shichimen Warrior. RoR2 ordinary boss
music is selected by the source scene, not a unique character theme; its scene
routing remains unassigned. Dedicated Mithrix/Voidling phase tracks are separately
bound. Wither and ordinary Valheim minibosses have no dedicated character track
in the audited source. No unrelated music was substituted. Exact installed files,
hashes and unresolved IDs appear in the generated audit and its JSON evidence.
The current music receipts contain 36 installed bindings to 32 distinct files.
One additional catalog entry failed decoding/routing: Sif's source event
`m120000000` (map `m12_00_00_00`, event `11205394`) resolved to no FEV samples.
`music/ds1/m120000000.wav` is not installed or claimed playable. Sif's partial
combat integration is also excluded from the random pool.

Every POI grace/reward, all navigation/clearance cases, native music mixing and
ordinary leveling still need representative gameplay checks. Compilation and
controller requests alone do not establish functional combat. The queued complete
RoR2 behavior review follows the integration repair; it is not certified here.
