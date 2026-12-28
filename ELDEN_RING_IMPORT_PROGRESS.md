# Elden Ring / Shadow of the Erdtree integration — 2026-10-19

**2026-12-13 owner visual notes (Claude, offline; 18 materials installed 18:56, rest STAGED):** `tools/eldenring/repair_owner_visuals.py`
(docstring = full root-cause list). Cause of the material notes: `repair_shaders.py` fed native templates a shared
noise / mask texture when that was the source material's only albedo/emissive (Placidusax fur = RGB mask
`c4520_test_a` "rainbow"; Elden Beast ura/inside/silhouette shells, Metyr's orb = `AAT100_Crystal_*` grey noise
"white/milky"; Midra robe + Scadutree stem rune = Crystal noise as full emissive "super bright"). Miquella's hair is
UV-laid on the player hair atlas (`AAT500_PCHair_3m`) but sat on C[Fur] with the `AAT500_Hair_02` strand atlas, so
the phase-2 golden hair cape barely drew; now on `P[ChrCustomize][Hair]` (template C[c2120]_Hair_long, gold
color_4). Malenia's Scarlet Aeonia bloom (Arts_Petal) and Bayle's phantom wings (HU_Wing) are faded in by ER's own
shader via TAE 198 -> MaterialExParam 10300 `C[PixelKill]_Int` (Malenia 3019 / 20002 0.5-10.2 s) and 2000
`Arts_Fade[Int]` (Bayle 3025-3029); on a native template they drew always -> original absent shader restored (not
drawn). To show them in those clips: give the mesh an unused `#NN#` draw group (NpcParam mask off), native glow
template, and TAE 233 windows with `NrTool tae-draw-masks` (as DS2/MHW builders). Midra is "headless" because his
head is effect 650590 (SpEffect 20010268, dummy 30) added by transformation clip 20000 that a lab spawn never plays;
source row 50510000 has it resident in spEffectID20 -> ER spec row 1150510086 now carries it (needs a regulation
rebuild). Install (game closed): `repair_owner_visuals.py --install`, then `bash tools/ror2/reinstall_regulation.sh`.
Receipt: `extracted/eldenring/full_repair/owner_visuals_20261213.json`. Not seen in game; colours are approximations.
Follow-up (same day, staged): `--draw-groups` does the faithful bloom / wings - Malenia's petal material renamed
`#22#Arts_Petal` in c8730.chrbnd (group 22 unused, off in 1121200056/57), Bayle's `#00#` (only the wings) turned off in
spec row 1151200085; both on C[c2030]_Egg_Emissive with source textures + g_GlowScale; TAE 233 (mask byte = group
index; 2 = unchanged) shows the group over the source 198 windows (3019/20002 0.5-10.2; 3025 0-8.367, 3026 0-7.067,
3027 0-4.567, 3028 0-3.333, 3029 4.267-15.033) and hides it at frame 0 of every other clip and after the window
(import-other clips without own events skipped). The converted ER TAEs carry the renamed model ID only at 0x50
(0x90/0x94 keep the source ID) which SoulsFormats rejects; the script aligns it on a scratch copy and restores it.
Radagon's hair (C[c2190]_Hair_ColorBlend) lost its red colour_0 and Hair2 had the strand atlas as colour map -> now
native C[Fur] tint. Install: `repair_owner_visuals.py --draw-groups --install` (updates mod/chr + package/chr and the
installed_partial / assets digests), then `bash tools/ror2/reinstall_regulation.sh`.

**2026-10-22 (Claude): source phase hand-offs, source event rules, engine SpEffect API and native encounter
integration are implemented and agent-tested; ER bosses are now in the installed seed-201030 package as field/POI
bosses. Current state, evidence and next steps: `docs/CLAUDE_HANDOFF_20261022.md`; per-actor table:
`docs/FIDELITY_TRACKER.md`. Sections below are Codex's earlier history.**

**2026-10-21 current checkpoint: 26 original actors / 21 encounters remain lab-only. Real offline combat probes now show original attacks and player damage, including Beast Clergyman without either previous crash. All 26 actors have original source music. Full source phases/helpers and encounter ownership remain unfinished: 0/21 complete scripted encounters.**
The original resources are real converted game data, not substitute bosses. Registry entries and imported assets alone do not complete an encounter.

## Resume checkpoint: original combat restored; full encounters still pending

Latest owner sequence: **Phase 1 finish and validate ER/DLC, then automatically
Phase 2 RoR2 accuracy overhaul (VFX first), then full RoR2 audit.** Do not start
RoR2 while ER is unfinished. Owner authorizes necessary tests and asks for a
detailed handoff before execution/context limits. `docs/ELDEN_RING_NEXT_STEPS.md`
contains the current blockers, exact continuation and test procedure.

The owner explicitly authorized necessary testing on 2026-10-21. Earlier dated
no-testing restrictions below are historical. Launch only through
`tools/launch_bosslab.bat`, offline, separate BossLab save; check actual process
exit before any build/install. Agent session 36768 is closed. Its logs/screenshots
and per-actor observations are in `extracted/eldenring/full_repair/runtime/`.

New shared fixes since the initial audit:

- Original Lua entry tables were fixed, then a second blocker was found:
  relocated scripts requested private `GOAL_` globals absent from native common
  Lua. `goal_constants.py` / `lua_chunk.py` inject exact original constants before
  the unchanged source instruction stream. Thirty battle and six logic bundles
  are installed; after-attack goals have separate private IDs. No substitute AI.
- All 35 imported resource models pass source comparisons for geometry, skinning,
  rigs, cloth, animation data and approved resource-name/metadata changes.
  This is static evidence; rendering and complete combat fidelity remain open.
- `music.py` traces original EMEVD BGM IDs through original Wwise state switches
  and playlists. **43 source phase playlists decoded; 26 actor bindings plus
  twelve effect-gated phase bindings installed.** Rennala uses BGM 203000's actual
  combat state. Gaius uses source BGM 950000 (Fortress), as original events do.
  C++ phase latches use verified source effects and original HP conjunctions,
  retaining state after transient effects disappear. Rellana's original phase
  effect and matching track transition were observed in game (session 29444).
- Sharded source WEM lookup was fixed. Sound effects now honor original
  SpEffect.stateInfo predicates and all active TAE layers. **111 audio files
  updated, 32 model packs, 8,225 effect-gated cue instances.** Unsupported dynamic
  offsets / unresolved Wwise switches remain explicitly omitted, not guessed.
- **29 conflicting attacks and fourteen dependent bullets** cloned under private
  IDs; **38 ER-owned bindings** rewired. The second projectile pass restores
  Morgott lifetime/radius and Fortissax volley count/spread with parent closure.
  Original/native rows stay intact.
  Direct Lua/HKS/TAE references were checked before parameter-only relocation.
  The combined builder preserves the exact cached native seed 201030,
  Night 1 Wither / Night 2 Mithrix maps, events and selection.
- **Two material conflicts resolved:** Malenia teeth and Starscourge Radahn
  belts now reference private, exact original materials. Three archives updated;
  all 18,401 existing shared entries preserved. Geometry and shader payloads
  untouched. Rendering after this change is not fully certified.
- Original projects were still loading NR's shared **c9997.hks / modifier.hks**.
  Source copies now live under private `c8699.hks` / `er_modif.hks`; 33 behavior
  archives reference those filenames only. Common graph/animation identity
  c9997 is retained. Source/native scripts differ, and native shared scripts are
  preserved. Resource cache version is 4. Session 6364 observed original attacks
  and player damage from Beast Clergyman and Godfrey after this change, no crash.
  This establishes compatibility for those short probes, not every script path.
- Debug spawns omitted original permanent MSB effect sets. Two reviewed private
  NPC rows now include source Rellana effect 4301 and Putrescent sight modifier
  8086 in unused resident slots. Exact source sets and neutral NR semantic
  conversion checked. This does not fix Putrescent's arena/floor issue.
- All **36 original AI bundles / 1,048 functions** have reference inspections in
  `full_repair/source_ai/`. Decompiled text is reference only; runtime still uses
  untouched original instruction streams plus private binding constants.

Current regulation SHA256:
`f52cd122d136982d7a9b00014c30c332dcd7633e4b8d4dfc55fae5ac47dbec78`.
The current ER spec has **4,371 rows**.
Latest DLL build passed. Native package preservation and registry controller
checks passed. Roster validation now passes all 486 entries with a provenance-
checked allowance for distinct original phase actors sharing a rig; four focused
identity regressions pass. No duplicate identity bypass was introduced.

Runtime evidence covers all 26 spawn attempts, original theme starts and many
original attack clips with player damage. Overlay pose TAE can hide attack clips
from the old single-animation logger; the probe now inspects the full TAE ring.
Putrescent Knight fell below the Sparring Grounds after long lateral travel;
this needs an open-ground comparison, not a physics bypass. Godfrey now has a
valid attacking probe (3001/3003/3004/3007/3012/3015/3017; eight damage events).
Visual fidelity, every move/projectile, automatic phases/helpers, POI/field/
Nightlord ownership and multiplayer are not certified by these short probes.

**Next:** implement original source phase/helper orchestration with
verified engine/event APIs. Original EMEVD was extracted, not executed. Exact
source phase predicates and initialization are in `full_repair/source_events/`.
Do not enable random encounter selection until ownership and death handling work.
Event metadata audit covers all 21 encounters: direct raw script copying is
unsafe. NR changes camera arguments, cutscene fields and NPC-part ID width;
some source opcodes have no native metadata. `full_repair/event_compatibility.json`
records the exact per-boss issues. Native debug actors currently have entity ID
0, so source entity/group references cannot resolve without a private adapter.

Remaining shared blockers include **6,963 shared bank-entry conflicts**
(4,231 FXR, 2,425 resource lists, 151 textures, 146 models, ten animation binders), Midra
player receiver 70690, nonneutral source-only parameter semantics and multiplayer.
See `docs/ELDEN_RING_REPAIR_AUDIT.md` for the per-actor component table.

Session 6364's open-expedition probe was **interrupted**, not passed: a concurrent
world impact-host spawn displaced the probe's last-log pointer. Probe pointer
selection now checks the requested NPC ID, and interruption cleanup despawns the
lab actor; the corrected field probe has not been rerun. Its temporary player HP
cap was immediately recomputed by the engine; original cap confirmed restored.
Real Putrescent attacks occurred in field, but neither ground nor complete
combat was certified. Game is closed; agent logs 36768/29444/6364 are archived.

## Active task: full ER/DLC fidelity repair (2026-10-21, from 16:20)

Owner requests **every** registered ER/DLC boss: original AI, intact models/rigs,
animations, attacks/VFX/projectiles, source phases/helpers, correct original
music, encounter completion and multiplayer. Do not stop after these shared
fixes or claim the success criterion has been met. Inventory: **26 registered
actors / 21 source encounters**. Live per-actor report:
`docs/ELDEN_RING_REPAIR_AUDIT.md`; detailed ignored evidence:
`extracted/eldenring/full_repair/roster_audit.json`.

Historical initial checkpoint below; the resume checkpoint above supersedes its
runtime/music status and testing restriction.

Shared root causes diagnosed and repaired in this pass:

1. **AI lookup tables were not relocated.** Lua bytecode defined renamed
   functions, but LUAI/LUAGNL still called their old UTF-16 names. Generic logic
   `common60001_Logic` was paired with a lookup for `common10000_Logic`; boss
   battle export tables had the same fault. `lua_bindings.py` parses and fixes
   these actual name tables and LUAI goal IDs. `lua50.py` now replaces complete
   numeric name tokens, preserving leading-zero Act suffixes and player 10000.
2. **Specialized logic was never packaged.** Stable mappings now cover all six
   original logic bundles, including Rennala and her helpers. `runtime_ids.json`
   preserves the existing 30 battle goal IDs and generic logic ID. All **36
   original bundles installed**, **zero unresolved engine entry-point names**,
   and source instruction streams proven unchanged. No generic AI substituted.
3. **Cloth/part labels were over-renamed by the previous repair.** Indexed char
   arrays were safe to edit structurally, but opaque cloth/mesh/bone labels must
   retain their identity with FLVER/CLM2. Resource relocation now handles actual
   filenames and standalone character IDs only (`resource_relocation: 3`).
   Source-derived repair restored these semantic labels in **40 archives**.
4. **Two distinct collision capsules were collapsed.** Both ER and NR have
   map `hitHeight`/`hitRadius` and character `chrHitHeight`/`chrHitRadius`; the
   importer incorrectly copied the former onto the latter. Removed that alias.
   **15 isolated ER row amendments installed** (three logic and twelve NPC
   rows, including helper variants). All 26 selected actors now have correct
   original NPC fields and matching isolated logic/battle lookup bindings.

Offline full asset audit `audit_assets.py` compared **all 35 resource models**
against the owner's actual source binders: **zero source mismatches** after
permitted resource identity/TAE/CMSG metadata conversion. Geometry, skinning,
node hierarchy, original cloth payloads, animation samples, numeric graph data,
and TAE event timing are preserved. This does **not** establish rendering or
native animation/AI/TAE semantic compatibility inside Nightreign.

Combined builder used through `repair_params.py`; exact cached native package
**201030 / Wither / Mithrix** preserved, with its same maps/events/selection.
Regulation SHA256 now
`91d443e454d7e2cc591b95dda2fd4cbe75df68b4aa4cf41331bc25431e9870d0`.
No frozen base or unrelated roster spec was replaced. AI/parameter/asset receipts
are under `extracted/eldenring/full_repair/`; latest semantic-label repair is
`integration/resource-names-20261021-163444/receipt.json`.

**Continue here:** original music routing is being traced from source
`common_func` event **9005822**. Its `2010[10]` calls use the boss BGM ID and
phase state `0` / `1`, with stop states `-1` / `-2`. Source map constructors
provide exact BGM IDs (Rennala **203000**, Maliketh **211000**); do not guess from
track titles. Original Wwise map banks are `cs_mXX.bnk` in the sound archive;
Rennala `cs_m14.bnk`, Maliketh `cs_m13.bnk` and Init are extracted to
`full_repair/music/banks/`, with a wwiser XML dump `source_m14.xml`. Some banks
(e.g. cs_main) are in source `/sound/pck/first.pck` or normal.pck rather than sd
BHD. Source music is **not yet installed**. Music phases, source events/helpers,
shared conflicting attack/effect rows, native combat verification and multiplayer
remain pending. Keep lab-only exclusion until encounter ownership is implemented.

## Beast Clergyman second crash: internal resource names (2026-10-21)

Owner retried after the alignment repair. Run PID 13588 created c8720 at
15:31:12.765 and crashed at 15:31:13.015. This is a **different fault**:
`nightreign.exe+0x15AA98C`, reading `0x88` from a null graph lookup result.
There is no archive-alignment fatal error in this run.

Offline dump/disassembly identified the failing virtual method through RTTI:
`hkbBehaviorReferenceGenerator`, vtable `+0x2DF1728`, method pointer at
`+0x2DF17E0`. It calls the graph lookup at `+0x15A3250` and dereferences the
null result at `+0x88`. Original dump, disassembly evidence and extracted graph
inspection resources: `extracted/eldenring/crash_20261021_1531/`.

Concrete importer defect found by inspecting the actual installed graph data:
only binder entry filenames had been relocated. Inside those files, the project
still requested `Characters\\c2110.hkt` and `Behaviors\\c2110.hkt`, the character
still identified itself as `c2110`, the rig path still named `c2110`, and its
Lua files still requested `c2110.hks`, although the installed assets are c8720.
The main graph also retained the source identity `c2110.hkb`. Animation bindings
in external-compendium clips retained the old skeleton family too.

`havok.relocate_resource_strings()` now edits only INDX-declared, null-terminated
char arrays, replacing known five-character model IDs at fixed width. Complete
tagfiles use their own TYPE; TCRF animation clips resolve their original binder
compendium by ID. Numeric DATA, graph nodes, edges, track indices, compressed
animation payloads, event timings, TYPE/INDX tables and offsets stay intact. Conversion cache version is
now `resource_relocation: 2`. Unknown/missing compendia are rejected rather than
silently retaining stale references.

`repair_resource_names.py --install` applies this to owned character/animation/
behavior archives with hash checks, per-file backups, game-closed checks and
updated installer/cache receipts. No shared graph, HKS, regulation or DLL is
replaced. Completed: **139 distinct archives, 9,787 indexed resource strings**.
First pass corrected 77 complete-tagfile archives; the second corrected 62
external-compendium animation archives. The installed c8720 family now has no
remaining `c2110` strings; project, character, rig, graph and script references
name c8720. The regulation hash remains the same as recorded below. Latest receipt:
`extracted/eldenring/integration/resource_names_repair.json`; dated backups keep
both passes. The first receipt is at
`integration/resource-names-20261021-153539/receipt.json`, the second at
`integration/resource-names-20261021-153844/receipt.json` (under the ignored
`extracted/eldenring/` root). Runtime confirmation remains pending; owner still prohibits agent
testing, game launches and input automation.

## Beast Clergyman spawn crash: archive alignment (2026-10-21)

The owner's own run created c8720 / NPC 1121100072 / think 1121100000 at
15:12:11.853. The actor existed two frames later and reported 10,620 HP, then
Nightreign stopped at 15:12:11.969. Crash dump:
`C:/Users/you/AppData/Local/CrashDumps/nightreign.exe.20172.dmp`.

- The fault at `nightreign.exe+0x214E298` is an intentional null write of
  `0xDEADBA` in the engine's fatal-error routine, not evidence of a null NPC.
- Its caller at `+0x1DBF33` checks the embedded resource address with
  `test al, 0xF`. The failed diagnostic comes from `CSSplitBinderData.cpp:170`;
  the Japanese text explicitly says an embedded file is not 16-byte aligned.
- Installed c8720 animation and behavior archives had first payload offset
  `0x31E`; its model archive had `0x32E`. These violate that exact condition.
- Root cause: this environment's Soulstruct BND4 writer inserts **ten padding
  bytes**, rather than aligning entry starts. The ER importer used that writer
  for character, Lua, material and common-effect archives.
- `tools/eldenring/binder_layout.py` now aligns every stored payload to 16 bytes.
  Conversion, native Lua packaging and shared-resource staging use it. Old
  conversion caches require the new alignment marker before being reused.
- `tools/eldenring/repair_binder_layout.py --install` repairs only ER-owned
  archives whose current hashes match the original installer receipts. It
  retains embedded payload bytes and resource identities, backs up each changed
  file, updates ownership hashes, and checks Nightreign is closed before live
  writes. Staging is repaired too, preserving subsequent material relocation.
  Receipt: `extracted/eldenring/integration/binder_alignment_repair.json`.

Repair completed: **294 archives corrected and installed out of 297 owned
archives read** (three already had valid layouts). Beast Clergyman's first
animation/behavior/model payload offsets are now `0x320` / `0x320` / `0x330`.
All corrected files have recorded backups and updated ownership receipts.
The installed regulation SHA256 remains
`46c39fa6508e53c42d0782c4e2cb082cfdb5278dd4d10db212ebbbfed78e7d11`.

The owner still prohibits agent testing. No game launch, input automation,
build, unit test or simulation was run for this repair. This fixes the proven
archive-layout defect; native AI/HKS/Havok/combat compatibility remains unverified.
Keep the existing encounter limitations and lab-only status.

## Current continuation: manual actor access (2026-10-21)

The owner requested returning to ER so the original bosses can be spawned, and
explicitly prohibited testing while using the PC. No game was launched or
controlled; no unit, simulation, controller or gameplay tests were run.

- All 21 requested roots now have `spawnable: true`, status `IMPORTING` and
  `encounter_role: lab-only`. They use their original imported models, HKS,
  Havok graphs and cloned native Lua AI/think rows. No generic DLL combat
  controller or substitute boss was added. POOPREIGN selection stays excluded.
- Five additional source actors are separately selectable: Maliketh, Hoarah
  Loux, Elden Beast, God-Devouring Serpent and Fire Giant's second source actor.
  This gives manual phase access without pretending the original transition
  events run. Actor recipes: `content/eldenring/lab_actors.json`.
- Main entries now select Beast Clergyman, combat-phase Rennala, Rykard and
  boss-form Midra as appropriate, rather than inaccessible puzzle/human starts.
  Malenia and Messmer are named for their starting actors; their scripted
  transformations remain unfinished.
- **Correction to the old handoff:** the current combined regulation already
  contains all 4,328 staged ER rows, with every exported field matching. They
  were included by an intervening combined build. An attempted append hit its
  duplicate-row guard before installing; the exact original POOPREIGN package
  was restored. No ER or native regulation row was overwritten in this pass.
- Installed the staged shared material bank (536 original additions) and two
  common effect banks (9,211 additional effect/texture entries). Existing native
  entries are retained; the 6,965 recorded source/native conflicts remain
  unresolved. Shader/rendering/effect behavior has not been observed in game.
- Native POOPREIGN seed **201030**, Wither / Mithrix, and regulation hash
  **46c39fa6508e53c4** are unchanged. Its cached maps/events and encounter
  controller files were retained. RoR2's new staging batch remains uninstalled.

Installer: `tools/eldenring/install_bosslab.py --install`. It reads the actual
installed rows, refuses conflicting owned/shared files and a running game, and
publishes entries after dependencies. Receipt/backups:
`extracted/eldenring/integration/bosslab_install.json`; operation log:
`logs/eldenring_bosslab_install_20261021.log`. An existing receipt requires an
intentional update; do not blindly rerun the earlier disabled-entry installer.

**Unverified and unfinished:** actual spawn success, visibility, native AI and
attacks, grabs, source statuses, full audio, map events, automatic phases,
helpers/parts, cutscenes and arena mechanics. Original full encounters are not
declared working. Malenia's phantoms are not presented as her Goddess phase;
Midra's absent c0000 receiver 70690 is still unresolved. Owner observations are
the next runtime evidence; do not launch or test without new authorization.

## Previous extraction handoff (2026-10-19; historical snapshot)

No Nightreign launch/control, gameplay, visual tests, test suites, C++/C# compilation, DLL build or regulation build was performed. Only static source/asset inspection, conversion, audio decoding and isolated file installation were used. No audio was played by the decoder.

## Installed and staged work

- Installed 1363 isolated resource/config files. Exact paths/hashes: `extracted/eldenring/integration/installed_partial.json`.
- Original models, skeletons, textures, mesh geometry, weapons contained in character binders, full available animation divisions, HKS and Havok graphs were reused. Resource families occupy free c8700–c8980 slots; existing native/import models were not replaced.
- Havok conversion retains SDKV/DATA/INDX and adds NR's CMSG type member/hash in existing padding. TAE bank/owner identifiers are relocated while preserving original event bytes, groups and timings. Engine acceptance and semantic compatibility remain untested.
- Original compiled Lua battle/logic bundles are cloned to unused goal IDs, including cross-goal references. Instruction bytes, function order and attack-selection code are preserved; numeric player entity 10000 is not changed.
- Original NPC/think rows, source area-scaled HP and attack behavior families are isolated into new IDs. Source behavior row offsets, including aliases whose descriptive judge differs, are preserved. This avoids Gaius overwriting the existing Sekiro behavior family.
- 4328 native-format row bodies/specifications are exported to `extracted/sekiro/roster_specs/cEldenRing.json` for the established combined regulation builder. **The active regulation has not been changed.**
- 76 original throw rows are converted/staged and await combined regulation installation. Original player receiver dependencies are shared c0000 resources: 19 required TAE IDs, with 1 absent from NR (Midra c5051 receiver 70690). Original clip/compendium data is staged for reconciliation; no shared player file is replaced. See `integration/player_receivers.json`.
- 17 dedicated original character effect banks are installed under relocated model names. No generic replacement spells or particles were authored.
- 536 original materials and 9211 missing shared effect/texture entries are staged as append-only merges. Existing entries are retained. These shared banks are **not installed**; 6965 differing shared entries are recorded for reconciliation.
- Separate original base/DLC material banks resolve the inspected FLVER references: 0 missing material filenames remain. This is a static filename inventory, not visual/runtime validation; conflicting shared materials and shaders still require reconciliation.
- Audio manifest currently contains 897 independent original Wwise events across 31 models. Source cues use original TAE start times and the existing audio player. Conditional Wwise alternatives are omitted rather than randomized across incompatible states. See limitations below.
- Original map placements, EMEVD instructions/parameters, phase/cutscene resources and parameter dependencies remain preserved in ignored `extracted/eldenring/source/`.

## All 21 requested encounters

Every row is **PARTIAL_BLOCKED / NOT SPAWNABLE / UNTESTED**. The model is the allocated starting actor; phase and helper models are also staged where present in the source dependency inventory.

| Encounter | Starting model | Principal remaining encounter work |
|---|---|---|
| Malenia, Blade of Miquella / Goddess of Rot | c8730 | Transformation event, clone actors and source lifesteal/status differences |
| Beast Clergyman / Maliketh, the Black Blade | c8720 | Beast Clergyman transition and Destined Death parameter differences |
| Starscourge Radahn | c8830 | Meteor/arena events and original encounter actors/flags |
| Morgott, the Omen King | c8740 | Phase events and shared holy/projectile/status differences |
| Godfrey, First Elden Lord / Hoarah Loux | c8820 | Serosh/Hoarah Loux actor transition, cutscene and event bindings |
| Radagon of the Golden Order / Elden Beast | c8750 | Radagon-to-Elden-Beast event, cutscene and arena/actor transition |
| Rennala, Queen of the Full Moon | c8700 | Scholar protection puzzle, phase change, summons and arena transition |
| God-Devouring Serpent / Rykard, Lord of Blasphemy | c8810 | Serpent transition and Serpent-Hunter/player encounter dependencies |
| Fire Giant | c8840 | Limb/part events, phase transition and arena dependencies |
| Dragonlord Placidusax | c8800 | Teleport/arena event dependencies and shared lightning/laser effects |
| Lichdragon Fortissax | c8791 | Encounter events and shared lightning/death/status dependencies |
| Promised Consort Radahn | c8940 | Second-phase event/cutscene/actor bindings and holy effects |
| Messmer the Impaler / Base Serpent Messmer | c8900 | Base Serpent transformation, component actors and attachment events |
| Rellana, Twin Moon Knight | c8960 | Original phase events and shared magic/infusion dependencies |
| Bayle the Dread | c8890 | Second-phase/part events and shared fire/lightning dependencies |
| Midra, Lord of Frenzied Flame | c8880 | Original transformation/encounter events and frenzy dependencies |
| Metyr, Mother of Fingers | c8930 | Arena/event dependencies and original shared special effects |
| Romina, Saint of the Bud | c8870 | Original encounter events and shared rot/butterfly dependencies |
| Putrescent Knight | c8860 | Original encounter/helper events and shared attack dependencies |
| Scadutree Avatar | c8950 | Original three-stage resurrection and encounter flag execution |
| Commander Gaius | c8850 | Original encounter events and shared combat/effect differences; Sekiro behavior collision isolated |

## Concrete blockers and limitations

1. **Original event execution is missing.** The debug spawner gives actors event entity ID 0 and does not execute original map EMEVD. No resolved runtime bridge exists for these original entity/group IDs, flags, regions, NPC parts, cutscenes and actor lifetimes. Malenia event 15002811, for example, includes transformation effects, parts, camera, relocation and animation operations. Preserving its instructions is not executing them. A generic HP/death successor would skip this source logic and was not substituted.
2. **Original shared combat rows differ.** Native NR retains many ER IDs but changes some attack, bullet and status fields. Existing rows have not been overwritten. Non-neutral ER additive defense/damping fields, removed ER-only fields, lifesteal/Destined Death differences and unresolved dynamic references remain in per-encounter parameter reports. NPC/think/behavior isolation resolves their ID conflicts; it does not resolve all shared status/bullet semantics.
3. **Shared visual dependencies remain incomplete.** Original material paths are relocated in complete FLVER string fields without rebuilding geometry. Staged shared merges preserve existing entries, leaving conflicts explicit. Shared FXR/texture IDs and shader compatibility still need reconciliation. One absent source MSB NPC reference (Elden Beast row 22000178) remains unresolved rather than using a fake actor.
4. **Audio is partial.** Only independently resolved source event audio is attached. Stateful/dynamic-offset TAE cues, Wwise game-sync branches, unresolved media, stopping/loop/state behavior, encounter music and phase-linked dialogue need proper source routing. The existing player does not reproduce the complete Wwise sound engine.
5. **Runtime compatibility remains untested.** Original HKS/aicommon function bindings, Havok graph acceptance, TAE bank compatibility, effect loading and combat behavior are not declared working. No controller was substituted to hide missing native functions.
6. **The combined regulation is not installed.** The exported specification is picked up by the existing builder without changing it. The no-build instruction prevents running that builder in this task; it also invokes checks. Do not replace the combined regulation with ER/vanilla data or a standalone append that bypasses other rosters and POOPREIGN fingerprints.

## Parallel-development boundaries

The catalog was clean before the guarded append. `data/enemies.json` now has only the 21 new definition references appended; prior entries are preserved. The installer refuses unrelated catalog edits or replacement of unowned resources and checks that Nightreign is not running before writing `mod/`.

Dirty shared files (`src/lab/lab.cpp`, `src/app.cpp`, CMake, NrTool dispatch/parameter code and the combined regulation builder) belong to concurrent work and were left untouched. A faithful runtime event bridge requires shared integration; it is deferred under the owner's no-conflict rule. Shared material/effect installation is also deferred. Valheim, Minecraft, paused Hollow Knight, Sekiro and RoR2 implementations were not modified.

## Files created or changed

- Changed: `data/enemies.json` (21 disabled definition references).
- Created: `bosses/EldenRing/<encounter>/boss.json` for every row above.
- Created/extended: `tools/eldenring/{archive,source_data,extract_roster,inspect_assets,stage_audio,param_codec,prepare_params,havok,convert_assets,lua50,package_native,player_receivers,shared_assets,audio,export_regulation,install_partial,write_report}.py` and `tools/eldenring/README.md`.
- Updated: `docs/IMPORTED_BOSSES.md` (clarify disabled ER entries); `docs/IMPORTED_ENEMIES.md` (title encoding).
- Created: `content/eldenring/encounters.json`, `content/eldenring/entry_actors.json`, and this report.
- Local ignored outputs: `extracted/eldenring/`, `extracted/sekiro/roster_specs/cEldenRing.json`, and isolated `mod/chr`, `mod/action/script`, `mod/script`, `mod/sfx`, `mod/audio` additions listed in the install manifest. Original source assets are not committed or redistributed.

## Resume

Read this report, `tools/eldenring/README.md`, `integration/native_package.json`, `params.json`, `shared_assets.json` and the original per-fight event records. Prioritize the real EMEVD/entity/region/flag/part/cutscene bridge and shared combat/effect relocation. Keep entries disabled until actual encounter dependencies are integrated. Do not count registration, conversion or asset presence as completed mechanics. The owner handles gameplay testing.

## 2026-12-13 (Codex): owner audio balance/variation repair staged, NOT INSTALLED

`audio.py` now expands source random groups (including nested groups), preserves continuous sequences/layers/delays,
reverses wwiser's automatic normalization in cue gain, and applies source RTPC defaults on regeneration. The old
decoder canceled source attenuation: Godfrey's 189-slot movement event had one sample at volume 1; it now has four
distinct samples at source gain 0.1 (-20 dB). An independent no-auto decode agrees within 0.008 dB. Relative object
gains remain decoded once; existing imported master 0.8 / ER source gain 0.3 are unchanged. A measured, frequency-gated
movement attenuation rule is capped at 9 dB; no movement outlier remains eligible after restoring source levels.
Putrescent attack 502006009 is still a measured frequent attack outlier, not assumed to be a movement sound.

Second root cause: event names must format IDs to **nine digits**. Rellana's missing `Play_s000653070` etc. were
requested without their leading zeroes. Nine original SFX events are now attached at their source TAE times.
Fire Giant and Putrescent flight/hit sounds instead live in `Bullet.seId_Bullet1/2`, `seId_Hit/Flick` (source schema
explicitly says nine digits, SFX type `s`). Twelve Fire Giant and two Putrescent named events are decoded/staged;
six Fire Giant IDs and Putrescent 381000101 remain unresolved. The 52 directly referenced Bullet FXRs inspected
contain no direct sound actions. `src/lab/audio.cpp::Tick`, `PlayEvent`, and `Play` still need native bullet
lifetime/position/hit dispatch; boss-position cast substitutes would be incorrect. Wwise game-sync branches,
weighted/no-repeat selection, continuous random-loop ordering and ordered step sequences remain runtime work.

Only the **14 flagged rigs** were rebuilt: **1,513 referenced WAVs / 1,527 planned files**, covering both Consort
phases and all Avatar bodies through their shared models. Full per-model before/after file counts, maximum cue
references, expected random selections, RMS/peak/outliers, hashes and exact install command:
`extracted/eldenring/audio/owner_20261213/summary.md` and `summary.json`; individual model JSONs retain all measures.
Raw maximum references stay unchanged because every cue lists every variant; expected selections/file decrease
(Godfrey 189 -> 47.25). No decoder failures. Eight offline audio regressions pass. ER-filtered asset validation
passes (18 base / 14 DLC); full `tools/validate_roster.py --assets` is blocked by unrelated `ds3.judicator` AI weights.
The audio installer dry run passes, including 14 legacy cutoff annotations verified against the original receipt
hash and exact source TAE. No game/reference lab launched; no `mod/`, `bin/`, regulation or boss definitions written.

Claude, game closed, install only this staged audio:
`tools/.venv/Scripts/python.exe tools/eldenring/repair_audio.py --install --models c8720 c8810 c8820 c8821 c8750 c8830 c8840 c8850 c8880 c8940 c8860 c8960 c8870 c8950`
