#pragma once
// Minecraft's sword attack (Player.attack, 26.3): strength recharges in 1 / 1.6 s; an early swing is weak; a full one on the ground sweeps, a full one
// while falling is a critical hit. Pure rules for src/lab/gunner.cpp; tests/gunner_test.cpp.
#include <algorithm>
#include <cmath>
namespace mc_sword {
constexpr float kTick = 0.05f, kRecharge = 1 / 1.6f, kFull = 0.9f;
constexpr float kHitFrom = 0.05f, kHitTo = 0.34f;                    // of our clips: the blade is dangerous at 0.10 .. 0.22 s; the engine writes damage a little later
constexpr float kReach = 3.f, kBeside = 1.f, kFalling = -0.7f;       // sweep: within 3 m of the player and 1 m of the target; m/s

enum class Kind { None, Ground, Run, Air };
// `anim` as game::CurrentAnimation reports it. Only swings of the right hand and of both hands; leads and landings are no swing.
inline Kind Swing(int anim, int cls = 64) {
    if (anim / 1000000 != cls) return Kind::None;
    int a = anim % 1000000;
    if (a >= 32000 && a < 34000) a -= 2000;
    switch (a) {
    case 30000: case 30010: case 30020: case 30030: case 30040: case 30300: case 30400: case 30500: case 30505: case 30510: case 30515: case 30550: case 30555: case 30560:
    case 30565: case 30600: case 30605: case 30610: case 30615: case 30620: case 30625: case 30630: case 30635: case 30700: case 30705: case 31070: case 31270: return Kind::Ground;
    case 30200: case 30210: return Kind::Run;
    case 31030: case 31040: case 31050: case 31230: case 31240: case 31250: return Kind::Air;
    default: return Kind::None;
    }
}
// getAttackStrengthScale(0.5): `since` = seconds since the last swing began
inline float Strength(float since) { return std::clamp((since / kTick + 0.5f) / (kRecharge / kTick), 0.f, 1.f); }
inline float Factor(float strength) { return 0.2f + 0.8f * strength * strength; }

struct Swinger {
    int anim = -1; float time = 0;                                   // seen last
    float clock = 100, start = -100;                                 // seconds; when the running swing began
    float strength = 1; Kind kind = Kind::None; bool crit = false, open = false;
    // true when a new swing begins in this frame
    bool Tick(float dt, int now, float at, int cls = 64) {
        clock += dt;
        const Kind k = Swing(now, cls);
        const bool fresh = k != Kind::None && (now != anim || at + 0.05f < time);
        anim = now; time = at;
        if (fresh) {
            const float begun = clock - std::clamp(at, 0.f, 0.1f);
            strength = Strength(begun - start); start = begun; kind = k; crit = false; open = true;
        } else if (k == Kind::None || at > kHitTo) open = false;
        return fresh;
    }
    bool full() const { return strength > kFull; }
    bool sweeps() const { return full() && kind == Kind::Ground && !crit; }
};
// who is caught by the sweep: flat distance to the target's and the player's middle, less the body's own half width
inline bool Swept(float fromTarget, float fromPlayer, float up, float wide) { return fromTarget - wide <= kBeside + 0.3f && fromPlayer - wide <= kReach && std::fabs(up) < 1.5f; }
}  // namespace mc_sword
