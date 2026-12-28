#pragma once

#include <cstdint>
#include <string>

namespace nbl::lab::boss_hud {

// Render-thread presentation only. HP remains the encounter's existing shared pool.
struct View {
    uint64_t encounter = 0;
    std::string name;
    int hp = 0, maxHp = 0;
};

void Init(const std::wstring& assetDir);
void Draw(const View& view);
void Reset();

}  // namespace nbl::lab::boss_hud
