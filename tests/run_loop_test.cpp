// Endless run (CTest "run_loop"): RunLoopTests <repo root>
#include <cmath>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <set>
#include <string>
#include <nlohmann/json.hpp>
#include "poopreign/run_loop.hpp"
#include "poopreign/run_progress.hpp"

using namespace nbl::poopreign;
namespace {
int failures = 0;
void Check(bool ok, const std::string& what) { if (!ok) ++failures, std::printf("FAIL %s\n", what.c_str()); }
bool Near(double a, double b, double e = 1e-6) { return std::abs(a - b) <= e; }
}

int main(int argc, char** argv) {
    const std::filesystem::path root = argc > 1 ? argv[1] : ".";
    std::ifstream in(root / "data/poopreign/roguelike.json");
    const auto data = nlohmann::json::parse(in);
    const auto c = loop::Config::FromJson(data);
    const auto k = progress::Constants::FromJson(data);
    const auto tmp = std::filesystem::temp_directory_path() / "nbl_run_loop_test";
    std::filesystem::remove_all(tmp);

    // clock
    Check(Near(progress::Coefficient(k, 0, 1), 1), "coefficient starts at 1");
    Check(Near(progress::Coefficient(k, 2700, 2), (1 + .045 * 45) * 1.15), "coefficient formula");
    RunProgress p;
    progress::Sample s{.inExpedition = true};
    p = progress::Advance(k, p, s, .1);
    Check(Near(p.seconds, .1), "clock runs in the expedition");
    p = progress::Advance(k, p, s, 9);
    Check(Near(p.seconds, .35), "a stall counts at most 0.25 s");
    for (auto field : {&progress::Sample::loading, &progress::Sample::paused, &progress::Sample::dead}) {
        auto stop = s; stop.*field = true;
        Check(Near(progress::Advance(k, p, stop, .1).seconds, p.seconds), "clock stands still while loading / paused / dead");
    }
    Check(Near(progress::Advance(k, p, {}, .1).seconds, p.seconds), "clock stands still in the Hold");
    progress::Configure(k, tmp / "progress.json");
    progress::Reset();
    s.loop = 3, s.day = 2;
    for (int i = 0; i < 40; ++i) progress::Update(s, .1);
    progress::Save();
    progress::Configure(k, tmp / "progress.json");
    Check(Near(Progress().seconds, 4, 1e-4) && Progress().loop == 3 && Progress().day == 2, "clock survives a restart");

    // Nightlords
    Check(!c.enabled, "the repo copy is off (standalone unchanged)");
    Check(c.pool.size() == 18 && c.TopTier() == 5, "18 Nightlords in 5 tiers");
    std::set<int> rows;
    for (const auto& n : c.pool) rows.insert(n.row);
    Check(rows.size() == c.pool.size(), "no Nightlord twice");
    std::set<int> seen;
    for (uint64_t seed = 1; seed <= 300; ++seed) {
        int prev = -1;
        for (int l = 1; l <= 12; ++l) {
            const int row = loop::PickNightlord(c, seed, l, prev);
            const auto* n = c.Find(row);
            Check(n && row != prev, "valid, no immediate repeat");
            if (n) Check(l <= 5 ? n->tier == l : n->tier >= 4, "tier follows the loop");
            Check(row == loop::PickNightlord(c, seed, l, prev), "same seed, same Nightlord");
            seen.insert(row), prev = row;
        }
    }
    Check(seen == rows, "every Nightlord can appear");

    // life of a run
    using loop::Stage;
    auto r = loop::NewRun(c, 7);
    Check(r.loop == 1 && !r.carry && !loop::ReturnToHold(c, r, true, 8), "fresh run: vanilla wipe in the Hold");
    Check(loop::Embarked(r) && !loop::Embarked(r) && r.stage == Stage::Expedition, "embark once");
    const int first = r.nightlord;
    Check(loop::Victory(r) && !loop::Victory(r) && r.carry, "victory carries the character");
    Check(!loop::Defeat(c, r, 9), "no defeat after the win");
    Check(loop::ReturnToHold(c, r, true, 8) && r.loop == 2 && r.previous == first && r.nightlord != first && r.stage == Stage::Hold, "next loop");
    Check(loop::ReturnToHold(c, r, true, 8) && r.loop == 2, "later resets keep the character and the loop");
    Check(r.Save(tmp / "loop.json"), "save");
    const auto back = loop::State::Load(tmp / "loop.json");
    Check(back && back->ToJson() == r.ToJson(), "state round trip");
    Check(loop::Embarked(r) && !r.carry, "landed: a defeat wipes again");
    auto crash = r, quit = r, dead = r, ended = *back;
    Check(loop::ReturnToHold(c, crash, false, 8) && crash.loop == 2 && crash.carry && crash.nightlord == r.nightlord, "crash: same loop again");
    Check(!loop::ReturnToHold(c, quit, true, 8) && quit.loop == 1 && quit.seed == 8, "quitting ends the run");
    Check(loop::Defeat(c, dead, 8) && dead.loop == 1 && !dead.carry && !loop::ReturnToHold(c, dead, true, 9) && dead.seed == 8, "defeat ends the run once");
    Check(loop::EndRun(c, ended, 8) && ended.loop == 1 && !ended.carry && ended.history.size() == 2, "end the run in the Hold");
    Check(!loop::EndRun(c, r, 8), "not inside an expedition");
    { std::ofstream(tmp / "bad.json") << "{\"loop\":"; }
    Check(!loop::State::Load(tmp / "bad.json"), "broken file: no state");

    // scaling
    const auto& sc = c.scaling;
    Check(!loop::BoostFor(sc, 1, 5, 9000).hpEffect && !loop::BoostFor(sc, 1, 5, 9000).damageEffect, "loop 1 is vanilla");
    double hp = 1;
    for (int l = 2; l <= 12; ++l) {
        const double co = progress::Coefficient(k, 2700. * (l - 1), l);
        const auto boss = loop::BoostFor(sc, l, co, 12000), mob = loop::BoostFor(sc, l, co, 400);
        Check(boss.hp > hp && boss.hp > boss.damage && mob.hp > boss.hp, "HP rises faster than damage, camps faster than bosses");
        Check(boss.hpEffect > sc.hpBase && boss.hpEffect <= sc.hpBase + sc.hpSteps && boss.damageEffect > sc.damageBase &&
              boss.damageEffect <= sc.damageBase + sc.damageSteps, "effect rows exist");
        hp = boss.hp;
        std::printf("loop %2d start: coefficient %6.2f  boss HP x%5.2f  camp HP x%6.2f  damage x%.2f\n", l, co, boss.hp, mob.hp, boss.damage);
    }
    Check(loop::BoostFor(sc, 99, 1e30, 400).hpEffect == sc.hpBase + sc.hpSteps, "capped at the last row");

    std::filesystem::remove_all(tmp);
    std::printf(failures ? "%d FAILED\n" : "run loop: all checks passed\n", failures);
    return failures ? 1 : 0;
}
