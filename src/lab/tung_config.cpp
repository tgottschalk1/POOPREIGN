#include "lab/tung_ai.hpp"

// TungConfig / LoadTung: tung.json (tools/tung/build_tung.py) - linked by the DLL and the registry test.
#include <algorithm>
#include <filesystem>
#include <format>
#include <fstream>
#include <stdexcept>

namespace nbl::lab {

std::wstring TungConfig::Sound(const std::string& role) const {
    const auto& s = rules.value("sounds", nlohmann::json::object());
    return s.contains(role) ? (std::filesystem::path(modRoot) / std::filesystem::path(s.at(role).get<std::string>())).wstring() : std::wstring();
}

float TungConfig::Num(const char* section, const char* key, float fallback) const {
    const auto& j = section ? rules.value(section, nlohmann::json::object()) : rules;
    return j.contains(key) && j.at(key).is_number() ? j.at(key).get<float>() : fallback;
}

std::shared_ptr<const TungConfig> LoadTung(const std::string& path, const std::vector<AnimDef>& animations) {
    std::ifstream in(path);
    if (!in) throw std::runtime_error("cannot open " + path);
    auto cfg = std::make_shared<TungConfig>();
    cfg->rules = nlohmann::json::parse(in, nullptr, true, true);
    const auto& clips = cfg->rules.at("clips");
    auto clip = [&](const char* name) {
        const int id = clips.at(name).get<int>();
        if (std::none_of(animations.begin(), animations.end(), [id](const AnimDef& a) { return a.id == id; }))
            throw std::runtime_error(std::format("clip {} ({}) is not in animations.json", name, id));
        return id;
    };
    cfg->idle = clip("Idle");
    cfg->roam = clip("Loco Roam");
    cfg->chase = clip("Loco Chase");
    cfg->death = clip("Death");
    cfg->jumpscare = clip("Jumpscare");
    cfg->jumpscareLength = cfg->rules.at("durations").value("Jumpscare", 2.4f);
    // bosses/<Game>/<Folder>/tung.json -> <root>/mod
    cfg->modRoot = (std::filesystem::path(path).parent_path().parent_path().parent_path().parent_path() / "mod").wstring();
    return cfg;
}

}  // namespace nbl::lab
