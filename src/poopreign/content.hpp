#pragma once
// POOPREIGN content registry: every enemy, boss, group, encounter and Nightlord the gamemode can pick, loaded from
// data/poopreign/pools/*.json (docs/POOPREIGN.md). One entry format for every pool; what an entry IS in the game comes
// from its `spawn` block:
//   nightlord          {"menu_row": NightBossMenuParam row}                       - pool nightlord
//   night_boss         {"modifier": vanilla night boss id (400-449, 11000+)}      - pools night1 / night2
//   vanilla_piece      {"small_base_map": SmallBaseMapVariationParam id}          - field bosses, night hordes
//   vanilla_variation  {"small_base_map": tile id, "variation": n}                - POI enemy sets (that tile only)
//   registry           {"actors": [{"id": registry id, "count": n, "offset": [x, z]}], "stages": [...]}
//                      - anything the DLL spawns itself (imported creatures, vanilla characters by NpcParam)
// Later files override earlier ones field by field when they reuse an id (pools/overrides.json is read last).
#include <filesystem>
#include <functional>
#include <optional>
#include <string>
#include <unordered_map>
#include <vector>
#include <nlohmann/json.hpp>

namespace nbl::poopreign {

// CustomNightlord is the owner's separate final-fight pool. Recognizing its
// identity does not implement the pending final-arena/menu/completion adapter.
enum class Pool { Nightlord, Night1, Night2, Poi, Roaming, FieldBoss, CustomNightlord };
inline constexpr Pool kPools[] = {Pool::Nightlord, Pool::Night1, Pool::Night2, Pool::Poi, Pool::Roaming, Pool::FieldBoss, Pool::CustomNightlord};
const char* PoolName(Pool p);
std::optional<Pool> ParsePool(const std::string& name);

struct Actor {           // one DLL-spawned character of a registry encounter
    std::string id;      // Boss Lab registry id (bosses/*/boss.json), e.g. "valheim.troll"
    int count = 1;
    bool required = true; // workbook objective; optional guards still spawn
    float offset[2] = {0, 0};  // x / z metres from the encounter's anchor
};
struct Branch {          // on_death: every death of `parent` spawns `spawn` (siblings keep fighting)
    std::string parent;
    std::vector<Actor> spawn;
};
struct Stage {           // a wave: actors that appear together; the next stage waits for the trigger
    std::vector<Actor> actors;
    // start | previous_cleared | health_below (the stage's `of` actor - default the first actor of the previous stage -
    // falls under `fraction` of its health) | delay
    std::string trigger = "start";
    float delay = 0, fraction = .5f;
    std::string of;
    std::string phase = "main";          // pre_boss | main
    std::vector<Branch> branches;        // death-triggered spawns
    int repeat = 1;                      // the same wave this many times, each after the previous is cleared
    std::string intermission;            // between repeats: one random eligible encounter of this kind ("boss_encounter")
    bool staggered = false;              // entrances one after another (spacing not given by the design: 3 s)
    std::string roster;                  // "every_boss": the whole boss roster in batches of `batch`
    int batch = 5;
};

struct Entry {
    std::string id, name, source;
    std::vector<Pool> pools;
    float difficulty = 5;           // the rating: drives selection, never stats (docs/POOPREIGN.md)
    bool ratedPlaceholder = false;  // "rating": "placeholder" - generated default awaiting the owner's rating
    float weight = 100;             // relative chance among equally fitting entries
    int minLoop = 1, maxLoop = 0;   // 0 = no maximum
    std::vector<std::string> locations;  // allowed attach point types (night_boss, field_boss, major_base, ...); empty = any
    std::string size;               // small / human / large / huge (arena requirements)
    std::vector<std::string> flags; // flying, needs_open_space, no_interior, ...
    bool enabled = true;
    // spawn
    std::string spawnType;          // nightlord | night_boss | vanilla_piece | vanilla_variation | registry
    int menuRow = -1, modifier = -1, smallBaseMap = -1, variation = -1, requiresPiece = -1;
    std::vector<Stage> stages;      // registry encounters (a single "actors" list is stage 1)
    bool eliteCapable = true;       // may be upgraded to an elite version (Deep of Night style)
    // design-workbook encounters (spawn.type "encounter"): status from tools/poopreign/build_encounters.py; only IMPLEMENTED
    // ones are enabled (every other status has zero selection probability)
    std::string category, status, healthBar;
    bool meta = false;                  // a gauntlet that runs other encounters (never picked as an intermission)
    nlohmann::json settings = nlohmann::json::object();
    std::string file;               // where it was defined (diagnostics)

    bool InPool(Pool p) const;
    bool AllowedAt(const std::string& locationType) const;
    bool EligibleInLoop(int loop) const {
        return enabled && (status.empty() || status == "IMPLEMENTED") && loop >= minLoop && (maxLoop <= 0 || loop <= maxLoop);
    }
    bool Spawnable() const { return spawnType == "registry" || spawnType == "encounter"; }  // the DLL spawns it
    int ActorCount() const;
};

class Registry {
public:
    // Every *.json under `dir` (sorted; overrides.json last). Problems are collected, not thrown: a bad entry is skipped.
    void LoadDir(const std::filesystem::path& dir);
    void LoadFile(const std::filesystem::path& file);
    void LoadJson(const nlohmann::json& doc, const std::string& origin);
    const std::vector<Entry>& Entries() const { return entries_; }
    const Entry* Find(const std::string& id) const;
    std::vector<const Entry*> InPool(Pool p) const;
    // Called once before planning, using the same loaded BossDef objects as the
    // spawn adapter. Generated status alone cannot certify installed content.
    std::vector<std::string> Restrict(const std::function<std::string(const Entry&)>& reason);
    const std::vector<std::string>& Errors() const { return errors_; }

private:
    std::vector<Entry> entries_;
    std::unordered_map<std::string, size_t> index_;
    std::vector<std::string> errors_;
};

}  // namespace nbl::poopreign
