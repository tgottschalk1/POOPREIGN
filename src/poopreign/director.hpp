#pragma once
// POOPREIGN encounter director: runs encounter definitions (spawn.type "encounter" / "registry", content.hpp) against the
// live world, as reusable primitives - no per-encounter scripts:
//   stages            each stage's actors appear together (all at once; `staggered` = one every 3 s)
//   triggers          start (with the previous stage) | previous_cleared | health_below (an actor of the run under a
//                     fraction of its health) | delay
//   branches          on_death: every death of `parent` spawns `spawn` where it died (siblings keep fighting)
//   repeat            the same wave N times, each after the previous is cleared
//   intermission      between repeats: one random eligible boss encounter (never a meta gauntlet), run to completion
//   victory           every stage, wave, branch and intermission done and nothing of the run alive
// Game-independent (unit-tested in tests/poopreign_test.cpp with a simulated world): the DLL feeds it who is alive and
// spawns what it asks for (src/poopreign/game.cpp -> lab world actors). Registry phases (successor) and companions are
// the lab's: they count as alive in the actor's group until they are dead too.
#include <array>
#include <cstdint>
#include <functional>
#include <map>
#include <optional>
#include <string>
#include <vector>
#include "poopreign/content.hpp"
#include "poopreign/selector.hpp"

namespace nbl::poopreign {

struct WorldActor {        // one DLL-spawned character as the lab reports it
    std::string group, id; // group = "<run tag>.<n>"; id = registry id
    int hp = 0, maxHp = 0;
    bool pending = false;  // queued / spawning / a phase successor still to come: counts as alive
    float pos[3] = {0, 0, 0};
};

struct SpawnOrder { std::string id; std::array<float, 3> at{}; std::string group;
    float drop = 0; std::optional<float> yaw; };  // invasions: falls from `drop` metres; faces `yaw`

class Director {
public:
    using Spawn = std::function<void(const SpawnOrder&)>;
    // kind: night / field / poi / roaming / intermission (for logs and bars). Returns the run's tag.
    std::string Start(const Entry& e, const std::array<float, 3>& at, const std::string& kind, uint64_t seed);
    // world = every DLL actor alive / pending; intermissions draw from `reg` (eligible, non-meta boss encounters)
    void Tick(float dt, const std::vector<WorldActor>& world, const Registry& reg, int loop, const Spawn& spawn, const Bias& bias = Bias{});
    bool Running(const std::string& tag) const;
    bool Finished(const std::string& tag) const;
    bool Failed(const std::string& tag) const;
    void Fail(const std::string& group, const std::string& reason);
    void Recenter(float dx, float dz);
    size_t Active() const;
    struct Bar { std::string name; int hp = 0, maxHp = 0; };
    // the first running run with a health bar: one bar shared over every actor it spawned (intermissions show their own)
    std::optional<Bar> CurrentBar(const std::vector<WorldActor>& world) const;
    std::vector<std::string> TakeLog() { return std::exchange(log_, {}); }
    static std::array<float, 3> Place(const std::array<float, 3>& centre, int index, float spacing);  // spiral, no stacking

private:
    struct Run {
        std::string tag, kind, barName;
        const Entry* entry = nullptr;
        std::array<float, 3> at{};
        size_t stage = 0;              // next stage to spawn
        int wave = 0;                  // waves done of the current repeating stage
        int spawnedTotal = 0;
        float timer = 0, stageClock = 0;
        bool waiting = false;          // spawned the current stage, waiting for the next trigger
        std::map<std::string, int> spawned;    // registry id -> spawned by this run (incl. branch children)
        std::map<std::string, int> deathsSeen; // branch bookkeeping
        std::string child;             // running intermission's tag
        int intermissionsLeft = 0;
        std::vector<SpawnOrder> staggerQueue;
        float staggerTimer = 0;
        bool finished = false;
        bool failed = false;
        uint64_t seed = 0;
        int groupSerial = 0;
    };
    void SpawnStage(Run& r, const Stage& st, const Spawn& spawn, std::vector<Run>& added);
    std::vector<Run> runs_;
    std::vector<std::string> log_;
    int serial_ = 0;
};

}  // namespace nbl::poopreign
