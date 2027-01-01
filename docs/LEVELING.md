# Uncapped levels (CRUDREIGN, 2026-11-01)

Owner request: uncap the level; rune costs keep rising at the same rate as the vanilla levels, and every level keeps
giving its bonuses at the same rate. Installed with the universal package (seed 201030).

## How the engine levels (nightreign.exe, static analysis + live checks)

| What | Where | Fact |
|---|---|---|
| Level / runes | `PlayerGameData` (PlayerIns vfunc `0x190`) `+0x68` / `+0x6C` | same offsets as ELDEN RING |
| Max level | `PlayerCommonParam` row 0, bytes `0x6E-0x6F` read as **s16** (paramdef: `unknownByte_3` / `unknownByte_4`) | vanilla 15. All 7 cap checks read it: level apply `0x6710B3`, HUD "can level up" `0x7CC026`, level-up dialog `0xA3F6EE` / `0xA41180`, `0x82635E`, `0xABFEB9`, `0xFDD167` |
| Rune cost to reach L | `0x6C7CD0`: CalcCorrectGraph row 200 soul fields, exponent 2 | `(0.6 (L-1) - 0.05) (L+80)^2`: L2 3,698, L3 7,922, L15 75,358, L16 82,483, L20 113,500, L31 221,161. Already continues past 15 at the vanilla rate; **unchanged** |
| Stats for a level | `PlayerGameData::SetLevel 0x209E20` -> `0x6C8A60` | walks HeroStatusParam `hero*10000 + i` upward while `level > totalLevel`, linear between rows; fields are s8 (max 127) |
| Effective attributes | `0x20DA60` -> `PlayerGameData +0x1B8..+0x1D4` | base + buffs, **clamped to 0..99** (8 x `mov [rbp+48h],63h` / `cmp reg,63h`) |
| HP / FP / stamina | `0x6C90E0` / `0x6C9180` / ... | CalcCorrectGraph rows 100 / 101 / 104 of the effective attribute; curves end at 99 |

## What is installed

1. **Cap**: `config.json leveling.max_level` (999) -> `data/poopreign/leveling_amendments.json` (PlayerCommonParam
   bytes `0x6E/0x6F` = `0xE7/0x03`). Live memory check: the loaded row holds 999.
2. **Costs**: the game's own formula, untouched (it is the vanilla curve, continued).
3. **Stats**: `data/poopreign/regulation_rows.json`: per hero, every stat (8 attributes, ability / revenant spirit /
   executor beast reinforce) continues on that hero's own level 12 -> 15 slope (x `stat_scale`), one keyframe each
   time a stat reaches the table limit 127.
4. **Curves**: CalcCorrectGraph 0-16 (weapon attribute scaling), 100 HP, 101 FP, 104 stamina continue past 99 to
   127 on their last linear segment (values at 99 and below unchanged; `tests/test_leveling.py`).
5. **Damage** (owner test 2026-11-01: L32 hit only +6 % over L15). Vanilla attack comes from attribute scaling,
   whose curves flatten (CalcCorrectGraph 0), so stats alone add ~10 % from 15 to 32. Vanilla levels 1 -> 15 raise
   every hero's attack linearly by ~3.4 % of its level-15 attack per level. `gen_levels.py` writes SpEffect
   `99992000 + level` (attack power x on all five elements) for levels 16..max; the multiplier supplies what the
   stats no longer add, so total(L) = 1 + 0.034 (L - 15). The DLL (`leveling::Tick`) keeps the current level's
   effect on the main player. Config: `attack_scaling`, `attack_per_level` (null = derived).
   Measured (katana-type combo hit on Taurus Demon): L15 111, L32 163 (+47 % after defense), L60 247-261.
6. **Attribute clamp**: the DLL (`src/lab/leveling.cpp`, `leveling.attribute_cap`, default 127; 99 = vanilla)
   rewrites the 16 clamp immediates in `0x20DA60` after verifying every byte; any mismatch (game update) leaves the
   code untouched and logs a warning.

Measured in game (Roundtable, hero with Vigor 52 at L15, `setlevel`): HP 1,000 (L15) -> 1,980 (L40) -> 2,060
(L42, Vigor 99) -> 2,460 (L52) -> 2,620 (L60, Vigor 127): +40 HP per level throughout. Before the clamp patch HP
stopped at 2,060. The game ran stable after the patch.

## Sparring Grounds

Its level list (`0xABFE98`) adds levels 1..max into a fixed 32-entry array inside the menu object (`cmp count, 20h`),
so it stops at 32 regardless of the cap. Expeditions level through the grace path, which has no such list. The Boss
Lab F1 menu has a "Level (uncapped)" section (level, runes, next cost, "Set level") for any level.

## Limits

- Stats stop at 127 (the s8 width of HeroStatusParam): Vigor-heavy heroes reach it around level 55-60, the slowest
  stats near 380. Costs keep rising (L60 ~715k runes per level; ~10M runes in total from 15 to 60).
- Not yet seen end to end: an actual Site of Grace level-up past 15 (the menu reads the same cap field; owner test).
- Agent commands (`logs/lab_cmd.txt`): `levelinfo`, `runes <n>`, `setlevel <n>`.

## Rebuild

`tools/.venv/Scripts/python.exe tools/poopreign/gen_levels.py` (needs `extracted/nightreign/params/HeroStatusParam.json`
and `CalcCorrectGraph.json`, vanilla exports), then the CRUDREIGN cycle: `native_encounters.py --uninstall`,
`build_sekiro_regulation.py --install`, `native_encounters.py --mode universal ... --install`.
