#pragma once
// Bowgun rules without any game access (unit-tested by tests/mhw_bowgun_test.cpp): clip, fire rate, reload, ammo switch.
// src/lab/mhw_weapon.cpp feeds it the inputs and plays the clip that each Event asks for.
#include <algorithm>
#include <cmath>
#include <string>
#include <vector>

namespace nbl::lab::mhw_bowgun {

// recoil and reload differ per ammo type; hits: how often one shot may hurt the same enemy (pellets, piercing)
struct Ammo {
    std::string key, label; int clip = 1; float mv = 0;
    float nextShot = 0.333f, loadAt = 0.467f, reloadFree = 0.95f; int hits = 1; std::string reload = "reload";
    float speed = 110, range = 45;  // m/s, m (aim method B, the DLL's own shot)
};
// Special ammo: a stance (enter clip, loop, shot clip, leave clip) with its own rounds that recharges after use. A mine has no
// stance: enterFor = 0 and the shot clip is everything.
struct Special { Ammo ammo; int rounds = 0; float enterFor = 0, shotFor = 0.5f, leaveFor = 0, recharge = 60; };
struct Rules { std::vector<Ammo> ammo; Special special; };
struct Buttons { bool fire = false, reload = false, next = false, previous = false, special = false; };  // fire: held, the rest: pressed
enum class Event { None, Shot, Reload, Switched, Loaded, SpecialEnter, SpecialReady, SpecialShot, SpecialLeave, SpecialOver };

class Gun {
public:
    explicit Gun(Rules r = {}) : rules_(std::move(r)) { for (const auto& a : rules_.ammo) loaded_.push_back(a.clip); }
    bool ready() const { return !rules_.ammo.empty(); }
    size_t type() const { return type_; }
    const Ammo& ammo() const { return rules_.ammo[type_]; }
    int loaded() const { return ready() ? loaded_[type_] : 0; }
    bool reloading() const { return reload_ >= 0; }
    bool busy() const { return reloading() || wait_ > 0 || inSpecial(); }
    bool inSpecial() const { return phase_ != Phase::Off; }
    int specialRounds() const { return rounds_; }
    float recharge() const { return rules_.special.recharge > 0 ? cool_ / rules_.special.recharge : 0; }  // 1 = just used, 0 = ready

    // One frame. Holding fire repeats at the clip's own rate; an empty clip reloads on the next pull.
    Event Tick(const Buttons& b, float dt) {
        if (!ready()) return Event::None;
        wait_ = std::max(0.f, wait_ - dt);
        if (!inSpecial()) cool_ = std::max(0.f, cool_ - dt);
        if (inSpecial()) return TickSpecial(b, dt);
        if (reloading()) {
            const float before = reload_;
            reload_ += dt;
            const bool loads = before < ammo().loadAt && reload_ >= ammo().loadAt;
            if (loads) loaded_[type_] = ammo().clip;
            if (reload_ >= ammo().reloadFree) reload_ = -1;
            return loads ? Event::Loaded : Event::None;
        }
        if (wait_ > 0) return Event::None;
        if (b.special && rules_.special.rounds > 0 && cool_ <= 0) {
            rounds_ = rules_.special.rounds;
            if (rules_.special.enterFor <= 0) return FireSpecial();
            phase_ = Phase::Enter;
            left_ = rules_.special.enterFor;
            return Event::SpecialEnter;
        }
        if ((b.next || b.previous) && rules_.ammo.size() > 1) {
            const size_t n = rules_.ammo.size();
            type_ = (type_ + (b.next ? 1 : n - 1)) % n;
            return Event::Switched;
        }
        if ((b.reload && loaded_[type_] < ammo().clip) || (b.fire && loaded_[type_] == 0)) { reload_ = 0; return Event::Reload; }
        if (!b.fire) return Event::None;
        --loaded_[type_];
        wait_ = ammo().nextShot;
        return Event::Shot;
    }
    // A dodge, a hit reaction or putting the gun away: a reload that has not loaded yet is lost.
    // A special that was started counts as used.
    void Interrupt() { reload_ = -1; wait_ = 0; if (inSpecial()) End(); }

private:
    enum class Phase { Off, Enter, Ready, Shot, Leave };
    void End() { phase_ = Phase::Off; cool_ = rules_.special.recharge; rounds_ = 0; }
    Event FireSpecial() { phase_ = Phase::Shot; left_ = rules_.special.shotFor; --rounds_; return Event::SpecialShot; }
    Event Leave() {
        if (rules_.special.leaveFor <= 0) { End(); return Event::SpecialOver; }
        phase_ = Phase::Leave;
        left_ = rules_.special.leaveFor;
        return Event::SpecialLeave;
    }
    Event TickSpecial(const Buttons& b, float dt) {
        left_ -= dt;
        if (phase_ == Phase::Ready) return b.special ? Leave() : b.fire ? FireSpecial() : Event::None;
        if (left_ > 0) return Event::None;
        if (phase_ == Phase::Leave) { End(); return Event::SpecialOver; }
        if (phase_ == Phase::Shot && rounds_ <= 0) return Leave();
        if (phase_ == Phase::Shot && b.fire) return FireSpecial();
        phase_ = Phase::Ready;
        return Event::SpecialReady;
    }
    Rules rules_;
    std::vector<int> loaded_;
    size_t type_ = 0;
    float wait_ = 0, reload_ = -1, left_ = 0, cool_ = 0;
    int rounds_ = 0;
    Phase phase_ = Phase::Off;
};

// Aim method B: where does a segment first come within `radius` of an upright body (feet at b, `height` tall)?
// Returns the share 0..1 along the segment, or -1. Stepped at 5 cm or finer.
struct P3 { float x = 0, y = 0, z = 0; };
inline float HitBody(const P3& from, const P3& to, const P3& b, float height, float radius) {
    const float dx = to.x - from.x, dy = to.y - from.y, dz = to.z - from.z;
    const int n = std::clamp(int(std::sqrt(dx * dx + dy * dy + dz * dz) / 0.05f) + 1, 1, 2000);
    for (int i = 0; i <= n; ++i) {
        const float k = float(i) / float(n), x = from.x + dx * k - b.x, y = from.y + dy * k - b.y, z = from.z + dz * k - b.z;
        const float over = y - std::clamp(y, 0.f, height);
        if (x * x + z * z + over * over <= radius * radius) return k;
    }
    return -1;
}

}  // namespace nbl::lab::mhw_bowgun
