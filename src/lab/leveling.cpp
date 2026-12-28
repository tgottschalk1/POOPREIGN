#include "lab/leveling.hpp"

#include <windows.h>

#include <algorithm>
#include <array>
#include <format>
#include <fstream>
#include <filesystem>

#include <imgui.h>
#include <nlohmann/json.hpp>

#include "game/chr.hpp"
#include "game/memory.hpp"
#include "game/rtti.hpp"
#include "platform/log.hpp"

namespace nbl::lab::leveling {

namespace log = platform::log;
using game::Read;
using game::Rva;

namespace {

constexpr uint32_t kSetLevel = 0x209E20, kAfterLevel = 0x209EF0, kRecalcA = 0x20E170, kRecalcB = 0x20DCD0, kCost = 0x6C7CD0;

// Every engine call is refused unless the function still starts with the bytes it had when it was analysed.
template <size_t N>
bool Matches(uint32_t rva, const std::array<uint8_t, N>& prologue) {
    return Read<std::array<uint8_t, N>>(Rva(rva)) == prologue;
}

bool EngineReady() {
    static const bool ok =
        // the first five bytes are a jump when loop_carry has hooked it
        (Matches(kSetLevel, std::array<uint8_t, 9>{0x40, 0x53, 0x48, 0x83, 0xec, 0x40, 0x89, 0x51, 0x68}) ||
         (Read<uint8_t>(Rva(kSetLevel)) == uint8_t{0xe9} && Matches(kSetLevel + 5, std::array<uint8_t, 4>{0x40, 0x89, 0x51, 0x68}))) &&
        Matches(kAfterLevel, std::array<uint8_t, 9>{0x40, 0x53, 0x48, 0x83, 0xec, 0x20, 0x48, 0x8b, 0xd9}) &&
        Matches(kRecalcA, std::array<uint8_t, 8>{0x48, 0x89, 0x5c, 0x24, 0x08, 0x55, 0x56, 0x57}) &&
        Matches(kRecalcB, std::array<uint8_t, 8>{0x40, 0x53, 0x55, 0x56, 0x57, 0x41, 0x54, 0x41}) &&
        Matches(kCost, std::array<uint8_t, 8>{0x40, 0x53, 0x48, 0x83, 0xec, 0x50, 0x8b, 0xd9});
    return ok;
}

struct LevelCall {
    uintptr_t pgd;
    int32_t level;
};

// 0x20DA60 clamps each of the eight effective attributes with `mov dword [rbp+48h], 63h` (imm32 at these RVAs)
// and `cmp reg, 63h` (imm8 at these RVAs).
constexpr std::array<uint32_t, 8> kClampImm32 = {0x20DB3A, 0x20DB5C, 0x20DB7D, 0x20DBA1, 0x20DBC6, 0x20DBEC, 0x20DC13, 0x20DC37};
constexpr std::array<uint32_t, 8> kClampImm8 = {0x20DB48, 0x20DB6A, 0x20DB8C, 0x20DBB0, 0x20DBD5, 0x20DBFD, 0x20DC23, 0x20DC44};

bool PatchByte(uintptr_t at, uint8_t value) {
    DWORD old = 0;
    if (!VirtualProtect(reinterpret_cast<void*>(at), 1, PAGE_EXECUTE_READWRITE, &old)) return false;
    *reinterpret_cast<volatile uint8_t*>(at) = value;
    VirtualProtect(reinterpret_cast<void*>(at), 1, old, &old);
    return true;
}

// Every site must hold a known value (vanilla 99 or a previously applied cap) and the surrounding opcodes must be
// the analysed ones; anything else (a game update) leaves the code untouched.
bool ApplyAttributeCap(int cap) {
    if (cap < 99 || cap > 127) return false;
    for (size_t i = 0; i < kClampImm32.size(); ++i) {
        const auto mov = Read<std::array<uint8_t, 7>>(Rva(kClampImm32[i] - 3));
        const auto cmp = Read<std::array<uint8_t, 3>>(Rva(kClampImm8[i] - 2));
        if (!mov || !cmp || (*mov)[0] != 0xC7 || (*mov)[1] != 0x45 || (*mov)[2] != 0x48 || (*mov)[4] || (*mov)[5] || (*mov)[6] ||
            (*cmp)[0] != 0x83 || ((*mov)[3] != 0x63 && (*mov)[3] > 127) || (*cmp)[2] != (*mov)[3])
            return false;
    }
    for (size_t i = 0; i < kClampImm32.size(); ++i)
        if (!PatchByte(Rva(kClampImm32[i]), static_cast<uint8_t>(cap)) || !PatchByte(Rva(kClampImm8[i]), static_cast<uint8_t>(cap)))
            return false;
    FlushInstructionCache(GetCurrentProcess(), reinterpret_cast<void*>(Rva(0x20DA60)), 0x240);
    return true;
}

constexpr int32_t kAttackEffectBase = 99992000;
int g_maxLevel = 999;
bool g_attackScaling = true;
int32_t g_appliedEffect = 0;

}  // namespace

void Init(const std::wstring& root) {
    int cap = 127;
    try {
        std::ifstream in(std::filesystem::path(root) / "data" / "poopreign" / "config.json");
        if (in) {
            const auto lv = nlohmann::json::parse(in).value("leveling", nlohmann::json::object());
            cap = lv.value("attribute_cap", cap);
            g_maxLevel = lv.value("max_level", g_maxLevel);
            g_attackScaling = lv.value("attack_scaling", g_attackScaling);
        }
    } catch (...) {
        log::Warn("leveling: config.json unreadable; attribute cap {}", cap);
    }
    if (cap == 99) return log::Info("leveling: attribute cap left at the vanilla 99");
    if (ApplyAttributeCap(cap)) log::Info("leveling: effective attribute cap {} (vanilla 99; HP/FP/stamina/scaling curves extended to 127)", cap);
    else log::Warn("leveling: attribute cap {} NOT applied (unexpected code at 0x20DA60 or cap outside 99..127)", cap);
}

void Tick(float dt) {
    static float timer = 0;
    if ((timer -= dt) > 0) return;
    timer = 0.5f;
    const uintptr_t player = game::MainPlayer();
    const uintptr_t pgd = PlayerGameData();
    if (!player || !pgd) { g_appliedEffect = 0; return; }  // a new player instance (load / death) starts clean
    const int32_t level = Read<int32_t>(pgd + 0x68).value_or(0);
    const int32_t want = g_attackScaling && level > 15 ? kAttackEffectBase + std::min(level, g_maxLevel) : 0;
    if (g_appliedEffect && g_appliedEffect != want) game::RemoveSpEffect(player, g_appliedEffect);
    if (want && game::HasSpEffect(player, want) != true) {
        const bool ok = game::ApplySpEffect(player, want);
        if (g_appliedEffect != want) log::Info("leveling: level {} attack effect {} applied {}", level, want, ok);
    }
    g_appliedEffect = want;
}

void DrawMenu() {
    if (!ImGui::CollapsingHeader("Level (uncapped)")) return;
    const uintptr_t pgd = PlayerGameData();
    static int target = 20;
    if (!pgd) return ImGui::TextUnformatted("no player");
    ImGui::Text("Level %d   runes %d   next level %lld runes", Read<int32_t>(pgd + 0x68).value_or(-1),
                Read<int32_t>(pgd + 0x6c).value_or(-1), static_cast<long long>(CostOf(Read<int32_t>(pgd + 0x68).value_or(0) + 1)));
    ImGui::InputInt("level", &target);
    target = std::clamp(target, 1, g_maxLevel);
    ImGui::SameLine();
    if (ImGui::Button("Set level")) log::Info("leveling: menu set level {} -> {}", target, SetLevel(target));
    ImGui::TextDisabled("The Sparring Grounds level list holds 32 entries; set higher levels here.");
}

uintptr_t PlayerGameData() {
    const uintptr_t player = game::MainPlayer();
    if (!player) return 0;
    const auto vt = game::ReadPtr(player);
    const auto fn = vt ? game::ReadPtr(*vt + 0x190) : std::nullopt;
    if (!fn) return 0;
    uintptr_t pgd = 0;
    struct Ctx { uintptr_t fn, player, *out; } ctx{*fn, player, &pgd};
    if (!game::GuardedCall([](void* p) {
            auto* c = static_cast<Ctx*>(p);
            *c->out = reinterpret_cast<uintptr_t (*)(uintptr_t)>(c->fn)(c->player);
        }, &ctx))
        return 0;
    return game::rtti::Is(pgd, "PlayerGameData@CS") ? pgd : 0;
}

int64_t CostOf(int32_t level) {
    if (!EngineReady()) return -1;
    struct Ctx { int32_t level; int64_t out; } ctx{level, -1};
    if (!game::GuardedCall([](void* p) {
            auto* c = static_cast<Ctx*>(p);
            c->out = reinterpret_cast<int64_t (*)(int32_t)>(Rva(kCost))(c->level);
        }, &ctx))
        return -1;
    return ctx.out;
}

std::string Describe() {
    const uintptr_t pgd = PlayerGameData();
    if (!pgd) return "no PlayerGameData";
    const int32_t level = Read<int32_t>(pgd + 0x68).value_or(-1);
    std::string attrs;
    for (int i = 0; i < 8; ++i) attrs += std::format("{}{}", i ? "/" : "", Read<int32_t>(pgd + 0x34 + 4 * i).value_or(-1));
    const auto hp = game::Hp(game::MainPlayer());
    return std::format("level {} runes {} attributes {} hp {}/{} cost(level+1) {} cost(level+2) {}", level,
                       Read<int32_t>(pgd + 0x6c).value_or(-1), attrs, hp ? (*hp)[0] : -1, hp ? (*hp)[1] : -1,
                       CostOf(level + 1), CostOf(level + 2));
}

bool SetRunes(int32_t runes) {
    const uintptr_t pgd = PlayerGameData();
    return pgd && runes >= 0 && game::SafeCopy(reinterpret_cast<void*>(pgd + 0x6c), &runes, sizeof runes);
}

bool SetLevel(int32_t level) {
    const uintptr_t pgd = PlayerGameData();
    if (!pgd || level < 1 || level > 9999 || !EngineReady()) {
        log::Warn("leveling: setlevel {} refused (player data {:#x}, engine prologues {})", level, pgd, EngineReady());
        return false;
    }
    LevelCall call{pgd, level};
    uint32_t code = 0;
    const bool ok = game::GuardedCall([](void* p) {
        auto* c = static_cast<LevelCall*>(p);
        reinterpret_cast<void (*)(uintptr_t, int32_t)>(Rva(kSetLevel))(c->pgd, c->level);
        for (uint32_t rva : {kAfterLevel, kRecalcA, kRecalcB}) reinterpret_cast<void (*)(uintptr_t)>(Rva(rva))(c->pgd);
    }, &call, &code);
    if (!ok) log::Warn("leveling: setlevel {} faulted ({:#x})", level, code);
    return ok;
}

}  // namespace nbl::lab::leveling
