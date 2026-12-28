# DARK SOULS II + III import: blockers and open technical gaps

Updated 2026-11-02. Progress: [IMPORT_PROGRESS.md](IMPORT_PROGRESS.md).

## Open defect: DS2 projectiles never connect at range (2026-11-02, reproduced)

In the real m16 open field, flat ground, nothing between the actors: **0 hits from 18 projectile casts** — 9 of them
with the caster frozen and facing a **motionless** player at ~15–17 m (`playanim 65201010`), 6 AI-driven at
15.0–30.0 m with facing error 0–9°, 3 more from Najka's `65011050` / `65021050` at ~4 m. **Melee hit 4 of 7** in the
same session and arena, so damage registration itself works.

This supersedes the earlier "projectiles hit 5/5 stationary, 0/10 moving" reading, which was taken in the Roundtable
Hold because `warp large` was a no-op (now fixed) and which the same log contradicts (140 further starts at
16.4–18.0 m against a provably motionless player → 0 hits).

**Mechanism not identified.** Candidates: (a) the `Bullet Behavior` TAE event not executing, (b) the bullet spawning
with no acquired target and leaving on its raw muzzle axis (`Bullet 1896503011` carries source elevation −55°),
(c) the bullet flying but its `hitRadius 0.2` volume failing against the player. **Do not "fix" this by raising
homing or adding lead**: all 155 DS2 bullets the roster shoots have `upDownEstimateFuture = rightLeftEstimateFuture
= 0` (DS2 never leads), and the port already over-homes — the Pursuer's `65201010` source row `131800720` is
`homingAngle 25 deg/s` + `homingStopAngle 45°`, installed as `homingAngle 2400` with no stop-angle equivalent, and
it still misses. Next step: capture frames at 2.6 / 2.9 / 3.2 s after a cast (release is 2.700 s) from a side-on
camera to see whether the fan is emitted at all, plus a DS3 control (same `aim_bullets` rule, same search row
69990103). Evidence: section E of `docs/DS2_FIDELITY_AUDIT_20261030.md`'s addendum.

## Needs the owner

1. **Encounter ratings.** The POOPREIGN workbook (`docs/Poopreign_Encounter_Ratings_and_Enemy_Groups_v8 (1).xlsx`) has
   no DS2 / DS3 rows (only Midir inside the unimplemented "Dragon Party" idea). Ratings are the owner's design data and
   are not invented: DS2 / DS3 imports are Boss Lab spawnable but enter no random pool until rated rows exist.
2. **"Worker Hollow"** has no exact DS3 name. Closest: Hollow Slave (c1200, axe / pick / flamberge labourers) - used;
   alternatives Peasant Hollow (c1240) and Hollow Manservant (c1260). Confirm which one you meant.

## Technical gaps (DS3)

| Gap | Affects | Plan |
|---|---|---|
| Animated effect models (effects whose resources include an anibnd) are skipped; static effect models are converted since 2026-10-26 (NrTool `fx-model`) | a few effects per boss (listed in each build_report `vfx.skipped`) | effect anibnd conversion (hk2014 animation for sfx models) |
| DS3 hk2014 cloth has no converter | Gael's cape and the Crystal Sage's cloak are rigid (owner: "cloak frozen", "cape frozen") | checked 2026-10-30: soulstruct-havok 1.5 reads DS3's hk2014 packfiles but has no layouts for hclClothContainer and its operators (TypeNotDefinedError), and packfiles carry no type layouts. Needs the hk2014 hcl* class layouts (from a Havok 2014 type dump) -> the Sekiro route (nr-metadata-cloth writes NR cloth from a decoded container) |
| TAE 304 paired grab damage | Champion Gundyr grab, Vordt, Midir, Gael grabs | Sekiro grab system (native owner template) |
| Phase-only SpEffect visuals (no separate clips to carry them): Vordt's enrage 11921, Pontiff's phase glow 10631, the Watchers' fire 12241 | those phases look like phase 1 | SpEffect midst effects never drew in Nightreign (RoR2 tests 2026-10-11); needs a DLL-side effect spawn or duplicated phase clips |
| Linked actors: Lothric riding Lorian (event moves him to dummy 50), Lorian's revive loop, Friede's damage referred to Ariandel, Abyss Watcher infighting, Pontiff phantom attack sync (AICommand) | Twin Princes, Friede phase 2, Watchers, Pontiff | DLL support for attached actors / shared HP pools |
| DSA Pilgrim Butterflies | Dragonslayer Armour arena projectiles | entities 3010801 / 3010802 missing from the placement survey: identify their character first |
| Greatwood weak-point parts + floor collapse | Curse-Rotted Greatwood (blocked) | NPC part HP + arena event support |
| Father Ariandel's bowl does not block the player | the player can stand in the bowl | ragdoll bodies copy the humanoid donor's collision filter (0x8020); a native dragon (c4500) uses other filter values (0xEC60 ...), bit meanings unknown: needs a native large-boss filter study before changing it |
| Massive Giant Slave stomps miss a standing player | 0 hits in two agent runs (judge 700: 2 m capsule on dummies 20-21) | check the capsule height against the player at the giant's feet |
| Sound banks with definition references past the parsed table (Friede: 3 events) | those sounds are silent | check fev44's definition count for these banks |
| Phase-2 reaction clips that reuse phase-1 motion hold Soul bones at the reference pose | Iudex phase 2 flinches | acceptable; revisit if visible |

## DS2

**2026-10-30 (two passes):** [docs/DS2_FIDELITY_AUDIT_20261030.md](docs/DS2_FIDELITY_AUDIT_20261030.md) section 4
is now the authoritative open-item list for DS2 and supersedes most of the table below. Closed since it was written:
the EzState weights row (action id 50+k is `EnemyComboBehaviorParam` combo k, not a step action - 5 of 7 extracted
models now have real distance bands), status build-up, shot emitter existence, and the Covetous Demon's 65th clip is
unchanged. Still open and most important:

1. The `src/lab/boss_ai.cpp` tracking fix is **written but uncompiled** (no MSVC). It is opt-in per table
   (`track_outside_turn_windows`, default off, emitted only by `ds2_ai`), so DS3 keeps its shipped behaviour and
   needs no re-check; extending it to DS3 is a separate validated pass.
2. **DS3 is still on the donor's difficulty tier 7740** like DS2 was. The fix is the same `apply_tier` idea, but DS3
   also applies `HP_SCALE[kind]` and area scaling, so its HP targets must be re-derived at the same time.
3. Per-attack armour (`NON_INTERRUPTIBLE_TYPE`, carried into `ai.json` as `ds2_armor`) needs a controller change.
4. Seven DS2 grabs are still unconverted; the builder can now append families and the candidates with their victim
   clip groups are in `logs/ds2_grab_candidates.txt`, but each needs review plus a build. **2026-11-02:** all seven
   source bundles (`/morpheme4/chr/c0001/c0001_<chr>.extanibnd.dcx`) exist and the attacker success clip the
   `REVIEWED` table needs is present in each converted set (c6260 65171020, c5010/c5030 65131020, c3260 65151020,
   c6800 65161020 + 65171020, c6790 65161020, c6900 65121020). What is still unreviewed: the owner-clip id above is
   an *inferred* pattern (`65 * 1e6 + group * 1e4 + 1020`, which matches all four wired grabs), and no catch-damage
   window or TAE event 304 conversion has been checked per model. Enabling them costs seven receiver families and
   seven package rebuilds.
5. Two measurements settle the remaining balance assumptions: a two-player max-HP reading, and one weapon's damage
   per hit at a known Nightreign level.

Pipeline built 2026-10-27 (`tools/ds2`, see IMPORT_PROGRESS.md). Open gaps, most important first (2026-10-30):

| Gap | Effect in game | Evidence / next step |
|---|---|---|
| ~~EzState AI weights~~ **CLOSED 2026-10-30** | attack choice now follows the source battle loop for 5 of the 7 extracted models; the other 2 fall back to uniform with a recorded reason | the blocker was a mis-reading: action id `50 + k` is `EnemyComboBehaviorParam` combo k, not a step action. `ds2_esd_eval.weights()` cuts the distance dispatch and the d100 roll ranges into `bands` for `ds2_ai`; the Pursuer reproduces the documented 2-9 / 12-24 / 27-34 / 37-49 / 52-69 / 72-99 ranges exactly. Tests `5004` / `5093` / `5014` / `5207` are still undecoded: branches behind them are counted at full width and listed per attack in `conditional_on` |
| Effects not converted | model particles (61 / 108), tracers / weapon trails (40, EnemyDamageParam traceSfx), distortion (43); field layouts of the converted billboards are measured, not verified against DS2 | 2026-10-30: billboards / sprite sheets / lights / emitters convert for 69 of 74 roster effects; check the look in game against DS2. **2026-11-02: the pipeline's inputs never existed on this checkout** - `extracted/ds2/fx_dlse*` / `fx_tex*` had never been extracted and `ds2_vfx.NATIVE_VFX` pointed at a deleted build directory, so 0 of 20 models built an effect while 16 reported `vfx "ok"`. `tools/ds2/ds2_fx_extract.py` now creates all of it from the owner's own installs (2382 definitions, 210 textures) and `ds2_vfx.native_binders()` resolves the native template without that directory. **16 binders, 108 FXR, 103 textures installed** under `mod/sfx` |
| Critical receivers named animations no DS2 model has - **CLOSED 2026-11-02** | every native backstab / riposte / stance-break critical whiffed or froze on all 20 models | `build_ds2_enemy.py` hardcoded `defAnimId` 12000 / 12100 (absent from every DS2 TAE, with no import-other alias) and the 14/17 rows inherited the donor's 11050 / 11060 (also absent, and their graph roles were in the "unmapped NR roles, play nothing" list). Receivers are now resolved against the character's own DS2 group-a79 victim motions (`CatchBackStab*` / `CatchParryBreakSlash` / `CatchGuardBreakSlash`), which must have both a converted clip and a record in the model's own timeact; the native receiver states are mapped as graph roles + native states, and a model whose source actor has none gets **no row at all** instead of a frozen receiver. 18 rows over 9 models; 11 models are explicitly unsupported (c6401 c6402 c6404 c6406 c6407 c6409 c6410 c6411 c6412 c6414 c6415). Check with `tools/ds2/ds2_validate_globals.py` |
| Guardian Dragon flight | its flying breath attacks (65201010: up 10.8 m and down; 65241010: up 15 m, 30 m forward) are vertical root motion; whether Nightreign applies it is checked in the 2026-10-30 test | if not applied: bake the vertical part into the root bone (the capsule stays on the ground, like the Valheim flyers) |
| Arena events | Ruin Sentinels drop from ledges one by one, Charred Loyce Knights come from six portals, the Darklurker split and the Looking Glass Knight's mirror phantoms are scripted | the lab spawns the three Sentinels / two Loyce Knights together; the split and the phantoms are HP-phase summons (50 %; 75 % / 40 %) |
| Last Giant arm phase | DS2: he tears off his arm and swings it (EzState-driven) | weapon set 2 is phase 2 at 50 % HP with the arm draw-mask transition (Codex 2026-10-28) |
| ~~Shot emitters~~ **partly closed 2026-10-30** | the emitter is now always a dummy the model actually has (the old fallback chain ended in an unchecked `1`) | DS2 stores no dummy for a shot: the hit origin of the shot's own damage row is used, else a checked fallback. Orientation is deliberately NOT forced - DS2 FLVER dummies carry FromSoft's convention, the same one DS3 leaves untouched and that works; each emitter's reference-pose forward is recorded in the build report so a runtime check can confirm it |
| Covetous Demon 65 of 66 clips | `a00_16_8101_DmgBreakParts01` animates an 82-channel rig variant (part break) | skipped (reaction clip) |
