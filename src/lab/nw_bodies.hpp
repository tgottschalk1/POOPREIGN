#pragma once
// How tall and thick every enemy is (data/nightwatch_bodies.json, tools/nightwatch/data/make_bodies.py), for shots and blasts.
#include <algorithm>
#include <filesystem>
#include <fstream>
#include <string>
#include <unordered_map>
#include <nlohmann/json.hpp>

namespace nbl::lab::nw_bodies {
struct Size { float height = 2.4f, radius = 0.9f; };  // without data: the bowguns' estimate
inline std::unordered_map<int, Size> g_sizes;
inline void Load(const std::filesystem::path& root) {  // game thread
    if (!g_sizes.empty()) return;
    std::ifstream f(root / "data/nightwatch_bodies.json");
    const auto j = nlohmann::json::parse(f, nullptr, false);
    if (!j.is_object()) return;
    for (const auto& [k, v] : j.items())  // a little wider than the capsule: arms and weapons count, small ones stay hittable
        g_sizes[std::stoi(k)] = {std::clamp(v.at(0).get<float>(), 1.2f, 40.f), std::clamp(v.at(1).get<float>() * 1.25f, 0.65f, 15.f)};
}
inline Size Of(int npcParam) {
    const auto it = g_sizes.find(npcParam);
    return it == g_sizes.end() ? Size{} : it->second;
}
}  // namespace nbl::lab::nw_bodies
