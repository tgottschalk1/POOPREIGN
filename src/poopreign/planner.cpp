#include "poopreign/planner.hpp"

#include <algorithm>
#include <cmath>
#include <fstream>
#include <set>
#include "poopreign/selector.hpp"
#include "poopreign/encounter_tracking.hpp"

namespace nbl::poopreign {

const AttachPoint* MapContext::Find(int id) const {
    for (const auto& p : points)
        if (p.id == id) return &p;
    return nullptr;
}

std::vector<const AttachPoint*> MapContext::OfType(const std::string& type) const {
    std::vector<const AttachPoint*> out;
    for (const auto& p : points)
        if (p.type == type) out.push_back(&p);
    return out;
}

MapContext MapContext::Load(const std::filesystem::path& file, std::vector<std::string>* errors) {
    MapContext m;
    std::ifstream in(file);
    if (!in) {
        if (errors) errors->push_back("missing " + file.string());
        return m;
    }
    try {
        const auto j = nlohmann::json::parse(in, nullptr, true, true);
        for (const auto& p : j.at("attach_points")) {
            AttachPoint a;
            a.id = p.at("id").get<int>();
            a.name = p.value("name", std::string());
            if (a.name.starts_with("[Great Hollow]")) continue;
            a.type = p.value("type", std::string("other"));
            a.aliases = p.value("aliases", std::vector<int>{});
            if (const auto pos = p.value("pos", std::vector<float>{}); pos.size() == 3) std::copy(pos.begin(), pos.end(), a.pos);
            a.area = p.value("area", 0);
            if (const auto g = p.value("grid", std::vector<int>{}); g.size() == 2) a.gridX = g[0], a.gridZ = g[1];
            const auto pieces = p.value("pieces", nlohmann::json::object());  // items() on a temporary dangles
            for (const auto& [k, v] : pieces.items()) a.pieces[std::stoi(k)] = v.get<std::vector<int>>();
            m.points.push_back(std::move(a));
        }
    } catch (const std::exception& e) {
        if (errors) errors->push_back(file.filename().string() + ": " + e.what());
    }
    return m;
}

nlohmann::json Pick::ToJson() const {
    nlohmann::json j{{"entry", entry}};
    if (attach >= 0) j["attach"] = attach;
    if (piece >= 0) j["piece"] = piece;
    if (count != 1) j["count"] = count;
    if (elite) j["elite"] = true;
    if (extra) j["extra"] = true;
    return j;
}

Pick Pick::FromJson(const nlohmann::json& j) {
    Pick p;
    p.entry = j.value("entry", std::string());
    p.attach = j.value("attach", -1);
    p.piece = j.value("piece", -1);
    p.count = j.value("count", 1);
    p.elite = j.value("elite", false);
    p.extra = j.value("extra", false);
    return p;
}

nlohmann::json LoopPlan::ToJson() const {
    auto list = [](const std::vector<Pick>& v) {
        auto a = nlohmann::json::array();
        for (const auto& p : v) a.push_back(p.ToJson());
        return a;
    };
    return {{"loop", loop}, {"seed", seed}, {"nightlord", nightlord.ToJson()}, {"night1", night1.ToJson()}, {"night2", night2.ToJson()},
            {"field_bosses", list(fieldBosses)}, {"poi", list(poi)}, {"poi_extra", list(poiExtra)}, {"hordes", list(hordes)},
            {"roaming", {{"interval_s", roamingInterval}, {"max_active", roamingMaxActive}, {"group_scale", groupScale}}},
            {"elite_chance", eliteChance}, {"stat_scale", statScale}, {"target_difficulty", targetDifficulty}};
}

LoopPlan LoopPlan::FromJson(const nlohmann::json& j) {
    LoopPlan p;
    auto list = [&](const char* key) {
        std::vector<Pick> v;
        for (const auto& x : j.value(key, nlohmann::json::array())) v.push_back(Pick::FromJson(x));
        return v;
    };
    p.loop = j.value("loop", 1);
    p.seed = j.value("seed", uint64_t(0));
    p.nightlord = Pick::FromJson(j.value("nightlord", nlohmann::json::object()));
    p.night1 = Pick::FromJson(j.value("night1", nlohmann::json::object()));
    p.night2 = Pick::FromJson(j.value("night2", nlohmann::json::object()));
    p.fieldBosses = list("field_bosses");
    p.poi = list("poi");
    p.poiExtra = list("poi_extra");
    p.hordes = list("hordes");
    const auto r = j.value("roaming", nlohmann::json::object());
    p.roamingInterval = r.value("interval_s", 0.f);
    p.roamingMaxActive = r.value("max_active", 0);
    p.groupScale = r.value("group_scale", 1.f);
    p.eliteChance = j.value("elite_chance", 0.f);
    p.statScale = j.value("stat_scale", 1.f);
    p.targetDifficulty = j.value("target_difficulty", 0.f);
    return p;
}

PlanOptions PlanOptions::FromConfig(const nlohmann::json& config) {
    PlanOptions o;
    const auto s = config.value("selection", nlohmann::json::object());
    o.avoidSameNightBoss = s.value("avoid_same_night_boss", o.avoidSameNightBoss);
    o.repeatPenalty = s.value("repeat_penalty", o.repeatPenalty);
    o.duplicatePenalty = s.value("duplicate_penalty", o.duplicatePenalty);
    o.allowVanilla = s.value("allow_vanilla", false);
    o.forcedNight1 = s.value("forced_night1", std::string());
    o.forcedNight2 = s.value("forced_night2", std::string());
    return o;
}

namespace {
struct Ctx {
    const Registry& reg;
    const Curves& curves;
    const PlanOptions& opt;
    Bias bias;  // the pool being picked (set before each pool by WithPool)
    int loop;
    uint64_t seed;
    float eliteChance;
};

std::vector<const Entry*> Eligible(const Ctx& c, Pool pool, const std::function<bool(const Entry&)>& extra = {}) {
    std::vector<const Entry*> out;
    for (const Entry* e : c.reg.InPool(pool))
        if (e->EligibleInLoop(c.loop) && (!extra || extra(*e))) out.push_back(e);
    return out;
}

void WithPool(Ctx& c, Pool pool) { c.bias = Bias::ForProgress(c.curves, PoolName(pool), c.loop, pool == Pool::Night2 ? 2 : 1); }

Pick Choose(const Ctx& c, Rng& rng, const std::vector<const Entry*>& eligible, const std::string& previous,
            const std::set<std::string>& used = {}, int attach = -1) {
    const auto weighed = Weigh(eligible, c.bias, [&](const Entry& e) {
        float f = 1;
        if (!previous.empty() && e.id == previous) f *= c.opt.repeatPenalty;
        if (used.count(e.id)) f *= c.opt.duplicatePenalty;
        return f;
    });
    Pick p;
    p.attach = attach;
    if (const Entry* e = PickWeighted(weighed, rng)) {
        p.entry = e->id;
        p.elite = e->eliteCapable && rng.Uniform() < c.eliteChance;
        if (e->spawnType == "registry") p.count = std::max(1, int(std::lround(e->ActorCount() * c.curves.Get("enemy_quantity", c.loop, 1.f))));
        else if (e->spawnType == "encounter") p.count = e->ActorCount();  // design encounters keep their exact counts
    }
    return p;
}
}  // namespace

LoopPlan PlanLoop(const Registry& reg, const Curves& curves, const MapContext& map, const PlanOptions& opt, int loop, uint64_t runSeed,
                  const LoopPlan* previous) {
    loop = std::max(1, loop);
    const auto& perf = curves.performance;
    Ctx c{reg, curves, opt, Bias::ForLoop(curves, loop), loop, runSeed,
          std::clamp(curves.Get("elite_chance", loop, 0.f), 0.f, 1.f)};
    LoopPlan plan;
    plan.loop = loop;
    plan.seed = runSeed;
    plan.targetDifficulty = c.bias.target;
    plan.eliteChance = c.eliteChance;
    plan.statScale = curves.Get("stat_scale", loop, 1.f);
    plan.groupScale = curves.Get("enemy_quantity", loop, 1.f);
    plan.roamingInterval = curves.Get("roaming_interval_s", loop, 240.f);
    plan.roamingMaxActive = std::clamp(int(std::lround(curves.Get("roaming_max_active", loop, 1.f))), 0, perf.maxRoamingGroups);
    auto prev = [&](const Pick LoopPlan::*m) { return previous ? (previous->*m).entry : std::string(); };

    // Nightlord: its own stream, never shown before the final encounter (the integration hides the menu)
    {
        Rng rng(runSeed, loop, "nightlord");
        WithPool(c, Pool::Nightlord);
        plan.nightlord = Choose(c, rng, Eligible(c, Pool::Nightlord, [](const Entry& e) {
            return e.spawnType == "nightlord" && LimveldNightlordRow(e.menuRow);
        }), prev(&LoopPlan::nightlord));
        plan.nightlord.elite = false;  // Everdark versions are their own entries
    }
    // Night 1 and Night 2: independent streams; Night 2 only avoids repeating Night 1's boss
    {
        Rng rng(runSeed, loop, "night1");
        WithPool(c, Pool::Night1);
        // Native MapPatternSet candidates are cached at boot. Only encounters
        // with a real live spawn adapter can promise a selected Night identity.
        const auto candidates = Eligible(c, Pool::Night1, [](const Entry& e) { return e.Spawnable(); });
        if (!opt.forcedNight1.empty()) {
            for (const Entry* e : candidates) if (e->id == opt.forcedNight1) plan.night1.entry = e->id;
        } else plan.night1 = Choose(c, rng, candidates, prev(&LoopPlan::night1));
    }
    {
        Rng rng(runSeed, loop, "night2");
        WithPool(c, Pool::Night2);
        const std::string n1 = plan.night1.entry;
        const auto candidates = Eligible(c, Pool::Night2, [&](const Entry& e) {
            return e.Spawnable() && (!opt.forcedNight2.empty() || !opt.avoidSameNightBoss || e.id != n1);
        });
        if (!opt.forcedNight2.empty()) {
            for (const Entry* e : candidates) if (e->id == opt.forcedNight2) plan.night2.entry = e->id;
        } else plan.night2 = Choose(c, rng, candidates, prev(&LoopPlan::night2));
    }
    // Field bosses: every slot the game can activate gets a planned boss (the map pattern picks which slots are active,
    // so the plan never depends on the pattern); `field_boss_extra` more spawn at empty spots (DLL-spawned entries only)
    {
        Rng rng(runSeed, loop, "field_boss");
        WithPool(c, Pool::FieldBoss);
        std::vector<const AttachPoint*> slots, spare;
        for (const auto& p : map.points) {
            if (p.type != "field_boss" && p.type != "castle_rooftop" && p.type != "castle_basement") continue;
            (p.pieces.empty() ? spare : slots).push_back(&p);
        }
        std::set<std::string> used;
        for (const auto* slot : slots) {
            const auto eligible = Eligible(c, Pool::FieldBoss, [&](const Entry& e) {
                if (!e.AllowedAt(slot->type)) return false;
                if (!opt.allowVanilla && !e.Spawnable()) return false;
                if (e.spawnType == "vanilla_piece") return slot->pieces.count(e.smallBaseMap) > 0;
                return e.Spawnable();
            });
            Pick p = Choose(c, rng, eligible, "", used, slot->id);
            if (p.entry.empty()) continue;
            used.insert(p.entry);
            plan.fieldBosses.push_back(p);
        }
        const int extra = std::clamp(int(std::lround(curves.Get("field_boss_extra", loop, 0.f))), 0, perf.maxFieldBosses);
        for (int k = 0, placed = 0; k < int(spare.size()) && placed < extra; ++k) {
            const auto eligible = Eligible(c, Pool::FieldBoss, [&](const Entry& e) { return e.Spawnable() && e.AllowedAt("field_boss"); });
            Pick p = Choose(c, rng, eligible, "", used, spare[size_t(k)]->id);
            if (p.entry.empty()) break;
            p.extra = true;
            used.insert(p.entry);
            plan.fieldBosses.push_back(p);
            ++placed;
        }
    }
    // POIs: every (attach point, tile) the game can generate gets an enemy set valid for that tile; extra DLL groups
    {
        Rng rng(runSeed, loop, "poi");
        WithPool(c, Pool::Poi);
        const int extra = std::clamp(int(std::lround(curves.Get("poi_extra_groups", loop, 0.f))), 0, perf.maxPoiExtraGroups);
        for (const auto& p : map.points) {
            if (p.type != "major_base" && p.type != "minor_base" && p.type != "evergaol") continue;
            for (const auto& [tile, variations] : p.pieces) {
                const auto eligible = Eligible(c, Pool::Poi, [&](const Entry& e) {
                    return e.spawnType == "vanilla_variation" && e.smallBaseMap == tile && e.AllowedAt(p.type) &&
                           std::find(variations.begin(), variations.end(), e.variation) != variations.end();
                });
                Pick pick = Choose(c, rng, eligible, "", {}, p.id);
                if (pick.entry.empty()) continue;
                pick.piece = tile;
                plan.poi.push_back(pick);
            }
            for (int k = 0; k < extra; ++k) {
                Pick pick = Choose(c, rng, Eligible(c, Pool::Poi, [&](const Entry& e) { return e.Spawnable() && e.AllowedAt(p.type); }),
                                   "", {}, p.id);
                if (pick.entry.empty()) break;
                pick.extra = true;
                plan.poiExtra.push_back(pick);
            }
        }
    }
    // Night hordes (vanilla roaming groups): each horde spot gets a horde piece the game places there
    {
        Rng rng(runSeed, loop, "hordes");
        WithPool(c, Pool::Roaming);
        for (const auto* p : map.OfType("night_horde")) {
            if (p->pieces.empty()) continue;
            const auto eligible = Eligible(c, Pool::Roaming, [&](const Entry& e) {
                return e.spawnType == "vanilla_piece" && p->pieces.count(e.smallBaseMap) > 0;
            });
            Pick pick = Choose(c, rng, eligible, "", {}, p->id);
            if (!pick.entry.empty()) plan.hordes.push_back(pick);
        }
    }
    return plan;
}

}  // namespace nbl::poopreign
