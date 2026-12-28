#pragma once
// POOPREIGN run state: what survives between the three-day cycles of one run (and a game restart): the run seed, the
// loop and its phase, the current plan, a history of finished loops, and each player's progression. Saved as JSON
// (state/poopreign_run.json, written through a temporary file).
//
// Loop flow (src/poopreign/game.* drives it):  roundtable -> day1 -> night1 -> day2 -> night2 -> day3 -> nightlord
//   -> decision (CONTINUE: loop + 1, new plan, back to day1 | CONCLUDE: the normal victory flow, run cleared)
#include <cstdint>
#include <filesystem>
#include <optional>
#include <string>
#include <vector>
#include <nlohmann/json.hpp>
#include "poopreign/planner.hpp"

namespace nbl::poopreign {

enum class Phase { Roundtable, Day1, Night1, Day2, Night2, Day3, Nightlord, Decision, Concluded };
const char* PhaseName(Phase p);
Phase ParsePhase(const std::string& s);

struct PlayerProgress {
    std::string slot;     // "host" or a session slot
    int hero = -1;        // HeroParam row (class)
    int level = 1;
    int64_t runes = 0;    // held (not yet spent)
};

struct LoopSummary {
    int loop = 0;
    std::string nightlord, night1, night2, result;  // result: cleared / continued / concluded / wiped
};

struct RunState {
    int version = 1;
    std::string runId;
    uint64_t seed = 0;
    int loop = 1;
    Phase phase = Phase::Roundtable;
    LoopPlan plan;
    bool planApplied = false;
    std::vector<LoopSummary> history;
    std::vector<PlayerProgress> players;

    nlohmann::json ToJson() const;
    static RunState FromJson(const nlohmann::json& j);
    bool Save(const std::filesystem::path& file, std::string* error = nullptr) const;
    static std::optional<RunState> Load(const std::filesystem::path& file, std::string* error = nullptr);
};

// Levels past the vanilla cap (config.json "leveling"): the rune cost of each further level grows geometrically and
// stats keep the slope of each hero's own last vanilla keyframes (HeroStatusParam level 12 -> 15).
struct Leveling {
    int vanillaMax = 15;
    int maxLevel = 999;          // a safety limit, not a design cap
    double baseCost = 0;         // cost of vanilla max -> +1 (0 = read the game's own last cost at run time)
    double growth = 1.12;        // x per level past the vanilla cap
    double linear = .05;         // + this share of the base per level past the cap (keeps early post-cap steps meaningful)
    double statScale = 1.0;      // x the vanilla 12 -> 15 per-level stat gain
    static Leveling FromConfig(const nlohmann::json& config);
    // Runes to go from `level` to level + 1 (level >= vanillaMax); `lastVanillaCost` = the game's cost for 14 -> 15.
    int64_t CostFrom(int level, int64_t lastVanillaCost) const;
    // A stat at `level` from the hero's keyframes (level 12 and 15 values), past the cap.
    int StatAt(int level, int at12, int at15) const;
};

}  // namespace nbl::poopreign
