#include "lab/vfx.hpp"
#include "lab/flat_world.hpp"

#include <algorithm>
#include <atomic>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <map>
#include <mutex>
#include <optional>
#include <random>
#include <array>

#include <imgui.h>
#include <nlohmann/json.hpp>

#include "game/camera.hpp"
#include "game/chr.hpp"
#include "platform/d3d12_overlay.hpp"
#include "platform/log.hpp"

namespace nbl::lab::vfx {
namespace fs = std::filesystem;
namespace log = platform::log;
using game::Vec3;

namespace {
constexpr float Pi = 3.14159265f;
Vec3 Add(Vec3 a, Vec3 b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
Vec3 Sub(Vec3 a, Vec3 b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
Vec3 Mul(Vec3 a, float k) { return {a.x * k, a.y * k, a.z * k}; }
float Len(Vec3 a) { return std::sqrt(a.x * a.x + a.y * a.y + a.z * a.z); }
Vec3 Norm(Vec3 a) { const float l = Len(a); return l > 1e-6f ? Mul(a, 1 / l) : Vec3{0, 0, -1}; }

struct Layer {
    std::string kind, tex;
    float color[4] = {1, 1, 1, 1};
    float size = 1, life = 1, speed = 0, radius = 0, delay = 0, duration = 0, sizeStart = 1, sizeEnd = 1, width = 0;
    int count = 1;
    bool loop = false, stretch = false;
    Vec3 offset, drift;  // drift: velocity over lifetime + gravity (m/s)
    int tilesX = 1, tilesY = 1, frames = 1;   // texture sheet animation (flipbook)
    float cycles = 1, rotMin = 0, rotMax = 360, spin = 0;
    std::vector<std::array<float, 5>> colors;  // colour over lifetime keys (t, r, g, b, a), multiplied with the start colour
    std::vector<float> sizes;                  // size over lifetime samples (0..1 of the start size), evenly spaced
    std::vector<std::string> stages;           // Cloud Remap sprites along a particle's life (fire: yellow -> red)
};
struct Effect { std::vector<Layer> layers; float duration = 0.5f; };
struct Track { float dt = 0.1f; std::vector<Vec3> p; };

struct Instance {
    const Effect* fx = nullptr;
    const Effect* impact = nullptr;
    Vec3 pos, a, b, vel;       // a/b: line endpoints
    float age = 0, life = 1, width = 0, travelLeft = 0;
    int dummy = -1;            // follow this dummy
    bool line = false, beam = false, grow = false, projectile = false, homing = false, aimTarget = false, leg = false;
    float k = 1;               // extra size factor (world-sized events on a resized body)
    uint32_t seed = 1;
};

struct DrawItem { std::wstring tex; ImVec2 p[4]; ImU32 color; float depth; ImVec2 uv0{0, 0}, uv1{1, 1}; float ends[2] = {0, 0}; };

struct State {
    fs::path root, texDir;
    std::string model;
    float scale = 1, world = 1;  // body / world metres per RoR2 metre
    std::map<std::string, Effect> effects;
    std::map<int, std::map<int, Track>> tracks;  // clip -> dummy -> model-space positions
    std::map<int, Vec3> rest;
    std::vector<Instance> live;
    std::optional<Vec3> lastAim;
    std::vector<Event> persistent;
    std::mt19937 rng{1234};
    bool loaded = false;
} s;

std::mutex g_drawMutex;
std::vector<DrawItem> g_draw;
std::optional<game::Camera> g_drawCam;
std::atomic<float> g_width{1920}, g_height{1080};

float Hash(uint32_t x) {  // deterministic [0,1)
    x ^= x >> 16; x *= 0x7feb352d; x ^= x >> 15; x *= 0x846ca68b; x ^= x >> 16;
    return float(x & 0xffffff) / float(0x1000000);
}
Vec3 RandomDir(uint32_t seed) {
    const float z = Hash(seed) * 2 - 1, a = Hash(seed * 7 + 3) * 2 * Pi, r = std::sqrt(std::max(0.f, 1 - z * z));
    return {r * std::cos(a), z, r * std::sin(a)};
}

std::optional<Vec3> DummyModel(uintptr_t boss, int dummy) {
    if (dummy < 0) return std::nullopt;
    if (const auto cur = game::CurrentAnimation(boss)) {
        const auto clip = s.tracks.find(cur->id);
        if (clip != s.tracks.end()) {
            const auto t = clip->second.find(dummy);
            if (t != clip->second.end() && !t->second.p.empty()) {
                const float x = std::max(0.f, cur->time) / t->second.dt;
                const size_t i = std::min(t->second.p.size() - 1, size_t(x));
                const size_t j = std::min(t->second.p.size() - 1, i + 1);
                const float f = std::clamp(x - float(i), 0.f, 1.f);
                return Add(Mul(t->second.p[i], 1 - f), Mul(t->second.p[j], f));
            }
        }
    }
    const auto r = s.rest.find(dummy);
    if (r != s.rest.end()) return r->second;
    return std::nullopt;
}
std::optional<Vec3> DummyWorld(uintptr_t boss, int dummy) {
    const auto bp = game::Position(boss);
    const auto yaw = game::Yaw(boss);
    if (!bp || !yaw) return std::nullopt;
    const Vec3 m = DummyModel(boss, dummy).value_or(Vec3{0, 1.0f, 0});
    const float c = std::cos(*yaw), sn = std::sin(*yaw);
    return Vec3{bp->x + c * m.x + sn * m.z, bp->y + m.y, bp->z - sn * m.x + c * m.z};
}
Vec3 Chest(uintptr_t player) {
    const auto p = game::Position(player).value_or(Vec3{});
    return {p.x, p.y + 1.1f, p.z};
}

Layer ParseLayer(const nlohmann::json& j, float k) {
    Layer l;
    l.kind = j.value("kind", std::string("sprite"));
    l.tex = j.value("tex", std::string());
    const auto c = j.value("color", std::vector<float>{1, 1, 1, 1});
    for (size_t i = 0; i < 4 && i < c.size(); ++i) l.color[i] = std::clamp(c[i], 0.f, 1.f);
    l.size = j.value("size", 1.f) * k;
    l.life = j.value("life", 1.f);
    l.speed = j.value("speed", 0.f) * k;
    l.radius = j.value("radius", 0.f) * k;
    l.delay = j.value("delay", 0.f);
    l.duration = j.value("duration", 0.f);
    l.sizeStart = j.value("size_start", 1.f);
    l.sizeEnd = j.value("size_end", 1.f);
    l.width = j.value("width", 0.f) * k;
    l.count = std::clamp(j.value("count", 1), 1, 24);
    l.loop = j.value("loop", false);
    l.stretch = j.value("stretch", false);
    const auto o = j.value("offset", std::vector<float>{0, 0, 0});
    if (o.size() == 3) l.offset = {o[0] * k, o[1] * k, o[2] * k};
    const auto d = j.value("drift", std::vector<float>{0, 0, 0});
    if (d.size() == 3) l.drift = {d[0] * k, d[1] * k, d[2] * k};
    const auto tiles = j.value("tiles", std::vector<int>{1, 1});
    if (tiles.size() == 2) { l.tilesX = std::max(1, tiles[0]); l.tilesY = std::max(1, tiles[1]); }
    l.frames = std::clamp(j.value("frames", l.tilesX * l.tilesY), 1, l.tilesX * l.tilesY);
    l.cycles = j.value("cycles", 1.f);
    const auto rot = j.value("rot", std::vector<float>{0, 360});
    if (rot.size() == 2) { l.rotMin = rot[0]; l.rotMax = rot[1]; }
    l.spin = j.value("spin", 0.f);
    for (const auto& c : j.value("colors", nlohmann::json::array()))
        if (c.size() == 5) l.colors.push_back({c[0], c[1], c[2], c[3], c[4]});
    l.sizes = j.value("sizes", std::vector<float>{});
    l.stages = j.value("stages", std::vector<std::string>{});
    return l;
}
}  // namespace

void Init(const std::wstring& root) { s.root = root; }
bool Loaded() { return s.loaded; }

void Unload() {
    s.effects.clear(); s.tracks.clear(); s.rest.clear(); s.live.clear(); s.lastAim.reset(); s.persistent.clear();
    s.loaded = false;
    std::lock_guard lock(g_drawMutex);
    g_draw.clear();
}

void Load(const std::string& model, const std::string& folder) {
    Unload();
    std::ifstream in(fs::path(folder) / "vfx.json");
    if (!in) return;
    try {
        const auto j = nlohmann::json::parse(in);
        s.model = model;
        s.scale = j.value("scale", 1.f);
        s.world = j.value("world", s.scale);
        s.texDir = s.root / "mod" / "vfx" / model;
        for (const auto& [name, e] : j.at("effects").items()) {
            Effect fx;
            fx.duration = e.value("duration", 0.5f);
            for (const auto& l : e.at("layers")) fx.layers.push_back(ParseLayer(l, s.scale));
            s.effects.emplace(name, std::move(fx));
        }
        const auto tracks = j.value("dummies", nlohmann::json::object());  // items() of a temporary dangles
        const auto rest = j.value("rest", nlohmann::json::object());
        for (const auto& [clip, dummies] : tracks.items())
            for (const auto& [dummy, t] : dummies.items()) {
                Track tr; tr.dt = t.value("dt", 0.1f);
                for (const auto& p : t.at("p")) tr.p.push_back({p[0], p[1], p[2]});
                s.tracks[std::stoi(clip)][std::stoi(dummy)] = std::move(tr);
            }
        for (const auto& [dummy, p] : rest.items()) s.rest[std::stoi(dummy)] = {p[0], p[1], p[2]};
        for (const auto& e : j.value("persistent", nlohmann::json::array())) {
            if (e.value("native", false)) continue;  // resident SpEffect FXR on the body (tools/ror2/ror2_fxr.py)
            if (e.value("source", false)) continue;  // drawn by RoR2's particle runtime (Ror2Controller body effects)
            Event ev;
            ev.type = e.value("type", std::string("attach"));
            ev.fx = e.value("fx", std::string());
            ev.dummy = e.value("dummy", -1);
            ev.duration = e.value("duration", 1e9f);
            ev.width = e.value("width", 0.f);
            s.persistent.push_back(std::move(ev));
        }
        s.loaded = true;
        log::Info("vfx: {} loaded {} RoR2 effects, {} clip tracks", model, s.effects.size(), s.tracks.size());
    } catch (const std::exception& e) {
        log::Warn("vfx: {} vfx.json invalid: {}", model, e.what());
        Unload();
    }
}

void Start(uintptr_t boss, uintptr_t player) {
    for (const auto& e : s.persistent) Spawn(e, boss, player);
}

void Spawn(const Event& e, uintptr_t boss, uintptr_t player) {
    if (!s.loaded || !boss) return;
    const auto fx = [](const std::string& n) -> const Effect* { const auto it = s.effects.find(n); return it == s.effects.end() ? nullptr : &it->second; };
    const auto from = DummyWorld(boss, e.dummy);
    if (!from) return;
    const Vec3 target = Chest(player);
    Instance in;
    in.seed = s.rng();
    in.k = e.world && s.scale > 0 ? s.world / s.scale : 1.f;
    if (e.type == "leg") {  // RoR2 ClayBoss legs: a line from the body socket down to the ground beside it
        in.fx = fx(e.fx);
        if (!in.fx) return;
        in.line = in.leg = true; in.dummy = e.dummy; in.a = *from; in.b = *from;
        in.width = e.width * s.scale; in.life = 1e9f;
        s.live.push_back(in);
        return;
    }
    if (e.type == "attach" || e.type == "flash" || e.type == "blast") {
        in.fx = fx(e.fx);
        if (!in.fx) return;
        in.pos = e.atTarget ? (s.lastAim ? *s.lastAim : target) : *from;
        in.dummy = e.type == "attach" ? e.dummy : -1;
        in.life = e.type == "attach" ? std::max(0.1f, e.duration) : in.fx->duration;
        s.live.push_back(in);
    } else if (e.type == "beam" || e.type == "tracer") {
        in.fx = fx(e.fx);
        if (!in.fx) return;
        in.line = true; in.beam = e.type == "beam"; in.grow = e.grow;
        in.dummy = e.dummy; in.a = *from;
        in.b = e.type == "tracer" && s.lastAim ? *s.lastAim : target;
        in.aimTarget = in.beam;
        in.width = e.width * s.scale;
        in.life = in.beam ? std::max(0.1f, e.duration) : 0.3f;
        if (!in.beam) {  // tracer: hit effect where it lands
            s.live.push_back(in);
            if (const Effect* hit = fx(e.impact)) { Instance h; h.fx = hit; h.pos = in.b; h.life = hit->duration; h.seed = s.rng(); s.live.push_back(h); }
            return;
        }
        s.live.push_back(in);
    } else if (e.type == "projectile") {
        const Effect* ghost = fx(e.ghost);
        const Vec3 dir = Norm(Sub(target, *from));
        const int n = std::clamp(e.count, 1, 12);
        for (int k = 0; k < n; ++k) {
            const float yaw = n > 1 ? (float(k) / float(n - 1) - 0.5f) * e.spread * Pi / 180 : 0;
            const float c = std::cos(yaw), sn = std::sin(yaw);
            Instance p;
            p.seed = s.rng();
            p.k = in.k;
            p.fx = ghost; p.impact = fx(e.impact); p.projectile = true; p.homing = e.homing;
            p.pos = *from;
            p.vel = Mul(Vec3{c * dir.x + sn * dir.z, dir.y, -sn * dir.x + c * dir.z}, std::max(1.f, e.speed));
            p.travelLeft = std::max(Len(Sub(target, *from)) + 1.0f, 2.f);
            p.life = e.life > 0 ? e.life : 6;
            s.live.push_back(p);
        }
    }
}

void Tick(float dt, uintptr_t boss, uintptr_t player) {
    if (!s.loaded) return;
    dt = std::clamp(dt, 0.f, 0.1f);
    const Vec3 target = Chest(player);
    std::vector<Instance> spawned;
    for (auto& in : s.live) {
        in.age += dt;
        if (in.dummy >= 0 && boss)
            if (const auto p = DummyWorld(boss, in.dummy)) (in.line ? in.a : in.pos) = *p;
        if (in.beam && in.aimTarget) { in.b = target; s.lastAim = target; }
        if (in.leg && boss)
            if (const auto bp = game::Position(boss)) {
                const float ox = in.a.x - bp->x, oz = in.a.z - bp->z, r = std::max(0.05f, std::hypot(ox, oz));
                const float reach = std::max(0.f, in.a.y - bp->y) * 0.6f;
                in.b = {in.a.x + ox / r * reach, bp->y, in.a.z + oz / r * reach};
            }
        if (in.projectile) {
            if (in.homing) {
                const Vec3 want = Mul(Norm(Sub(target, in.pos)), Len(in.vel));
                in.vel = Add(Mul(in.vel, 0.92f), Mul(want, 0.08f));
            }
            const Vec3 step = Mul(in.vel, dt);
            in.pos = Add(in.pos, step);
            in.travelLeft -= Len(step);
            if (in.travelLeft <= 0 || Len(Sub(in.pos, target)) < 0.6f) {
                if (in.impact) { Instance h; h.fx = in.impact; h.pos = in.pos; h.life = in.impact->duration; h.seed = in.seed + 1; spawned.push_back(h); }
                in.age = in.life + 1;
            }
        }
    }
    std::erase_if(s.live, [](const Instance& in) { return in.age > in.life; });
    for (auto& h : spawned) s.live.push_back(h);

    // project into draw items
    const float W = g_width.load(), H = g_height.load();
    const auto pp = game::Position(player);
    const auto cam = game::MainCamera(pp ? &*pp : nullptr);
    std::vector<DrawItem> items;
    if (cam) {
        const float focal = H * 0.5f / std::tan(cam->fov * 0.5f);
        auto color = [](const float c[4], float alpha) {
            return IM_COL32(int(c[0] * 255), int(c[1] * 255), int(c[2] * 255), int(std::clamp(c[3] * alpha, 0.f, 1.f) * 255));
        };
        auto tex = [](const std::string& t) { return t.empty() ? std::wstring() : (s.texDir / t).wstring(); };
        auto sprite = [&](const std::string& t, Vec3 at, float size, ImU32 col, float rot, ImVec2 uv0 = {0, 0}, ImVec2 uv1 = {1, 1}) {
            const auto p = game::Project(*cam, at, W, H);
            if (!p || size <= 0) return;
            const float r = size * 0.5f * focal / p->depth;
            if (r < 0.5f || r > W * 2) return;
            DrawItem d{tex(t).empty() ? (s.texDir / "glow.etdi").wstring() : tex(t), {}, col, p->depth, uv0, uv1};
            const float c = std::cos(rot) * r, sn = std::sin(rot) * r;
            d.p[0] = ImVec2(p->x - c + sn, p->y - sn - c); d.p[1] = ImVec2(p->x + c + sn, p->y + sn - c);
            d.p[2] = ImVec2(p->x + c - sn, p->y + sn + c); d.p[3] = ImVec2(p->x - c - sn, p->y - sn + c);
            items.push_back(std::move(d));
        };
        auto segment = [&](const std::string& t, Vec3 a, Vec3 b, float width, ImU32 col) {
            // clip to the near plane in world space
            auto depth = [&](Vec3 v) { const Vec3 d = Sub(v, cam->position); return d.x * cam->forward.x + d.y * cam->forward.y + d.z * cam->forward.z; };
            float da = depth(a), db = depth(b);
            if (da < 0.1f && db < 0.1f) return;
            if (da < 0.1f) { a = Add(a, Mul(Sub(b, a), (0.1f - da) / (db - da))); da = 0.1f; }
            if (db < 0.1f) { b = Add(b, Mul(Sub(a, b), (0.1f - db) / (da - db))); db = 0.1f; }
            const auto pa = game::Project(*cam, a, W, H), pb = game::Project(*cam, b, W, H);
            if (!pa || !pb) return;
            float dx = pb->x - pa->x, dy = pb->y - pa->y;
            const float l = std::hypot(dx, dy);
            if (l < 0.5f) return;
            dx /= l; dy /= l;
            const float wa = std::max(0.75f, width * 0.5f * focal / pa->depth), wb = std::max(0.75f, width * 0.5f * focal / pb->depth);
            DrawItem d{tex(t), {}, col, (pa->depth + pb->depth) * 0.5f};
            d.ends[0] = pa->depth; d.ends[1] = pb->depth;
            d.p[0] = ImVec2(pa->x - dy * wa, pa->y + dx * wa); d.p[1] = ImVec2(pb->x - dy * wb, pb->y + dx * wb);
            d.p[2] = ImVec2(pb->x + dy * wb, pb->y - dx * wb); d.p[3] = ImVec2(pa->x + dy * wa, pa->y - dx * wa);
            items.push_back(std::move(d));
        };
        for (const auto& in : s.live) {
            if (!in.fx) continue;
            const float fade = in.life > 0 ? std::clamp((in.life - in.age) / std::min(0.25f, in.life), 0.f, 1.f) : 1.f;
            const float grow = in.grow ? std::clamp(in.age / std::max(0.1f, in.life), 0.f, 1.f) : 1.f;
            if (in.line) {
                for (const auto& l : in.fx->layers)
                    if (l.kind == "line" || l.kind == "trail") {
                        const float w = (in.width > 0 ? in.width : std::max(l.width, 0.02f)) * grow * in.k;
                        segment(l.tex, in.a, in.b, w, color(l.color, fade));
                    }
                continue;
            }
            const Vec3 origin = in.pos;
            for (size_t li = 0; li < in.fx->layers.size(); ++li) {
                const Layer& l = in.fx->layers[li];
                const Vec3 offset = Mul(l.offset, in.k);
                if (l.kind == "glow") {
                    sprite("", Add(origin, offset), l.size * in.k, color(l.color, fade * 0.8f), 0);
                    continue;
                }
                if (l.kind != "sprite") continue;
                if (l.life <= 0) {  // static mesh-like part
                    sprite(l.tex, Add(origin, offset), l.size * in.k, color(l.color, fade), 0);
                    continue;
                }
                const bool looping = l.loop || in.dummy >= 0 || in.projectile;
                for (int k = 0; k < l.count; ++k) {
                    const uint32_t seed = in.seed * 131 + uint32_t(li) * 977 + uint32_t(k) * 7919;
                    float age;
                    if (looping) {
                        const float start = l.delay + float(k) * l.life / float(l.count);
                        if (in.age < start) continue;
                        age = std::fmod(in.age - start, l.life);
                    } else {
                        age = in.age - l.delay - Hash(seed) * std::min(0.05f, l.duration);
                    }
                    if (age < 0 || age > l.life) continue;
                    const float u = age / l.life;
                    const Vec3 dir = RandomDir(seed);
                    const Vec3 at = Add(Add(Add(origin, offset), Mul(dir, (l.radius * Hash(seed + 11) + l.speed * age) * in.k)), Mul(l.drift, age * in.k));
                    float sizeU = l.sizeStart + (l.sizeEnd - l.sizeStart) * u;
                    if (!l.sizes.empty()) {  // size over lifetime curve
                        const float x = u * float(l.sizes.size() - 1);
                        const size_t i0 = std::min(l.sizes.size() - 1, size_t(x)), i1 = std::min(l.sizes.size() - 1, i0 + 1);
                        sizeU = l.sizes[i0] + (l.sizes[i1] - l.sizes[i0]) * (x - float(i0));
                    }
                    const float size = l.size * sizeU * in.k;
                    float col[4] = {l.color[0], l.color[1], l.color[2], l.color[3]};
                    float alpha;
                    if (!l.colors.empty()) {  // colour over lifetime (RoR2 fades through its own alpha keys)
                        size_t i = 0;
                        while (i + 1 < l.colors.size() && l.colors[i + 1][0] < u) ++i;
                        const auto& a = l.colors[i];
                        const auto& b = l.colors[std::min(i + 1, l.colors.size() - 1)];
                        const float f = b[0] > a[0] ? std::clamp((u - a[0]) / (b[0] - a[0]), 0.f, 1.f) : 0.f;
                        for (int c = 0; c < 3; ++c) col[c] *= a[1 + c] + (b[1 + c] - a[1 + c]) * f;
                        alpha = (a[4] + (b[4] - a[4]) * f) * fade;
                    } else {
                        alpha = (1 - u) * (u < 0.1f ? u / 0.1f : 1.f) * fade;
                    }
                    ImVec2 uv0{0, 0}, uv1{1, 1};
                    if (l.frames > 1) {  // flipbook frame for this age (row-major from the top-left, as Unity)
                        const int f = int(std::fmod(u * l.cycles, 1.f) * float(l.frames)) % l.frames;
                        const float w = 1.f / float(l.tilesX), h = 1.f / float(l.tilesY);
                        uv0 = {float(f % l.tilesX) * w, float(f / l.tilesX) * h};
                        uv1 = {uv0.x + w, uv0.y + h};
                    }
                    const float rot = (l.rotMin + (l.rotMax - l.rotMin) * Hash(seed + 5) + l.spin * age) * Pi / 180;
                    if (l.stretch && std::abs(l.speed) > 0.01f)
                        segment(l.tex, at, Sub(at, Mul(dir, std::copysign(std::max(size, std::abs(l.speed) * 0.05f * in.k), l.speed))), size * 0.5f, color(col, alpha));
                    else
                        sprite(l.stages.empty() ? l.tex : l.stages[std::min(l.stages.size() - 1, size_t(u * float(l.stages.size())))],
                               at, size, color(col, alpha), rot, uv0, uv1);
                }
            }
        }
    }
    std::sort(items.begin(), items.end(), [](const DrawItem& a, const DrawItem& b) { return a.depth > b.depth; });
    std::lock_guard lock(g_drawMutex);
    g_draw = std::move(items);
    g_drawCam = cam;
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
    for (const auto& d : items) {
        const auto t = platform::overlay::GetTexture(d.tex);
        if (!t.id) continue;  // not loaded (yet) / missing: never a white square
        const float a = d.ends[0] > 0 ? d.ends[0] : d.depth, b = d.ends[1] > 0 ? d.ends[1] : d.depth;
        out.Quad(t.id, d.p, {a, b, b, a}, {d.uv0, ImVec2(d.uv1.x, d.uv0.y), d.uv1, ImVec2(d.uv0.x, d.uv1.y)}, d.color);
    }
    out.Submit();
}

std::optional<game::Vec3> DummyPosition(uintptr_t boss, int dummy) {
    const auto p = DummyWorld(boss, dummy);
    if (!p) return std::nullopt;
    return game::Vec3{p->x, p->y, p->z};
}

}  // namespace nbl::lab::vfx
