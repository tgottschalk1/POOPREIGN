#pragma once
// Scope zoom of the guns: gunner.cpp says how strong it is now, the camera hook (arena2d.cpp ComposeHook) narrows the lens by it.
// Header only and without game headers. It lapses by itself 0.3 s after the last Set, whatever became of the gun.
// Hook use, around the game's own compose, under the hook's camera mutex:
//     if (const auto f = lens.Before(state, fov)) write f;   compose();   if (const auto f = lens.After(state, fov, usable)) write f;
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <map>
#include <optional>
#include <utility>

namespace nbl::lab::gunner_zoom {
inline int64_t Now() { return std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now().time_since_epoch()).count(); }
inline std::atomic<float> g_power{1};
inline std::atomic<int64_t> g_at{0};
inline void Set(float power) { g_power = power; g_at = Now(); }        // 1 = the game's own lens
inline float Power(int64_t now = Now()) { const float p = g_power; return now - g_at < 300 && std::isfinite(p) && p > 1.001f ? std::min(p, 12.f) : 1.f; }
inline float Narrow(float fov, float power) { return 2 * std::atan(std::tan(fov * 0.5f) / power); }

class Lens {
public:
    // Before the game composes: its own lens back, if ours is still in the field (the game may not write it every frame).
    std::optional<float> Before(uintptr_t state, std::optional<float> fov) {
        const auto it = applied_.find(state);
        if (it == applied_.end()) return std::nullopt;
        const auto was = it->second;
        applied_.erase(it);
        return fov && *fov == was.second ? std::optional(was.first) : std::nullopt;
    }
    std::optional<float> After(uintptr_t state, std::optional<float> fov, bool usable, float power = Power()) {
        if (!usable || power <= 1 || !fov || !(*fov > 0.1f && *fov < 3.f)) return std::nullopt;
        if (applied_.size() > 16) applied_.clear();
        const float narrow = Narrow(*fov, power);
        applied_[state] = {*fov, narrow};
        return narrow;
    }
private:
    std::map<uintptr_t, std::pair<float, float>> applied_;           // the game's lens, ours
};
}  // namespace nbl::lab::gunner_zoom
