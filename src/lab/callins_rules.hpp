#pragma once
// Nightwatch call-in rules without any game access (tests/callins_test.cpp; contracts: docs/NIGHTWATCH_GUNS.md for the four
// old call-ins, docs/GUNS_V2.md for the eight strikes): beacon flight, warning, blast patterns, the walking beam, homing
// rockets, lantern targets, hearth ticks, one call-in at a time. src/lab/callins.cpp feeds it the
// bodies near the player and turns the events into damage, healing, sound and drawing.
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <deque>
#include <numeric>
#include <optional>
#include <string_view>
#include <vector>

namespace nbl::lab::callins {

struct P3 { float x = 0, y = 0, z = 0; };
inline float Flat(const P3& a, const P3& b) { return std::hypot(a.x - b.x, a.z - b.z); }

enum class Kind { FallingStar, Ploughline, Lantern, Hearth, Skylance, Titan, Marching, Judgement, IronRain, Widowbell, Scatter, Talon };
inline constexpr std::array<const char*, 12> kKeys{"ci_fallingstar", "ci_ploughline", "ci_lantern", "ci_hearth", "st_skylance", "st_titan",
                                                   "st_marching", "st_judgement", "st_ironrain", "st_widowbell", "st_scatter", "st_talon"};
inline bool Strike(Kind k) { return k >= Kind::Skylance; }
inline std::optional<Kind> KindOf(std::string_view key) {
    for (size_t i = 0; i < kKeys.size(); ++i)
        if (key == kKeys[i] || key == std::string_view(kKeys[i]).substr(3)) return Kind(i);
    return std::nullopt;
}

struct Spec {
    Kind kind = Kind::FallingStar;
    float delay = 2.5f, radius = 6;                    // landing -> effect; blast / healing radius
    int blasts = 1; float length = 0, interval = 0;    // blast line; all blasts of a strike together
    int rows = 1; float width = 0, area = 0;           // marching / scatter: across the throw; circle the shells fall in
    float fuse = 0;                                    // widowbell: lies there this long
    float speed = 0, homing = 0;                       // beam, rocket: m/s; rocket: degrees per second
    float duration = 0, range = 0, rate = 0;           // standing devices
    float damage = 0, edge = 0.5f;                     // at level 15; part of it left at the blast's edge
    float share = 0;                                   // one hit takes at least this part of the foe's full HP: strong in every loop
    float heal = 0;                                    // part of max HP per second
    float throwRange = 30, throwAhead = 12;
    int hitEffect = 0;
};
inline Spec Default(Kind k) {
    Spec s;
    s.kind = k;
    switch (k) {
    case Kind::FallingStar: s.damage = 6000; break;
    case Kind::Ploughline: s.delay = 2; s.radius = 3; s.blasts = 7; s.length = 24; s.interval = 0.12f; s.damage = 1300; s.edge = 0.6f; break;
    case Kind::Lantern: s.delay = 0.6f; s.radius = 0; s.blasts = 0; s.duration = 25; s.range = 25; s.rate = 3; s.damage = 60; break;
    case Kind::Hearth: s.delay = 0.6f; s.radius = 5; s.blasts = 0; s.duration = 12; s.heal = 0.02f; s.throwAhead = 6; break;
    case Kind::Skylance: s.delay = 2; s.radius = 3; s.blasts = 0; s.duration = 12; s.rate = 4; s.speed = 4; s.range = 30; s.damage = 95; s.edge = 0.6f; break;
    case Kind::Titan: s.blasts = 15; s.duration = 12; s.area = 20; s.damage = 1700; s.edge = 0.4f; break;
    case Kind::Marching: s.delay = 2; s.radius = 5; s.rows = 5; s.blasts = 20; s.duration = 8; s.length = 40; s.width = 18; s.interval = 0.15f; s.damage = 1500; break;
    case Kind::Judgement: s.delay = 1.5f; s.radius = 1.5f; s.range = 40; s.damage = 4800; s.edge = 1; break;
    case Kind::IronRain: s.delay = 1.5f; s.radius = 2.5f; s.blasts = 60; s.duration = 5; s.area = 10; s.damage = 420; s.edge = 0.6f; break;
    case Kind::Widowbell: s.delay = 2; s.radius = 14; s.fuse = 1; s.damage = 4500; s.edge = 0.35f; break;
    case Kind::Scatter: s.delay = 1.5f; s.radius = 3.5f; s.blasts = 20; s.duration = 1.2f; s.length = 16; s.width = 30; s.damage = 750; break;
    case Kind::Talon: s.delay = 1.5f; s.radius = 3; s.blasts = 3; s.interval = 0.35f; s.range = 25; s.homing = 180; s.speed = 70; s.damage = 1200; break;
    }
    return s;
}
// Data files are hand-edited: keep every number in a range the rules can run.
inline Spec Sane(Spec s) {
    auto fix = [](float& v, float lo, float hi) { v = std::isfinite(v) ? std::clamp(v, lo, hi) : lo; };
    fix(s.delay, 0, 30); fix(s.radius, 0, 30); fix(s.length, 0, 100); fix(s.interval, 0, 5); fix(s.duration, 0, 120);
    fix(s.range, 0, 60); fix(s.rate, 0, 20); fix(s.damage, 0, 1e6f); fix(s.edge, 0, 1); fix(s.share, 0, 1); fix(s.heal, 0, 1);
    fix(s.throwRange, 1, 60); fix(s.throwAhead, 0, s.throwRange);
    fix(s.width, 0, 100); fix(s.area, 0, 60); fix(s.fuse, 0, 10); fix(s.speed, 0, 200); fix(s.homing, 0, 720);
    s.blasts = std::clamp(s.blasts, 0, 100);
    s.rows = std::clamp(s.rows, 1, std::max(1, s.blasts));
    if (s.kind == Kind::Judgement) s.blasts = 1;
    if (s.kind == Kind::Talon) s.speed = std::max(s.speed, 10.f);
    if (s.kind == Kind::Marching) {                    // whole rows; a row ends before the next one starts
        const int across = std::max(1, s.blasts / s.rows);
        s.blasts = across * s.rows;
        s.duration = std::max(s.duration, float(s.rows - 1) * s.interval * float(across));
    }
    return s;
}

// Part of the full damage at levels 1-15: the shape of the bowguns' run curve (daybreak_damage.json 91020000).
inline constexpr std::array<float, 15> kLevelCurve{.481f, .661f, .697f, .732f, .762f, .789f, .815f, .841f, .866f, .892f, .918f, .943f, .963f, .983f, 1.f};
inline float AtLevel(const std::array<float, 15>& curve, int level) { return curve[size_t(std::clamp(level, 1, 15) - 1)]; }

struct Body { uint64_t id = 0; P3 pos; bool alive = true, player = false; float radius = 0.5f, height = 2; float power = 0; };  // power: full HP
inline bool Foe(const Body& b) { return b.alive && !b.player; }  // the only door to damage: a player never passes

struct Hit { uint64_t id = 0; float damage = 0; };
inline constexpr float kBlastHeight = 4;  // a blast reaches this far above and below its centre
inline std::vector<Hit> BlastHits(const std::vector<Body>& bodies, const P3& at, float radius, float damage, float edge, float share = 0) {
    std::vector<Hit> hits;
    for (const auto& b : bodies) {
        if (!Foe(b) || at.y + kBlastHeight < b.pos.y || at.y - kBlastHeight > b.pos.y + b.height) continue;
        const float d = std::max(0.f, Flat(b.pos, at) - b.radius);
        if (d > radius) continue;
        const float k = radius > 0 ? std::clamp((d / radius - 0.5f) * 2, 0.f, 1.f) : 0;  // full in the inner half
        hits.push_back({b.id, std::max(damage, share * b.power) * (1 - k * (1 - edge))});
    }
    return hits;
}
inline constexpr float kLanternHeight = 12;
inline const Body* NearestFoe(const std::vector<Body>& bodies, const P3& at, float range) {
    const Body* best = nullptr;
    float bestD = range;
    for (const auto& b : bodies) {
        if (!Foe(b) || std::abs(b.pos.y - at.y) > kLanternHeight) continue;
        const float d = Flat(b.pos, at);
        if (d <= bestD && (!best || d < bestD)) best = &b, bestD = d;
    }
    return best;
}

inline constexpr float kStrikeHeight = 25;
// Strongest = most full HP; largest = biggest body, among equals the one with more HP.
template <class F> const Body* BestFoe(const std::vector<Body>& bodies, const P3& at, float range, F worth) {
    const Body* best = nullptr;
    for (const auto& b : bodies)
        if (Foe(b) && std::abs(b.pos.y - at.y) <= kStrikeHeight && Flat(b.pos, at) <= range && (!best || worth(b) > worth(*best))) best = &b;
    return best;
}
inline const Body* StrongestFoe(const std::vector<Body>& bodies, const P3& at, float range) { return BestFoe(bodies, at, range, [](const Body& b) { return b.power; }); }
inline const Body* LargestFoe(const std::vector<Body>& bodies, const P3& at, float range) {
    return BestFoe(bodies, at, range, [](const Body& b) { return b.radius * b.radius * b.height * 1e3f + std::min(b.power, 1e6f) * 1e-4f; });
}

// The foe the player looks at: smallest angle off the view direction. The camera holds a locked-on foe near the middle
// of the view, so this also answers for lock-on (the DLL has no verified address for the lock-on target itself).
inline const Body* AimedFoe(const std::vector<Body>& bodies, const P3& player, const P3& eye, const P3& forward, float range, float maxDegrees = 12) {
    const Body* best = nullptr;
    float bestCos = std::cos(maxDegrees * 0.0174533f);
    for (const auto& b : bodies) {
        if (!Foe(b) || Flat(b.pos, player) > range) continue;
        const P3 v{b.pos.x - eye.x, b.pos.y + b.height * 0.5f - eye.y, b.pos.z - eye.z};
        const float len = std::sqrt(v.x * v.x + v.y * v.y + v.z * v.z);
        if (len < 0.01f) continue;
        const float c = (v.x * forward.x + v.y * forward.y + v.z * forward.z) / len;
        if (c >= bestCos) best = &b, bestCos = c;
    }
    return best;
}
inline P3 ClampThrow(const P3& from, P3 to, float range) {
    const float d = Flat(from, to);
    if (d > range && d > 0) { to.x = from.x + (to.x - from.x) * range / d; to.z = from.z + (to.z - from.z) * range / d; }
    return to;
}

inline float FlightTime(const P3& from, const P3& to) { return std::clamp(Flat(from, to) / 18.f, 0.35f, 1.4f); }
inline P3 FlightAt(const P3& from, const P3& to, float k) {  // k 0-1: an arc that starts and ends exactly on its points
    k = std::clamp(k, 0.f, 1.f);
    const float arc = 1.f + Flat(from, to) * 0.12f;
    return {from.x + (to.x - from.x) * k, from.y + (to.y - from.y) * k + arc * 4 * k * (1 - k), from.z + (to.z - from.z) * k};
}
inline float Chance(uint32_t seed, uint32_t i) {  // 0..1, always the same for the same seed
    uint32_t h = seed * 374761393u + i * 668265263u + 1013904223u;
    h = (h ^ (h >> 13)) * 1274126177u;
    return float((h ^ (h >> 16)) & 0xFFFFFF) / float(0x1000000);
}
// Kinds whose blasts are all known when the beacon lands: their marks can be drawn ahead.
inline bool Planned(Kind k) {
    return k == Kind::FallingStar || k == Kind::Ploughline || k == Kind::Titan || k == Kind::Marching || k == Kind::IronRain || k == Kind::Widowbell || k == Kind::Scatter;
}
// Blast centres: from the beacon away from the thrower. The seed only matters for the scattered patterns.
inline P3 BlastAt(const Spec& s, const P3& at, const P3& dir, int i, uint32_t seed = 1) {
    const auto put = [&](float ahead, float side) { return P3{at.x + dir.x * ahead - dir.z * side, at.y, at.z + dir.z * ahead + dir.x * side}; };
    const float along = s.blasts > 1 ? float(i) / float(s.blasts - 1) : 0;
    switch (s.kind) {
    case Kind::Titan: case Kind::IronRain: {  // random, but every ring of the circle gets its share: no empty half, no heap
        int step = std::max(1, int(float(s.blasts) * 0.618f));
        while (std::gcd(step, s.blasts) != 1) ++step;
        const auto n = uint32_t(i) * 2;
        const int slot = int((int64_t(i) * step + int64_t(Chance(seed, 9999) * float(s.blasts))) % s.blasts);
        const float r = s.area * std::sqrt((float(slot) + Chance(seed, n)) / float(s.blasts)), a = Chance(seed, n + 1) * 6.2831853f;
        return put(std::cos(a) * r, std::sin(a) * r);
    }
    case Kind::Marching: {  // row after row away from the thrower, each swept across, the sweep turning round
        const int across = std::max(1, s.blasts / s.rows), row = i / across, c = row % 2 ? across - 1 - i % across : i % across;
        return put(s.rows > 1 ? s.length * float(row) / float(s.rows - 1) : 0, across > 1 ? s.width * (float(c) / float(across - 1) - 0.5f) : 0);
    }
    case Kind::Scatter: {   // one pass across the throw, three lanes deep
        const float lane = float(i % 3 - 1) * s.length / 3 + (Chance(seed, uint32_t(i)) - 0.5f) * s.length / 3;
        return put(lane, s.width * (along - 0.5f));
    }
    case Kind::Widowbell: case Kind::Judgement: case Kind::Talon: return at;
    default: return put(s.length * along, 0);
    }
}
// Seconds after the warning; never falls with i.
inline float BlastTime(const Spec& s, int i, uint32_t seed = 1) {
    const float step = s.blasts > 1 ? s.duration / float(s.blasts - 1) : 0;
    switch (s.kind) {
    case Kind::Titan: return step * (float(i) + (i > 0 && i < s.blasts - 1 ? (Chance(seed, uint32_t(i) + 5000) - 0.5f) * 0.8f : 0));
    case Kind::IronRain: case Kind::Scatter: return step * float(i);
    case Kind::Marching: {
        const int across = std::max(1, s.blasts / s.rows);
        return (s.rows > 1 ? s.duration * float(i / across) / float(s.rows - 1) : 0) + s.interval * float(i % across);
    }
    case Kind::Widowbell: return s.fuse;
    default: return s.interval * float(i);
    }
}
inline constexpr float kFall = 0.5f;  // a shell is seen (and spawned) this long before it lands
inline float LandTime(const Spec& s, int i, uint32_t seed = 1) { return s.kind == Kind::Widowbell ? 0 : BlastTime(s, i, seed); }

struct Rocket { P3 pos, dir, goal; uint64_t target = 0; float age = 0; int index = 0; };
inline P3 Toward(const P3& a, const P3& b) {
    const P3 v{b.x - a.x, b.y - a.y, b.z - a.z};
    const float n = std::sqrt(v.x * v.x + v.y * v.y + v.z * v.z);
    return n > 1e-4f ? P3{v.x / n, v.y / n, v.z / n} : P3{0, -1, 0};
}
inline P3 Turn(const P3& from, const P3& to, float radians) {  // unit vectors: from, turned toward `to` by at most this much
    const float c = std::clamp(from.x * to.x + from.y * to.y + from.z * to.z, -1.f, 1.f), whole = std::acos(c);
    if (whole <= radians || whole < 1e-4f) return to;
    if (whole > 3.1f) return Toward({}, {from.x + radians * 0.3f, from.y - radians, from.z});  // straight back: any way round
    const float a = std::sin(whole - radians) / std::sin(whole), b = std::sin(radians) / std::sin(whole);
    return Toward({}, {from.x * a + to.x * b, from.y * a + to.y * b, from.z * a + to.z * b});
}

struct Event {
    enum class Type { Landed, Blast, Ready, Shot, Heal, Ended, Falling, Burn, Launch } type = Type::Landed;
    P3 at;
    uint64_t target = 0;   // Shot; Blast of the spike: the one it was meant for
    float heal = 0;        // Heal: part of max HP
    int index = 0;         // Blast / Falling / Burn / Launch / Heal number
    float in = 0;          // Falling: seconds until it lands
};

class CallIn {
public:
    static constexpr float kHealStep = 0.5f;
    enum class Phase { Off, Flight, Warning, Running };

    bool Start(const Spec& s, const P3& from, const P3& to, uint32_t seed = 1) {
        if (active()) return false;
        s_ = Sane(s);
        from_ = from;
        at_ = ClampThrow(from, to, s_.throwRange);
        const float d = Flat(from_, at_);
        dir_ = d > 0.01f ? P3{(at_.x - from_.x) / d, 0, (at_.z - from_.z) / d} : P3{0, 0, -1};
        phase_ = Phase::Flight;
        t_ = 0;
        next_ = fall_ = 0;
        due_ = sim_ = 0;
        steps_ = 0;
        seed_ = seed;
        rockets_.clear();
        prey_ = 0;
        aim_.reset();
        return true;
    }
    void Stop() { phase_ = Phase::Off; }
    void SetHeight(float y) { if (phase_ == Phase::Flight) at_.y = y; }  // the ground under the landing point, once known
    void Shift(float dx, float dz) { 
        const auto move = [&](P3& p) { p.x += dx; p.z += dz; };
        move(from_); move(at_); move(beam_);
        if (aim_) move(*aim_);
        for (auto& r : rockets_) move(r.pos), move(r.goal);
    }

    bool active() const { return phase_ != Phase::Off; }
    Phase phase() const { return phase_; }
    const Spec& spec() const { return s_; }
    const P3& at() const { return at_; }
    const P3& dir() const { return dir_; }
    float t() const { return t_; }                     // seconds in this phase
    int fired() const { return next_; }                // blasts done
    P3 blast(int i) const { return BlastAt(s_, at_, dir_, i, seed_); }
    float landsIn(int i) const { return LandTime(s_, i, seed_) + (phase_ == Phase::Running ? -t_ : s_.delay - (phase_ == Phase::Warning ? t_ : 0)); }  // until shell i lands
    const P3& beam() const { return beam_; }           // skylance: foot of the beam
    const std::vector<Rocket>& rockets() const { return rockets_; }
    const std::optional<P3>& aim() const { return aim_; }  // spike and rockets: who they are meant for, while the warning runs
    P3 beacon() const { return phase_ == Phase::Flight ? FlightAt(from_, at_, t_ / FlightTime(from_, at_)) : at_; }
    float warning() const { return phase_ == Phase::Warning && s_.delay > 0 ? std::clamp(t_ / s_.delay, 0.f, 1.f) : 0; }

    // One frame. Time left over in a phase carries into the next one, so long frames move no blast and drop no shot.
    std::vector<Event> Tick(float dt, const std::vector<Body>& bodies) {
        std::vector<Event> out;
        if (!active() || !(dt > 0)) return out;
        t_ += dt;
        if (phase_ == Phase::Flight) {
            const float need = FlightTime(from_, at_);
            if (t_ < need) return out;
            Enter(Phase::Warning, need);
            out.push_back({Event::Type::Landed, at_});
        }
        if (s_.kind == Kind::Judgement || s_.kind == Kind::Talon) {
            const Body* foe = Pick(bodies);
            aim_ = foe ? std::optional<P3>(foe->pos) : std::nullopt;
        }
        if (Planned(s_.kind)) Fall(out);
        if (phase_ == Phase::Warning) {
            if (t_ < s_.delay) return out;
            Enter(Phase::Running, s_.delay);
            out.push_back({Event::Type::Ready, at_});
        }
        if (s_.kind == Kind::Judgement) {
            const Body* foe = Pick(bodies);
            out.push_back({Event::Type::Blast, foe ? foe->pos : at_, foe ? foe->id : 0, 0, 0});
            next_ = 1;
            End(out);
            return out;
        }
        if (s_.kind == Kind::Skylance || s_.kind == Kind::Talon) {
            for (; float(steps_ + 1) * kStep <= t_ + 1e-4f && active(); sim_ = float(++steps_) * kStep) s_.kind == Kind::Skylance ? Walk(bodies, out) : Fly(bodies, out);
            return out;
        }
        if (Planned(s_.kind)) {
            while (next_ < s_.blasts && t_ + 1e-4f >= BlastTime(s_, next_, seed_)) {
                out.push_back({Event::Type::Blast, blast(next_), 0, 0, next_});
                ++next_;
            }
            if (next_ >= s_.blasts) End(out);
            return out;
        }
        const float until = std::min(t_, s_.duration);
        if (s_.kind == Kind::Lantern && s_.rate > 0) {
            while (due_ < until) {
                const Body* foe = NearestFoe(bodies, at_, s_.range);
                if (!foe) { due_ = until; break; }     // nobody: ready to shoot at once, no saved-up shots
                out.push_back({Event::Type::Shot, foe->pos, foe->id, 0, next_++});
                due_ += 1 / s_.rate;
            }
        } else if (s_.kind == Kind::Hearth) {
            while (kHealStep * float(next_ + 1) <= until + 1e-4f) {
                ++next_;
                out.push_back({Event::Type::Heal, at_, 0, s_.heal * kHealStep, next_});
            }
        }
        if (t_ >= s_.duration) End(out);
        return out;
    }

private:
    static constexpr float kStep = 1.f / 60;           // the beam and the rockets move in steps of their own: same way at any frame rate
    const Body* Pick(const std::vector<Body>& bodies) const { return s_.kind == Kind::Talon ? LargestFoe(bodies, at_, s_.range) : StrongestFoe(bodies, at_, s_.range); }
    void Fall(std::vector<Event>& out) {
        while (fall_ < s_.blasts && landsIn(fall_) <= kFall) {
            if (const float left = landsIn(fall_); left > 0.05f) out.push_back({Event::Type::Falling, blast(fall_), 0, 0, fall_, left});  // else it is down already
            ++fall_;
        }
    }
    // To the nearest foe around the beacon, stays on it until it dies, then to the next.
    void Walk(const std::vector<Body>& bodies, std::vector<Event>& out) {
        if (sim_ == 0) beam_ = at_;
        const Body* foe = nullptr;
        for (const auto& b : bodies) if (b.id == prey_ && Foe(b) && Flat(b.pos, at_) <= s_.range) foe = &b;
        if (!foe) {
            float best = 1e9f;
            for (const auto& b : bodies)
                if (Foe(b) && Flat(b.pos, at_) <= s_.range && std::abs(b.pos.y - at_.y) <= kStrikeHeight && Flat(b.pos, beam_) < best) foe = &b, best = Flat(b.pos, beam_);
            prey_ = foe ? foe->id : 0;
        }
        if (foe) {
            const float d = Flat(beam_, foe->pos), k = d > 1e-3f ? std::min(1.f, s_.speed * kStep / d) : 1;
            beam_ = {beam_.x + (foe->pos.x - beam_.x) * k, beam_.y + (foe->pos.y - beam_.y) * k, beam_.z + (foe->pos.z - beam_.z) * k};
        }
        if (s_.rate > 0 && sim_ + 1e-4f >= float(next_) / s_.rate && sim_ < s_.duration - 1e-3f) out.push_back({Event::Type::Burn, beam_, 0, 0, next_++});
        if (sim_ + kStep >= s_.duration - 1e-3f) End(out);
    }
    void Fly(const std::vector<Body>& bodies, std::vector<Event>& out) {
        if (next_ < s_.blasts && sim_ + 1e-4f >= s_.interval * float(next_)) {
            const Body* foe = Pick(bodies);
            const float side = float(next_) - float(s_.blasts - 1) / 2;
            Rocket r;
            r.pos = {at_.x - dir_.x * 28 - dir_.z * side * 7, at_.y + 38, at_.z - dir_.z * 28 + dir_.x * side * 7};  // from behind the thrower
            r.goal = foe ? foe->pos : at_;
            r.target = foe ? foe->id : 0;
            r.dir = Toward(r.pos, at_);
            r.index = next_++;
            out.push_back({Event::Type::Launch, r.pos, r.target, 0, r.index});
            rockets_.push_back(r);
        }
        for (auto& r : rockets_) {
            float lift = 0;
            for (const auto& b : bodies) if (b.id == r.target && Foe(b)) r.goal = b.pos, lift = b.height * 0.4f;  // dead or gone: to where it was
            const P3 goal{r.goal.x, r.goal.y + lift, r.goal.z}, d{goal.x - r.pos.x, goal.y - r.pos.y, goal.z - r.pos.z};
            const float way = std::sqrt(d.x * d.x + d.y * d.y + d.z * d.z), go = s_.speed * kStep;
            r.age += kStep;
            r.dir = Turn(r.dir, Toward(r.pos, goal), s_.homing * 0.0174533f * kStep * (way < 15 ? 4.f : 1.f));  // no circling round a small target
            r.pos = {r.pos.x + r.dir.x * go, r.pos.y + r.dir.y * go, r.pos.z + r.dir.z * go};
            if (way <= go + 0.6f || r.pos.y <= r.goal.y || r.age > 4) {
                const bool there = way <= go + 0.6f;
                out.push_back({Event::Type::Blast, {there ? goal.x : r.pos.x, r.goal.y, there ? goal.z : r.pos.z}, 0, 0, r.index});
                r.age = -1;
            }
        }
        std::erase_if(rockets_, [](const Rocket& r) { return r.age < 0; });
        if (next_ >= s_.blasts && rockets_.empty()) End(out);
    }
    void Enter(Phase p, float used) { phase_ = p; t_ -= used; }
    void End(std::vector<Event>& out) { phase_ = Phase::Off; out.push_back({Event::Type::Ended, at_}); }
    Spec s_;
    P3 from_, at_, dir_{0, 0, -1};
    Phase phase_ = Phase::Off;
    float t_ = 0, due_ = 0, sim_ = 0;
    int next_ = 0, fall_ = 0, steps_ = 0;
    uint32_t seed_ = 1;
    P3 beam_;
    uint64_t prey_ = 0;
    std::vector<Rocket> rockets_;
    std::optional<P3> aim_;
};

// Camera shake from a blast, metres: strongest next to it, gone some way off.
inline float ShakeAt(float distance, float radius) {
    const float reach = 25 + radius * 5, k = std::clamp(1 - distance / reach, 0.f, 1.f);
    return std::min(0.35f, 0.04f + radius * 0.02f) * k * k;
}


// Uses made while a call-in runs wait here, so that a rare item is never spent for nothing.
class Waiting {
public:
    void Push(Kind k) { if (queue_.size() < 8) queue_.push_back(k); }  // more than can be carried
    std::optional<Kind> Next(bool busy) {
        if (busy || queue_.empty()) return std::nullopt;
        const Kind k = queue_.front();
        queue_.pop_front();
        return k;
    }
    size_t size() const { return queue_.size(); }
    void Clear() { queue_.clear(); }
private:
    std::deque<Kind> queue_;
};

// Marker SpEffect on the player -> one use. `present`: nullopt = the effect list could not be read (keeps its state).
// A marker that is already there at the first look (after a load) is no use.
class Marker {
public:
    bool Update(std::optional<bool> present) {
        if (!present) return false;
        const bool used = *present && seen_ && !on_;
        on_ = *present;
        seen_ = true;
        return used;
    }
    void Forget() { on_ = seen_ = false; }
private:
    bool on_ = false, seen_ = false;
};

inline bool Heals(const Body& b, const P3& at, float radius) { return b.player && b.alive && Flat(b.pos, at) <= radius && std::abs(b.pos.y - at.y) <= 3; }
inline int Healed(int hp, int maxHp, float part) {  // never revives, never above max, never lowers
    if (hp <= 0 || hp >= maxHp || !(part > 0)) return hp;
    return std::min(maxHp, hp + std::max(1, int(std::lround(float(maxHp) * part))));
}
// HP left after a hit. Bosses keep 1: their scripts own the kill (same rule as src/poopreign/items.cpp).
inline int After(int hp, float damage, bool keepAlive) {
    if (hp <= 0) return hp;
    return std::max(keepAlive ? 1 : 0, hp - std::max(0, int(std::lround(damage))));
}

}  // namespace nbl::lab::callins
