// Nightwatch guns (docs/NIGHTWATCH_GUNS.md): the rules of ammo, movement and shots (src/lab/gunner_rules.hpp), then the real controller
// (src/lab/gunner.cpp) on stubbed engine calls, with fixture data of its own or, given the project folder, the project's data too.
#include "game/ray.hpp"
#include "lab/gunner_rules.hpp"
#include "lab/gunner.hpp"
#include "lab/gunner_zoom.hpp"
#include <algorithm>
#pragma warning(disable : 4459)  // our `w` against names inside json.hpp
#include <nlohmann/json.hpp>
#include "game/singleton.hpp"
#include <windows.h>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <map>
#include <set>
#include <vector>
#include "game/camera.hpp"
#include "game/chars.hpp"
#include "game/layout.hpp"
#include "game/memory.hpp"
#include "lab/arena2d.hpp"
#include "lab/audio.hpp"
#include "lab/ground.hpp"
#include "lab/leveling.hpp"
#include "lab/mhw_weapon.hpp"
#include "platform/d3d12_overlay.hpp"
#include "platform/log.hpp"
using namespace nbl::lab::gunner_rules;
static int g_bad = 0, g_all = 0;
#define CHECK(x) do { ++g_all; if (!(x)) { std::printf("FAIL line %d: %s\n", __LINE__, #x); ++g_bad; } } while (0)
#include "lab/trident.hpp"
#include "lab/mc_fx.hpp"
namespace nbl::lab::mc_fx { int posed = 0; int crits = 0; void Posed(const std::string&, const game::Vec3&, const game::Vec3&, float) { ++posed; } void Emit(const std::string&, const game::Vec3&, const game::Vec3&) { ++crits; } }
// The trident flies 50 m/s, drops like the game's, always comes back, and a higher Loyalty is faster.
void Trident() {
    float took[4]{};
    for (int loyalty = 1; loyalty <= 3; ++loyalty) {
        auto t = trident::Throw({0, 1.65f, 0}, {0, 0, 1}, loyalty);
        for (int i = 0; i < 4; ++i) trident::Step(t, {0, 1.25f, 0});
        CHECK(t.phase == trident::Phase::Out && t.at.z > 9.8f && t.at.z < 10.f && t.at.y < 1.65f && t.at.y > 1.2f);   // 0.2 s: 9.85 m, 0.3 m lower
        trident::Struck(t);
        const float start = t.age;
        int n = 0;
        while (t.phase != trident::Phase::Home && ++n < 400) trident::Step(t, {0, 1.25f, 0});
        took[loyalty] = t.age - start;
        CHECK(t.phase == trident::Phase::Home && t.at.z == 0);
        std::printf("  trident, loyalty %d: back from 10 m in %.2f s\n", loyalty, took[loyalty]);
        auto s = trident::Throw({}, {0, 0, 1}, loyalty);
        trident::Stick(s, {0, 0, 3}); trident::Step(s, {});
        CHECK(s.phase == trident::Phase::Stuck && s.at.z == 3);
        for (n = 0; s.phase != trident::Phase::Home && ++n < 400;) trident::Step(s, {});
        CHECK(s.phase == trident::Phase::Home);
        auto lost = trident::Throw({}, {0, 1, 0}, loyalty);                       // into the sky, and the owner runs away
        for (n = 0; lost.phase != trident::Phase::Home && ++n < 400;) trident::Step(lost, {float(n) * 0.4f, 0, 0});
        CHECK(lost.phase == trident::Phase::Home);
    }
    CHECK(took[1] > took[2] && took[2] > took[3] && took[1] < 1.6f);
}
#include "lab/mc_sword.hpp"
void Chop() {
    using namespace mc_sword;
    CHECK(Swing(64030000) == Kind::Ground && Swing(64032505) == Kind::Ground && Swing(64032210) == Kind::Run && Swing(64033240) == Kind::Air && Swing(64030501) == Kind::None && Swing(64031071) == Kind::None && Swing(23030000) == Kind::None && Swing(0) == Kind::None);
    CHECK(Strength(1) == 1 && Factor(1) == 1 && std::fabs(Factor(Strength(.34f)) - .474f) < .02f && Factor(0) == .2f);
    Swinger s; int begun = 0; float t = 0; std::vector<float> got;
    for (int i = 0; i < 300; ++i) {                                 // pressed as fast as the clip allows (.34 s), then after a rest
        const float now = float(i) / 60; int anim = 64000000;
        if (now < 1.36f) { anim = 64030000 + 10 * (int(now / .34f) % 5); t = std::fmod(now, .34f); } else if (now > 3 && now < 4) { anim = 64030500; t = now - 3; } else t = now;
        if (s.Tick(1 / 60.f, anim, t)) { ++begun; got.push_back(s.strength); }
        if (now > 3 && now < 3.1f && s.kind != Kind::None) CHECK(s.sweeps());
    }
    CHECK(begun == 5 && got[0] == 1 && got[1] < .65f && got[1] > .5f && got[4] == 1 && !s.open);
    Swinger same; same.Tick(1, 64030000, .01f); for (int i = 0; i < 20; ++i) CHECK(!same.Tick(1 / 60.f, 64030000, .02f + float(i) / 60)); CHECK(same.Tick(1 / 60.f, 64030000, .01f));   // the same animation begun again
    CHECK(Swept(1.2f, 2.5f, 0, .4f) && !Swept(3, 2.5f, 0, .4f) && !Swept(1, 5, 0, .4f) && !Swept(1, 1, 3, .4f));
}
void Asking() {
    using namespace trident; const char* why = nullptr; const float dt = 1 / 60.f;
    auto run = [&](Button b, Now now, float seconds) { Ask a{b}; Act last = Act::None; for (float t = 0; t < seconds; t += dt) { last = Decide(a, now, dt, why); if (last != Act::Wait) break; } return last; };
    CHECK(run(Button::Strong, {}, 1) == Act::Event && run(Button::Mouse, {}, dt) == Act::Event && run(Button::Strong, {}, .1f) == Act::Wait);
    CHECK(run(Button::Strong, {true}, 1) == Act::Refuse && !std::strcmp(why, "it is still away"));
    CHECK(run(Button::Strong, {false, true}, 1) == Act::Refuse && run(Button::Strong, {false, false, true}, 1) == Act::Refuse);
    CHECK(run(Button::Strong, {false, false, false, true, 65030500}, 1) == Act::None);
    CHECK(run(Button::Strong, {false, false, false, false, 27100}, 2) == Act::Refuse && !std::strcmp(why, "dodging"));
    { Ask a{Button::Skill}; CHECK(Decide(a, {}, dt, why) == Act::Wait); CHECK(Decide(a, {false, false, false, false, 40070}, dt, why) == Act::Refuse); }
    { Ask a{Button::Strong}; Now n; n.anim = 65020000; Act act; do act = Decide(a, n, dt, why); while (act == Act::Wait); CHECK(act == Act::Event); do act = Decide(a, n, dt, why); while (act == Act::Wait); CHECK(act == Act::Bare); }
}
static bool Near(float a, float b, float e = 0.01f) { return std::fabs(a - b) <= e; }

static GunSpec Carbine() { GunSpec s; s.key = "nw_cinderhail"; s.automatic = true; s.clip = 40; s.interval = 1 / 9.f; s.recoil = 0.35f; s.spreadHip = 3; s.spreadAim = 0.6f; s.falloffFrom = 30; s.falloffTo = 60; s.falloffMin = 0.4f; return s; }
static GunSpec Scatter() { GunSpec s; s.key = "nw_gravebloom"; s.shells = true; s.clip = 6; s.pellets = 9; s.interval = 1 / 1.1f; return s; }
static GunSpec Lens() { GunSpec s; s.key = "nw_longvigil"; s.clip = 5; s.charge = 1.2f; s.chargeMin = 0.3f; s.damage = 100; s.interval = 0.6f; return s; }

struct Trip { float x = 0, z = 0, time = 0, safeFrom = -1, safeTo = -1; };
// runs a dive or roll until the body lies still
static Trip Run(Mover& m, MoveIn in, float dt) {
    Trip t;
    MoveOut o = m.Tick(in, dt);
    CHECK(o.dived || o.rolled);
    in.dodge = false;
    for (int i = 0; i < 2000 && !o.landed; ++i) {
        o = m.Tick(in, dt);
        t.x += o.vx * dt; t.z += o.vz * dt; t.time += dt;
        if (o.safe) { if (t.safeFrom < 0) t.safeFrom = t.time; t.safeTo = t.time; }
    }
    CHECK(o.landed && m.stance() == Stance::Prone);
    return t;
}
static Mover Lying(float yaw = 0) { Mover m; MoveIn in; in.dodge = true; in.yaw = yaw; Run(m, in, 1 / 60.f); return m; }

static void Dives() {
    for (const float dt : {1 / 30.f, 1 / 60.f, 1 / 144.f}) {
        struct Way { float x, z; char side; };                       // facing -Z: right is -X (left-handed, as the camera's right row)
        for (const Way w : {Way{0, -1, 'f'}, {0, 1, 'b'}, {-1, 0, 'r'}, {1, 0, 'l'}, {0, 0, 'b'}}) {
            Mover m; MoveIn in; in.x = w.x; in.z = w.z; in.dodge = true;
            const Trip t = Run(m, in, dt);
            const float ex = w.x * 4.5f, ez = w.x == 0 && w.z == 0 ? 4.5f : w.z * 4.5f;  // no direction: backwards
            CHECK(m.side() == w.side); CHECK(Near(t.x, ex) && Near(t.z, ez));
            CHECK(Near(t.time, 0.55f, dt + 0.001f));
            CHECK(t.safeFrom >= 0.049f && t.safeFrom <= 0.05f + dt && t.safeTo < 0.35f && t.safeTo >= 0.349f - dt);
        }
    }
    {   // a diagonal: the body turns so that the clip travels where the stick points, the distance stays
        Mover m; MoveIn in; in.x = 0.6f; in.z = -0.8f; in.dodge = true; in.yaw = 2;
        const Trip t = Run(m, in, 1 / 60.f);
        CHECK(Near(std::hypot(t.x, t.z), 4.5f) && Near(t.x, 2.7f) && Near(t.z, -3.6f));
        const float off = m.side() == 'f' ? 0 : m.side() == 'b' ? kPi : m.side() == 'l' ? -kPi / 2 : kPi / 2;
        CHECK(Near(Wrap(m.faceYaw() + off - YawOf(0.6f, -0.8f)), 0));
    }
    {   // walking towards the camera has turned the body round: the dive still goes back with the face to the front
        Mover m; MoveIn in; in.z = 1; in.yaw = kPi; in.front = 0; in.dodge = true;
        const Trip t = Run(m, in, 1 / 60.f);
        CHECK(m.side() == 'b' && Near(t.z, 4.5f) && Near(Wrap(m.faceYaw()), 0));
    }
    {   // the way back follows the facing
        Mover m; MoveIn in; in.dodge = true; in.yaw = kPi / 2;       // facing -X
        const Trip t = Run(m, in, 1 / 60.f);
        CHECK(Near(t.x, 4.5f) && Near(t.z, 0) && Near(Wrap(m.faceYaw() - kPi / 2), 0));
    }
    {   // from a sprint 1.3 x as far; aiming ends the sprint
        Mover m; MoveIn in; in.z = -1; in.sprint = true;
        const MoveOut o = m.Tick(in, 1 / 60.f);
        CHECK(m.sprinting() && Near(o.vz, -m.spec().sprint));
        in.dodge = true;
        CHECK(Near(Run(m, in, 1 / 60.f).z, -4.5f * 1.3f));
        Mover a; in.dodge = false; in.aim = true;
        CHECK(Near(a.Tick(in, 1 / 60.f).vz, -a.spec().run * 0.6f) && !a.sprinting());
        in.dodge = true;
        CHECK(Near(Run(a, in, 1 / 60.f).z, -4.5f));
    }
    {   // no stamina: no dive
        Mover m; MoveIn in; in.dodge = true; in.canDodge = false;
        CHECK(!m.Tick(in, 1 / 60.f).dived && m.stance() == Stance::Standing);
    }
}

static void Prone() {
    const float dt = 1 / 60.f;
    {
        Mover m = Lying();
        CHECK(Near(m.spreadFactor(), 0.4f) && Near(m.recoilFactor(), 0.5f) && m.canShoot());
        MoveIn in; in.x = 1; in.aim = true;
        for (int i = 0; i < 120; ++i) CHECK(Near(m.Tick(in, dt).vx, 1.2f));  // aiming: crawls on
        CHECK(m.stance() == Stance::Prone);
        in.aim = false;
        int n = 0;
        while (m.stance() == Stance::Prone && n < 100) { m.Tick(in, dt); ++n; }
        CHECK(n >= 15 && n <= 16);                                           // 0.25 s held gets up
        CHECK(m.stance() == Stance::GetUp && !m.canShoot());
        for (n = 0; m.stance() == Stance::GetUp && n < 100; ++n) CHECK(m.Tick(in, dt).vx == 0);
        CHECK(n >= 27 && n <= 28 && m.stance() == Stance::Standing);         // 0.45 s
        CHECK(m.spreadFactor() == 1 && m.recoilFactor() == 1);
    }
    {   // short taps never add up to a get-up; a jump gets up at once
        Mover m = Lying(); MoveIn in;
        for (int i = 0; i < 100; ++i) { in.x = i % 10 < 8 ? 1.f : 0.f; m.Tick(in, dt); }
        CHECK(m.stance() == Stance::Prone);
        in.jump = true; m.Tick(in, dt);
        CHECK(m.stance() == Stance::GetUp);
    }
    for (const float side : {-1.f, 1.f}) {                                   // second dodge = side roll
        Mover m = Lying(); MoveIn in; in.x = side; in.dodge = true;
        const Trip t = Run(m, in, dt);
        CHECK(m.side() == (side < 0 ? 'r' : 'l') && Near(t.x, side * m.spec().rollDistance) && Near(t.z, 0) && Near(t.time, 0.45f, dt + 0.001f));
        CHECK(t.safeFrom >= 0.049f && t.safeFrom <= 0.05f + dt && t.safeTo < 0.30f && t.safeTo > 0.27f);
    }
    {   // a dodge pressed late in the dive rolls right after it
        Mover m; MoveIn in; in.dodge = true; m.Tick(in, dt); in.dodge = false;
        for (int i = 0; i < 28; ++i) m.Tick(in, dt);
        in.dodge = true; m.Tick(in, dt); in.dodge = false;
        int n = 0;
        while (m.stance() != Stance::Roll && n < 30) { m.Tick(in, dt); ++n; }
        CHECK(m.stance() == Stance::Roll && n < 10);
    }
}

static void Ammo() {
    for (const float dt : {1 / 30.f, 1 / 60.f, 1 / 144.f}) {                 // 9 per second at any frame rate, 40 rounds
        Gun g(Carbine());
        int shots = 0; float t = 0; GunEvent e = GunEvent::None;
        while (e != GunEvent::Empty && t < 10) { e = g.Tick(true, false, true, dt); shots += e == GunEvent::Shot; t += dt; }
        CHECK(shots == 40 && g.loaded() == 0 && Near(t, 40 / 9.f, 2 * dt + 0.01f));
        CHECK(g.Tick(true, false, true, dt) == GunEvent::ReloadStart && g.reloading());  // the click, then the reload
        float r = 0;
        while (g.loaded() == 0 && r < 5) { CHECK(g.Tick(true, false, true, dt) != GunEvent::Shot); r += dt; }
        CHECK(Near(r, g.spec().reloadLoad, 2 * dt) && g.loaded() == 40);
    }
    const float dt = 1 / 60.f;
    {   // a pause does not save up shots
        Gun g(Carbine());
        g.Tick(true, false, true, dt);
        for (int i = 0; i < 300; ++i) g.Tick(false, false, true, dt);
        int n = 0;
        for (int i = 0; i < 6; ++i) n += g.Tick(true, false, true, dt) == GunEvent::Shot;
        CHECK(n == 1);
    }
    {   // magazine reload broken off by a dive: nothing loaded; full clip: no reload
        Gunner g(Carbine());
        CHECK(g.Tick({}, {false, true}, dt).gun == GunEvent::None);
        g.Tick({}, {}, dt);
        g.Tick({}, {true, false}, dt);
        CHECK(g.gun.loaded() == 39);
        g.Tick({}, {}, dt);
        CHECK(g.Tick({}, {false, true}, dt).gun == GunEvent::ReloadStart && g.Role({}, false) == "reload_mag");
        MoveIn d; d.dodge = true;
        g.Tick(d, {}, dt);
        CHECK(!g.gun.reloading() && g.gun.loaded() == 39 && g.Role({}, false) == "dive_b");
        for (int i = 0; i < 20; ++i) CHECK(g.Tick({}, {true, false}, dt).gun == GunEvent::None);  // no shots in the air
    }
    {   // shell by shell: 2 fired, 1 loaded, then a shot breaks it off and keeps what is in
        Gun g(Scatter());
        for (int n = 0; n < 2;) n += g.Tick(true, false, true, dt) == GunEvent::Shot;
        while (g.loaded() != 4) for (int i = 0; i < 80 && g.loaded() != 4; ++i) g.Tick(i % 2 == 0, false, true, dt);
        for (int i = 0; i < 80; ++i) g.Tick(false, false, true, dt);
        CHECK(g.loaded() == 4 && g.Tick(false, true, true, dt) == GunEvent::ReloadStart);
        std::set<std::string> roles;
        int shells = 0;
        while (g.loaded() < 5) { roles.insert(g.reloadRole()); shells += g.Tick(false, false, true, dt) == GunEvent::ShellLoaded; }
        CHECK(shells == 1 && roles.contains("reload_shell_in") && roles.contains("reload_shell_one"));
        for (int i = 0; i < 10; ++i) g.Tick(false, false, true, dt);       // half way through the sixth
        CHECK(g.Tick(true, false, true, dt) == GunEvent::Shot && g.loaded() == 4 && !g.reloading());
        for (int i = 0; i < 60; ++i) g.Tick(false, false, true, dt);
        CHECK(g.Tick(false, true, true, dt) == GunEvent::ReloadStart);     // left alone it fills up and closes
        float t = 0; GunEvent e = GunEvent::None;
        while (e != GunEvent::ReloadEnd && t < 10) { e = g.Tick(false, false, true, dt); t += dt; if (g.loaded() == 6) roles.insert(g.reloadRole()); }
        CHECK(g.loaded() == 6 && roles.contains("reload_shell_out") && Near(t, 0.4f + 2 * 0.5f + 0.35f, 3 * dt));
    }
    {   // charge: nothing leaves while held, the release fires; half a charge hurts less
        Gun g(Lens());
        CHECK(g.Tick(true, false, true, dt) == GunEvent::ChargeStart && g.charging());
        for (int i = 0; i < 200; ++i) CHECK(g.Tick(true, false, true, dt) == GunEvent::None);
        CHECK(g.charge() == 1 && g.loaded() == 5);
        CHECK(g.Tick(false, false, true, dt) == GunEvent::Shot && g.loaded() == 4 && Near(g.ShotDamage(), 100));
        for (int i = 0; i < 60; ++i) g.Tick(false, false, true, dt);
        g.Tick(true, false, true, dt);
        for (int i = 0; i < 35; ++i) g.Tick(true, false, true, dt);
        CHECK(g.Tick(false, false, true, dt) == GunEvent::Shot && Near(g.lastCharge(), 0.5f, 0.02f) && Near(g.ShotDamage(), 47.5f, 2));
        for (int i = 0; i < 60; ++i) g.Tick(false, false, true, dt);
        g.Tick(true, false, true, dt);
        CHECK(g.Tick(true, false, false, dt) == GunEvent::None && !g.charging() && g.loaded() == 3);  // dive: dropped, not fired
        CHECK(g.Tick(false, false, true, dt) == GunEvent::None && g.loaded() == 3);
    }
    { Gun g(Carbine()); g.Tick(true, false, true, dt); g.Refill(); CHECK(g.loaded() == 40); }
}

static void Release() {   // weapon swap: nothing goes on, whatever was running
    const float dt = 1 / 60.f;
    for (int kind = 0; kind < 4; ++kind) {
        Gunner g(kind == 3 ? Lens() : Carbine());
        MoveIn in;
        if (kind < 2) { in.dodge = true; in.z = -1; g.Tick(in, {}, dt); in.dodge = false; for (int i = 0; i < (kind ? 60 : 10); ++i) g.Tick({}, {}, dt); }
        if (kind == 0) CHECK(g.body.stance() == Stance::Dive);
        if (kind == 1) CHECK(g.body.stance() == Stance::Prone);
        if (kind == 2) { g.Tick({}, {true, false}, dt); g.Tick({}, {}, dt); g.Tick({}, {false, true}, dt); CHECK(g.gun.reloading() && g.climb() > 0); }
        if (kind == 3) { g.Tick({}, {true, false}, dt); CHECK(g.gun.charging()); }
        const int loaded = g.gun.loaded();
        g.Release();
        CHECK(g.body.stance() == Stance::Standing && !g.gun.reloading() && !g.gun.charging() && g.climb() == 0 && g.gun.loaded() == loaded);
        const Frame f = g.Tick({}, {}, dt);
        CHECK(f.move.vx == 0 && f.move.vz == 0 && !f.move.safe && f.gun == GunEvent::None && g.Role({}, false) == "idle");
    }
}

static void Shots() {
    const float dt = 1 / 60.f;
    {
        Gunner g(Carbine());
        CHECK(Near(g.spread(false), 3) && Near(g.spread(true), 0.6f));
        g.Tick({}, {true, false}, dt);
        const float standing = g.climb();
        CHECK(Near(standing, 0.35f) && g.ShotRole() == "fire_auto");
        for (int i = 0; i < 60; ++i) g.Tick({}, {}, dt);
        CHECK(g.climb() == 0);
        MoveIn d; d.dodge = true; g.Tick(d, {}, dt);
        for (int i = 0; i < 60; ++i) g.Tick({}, {}, dt);
        CHECK(Near(g.spread(false), 1.2f) && Near(g.spread(true), 0.24f));
        g.Tick({}, {true, false}, dt);
        CHECK(Near(g.climb(), standing / 2) && g.ShotRole() == "prone_fire");
        for (int i = 0; i < 600; ++i) { g.Tick({}, {true, false}, dt); CHECK(g.climb() <= g.gun.spec().recoilMax); }
    }
    {   // automatic fire climbs shot by shot
        Gunner g(Carbine());
        for (int i = 0; i < 62; ++i) g.Tick({}, {true, false}, dt);
        CHECK(g.climb() > 9 * 0.35f - 0.01f);
    }
    {   // the walk clip fits the facing
        Gunner g(Carbine()); MoveIn in; in.x = 1;
        CHECK(g.Role(in, true) == "walk_l"); in.x = -1; CHECK(g.Role(in, true) == "walk_r");
        for (const auto& [fx, fz, rx, rz] : {std::array{0.68f, -0.73f, -0.73f, -0.68f}, {1.f, 0.05f, 0.05f, -1.f}, {0.21f, -0.98f, -0.98f, -0.21f}, {0.87f, 0.5f, 0.5f, -0.87f}}) {  // forward and right rows logged from the game's camera
            const float yaw = YawOf(fx, fz);
            const auto [x, z] = StickWay(yaw, 0, 1); CHECK(Near(x, rx, 0.03f) && Near(z, rz, 0.03f));
            const auto [u, v] = StickWay(yaw, 1, 0); CHECK(Near(u, fx, 0.03f) && Near(v, fz, 0.03f));
            const V3 a = Aside({fx, 0, fz}, 90); CHECK(Near(a.x, rx, 0.03f) && Near(a.z, rz, 0.03f));
        }
        in.x = 0; in.z = -1; CHECK(g.Role(in, true) == "walk_f"); in.z = 1; CHECK(g.Role(in, true) == "walk_b");
        CHECK(g.Role({}, true) == "aim" && Gunner(Scatter()).ShotRole() == "fire_heavy");
    }
    Random r; float widest = 0; V3 sum;
    for (int i = 0; i < 4000; ++i) {
        const V3 v = InCone({0, 0, -1}, 5, r);
        widest = std::max(widest, std::acos(std::min(1.f, -v.z)) * 180 / kPi);
        sum = sum + v;
    }
    CHECK(widest <= 5.01f && widest > 4.8f && Near(sum.x / 4000, 0) && Near(sum.y / 4000, 0));
    CHECK(Near(Raise({0, 0, -1}, 10).y, std::sin(10 * kPi / 180)) && Near(Length(Raise({1, 1, 0}, 3)), 1));
    const GunSpec c = Carbine();
    CHECK(Falloff(c, 30) == 1 && Near(Falloff(c, 45), 0.7f) && Near(Falloff(c, 90), 0.4f) && Falloff(Lens(), 500) == 1);
    CHECK(BlastShare(1, 3) == 1 && Near(BlastShare(3, 3), 0.5f) && BlastShare(3.1f, 3) == 0);
    for (const float y : {-3.f, 0.f, 2.f}) {   // the canister comes down where it was aimed
        const V3 to{12, y, -9}; const V3 v = Lob({0, 1.3f, 0}, to, 22, 14) * 22;
        const float t = 15 / std::hypot(v.x, v.z);
        CHECK(Near(1.3f + v.y * t - 7 * t * t, y, 0.05f) && Near(v.x * t, 12, 0.05f));
    }
    CHECK(Near(Lob({0, 0, 0}, {500, 0, 0}, 22, 14).y, std::sin(kPi / 4)));
    CHECK(Near(HitBody({0, 1.3f, 0}, {0, 1.3f, -10}, {0, 0, -5}, 1.8f, 0.5f), 0.45f));
    CHECK(HitBody({0, 1.3f, 0}, {0, 8, -10}, {0, 0, -5}, 1.8f, 0.5f) < 0 && HitBody({0, 1.3f, 0}, {0, 8, -10}, {0, 0, -5}, 6, 0.5f) > 0);
    CHECK(HitBody({0, 5, -5}, {0, -5, -5}, {0, 0, -5}, 1.8f, 0.5f) > 0.26f && HitBody({0, 1, -5}, {0, 1, -6}, {0, 0, -5}, 1.8f, 0.5f) == 0);
    CHECK(HitBody({0, 1, 0}, {0, 1, 10}, {0, 0, -5}, 1.8f, 0.5f) < 0);
}

static void Waits() {
    NativeWait w;
    CHECK(!w.Tick(5, 0, 1, 0.1f));
    w.Start(100);                                                   // knocked down (1 s), then getting up (1 s), then idle
    float t = 0; bool on = true;
    for (; t < 0.9f; t += 0.05f) on = on && w.Tick(100, t, 1, 0.05f);
    CHECK(on);
    for (t = 0; t < 0.9f; t += 0.05f) on = on && w.Tick(101, t, 1, 0.05f);
    CHECK(on && !w.Tick(101, 0.97f, 1, 0.05f));
    w.Start(7);                                                     // a loop is idle or walking: over after its first round
    int n = 0;
    for (t = 0; w.on() && n < 200; ++n) { t += 0.05f; if (t > 0.9f) t = 0; w.Tick(7, t, 1, 0.05f); }
    CHECK(n > 10 && n < 25);
    w.Start(50080); w.Tick(50080, 1, 2, 0.05f); w.Tick(12000000, 0.1f, 3, 0.15f);   // an item, then standing with the weapon: over at once
    CHECK(!w.Tick(12000000, 0.3f, 3, 0.15f));
}

// ---- the guns of docs/GUNS_V2.md ----------------------------------------------------------------------------------------------
static GunSpec Of(Action a, int clip, float rate) { GunSpec s; s.action = a; s.automatic = a == Action::Auto || a == Action::Belt; s.clip = clip; s.interval = 1 / rate; return s; }
static void Actions() {
    const float dt = 1 / 60.f;
    for (const Action a : {Action::Semi, Action::Bolt, Action::Pump, Action::Break, Action::Revolver, Action::Rocket}) {   // held: one shot. Not one more.
        Gun g(Of(a, 5, 2));
        int n = 0, cycles = 0;
        for (int i = 0; i < 300; ++i) { const auto e = g.Tick(true, false, true, dt); n += e == GunEvent::Shot; cycles += e == GunEvent::Cycled; }
        CHECK(n == 1 && g.loaded() == 4);
        CHECK(cycles == (a == Action::Bolt || a == Action::Pump));                   // the bolt is worked once, a third of the way to the next shot
    }
    for (const float step : {1 / 30.f, 1 / 60.f, 1 / 144.f}) {                       // 9 per second: every one of 8 clicks per second shoots
        Gun g(Of(Action::Semi, 15, 9));
        int n = 0; float t = 0, next = 0; bool down = false;
        while (t < 1.49f) { if (t >= next) { down = true; next += 0.125f; } else if (t > next - 0.08f) down = false; n += g.Tick(down, false, true, step) == GunEvent::Shot; t += step; }
        CHECK(n == 12);
    }
    {   // a click a little too early waits for the bolt; one much too early is lost
        for (const float early : {0.1f, 0.4f}) {
            Gun g(Of(Action::Bolt, 5, 1));
            g.Tick(true, false, true, dt);
            int n = 0;
            for (float t = 0; t < 1.5f; t += dt) n += g.Tick(t > 1 - early && t < 1 - early + 0.05f, false, true, dt) == GunEvent::Shot;
            CHECK(n == (early < 0.2f));
        }
    }
    {   // the last round, a click on the empty chamber, then the reload; no reload by itself while the trigger is still held
        Gun g(Of(Action::Break, 2, 5));
        int n = 0;
        for (int i = 0; i < 40; ++i) n += g.Tick(i % 20 < 3, false, true, dt) == GunEvent::Shot;
        CHECK(n == 2 && g.loaded() == 0 && !g.reloading());
        CHECK(g.Tick(true, false, true, dt) == GunEvent::Empty && g.Tick(true, false, true, dt) == GunEvent::ReloadStart);
    }
    {   // magazine: a pull right after the start shoots what is in, later the reload goes on; a dive breaks it off either way
        GunSpec s = Of(Action::Auto, 30, 10); s.reloadLoad = 1.5f; s.reloadFree = 2.1f;
        for (const float at : {0.3f, 0.9f}) {
            Gun g(s);
            g.Tick(true, false, true, dt); for (int i = 0; i < 20; ++i) g.Tick(false, false, true, dt);
            CHECK(g.Tick(false, true, true, dt) == GunEvent::ReloadStart);
            for (float t = 0; t < at; t += dt) g.Tick(false, false, true, dt);
            CHECK((g.Tick(true, false, true, dt) == GunEvent::Shot) == (at < 0.5f));
            CHECK(g.loaded() == (at < 0.5f ? 28 : 29) && g.reloading() == (at > 0.5f));
            g.Tick(false, false, false, dt);
            CHECK(!g.reloading() && g.loaded() < 30);
        }
    }
    {   // a gun without an action (data of the first version) repeats while held, as it always did
        Gun g(Scatter()); int n = 0;
        for (int i = 0; i < 180; ++i) n += g.Tick(true, false, true, dt) == GunEvent::Shot;
        CHECK(n == 4);
    }
}
static void Handling() {
    const float dt = 1 / 60.f;
    {   // recoil: the same pattern every time, up and sideways; half of it lying down; it comes back
        GunSpec s = Of(Action::Belt, 100, 12); s.recoil = 0.5f; s.recoilSide = 0.3f; s.recoilMax = 7; s.recoilReturn = 9; s.spreadAim = 1.4f; s.spreadProne = 0.25f;
        float up[2]{}, side[2]{};
        for (int k = 0; k < 2; ++k) { Gunner g(s); for (int i = 0; i < 90; ++i) { g.Tick({}, {true, false}, dt); up[k] = std::max(up[k], g.climb()); side[k] = std::max(side[k], std::fabs(g.drift())); CHECK(g.climb() <= 7 && std::fabs(g.drift()) <= 4.2f); } }
        { Gunner h(s); h.Tick({}, {true, false}, dt); CHECK(h.shotFrom().first == 0 && h.climb() > 0); }   // the first round goes where the marks were
        CHECK(up[0] > 4 && up[0] == up[1] && side[0] > 0.2f && side[0] == side[1]);
        Gunner g(s); MoveIn d; d.dodge = true; g.Tick(d, {}, dt); for (int i = 0; i < 60; ++i) g.Tick({}, {}, dt);
        CHECK(g.spread(true) == 0.25f && Near(g.spread(false), 3 * 0.4f));
        float low = 0; for (int i = 0; i < 90; ++i) { g.Tick({}, {true, false}, dt); low = std::max(low, g.climb()); }
        CHECK(low < up[0] * 0.6f);
        for (int i = 0; i < 90; ++i) g.Tick({}, {}, dt);
        CHECK(g.climb() == 0 && g.drift() == 0);
        s.pattern = {{2.f, 0.f}, {-2.f, 0.f}}; Gunner own(s); own.Tick({}, {true, false}, dt); CHECK(own.climb() == 0 && Near(own.drift(), 0.6f));
    }
    {   // walking speed while aiming is the gun's own
        GunSpec s = Of(Action::Auto, 32, 14); s.aimSpeed = 1; MoveIn in; in.z = -1; in.aim = true;
        CHECK(Near(Gunner(s).Tick(in, {}, dt).move.vz, -5) && Near(Gunner(Carbine()).Tick(in, {}, dt).move.vz, -3));
    }
    {   // the scope: only while aiming with the gun at the shoulder
        GunSpec s = Of(Action::Bolt, 5, 0.8f); s.zoom = 4; Gunner g(s);
        CHECK(g.zoom(true) == 4 && g.zoom(false) == 1);
        g.Tick({}, {true, false}, dt); CHECK(g.zoom(true) == 4);
        for (int i = 0; i < 90; ++i) g.Tick({}, {}, dt);
        g.Tick({}, {false, true}, dt); CHECK(g.gun.reloading() && g.zoom(true) == 1);
        MoveIn d; d.dodge = true; g.Tick(d, {}, dt); CHECK(g.zoom(true) == 1);
        for (int i = 0; i < 60; ++i) g.Tick({}, {}, dt);
        CHECK(g.zoom(true) == 4 && g.ShotRole() == "prone_bolt");
    }
    {   // clips: which, how long, and what an older build plays instead
        const std::pair<Action, const char*> shots[] = {{Action::Semi, "fire_heavy"}, {Action::Auto, "fire_auto"}, {Action::Bolt, "fire_bolt"}, {Action::Pump, "fire_pump"},
            {Action::Break, "fire_heavy"}, {Action::Revolver, "fire_revolver"}, {Action::Belt, "fire_auto"}, {Action::Rocket, "fire_heavy"}};
        for (const auto& [a, role] : shots) CHECK(Gunner(Of(a, 5, 10)).ShotRole() == role);
        CHECK(Gunner(Of(Action::Auto, 12, 3.5f)).ShotRole() == "fire_heavy");            // too slow for a loop of three kicks
        Gunner g(Of(Action::Auto, 32, 14)); CHECK(Near(g.Seconds("fire_auto"), 3 / 14.f) && g.Seconds("idle") == 0 && Gunner(Carbine()).Seconds("reload_mag") == 0);
        GunSpec s = Of(Action::Break, 2, 5); s.reloadClip = "reload_break"; s.reloadFree = 2.2f; Gunner b(s);
        b.Tick({}, {true, false}, dt); for (int i = 0; i < 30; ++i) b.Tick({}, {}, dt);
        b.Tick({}, {false, true}, dt); CHECK(b.Role({}, false) == "reload_break" && Near(b.Seconds("reload_break"), 2.2f));
        CHECK(std::string(Fallback("fire_bolt")) == "fire_heavy" && std::string(Fallback("reload_belt")) == "reload_mag" && std::string(Fallback("prone_reload")) == "prone_idle" && !*Fallback("idle"));
    }
    {   // homing: at most so many degrees, always the same speed, and it arrives; what lies behind is not chased
        V3 at{0, 1, 0}, vel{0, 0, -45}; const V3 to{8, 1, -40}; float nearest = 99;
        for (int i = 0; i < 90; ++i) { const V3 old = vel; vel = Home(vel, at, to, 35 * dt); CHECK(Near(Length(vel), 45, 0.01f)); CHECK(std::acos(std::min(1.f, (vel.x * old.x + vel.y * old.y + vel.z * old.z) / 2025)) * 180 / kPi < 35 * dt + 0.05f); at = at + vel * dt; nearest = std::min(nearest, Length(to - at)); }
        CHECK(nearest < 0.6f);
        const V3 away = Home({0, 0, -45}, {}, {0, 0, 10}, 5); CHECK(away.z == -45 && away.x == 0);
    }
    CHECK(Near(Aside({0, 0, -1}, 90).x, -1) && Near(Aside({0, 0.5f, -1}, 10).y, 0.5f));                                          // right of -Z is -X
    {   // the lens: narrower while asked, the game's own comes back by itself, and it never adds up
        namespace z = nbl::lab::gunner_zoom; z::Lens l; float fov = 0.84f;
        CHECK(Near(std::tan(z::Narrow(0.84f, 4) / 2) * 4, std::tan(0.42f), 1e-4f));
        for (int i = 0; i < 100; ++i) { if (const auto f = l.Before(7, fov)) fov = *f; CHECK(Near(fov, 0.84f, 1e-6f)); if (const auto f = l.After(7, fov, true, 4)) fov = *f; CHECK(Near(fov, z::Narrow(0.84f, 4), 1e-6f)); }
        if (const auto f = l.Before(7, fov)) fov = *f;
        CHECK(fov == 0.84f && !l.After(7, fov, true, 1) && !l.After(7, fov, false, 4) && !l.Before(7, fov));
        if (const auto f = l.After(7, fov, true, 4)) fov = *f;
        fov = 0.7f; CHECK(!l.Before(7, fov));                                                                                      // the game wrote a new one: that one counts
        z::Set(4); CHECK(z::Power() == 4 && z::Power(z::Now() + 301) == 1); z::Set(1); CHECK(z::Power() == 1);
    }
}

// ---- the controller on a stubbed engine ---------------------------------------------------------------------------------------
namespace {
struct World {
    uint64_t locked = 0;
    alignas(16) unsigned char body[0x700]{}, data[0x400]{};
    nbl::game::Vec3 pos{}; float yaw = 0;
    int hp = 1000, stamina = 100;
    int anim = 0; float animT = 0, animLen = 2;       // what plays
    int request = -1;
    bool known = true;                                // the clips are installed
    std::optional<nbl::game::Vec3> velocity;
    std::vector<nbl::game::chars::Info> foes;
    bool trail = false;
    bool shoulder = false;                            // the screen shows the gun where the ground is looked for
    float ledge = 0;                                  // height of a wall one metre before the gunner
    bool menu = false;                                // one of the game's own menus is open
    bool flat = false, gone = false;                  // in a 2D arena; the game has no player pointer just now
    std::optional<uint16_t> pad;                      // buttons of a gamepad
    uint8_t rt = 0, lt = 0; std::set<int> effects;   // triggers; rows on the player
    bool alias = true;                                // the graph answers our throw events
    std::map<uintptr_t, int> foeHp;
    std::vector<int> pressed; std::vector<int> played;
    std::vector<int> held;                            // grips asked for
    std::vector<std::wstring> heard;                  // sounds
    float rate = 1; int level = 15; bool hunter = false;
    uintptr_t player() { return reinterpret_cast<uintptr_t>(body); }
    void Slot(int slot, int32_t weapon) { std::memcpy(data + 0x310 + slot * 8, &weapon, 4); }
    void Active(int32_t slot) { std::memcpy(data + 0x278, &slot, 4); }
    int32_t ActiveSlot() { int32_t v; std::memcpy(&v, data + 0x278, 4); return v; }
} w;
unsigned char g_levelData[0x100];
nbl::game::Camera g_cam;
std::wstring g_root;
int kClip(const char* role);
}
namespace nbl::game {
uintptr_t ModuleBase() { return 0; }
bool IsPlausiblePointer(uintptr_t p) { return p > 0x10000; }
bool SafeCopy(void* d, const void* s, size_t n) { if (reinterpret_cast<uintptr_t>(s) < 0x10000000) return false; std::memcpy(d, s, n); return true; }
Layout& L() { static Layout l; return l; }
uint64_t Handle(uintptr_t c) { return c; }
uint64_t LockedOn(uintptr_t) { return w.locked; }
std::optional<Vec3> LockPoint(uintptr_t) { return std::nullopt; }
bool GuardedCall(void (*)(void*), void*, uint32_t*, uintptr_t*) { return false; }
namespace singletons { uintptr_t Instance(const std::string&) { return 0; } }
uintptr_t MainPlayer() { return w.gone ? 0 : w.player(); }
bool NativeMenuOpen() { return w.menu; }
std::optional<AnimState> CurrentAnimation(uintptr_t) { return AnimState{w.anim, w.animT, w.animLen, -1}; }
bool RequestAnimation(uintptr_t, int32_t id) { w.request = id; w.played.push_back(id); return true; }
bool SetAnimationSpeed(uintptr_t, float speed, float expected) { if (std::fabs(w.rate - expected) > 1e-3f) return false; w.rate = speed; return true; }
std::optional<std::array<int32_t, 2>> Hp(uintptr_t c) { if (c == w.player()) return std::array<int32_t, 2>{w.hp, 1000}; return std::array<int32_t, 2>{w.foeHp[c], 100000}; }
bool SetHp(uintptr_t c, int32_t hp) { if (c == w.player()) w.hp = hp; else { w.foeHp[c] = hp; for (auto& f : w.foes) if (f.chr == c) f.hp = hp; } return true; }
std::optional<std::array<int32_t, 2>> Stamina(uintptr_t) { return std::array<int32_t, 2>{w.stamina, 100}; }
bool SetStamina(uintptr_t, int32_t v) { w.stamina = v; return true; }
std::optional<Vec3> Position(uintptr_t) { return w.pos; }
std::optional<float> Yaw(uintptr_t) { return w.yaw; }
bool SetYaw(uintptr_t, float y) { w.yaw = y; return true; }
std::optional<uint32_t> DebugFlags(uintptr_t) { return std::nullopt; }
bool SetDebugFlags(uintptr_t, uint32_t, uint32_t) { return false; }
bool ApplySpEffect(uintptr_t, int32_t id) { w.effects.insert(id); return true; }
bool RemoveSpEffect(uintptr_t, int32_t id) { w.effects.erase(id); return true; }
namespace ray { bool Calibrate(const Vec3&, bool) { return w.ledge > 0; }
std::optional<Hit> Cast(const Vec3& a, const Vec3& b) {  // a wall of w.ledge metres one metre before the gunner
    if (w.ledge <= 0 || (a.z + 1) * (b.z + 1) >= 0) return std::nullopt;
    const float k = (a.z + 1) / (a.z - b.z);
    if (a.y + (b.y - a.y) * k > w.ledge) return std::nullopt;
    Hit h{}; h.distance = k * std::sqrt((b.x - a.x) * (b.x - a.x) + (b.y - a.y) * (b.y - a.y) + (b.z - a.z) * (b.z - a.z)); return h;
}
 const std::vector<uint32_t>& Filters() { static const std::vector<uint32_t> none; return none; } }
std::optional<Camera> MainCamera(const Vec3*) {
    if (w.trail) {  // squeezed: 0.3 m behind the gunner, dragged along by every step
        const float x = w.pos.x - g_cam.position.x, z = w.pos.z - g_cam.position.z, n = std::max(0.001f, std::hypot(x, z));
        g_cam.forward = {x / n, 0, z / n}; g_cam.position = {w.pos.x - x / n * 0.3f, w.pos.y + 1.8f, w.pos.z - z / n * 0.3f}; return g_cam;
    }
    g_cam.position = {w.pos.x, w.pos.y + 1.8f, w.pos.z + 3}; return g_cam; }
std::optional<Projected> Project(const Camera&, const Vec3&, float, float) { return Projected{1, 1, 1}; }
namespace chars { std::vector<Info> All() { return w.foes; } int Discover(std::string*) { return 1; } }
}
namespace nbl::lab {
namespace arena2d {
void SetCameraShift(float, float, float) {}
bool Busy() { return w.flat; }
bool InstallHooks(std::string&) { return true; }
void SetNpcVelocity(uintptr_t, const std::optional<game::Vec3>& v) { w.velocity = v; }
std::optional<game::Vec3> NpcVelocityApplied(uintptr_t) { return w.velocity; }
bool ReadPad(Pad& p) { if (!w.pad) return false; p = {}; p.buttons = *w.pad; p.rightTrigger = w.rt; p.leftTrigger = w.lt; return true; }
bool InjectPad(uint16_t b, int, bool) { w.pressed.push_back(b); return true; }
bool PressKey(uint16_t, int) { return true; }
}
namespace audio { int PlayVoice(const std::wstring& f, float, float, bool, bool) { w.heard.push_back(f); return 1; } void StopVoice(int) {} }
namespace ground { std::optional<float> Height(float, float top, float, float) { return w.shoulder ? std::optional(top - 0.3f) : std::nullopt; } }
namespace leveling { uintptr_t PlayerGameData() { std::memcpy(g_levelData + 0x68, &w.level, 4); return reinterpret_cast<uintptr_t>(g_levelData); } }
namespace mhw_weapon { bool HoldStyle(uintptr_t, int32_t want) { w.held.push_back(want); return true; } bool Active() { return w.hunter; } std::string EquipWeapon(int32_t, const std::string&, int32_t) { return {}; } }
}
static std::vector<std::string> g_logged;                  // the shots, as the log tells them
namespace nbl::platform {
namespace overlay { void* BossFont() { return nullptr; } Texture GetTexture(const std::wstring&) { return {1, 128, 128}; } Texture WhiteTexture() { return {2, 2, 2}; } void PreloadTextures(std::vector<std::wstring>) {} void AppendWorld(WorldFrame) {} }
namespace log { void Write(std::string_view level, std::string_view m) { if (m.find(" shot, ") != m.npos) g_logged.emplace_back(m); if (level == "WARN ") std::printf("  warn: %.*s\n", int(m.size()), m.data()); } }
}
namespace {
constexpr int kGun = 92610000, kScatter = 92620000, kMortar = 92640000, kSword = 1000000, kRelease = 700921;
const char* const kRoles[] = {"idle", "aim", "walk_f", "walk_b", "walk_l", "walk_r", "fire_auto", "fire_heavy", "reload_mag", "reload_shell_in", "reload_shell_one", "reload_shell_out",
    "charge_loop", "dive_f", "dive_b", "dive_l", "dive_r", "prone_idle", "prone_fire", "prone_crawl", "prone_roll_l", "prone_roll_r", "prone_up", "throw_beacon"};
int kClip(const char* role) { for (int i = 0; i < int(std::size(kRoles)); ++i) if (!std::strcmp(kRoles[i], role)) return 860010 + i * 10; return -1; }
bool Loop(int id) { if (id < 860010) return false; const int i = (id - 860010) / 10; return i < 7 || i == 10 || i == 12 || i == 17 || i == 18 || i == 19; }

void Fixture(const std::filesystem::path& root) {        // the shapes of tools/nightwatch/data/make_ids.py and make_weapons.py
    std::filesystem::create_directories(root / "data/weapons");
    std::ofstream ids(root / "data/nightwatch_ids.json");
    ids << R"({"weapons":{"nw_cinderhail":{"weapon":92610000,"trigger":1},"nw_gravebloom":{"weapon":92620000},"nw_longvigil":{"weapon":92630000},"nw_kilnmouth":{"weapon":92640000},"ar_bolt":{"weapon":93010000},"ar_rocket":{"weapon":93020000},"ar_pistol":{"weapon":93030000},"ar_broken":{"weapon":93040000}},"effects":{},"clips":{)";
    for (const char* r : kRoles) ids << (r == kRoles[0] ? "" : ",") << '"' << r << "\":" << kClip(r);
    ids << "}}";
    const char* tail = R"("level_curve":[0.5,1.0],"upgrade_factor":[1.0,1.21]})";
    std::ofstream(root / "data/weapons/nw_cinderhail.json") << R"({"name":"Cinderhail","automatic":true,"clip":40,"rate":9,"damage":100,"spread_hip":0,"spread_aim":0,"recoil":0,"speed":170,"range":70,"falloff":{"start":30,"end":60,"min":0.45},"charge":null,"reload":{"style":"magazine","loaded":1.45,"free":2.0},)" << tail;
    std::ofstream(root / "data/weapons/nw_gravebloom.json") << R"({"name":"Gravebloom","clip":6,"rate":1.1,"pellets":9,"damage":10,"reload":{"style":"shells","shell_in":0.4,"shell_one":0.5,"shell_out":0.35},)" << tail;
    std::ofstream(root / "data/weapons/nw_kilnmouth.json") << R"({"name":"Kilnmouth","clip":4,"rate":1.1,"damage":1000,"spread_hip":0,"spread_aim":0,"recoil":0,"speed":22,"range":40,"gravity":12,"blast":3,"push_back":1.2,"reload":{"style":"magazine","loaded":1.9,"free":2.6},)" << tail;
    std::ofstream(root / "data/weapons/ar_bolt.json") << R"({"name":"Bolt","action":"bolt","clip":5,"rate":0.8,"damage":500,"spread_hip":0,"spread_aim":0,"recoil":7,"recoil_max":12,"recoil_return":9,"zoom":4,"pierce":2,"speed":420,"range":180,"charge":null,"reload":{"style":"magazine","loaded":2.0,"free":2.7},)" << tail;
    std::ofstream(root / "data/weapons/ar_rocket.json") << R"({"name":"Rocket","action":"rocket","clip":4,"rate":1.2,"damage":1000,"spread_hip":0,"spread_aim":0,"recoil":0,"homing":35,"blast":3.5,"speed":45,"range":120,"bullet":{"shot":9277100,"blast":9277101,"with":[9277102]},"reload":{"style":"rocket","loaded":4.2,"free":5.4},)" << tail;
    std::ofstream(root / "data/weapons/ar_pistol.json") << R"({"name":"Pistol","action":"semi","one_handed":true,"aim_speed":1.0,"clip":15,"rate":9,"damage":100,"spread_hip":0,"spread_aim":0,"recoil":0,"speed":180,"range":50,"reload":{"style":"magazine","loaded":0.9,"free":1.25},)" << tail;
    std::ofstream(root / "data/nightwatch_points.json") << R"({"guns":{"ar_rocket":{"stand":[[-0.1,1.6,0.6],[-0.3,1.6,0.6],[-0.1,1.4,0.6],[-0.3,1.4,0.6]],"prone":[[-0.2,0.4,0.6]]},"ar_bolt":{"stand":[[-0.1,1.4,1.3]]},"ar_pistol":{"stand":"x"}}})";
    std::ofstream(root / "data/weapons/ar_broken.json") << R"({"name":"Broken","action":"semi","clip":"many"})";
    std::ofstream(root / "data/weapons/mc_trident_x.json") << R"({"weapon":{"id":92860000,"throw":{"attack":100,"loyalty":3,"away_effect":77,"events":[861091,861092],"release":{"65030500":0.8,"65030505":0.34,"65032505":0.34,"65031230":0.3,"65031270":0.34}}}})";
    std::ofstream(root / "data/weapons/mc_sword_x.json") << R"({"weapon":{"id":92740000,"chop":{"points":5,"strength":{"20":0.3,"21":0.45,"22":0.6,"23":0.75,"24":0.88,"25":1.5}}}})";
    std::ofstream(root / "data/weapons/mhw_lbg.json") << R"({"switch_away":{"anims":{"waist":[700921,29021]},"carry":{"waist":[1]}}})";
}

void Step(float dt = 1 / 60.f, bool menu = false) {
    if (w.request >= 0) { if (w.known) { w.anim = w.request; w.animT = 0; w.animLen = Loop(w.anim) ? 2.f : w.anim == kClip("reload_mag") ? 2.f : w.anim == kRelease ? 0.5f : 0.6f; } w.request = -1; }
    w.animT += dt * w.rate;
    if (w.animT >= w.animLen) { if (w.anim >= 860000 && !Loop(w.anim)) w.anim = 0; else if (w.anim == kRelease) w.anim = 0; w.animT = 0; }
    nbl::lab::gunner::Tick(dt, menu, g_root);
    if (w.velocity) { w.pos.x += w.velocity->x * dt; w.pos.z += w.velocity->z * dt; }
}
void Steps(float seconds, bool menu = false) { for (int i = 0; i < int(seconds * 60 + 0.5f); ++i) Step(1 / 60.f, menu); }
void Press(const char* what, float seconds = 0.05f) { nbl::lab::gunner::Inject(what, seconds); }
void Foe(uintptr_t id, float x, float z, int hp) { w.foes.push_back({id, false, 1, hp, 100000, {x, 0, z}}); w.foeHp[id] = hp; }
void Hold(int32_t weapon) { w.Slot(0, weapon); w.Active(0); Steps(0.6f); }

void Plays(int anim, float seconds, void (*at)(float) = nullptr) {
    w.anim = anim; w.animT = 0; w.animLen = 100;
    for (int i = 0; i < int(seconds * 60); ++i) { Step(); if (at) at(w.animT); }
    w.anim = 0; w.animT = 0; w.animLen = 2;
}
void Blocks() {                                             // Minecraft's trident and swords on the controller
    namespace fx = nbl::lab::mc_fx;
    const uintptr_t foe = 0x40001, mate = 0x40002, far_ = 0x40003;
    w.foes.clear(); w.pos = {}; w.yaw = 0; w.pad = uint16_t(0);
    Foe(foe, 0, -10, 90000); Foe(mate, 1.4f, -10, 90000);
    w.Slot(0, 92860003); w.Active(0); Steps(1);
    CHECK(w.foeHp[foe] == 90000 && w.effects.empty());
    // the game's own strong attack: leaves the hand at its release time, once; hidden while away; back again
    fx::posed = 0; Plays(65030500, .78f); CHECK(fx::posed == 0); w.anim = 65030500; w.animT = .78f; w.animLen = 100; Steps(.3f);
    CHECK(w.foeHp[foe] < 90000 && w.foeHp[mate] == 90000 && fx::posed > 0 && w.effects.contains(77));
    const int hurt = 90000 - w.foeHp[foe]; w.anim = 0; Steps(2.5f);
    CHECK(!w.effects.contains(77) && 90000 - w.foeHp[foe] == hurt); std::printf("  trident throw: %d\n", hurt);
    // the pad's strong attack when the game starts nothing: our event, then its animation throws
    w.played.clear(); w.rt = 255; Steps(.1f); CHECK(w.played.empty()); Steps(.15f); CHECK(w.played == std::vector<int>{861091}); w.rt = 0;
    int before = w.foeHp[foe]; Plays(65030505, .6f); CHECK(w.foeHp[foe] == before - hurt); Steps(3);
    // no answer from the graph: it flies all the same. (the stub plays the event's id, which releases nothing)
    before = w.foeHp[foe]; w.known = false; w.lt = 255; Steps(.8f); w.lt = 0; CHECK(w.foeHp[foe] == before - hurt); Steps(3);
    // both hands
    { const int32_t style = 3; std::memcpy(w.data + 0x270, &style, 4); w.played.clear(); Press("throw"); Steps(.1f); CHECK(w.played == std::vector<int>{861092}); Steps(3.5f); const int32_t one = 1; std::memcpy(w.data + 0x270, &one, 4); }
    // a menu; hurt: no throw. In the air, then landing: one throw
    before = w.foeHp[foe]; w.menu = true; w.rt = 255; Steps(1); w.rt = 0; w.menu = false; Steps(.5f); CHECK(w.foeHp[foe] == before);
    w.anim = 8000; w.animLen = 100; w.rt = 255; Steps(1.5f); w.rt = 0; w.anim = 0; w.animLen = 2; Steps(.5f); CHECK(w.foeHp[foe] == before);
    Plays(65031230, .6f); Plays(65031270, .8f); CHECK(w.foeHp[foe] == before - hurt); Steps(3);
    // put away while it flies: the next weapon is visible
    w.anim = 65030505; w.animT = .33f; w.animLen = 100; Steps(.05f); CHECK(w.effects.contains(77)); w.anim = 0; w.animLen = 2; w.Slot(0, kSword); Steps(.1f); CHECK(w.effects.empty()); w.known = true;
    // the sword: full strength has no row, an early swing a weak one, and it is gone afterwards
    w.foes.clear(); w.foeHp.clear(); w.Slot(0, 92740000); Steps(1);
    Foe(foe, 0, -1.6f, 9000); Foe(mate, 1.3f, -1.7f, 9000); Foe(far_, 0, -6, 9000);
    static int weak; static auto look = +[](float t) { if (t > .1f && t < .2f && !w.effects.empty()) weak = *w.effects.begin(); if (t > .12f && t < .14f) w.foeHp[0x40001] -= 500; };
    weak = 0; Plays(64030000, .34f, look); CHECK(weak == 0);
    std::printf("  sweep: %d beside, %d on the target\n", 9000 - w.foeHp[mate], 9000 - w.foeHp[foe]);
    CHECK(w.foeHp[mate] < 9000 && 9000 - w.foeHp[mate] <= 200 && w.foeHp[far_] == 9000);
    const int swept = w.foeHp[mate]; Plays(64030010, .34f, look); CHECK(weak == 21 && w.foeHp[mate] == swept); Steps(1); CHECK(w.effects.empty());
    // running: full, no sweep. Falling: critical, no sweep; rising: neither
    Plays(64030200, .5f, look); CHECK(w.foeHp[mate] == swept); Steps(1);
    fx::crits = 0; weak = 0; w.pos.y = 3; Plays(64031030, .34f, +[](float t) { w.pos.y -= 4 / 60.f; look(t); }); w.pos.y = 0; CHECK(weak == 25 && fx::crits == 14 && w.foeHp[mate] == swept); Steps(1);
    fx::crits = 0; weak = 0; Plays(64031030, .34f, +[](float t) { w.pos.y += 3 / 60.f; look(t); }); w.pos.y = 0; CHECK(weak == 0 && fx::crits == 0); Steps(1); CHECK(w.effects.empty());
    w.pad.reset(); w.foes.clear(); w.foeHp.clear(); w.Slot(0, kSword); Steps(1); w.played.clear(); w.pos = {};
}
void Click(const char* what, int times, float every) { for (int i = 0; i < times; ++i) { Press(what); Steps(every); } }
// The guns of the second version on the controller: a scope, a rocket, a pistol. `root` gets its data next to the first four.
constexpr int kBolt = 93010000, kRocket = 93020000, kPistol = 93030000;
std::vector<std::pair<int32_t, nbl::game::Vec3>> g_native;
bool g_nativeWorks = true;
void Second() {
    using namespace nbl::lab;
    const auto lens = [] { return gunner_zoom::Power(); };
    w.pad.reset(); w.foes.clear(); w.foeHp.clear(); w.ledge = 0; w.trail = false; w.menu = false; w.hp = 1000; g_cam.forward = {0, 0, -1}; g_cam.right = {1, 0, 0};
    gunner::SetSpawn(+[](int32_t b, const nbl::game::Vec3& at, const nbl::game::Vec3&) { if (g_nativeWorks) g_native.push_back({b, at}); return g_nativeWorks; });
    // the scope opens while aiming and shuts on every way out: let go, reload, dive, menu, hit, death, another weapon, no player
    Hold(kBolt); w.pos = {}; w.yaw = 0; Steps(2); CHECK(lens() == 1);
    const auto scope = [&] { Press("aim", 0.8f); Steps(0.6f); CHECK(Near(lens(), 4)); };
    scope(); Steps(0.7f); CHECK(lens() == 1);
    scope(); Press("fire"); Steps(0.05f); CHECK(w.anim == kClip("fire_heavy") || w.request == kClip("fire_heavy")); CHECK(lens() > 3.5f); Steps(2);   // (these ids have no fire_bolt: the older clip)
    Press("aim", 2); Steps(0.6f); Press("reload"); Steps(0.4f); CHECK(lens() == 1); Steps(4);
    scope(); Press("dodge"); Steps(0.25f); CHECK(lens() == 1); Steps(1); Press("jump"); Steps(1);
    scope(); Press("aim", 2); Steps(0.25f, true); CHECK(lens() == 1); Steps(3);
    scope(); Press("aim", 2); w.anim = 5000; w.animT = 0; w.animLen = 1; w.hp -= 10; Steps(0.25f); CHECK(lens() == 1); w.anim = 0; w.animLen = 2; w.hp = 1000; Steps(3);
    scope(); Press("aim", 2); w.hp = 0; Steps(0.25f); CHECK(lens() == 1); w.hp = 1000; w.anim = 0; w.animLen = 2; Steps(3);
    scope(); Press("aim", 2); w.Slot(0, kSword); Steps(0.25f); CHECK(lens() == 1); Hold(kBolt); Steps(3);
    scope(); Press("aim", 2); w.gone = true; Steps(0.25f); CHECK(lens() == 1); w.gone = false; Steps(3);
    // one bullet through two bodies in a row, not the third; it is at the target within two frames
    w.pos = {}; w.yaw = 0; Steps(2); gunner::Refill(); Foe(0x50001, 0, -10, 90000); Foe(0x50002, 0, -14, 90000); Foe(0x50003, 0, -18, 90000);
    Press("aim", 0.4f); Steps(0.3f); Press("fire", 0.5f); Steps(0.1f);
    CHECK(w.foeHp[0x50001] == 89500 && w.foeHp[0x50002] == 89500 && w.foeHp[0x50003] == 90000); Steps(2);
    CHECK(w.foeHp[0x50001] == 89500);                                                   // held: no second shot
    // rocket: one explosion, native, exactly where ours bursts; without the native call our own, with the same damage
    for (const bool works : {true, false}) {
        g_nativeWorks = works; g_native.clear(); w.foes.clear(); w.heard.clear(); Hold(kRocket); w.pos = {}; w.yaw = 0; Steps(2); gunner::Refill();
        Foe(0x50010, 0, -20, 90000); Press("aim", 0.4f); Steps(0.3f); Press("fire"); Steps(2);
        CHECK(w.foeHp[0x50010] == 89000 && g_native.size() == (works ? 2u : 0u));
        if (works) CHECK(g_native[0].first == 9277101 && g_native[1].first == 9277102 && g_native[0].second.z > -20 && g_native[0].second.z < -18.5f && g_native[1].second.z == g_native[0].second.z);
        CHECK(gunner::Describe().find("ar_rocket 3/4") != std::string::npos);
    }
    g_nativeWorks = true;
    {   // four tubes: each rocket leaves its own one (close by the paths are still apart)
        g_native.clear(); w.foes.clear(); gunner::Refill(); g_logged.clear(); w.pos = {}; w.yaw = 0; Steps(1.5f); Foe(0x50012, 0, -6, 900000); Press("aim", 6); Steps(0.4f);
        for (int i = 0; i < 4; ++i) { Press("fire"); Steps(1); }
        CHECK(g_native.size() == 8);
        const char* const from[] = {"from 0.10 right 1.6", "from 0.30 right 1.6", "from 0.10 right 1.4", "from 0.30 right 1.4"};
        for (int i = 0; i < 4; ++i) CHECK(int(g_logged.size()) > i && g_logged[size_t(i)].find(from[i]) != std::string::npos);
        Steps(6);
    }
    // it follows a target that walks away sideways; a straight one would miss by metres
    w.foes.clear(); gunner::Refill(); w.pos = {}; w.yaw = 0; Steps(1.5f); Foe(0x50011, 0, -40, 90000); Press("aim", 0.4f); Steps(0.3f); Press("fire");
    for (int i = 0; i < 90; ++i) { w.foes[0].pos.x += 5 / 60.f; Step(); }
    CHECK(w.foeHp[0x50011] < 90000 && w.foes[0].pos.x > 4);
    // pistol: every click, full speed while aiming; the shield hand is left alone
    w.foes.clear(); w.held.clear(); Hold(kPistol); w.pos = {}; w.yaw = 0; Steps(2); CHECK(std::count(w.held.begin(), w.held.end(), 3) == 0);
    Press("aim", 1); Press("w", 0.5f); Steps(0.3f); CHECK(w.velocity && Near(w.velocity->z, -5)); Steps(1);
    Foe(0x50020, 0, w.pos.z - 8, 90000); w.yaw = 0; gunner::Refill(); Click("fire", 8, 0.125f); Steps(0.3f); CHECK(w.foeHp[0x50020] == 90000 - 800);
    // the data of one gun is broken: only that one is missing
    CHECK(gunner::Describe().find("ar_pistol 7/15") != std::string::npos);
    w.Slot(0, 93040000); Steps(0.5f); CHECK(!gunner::Active());
    w.foes.clear(); w.Slot(0, kSword); Steps(1);
    gunner::SetSpawn(+[](int32_t, const nbl::game::Vec3&, const nbl::game::Vec3&) { return false; });
}

void Engine() {
    using namespace nbl::lab;
    g_cam.forward = {0, 0, -1}; g_cam.right = {1, 0, 0}; g_cam.up = {0, 1, 0};
    const uintptr_t gd = reinterpret_cast<uintptr_t>(w.data);
    std::memcpy(w.body + 0x5A0, &gd, 8);
    w.Slot(0, kSword); w.Slot(1, kGun); w.Slot(2, kScatter);
    Steps(1);
    CHECK(!gunner::Active() && w.played.empty() && !w.velocity);              // another weapon: nothing is touched
    // nobody is hurt without the filter, nor somebody it refuses (merchant: NpcParam 2 here)
    w.Active(1); Steps(0.5f); w.pos = {}; w.yaw = 0;
    Foe(0xF00, 0, -8, 5000); Press("fire", 0.6f); Steps(1); CHECK(w.foeHp[0xF00] == 5000);
    gunner::SetFoe(+[](const nbl::game::chars::Info& c) { return c.npcParam == 1; });
    w.foes.back().npcParam = 2; Press("fire", 0.6f); Steps(1); CHECK(w.foeHp[0xF00] == 5000);
    w.foes.back().npcParam = 1; Press("fire", 0.6f); Steps(1); CHECK(w.foeHp[0xF00] < 5000);
    w.foes.clear(); w.foeHp.clear();
    // a 2D fight owns the player's movement
    w.flat = true; w.velocity.reset(); Press("w", 0.5f); Steps(0.5f); CHECK(!w.velocity);
    w.flat = false; Steps(1);
    gunner::Refill(); w.Active(0); Steps(1); w.played.clear(); w.velocity.reset(); w.pos = {}; w.yaw = 0;
    w.Active(1); Steps(0.5f);
    CHECK(gunner::Active() && w.anim == kClip("idle"));
    // strafing while aiming: 0.6 x 5 m/s
    Press("aim", 1); Press("d", 1); Steps(0.5f);
    CHECK(w.anim == kClip("walk_r") && w.velocity && Near(w.velocity->x, -3) && Near(w.rate, 1));
    Steps(1);
    // the dive: its way, the stamina, no damage inside the window, damage outside
    w.pos = {}; w.yaw = 0; w.stamina = 100;
    Press("d", 0.05f); Press("dodge"); Step(); Step();
    CHECK(w.anim == kClip("dive_r") || w.request == kClip("dive_r"));
    Steps(0.15f); w.hp -= 300; Step();
    CHECK(w.hp == 1000);
    Steps(0.2f); w.hp -= 300; Step();
    CHECK(w.hp == 700); w.hp = 1000;
    Steps(0.6f);
    CHECK(Near(w.pos.x, -4.5f, 0.05f) && Near(w.pos.z, 0, 0.05f) && w.stamina == 88 && w.anim == kClip("prone_idle"));
    // lying: crawls while aiming, gets up without
    Press("aim", 0.5f); Press("w", 1.5f); Steps(0.4f);
    CHECK(w.anim == kClip("prone_crawl") && Near(w.velocity->z, -1.2f));
    Steps(1.3f);
    CHECK(gunner::Describe().find("standing") != std::string::npos);
    // shots: 100 a round at level 15, less far away, more with the upgrade, half at level 1; bosses keep one hit point
    w.pos = {}; Steps(1.5f);                                                   // (the test's own jump looks like being carried)
    Foe(0x20000, 0, -10, 90000);
    Press("aim", 1); Press("fire", 1); Steps(1.6f);
    const int close = 90000 - w.foeHp[0x20000];
    CHECK(close == 900 || close == 1000);                                      // 9 a second, the first at once
    CHECK(w.anim == kClip("idle"));
    w.foes.clear(); Foe(0x20001, 0, -45, 90000); w.level = 1; w.Slot(1, kGun + 1); Steps(0.3f);
    Press("aim", 0.1f); Press("fire", 0.05f); Steps(0.8f);
    // the body's front is 44.1 m away, the muzzle 0.6 m ahead: 43.5 m flown, 75 % left
    CHECK(std::abs(float(90000 - w.foeHp[0x20001]) - 100 * 0.5f * 1.21f * 0.7525f) <= 1);
    w.level = 15; w.foes.clear(); Foe(0x20002, 0, -8, 50); Press("fire"); Steps(0.5f);
    CHECK(w.foeHp[0x20002] == 1);
    w.foes.clear();
    // the empty magazine: the reload clip, and the rounds are back after it
    gunner::Refill(); Press("fire", 6); Steps(5.2f); CHECK(w.anim == kClip("reload_mag")); Press("fire", 0.01f); Steps(3);
    // locked on: faces the target while it walks aside, hits it although the camera looks elsewhere, dives back from it
    w.pos = {}; Steps(1.5f); w.foes.clear(); Foe(0x20010, 10, 0, 90000); gunner::Refill(); w.locked = 0x20010; Steps(0.6f);
    CHECK(Near(w.yaw, -kPi / 2, 0.05f));
    Press("w", 0.3f); Steps(0.2f); CHECK(w.anim == kClip("walk_l") || w.anim == kClip("walk_r")); Steps(0.3f);
    Press("fire", 0.3f); Steps(0.8f); CHECK(w.foeHp[0x20010] < 90000);
    w.pos = {}; Steps(1.5f); Press("dodge"); Steps(1.2f); CHECK(w.pos.x < -4.2f && Near(w.yaw, -kPi / 2, 0.1f));
    Press("jump"); Steps(0.7f); w.locked = 0; w.foes.clear(); gunner::Refill();
    // a sideways dive while facing elsewhere: the body turns so that the clip goes where the stick points
    w.pos = {}; Steps(1.5f); w.yaw = 0.5f; Press("d", 0.05f); Press("dodge"); Steps(1.2f);
    CHECK(Near(w.pos.x, -4.5f, 0.05f) && Near(w.pos.z, 0, 0.05f) && Near(w.yaw, 0, 0.01f));
    Press("jump"); Steps(0.7f); CHECK(gunner::Describe().find("standing") != std::string::npos);
    // a hit reaction of the game: everything of ours stops, then the stance comes back
    Press("aim", 0.2f); Press("d", 0.2f); Steps(0.1f);
    w.anim = 5000; w.animT = 0; w.animLen = 1; w.hp -= 10; Step();
    CHECK(!w.velocity && w.rate == 1);
    const size_t before = w.played.size(); Steps(0.8f);
    CHECK(w.played.size() == before);                                          // not one request while it plays
    w.anim = 0; w.animLen = 2; Steps(1.2f); CHECK(w.anim == kClip("idle"));
    // swapped away in the middle of a dive: released in the same frame, the game's own equip clip ends the stance
    Press("dodge"); Steps(0.1f); CHECK(w.velocity.has_value());
    w.Active(0); Step();
    CHECK(!w.velocity && !gunner::Active() && w.request == kRelease);
    Steps(1); CHECK(w.anim == 0);
    // to a hunter weapon: that controller has asked for its own draw already
    w.Active(1); Steps(0.6f); w.hunter = true; w.played.clear(); w.Active(0); Step();
    CHECK(!w.velocity && w.played.empty());
    w.hunter = false; w.anim = 0;
    // menu, death, using an item
    w.Active(1); Steps(0.6f); Press("dodge"); Steps(0.1f); Step(1 / 60.f, true);
    CHECK(!w.velocity && w.request == kRelease); Steps(0.6f, true); CHECK(w.anim == 0);
    Steps(0.5f); CHECK(w.anim == kClip("idle"));
    Press("item"); Steps(0.9f);
    CHECK(w.pressed.size() == 1 && w.pressed[0] == 0x0001 && !w.velocity);
    w.anim = 50000; w.animT = 0; w.animLen = 1.5f; Steps(1.2f); CHECK(w.anim == 50000);
    Steps(0.8f); CHECK(w.anim == kClip("idle"));
    Press("dodge"); Steps(0.1f); w.hp = 0; w.played.clear(); Step(); Steps(1);
    // nobody is brought back to life; our looping stance is ended, or the game could not start its death (hung at 0 HP)
    CHECK(!w.velocity && !w.played.empty() && w.hp == 0 && w.anim == 0);
    for (int id : w.played) CHECK(id == kRelease);
    w.played.clear(); w.anim = 17002; w.animT = 0; w.animLen = 60; Steps(2); w.anim = 18002; w.hp = 1000; Steps(2); w.anim = 63000; Steps(2);
    CHECK(w.played.empty());                                                   // dying and waking up belong to the game
    w.anim = 0; w.animLen = 2; Steps(1); CHECK(w.anim == kClip("idle"));
    // a hit reaction that kills: the game's own death is not disturbed
    w.anim = 5303; w.animT = 0; w.animLen = 60; w.hp = 0; w.played.clear(); Steps(2); CHECK(w.played.empty());
    w.hp = 1000; w.anim = 0; w.animLen = 2; Steps(1); CHECK(w.anim == kClip("idle"));
    // a shop: open for as long as the game says so, whatever is pressed; the click that closes it is no shot
    w.pressed.clear(); Press("interact"); Steps(0.5f); w.menu = true; w.played.clear(); Steps(9); Press("fire", 0.3f); Press("dodge"); Steps(1);
    CHECK(w.played.empty() && w.anim == 0 && gunner::Describe().find(" 40/40") != std::string::npos);
    Press("fire", 0.5f); Steps(0.2f); w.menu = false; Steps(1); CHECK(w.anim == kClip("idle") && gunner::Describe().find(" 40/40") != std::string::npos);
    Press("fire", 0.2f); Steps(0.5f); CHECK(gunner::Describe().find(" 40/40") == std::string::npos); Press("reload"); Steps(4);
    // the map stays open longer than any timer: nothing of ours moves behind it, the press that closes it is not a dive as well
    w.pressed.clear(); Press("map"); Steps(1);
    CHECK(w.pressed.size() == 1 && w.pressed[0] == 0x0020 && !w.velocity);
    Press("w", 9); Press("fire", 0.5f); Steps(9); CHECK(!w.velocity && w.anim == 0);
    Press("dodge"); for (int i = 0; i < 7; ++i) { Steps(0.1f); CHECK(w.anim == kClip("idle") && (!w.velocity || (w.velocity->x == 0 && w.velocity->z == 0))); }
    Press("dodge"); Steps(0.1f); CHECK(w.velocity.has_value()); Steps(1.2f); Press("jump"); Steps(1);
    // the player pointer is away for a moment while the feet run faster: the same body gets its own speed back
    Press("w", 1); Press("sprint", 1); Steps(0.5f); w.rate = w.rate == 1 ? 1 : w.rate;
    { const float fast = w.rate; w.gone = true; Step(); w.gone = false; Step(); CHECK(fast > 1); CHECK(w.rate == 1 || Near(w.rate, fast)); }
    Steps(1.5f); CHECK(w.rate == 1);
    // the D-pad press that chose this gun is still held when it arrives: it does not go on to the next one
    w.Active(0); w.pad = uint16_t(0); Steps(1); w.pad = uint16_t(0x0008); w.Active(1); Steps(0.3f); CHECK(w.ActiveSlot() == 1);
    w.pad = uint16_t(0); Steps(0.3f); w.pad = uint16_t(0x0008); Steps(0.1f); CHECK(w.ActiveSlot() == 2);
    w.pad.reset(); w.Active(1); Steps(1);
    // next weapon from inside the stance
    gunner::Inject("switch", 0); Step(); CHECK(w.ActiveSlot() == 2 && gunner::Active()); Steps(0.5f);
    CHECK(w.anim == kClip("idle") && gunner::Describe().find("nw_gravebloom 6/6") != std::string::npos);
    // the mortar's blast reaches two enemies and shoves its user back; the shooter keeps his health
    Hold(kMortar); w.pos = {}; w.yaw = 0; Steps(1.5f); Foe(0x20003, 0, -12, 90000); Foe(0x20004, 2.5f, -12, 90000);
    Press("aim", 0.3f); Press("fire"); Steps(3);
    CHECK(w.foeHp[0x20003] == 89000 && w.foeHp[0x20004] < 90000 && w.foeHp[0x20004] >= 89000 && Near(w.pos.z, 1.2f, 0.05f) && w.hp == 1000);
    // behind a ledge one looks over the shot starts at head height; a real wall still stops it
    for (int32_t gun : {kGun, kMortar}) for (float ledge : {1.5f, 9.f}) {
        w.foes.clear(); Hold(gun); w.pos = {}; w.yaw = 0; w.ledge = ledge; Steps(5); Foe(0x20010, 0, -12, 90000);
        Press("aim", 1); Press("fire", 0.2f); Steps(4);
        CHECK((w.foeHp[0x20010] < 90000) == (ledge < 2));
    }
    w.ledge = 0.01f;  // rays work, nothing in the way: a shot aimed a little down must not burst at the barrel
    { const auto cam = g_cam; w.foes.clear(); Hold(kMortar); w.pos = {}; w.yaw = 0; Steps(5); Foe(0x20011, 0, -12, 90000); g_cam.forward = {0, -0.12f, -0.99f}; w.shoulder = true;
      Press("aim", 1); Press("fire", 0.2f); Steps(4); CHECK(w.foeHp[0x20011] < 90000); w.shoulder = false; g_cam = cam; }
    w.ledge = 0;
    // a camera squeezed against the gunner: walking sideways gets somewhere instead of spinning on the spot
    {
        const auto cam = g_cam; w.foes.clear(); Hold(kGun); w.pos = {}; w.yaw = 0; Steps(1); w.trail = true; g_cam.position = {0, 1.8f, 0.3f};
        const auto from = w.pos; Press("a", 1); float gone = 0;
        for (int i = 0; i < 10; ++i) { Steps(0.1f); gone = std::max(gone, std::hypot(w.pos.x - from.x, w.pos.z - from.z)); }
        std::printf("squeezed camera: %.1f m sideways\n", gone); CHECK(gone > 1.5f);
        w.trail = false; g_cam = cam; Steps(1);
    }
    Blocks();
    Second();
    // clips that are not installed: hands off after a few tries
    w.foes.clear(); w.known = false; w.Slot(0, kSword); w.anim = 0; Steps(0.5f); Hold(kGun);
    for (int i = 0; i < 10; ++i) { Press("dodge"); Steps(1.2f); }
    CHECK(gunner::Describe().find("broken true") != std::string::npos && !w.velocity);
}
}  // namespace

int main(int argc, char** argv) {
    const auto temp = std::filesystem::temp_directory_path() / ("gunner_test_" + std::to_string(GetCurrentProcessId()));
    const bool own = argc > 1;                       // gunner_test <project folder>: only checks that its data loads
    g_root = own ? std::filesystem::path(argv[1]).wstring() : temp.wstring();
    if (own) {
        const uintptr_t gd = reinterpret_cast<uintptr_t>(w.data);
        std::memcpy(w.body + 0x5A0, &gd, 8);
        g_cam.forward = {0, 0, -1}; g_cam.right = {1, 0, 0};
        const auto read = [&](const std::string& f) { std::ifstream in(std::filesystem::path(g_root) / f); return nlohmann::json::parse(in); };
        const auto ids = read("data/nightwatch_ids.json");
        for (const auto& [key, ref] : ids.at("weapons").items()) {
            const auto j = read("data/weapons/" + key + ".json");
            const int id = ref.at("weapon"), clip = j.at("clip"); const float rate = j.at("rate"); const bool held = !j.contains("action") || j.value("automatic", false), charge = j.contains("charge") && !j["charge"].is_null();
            const std::string text = key + " " + std::to_string(clip) + "/" + std::to_string(clip);
            Hold(id);
            CHECK(nbl::lab::gunner::Active() && nbl::lab::gunner::Describe().find(text) != std::string::npos);
            nbl::lab::gunner::SetFoe(+[](const nbl::game::chars::Info& c) { return c.npcParam == 1; }); w.foes.clear(); w.pos = {}; Foe(0x30000 + uintptr_t(id), 0, -8, 90000);
            Steps(1); w.pos = {}; w.yaw = 0; w.foes[0].hp = w.foeHp[0x30000 + uintptr_t(id)] = 9000000; w.foes[0].pos = {0, 0, -8};
            Press("aim", 40); if (held && !charge) Press("fire", 40);
            for (float t = 0; t < 40;) { if (!held || charge) Press("fire", charge ? 1.3f : 0.05f); const float wait = charge ? 1.8f : held ? 1.f : std::max(0.1f, 1 / rate); Steps(wait); t += wait; }
            std::printf("  %-22s %5.0f damage a second over 40 s at 8 m, reloads included\n", text.c_str(), float(9000000 - w.foeHp[0x30000 + uintptr_t(id)]) / 40);
            w.foeHp[0x30000 + uintptr_t(id)] = std::min(w.foeHp[0x30000 + uintptr_t(id)], 89999 + (w.foeHp[0x30000 + uintptr_t(id)] == 9000000)); Steps(1);
            CHECK(w.foeHp[0x30000 + uintptr_t(id)] < 90000);
        }
    } else {
        Trident(); Chop(); Asking(); Dives(); Prone(); Ammo(); Actions(); Handling(); Release(); Shots(); Waits();
        nbl::lab::gunner::Inject("refill", 0);        // before any data: nothing to do, nothing breaks
        CHECK(!nbl::lab::gunner::Active());
        Fixture(temp);
        Engine();
        std::error_code ec;
        std::filesystem::remove_all(temp, ec);
    }
    if (g_bad) std::printf("%d of %d checks failed\n", g_bad, g_all);
    else std::printf("gunner ok (%d checks)\n", g_all);
    return g_bad != 0;
}
