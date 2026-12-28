// POOPREIGN selection engine checks (CTest "poopreign"): PoopreignTests <repo root>
//   - the shipped data loads (vanilla pools, examples, overrides, curves, map context) without errors
//   - plans are deterministic per seed; Night 1 / Night 2 / Nightlord draw from independent streams
//   - every vanilla pick is one the game itself places at that attach point (field boss pieces, POI tile variations)
//   - harder loops pick harder entries on average, easy entries stay possible late, budgets are never passed
//   - the post-cap rune cost keeps growing; run state round-trips through JSON
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <format>
#include <map>
#include <set>
#include <string>
#include "poopreign/content.hpp"
#include "poopreign/curves.hpp"
#include "poopreign/planner.hpp"
#include "poopreign/run_state.hpp"
#include "poopreign/selector.hpp"
#include "poopreign/director.hpp"
#include "poopreign/encounter_tracking.hpp"

using namespace nbl::poopreign;
namespace fs = std::filesystem;

namespace {
int failures = 0;
void Check(bool ok, const std::string& what) {
    if (!ok) {
        ++failures;
        std::printf("FAIL %s\n", what.c_str());
    }
}

// A synthetic field boss pool rated 1..10 (the vanilla ratings are still placeholders) on the real map
Registry Synthetic() {
    Registry r;
    auto list = nlohmann::json::array();
    for (int d = 1; d <= 10; ++d)
        for (int k = 0; k < 3; ++k)
            list.push_back({{"id", "t." + std::to_string(d) + "." + std::to_string(k)}, {"pools", {"field_boss", "night1", "night2", "nightlord"}},
                            {"difficulty", d}, {"spawn", {{"type", "registry"}, {"actors", {{{"id", "x"}}}}}}});
    r.LoadJson({{"entries", list}}, "synthetic");
    return r;
}
}  // namespace

int main(int argc, char** argv) {
    std::setvbuf(stdout, nullptr, _IONBF, 0);
    const fs::path root = argc > 1 ? fs::path(argv[1]) : fs::current_path();
    const fs::path data = root / "data/poopreign";
    Registry reg;
    reg.LoadDir(data / "pools");
    for (const auto& e : reg.Errors()) std::printf("registry: %s\n", e.c_str());
    Check(reg.Errors().empty(), "pools load without errors");
    const Curves curves = Curves::LoadFiles(data);
    for (const auto& e : curves.errors) std::printf("curves: %s\n", e.c_str());
    Check(curves.errors.empty(), "curves load");
    std::vector<std::string> mapErrors;
    const MapContext map = MapContext::Load(data / "map_m60.json", &mapErrors);
    Check(mapErrors.empty() && !map.points.empty(), "map context loads");
    for (const Pool p : kPools)
        if (p != Pool::CustomNightlord) Check(!reg.InPool(p).empty(), std::string("pool ") + PoolName(p) + " has entries");
    Check(reg.InPool(Pool::CustomNightlord).empty(), "custom final pool remains disabled until a native package is installed");
    Check(reg.Find("authored.night2.pillager_raid") && reg.Find("authored.night2.pillager_raid")->InPool(Pool::Night2), "compiler boss role preserves demoted Night 2 destination");
    Check(reg.Find("authored.poi.demon_ruins") && reg.Find("authored.poi.demon_ruins")->InPool(Pool::Poi) && !reg.Find("authored.poi.demon_ruins")->InPool(Pool::CustomNightlord), "rare Demon Ruins remains POI only");
    const PlanOptions opt;

    // Owner's 20:55 session: Harmonia selected Great Hollow; the first landing
    // census skipped Day 1 and replaced its day-event NPC with Wither.
    {
        for (uint64_t seed : {uint64_t(7727350530692276892ull), uint64_t(1), uint64_t(99), uint64_t(1234)})
            for (int loop : {1, 2, 8}) {
                const auto plan = PlanLoop(reg, curves, map, opt, loop, seed);
                const auto* lord = reg.Find(plan.nightlord.entry);
                Check(lord && lord->spawnType == "nightlord" && LimveldNightlordRow(lord->menuRow), "Nightlord remains a Limveld expedition");
            }
        for (int row : {8, 9, 18, 100, 19, -1}) Check(!LimveldNightlordRow(row), "DLC/random/unknown expedition rejected");
        for (int row : {0, 7, 10, 16}) Check(LimveldNightlordRow(row), "base/Everdark expedition retained");
        for (const auto& point : map.points) Check(!point.name.starts_with("[Great Hollow]"), "map planner excludes Great Hollow attach points");
        const auto amendments = nlohmann::json::parse(std::ifstream(data / "limveld_amendments.json"));
        std::set<int> disabled;
        for (const auto& row : amendments.at("rows")) {
            Check(row.at("amend_existing") == true && row.at("param") == "MapPatternSet" &&
                  row.at("set").at("weight") == 0 && row.at("set").at("chaosMatchWeight") == 0,
                  "installed map fix disables ordinary AND chaos Great Hollow selection");
            disabled.insert(row.at("id").get<int>());
        }
        for (int row = 1004; row <= 1094; row += 10) Check(disabled.count(row) && GreatHollowPattern(row), "all Great Hollow variants patched");
        Check(disabled.size() == 10 && !GreatHollowPattern(1000) && !GreatHollowPattern(1085), "other map variants preserved");
    }
    {
        ExpeditionTracker track;
        Phase phase = track.Observe(4, Phase::Roundtable, {{11, 100, true}, {12, 100, false}});
        Check(phase == Phase::Day1 && track.LandingActor(11) && track.LandingActor(12), "first landing census seeds day events before counting bosses");
        phase = track.Observe(4, phase, {{11, 100, true}, {13, 100, true}});
        Check(phase == Phase::Day1 && track.LandingActor(13), "streaming day events stay excluded during landing grace");
        phase = track.Observe(100, phase, {{11, 100, true}, {13, 100, true}});
        Check(phase == Phase::Day1 && track.Ready(), "landing actors do not become night bosses when grace ends");
        phase = track.Observe(4, phase, {{11, 100, true}, {20, 100, false}});
        Check(phase == Phase::Day1, "distant night-class actors do not take over an arena");
        phase = track.Observe(4, phase, {{20, 100, true}});
        Check(phase == Phase::Night1 && track.Active(20), "fresh instance can start the real Night 1 after Day 1");
        phase = track.Observe(4, phase, {});
        Check(phase == Phase::Night1, "temporary absence is not boss death");
        phase = track.Observe(4, phase, {{20, 0, true}}, true, false);
        Check(phase == Phase::Night1, "held vanilla actor dying cannot skip the DLL encounter");
        phase = track.Observe(4, phase, {}, true, true);
        Check(phase == Phase::Day2, "Night 1 advances only after director victory");
        phase = track.Observe(4, phase, {{11, 100, true}});
        Check(phase == Phase::Day2, "landing day event cannot impersonate Night 2");
        phase = track.Observe(4, phase, {{30, 100, true}, {31, 100, true}});
        Check(phase == Phase::Night2, "Day 2 enters the real Night 2");
        phase = track.Observe(4, phase, {{30, 0, true}, {31, 50, true}});
        Check(phase == Phase::Night2, "paired native night waits for both bosses");
        phase = track.Observe(4, phase, {{31, 0, true}});
        Check(phase == Phase::Day3, "native Night 2 ends after confirmed deaths");
        track.Reset();
        Check(!track.Ready() && track.SinceLanding() < 0 && !track.LandingActor(11), "returning home resets the expedition baseline");
    }
    {
        WorldAwareness mob;
        Check(!mob.Update(.1f, 64, 0, 100, 30), "POI Bull idles 64 metres from player");
        Check(!mob.Update(.1f, 10, 20, 100, 30), "perception respects vertical separation");
        Check(!mob.Update(.1f, 20, 0, 100, 12), "world actor does not acquire at the old 30 metre radius");
        Check(!mob.Update(.1f, 10, 0, 100, 12,false,-1.f), "facing away does not acquire a player behind the actor");
        Check(!mob.Update(.1f, 10, 6, 100, 12), "upper-floor enemies do not acquire through vertical separation");
        Check(!mob.Update(.1f, 10, 0, 100, 12), "sight requires a brief observation rather than an instant edge trigger");
        Check(mob.Update(.2f, 10, 0, 100, 12), "world actor acquires a nearby visible-direction player");
        Check(mob.Update(.1f, 18, 0, 100, 12), "aggro has short hysteresis past acquisition range");
        Check(!mob.Update(11, 100, 0, 100, 30), "world actor forgets a sustained escape");
        Check(mob.Update(.1f, 100, 0, 90, 30), "distant damage wakes a world actor");
        WorldAwareness poi;
        Check(!poi.Update(.1f, 7, 6, 100, 12, false, -1.f, true), "POI boss respects floor separation");
        Check(poi.Update(.1f, 7, 0, 100, 12, false, -1.f, true), "nearby POI boss wakes even when facing away");
        WorldAwareness night;
        Check(night.Update(.1f, 100, 0, 100, 30, true), "real night encounter retains arena aggression");
        Check(!night.Update(.1f, 10, 0, 0, 30, true), "death is not treated as active targeting");
    }

    // determinism + shape
    const LoopPlan a = PlanLoop(reg, curves, map, opt, 1, 1234), b = PlanLoop(reg, curves, map, opt, 1, 1234);
    Check(a.ToJson() == b.ToJson(), "same seed, same plan");
    Check(!a.nightlord.entry.empty() && !a.night1.entry.empty() && !a.night2.entry.empty(), "nightlord / night 1 / night 2 picked");
    Check(a.night1.entry != a.night2.entry, "night 2 avoids night 1's boss");
    Check(PlanLoop(reg, curves, map, opt, 1, 99).ToJson() != a.ToJson(), "another seed, another plan");
    Check(LoopPlan::FromJson(a.ToJson()).ToJson() == a.ToJson(), "plan JSON round trip");

    // compatibility: every vanilla pick is a piece / variation the game places at that attach point
    for (int loop = 1; loop <= 12; ++loop) {
        const LoopPlan p = PlanLoop(reg, curves, map, opt, loop, 777 + loop);
        for (const auto& f : p.fieldBosses) {
            const Entry* e = reg.Find(f.entry);
            const AttachPoint* at = map.Find(f.attach);
            Check(e && at, "field boss entry and slot exist");
            if (e && at && e->spawnType == "vanilla_piece") Check(at->pieces.count(e->smallBaseMap) > 0, "field boss piece valid at " + at->name);
            if (e && at) Check(e->AllowedAt(at->type), "field boss allowed at its slot type");
        }
        for (const auto& q : p.poi) {
            const Entry* e = reg.Find(q.entry);
            const AttachPoint* at = map.Find(q.attach);
            if (!e || !at) { Check(false, "poi entry and attach exist"); continue; }
            const auto it = at->pieces.find(q.piece);
            Check(it != at->pieces.end() && e->smallBaseMap == q.piece &&
                      std::find(it->second.begin(), it->second.end(), e->variation) != it->second.end(),
                  "poi variation valid for its tile");
        }
        Check(int(std::count_if(p.fieldBosses.begin(), p.fieldBosses.end(), [](const Pick& f) { return f.extra; })) <= curves.performance.maxFieldBosses,
              "extra field boss budget");
        Check(p.roamingMaxActive <= curves.performance.maxRoamingGroups, "roaming budget");
        Check(!p.poi.empty() && !p.hordes.empty(), "poi and horde picks exist");
    }

    // independence: Night 2's pick does not depend on Night 1's pool (with the no-repeat rule off)
    {
        PlanOptions loose;
        loose.avoidSameNightBoss = false;
        Registry noNight1 = reg;
        auto off = nlohmann::json::array();
        for (const Entry* e : reg.InPool(Pool::Night1))
            if (!e->InPool(Pool::Night2)) off.push_back({{"id", e->id}, {"enabled", false}});
        noNight1.LoadJson({{"entries", off}}, "test-overrides");
        int same = 0;
        for (uint64_t s = 1; s <= 50; ++s)
            same += PlanLoop(reg, curves, map, loose, 1, s).night2.entry == PlanLoop(noNight1, curves, map, loose, 1, s).night2.entry;
        Check(same == 50, "night 2 is independent of night 1 (" + std::to_string(same) + "/50)");
    }

    // difficulty trend on a rated pool: later loops centre on harder entries, easy ones stay possible
    {
        const Registry syn = Synthetic();
        auto meanAt = [&](int loop, int* easy) {
            double sum = 0;
            int n = 0;
            for (uint64_t s = 1; s <= 400; ++s) {
                const LoopPlan p = PlanLoop(syn, curves, map, opt, loop, s);
                for (const auto& f : p.fieldBosses) {
                    const float d = syn.Find(f.entry)->difficulty;
                    sum += d, ++n;
                    if (easy && d <= 2) ++*easy;
                }
            }
            return n ? sum / n : 0;
        };
        int easyLate = 0;
        const double m1 = meanAt(1, nullptr), m3 = meanAt(3, nullptr), m6 = meanAt(6, nullptr), m12 = meanAt(12, &easyLate);
        std::printf("mean field boss rating by loop: 1 %.2f  3 %.2f  6 %.2f  12 %.2f (easy picks at loop 12: %d)\n", m1, m3, m6, m12, easyLate);
        Check(m1 < m3 && m3 < m6 && m6 < m12, "harder loops pick harder entries");
        Check(easyLate > 0, "easy entries remain possible in late loops");
    }

    // curves: interpolation and soft extrapolation
    {
        Curve c = Curve::Parse({{"points", {{1, 0}, {3, 2}}}, {"after", "soft"}, {"max", 4}});
        Check(std::fabs(c.Eval(2) - 1) < 1e-4f, "curve interpolates");
        Check(c.Eval(20) < 4 && c.Eval(20) > c.Eval(5), "soft curve rises toward its max");
    }

    // leveling past 15: every further level costs more than the one before, by more each time
    {
        const Leveling lv;
        std::vector<int64_t> cost;
        for (int l = 15; l < 60; ++l) cost.push_back(lv.CostFrom(l, 50000));
        bool grows = cost[0] > 50000, accelerates = true;
        for (size_t i = 1; i < cost.size(); ++i) {
            grows &= cost[i] > cost[i - 1];
            if (i > 1) accelerates &= cost[i] - cost[i - 1] >= cost[i - 1] - cost[i - 2];
        }
        Check(grows && accelerates, "post-cap rune cost grows progressively");
        Check(lv.StatAt(18, 46, 52) == 58, "stats keep the 12 -> 15 slope");
    }

    // run state round trip
    {
        RunState s;
        s.runId = "test";
        s.seed = 42;
        s.loop = 3;
        s.phase = Phase::Night2;
        s.plan = a;
        s.history.push_back({1, "x", "y", "z", "continued"});
        s.players.push_back({"host", 2, 21, 1500});
        Check(RunState::FromJson(s.ToJson()).ToJson() == s.ToJson(), "run state round trip");
    }

    // difficulty-weighted selection of the real pools: exact probabilities per loop (the same Weigh() the planner uses)
    {
        std::string md = "# POOPREIGN selection probabilities\n\nGenerated by `PoopreignTests <repo> --distribution docs/POOPREIGN_DISTRIBUTIONS.md` "
                         "from the shipped pools and `data/poopreign/curves.json` (only enabled, IMPLEMENTED entries; exact probabilities).\n";
        for (const Pool pool : {Pool::Night1, Pool::Night2, Pool::FieldBoss, Pool::Poi, Pool::Roaming}) {
            std::vector<const Entry*> eligible;
            for (const Entry* e : reg.InPool(pool))
                if (e->EligibleInLoop(1)) eligible.push_back(e);
            for (const Entry* e : eligible) Check(e->status.empty() || e->status == "IMPLEMENTED", std::string("only IMPLEMENTED entries eligible: ") + e->id);
            if (eligible.empty()) continue;
            std::sort(eligible.begin(), eligible.end(), [](const Entry* a, const Entry* b) { return a->difficulty < b->difficulty; });
            const int loops[] = {1, 2, 3, 5, 8};
            md += std::string("\n## ") + PoolName(pool) + "\n\n| Entry | Rating |";
            for (const int l : loops) md += " Loop " + std::to_string(l) + " |";
            md += "\n|---|---|---|---|---|---|---|\n";
            std::map<std::string, std::map<int, double>> prob;
            std::map<int, double> mean;
            for (const int l : loops) {
                const auto weighed = Weigh(eligible, Bias::ForPool(curves, PoolName(pool), l));
                double total = 0;
                for (const auto& c : weighed) total += c.weight;
                for (const auto& c : weighed) prob[c.entry->id][l] = c.weight / total, mean[l] += c.entry->difficulty * c.weight / total;
            }
            for (const Entry* e : eligible) {
                md += "| " + e->name + " | " + std::format("{:g}", e->difficulty) + " |";
                for (const int l : loops) md += std::format(" {:.2f}% |", prob[e->id][l] * 100);
                md += "\n";
            }
            md += "| *mean rating* | |";
            for (const int l : loops) md += std::format(" {:.2f} |", mean[l]);
            md += "\n";
            const Entry* hardest = eligible.back();
            const Entry* easiest = eligible.front();
            Check(prob[hardest->id][1] > 0, std::string(PoolName(pool)) + ": the hardest eligible entry is possible on loop 1");
            Check(prob[easiest->id][8] > 0, std::string(PoolName(pool)) + ": the easiest entry stays possible on loop 8");
            Check(prob[hardest->id][8] >= prob[hardest->id][1], std::string(PoolName(pool)) + ": the hardest entry gets likelier");
            Check(mean[8] >= mean[1], std::string(PoolName(pool)) + ": later loops average harder picks");
        }
        // pools stay apart: nothing picked for night 1 comes from night 2 only, and the reverse
        std::set<std::string> n1, n2;
        for (uint64_t s = 1; s <= 300; ++s) {
            const LoopPlan p = PlanLoop(reg, curves, map, opt, 1 + int(s % 6), s);
            n1.insert(p.night1.entry), n2.insert(p.night2.entry);
            Check(reg.Find(p.night1.entry) && reg.Find(p.night1.entry)->InPool(Pool::Night1), "night 1 pick from the night 1 pool");
            Check(reg.Find(p.night2.entry) && reg.Find(p.night2.entry)->InPool(Pool::Night2), "night 2 pick from the night 2 pool");
        }
        Check(n1.size() > 2 && n2.size() > 1, "night picks vary between runs");
        std::printf("distinct picks over 300 runs: night 1 %zu, night 2 %zu\n", n1.size(), n2.size());
        if (argc > 3 && std::string(argv[2]) == "--distribution") {
            FILE* f = std::fopen(argv[3], "wb");
            if (f) std::fwrite(md.data(), 1, md.size(), f), std::fclose(f);
        }
    }

    // the encounter director against a simulated world: every spawn appears, everything alive dies each tick
    {
        // Historical recipes remain useful director fixtures, but are no
        // longer ordinary selectable Night/POI entries after the owner transfer.
        Registry directorReg = reg;
        const auto archived = nlohmann::json::parse(std::ifstream(data / "pools/encounters.json"));
        directorReg.LoadJson({{"entries", archived.value("transferred", nlohmann::json::array())}}, "archived design fixtures");
        struct Sim {
            std::vector<WorldActor> world;
            std::map<std::string, int> spawned;
            int ticks = 0;
            void Spawn(const SpawnOrder& o) {
                WorldActor a;
                a.group = o.group, a.id = o.id, a.hp = a.maxHp = 100;
                std::copy(o.at.begin(), o.at.end(), a.pos);
                world.push_back(a);
                ++spawned[o.id];
            }
            void KillAll() {
                for (auto& a : world) a.hp = 0;
            }
        };
        auto runToEnd = [&](const Entry& e, Sim& sim, int maxTicks, bool kill = true) {
            Director d;
            const std::string tag = d.Start(e, {0, 0, 0}, "night", 7);
            for (; sim.ticks < maxTicks && !d.Finished(tag); ++sim.ticks) {
                d.Tick(.5f, sim.world, directorReg, 1, [&](const SpawnOrder& o) { sim.Spawn(o); });
                if (kill) sim.KillAll();
            }
            return d.Finished(tag);
        };
        if (const Entry* doll = directorReg.Find("night.fat_cuck_nesting_doll")) {
            Sim sim;
            const bool done = runToEnd(*doll, sim, 200);
            Check(done && sim.spawned["ds1.asylum_demon"] == 1 && sim.spawned["ds1.stray_demon"] == 2 && sim.spawned["ds1.demon_firesage"] == 4,
                  std::format("Fat Cuck Nesting Doll: 1 Asylum -> 2 Stray -> 4 Firesage, 7 total, then victory (got {}/{}/{})",
                              sim.spawned["ds1.asylum_demon"], sim.spawned["ds1.stray_demon"], sim.spawned["ds1.demon_firesage"]));
        } else Check(false, "Fat Cuck Nesting Doll defined");
        if (const Entry* extreme = directorReg.Find("night.silly_goblin_extreme")) {
            Sim sim;
            const bool done = runToEnd(*extreme, sim, 4000);
            int others = 0;
            for (const auto& [id, n] : sim.spawned) others += id == "valheim.fuling" ? 0 : n;
            Check(done && sim.spawned["valheim.fuling"] == 500 && others > 0,
                  std::format("Silly Goblin EXTREME: 10 waves x 50 Fulings + intermission bosses (fulings {}, intermission actors {})",
                              sim.spawned["valheim.fuling"], others));
        } else Check(false, "Silly Goblin EXTREME defined");
        if (const Entry* ruins = directorReg.Find("group.demon_ruins")) {
            Sim sim;
            Director d;
            d.Start(*ruins, {0, 0, 0}, "poi", 1);
            d.Tick(.5f, sim.world, directorReg, 1, [&](const SpawnOrder& o) { sim.Spawn(o); });
            std::set<std::pair<int, int>> spots;
            for (const auto& a : sim.world) spots.insert({int(a.pos[0] * 10), int(a.pos[2] * 10)});
            Check(sim.spawned["ds1.taurus_demon"] == 50 && spots.size() == 50, "Demon Ruins: 50 Taurus Demons at once, none stacked");
            const auto bar = d.CurrentBar(sim.world);
            Check(bar && bar->name == "DEMON RUINS" && bar->maxHp == 5000, "Demon Ruins: one shared bar over all 50");
        } else Check(false, "Demon Ruins defined");
        // health_below: the second boss joins when the first falls under half its health
        {
            Registry r;
            r.LoadJson(nlohmann::json::parse(R"({"entries": [{"id": "t.join", "pools": ["night1"], "difficulty": 5, "spawn": {"type": "encounter",
                "stages": [{"actors": [{"id": "a"}], "trigger": "start"}, {"actors": [{"id": "b"}], "trigger": "health_below", "fraction": 0.5}]}}]})"), "t");
            Sim sim;
            Director d;
            d.Start(*r.Find("t.join"), {0, 0, 0}, "night", 1);
            auto tick = [&] { d.Tick(.5f, sim.world, r, 1, [&](const SpawnOrder& o) { sim.Spawn(o); }); };
            tick(), tick();
            Check(sim.spawned["b"] == 0, "health_below: not before the threshold");
            sim.world[0].hp = 40;
            tick();
            Check(sim.spawned["b"] == 1, "health_below: joins under half health");
        }
        // pre-boss waves come first; the boss only after they are cleared
        {
            Registry r;
            r.LoadJson(nlohmann::json::parse(R"({"entries": [{"id": "t.pre", "pools": ["night1"], "difficulty": 5, "spawn": {"type": "encounter",
                "stages": [{"actors": [{"id": "grunt", "count": 5}], "trigger": "start", "phase": "pre_boss"},
                           {"actors": [{"id": "boss"}], "trigger": "start", "phase": "main"}]}}]})"), "t");
            Sim sim;
            Director d;
            d.Start(*r.Find("t.pre"), {0, 0, 0}, "night", 1);
            auto tick = [&] { d.Tick(.5f, sim.world, r, 1, [&](const SpawnOrder& o) { sim.Spawn(o); }); };
            tick(), tick();
            Check(sim.spawned["grunt"] == 5 && sim.spawned["boss"] == 0, "pre-boss wave first, boss waits");
            sim.KillAll();
            tick();
            Check(sim.spawned["boss"] == 1, "boss after the pre-boss wave is cleared");
        }
    }

    std::printf(failures ? "%d FAILED\n" : "poopreign: all checks passed\n", failures);
    return failures ? 1 : 0;
}
