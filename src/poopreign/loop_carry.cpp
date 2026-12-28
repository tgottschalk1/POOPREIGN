#include "poopreign/loop_carry.hpp"

#include <windows.h>
#include <MinHook.h>

#include <array>
#include <cstdint>
#include <cstring>
#include "game/memory.hpp"
#include "platform/log.hpp"

namespace nbl::poopreign::loop::carry {
namespace {
using game::Read;
using game::Rva;
using Fn = uint64_t (*)(uint64_t, uint64_t, uint64_t, uint64_t, uint64_t, uint64_t);  // passes stack arguments through

constexpr uint32_t kGameDataMan = 0x3C078D0;
constexpr uint32_t kHeroRow = 0xE8;
Callbacks g_calls;
bool g_installed = false;
thread_local bool t_keep = false;  // inside a reset of a carried character

struct Scope {
    bool before = t_keep;
    explicit Scope(bool keep) { t_keep = keep; }
    ~Scope() { t_keep = before; }
};

uintptr_t MainData() {
    const auto man = Read<uintptr_t>(Rva(kGameDataMan)).value_or(0);
    return man ? Read<uintptr_t>(man + 8).value_or(0) : 0;
}

enum { kHold, kExpedition, kChangeHero, kClear, kSetLevel, kEquipA, kEquipB, kEquipC, kEquipD, kEquipE, kFlasks, kCount };
Fn g_original[kCount];

uint64_t HoldReset(uint64_t a, uint64_t b, uint64_t c, uint64_t d, uint64_t e, uint64_t f) {
    const Scope scope(g_calls.returnToHold());
    platform::log::Info("loop: Hold reset, character {}", t_keep ? "kept" : "reset by the game");
    return g_original[kHold](a, b, c, d, e, f);
}
uint64_t ExpeditionReset(uint64_t a, uint64_t b, uint64_t c, uint64_t d, uint64_t e, uint64_t f) {
    const Scope scope(g_calls.keep());
    platform::log::Info("loop: expedition reset, character {}", t_keep ? "kept" : "reset by the game");
    return g_original[kExpedition](a, b, c, d, e, f);
}
uint64_t ChangeHero(uint64_t man, uint64_t data, uint64_t hero, uint64_t d, uint64_t e, uint64_t f) {
    const bool keep = data && data == MainData() && g_calls.keep();
    if (keep && Read<int32_t>(data + kHeroRow).value_or(-1) != int32_t(hero)) {
        platform::log::Info("loop: hero change to {} refused while a run is carried", int32_t(hero));
        return 0;
    }
    const Scope scope(keep);
    return g_original[kChangeHero](man, data, hero, d, e, f);
}
// first argument = PlayerGameData
template <int I> uint64_t Wipe1(uint64_t a, uint64_t b, uint64_t c, uint64_t d, uint64_t e, uint64_t f) {
    if (t_keep && a == MainData()) return 0;
    return g_original[I](a, b, c, d, e, f);
}
// (GameDataMan, PlayerGameData, ...)
template <int I> uint64_t Wipe2(uint64_t a, uint64_t b, uint64_t c, uint64_t d, uint64_t e, uint64_t f) {
    if (t_keep && b == MainData()) return 0;
    return g_original[I](a, b, c, d, e, f);
}

struct Site {
    uint32_t rva;
    std::array<uint8_t, 16> code;
    Fn detour;
};
constexpr std::array<uint8_t, 16> Bytes(uint64_t hi, uint64_t lo) {
    std::array<uint8_t, 16> out{};
    for (int i = 0; i < 8; ++i) out[size_t(i)] = uint8_t(hi >> (56 - 8 * i)), out[size_t(8 + i)] = uint8_t(lo >> (56 - 8 * i));
    return out;
}
const Site kSites[kCount] = {
    {0x201040, Bytes(0x48895c240848897c, 0x241055488dac2410), HoldReset},
    {0x200AF0, Bytes(0x48895c2408488974, 0x241048897c241855), ExpeditionReset},
    {0x202AA0, Bytes(0x4885d20f84020300, 0x0048895c24085556), ChangeHero},
    {0x20D090, Bytes(0x48895c2410488974, 0x2418574883ec2080), Wipe1<kClear>},
    {0x209E20, Bytes(0x40534883ec408951, 0x68448bc2488d5424), Wipe1<kSetLevel>},
    {0x204E80, Bytes(0x48895c2408555657, 0x4154415541564157), Wipe2<kEquipA>},
    {0x2057B0, Bytes(0x48895c240844884c, 0x2420555657415441), Wipe2<kEquipB>},
    {0x204A40, Bytes(0x48895c240848896c, 0x2418488974242057), Wipe2<kEquipC>},
    {0x2054B0, Bytes(0x48895c240848896c, 0x2418565741564883), Wipe2<kEquipD>},
    {0x204520, Bytes(0x48895c240844884c, 0x2420488954241055), Wipe2<kEquipE>},
    {0x20D9D0, Bytes(0x48895c2408574883, 0xec2041b90e000000), Wipe1<kFlasks>},
};
}  // namespace

bool Install(const Callbacks& c) {
    if (g_installed) return true;
    if (!c.returnToHold || !c.keep) return false;
    for (const auto& s : kSites)
        if (Read<std::array<uint8_t, 16>>(Rva(s.rva)) != s.code) {
            platform::log::Warn("loop: unexpected code at {:#x}; the character cannot be carried, endless run off", s.rva);
            return false;
        }
    const auto init = MH_Initialize();
    if (init != MH_OK && init != MH_ERROR_ALREADY_INITIALIZED) return false;
    g_calls = c;
    int made = 0;
    MH_STATUS status = MH_OK;
    for (; made < kCount && status == MH_OK; ++made) {
        auto* target = reinterpret_cast<void*>(Rva(kSites[made].rva));
        status = MH_CreateHook(target, reinterpret_cast<void*>(kSites[made].detour), reinterpret_cast<void**>(&g_original[made]));
        if (status == MH_OK) status = MH_QueueEnableHook(target);
    }
    if (status == MH_OK) status = MH_ApplyQueued();
    if (status != MH_OK) {
        for (int i = 0; i < made; ++i) MH_RemoveHook(reinterpret_cast<void*>(Rva(kSites[i].rva)));
        platform::log::Warn("loop: hooks failed ({}); endless run off", MH_StatusToString(status));
        return false;
    }
    return g_installed = true;
}

std::optional<int> Mode() {
    const auto man = Read<uintptr_t>(Rva(kGameDataMan)).value_or(0);
    if (!man) return {};
    const auto mode = Read<uint8_t>(man + 0xD8);
    return mode ? std::optional<int>(*mode) : std::nullopt;
}
}  // namespace nbl::poopreign::loop::carry
