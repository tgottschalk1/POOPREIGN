# Handoff: DARK SOULS II + III import (read first when resuming)

> **2026-11-02 (Claude Opus) — DS2 is installed and has its first runtime evidence.** 20/20 models, 25/25 variants,
> 1478-row regulation installed; native DLL + 4/4 CTest; 56 DS2 translation assertions pass; frozen base unchanged
> (`61963a1059fcd33f…`). Four independent-review findings fixed and installed: bullet **source** radius (Giant Lord
> `130970621` 0.3→1.5, Najka `150301220` 0.3→0.2), a freeze/rebase guard that now rejects a combined regulation,
> EzState report limitations derived from real data (18 bosses have real source bands), and a portable
> `profiles/bosslab.me3`. One offline batch: Najka / Giant Lord / Pursuer / Last Giant spawn with health bars and
> source-ranged attack selection. Damage numbers are **not** verified (the 220 HP test character saturates every hit
> at `219 (220→1)`), and no hitbox was measured in game. Full detail and the explicit "not proved" list:
> `docs/DS2_FIDELITY_AUDIT_20261030.md` addendum, environment gotchas in `docs/DS2_CLEAN_CHECKOUT_RECOVERY.md`.
>
> **2026-11-02, later pass (Claude Opus) — read this before trusting the line above.** That batch never reached a
> test arena: **`warp large` was a silent no-op** (the trigger SpEffect was installed, `mod/event/common.emevd.dcx`
> was not), so everything ran in the Roundtable Hold. Both repairs are installed and verified in game: the event file
> (`tools/lab/install_lab_warps.py --install`) and a Lab check that now logs `WARP DID NOT HAPPEN …` instead of a
> bare "trigger applied". The earlier claims **"5/5 at 15.5 m (~3.92 s flight)"** and **"they do not lead a moving
> player"** are both withdrawn: ~3.92 s is attack-start-to-damage, not flight (release is at 2.700 s), and the same
> log shows **140 further starts at 16.4–18.0 m with the player provably motionless → 0 hits**. Re-tested in the real
> m16 open field: **0 hits / 18 projectile casts** (9 of them with the caster frozen and facing a motionless player),
> while **melee hit 4/7** in the same session. DS2 projectile aim is therefore a **real, reproduced defect** — not
> arena geometry, not target motion, not missing lead. Mechanism is **not** identified and no bullet param was
> changed (source says don't: all 155 shot rows have `*EstimateFuture = 0`, and the port already over-homes ~96× on
> the Pursuer's bolt). Next discriminating step and full evidence: section E of the audit addendum.
>
> Harness note: `powershell -File` is blocked by this machine's execution policy (use `pwsh` +
> `-ExecutionPolicy Bypass`; `tools/game_guard.sh` / `tools/game_window.sh` already do), and `um` /
> universal-modder is **not installed**, so `tools/lab_test.sh` launches the game but drives nothing here — use
> `logs/lab_cmd.txt` commands instead.

Owner's mission (2026-10-26): import the listed DS2 / DS3 bosses and enemies faithfully (model, animations, AI, effects,
sounds, music, encounters), DS3 bosses first, work continuously. Status: [IMPORT_PROGRESS.md](IMPORT_PROGRESS.md);
blockers: [IMPORT_BLOCKERS.md](IMPORT_BLOCKERS.md); evidence: [IMPORT_TEST_RESULTS.md](IMPORT_TEST_RESULTS.md).
Rules in AGENTS.md apply (offline only, never install while nightreign.exe runs). **Audio rule (owner, 2026-10-26): "if you are testing the game, mute. If I am testing the game, unmute."** Agent
sessions: `powershell -NoProfile -File tools/game_window.ps1 mute` after launch and `... unmute` before closing
(Windows can remember a per-app mute); the owner's sessions are never muted.

## Per-boss procedure (DS3)

1. Identity: `extracted/ds3/identify/summary.txt` (placements, NpcParam / think / goal per variant) and Smithbox row
   names `extracted/ds3/identify/npc_names.json`. Music: `extracted/ds3/identify/sound_regions.json` (type 6 = BGM;
   the event script enables the region entity: `extracted/ds3/*.evs.py`, decompile others with soulstruct
   `EMEVD.from_path(...).to_evs()`).
2. Read the goal: `tools/.venv/Scripts/python.exe tools/ds3/ds3_ai.py <chr> <goal> --think <think> --hp lo,hi --effects ...`
   (prints bands / acts per context). Phase triggers: HP checks + SpEffect in the goal's Activate, transform clip's TAE
   'Add SpEffect', or EMEVD HealthRatio events.
3. Add the model to `data/ds3_roster.json` (dst c6300-c6399, variants, phases with goal / group / effects / transition,
   music list with below_hp, `source` evidence).
4. `tools/.venv/Scripts/python.exe tools/ds3/build_ds3_enemy.py <key>` (staged; read build_report.json: vfx skipped,
   tae counts, dropped_unrequestable), then with the game closed `--install`.
5. Regulation (only if the spec changed): `tools/poopreign/native_encounters.py --uninstall`,
   `tools/convert/build_sekiro_regulation.py --install`, `tools/poopreign/native_encounters.py --seed 201030 --install`.
6. Music: `tools/poopreign/build_music.py --install`.
7. Checks: `tools/validate_roster.py --assets`, `build/RelWithDebInfo/BossControllerTests.exe --registry bosses`.
8. Agent test (muted): `WAIT=10 SHOTS=3 bash tools/lab_test.sh ds3.<id>`; idle check: lab_cmd `ai` then `playanim 20`.
   Kill the test game before the next install.

## Hard-won facts (this mission)

- Nightreign ignores the 16-bit (UShort4) bone index stream: every rig is reordered so skinned bones are < 256
  (`ds3_extract.bone_budget`). Nightreign collapses bones a clip does not animate: every clip gets constant
  reference-pose tracks (`tools/convert/spline_track_fill.py`). Both were visible as huge spikes on Gundyr.
- DS3 numbered goals are often switches; named goals live in aicommon (`Gunda_battle.lua`); `ds3_ai.select_branch`
  evaluates the switch per variant / phase.
- DS3 HP / damage = NpcParam x the 70xx area-scaling SpEffect on the row (Champion Gundyr x3.416 HP, x2.236 damage).
- Native Nightreign also has c5110 etc.: behavior variations and attack ids are private per variant.
- Effect ids 880000000 + 20000 x ordinal (RoR2 uses 870000000+); textures 66062-80009 via `data/ds3_fx_textures.json`.
- FMOD 4.44 banks: `tools/audio/fev44.py`; music FSBs name streams by stem, character FSBs by full path.

- **Model rig (2026-10-26)**: never keep FLVER-local transforms when re-parenting to the skeleton: ModelRig now keeps
  each node's FLVER world bind (root-level helper nodes that disagree with the skeleton use the skeleton reference
  pose). Every DS3 build runs `flver-skin-check` on the converted and the source model and fails if any mesh poses
  worse than the original. The player character in Boss Lab screenshots is NOT the boss (a wrong reading cost a cycle).

- **Reach**: the controller's min / max per attack come from `tools/ds3/attack_reach.py` (hitboxes on the converted
  model, cached by model + script hash in `extracted/ds3/src/<chr>/reach_<npc>.json`), not from the goal's approach
  constants (DS3 GetDist is surface to surface; Vordt ran on top of the player, Yhorm swung from 10 m).
- **AI context** includes the NpcParam's resident SpEffects (Crystal Sage's split needs 10558); a variant can drop
  start-state effects with `exclude_effects` (Mimic 5405 = closed chest).
- **Lua parsing**: closures that capture upvalues have MOVE lines before their SETTABLE (Man-Grub); files can register
  several goals (Massive Giant Slave: switch + Default + Cathedral, methods under `GOAL:Activate`, acts under
  `prefix:ActNN`); region dispatchers hand the real table to a helper (`Thindarosu_NormalBattle`).
- **Map-script visuals**: always-on effects may come from EMEVD `AddSpecialEffect` at fight start, not the NpcParam
  (Pontiff's swords 10640 / 10641, Old Demon King's flames): roster `resident_speffects`. Scan:
  `AddSpecialEffect(<entity>, id)` in `extracted/ds3/*.evs.py` -> SpEffectParam vfxId -> SpEffectVfxParam midstSfxId.
- **Effect models**: static `sNNNNN.flver` effect models are rebuilt on the native `s80201.flver` (S[A].matxml) by
  `NrTool fx-model`, ids 52100-53999 (`data/ds3_fx_models.json`), listed as `sNNNNN.sib` in the effect's reslist.
- **Roster keys for special mechanics**: `styles` (weapon styles), `attack_effects` / `attack_followups` (teleports,
  summons, reappear clips), `resident_speffects`, `loco` (reviewed locomotion for stationary / flying / carried actors),
  `exclude_effects`, `hp_scale` (Yhorm, one-hit illusions).


## Exact next action (2026-11-01 late - DS2 migration deployed, runtime test BLOCKED on Steam)

**All 20 DS2 roster models built and installed; all 25 DS2 registry variants have assets (0 missing).**
Regulation rebuilt from the verified frozen base: **20 roster specs, 1478 rows**, installed.

Fingerprints: DLL `4684e2b2e656...` (10,690,560 B) | frozen base `61963a1059fcd33f...` (25/25 NpcParam,
11/11 amend targets) | installed regulation `6fba2ad0d892cb5f...`

Checks: **CTest 4/4**, `test_ds2_translation.py` **48/48**, `validate_roster.py --assets` reports **0 DS2 entries
missing assets**. Per-model gates: `tools/ds2/ds2_build_coverage.py` -> `logs/ds2_build_coverage.json`; no model
fails a hard gate (skin / bone budget). Declared source gaps, not defects: c6404 + c6406 each 1 missing hit-anchor
dummy, c6407 2 damage-less bullets - dropped and reported rather than emitting phantom root hitboxes.

**THE ONE REMAINING BLOCKER IS NOT CODE: Steam is not running.** me3 refused with
`error=Steam is required to run this game`, so the batch produced NO runtime evidence and none is claimed.
To finish: start Steam (signed in), confirm `nightreign.exe` is closed, then

    WAIT=12 SHOTS=2 bash tools/lab_test.sh ds2.najka ds2.ludzallen ds2.pursuer ds2.lastgiant

muted (`powershell -NoProfile -File tools/game_window.ps1 mute` after launch). Those four cover the two headline
fixes (Najka / Lud & Zallen timed-child magic, Pursuer aim) plus a large phase model. Note `lab_test.sh` kills any
running nightreign.exe at start - verify the owner is not playing first. The owner save was verified byte-identical
before and after this attempt (`75A2BD0D...`); BossLab.sl2 is seeded by me3 and NR0000.sl2 is never written.

Other rosters have **no installed assets on this machine** (DS3 75, ER 30, DS1 24, RoR2 21, Valheim 19, Sekiro 18,
Minecraft 14 entries). Each needs its own source game rebuilt; that is expected, not a regression.

## Previous next action (2026-11-01 evening - recovery complete, deployment partial)

Recovery detail: **[docs/DS2_CLEAN_CHECKOUT_RECOVERY.md](docs/DS2_CLEAN_CHECKOUT_RECOVERY.md)**.
DS2 repair detail: **[docs/DS2_FIDELITY_AUDIT_20261030.md](docs/DS2_FIDELITY_AUDIT_20261030.md)**.

**The workspace is rebuilt and the DS2 fixes are installed for the models built so far.**

- C++ toolchain installed (VS 2026 Community, MSVC 14.51.36231, SDK 10.0.26100.0, ml64, CMake 4.3.1, vcpkg).
  `bin/NightreignBossLab.dll` **builds** with the supported `tools/build.bat`, unmodified. **CTest 4/4 pass.**
- **The frozen base is reconstructed and validated**: sha256 `61963a1059fcd33f...`, 25/25 pre-roster NpcParam rows,
  11/11 amendment targets. `base.json` records both lists. The three bootstrap defects that blocked it are fixed in
  code (dead donor path, no params-only mode, missing source-param-export commands - now
  `tools/convert/sekiro_ogre_source_params.py`, confirmed against the owner's Sekiro: 28 behaviour / 20 attack rows,
  matching the documented shape).
- The freeze guard now validates **every `amend_existing` target**, not just NpcParam ids.
- 10 DS2 models installed, combined regulation rebuilt from the frozen base and installed (857 roster rows).
- me3 0.13.0 installed; `profiles/bosslab.me3` re-pointed from the dead `C:\GameMashups` path to this checkout.

**Resume here:**
1. Finish the remaining DS2 models - `bash logs/ds2_remaining.sh` then `bash logs/install_staged_ds2.sh`
   (extend its list), then `build_sekiro_regulation.py --install` again.
2. **Then the first in-game batch** (prerequisites are now all present): `WAIT=12 SHOTS=2 bash tools/lab_test.sh
   ds2.najka ds2.ludzallen ds2.darklurker ds2.lookingglassknight` - muted, against a **moving** player.
3. Other rosters have **no installed assets on this machine** (DS3 75 entries, ER 30, DS1 24, RoR2 21, Valheim 19,
   Sekiro 18, Minecraft 14). Each needs its own source game rebuilt. `validate_roster.py --assets` reports them;
   that is expected, not a regression.
4. The Chained Ogre's grab / remaining-melee rows are not in the reconstructed base (needs a Sekiro c5020 asset
   extraction). Nothing in the DS2 path depends on them.

## Previous next action (2026-11-01 morning - clean-checkout recovery)

The owner confirmed there is **no surviving `mod/` workspace and no frozen regulation base** anywhere on this PC.
Recovery analysis, ordered steps and the remaining blockers: **[docs/DS2_CLEAN_CHECKOUT_RECOVERY.md](docs/DS2_CLEAN_CHECKOUT_RECOVERY.md)**.

Done this session:
- **The frozen base is recoverable, not lost.** `NrTool param-build` builds from the owner's installed Nightreign
  regulation, and `build_params.py` regenerates the DS1 half from the installed DS1. **Ran it: `mod/regulation.bin`
  is rebuilt with 24 of the 25 expected base rows.**
- **Three bootstrap bugs fixed.** `build_sekiro_regulation.py` died on a clean checkout with a bare
  `FileNotFoundError`; it now explains the first-build workflow, tolerates a first install, and **refuses to freeze a
  base that is missing expected pre-roster rows** (a data-driven guard over 24 DS1 + the Chained Ogre, recorded in
  `base.json`, with `--freeze-allow-missing` to record a deliberate partial). `NrTool param-dump` gained an optional
  regulation argument so a candidate base can be inspected. **NrTool is now published self-contained** - the portable
  .NET SDK's framework lacks `Microsoft.CSharp.dll` and every `dynamic` call site through HKLib was throwing.
- **The DS2 model pipeline runs end to end again** - models staged, reports inspected: bone-budget gate passes,
  skin check 0.29 mm, difficulty tier 7755 written with co-op x2/x3, poise and `hp_scale` applied, curse converted to
  native SpEffects, the Pursuer grab wired, 0 inert bullets.
- **All four CTest checks build and pass** on a user-local GCC 16.2 (no MSVC, no CMake, no vcpkg): registry load
  reports **601 definitions, 228 spawnable, 16 multi-phase, 14 companions**. The DS2 controller change in
  `src/lab/boss_ai.cpp` is therefore **no longer uncompiled**.

Blocked, needing the owner:
1. **The Chained Ogre half of the base.** `build_ogre_backstab.py` points at a dead timestamped work directory, and
   the four `source-param-export` command lines for `extracted/sekiro/c5020/combat/*.json` were never committed.
   Until `ThrowParam 11502000` exists, the first roster build dies on the Ogre's `amend_existing` row.
2. **The DLL needs MSVC** (MASM + SEH + d3d12 + vcpkg). One UAC elevation; the exact installer command is in the
   recovery doc section 6. Nothing else gets `bin/NightreignBossLab.dll`.
3. The user-local .NET SDK lives under `%TEMP%` and should be moved somewhere durable.

## Previous next action (2026-10-30, late - DS2 repair pass 2)

Second repair round on top of the pass below, plus an independent read-only review (5 supported findings, all
fixed). Report, rewritten: **[docs/DS2_FIDELITY_AUDIT_20261030.md](docs/DS2_FIDELITY_AUDIT_20261030.md)**.

**The biggest finding of the whole day, and it is not DS2-specific:** every import is a `copy_from` clone of
`NpcParam 46000000` (the Troll) and the importer never writes Nightreign's difficulty fields, so **every DS2 and DS3
boss has been fighting at the Troll's field-trash tier 7740** - x1.58 HP, x1.5 attack, and **+10 % / +20 % HP in
co-op where a native boss gets +100 % / +200 %**. That is also the long-unexplained "~x1.58 spawn scaling" (Pursuer
5740 -> 9069 = x1.58 exactly; Champion Gundyr 11747 = 4957 x 1.5 x 1.58). DS2 now writes the tier it belongs to
(`build_ds2_enemy.apply_tier`, bosses 7755, ordinary enemies 7730). **DS3 is deliberately left on 7740** - it also
applies its own `HP_SCALE[kind]` and area scaling, so re-tiering it needs those re-derived first.

Also in this round: real status build-up (poison / toxic / bleed / curse -> native SpEffects), **source EzState
attack weights** (the blocker was a mis-reading - action id `50 + k` is combo k, not a step action; 5 of 7 extracted
models now have real distance bands and roll weights, 2 fall back with a stated reason), emitter dummies that exist,
no more phantom hitboxes at the boss's feet, no more invented `[0, 0.3]` reach bands, projectile ranges no longer
crushed to melee contact, Lud & Zallen's turn rate 40 -> 135 deg/s, dash travel bounded by `fAttackTimeOut`, a bone
budget gate, and stale `ai_phase*.json` removal. `tools/tests/test_ds2_translation.py`: **48 assertions, 0 failed**.

**Still not built, installed or play-tested** - the owner launched Nightreign mid-session and the machine has no
MSVC and no frozen regulation base. The `src/lab/boss_ai.cpp` tracking change is uncompiled; it is gated behind the
opt-in `track_outside_turn_windows` (default off, emitted only by `ds2_ai`), so DS3 behaviour is unchanged. Resume with section 7 of the report; the two measurements that close the remaining assumptions
are a two-player max-HP reading and one weapon's damage per hit at a known level.

## Previous next action (2026-10-30, evening - DS2 fidelity pass)

A DS2 audit + repair pass ran on a **bare checkout** (no `extracted/`, `mod/`, `bin/`, `build/`, `backups/`, no
Python / .NET SDK / MSVC on the machine). Report: **[docs/DS2_FIDELITY_AUDIT_20261030.md](docs/DS2_FIDELITY_AUDIT_20261030.md)**.
It found and fixed the two the owner reported, plus 15 more:

- **projectiles not aimed**: `ds2_params.bullet_row` wrote `Bullet.dist = 0` and `aim_bullets` set
  `nolockTargetDist = -1`, which Nightreign defines as "use dist" - `dist 0` means **no target**, so every DS2 shot
  flew untargeted and the whole aim pass was inert. (`dist 0` also started the physical donor's `damageDamp 100`/s at
  the muzzle.)
- **magic does no damage**: DS2 spawns damaging children on a timer (`isChildeLife` / `isChildeContinue`); the
  converter mapped every child onto `HitBulletID` (on hit), and the carriers are stationary and damage-less, so the
  child never appeared. Najka 5 shots, Lud & Zallen 14 of 15, Darklurker 7 of 12, Guardian Dragon 11 of 43.

**Nothing was built, installed or play-tested** (no MSVC, no `mod/`, no frozen regulation base). The C++ change in
`src/lab/boss_ai.cpp` is uncompiled. Resume with section 7 of the report: rebuild all 20 DS2 models, `tools\build.bat`,
the regulation cycle from the owner's frozen base, the offline gates, `tools\tests\test_ds2_translation.py`, then one
agent batch **against a moving player** (standing-player runs hid the tracking defect).

New, re-runnable: `tools/ds2/ds2_audit.py`, `ds2_tae_audit.py`, `ds2_bullet_audit.py`, `ds2_balance.py --export`
(writes `data/ds2_balance.json`: HP / poise measured against Nightreign's own NpcParam bands), and
`tools/tests/test_ds2_translation.py` (18 assertions against the owner's DS2 params).

## Previous next action (2026-10-30, morning)

Everything from the 2026-10-30 pass is installed (IMPORT_PROGRESS.md top section): DS2 effects (`tools/ds2/ds2_vfx.py`,
`NrTool ffx-dlse`), DS2 effect sounds, DS2 boss music (16), DS2 bullet hit radius / angles, strong early homing for every
DS2 / DS3 shot (`tools/ds3/refresh_bullet_aim.py`), close-range attacks (`close_ok`, `tools/ds3/refresh_close_reach.py`),
DS2 shots no longer shut out melee. DS2 half of the agent test passed (every DS2 boss now hits, music plays); the owner
stopped the run before the DS3 half. Next:
1. Owner play test (game unmuted). If the owner wants an agent run first: the DS3 half of
   `IMPORT_TEST_RESULTS.md` "2026-10-30" (Angel, crossbow knight, Elder Ghru, Lorian, Pontiff, Gael, Sage, grabs) and
   the Guardian Dragon flight check (AI off, `playanim 65241010`, screenshots during the climb). Close the Steam overlay
   first: it covered the screenshots (Shift+Tab).
2. Look of the converted DS2 effects vs DS2 (field layouts are measured, not verified).
3. Remaining gaps: IMPORT_BLOCKERS.md (DS2 EzState weights, DS3 cloth, Ariandel bowl, Twin Princes attachment,
   Greatwood).

## Previous next action (2026-10-27)

DS3: all 49 models installed and agent-tested (IMPORT_TEST_RESULTS.md, last DS3 section); waiting on the owner's test of
the Angel emissive gain and the rear-attack / combo facing fix. Open gaps: IMPORT_BLOCKERS.md. Re-install a staged build:
`tools/ds3/build_ds3_enemy.py <key> --install-staged` (staged or installed builds).

DS2 (pipeline built 2026-10-27, `tools/ds2`, details in IMPORT_PROGRESS.md "DS2"): roster `data/ds2_roster.json`
(16 bosses + Ogre + Charred Loyce / Darklurker clone / mirror phantoms, dst c6400-c6420). One model:
`tools/.venv/Scripts/python.exe tools/ds2/build_ds2_enemy.py <chr> --install`, then the regulation cycle (as DS3).
Stages: `ds2_extract.py` (files, textures, FLVER bind + mesh dump, morpheme NSA clips -> Havok spline clips via
`nsa.py` + `tools/ror2/hk_spline_encode.py`, BladeDash dash root motion, merged TAE), `ds2_params.py` (DS2 combat data
in Sekiro names + DS3-schema TAE + capsule far-end dummies), `NrTool tae-synth`, `ds2_ai.py` (attacks / combos / dash
heads / ranges / cooldowns / clip roles), `ds2_audio.py` (FSB5 streams c<chr><id:05d>[a-z]), then the shared DS3 stages.
Never use the public "Morpheme4" repo (NaturalMotion's confidential SDK): the NSA reader is clean-room.
Pursuer (c6400) installed and agent-tested (hits land on every combo stage). Next: second build pass of every model
(the first batch predates the dash / phase code), install all, agent smoke test, then IMPORT_BLOCKERS.md DS2 gaps
(EzState weights: `ds2_esd_eval.py`; DLsE effects: SoulsFormats FFXDLSE; grabs; Last Giant arm phase).
