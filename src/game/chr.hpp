#pragma once
// Characters in the running game (game thread only). A ChrRef never outlives a frame unless it is re-validated:
// Track() keeps a handle + vtable pair and Valid() re-checks both before every use, so a freed character is
// never written to.
#include <array>
#include <cstdint>
#include <optional>
#include <string>
#include <vector>

namespace nbl::game {

struct Vec3 {
    float x = 0, y = 0, z = 0;
};

uintptr_t WorldChrMan();
uintptr_t MainPlayer();                       // PlayerIns* (validated by RTTI) or 0
uintptr_t DebugCreator();                     // CSDebugChrCreator* (validated by RTTI) or 0

uint64_t Handle(uintptr_t chr);
uint64_t LockedOn(uintptr_t player);          // handle of the enemy the player is locked on to, 0: none / unknown
std::optional<Vec3> LockPoint(uintptr_t chr);  // where the game's lock-on dot sits
int32_t NpcParam(uintptr_t chr);
uintptr_t DataModule(uintptr_t chr);          // validated: CSChrDataModule whose owner is chr
uintptr_t PhysicsModule(uintptr_t chr);       // validated: CSChrPhysicsModule whose owner is chr
uintptr_t TimeActModule(uintptr_t chr);       // validated CSChrTimeActModule
uintptr_t EventModule(uintptr_t chr);         // validated CSChrEventModule
uintptr_t BehaviorModule(uintptr_t chr);      // validated CSChrBehaviorModule
// Playback rate of the whole body (1 = normal). Writes only when the field holds `expected` (what the caller wrote last,
// 1 at first) or 1; anything else means the offset is wrong or another owner drives it: false, nothing written.
bool SetAnimationSpeed(uintptr_t chr, float speed, float expected);
// Animation playing now: newest entry of the time-act ring (id, local time, length). nullopt if unreadable.
struct AnimState {
    int32_t id = -1;
    float time = 0, length = 0;
    float previousTime = -1;
};
std::optional<AnimState> CurrentAnimation(uintptr_t chr);
// One of the game's own menus (map, equipment, shop) is open. CSMenuMan+0x48: 0 = none (memory compare 2026-12-26).
bool NativeMenuOpen();
// Recent engine TAE samples, newest per ID. Some original ER graphs write a
// persistent base-pose TAE after the attack TAE; audio must observe both.
std::vector<AnimState> RecentAnimationSamples(uintptr_t chr);
// Ask the character to play TAE animation `id` (CSChrEventModule request field, as ELDEN RING's
// ForceAnimationPlayback does). The behaviour graph still decides: the id needs a clip generator.
bool RequestAnimation(uintptr_t chr, int32_t id);
std::optional<std::array<int32_t, 2>> Hp(uintptr_t chr);  // hp, max
bool SetHp(uintptr_t chr, int32_t hp);
// Co-op (poopreign/coop.hpp): health this mod takes by a plain write is unknown to the other players' games.
// amount = health lost beyond what the engine itself dealt; may be negative (a correction).
inline void (*g_onDirectHit)(uintptr_t chr, int amount) = nullptr;
inline void DirectHit(uintptr_t chr, int amount) { if (g_onDirectHit) g_onDirectHit(chr, amount); }
inline bool g_sharedSession = false;  // other players' hits land on the same bodies
inline bool g_otherPlayers = false;   // the game's own flags say so; true without the link, too
std::optional<std::array<int32_t, 2>> Stamina(uintptr_t chr);  // current, max (HP block + 0x1C, as in Elden Ring); empty if implausible
bool SetStamina(uintptr_t chr, int32_t value);
std::optional<Vec3> Position(uintptr_t chr);
bool SetPosition(uintptr_t chr, const Vec3& p);
// Facing as yaw in radians about +Y (0 = facing -Z, the game's / DS1's forward), from the physics orientation.
std::optional<float> Yaw(uintptr_t chr);
bool SetYaw(uintptr_t chr, float yaw);
std::optional<uint32_t> DebugFlags(uintptr_t chr);
// Read-only NR 1.3.3 native SpecialEffect membership, guarded by code and RTTI.
std::optional<bool> HasSpEffect(uintptr_t chr, int32_t effect);
// Complete active list in one bounded walk. nullopt means unreadable/truncated, never an empty list.
std::optional<std::vector<int32_t>> ActiveSpEffects(uintptr_t chr);
// Engine ChrIns effect apply / remove (what EMEVD AddSpecialEffect / RemoveSpecialEffect reach). Game thread only;
// both refuse unless the NR 1.3.3 code bytes match. dontSync = false is what the engine's own toggles pass.
bool ApplySpEffect(uintptr_t chr, int32_t effect);
bool RemoveSpEffect(uintptr_t chr, int32_t effect);
bool SetDebugFlags(uintptr_t chr, uint32_t set, uint32_t clear);

// A character we keep across frames (the spawned boss): pointer + handle + vtable re-checked every time.
struct Tracked {
    uintptr_t chr = 0;
    uint64_t handle = 0;
    uintptr_t vtable = 0;
    bool valid() const;
    void reset() { *this = {}; }
};
Tracked Track(uintptr_t chr);

}  // namespace nbl::game
