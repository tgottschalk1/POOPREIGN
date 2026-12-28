#pragma once
// Gun rules without any game access (docs/GUNS_V2.md, docs/NIGHTWATCH_GUNS.md; tests/gunner_test.cpp): ammo, fire rate, reloads, charge,
// spread, recoil, damage falloff, and how a gunner moves: stand, aim, dive, lie prone, side roll, get up.
// src/lab/gunner.cpp feeds it the inputs once per frame, plays the clip role it names and moves the player at its velocity.
// Yaw convention = the game's: 0 faces -Z, forward = (-sin yaw, -cos yaw), yaw grows to the RIGHT (left-handed world: facing -Z, right is -X).
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <string>
#include <utility>
#include <vector>

namespace nbl::lab::gunner_rules {

constexpr float kPi = 3.14159265f, kEps = 1e-5f;
struct V3 { float x = 0, y = 0, z = 0; };
inline V3 operator+(V3 a, V3 b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
inline V3 operator-(V3 a, V3 b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
inline V3 operator*(V3 a, float k) { return {a.x * k, a.y * k, a.z * k}; }
inline float Length(V3 a) { return std::sqrt(a.x * a.x + a.y * a.y + a.z * a.z); }
inline V3 Unit(V3 a) { const float n = Length(a); return n > kEps ? a * (1 / n) : V3{0, 0, -1}; }
inline float Wrap(float a) { while (a > kPi) a -= 2 * kPi; while (a < -kPi) a += 2 * kPi; return a; }
inline float YawOf(float x, float z) { return std::atan2(-x, -z); }
// Stick or keys (forward, to the right) as seen by a camera of this heading -> direction in the world. Right = the camera's own right row.
inline std::pair<float, float> StickWay(float yaw, float fwd, float side) {
    const float s = std::sin(yaw), c = std::cos(yaw);
    return {-s * fwd - c * side, -c * fwd + s * side};
}

// ---- the gun ------------------------------------------------------------------------------------------------------------------
// How the gun works. Auto and Belt fire while the trigger is held, the others once per pull; Bolt and Pump are worked after each shot.
// None: data of the first four guns, which knows no action: every gun repeats while the trigger is held.
enum class Action { None, Semi, Auto, Bolt, Pump, Break, Revolver, Belt, Rocket };
struct GunSpec {
    std::string key, name;
    Action action = Action::None;
    bool oneHanded = false;                    // the left hand is not on the gun
    float aimSpeed = -1;                       // share of the running speed while aiming; < 0: the shared one
    float zoom = 1;                            // magnification while aiming
    float homing = 0;                          // degrees per second towards the target of the shot
    float spreadProne = -1;                    // half cone lying and aiming; < 0: the shared share of spreadAim
    float recoilSide = 0;                      // degrees sideways per shot
    std::vector<std::pair<float, float>> pattern;  // sideways / up factors of shot 1, 2, ... in a row, then again from the start
    std::string reloadClip = "reload_mag";
    bool automatic = false, shells = false;    // shells: loaded one at a time
    int clip = 1, pellets = 1, pierce = 1;     // pierce: enemies one bullet may hurt
    float interval = 0.5f;                     // s between shots
    float damage = 1;                          // per pellet, before the level curve
    float spreadHip = 3, spreadAim = 0.5f;     // half cone, degrees
    float recoil = 0.5f, recoilMax = 6, recoilReturn = 12;  // degrees per shot / most / degrees per second back
    float speed = 150, range = 60, gravity = 0;             // m/s, m, m/s2 (lobbed canisters)
    float falloffFrom = 1000, falloffTo = 1000, falloffMin = 1;  // m, m, share of the damage left beyond
    float reloadLoad = 1.2f, reloadFree = 1.6f;             // magazine: loaded at / usable again at
    float shellIn = 0.4f, shellOne = 0.5f, shellOut = 0.35f;
    float charge = 0, chargeMin = 1;           // s for a full charge (0 = none), share of the damage uncharged
    float blast = 0, pushBack = 0;             // m, m
};
enum class GunEvent { None, Shot, Empty, ReloadStart, ShellIn, ShellLoaded, ReloadEnd, ChargeStart, Cycled };
constexpr float kCycleAt = 0.35f;              // share of the time between two shots at which the bolt / fore-end is pulled
constexpr float kPullKept = 0.18f;             // s a short pull just before the gun is ready again still counts
constexpr float kReloadBack = 0.35f;           // share of the time to `loaded` in which the old magazine is still in: a pull shoots


class Gun {
public:
    explicit Gun(GunSpec s = {}) : s_(std::move(s)), loaded_(s_.clip) {}
    const GunSpec& spec() const { return s_; }
    int loaded() const { return loaded_; }
    void Refill() { loaded_ = s_.clip; if (reloading()) phase_ = Phase::Ready; }
    bool reloading() const { return phase_ != Phase::Ready && phase_ != Phase::Charge; }
    bool charging() const { return phase_ == Phase::Charge; }
    float charge() const { return charging() && s_.charge > 0 ? std::min(1.f, t_ / s_.charge) : 0; }
    float lastCharge() const { return last_; }           // of the shot just fired, 0..1
    const char* reloadRole() const {
        return phase_ == Phase::Mag ? s_.reloadClip.c_str() : phase_ == Phase::In ? "reload_shell_in" : phase_ == Phase::One ? "reload_shell_one"
             : phase_ == Phase::Out ? "reload_shell_out" : "";
    }
    // Damage of one pellet of the last shot.
    float ShotDamage() const { return s_.damage * (s_.charge > 0 ? s_.chargeMin + (1 - s_.chargeMin) * last_ * last_ : 1); }

    // One frame. fire / reload: held. allowed: the body can use the gun now (not diving, rolling or getting up).
    GunEvent Tick(bool fire, bool reload, bool allowed, float dt) {
        const bool pulled = fire && !fireHeld_, asked = reload && !reloadHeld_;
        fireHeld_ = fire; reloadHeld_ = reload;
        // the remainder of the last frame counts: 9/s stays 9/s at any frame rate. An idle gun does not save up shots.
        const float waited = std::exchange(wait_, std::max(wait_, 0.f) - dt), pull = s_.interval * (1 - kCycleAt);
        const bool cycled = manual() && waited > pull && wait_ <= pull && phase_ == Phase::Ready;
        if (pulled) { armed_ = true; pullAge_ = 0; }    // a pull just before the gun is ready again still counts
        else if (!fire && ((pullAge_ += dt) > kPullKept || !perPull())) armed_ = false;
        if (!allowed) { Interrupt(); return GunEvent::None; }
        switch (phase_) {
        case Phase::Ready: break;
        case Phase::Charge:
            t_ += dt;
            if (fire) return GunEvent::None;            // a full charge is held until the trigger is let go
            last_ = std::min(1.f, t_ / s_.charge);
            return Fire();
        case Phase::Mag: {
            const float before = t_;
            if (pulled && loaded_ > 0 && t_ < s_.reloadLoad * kReloadBack) { phase_ = Phase::Ready; break; }  // shoot now: the magazine never left
            t_ += dt;
            const bool loads = before < s_.reloadLoad && t_ >= s_.reloadLoad;
            if (loads) loaded_ = s_.clip;
            if (t_ >= s_.reloadFree) { phase_ = Phase::Ready; return GunEvent::ReloadEnd; }
            return loads ? GunEvent::ShellLoaded : GunEvent::None;
        }
        case Phase::In: case Phase::One: case Phase::Out: {
            if (pulled && loaded_ > 0) { phase_ = Phase::Ready; break; }  // shoot now: the shell in the hand is lost
            t_ += dt;
            const float need = phase_ == Phase::In ? s_.shellIn : phase_ == Phase::One ? s_.shellOne : s_.shellOut;
            if (t_ + kEps < need) return GunEvent::None;
            t_ = std::max(0.f, t_ - need);
            if (phase_ == Phase::Out) { phase_ = Phase::Ready; return GunEvent::ReloadEnd; }
            const bool loads = phase_ == Phase::One;
            if (loads) ++loaded_;
            phase_ = loaded_ >= s_.clip ? Phase::Out : Phase::One;
            return loads ? GunEvent::ShellLoaded : GunEvent::ShellIn;
        }
        }
        if (reloadNext_ || (asked && loaded_ < s_.clip)) {
            reloadNext_ = false;
            t_ = 0;
            phase_ = s_.shells ? Phase::In : Phase::Mag;
            return GunEvent::ReloadStart;
        }
        if (cycled) return GunEvent::Cycled;
        if (!(perPull() ? armed_ : fire) || wait_ > kEps) return GunEvent::None;
        if (loaded_ <= 0) {                             // a click, then the reload (dry_: ran out with the trigger held)
            if (!pulled && !dry_ && !perPull()) return GunEvent::None;
            dry_ = armed_ = false;
            reloadNext_ = true;
            return GunEvent::Empty;
        }
        if (s_.charge > 0) {
            if (!armed_) return GunEvent::None;         // one pull, one charge
            armed_ = false;
            phase_ = Phase::Charge;
            t_ = 0;
            return GunEvent::ChargeStart;
        }
        last_ = 1;
        return Fire();
    }
    // Dive, hit, grab, weapon put away: a charge is dropped without a shot, a started magazine or shell is lost, loaded shells stay.
    void Interrupt() { phase_ = Phase::Ready; t_ = 0; reloadNext_ = false; if (perPull()) armed_ = false; }
    bool manual() const { return s_.action == Action::Bolt || s_.action == Action::Pump; }
    bool perPull() const { return s_.action != Action::None && !s_.automatic && s_.charge <= 0; }  // one pull, one shot

private:
    enum class Phase { Ready, Charge, Mag, In, One, Out };
    GunEvent Fire() {
        phase_ = Phase::Ready; t_ = 0; --loaded_; wait_ += s_.interval; dry_ = loaded_ == 0;
        if (perPull()) armed_ = dry_ = false;
        return GunEvent::Shot;
    }
    GunSpec s_;
    int loaded_ = 0;
    float wait_ = 0, t_ = 0, last_ = 1, pullAge_ = 0;
    bool fireHeld_ = false, reloadHeld_ = false, reloadNext_ = false, dry_ = false, armed_ = false;
    Phase phase_ = Phase::Ready;
};

// Share of the damage left after `d` metres.
inline float Falloff(const GunSpec& s, float d) {
    if (d <= s.falloffFrom || s.falloffTo <= s.falloffFrom) return d <= s.falloffFrom ? 1.f : s.falloffMin;
    return 1 - (1 - s.falloffMin) * std::min(1.f, (d - s.falloffFrom) / (s.falloffTo - s.falloffFrom));
}

// ---- the body -----------------------------------------------------------------------------------------------------------------
struct MoveSpec {
    float run = 5.f, sprint = 7.5f, aimFactor = 0.6f;
    float diveTime = 0.55f, diveDistance = 4.5f, sprintDive = 1.3f, diveSafeFrom = 0.05f, diveSafeTo = 0.35f;
    float crawl = 1.2f, upHold = 0.25f, upTime = 0.45f;
    float rollTime = 0.45f, rollDistance = 2.2f, rollSafeFrom = 0.05f, rollSafeTo = 0.30f;
    float proneSpread = 0.4f, proneRecoil = 0.5f;
};
enum class Stance { Standing, Dive, Prone, Roll, GetUp };
struct MoveIn {
    float x = 0, z = 0;                  // wanted direction in the world, length 0..1
    float yaw = 0;                       // where the body faces
    float front = 99;                    // where the gunner looks (camera or locked target): dives count from here; 99 = the body
    bool aim = false, busy = false;      // busy: firing, charging or reloading (no sprint)
    bool sprint = false, dodge = false, jump = false;  // dodge, jump: pressed this frame
    bool canDodge = true;                // stamina left
};
struct MoveOut { float vx = 0, vz = 0; bool safe = false, dived = false, rolled = false, landed = false, stood = false; };

class Mover {
public:
    explicit Mover(MoveSpec s = {}) : s_(s) {}
    const MoveSpec& spec() const { return s_; }
    Stance stance() const { return stance_; }
    char side() const { return side_; }          // clip of the current dive (f b l r) or roll (l r)
    float faceYaw() const { return face_; }      // the facing that makes the clip travel in the chosen direction
    bool canShoot() const { return stance_ == Stance::Standing || stance_ == Stance::Prone; }
    bool sprinting() const { return sprinting_; }
    float spreadFactor() const { return stance_ == Stance::Prone ? s_.proneSpread : 1; }
    float recoilFactor() const { return stance_ == Stance::Prone ? s_.proneRecoil : 1; }
    // Weapon away, healing, hit, grabbed, dead, menu, riding: nothing is left running.
    void Release() { stance_ = Stance::Standing; t_ = held_ = 0; again_ = sprinting_ = false; }

    MoveOut Tick(const MoveIn& in, float dt) {
        MoveOut out;
        const float mag = std::min(1.f, std::hypot(in.x, in.z));
        const bool moving = mag > 0.1f;
        const bool wasSprinting = std::exchange(sprinting_, false);
        if (stance_ == Stance::Standing) {
            if (in.dodge && in.canDodge) { StartDive(in, moving, wasSprinting || (in.sprint && moving && !in.aim)); out.dived = true; return out; }
            sprinting_ = in.sprint && moving && !in.aim && !in.busy;
            if (moving) {
                const float v = sprinting_ ? s_.sprint : s_.run * (in.aim ? s_.aimFactor : 1);
                out.vx = in.x / std::hypot(in.x, in.z) * v * mag;
                out.vz = in.z / std::hypot(in.x, in.z) * v * mag;
            }
            return out;
        }
        if (stance_ == Stance::Prone) {
            if ((in.dodge || again_) && in.canDodge) { again_ = false; StartRoll(in, moving); out.rolled = true; return out; }
            again_ = false;
            const bool stay = in.aim || in.busy;         // aiming or shooting: the stick crawls and does not get up
            held_ = moving && !stay ? held_ + dt : 0;
            if (in.jump || held_ + kEps >= s_.upHold) { stance_ = Stance::GetUp; t_ = held_ = 0; return out; }
            if (moving) { const float n = std::hypot(in.x, in.z); out.vx = in.x / n * s_.crawl * mag; out.vz = in.z / n * s_.crawl * mag; }
            return out;
        }
        const float before = t_;
        t_ += dt;
        if (stance_ == Stance::GetUp) {
            if (t_ + kEps >= s_.upTime) { stance_ = Stance::Standing; t_ = 0; out.stood = true; }
            return out;
        }
        const bool dive = stance_ == Stance::Dive;
        const float time = dive ? s_.diveTime : s_.rollTime;
        if (in.dodge && time - before < 0.25f) again_ = true;  // pressed near the end: rolls on
        // way covered up to time t: a fast start that runs out. The difference over the frame gives the same distance at any frame rate.
        auto way = [&](float t) { const float u = std::clamp(t / time, 0.f, 1.f); return distance_ * (1.4f * u - 0.4f * u * u); };
        const float v = dt > kEps ? (way(t_) - way(before)) / dt : 0;
        out.vx = dx_ * v;
        out.vz = dz_ * v;
        out.safe = t_ + kEps >= (dive ? s_.diveSafeFrom : s_.rollSafeFrom) && t_ < (dive ? s_.diveSafeTo : s_.rollSafeTo) - kEps;
        if (t_ + kEps >= time) { stance_ = Stance::Prone; t_ = held_ = 0; out.landed = true; }
        return out;
    }

private:
    void StartDive(const MoveIn& in, bool moving, bool sprint) {
        // Walking backwards turns the body round: counted from the body that dive went head first towards the camera (owner, 2026-12-27).
        const float front = in.front < 90 ? in.front : in.yaw;
        // no direction: backwards. The clip is the nearest of the four; the body turns the rest of the way.
        const float want = moving ? YawOf(in.x, in.z) : Wrap(front + kPi), rel = moving ? Wrap(want - front) : kPi, a = std::fabs(rel);
        side_ = a <= kPi / 4 + kEps ? 'f' : a >= kPi * 3 / 4 - kEps ? 'b' : rel > 0 ? 'r' : 'l';
        face_ = Wrap(want - (side_ == 'f' ? 0 : side_ == 'b' ? kPi : side_ == 'l' ? -kPi / 2 : kPi / 2));
        Launch(Stance::Dive, want, s_.diveDistance * (sprint ? s_.sprintDive : 1));
    }
    void StartRoll(const MoveIn& in, bool moving) {
        const float rel = moving ? Wrap(YawOf(in.x, in.z) - in.yaw) : kPi / 2;
        side_ = rel > 0 ? 'r' : 'l';
        face_ = in.yaw;
        Launch(Stance::Roll, Wrap(in.yaw + (side_ == 'l' ? -kPi / 2 : kPi / 2)), s_.rollDistance);
    }
    void Launch(Stance st, float yaw, float distance) {
        stance_ = st; t_ = held_ = 0; again_ = false; distance_ = distance;
        dx_ = -std::sin(yaw); dz_ = -std::cos(yaw);
    }
    MoveSpec s_;
    Stance stance_ = Stance::Standing;
    char side_ = 'b';
    float t_ = 0, held_ = 0, dx_ = 0, dz_ = 0, distance_ = 0, face_ = 0;
    bool again_ = false, sprinting_ = false;
};

// ---- both together: what the engine side plays --------------------------------------------------------------------------------
struct Buttons { bool fire = false, reload = false; };  // held
struct Frame { MoveOut move; GunEvent gun = GunEvent::None; };
class Gunner {
public:
    Gunner(GunSpec g = {}, MoveSpec m = {}) : gun(std::move(g)), body((m.aimFactor = gun.spec().aimSpeed >= 0 ? gun.spec().aimSpeed : m.aimFactor, m)) {}
    Gun gun;
    Mover body;
    Frame Tick(MoveIn in, const Buttons& b, float dt) {
        Frame f;
        in.busy = b.fire || gun.reloading() || gun.charging();
        f.move = body.Tick(in, dt);
        f.gun = gun.Tick(b.fire, b.reload, body.canShoot(), dt);
        if (f.gun == GunEvent::Shot) {
            const auto& s = gun.spec();
            from_ = {climb_, drift_};                    // the round leaves before the gun kicks
            const auto [side, up] = Kick(s, row_++);
            const float k = body.recoilFactor(), most = s.recoilMax * 0.6f;
            climb_ = std::clamp(climb_ + s.recoil * up * k, 0.f, s.recoilMax);
            drift_ = std::clamp(drift_ + s.recoilSide * side * k, -most, most);
            steady_ = std::min(s.interval, 0.3f) + 0.05f;  // automatic fire climbs; the muzzle sinks once it pauses
        } else if ((steady_ -= dt) <= 0) {
            const float back = gun.spec().recoilReturn * dt;
            climb_ = std::max(0.f, climb_ - back);
            drift_ = drift_ > 0 ? std::max(0.f, drift_ - back) : std::min(0.f, drift_ + back);
            row_ = 0;
        }
        return f;
    }
    float spread(bool aim) const {                       // half cone, degrees
        const auto& s = gun.spec();
        if (aim && s.spreadProne >= 0 && body.stance() == Stance::Prone) return s.spreadProne;
        return (aim ? s.spreadAim : s.spreadHip) * body.spreadFactor();
    }
    // Sideways / up factors of the n-th shot in a row: the gun's own pattern or the one of its kind. The same every time, so it can be learned.
    static std::pair<float, float> Kick(const GunSpec& s, int n) {
        if (!s.pattern.empty()) return s.pattern[size_t(n) % s.pattern.size()];
        static constexpr float light[8] = {0.2f, 0.7f, 1.f, 0.3f, -0.6f, -1.f, -0.8f, 0.2f}, heavy[8] = {1.f, 0.6f, -0.4f, -1.f, -1.f, 0.2f, 0.9f, -0.3f};
        if (s.action == Action::Auto) return {light[n % 8], n < 6 ? 1.f : 0.6f};         // climbs, then mostly wanders
        if (s.action == Action::Belt) return {heavy[n % 8], n < 10 ? 1.f : 0.45f};
        return {n % 2 ? -0.7f : 1.f, 1.f};
    }
    float climb() const { return climb_; }               // degrees the muzzle points above the aim point
    // Weapon away, healing, hit, grabbed, dead, menu, riding. Loaded rounds stay in the gun.
    void Release() { gun.Interrupt(); body.Release(); climb_ = drift_ = steady_ = 0; row_ = 0; }
    std::pair<float, float> shotFrom() const { return from_; }  // climb and drift the last shot was fired with
    float drift() const { return drift_; }               // degrees it points to the right of it
    // The lens now: only while the gun is really at the shoulder.
    float zoom(bool aim) const { return aim && body.canShoot() && !gun.reloading() ? std::max(1.f, gun.spec().zoom) : 1; }
    // The looping (or stance) clip for this frame; shots play their own clip on top (ShotRole).
    std::string Role(const MoveIn& in, bool aim) const {
        const std::string side(1, body.side());
        switch (body.stance()) {
        case Stance::Dive: return "dive_" + side;
        case Stance::Roll: return "prone_roll_" + side;
        case Stance::GetUp: return "prone_up";
        case Stance::Prone: return std::hypot(in.x, in.z) > 0.1f ? "prone_crawl" : gun.reloading() && gun.spec().action != Action::None ? "prone_reload" : "prone_idle";
        default: break;
        }
        if (gun.reloading()) return gun.reloadRole();
        if (gun.charging()) return "charge_loop";
        if (std::hypot(in.x, in.z) <= 0.1f) return aim ? "aim" : "idle";
        const float rel = Wrap(YawOf(in.x, in.z) - in.yaw), a = std::fabs(rel);
        return a <= kPi / 4 + kEps ? "walk_f" : a >= kPi * 3 / 4 - kEps ? "walk_b" : rel > 0 ? "walk_r" : "walk_l";
    }
    std::string ShotRole() const {                       // a full charge has its own clips: they fire the charged native bullet
        const bool full = gun.spec().charge > 0 && gun.lastCharge() >= 0.95f;
        const Action a = gun.spec().action;
        if (body.stance() == Stance::Prone) return full ? "prone_fire_charged" : a == Action::Bolt ? "prone_bolt" : a == Action::Pump ? "prone_pump" : "prone_fire";
        if (a == Action::Bolt || a == Action::Pump || a == Action::Revolver) return a == Action::Bolt ? "fire_bolt" : a == Action::Pump ? "fire_pump" : "fire_revolver";
        return gun.spec().automatic && (a == Action::None || loops()) ? "fire_auto" : full ? "fire_charged" : "fire_heavy";
    }

    // Fast enough for the looping clip with three kicks; slower guns show one kick per shot.
    bool loops() const { return gun.spec().automatic && gun.spec().interval <= 0.2f; }
    // How long the clip `role` has to last with this gun; 0: as long as it was made.
    float Seconds(const std::string& role) const {
        const auto& s = gun.spec();
        if (s.action == Action::None) return 0;
        if (role == "reload_shell_in") return s.shellIn;
        if (role == "reload_shell_one") return s.shellOne;
        if (role == "reload_shell_out") return s.shellOut;
        if (role == "prone_reload" && s.shells) return s.shellOne * 2;
        if (role.starts_with("reload_") || role == "prone_reload") return s.reloadFree;
        if (role == "fire_bolt" || role == "fire_pump" || role == "fire_revolver" || role == "prone_bolt" || role == "prone_pump") return s.interval;
        if (loops() && (role == "fire_auto" || role == "prone_fire")) return s.interval * 3;  // three kicks in the loop
        return 0;
    }

private:
    float climb_ = 0, drift_ = 0, steady_ = 0;
    std::pair<float, float> from_{0, 0};
    int row_ = 0;                                        // shots in this burst
};
// The clip to play when a role has none of its own (ids or motions of an older build); "" = there is no other.
inline const char* Fallback(const std::string& role) {
    if (role == "fire_bolt" || role == "fire_pump" || role == "fire_revolver") return "fire_heavy";
    if (role == "prone_bolt" || role == "prone_pump") return "prone_fire";
    if (role == "reload_belt" || role == "reload_break" || role == "reload_revolver") return "reload_mag";
    return role == "prone_reload" ? "prone_idle" : "";
}

// ---- shots --------------------------------------------------------------------------------------------------------------------
struct Random {
    uint32_t s = 0x9E3779B9u;
    float Next() { s ^= s << 13; s ^= s >> 17; s ^= s << 5; return float(s >> 8) / 16777216.f; }  // 0..1
};
// A direction inside a cone of `degrees` half angle around `dir`, evenly spread over its area.
inline V3 InCone(V3 dir, float degrees, Random& r) {
    dir = Unit(dir);
    const V3 up = std::fabs(dir.y) > 0.99f ? V3{1, 0, 0} : V3{0, 1, 0};
    const V3 side = Unit({dir.y * up.z - dir.z * up.y, dir.z * up.x - dir.x * up.z, dir.x * up.y - dir.y * up.x});
    const V3 over{side.y * dir.z - side.z * dir.y, side.z * dir.x - side.x * dir.z, side.x * dir.y - side.y * dir.x};
    const float k = std::tan(degrees * kPi / 180) * std::sqrt(r.Next()), a = 2 * kPi * r.Next();
    return Unit(dir + side * (k * std::cos(a)) + over * (k * std::sin(a)));
}
// `dir` turned up by `degrees` (recoil), never past straight up.
inline V3 Raise(V3 dir, float degrees) {
    dir = Unit(dir);
    const float flat = std::hypot(dir.x, dir.z), pitch = std::min(1.5f, std::atan2(dir.y, flat) + degrees * kPi / 180);
    if (flat < 1e-3f) return dir;
    return {dir.x / flat * std::cos(pitch), std::sin(pitch), dir.z / flat * std::cos(pitch)};
}
// `dir` turned to the right by `degrees`, its height stays.
inline V3 Aside(V3 dir, float degrees) {
    const float s = std::sin(degrees * kPi / 180), c = std::cos(degrees * kPi / 180);
    return {dir.x * c + dir.z * s, dir.y, dir.z * c - dir.x * s};
}
// A flying rocket bends towards `to` by at most `degrees` in this step. What lies more than 70 degrees off its nose is missed for good.
inline V3 Home(V3 vel, V3 at, V3 to, float degrees) {
    const float speed = Length(vel);
    const V3 a = Unit(vel), b = Unit(to - at);
    const float angle = std::acos(std::clamp(a.x * b.x + a.y * b.y + a.z * b.z, -1.f, 1.f)) * 180 / kPi;
    if (speed < kEps || degrees <= 0 || angle > 70 || angle < 0.01f || Length(to - at) < 0.05f) return vel;
    if (angle <= degrees) return b * speed;
    const float t = degrees / angle, w = angle * kPi / 180, n = std::sin(w);
    return Unit(a * (std::sin((1 - t) * w) / n) + b * (std::sin(t * w) / n)) * speed;
}
// Launch direction of a lobbed shot that comes down on `to` (low arc); 45 degrees towards it when it is out of reach.
inline V3 Lob(V3 from, V3 to, float speed, float gravity) {
    const float dx = to.x - from.x, dz = to.z - from.z, d = std::hypot(dx, dz), y = to.y - from.y;
    if (d < 0.1f || gravity <= 0 || speed <= 0) return Unit(to - from);
    const float v2 = speed * speed, root = v2 * v2 - gravity * (gravity * d * d + 2 * y * v2);
    const float a = root < 0 ? kPi / 4 : std::atan((v2 - std::sqrt(root)) / (gravity * d));
    return {dx / d * std::cos(a), std::sin(a), dz / d * std::cos(a)};
}
// Where the segment first comes within `radius` of an upright body (feet at b): share 0..1, or -1. Closed form, so fast pellets
// cost nothing.
inline float HitBody(V3 from, V3 to, V3 b, float height, float radius) {
    const V3 d = to - from, o = from - b;
    float best = 2;
    auto take = [&](float t) { if (t >= 0 && t <= 1) best = std::min(best, t); };
    const float cy = std::clamp(o.y, 0.f, height);
    if (o.x * o.x + o.z * o.z + (o.y - cy) * (o.y - cy) <= radius * radius) return 0;
    if (const float a = d.x * d.x + d.z * d.z; a > kEps) {   // the side
        const float h = o.x * d.x + o.z * d.z, q = h * h - a * (o.x * o.x + o.z * o.z - radius * radius);
        if (q >= 0) { const float t = (-h - std::sqrt(q)) / a, y = o.y + d.y * t; if (y >= 0 && y <= height) take(t); }
    }
    for (const float end : {0.f, height}) {                  // the round ends
        const V3 e{o.x, o.y - end, o.z};
        const float a = d.x * d.x + d.y * d.y + d.z * d.z, h = e.x * d.x + e.y * d.y + e.z * d.z, q = h * h - a * (e.x * e.x + e.y * e.y + e.z * e.z - radius * radius);
        if (a > kEps && q >= 0) take((-h - std::sqrt(q)) / a);
    }
    return best <= 1 ? best : -1;
}
// Damage of a blast at `d` metres from its middle to the body: full in the inner half, half at the edge.
inline float BlastShare(float d, float radius) { return d > radius ? 0 : d <= radius / 2 ? 1 : 1.5f - d / radius; }

// ---- waiting out the game's own animations (hit, knockdown, grab, death) ------------------------------------------------------
// The next clip of a chain (thrown -> lying -> getting up) starts the wait again; it is over when a clip ended or loops (idle).
class NativeWait {
public:
    bool on() const { return on_; }
    void Start(int clip) { on_ = true; clip_ = clip; age_ = 0; last_ = 0; }
    void Stop() { on_ = false; }
    // true while the game still plays its own animation
    bool Tick(int clip, float time, float length, float dt) {
        if (!on_) return false;
        if (clip != clip_) { Start(clip); last_ = time; }
        age_ += dt;
        const bool looped = time < last_ - 0.05f && age_ > 0.5f, ended = age_ > 0.2f && (clip <= 0 || (clip >= 1000000 && clip % 1000000 < 100) || length <= 0 || time >= length - 0.05f);  // x000000: standing with weapon type x
        last_ = time;
        if (looped || ended || age_ > 12) on_ = false;
        return on_;
    }
private:
    bool on_ = false;
    int clip_ = -1;
    float age_ = 0, last_ = 0;
};

}  // namespace nbl::lab::gunner_rules
