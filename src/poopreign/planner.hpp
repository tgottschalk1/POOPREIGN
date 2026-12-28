#pragma once
// POOPREIGN loop planner: everything one three-day cycle will contain, decided up front from the registry, the curves,
// the map context, the loop number and the run seed - a pure function (tests/poopreign_test.cpp), applied to the game
// by the expedition integration (src/poopreign/game.*).
//
// Map context (data/poopreign/map_m60.json, tools/poopreign/export_vanilla.py): the expedition map's attach points with
// their type and the small-base pieces (tiles / encounter pieces + variations) the game itself places at each one.
// Encounter selection never moves geometry: a POI keeps its tile and gets a new enemy set valid for that tile, a field
// boss slot gets any field boss piece the game accepts there; registry (DLL-spawned) entries go wherever their
// `locations` allow. Custom POIs / maps later only add attach points or pieces to this context.
#include <cstdint>
#include <filesystem>
#include <map>
#include <optional>
#include <string>
#include <vector>
#include <nlohmann/json.hpp>
#include "poopreign/content.hpp"
#include "poopreign/curves.hpp"

namespace nbl::poopreign {

struct AttachPoint {
    int id = 0;
    std::vector<int> aliases;  // the same physical spot in the map's other variants (DLC map: id + 2000)
    std::string name, type;  // type: night_boss, field_boss, castle_basement, major_base, minor_base, evergaol, night_horde, ...
    float pos[3] = {0, 0, 0};
    int area = 0, gridX = 0, gridZ = 0;
    std::map<int, std::vector<int>> pieces;  // small-base map id -> variations the vanilla game places here
};

struct MapContext {
    std::vector<AttachPoint> points;
    const AttachPoint* Find(int id) const;
    std::vector<const AttachPoint*> OfType(const std::string& type) const;
    static MapContext Load(const std::filesystem::path& file, std::vector<std::string>* errors = nullptr);
};

struct Pick {
    std::string entry;   // registry entry id ("" = nothing picked)
    int attach = -1;     // attach point (field bosses, POIs, hordes, extra groups)
    int piece = -1;      // the tile it belongs to (POI variations) / the piece it places
    int count = 1;       // actors per DLL-spawned group after enemy_quantity
    bool elite = false;
    bool extra = false;  // not a vanilla slot: the DLL spawns it
    nlohmann::json ToJson() const;
    static Pick FromJson(const nlohmann::json& j);
};

struct LoopPlan {
    int loop = 1;
    uint64_t seed = 0;
    Pick nightlord, night1, night2;
    std::vector<Pick> fieldBosses;   // every vanilla field boss slot (the map pattern decides which are active), then extras
    std::vector<Pick> poi;           // per (attach, tile): the enemy variation
    std::vector<Pick> poiExtra;      // DLL-spawned groups added to POIs
    std::vector<Pick> hordes;        // vanilla night horde slots
    float roamingInterval = 0, groupScale = 1, eliteChance = 0, statScale = 1, targetDifficulty = 0;
    int roamingMaxActive = 0;
    nlohmann::json ToJson() const;
    static LoopPlan FromJson(const nlohmann::json& j);
};

struct PlanOptions {
    bool avoidSameNightBoss = true;   // Night 2 never repeats Night 1's boss (the only link between the two picks)
    float repeatPenalty = .25f;       // weight factor for the previous loop's pick of the same pool
    float duplicatePenalty = .15f;    // within a loop: weight factor for a field boss / group already placed
    bool allowVanilla = false;
    std::string forcedNight1, forcedNight2;
    static PlanOptions FromConfig(const nlohmann::json& config);
};

LoopPlan PlanLoop(const Registry& reg, const Curves& curves, const MapContext& map, const PlanOptions& opt, int loop,
                  uint64_t runSeed, const LoopPlan* previous = nullptr);

}  // namespace nbl::poopreign
