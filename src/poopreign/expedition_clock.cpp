#include "poopreign/expedition_clock.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include "game/memory.hpp"
#include "platform/log.hpp"

namespace nbl::poopreign::clock {
namespace {
// NR 1.3.3 static disassembly: WorldAreaTimeImp::Update at 0x65C1D0
// multiplies its incoming delta by [self+0x38] at 0x65C426. It owns the
// expedition calendar; animation/task/physics deltas are never written.
// EcTestPlayAreaCurrentTime (0x5A7000) reads the native circle clock at
// WorldPlayAreaManagerImp+0xF8 (packed calendar's second word at +0x100).
constexpr std::array<uint8_t, 16> kUpdate = {0x40,0x56,0x48,0x83,0xec,0x50,0x48,0x8b,0x01,0x48,0x8b,0xf1,0x48,0x89,0x41,0x10};
constexpr std::array<uint8_t, 8> kAreaRateUse = {0xf3,0x0f,0x59,0x8b,0x18,0x01,0x00,0x00};
View g;
uintptr_t g_owner = 0;
float g_originalRate = 0, g_writtenRate = 0;
uintptr_t g_areaOwner = 0;
float g_originalAreaRate = 0, g_writtenAreaRate = 0;
bool g_areaWrote = false;
bool g_wrote = false;
float g_skipElapsed = 0;
float g_lastMode = 0;

template<class T> bool Write(uintptr_t at, const T& value) {
    return nbl::game::IsPlausiblePointer(at) && nbl::game::SafeCopy(reinterpret_cast<void*>(at), &value, sizeof(value));
}
void Restore(uintptr_t current) {
    // Only restore our own last write on the same live singleton. An engine
    // transition may replace the object or set a new rate; never overwrite it.
    if (g_wrote && current == g_owner && nbl::game::Read<float>(current + 0x38).value_or(-1) == g_writtenRate)
        Write(current + 0x38, g_originalRate);
    g_wrote = false;
    const uintptr_t area = nbl::game::ReadPtr(nbl::game::Rva(0x3C13158)).value_or(0);
    if (g_areaWrote && area == g_areaOwner && nbl::game::Read<float>(area + 0x118).value_or(-1) == g_writtenAreaRate)
        Write(area + 0x118, g_originalAreaRate);
    g_areaWrote = false;
}
}
void SetSpeed(float speed) {
    g.speed = speed == 2 || speed == 5 || speed == 10 ? speed : 1;
    g.skipping = false;
    platform::log::Info("poopreign: expedition clock requested {:.0f}x (combat delta unchanged)", g.speed);
}
bool SkipToNight() {
    if (!g.available || g.hour < 0 || g.circle == 3) return false;
    g.skipping = true;
    g_skipElapsed = 0;
    platform::log::Info("poopreign: Skip to Night: advancing native clock through circle transitions; boss plan retained");
    return true;
}
bool NightWindow() { return g.available && (g.circle >= 2 || g.hour >= 20); }
View Snapshot() { return g; }
void Tick(float dt, bool daytime, bool enabled) {
    using namespace nbl::game;
    std::array<uint8_t, kUpdate.size()> got{};
    std::array<uint8_t,kAreaRateUse.size()> areaGot{};
    const bool code = SafeCopy(got.data(), reinterpret_cast<void*>(Rva(0x65C1D0)), got.size()) && got == kUpdate &&
                      SafeCopy(areaGot.data(),reinterpret_cast<void*>(Rva(0x69852B)),areaGot.size()) && areaGot == kAreaRateUse;
    const uintptr_t owner = code ? ReadPtr(Rva(0x3C125D8)).value_or(0) : 0;
    const uintptr_t area = code ? ReadPtr(Rva(0x3C13158)).value_or(0) : 0;
    const auto rate = owner ? Read<float>(owner + 0x38) : std::nullopt;
    const auto packed = area ? Read<uint64_t>(area + 0x100) : std::nullopt;
    // WorldPlayAreaManagerImp independently advances its calendar at
    // 0x69852B using +0x118 (initialized from GameSystemCommonParam+0x1B4
    // at 0x68B166). Scale this too; changing just WorldAreaTime is cosmetic
    // for circle transitions. Both native update loops retain their gates.
    const auto areaRate = area ? Read<float>(area + 0x118) : std::nullopt;
    const auto circle = area ? Read<int8_t>(area + 0x154) : std::nullopt;
    g.available = code && rate && std::isfinite(*rate) && *rate > 0 && *rate <= 10000 &&
                  areaRate && std::isfinite(*areaRate) && *areaRate > 0 && *areaRate <= 10000 && packed && circle && *circle >= 0 && *circle <= 3;
    g.hour = g.available ? int((*packed >> 34) & 31) : -1;
    g.minute = g.available ? int((*packed >> 39) & 63) : -1;
    g.circle = g.available ? *circle : -1;
    if (g.hour > 23 || g.minute > 59) g.available = false;
    if (!enabled || !daytime || !g.available || g.circle == 3) {
        Restore(owner);
        g_lastMode = 0;
        if (!enabled || !daytime || g.circle == 3) g.skipping = false;
        g.status = g.available ? "native expedition clock" : "waiting for native expedition clock";
        return;
    }
    if (g_wrote && (owner != g_owner || *rate != g_writtenRate)) g_wrote = false;
    if (!g_wrote) { g_owner = owner; g_originalRate = *rate; }
    if (g_areaWrote && (area != g_areaOwner || *areaRate != g_writtenAreaRate)) g_areaWrote = false;
    if (!g_areaWrote) { g_areaOwner = area; g_originalAreaRate = *areaRate; }
    float multiplier = g.speed;
    if (g.skipping) {
        g_skipElapsed += std::max(0.f, dt);
        // Advance through thresholds instead of jumping over event ranges.
        // At most 20 calendar seconds per frame; the native update retains
        // pause/loading/network gates and the normal circle/boss initializer.
        multiplier = std::clamp(20.f / std::max(.001f, dt * std::max(g_originalRate,g_originalAreaRate)), 1.f, 2000.f);
        if (g_skipElapsed > 90.f) {
            g.skipping = false;
            multiplier = g.speed;
            platform::log::Warn("poopreign: Skip to Night timed out waiting for native transition; selected boss unchanged");
        }
    }
    if (multiplier == 1) Restore(owner);
    else {
        const float want = g_originalRate * multiplier;
        if (Write(owner + 0x38, want)) { g_writtenRate = want; g_wrote = true; }
        const float areaWant = g_originalAreaRate * multiplier;
        if (Write(area + 0x118, areaWant)) { g_writtenAreaRate = areaWant; g_areaWrote = true; }
    }
    const float mode = g.skipping ? -1.f : multiplier;
    if (g_lastMode != mode) {
        platform::log::Info("poopreign: native clocks mode={} worldRate {:.3f}->{:.3f}, playAreaRate {:.3f}->{:.3f}, calendar {:02}:{:02}, circle {}",
                           g.skipping ? "Skip to Night" : "day speed",g_originalRate,g_originalRate*multiplier,
                           g_originalAreaRate,g_originalAreaRate*multiplier,g.hour,g.minute,g.circle);
        g_lastMode = mode;
    }
    g.status = g.skipping ? "advancing native clock to Night encounter" : "native expedition clock";
}
}  // namespace nbl::poopreign::clock
