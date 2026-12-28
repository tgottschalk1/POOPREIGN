// Pile-up Nightlord fights: FinaleTests <finales.json>. Plays every fight through the real choreography code with
// bodies that die, checks how many stand at once, and how often which loop meets one.
#include <cstdio>
#include <map>
#include <set>
#include "poopreign/finale.hpp"
#include "poopreign/nightlord_preview.hpp"
using namespace nbl::poopreign;
int main(int argc, char** argv) {
    int bad = 0;
    const auto fail = [&](const std::string& what) { ++bad; std::printf("FAIL %s\n", what.c_str()); };
    std::string error;
    const auto all = finale::Load(argc > 1 ? argv[1] : "", &error);
    if (all.empty()) { std::printf("no fights: %s\n", error.c_str()); return 1; }
    for (const auto& e : all) {
        NightlordPreview p;
        if (!p.Start(e.graph, {0, 0, 0}, &error)) { fail(e.id + ": " + error); continue; }
        struct Alive { NightlordPreview::Body body; float age = 0; };
        std::vector<Alive> bodies;
        uintptr_t next = 1;
        size_t most = 0, total = 0;
        float t = 0;
        for (; t < 1800 && p.Running(); t += .1f) {
            std::vector<NightlordPreview::Body> now;
            size_t alive = 0;
            for (auto& a : bodies) { a.age += .1f; if (a.age > 25) a.body.hp = 0; alive += a.body.hp > 0; now.push_back(a.body); }
            most = std::max(most, alive);
            p.Tick(.1f, now);
            for (const auto& group : p.TakeRetirements()) std::erase_if(bodies, [&](const Alive& a) { return a.body.group == group; });
            for (const auto& s : p.TakeSpawns()) {
                std::vector<std::string> ids{s.id};   // a source encounter brings its required members along
                if (e.graph.contains("required_members") && e.graph["required_members"].contains(s.id))
                    for (const auto& m : e.graph["required_members"][s.id]) if (m != s.id) ids.push_back(m);
                for (const auto& id : ids) { bodies.push_back({{s.group, id, next++, 1000, 1000, false, {s.at[0], s.at[1], s.at[2]}}}); ++total; }
            }
        }
        if (!p.Completed()) fail(e.id + " never ends: " + p.Status());
        if (most > 14) fail(e.id + " has " + std::to_string(most) + " bodies at once");
        std::printf("%-44s loop %d+  %2zu bodies, %2zu at once\n", e.id.c_str(), e.minLoop, total, most);
    }
    for (int loop = 1; loop <= 8; ++loop) {
        int hits = 0;
        std::set<int> which;
        for (uint64_t seed = 1; seed <= 4000; ++seed) {
            const int k = finale::Pick(all, seed * 7919, loop);
            if (k != finale::Pick(all, seed * 7919, loop)) fail("the same run and loop gave two answers");
            if (k < 0) continue;
            ++hits, which.insert(k);
            if (all[size_t(k)].minLoop > loop) fail(all[size_t(k)].id + " too early");
        }
        std::printf("loop %d: %.0f %% of runs, %zu different fights\n", loop, hits / 40., which.size());
        if (loop == 1 && hits) fail("a crowd in loop 1");
        size_t allowed = 0;
        for (const auto& e : all) allowed += e.minLoop <= loop;
        if (loop >= 2 && which.size() != allowed) fail("some fights can never be met in loop " + std::to_string(loop));
    }
    if (!finale::NightlordRow(75000020) || !finale::NightlordRow(49010010) || !finale::NightlordRow(76200370) || finale::NightlordRow(47520000)) fail("Nightlord rows");
    std::printf("%zu fights, %d failures\n", all.size(), bad);
    return bad != 0;
}
