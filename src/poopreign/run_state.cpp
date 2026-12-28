#include "poopreign/run_state.hpp"

#include <algorithm>
#include <cmath>
#include <fstream>

namespace nbl::poopreign {

namespace {
constexpr const char* kPhases[] = {"roundtable", "day1", "night1", "day2", "night2", "day3", "nightlord", "decision", "concluded"};
}

const char* PhaseName(Phase p) { return kPhases[int(p)]; }

Phase ParsePhase(const std::string& s) {
    for (int i = 0; i < int(std::size(kPhases)); ++i)
        if (s == kPhases[i]) return Phase(i);
    return Phase::Roundtable;
}

nlohmann::json RunState::ToJson() const {
    auto hist = nlohmann::json::array();
    for (const auto& h : history) hist.push_back({{"loop", h.loop}, {"nightlord", h.nightlord}, {"night1", h.night1}, {"night2", h.night2}, {"result", h.result}});
    auto pl = nlohmann::json::array();
    for (const auto& p : players) pl.push_back({{"slot", p.slot}, {"hero", p.hero}, {"level", p.level}, {"runes", p.runes}});
    return {{"version", version}, {"run_id", runId}, {"seed", seed}, {"loop", loop}, {"phase", PhaseName(phase)}, {"plan", plan.ToJson()},
            {"plan_applied", planApplied}, {"history", hist}, {"players", pl}};
}

RunState RunState::FromJson(const nlohmann::json& j) {
    RunState s;
    s.version = j.value("version", 1);
    s.runId = j.value("run_id", std::string());
    s.seed = j.value("seed", uint64_t(0));
    s.loop = std::max(1, j.value("loop", 1));
    s.phase = ParsePhase(j.value("phase", std::string("roundtable")));
    s.plan = LoopPlan::FromJson(j.value("plan", nlohmann::json::object()));
    s.planApplied = j.value("plan_applied", false);
    for (const auto& h : j.value("history", nlohmann::json::array()))
        s.history.push_back({h.value("loop", 0), h.value("nightlord", std::string()), h.value("night1", std::string()),
                             h.value("night2", std::string()), h.value("result", std::string())});
    for (const auto& p : j.value("players", nlohmann::json::array()))
        s.players.push_back({p.value("slot", std::string()), p.value("hero", -1), p.value("level", 1), p.value("runes", int64_t(0))});
    return s;
}

bool RunState::Save(const std::filesystem::path& file, std::string* error) const {
    std::error_code ec;
    std::filesystem::create_directories(file.parent_path(), ec);
    const auto tmp = std::filesystem::path(file).concat(".tmp");
    {
        std::ofstream out(tmp, std::ios::trunc);
        if (!out) {
            if (error) *error = "cannot write " + tmp.string();
            return false;
        }
        out << ToJson().dump(1) << '\n';
    }
    std::filesystem::rename(tmp, file, ec);
    if (ec && error) *error = ec.message();
    return !ec;
}

std::optional<RunState> RunState::Load(const std::filesystem::path& file, std::string* error) {
    std::ifstream in(file);
    if (!in) return std::nullopt;
    try {
        return FromJson(nlohmann::json::parse(in));
    } catch (const std::exception& e) {
        if (error) *error = e.what();
        return std::nullopt;
    }
}

Leveling Leveling::FromConfig(const nlohmann::json& config) {
    Leveling l;
    const auto j = config.value("leveling", nlohmann::json::object());
    l.vanillaMax = j.value("vanilla_max", l.vanillaMax);
    l.maxLevel = j.value("max_level", l.maxLevel);
    const auto c = j.value("cost", nlohmann::json::object());
    l.baseCost = c.value("base", l.baseCost);
    l.growth = c.value("growth", l.growth);
    l.linear = c.value("linear", l.linear);
    l.statScale = j.value("stat_scale", l.statScale);
    return l;
}

int64_t Leveling::CostFrom(int level, int64_t lastVanillaCost) const {
    const int k = std::max(0, level - vanillaMax);
    const double base = baseCost > 0 ? baseCost : double(std::max<int64_t>(1, lastVanillaCost)) * growth;
    const double cost = base * std::pow(growth, k) * (1 + linear * k);
    return int64_t(std::min(cost, 9.0e15));
}

int Leveling::StatAt(int level, int at12, int at15) const {
    if (level <= vanillaMax) return at15;
    const double perLevel = double(at15 - at12) / 3.0 * statScale;
    return at15 + int(std::floor(perLevel * (level - vanillaMax)));
}

}  // namespace nbl::poopreign
