# DS1 optimization and roster completion

## 2026-12-13 night (Codex ds-leftovers): Assassin anchor and Balder cape staged

No install or game/reference-lab launch. Details and coordinator commands are in
`docs/OWNER_NOTES_DS_STATUS.md`, section `2026-12-13 night (Codex ds-leftovers)`;
package/evidence: `extracted/ds_leftovers_20261213/`.

Assassin is c2520. Backstab2500 has2.12m extracted motion and about169degrees of
yaw; inherited receiver11252000 names missing dummy0. Staged stationary2500/2501
reference tracks plus root dummy990/ThrowParam amendment keep the attachment at
the model root. Skeletal spline bytes and unrelated entries are preserved.
The amendment is required because editing params.json alone does not change the
combined builder's frozen DS1 base. Riposte is untouched; gameplay remains pending.

Balder c2560's unported secondary cloth chains now have442 weighted influences
bound to animated spine/shoulder attachments. Geometry/materials/death dummies
are preserved. This fallback reduces cape flex and does not port hkp cloth physics.
Offline serialized-asset checks pass; no in-game appearance is claimed.

Owner scope, 2026-10-30: optimize DS1 first, finish the requested roster, then work through the other imported games one at a time for smooth, faithful encounters with minimal glitches. This explicitly reopens the older frozen DS1 mission. Previously paused rosters remain untouched until their turn.

## Acceptance criteria

- Preserve existing imports and the complete combined regulation/native encounter package.
- Source-derived appearance, movement, attacks, targeting, damage, sounds, effects and music; document adaptations and unsupported mechanics.
- Stable spawning, incoming/outgoing damage, death, reset and despawn; no promotion from asset conversion alone.
- Agents implement and run applicable offline checks; Codex independently reviews and performs the final local verification, including targeted offline gameplay.
- Follow AGENTS.md: game closed before builds/installation, source assets only in ignored extraction folders, offline launcher and BossLab save only. Agent gameplay muted; restore audio before closing. Stop automation if owner takes over.

## Requested additions

| Character | Source | State |
|---|---|---|
| Chaos Witch Quelaag | c5280 | **PARTIAL, installed c9525** (2026-11-16): full source kit, agent-tested |
| Dark Sun Gwyndolin | c5320 | Audit pending |
| Pinwheel | c3320 | **PARTIAL, installed c9524** (2026-11-16): fireballs + flame, agent-tested |
| Gravelord Nito | c5220 | Audit pending |
| Seath the Scaleless | c5290 | Audit pending |
| Four Kings | c5390 | Audit pending |
| Sanctuary Guardian | c3471 | **PARTIAL, installed c9526** (2026-11-16): melee + poison breath + tail lightning, agent-tested |
| Black Dragon Kalameet | c4510 | **PARTIAL, installed c9523** (2026-11-16): ground fight + breaths/fire line, agent-tested |
| Havel the Rock | Source NPC/player assembly to identify | Audit pending |
| Armored Tusk | c3460 / c3461 | Audit variants |
| Giant Skeleton | c2910 | Audit variants |
| Bonewheel Skeleton | c2930 | Audit pending |
| Mushroom Parent | c2270 | Audit pending |
| Mushroom Child | c2280 | Audit pending |
| Hydra | c3530 + head components | Audit pending |
| Humanity Phantom | c4170 / c4171 / c4172 | Audit sizes |
| Serpent Soldier | c2690 | Audit variants |
| Serpent Mage | c2700 | Audit variants |

## Current findings

- 24 existing DS1 definition folders; requested additions mostly remain discovery records.
- `data/ds1_mission.json` retained a superseded freeze and Sekiro prototype task; update it to this owner's current scope.
- Legacy `build_boss.py` installs by default and rebuilds regulation from vanilla. It requires staging and combined-regulation preservation before use in this expanded project.
- Worktree clean at start; Nightreign was stopped.

## Work in progress

Claude CLI implementation assignments and evidence are recorded under ignored `logs/ds1_pm/`. Source extraction remains under ignored `extracted/`. No roster completion or gameplay certification yet.


## 2026-11-16 roster import (Claude) - owner: "add all the DS1 bosses/enemies I planned", bosses first, test freely

Route for every new import (Nito's route, now scripted):
1. `content/ds1_expansion/<X>` (or a fresh scaffold) -> `extracted/ds1_expansion/owner_<key>_input` with a private
   destination `c95xx` (c9523+; c87xx collides with ER content), explicit `spawn_difficulty`.
2. `tools/convert/build_boss.py <input> --skip-tool-build --stage-only --catalog <input>/catalog.json`
3. `tools/ds1/install_staged.py <build workspace> <input> <Folder>`: chr binders -> mod/chr, the build's
   params_spec.json -> extracted/sekiro/roster_specs/<dst>.json (without it every full regulation rebuild drops the
   rows: Kalameet first spawned on a stray 39 HP row and never moved), definition -> bosses/DarkSouls1/<Folder>,
   catalog entry, scaling matchup.
4. `bash tools/ror2/reinstall_regulation.sh` (combined regulation + native package, seed 201030 preserved);
   `tools/audio/build_boss_audio.py bosses/DarkSouls1/<Folder>` (original FMOD cues).
5. Agent spawn test (`tools/lab_test.sh ds1.<id>`, lab `attack <clip>` / `placeplayer <m>` to force attacks).

Fixes made on the way: ds1_ragdoll_export encloses mesh / MOPP shapes (Kalameet's head) in an AABB capsule; the
staged generator's post-action times of 0 are rejected by the controller - take them from the source script.

### Black Dragon Kalameet - c9523 PARTIAL
Source c4510, NPC451001 (damaged-wing ground fight), HP 2000 base -> 3703 scaled to the c4510 Ancient Dragon matchup.
43/43 clips requestable, original FMOD cues (275 events / 14 samples). AI: source Activate bands for the ground fight
(>=12 / 6 / 4 / 2 / 0 m) incl. breaths 3000/3001/3003/3010, 3012, 3020->3023, fire line 3022 (its 60 s timer is
approximated by weight 10). Projectiles: 11 source bullets (14 TAE events in 7 clips) with source physics/damage and
native visuals (Dragonfire 10700000 streams, Fire Pot blast 10030001 bursts, 10301000 emitters).
Agent test: walks, melee + breath hits land (200-741 damage), breath / fire-line visuals appear.
Missing: flight/landing + aerial 7000-series bullets (45140/45160/45200: clips not in the source anibnd), Calamity
(Act03 3002, status), tail cut, telekinetic grab, original FXR1 visuals, music.

### Pinwheel - c9524 PARTIAL
Source c3320 NPC332000, HP 780 base -> 2792 scaled (c4950 matchup). 81/82 clips requestable (7000 has no slot), 905
original sound cues. AI: source battle332000 weights (>=8 m 3000 60 / 3001 40; >=6.5 30/30/3003 40; >=4 20/20/35/
3006 10/3007 10; <4 3003/3006/3007 + 60% back step), track_until = release time. Fireballs: source physics/damage
(171/192 fire), Flame Sling effects on the emitter donor, aimed (see docs/DS1_NATIVE_PROJECTILES.md 2026-11-16).
Agent test: 3003 flame 140 damage; fireball hit rates in the projectiles doc.
Missing: clones (one-HP copies, 30% clone wave), teleport 600/700/710, original FXR1 visuals, music.

### Chaos Witch Quelaag - c9525 PARTIAL
Scaffolded fresh (`scaffold_ds1.py` writes into bosses/ and the catalog: scaffold into a temporary folder, move it to
extracted/ds1_expansion/owner_<key>_input and drop its catalog entry before building). Source c5280 NPC528000,
HP 1744 base -> 2214 scaled (c7800 matchup). 59/59 clips, 428 sound cues. AI: battle528000 Act00..Act11 weights
(sword combo 3000->3001->3002, spits 3003-3005, spray 3006, leg stabs, eruption 3010, leap 3012, 3013; <1.5 m
eruption 60 / step 40). 11 projectiles / 77 events (all source events Enable 0 + attachment 0: force_enable,
attach_type 1): Magma Shot spits (aimed, yaw-only lob homing) -> Eruption lava pools, Dragonfire spray, Roiling Magma
eruption, Flame Sling leg flames. Agent test: spit (9 m), spray (5 m), eruption (3 m) and combo each hit.
Missing: burn/lava status, original FXR1 visuals, music.

### Sanctuary Guardian - c9526 PARTIAL
Source c3471 NPC347100, HP 1024 base -> 2164 scaled (c4270 matchup). 70/70 clips, 345 sound cues. AI: staged
source melee subset (3000/3001/3005/3011/3015/3016 combos, 3014) + poison breath 3006 + tail lightning 3007/3008,
3020/3021, 3022 added at moderate weights (their source Act weights are condition-gated; ranges widened 2-4 m).
Post-action: source SidewayMove 3.0 s. 20 projectiles / 17 events: Poisonous Mist breath (DS1 poison 5521 dropped),
Lightning Spear bolts (aimed, homing 360 - the source 5-15 deg/s relied on DS1's launch aim), Ancient Dragonbolt
bursts for the 18-way radial ground shockwave chain. Agent test: melee (5 natural hits), breath and 3008 bolts hit;
3007/3022 not yet confirmed (the forced test ended when placeplayer dropped the player off a Sparring Grounds ledge).
Missing: poison status, aerial decisions / flight, tail cut, original FXR1 visuals, music.

### Built after agent testing was revoked (2026-11-16 ~11:00, owner: "build everything just no testing")
All of these are installed (mod/chr, roster_specs, regulation seed 201030 / 858 choices), status
IMPLEMENTED_PENDING_USER_TEST, spawnable; **none tested in game**. Configs:
`extracted/ds1_expansion/owner_<key>_input` (scratch drivers documented below were used to scaffold them).
| Import | Dst | Notes |
|---|---|---|
| The Four Kings (`ds1.four_kings`) | c9527 | one King (NPC539001), sword combos 20/80 + 40/60, dark nova 3008 / homing orbs 3009 / tracking orb 3010 at low weights for the source 30-60 s magic cooldown. Bullets 95275000-95275200 (95270000 is Ornstein's). Stacking Kings / shared pool / grabs not implemented. |
| Dark Sun Gwyndolin | c9528 | battle532000 bands (75/25/12/6 m): Darkmoon arrows, homing soul masses, moonlight bolt; no corridor teleports. |
| Seath the Scaleless | c9529 | crystal breaths leaving clusters, nova, melee; curse dropped; no Primordial Crystal phase / tail cut. |
| Bonewheel Skeleton | c9530 | staged content route. |
| Skeleton Beast | c9531 | staged content route. |
| Mushroom Parent / Child | c9532 / c9533 | staged content route. |
| Armored Tusk | c9534 | charge 3008 at range. Variant c3461 not imported. |
| Giant Skeleton | c9535 | goal 291000 (no 291002 script). |
| Hydra | c9536 | head bites only; water blasts, severing, water arena missing. Stationary. |
| Humanity Phantom | c9537 | touch aura. Small phantom c4172 has 0 meshes - not shipped; c4171 not imported. |
| Man-Serpent Soldier / Mage | c9539 / c9540 | soldier 3000->3001->3002 combo; mage close flame burst 3006 + aimed fire bolt 3007. |
Not done: **Havel** (c0000 multipart humanoid; needs a player-part assembly pipeline).

### Expedition integration (2026-11-16, owner-delegated: "integrate them ... to your own judgement", Guardian duo suggested)
Roles: `data/poopreign/encounter_rework.json` `review.role_overrides` (survive workbook reimport; basis noted).
Night designs (planning, `night_encounters.json`, runtime_enabled false like every other night design; regenerate with
`tools/poopreign/night_encounters.py --scaling-build extracted/sekiro/build/<full regulation build> --keep-workbook`
- the new flag regenerates JSON/report without overwriting the owner's night workbook):
- Night 1 **Sanctuary Guardians** (two Guardians; 4,330 HP, 6.49) - approach: 3 Mushroom Children.
- Night 1 **Witch and Dragon** (Quelaag + Kalameet; 5,918 HP, 7.76) - each alone rated too light; approach: 1 Parent + 2 Children.
- Night 2 **The Four Kings** (two Kings; 13,813 HP, 9.11) - approach: 3 Humanity Phantoms.
- Night 2 **Archives of Anor Londo** (Seath + Gwyndolin; 6,669 HP, 7.58) - approach: 2 Serpent Soldiers + 1 Mage.
Nito keeps his POI role. Daytime (installed, seed 201030, receipt `native_package/daytime-201030-20261116-134914`):
- crypt_spectres theme (`tools/poopreign/poi_group_specs.py`): + Bonewheel, Giant Skeleton, Humanity Phantom,
  Skeleton Beast guards; Pinwheel a further leader option (not rolled on seed 201030; unique-theme rule).
- New theme **darkroot_basin**: mushrooms guarding Hydra (Major ruins / Small encampment / Open field). Seed 201030:
  m34_00_00_00, Hydra in the boss slot 34005800.
- New theme **sens_fortress**: Serpent Soldiers / Mages + Armored Tusk (guard and leader) (Fort / Major ruins / Large
  encampment). Seed 201030: m32_10_00_00.
- Skeleton Beast also a field boss (normal band). Placement rules `poi_placement_rules.json`; per-theme weight
  `world_spawns.json` `theme_weight_overrides` (4 for the two new themes; new code path in world_spawns.py).
- The smaller DS1 imports had `open_arena: true` (copied from the Taurus template) which barred them from every
  non-field site; cleared for all but the large night bosses.
Preflight (`validate_native_package.py`) passes; all DS1 NPC rows present in the installed regulation.

## 2026-12-08 owner test (Codex)

Visual side job only; **no installation or game/reference-lab launch**. Five repaired
character binders are staged under `extracted/ds1_visuals_20261208/package/chr/`.
`receipt.json` records installed base/staged hashes; `audit_summary.json` covers all
seven reported enemies. This is a partial repair, not source-visual parity.

| Owner report | Offline root cause and result |
|---|---|
| Quelaag c9525 broken model | Global skin indices above 255 were serialized as UByte4 and wrapped. Reused/verified the existing DS1-only lossless adapter: UShort4 preserves all four influences, 33,718 index slots repaired, 22,728 weighted slots above 255 retained. Four opaque-converted Edge materials also repaired as native alpha cutouts. |
| Gwyndolin c9528 broken model | Same index truncation: 12,461 slots repaired, 11,956 weighted slots above 255 retained. Five Edge materials repaired as cutouts. |
| Bell Gargoyles c5350 glitchy textures | Four source Edge materials have `g_BlendMode=1`; conversion ignored it and made them opaque, including wings. Original wing DDS has 114,882 fully transparent pixels of 262,144. Staged native `C[AMSN]_e` cutouts; original textures/UVs intact. |
| Balder Knight c2560 cape glitchy | Three Edge materials were made opaque, including cape material 3. Staged cutouts. Separate source `_c.hkx` contains 57 rigid bodies / 119 constraints and is omitted by the importer; cloth simulation remains unported. |
| Nito c9522 naked | All 21 source meshes and their diffuse/normal DDS bytes are present, including seven alpha ribbon materials (654 vertices). The original dark FXR1 shroud is absent; spawn animation 0 references type100 effects 15225/15223 and type109 effects 15220/15221. No missing ordinary FLVER mesh or shader was found. Source secondary cape physics is also omitted (128 bodies / 129 constraints). No Nito binder staged as a claimed shroud repair. Magic/effects remain separate work. |
| Humanity Phantom c9537 invisible | **Original c4170 FLVER itself has zero meshes and zero vertices**; its embedded TPF is empty. Animation 0 starts effects 14260 on dummy130 and 14261 on dummy135 through TAE109, which the importer drops. Requires the original effect body, not another material remap or fabricated model. No repaired binder claimed. |
| Gwyn c5370 wrong sword fire | Sword diffuse/normal DDS match the source. Source persistent flame is TAE100 effect **15371**, dummy11/slot2; effect15373 starts on dummy6/slot4. Attack flames use TAE96 effect15375. Current visual configs substitute native 412000/4500, explaining the different look. Original fire is not ported by this job. Four hair/cloth Edge materials are repaired in the staged binder; this does **not** repair the fire. |

Important audit correction: the older source-effect inventories skipped **TAE100**,
which hid Gwyn's persistent sword flame and Quelaag's model-fire references
15280 (dummy13) / 16001 (dummy50). Both DS1 audit helpers now include it. The new
visual audit extracts those original definitions (FXR version 1) and their hashes
under `extracted/ds1_visuals_20261208/source_ffx/`. Quelaag also starts 15286/15287
through TAE109. Source effects, nested resources and an FXR1 runtime/conversion
remain open; changing an FFX header or transplanting source shaders is not a port.
No substitute fire was added. Secondary `_c.hkx` data is hkp rigid-body physics,
not an hcl cloth container; the existing Sekiro hcl converter cannot directly port it.

Pipeline: extended `tools/convert/ds1_model_repair.py` / `tools/ds1/ModelRepair`
with source-MTD blend-mode audit and native cutouts; the existing DS1 staged build
hook retains these fixes. Bell Gargoyles/Balder/Gwyn opt into that hook through
the visual-only import flag `lossless_skin_indices`; Quelaag/Gwyndolin already did.
Native cutouts preserve holes but do not reproduce DS1's soft alpha blending.

Verified offline: tool build (0 warnings/errors); seven-model dependency audit
(182 diffuse/normal bindings equal original DDS bytes, native material/shader
templates present); all five model packages pass preservation checks for non-FLVER
binder payloads, nodes, death-mist dummies, GX, topology, bounds, positions, normals,
tangents, UVs, weights and texture bindings. 421,596 index slots round-trip; all
five binders are byte-identical after a second repair. Live-output guard rejects
`mod/`. Coordinator installer dry run verifies all base/staged hashes. No live
appearance, cloth motion or shader blending was verified. No DLL/regulation work.

Coordinator commands, from repository root (install only after Nightreign closes):

```powershell
# Read-only package/base verification:
& .\tools\.venv\Scripts\python.exe .\tools\ds1\install_visual_repairs.py
# Coordinator installation, with running-game guard, backups and hash checks:
& .\tools\.venv\Scripts\python.exe .\tools\ds1\install_visual_repairs.py --install
```

If another character install changes a base, restage first with
`tools/ds1/stage_visual_repairs.py`. Installation copies only the five chrbnd
binders; textures/material archive, animation binders, regulation and DLL remain
untouched. Existing death mist is preserved, so this package does not require a
death-mist regeneration. Owner retest remains required.
