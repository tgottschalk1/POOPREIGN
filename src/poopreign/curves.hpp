#pragma once
// POOPREIGN loop scaling (data/poopreign/curves.json): one independent curve per scaling dimension, each a list of
// [loop, value] points with linear interpolation, an extrapolation rule past the last point (clamp / linear /
// soft: approaches `max` asymptotically) and optional min / max. Nothing is a single global multiplier.
//
// Curves the gamemode reads (missing ones fall back to the documented default):
//   target_difficulty   rating the selection centres on              (loop 1 easy -> late loops the hardest)
//   difficulty_spread   how wide around the target picks still land  (the bell's sigma, in rating points)
//   easy_floor          share of the bell weight every eligible entry keeps (easy encounters never vanish)
//   enemy_quantity      multiplier on DLL-spawned group sizes
//   poi_extra_groups    extra DLL-spawned groups per POI
//   roaming_interval_s  seconds between roaming group spawns
//   roaming_max_active  roaming groups alive at once
//   field_boss_extra    field bosses added beyond the map's own slots (DLL-spawned, at the empty field boss spots)
//   elite_chance        probability an elite-capable pick becomes elite (grows slowly, capped by its max)
//   stat_scale          optional flat HP / damage multiplier (default 1: harder loops come from harder picks)
// config.json "performance" holds the hard budgets (actors alive, roaming groups, field bosses) the curves never pass.
#include <filesystem>
#include <limits>
#include <map>
#include <string>
#include <utility>
#include <vector>
#include <nlohmann/json.hpp>

namespace nbl::poopreign {

struct Curve {
    std::vector<std::pair<float, float>> points;  // (loop, value), sorted by loop
    enum class After { Clamp, Linear, Soft } after = After::Clamp;
    float min = -std::numeric_limits<float>::infinity(), max = std::numeric_limits<float>::infinity();
    float Eval(float loop) const;
    static Curve Parse(const nlohmann::json& j);
};

struct Performance {  // hard budgets: difficulty keeps rising through selection once these are reached
    int maxDllActors = 24, maxRoamingGroups = 6, maxFieldBosses = 6, maxPoiExtraGroups = 2;  // maxFieldBosses: the extras
};

struct Curves {
    std::map<std::string, Curve> curves;
    Performance performance;
    std::vector<std::string> errors;
    float Get(const std::string& name, int loop, float fallback) const;
    void Load(const nlohmann::json& curvesDoc, const nlohmann::json& configDoc);
    static Curves LoadFiles(const std::filesystem::path& dataDir);
};

}  // namespace nbl::poopreign
