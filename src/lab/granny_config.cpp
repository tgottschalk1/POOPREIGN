#include "lab/granny_ai.hpp"

// GrannyConfig / LoadGranny: granny.json (tools/granny/build_granny.py) - linked by the DLL and the registry test.
#include <algorithm>
#include <filesystem>
#include <format>
#include <fstream>
#include <stdexcept>

namespace nbl::lab {

std::vector<std::wstring> GrannyConfig::Sounds(const std::string& role) const {
    std::vector<std::wstring> out;
    const auto& s = rules.value("sounds", nlohmann::json::object());
    if (s.contains(role))
        for (const auto& f : s.at(role)) out.push_back((std::filesystem::path(modRoot) / std::filesystem::path(f.get<std::string>())).wstring());
    return out;
}

float GrannyConfig::Num(const char* section, const char* key, float fallback) const {
    const auto& j = section ? rules.value(section, nlohmann::json::object()) : rules;
    return j.contains(key) && j.at(key).is_number() ? j.at(key).get<float>() : fallback;
}

std::shared_ptr<const GrannyConfig> LoadGranny(const std::string& path, const std::vector<AnimDef>& animations) {
    std::ifstream in(path);
    if (!in) throw std::runtime_error("cannot open " + path);
    auto cfg = std::make_shared<GrannyConfig>();
    cfg->rules = nlohmann::json::parse(in, nullptr, true, true);
    const auto& clips = cfg->rules.at("clips");
    auto clip = [&](const char* name) {
        const int id = clips.at(name).get<int>();
        if (std::none_of(animations.begin(), animations.end(), [id](const AnimDef& a) { return a.id == id; }))
            throw std::runtime_error(std::format("clip {} ({}) is not in animations.json", name, id));
        return id;
    };
    cfg->idle = clip("Idle");
    cfg->patrol = clip("Loco Patrol");
    cfg->chase = clip("Loco Chase");
    cfg->hit = clip("Hit");
    cfg->look = clip("Look");
    cfg->death = clip("Death");
    cfg->hitLength = cfg->rules.at("durations").value("Hit", 2.4f);
    cfg->hitTime = cfg->rules.value("hit_time", .63f);
    // bosses/<Game>/<Folder>/granny.json -> <root>/mod
    cfg->modRoot = (std::filesystem::path(path).parent_path().parent_path().parent_path().parent_path() / "mod").wstring();
    return cfg;
}

}  // namespace nbl::lab
