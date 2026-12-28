#include "game/camera.hpp"

#include <cmath>
#include <format>
#include "game/memory.hpp"
#include "game/singleton.hpp"

namespace nbl::game {
namespace {
constexpr int kSlots = 31;  // CSCamera + 0x8 .. 0x100: every pointer field that leads to a camera (CSPersCam +0x10 layout)
struct RawCam {
    float m[4][4];
    float fov, aspect, farZ, nearZ;
};
std::optional<RawCam> ReadCam(int slot) {
    const uintptr_t camera = singletons::Instance("CSCamera");
    if (!camera) return std::nullopt;
    const auto cam = ReadPtr(camera + 0x8 + static_cast<uintptr_t>(slot) * 8);
    if (!cam) return std::nullopt;
    return Read<RawCam>(*cam + 0x10);
}
float Length(const Vec3& v) { return std::sqrt(v.x * v.x + v.y * v.y + v.z * v.z); }
bool Plausible(const RawCam& r) {
    for (int i = 0; i < 3; ++i) {
        const float l = Length({r.m[i][0], r.m[i][1], r.m[i][2]});
        if (!std::isfinite(l) || std::abs(l - 1) > 0.05f) return false;
    }
    return std::isfinite(r.m[3][0]) && r.fov > 0.1f && r.fov < 3.0f;
}
}  // namespace

std::optional<Camera> MainCamera(const Vec3* near) {
    std::optional<Camera> best;
    float bestDist = 1e9f;
    for (int slot = 0; slot < kSlots; ++slot) {
        const auto r = ReadCam(slot);
        if (!r || !Plausible(*r) || (r->m[3][0] == 0 && r->m[3][1] == 0 && std::abs(r->m[3][2]) < 1e-3f)) continue;
        Camera c;
        c.right = {r->m[0][0], r->m[0][1], r->m[0][2]};
        c.up = {r->m[1][0], r->m[1][1], r->m[1][2]};
        c.forward = {r->m[2][0], r->m[2][1], r->m[2][2]};
        c.position = {r->m[3][0], r->m[3][1], r->m[3][2]};
        c.fov = r->fov;
        c.aspect = r->aspect > 0.2f && r->aspect < 5 ? r->aspect : 16.f / 9.f;
        c.nearZ = r->nearZ;
        c.farZ = r->farZ;
        c.slot = slot;
        const float d = near ? Length({c.position.x - near->x, c.position.y - near->y, c.position.z - near->z}) : float(slot);
        if (d < bestDist) { bestDist = d; best = c; }
    }
    return best;
}

std::string DescribeCameras() {
    std::string out;
    for (int slot = 0; slot < kSlots; ++slot) {
        const auto r = ReadCam(slot);
        if (!r || !Plausible(*r)) continue;
        out += std::format("[{}] pos ({:.1f},{:.1f},{:.1f}) fwd ({:.2f},{:.2f},{:.2f}) right ({:.2f},{:.2f},{:.2f}) fov {:.3f} aspect {:.3f} far {:.1f} near {:.3f}{} ",
                           slot, r->m[3][0], r->m[3][1], r->m[3][2], r->m[2][0], r->m[2][1], r->m[2][2], r->m[0][0], r->m[0][1], r->m[0][2],
                           r->fov, r->aspect, r->farZ, r->nearZ, Plausible(*r) ? "" : " (implausible)");
    }
    return out;
}

std::optional<Projected> Project(const Camera& c, const Vec3& p, float width, float height) {
    const Vec3 d{p.x - c.position.x, p.y - c.position.y, p.z - c.position.z};
    const float x = d.x * c.right.x + d.y * c.right.y + d.z * c.right.z;
    const float y = d.x * c.up.x + d.y * c.up.y + d.z * c.up.z;
    const float z = d.x * c.forward.x + d.y * c.forward.y + d.z * c.forward.z;
    if (z < 0.05f) return std::nullopt;
    const float t = std::tan(c.fov * 0.5f);
    const float aspect = width / std::max(1.f, height);
    return Projected{width * 0.5f * (1 + x / (z * t * aspect)), height * 0.5f * (1 - y / (z * t)), z};
}

}  // namespace nbl::game
