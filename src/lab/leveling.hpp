#pragma once
// Player level / rune probe for the uncapped-level work (POOPREIGN leveling, docs/LEVELING.md).
// Engine facts (nightreign.exe, 2026-11-01 static analysis):
//   PlayerIns vfunc 0x190 -> PlayerGameData@CS; +0x68 level, +0x6c runes, +0x34..+0x50 the eight attributes.
//   PlayerGameData::SetLevel 0x209E20 (then 0x209EF0, 0x20E170, 0x20DCD0: the game's own level-change sequence).
//   Rune cost of reaching level L: 0x6C7CD0 = CalcCorrectGraph row 200 soul formula with (L + 80)^2.
//   Max level: PlayerCommonParam row 0 bytes 0x6E-0x6F as s16 (paramdef: unknownByte_3/4).
//   Effective attributes (base + buffs, PlayerGameData +0x1B8..+0x1D4) are clamped to [0, 99] in 0x20DA60, so HP /
//   FP / stamina / weapon scaling stop at 99 even when HeroStatusParam goes higher: Init raises that clamp to
//   config.json leveling.attribute_cap (default 127, the HeroStatusParam limit; 99 = vanilla).
//   Damage past 15: one SpEffect per level (99992000 + level, tools/poopreign/gen_levels.py) multiplies attack power
//   so total damage keeps the vanilla linear gain (~3.4 % of level-15 attack per level); Tick keeps it on the player.
// Lab commands (logs/lab_cmd.txt): levelinfo | runes <n> | setlevel <n>.
#include <cstdint>
#include <string>

namespace nbl::lab::leveling {

void Init(const std::wstring& root);  // reads data/poopreign/config.json leveling.attribute_cap and applies it
void Tick(float dt);                  // keeps the level's attack effect on the main player
void DrawMenu();                      // Boss Lab F1 section: level setter (the Sparring Grounds list stops at 32)
uintptr_t PlayerGameData();          // 0 if no player / wrong type
std::string Describe();              // level, runes, attributes, HP, next-level cost
bool SetRunes(int32_t runes);
bool SetLevel(int32_t level);        // the game's own level-change sequence; logs failures
int64_t CostOf(int32_t level);       // engine rune cost to reach `level`, -1 if unavailable

}  // namespace nbl::lab::leveling
