#pragma once
// Minecraft's thrown trident with Loyalty (ThrownTrident / AbstractArrow, 26.3), in metres and seconds. Pure rules, tests/gunner_test.cpp.
// Flight: 2.5 blocks per tick, gravity 0.05 per tick^2, drag 0.99 per tick. After a body it drops almost dead and turns back; in the ground it
// turns back after 4 ticks. Return: through walls, each tick velocity * 0.95 + 0.05 * loyalty toward the owner. Ours: also after 1.6 s of flight.
#include <algorithm>
#include <cmath>
namespace trident {
struct V { float x = 0, y = 0, z = 0; };
constexpr float kTick = 0.05f, kSpeed = 2.5f, kGravity = 0.05f, kDrag = 0.99f, kCatch = 1.1f, kFlight = 1.6f, kLost = 8;
enum class Phase { Out, Stuck, Back, Home };
struct Thrown {
    V at, prev, vel;                                   // vel in blocks per tick
    Phase phase = Phase::Out;
    float age = 0, wait = 0, carry = 0;
    int loyalty = 1;
    float partial() const { return std::clamp(carry / kTick, 0.f, 1.f); }
    V shown() const { const float k = partial(); return {prev.x + (at.x - prev.x) * k, prev.y + (at.y - prev.y) * k, prev.z + (at.z - prev.z) * k}; }
};
inline Thrown Throw(const V& from, const V& unit, int loyalty) {
    Thrown t; t.at = t.prev = from; t.vel = {unit.x * kSpeed, unit.y * kSpeed, unit.z * kSpeed}; t.loyalty = std::max(1, loyalty); return t;
}
inline void Struck(Thrown& t) { t.vel = {t.vel.x * -0.01f, t.vel.y * -0.1f, t.vel.z * -0.01f}; t.phase = Phase::Back; t.wait = 0; }   // met a body
inline void Stick(Thrown& t, const V& where) { t.at = where; t.phase = Phase::Stuck; t.wait = 0; }                                   // met the world
// one game tick; `owner` = the hand that threw it. The caller tests prev -> at for bodies and walls while the phase is Out.
inline void Step(Thrown& t, const V& owner) {
    t.prev = t.at; t.age += kTick;
    if (t.phase == Phase::Out) {
        t.at = {t.at.x + t.vel.x, t.at.y + t.vel.y, t.at.z + t.vel.z};
        t.vel = {t.vel.x * kDrag, t.vel.y * kDrag - kGravity, t.vel.z * kDrag};
        if (t.age >= kFlight) { t.phase = Phase::Back; }
    } else if (t.phase == Phase::Stuck) {
        if ((t.wait += kTick) > 4 * kTick) { t.phase = Phase::Back; t.vel = {}; }
    } else if (t.phase == Phase::Back) {
        const V to{owner.x - t.at.x, owner.y - t.at.y, owner.z - t.at.z};
        const float far_ = std::sqrt(to.x * to.x + to.y * to.y + to.z * to.z), step = std::sqrt(t.vel.x * t.vel.x + t.vel.y * t.vel.y + t.vel.z * t.vel.z);
        if (far_ < kCatch || step >= far_ || t.age > kLost) { t.phase = Phase::Home; t.at = owner; return; }
        const float a = 0.05f * float(t.loyalty) / far_;
        t.vel = {t.vel.x * 0.95f + to.x * a, t.vel.y * 0.95f + to.y * a, t.vel.z * 0.95f + to.z * a};
        t.at = {t.at.x + t.vel.x, t.at.y + t.vel.y, t.at.z + t.vel.z};
    }
}

// ---- who may throw, and why not -------------------------------------------------------------------------------------------------------
// A press of the strong attack, the skill or (keyboard) the right mouse button asks for a throw. The game's own animation is given a moment to start by
// itself; then our event asks for it; if the engine does not answer, the trident flies without it.
enum class Button { None, Strong, Skill, Mouse, Lab };
inline const char* Name(Button b) { static constexpr const char* n[] = {"-", "strong attack", "skill button", "right mouse button", "lab"}; return n[int(b)]; }
enum class Act { None, Wait, Event, Bare, Refuse };
struct Now { bool away = false, menu = false, dead = false, casting = false; int anim = 0; };     // casting: an animation of ours that will release (or released) it
struct Ask {
    Button button = Button::None; float age = 0; bool asked = false, seen = false, busy = false;      // busy: when it was pressed
    float patience() const { return button == Button::Mouse || button == Button::Lab ? 0.f : 0.18f; }
};
constexpr float kAnswer = 0.3f, kGiveUp = 1.f;
// standing, walking, running (class * 1000000 + id, or the plain id): nothing keeps the player from throwing
inline bool Idle(int anim) { const int a = anim % 1000000; return a >= 0 && (a < 1000 || (a >= 20000 && a < 27000)); }
inline const char* Busy(int anim) {
    const int a = anim % 1000000;
    if (a >= 27000 && a < 28000) return "dodging";
    if (a >= 30000 && a < 36000) return "attacking";
    if (a >= 40000 && a < 60000) return "using something";
    if (a >= 1000 && a < 20000) return "hurt or down";
    return "busy";
}
inline Act Decide(Ask& ask, const Now& now, float dt, const char*& why) {
    why = "";
    if (ask.button == Button::None) return Act::None;
    if (now.menu) { why = "a menu is open"; return Act::Refuse; }
    if (now.dead) { why = "dead"; return Act::Refuse; }
    if (now.away) { why = "it is still away"; return Act::Refuse; }
    if (now.casting) return Act::None;                               // the animation throws it at its release time
    if (!ask.seen) { ask.seen = true; ask.busy = !Idle(now.anim); }
    ask.age += dt;
    if (ask.asked) {
        if (ask.age < kAnswer) return Act::Wait;
        if (Idle(now.anim)) return Act::Bare;
        why = Busy(now.anim); return Act::Refuse;
    }
    if (Idle(now.anim)) ask.busy = false;
    else if (!ask.busy && ask.button != Button::Strong) { why = "the button did something else"; return Act::Refuse; }     // a shield's own skill
    if (ask.age < ask.patience()) return Act::Wait;
    if (Idle(now.anim)) { ask.asked = true; ask.age = 0; return Act::Event; }
    if (ask.age > kGiveUp) { why = Busy(now.anim); return Act::Refuse; }
    return Act::Wait;                                                // buffered until the dodge or stab is over
}
// a landing after the throw in the air plays the ground clip as well: it only throws when the air one did not
inline bool Landing(int anim) { const int a = anim % 1000000; return a == 31270 || a == 33270; }
}  // namespace trident
