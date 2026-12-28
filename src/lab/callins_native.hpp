#pragma once
// Nightreign's own bullets at any point of the world: the effect, its sound, the hit reaction and the posture damage of a
// native explosion. Used by the strikes (callins.cpp). Game thread only.
//
// nightreign.exe 1.3.3, found by static analysis: RVA 0x35A460 is what the characters' attacks go through (caller 0x4B77C0);
// its twin 0x35A2F0 is what a breaking explosive barrel calls (0x6F9D20). It takes CSBulletManager and a request; the bullet
// starts at the manager's next update. The request below is filled like the barrel's, with the player as the owner: the
// bullet then belongs to the player's side and its attack comes from AtkParam_Pc. A bullet whose attack row only exists in
// AtkParam_Npc (all stock enemy and barrel bullets) must therefore be copied to a row of our own first.
// The network flag stays clear: only this machine sees the bullet, as with everything else the strikes do.
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <utility>

#include "game/chr.hpp"
#include "game/memory.hpp"
#include "game/ray.hpp"
#include "game/singleton.hpp"
#include "platform/log.hpp"

namespace nbl::lab::callins::native {
inline constexpr uint32_t kSpawn = 0x35A460, kNullVec = 0x46A9490;  // the zero vector the game's own constructor copies
inline constexpr std::array<uint8_t, 48> kCode = {0x40, 0x53, 0x55, 0x56, 0x57, 0x48, 0x81, 0xec, 0x68, 0x03, 0x00, 0x00, 0x48, 0x8b, 0x05, 0xf5,
                                                  0xba, 0x78, 0x03, 0x48, 0x33, 0xc4, 0x48, 0x89, 0x84, 0x24, 0x50, 0x03, 0x00, 0x00, 0x49, 0x8b,
                                                  0xd9, 0x49, 0x8b, 0xf0, 0x48, 0x8b, 0xfa, 0x48, 0x8b, 0xe9, 0x48, 0x8d, 0x4c, 0x24, 0x30, 0xe8};

#pragma warning(push)
#pragma warning(disable : 4324)  // padding wanted: the game reads this with aligned SSE instructions
struct alignas(16) Request {
    uint64_t owner = UINT64_MAX;                                    // 00 handle of the character it belongs to
    int32_t behavior = -1, goods = -1, unk10 = 0, bullet = -1, magic = -1, unk1c = -1;  // 08
    uint64_t target = UINT64_MAX;                                   // 20 homing
    int32_t slotA = 0x10, slotB = 0x10;                             // 28 no weapon
    float rates[4] = {1, 1, 1, 1};                                  // 30
    int32_t unk40 = 0;
    uint32_t flags = 5;                                             // 44 as the barrel: not the character's current bullet, own id
    uint64_t pad48 = 0;
    float matrix[4][4] = {{1, 0, 0, 0}, {0, 1, 0, 0}, {0, 0, 1, 0}, {0, 0, 0, 1}};  // 50 right, up, forward, position
    uint64_t unk90[3] = {0, 0, 0};                                  // 90
    uint8_t unkA8 = 0xFF, padA9[7]{};
    uint8_t emitter = 0, padB1[7]{};                                // B0
    uint64_t emitterOwner = UINT64_MAX, emitterNode = 0, padC8 = 0; // B8
    float emitterAt[4]{};                                           // D0
    int32_t emitterA = -1;                                          // E0
    float emitterB[3]{};                                            // E4
    int32_t emitterC = -1, padF4[3]{};                              // F0
    int32_t unk100 = 0;
    uint8_t unk104 = 0, unk105 = 0xFF, pad106[10]{};
};
#pragma warning(pop)
static_assert(offsetof(Request, bullet) == 0x14 && offsetof(Request, target) == 0x20 && offsetof(Request, rates) == 0x30 && offsetof(Request, flags) == 0x44 &&
              offsetof(Request, matrix) == 0x50 && offsetof(Request, unkA8) == 0xA8 && offsetof(Request, emitter) == 0xB0 && offsetof(Request, emitterAt) == 0xD0 &&
              offsetof(Request, emitterA) == 0xE0 && offsetof(Request, emitterC) == 0xF0 && offsetof(Request, unk100) == 0x100 && sizeof(Request) == 0x110);

struct Call { uintptr_t fn = 0, manager = 0; Request request; int32_t launcher = -1, error = 0; };
inline void Invoke(void* p) {
    auto& c = *static_cast<Call*>(p);
    using Fn = int32_t* (*)(uintptr_t, int32_t*, const Request*, int32_t*);
    reinterpret_cast<Fn>(c.fn)(c.manager, &c.launcher, &c.request, &c.error);
}

inline bool& Off() { static bool off = false; return off; }  // for the rest of the session: other code or a fault
inline bool Usable() {
    static bool checked = false;
    if (Off() || std::exchange(checked, true)) return !Off();
    std::array<uint8_t, kCode.size()> got{};
    if (!game::SafeCopy(got.data(), reinterpret_cast<const void*>(game::Rva(kSpawn)), got.size()) || got != kCode) {
        Off() = true;
        platform::log::Warn("callins: the code at RVA 0x{:X} is not the expected function - no native effects, own drawings instead", kSpawn);
    }
    return !Off();
}

// `forward` = flight direction; an explosion that stands on the ground takes a level one. False: nothing was started.
inline bool Spawn(int32_t bullet, const game::Vec3& at, const game::Vec3& forward, uint64_t target = UINT64_MAX) {
    const float n = std::sqrt(forward.x * forward.x + forward.y * forward.y + forward.z * forward.z);
    if (bullet <= 0 || !std::isfinite(at.x) || !std::isfinite(at.y) || !std::isfinite(at.z) || !(n > 1e-4f) || !Usable()) return false;
    const uintptr_t player = game::MainPlayer(), manager = game::singletons::Instance("CSBulletManager");
    const uint64_t owner = player ? game::Handle(player) : 0;
    if (!manager || !owner || owner == UINT64_MAX) return false;
    Call c;
    c.fn = game::Rva(kSpawn);
    c.manager = manager;
    Request& r = c.request;
    r.owner = owner;
    r.bullet = bullet;
    r.target = target;
    const float f[3] = {forward.x / n, forward.y / n, forward.z / n}, flat = std::hypot(f[0], f[2]);
    const float side[3] = {flat > 1e-3f ? f[2] / flat : 1, 0, flat > 1e-3f ? -f[0] / flat : 0};  // horizontal right
    const float up[3] = {f[1] * side[2] - f[2] * side[1], f[2] * side[0] - f[0] * side[2], f[0] * side[1] - f[1] * side[0]};
    for (int i = 0; i < 3; ++i) r.matrix[0][i] = side[i], r.matrix[1][i] = up[i], r.matrix[2][i] = f[i];
    r.matrix[3][0] = at.x; r.matrix[3][1] = at.y; r.matrix[3][2] = at.z;
    float null[4]{};
    if (game::SafeCopy(null, reinterpret_cast<const void*>(game::Rva(kNullVec)), sizeof null)) std::memcpy(r.emitterAt, null, sizeof null), std::memcpy(r.emitterB, null, sizeof r.emitterB);
    uint32_t code = 0;
    if (!game::GuardedCall(&Invoke, &c, &code)) {
        Off() = true;  // the engine may have been in the middle of its lists: never again this session
        platform::log::Warn("callins: fault 0x{:08X} while starting bullet {} - native effects off", code, bullet);
        return false;
    }
    if (c.launcher == -1 || c.error) {
        static int told = 0;
        if (told++ < 10) platform::log::Warn("callins: bullet {} not started, error {}", bullet, c.error);  // 3 = no such bullet, 4 = too many
        return false;
    }
    return true;
}
}  // namespace nbl::lab::callins::native
