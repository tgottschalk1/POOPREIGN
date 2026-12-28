// Offline simulation of the HELLDIVERS 2 controller (src/lab/hd2_ai.cpp) - no game needed.
//
//   Hd2Sim <bosses dir> [registry id ...] [--seconds N] [--verbose]
//
// The real Hd2Controller runs against stubbed engine calls: a body that plays the requested clip (durations from the
// registry), moves by the clip's root motion (hd2.json "speeds", direction from the clip name: F / B / L / R, the
// jetpack leap's override), turns where the controller sets its yaw; a scripted player circles it, closes in, backs
// off and hits it now and then. Reported per unit: clip switches and the shortest stays in a looping clip (flicker:
// the owner's 2026-11-07 test had Run <-> CombatIdle every 30-100 ms), bursts fired and how many on the move, turns in
// place, time per movement kind, shots / reloads / grenades / rockets / leaps. Exit code 1 when a unit flickers.
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <iostream>
#include <map>
#include <random>
#include <string>
#include <vector>
#include "game/chr.hpp"
#include "game/layout.hpp"
#include "game/camera.hpp"
#include "lab/hd2_ai.hpp"
#include "lab/mc_fx.hpp"
#include "lab/vfx.hpp"
#include "lab/registry.hpp"
#include "platform/log.hpp"

using namespace nbl;

namespace {
struct Body {
    game::Vec3 pos;
    float yaw = 0;
    int hp = 500, hpMax = 500;
    int clip = -1;
    float time = 0;
};
const lab::BossDef* g_def = nullptr;
Body g_boss, g_player, g_mate;
constexpr uintptr_t kBoss = 1, kPlayer = 2, kMate = 3;
Body& B(uintptr_t chr) { return chr == kBoss ? g_boss : chr == kMate ? g_mate : g_player; }
double g_now = 0;  // simulated seconds; every scene starts a minute after the last
bool g_verbose = false;
std::map<std::string, int> g_logCounts;
std::map<std::string, int> g_sounds;

const lab::AnimDef* ById(int id) {
    for (const auto& a : g_def->animations)
        if (a.id == id) return &a;
    return nullptr;
}
const lab::AnimDef* ByRequest(int req) {
    for (const auto& a : g_def->animations)
        if (a.request == req) return &a;
    return nullptr;
}
std::string NameOf(int id) {
    const auto* a = ById(id);
    if (!a) return std::to_string(id);
    std::string n = a->name;
    const std::string pre = "HELLDIVERS 2 ";
    return n.rfind(pre, 0) == 0 ? n.substr(pre.size()) : n;
}
}  // namespace

// ---------------------------------------------------------------- engine stubs
namespace nbl::game {
uint32_t debugFlags = 0;
bool SetDebugFlags(uintptr_t, uint32_t set, uint32_t clear) { debugFlags = (debugFlags | set) & ~clear; return true; }
Layout& L() { static Layout layout; return layout; }
bool SetAnimationSpeed(uintptr_t, float, float) { return false; }
std::optional<AnimState> CurrentAnimation(uintptr_t chr) {
    if (chr == kPlayer || B(chr).clip < 0) return std::nullopt;
    const auto* a = ById(B(chr).clip);
    return AnimState{B(chr).clip, B(chr).time, a ? a->duration : 1.f, -1};
}
bool RequestAnimation(uintptr_t chr, int32_t id) {
    if (chr == kPlayer) return false;
    const auto* a = ByRequest(id);
    if (!a) return false;
    B(chr).clip = a->id;
    B(chr).time = 0;
    return true;
}
std::optional<std::array<int32_t, 2>> Hp(uintptr_t chr) {
    if (chr != kPlayer) return std::array<int32_t, 2>{B(chr).hp, B(chr).hpMax};
    return std::array<int32_t, 2>{1000, 1000};
}
bool SetHp(uintptr_t chr, int32_t hp) {
    if (chr != kPlayer) B(chr).hp = hp;
    return true;
}
std::optional<Vec3> Position(uintptr_t chr) { return B(chr).pos; }
bool SetPosition(uintptr_t chr, const Vec3& p) {
    B(chr).pos = p;
    return true;
}
std::optional<float> Yaw(uintptr_t chr) { return B(chr).yaw; }
std::optional<bool> HasSpEffect(uintptr_t, int32_t) { return false; }
bool ApplySpEffect(uintptr_t, int32_t) { return true; }
bool RemoveSpEffect(uintptr_t, int32_t) { return true; }
std::optional<Camera> MainCamera(const Vec3*) { return std::nullopt; }
bool SetYaw(uintptr_t chr, float yaw) {
    B(chr).yaw = yaw;
    return true;
}
}  // namespace nbl::game
namespace nbl::lab::audio {
void PlaySample(const std::string& file, float, float, float) { ++g_sounds[file]; }
}  // namespace nbl::lab::audio
namespace nbl::lab::vfx {
void Spawn(const Event&, uintptr_t, uintptr_t) {}
}  // namespace nbl::lab::vfx
// the other controllers the registry links (Minecraft / Valheim / RoR2) need these too; HD2 only draws Beam / Explosion
namespace nbl::lab::mc_fx {
void Soft(const std::string&, const game::Vec3&, const game::Vec3&, const SoftLook&) {}
void Blast(const game::Vec3&, float) {}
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
bool Find(const game::Vec3&, const game::Vec3& to, int, std::vector<game::Vec3>& out) {
    out = {to};
    return true;
}
std::optional<game::Vec3> Ground(const game::Vec3& near, float) { return game::Vec3{near.x, 0.f, near.z}; }
}  // namespace nbl::lab::mc_path
namespace nbl::platform::log {
void Write(std::string_view, std::string_view message) {
    std::string m(message);
    for (const char* k : {"melee", "throws a grenade", "rocket salvo", "jetpack leap", "staggered", "fires a flare", "lost the player", "landed", "shield blocks", "zone"})
        if (m.find(k) != std::string::npos) ++g_logCounts[k];
    if (g_verbose) std::cout << "    " << m << '\n';
}
}  // namespace nbl::platform::log

// ---------------------------------------------------------------- simulation
namespace {
// root motion of a clip in the body's local frame (x: model +X, z: model +Z; forward is -Z, WalkR travels -X)
std::pair<float, float> RootMotion(int id) {
    const auto* a = ById(id);
    if (!a || !g_def->hd2) return {0, 0};
    std::string n = NameOf(id);
    const std::string base = n.rfind("Fire", 0) == 0 && n != "FireFlare" && n != "FireRockets" ? n.substr(4) : n;
    if (base == "Leap") return {0, -8.f / std::max(.1f, a->duration)};
    const float v = g_def->hd2->Num("speeds", base.c_str(), 0);
    if (v <= 0) return {0, 0};
    if (base == "WalkB") return {0, v};
    if (base == "WalkL") return {v, 0};
    if (base == "WalkR") return {-v, 0};
    return {0, -v};  // Walk / WalkF / Run
}

struct Report {
    int switches = 0, flicker = 0, bursts = 0, burstsMoving = 0, turns = 0, deaths = 0;
    int shots = 0;
    float shortestLoopStay = 1e9f;
    std::map<std::string, float> timeIn;
    std::vector<std::string> flickerPairs, shortStays;
};

Report Run(float seconds) {
    Report r;
    lab::Hd2Controller c;
    g_now += 60;
    std::mt19937 rng(7);
    g_boss = {};
    g_boss.hp = g_boss.hpMax = 500;
    g_player = {};
    g_player.pos = {0, 0, -25};
    const float dt = 1.f / 60.f;
    int lastClip = -1;
    float stay = 0;
    std::vector<std::pair<int, float>> recent;  // (clip, stay) of the last switches
    bool wasFiring = false;
    float hitTimer = 4, deadFor = 0;
    for (int f = 0; f < int(seconds / dt); ++f) {
        const float t = f * dt;
        // the player: circles at 15 m for 25 s, closes in to 3 m, backs off to 40 m, circles fast, repeat
        const float phase = std::fmod(t, 80.f);
        float radius = phase < 25 ? 15.f : phase < 40 ? std::max(3.f, 15.f - (phase - 25) * 1.5f) : phase < 55 ? 3.f + (phase - 40) * 2.5f : 20.f;
        const float ang = t * (phase < 55 ? .25f : .6f);
        g_player.pos = {g_boss.pos.x + radius * std::cos(ang), 0, g_boss.pos.z + radius * std::sin(ang)};
        if ((hitTimer -= dt) <= 0 && g_boss.hp > 0) {  // a player hit every 3-6 s (never lethal here)
            hitTimer = std::uniform_real_distribution<float>(3, 6)(rng);
            g_boss.hp = std::max(0, g_boss.hp - 60);
        }
        if (g_boss.hp <= 0 && (deadFor += dt) > 3.f) {  // killed (a fatal zone gave out): a fresh unit takes its place
            ++r.deaths;
            r.shots += c.Shots();
            c = lab::Hd2Controller();
            g_boss.hp = g_boss.hpMax;
            g_boss.clip = -1;
            deadFor = 0;
        }
        lab::Hd2TestClock(g_now += dt);
        c.Tick(dt, kBoss, kPlayer, *g_def, false);
        // body: clip time, root motion along the yaw
        if (const auto* a = ById(g_boss.clip)) g_boss.time = std::min(a->duration, g_boss.time + dt);
        const auto [lx, lz] = RootMotion(g_boss.clip);
        const float fx = -std::sin(g_boss.yaw), fz = -std::cos(g_boss.yaw), rx = -std::cos(g_boss.yaw), rz = std::sin(g_boss.yaw);
        g_boss.pos.x += (-lz * fx - lx * rx) * dt;
        g_boss.pos.z += (-lz * fz - lx * rz) * dt;
        // bookkeeping
        const std::string name = NameOf(g_boss.clip);
        r.timeIn[name] += dt;
        if (g_boss.clip != lastClip) {
            if (lastClip >= 0) {
                ++r.switches;
                const auto* prev = ById(lastClip);
                if (prev && prev->loop) r.shortestLoopStay = std::min(r.shortestLoopStay, stay);
                if (prev && prev->loop && stay < .1f && r.shortStays.size() < 4)
                    r.shortStays.push_back(NameOf(lastClip) + " " + std::to_string(int(stay * 1000)) + " ms -> " + name + " at " + std::to_string(int(t)) + " s");
                recent.push_back({lastClip, stay});
                if (recent.size() > 4) recent.erase(recent.begin());
                // flicker: A -> B -> A -> B with every stay under 0.25 s
                if (recent.size() == 4 && recent[0].first == recent[2].first && recent[1].first == recent[3].first &&
                    std::all_of(recent.begin(), recent.end(), [](const auto& p) { return p.second < .25f; })) {
                    ++r.flicker;
                    if (r.flickerPairs.size() < 3) r.flickerPairs.push_back(NameOf(recent[0].first) + "<->" + NameOf(recent[1].first) + " at " + std::to_string(int(t)) + " s");
                }
            }
            if (name.rfind("Turn", 0) == 0) ++r.turns;
            lastClip = g_boss.clip;
            stay = 0;
        }
        stay += dt;
        // (aim-band variants "Fire<Base>Band<k>" count as their base; lobbed salvos "FireRockets<k>" are rockets)
        const bool firing = name.rfind("Fire", 0) == 0 && name != "FireFlare" && name.rfind("FireRockets", 0) != 0;
        if (firing && !wasFiring) {
            ++r.bursts;
            if (name != "FireAim" && name.rfind("FireAimBand", 0) != 0) ++r.burstsMoving;
        }
        wasFiring = firing;
    }
    r.shots += c.Shots();
    return r;
}
// A held scene: the body at the origin facing the player at `distance` m; `mate`: a second one beside it.
int g_worstFlips = 0;  // clip changes of the first body within one second
struct Scene { int flares = 0, lost = 0; float bothWalking = 0, oneWalking = 0; };
Scene Hold(float distance, bool mate, float seconds, float leaveAt = 1e9f) {
    lab::Hd2Controller a, b;
    g_now += 60;
    g_boss = {}, g_player = {}, g_mate = {};
    g_mate.pos = {4, 0, 0};
    g_logCounts.clear();
    Scene s;
    const float dt = 1.f / 60.f;
    int last = -1, flips = 0;
    g_worstFlips = 0;
    for (float t = 0; t < seconds; t += dt) {
        // breathes 5 cm round the distance every frame, as positions in the game do
        g_player.pos = {0, 0, t < leaveAt ? -distance + (int(t * 60) % 2 ? .05f : -.05f) : -400.f};
        if (std::fmod(t, 1.f) < dt) flips = 0;
        if (g_boss.clip != last) g_worstFlips = std::max(g_worstFlips, ++flips), last = g_boss.clip;
        lab::Hd2TestClock(g_now += dt);
        auto step = [&](lab::Hd2Controller& c, uintptr_t id) {  // held in place: only the choices count
            c.Tick(dt, id, kPlayer, *g_def, false);
            Body& body = B(id);
            if (const auto* k = ById(body.clip)) body.time = body.time + dt >= k->duration ? 0 : body.time + dt;
            return RootMotion(body.clip).second < 0;
        };
        const bool wa = step(a, kBoss), wb = mate && step(b, kMate);
        s.bothWalking += wa && wb ? dt : 0, s.oneWalking += wa != wb ? dt : 0;
    }
    s.flares = g_logCounts["fires a flare"], s.lost = g_logCounts["lost the player"];
    return s;
}
}  // namespace

int main(int argc, char** argv) {
    if (argc < 2) {
        std::cerr << "usage: Hd2Sim <bosses dir> [registry id ...] [--seconds N] [--verbose]\n";
        return 2;
    }
    std::vector<std::string> errors, ids;
    float seconds = 120;
    for (int i = 2; i < argc; ++i) {
        const std::string a = argv[i];
        if (a == "--seconds" && i + 1 < argc) seconds = std::stof(argv[++i]);
        else if (a == "--verbose") g_verbose = true;
        else ids.push_back(a);
    }
    const std::string dir = argv[1];
    const auto bosses = lab::LoadBosses(std::wstring(dir.begin(), dir.end()), &errors);
    int failures = 0;
    for (const auto& d : bosses) {
        if (!d.hd2 || (!ids.empty() && std::find(ids.begin(), ids.end(), d.id) == ids.end())) continue;
        const auto& cfg = *d.hd2;
        using Face = lab::Hd2Config::Face;
        auto check = [&](bool ok, const char* label) {
            if (!ok) {
                std::cerr << d.id << " failed " << label << '\n';
                ++failures;
            }
        };
        if (d.id == "hd2.ic_shield_devastator") {
            check(cfg.muzzleRight > .5f, "gun socket");
            for (float m : {1.5f, 2.f, 3.f})
                check(std::fabs(m * std::sin(cfg.AimOffset(m)) - cfg.muzzleRight) < .001f, "barrel alignment");
        }
        if (d.id == "hd2.hulk_bruiser")
            check(!cfg.canStrafe && cfg.stepMax == 0, "no phantom strafe");
        if (d.id == "hd2.commissar")
            check(cfg.stepMin == 4 && cfg.stepMax == 8 && cfg.strafeMin == 5, "commissar reposition");
        if (d.id == "hd2.annihilator_tank" || d.id == "hd2.barrager_tank" || d.id == "hd2.shredder_tank") {
            check(cfg.HullFace(0) == Face::Front && cfg.HullFace(3.14f) == Face::Back &&
                  cfg.HullFace(-1.57f) == Face::Left && cfg.HullFace(1.57f) == Face::Right, "hull orientation");
            check(std::any_of(cfg.zones.begin(), cfg.zones.end(), [](const auto& z) {
                return z.face == Face::Back && z.fatal && z.mainShare == 1.5f;
            }), "rear plate");
            check(cfg.Num("ai", "engage_max", 0) == 70, "tank range");
        }
        g_def = &d;
        if (d.id == "hd2.commissar") {
            check(Hold(12, true, 12).flares == 0, "no flare with a squadmate near");
            check(Hold(12, false, 12).flares == 1, "flare when left alone");
        }
        if (d.id == "hd2.devastator") {
            const Scene s = Hold(30, true, 40);
            std::printf("devastator pair at 30 m: one walks %.0f s, both %.0f s\n", s.oneWalking, s.bothWalking);
            check(s.oneWalking > 10 && s.bothWalking < .5f * s.oneWalking, "advance by turns");  // (a walking burst is finished)
            for (const float edge : {15.f, 50.f}) {  // the close range and the sight range: no clip flipping in a squad
                Hold(edge, true, 20);
                check(g_worstFlips <= 4, "steady at a range edge");
            }
            check(Hold(20, false, 40, 8).lost == 1, "gives up a lost player");
        }
        {
            lab::Hd2Config::Zone eye, vent;
            eye.at = {0, 2.68f, -.52f}, vent.at = {0, 2.47f, .63f}, eye.radius = vent.radius = .22f;
            const std::array<float, 3> front{0, 0, -15}, back{0, 0, 15}, high{0, 1.6f, -18}, up{0, .06f, .998f}, low{0, -.08f, .997f};
            check(cfg.Contact(eye, back, nullptr, nullptr) == 0 && cfg.Contact(vent, front, nullptr, nullptr) == 0 &&
                      cfg.Contact(vent, back, nullptr, nullptr) == 1 && cfg.Contact(eye, front, &high, &up) > 4 * cfg.Contact(eye, front, &high, &low),
                  "hit location");
        }
        g_logCounts.clear();
        g_sounds.clear();
        const Report r = Run(seconds);
        if (d.id == "hd2.ic_shield_devastator" && seconds >= 120)
            check(r.bursts > r.burstsMoving, "plants for close scatter bursts");
        std::printf("%-22s switches %4d  shortest loop stay %.2f s  flicker %d  bursts %3d (%3d on the move)  turns %3d  deaths %d  shots %d", d.id.c_str(), r.switches,
                    r.shortestLoopStay > 1e8f ? 0.f : r.shortestLoopStay, r.flicker, r.bursts, r.burstsMoving, r.turns, r.deaths, r.shots);
        for (const char* k : {"melee", "throws a grenade", "rocket salvo", "jetpack leap", "staggered", "fires a flare"})
            if (g_logCounts[k]) std::printf("  %s %d", k, g_logCounts[k]);
        std::printf("\n");
        std::vector<std::pair<float, std::string>> top;
        for (const auto& [n, s] : r.timeIn) top.push_back({s, n});
        std::sort(top.rbegin(), top.rend());
        std::printf("    time:");
        for (size_t i = 0; i < std::min<size_t>(7, top.size()); ++i) std::printf(" %s %.0f%%", top[i].second.c_str(), 100 * top[i].first / seconds);
        std::printf("\n");
        for (const auto& p : r.flickerPairs) std::printf("    FLICKER %s\n", p.c_str());
        for (const auto& p : r.shortStays) std::printf("    short stay: %s\n", p.c_str());
        if (r.flicker) ++failures;
    }
    for (const auto& e : errors) std::cerr << "registry: " << e << '\n';
    return failures ? 1 : 0;
}
