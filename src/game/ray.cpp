#include "game/ray.hpp"

#include <windows.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <format>
#include <utility>

#include "game/memory.hpp"
#include "game/rtti.hpp"
#include "game/singleton.hpp"
#include "platform/log.hpp"

namespace nbl::game::ray {
namespace {

// bool(CSPhysWorld*, u32 filter, vec4* origin, vec4* delta, vec4* out, ChrIns* owner, u32* surface)
// The counterpart of ELDEN RING's CSPhysWorld::cast_ray, which has no `surface`: Nightreign writes it on every hit WITHOUT a null check.
// The one caller (0x3DC2BF) loads CSHavokMan (static 0x3C1E028), then the world at +0x98, and passes filter 0x4000062.
constexpr uint32_t kCastRay = 0xDAC330;
constexpr size_t kPhysWorld = 0x98, kHavokWorld = 0x08;
constexpr uint32_t kGameFilter = 0x4000062;
// up to and including the reads of all three stack arguments and the test of world+8
constexpr std::array<uint8_t, 84> kCode = {
    0x48, 0x89, 0x5c, 0x24, 0x10, 0x55, 0x56, 0x57, 0x41, 0x54, 0x41, 0x55, 0x41, 0x56, 0x41, 0x57, 0x48, 0x8d, 0x6c, 0x24, 0x80,
    0x48, 0x81, 0xec, 0x80, 0x01, 0x00, 0x00, 0x48, 0x8b, 0x05, 0x15, 0x9c, 0xd3, 0x02, 0x48, 0x33, 0xc4, 0x48, 0x89, 0x45, 0x70,
    0x4c, 0x89, 0x4c, 0x24, 0x20, 0x4d, 0x8b, 0xe8, 0x44, 0x8b, 0xe2, 0x48, 0x8b, 0xf9, 0x4c, 0x8b, 0xb5, 0xe0, 0x00, 0x00, 0x00,
    0x48, 0x8b, 0xb5, 0xe8, 0x00, 0x00, 0x00, 0x4c, 0x8b, 0xbd, 0xf0, 0x00, 0x00, 0x00, 0x32, 0xdb, 0x48, 0x83, 0x79, 0x08, 0x00};

#pragma warning(push)
#pragma warning(disable : 4324)  // the padding is wanted: the game reads these with aligned SSE instructions
struct alignas(16) Vec4 { float x = 0, y = 0, z = 0, w = 0; };
struct Call {
    uintptr_t fn = 0, world = 0, owner = 0;
    uint32_t filter = 0, surface = 0;
    Vec4 origin, delta, out;
    bool hit = false;
};
#pragma warning(pop)

bool g_off = false;       // for the rest of the session: wrong bytes or a fault
DWORD g_thread = 0;       // the game thread, as Calibrate saw it
std::vector<uint32_t> g_filters;
const char* g_why = "not tried";
std::nullopt_t No(const char* why) { g_why = why; return std::nullopt; }

void Invoke(void* p) {
    auto& c = *static_cast<Call*>(p);
    using Fn = bool (*)(uintptr_t, uint32_t, const Vec4*, const Vec4*, Vec4*, uintptr_t, uint32_t*);
    c.hit = reinterpret_cast<Fn>(c.fn)(c.world, c.filter, &c.origin, &c.delta, &c.out, c.owner, &c.surface);
}
bool Finite(const Vec3& v) { return std::isfinite(v.x) && std::isfinite(v.y) && std::isfinite(v.z); }

// Never call into the game unless the function is exactly the one found offline.
bool Usable() {
    static bool checked = false;
    if (g_off || std::exchange(checked, true)) return !g_off;
    std::array<uint8_t, kCode.size()> got{};
    if (!SafeCopy(got.data(), reinterpret_cast<const void*>(Rva(kCastRay)), got.size()) || got != kCode) {
        g_off = true;
        platform::log::Warn("ray: the code at RVA 0x{:X} is not the expected function - off", kCastRay);
    }
    return !g_off;
}

}  // namespace

std::optional<Hit> CastWith(uint32_t filter, const Vec3& from, const Vec3& to) {
    if (GetCurrentThreadId() != g_thread) return std::nullopt;  // first: the state below belongs to the game thread
    if (!Finite(from) || !Finite(to)) return No("bad segment");
    if (!Usable()) return No("off");
    const Vec3 d{to.x - from.x, to.y - from.y, to.z - from.z};
    const float length = std::hypot(d.x, d.y, d.z);
    if (length < 0.01f || length > 300) return No("segment too short or too long");
    const uintptr_t havok = singletons::Instance("CSHavokMan"), owner = MainPlayer();
    const auto world = havok ? ReadPtr(havok + kPhysWorld) : std::nullopt;
    if (!owner || !world || !ReadPtr(*world + kHavokWorld)) return No("no player or physics world");  // loading screen
    if (!rtti::Is(*world, "CSPhysWorld@CS")) return No("CSHavokMan+0x98 is not a CSPhysWorld");
    Call c;
    c.fn = Rva(kCastRay); c.world = *world; c.owner = owner; c.filter = filter;
    c.origin = {from.x, from.y, from.z, 1};
    c.delta = {d.x, d.y, d.z, 0};
    uint32_t code = 0;
    if (!GuardedCall(&Invoke, &c, &code)) {
        g_off = true;  // the engine may have been in the middle of a query: never again this session
        platform::log::Warn("ray: fault 0x{:08X} with filter 0x{:X} - off", code, filter);
        return No("fault");
    }
    const Vec3 at{c.out.x, c.out.y, c.out.z};
    if (!c.hit) return No("nothing hit");
    if (!Finite(at)) return No("result is not a position");
    // a true hit lies on the segment; anything else means the result is not what we think it is
    const Vec3 a{at.x - from.x, at.y - from.y, at.z - from.z};
    const float along = (a.x * d.x + a.y * d.y + a.z * d.z) / length;
    const float off = std::hypot(a.x - d.x / length * along, a.y - d.y / length * along, a.z - d.z / length * along);
    if (along < -0.1f || along > length + 0.1f || off > 0.1f) return No("result is not on the segment");
    return Hit{at, std::max(0.f, along), c.surface};
}

std::optional<Hit> Cast(const Vec3& from, const Vec3& to) {
    return g_filters.empty() ? std::nullopt : CastWith(g_filters.front(), from, to);
}

bool Calibrate(const Vec3& feet, bool all) {
    g_thread = GetCurrentThreadId();
    g_filters.clear();
    // From 2.5 m up: above the player's body (a filter that sees bodies stops there), but still under most ceilings.
    const Vec3 from{feet.x, feet.y + 2.5f, feet.z}, to{feet.x, feet.y - 1.5f, feet.z};
    const auto fits = [&](uint32_t f) { const auto h = CastWith(f, from, to); return h && std::abs(h->at.y - feet.y) < 0.4f; };
    if (fits(kGameFilter)) g_filters.push_back(kGameFilter);
    if (g_filters.empty() || all)
        for (uint32_t f = 1; f < 64 && !g_off; ++f) if (fits(f)) g_filters.push_back(f);
    if (g_off) g_filters.clear();
    platform::log::Info("ray: {}", State());
    return !g_filters.empty();
}

const std::vector<uint32_t>& Filters() { return g_filters; }

std::string State() {
    if (g_off) return "off (wrong code or a fault, see the warning)";
    if (g_filters.empty()) return std::format("no filter meets the ground at the player's feet (last: {})", g_why);
    std::string s = "filters that meet the ground:";
    for (const uint32_t f : g_filters) s += std::format(" 0x{:X}", f);
    return s;
}

}  // namespace nbl::game::ray
