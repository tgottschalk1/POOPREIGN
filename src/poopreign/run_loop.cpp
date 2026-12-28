#include "poopreign/run_loop.hpp"

#include <algorithm>
#include <cmath>
#include <fstream>
#include <nlohmann/json.hpp>
#include "poopreign/selector.hpp"

namespace nbl::poopreign::loop {

int Config::TopTier() const {
    int top = 1;
    for (const auto& n : pool) top = std::max(top, n.tier);
    return top;
}

const Nightlord* Config::Find(int row) const {
    for (const auto& n : pool) if (n.row == row) return &n;
    return nullptr;
}

Config Config::FromJson(const nlohmann::json& root) {
    Config c;
    if (!root.is_object() || !root.contains("loop")) return c;
    const auto& j = root["loop"];
    c.enabled = j.value("enabled", false);
    for (const auto& n : j.value("nightlords", nlohmann::json::array()))
        c.pool.push_back({n.at("menu_row").get<int>(), n.value("name", std::string()), std::max(1, n.value("tier", 1))});
    c.greatHollow = j.value("great_hollow_rows", c.greatHollow);
    c.limveldFromLoop = j.value("limveld_from_loop", c.limveldFromLoop);
    const auto m = j.value("secret_menu", nlohmann::json::object());
    c.hiddenFlag = m.value("hidden_unlock_flag", c.hiddenFlag);
    c.textId = m.value("anonymous_text_id", c.textId);
    c.iconId = m.value("anonymous_icon_id", c.iconId);
    c.largeIconId = m.value("anonymous_large_icon_id", c.largeIconId);
    c.backgroundId = m.value("anonymous_background_id", c.backgroundId);
    const auto s = j.value("enemy_scaling", nlohmann::json::object());
    auto& d = c.scaling;
    d.fromLoop = s.value("from_loop", d.fromLoop);
    d.hpCommon = s.value("hp_exponent_common", d.hpCommon);
    d.hpBoss = s.value("hp_exponent_boss", d.hpBoss);
    d.damage = s.value("damage_exponent", d.damage);
    d.bossMinHp = s.value("boss_min_hp", d.bossMinHp);
    d.hpBase = s.value("hp_effect_base", d.hpBase);
    d.hpSteps = s.value("hp_steps", d.hpSteps);
    d.damageBase = s.value("damage_effect_base", d.damageBase);
    d.damageSteps = s.value("damage_steps", d.damageSteps);
    d.step = std::max(1.001, s.value("step", d.step));
    if (c.pool.empty()) c.enabled = false;
    return c;
}

nlohmann::json State::ToJson() const {
    auto past = nlohmann::json::array();
    for (const auto& p : history) past.push_back({{"loop", p.loop}, {"nightlord", p.nightlord}, {"result", p.result}});
    return {{"version", 1}, {"seed", seed}, {"loop", loop}, {"nightlord", nightlord}, {"previous", previous},
            {"stage", stage == Stage::Won ? "won" : stage == Stage::Expedition ? "expedition" : "hold"}, {"carry", carry}, {"history", past},
            {"items", items}};
}

State State::FromJson(const nlohmann::json& j) {
    State s;
    s.seed = j.value("seed", uint64_t(0));
    s.loop = std::max(1, j.value("loop", 1));
    s.nightlord = j.value("nightlord", -1);
    s.previous = j.value("previous", -1);
    const auto stage = j.value("stage", std::string("hold"));
    s.stage = stage == "won" ? Stage::Won : stage == "expedition" ? Stage::Expedition : Stage::Hold;
    s.carry = j.value("carry", false);
    if (j.contains("items")) s.items = j.at("items");
    for (const auto& p : j.value("history", nlohmann::json::array()))
        s.history.push_back({p.value("loop", 0), p.value("nightlord", -1), p.value("result", std::string())});
    return s;
}

bool State::Save(const std::filesystem::path& file) const {
    std::error_code ec;
    std::filesystem::create_directories(file.parent_path(), ec);
    auto tmp = file;
    tmp += ".tmp";
    {
        std::ofstream out(tmp, std::ios::binary | std::ios::trunc);
        out << ToJson().dump(1);
        if (!out.good()) return false;
    }
    std::filesystem::rename(tmp, file, ec);
    return !ec;
}

std::optional<State> State::Load(const std::filesystem::path& file) {
    std::ifstream in(file, std::ios::binary);
    if (!in) return {};
    const auto j = nlohmann::json::parse(in, nullptr, false);
    if (!j.is_object()) return {};
    try {
        return FromJson(j);
    } catch (const nlohmann::json::exception&) {
        return {};
    }
}

std::vector<int> Candidates(const Config& c, int loop, int previous) {
    const int top = c.TopTier();
    std::vector<int> out;
    // an empty or used-up tier falls back to the next easier one, so there is always an answer
    for (int tier = std::min(std::max(1, loop), top); tier >= 1 && out.empty(); --tier)
        for (const auto& n : c.pool)
            if (n.row != previous && (n.tier == tier || (loop > top && n.tier == tier - 1))) out.push_back(n.row);
    if (out.empty()) for (const auto& n : c.pool) if (n.row != previous || c.pool.size() == 1) out.push_back(n.row);
    return out;
}

int PickNightlord(const Config& c, uint64_t seed, int loop, int previous) {
    const auto list = Candidates(c, loop, previous);
    if (list.empty()) return -1;
    Rng rng(seed, loop, "endless.nightlord");
    return list[size_t(rng.Below(int(list.size())))];
}

State NewRun(const Config& c, uint64_t seed) {
    State s;
    s.seed = seed;
    s.nightlord = PickNightlord(c, seed, 1, -1);
    return s;
}

bool Embarked(State& s) {
    if (s.stage != Stage::Hold) return false;
    s.stage = Stage::Expedition;
    s.carry = false;  // the landing resets are behind us: a defeat now wipes normally
    return true;
}

bool Victory(State& s) {
    if (s.stage != Stage::Expedition) return false;
    s.stage = Stage::Won;
    s.carry = true;
    return true;
}

namespace {
bool Restart(const Config& c, State& s, uint64_t newSeed, const char* result) {
    auto history = std::move(s.history);
    history.push_back({s.loop, s.nightlord, result});
    if (history.size() > 200) history.erase(history.begin(), history.end() - 200);
    s = NewRun(c, newSeed);
    s.history = std::move(history);
    return true;
}
}  // namespace

bool Defeat(const Config& c, State& s, uint64_t newSeed, const char* result) {
    return s.stage == Stage::Expedition && Restart(c, s, newSeed, result);
}

bool ReturnToHold(const Config& c, State& s, bool sameProcess, uint64_t newSeed) {
    if (s.stage == Stage::Won && s.carry) {
        s.history.push_back({s.loop, s.nightlord, "cleared"});
        s.previous = s.nightlord;
        ++s.loop;
        s.nightlord = PickNightlord(c, s.seed, s.loop, s.previous);
        s.stage = Stage::Hold;
        return true;
    }
    if (s.stage == Stage::Expedition) {
        if (!sameProcess) {  // the game closed or crashed mid-expedition: same loop, same Nightlord, character as saved
            s.stage = Stage::Hold;
            return s.carry = true;
        }
        Restart(c, s, newSeed, "abandoned");
        return false;
    }
    return s.carry;
}

bool EndRun(const Config& c, State& s, uint64_t newSeed) {
    if (s.stage == Stage::Expedition) return false;  // quitting the expedition is the way out there
    return Restart(c, s, newSeed, s.stage == Stage::Won ? "ended after a win" : "ended in the Hold");
}

Boost BoostFor(const Scaling& s, int loop, double coefficient, int baseMaxHp) {
    Boost b;
    if (loop < s.fromLoop || coefficient <= 1 || baseMaxHp <= 1) return b;
    const auto step = [&](double exponent, int limit) {
        return std::clamp(int(std::lround(exponent * std::log(coefficient) / std::log(s.step))), 0, limit);
    };
    const int hp = step(baseMaxHp >= s.bossMinHp ? s.hpBoss : s.hpCommon, s.hpSteps), damage = step(s.damage, s.damageSteps);
    if (hp) b.hpEffect = s.hpBase + hp, b.hp = std::pow(s.step, hp);
    if (damage) b.damageEffect = s.damageBase + damage, b.damage = std::pow(s.step, damage);
    return b;
}

}  // namespace nbl::poopreign::loop
