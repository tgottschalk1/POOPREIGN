#include "lab/callins_rules.hpp"
#include <cstdio>
#include <limits>
#include <map>
using namespace nbl::lab::callins;
static int g_bad = 0, g_checks = 0;
#define CHECK(x) do { ++g_checks; if (!(x)) { std::printf("FAIL line %d: %s\n", __LINE__, #x); ++g_bad; } } while (0)
static bool Near(float a, float b, float eps = 0.02f) { return std::abs(a - b) <= eps; }
using T = Event::Type;

struct Timed { float t; Event e; };
// Runs a call-in to its end; `each` may change the bodies before every frame.
template <class F> static std::vector<Timed> Run(CallIn& c, std::vector<Body>& bodies, float dt, F each, float limit = 60) {
    std::vector<Timed> out;
    for (float t = dt; t < limit && c.active(); t += dt) {
        each(t);
        for (const auto& e : c.Tick(dt, bodies)) out.push_back({t, e});
    }
    return out;
}
static std::vector<Timed> Run(CallIn& c, std::vector<Body>& bodies, float dt) { return Run(c, bodies, dt, [](float) {}); }
static int Count(const std::vector<Timed>& v, T type) { int n = 0; for (const auto& x : v) n += x.e.type == type; return n; }
static float When(const std::vector<Timed>& v, T type) { for (const auto& x : v) if (x.e.type == type) return x.t; return -1; }

int main() {
    const float dt = 1.f / 60;
    const P3 me{100, 5, 50}, ahead{100, 4, 38};  // 12 m in front (characters face -Z)
    std::vector<Body> none;

    {   // flight: exact ends, an arc between, clamped time
        const P3 a = FlightAt(me, ahead, 0), b = FlightAt(me, ahead, 1), m = FlightAt(me, ahead, 0.5f);
        CHECK(Near(Flat(a, me), 0) && Near(a.y, 5) && Near(Flat(b, ahead), 0) && Near(b.y, 4));
        CHECK(m.y > 6 && Near(Flat(m, me), 6));
        CHECK(Near(FlightTime(me, ahead), 12 / 18.f) && FlightTime(me, me) == 0.35f && FlightTime(me, {100, 0, -900}) == 1.4f);
    }
    {   // Falling Star: 2.5 s after landing, one blast on the beacon
        CallIn c;
        CHECK(c.Start(Default(Kind::FallingStar), me, ahead));
        const auto v = Run(c, none, dt);
        CHECK(Count(v, T::Landed) == 1 && Count(v, T::Blast) == 1 && Count(v, T::Ended) == 1);
        CHECK(Near(When(v, T::Landed), 12 / 18.f, 0.03f));
        CHECK(Near(When(v, T::Blast) - When(v, T::Landed), 2.5f, 0.03f));
        for (const auto& x : v) if (x.e.type == T::Blast) CHECK(Near(Flat(x.e.at, ahead), 0));
    }
    for (const float step : {1.f / 144, 1.f / 60, 1.f / 20}) {   // Ploughline: seven in a line, at any frame rate
        CallIn c;
        const P3 to{108, 5, 44};  // direction (0.8, -0.6), 10 m
        CHECK(c.Start(Default(Kind::Ploughline), me, to));
        const auto v = Run(c, none, step);
        std::vector<Timed> b;
        for (const auto& x : v) if (x.e.type == T::Blast) b.push_back(x);
        CHECK(b.size() == 7);
        CHECK(Near(b.front().t - When(v, T::Landed), 2, step + 0.01f));
        for (size_t i = 0; i < b.size(); ++i) {
            CHECK(Near(b[i].e.at.x, 108 + 0.8f * 4 * float(i)) && Near(b[i].e.at.z, 44 - 0.6f * 4 * float(i)));  // 4 m apart, straight
            CHECK(Near(Flat(b[i].e.at, me), 10 + 4 * float(i)));                                                // away from the thrower
            CHECK(Near(b[i].t - b[0].t, 0.12f * float(i), step + 0.01f));
        }
        CHECK(Near(Flat(b.front().e.at, b.back().e.at), 24));
    }
    {   // a one second hitch still gives every blast once
        CallIn c;
        c.Start(Default(Kind::Ploughline), me, ahead);
        const auto v = Run(c, none, 1);
        CHECK(Count(v, T::Blast) == 7 && Count(v, T::Ended) == 1);
    }
    {   // thrown straight down: a usable direction, no NaN
        CallIn c;
        c.Start(Default(Kind::Ploughline), me, me);
        for (const auto& x : Run(c, none, dt)) CHECK(std::isfinite(x.e.at.x) && std::isfinite(x.e.at.z));
        CHECK(Near(std::hypot(c.dir().x, c.dir().z), 1));
    }
    {   // blast reach, falloff, players and the dead excluded
        const std::vector<Body> b{{1, {0, 0, 0}}, {2, {6.4f, 0, 0}}, {3, {6.6f, 0, 0}}, {4, {1, 0, 0}, true, true}, {5, {1, 0, 0}, false}, {6, {0, 9, 0}}, {7, {3, 0, 0}}};
        std::map<uint64_t, float> hit;
        for (const auto& h : BlastHits(b, {0, 0, 0}, 6, 1000, 0.5f)) hit[h.id] = h.damage;
        CHECK(hit.size() == 3 && hit.contains(1) && hit.contains(2) && hit.contains(7));  // body radius 0.5 counts
        CHECK(hit[1] == 1000 && hit[7] == 1000 && hit[2] >= 500 && hit[2] < 520);
        const std::vector<Body> large{{1, {0, 0, 0}, true, false, 1, 2, 60000}, {2, {0, 0, 1}, true, false, 1, 2, 500}, {3, {0, 0, 0}, true, true, 1, 2, 60000}};
        const auto part = BlastHits(large, {0, 0, 0}, 6, 1000, 0.5f, 0.2f);                  // a part of the full HP where that is more
        CHECK(part.size() == 2 && Near(part[0].damage, 12000) && Near(part[1].damage, 1000));
        CHECK(!hit.contains(4));                                                          // a player in the middle
        const std::vector<Body> onlyPlayers{{1, {0, 0, 0}, true, true}, {2, {1, 0, 0}, true, true}};
        CHECK(BlastHits(onlyPlayers, {0, 0, 0}, 30, 1e6f, 1).empty() && !NearestFoe(onlyPlayers, {0, 0, 0}, 60));
        CHECK(!AimedFoe(onlyPlayers, {0, 0, 10}, {0, 1, 14}, {0, 0, -1}, 30));
    }
    {   // Lantern: rate, expiry, nearest first, switches when it dies, range
        CallIn c;
        const P3 lamp{100, 4, 38};
        std::vector<Body> b{{1, {103, 4, 38}}, {2, {110, 4, 38}}, {3, {126, 4, 38}}, {9, {101, 4, 38}, true, true}};
        c.Start(Default(Kind::Lantern), me, lamp);
        const auto v = Run(c, b, dt, [&](float t) { if (t > 10) b[0].alive = false; if (t > 15) b[1].alive = false; });
        int first = 0, second = 0;
        for (const auto& x : v) if (x.e.type == T::Shot) {
            CHECK(x.e.target == (x.t <= 10 ? 1u : 2u) && x.t <= 15);   // 3 is 26 m away, 9 is a player
            ++(x.e.target == 1 ? first : second);
        }
        CHECK(second >= 14 && second <= 16);                           // 5 s x 3
        CHECK(first >= 25 && first <= 28);
        CHECK(Near(When(v, T::Ended) - When(v, T::Ready), 25, 0.05f));
    }
    {   // Lantern over its whole life: 25 s x 3; an empty wait saves up no burst
        CallIn c;
        std::vector<Body> b{{1, {103, 4, 38}}};
        c.Start(Default(Kind::Lantern), me, ahead);
        const int n = Count(Run(c, b, dt), T::Shot);
        CHECK(n >= 74 && n <= 76);
        b[0].alive = false;
        c.Start(Default(Kind::Lantern), me, ahead);
        const auto v = Run(c, b, dt, [&](float t) { b[0].alive = t > 12; });
        int burst = 0;
        for (const auto& x : v) if (x.e.type == T::Shot) { CHECK(x.t > 12); burst += x.t < 12.3f; }
        CHECK(burst == 1);
        const std::vector<Body> edge{{1, {25, 0, 0}}, {2, {0, 20, 0}}};
        CHECK(NearestFoe(edge, {0, 0, 0}, 25) && !NearestFoe(edge, {0, 0, 0}, 24.9f));  // 2 is a cliff above
    }
    {   // Hearth: 12 s, 24 ticks, 24 % in total, players only
        CallIn c;
        c.Start(Default(Kind::Hearth), me, ahead);
        const auto v = Run(c, none, dt);
        float sum = 0;
        for (const auto& x : v) if (x.e.type == T::Heal) sum += x.e.heal;
        CHECK(Count(v, T::Heal) == 24 && Near(sum, 0.24f, 0.001f));
        CHECK(Near(When(v, T::Ended) - When(v, T::Ready), 12, 0.05f));
        CHECK(Heals({1, {104, 4, 38}, true, true}, ahead, 5) && !Heals({1, {106, 4, 38}, true, true}, ahead, 5));
        CHECK(!Heals({1, {101, 4, 38}, true, false}, ahead, 5) && !Heals({1, {101, 4, 38}, false, true}, ahead, 5));
        CHECK(Healed(500, 1000, 0.01f) == 510 && Healed(995, 1000, 0.01f) == 1000 && Healed(0, 1000, 0.5f) == 0);
        CHECK(Healed(1200, 1000, 0.01f) == 1200);                      // over the known max: left alone
    }
    {   // one at a time; a second use waits for the end
        CallIn c;
        Waiting w;
        CHECK(c.Start(Default(Kind::Hearth), me, ahead));
        CHECK(!c.Start(Default(Kind::FallingStar), me, {50, 0, 0}) && c.spec().kind == Kind::Hearth && Near(Flat(c.at(), ahead), 0));
        w.Push(Kind::Lantern);
        w.Push(Kind::FallingStar);
        CHECK(!w.Next(c.active()) && w.size() == 2);
        Run(c, none, dt);
        CHECK(!c.active());
        CHECK(w.Next(c.active()) == Kind::Lantern && w.Next(false) == Kind::FallingStar && !w.Next(false));
        for (int i = 0; i < 20; ++i) w.Push(Kind::Hearth);
        CHECK(w.size() == 8);
        CHECK(c.Start(Default(Kind::Lantern), me, ahead));             // free again
        c.Stop();
        CHECK(!c.active() && c.Tick(dt, none).empty());
    }
    {   // throw range, aimed foe
        const P3 p = ClampThrow(me, {200, 0, 50}, 30);
        CHECK(Near(p.x, 130) && Near(p.z, 50) && Near(Flat(ClampThrow(me, ahead, 30), ahead), 0));
        CallIn c;
        c.Start(Default(Kind::FallingStar), me, {200, 5, 50});
        CHECK(Near(Flat(c.at(), me), 30));
        const P3 eye{0, 2, 4}, fwd{0, 0, -1};
        const std::vector<Body> b{{1, {4, 0, -6}}, {2, {0.5f, 0, -20}}, {3, {0, 0, -40}}, {4, {0, 0, 9}}};
        const Body* f = AimedFoe(b, {0, 0, 0}, eye, fwd, 30);
        CHECK(f && f->id == 2);                                        // centred beats close; 3 out of range, 4 behind
        CHECK(!AimedFoe({b[0]}, {0, 0, 0}, eye, fwd, 30));
    }
    {   // marker SpEffect: one use per appearance
        Marker m;
        CHECK(!m.Update(true) && !m.Update(false) && m.Update(true) && !m.Update(true) && !m.Update(std::nullopt) && !m.Update(true));
        CHECK(!m.Update(false) && !m.Update(std::nullopt) && m.Update(true));
        m.Forget();
        CHECK(!m.Update(true));
    }
    {   // damage bookkeeping, recentring, bad data, names
        CHECK(After(1000, 300, false) == 700 && After(100, 300, false) == 0 && After(100, 300, true) == 1 && After(0, 300, true) == 0);
        CHECK(AtLevel(kLevelCurve, 15) == 1 && AtLevel(kLevelCurve, 0) == kLevelCurve[0] && AtLevel(kLevelCurve, 400) == 1);
        CallIn c;
        c.Start(Default(Kind::FallingStar), me, ahead);
        c.SetHeight(7);
        c.Shift(-128, 64);
        CHECK(c.at().y == 7);
        CHECK(Near(c.at().x, -28) && Near(c.at().z, 102) && Near(c.beacon().x, -28));
        Spec s = Default(Kind::Lantern);
        s.rate = 1e9f; s.duration = std::numeric_limits<float>::quiet_NaN(); s.blasts = -4;
        s = Sane(s);
        CHECK(s.rate == 20 && s.duration == 0 && s.blasts == 0);
        CallIn d;
        d.Start(s, me, ahead);
        std::vector<Body> b{{1, ahead}};
        CHECK(Count(Run(d, b, dt), T::Ended) == 1);
        CHECK(KindOf("ci_hearth") == Kind::Hearth && KindOf("lantern") == Kind::Lantern && !KindOf("x"));
    }
    // --- the eight strikes (docs/GUNS_V2.md) ---
    const auto blasts = [](const std::vector<Timed>& v) { std::vector<Timed> b; for (const auto& x : v) if (x.e.type == T::Blast) b.push_back(x); return b; };
    const auto side = [&](const P3& p) { return p.x - ahead.x; };   // thrown toward -Z: x is across, -z is away
    const auto away = [&](const P3& p) { return ahead.z - p.z; };
    for (const float step : {1.f / 144, 1.f / 60, 1.f / 15, 1.f}) for (const uint32_t seed : {1u, 77u, 4000000000u}) {
        const float eps = step + 0.02f;
        const auto run = [&](Kind k, std::vector<Body>& b, CallIn& c) { CHECK(c.Start(Default(k), me, ahead, seed)); return Run(c, b, step); };
        for (const Kind k : {Kind::Titan, Kind::IronRain}) {   // so many, inside the circle, spread over all of it, over the whole time
            CallIn c;
            const auto v = run(k, none, c);
            const auto b = blasts(v);
            const Spec s = Default(k);
            CHECK(int(b.size()) == s.blasts && Count(v, T::Ended) == 1);
            int inner = 0, quarter[4]{};
            for (const auto& x : b) {
                const float d = Flat(x.e.at, ahead);
                CHECK(d <= s.area + 0.01f);
                inner += d < s.area * 0.7071f;                                                   // half of the area
                ++quarter[(side(x.e.at) > 0) + 2 * (away(x.e.at) > 0)];
            }
            CHECK(std::abs(inner - s.blasts / 2) <= 1);
            if (k == Kind::IronRain) for (const int q : quarter) CHECK(q >= 5);
            CHECK(Near(b.front().t - When(v, T::Landed), s.delay, eps) && Near(b.back().t - b.front().t, s.duration, eps));
            for (size_t i = 1; i < b.size(); ++i) CHECK(b[i].t >= b[i - 1].t && b[i].e.index == int(i));
        }
        {   // Marching Thunder: five rows, 40 m, away from the thrower, 18 m wide
            CallIn c;
            const auto b = blasts(run(Kind::Marching, none, c));
            CHECK(b.size() == 20);
            for (size_t i = 0; i < b.size(); ++i) {
                CHECK(Near(away(b[i].e.at), 10.f * float(i / 4)) && std::abs(side(b[i].e.at)) <= 9.01f);
                CHECK(Near(b[i].t - b[0].t, 2.f * float(i / 4) + 0.15f * float(i % 4), eps));
                CHECK(Flat(b[i].e.at, me) >= 12);                                                // never back over the thrower
            }
            CHECK(Near(std::abs(side(b[0].e.at) - side(b[3].e.at)), 18));
        }
        {   // Scatterwing: twenty across a strip 30 wide, 16 deep, one pass from one side to the other
            CallIn c;
            const auto b = blasts(run(Kind::Scatter, none, c));
            CHECK(b.size() == 20 && Near(b.back().t - b.front().t, 1.2f, eps));
            for (size_t i = 0; i < b.size(); ++i) {
                CHECK(std::abs(side(b[i].e.at)) <= 15.01f && std::abs(away(b[i].e.at)) <= 8.01f);
                if (i) CHECK((side(b[i].e.at) - side(b[i - 1].e.at)) * (side(b[1].e.at) - side(b[0].e.at)) > 0);
            }
        }
        {   // Widowbell: down after the delay, lies a second, one blast
            CallIn c;
            const auto v = run(Kind::Widowbell, none, c);
            const auto b = blasts(v);
            CHECK(b.size() == 1 && Near(Flat(b[0].e.at, ahead), 0) && Near(b[0].t - When(v, T::Ready), 1, eps));
        }
        {   // Judgement Spike: the one with the most HP within 40 m, wherever it has walked to; no player, no corpse
            CallIn c;
            std::vector<Body> b{{1, {100, 4, 36}, true, false, .5f, 2, 900}, {2, {130, 4, 38}, true, false, .5f, 2, 5000}, {3, {141, 4, 38}, true, false, 3, 9, 99999}, {4, {101, 4, 38}, true, true, .5f, 2, 1e6f}, {5, {101, 4, 38}, false, false, .5f, 2, 1e6f}};
            c.Start(Default(Kind::Judgement), me, ahead, seed);
            const auto v = Run(c, b, step, [&](float) { b[1].pos.z -= step; });
            const auto h = blasts(v);
            CHECK(h.size() == 1 && h[0].e.target == 2 && Near(h[0].e.at.z, b[1].pos.z) && Near(h[0].t - When(v, T::Landed), 1.5f, eps));
            c.Start(Default(Kind::Judgement), me, ahead, seed);
            const auto w = blasts(Run(c, none, step));
            CHECK(w.size() == 1 && w[0].e.target == 0 && Near(Flat(w[0].e.at, ahead), 0));       // nobody: into the beacon
        }
        {   // Talon Volley: three, onto the largest, though it runs; a foe of the right size but too far is left alone
            CallIn c;
            std::vector<Body> b{{1, {100, 4, 40}}, {2, {110, 4, 30}, true, false, 2, 5, 3000}, {3, {160, 4, 38}, true, false, 5, 12, 9000}};
            c.Start(Default(Kind::Talon), me, ahead, seed);
            const auto v = Run(c, b, step, [&](float) { b[1].pos.x += 2 * step; });
            const auto h = blasts(v);
            CHECK(h.size() == 3 && Count(v, T::Launch) == 3 && Count(v, T::Ended) == 1);
            for (const auto& x : v) if (x.e.type == T::Launch) CHECK(x.e.target == 2 && x.e.at.y > 30);
            for (const auto& x : h) CHECK(Flat(x.e.at, b[1].pos) < 1.5f + 2 * step && (step > 0.5f || x.t < 5));
        }
    }
    {   // rockets reach a small target too, and one that dies in flight
        for (int i = 0; i < 60; ++i) {
            CallIn c;
            std::vector<Body> b{{1, {ahead.x + 24 * std::cos(float(i)), 4, ahead.z + 24 * std::sin(float(i))}}};
            c.Start(Default(Kind::Talon), me, ahead);
            const bool dies = i % 2;
            for (const auto& x : blasts(Run(c, b, dt, [&](float t) { if (dies && t > 2.6f) b[0].alive = false; }))) if (!dies || x.e.index == 0) CHECK(Flat(x.e.at, b[0].pos) < 1.5f);
            CHECK(!c.active());
        }
    }
    {   // Skyfire Lance: walks at its speed to the nearest foe, burns it, goes on to the next when it dies
        for (const float step : {1.f / 144, 1.f / 60, 1.f / 10}) {
            CallIn c;
            std::vector<Body> b{{1, {104, 4, 38}}, {2, {112, 4, 38}}, {3, {200, 4, 38}}, {4, {101, 4, 38}, true, true}};
            c.Start(Default(Kind::Skylance), me, ahead);
            P3 last = ahead;
            bool first = false, second = false;
            const auto v = Run(c, b, step, [&](float t) { if (t > 6) b[0].alive = false; });
            float seen = -1;
            for (const auto& x : v) if (x.e.type == T::Burn) {
                if (seen >= 0) CHECK(Flat(x.e.at, last) <= 4 * 0.25f + 0.1f);                     // 4 m/s, no jumps
                last = x.e.at; seen = x.t;
                first |= Flat(x.e.at, b[0].pos) < 0.1f; second |= Flat(x.e.at, b[1].pos) < 0.1f;
                CHECK(x.e.at.x <= 112.1f);                                                        // never to the one out of reach
            }
            CHECK(first && second && Count(v, T::Burn) == 48 && Count(v, T::Blast) == 0);
            CHECK(Near(When(v, T::Ended) - When(v, T::Ready), 12, 0.12f));
        }
        CallIn c;
        c.Start(Default(Kind::Skylance), me, ahead);
        for (const auto& x : Run(c, none, dt)) if (x.e.type == T::Burn) CHECK(Near(Flat(x.e.at, ahead), 0));  // nobody: stays on the beacon
    }
    {   // every shell is announced once, half a second before it lands and where it lands
        for (const Kind k : {Kind::Titan, Kind::Marching, Kind::IronRain, Kind::Scatter, Kind::Widowbell}) {
            CallIn c;
            c.Start(Default(k), me, ahead, 5);
            const auto v = Run(c, none, dt);
            const auto b = blasts(v);
            CHECK(Count(v, T::Falling) == Default(k).blasts);
            for (const auto& x : v) if (x.e.type == T::Falling) {
                CHECK(x.e.in <= kFall && x.e.in > kFall - 0.05f && Near(Flat(x.e.at, b[size_t(x.e.index)].e.at), 0));
                if (k != Kind::Widowbell) CHECK(Near(b[size_t(x.e.index)].t - x.t, kFall, 0.04f));
            }
        }
    }
    {   // the origin moves while everything is under way; one at a time; broken data
        CallIn c;
        std::vector<Body> b{{1, {104, 4, 38}}};
        c.Start(Default(Kind::Talon), me, ahead);
        while (c.rockets().size() < 2) c.Tick(dt, b);
        const P3 r = c.rockets()[0].pos;
        c.Shift(-512, 256); b[0].pos.x -= 512; b[0].pos.z += 256;
        CHECK(Near(c.rockets()[0].pos.x, r.x - 512) && Near(c.rockets()[0].pos.z, r.z + 256));
        CHECK(!c.Start(Default(Kind::Titan), me, ahead));
        for (const auto& x : blasts(Run(c, b, dt))) CHECK(Flat(x.e.at, b[0].pos) < 1.5f);
        c.Start(Default(Kind::Titan), me, ahead); c.Stop(); CHECK(c.Tick(dt, b).empty());
        for (int k = int(Kind::Skylance); k <= int(Kind::Talon); ++k) {
            const float nan = std::numeric_limits<float>::quiet_NaN();
            for (const float bad : {nan, -5.f, 0.f, 1e9f}) for (const int n : {-3, 0, 1, 2, 1000}) {
                Spec s = Default(Kind(k));
                s.radius = s.duration = s.interval = s.length = s.width = s.area = s.speed = s.homing = s.fuse = bad; s.blasts = n; s.rows = n;
                CallIn d;
                d.Start(s, me, ahead);
                const auto v = Run(d, b, 0.1f, [](float) {}, 600);
                CHECK(!d.active() && Count(v, T::Ended) == 1);
                for (const auto& x : v) CHECK(std::isfinite(x.e.at.x) && std::isfinite(x.e.at.z));
            }
        }
        CHECK(KindOf("st_titan") == Kind::Titan && KindOf("widowbell") == Kind::Widowbell && Strike(Kind::Talon) && !Strike(Kind::Hearth));
        CHECK(ShakeAt(0, 6) > ShakeAt(20, 6) && ShakeAt(500, 14) == 0 && ShakeAt(0, 14) <= 0.35f);
    }
    std::printf("%s: %d checks, %d failed\n", g_bad ? "FAILED" : "ok", g_checks, g_bad);
    return g_bad != 0;
}
