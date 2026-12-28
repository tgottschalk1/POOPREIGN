// Offline simulation of the RoR2 controller (src/lab/ror2_ai.cpp) on the shipped ror2.json files - no game needed.
//   Ror2Sim <bosses dir> [registry id ...] [--seconds N]
// The body plays the requested clip and travels by the motor velocity, or straight along its heading while a walk clip
// runs. The player circles, closes in and backs off; HP falls from full to 10 % over the run so every health gate opens.
// For 20 s of each 100 s a ridge stands between the two. Reported per body: casts per skill and time per driver.
// Fails when a body that can attack never does, or when an attack that needs a clear line starts behind the ridge.
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <iostream>
#include <map>
#include <string>
#include <vector>
#include "game/layout.hpp"
#include "game/chr.hpp"
#include "game/camera.hpp"
#include "lab/mc_fx.hpp"
#include "lab/registry.hpp"
#include "lab/ror2_ai.hpp"
#include "lab/vfx.hpp"
#include "platform/log.hpp"

using namespace nbl;

namespace {
constexpr uintptr_t kBoss = 1, kPlayer = 2;
const lab::BossDef* g_def = nullptr;
struct Body { game::Vec3 pos; float yaw = 0; int hp = 10000; int clip = -1; float time = 0; } g_boss, g_player;
std::optional<game::Vec3> g_velocity;
bool g_ridge = false;
std::map<std::string, int> g_strikes;
bool g_verbose = false;
std::string g_driver, g_cast;  // last driver / the skill whose first step started this tick
const lab::AnimDef* Find(int id, bool request) {
    for (const auto& a : g_def->animations)
        if ((request ? a.request : a.id) == id) return &a;
    return nullptr;
}
}  // namespace

namespace nbl::game {
bool SetDebugFlags(uintptr_t, uint32_t, uint32_t) { return true; }
Layout& L() { static Layout layout; return layout; }
std::optional<AnimState> CurrentAnimation(uintptr_t chr) {
    if (chr != kBoss || g_boss.clip < 0) return std::nullopt;
    const auto* a = Find(g_boss.clip, false);
    return AnimState{g_boss.clip, g_boss.time, a ? a->duration : 1.f, -1};
}
bool RequestAnimation(uintptr_t chr, int32_t id) {
    const auto* a = chr == kBoss ? Find(id, true) : nullptr;
    if (!a) return false;
    g_boss.clip = a->id;
    g_boss.time = 0;
    return true;
}
std::optional<std::array<int32_t, 2>> Hp(uintptr_t chr) { return std::array<int32_t, 2>{chr == kBoss ? g_boss.hp : 1000, chr == kBoss ? 10000 : 1000}; }
bool SetAnimationSpeed(uintptr_t, float, float) { return true; }
bool SetHp(uintptr_t chr, int32_t hp) { if (chr == kBoss) g_boss.hp = hp; return true; }
std::optional<Vec3> Position(uintptr_t chr) { return chr == kBoss ? g_boss.pos : g_player.pos; }
bool SetPosition(uintptr_t chr, const Vec3& p) { (chr == kBoss ? g_boss : g_player).pos = p; return true; }
std::optional<float> Yaw(uintptr_t chr) { return chr == kBoss ? g_boss.yaw : g_player.yaw; }
std::optional<bool> HasSpEffect(uintptr_t, int32_t) { return false; }
bool ApplySpEffect(uintptr_t, int32_t) { return true; }
bool RemoveSpEffect(uintptr_t, int32_t) { return true; }
std::optional<Camera> MainCamera(const Vec3*) { return std::nullopt; }
bool SetYaw(uintptr_t chr, float yaw) { (chr == kBoss ? g_boss : g_player).yaw = yaw; return true; }
}  // namespace nbl::game
namespace nbl::lab::audio { void PlaySample(const std::string&, float, float, float) {} }
namespace nbl::lab::vfx { void Spawn(const Event&, uintptr_t, uintptr_t) {} }
namespace nbl::lab::mc_fx {
void Soft(const std::string&, const game::Vec3&, const game::Vec3&, const SoftLook&) {}
void Beam(const game::Vec3&, const game::Vec3&, float, uint32_t) {}
void Explosion(const game::Vec3&, float) {}
void Poof(const game::Vec3&, float, float) {}
void Teleport(const game::Vec3&, const game::Vec3&, float, float) {}
void Emit(const std::string&, const game::Vec3&, const game::Vec3&) {}
void EmitColored(const std::string&, const game::Vec3&, const game::Vec3&, float, float, float) {}
void EmitSized(const std::string&, const game::Vec3&, const game::Vec3&, float, float, float, float, float, int, float) {}
void Arrow(const game::Vec3&, const game::Vec3&, float, uintptr_t, const std::string&, float, float) {}
std::vector<Impact> TakeImpacts(uintptr_t) { return {}; }
void Fangs(const game::Vec3&, float, int, uintptr_t) {}
void Cloud(const game::Vec3&, float, float, int, const std::string&, uintptr_t, const std::string&) {}
void Area(const game::Vec3&, float, float, float, float, float, float, uintptr_t, const std::string&) {}
void Ballistic(const game::Vec3&, const game::Vec3&, float, float, float, float, float, const std::string&, float, uintptr_t, const std::string&) {}
void Hurting(const game::Vec3&, const game::Vec3&, float, float, float, const std::string&, uintptr_t, const std::string&) {}
}  // namespace nbl::lab::mc_fx
namespace nbl::lab::mc_host {
bool Attached(const std::string&) { return false; }
void Strike(const std::string&, const game::Vec3&, const game::Vec3&, uintptr_t, float) {}
}  // namespace nbl::lab::mc_host
namespace nbl::lab::mc_path {
bool Find(const game::Vec3&, const game::Vec3& to, int, std::vector<game::Vec3>& out) { out = {to}; return true; }
std::optional<game::Vec3> Ground(const game::Vec3& near, float) { return game::Vec3{near.x, 0.f, near.z}; }
}  // namespace nbl::lab::mc_path
namespace nbl::platform::log {
void Write(std::string_view, std::string_view message) {
    const std::string m(message);
    if (g_verbose) std::cout << "    " << m << '\n';
    if (const auto k = m.find(" skill "), e = m.find(" step 0 "); k != std::string::npos && e != std::string::npos && e > k) g_cast = m.substr(k + 7, e - k - 7);
    if (const auto k = m.find(" driver "); k != std::string::npos && m.find("trace") == std::string::npos) g_driver = m.substr(k + 8);
}
}  // namespace nbl::platform::log

int main(int argc, char** argv) {
    if (argc < 2) return 2;
    std::vector<std::string> errors, ids;
    float seconds = 300;
    for (int i = 2; i < argc; ++i) {
        const std::string a = argv[i];
        if (a == "--seconds" && i + 1 < argc) seconds = std::stof(argv[++i]);
        else if (a == "--verbose") g_verbose = true;
        else ids.push_back(a);
    }
    lab::Ror2FxHooks fx;
    fx.dummy = [](uintptr_t, int) -> std::optional<game::Vec3> { return game::Vec3{g_boss.pos.x, g_boss.pos.y + 1.5f, g_boss.pos.z}; };
    fx.has = [](const std::string&, const std::string&) { return false; };
    fx.move = [](int, game::Vec3, float, float) {};
    fx.stop = fx.kill = [](int) {};
    // flat ground, and the ridge: a 200 m high wall around the midpoint of the two bodies
    fx.ground = [](float x, float top, float z, float) -> std::optional<float> {
        const float mx = (g_boss.pos.x + g_player.pos.x) / 2, mz = (g_boss.pos.z + g_player.pos.z) / 2;
        if (g_ridge && std::hypot(x - mx, z - mz) < 2.f) return top;
        return 0.f;
    };
    lab::SetRor2FxHooks(fx);
    lab::Ror2MotorHooks motor;
    motor.install = [](std::string&) { return true; };
    motor.setVelocity = [](uintptr_t, const std::optional<game::Vec3>& v) { g_velocity = v; };
    motor.strike = [](const std::string& clip, const game::Vec3&, const game::Vec3&, uintptr_t) { ++g_strikes[clip]; };
    lab::SetRor2MotorHooks(motor);

    const std::string dir = argv[1];
    const auto bosses = lab::LoadBosses(std::wstring(dir.begin(), dir.end()), &errors);
    int failures = 0, bodies = 0;
    for (const auto& def : bosses) {
        if (!def.ror2 || (!ids.empty() && std::find(ids.begin(), ids.end(), def.id) == ids.end())) continue;
        ++bodies;
        g_def = &def;
        const auto& c = *def.ror2;
        g_boss = {};
        g_player = {};
        g_player.pos = {0, 0, -20};
        g_velocity.reset();
        g_strikes.clear();
        g_driver.clear();
        std::map<std::string, int> casts;
        std::map<std::string, float> driverTime;
        lab::Ror2Controller ctrl;
        ctrl.Reset();
        const float dt = 1.f / 30.f;
        int behind = 0;
        float ridgeFor = 0;
        for (int f = 0; f < int(seconds / dt); ++f) {
            const float t = f * dt, phase = std::fmod(t, 100.f);
            g_boss.hp = int(10000 * (1.f - .9f * t / seconds));
            g_ridge = phase >= 60 && phase < 80 && t < seconds - 25.f;
            ridgeFor = g_ridge ? ridgeFor + dt : 0;
            const float want = t > seconds - 25.f ? 7.f : phase < 30 ? 18.f : phase < 45 ? 2.5f : phase < 80 ? 28.f : 60.f;
            // the player walks at up to 6 m/s toward the wanted distance while circling
            const float ax = g_player.pos.x - g_boss.pos.x, az = g_player.pos.z - g_boss.pos.z, d = std::max(.01f, std::hypot(ax, az));
            const float radial = std::clamp(want - d, -5.f, 5.f);
            g_player.pos.x += (ax / d * radial - az / d * 2.f) * dt;
            g_player.pos.z += (az / d * radial + ax / d * 2.f) * dt;
            g_cast.clear();
            ctrl.Tick(dt, kBoss, kPlayer, def, false);
            driverTime[g_driver] += dt;
            const auto* a = Find(g_boss.clip, false);
            if (!g_cast.empty()) {
                {
                    ++casts[g_cast];
                    // every driver of this skill needs a clear line: it must not start once the loss has been noticed. A driver
                    // that only needs it for its selection keeps its choice for its hold time (False Son's rain: 5 s).
                    bool all = true, any = false;
                    for (const auto& dr : c.drivers)
                        if (dr.skill >= 0 && c.skills[size_t(dr.skill)].name == g_cast) { any = true; all = all && (dr.fireNeedsSight || (dr.needsSight && dr.hold < 2.f)); }
                    const float gap = d - c.reach - c.targetRadius - 3.f;
                    if (any && all && ridgeFor > 3.f && gap > 6.f) ++behind;
                }
            }
            g_boss.time = std::min(a ? a->duration : 1.f, g_boss.time + dt);
            if (g_velocity) { g_boss.pos.x += g_velocity->x * dt; g_boss.pos.z += g_velocity->z * dt; }
            else if (g_boss.clip == c.loco.forward) { g_boss.pos.x -= std::sin(g_boss.yaw) * c.moveSpeed * dt; g_boss.pos.z -= std::cos(g_boss.yaw) * c.moveSpeed * dt; }
        }
        int total = 0, strikes = 0;
        std::printf("%-20s casts", def.id.c_str());
        for (const auto& s : c.skills) { std::printf(" %s %d", s.name.c_str(), casts[s.name]); total += casts[s.name]; }
        int damage = 0;
        for (const auto& [k, n] : g_strikes) {
            strikes += n;
            if (k.rfind("StrikeRor2D", 0) == 0) damage += n * std::atoi(k.c_str() + 11);  // the strike's name carries its damage
        }
        std::printf(" | strikes %d damage %d | behind cover %d\n", strikes, damage, behind);
        std::printf("    hits");
        for (const auto& [k, n] : g_strikes) std::printf(" %s x%d", k.size() > 10 ? k.c_str() + 10 : k.c_str(), n);
        std::printf("\n    drivers");
        for (const auto& [n, s] : driverTime) std::printf(" %s %.0f%%", n.empty() ? "-" : n.c_str(), 100 * s / seconds);
        std::printf("\n");
        if (!total || behind) { std::printf("    FAIL\n"); ++failures; }
    }
    for (const auto& e : errors) std::cerr << "registry: " << e << '\n';
    if (!bodies) { std::printf("no RoR2 bodies\n"); return 1; }
    return failures ? 1 : 0;
}
