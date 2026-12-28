#include "lab/mhw_bowgun.hpp"
#include <cstdio>
using namespace nbl::lab::mhw_bowgun;
static int g_bad = 0;
#define CHECK(x) do { if (!(x)) { std::printf("FAIL line %d: %s\n", __LINE__, #x); ++g_bad; } } while (0)

int main() {
    const float dt = 1.f / 60;
    const Rules r{{{"normal", "Normal", 5, 12}, {"pierce", "Pierce", 3, 8, 0.45f, 1.2f, 1.9f, 3, "reload_slow"}}};
    Gun g(r);
    int shots = 0, frames = 0;
    Event e = Event::None;
    while (e != Event::Reload && frames < 600) { e = g.Tick({true}, dt); shots += e == Event::Shot; ++frames; }
    CHECK(shots == 5); CHECK(g.loaded() == 0); CHECK(frames > 95 && frames < 110);   // 5 x 0.333 s, then the reload
    for (int i = 0; i < 20; ++i) CHECK(g.Tick({true, false, true}, dt) == Event::None);  // nothing fires or switches
    g.Interrupt();
    CHECK(g.loaded() == 0 && !g.reloading());                                        // interrupted early: still empty
    CHECK(g.Tick({false, true}, dt) == Event::Reload);
    bool loaded = false;
    for (int i = 0; i < 60; ++i) loaded |= g.Tick({}, dt) == Event::Loaded;
    CHECK(loaded && g.loaded() == 5 && !g.busy());
    CHECK(g.Tick({false, true}, dt) == Event::None);                                 // a full clip does not reload
    CHECK(g.Tick({true}, dt) == Event::Shot);
    for (int i = 0; i < 30; ++i) g.Tick({}, dt);
    CHECK(g.Tick({false, false, true}, dt) == Event::Switched && g.ammo().key == "pierce" && g.loaded() == 3);
    CHECK(g.Tick({false, false, false, true}, dt) == Event::Switched && g.loaded() == 4);  // each type keeps its clip
    g.Tick({false, false, true}, dt);                                                // pierce: slower in both
    CHECK(g.Tick({true}, dt) == Event::Shot);
    int gap = 0;
    while (g.Tick({true}, dt) != Event::Shot) ++gap;
    CHECK(gap >= 25 && gap <= 28);                                                   // 0.45 s
    g.Interrupt();
    CHECK(g.Tick({false, true}, dt) == Event::Reload);
    int load = 0;
    while (g.Tick({}, dt) != Event::Loaded && load < 200) ++load;
    CHECK(load >= 70 && load <= 73 && g.loaded() == 3);                              // 1.2 s
    {
        Rules s = r;
        s.special = {{"heart", "Mounted", 6, 5}, 6, 1.f, 0.1f, 1.f, 10.f};
        Gun h(s);
        const Buttons press{false, false, false, false, true}, fire{true};
        CHECK(h.Tick(press, dt) == Event::SpecialEnter && h.busy());
        int n = 0, ticks = 0;
        Event ev = Event::None;
        while (ev != Event::SpecialOver && ticks < 600) { ev = h.Tick(fire, dt); n += ev == Event::SpecialShot; ++ticks; }
        CHECK(n == 6 && ticks > 150 && ticks < 175);                                 // 1 s down, 6 x 0.1 s, 1 s up
        CHECK(h.loaded() == 5 && !h.inSpecial());                                    // the normal clip is untouched
        CHECK(h.Tick(press, dt) == Event::None);                                     // recharging
        for (int i = 0; i < 605; ++i) h.Tick({}, dt);
        CHECK(h.recharge() == 0 && h.Tick(press, dt) == Event::SpecialEnter);
        h.Interrupt();
        CHECK(!h.inSpecial() && h.recharge() == 1);                                  // rolled out of it: used
        s.special = {{"mine", "Mine", 1, 40}, 1, 0.f, 0.5f, 0.f, 10.f};
        Gun m(s);
        CHECK(m.Tick(press, dt) == Event::SpecialShot);                              // no stance
        ev = Event::None;
        for (int i = 0; i < 60 && ev != Event::SpecialOver; ++i) ev = m.Tick({}, dt);
        CHECK(ev == Event::SpecialOver && m.Tick(fire, dt) == Event::Shot);
    }
    const float k = HitBody({0, 1.3f, 0}, {0, 1.3f, -10}, {0, 0, -5}, 1.8f, 0.5f);
    CHECK(k > 0.44f && k < 0.46f);                                                   // body 5 m away, front at 4.5 m
    CHECK(HitBody({0, 1.3f, 0}, {0, 8, -10}, {0, 0, -5}, 1.8f, 0.5f) < 0);           // shot upwards passes over it
    CHECK(HitBody({0, 1.3f, 0}, {0, 8, -10}, {0, 0, -5}, 6.f, 0.5f) > 0);            // but hits a tall one
    CHECK(Gun{}.loaded() == 0 && Gun{}.Tick({true}, dt) == Event::None);
    std::printf(g_bad ? "%d checks failed\n" : "bowgun rules ok\n", g_bad);
    return g_bad != 0;
}
