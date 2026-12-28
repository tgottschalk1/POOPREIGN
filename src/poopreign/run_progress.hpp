#pragma once
// The one clock and difficulty number of an endless (Risk of Rain 2 style) run: docs/ROGUELIKE_DESIGN.md "Shared contract".
// Written on the game thread (poopreign::game::Tick), readable from any thread that runs after it.
#include <filesystem>
#include <string>
#include <nlohmann/json_fwd.hpp>

namespace nbl::poopreign {

struct RunProgress {
    double seconds = 0;       // gameplay time since the run began, all loops (not loading, paused, in the hold or dead)
    int loop = 1;             // 1 = the first expedition of the run
    int day = 1;              // 1..3 (3 = the Nightlord's day)
    double coefficient = 1;   // (1 + per_minute * minutes) * per_loop^(loop - 1); starts at 1
    bool inExpedition = false;
    bool solo = true;         // nobody else in the session; run-wide features that spawn or scale need it
};

const RunProgress& Progress();

// ---- owned by the loop stream ----
namespace progress {
struct Constants {
    double perMinute = .045, perLoop = 1.15;
    double saveEverySeconds = 10;
    static Constants FromJson(const nlohmann::json& roguelike);  // data/poopreign/roguelike.json "coefficient"
};
double Coefficient(const Constants& c, double seconds, int loop);

struct Sample {               // what the game thread saw this tick
    bool inExpedition = false, loading = false, paused = false, dead = false, solo = true;
    int loop = 1, day = 1;
};
// Pure step: one tick of `dt` seconds (long frames are clamped to 0.25 s so a stall never counts as play).
RunProgress Advance(const Constants& c, RunProgress p, const Sample& s, double dt);

void Configure(const Constants& c, const std::filesystem::path& saveFile);  // loads the saved clock when there is one
void Update(const Sample& s, double dt);  // Advance + periodic save
void Follow(double seconds);              // co-op: the leader's clock
void Reset();                             // a new run: 0 s, loop 1
bool Save();                              // now (loop change, shutdown)
}  // namespace progress
}  // namespace nbl::poopreign
