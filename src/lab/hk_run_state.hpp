#pragma once
// Hand-over between a Nightreign night / evergaol fight and its 2D fight: pure logic, tested in tests/arena2d_test.cpp.
// One rule above all: the host always ends (Kill), so a run can never be blocked by a missing floor or a broken fight.
#include <algorithm>
#include <cmath>
#include <optional>
#include "game/chr.hpp"

namespace nbl::lab::hk_run {
enum class State { Idle, Landing, Loading, Fighting, Won, Settling, Ending, Down, Cooldown };
enum class Act { None, Up, Enter, Release, Ground, Kill };  // Release: leave the 2D arena, then ground
struct Input {
    bool ready = false;    // the map's host is alive and its fight has begun
    bool multi = false;    // more than one player: never 2D
    bool alive = false, near = false;
    bool landed = false, missed = false;
    bool busy = false, active = false;  // arena2d
    bool running = false, ended = false;  // source fight
};
inline constexpr float kArm = 1, kLandingLimit = 5, kLoadLimit = 25, kBroken = 1, kVictory = 2.5f, kSettle = 1.5f,
                       kKillAgain = 5, kStandUp = 2, kCooldown = 5, kGone = 1, kRealFight = 5;
inline constexpr int kFailures = 2;
struct Machine {
    State state = State::Idle;
    float time = 0, gone = 0, broken = 0;
    int failures = 0;
    Act To(State s, Act a = Act::None) { state = s; time = broken = 0; return a; }
    Act Fail(Act a) { ++failures; return To(State::Cooldown, a); }
    Act Step(const Input& in, float dt) {
        time += dt;
        if (!in.ready) {  // host ended, unloaded or a one-frame read failure
            if (state == State::Idle) { failures = 0; time = 0; return Act::None; }
            if ((gone += dt) < kGone) return Act::None;
            gone = 0; failures = 0;
            const bool in2d = state == State::Landing || state == State::Loading || state == State::Fighting || state == State::Won;
            return To(State::Idle, in2d ? Act::Release : Act::None);
        }
        gone = 0;
        switch (state) {
        case State::Idle:
            if (in.multi || in.busy || !in.alive || !in.near) { time = 0; return Act::None; }
            return time < kArm ? Act::None : To(State::Landing, Act::Up);
        case State::Landing:
            if (!in.alive) return To(State::Down);
            if (in.missed || time > kLandingLimit) return Fail(Act::Ground);
            return in.landed ? To(State::Loading, Act::Enter) : Act::None;
        case State::Loading:
            if (!in.alive) return To(State::Down, Act::Release);
            if (in.active) return To(State::Fighting);
            return !in.busy || time > kLoadLimit ? Fail(Act::Release) : Act::None;
        case State::Fighting:
            if (in.ended) return To(State::Won);
            if (!in.alive) return To(State::Down, Act::Release);
            if (!in.active) {  // left by hand, or the floor gave way: only an instant exit counts as a failure
                if (time < kRealFight) return Fail(Act::Ground);
                return To(State::Cooldown, Act::Ground);
            }
            broken = in.running ? 0 : broken + dt;
            return broken > kBroken ? Fail(Act::Release) : Act::None;
        case State::Won:  // also when the player falls in the same moment
            return time < kVictory && in.active ? Act::None : To(State::Settling, Act::Release);
        case State::Settling: return time < kSettle ? Act::None : To(State::Ending, Act::Kill);
        case State::Ending: return time < kKillAgain ? Act::None : To(State::Ending, Act::Kill);
        case State::Down:
            if (!in.alive) { time = 0; return Act::None; }
            return time < kStandUp ? Act::None : To(State::Cooldown, Act::Ground);
        case State::Cooldown:
            if (failures >= kFailures) return To(State::Ending, Act::Kill);
            return time < kCooldown ? Act::None : To(State::Idle);
        }
        return Act::None;
    }
};

// The deck's real height, seen from a player dropped onto it.
struct Landing {
    float expected = 0, last = 0, still = 0;
    bool landed = false, missed = false;
    void Start(float floor) { *this = {}; expected = floor; last = 1e9f; }
    void Feed(float y, float dt) {
        still = std::abs(y - last) < .01f ? still + dt : 0;
        last = y;
        missed = y < expected - 6;
        landed = !missed && still > .25f && std::abs(y - expected) < 4;
    }
};

// Health lost to anything but the 2D fight (night rain, the 3D world below) is given back.
inline std::optional<int> GuardHp(int before, int beforeMax, int now, int max) {
    if (before <= 0 || now <= 0 || now >= before || max != beforeMax) return std::nullopt;
    return before;
}
// Host health while the source fight runs: a share of the whole fight, never zero before the victory.
inline int HostHp(float share, int max) { return std::clamp(int(std::lround(share * float(max))), std::max(1, max / 100), std::max(1, max)); }

// Map piece frame: yaw of an actor placed with rotation 0. Screen right is the piece's +X, depth its +Z.
inline game::Vec3 ToWorld(const game::Vec3& base, float yaw, const game::Vec3& local) {
    const float c = std::cos(yaw), s = std::sin(yaw);
    return {base.x + c * local.x + s * local.z, base.y + local.y, base.z - s * local.x + c * local.z};
}
}  // namespace nbl::lab::hk_run
