#include "lab/mc_fx.hpp"
#include "lab/flat_world.hpp"

#include <algorithm>
#include <array>
#include <atomic>
#include <cmath>
#include <filesystem>
#include <format>
#include <fstream>
#include <mutex>
#include <random>
#include <unordered_map>
#include <vector>
#include <imgui.h>
#include <nlohmann/json.hpp>
#include "game/camera.hpp"
#include "platform/d3d12_overlay.hpp"
#include "platform/log.hpp"

namespace nbl::lab::mc_fx {
namespace {
namespace fs = std::filesystem;
using game::Vec3;
constexpr float kTick = 1.f / 20;

struct Particle {
    const std::vector<std::wstring>* frames = nullptr;
    Vec3 pos, prev, vel;
    int age = 0, lifetime = 1;
    float gravity = 0, friction = .98f, quad = .1f, r = 1, g = 1, b = 1, a = 1;
    bool spriteFromAge = true;
    std::string seed;  // emitter particles (explosion_emitter) spawn others while they live
    bool portal = false;  // PortalParticle: a path from the spawn point, not physics
    Vec3 start;
    int frame = 0;
};
struct DrawItem { std::wstring tex; ImVec2 p[4]; ImU32 color; float depth; ImVec2 uv[4] = {{0, 0}, {1, 0}, {1, 1}, {0, 1}}; float far_[2] = {0, 0}; };  // far_: own distances of a beam's two ends

// 3D models of projectile entities (tools/minecraft/mc_particles.py: baked quads in block units, model axes as the
// game's: an arrow lies along +X).
struct Model { std::wstring texture; std::vector<std::array<std::array<float, 5>, 4>> quads; bool billboard = false; };
struct ArrowInstance {
    Vec3 pos, prev, vel;
    float groundY = 0, homing = 0, homingStop = 0;
    bool stuck = false;
    int life = 0;
    uintptr_t owner = 0;
    std::string kind;
};

std::mt19937 rng{std::random_device{}()};
float Rand() { return std::uniform_real_distribution<float>(0, 1)(rng); }
float Gauss() { return std::normal_distribution<float>(0, 1)(rng); }
int RandInt(int n) { return n <= 1 ? 0 : std::uniform_int_distribution<int>(0, n - 1)(rng); }

fs::path g_dir;
std::unordered_map<std::string, std::vector<std::wstring>> g_sprites;  // particle type -> sprite frames
bool g_loaded = false;
std::vector<Particle> g_live;
std::unordered_map<std::string, Model> g_models;
std::vector<ArrowInstance> g_arrows;
std::vector<std::pair<uintptr_t, Impact>> g_impacts;
// EvokerFangs: warmup ticks, then the bite (client animation from the attack event, damage 8 ticks later), 22 ticks
struct FangInstance { Vec3 pos; float yaw = 0; int warmup = 0, life = 22; bool started = false; uintptr_t owner = 0; };
std::vector<FangInstance> g_fangs;
struct HurtingInstance { Vec3 pos, prev, vel; float accel = .1f, inertia = .95f, groundY = 0; std::string model, kind; uintptr_t owner = 0; int life = 0; };
std::vector<HurtingInstance> g_hurting;
struct CloudInstance { Vec3 pos; float radius = 3, perTick = 0; int age = 0, duration = 600; std::string particle, kind; uintptr_t owner = 0; };
std::vector<CloudInstance> g_clouds;
struct BallisticInstance { Vec3 pos, prev, vel; float gravity = 0, drag = 0, radius = .1f, ttl = 4, groundY = 0, spin = 0, angle = 0, age = 0;
                          std::string model, kind; uintptr_t owner = 0; bool done = false; };
std::vector<BallisticInstance> g_ballistic;
float g_fixedAccum = 0, g_fixedPartial = 0;
constexpr float kFixed = .02f;  // Unity fixedDeltaTime (Valheim projectiles move in FixedUpdate)
struct AreaInstance { Vec3 pos; float radius = 3, ttl = 10, interval = 1, age = 0, next = 0, r = 1, g = 1, b = 1; std::string kind; uintptr_t owner = 0; };
std::vector<AreaInstance> g_areas;
struct BeamDraw { Vec3 a, b; float width; uint32_t rgba = 0; };
std::vector<BeamDraw> g_beams;
struct PosedDraw { std::string model; Vec3 at, forward; float shimmer = 0; };
std::vector<PosedDraw> g_posed;
float g_shimmer = 0;  // seconds, for the bands of enchanted items
struct SoftInstance { std::wstring tex; Vec3 pos, vel; SoftLook look; float age = 0, angle = 0, spin = 0; bool spark = false; };
std::vector<SoftInstance> g_soft;
std::filesystem::path g_softDir;
float g_accum = 0, g_partial = 0;
std::mutex g_drawMutex;
std::vector<DrawItem> g_draw;
std::optional<game::Camera> g_drawCam;  // the camera they were laid out with
std::atomic<float> g_width{1920}, g_height{1080};

void LoadSprites() {
    if (g_loaded) return;
    g_loaded = true;
    std::ifstream in(g_dir / "particles.json");
    if (!in) { platform::log::Warn("mc_fx: missing {}", (g_dir / "particles.json").string()); return; }
    try {
        const auto table = nlohmann::json::parse(in);  // items() needs a live object
        for (const auto& [name, frames] : table.items()) {
            auto& list = g_sprites[name];
            for (const auto& f : frames) list.push_back((g_dir / (f.get<std::string>() + ".etdi")).wstring());
        }
    } catch (const std::exception& e) { platform::log::Warn("mc_fx: particles.json: {}", e.what()); }
}

const Model* LoadModel(const std::string& name) {
    if (const auto it = g_models.find(name); it != g_models.end()) return it->second.quads.empty() ? nullptr : &it->second;
    Model& m = g_models[name];
    std::ifstream in(g_dir / "models" / (name + ".json"));
    if (!in) { platform::log::Warn("mc_fx: missing model {}", name); return nullptr; }
    try {
        const auto j = nlohmann::json::parse(in);
        m.texture = (g_dir / (j.at("texture").get<std::string>() + ".etdi")).wstring();
        m.billboard = j.value("billboard", false);
        for (const auto& q : j.at("quads")) {
            std::array<std::array<float, 5>, 4> quad{};
            for (size_t k = 0; k < 4; ++k)
                for (size_t c = 0; c < 5; ++c) quad[k][c] = q.at(k).at(c).get<float>();
            m.quads.push_back(quad);
        }
    } catch (const std::exception& e) { platform::log::Warn("mc_fx: model {}: {}", name, e.what()); }
    return m.quads.empty() ? nullptr : &m;
}

const std::vector<std::wstring>* Sprites(const std::string& type) {
    LoadSprites();
    const auto it = g_sprites.find(type);
    return it == g_sprites.end() || it->second.empty() ? nullptr : &it->second;
}

// Particle(level, x, y, z, xa, ya, za): random spread normalised to a small speed plus 0.1 up, then the subclass.
Particle Base(const Vec3& at, const Vec3& v) {
    Particle p;
    p.pos = p.prev = at;
    p.lifetime = int(4.f / (Rand() * .9f + .1f));
    p.vel = {v.x + (Rand() * 2 - 1) * .4f, v.y + (Rand() * 2 - 1) * .4f, v.z + (Rand() * 2 - 1) * .4f};
    const float f = (Rand() + Rand() + 1) * .15f;
    const float d = std::sqrt(p.vel.x * p.vel.x + p.vel.y * p.vel.y + p.vel.z * p.vel.z);
    if (d > 0) p.vel = {p.vel.x / d * f * .4f, p.vel.y / d * f * .4f + .1f, p.vel.z / d * f * .4f};
    p.quad = .1f * (Rand() * .5f + .5f) * 2;  // SingleQuadParticle
    return p;
}

void Spawn(const std::string& type, const Vec3& at, const Vec3& v) {
    if (type == "explosion_emitter") {  // HugeExplosionSeedParticle: 8 ticks of 6 explosions within +-4 blocks
        Particle p;
        p.pos = p.prev = at;
        p.lifetime = 8;
        p.seed = "explosion";
        g_live.push_back(p);
        return;
    }
    const auto* sprites = Sprites(type);
    if (!sprites) return;
    Particle p;
    if (type == "poof") {  // ExplodeParticle
        p = Base(at, v);
        p.gravity = -.1f;
        p.friction = .9f;
        p.vel = {v.x + (Rand() * 2 - 1) * .05f, v.y + (Rand() * 2 - 1) * .05f, v.z + (Rand() * 2 - 1) * .05f};
        p.r = p.g = p.b = Rand() * .3f + .7f;
        p.quad = .1f * (Rand() * Rand() * 6 + 1);
        p.lifetime = int(16.0 / (Rand() * .8 + .2)) + 2;
    } else if (type == "portal") {  // PortalParticle: no spread; drifts out along v and back, purple, 40-50 ticks
        p.pos = p.prev = p.start = at;
        p.vel = v;
        p.portal = true;
        p.quad = .1f * (Rand() * .2f + .5f);
        const float j = Rand() * .6f + .4f;
        p.r = j * .9f;
        p.g = j * .3f;
        p.b = j;
        p.lifetime = int(Rand() * 10) + 40;
        p.spriteFromAge = false;
        p.frame = RandInt(int(sprites->size()));
    } else if (type == "dragon_breath") {  // DragonBreathParticle: magenta, 0.75 size, drifts
        p = Base(at, v);
        p.vel = {v.x + (Rand() * 2 - 1) * .02f, v.y + Rand() * .02f, v.z + (Rand() * 2 - 1) * .02f};
        p.r = .7176471f + Rand() * (.8745098f - .7176471f);
        p.g = 0;
        p.b = .8235294f + Rand() * (.9764706f - .8235294f);
        p.quad *= .75f;
        p.lifetime = int(20.f / (Rand() * .8f + .2f));
        p.friction = .96f;
    } else if (type == "entity_effect" || type == "effect" || type == "witch") {  // SpellParticle: slow, small, rises
        p = Base(at, v);
        p.vel = {p.vel.x * .1f, p.vel.y * .2f, p.vel.z * .1f};
        p.quad *= .75f;
        p.lifetime = int(8.f / (Rand() * .8f + .2f));
        p.friction = .96f;
        p.gravity = -.1f;
    } else if (type == "explosion") {  // HugeExplosionParticle(size = xa): no motion, full bright
        p.pos = p.prev = at;
        p.lifetime = 6 + RandInt(4);
        p.r = p.g = p.b = Rand() * .6f + .4f;
        p.quad = 2.f * (1.f - v.x * .5f);
        p.friction = 1;
    } else {
        p = Base(at, v);
    }
    p.frames = sprites;
    g_live.push_back(p);
}

void Step() {
    struct Seeded { std::string type; Vec3 at; float size; };
    std::vector<Seeded> spawned;
    for (auto& p : g_live) {
        p.prev = p.pos;
        if (!p.seed.empty()) {
            // HugeExplosionSeedParticle: the size of each explosion is the seed's age / lifetime
            for (int i = 0; i < 6; ++i)
                spawned.push_back({p.seed, {p.pos.x + (Rand() - Rand()) * 4, p.pos.y + (Rand() - Rand()) * 4, p.pos.z + (Rand() - Rand()) * 4},
                                   float(p.age) / float(p.lifetime)});
            if (++p.age >= p.lifetime) p.age = p.lifetime + 1;
            continue;
        }
        if (p.age++ >= p.lifetime) continue;
        if (p.portal) {  // PortalParticle.tick: f = 1 - (-a + 2a^2) of the age fraction a; y also rises 1 - a
            const float a = float(p.age) / float(p.lifetime), f = 1 - (-a + a * a * 2);
            p.pos = {p.start.x + p.vel.x * f, p.start.y + p.vel.y * f + (1 - a), p.start.z + p.vel.z * f};
            continue;
        }
        p.vel.y -= .04f * p.gravity;
        p.pos = {p.pos.x + p.vel.x, p.pos.y + p.vel.y, p.pos.z + p.vel.z};
        p.vel = {p.vel.x * p.friction, p.vel.y * p.friction, p.vel.z * p.friction};
        if (p.frames && p.spriteFromAge)  // SpriteSet.get(age, lifetime)
            p.frame = std::clamp(p.age * int(p.frames->size() - 1) / std::max(1, p.lifetime), 0, int(p.frames->size()) - 1);
    }
    for (const auto& e : spawned) Spawn(e.type, e.at, {e.size, 0, 0});
    std::erase_if(g_live, [](const Particle& p) { return p.age > p.lifetime; });
    const auto player = game::Position(game::MainPlayer());
    // EvokerFangs.tick: after the warmup the attack event (bite animation + sound) and, at warmup -8, damage to whoever
    // overlaps the fangs' box inflated by 0.2 (0.5 x 0.8 -> half 0.45; the player's half width 0.3)
    for (auto& f : g_fangs) {
        if (--f.warmup >= 0) continue;
        if (!f.started) {
            f.started = true;
            if (f.owner) g_impacts.push_back({f.owner, {"fang_bite", f.pos, {}}});
        }
        if (f.warmup == -8 && player && f.owner && std::abs(player->x - f.pos.x) < .75f && std::abs(player->z - f.pos.z) < .75f &&
            player->y < f.pos.y + .8f && player->y + 1.8f > f.pos.y)
            g_impacts.push_back({f.owner, {"fang", f.pos, {}}});
        --f.life;
    }
    std::erase_if(g_fangs, [](const FangInstance& f) { return f.life < 0; });
    // AbstractHurtingProjectile.tick: move (hit test along the step), then (v + |v| * accel) x inertia
    for (auto& h : g_hurting) {
        h.prev = h.pos;
        if (++h.life > 200) continue;
        bool burst = false;
        for (int k = 1; k <= 8 && !burst; ++k) {
            const float f = k / 8.f;
            const Vec3 q{h.pos.x + h.vel.x * f, h.pos.y + h.vel.y * f, h.pos.z + h.vel.z * f};
            if (player && std::hypot(q.x - player->x, q.z - player->z) < .5f && q.y > player->y && q.y < player->y + 1.8f) {
                if (h.owner) g_impacts.push_back({h.owner, {h.kind, q, h.vel}});
                burst = true;
            } else if (q.y <= h.groundY) {
                burst = true;
            }
            if (burst) {
                h.pos = q;
                Spawn("explosion", q, {.5f, 0, 0});  // explode(1.0): a single explosion particle
                if (h.owner) g_impacts.push_back({h.owner, {h.kind + "_burst", q, {}}});
                h.life = 1000;
            }
        }
        if (burst) continue;
        h.pos = {h.pos.x + h.vel.x, h.pos.y + h.vel.y, h.pos.z + h.vel.z};
        const float l = std::max(1e-5f, std::sqrt(h.vel.x * h.vel.x + h.vel.y * h.vel.y + h.vel.z * h.vel.z));
        h.vel = {(h.vel.x + h.vel.x / l * h.accel) * h.inertia, (h.vel.y + h.vel.y / l * h.accel) * h.inertia,
                 (h.vel.z + h.vel.z / l * h.accel) * h.inertia};
    }
    std::erase_if(g_hurting, [](const HurtingInstance& h) { return h.life > 200; });
    // AreaEffectCloud.tick: particles over the disc (client), every 20 ticks the effect on whoever stands in it
    for (auto& c : g_clouds) {
        ++c.age;
        c.radius = std::max(0.f, c.radius + c.perTick);
        const int n = std::min(30, int(std::ceil(3.14159f * c.radius * c.radius)));
        for (int i = 0; i < n; ++i) {
            const float a = Rand() * 6.2831853f, r = std::sqrt(Rand()) * c.radius;
            Spawn(c.particle, {c.pos.x + std::cos(a) * r, c.pos.y, c.pos.z + std::sin(a) * r}, {0, 0, 0});
        }
        if (c.age % 20 == 0 && player && c.owner && std::hypot(player->x - c.pos.x, player->z - c.pos.z) < c.radius &&
            std::abs(player->y - c.pos.y) < 1.f)
            g_impacts.push_back({c.owner, {c.kind, {player->x, player->y, player->z}, {}}});
    }
    std::erase_if(g_clouds, [](const CloudInstance& c) { return c.age >= c.duration; });
    // Valheim Aoe: mist through the sphere (a fade in / out over the first / last second), hits every hitInterval
    for (auto& a : g_areas) {
        a.age += kTick;
        const float fade = std::clamp(std::min(a.age, a.ttl - a.age), 0.f, 1.f);
        if (a.kind.starts_with("vh_")) {  // Valheim: a low drifting cloud of soft smoke one can still see the fight through
            const float R = a.radius;
            for (float want = std::min(3.f, .5f + R * R * .035f) * fade; want > 0 && (want >= 1 || Rand() < want); --want) {
                const float ang = Rand() * 6.2831853f, rr = std::sqrt(Rand()) * R * .9f, shade = .45f + Rand() * .25f;
                Soft("smoke", {a.pos.x + std::cos(ang) * rr, a.pos.y + .2f + Rand() * std::min(1.5f, R * .25f), a.pos.z + std::sin(ang) * rr},
                     {(Rand() - .5f) * .5f, .1f, (Rand() - .5f) * .5f},
                     {a.r * shade, a.g * shade, a.b * shade, .16f, std::min(.8f, R * .2f), std::min(1.7f, R * .4f), 1.8f + Rand() * .8f, .5f, .05f});
            }
        }
        const int n = a.kind.starts_with("vh_") ? 0 : int(std::min(24.f, a.radius * a.radius * .4f) * fade);
        for (int i = 0; i < n; ++i) {
            const float ang = Rand() * 6.2831853f, rr = std::sqrt(Rand()) * a.radius, h = Rand() * std::min(3.f, a.radius * .5f);
            Spawn("entity_effect", {a.pos.x + std::cos(ang) * rr, a.pos.y + h, a.pos.z + std::sin(ang) * rr}, {0, .02f, 0});
            if (!g_live.empty()) { auto& p = g_live.back(); p.r = a.r; p.g = a.g; p.b = a.b; p.a = .55f; }
        }
        if (a.age >= a.next && player && a.owner) {
            const float dx = player->x - a.pos.x, dy = player->y + .9f - a.pos.y, dz = player->z - a.pos.z;
            if (dx * dx + dy * dy + dz * dz < a.radius * a.radius) {
                g_impacts.push_back({a.owner, {a.kind, {player->x, player->y, player->z}, {}}});
                a.next = a.age + a.interval;
            }
        }
    }
    std::erase_if(g_areas, [](const AreaInstance& a) { return a.age >= a.ttl; });
    // AbstractArrow.tick: move (hit test along the step), then inertia 0.99 and gravity 0.05 while flying
    for (auto& a : g_arrows) {
        a.prev = a.pos;
        ++a.life;
        if (a.stuck) continue;
        const Vec3 next{a.pos.x + a.vel.x, a.pos.y + a.vel.y, a.pos.z + a.vel.z};
        if (player) {  // the player's body: a 0.3 m radius, 1.8 m tall column (Minecraft's player box)
            for (int k = 1; k <= 8; ++k) {
                const float f = k / 8.f;
                const Vec3 p{a.pos.x + a.vel.x * f, a.pos.y + a.vel.y * f, a.pos.z + a.vel.z * f};
                if (std::hypot(p.x - player->x, p.z - player->z) < .45f && p.y > player->y && p.y < player->y + 1.8f) {
                    a.life = 1 << 20;
                    if (a.owner) g_impacts.push_back({a.owner, {a.kind, p, a.vel}});
                    break;
                }
            }
            if (a.life > (1 << 19)) continue;
        }
        if (next.y <= a.groundY) {  // into the ground: stuck where it lands, for 1200 ticks
            const float f = (a.pos.y - a.groundY) / std::max(1e-4f, a.pos.y - next.y);
            a.pos = {a.pos.x + a.vel.x * f, a.groundY, a.pos.z + a.vel.z * f};
            a.stuck = true;
            a.life = 0;
            continue;
        }
        a.pos = next;
        a.vel = {a.vel.x * .99f, a.vel.y * .99f - .05f, a.vel.z * .99f};
        if (player && a.homing > 0) {  // the native bullet's correction: turn toward the body centre, keeping the speed
            const Vec3 to{player->x - a.pos.x, player->y + 1.f - a.pos.y, player->z - a.pos.z};
            const float dist = std::sqrt(to.x * to.x + to.y * to.y + to.z * to.z);
            const float speed = std::sqrt(a.vel.x * a.vel.x + a.vel.y * a.vel.y + a.vel.z * a.vel.z);
            if (dist <= a.homingStop || speed < 1e-4f) {
                a.homing = 0;
            } else {
                const Vec3 u{a.vel.x / speed, a.vel.y / speed, a.vel.z / speed}, w{to.x / dist, to.y / dist, to.z / dist};
                const float angle = std::acos(std::clamp(u.x * w.x + u.y * w.y + u.z * w.z, -1.f, 1.f));
                const float f = angle <= a.homing ? 1.f : a.homing / angle;  // slerp by at most `homing` rad
                const float s = std::sin(angle);
                const float ka = s < 1e-4f ? 1 - f : std::sin((1 - f) * angle) / s, kb = s < 1e-4f ? f : std::sin(f * angle) / s;
                a.vel = {(u.x * ka + w.x * kb) * speed, (u.y * ka + w.y * kb) * speed, (u.z * ka + w.z * kb) * speed};
            }
        }
    }
    std::erase_if(g_arrows, [](const ArrowInstance& a) { return a.life > (a.stuck ? 1200 : 200); });
}

// Projectile.FixedUpdate: gravity, drag, move. Hit test: the body's capsule (feet + 0.4 .. + 1.4 m, 0.4 m) grown by the
// projectile's ray radius, sampled along the step (Valheim sphere-casts each step).
void StepBallistic() {
    const auto player = game::Position(game::MainPlayer());
    for (auto& b : g_ballistic) {
        b.prev = b.pos;
        if (b.done) continue;
        b.age += kFixed;
        b.angle += b.spin * kFixed;
        b.vel.y -= b.gravity * kFixed;
        const float sp = std::sqrt(b.vel.x * b.vel.x + b.vel.y * b.vel.y + b.vel.z * b.vel.z);
        if (sp > 1e-4f && b.drag > 0) {
            const float k = std::min(1.f, sp * b.drag * kFixed);
            b.vel = {b.vel.x - b.vel.x * k, b.vel.y - b.vel.y * k, b.vel.z - b.vel.z * k};
        }
        for (int k = 1; k <= 4 && !b.done; ++k) {
            const float f = k / 4.f * kFixed;
            const Vec3 q{b.pos.x + b.vel.x * f, b.pos.y + b.vel.y * f, b.pos.z + b.vel.z * f};
            if (player) {
                const float cy = std::clamp(q.y, player->y + .4f, player->y + 1.4f);
                const float dx = q.x - player->x, dy = q.y - cy, dz = q.z - player->z, r = b.radius + .4f;
                if (dx * dx + dy * dy + dz * dz < r * r) {
                    if (b.owner) g_impacts.push_back({b.owner, {b.kind, q, b.vel}});
                    b.done = true;
                }
            }
            if (!b.done && q.y <= b.groundY) {
                if (b.owner) g_impacts.push_back({b.owner, {b.kind + "_burst", q, {}}});
                b.done = true;
            }
            if (b.done) b.pos = q;
        }
        if (!b.done) b.pos = {b.pos.x + b.vel.x * kFixed, b.pos.y + b.vel.y * kFixed, b.pos.z + b.vel.z * kFixed};
        if (b.age >= b.ttl) b.done = true;
    }
    std::erase_if(g_ballistic, [](const BallisticInstance& b) { return b.done && b.age > b.ttl + 1; });
    for (auto& b : g_ballistic)
        if (b.done) b.age = b.ttl + 2;  // drawn no more; removed next step
}
}  // namespace

void Init(const std::wstring& root) { g_dir = fs::path(root) / "mod/vfx/minecraft"; g_softDir = fs::path(root) / "mod/menu/bosslab"; }

void Emit(const std::string& type, const Vec3& at, const Vec3& velocity) { Spawn(type, at, velocity); }

void EmitColored(const std::string& type, const Vec3& at, const Vec3& velocity, float r, float g, float b) {
    Spawn(type, at, velocity);
    if (g_live.empty()) return;
    auto& p = g_live.back();
    p.r = r, p.g = g, p.b = b;
}

void EmitSized(const std::string& type, const Vec3& at, const Vec3& velocity, float r, float g, float b, float alpha, float size, int life, float rise) {
    Spawn(type, at, velocity);
    if (g_live.empty()) return;
    auto& p = g_live.back();
    p.r = r, p.g = g, p.b = b, p.a = alpha, p.quad = size, p.lifetime = life;
    p.vel = {velocity.x, velocity.y + rise, velocity.z};
    p.friction = .97f, p.gravity = 0;
}

void Poof(const Vec3& feet, float width, float height) {
    for (int i = 0; i < 20; ++i) {  // LivingEntity.makePoofParticles
        const Vec3 v{Gauss() * .02f, Gauss() * .02f, Gauss() * .02f};
        Spawn("poof", {feet.x + width * (2 * Rand() - 1), feet.y + height * Rand(), feet.z + width * (2 * Rand() - 1)}, v);
    }
}

void Teleport(const Vec3& from, const Vec3& to, float width, float height) {
    for (int i = 0; i < 128; ++i) {  // LivingEntity.handleEntityEvent(46): 128 portal particles along the jump
        const float d = i / 127.f;
        const Vec3 v{(Rand() - .5f) * .2f, (Rand() - .5f) * .2f, (Rand() - .5f) * .2f};
        Spawn("portal", {from.x + (to.x - from.x) * d + (Rand() - .5f) * width * 2, from.y + (to.y - from.y) * d + Rand() * height,
                         from.z + (to.z - from.z) * d + (Rand() - .5f) * width * 2}, v);
    }
}

void Soft(const std::string& kind, const Vec3& at, const Vec3& velocity, const SoftLook& look) {
    if (g_soft.size() >= 500) g_soft.erase(g_soft.begin());
    SoftInstance s;
    const bool shapes = kind == "smoke" || kind == "fire";
    s.tex = (g_softDir / ("soft_" + kind + (shapes ? std::to_string(RandInt(4)) : "") + ".etdi")).wstring();
    s.pos = at, s.vel = velocity, s.look = look, s.spark = kind == "spark";
    s.angle = Rand() * 6.2832f, s.spin = (Rand() - .5f) * 1.2f;
    g_soft.push_back(std::move(s));
}

void Shards(const Vec3& c, float R) {
    for (int i = 0; i < 14; ++i) {
        const float a = Rand() * 6.2832f, v = R * (1.6f + Rand() * 2.4f);
        Soft("spark", c, {std::cos(a) * v, R * (.6f + Rand() * 1.4f), std::sin(a) * v}, {.86f, .84f, .8f, 1, .22f, .12f, .5f + Rand() * .5f, .8f, -9.8f});
    }
    for (int i = 0; i < 5; ++i) {
        const float a = (float(i) + Rand()) * 1.2566f;
        Soft("smoke", {c.x, c.y - .2f, c.z}, {std::cos(a) * R * 1.4f, .3f, std::sin(a) * R * 1.4f}, {.55f, .5f, .43f, .28f, R * .15f, R * .4f, .6f + Rand() * .3f, 2.6f, .1f});
    }
}

void Blast(const Vec3& c, float radius) {
    const auto out = [](float speed) {  // a random direction, flattened towards the ground
        const float a = Rand() * 6.2832f, up = Rand() * .9f - .1f, flat = std::sqrt(std::max(0.f, 1 - up * up));
        const float v = speed * (.55f + Rand() * .6f);
        return Vec3{std::cos(a) * flat * v, up * v, std::sin(a) * flat * v};
    };
    const float R = radius, dark = R > 3 ? .8f * std::pow(3 / R, .6f) : .8f;  // a huge blast must not black out the screen
    Soft("glow", c, {}, {1, .75f, .4f, .9f, R * 1.7f, R * .9f, .16f, 0, 0});
    for (int i = 0; i < 9; ++i) Soft("smoke", c, out(R * 1.3f), {.16f, .14f, .13f, dark, R * .3f, R * .85f, 1.3f + Rand() * .9f, 2.2f, 1.1f});
    for (int i = 0; i < 6; ++i) {  // dust ring on the ground
        const float a = (float(i) + Rand()) * 1.0472f;
        Soft("smoke", {c.x, c.y - .2f, c.z}, {std::cos(a) * R * 2.2f, .3f, std::sin(a) * R * 2.2f}, {.5f, .45f, .38f, .45f, R * .2f, R * .6f, .9f + Rand() * .4f, 2.6f, .1f});
    }
    for (int i = 0; i < 12; ++i) Soft("fire", c, out(R * 2.2f), {1, 1, 1, 1, R * .28f, R * .6f, .3f + Rand() * .3f, 3.5f, 1.5f});
    for (int i = 0; i < 16; ++i) Soft("spark", c, out(R * 6), {1, .72f, .3f, 1, R * .14f, R * .05f, .4f + Rand() * .5f, 1.2f, -9.8f});
}

void Explosion(const Vec3& centre, float radius) { Spawn(radius >= 2 ? "explosion_emitter" : "explosion", centre, {1, 0, 0}); }

void Arrow(const Vec3& at, const Vec3& velocity, float groundY, uintptr_t owner, const std::string& kind, float homingDegS,
           float homingStop) {
    ArrowInstance a;
    a.owner = owner;
    a.kind = kind;
    a.pos = a.prev = at;
    a.vel = velocity;
    a.groundY = groundY;
    a.homing = homingDegS * 3.14159265f / 180 / 20;  // per tick
    a.homingStop = homingStop;
    g_arrows.push_back(a);
}

void Hurting(const Vec3& at, const Vec3& direction, float accel, float inertia, float groundY, const std::string& model, uintptr_t owner,
             const std::string& kind) {
    HurtingInstance h;
    h.pos = h.prev = at;
    const float l = std::max(1e-5f, std::sqrt(direction.x * direction.x + direction.y * direction.y + direction.z * direction.z));
    h.vel = {direction.x / l * accel, direction.y / l * accel, direction.z / l * accel};  // assignDirectionalMovement
    h.accel = accel;
    h.inertia = inertia;
    h.groundY = groundY;
    h.model = model;
    h.owner = owner;
    h.kind = kind;
    g_hurting.push_back(h);
}

void Ballistic(const Vec3& at, const Vec3& velocity, float gravity, float drag, float radius, float ttl, float groundY, const std::string& model,
               float spinDegS, uintptr_t owner, const std::string& kind) {
    BallisticInstance b;
    b.pos = b.prev = at;
    b.vel = velocity;
    b.gravity = gravity;
    b.drag = drag;
    b.radius = radius;
    b.ttl = ttl;
    b.groundY = groundY;
    b.model = model;
    b.spin = spinDegS * 3.14159265f / 180;
    b.owner = owner;
    b.kind = kind;
    g_ballistic.push_back(std::move(b));
}

void Cloud(const Vec3& at, float radius, float radiusPerTick, int duration, const std::string& particle, uintptr_t owner, const std::string& kind) {
    CloudInstance c;
    c.pos = at;
    c.radius = radius;
    c.perTick = radiusPerTick;
    c.duration = duration;
    c.particle = particle;
    c.owner = owner;
    c.kind = kind;
    g_clouds.push_back(c);
}

void Area(const Vec3& at, float radius, float ttl, float hitInterval, float r, float g, float b, uintptr_t owner, const std::string& kind) {
    AreaInstance a;
    a.pos = at;
    a.radius = radius;
    a.ttl = ttl;
    a.interval = std::max(.1f, hitInterval);
    a.r = r, a.g = g, a.b = b;
    a.owner = owner;
    a.kind = kind;
    g_areas.push_back(std::move(a));
}

void Posed(const std::string& model, const Vec3& at, const Vec3& forward, float shimmer) { g_posed.push_back({model, at, forward, shimmer}); }
void Beam(const Vec3& a, const Vec3& b, float width, uint32_t rgba) { g_beams.push_back({a, b, width, rgba}); }

void Fangs(const Vec3& at, float yaw, int warmup, uintptr_t owner) {
    FangInstance f;
    f.pos = at;
    f.yaw = yaw;
    f.warmup = warmup;
    f.owner = owner;
    g_fangs.push_back(f);
}

std::vector<Impact> TakeImpacts(uintptr_t owner) {
    std::vector<Impact> out;
    std::erase_if(g_impacts, [&](const auto& i) {
        if (i.first != owner) return false;
        out.push_back(i.second);
        return true;
    });
    return out;
}

void Clear() {
    g_live.clear();
    g_soft.clear();
    g_arrows.clear();
    g_impacts.clear();
    g_fangs.clear();
    g_hurting.clear();
    g_clouds.clear();
    g_beams.clear();
    g_ballistic.clear();
    g_areas.clear();
}

void Tick(float dt) {
    g_accum += std::clamp(dt, 0.f, .1f);
    int n = 0;
    while (g_accum >= kTick && n++ < 4) { g_accum -= kTick; Step(); }
    g_partial = std::clamp(g_accum / kTick, 0.f, 1.f);
    g_fixedAccum += std::clamp(dt, 0.f, .1f);
    n = 0;
    while (g_fixedAccum >= kFixed && n++ < 10) { g_fixedAccum -= kFixed; StepBallistic(); }
    g_fixedPartial = std::clamp(g_fixedAccum / kFixed, 0.f, 1.f);
    std::vector<DrawItem> items;
    std::optional<game::Camera> laid;
    const float W = g_width.load(), H = g_height.load();
    const float step = std::clamp(dt, 0.f, .1f);
    g_shimmer = std::fmod(g_shimmer + step, 6283.185f);
    for (auto& s : g_soft) {
        s.age += step;
        const float keep = std::exp(-s.look.drag * step);
        s.vel = {s.vel.x * keep, s.vel.y * keep + s.look.rise * step, s.vel.z * keep};
        s.pos = {s.pos.x + s.vel.x * step, s.pos.y + s.vel.y * step, s.pos.z + s.vel.z * step};
        s.angle += s.spin * step;
    }
    std::erase_if(g_soft, [](const SoftInstance& s) { return s.age >= s.look.seconds; });
    if (const auto cam = game::MainCamera();
        cam && (!g_live.empty() || !g_soft.empty() || !g_arrows.empty() || !g_fangs.empty() || !g_hurting.empty() || !g_beams.empty() || !g_posed.empty() || !g_ballistic.empty())) {
        laid = cam;
        // beams (End Crystal healing): a camera-facing strip, purple-white as the crystal beam
        const float beamFocal = H * .5f / std::tan(cam->fov * .5f);
        for (const auto& b : g_beams) {
            const auto sa = game::Project(*cam, b.a, W, H), sb = game::Project(*cam, b.b, W, H);
            if (!sa || !sb) continue;
            float nx = -(sb->y - sa->y), ny = sb->x - sa->x;
            const float l = std::max(1e-3f, std::hypot(nx, ny));
            const float wa = b.width * beamFocal / sa->depth * .5f, wb = b.width * beamFocal / sb->depth * .5f;
            nx /= l, ny /= l;
            DrawItem d{L"", {}, b.rgba ? b.rgba : IM_COL32(230, 180, 255, 200), (sa->depth + sb->depth) * .5f};
            d.p[0] = {sa->x - nx * wa, sa->y - ny * wa};
            d.p[1] = {sb->x - nx * wb, sb->y - ny * wb};
            d.p[2] = {sb->x + nx * wb, sb->y + ny * wb};
            d.p[3] = {sa->x + nx * wa, sa->y + ny * wa};
            d.far_[0] = sa->depth; d.far_[1] = sb->depth;
            items.push_back(std::move(d));
        }
        const float focal = H * .5f / std::tan(cam->fov * .5f);
        for (const auto& p : g_soft) {
            const auto s = game::Project(*cam, p.pos, W, H);
            if (!s || s->depth < .3f) continue;
            const float k = p.age / p.look.seconds, grow = 1 - (1 - k) * (1 - k);
            const float r = (p.look.from + (p.look.to - p.look.from) * grow) * focal / s->depth;
            if (r < .5f || r > W) continue;
            const float in = std::min(1.f, p.age / .05f), alpha = p.look.alpha * in * (1 - k * k) * std::clamp((s->depth - .3f) / 1.2f, 0.f, 1.f);
            float angle = p.angle, wide = r;
            if (p.spark) {  // along its flight on screen
                const auto t = game::Project(*cam, {p.pos.x + p.vel.x * .03f, p.pos.y + p.vel.y * .03f, p.pos.z + p.vel.z * .03f}, W, H);
                if (t) angle = std::atan2(t->y - s->y, t->x - s->x) - 1.5708f;
            }
            const float co = std::cos(angle), si = std::sin(angle);
            DrawItem d{p.tex, {}, IM_COL32(int(p.look.r * 255), int(p.look.g * 255), int(p.look.b * 255), int(std::clamp(alpha, 0.f, 1.f) * 255)), s->depth};
            const float qx[4]{-wide, wide, wide, -wide}, qy[4]{-r, -r, r, r};
            for (int i = 0; i < 4; ++i) d.p[i] = {s->x + qx[i] * co - qy[i] * si, s->y + qx[i] * si + qy[i] * co};
            items.push_back(std::move(d));
        }
        for (const auto& p : g_live) {
            if (!p.frames || p.age > p.lifetime) continue;
            const Vec3 at{p.prev.x + (p.pos.x - p.prev.x) * g_partial, p.prev.y + (p.pos.y - p.prev.y) * g_partial,
                          p.prev.z + (p.pos.z - p.prev.z) * g_partial};
            const auto s = game::Project(*cam, at, W, H);
            if (!s) continue;
            const float r = p.quad * focal / s->depth;  // quad vertices at +-quadSize
            if (r < .3f || r > W) continue;
            DrawItem d{(*p.frames)[size_t(p.frame)], {}, IM_COL32(int(p.r * 255), int(p.g * 255), int(p.b * 255), int(p.a * 255)), s->depth};
            d.p[0] = {s->x - r, s->y - r};
            d.p[1] = {s->x + r, s->y - r};
            d.p[2] = {s->x + r, s->y + r};
            d.p[3] = {s->x - r, s->y + r};
            items.push_back(std::move(d));
        }
        // arrows: the game's arrow model along the flight direction (ArrowRenderer: yaw, then pitch from the velocity)
        if (const Model* model = g_arrows.empty() ? nullptr : LoadModel("arrow"))
            for (const auto& a : g_arrows) {
                const Vec3 at{a.prev.x + (a.pos.x - a.prev.x) * g_partial, a.prev.y + (a.pos.y - a.prev.y) * g_partial,
                              a.prev.z + (a.pos.z - a.prev.z) * g_partial};
                Vec3 f = a.vel;
                if (a.stuck) f = a.prev.x == a.pos.x && a.prev.z == a.pos.z ? a.vel : Vec3{a.pos.x - a.prev.x, a.pos.y - a.prev.y, a.pos.z - a.prev.z};
                float len = std::sqrt(f.x * f.x + f.y * f.y + f.z * f.z);
                if (len < 1e-5f) continue;
                f = {f.x / len, f.y / len, f.z / len};
                Vec3 r{f.z, 0, -f.x};  // horizontal right of the flight
                len = std::hypot(r.x, r.z);
                r = len < 1e-5f ? Vec3{1, 0, 0} : Vec3{r.x / len, 0, r.z / len};
                const Vec3 u{r.y * f.z - r.z * f.y, r.z * f.x - r.x * f.z, r.x * f.y - r.y * f.x};
                for (const auto& q : model->quads) {
                    DrawItem d{model->texture, {}, IM_COL32_WHITE, 0};
                    bool ok = true;
                    float depth = 0;
                    for (size_t k = 0; k < 4; ++k) {
                        const float mx = q[k][0], my = -q[k][1], mz = q[k][2];  // model pixels are y-down
                        const Vec3 w{at.x + f.x * mx + u.x * my + r.x * mz, at.y + f.y * mx + u.y * my + r.y * mz,
                                     at.z + f.z * mx + u.z * my + r.z * mz};
                        const auto s = game::Project(*cam, w, W, H);
                        if (!s) { ok = false; break; }
                        d.p[k] = {s->x, s->y};
                        d.uv[k] = {q[k][3], q[k][4]};
                        depth += s->depth * .25f;
                    }
                    if (!ok) continue;
                    d.depth = depth;
                    items.push_back(std::move(d));
                }
            }
        for (const auto& a : g_posed) {
            const Model* model = LoadModel(a.model);
            Vec3 f = a.forward;
            float len = std::sqrt(f.x * f.x + f.y * f.y + f.z * f.z);
            if (!model || len < 1e-5f) continue;
            f = {f.x / len, f.y / len, f.z / len};
            Vec3 r{f.z, 0, -f.x};
            len = std::hypot(r.x, r.z);
            r = len < 1e-5f ? Vec3{1, 0, 0} : Vec3{r.x / len, 0, r.z / len};
            const Vec3 u{r.y * f.z - r.z * f.y, r.z * f.x - r.x * f.z, r.x * f.y - r.y * f.x};
            for (const auto& q : model->quads) {
                DrawItem d{model->texture, {}, IM_COL32_WHITE, 0};
                bool ok = true;
                for (size_t k = 0; ok && k < 4; ++k) {
                    const float mx = q[k][0], my = q[k][1], mz = q[k][2];
                    const auto s = game::Project(*cam, {a.at.x + f.x * mx + u.x * my + r.x * mz, a.at.y + f.y * mx + u.y * my + r.y * mz, a.at.z + f.z * mx + u.z * my + r.z * mz}, W, H);
                    if (!s) { ok = false; break; }
                    d.p[k] = {s->x, s->y};
                    d.uv[k] = {q[k][3], q[k][4]};
                    d.depth += s->depth * .25f;
                }
                if (!ok) continue;
                const float depth = d.depth;
                const auto p = d.p;
                items.push_back(std::move(d));
                if (a.shimmer <= 0) continue;
                // the bands lie across the item and drift along it: each face in slices along the flight axis, tinted by a slow double wave
                const bool along = std::abs(q[1][0] - q[0][0]) > std::abs(q[3][0] - q[0][0]);   // corners 0 -> 1 or 0 -> 3 run along it
                const size_t c0 = 0, c1 = along ? 1 : 3, c2 = 2, c3 = along ? 3 : 1;
                const int slices = std::clamp(int(std::abs(q[c1][0] - q[c0][0]) / .08f) + 1, 1, 24);
                const auto mix = [&](size_t i, size_t j, float k) { return ImVec2{p[i].x + (p[j].x - p[i].x) * k, p[i].y + (p[j].y - p[i].y) * k}; };
                for (int slice = 0; slice < slices; ++slice) {
                    const float k0 = float(slice) / slices, k1 = float(slice + 1) / slices, x = q[c0][0] + (q[c1][0] - q[c0][0]) * (k0 + k1) * .5f;
                    const float wave = .5f + .3f * std::sin(x * 9.f - g_shimmer * 2.6f) + .2f * std::sin(x * 23.f + g_shimmer * 1.7f + q[0][1] * 40.f);
                    const float alpha = std::clamp((wave - .35f) * a.shimmer * .7f, 0.f, .42f);
                    if (alpha < .02f) continue;
                    DrawItem v{L"", {}, IM_COL32(150, 84, 235, int(alpha * 255)), depth - .002f};
                    v.p[0] = mix(c0, c1, k0); v.p[1] = mix(c0, c1, k1); v.p[2] = mix(c3, c2, k1); v.p[3] = mix(c3, c2, k0);
                    items.push_back(std::move(v));
                }
            }
        }
        // hurting projectiles: the baked model turned to the flight's yaw, at the interpolated position
        for (const auto& h : g_hurting) {
            if (h.life > 200) continue;
            const Model* model = LoadModel(h.model + "_0");
            if (!model) continue;
            const Vec3 at{h.prev.x + (h.pos.x - h.prev.x) * g_partial, h.prev.y + (h.pos.y - h.prev.y) * g_partial,
                          h.prev.z + (h.pos.z - h.prev.z) * g_partial};
            if (model->billboard) {  // DragonFireballRenderer: one quad facing the camera
                const auto sp = game::Project(*cam, at, W, H);
                if (!sp) continue;
                const float r = model->quads[0][1][0] * focal / sp->depth;
                DrawItem d{model->texture, {}, IM_COL32_WHITE, sp->depth};
                d.p[0] = {sp->x - r, sp->y - r};
                d.p[1] = {sp->x + r, sp->y - r};
                d.p[2] = {sp->x + r, sp->y + r};
                d.p[3] = {sp->x - r, sp->y + r};
                items.push_back(std::move(d));
                continue;
            }
            const float yaw = std::atan2(h.vel.x, h.vel.z), c = std::cos(yaw), sn = std::sin(yaw);
            for (const auto& q : model->quads) {
                DrawItem d{model->texture, {}, IM_COL32_WHITE, 0};
                bool ok = true;
                float depth = 0;
                for (size_t k = 0; k < 4; ++k) {
                    const Vec3 w{at.x + q[k][0] * c + q[k][2] * sn, at.y + q[k][1] - .25f, at.z - q[k][0] * sn + q[k][2] * c};
                    const auto sp = game::Project(*cam, w, W, H);
                    if (!sp) { ok = false; break; }
                    d.p[k] = {sp->x, sp->y};
                    d.uv[k] = {q[k][3], q[k][4]};
                    depth += sp->depth * .25f;
                }
                if (!ok) continue;
                d.depth = depth;
                items.push_back(std::move(d));
            }
        }
        // evoker fangs: the baked bite frame (EvokerFangs.getAnimationProgress: 1 - (life - 2 - partial) / 20 once
        // started, 1 in the last two ticks; nothing is drawn before the attack starts), turned to the fangs' yaw
        for (const auto& f : g_fangs) {
            if (!f.started) continue;
            const int i = f.life - 2;
            const float progress = i <= 0 ? 1.f : std::clamp(1 - (i - g_partial) / 20.f, 0.f, 1.f);
            if (progress <= 0) continue;
            const Model* model = LoadModel(std::format("evoker_fangs_{}", std::clamp(int(std::lround(progress * 10)), 0, 10)));
            if (!model) continue;
            const float c = std::cos(f.yaw), sn = std::sin(f.yaw);
            for (const auto& q : model->quads) {
                DrawItem d{model->texture, {}, IM_COL32_WHITE, 0};
                bool ok = true;
                float depth = 0;
                for (size_t k = 0; k < 4; ++k) {
                    const Vec3 w{f.pos.x + q[k][0] * c + q[k][2] * sn, f.pos.y + q[k][1], f.pos.z - q[k][0] * sn + q[k][2] * c};
                    const auto sp = game::Project(*cam, w, W, H);
                    if (!sp) { ok = false; break; }
                    d.p[k] = {sp->x, sp->y};
                    d.uv[k] = {q[k][3], q[k][4]};
                    depth += sp->depth * .25f;
                }
                if (!ok) continue;
                d.depth = depth;
                items.push_back(std::move(d));
            }
        }
        // Valheim projectiles: the baked mesh (Unity axes, +Z along the flight) turned to the flight's yaw, tumbling
        for (const auto& b : g_ballistic) {
            if (b.done) continue;
            const Model* model = LoadModel(b.model + "_0");
            if (!model) continue;
            const float t = g_fixedPartial;
            const Vec3 at{b.prev.x + (b.pos.x - b.prev.x) * t, b.prev.y + (b.pos.y - b.prev.y) * t, b.prev.z + (b.pos.z - b.prev.z) * t};
            if (model->billboard) {  // particle-only projectiles (vh_fx billboard): one quad facing the camera
                const auto sp = game::Project(*cam, at, W, H);
                if (!sp) continue;
                const float r = model->quads[0][1][0] * focal / sp->depth;
                DrawItem d{model->texture, {}, IM_COL32_WHITE, sp->depth};
                d.p[0] = {sp->x - r, sp->y - r};
                d.p[1] = {sp->x + r, sp->y - r};
                d.p[2] = {sp->x + r, sp->y + r};
                d.p[3] = {sp->x - r, sp->y + r};
                items.push_back(std::move(d));
                continue;
            }
            const float yaw = std::atan2(b.vel.x, b.vel.z), cy = std::cos(yaw), sy = std::sin(yaw);
            const float pitch = std::atan2(b.vel.y, std::hypot(b.vel.x, b.vel.z)), cp = std::cos(pitch), sp = std::sin(pitch);  // nose along the flight
            const float ca = std::cos(b.angle), sa = std::sin(b.angle);
            for (const auto& q : model->quads) {
                DrawItem d{model->texture, {}, IM_COL32_WHITE, 0};
                bool ok = true;
                float depth = 0;
                for (size_t k = 0; k < 4; ++k) {
                    const float ty = q[k][1] * ca - q[k][2] * sa, tz = q[k][1] * sa + q[k][2] * ca;  // tumble about X
                    const float mx = q[k][0], my = ty * cp + tz * sp, mz = -ty * sp + tz * cp;  // then pitch to the flight
                    const Vec3 w{at.x + mx * cy + mz * sy, at.y + my, at.z - mx * sy + mz * cy};
                    const auto spt = game::Project(*cam, w, W, H);
                    if (!spt) { ok = false; break; }
                    d.p[k] = {spt->x, spt->y};
                    d.uv[k] = {q[k][3], q[k][4]};
                    depth += spt->depth * .25f;
                }
                if (!ok) continue;
                d.depth = depth;
                items.push_back(std::move(d));
            }
        }
        std::sort(items.begin(), items.end(), [](const DrawItem& a, const DrawItem& b) { return a.depth > b.depth; });
    }
    static float report = 0;
    if ((!g_arrows.empty() || !g_live.empty()) && (report += dt) > 1.f) {
        report = 0;
        platform::log::Info("mc_fx: {} particles, {} arrows, {} draw items", g_live.size(), g_arrows.size(), items.size());
    }
    g_beams.clear();  // drawn for one frame
    g_posed.clear();
    std::lock_guard lock(g_drawMutex);
    g_draw = std::move(items);
    g_drawCam = laid;
}

void Draw() {
    const ImGuiIO& io = ImGui::GetIO();
    g_width = io.DisplaySize.x;
    g_height = io.DisplaySize.y;
    std::vector<DrawItem> items;
    std::optional<game::Camera> cam;
    {
        std::lock_guard lock(g_drawMutex);
        items = g_draw;
        cam = g_drawCam;
    }
    if (items.empty() || !cam) return;
    flat_world::Batch out(*cam, g_width, g_height);
    const auto white = platform::overlay::WhiteTexture().id;
    for (const auto& d : items) {
        if (d.tex.empty()) {  // untextured (beams)
            const float a = d.far_[0] > 0 ? d.far_[0] : d.depth, b = d.far_[1] > 0 ? d.far_[1] : d.depth;
            out.Quad(white, d.p, {a, b, b, a}, d.uv, d.color);
            continue;
        }
        const auto t = platform::overlay::GetTexture(d.tex);
        if (!t.id) continue;
        out.Quad(t.id, d.p, {d.depth, d.depth, d.depth, d.depth}, d.uv, d.color);
    }
    out.Submit();
}

}  // namespace nbl::lab::mc_fx
