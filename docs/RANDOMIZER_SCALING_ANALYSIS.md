# Universal randomizer: scaling analysis (Priority 1)

Started 2026-10-31 for the owner's "universal enemy & boss randomizer with comprehensive scaling" brief. Labels:
**[M]** measured from game data, **[D]** derived from measured relationships, **[E]** estimate that needs playtesting.
Data: `extracted/nightreign/params/*.json`, `extracted/dsr/params/*.json` (`tools/ds1/dsr_params_dump.py`),
`extracted/eldenring/inspection/NpcParam.json`, `extracted/ds3/params/*.json`.

## 0. Codex audit, 2026-10-31 (supersedes the initial assumptions below)

The handoff was verified against the actual installed files before changing balance.
No scaling changes have been installed. Observation tools: `tools/scaling/README.md`.

- **[M] 114 of the 424 candidate effects have static NPC references.** The initial
  description of all these families as runtime-only was wrong. In particular,
  7700/7710/7740/7750 are common static corrections, not established day/party contracts.
- **[M] Imports already have stat effects.** The installed NPC snapshot contains 224
  spawnable import definitions after merging registry/catalog metadata; 194 declare 7740 (HP x1.58, physical
  attack x1.5), 15 declare no watched effect, and 15 declare other watched effects.
  Granny, Tung, Minecraft Zombie, RoR2 Beetle and Iudex Gundyr all declare 7740.
  Replace/account for the inherited correction; do not blindly add 7750 alongside it.
- **[D] The DS1 ratios in section 2 already include Nightreign's 7750.** To use that
  effect once, target **base HP = source effective HP x final conversion / 1.83**.
  Gaping Dragon's native base/source-effective ratio is 0.633; Centipede Demon's is
  0.653. Applying x1.16-1.19 to source effective HP and then 7750 would count the
  role effect twice. The same distinction applies to attack ratios and x1.75.
- **[M/D] Three DS3 crossover references exist in the DLC rows** (table below).
  A universal DS3 x1.0 effective-HP conversion is not supported by those rows.
- **[M] The installed seed 201030 is newer than the fallback count in section 4.**
  Its plan has 242 maps, 8,970 encounter definitions, 11,135 native members and
  **one** recorded fallback: `m60_43_38_20/c4200_9014`, native map flag/entity
  budget exhausted. The 2,267 number is an older snapshot, not the current package.
  These are map-variant/package counts, not simultaneous live encounters or proof
  that every hostile placement was recognized by the compiler.

| DS3 crossover | Source NPC / NR NPC [M] | Source base HP [M] | Source static HP rate [M] | NR base HP [M] | NR static HP rate [M] | NR base / source effective [D] | NR effective / source effective [D] |
|---|---|---:|---:|---:|---:|---:|---:|
| Nameless King | 501000 / 79000000 | 1590 | 4.466 (7120) | 1668 | 1.83 (7750) | 0.235 | 0.430 |
| King of the Storm | 503000 / 79100000 | 1025 | 4.466 (7120) | 819 | 1.83 (7750) | 0.179 | 0.327 |
| Dancer | 527000 / 79200000 | 1649 | 3.1 (7092) | 1792 | 1.83 (7750) | 0.351 | 0.642 |

These are nominal static products, before runtime context. Source NPC selection
has not yet been checked against every DS3 placement variant. Attack-ID suffix
matching finds 59/48/96 candidate pairs respectively; all 49/37 nonzero physical
Nameless King/Storm pairs have equal raw physical damage. Dancer has 91 equal
raw physical pairs, one native zero and one x1.067 pair. Suffix agreement alone
is not proof of matching TAE/Bullet use; these are candidates, not verified hits.

Reproduce the audit with `tools/.venv/Scripts/python.exe tools/scaling/survey.py static`.
Full reports, source hashes and raw observations remain under ignored `extracted/scaling/`
and `logs/`. Only findings and tool code belong in git.

### Runtime observation, 2026-10-31

Two agent sessions were launched only through `tools/launch_bosslab.bat`, with
offline me3 and `BossLab.sl2`. Both were returned to the Hold and closed. The
owner confirmed they were not controlling the player when movement was observed;
the first session had nearby imported enemies and storm knockback/damage.

1. Installed package: `logs/scaling_survey_modded_20261031.jsonl`, **45,072 actor
   samples**, no unreadable effect lists. This was explicitly a modded capture;
   replacement actors are excluded from the report's native groups.
2. Native maps: `logs/scaling_survey.jsonl`, **15,290 actor samples**, no unreadable
   effect lists, 152 NPC/effect/HP/context groups (124 under Day 1 flags; the rest
   under unknown/hold flags). These include helpers and preloaded actors, not
   152 distinct hostile encounters. The owned package was temporarily uninstalled
   and POOPREIGN disabled: telemetry verifies `native_package=false` and
   `params_changed=0`. Two native calendar rates were briefly accelerated to 10x
   using the existing byte guards/offsets from `expedition_clock.cpp`; no combat
   deltas or NPC stats were written. The rate writes were restored before exit.

**Observed [M]:** Day 1 enemies commonly have static 7700/7710/7720/774x/775x
alongside additional 7400/7410/7420/744x/745x. The 74xx presence is not proof of
a day or party multiplier: for example **7440 has `bGameClearBonus=1`**, and its
HP factor did not contribute to the sampled max HP. A replacement skeleton had
base HP 500, static 7740 and additional 7440, but observed max HP **790**, not
the naive product **1027**. The installed regulation's 7440/7740 rates were
independently dumped and confirmed, so this is not a stale rate value in the
analysis. The exact engine gating of the clear-bonus flag remains to be traced.

**Limits:** The closing-circle calendar reached 23:59 but native Night 1 flag
7504 did not activate while the player remained outside the final area. Clock
time alone is not a Night encounter sample. Day 2, active Night 1/2, controlled
area-rank comparisons, depth and party sizes 2/3 remain unverified. Both sessions
selected **Commence Solo Expedition**; the census still counted one or two
PlayerIns objects, demonstrating why it must not be used as party-size evidence.

The exact staged package was then reinstalled **without regeneration or a
regulation rebuild** (no parameter/spec changes were made): **489 installed
files compared byte-identically** against the pre-uninstall snapshot. Seed
201030 / Wither / Mithrix and every pick are preserved. Config and POOPREIGN run
state were restored. Only `BossLab.sl2` was restored to its pre-native-test
snapshot; `NR0000.sl2` was never accessed. Restoration snapshots are under
`backups/scaling_survey_20261031/`. Launch preflight passes after restoration.

Validation: DLL build, four CTest checks, ten Python telemetry checks,
`validate_roster.py --assets` and installed native-package preflight passed.
No balance, pool, multiplayer or comprehensive progression claim follows from
these observation/structural checks.

## 1. How Nightreign stores and scales enemy stats

- **[M] Base rows stay close to the source game; context is added by SpEffects.** Of 1,552 NpcParam rows Nightreign
  shares with ELDEN RING, the HP ratio NR/ER is 1.00 at the median, p25 and p75. A few were lowered (e.g. 46600000:
  5236 -> 2419, x0.46). Nightreign does not rewrite bases wholesale.
- **[M] Boss multiplier effect on the crossover bosses**: Gaping Dragon (NpcParam 77000000) and Centipede Demon
  (77100000) list SpEffect **7750** (variant rows: **7755**): maxHpRate **1.83**, every attack power rate **1.75**,
  staminaAttackRate **1.6**.
- **[M] Candidate SpEffect families** change enemy HP / attack; many are referenced by NpcParam statically, while
  others need runtime observation before their contexts can be assigned: 7100-7900 (e.g. 7100: hp 3.703 / atk 2.47 up to 7.05 /
  3.75; 7300: 0.68-1.55; 7700: 0.83-4.2 HP), 19300 (hp 1.12-6.61), 19500 (hp 1.0-3.43, atk 1.05-2.0), and small ones
  (610 / 620: hp 1.15 / 1.25, 4410: hp x2, 8040: hp x4).
- **[M] ClearCountCorrectParam** (a depth ladder): rows 2-5 = HP and attack x1.10 / 1.15 / 1.20 / 1.30, defences
  x1.025-1.15, stamina attack x1.4-1.7, poise damage taken x0.95-0.80, status resistances +1.5-6 %.
- **[M] AcrossDayCorrectParam** carries no rates in this dump (only an index byte): day scaling lives in the SpEffects.
- **Open [needs runtime observation]**: which of those families the game applies by expedition day / area rank /
  party size. Plan: the DLL reads the active SpEffects (game::HasSpEffect over the HP/attack families) on vanilla
  field enemies and bosses on Day 1, Day 2, Night 1/2 and with 1-3 players, and logs them. Static data cannot
  establish this; it is the main remaining Priority 1 item.

## 2. Crossover references (DS1 -> Nightreign)

DS1 also scales its bosses with SpEffects, so effective values must be compared:

| | DS1 base | DS1 effect | DS1 effective | NR base | NR effect | NR effective | ratio |
|---|---|---|---|---|---|---|---|
| Gaping Dragon HP | 2589 [M] | 7008 x1.8 [M] | 4660 [D] | 2950 [M] | 7750 x1.83 [M] | 5399 [D] | **x1.16** [D] |
| Centipede Demon HP | 1430 [M] | 7013 x2.4 [M] | 3432 [D] | 2240 [M] | 7750 x1.83 [M] | 4099 [D] | **x1.19** [D] |
| Gaping Dragon heavy hits (526000/01/10/30) | 140-310 [M] | x1.8 | | 182-403 [M] (x1.30 base) | x1.75 | | **x1.26** [D] |
| Gaping Dragon light hits (526011/12/20/31) | 120-200 [M] | x1.8 | | 190-312 [M] (x1.56-1.58) | x1.75 | | **x1.52-1.54** [D] |
| Centipede Demon (520100, one pair) | 106 [M] | x2.3 | 244 [D] | 260 [M] | x1.75 | 455 [D] | x1.87 [D, single sample] |

Findings: FromSoftware raised effective boss HP only ~16-19 % for the DS1 crossovers before Nightreign's runtime
context scaling, raised attacks more (x1.26-1.9), and **raised light attacks more than heavy ones** (damage
compression: chip hits matter against Nightreign's larger HP pools). These numbers are before the runtime families
of section 1, which apply on top for every enemy alike.

## 3. Methodology for imports

1. **Effective source stats**: base row x the source game's own boss / area effects (DS1 7008-style rows, DS3 /
   Sekiro equivalents) - never the raw base alone.
2. **Convert to a Nightreign effective target, then divide out the chosen static correction to obtain base values**:
   HP x final conversion / role HP rate, attack x final curve / role attack rate. The initial curve lifts light hits more than heavy ones
   (from the Gaping Dragon pairs: x1.30 at ~300 DS1 base, x1.57 at ~120-200) [D], per source game.
3. **Replace/account for the inherited static correction**, preserving mechanic effects, then confirm which native
   context effects really change observed stats. 7750 is a crossover boss reference, not a demonstrated universal
   progression switch. Do not infer effective HP by multiplying every effect-list member.
4. **Per-character overrides** where the source mechanics differ (Sekiro posture deaths, RoR2 HP-per-level, Valheim
   food-based player HP, Minecraft half-hearts) - stated as estimates.

Per source game (initial factors; [D] where crossovers exist, [E] elsewhere):

| Source | Reference | HP to NR base | Attack to NR base | Basis |
|---|---|---|---|---|
| DS1 | Gaping Dragon, Centipede Demon | x0.633-0.653 source-effective -> base with 7750 (x1.16-1.19 after 7750) | Gaping x0.72 heavy .. x0.87 light source-effective -> base with 7750 (x1.26 .. x1.54 after it) | [D] |
| ELDEN RING / SotE | 1,552 shared rows | x1.0 (Nightreign keeps ER bases) | x1.0 | [M] |
| DS3 | Nameless King, King of the Storm, Dancer (section 0) | x0.179-0.351 source-effective -> base with 7750, per reference | Many raw candidate attack pairs unchanged; trace source hits before conversion | HP [D], attack pairing provisional |
| DS2 | none | between DS1 and DS3 | DS1 curve | [E] |
| Sekiro | none; deaths come from posture, HP pools small | x2-3 + posture -> HP | x1.3-1.6 | [E] |
| RoR2 / Valheim / Minecraft / TUNG / Granny | none; different HP systems | per archetype vs NR peers | per archetype | [E] |

## 4. Current state that the plan replaces

- Per-pipeline hardcoded scales: RoR2 `HP_SCALE` 2/2/1, Sekiro `HP_SCALE` boss 1.5, Minecraft HP x25 / damage x50,
  Valheim x4.5-12 by biome, DS3 `hp_scale` overrides (0.5, 0.0035), Granny 46,134 by owner rule. Many also inherit
  static 7740 from their native template (section 0); progression behavior must be measured, not presumed absent.
- POOPREIGN native adapter (`tools/poopreign/native_encounters.py`): workbook-driven; the last staged seed kept
  **2,267 placements as native fallbacks** in an older seed/package. The current installed seed has one recorded
  fallback (section 0); a full hostile-placement coverage audit is still needed.

## 5. Plan (priorities 2-6)

- **Central scaling** `data/scaling.json` + `tools/scaling/` : per source-game factors, role table (enemy / elite /
  miniboss / field boss / night boss), per-character overrides, every value tagged M/D/E; one generator rewrites the
  NpcParam HP and every attack source (AtkParam_Npc, Bullet-linked AtkParams, DLL-delivered hits through the impact
  host) of each import and attaches the role SpEffect. The pipelines stop applying their own scales.
- **Unified pools**: registry + catalog -> enemy pool (every playable non-boss, vanilla included), boss pool
  (encounters: duos / companions as one entry, phases as one entry), Night 1 pool (entries with a boss health bar).
  Weight 1 per encounter (no duplicates dominating).
- **Full spawn randomization**: a POOPREIGN "universal" mode in the native adapter that replaces every supported
  native placement from the pools instead of the workbook, and reduces the fallback list (each remaining fallback
  reported with its reason).
- **Validation**: offline counts (coverage per map / slot type, pool distribution over seeds), then in-game sessions
  for AI, audio, health bars, progression; multiplayer synchronization is not established by this adapter (section
  "Limits" of POOPREIGN_NATIVE_REPLACEMENT.md) and needs its own work.
