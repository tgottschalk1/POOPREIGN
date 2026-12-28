# ER / DLC continuation checkpoint — 2026-10-21

The owner's ordered task is **finish ER/DLC, then automatically overhaul every
RoR2 import with original-reference VFX as the highest priority, then audit RoR2**.
ER is not finished. Do not switch rosters, call these encounters complete, or
enable their random selection prematurely. Necessary testing is authorized.

## Current state

- 26 registered manual actors, 21 encounter recipes, 35 resource models.
- All entries remain `IMPORTING`, `spawnable: true`, `encounter_role: lab-only`.
- **0/21 complete scripted encounters.** Original combat is observed, which is
  different from complete phases, helpers, rewards, scaling and multiplayer.
- Current regulation SHA256:
  `f52cd122d136982d7a9b00014c30c332dcd7633e4b8d4dfc55fae5ac47dbec78`.
- ER append spec: **4,371 rows**. Frozen combined base is unchanged. Exact cached
  native seed **201030 / Night 1 Wither / Night 2 Mithrix** remains installed.
- The game is closed. Agent-owned sessions were 36768, 29444 and 6364. Logs are
  archived under `extracted/eldenring/full_repair/runtime_owner_<PID>.log`.
  The last session entered an expedition on the separate BossLab save; the next
  launch may resume that expedition. Never touch the owner's `NR0000.sl2`.
- Workspace contains extensive earlier unrelated changes. Do not revert, stage
  or commit those changes as part of ER. Source game assets stay ignored.

## Repairs already installed

| Root cause | Concrete repair / evidence |
|---|---|
| BND payloads not 16-byte aligned | Aligned writer and owned-archive repair. Beast's first intentional fatal error is diagnosed, not guessed. |
| Missing internal Havok resource paths | Indexed fixed-width resource relocation, external compendium support, guarded installation. Beast's second null graph lookup is diagnosed. |
| Lua export metadata still named old goals | LUAI/LUAGNL names and numeric goal IDs relocated with original bytecode. |
| Private `GOAL_` constants absent from NR common Lua | Original constants injected before unchanged source code. Separate after-attack IDs prevent adjacent battle collisions. Thirty battle + six logic bundles. |
| Cloth/bone/part labels over-renamed | Restored original semantic labels; only actual resource identities change. |
| Distinct collision capsules collapsed | Source map and character capsules restored on isolated NPC rows. |
| Source HKS projects loaded NR common scripts | Private original `c9997.hks` -> `c8699.hks`, `modifier.hks` -> `er_modif.hks`; 33 behavior archives reference them. Common graph/animation identity stays c9997. Cache version 4. |
| Conflicting original attack/projectile rows | 29 private attacks, 14 private projectiles with reverse-parent closure, 38 ER-owned bindings rewired. Native rows untouched. |
| Two material name collisions | Exact original Malenia teeth and Starscourge belts under private same-width names. Original case retained. Existing shared entries preserved. |
| MSB permanent effect sets omitted by debug spawning | Rellana source set 109000/effect 4301 and Putrescent set 103020/effect 8086 retained in unused private NPC slots. 8086 is a sight modifier, not a floor fix. |
| Wrong/missing music lookup | Original EMEVD BGM ID -> original Wwise PARAM -> music states/playlists. 43 decoded playlists, 26 entry bindings, twelve source effect predicates. Rennala uses her actual combat playlist. Gaius legitimately uses source Fortress routing 950000. |
| WEMs treated as flat paths; stateful sound omitted | Sharded media lookup, source SpEffect.stateInfo filters, all active TAE layers. 111 audio files updated, 32 packs, 8,225 gated cue instances. Unresolved switches/dynamic offsets remain explicit. |

Tools and config are in `tools/eldenring/`, `content/eldenring/`; C++ audio changes
are in `src/game/chr.*`, `src/lab/audio.*`, with actual actor pointers passed by
`src/lab/lab.cpp`. The latest DLL build passed before the data-only refinements.

The source-preserving static check covers full FLVER bytes (normalizing only
approved material paths), cloth payloads, hierarchy, animation samples, graph
data, TAE payloads/groups/timing and private original common HKS. It is **not** a
rendered comparison. A case-only mismatch in the two new private material paths
was caught and repaired; the final asset audit is rerun after that correction.

## Actual gameplay evidence and failed attempts

- `runtime/20261021-181232_manual`: parsed actual first-session Beast/Malenia
  combat logs. Beast uses original combos and damages the player without either
  previous crash. Malenia combat/model screenshot exists; full fidelity not proven.
- Earlier `runtime/*/report.json` cover all 26 spawn attempts. Some early actors
  spawned into scenery or outside the training floor. Do not count those as
  proof that an AI is broken, or as a passing encounter test.
- `runtime/20261021-183446`: full recent TAE ring samples. DLC graphs often emit
  an empty pose TAE after an attack TAE; the old newest-animation logger alone
  falsely suggests idling. Attack IDs and damage are observed on many actors.
- `runtime/20261021-191125_manual`: Rellana's original effect 20012001 triggered
  the original music transition 623998147 -> 956591345. Death animation observed.
  Morgott attacked and entered low-health clips, then a grab killed the test
  character despite the lab HP-refill setting. No full phase/grab certification.
- `runtime/20261021-232651`: after private original common HKS, Beast and Godfrey
  attack and damage the player without a crash. Godfrey attacks include
  3001/3003/3004/3007/3012/3015/3017. Putrescent attacks too, then travels laterally
  beyond the small training floor and falls. It is still an open issue.
- Session 6364's subsequent field attempt was **interrupted**: a concurrently
  spawned Minecraft impact host was the final spawn pointer in the log, and the
  probe correctly rejected its different NPC ID. Pointer selection now searches
  for the requested NPC ID, and interruption cleanup requests lab despawn.
  The corrected field probe has not been rerun. Real Putrescent combat occurred
  in that field log, but ground/fidelity was not certified.
- A temporary test-player max HP write was immediately recomputed by the game;
  original cap confirmed restored in `field_hp_backup.json`. Do not rely on that
  method for invulnerability. Lab refill can still lose to a fatal hit/grab.

Current per-actor component table: `ELDEN_RING_REPAIR_AUDIT.md`. Receipts and
original before/after backups: ignored `extracted/eldenring/integration/` and
`extracted/eldenring/full_repair/`. `material_repair.json`'s latest entry is the
case correction; its earlier dated backup records the original material addition.

## Next work: original encounter orchestration

1. Rerun the corrected field probe on a broad clear floor. Original actors need
   enough room for their actual long moves. Diagnose Putrescent's travel against
   terrain before altering physics. Never warp NPC position every frame or hide
   broken meshes. Verify Rellana/Morgott/Fortissax after latest data refinements.
2. Read `full_repair/event_compatibility.json` and source events before writing
   an adapter. All 21 extracted event graphs were checked. Debug spawns currently
   use **event entity ID 0** (`src/game/spawner.cpp`); original references cannot
   find them. Private entities/groups, flags, regions and helper ownership are
   required. Do not reuse original progression flags in Nightreign.
3. Use native EMEVD where possible so engine/network ownership stays coherent.
   Existing native compiler: `tools/poopreign/native_encounters.py` (`Bytecode`)
   and `tools/NrTool/PoopreignNative.cs`. Metadata is local
   `extracted/research/encounters/nr-common.emedf.json`. Do not blindly copy raw
   ER instructions: camera `2008[1]` loses one argument; cutscene `2002[11]` adds
   a boolean; CreateNPCPart `2004[22]` widens its part ID. Source `2003[16]` lacks
   NR metadata. Cinematics/arena commands need explicit adaptation outside ER.
4. Before enabling a completed actor in native encounters, represent **original
   engine AI** in registry/eligibility/adoption. Existing paths currently require
   a DLL controller/config/animations table (`tests/boss_controller_test.cpp`,
   `tools/poopreign/native_encounters.py`, runtime lab adoption). Do not attach a
   generic controller to satisfy this check. Keep lab-only exclusion until actual
   phases, lifetime and final death ownership are implemented and validated.
5. Suppress source progression/loot on encounter-owned NPC variants; use the
   existing custom completion/reward/grace path. Preserve workbook IDs, ratings,
   weights, custom health bars and cached native map selection. Do not install a
   newly reshuffled package just to test an ER actor.

Original full source EVS references now exist for all 21 recipes at
`full_repair/source_events/<key>.evs.py`. The original numeric EMEVD is authoritative;
Soulstruct falls back to simple EVS for an unrelated Placidusax-map event. AI
reference inspection covers 36 bundles / 1,048 functions at `source_ai/index.json`.
Decompiler text is never recompiled into the import. The decompiler cannot fully
decode common c9997 HKS (unimplemented opcode); its original bytecode is available
and installed verbatim under the private filename.

### Exact source phase starting points

| Encounter | Source event / requirement |
|---|---|
| Malenia | 15002811: HP <= 1, no effect 18480 and attacked; original immortality, revival effects 18000/18001/18002, switch 18015 -> 18016, masks 10/11/12, NPC parts 10/310, helper 15000801, animation 20002, replan and timed immortality release. No HP-50% substitute. |
| Beast -> Maliketh | 13002811: first actor 13000801 <= 0.5500000119 HP; hidden 13000800 shares damage, keeps remaining HP, animation 20015. Not a full-HP death successor. |
| Godfrey -> Hoarah Loux | 11052811: first actor 11050801 <= 1 HP, source immortality/shared-damage setup; enable 11050800, animation 20020. |
| Radagon -> Elden Beast | m19 source events 19002810/11/12; separate source entities 19000810/19000800, cutscene/arena relocation and exact phase music. |
| Rennala | Current manual entry is original combat c2031 / 14000800, with correct combat music. Full fight still needs library-phase c2030, juvenile/helper setup and transition. |
| Rykard | 16000801 serpent and 16000800 Rykard; separate source phase actors, summons/arena mechanics and original state changes. |
| Fire Giant | 1052522811: first actor 1052520801 reaches zero; original second actor 1052520800, animation 20000 and source part mechanics. |
| Consort Radahn | 20012811: first 20010801 <= 0.6499999762 HP, hidden 20010800, shared HP, animation 20011; preserve helper/clone mechanics. |
| Messmer | 21012811: first 21010801 <= 0.5 HP, second 21010800, masks and effect 20010612, animation 20003; serpent helpers required. |
| Midra | 28002811: weak 28000801 dies -> boss 28000800, animation 20000; subsequent source music state 1 -> 2 on effect 20010298. Missing player receiver 70690 is separate. |
| Scadutree Avatar | Three bodies plus health proxies; source events/proxy deaths and flag 2050482802 enable subsequent bodies. Do not replace with three generic respawns. |
| Putrescent Knight | 22002810: main 22000800 + helper 22000801, damage reference, lock-on points, original intro 20010 and effect 20010097/98, source animation/HKS coordination. Open-field travel/ground still needs verification. |
| Remaining single-actor fights | Inspect each extracted graph. Source AI often drives phase effects directly; twelve exact music predicates are in `content/eldenring/music_phases.json`. Environmental/part/region mechanics and ownership still need review. |

## Other actionable remaining repairs

- Shared bank conflicts: **4,231 FXR, 2,425 resource lists, 151 textures, 146 effect
  models, ten animation binders** (6,963 entries). Scope actual dependency closure
  from TAE FFX fields, SpEffectVfx, original FXR references/resource lists before
  private cloning. Preserve original textures/materials/meshes and typed references.
  `NrTool fxr-audit` provides parsed FXR and references; raw integer replacement
  alone is not a semantic proof.
- Generic Bullet 1000/1005/1020 still differ. Their numeric values can also be
  unrelated HKS/animation constants, so do not globally replace those numbers.
  SpEffectVfx 54340 also differs (source midst SFX 621325 vs native 621380);
  follow all caller/effect references before private relocation.
- Non-neutral source-only FinalDamageRate rules and Romina remote detonation
  need faithful adaptation. Do not silently bake approximate damage or discard
  a mechanic and mark it done. Neutral schema differences are already handled.
- Nineteen source grab receiver families were staged; eighteen native TAE IDs
  exist but differ. Midra **70690** is absent. Original player clips/compendia are
  local at `player_source/ER/clips/`. Compare actual rigs and paired protocols;
  append isolated original receiver resources/graph support while preserving
  every existing player entry. Never replace all of c0000 with ER's binder.
- Reno/Rennala's near-camera black triangles and Midra's initial flame/appearance
  need clear-distance rendered review; earlier screenshots were not sufficient
  to diagnose those details. Static matches alone do not certify appearance.
- SFX still omit unresolved Wwise switches and dynamic-offset events. Do not
  choose an arbitrary branch. Music uses a sidecar decoder; native-theme overlap
  during real encounters is not certified and needs an explicit ownership check.
- No second offline client/session was available for multiplayer verification.
  Do not infer synchronization from a local targeting or damage probe.

Engine API leads (not runtime-call certification): `inspect_native_api.py` showed
NR 1.3.3 effect apply wrapper at RVA **0x3C7FD0**, matching the original ER
ChrIns::apply_speffect(chr, id, dontSync) setup, and removal **0x3CDD40 -> 0x504E80**.
The read-only membership helper is already code/RTTI guarded in `src/game/chr.cpp`.
Any new calls need exact code/version guards, validated ownership, the game thread
and a controlled test. Do not use an ER RVA in Nightreign or guess display-mask,
immortality/part offsets. Native practice HP settings can help trace the game's
actual invincibility API; direct max-HP writes did not persist in field.

## Safe validation procedure

1. Check `tasklist /FI "IMAGENAME eq nightreign.exe"`. Build/install only after
   actual process exit; Stop-Process/Wait-Process can return while tasklist still
   shows the terminating game. Never install while it is listed.
2. Preserve the exact native cache during parameter changes with
   `repair_params.py`; use reviewed repair scripts rather than rerunning initial
   `install_partial.py`/`package_native.py` against active definitions.
3. Offline checks after relevant changes:
   `tools/.venv/Scripts/python.exe tools/eldenring/audit_assets.py`, then
   `audit_roster.py`; `tools/validate_roster.py --assets`;
   `tests/test_er_roster_identity.py` (six checks);
   `tools/poopreign/validate_native_package.py`. Appropriate DLL/controller tests
   already passed; repeat them when C++ or controller contracts change.
4. Launch **only `tools/launch_bosslab.bat`**, offline me3/BossLab save. Record
   the PID in `logs/agent_session.txt`. If owner takes over, stop automation and
   do not terminate their game. Only terminate a PID this agent launched.
5. `tools/poopreign/game_control.py` controls an existing window. Standard menu
   sequence is Enter/title warning, click Continue, wait for load. From hub:
   M -> left **Sparring Grounds** row -> F. In practice, M opens settings; the
   third icon at (444,186) exposes the Roundtable menu for leaving/expeditions.
   Window coordinates use 1920x1080 scaling. Always confirm menus before input.
6. Commands go to `logs/lab_cmd.txt`, only when no command is pending:
   `test`, `invincible`, `arena`, `spawnfront er.<key>`, `hurtboss <amount>`,
   `kill`, `despawn`. HP reduction is a phase probe, not a full fight test.
7. `runtime_probe.py` runs 10–40 second actor checks. `--saved-lane` is for a
   visually verified current-session practice lane only; `--field` collects
   original TAE/positions in an already-checked open field without that reset.
   Field damage totals can include other world actors. Do not reuse another
   PID/player's anchor. Stationary reference-camera layouts differ in expedition.
8. For Rellana, expect original 623998147 music at entry; reduce HP below half,
   wait for her actual effect 20012001/phase animation, then expect 956591345.
   Verify death ends the theme. For every actor, check visible mesh/rig, pursuit,
   attacks, effects/projectiles and death; compare actual original references.
9. For full encounters, test all source phase conditions/helpers and one final
   completion/reward/grace. A manual phase2 spawn is not proof of a transition.
   Test POI, field and Nightlord placements and multiplayer before certification.
10. Save logs/screenshots and failed attempts; update the per-actor table. Never
    mark a whole encounter complete because its model spawns or a build passes.

When Phase 1 actually meets those requirements, resume RoR2 from the top of
`ROR2_BATCH_PROGRESS.md` and the owner's new accuracy instructions. Use only
`tools/reflab/ror2/reflab.py` for the protected `C:\GameMashups\RoR2RefLab` reference
lab. The Steam source install stays read-only. Compare rendered original VFX and
parameters before claiming visual accuracy; preserve all encounter integration.
