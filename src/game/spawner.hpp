#pragma once
// Spawning characters through the game's own debug character creator (WorldChrMan -> CSDebugChrCreator), the
// mechanism fromsoftware-rs and EldenTD use in ELDEN RING. The game's creator steps on its own task: we fill the
// init data, set the spawn flag, and the next frames' LastCreated pointer is the new character.
// Game thread only. One spawn at a time.
#include <cstdint>
#include <string>

#include "game/chr.hpp"

namespace nbl::game {

struct SpawnRequest {
    std::string model;          // "c4600"
    int32_t npcParam = 0;
    int32_t thinkParam = 0;     // 0 = no AI
    int32_t charaInitParam = -1;
    Vec3 pos;                   // Havok space, feet
};

class Spawner {
public:
    enum class State : uint8_t { Idle, Waiting, Done, Failed };
    bool request(const SpawnRequest& r, std::string* why);
    // Call every frame while Waiting. Done -> `out` is the new character.
    State poll(uintptr_t& out, std::string* why);
    State state() const { return state_; }
    int total() const { return total_; }

private:
    State state_ = State::Idle;
    uintptr_t before_ = 0;
    int frames_ = 0, total_ = 0;
};

}  // namespace nbl::game
