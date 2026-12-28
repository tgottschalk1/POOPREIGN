#pragma once
// The endless run of the Daybreak addon, pure part (docs/ROGUELIKE_DESIGN.md): which Nightlord each loop gets, when the
// character is carried into the next loop, and how much stronger enemies are. The game side is loop_run.cpp.
#include <cstdint>
#include <filesystem>
#include <optional>
#include <string>
#include <vector>
#include <nlohmann/json.hpp>

namespace nbl::poopreign::loop {

struct Nightlord {
    int row = -1;            // NightBossMenuParam
    std::string name;
    int tier = 1;            // 1 = easiest
};

struct Scaling {             // multiplier = coefficient ^ exponent, from `fromLoop` on
    int fromLoop = 2;
    double hpCommon = .8, hpBoss = .55, damage = .35;
    int bossMinHp = 3000;    // base max HP from which an enemy counts as a boss
    int hpBase = 99993000, hpSteps = 80, damageBase = 99993100, damageSteps = 60;  // SpEffect rows base + 1 .. base + steps
    double step = 1.08;      // each row is one more step: step ^ k
};

struct Config {
    bool enabled = false;
    std::vector<Nightlord> pool;
    std::vector<int> greatHollow;  // MapPatternSet rows never drawn from `limveldFromLoop` on
    int limveldFromLoop = 2;
    int hiddenFlag = 999999000, textId = 0, iconId = 41812, largeIconId = 0, backgroundId = 40427;
    Scaling scaling;
    int TopTier() const;
    const Nightlord* Find(int row) const;
    static Config FromJson(const nlohmann::json& roguelike);
};

enum class Stage { Hold, Expedition, Won };

struct State {
    uint64_t seed = 0;
    int loop = 1;
    int nightlord = -1, previous = -1;
    Stage stage = Stage::Hold;
    bool carry = false;      // the character must survive the next resets
    struct Past { int loop; int nightlord; std::string result; };
    std::vector<Past> history;
    nlohmann::json items;
    nlohmann::json ToJson() const;
    static State FromJson(const nlohmann::json& j);
    bool Save(const std::filesystem::path& file) const;
    static std::optional<State> Load(const std::filesystem::path& file);
};

// Tier of loop L: L itself up to the top; past the top the two hardest tiers together. Never `previous`.
std::vector<int> Candidates(const Config& c, int loop, int previous);
int PickNightlord(const Config& c, uint64_t seed, int loop, int previous);

State NewRun(const Config& c, uint64_t seed);
// Event flags of the expedition. True when the state changed (save it).
bool Embarked(State& s);
bool Victory(State& s);
bool Defeat(const Config& c, State& s, uint64_t newSeed, const char* result = "lost");
// The game is about to wipe the character because it goes back to the Hold. True = keep it (next loop, or the same loop
// again after a crash). `sameProcess`: this process saw the expedition running, so leaving it was a loss or a quit.
bool ReturnToHold(const Config& c, State& s, bool sameProcess, uint64_t newSeed);
bool EndRun(const Config& c, State& s, uint64_t newSeed);

struct Boost { int hpEffect = 0, damageEffect = 0; double hp = 1, damage = 1; };  // effect 0 = none
Boost BoostFor(const Scaling& s, int loop, double coefficient, int baseMaxHp);

}  // namespace nbl::poopreign::loop
