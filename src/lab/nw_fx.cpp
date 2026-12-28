#include "lab/nw_fx.hpp"

#include <algorithm>
#include <cmath>

namespace nbl::lab::nw_fx {
namespace {
std::wstring g_root;
constexpr float kPi = 3.14159265f;
Vec3 Add(const Vec3& a, const Vec3& b, float k = 1) { return {a.x + b.x * k, a.y + b.y * k, a.z + b.z * k}; }
Vec3 Sub(const Vec3& a, const Vec3& b) { return Add(a, b, -1); }
float Dot(const Vec3& a, const Vec3& b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
Vec3 Cross(const Vec3& a, const Vec3& b) { return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x}; }
Vec3 Unit(const Vec3& a) { const float n = std::sqrt(Dot(a, a)); return n > 1e-6f ? Vec3{a.x / n, a.y / n, a.z / n} : Vec3{0, 1, 0}; }
float Rnd(uint32_t seed, uint32_t i) {  // 0..1, the same every frame
    uint32_t h = seed * 374761393u + i * 668265263u;
    h = (h ^ (h >> 13)) * 1274126177u;
    return float((h ^ (h >> 16)) & 0xFFFFFF) / float(0xFFFFFF);
}
constexpr Col kFire{1.05f, 0.27f, 0.03f}, kHot{2.4f, 1.15f, 0.3f}, kAmber{0.75f, 0.2f, 0.025f}, kTeal{0.03f, 0.42f, 0.36f}, kIron{0.05f, 0.045f, 0.042f}, kBrass{0.34f, 0.21f, 0.08f};
}  // namespace

void Init(const std::wstring& root) {
    g_root = root + L"/data/nightwatch/";
    platform::overlay::PreloadTextures({g_root + L"glow.etdi", g_root + L"puff.etdi", g_root + L"ring.etdi", g_root + L"streak.etdi"});
}

Scene::Scene(const game::Camera& c, float width, float height) : cam_(c) {
    const float m[16] = {c.right.x, c.right.y, c.right.z, std::tan(c.fov * .5f), c.up.x, c.up.y, c.up.z, width / std::max(1.f, height),
                         c.forward.x, c.forward.y, c.forward.z, 0, c.position.x, c.position.y, c.position.z, 0};
    std::copy(std::begin(m), std::end(m), frame_.camera);
    frame_.nearZ = std::min(c.nearZ, c.farZ);
}

void Scene::Quad(const char* texture, const Vec3 (&p)[4], Col c, float a, int blend) {
    if (a <= 0.003f || frame_.vertices.size() > 24000) return;
    if (frame_.draws.empty() || bound_ != texture || blend_ != blend) {
        const auto t = *texture ? platform::overlay::GetTexture(g_root + std::wstring(texture, texture + std::char_traits<char>::length(texture)) + L".etdi") : platform::overlay::WhiteTexture();
        if (!t.id) return;
        platform::overlay::WorldDraw d;
        d.textures[0] = t.id;
        for (const int i : {0, 1, 2, 3, 4, 6, 7, 8, 16, 17}) d.material[i] = 1;
        d.material[5] = 2;  // the texture's own colour x the vertex colour
        d.blend = blend;
        d.first = unsigned(frame_.indices.size());
        frame_.draws.push_back(d);
        bound_ = texture;
        blend_ = blend;
    }
    const auto base = unsigned(frame_.vertices.size());
    static constexpr float u[4] = {0, 1, 1, 0}, v[4] = {0, 0, 1, 1};
    for (int i = 0; i < 4; ++i) frame_.vertices.push_back({p[i].x, p[i].y, p[i].z, u[i], v[i], c.r, c.g, c.b, std::min(a, 1.f)});
    for (const unsigned i : {0u, 1u, 2u, 0u, 2u, 3u}) frame_.indices.push_back(base + i);
    frame_.draws.back().count += 6;
}

void Scene::Puff(const Vec3& at, float radius, float turn, Col c, float a, bool add) {
    const float s = std::sin(turn) * radius, k = std::cos(turn) * radius;
    const Vec3 x = Add(Vec3{cam_.right.x * k, cam_.right.y * k, cam_.right.z * k}, cam_.up, s), y = Add(Vec3{cam_.up.x * k, cam_.up.y * k, cam_.up.z * k}, cam_.right, -s);
    Quad("puff", {Sub(Add(at, y), x), Add(Add(at, y), x), Add(Sub(at, y), x), Sub(Sub(at, y), x)}, c, a, add ? 1 : 0);
}
void Scene::Glow(const Vec3& at, float radius, Col c, float a) {
    const Vec3 x{cam_.right.x * radius, cam_.right.y * radius, cam_.right.z * radius}, y{cam_.up.x * radius, cam_.up.y * radius, cam_.up.z * radius};
    Quad("glow", {Sub(Add(at, y), x), Add(Add(at, y), x), Add(Sub(at, y), x), Sub(Sub(at, y), x)}, c, a, 1);
}
void Scene::Beam(const Vec3& a, const Vec3& b, float width, Col c, float alpha) {
    const Vec3 side = Unit(Cross(Sub(b, a), Sub(Add(a, Sub(b, a), 0.5f), cam_.position)));
    Quad("streak", {Add(a, side, -width), Add(a, side, width), Add(b, side, width), Add(b, side, -width)}, c, alpha, 1);
}
void Scene::Ring(const Vec3& at, float r, Col c, float a) {
    const float y = at.y + 0.22f;  // over small bumps and most grass roots
    Quad("ring", {{at.x - r, y, at.z - r}, {at.x + r, y, at.z - r}, {at.x + r, y, at.z + r}, {at.x - r, y, at.z + r}}, c, a, 1);
}

void Scene::Sparks(const Vec3& at, const Vec3& out, float age, float life, int count, float speed, uint32_t seed) {
    for (int i = 0; i < count; ++i) {
        const auto n = uint32_t(i) * 5;
        const float mine = life * (0.45f + 0.55f * Rnd(seed, n + 4));
        if (age >= mine) continue;
        const Vec3 dir = Unit({out.x + Rnd(seed, n) * 2 - 1, out.y + Rnd(seed, n + 1) * 2 - 1, out.z + Rnd(seed, n + 2) * 2 - 1});
        const float v = speed * (0.4f + 0.6f * Rnd(seed, n + 3)), drag = 1.6f, way = v * (1 - std::exp(-drag * age)) / drag, fall = 4.9f * age * age;
        const Vec3 p{at.x + dir.x * way, at.y + dir.y * way - fall, at.z + dir.z * way};
        const float now = v * std::exp(-drag * age), left = 1 - age / mine;
        Beam(Add(p, {dir.x * now, dir.y * now - 9.8f * age, dir.z * now}, -0.035f), p, 0.018f + 0.0012f * speed, {1.8f, 0.35f + 0.5f * left, 0.05f}, left);
    }
}

void Scene::Blast(const Vec3& at, float R, float age, uint32_t seed) {
    const float life = BlastLife(R), big = R > 4 ? 1.f : 0.f;
    const Vec3 mid{at.x, at.y + R * 0.25f, at.z};
    for (int i = 0; i < 12 + int(6 * big); ++i) {  // smoke first: it lies behind the fire
        const auto n = 100 + uint32_t(i) * 4;
        const float born = 0.06f + 0.16f * Rnd(seed, n + 3), k = (age - born) / (life - born);
        if (k <= 0 || k >= 1) continue;
        const float a = Rnd(seed, n) * 2 * kPi, far = R * (0.15f + 0.55f * Rnd(seed, n + 1)) * (1 - std::pow(1 - k, 3.f)), up = R * (0.1f + 0.75f * Rnd(seed, n + 2)) * (0.35f + k);
        const float warm = std::max(0.f, 0.35f - k) * 1.2f;
        Puff({at.x + std::cos(a) * far, at.y + up, at.z + std::sin(a) * far}, R * (0.26f + 0.34f * k), a + k * (Rnd(seed, n + 1) - 0.5f) * 2, {0.05f + warm, 0.045f + warm * 0.35f, 0.042f + warm * 0.06f},
             0.62f * (1 - k) * std::min(1.f, k * 9), false);
    }
    const float fire = 0.42f + 0.2f * big;
    if (age < fire) for (int i = 0; i < 14; ++i) {
        const auto n = 300 + uint32_t(i) * 4;
        const float k = age / fire * (0.75f + 0.5f * Rnd(seed, n + 3));
        if (k >= 1) continue;
        const float a = Rnd(seed, n) * 2 * kPi, far = R * 0.62f * Rnd(seed, n + 1) * (1 - (1 - k) * (1 - k)), up = R * 0.55f * Rnd(seed, n + 2) * (0.3f + k);
        Puff({at.x + std::cos(a) * far, at.y + up, at.z + std::sin(a) * far}, R * (0.2f + 0.24f * k), a, {kFire.r * (1.2f - k), kFire.g * (1.15f - k), kFire.b * (1.05f - k)}, 1 - k * k, true);
    }
    if (age < 0.16f) Glow(mid, R * (0.8f + 2.5f * age), kHot, 1 - age / 0.16f);
    if (age < 0.5f) Glow(mid, R * 1.5f, kAmber, 0.5f * (1 - age / 0.5f));  // light on its surroundings
    if (age < 0.38f) { const float k = age / 0.38f; Ring(at, R * (0.25f + 0.85f * (1 - (1 - k) * (1 - k))), kAmber, 0.9f * (1 - k)); }
    Sparks(mid, {0, 0.7f, 0}, age, 1.1f + 0.5f * big, 26 + int(22 * big), 5 + R * 1.6f, seed);
}

void Scene::Meteor(const Vec3& ground, float left, float size) {
    if (left <= 0 || left > 0.55f) return;
    const Vec3 dir = Unit({0.42f, 1, 0.25f}), at = Add(ground, dir, left * 95), tail = Add(at, dir, 7 + size * 2);
    Beam(tail, at, 0.28f * size, kFire, 0.9f);
    Beam(Add(at, dir, 3), at, 0.13f * size, kHot, 1);
    Glow(at, 0.75f * size, kHot, 1);
    Glow(at, 2.4f * size, kAmber, 0.5f);
}

void Scene::Pillar(const Vec3& foot, float radius, float t, float a) {
    if (a <= 0) return;
    const float flicker = 0.9f + 0.1f * std::sin(t * 31) * std::sin(t * 17.3f);
    const Vec3 top{foot.x, foot.y + 110, foot.z}, low{foot.x, foot.y - 25, foot.z};  // the streak fades toward both ends
    Beam(low, top, radius * 1.5f, kAmber, 0.45f * a * flicker);
    Beam(low, top, radius * 0.85f, kFire, 0.8f * a * flicker);
    Beam(low, top, radius * 0.4f, kHot, a);
    if (radius < 0.5f) return;
    Glow({foot.x, foot.y + 0.8f, foot.z}, radius * 1.5f, kHot, 0.8f * a * flicker);
    Glow({foot.x, foot.y + 1, foot.z}, radius * 3.6f, kAmber, 0.5f * a);
    for (uint32_t i = 0; i < 14; ++i) {  // flames running out from the foot
        const float k = std::fmod(t * (1.3f + 0.6f * Rnd(41, i)) + Rnd(42, i), 1.f), w = Rnd(43, i) * 2 * kPi + std::floor(t * 1.3f) * 2.4f, r = radius * (0.25f + 0.8f * k);
        Puff({foot.x + std::cos(w) * r, foot.y + 0.3f + k * radius * 0.5f, foot.z + std::sin(w) * r}, radius * (0.3f + 0.25f * k), w + t, {kFire.r * (1.2f - k), kFire.g * (1.1f - k), kFire.b * (1.f - k)}, std::sin(k * kPi) * a, true);
    }
    for (uint32_t i = 0; i < 10; ++i) {  // sparks drawn up into the light
        const float k = std::fmod(t * (0.8f + 0.5f * Rnd(51, i)) + Rnd(52, i), 1.f), w = Rnd(53, i) * 2 * kPi + k * 5;
        Glow({foot.x + std::cos(w) * radius * (1 - 0.6f * k), foot.y + k * 7, foot.z + std::sin(w) * radius * (1 - 0.6f * k)}, 0.09f, {1.8f, 0.6f, 0.08f}, std::sin(k * kPi) * a);
    }
}
void Scene::Spear(const Vec3& foot, float age, float life) {
    const float k = std::clamp(age / life, 0.f, 1.f), a = (1 - k) * (1 - k);
    const Vec3 top{foot.x, foot.y + 130, foot.z}, low{foot.x, foot.y - 30, foot.z};
    Beam(low, top, 1.9f * (1 - 0.5f * k), kFire, a);
    Beam(low, top, 0.55f * (1 - 0.8f * k), {4, 2.8f, 1.5f}, a);
    if (age < 0.2f) Glow({foot.x, foot.y + 1, foot.z}, 7, kHot, 1 - age / 0.2f);
}
void Scene::Bomb(const Vec3& ground, float left, float fuse) {
    if (left > 0.6f) return;
    const Vec3 dir = Unit({0.359f, 0.91f, 0.214f}), nose = Add(ground, dir, std::max(0.f, left) * 85 - 0.45f), tail = Add(nose, dir, 2.7f);
    if (left > 0) { Beam(Add(tail, dir, 9), tail, 0.5f, {0.35f, 0.3f, 0.27f}, 0.4f); }
    const float beat = left > 0 ? 0.f : 0.5f + 0.5f * std::sin(fuse * fuse * 60);  // its light beats faster and faster
    const Vec3 lamp = Add(tail, dir, 0.35f);
    const float light = 0.25f + beat;
    Bar(Add(nose, dir, 0.35f), Add(nose, dir, 2.0f), 0.40f, kIron, lamp, light, 1);
    Bar(nose, Add(nose, dir, 0.4f), 0.24f, kBrass, lamp, light, 1);
    Bar(Add(nose, dir, 1.9f), tail, 0.2f, kIron, lamp, light, 1);
    const Vec3 x = Unit(Cross(dir, {1, 0, 0})), y = Cross(dir, x);
    for (const Vec3& f : {x, y}) Bar(Add(Add(tail, f, -0.55f), dir, -0.2f), Add(Add(tail, f, 0.55f), dir, -0.2f), 0.07f, kBrass, lamp, light, 1);
    Solid();
    if (left > 0) return;
    Glow(lamp, 0.35f + 0.25f * beat, {2.6f, 0.35f, 0.05f}, 0.4f + 0.6f * beat);
    Glow(lamp, 2.5f, {0.9f, 0.1f, 0.02f}, 0.35f * beat);
    for (uint32_t i = 0; i < 8; ++i) {  // the dust it raised
        const float k = std::min(1.f, fuse * 1.1f), w = Rnd(61, i) * 2 * kPi, r = 0.6f + 2.4f * (1 - (1 - k) * (1 - k));
        Puff({ground.x + std::cos(w) * r, ground.y + 0.3f + 0.6f * k, ground.z + std::sin(w) * r}, 0.6f + 0.9f * k, w, {0.09f, 0.08f, 0.07f}, 0.5f * (1 - k), false);
    }
}
void Scene::Rocket(const Vec3& at, const Vec3& dir, float age, uint32_t seed) {
    const float flicker = 0.85f + 0.15f * std::sin(age * 90 + float(seed));
    const Vec3 tail = Add(at, dir, -1.1f);
    for (int i = 0; i < 9; ++i) Puff(Add(tail, dir, -1.3f * float(i + 1)), 0.22f + 0.09f * float(i), age * 3 + float(i), {0.09f, 0.08f, 0.075f}, 0.4f * (1 - float(i) / 9), false);
    Bar(tail, at, 0.11f, kIron, Add(tail, dir, -0.3f), 0.6f, 1);
    Bar(at, Add(at, dir, 0.3f), 0.06f, kBrass, tail, 0.6f, 1);
    Solid();
    Beam(Add(tail, dir, -5), tail, 0.22f, kFire, flicker);
    Beam(Add(tail, dir, -2), tail, 0.12f, kHot, flicker);
    Glow(tail, 0.5f, kHot, flicker);
    Glow(tail, 1.9f, kAmber, 0.45f);
}

void Scene::Beacon(const Vec3& at, float t, bool landed) {
    Glow(Add(at, {0, 0.15f, 0}), 0.2f, {0.8f, 1.8f, 1.7f}, 1);
    Glow(Add(at, {0, 0.15f, 0}), 0.75f, kTeal, 0.55f + 0.2f * std::sin(t * 9));
    if (!landed) return;
    const Vec3 top{at.x, at.y + 22, at.z}, foot{at.x, at.y - 6, at.z};  // the streak fades toward both ends
    Beam(foot, top, 0.32f, kTeal, 0.28f + 0.08f * std::sin(t * 7));
    Beam(foot, top, 0.07f, {0.3f, 1.2f, 1.1f}, 0.6f);
    for (uint32_t i = 0; i < 9; ++i) {  // motes climbing the light
        const float k = std::fmod(t * (0.35f + 0.3f * Rnd(5, i)) + Rnd(6, i), 1.f), a = Rnd(7, i) * 2 * kPi + t;
        Glow({at.x + std::cos(a) * 0.3f, at.y + 0.2f + k * 3.6f, at.z + std::sin(a) * 0.3f}, 0.05f, {0.2f, 1.1f, 1.f}, std::sin(k * kPi));
    }
}

void Scene::Face(const Vec3& a, const Vec3& b, const Vec3& c, const Vec3& n, Col col, const Vec3& lamp, float light, float alpha) {
    const Vec3 mid{(a.x + b.x + c.x) / 3, (a.y + b.y + c.y) / 3, (a.z + b.z + c.z) / 3};
    if (Dot(n, Sub(cam_.position, mid)) <= 0) return;  // seen from behind
    Tri t{};
    t.depth = Dot(Sub(mid, cam_.position), cam_.forward);
    const Vec3* p[3] = {&a, &b, &c};
    for (int i = 0; i < 3; ++i) {
        const Vec3 d = Sub(lamp, *p[i]);
        const float r2 = Dot(d, d), sky = 0.10f + 0.09f * std::max(0.f, n.y), glow = light * std::max(0.12f, Dot(n, Unit(d)) * 0.5f + 0.5f) / (0.25f + 2.5f * r2);
        t.v[i] = {p[i]->x, p[i]->y, p[i]->z, 0.5f, 0.5f, col.r * (sky + glow * 1.9f), col.g * (sky + glow * 0.95f), col.b * (sky * 1.3f + glow * 0.3f), alpha};
    }
    solid_.push_back(t);
}
void Scene::Lathe(const Vec3& at, const std::vector<std::pair<float, float>>& profile, int sides, Col c, const Vec3& lamp, float light, float alpha) {
    for (size_t j = 0; j + 1 < profile.size(); ++j) {
        const auto [r0, y0] = profile[j];
        const auto [r1, y1] = profile[j + 1];
        for (int i = 0; i < sides; ++i) {
            const float a = 2 * kPi * float(i) / float(sides), b = 2 * kPi * float(i + 1) / float(sides), m = (a + b) / 2;
            const auto on = [&](float r, float y, float w) { return Vec3{at.x + std::cos(w) * r, at.y + y, at.z + std::sin(w) * r}; };
            const Vec3 n = Unit({std::cos(m) * (y1 - y0), r0 - r1, std::sin(m) * (y1 - y0)});
            Face(on(r0, y0, a), on(r0, y0, b), on(r1, y1, b), n, c, lamp, light, alpha);
            Face(on(r0, y0, a), on(r1, y1, b), on(r1, y1, a), n, c, lamp, light, alpha);
        }
    }
}
void Scene::Bar(const Vec3& a, const Vec3& b, float r, Col c, const Vec3& lamp, float light, float alpha) {
    const Vec3 dir = Unit(Sub(b, a)), x = Unit(Cross(dir, std::abs(dir.y) > 0.9f ? Vec3{1, 0, 0} : Vec3{0, 1, 0})), y = Cross(dir, x);
    for (int i = 0; i < 4; ++i) {
        const auto side = [&](int k) { const float w = kPi / 2 * float(k) + kPi / 4; return Vec3{(x.x * std::cos(w) + y.x * std::sin(w)) * r, (x.y * std::cos(w) + y.y * std::sin(w)) * r, (x.z * std::cos(w) + y.z * std::sin(w)) * r}; };
        const Vec3 s = side(i), t = side(i + 1), n = Unit(Add(s, t));
        Face(Add(a, s), Add(a, t), Add(b, t), n, c, lamp, light, alpha);
        Face(Add(a, s), Add(b, t), Add(b, s), n, c, lamp, light, alpha);
    }
}
void Scene::Solid() {
    std::stable_sort(solid_.begin(), solid_.end(), [](const Tri& a, const Tri& b) { return a.depth > b.depth; });
    platform::overlay::WorldDraw d;
    d.textures[0] = platform::overlay::WhiteTexture().id;
    for (const int i : {0, 1, 2, 3, 4, 6, 7, 8, 16, 17}) d.material[i] = 1;
    d.material[5] = 2;
    d.first = unsigned(frame_.indices.size());
    for (const auto& t : solid_) for (const auto& v : t.v) { frame_.indices.push_back(unsigned(frame_.vertices.size())); frame_.vertices.push_back(v); }
    d.count = unsigned(solid_.size() * 3);
    if (d.count) frame_.draws.push_back(d);
    solid_.clear();
    bound_.clear();
    blend_ = -1;
}

void Scene::Lantern(const Vec3& at, float t, float left) {
    const float rise = std::min(1.f, t / 0.35f), grow = 1 - (1 - rise) * (1 - rise);           // unfolds out of the ground
    const Vec3 foot{at.x, at.y - (1 - grow) * 2.4f, at.z}, lamp{foot.x, foot.y + 1.93f, foot.z};
    const float flicker = 0.86f + 0.14f * std::sin(t * 13) * std::sin(t * 7.3f), light = 0.85f * left * flicker;
    for (int i = 0; i < 3; ++i) {                                                                // tripod, post, housing
        const float a = 2 * kPi / 3 * float(i) + 0.4f;
        Bar({foot.x + std::cos(a) * 0.5f, foot.y - 0.1f, foot.z + std::sin(a) * 0.5f}, {foot.x, foot.y + 0.62f, foot.z}, 0.032f, kIron, lamp, light, left);
    }
    Lathe(foot, {{0.045f, 0.4f}, {0.045f, 1.5f}}, 8, kIron, lamp, light, left);
    Lathe(foot, {{0.f, 0.5f}, {0.09f, 0.56f}, {0.09f, 0.66f}, {0.045f, 0.72f}}, 8, kBrass, lamp, light, left);
    Lathe(foot, {{0.f, 1.47f}, {0.1f, 1.5f}, {0.24f, 1.6f}, {0.24f, 1.67f}, {0.f, 1.67f}}, 8, kBrass, lamp, light, left);
    Lathe(foot, {{0.f, 2.2f}, {0.27f, 2.2f}, {0.27f, 2.25f}, {0.13f, 2.42f}, {0.06f, 2.46f}, {0.05f, 2.55f}, {0.f, 2.6f}}, 8, kBrass, lamp, light, left);
    for (int i = 0; i < 4; ++i) {
        const float a = kPi / 2 * float(i) + 0.39f;
        Bar({foot.x + std::cos(a) * 0.2f, foot.y + 1.66f, foot.z + std::sin(a) * 0.2f}, {foot.x + std::cos(a) * 0.2f, foot.y + 2.21f, foot.z + std::sin(a) * 0.2f}, 0.014f, kIron, lamp, light, left);
    }
    Solid();
    Glow(lamp, 0.34f, kHot, left * flicker);                                                      // the flame behind the glass
    Puff(Add(lamp, {0, 0.02f, 0}), 0.24f, t * 1.7f, kFire, 0.8f * left, true);
    Glow(lamp, 1.5f, kAmber, 0.34f * left * flicker);
    Glow({at.x, at.y + 0.1f, at.z}, 1.9f, {0.4f, 0.12f, 0.02f}, 0.3f * left);
}

void Scene::Vial(const Vec3& at, float t, Col tint) {
    const float grow = std::min(1.f, t / 0.3f), bob = 0.05f * std::sin(t * 2.1f), light = 0.9f + 0.2f * std::sin(t * 3);
    const Vec3 foot{at.x, at.y + 0.16f * grow + bob, at.z}, lamp{foot.x, foot.y + 0.17f, foot.z};
    Lathe(foot, {{0.f, 0.f}, {0.09f, 0.01f}, {0.14f, 0.07f}, {0.15f, 0.14f}, {0.12f, 0.21f}, {0.055f, 0.27f}, {0.05f, 0.35f}, {0.f, 0.35f}}, 14,
          {tint.r * 0.5f, tint.g * 0.5f, tint.b * 0.5f}, lamp, light, 1);
    Lathe(foot, {{0.f, 0.33f}, {0.07f, 0.33f}, {0.075f, 0.37f}, {0.f, 0.37f}}, 10, kBrass, lamp, light, 1);
    Lathe(foot, {{0.f, 0.37f}, {0.04f, 0.37f}, {0.045f, 0.43f}, {0.f, 0.44f}}, 8, {0.2f, 0.11f, 0.05f}, lamp, light, 1);
    Solid();
    Glow(lamp, 0.42f, tint, 0.75f * grow);
    Glow(lamp, 1.1f, tint, 0.2f * light * grow);
    Ring(at, 0.55f, tint, 0.35f * grow);
    for (int i = 0; i < 4; ++i) {   // motes that rise from it
        const float k = std::fmod(t * 0.45f + float(i) * 0.25f, 1.f), a = float(i) * 1.7f + t * 0.6f;
        Glow({at.x + std::cos(a) * 0.22f, foot.y + 0.2f + k * 1.1f, at.z + std::sin(a) * 0.22f}, 0.045f, tint, (1 - k) * std::min(1.f, k * 6));
    }
}

void Scene::Brazier(const Vec3& at, float t, float left) {
    const float rise = std::min(1.f, t / 0.35f), grow = 1 - (1 - rise) * (1 - rise);
    const Vec3 foot{at.x, at.y - (1 - grow) * 1.2f, at.z}, lamp{foot.x, foot.y + 1.15f, foot.z};
    const float flicker = 0.85f + 0.15f * std::sin(t * 11) * std::sin(t * 6.1f), light = 1.1f * left * flicker;
    for (int i = 0; i < 3; ++i) {
        const float a = 2 * kPi / 3 * float(i);
        Bar({foot.x + std::cos(a) * 0.52f, foot.y - 0.1f, foot.z + std::sin(a) * 0.52f}, {foot.x + std::cos(a) * 0.3f, foot.y + 0.78f, foot.z + std::sin(a) * 0.3f}, 0.034f, kIron, lamp, light, left);
    }
    Lathe(foot, {{0.f, 0.52f}, {0.2f, 0.55f}, {0.38f, 0.7f}, {0.44f, 0.86f}, {0.47f, 0.86f}, {0.47f, 0.92f}, {0.4f, 0.92f}, {0.34f, 0.82f}, {0.f, 0.8f}}, 12, kBrass, lamp, light, left);
    Solid();
    Glow({foot.x, foot.y + 0.9f, foot.z}, 0.42f, kFire, 0.9f * left);
    for (uint32_t i = 0; i < 11; ++i) {
        const float k = std::fmod(t * (1.1f + 0.5f * Rnd(11, i)) + Rnd(12, i), 1.f), a = Rnd(13, i) * 2 * kPi, r = 0.2f * Rnd(14, i) * (1 - k * 0.6f);
        Puff({foot.x + std::cos(a) * r, foot.y + 0.88f + k * 0.85f, foot.z + std::sin(a) * r}, 0.25f * (1 - 0.55f * k), a + t, {kFire.r * (1.1f - k), kFire.g * (1 - k), kFire.b * (0.9f - k * 0.8f)}, std::sin(k * kPi) * left, true);
    }
    for (uint32_t i = 0; i < 8; ++i) {
        const float k = std::fmod(t * (0.35f + 0.25f * Rnd(21, i)) + Rnd(22, i), 1.f), a = Rnd(23, i) * 2 * kPi + k * 2;
        Glow({foot.x + std::cos(a) * (0.2f + 0.4f * k), foot.y + 1 + k * 2.2f, foot.z + std::sin(a) * (0.2f + 0.4f * k)}, 0.05f, {1.8f, 0.6f, 0.08f}, std::sin(k * kPi) * left);
    }
    Glow(lamp, 1.7f, kAmber, 0.36f * left * flicker);
}

void Scene::Submit() { if (!frame_.draws.empty()) platform::overlay::AppendWorld(std::move(frame_)); }
}  // namespace nbl::lab::nw_fx
