#pragma once
// Every live character of the world (game thread only): RTTI identifies native ChrSet / OpenFieldChrSet objects;
// their bounded slot storage is reread through streaming, without a fixed 1,024-entry or empty-gap cutoff.
// Each occupied slot must have an EnemyIns / PlayerIns vtable. NPC ID, HP and physics position are guarded reads.
// POOPREIGN uses it to see what the expedition actually spawned (field bosses, night bosses, the Nightlord) and to
// budget its own spawns.
#include <cstdint>
#include <string>
#include <vector>
#include "game/chr.hpp"

namespace nbl::game::chars {

struct Info {
    uintptr_t chr = 0;
    bool player = false;
    int32_t npcParam = 0;
    int32_t hp = 0, maxHp = 0;
    Vec3 pos;
};

// Locates the character arrays (cheap once found; repeat after loads). Returns the number of arrays.
int Discover(std::string* report = nullptr);
std::vector<Info> All();     // players and enemies currently in the arrays (validated by RTTI each call)
void Forget();               // after a world load: rediscover
// NR 1.3.3 debug-only pool. Growth is allowed only while every slot and native
// entity/group map is empty. Release accepts a tracked, dead debug enemy only.
uint32_t DebugRoom();  // free places in the debug pool as it is now
bool EnsureDebugCapacity(uint32_t capacity, std::string* why=nullptr);
bool ReleaseDebugActor(const Tracked& actor);

}  // namespace nbl::game::chars
