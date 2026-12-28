// Nightwatch guns, engine side (gunner.hpp). Follows the bowgun path of mhw_weapon.cpp: the clips are Event states without input
// cancels, so the native action script stays quiet while this controller keeps the player inside them.
#include "lab/gunner.hpp"
#include "lab/gunner_rules.hpp"
#include "lab/gunner_zoom.hpp"

#include <windows.h>

#include <algorithm>
#include <array>
#include <atomic>
#include <cmath>
#include <filesystem>
#include <format>
#include <fstream>
#include <map>
#include <mutex>
#include <optional>
#include <set>
#include <sstream>
#include <thread>
#include <utility>
#include <vector>
#include <imgui.h>
#include <nlohmann/json.hpp>

#include "game/camera.hpp"
#include "game/ray.hpp"
#include "game/chars.hpp"
#include "game/chr.hpp"
#include "game/layout.hpp"
#include "game/memory.hpp"
#include "lab/arena2d.hpp"
#include "lab/audio.hpp"
#include "lab/callins_native.hpp"
#include "lab/ground.hpp"
#include "lab/quick_charge.hpp"
#include "lab/mc_fx.hpp"
#include "lab/trident.hpp"
#include "lab/mc_sword.hpp"
#include "lab/nw_fx.hpp"
#include "lab/nw_bodies.hpp"
#include "lab/leveling.hpp"
#include "lab/mhw_weapon.hpp"
#include "platform/d3d12_overlay.hpp"
#include "platform/log.hpp"

namespace nbl::lab::gunner {
namespace log = platform::log;
namespace fs = std::filesystem;
namespace gr = gunner_rules;
using nlohmann::json;

namespace {

// Equipment, as in mhw_weapon.cpp (verified there): player game data, active right slot, right weapon ids 8 bytes apart.
constexpr size_t kGameData = 0x5A0, kRightIndex = 0x278, kRightWeapon0 = 0x310, kArmStyle = 0x270;
constexpr float kAssist = 0.45f;  // metres beside a body that still count as aimed at it
constexpr int kLastHitHp = 2500;                         // estimate: from here on the killing blow is left to a native hit

// ---- data ---------------------------------------------------------------------------------------------------------------------
struct GunDef {
    int32_t weapon = 0, trigger = 0;
    gr::GunSpec spec;
    std::map<std::string, int32_t> clips;               // role -> Event clip
    float dllShare = 1;                                 // part of the damage written here; the native bullet does the rest
    int32_t blastBullet = 0;                            // rockets: the native explosion that is started where ours bursts (0: drawn by us)
    std::vector<gr::V3> mouth[2];                       // where the barrel (or each tube) ends: left, up, forward of the feet; aiming upright, lying
    std::vector<int32_t> blastWith;                     // more native bullets at the same place (dust)
    std::vector<float> level{1}, upgrade{1};            // damage factors by player level - 1 and by upgrade (item id - weapon)
};
struct Data {
    bool tried = false;
    std::vector<GunDef> guns;
    std::set<int32_t> ours;
    gr::MoveSpec move;
    int32_t safeEffect = 0, diveStamina = 12;            // effect row that makes invulnerable (0: none made yet)
    std::map<std::string, int32_t> releaseClips;         // Nightreign's own equip clips; they end in native idle
    std::map<int, std::string> carry;
    std::map<int32_t, int32_t> importedSource;
    std::map<std::string, std::vector<std::wstring>> sounds;
    std::map<std::string, std::vector<std::string>> reloadSteps;
} g_data;

template <class T> void Take(const json& j, const char* name, T& to) {
    if (const auto it = j.find(name); it != j.end() && (it->is_number() || it->is_boolean())) to = it->get<T>();
}
gr::Action ReadAction(const std::string& s) {
    static const std::map<std::string, gr::Action> names{{"semi", gr::Action::Semi}, {"auto", gr::Action::Auto}, {"bolt", gr::Action::Bolt}, {"pump", gr::Action::Pump},
        {"break", gr::Action::Break}, {"revolver", gr::Action::Revolver}, {"belt", gr::Action::Belt}, {"rocket", gr::Action::Rocket}};
    const auto it = names.find(s);
    return it != names.end() ? it->second : gr::Action::None;
}
// data/weapons/nw_<gun>.json and ar_<gun>.json (tools/nightwatch/data/make_weapons.py): s, m, degrees (half cone), damage in HP of one pellet at level 15.
gr::GunSpec ReadSpec(const std::string& key, const json& j) {
    gr::GunSpec s;
    s.key = key;
    s.name = j.at("name").get<std::string>();
    s.clip = j.at("clip").get<int>();
    s.damage = j.at("damage").get<float>();
    s.interval = 1 / std::clamp(j.at("rate").get<float>(), 0.2f, 25.f);
    Take(j, "pellets", s.pellets); Take(j, "pierce", s.pierce); Take(j, "automatic", s.automatic);
    Take(j, "spread_hip", s.spreadHip); Take(j, "spread_aim", s.spreadAim); Take(j, "recoil", s.recoil); Take(j, "recoil_max", s.recoilMax);
    Take(j, "recoil_return", s.recoilReturn); Take(j, "speed", s.speed); Take(j, "range", s.range); Take(j, "gravity", s.gravity);
    Take(j, "blast", s.blast); Take(j, "push_back", s.pushBack);
    if (const auto f = j.find("falloff"); f != j.end() && f->is_object()) { Take(*f, "start", s.falloffFrom); Take(*f, "end", s.falloffTo); Take(*f, "min", s.falloffMin); }
    if (const auto c = j.find("charge"); c != j.end() && c->is_object()) { Take(*c, "seconds", s.charge); Take(*c, "min_damage", s.chargeMin); }
    const auto& r = j.at("reload");
    s.shells = r.value("style", "") == "shells";
    Take(r, "loaded", s.reloadLoad); Take(r, "free", s.reloadFree); Take(r, "shell_in", s.shellIn); Take(r, "shell_one", s.shellOne); Take(r, "shell_out", s.shellOut);
    if (const auto a = j.find("action"); a != j.end() && a->is_string()) s.action = ReadAction(a->get<std::string>());
    Take(j, "one_handed", s.oneHanded); Take(j, "aim_speed", s.aimSpeed); Take(j, "zoom", s.zoom); Take(j, "homing", s.homing);
    Take(j, "spread_prone", s.spreadProne); Take(j, "recoil_side", s.recoilSide);
    if (const auto p = j.find("recoil_pattern"); p != j.end() && p->is_array())
        for (const auto& k : *p) if (k.is_array() && k.size() == 2 && k[0].is_number() && k[1].is_number()) s.pattern.emplace_back(std::clamp(k[0].get<float>(), -5.f, 5.f), std::clamp(k[1].get<float>(), -5.f, 5.f));
    if (s.action == gr::Action::Auto || s.action == gr::Action::Belt) s.automatic = true;
    else if (s.action != gr::Action::None) s.automatic = false;
    if (const std::string style = r.value("style", ""); style == "break" || style == "belt" || style == "revolver") s.reloadClip = "reload_" + style;
    s.zoom = std::clamp(s.zoom, 1.f, 8.f); s.homing = std::clamp(s.homing, 0.f, 180.f); if (s.aimSpeed >= 0) s.aimSpeed = std::clamp(s.aimSpeed, 0.1f, 1.f);
    // a typo in the data must not make a gun that never stops or never fires
    s.clip = std::clamp(s.clip, 1, 200); s.pellets = std::clamp(s.pellets, 1, 24); s.pierce = std::clamp(s.pierce, 1, 20);
    s.speed = std::clamp(s.speed, 5.f, 900.f); s.range = std::clamp(s.range, 5.f, 300.f); s.charge = std::clamp(s.charge, 0.f, 5.f);
    s.blast = std::clamp(s.blast, 0.f, 12.f); s.reloadFree = std::max(s.reloadFree, s.reloadLoad);
    return s;
}

json ReadJson(const fs::path& p) { std::ifstream f(p); return f ? json::parse(f, nullptr, true, true) : json(); }

void Load(const std::wstring& root) {
    if (std::exchange(g_data.tried, true)) return;
    const fs::path data = fs::path(root) / "data";
    std::error_code ec;
    if (!fs::exists(data / "nightwatch_ids.json", ec)) return;
    try {
        const json ids = ReadJson(data / "nightwatch_ids.json");
        std::map<std::string, int32_t> clips;
        for (const auto& [role, id] : ids.at("clips").items()) clips[role] = id.get<int32_t>();
        for (const auto& [key, w] : ids.at("weapons").items()) try {
            const fs::path file = data / "weapons" / (key + ".json");
            if (!fs::exists(file, ec)) { log::Info("gunner: {} has no data yet - off", key); continue; }
            GunDef d;
            d.weapon = w.at("weapon").get<int32_t>();
            d.trigger = w.value("trigger", 0);
            d.clips = clips;
            const json j = ReadJson(file);
            d.spec = ReadSpec(key, j);
            if (j.contains("native")) Take(j["native"], "dll_share", d.dllShare);
            if (d.spec.action == gr::Action::Rocket && j.contains("bullet") && j["bullet"].is_object()) {
                Take(j["bullet"], "blast", d.blastBullet);
                if (const auto more = j["bullet"].find("with"); more != j["bullet"].end() && more->is_array()) for (const auto& b : *more) if (b.is_number_integer()) d.blastWith.push_back(b.get<int32_t>());
            }
            if (j.contains("level_curve")) d.level = j["level_curve"].get<std::vector<float>>();
            if (j.contains("upgrade_factor")) d.upgrade = j["upgrade_factor"].get<std::vector<float>>();
            if (d.level.empty() || d.upgrade.empty()) throw std::runtime_error(key + ": empty damage curve");
            if (j.contains("clips") && j["clips"].is_object())  // this gun's own clip for a role: an id or another role's name
                for (const auto& [role, c] : j["clips"].items()) {
                    if (c.is_number_integer()) d.clips[role] = c.get<int32_t>();
                    else if (c.is_string()) if (const auto it = clips.find(c.get<std::string>()); it != clips.end()) d.clips[role] = it->second;
                }
            for (const auto& [role, id] : d.clips) g_data.ours.insert(id);
            g_data.guns.push_back(std::move(d));
        } catch (const std::exception& e) { log::Warn("gunner: {} has unusable data ({}) - only this gun is off", key, e.what()); }
        if (g_data.guns.empty()) return;
        if (ids.contains("effects") && ids["effects"].contains("gunner")) Take(ids["effects"]["gunner"], "safe", g_data.safeEffect);
        if (const json m = ReadJson(data / "nightwatch_movement.json"); m.is_object()) {  // optional tuning
            auto& s = g_data.move;
            Take(m, "run", s.run); Take(m, "sprint", s.sprint); Take(m, "aim_factor", s.aimFactor); Take(m, "roll_distance", s.rollDistance);
            Take(m, "dive_stamina", g_data.diveStamina);
        }
        json sw = ReadJson(data / "nightwatch_release.json");  // hand-back clips of a package without the hunter weapons
        if (!sw.is_object()) sw = ReadJson(data / "weapons/mhw_lbg.json");  // otherwise shared with them
        if (sw.contains("switch_away")) {
            for (const auto& [k, v] : sw["switch_away"].at("anims").items()) g_data.releaseClips[k] = v.at(0).get<int32_t>();
            for (const auto& [k, v] : sw["switch_away"].at("carry").items()) for (int cls : v) g_data.carry[cls] = k;
        }
        if (g_data.releaseClips.empty()) log::Warn("gunner: no hand-back clips - the player would stay in the guns' stance: off");
        if (g_data.releaseClips.empty()) { g_data.guns.clear(); return; }
        if (const json er = ReadJson(data / "weapons/er_weapons.json"); er.contains("weapons"))
            for (const auto& w : er["weapons"]) g_data.importedSource[w.value("id", 0)] = w.value("source", 0);
        // nightwatch_points.json: only looks, except for the tubes of the launchers. A gun without its points shoots from the chest
        if (const json points = ReadJson(data / "nightwatch_points.json"); points.is_object() && points.contains("guns") && points["guns"].is_object())
            for (auto& d : g_data.guns) try {
                    if (const auto own = points["guns"].find(d.spec.key); own != points["guns"].end())
                        for (int k = 0; k < 2; ++k)
                            for (const auto& p : own->value(k ? "prone" : "stand", json::array()))
                                d.mouth[k].push_back({std::clamp(p.at(0).get<float>(), -0.6f, 0.6f), std::clamp(p.at(1).get<float>(), 0.1f, 2.f), std::clamp(p.at(2).get<float>(), 0.2f, 1.8f)});
            } catch (const std::exception& e) { log::Warn("gunner: nightwatch_points.json: {} unusable ({})", d.spec.key, e.what()); d.mouth[0].clear(); d.mouth[1].clear(); }
        if (const json fx = ReadJson(data / "nightwatch_fx.json"); fx.is_object()) {
            const fs::path mod = fs::path(root) / "mod";
            if (fx.contains("sounds")) for (const auto& [n, f] : fx["sounds"].items()) if (f.is_string()) g_data.sounds[n] = {(mod / f.get<std::string>()).wstring()};
            if (fx.contains("variants"))
                for (const auto& [n, list] : fx["variants"].items()) { auto& to = g_data.sounds[n]; to.clear(); for (const auto& f : list) to.push_back((mod / f.get<std::string>()).wstring()); }
            if (fx.contains("reload_steps")) for (const auto& [n, l] : fx["reload_steps"].items()) g_data.reloadSteps[n] = l.get<std::vector<std::string>>();
        }
        log::Info("gunner: {} guns, {} clips, {} sounds, safe effect {}", g_data.guns.size(), g_data.ours.size(), g_data.sounds.size(), g_data.safeEffect);
    } catch (const std::exception& e) {
        log::Warn("gunner: data unreadable ({}) - Nightwatch guns off", e.what());
        g_data.guns.clear();
    }
}

gr::Random g_random;
int Sound(const std::string& name, float volume = 0.8f) {
    const auto it = g_data.sounds.find(name);
    if (it == g_data.sounds.end() || it->second.empty()) return 0;
    return audio::PlayVoice(it->second[size_t(g_random.Next() * float(it->second.size())) % it->second.size()], volume, 0.97f + 0.06f * g_random.Next(), false);
}

// ---- input --------------------------------------------------------------------------------------------------------------------
struct Input { bool fire = false, aim = false, reload = false, dodge = false, jump = false, sprint = false, item = false, interact = false, map = false, menu = false, close = false, flask = false; float fwd = 0, side = 0; };
struct Injected { std::string what; float left = 0, delay = 0; };
std::vector<Injected> g_injected;
std::atomic<int> g_switches{0};

bool Focused() { DWORD pid = 0; GetWindowThreadProcessId(GetForegroundWindow(), &pid); return pid == GetCurrentProcessId(); }

// The game does not switch weapons from inside an Event state (mhw_weapon.cpp), so this controller does; the wheel only reaches us here.
std::atomic<bool> g_countWheel{false};
LRESULT CALLBACK Wheel(int code, WPARAM wp, LPARAM lp) {
    if (code == HC_ACTION && wp == WM_MOUSEWHEEL && g_countWheel && short(HIWORD(reinterpret_cast<const MSLLHOOKSTRUCT*>(lp)->mouseData)) > 0 &&
        !(GetAsyncKeyState(VK_CONTROL) & 0x8000) && Focused()) ++g_switches;  // Ctrl + wheel is the two-hand grip
    return CallNextHookEx(nullptr, code, wp, lp);
}
void StartWheel() {
    static bool started = false;
    if (std::exchange(started, true)) return;
    std::thread([] {
        if (!SetWindowsHookExW(WH_MOUSE_LL, Wheel, GetModuleHandleW(nullptr), 0)) { log::Warn("gunner: wheel hook failed ({})", GetLastError()); return; }
        MSG msg;
        while (GetMessageW(&msg, nullptr, 0, 0) > 0) {}
    }).detach();
}

bool g_syncRight = false;                   // just equipped: a D-pad press still held chose this gun, it is not the next one

Input Read(bool menuOpen, float dt) {
    static float s_y = 0;                   // Y held for this long
    static bool s_right = false, s_run = false, s_stick = false;
    static float s_b = 0, s_shift = 0;      // B / Shift held for this long: a dash, as in the game
    Input in;
    if (menuOpen) { s_y = 0; s_right = s_run = false; return in; }
    arena2d::Pad p;
    bool right = false;
    if (arena2d::ReadPad(p)) {
        in.fire = p.rightTrigger > 100;
        in.aim = p.leftTrigger > 100;
        in.dodge = p.buttons & 0x2000;
        in.jump = p.buttons & 0x1000;
        in.item = p.buttons & 0x0001;       // D-pad up; the flask has its own button
        in.flask = p.buttons & 0x4000;
        in.map = p.buttons & 0x0020;
        in.menu = p.buttons & 0x0010;
        right = p.buttons & 0x0008;
        const bool y = p.buttons & 0x8000;  // let go early = reload, held = the game's interact
        in.reload = !y && s_y > 0 && s_y < 0.35f;
        s_y = y ? s_y + dt : 0;
        in.interact = s_y >= 0.35f;
        const float x = float(p.lx) / 32767.f, z = float(p.ly) / 32767.f, n = std::hypot(x, z);
        if (n > 0.24f) { in.side = x; in.fwd = z; }
        const bool stick = p.buttons & 0x0040;
        if (stick && !s_stick) s_run = !s_run;
        s_stick = stick;
        if (n < 0.5f) s_run = false;        // L3 starts a sprint that lasts until the stick is let go
        s_b = in.dodge ? s_b + dt : 0;
        in.sprint = s_run || s_b > 0.4f;
    } else { s_y = 0; s_run = s_stick = false; }
    if (std::exchange(g_syncRight, false)) s_right = right;
    if (right && !s_right) ++g_switches;
    s_right = right;
    if (Focused()) {
        auto down = [](int vk) { return (GetAsyncKeyState(vk) & 0x8000) != 0; };
        in.fire |= down(VK_LBUTTON); in.aim |= down(VK_RBUTTON); in.reload |= down('R'); in.jump |= down(VK_SPACE);
        const bool shift = down(VK_SHIFT);  // the game's own keys: a tap dodges, held or Alt = sprint
        in.dodge |= !shift && s_shift > 0 && s_shift < 0.25f;
        s_shift = shift ? s_shift + dt : 0;
        in.sprint |= s_shift >= 0.25f || down(VK_MENU); in.item |= down('G') || down('H'); in.flask |= down('1'); in.interact |= down('F'); in.map |= down('M'); in.close |= down('Q'); in.menu |= down(VK_ESCAPE);
        const float f = float(int(down('W')) - int(down('S'))), s = float(int(down('D')) - int(down('A')));
        if (f != 0 || s != 0) { in.fwd = f; in.side = s; }
    }
    for (const auto& i : g_injected) {
        if (i.delay > 0) continue;
        const std::pair<const char*, bool*> names[] = {{"fire", &in.fire}, {"aim", &in.aim}, {"reload", &in.reload}, {"dodge", &in.dodge}, {"jump", &in.jump},
                                                       {"sprint", &in.sprint}, {"item", &in.item}, {"flask", &in.flask}, {"interact", &in.interact}, {"map", &in.map}, {"menu", &in.menu}};
        for (const auto& [n, b] : names) if (i.what == n) *b = true;
        if (i.what == "w") in.fwd = 1; else if (i.what == "s") in.fwd = -1; else if (i.what == "a") in.side = -1; else if (i.what == "d") in.side = 1;
    }
    return in;
}

// ---- state --------------------------------------------------------------------------------------------------------------------
struct Shot { gr::V3 at, vel; float left = 0, travelled = 0, damage = 0, floor = 0; int hits = 1; size_t gun = 0; std::set<uintptr_t> done; uintptr_t target = 0; float smoked = 0; gr::V3 mouth{}; };
struct Ring { gr::V3 at; float age = 0, radius = 3; uint32_t seed = 0; };
struct Spark { gr::V3 at, out; float age = 0; uint32_t seed = 0; bool dust = false; };
constexpr float kDust = 0.6f, kTrail = 0.07f, kSmoke = 1.1f;
struct Trail { gr::V3 a, b; float age = 0; };                                  // the way a bullet has just flown: it hits before one could see it
struct Smoke { gr::V3 at; float age = 0, size = 0.3f; uint32_t seed = 0; };     // behind rockets and launchers
struct Muzzle { gr::V3 at, dir; float age = 0, size = 1; };
struct Arc { gr::V3 at; float yaw = 0, age = 0; };                              // a sweep of a Minecraft sword; at = the swinger's chest
constexpr float kArc = 0.22f;
struct Tracer { gr::V3 at, back; bool lob = false, rocket = false; };
struct State {
    int gun = -1;                       // index into g_data.guns, -1: none in the hand
    uintptr_t player = 0;
    uintptr_t lock = 0;                 // the enemy the game is locked on to, and the point to hit
    gr::V3 lockAt;
    float walkYaw = 0;                  // the camera heading the stick counts from
    bool walked = false;
    bool driving = false;               // our clips play on the player and our velocity moves it
    std::string role;
    int32_t clip = -1;
    float t = 0, length = 0;            // of the playing clip
    bool seen = false;                  // the engine started it
    float deathT = 0, nextRelease = 0, idleT = 0;
    bool died = false;                  // until the character stands again after a death
    int misses = 0;                     // clips in a row the engine never started
    bool broken = false; float brokenT = 0; int32_t brokenOn = -1;   // hands off, since when, and what the game played then
    int tries = 0;                      // presses repeated for an item so far
    Input prev;
    float hip = 0, push = 0, shotClip = 0, hurt = 0;
    std::string again; float againIn = 0;                     // a kick waiting to be played once more
    float rate = 1;                     // playback rate we set
    bool magShown = false, full = false;
    int chargeVoice = 0;
    int hp = 0;
    bool safe = false, safeFlag = false, safeEffect = false;
    int safeHp = 0;
    gr::NativeWait wait;
    // handing the player to the game for a use item / map / menu / interact press
    uint16_t button = 0;
    float yield = 0, yieldAge = 0;
    bool menuClick = false;  // the click that closed a menu is still held: it is no shot
    bool menuSeen = false;  // a menu of the game was open during this yield
    bool sent = false, used = false;
    int32_t idleClip = -1;
    float held = 0;                     // until both hands are put on the gun
    int heldTries = 0;
} g;
bool g_noRepeat = false;   // lab: does the game take the first press by itself?
int g_letGo = 0; float g_letGoIn = 0;
bool g_both = false;                    // we put both hands on it: taken back with another weapon
std::vector<gr::Gunner> g_guns;         // rounds stay with each gun
std::vector<Shot> g_shots;
std::vector<Ring> g_rings;
std::vector<Spark> g_sparks;             // where shots met a body or a wall
std::vector<Muzzle> g_muzzles;
std::vector<Arc> g_arcs;
std::vector<Trail> g_trails;
std::vector<Smoke> g_smoke;
float g_zoom = 1;                       // the lens now, on its way to what the gun asks for
bool (*g_spawn)(int32_t, const game::Vec3&, const game::Vec3&) = +[](int32_t bullet, const game::Vec3& at, const game::Vec3& way) { return callins::native::Spawn(bullet, at, way); };
uint32_t g_seed = 0;
float g_hit = 0;
gr::V3 g_shoulder{};                    // camera shift now: right, up, forward (metres)
float g_free = 1;                       // share of it that no wall takes away
bool g_walls = false;                   // the game's ray cast works here
float g_wallsIn = 0;                    // until the next try to start it
int g_casts = 0;                        // ray casts left in this frame
std::map<uintptr_t, float> g_dying;                   // ordinary enemies left at 1 HP for the native bullet: time until we finish them
std::atomic<bool> g_active{false};
struct Carried { game::Vec3 at{}; bool known = false, on = false; float flat = 0, up = 0, fast = 0, still = 0; bool jumped = false; } g_carried;

struct Hud { bool on = false, aim = false, reloading = false, wide = false, rocket = false; int loaded = 0, clip = 0; float spread = 1, climb = 0, drift = 0, zoom = 1, charge = -1, hit = 0, fov = 0.8f; std::string name;
             std::vector<Tracer> tracers; std::vector<Ring> rings; std::vector<Spark> sparks; std::vector<Muzzle> muzzles; std::vector<Arc> arcs; std::vector<Trail> trails; std::vector<Smoke> smoke; std::optional<game::Camera> cam; } g_hud;
std::mutex g_hudMutex;
std::atomic<float> g_w{1920}, g_h{1080};

gr::V3 To(const game::Vec3& v) { return {v.x, v.y, v.z}; }
game::Vec3 From(const gr::V3& v) { return {v.x, v.y, v.z}; }
bool Loops(const std::string& r) { return r == "idle" || r == "aim" || r.starts_with("walk_") || r == "charge_loop" || r == "prone_idle" || r == "prone_crawl" ||
                                            r == "fire_auto" || r == "prone_fire" || r == "reload_shell_one"; }

bool Motor() {                          // the proxy's velocity queue: native collision, our speed
    static int state = 0;
    if (!state) {
        std::string why;
        state = arena2d::InstallHooks(why) ? 1 : -1;
        if (state < 0) log::Warn("gunner: no movement hook ({}) - the clips' own root motion moves the player", why);
    }
    return state > 0;
}

// The role this gun really has a clip for.
std::string Have(const GunDef& d, std::string role) {
    while (!d.clips.contains(role)) { const char* other = gr::Fallback(role); if (!*other) break; role = other; }
    return role;
}
constexpr float kKickAgain = 0.05f;                          // s in the aim pose before the same kick starts again
void Play(const std::string& role) {
    const auto& clips = g_data.guns[size_t(g.gun)].clips;
    const auto it = clips.find(role);
    if (it == clips.end()) {
        static std::set<std::string> told;
        if (told.insert(role).second) log::Warn("gunner: no clip for {}", role);
        g.role = role;
        return;
    }
    if (g.clip >= 0 && !g.seen && g.t > 0.5f && ++g.misses >= 5) {
        log::Warn("gunner: the engine does not start our clips (last {}) - trying again soon", g.clip);
        const auto now = game::CurrentAnimation(g.player);
        g.broken = true; g.brokenT = 0; g.brokenOn = now ? now->id : -1;
        return;
    }
    const bool ok = game::RequestAnimation(g.player, it->second);
    g.role = role; g.clip = it->second; g.t = g.length = 0; g.seen = false;
    log::Info("gunner: {} ({}){}", role, it->second, ok ? "" : " REFUSED");
}

// Invulnerable for a moment: an effect row when the data has one, the debug flag when its offset is proven, and in any case health lost
// meanwhile is given back (never to a dead player).
void Safe(bool on) {
    if (on != g.safe) {
        g.safe = on;
        const auto& l = game::L();
        if (on) {
            const auto hp = game::Hp(g.player);
            g.safeHp = hp ? (*hp)[0] : 0;
            if (g_data.safeEffect) g.safeEffect = game::ApplySpEffect(g.player, g_data.safeEffect);
            else if (const auto f = game::DebugFlags(g.player); l.chrDebugFlagsVerified && f && !(*f & l.flagNoHit)) g.safeFlag = game::SetDebugFlags(g.player, l.flagNoHit, 0);
        } else {
            if (std::exchange(g.safeEffect, false)) game::RemoveSpEffect(g.player, g_data.safeEffect);
            if (std::exchange(g.safeFlag, false)) game::SetDebugFlags(g.player, 0, l.flagNoHit);
        }
    }
    if (!on || g.safeHp <= 0) return;
    if (const auto hp = game::Hp(g.player); hp && (*hp)[0] > 0 && (*hp)[0] < g.safeHp) {
        log::Info("gunner: {} damage taken back while invulnerable", g.safeHp - (*hp)[0]);
        game::SetHp(g.player, g.safeHp);
    }
}

// The walk clips are made for 3 m/s (aiming); a run plays them faster. A refusal means another owner or a wrong offset: left alone.
constexpr float kWalkClip = 3;
void Rate(float want) {
    static bool usable = true;
    if (!usable || std::abs(want - g.rate) < 0.02f) return;
    if (game::SetAnimationSpeed(g.player, want, g.rate)) g.rate = want;
    else { usable = false; g.rate = 1; log::Warn("gunner: playback rate not available - running feet will slide"); }
}
void Quiet() { if (g.chargeVoice) audio::StopVoice(std::exchange(g.chargeVoice, 0)); g.full = false; }

std::vector<std::pair<int32_t, float>> g_quick;                      // crossbows that load faster: weapon id, speed
void LoadQuick(const std::filesystem::path& root) {
    std::error_code ec;
    for (const auto& f : std::filesystem::directory_iterator(root / "data/weapons", ec)) {
        if (!f.path().filename().string().starts_with("mc_crossbow")) continue;
        std::ifstream in(f.path());
        const auto j = nlohmann::json::parse(in, nullptr, false);
        if (j.is_discarded() || !j.contains("weapon")) continue;
        if (const float s = j["weapon"].value("reload_speed", 1.f); s != 1) g_quick.emplace_back(j["weapon"].value("id", 0), s);
    }
    if (!g_quick.empty()) log::Info("quick charge: {} crossbows", g_quick.size());
}
void QuickTick(uintptr_t player, int32_t inHand, bool gun) {
    static uintptr_t body = 0;
    static float rate = 1;
    if (player != body) { body = player; rate = 1; }
    float want = 1;
    if (!gun) for (const auto& [id, speed] : g_quick)
        if (inHand >= id && inHand < id + 16) if (const auto a = game::CurrentAnimation(player)) want = quick_charge::Rate(a->id, speed);
    if (want == rate) return;
    if (!game::SetAnimationSpeed(player, want, rate)) return;
    log::Info("quick charge: loading speed {:.2f}", want);
    rate = want;
}

// Nothing of ours may stay on the player: movement, invulnerability, reload, charge, stance.
void LetGo(const char* why) {
    Safe(false);
    Rate(1);
    Quiet();
    arena2d::SetNpcVelocity(g.player, std::nullopt);
    if (g.gun >= 0) g_guns[size_t(g.gun)].Release();
    if (g.driving) log::Info("gunner: released ({})", why);
    g.driving = false;
    g.role.clear();
    g.clip = -1;
    g.push = g.hip = g.shotClip = 0; g.again.clear();
}
// Our looping stance never hands back to the game by itself: Nightreign's own equip clip of the weapon now in `slot` ends in native idle.
void HandBack(uintptr_t gd, int slot, const char* why) {
    const auto now = game::CurrentAnimation(g.player);
    const bool ours = g.driving || (now && g_data.ours.contains(now->id));
    LetGo(why);
    if (!ours) return;
    int32_t id = game::Read<int32_t>(gd + kRightWeapon0 + size_t(slot) * 8).value_or(0);
    if (const auto s = g_data.importedSource.find(id); s != g_data.importedSource.end()) id = s->second;
    const auto c = g_data.carry.find(id / 1000000);
    auto clip = g_data.releaseClips.find(c != g_data.carry.end() ? c->second : "waist");
    if (clip == g_data.releaseClips.end()) clip = g_data.releaseClips.begin();
    game::RequestAnimation(g.player, clip->second);
}

// Something else moves the player (the arrival's hawk, a spirit tree, a spring, a long fall): known by its speed, as in mhw_weapon.cpp.
bool CarriedTick(float dt) {
    auto& s = g_carried;
    const auto p = game::Position(g.player);
    if (!p || dt <= 0) return s.on;
    const float dx = p->x - s.at.x, dy = p->y - s.at.y, dz = p->z - s.at.z;
    const bool jump = !s.known || std::hypot(dx, dz) > 20 || std::abs(dy) > 20;
    s.at = *p;
    s.known = true;
    s.jumped = jump;
    if (jump) { g_shots.clear(); g_rings.clear(); g_sparks.clear(); g_muzzles.clear(); return s.on; }  // the world was re-centred: their places are stale
    const float k = std::min(1.f, dt / 0.1f);
    s.flat += (std::hypot(dx, dz) / dt - s.flat) * k;
    s.up += (dy / dt - s.up) * k;
    const bool diving = g.driving && g.gun >= 0 && !g_guns[size_t(g.gun)].body.canShoot();
    const float limit = std::max(9.f, g_data.move.sprint * 1.3f);
    s.fast = !diving && (s.flat > limit || std::abs(s.up) > 6) ? s.fast + dt : 0;
    s.still = s.flat < 8.5f && std::abs(s.up) < 1.5f ? s.still + dt : 0;
    if (!s.on && s.fast > 0.15f) { s.on = true; log::Info("gunner: carried ({:.0f} m/s, {:.0f} up)", s.flat, s.up); }
    else if (s.on && s.still > 0.6f) s.on = false;
    return s.on;
}

void Turn(float target, float rate, float dt) {
    if (const auto yaw = game::Yaw(g.player)) { const float d = gr::Wrap(target - *yaw); game::SetYaw(g.player, *yaw + std::clamp(d, -rate * dt, rate * dt)); }
}

// ---- shots --------------------------------------------------------------------------------------------------------------------
float LevelFactor(const GunDef& d, int32_t inHand) {
    const auto data = leveling::PlayerGameData();
    const int level = data ? game::Read<int32_t>(data + 0x68).value_or(1) : 1;
    return d.level[size_t(std::clamp(level, 1, int(d.level.size())) - 1)] * d.upgrade[size_t(std::clamp(inHand - d.weapon, 0, int(d.upgrade.size()) - 1))];
}
bool (*g_foe)(const game::chars::Info&) = nullptr;
// A body the line starts in only counts when its middle lies within 45 degrees of the front.
bool Ahead(const game::chars::Info& e, const gr::V3& me, const gr::V3& look, float k) {
    const float x = e.pos.x - me.x, z = e.pos.z - me.z, d = std::hypot(x, z), l = std::hypot(look.x, look.z);
    return k > 0 || d < 0.3f || x * look.x + z * look.z > 0.7f * d * l;
}
float Tall(const game::chars::Info& e) { return nw_bodies::Of(e.npcParam).height; }
float Wide(const game::chars::Info& e) { return nw_bodies::Of(e.npcParam).radius; }
// The game's own lock-on (R3 / middle mouse): like a bow, the gun then faces and hits that enemy wherever the camera points.
void LockTick(const std::vector<game::chars::Info>& all) {
    const uint64_t handle = game::LockedOn(g.player);
    const auto before = std::exchange(g.lock, 0);
    if (handle) for (const auto& e : all) {
        if (e.player || e.chr == g.player || e.hp <= 0 || game::Handle(e.chr) != handle) continue;
        const float tall = Tall(e), wide = Wide(e) * 0.7f;
        g.lock = e.chr;
        g.lockAt = To(e.pos) + gr::V3{0, tall * 0.6f, 0};
        if (const auto p = game::LockPoint(e.chr)) {          // the white dot, kept inside the body the rounds are tested against
            const float dx = p->x - e.pos.x, dz = p->z - e.pos.z, off = std::hypot(dx, dz), k = off > wide ? wide / off : 1.f;
            if (off < wide + 8 && p->y > e.pos.y - 2 && p->y < e.pos.y + tall + 6)
                g.lockAt = {e.pos.x + dx * k, std::clamp(p->y, e.pos.y + 0.3f, e.pos.y + std::max(0.5f, tall - 0.2f)), e.pos.z + dz * k};
        }
        break;
    }
    if (before != g.lock) log::Info("gunner: {}", g.lock ? std::format("locked on to {:X}", g.lock) : "lock-on off");
}
bool Enemy(const game::chars::Info& e) { return !e.player && e.chr != g.player && e.hp > 0 && g_foe && g_foe(e); }

// The first wall between two points as a share of the way, > 1: none (or the ray cast is not available here: shots then pass walls).
float Wall(const gr::V3& from, const gr::V3& to) {
    const float way = gr::Length(to - from);
    if (!g_walls || g_casts <= 0 || way < 0.01f) return 2;
    --g_casts;
    const auto h = game::ray::Cast(From(from), From(to));
    return h ? h->distance / way : 2;
}
void WallsTick(float dt, const std::optional<game::Vec3>& feet, bool standing) {
    g_casts = 60;
    if (g_walls || !feet || !standing || (g_wallsIn -= dt) > 0) return;
    g_wallsIn = 2;
    g_walls = game::ray::Calibrate(*feet);
}
// Over the right shoulder: the character must not stand on the crosshair. Closer while aiming; stops short of walls.
void Shoulder(bool on, bool aim, float dt, const std::optional<game::Camera>& cam, const std::optional<game::Vec3>& me = {}, bool scope = false) {
    const gr::V3 want = !on ? gr::V3{} : scope ? gr::V3{0.5f, 0.12f, 2.1f} : aim ? gr::V3{0.85f, 0.05f, 1.1f} : gr::V3{0.6f, 0.05f, 0};
    if (!on && gr::Length(g_shoulder) < 0.01f) { g_shoulder = {}; return; }
    const float k = 1 - std::exp(-11 * dt);
    g_shoulder = g_shoulder + (want - g_shoulder) * k;
    gr::V3 use = g_shoulder;
    if (cam) {
        const gr::V3 r = To(cam->right), u = To(cam->up), f = To(cam->forward);
        static gr::V3 last{};                                             // what the camera we see was moved by
        const gr::V3 base = To(cam->position) - r * last.x - u * last.y - f * last.z;
        static float lag = 0;                                             // the game's camera trails a strafing player sideways: undone while aiming
        const gr::V3 off = me ? To(*me) - base : gr::V3{};
        lag += ((on && aim && me && gr::Length(off) < 15 ? std::clamp(off.x * r.x + off.y * r.y + off.z * r.z, -1.5f, 1.5f) : 0.f) - lag) * std::min(1.f, 2 * k);
        use.x += lag;
        const gr::V3 move = r * use.x + u * use.y + f * use.z;
        const float way = gr::Length(move);
        float open = 1;
        if (way > 0.01f)
            if (const float w = Wall(base, base + move * ((way + 0.3f) / way)); w <= 1) open = std::clamp((w * (way + 0.3f) - 0.3f) / way, 0.f, 1.f);
        g_free = std::min(open, g_free + 4 * dt);                         // in at once, out slowly: no jerks past a tree
        use = use * g_free;
        last = use;
    }
    arena2d::SetCameraShift(use.x, use.y, use.z);
}

void Fire(const GunDef& d, const gr::Gunner& gun, int32_t inHand, bool aim, const std::optional<game::Camera>& cam, const std::vector<game::chars::Info>& all) {
    const auto pos = game::Position(g.player);
    const auto yaw = game::Yaw(g.player);
    if (!pos || !yaw) return;
    const auto& s = d.spec;
    const bool prone = gun.body.stance() == gr::Stance::Prone;
    const gr::V3 look = g.lock ? gr::Unit(g.lockAt - To(*pos) - gr::V3{0, prone ? 0.35f : 1.35f, 0}) : cam ? gr::Unit(To(cam->forward)) : gr::V3{-std::sin(*yaw), 0, -std::cos(*yaw)};
    const float flat = std::max(0.05f, std::hypot(look.x, look.z));
    gr::V3 muzzle = To(*pos) + gr::V3{look.x / flat * 0.6f, prone ? 0.35f : s.action == gr::Action::Rocket ? 1.55f : 1.35f, look.z / flat * 0.6f};
    const auto& mouths = d.mouth[prone];
    const gr::V3 out = mouths.empty() ? gr::V3{} : mouths[size_t(std::max(0, s.clip - 1 - gun.gun.loaded())) % mouths.size()];
    const auto placed = [&](float forward) { return To(*pos) + gr::V3{(look.x * forward - look.z * out.x) / flat, out.y, (look.z * forward + look.x * out.x) / flat}; };
    if (s.action == gr::Action::Rocket && !mouths.empty()) muzzle = placed(0.6f);   // every tube its own rocket
    const gr::V3 body{pos->x, muzzle.y, pos->z};
    if (const float w = Wall(body, body + (muzzle - body) * 1.2f); w <= 1) muzzle = body + (muzzle - body) * std::max(0.f, w * 1.2f - 0.2f);  // pressed against a wall
    // the aim point: the first body on the camera's line, which starts level with the gunner (nothing behind it counts)
    const gr::V3 dir = gr::Aside(gr::Raise(look, gun.shotFrom().first), gun.shotFrom().second);
    const gr::V3 back = cam ? muzzle - To(cam->position) : gr::V3{};
    const float level = s.zoom > 1 ? std::max(0.f, back.x * dir.x + back.y * dir.y + back.z * dir.z) : gr::Length(back);  // a scope's camera may be ahead of the gun
    const gr::V3 eye = cam ? To(cam->position) + dir * level : muzzle;
    gr::V3 to = eye + dir * s.range;
    float best = 1, floor = pos->y;
    const game::chars::Info* touching = nullptr;
    for (const auto& e : all)
        if (Enemy(e)) if (const float k = gr::HitBody(eye, eye + dir * s.range, To(e.pos), Tall(e), Wide(e)); k >= 0 && k < best && Ahead(e, To(*pos), look, k)) { best = k; floor = e.pos.y; touching = &e; }
    const float wall = Wall(eye, eye + dir * s.range);
    std::optional<gr::V3> beside;   // aim assist: a body just beside the line. Lock-on turns the game's camera to the target, ours stands a shoulder to its right
    if (best >= 1) {
        float closest = std::min(1.f, wall);
        for (const auto& e : all)
            if (Enemy(e)) if (const float k = gr::HitBody(eye, eye + dir * s.range, To(e.pos), Tall(e), Wide(e) + kAssist); k >= 0 && k < closest && k * s.range > 1.5f) {
                closest = k;
                floor = e.pos.y;
                beside = gr::V3{e.pos.x, std::clamp((eye + dir * (s.range * k)).y, e.pos.y + 0.5f, e.pos.y + Tall(e) - 0.3f), e.pos.z};
            }
    }
    if (best < 1 && best * s.range < 3 && touching && Wide(*touching) < 2) to = {touching->pos.x, std::clamp(muzzle.y, touching->pos.y + 0.4f, touching->pos.y + Tall(*touching)), touching->pos.z};  // face to face: at its middle
    else if (beside) to = *beside;
    else if (wall < best) to = eye + dir * (s.range * wall);
    else if (best < 1) to = eye + dir * std::max(3.f, s.range * best);  // inside a huge body: straight ahead
    else if (s.gravity > 0 && dir.y < -0.01f && (eye.y - pos->y) / -dir.y < s.range) to = eye + dir * ((eye.y - pos->y) / -dir.y);  // lobbed at the ground
    if (g.lock) to = g.lockAt;
    gr::V3 line = s.gravity > 0 ? gr::Lob(muzzle, to, s.speed, s.gravity) : gr::Unit(to - muzzle);
    if (!prone && gr::Length(to - body) > 3 && Wall(body, muzzle + line * 1.8f) <= 1) {  // a chest-high ledge the gunner looks over: from head height
        const gr::V3 high = To(*pos) + gr::V3{look.x / flat * 0.25f, 1.85f, look.z / flat * 0.25f};
        const gr::V3 over = s.gravity > 0 ? gr::Lob(high, to, s.speed, s.gravity) : gr::Unit(to - high);
        if (Wall(body, high) > 1 && Wall(high, high + over * 2.4f) > 1) { muzzle = high; line = over; log::Info("gunner: over the ledge"); }
    }
    const float damage = gun.gun.ShotDamage() * LevelFactor(d, inHand) * d.dllShare;
    uintptr_t target = 0;                                     // homing: whom the middle of the view shows (lock-on turns the camera to its target)
    if (s.homing > 0 && g.lock) target = g.lock;
    else if (s.homing > 0) {
        float middle = 0.978f;                                  // within 12 degrees
        for (const auto& e : all) {
            if (!Enemy(e)) continue;
            const gr::V3 mid = To(e.pos) + gr::V3{0, Tall(e) * 0.5f, 0}, way = mid - eye;
            const float apart = gr::Length(way), along = (way.x * dir.x + way.y * dir.y + way.z * dir.z) / std::max(0.1f, apart) + std::clamp(Wide(e) / std::max(1.f, apart), 0.f, 0.2f);
            if (apart > s.range || along <= middle || Wall(eye, eye + way * std::max(0.f, 1 - (Wide(e) + 0.5f) / std::max(1.f, apart))) <= 1) continue;
            middle = along;
            target = e.chr;
        }
    }
    gr::V3 seen = muzzle;                                     // the barrel's real end: flash and tracer start there, the shot itself at the chest, or it would pass whoever stands closer
    if (!mouths.empty() && Wall(body, placed(out.z)) > 1) { seen = placed(out.z); seen.y += line.y * (out.z - 0.2f); }
    for (int i = 0; i < s.pellets && g_shots.size() < 400; ++i)
        g_shots.push_back({muzzle, gr::InCone(line, gun.spread(aim), g_random) * s.speed, s.gravity > 0 ? 6.f : s.range / s.speed, 0, damage, floor, s.pierce, size_t(g.gun), {}, target, 0, seen});
    g_muzzles.push_back({mouths.empty() ? muzzle + line * 0.35f : seen + line * 0.06f, line, 0, s.pellets > 1 || s.blast > 0 ? 1.6f : s.charge > 0 || s.damage > 300 ? 1.4f : s.oneHanded ? 0.65f : 0.8f});
    if (s.action == gr::Action::Rocket)                       // the launcher blows out behind the shoulder as well
        for (int i = 0; i < 5; ++i) g_smoke.push_back({muzzle - line * (1.f + 0.45f * float(i)), 0, 0.3f + 0.09f * float(i), ++g_seed});
    else if (s.action != gr::Action::None && s.interval > 0.12f) g_smoke.push_back({mouths.empty() ? muzzle + line * 0.5f : seen + line * 0.15f, 0.35f, s.pellets > 1 || s.damage > 300 ? 0.28f : 0.14f, ++g_seed});
    g.push = s.pushBack > 0 && !prone ? 0.25f : 0;
    log::Info("gunner: {} shot, {}/{} left, charge {:.2f}, {:.0f} per pellet, from {:.2f} right {:.2f} up", s.key, gun.gun.loaded(), s.clip, gun.gun.lastCharge(), damage, -out.x, seen.y - pos->y);
}

void Deal(const std::map<uintptr_t, float>& damage, const std::vector<game::chars::Info>& all) {
    for (const auto& [chr, amount] : damage) {
        const auto e = std::find_if(all.begin(), all.end(), [chr = chr](const auto& i) { return i.chr == chr; });
        const auto hp = game::Hp(chr);
        if (e == all.end() || !hp || (*hp)[0] <= 0) continue;
        // as poopreign/items.cpp: health written to 0 from outside skips what bosses do between their phases
        const int floor = 1, now = (*hp)[0];
        const int left = std::max(std::min(floor, now), now - std::max(1, int(std::lround(amount))));
        if (left < now && game::SetHp(chr, left)) game::DirectHit(chr, now - left);
        if (left == 1 && e->maxHp < kLastHitHp) g_dying.try_emplace(chr, 0.3f);
        g_hit = 0.15f;
        log::Info("gunner: hit {:X}: {:.0f}, hp {} -> {}", chr, amount, now, left);
    }
}

// ---- Minecraft's trident (trident.hpp): a heavy attack of its class throws it, Loyalty brings it back ----------------------------------
struct TridentDef { int32_t weapon = 0; int loyalty = 3; float attack = 0; std::map<int32_t, float> release; int32_t awayEffect = 0; std::array<int32_t, 2> events{}; std::vector<float> upgrade{1}; };
std::vector<TridentDef> g_tridents;
struct { std::optional<trident::Thrown> flying; float damage = 0, lastTime = -1; int32_t lastAnim = -1; uintptr_t body = 0; std::set<uintptr_t> done;
         trident::Ask ask; bool strong = true, skill = true, mouse = true, hidden = false; int32_t casting = -1; float since = 100; } g_tri;     // buttons held when it is drawn are no press
void LoadTridents(const fs::path& root) {
    std::error_code ec;
    for (const auto& f : fs::directory_iterator(root / "data/weapons", ec)) {
        if (!f.path().filename().string().starts_with("mc_trident")) continue;
        std::ifstream in(f.path());
        const auto j = json::parse(in, nullptr, false);
        if (j.is_discarded() || !j.contains("weapon") || !j["weapon"].contains("throw")) continue;
        const auto& t = j["weapon"]["throw"];
        TridentDef d{j["weapon"].value("id", 0), t.value("loyalty", 3), t.value("attack", 0.f), {}, 0, {}, {1}};
        if (t.contains("upgrade")) if (auto u = t["upgrade"].get<std::vector<float>>(); !u.empty()) d.upgrade = std::move(u);
        d.awayEffect = t.value("away_effect", 0);
        if (const auto e = t.value("events", std::vector<int32_t>{}); e.size() == 2) d.events = {e[0], e[1]};
        for (const auto& [anim, at] : t.at("release").items()) d.release[std::stoi(anim)] = at.get<float>();
        g_tridents.push_back(std::move(d));
    }
    if (!g_tridents.empty()) log::Info("trident: {} versions", g_tridents.size());
}
gr::V3 V(const trident::V& v) { return {v.x, v.y, v.z}; }
trident::V V(const gr::V3& v) { return {v.x, v.y, v.z}; }
// the hand is empty while it is away: the weapon is not drawn and a jab with nothing hardly hurts (rows of tools/weapons/block/stage.py)
void TridentHidden(uintptr_t player, int32_t effect, bool on) {
    static int32_t s_effect = 0;
    if (on == g_tri.hidden) return;
    g_tri.hidden = on;
    if (on) { s_effect = effect; if (effect && !game::ApplySpEffect(player, effect)) log::Warn("trident: the empty hand's effect was refused"); }
    else if (s_effect) game::RemoveSpEffect(player, s_effect);
}
// a new press of a button that throws, or None
trident::Button ThrowPressed() {
    bool strong = false, skill = false, mouse = false, lab = false;
    arena2d::Pad p;
    if (arena2d::ReadPad(p)) { strong = p.rightTrigger > 100; skill = p.leftTrigger > 100; }
    if (Focused()) mouse = (GetAsyncKeyState(VK_RBUTTON) & 0x8000) != 0;
    for (auto& i : g_injected) if (i.what == "throw" && i.delay <= 0) { lab = true; i.left = 0; }      // lab: "gunner throw" is one press
    const bool a = strong && !std::exchange(g_tri.strong, strong), b = skill && !std::exchange(g_tri.skill, skill), c = mouse && !std::exchange(g_tri.mouse, mouse);
    if (!strong) g_tri.strong = false;
    if (!skill) g_tri.skill = false;
    if (!mouse) g_tri.mouse = false;
    return lab ? trident::Button::Lab : a ? trident::Button::Strong : b ? trident::Button::Skill : c ? trident::Button::Mouse : trident::Button::None;
}
void TridentTick(uintptr_t player, int32_t inHand, float dt, bool menuOpen, bool both) {
    if (player != g_tri.body) { g_tri = {}; g_tri.body = player; }
    g_tri.since += dt;
    const TridentDef* def = nullptr;
    for (const auto& d : g_tridents) if (inHand >= d.weapon && inHand < d.weapon + 16) def = &d;
    if (!def) { g_tri.ask = {}; g_tri.strong = g_tri.skill = g_tri.mouse = true; g_tri.casting = -1; }
    if (!def && !g_tri.flying) return;
    const auto pos = game::Position(player);
    const auto yaw = game::Yaw(player);
    if (!pos || !yaw) return;
    if (game::chars::All().empty()) game::chars::Discover();
    const auto all = game::chars::All();
    const auto cam = game::MainCamera(&*pos);
    const gr::V3 ahead{-std::sin(*yaw), 0, -std::cos(*yaw)};
    const gr::V3 hand = To(*pos) + ahead * 0.35f + gr::V3{0, 1.25f, 0};
    const auto anim = game::CurrentAnimation(player);
    WallsTick(dt, pos, anim && anim->id == 0);                                // the ray cast is found while standing still
    // the strong attacks of its class cast it at their release time; other ways in: see trident::Decide
    const auto cast = [&](int32_t id) { auto r = def->release.find(id); return r != def->release.end() || id >= 1000000 ? r : def->release.find(65000000 + id); };
    bool bare = false;
    if (def) {
        const int32_t now = anim ? anim->id : -1;
        const bool casting = anim && cast(now) != def->release.end();
        if (casting && g_tri.casting != now) log::Info("trident: cast animation {}{}", now, g_tri.flying ? " while it is still away: nothing to throw" : "");
        g_tri.casting = casting ? now : -1;
        if (const auto b = ThrowPressed(); b != trident::Button::None) { g_tri.ask = {}; g_tri.ask.button = b; log::Info("trident: {} pressed, animation {}", trident::Name(b), now); }
        const char* why = "";
        const auto hp = game::Hp(player);
        const auto button = g_tri.ask.button;
        switch (trident::Decide(g_tri.ask, {g_tri.flying.has_value(), menuOpen || game::NativeMenuOpen(), hp && (*hp)[0] <= 0, casting, std::max(now, 0)}, dt, why)) {
        case trident::Act::Event: {
            const int32_t event = def->events[both ? 1 : 0];
            const bool ok = event && game::RequestAnimation(player, event);
            log::Info("trident: no throw by the game itself (animation {}), asking for event {}{}", now, event, ok ? "" : " - refused");
            break;
        }
        case trident::Act::Bare: bare = true; log::Info("trident: the engine did not start event {} (animation {}): thrown without an animation", def->events[both ? 1 : 0], now); break;
        case trident::Act::Refuse: log::Info("trident: {} did not throw: {} (animation {})", trident::Name(button), why, now); g_tri.ask = {}; break;
        case trident::Act::None: g_tri.ask = {}; break;
        case trident::Act::Wait: break;
        }
    }
    if (def && anim && !g_tri.flying) {
        const auto r = cast(anim->id);
        const float before = anim->id == g_tri.lastAnim && anim->time >= g_tri.lastTime ? g_tri.lastTime : 0;
        if (bare || (r != def->release.end() && before < r->second && anim->time >= r->second && !(trident::Landing(anim->id) && g_tri.since < 1.5f))) {
            // aim: the enemy nearest to the camera's line in front of the thrower (lock-on turns the camera to its target), else straight along the camera
            const gr::V3 from = To(*pos) + ahead * 0.5f + gr::V3{0, 1.65f, 0};
            const gr::V3 look = cam ? gr::Unit(To(cam->forward)) : ahead;
            const gr::V3 eye = cam ? To(cam->position) + look * gr::Length(To(cam->position) - from) : from;
            gr::V3 to = eye + look * 40.f;
            float best = 0.97f, apart = 40;                                   // within 14 degrees of the line
            for (const auto& e : all) {
                if (!Enemy(e)) continue;
                const gr::V3 mid = To(e.pos) + gr::V3{0, std::min(Tall(e) * 0.55f, 2.5f), 0}, line = mid - eye;
                const float away = gr::Length(line);
                if (away > 45 || away < 0.1f) continue;
                const float along = (line.x * look.x + line.y * look.y + line.z * look.z) / away, wide = std::clamp(Wide(e) / away, 0.f, 0.3f);
                if (along + wide > best) { best = along + wide; to = mid; apart = gr::Length(mid - from); }
            }
            const float ticks = apart / (trident::kSpeed);                    // what it drops on the way is added at the start
            to.y += apart < 40 ? 0.5f * trident::kGravity * ticks * ticks : 0;
            const int level = leveling::PlayerGameData() ? game::Read<int32_t>(leveling::PlayerGameData() + 0x68).value_or(1) : 1;
            const float scale = g_data.guns.empty() ? 1.f : g_data.guns[0].level[size_t(std::clamp(level, 1, int(g_data.guns[0].level.size())) - 1)];
            g_tri.flying = trident::Throw(V(from), V(gr::Unit(to - from)), def->loyalty);
            g_tri.damage = def->attack * scale * def->upgrade[size_t(std::clamp(inHand - def->weapon, 0, int(def->upgrade.size()) - 1))];
            g_tri.done.clear();
            g_tri.ask = {};
            g_tri.since = 0;
            TridentHidden(player, def->awayEffect, true);
            log::Info("trident: thrown, loyalty {}, damage {:.0f}, target {:.1f} m", def->loyalty, g_tri.damage, apart);
        }
    }
    g_tri.lastAnim = anim ? anim->id : -1;
    g_tri.lastTime = anim ? anim->time : -1;
    if (!g_tri.flying) return;
    auto& t = *g_tri.flying;
    if (!def) { TridentHidden(player, 0, false); g_tri.flying.reset(); log::Info("trident: put away while flying"); return; }
    for (t.carry += std::min(dt, 0.2f); t.carry >= trident::kTick && t.phase != trident::Phase::Home; t.carry -= trident::kTick) {
        const auto was = t.phase;
        trident::Step(t, V(hand));
        if (was != trident::Phase::Out) continue;
        const gr::V3 a = V(t.prev), b = V(t.at);
        const float wall = Wall(a, b), way = gr::Length(b - a);
        const game::chars::Info* met = nullptr;
        float first = 2;
        for (const auto& e : all)
            if (Enemy(e) && !g_tri.done.contains(e.chr)) if (const float k = gr::HitBody(a, b, To(e.pos), Tall(e), Wide(e)); k >= 0 && k < first && k * way <= wall * way + 0.6f) { first = k; met = &e; }
        if (met) {
            g_tri.done.insert(met->chr);
            t.at = V(a + (b - a) * first);
            log::Info("trident: hit after {:.2f} s", t.age);
            Deal({{met->chr, g_tri.damage}}, all);
            trident::Struck(t);
        } else if (wall <= 1) { trident::Stick(t, V(a + (b - a) * wall)); log::Info("trident: stuck after {:.2f} s", t.age); }
        else if (!g_walls && t.at.y < pos->y - 0.2f) trident::Stick(t, t.at);
    }
    if (t.phase == trident::Phase::Home) { log::Info("trident: back after {:.2f} s", t.age); TridentHidden(player, 0, false); g_tri.flying.reset(); return; }
    static gr::V3 nose{0, 0, 1};
    if (t.phase == trident::Phase::Out) nose = gr::Unit(V(t.vel));            // it keeps its direction while it comes back, as in the game
    const auto at = t.shown();
    mc_fx::Posed("trident", {at.x, at.y, at.z}, {nose.x, nose.y, nose.z}, 1);
}

// ---- Minecraft's swords (mc_sword.hpp): the game's own hits do the damage, a row on the player makes them as weak or strong as the swing is ----
struct SwordDef { int32_t weapon = 0; float points = 6; std::vector<std::pair<int32_t, float>> rows; };
std::vector<SwordDef> g_swords;
struct { uintptr_t body = 0; mc_sword::Swinger swing; int32_t row = 0; float y = 0, fall = 0, hitAge = -1, drop = 0; bool known = false, sparks = false; uintptr_t target = 0;
         std::map<uintptr_t, int32_t> hp; std::set<uintptr_t> hit; } g_sw;
void LoadSwords(const fs::path& root) {
    std::error_code ec;
    for (const auto& f : fs::directory_iterator(root / "data/weapons", ec)) {
        if (!f.path().filename().string().starts_with("mc_sword")) continue;
        std::ifstream in(f.path());
        const auto j = json::parse(in, nullptr, false);
        if (j.is_discarded() || !j.contains("weapon") || !j["weapon"].contains("chop")) continue;
        SwordDef d{j["weapon"].value("id", 0), std::max(1.f, j["weapon"]["chop"].value("points", 6.f)), {}};
        for (const auto& [row, factor] : j["weapon"]["chop"].at("strength").items()) d.rows.emplace_back(std::stoi(row), factor.get<float>());
        g_swords.push_back(std::move(d));
    }
    if (!g_swords.empty()) log::Info("chop: {} swords", g_swords.size());
}
void SwordRow(uintptr_t player, int32_t row) {
    if (row == g_sw.row) return;
    if (g_sw.row) game::RemoveSpEffect(player, g_sw.row);
    if (row && !game::ApplySpEffect(player, row)) { static bool told = false; if (!std::exchange(told, true)) log::Warn("chop: strength row {} refused", row); row = 0; }
    g_sw.row = row;
}
void SwordTick(uintptr_t player, int32_t inHand, float dt) {
    if (player != g_sw.body) { g_sw = {}; g_sw.body = player; }
    const SwordDef* def = nullptr;
    for (const auto& d : g_swords) if (inHand >= d.weapon && inHand < d.weapon + 16) def = &d;
    if (!def) { SwordRow(player, 0); g_sw.known = false; g_sw.hitAge = -1; return; }
    const auto anim = game::CurrentAnimation(player);
    const auto pos = game::Position(player);
    const auto yaw = game::Yaw(player);
    if (!anim || !pos || !yaw || dt <= 0) return;
    const float speed = g_sw.known ? std::clamp((pos->y - g_sw.y) / dt, -40.f, 40.f) : 0.f;
    g_sw.fall += (speed - g_sw.fall) * std::min(1.f, dt / 0.04f);
    g_sw.y = pos->y;
    g_sw.known = true;
    const auto row = [&](float factor) {
        int32_t best = 0;
        float off = std::abs(factor - 1);                     // no row = 1
        for (const auto& [id, f] : def->rows) if (std::abs(f - factor) < off) { off = std::abs(f - factor); best = id; }
        return best;
    };
    auto& s = g_sw.swing;
    const bool fresh = s.Tick(dt, anim->id, anim->time);
    if (!s.open && g_sw.hitAge < 0) { SwordRow(player, 0); return; }
    if (game::chars::All().empty()) game::chars::Discover();
    const auto all = game::chars::All();
    if (fresh) {
        g_sw.hp.clear(); g_sw.hit.clear(); g_sw.hitAge = -1; g_sw.sparks = false;
        for (const auto& e : all) if (Enemy(e)) if (const auto hp = game::Hp(e.chr)) g_sw.hp[e.chr] = (*hp)[0];
        SwordRow(player, row(mc_sword::Factor(s.strength)));
        log::Info("chop: strength {:.2f}, animation {}", s.strength, anim->id);
    }
    if (s.open && s.kind == mc_sword::Kind::Air && s.full() && !s.crit && g_sw.hit.empty() && anim->time < 0.2f && g_sw.fall < mc_sword::kFalling) {
        s.crit = true;
        SwordRow(player, row(1.5f));
    }
    if (s.open && anim->time >= mc_sword::kHitFrom)           // whom did the game's own hit find?
        for (const auto& e : all) {
            const auto had = g_sw.hp.find(e.chr);
            const auto hp = had == g_sw.hp.end() ? std::nullopt : game::Hp(e.chr);
            if (!hp || (*hp)[0] >= had->second) continue;
            const gr::V3 way = To(e.pos) - To(*pos);
            const float flat = std::hypot(way.x, way.z);
            const int lost = std::exchange(had->second, (*hp)[0]) - (*hp)[0];
            if (flat - Wide(e) > 3.5f || (flat > Wide(e) + 0.5f && (-std::sin(*yaw) * way.x - std::cos(*yaw) * way.z) < 0)) continue;     // somebody else's hit
            if (g_sw.hit.insert(e.chr).second && g_sw.hitAge < 0) { g_sw.hitAge = 0; g_sw.target = e.chr; g_sw.drop = float(lost); }
        }
    if (g_sw.hitAge < 0) return;
    const auto target = std::find_if(all.begin(), all.end(), [](const auto& e) { return e.chr == g_sw.target; });
    if (s.crit && !std::exchange(g_sw.sparks, true)) {
        log::Info("chop: critical hit, {:.0f}", g_sw.drop);
        if (target != all.end()) for (int i = 0; i < 14; ++i) {
            const float turn = 6.2832f * float(i) / 14, up = 0.35f + 0.5f * g_random.Next(), r = Wide(*target) * 0.7f;
            mc_fx::Emit("crit", {target->pos.x + std::sin(turn) * r, target->pos.y + Tall(*target) * up, target->pos.z + std::cos(turn) * r}, {std::sin(turn) * 0.35f, 0.1f, std::cos(turn) * 0.35f});
        }
    }
    if ((g_sw.hitAge += dt) < 0.05f) return;                 // the blade may still meet others by itself
    g_sw.hitAge = -1;
    if (!s.sweeps() || target == all.end()) return;
    std::map<uintptr_t, float> damage;
    for (const auto& e : all) {
        if (!Enemy(e) || g_sw.hit.contains(e.chr) || e.chr == g_sw.target) continue;
        if (mc_sword::Swept(std::hypot(e.pos.x - target->pos.x, e.pos.z - target->pos.z) - Wide(*target), std::hypot(e.pos.x - pos->x, e.pos.z - pos->z), e.pos.y - target->pos.y, Wide(e)))
            damage[e.chr] = std::max(1.f, g_sw.drop / def->points);
    }
    for (const auto& [chr, _] : damage) g_sw.hit.insert(chr);
    g_arcs.push_back({To(*pos) + gr::V3{0, 1.05f, 0}, *yaw, 0});
    log::Info("chop: sweep, {:.0f} on the target, {} beside it", g_sw.drop, damage.size());
    if (!damage.empty()) Deal(damage, all);
}

void ShotsTick(float dt, const std::vector<game::chars::Info>& all) {
    g_hit = std::max(0.f, g_hit - dt);
    for (auto& r : g_rings) r.age += dt;
    std::erase_if(g_rings, [](const Ring& r) { return r.age > nw_fx::Scene::BlastLife(r.radius); });
    for (auto& s : g_sparks) s.age += dt;
    std::erase_if(g_sparks, [](const Spark& s) { return s.age > (s.dust ? kDust : 0.4f); });
    for (auto& t : g_trails) t.age += dt;
    std::erase_if(g_trails, [](const Trail& t) { return t.age > kTrail; });
    for (auto& s : g_smoke) s.age += dt;
    std::erase_if(g_smoke, [](const Smoke& s) { return s.age > kSmoke; });
    for (auto& m : g_muzzles) m.age += dt;
    std::erase_if(g_muzzles, [](const Muzzle& m) { return m.age > 0.09f; });
    for (auto& a : g_arcs) a.age += dt;
    std::erase_if(g_arcs, [](const Arc& a) { return a.age > kArc; });
    for (auto it = g_dying.begin(); it != g_dying.end();) {
        const bool here = std::any_of(all.begin(), all.end(), [&](const auto& i) { return i.chr == it->first; });
        const auto hp = here ? game::Hp(it->first) : std::nullopt;
        if (!hp || (*hp)[0] != 1) { it = g_dying.erase(it); continue; }
        if ((it->second -= dt) <= 0) { game::SetHp(it->first, 0); game::DirectHit(it->first, 1); it = g_dying.erase(it); } else ++it;
    }
    if (g_shots.empty()) return;
    std::map<uintptr_t, float> damage;
    std::set<std::string> heard;
    for (auto& s : g_shots) {
        const auto& spec = g_data.guns[s.gun].spec;
        const float step = std::min(dt, s.left);
        s.vel.y -= spec.gravity * step;
        const auto& def = g_data.guns[s.gun];
        const bool rocket = spec.action == gr::Action::Rocket;
        if (s.target && s.travelled > 3) {                   // steers towards the middle of its target for as long as that lives
            const auto e = std::find_if(all.begin(), all.end(), [&](const auto& i) { return i.chr == s.target; });
            if (e == all.end() || e->hp <= 0) s.target = 0;
            else s.vel = gr::Home(s.vel, s.at, To(e->pos) + gr::V3{0, Tall(*e) * 0.5f, 0}, spec.homing * step);
        }
        const gr::V3 to = s.at + s.vel * step;
        std::vector<std::pair<float, const game::chars::Info*>> met;
        for (const auto& e : all)
            if (Enemy(e) && !s.done.contains(e.chr))
                if (const float k = gr::HitBody(s.at, to, To(e.pos), Tall(e), Wide(e)); k >= 0 && (s.travelled > 1.2f || Ahead(e, s.at, s.vel, k))) met.push_back({k, &e});
        std::sort(met.begin(), met.end());
        const float way = gr::Length(to - s.at);
        const float wall = Wall(s.at, to);
        std::erase_if(met, [&](const auto& m) { return m.first * way > wall * way + (m.second->chr == g.lock ? 1.8f : 0.6f); });  // 0.6 m: a body leaning on the wall counts; locked on: the "wall" is often its own shield or leg
        gr::V3 end = to;
        bool burst = false;
        if (spec.blast > 0) {
            if (!met.empty()) { burst = true; end = s.at + (to - s.at) * met.front().first; }
            else if (wall <= 1) { burst = true; end = s.at + (to - s.at) * std::max(0.f, wall - 0.05f / std::max(0.05f, way)); }
            else if (s.vel.y < 0 && !g_walls) {  // only without rays: the screen's depth also shows the gun and the gunner's own shoulder
                const auto h = s.travelled > 1.5f ? ground::Height(to.x, s.at.y + 0.5f, to.z, s.at.y - to.y + 1) : std::nullopt;
                if (h ? to.y <= *h : to.y <= s.floor) { burst = true; end.y = h.value_or(s.floor); }
            }
            burst |= s.left - step <= 0;
        } else for (const auto& [k, e] : met) {
            if (s.hits <= 0) break;
            s.done.insert(e->chr);
            --s.hits;
            damage[e->chr] += s.damage * gr::Falloff(spec, s.travelled + way * k);
            heard.insert(spec.key + "_hit");
            if (g_sparks.size() < 40) g_sparks.push_back({s.at + (to - s.at) * k, gr::Unit(s.vel) * -0.7f, 0, ++g_seed});
        }
        if (burst) {
            if (spec.gravity > 0) {
                const auto h = ground::Height(end.x, end.y + 0.7f, end.z, 60.f);
                log::Info("gunner: canister burst {:.1f} m away, {:+.1f} m from the shooter's feet, {} above the ground, time left {:.1f}", s.travelled, end.y - s.floor,
                          h ? std::format("{:.1f} m", end.y - *h) : std::string("no ground found"), s.left);
            }
            for (const auto& e : all) {
                if (!Enemy(e)) continue;
                const gr::V3 mid = To(e.pos) + gr::V3{0, std::min(Tall(e) * 0.5f, std::max(1.f, end.y - e.pos.y)), 0};
                if (gr::Length(mid - end) < spec.blast + 2 && gr::Length(mid - end) * (1 - Wall(end, mid)) > 0.8f) continue;  // behind a wall
                const float dy = end.y - e.pos.y, over = dy - std::clamp(dy, 0.f, Tall(e));
                const float gap = std::max(0.f, std::hypot(end.x - e.pos.x, over, end.z - e.pos.z) - Wide(e));
                if (const float k = gr::BlastShare(gap, spec.blast); k > 0) damage[e.chr] += s.damage * k;
            }
            const float flat = std::hypot(s.vel.x, s.vel.z);
            const game::Vec3 ahead = flat > 0.1f ? game::Vec3{s.vel.x / flat, 0, s.vel.z / flat} : game::Vec3{0, 0, 1};
            // the native explosion (picture, sound, hit reaction, posture) starts where OUR rocket bursts; the launchers' clips fire no bullet of their own
            const bool native = def.blastBullet > 0 && g_spawn(def.blastBullet, From(end), ahead);
            if (native) for (const int32_t b : def.blastWith) g_spawn(b, From(end), ahead);
            else { g_rings.push_back({end, 0, spec.blast, ++g_seed}); heard.insert("blast_small"); }
            if (rocket) log::Info("gunner: rocket burst after {:.1f} m, {} explosion", s.travelled + gr::Length(end - s.at), native ? "native" : "our own");
            s.left = 0;
        }
        if (wall <= 1 && spec.blast <= 0 && s.hits > 0 && g_sparks.size() < 40) g_sparks.push_back({s.at + (to - s.at) * wall, gr::Unit(s.vel) * -0.7f, 0, ++g_seed, spec.action != gr::Action::None});
        if (wall <= 1) log::Info("gunner: a wall stops the shot after {:.1f} m", s.travelled + way * wall);
        const gr::V3 stop = burst ? end : s.hits <= 0 && !met.empty() ? s.at + (to - s.at) * met.back().first : wall <= 1 ? s.at + (to - s.at) * wall : to;
        if (rocket) for (const float gone = s.travelled + gr::Length(stop - s.at); s.smoked < gone && g_smoke.size() < 400; s.smoked += 0.55f)
            g_smoke.push_back({s.at + gr::Unit(s.vel) * std::max(0.f, s.smoked - s.travelled), 0, 0.16f, ++g_seed});
        else if (spec.action != gr::Action::None && spec.gravity <= 0 && g_trails.size() < 300) {
            const gr::V3 from = s.travelled <= 0 ? s.mouth : s.at, path = stop - from;      // nothing to see when it hits before the barrel's end
            if (path.x * s.vel.x + path.y * s.vel.y + path.z * s.vel.z > 0) g_trails.push_back({from, stop, 0});
        }
        s.at = wall <= 1 ? s.at + (to - s.at) * wall : to;
        s.travelled += way;
        s.left = s.hits > 0 && wall > 1 ? s.left - step : 0;
    }
    std::erase_if(g_shots, [](const Shot& s) { return s.left <= 0; });
    Deal(damage, all);
    for (const auto& n : heard) Sound(n, 0.6f);
}

void Publish(const std::optional<game::Camera>& cam, bool aim) {
    Hud h;
    if (g.gun >= 0) {
        const auto& gun = g_guns[size_t(g.gun)];
        const auto& s = gun.gun.spec();
        h.on = true; h.aim = g.driving && gun.body.canShoot() && (aim || g.hip > 0 || gun.gun.charging());
        h.reloading = gun.gun.reloading(); h.loaded = gun.gun.loaded(); h.clip = s.clip; h.name = s.name;
        h.spread = gun.spread(aim); h.climb = gun.climb(); h.charge = s.charge > 0 ? gun.gun.charge() : -1; h.hit = g_hit;
        h.drift = gun.drift(); h.zoom = g_zoom; h.wide = s.pellets > 1; h.rocket = s.action == gr::Action::Rocket;
    }
    if (cam) {
        h.fov = cam->fov;
        h.cam = cam;
        for (const auto& s : g_shots) {
            const auto& spec = g_data.guns[s.gun].spec;
            const bool lob = spec.gravity > 0, rocket = spec.action == gr::Action::Rocket;
            if (spec.action != gr::Action::None && !lob && !rocket) continue;  // drawn as the way it flew
            h.tracers.push_back({s.at, s.at - gr::Unit(s.vel) * std::min(rocket ? 1.4f : lob ? 0.9f : 4.f, s.travelled), lob, rocket});
        }
        h.rings = g_rings;
        h.sparks = g_sparks;
        h.muzzles = g_muzzles;
        h.arcs = g_arcs;
        h.trails = g_trails;
        h.smoke = g_smoke;
    }
    std::lock_guard lock(g_hudMutex);
    g_hud = std::move(h);
}

// ---- the native game's turn ---------------------------------------------------------------------------------------------------
// From inside an Event state the game refuses items, the map, the menu and prompts (mhw_weapon.cpp YieldTick): such a press hands the
// player to native idle and is repeated there. True while the game has the player.
bool YieldTick(uintptr_t gd, int slot, const Input& in, float dt) {
    if (g.yield <= 0) {
        const bool item = in.item && !g.prev.item, flask = in.flask && !g.prev.flask, map = in.map && !g.prev.map, menu = in.menu && !g.prev.menu, talk = in.interact && !g.prev.interact;
        if (!(item || flask || map || menu || talk)) return false;
        g.button = item ? 0x0001 : flask ? 0x4000 : map ? 0x0020 : menu ? 0x0010 : 0x8000;
        g.yield = map || menu ? 60.f : 6.f;  // the map and the menu stay open until they are closed
        g.yieldAge = 0;
        g.menuSeen = false;
        g.sent = g.used = false;
        g.tries = 0;
        HandBack(gd, slot, item ? "use item" : flask ? "use flask" : "menu / interact");
        return true;
    }
    g.yield -= dt;
    g.yieldAge += dt;
    const auto anim = game::CurrentAnimation(g.player);
    const int id = anim ? anim->id : -1;
    if (!g.sent) {
        const bool equip = std::any_of(g_data.releaseClips.begin(), g_data.releaseClips.end(), [&](const auto& c) { return c.second == id; });
        if (g.yieldAge > 0.25f && !equip && !g_data.ours.contains(id)) {
            g.sent = true;
            g.idleClip = id;
            g.yieldAge = 0;
            g.wait.Stop();
            if (!g_noRepeat) arena2d::InjectPad(g.button, 120, true);
        } else if (g.yieldAge > 3) g.yield = 0;
        return g.yield > 0;
    }
    if (game::NativeMenuOpen()) {  // it is open for as long as the game says so, submenus and shops too
        if (!g.menuSeen) log::Info("gunner: a menu is open - waiting");
        g.menuSeen = true;
        g.yield = std::max(g.yield, 1.f);
        return true;
    }
    if (g.menuSeen) { log::Info("gunner: the menu is closed"); g.menuSeen = false; g.menuClick = true; g.yield = 0; g.wait.Stop(); return true; }
    static float aimed = 0;
    aimed = in.aim && g_carried.flat > 2 ? aimed + dt : 0;
    bool done = false;
    if (g.button == 0x4000 || g.button == 0x0001) {            // an item: until its animation is over
        if (id != g.idleClip) { log::Info("gunner: {:.2f} s after the press the game plays {}", g.yieldAge, id); g.idleClip = id; }
        if (!g.used && id >= 50000 && id < 60000) { g.used = true; g.wait.Start(id); }                       // the game's item motions
        // the game takes an item only about 1.2 s after our last clip: press again until its motion starts (pad and key in turn)
        if (!g.used && g.tries < 5 && g.yieldAge > 0.45f * float(g.tries + 1)) {
            if (++g.tries % 2) arena2d::PressKey(g.button, 120); else arena2d::InjectPad(g.button, 120, true);
        }
        done = g.used ? !g.wait.Tick(id, anim ? anim->time : 0, anim ? anim->length : 0, dt) : g.yieldAge > 3.f;
    } else if ((g.button == 0x0020 || g.button == 0x0010) && g.yieldAge > 0.5f && (g_carried.jumped || aimed > 0.5f)) {  // left by travelling, or aiming while on the move (one can walk with the menu open)
        g.yield = std::min(g.yield, g_carried.jumped ? 1.5f : 0.f);
    } else if (g.button == 0x0020 || g.button == 0x0010) {   // closed with dodge or the same button; that press does nothing else
        if (g.yieldAge > 0.5f && ((in.dodge && !g.prev.dodge) || (in.map && !g.prev.map) || (in.menu && !g.prev.menu) || (in.close && !g.prev.close))) { g.yield = 0; g.wait.Stop(); return true; }
    } else {
        done = g.yieldAge > 1.2f && ((in.fire && !g.prev.fire) || (in.aim && !g.prev.aim) || (in.dodge && !g.prev.dodge));
    }
    if (done) { g.yield = 0; g.wait.Stop(); }
    return g.yield > 0;
}

// A hit reaction, knockdown, grab or death animation of the game: ours stop at once and wait until it is over.
bool NativeTick(float dt) {
    const auto anim = game::CurrentAnimation(g.player);
    if (g.wait.on()) return g.wait.Tick(anim ? anim->id : -1, anim ? anim->time : 0, anim ? anim->length : 0, dt);
    if (!g.driving || !anim) return false;
    if (anim->id == g.clip) { g.seen = true; g.misses = 0; g.length = anim->length; }
    if (g_data.ours.contains(anim->id) || g.clip < 0) return false;
    const bool late = !g.seen && g.t > 0.5f;
    if (!g.seen && !late) return false;  // the request takes a frame or two
    const bool ownEnd = g.seen && !Loops(g.role) && g.length > 0 && g.t >= g.length - 0.25f && g.hurt <= 0;
    // A clip asked for again while it still played (the second shot of a semi-automatic) can end in the game's own idle (N000000). That is
    // no hit reaction: carry on. Letting go here lost the reload and sent the next click into a native attack (filmed 2026-12-27).
    const bool slipped = g.seen && anim->id % 1000000 == 0 && g.hurt <= 0;
    if (!ownEnd && !late && slipped) { log::Info("gunner: {} slipped into the game's idle after {:.2f} s - holds the aim", g.role, g.t); g.again.clear(); g.shotClip = 0; Play(g.role.starts_with("prone_") ? "prone_idle" : "aim"); return false; }
    if (ownEnd || late) { if (late) Play(g.role); else g.role.clear(); return false; }
    log::Info("gunner: the game plays {} - waiting", anim->id);
    LetGo("native animation");
    g.wait.Start(anim->id);
    return true;
}

void ReloadSound(const std::string& key, size_t step) {
    const auto it = g_data.reloadSteps.find(key);
    if (it != g_data.reloadSteps.end() && step < it->second.size()) Sound(it->second[step]);
    else if (step == 0) Sound(key + "_reload");
}

void Drive(const GunDef& d, int32_t inHand, const Input& in, const std::optional<game::Camera>& cam, const std::vector<game::chars::Info>& all, float dt) {
    auto& gun = g_guns[size_t(g.gun)];
    const auto& spec = d.spec;
    if (!spec.oneHanded && gun.body.stance() == gr::Stance::Standing && !gun.gun.reloading() && (g.held += dt) > 0.35f && g.heldTries < 3) {  // both hands on the gun: the shield goes away
        g.held = -1.2f;
        ++g.heldTries;
        g_both |= mhw_weapon::HoldStyle(g.player, 3);
    }
    if (!g.driving) { g.driving = true; g.held = 0; g.heldTries = 0; g.role.clear(); log::Info("gunner: {} in hand, {}/{}", spec.key, gun.gun.loaded(), spec.clip); }
    g.t += dt * (gun.Seconds(g.role) > 0 ? g.rate : 1);     // stretched clips: time inside the clip
    gr::MoveIn m;
    m.yaw = game::Yaw(g.player).value_or(0);
    const float camYaw = cam ? gr::YawOf(cam->forward.x, cam->forward.z) : m.yaw;
    const auto here = game::Position(g.player);
    const float front = g.lock && here ? gr::YawOf(g.lockAt.x - here->x, g.lockAt.z - here->z) : camYaw;
    m.front = front;
    // A camera squeezed against the gunner swings round with every sideways step; following it at once walks in tight circles
    const auto feet = game::Position(g.player);
    const bool squeezed = cam && feet && !in.aim && std::hypot(cam->position.x - feet->x, cam->position.z - feet->z) < 1.2f;
    const bool walking = in.fwd != 0 || in.side != 0;
    const float swing = gr::Wrap(camYaw - g.walkYaw);
    g.walkYaw = squeezed && walking && g.walked ? gr::Wrap(g.walkYaw + std::clamp(swing, -2.5f * dt, 2.5f * dt)) : camYaw;
    g.walked = walking;
    if (in.fwd != 0 || in.side != 0) {                       // stick direction as the camera sees it
        const float n = std::max(1.f, std::hypot(in.fwd, in.side));
        const auto [x, z] = gr::StickWay(g.walkYaw, in.fwd, in.side);
        m.x = x / n;
        m.z = z / n;
    }
    m.aim = in.aim;
    m.sprint = in.sprint;
    m.dodge = in.dodge && !g.prev.dodge;
    m.jump = in.jump && !g.prev.jump;
    const auto stamina = game::Stamina(g.player);
    m.canDodge = !stamina || (*stamina)[0] > 0;

    const auto f = gun.Tick(m, {in.fire, in.reload}, dt);
    Safe(f.move.safe);
    if (f.move.dived || f.move.rolled) {
        game::SetYaw(g.player, gun.body.faceYaw());
        if (stamina) game::SetStamina(g.player, (*stamina)[0] - g_data.diveStamina);
        g.shotClip = g.hip = 0;
        Sound("dive");
    }
    if (f.move.landed) Sound("land");
    const bool lies = gun.body.stance() == gr::Stance::Prone, moving = std::hypot(m.x, m.z) > 0.1f;
    g.hip = f.gun == gr::GunEvent::Shot || (in.fire && gun.body.canShoot()) ? 0.4f : std::max(0.f, g.hip - dt);
    if (gun.body.canShoot()) {                               // facing: the aim point while shooting, else the way it walks
        const float way = moving ? gr::YawOf(m.x, m.z) : 0;
        if (in.aim || g.hip > 0 || gun.gun.charging() || (g.lock && !gun.body.sprinting())) Turn(front, lies ? 6.f : 14.f, dt);
        else if (moving && lies && std::fabs(gr::Wrap(way - front)) > 1.8f) Turn(front, 6.f, dt);  // pulling back after a backward dive: still looks ahead
        else if (moving) Turn(gr::YawOf(m.x, m.z), lies ? 3.f : 10.f, dt);
    }
    switch (f.gun) {
    case gr::GunEvent::Shot: {
        if (!lies) game::SetYaw(g.player, front);
        Fire(d, gun, inHand, in.aim, cam, all);
        Sound(spec.key + "_shot");
        if (g.full) Sound(spec.key + "_charge_release", 0.6f);
        Quiet();
        // automatic: one looping clip (none on the move: the legs keep walking). Lying down that loop holds three kicks; the others show one.
        const std::string role = Have(d, gun.ShotRole());
        const bool old = spec.action == gr::Action::None, manual = gun.gun.manual();
        // a boss at its last HP needs the native bullet of the clip: plant the feet for it
        const bool finish = std::any_of(all.begin(), all.end(), [](const auto& e) { return Enemy(e) && e.maxHp >= kLastHitHp && e.hp == 1; });
        if ((old ? spec.automatic : spec.interval <= 0.3f) && moving && !finish) break;
        // the engine cannot start a clip again while it still plays or fades: a repeated kick goes through the aim pose for a moment
        g.again.clear();
        if (g.role == role && !Loops(role) && g.seen && g.t < g.length) { g.again = role; g.againIn = kKickAgain; Play(lies ? "prone_idle" : "aim"); }
        else if (old ? !spec.automatic || g.role != role : !gun.loops() || g.role != role) Play(role);
        if (old) g.shotClip = spec.automatic ? spec.interval + 0.1f : lies ? 0.11f : std::min(0.5f, spec.interval);
        else if (gun.loops()) g.shotClip = spec.interval + 0.1f;
        else if (manual) g.shotClip = moving ? 0.25f : spec.interval;                     // on the move only the kick: the legs go on, the bolt is heard
        else g.shotClip = lies ? 0.11f : moving ? 0.25f : std::min(0.55f, spec.interval);
        break;
    }
    case gr::GunEvent::Empty: Sound(spec.key + "_empty"); break;
    case gr::GunEvent::ReloadStart: g.shotClip = 0; g.magShown = false; ReloadSound(spec.key, 0); break;
    case gr::GunEvent::ShellLoaded: ReloadSound(spec.key, 1); break;
    case gr::GunEvent::ReloadEnd: ReloadSound(spec.key, 2); break;
    case gr::GunEvent::Cycled: Sound(spec.key + "_cycle", 0.7f); break;
    case gr::GunEvent::ChargeStart: g.shotClip = 0; g.chargeVoice = Sound(spec.key + "_charge"); break;
    default: break;
    }
    if (gun.gun.charging() && gun.gun.charge() >= 1 && !std::exchange(g.full, true)) Sound(spec.key + "_charge_full");
    if (!gun.gun.charging()) Quiet();
    if (!g.again.empty() && (g.againIn -= dt) <= 0) { if (g.shotClip > 0.05f && gun.body.canShoot()) Play(g.again); g.again.clear(); }
    g.shotClip = std::max(0.f, g.shotClip - dt);
    if (g.broken) return LetGo("clips missing");
    if (g.shotClip <= 0 || !gun.body.canShoot()) {
        gr::MoveIn face = m;
        face.yaw = game::Yaw(g.player).value_or(m.yaw);
        std::string role = Have(d, gun.Role(face, in.aim || g.hip > 0 || g.lock));
        if (gun.gun.reloading() && !spec.shells && (role.starts_with("reload_") || role == "prone_reload")) {  // a gun that loads slower than the clip: aims until it is ready
            if (g.role == role && g.length > 0 && g.t >= g.length - 0.1f) g.magShown = true;
            if (g.magShown) role = lies ? "prone_idle" : "aim";
        }
        if (g.role != role || f.move.dived || f.move.rolled) Play(role);
    }
    const float lasts = g.seen && g.length > 0 ? gun.Seconds(g.role) : 0;  // reloads, bolts and bursts keep the gun's own time
    Rate(g.role.starts_with("walk_") ? std::clamp(std::hypot(f.move.vx, f.move.vz) / kWalkClip, 0.5f, 2.f) : lasts > 0 ? std::clamp(g.length / lasts, 0.4f, 2.5f) : 1.f);
    if (g.broken) return LetGo("clips missing");
    if (Motor()) {
        gr::V3 v{f.move.vx, 0, f.move.vz};
        if (g.push > 0) {                                    // the mortar shoves its user back over a quarter second
            const float share = std::min(dt, g.push) / 0.25f * spec.pushBack / std::max(dt, 1e-4f);
            v = v + gr::V3{std::sin(front) * share, 0, std::cos(front) * share};
            g.push -= dt;
        }
        arena2d::SetNpcVelocity(g.player, game::Vec3{v.x, 0, v.z});
    }
}
}  // namespace

void SetFoe(bool (*foe)(const game::chars::Info&)) { g_foe = foe; }
void SetSpawn(bool (*spawn)(int32_t, const game::Vec3&, const game::Vec3&)) { g_spawn = spawn; }

void Tick(float dt, bool menuOpen, const std::wstring& root) {
    Load(root);
    static bool quick = (LoadQuick(root), LoadTridents(root), LoadSwords(root), true);
    (void)quick;
    if (g_data.guns.empty()) return;
    // The lens goes back on every way out of this function: whoever does not ask for a zoom in this frame has none.
    struct Lens {
        float dt, want = 1;
        ~Lens() {
            if (want <= 1) g_zoom = std::max(1.f, g_zoom - (g_zoom * 14 + 1) * dt);
            else g_zoom += (want - g_zoom) * (1 - std::exp(-16 * dt));
            if (std::abs(g_zoom - want) < 0.01f) g_zoom = want;
            gunner_zoom::Set(g_zoom);
        }
    } lens{dt};
    if (g_guns.empty()) for (const auto& d : g_data.guns) g_guns.emplace_back(d.spec, g_data.move);
    for (auto& i : g_injected) (i.delay > 0 ? i.delay : i.left) -= dt;
    std::erase_if(g_injected, [](const Injected& i) { return i.left <= 0; });

    const uintptr_t player = game::MainPlayer();
    if (player != g.player) {                                // loading, or another body: the old one is not touched any more
        if (g.player) arena2d::SetNpcVelocity(g.player, std::nullopt);
        for (auto& gun : g_guns) gun.Release();
        static uintptr_t s_body = 0;                         // the pointer may be null for a moment: the same body gets its own speed back
        static float s_rate = 1;
        if (g.player) { s_body = g.player; s_rate = g.rate; }
        if (player) { if (player == s_body && s_rate != 1) game::SetAnimationSpeed(player, 1, s_rate); s_body = 0; s_rate = 1; }
        g = State{};
        g.player = player;
        g_carried = {};
        g_shots.clear();
        g_rings.clear();
        g_sparks.clear();
        g_muzzles.clear();
        g_arcs.clear();
        g_trails.clear();
        g_smoke.clear();
        g_dying.clear();
        g_both = false;
    }
    const auto gd = player ? game::Read<uintptr_t>(player + kGameData) : std::nullopt;
    if (!player || !gd || !game::IsPlausiblePointer(*gd)) { g_active = g_countWheel = false; Publish({}, false); return; }
    const int slot = std::clamp(game::Read<int32_t>(*gd + kRightIndex).value_or(0), 0, 2);
    const int32_t inHand = game::Read<int32_t>(*gd + kRightWeapon0 + size_t(slot) * 8).value_or(0);
    int found = -1;
    for (size_t i = 0; i < g_data.guns.size(); ++i)          // 16 ids per gun: its upgrades
        if (inHand >= g_data.guns[i].weapon && inHand < g_data.guns[i].weapon + 16) found = int(i);
    QuickTick(player, inHand, found >= 0);
    TridentTick(player, inHand, dt, menuOpen, game::Read<int32_t>(*gd + kArmStyle).value_or(1) == 3);
    SwordTick(player, inHand, dt);

    if (found != g.gun) {
        if (g.gun >= 0) {
            // a hunter weapon has already started its own draw in this frame; another gun takes the stance over
            if (found >= 0 || mhw_weapon::Active()) LetGo("another weapon");
            else HandBack(*gd, slot, "weapon away");
        }
        const Input held = g.prev;
        g = State{};
        g.player = player;
        g.gun = found;
        g.prev = held;
        g_carried = {};
        g_switches = 0;
        g_syncRight = found >= 0;
        if (found >= 0) { StartWheel(); if (game::chars::All().empty()) game::chars::Discover(); }
    }
    g_active = found >= 0;
    g_countWheel = found >= 0;
    if (g_both && (found < 0 || g_data.guns[size_t(found)].spec.oneHanded)) {                               // the game sometimes ignores the first try
        if ((g_letGoIn -= dt) <= 0) { g_letGoIn = 0.7f; if (!mhw_weapon::HoldStyle(player, 1) || ++g_letGo >= 3) g_both = false; }
    } else g_letGo = 0, g_letGoIn = 0;
    if (found < 0 && g_shots.empty() && g_rings.empty() && g_dying.empty() && g_sparks.empty() && g_muzzles.empty() && g_arcs.empty() && g_trails.empty() && g_smoke.empty() && gr::Length(g_shoulder) < 0.01f) {
        Shoulder(false, false, dt, {}); Publish({}, false); return;
    }

    const auto pos = game::Position(player);
    const auto cam = game::MainCamera(pos ? &*pos : nullptr);
    const auto all = game::chars::All();
    WallsTick(dt, pos, found >= 0 && g.driving && g_guns[size_t(found)].body.stance() == gr::Stance::Standing);
    ShotsTick(dt, all);
    LockTick(all);
    if (found < 0) {
        Shoulder(false, false, dt, cam); Publish(cam, false); return; }

    Input in = Read(menuOpen, dt);
    if (g.menuClick && g.yield <= 0) {
        if (in.fire || in.aim) in.fire = in.aim = false; else g.menuClick = false;
    }
    const int switches = g_switches.exchange(0);
    const auto hp = game::Hp(player);
    if (hp) { g.hurt = (*hp)[0] < g.hp ? 0.4f : std::max(0.f, g.hurt - dt); g.hp = (*hp)[0]; }
    const bool dead = hp && (*hp)[0] <= 0;
    const bool flat = arena2d::Busy();                       // a 2D fight moves the player itself
    if (flat) g_carried = {};
    if (dead || flat || CarriedTick(dt)) {                           // no clip of ours, not even the hand-back one
        if (g.driving) LetGo(dead ? "dead" : flat ? "2D arena" : "carried");
        g.wait.Stop();
        g.yield = 0;
        if (dead) {
            // our looping stance is an Event state: the game cannot start its death from inside it and the player hangs at 0 HP (2026-12-26)
            if (!g.died) { g.died = true; g.nextRelease = 0; }
            g.deathT = 0;
            const auto now = game::CurrentAnimation(player);
            if ((g.nextRelease -= dt) <= 0 && now && g_data.ours.contains(now->id)) { g.nextRelease = 0.6f; HandBack(*gd, slot, "dead"); }
        }
    } else if (g.died) {                                     // the way back: the game's own clips first, then the gun
        const auto now = game::CurrentAnimation(player);
        const bool stands = now && !(now->id >= 17000 && now->id < 19000) && now->id / 1000 != 63 && !g_data.ours.contains(now->id);  // neither dying nor waking up
        g.idleT = stands ? g.idleT + dt : 0;
        if ((g.deathT += dt) > 15 || g.idleT > 0.3f) { g.died = g.broken = false; g.misses = 0; g.idleT = 0; }
    } else if (menuOpen) {
        if (g.driving) HandBack(*gd, slot, "menu open");
        g.yield = 0;
    } else if (switches > 0 && !g.wait.on() && g.yield <= 0) {
        const int32_t next = (slot + 1) % 3;                 // the model changes with the active slot; the next Tick sees the other weapon
        if (game::SafeCopy(reinterpret_cast<void*>(*gd + kRightIndex), &next, sizeof next)) HandBack(*gd, next, "next weapon");
    } else if (g.broken) {
        // The game holds the body itself (flying in, landing, a scene): with a gun in hand at the start of an expedition it stayed dead until
        // the next weapon change (2026-12-27). Once the game plays something else, or after five seconds, the gun tries again.
        const auto now = game::CurrentAnimation(player);
        if ((g.brokenT += dt) > 5 || (g.brokenT > 0.5f && now && now->id != g.brokenOn)) { g.broken = false; g.misses = 0; g.clip = -1; g.seen = false; g.role.clear(); }
    } else if (!YieldTick(*gd, slot, in, dt) && !NativeTick(dt)) {
        Drive(g_data.guns[size_t(found)], inHand, in, cam, all, dt);
    }
    g.prev = in;
    const bool scoped = g.driving && !flat && !dead;
    if (scoped) lens.want = g_guns[size_t(found)].zoom(in.aim);
    Shoulder(scoped, in.aim, dt, cam, pos, lens.want >= 2);
    Publish(cam, in.aim);
}

// Plain original HUD: four short marks as wide as the spread, a charge arc, and one small lamp per round.
void Draw() {
    const ImGuiIO& io = ImGui::GetIO();
    g_w = io.DisplaySize.x;
    g_h = io.DisplaySize.y;
    Hud h;
    { std::lock_guard lock(g_hudMutex); h = g_hud; }
    if (!h.on && !h.cam) return;
    ImDrawList* dl = ImGui::GetBackgroundDrawList();
    const float k = std::min(io.DisplaySize.x / 1920.f, io.DisplaySize.y / 1080.f);
    const ImU32 amber = IM_COL32(255, 176, 64, 255), brass = IM_COL32(214, 190, 142, 235), shade = IM_COL32(12, 10, 8, 160);
    if (h.cam && !(h.tracers.empty() && h.rings.empty() && h.sparks.empty() && h.muzzles.empty() && h.arcs.empty() && h.trails.empty() && h.smoke.empty())) {
        nw_fx::Scene fx(*h.cam, io.DisplaySize.x, io.DisplaySize.y);
        for (const auto& r : h.rings) fx.Blast(From(r.at), r.radius, r.age, r.seed);
        for (const auto& s : h.smoke) {
            const float u = s.age / kSmoke, turn = float(s.seed % 63) * 0.1f;
            fx.Puff(From(s.at + gr::V3{0, 0.35f * u, 0}), s.size * (0.7f + 2.2f * u), turn + u, {0.16f, 0.155f, 0.15f}, 0.42f * (1 - u) * std::min(1.f, u * 12 + 0.3f), false);
        }
        for (const auto& t : h.trails) {                     // the bullet: a thin bright streak, brightest at its head
            const float left = 1 - t.age / kTrail, way = gr::Length(t.b - t.a);
            fx.Beam(From(t.a), From(t.b), 0.016f, {1.5f, 1.05f, 0.55f}, 0.45f * left);
            if (way > 0.1f) fx.Beam(From(t.b - gr::Unit(t.b - t.a) * std::min(3.f, way)), From(t.b), 0.03f, {2.4f, 1.6f, 0.7f}, left);
        }
        for (const auto& t : h.tracers) {
            if (t.rocket) {                                  // dark body, burning tail
                fx.Beam(From(t.back), From(t.at - gr::Unit(t.at - t.back) * 0.5f), 0.16f, {2.6f, 1.0f, 0.2f}, 1);
                fx.Glow(From(t.at - gr::Unit(t.at - t.back) * 0.5f), 0.5f, {2.4f, 0.95f, 0.2f}, 0.9f);
                fx.Puff(From(t.at), 0.11f, 0, {0.02f, 0.02f, 0.02f}, 1, false);
                continue;
            }
            fx.Beam(From(t.back), From(t.at), t.lob ? 0.12f : 0.035f, {2.f, 0.75f, 0.12f}, 1);
            fx.Glow(From(t.at), t.lob ? 0.4f : 0.12f, {2.2f, 0.95f, 0.2f}, 0.9f);
        }
        for (const auto& s : h.sparks) {
            fx.Sparks(From(s.at), From(s.out), s.age, 0.4f, 8, 6, s.seed);
            if (s.dust) for (int i = 0; i < 3; ++i) {        // stone and earth knocked out of the wall
                const float u = s.age / kDust, turn = float((s.seed + uint32_t(i) * 21) % 63) * 0.1f;
                fx.Puff(From(s.at + s.out * (0.25f + 0.5f * float(i) * u) + gr::V3{0, 0.1f + 0.25f * u * float(i), 0}), 0.12f + 0.3f * u, turn, {0.2f, 0.18f, 0.15f}, 0.5f * (1 - u), false);
            }
            if (s.age < 0.08f) fx.Glow(From(s.at), 0.3f, {2.2f, 0.95f, 0.2f}, 1 - s.age / 0.08f);
        }
        for (const auto& m : h.muzzles) {
            const float left = 1 - m.age / 0.09f;
            fx.Glow(From(m.at), 0.34f * m.size, {2.6f, 1.25f, 0.35f}, left);
            fx.Beam(From(m.at - m.dir * 0.12f), From(m.at + m.dir * (0.7f * m.size)), 0.11f * m.size, {2.2f, 0.8f, 0.12f}, left);
        }
        for (const auto& a : h.arcs) {                       // a pale crescent, right to left, that thins out: drawn by us
            const float gone = a.age / kArc, head = std::min(1.f, gone * 2.5f), fade = (1 - gone) * (1 - gone * 0.5f);
            constexpr int n = 14;
            const auto at = [&](int i, float r) {
                const float turn = a.yaw + 1.25f - 2.5f * float(i) / n;      // + = to the right of the swinger
                return a.at + gr::V3{-std::sin(turn) * r, 0.12f - 0.24f * float(i) / n, -std::cos(turn) * r};
            };
            for (int i = 0; i < n; ++i) {
                const float u = (float(i) + 0.5f) / n;
                if (u > head) break;
                const float body = std::sin(u * gr::kPi);
                fx.Beam(From(at(i, 1.75f)), From(at(i + 1, 1.75f)), 0.05f + 0.16f * body * fade, {1.0f, 1.05f, 1.15f}, 0.8f * fade * body);
                fx.Beam(From(at(i, 1.52f)), From(at(i + 1, 1.52f)), 0.03f + 0.22f * body * fade, {0.55f, 0.6f, 0.7f}, 0.45f * fade * body);
            }
        }
        fx.Submit();
    }
    if (!h.on) return;
    if (h.zoom > 1.6f) {                                     // the scope: dark outside a round picture, fine lines through the middle
        const float in = std::min(1.f, (h.zoom - 1.6f) / 0.8f), mx = io.DisplaySize.x * 0.5f, my = io.DisplaySize.y * 0.5f, r = io.DisplaySize.y * 0.47f, wide = std::hypot(mx, my) - r + 20 * k;
        dl->AddCircle({mx, my}, r + wide * 0.5f, IM_COL32(6, 6, 7, int(225 * in)), 96, wide);
        dl->AddCircle({mx, my}, r, IM_COL32(0, 0, 0, int(255 * in)), 96, 7 * k);
        const ImU32 line = IM_COL32(8, 8, 8, int(170 * in));
        dl->AddLine({mx - r, my}, {mx - 26 * k, my}, line, 1.6f * k); dl->AddLine({mx + 26 * k, my}, {mx + r, my}, line, 1.6f * k); dl->AddLine({mx, my + 26 * k}, {mx, my + r}, line, 1.6f * k);
    }
    if (h.aim) {
        const float perDegree = io.DisplaySize.y * 0.5f / std::tan(std::clamp(h.fov, 0.2f, 2.5f) * 0.5f) * gr::kPi / 180;
        const float x = io.DisplaySize.x * 0.5f + h.drift * perDegree, y = io.DisplaySize.y * 0.5f - h.climb * perDegree, a = std::max(5 * k, h.spread * perDegree), b = a + 9 * k;
        const ImU32 ink = h.hit > 0 ? amber : brass;
        for (const auto& [dx, dy] : {std::pair{0.7071f, 0.7071f}, {-0.7071f, 0.7071f}, {0.7071f, -0.7071f}, {-0.7071f, -0.7071f}}) {
            dl->AddLine({x + dx * a, y + dy * a}, {x + dx * b, y + dy * b}, shade, 4.5f * k);
            dl->AddLine({x + dx * a, y + dy * a}, {x + dx * b, y + dy * b}, ink, 2 * k);
        }
        if (h.wide) dl->AddCircle({x, y}, a, (ink & 0x00FFFFFF) | 0x60000000, 48, 1.5f * k);   // shotguns: the circle the pellets fill
        if (h.rocket) dl->AddRect({x - 34 * k, y - 34 * k}, {x + 34 * k, y + 34 * k}, (ink & 0x00FFFFFF) | 0x90000000, 0, 0, 1.5f * k);
        dl->AddCircleFilled({x, y}, 1.8f * k, ink);
        if (h.charge > 0) {
            dl->PathArcTo({x, y}, 30 * k, -gr::kPi / 2, -gr::kPi / 2 + 2 * gr::kPi * h.charge, 40);
            dl->PathStroke(h.charge >= 1 ? amber : brass, 0, 3 * k);
        }
    }
    ImFont* font = static_cast<ImFont*>(platform::overlay::BossFont());
    if (!font) font = ImGui::GetFont();
    const float x0 = io.DisplaySize.x - 330 * k, y0 = io.DisplaySize.y - 250 * k;
    dl->AddText(font, 26 * k, {x0, y0 - 34 * k}, brass, (h.name + (h.reloading ? "  reloading" : "")).c_str());
    const std::string rounds = std::format("{} / {}", h.loaded, h.clip);
    dl->AddText(font, 34 * k, {x0 + 190 * k, y0 - 74 * k}, h.loaded * 5 <= h.clip ? amber : brass, rounds.c_str());
    if (h.clip > 40) {                                       // a belt: one bar
        const float w = 260 * k, part = float(h.loaded) / float(h.clip);
        dl->AddRectFilled({x0, y0 + 2 * k}, {x0 + w, y0 + 12 * k}, shade, 3 * k);
        dl->AddRectFilled({x0, y0 + 2 * k}, {x0 + w * part, y0 + 12 * k}, amber, 3 * k);
        return;
    }
    const int row = 20;
    for (int i = 0; i < h.clip; ++i)
        dl->AddCircleFilled({x0 + (float(i % row) * 13 + 6) * k, y0 + (float(i / row) * 14 + 6) * k}, 4.5f * k, i < h.loaded ? amber : shade, 10);
}

bool Active() { return g_active; }
void Refill() { for (auto& gun : g_guns) gun.gun.Refill(); }

std::string Describe() {
    if (g_data.guns.empty()) return "gunner: no data";
    if (g.gun < 0) return std::format("gunner: {} guns, none in hand, {} shots flying", g_data.guns.size(), g_shots.size());
    const auto& gun = g_guns[size_t(g.gun)];
    static constexpr const char* names[] = {"standing", "dive", "prone", "roll", "get up"};
    const auto v = arena2d::NpcVelocityApplied(g.player);
    return std::format("gunner: {} {}/{} {} role {} t {:.2f} seen {} driving {} safe {} yield {:.1f} waiting {} broken {} speed {:.1f} shoulder {:.2f} {:.2f} {:.2f} x {:.2f} zoom {:.2f} recoil {:.1f} {:+.1f} rate {:.2f}", gun.gun.spec().key, gun.gun.loaded(),
                       gun.gun.spec().clip, names[size_t(gun.body.stance())], g.role, g.t, g.seen, g.driving, g.safe, g.yield, g.wait.on(), g.broken,
                       v ? std::hypot(v->x, v->z) : 0.f, g_shoulder.x, g_shoulder.y, g_shoulder.z, g_free, g_zoom, gun.climb(), gun.drift(), g.rate);
}

void Inject(const std::string& input, float seconds) {
    if (input == "switch") { ++g_switches; return; }
    if (input == "refill") { Refill(); return; }
    if (input == "norepeat") { g_noRepeat = !g_noRepeat; log::Info("gunner: no repeat {}", g_noRepeat); return; }
    if (input == "foes") {
        const auto me = game::Position(g.player);
        for (const auto& e : game::chars::All())
            if (const float d = me ? std::hypot(e.pos.x - me->x, e.pos.z - me->z) : 0.f; !e.player && d < 40)
                log::Info("gunner: near: npc {} at {:.1f} m, hp {}/{}, {:.1f} m tall, {:.1f} m wide, {}", e.npcParam, d, e.hp, e.maxHp, Tall(e), Wide(e), Enemy(e) ? "can be hurt" : "is spared");
        return;
    }
    if (input.starts_with("equip:")) {
        for (const auto& d : g_data.guns)
            if (d.spec.key == input.substr(6)) log::Info("gunner: {}", mhw_weapon::EquipWeapon(d.weapon, d.spec.name, d.trigger));
        return;
    }
    if (input.starts_with("combo:")) {
        std::stringstream list(input.substr(6));
        for (std::string item; std::getline(list, item, ',');) {
            const auto at = item.find('@'), len = item.find(':');
            if (at == std::string::npos) continue;
            try {
                g_injected.push_back({item.substr(0, at), len == std::string::npos ? 0.12f : std::stof(item.substr(len + 1)), std::stof(item.substr(at + 1)) + 0.001f});
            } catch (const std::exception&) { log::Warn("gunner: bad combo part {}", item); }
        }
        return;
    }
    g_injected.push_back({input, seconds});
}

}  // namespace nbl::lab::gunner
