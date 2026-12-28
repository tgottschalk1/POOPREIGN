// Invasions of the endless run: the real data file, a fake world, and a simulated 3 hour run.
//   RaidDirectorTests <repo root>
#include <cmath>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <map>
#include <set>
#include "poopreign/great_hollow_rule.hpp"
#include "poopreign/raid_director.hpp"

using namespace nbl::poopreign::raids;
using Json = nlohmann::json;
static int failures = 0;
static void Check(bool ok, const char* what) { if (!ok) ++failures, std::printf("FAIL %s\n", what); }

struct World {  // creates what is ordered after a second, kills units `life` seconds later
    struct Actor { Body b; double born = 0, age = 0; bool ship = false; };
    std::vector<Actor> actors;
    double life = 25;
    uint64_t next = 1;
    int peak = 0, ships = 0;
    std::map<std::string, int> spawned;
    void Step(double dt, Director& d) {
        for (auto& o : d.TakeOrders()) {
            Actor a;
            a.b = {o.group, o.id, 0, 0, true, o.at};
            a.ship = o.group.find(".ship") != std::string::npos;
            ships += a.ship;
            ++spawned[o.id];
            actors.push_back(a);
        }
        for (const auto& tag : d.TakeCancellations())
            std::erase_if(actors, [&](const Actor& a) { return a.b.group == tag || a.b.group.starts_with(tag + "."); });
        int live = 0;
        for (auto& a : actors) {
            a.age += dt;
            if (a.b.pending && a.age > 1) a.b.pending = false, a.b.actor = next++, a.b.hp = 100;
            if (!a.b.pending && !a.ship && a.age > life) a.b.hp = 0;
            live += a.b.pending || a.b.hp > 0;
        }
        peak = std::max(peak, live);
    }
    std::vector<Body> Bodies() const { std::vector<Body> out; for (const auto& a : actors) out.push_back(a.b); return out; }
};
static Context Day(double seconds, double k) {
    Context c;
    c.running = c.allowed = true;
    c.seconds = seconds, c.coefficient = k;
    c.ground = [](float, float) { return std::optional<float>(0.f); };
    return c;
}
static double Coefficient(double seconds, int loop) { return (1 + .045 * seconds / 60) * std::pow(1.15, loop - 1); }

int main(int argc, char** argv) {
    const std::filesystem::path root = argc > 1 ? argv[1] : ".";
    Json doc;
    std::ifstream(root / "data/poopreign/invasions_run.json") >> doc;

    {   // the map rule
        using nbl::poopreign::GreatHollowFrom;
        Check(GreatHollowFrom(true, false, true) == std::optional<bool>(true) && GreatHollowFrom(true, false, false) == std::optional<bool>(false), "Great Hollow flag decides once loaded");
        Check(!GreatHollowFrom(true, true, true) && !GreatHollowFrom(false, false, false) && !GreatHollowFrom(std::nullopt, false, false), "Great Hollow unknown while loading");
    }
    {   // nothing outside its conditions
        Director d(1);
        d.Configure(doc);
        World w;
        const auto quiet = [&](auto change, const char* what) {
            Context c = Day(5000, 14);
            change(c);
            for (int i = 0; i < 4000; ++i) d.Tick(.25, c, {});
            Check(d.Checks() == 0 && d.Started() == 0 && d.TakeOrders().empty(), what);
        };
        quiet([](Context& c) { c.running = false; }, "no invasion outside an expedition");
        quiet([](Context& c) { c.allowed = false; }, "no invasion at night, with others, or in the Great Hollow");
        quiet([](Context& c) { c.frozen = true; }, "no invasion while loading");
        quiet([](Context& c) { c.blocked = true; }, "a boss next to the player defers invasions");
        quiet([](Context& c) { c.otherBodies = 60; }, "no invasion without body budget");
    }
    {   // unsafe ground defers, then it starts; nightfall ends it without reward
        Director d(2);
        d.Configure(doc);
        World w;
        Context c = Day(9000, 14);
        c.ground = [](float, float) { return std::optional<float>(); };
        d.Force("pillagers");
        for (int i = 0; i < 80; ++i) d.Tick(.25, c, {});
        Check(d.Started() == 0, "no safe ground: nothing starts");
        c.ground = [](float, float) { return std::optional<float>(1.f); };
        for (int i = 0; i < 40; ++i) d.Tick(.25, c, w.Bodies()), w.Step(.25, d);
        Check(d.Started() >= 1 && !w.actors.empty(), "safe ground again: the same invasion starts");
        for (const auto& a : w.actors) Check(a.b.at[1] == 1.f, "bodies stand on the checked ground");
        c.allowed = false;
        d.Tick(.25, c, w.Bodies());
        w.Step(.25, d);
        Check(d.Active() == 0 && w.actors.empty() && d.TakeRewards().empty(), "nightfall ends invasions without a reward");
    }
    {   // the ship flies first, the squad falls later, reward once
        Director d(3);
        d.Configure(doc);
        World w;
        Context c = Day(600, 1.45);
        d.Force("automatons");
        double t = 0, ship = -1, drop = -1;
        int rewards = 0;
        for (; t < 90; t += .1) {
            d.Tick(.1, c, w.Bodies());
            w.Step(.1, d);
            for (const auto& a : w.actors) {
                if (a.ship && ship < 0) ship = t;
                if (!a.ship && drop < 0) drop = t;
            }
            for (const auto& r : d.TakeRewards()) ++rewards, Check(r.quality > .2 && r.quality < .5 && r.count == 1, "early reward is small");
        }
        Check(ship >= 0 && drop > ship + 6, "the squad comes out of the ship, not before it");
        Check(rewards == 1 && d.Completed() == 1 && d.Active() == 0, "one reward per beaten invasion");
        Check(w.ships == 1, "one ship at the start of a run");
    }
    {   // a ship that cannot be created: the squad still comes; a player who leaves gets nothing
        Director d(4);
        d.Configure(doc);
        Context c = Day(600, 2.6);
        d.Force("automatons");
        std::vector<Body> bodies;
        int units = 0;
        for (int i = 0; i < 400; ++i) {
            d.Tick(.1, c, bodies);
            for (const auto& o : d.TakeOrders()) {
                if (o.group.find(".ship") != std::string::npos) d.SpawnFailed(o.group);
                else ++units, bodies.push_back({o.group, o.id, uint64_t(units), 100, false, o.at}), Check(o.drop > 5, "squads fall from the ship's height");
            }
        }
        Check(units >= 3, "squads arrive although their ship failed");
        c.player = {500, 0, 0};
        for (int i = 0; i < 200; ++i) d.Tick(.1, c, bodies);
        Check(d.Active() == 0 && d.Completed() == 0, "leaving the fight ends it without a reward");
    }
    {   // tiers: what can come when
        Director d(5);
        d.Configure(doc);
        const auto seen = [&](const char* id, double k) {
            std::map<std::string, int> n;
            for (const auto& v : d.Invasions()) if (v.id == id)
                for (int i = 0; i < 400; ++i) {
                    const auto s = d.Build(v, k, int(d.Rules().bodyBudget.At(k)), Day(0, k));
                    std::map<int, int> load;
                    for (const auto& m : s.members) ++n[v.units[size_t(m.unit)].id], load[m.carrier] += v.units[size_t(m.unit)].slots;
                    if (v.byTransport) for (const auto& [ship, slots] : load) Check(slots <= v.transports[size_t(s.carriers[size_t(ship)])].capacity, "no ship is overloaded");
                    Check(int(s.members.size() + (v.byTransport ? s.carriers.size() : 0)) <= int(d.Rules().bodyBudget.At(k)), "squad within the body budget");
                    n["ships"] = std::max(n["ships"], int(s.carriers.size()));
                }
            return n;
        };
        auto a = seen("invasion.automatons", 1), b = seen("invasion.automatons", 2.4), c = seen("invasion.automatons", 3.6), e = seen("invasion.automatons", 9);
        Check(a["hd2.trooper"] && !a["hd2.devastator"] && !a["hd2.hulk"], "start: troopers only");
        Check(b["hd2.devastator"] && b["hd2.berserker"] && !b["hd2.hulk"] && !b["hd2.annihilator_tank"], "then devastators and berserkers");
        Check(c["hd2.hulk"] && c["hd2.annihilator_tank"] && !c["hd2.war_strider"], "then hulks and tanks");
        Check(e["hd2.war_strider"] && e["hd2.factory_strider"], "late: striders");
        Check(a["ships"] == 1 && b["ships"] == 2 && c["ships"] == 3 && e["ships"] >= 4, "more ships over time");
        auto p = seen("invasion.pillagers", 1), q = seen("invasion.pillagers", 2.3), r = seen("invasion.pillagers", 5);
        Check(p["minecraft.pillager"] && p["minecraft.vindicator"] && !p["minecraft.evoker"] && !p["minecraft.ravager"], "raid start: pillagers and vindicators");
        Check(q["minecraft.evoker"] && !q["minecraft.ravager"], "raid later: evokers");
        Check(r["minecraft.ravager"] > 0, "raid late: ravagers");
        std::set<std::string> all;
        for (const double k : {1., 2., 3., 4., 5., 7., 10., 15.}) for (const auto& v : d.Invasions()) for (const auto& [id, n] : seen(v.id.c_str(), k)) if (n) all.insert(id);
        for (const auto& v : d.Invasions()) for (const auto& u : v.units) if (!all.contains(u.id)) ++failures, std::printf("FAIL never sent: %s\n", u.id.c_str());
    }
    {   // the check stream survives a restart
        Director a(6), b(77);
        a.Configure(doc), b.Configure(doc);
        Context c = Day(0, 3);
        World w;
        for (int i = 0; i < 6000; ++i) c.seconds += .25, a.Tick(.25, c, w.Bodies()), w.Step(.25, a);
        a.Stop("test"), a.TakeOrders();
        b.Load(Json::parse(a.Save().dump()));
        Check(a.Save() == b.Save(), "state round trip");
        World x, y;
        for (int i = 0; i < 4000; ++i) {
            c.seconds += .25;
            a.Tick(.25, c, x.Bodies()), x.Step(.25, a);
            b.Tick(.25, c, y.Bodies()), y.Step(.25, b);
        }
        Check(a.Started() == b.Started() && x.spawned == y.spawned, "a restored run rolls the same invasions");
        Check(a.Started() > 0, "that run had invasions");
        c.seconds = 0, c.coefficient = 1;
        a.Tick(.25, c, {});
        Check(a.Checks() == 0 && a.Remaining() > 200, "a new run starts its own count");
    }
    {   // 3 hours: 45 minutes per loop, of which 28 are daytime; 200 runs
        const int kRuns = 200, kBins = 18;
        std::vector<double> n(kBins), peak(kBins), bodies(kBins), ships(kBins), overlap(kBins), daytime(kBins);
        std::vector<int> none(4);
        for (int run = 0; run < kRuns; ++run) {
            Director d(1000 + uint64_t(run));
            d.Configure(doc);
            World w;
            double inLoop[4] = {};
            for (double t = 0; t < 3 * 3600; t += .25) {
                const int loop = int(t / 2700), bin = int(t / 600);
                const double at = std::fmod(t, 2700.) / 60;
                Context c = Day(t, Coefficient(t, loop + 1));
                c.allowed = at < 14 || (at >= 18 && at < 32);  // two days, two night bosses, the Nightlord
                const int before = d.Started(), had = w.ships;
                size_t sent = 0;
                for (const auto& [_, k] : w.spawned) sent += size_t(k);
                d.Tick(.25, c, w.Bodies());
                w.peak = 0;
                w.Step(.25, d);
                size_t now = 0;
                for (const auto& [_, k] : w.spawned) now += size_t(k);
                n[size_t(bin)] += d.Started() - before, inLoop[loop] += d.Started() - before;
                bodies[size_t(bin)] += double(now - sent) - (w.ships - had), ships[size_t(bin)] += w.ships - had;
                peak[size_t(bin)] = std::max(peak[size_t(bin)], double(w.peak));
                overlap[size_t(bin)] = std::max(overlap[size_t(bin)], double(d.Active()));
                daytime[size_t(bin)] += c.allowed ? .25 : 0;
                d.TakeRewards(), d.TakeNotices(), d.TakeMessages();
                Check(w.peak <= int(d.Rules().bodyBudget.At(c.coefficient)), "body budget holds");
            }
            for (int i = 0; i < 4; ++i) none[size_t(i)] += inLoop[i] == 0;
        }
        std::printf("Simulated 3 h run, mean of %d (45 min loops, invasions only by day):\n  minutes   coeff  day-min  invasions  units  ships  most-overlapping  most-bodies\n", kRuns);
        for (int b = 0; b < kBins; ++b) {
            const double t = b * 600 + 300;
            std::printf("  %3d-%3d  %6.2f  %6.1f  %8.2f  %6.1f  %5.1f  %10.0f  %12.0f\n", b * 10, b * 10 + 10, Coefficient(t, int(t / 2700) + 1),
                        daytime[size_t(b)] / kRuns / 60, n[size_t(b)] / kRuns, bodies[size_t(b)] / kRuns, ships[size_t(b)] / kRuns, overlap[size_t(b)], peak[size_t(b)]);
        }
        std::printf("  runs without any invasion in loop 1..4: %d %d %d %d of %d\n", none[0], none[1], none[2], none[3], kRuns);
        const auto rate = [&](int from, int to) { double a = 0, b = 0; for (int i = from; i < to; ++i) a += n[size_t(i)], b += daytime[size_t(i)]; return a / b; };
        Check(rate(0, 2) < rate(4, 9) && rate(4, 9) < rate(9, 13) && rate(9, 13) < rate(13, 18), "more invasions the longer the run is");
        Check(n[0] / kRuns < .6, "the first ten minutes are mostly quiet");
        Check(none[3] == 0, "the fourth loop always has invasions");
    }
    std::printf(failures ? "raid director: %d FAILED\n" : "raid director: all checks passed\n", failures);
    return failures ? 1 : 0;
}
