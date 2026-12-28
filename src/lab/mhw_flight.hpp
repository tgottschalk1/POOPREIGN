#pragma once
// One continuous mover for the MHW monsters, above all in flight. MHW's flyers are imported with their altitude in the pose while the Havok
// proxy walks on the ground, so every bump, ledge and wall at ground level moved the flying body 1:1, clip changes stepped the
// speed (glide 19.5 m/s -> hover 0 in one frame) and the leap correction warped the proxy (SetPosition) every frame.
// The motor sits in the proxy's native velocity queue (arena2d ProxyMotion hook): it receives the velocity the game wants (the
// playing clip's root motion, already scaled by the playback rate, and gravity) and returns the one the proxy gets. Nothing else
// writes the position. Pure logic: BossControllerTests feeds it a simulated proxy.
//
// Numbers from the reference-lab recordings / MHW's own root tracks (tools/mhw/mhw_flight_truth.py): a glide start (1:53, 1:21,
// 1:69, 1:28) builds 0 -> 20 m/s in about 1 s; recorded climbs and descents of glides stay within about +-11 m/s.
// Estimates: look-ahead time, soft-descent speeds, obstacle climb.
#include <algorithm>
#include <cmath>
#include <mutex>
#include <optional>
#include "game/chr.hpp"

namespace nbl::lab::mhw {

struct FlightDemand {
    bool air = false;               // the flight table is in use (or a clip that stays up): terrain is smoothed
    bool loco = false;              // glide / hover (false: an attack, turn or reaction clip)
    bool falling = false;           // knocked out of the air / dead: down at once
    int clip = -1;                  // the playing clip: a change of it is a change of the wanted speed
    float heading = 0;              // facing (rad); forward = (-sin, -cos)
    float lunge = 0;                // m/s along the heading on top of the clip (leap correction)
    std::optional<float> stopIn;    // glide: metres left to where the move ends (brakes for it)
    float targetGap = 100;          // m to the target's body: no climbing over it
    float wall = 0;                 // m: the arena wall behind a boss that fights in one; further from the target it cannot back away. 0 = none
    float awayX = 0, awayZ = 0;     // unit vector from the target to the monster
    std::optional<float> below, ahead;  // ground height under the monster / where it will be in Lead s, when known
};

struct FlightSample {
    game::Vec3 in{}, out{}, pos{};
    float vy = 0, dt = 0; bool aloft = false, climbing = false; const char* owner = "clip"; int steps = 0;
};

class FlightMotor {
public:
    static constexpr float Lead = .45f;
    void Demand(const FlightDemand& d) {
        std::lock_guard lock(mutex_);
        if (d.clip != d_.clip) switch_ = .15f;  // the root motion follows the request within a few frames
        d_ = d;
    }
    // velocity (m/s) the proxy gets for this physics step
    game::Vec3 Step(const game::Vec3& in, const game::Vec3& pos, float dt) {
        std::lock_guard lock(mutex_);
        if (!(dt > 1e-4f) || dt > .2f || !std::isfinite(in.x) || !std::isfinite(in.y) || !std::isfinite(in.z)) return in;
        // a Havok re-centre or a teleport moves the frame, not the monster
        const bool known = have_ && std::hypot(pos.x - pos_.x, pos.z - pos_.z) < 4.f && std::abs(pos.y - pos_.y) < 4.f;
        const float movedXZ = known ? std::hypot(pos.x - pos_.x, pos.z - pos_.z) / dt : 0.f, movedY = known ? (pos.y - pos_.y) / dt : 0.f;
        const bool airborne = d_.air || aloft_;
        // --- horizontal: the clip's root motion plus the leap correction; a clip change fades from the old speed
        float tx = in.x - std::sin(d_.heading) * d_.lunge, tz = in.z - std::cos(d_.heading) * d_.lunge;
        if (d_.air && d_.loco && d_.stopIn) {
            const float speed = std::hypot(tx, tz), cap = std::sqrt(EndSpeed * EndSpeed + 2 * Brake * std::max(0.f, *d_.stopIn));
            if (speed > cap) { tx *= cap / speed; tz *= cap / speed; }
        }
        switch_ = std::max(0.f, switch_ - dt);
        if (!known) { rx_ = rz_ = 0; }
        else if (airborne || wasAir_) {
            // A step in the wanted speed is held back and faded. The new clip may move the body a frame before the controller
            // reports it: an unconfirmed step waits 0.08 s for its clip change, else it was the clip's own burst and passes.
            const float jx = tx - tx_, jz = tz - tz_, j = std::hypot(jx, jz);
            if (j > (switch_ > 0 ? JumpAt * dt : 2.5f)) { rx_ -= jx; rz_ -= jz; if (switch_ <= 0) unsure_ = .08f; }
        }
        if (switch_ > 0) unsure_ = 0;
        const bool burst = unsure_ > 0 && (unsure_ -= dt) <= 0 && !d_.loco;
        const float residual = std::hypot(rx_, rz_), fade = (burst ? 1e6f : d_.loco ? Accel : AttackFade) * dt;
        if (residual <= fade) rx_ = rz_ = 0;
        else { rx_ -= rx_ / residual * fade; rz_ -= rz_ / residual * fade; }
        game::Vec3 out{tx + rx_, in.y, tz + rz_};
        if (d_.wall > 0 && d_.targetGap > d_.wall - WallSoft)
            if (const float outward = out.x * d_.awayX + out.z * d_.awayZ; outward > 0) {
                const float cut = outward * std::min(1.f, (d_.targetGap - d_.wall + WallSoft) / WallSoft);
                out.x -= d_.awayX * cut; out.z -= d_.awayZ * cut;
            }
        tx_ = tx; tz_ = tz;
        // --- vertical
        s_.owner = "clip"; s_.climbing = false;
        const bool contact = known && lastVy_ < -.3f && movedY > .35f * lastVy_;  // told to go down, did not
        held_ = contact ? held_ + dt : 0;
        if (d_.falling) {
            if (aloft_) {  // real gravity from the speed it has now, not the one the engine added up meanwhile
                vy_ = std::max(vy_ - Gravity * dt, -25.f); out.y = vy_; s_.owner = "fall";
                if (held_ > .04f) Land();
            }
        } else if (d_.air) {
            // Something at ground level (rock, wall, stairs) stops the walking proxy although nothing stops the body above it.
            const float want = std::hypot(lastOut_.x, lastOut_.z);
            const bool stopped = known && want > 3.f && movedXZ < .35f * want && d_.targetGap > 3.f;
            blocked_ = stopped ? blocked_ + dt : std::max(0.f, blocked_ - 2 * dt);
            blockedSteps_ = stopped ? blockedSteps_ + 1 : 0;  // far away the game steps only every 5th frame: one step is no proof
            if (blocked_ > .05f && blockedSteps_ >= 2 && climbed_ < MaxClimb) climb_ = .25f;
            climb_ = std::max(0.f, climb_ - dt);
            float want_y;
            const float under = d_.below.value_or(-1e9f), next = d_.ahead.value_or(-1e9f), floor = std::max(under, next);
            if (climb_ > 0) { want_y = ClimbSpeed; s_.owner = "climb"; s_.climbing = true; }
            else if (floor > pos.y + .15f && floor < pos.y + MaxRise) { want_y = std::min((floor - pos.y) / Lead, ClimbSpeed); s_.owner = "rise"; s_.climbing = true; }
            else if (floor > -1e8f && floor <= pos.y + .15f) { want_y = -std::clamp((pos.y - floor) * 2.f, .5f, DownSpeed); s_.owner = "glide"; }
            else { want_y = -DownSpeed; s_.owner = "glide"; }
            if (!aloft_ && !s_.climbing && in.y > -1.5f) {  // on the ground and nothing in the way: the engine keeps it there
                vy_ = 0; climbed_ = 0; out.y = in.y; s_.owner = "clip";
            } else {
                if (!aloft_) { aloft_ = true; aloftFor_ = 0; vy_ = std::clamp(movedY, -DownSpeed, 2.f); }
                if (s_.climbing && known && lastVy_ > 2.f && movedY < .2f * lastVy_) vy_ = std::min(vy_, 2.f);  // held: no burst when it comes free
                vy_ += std::clamp(want_y - vy_, -VertAccel * dt, VertAccel * dt);
                if (s_.climbing) climbed_ += std::max(0.f, movedY) * dt;
                out.y = vy_;
                if (held_ > .04f && !s_.climbing) { Land(); out.y = std::min(-.2f, std::max(in.y, -2.f)); }
            }
        } else if (aloft_) {  // landing / ground clip while still above the ground: down within the clip, no drop
            vy_ += std::clamp(-LandSpeed - vy_, -2 * VertAccel * dt, 2 * VertAccel * dt);
            out.y = vy_; s_.owner = "land";
            if (held_ > .04f) { Land(); out.y = std::max(in.y, -2.f); }
        }
        if (aloft_) { aloftFor_ += dt; if (aloftFor_ > 30.f) { Land(); out.y = in.y; } }  // never hold a body up for good
        wasAir_ = d_.air;
        lastVy_ = out.y; lastOut_ = out; pos_ = pos; have_ = true;
        s_.in = in; s_.out = out; s_.pos = pos; s_.vy = vy_; s_.dt = dt; s_.aloft = aloft_; ++s_.steps;
        return out;
    }
    // The game asks twice per physics tick (in-game trace 2026-12-24: every step count +2, the second at the same position).
    // Stepping twice doubled the acceleration and read the second call as "did not move": the same answer again instead.
    game::Vec3 Repeat(const game::Vec3& in) const {
        std::lock_guard lock(mutex_);
        if (!have_ || !std::isfinite(in.x) || !std::isfinite(in.y) || !std::isfinite(in.z)) return in;
        return {in.x + s_.out.x - s_.in.x, aloft_ ? s_.out.y : in.y + s_.out.y - s_.in.y, in.z + s_.out.z - s_.in.z};
    }
    FlightSample Sample() const { std::lock_guard lock(mutex_); return s_; }
    // metres the body still coasts from the speed left over from the last clip
    float Coast() const { std::lock_guard lock(mutex_); const float r = std::hypot(rx_, rz_); return r * r / (2 * AttackFade); }

private:
    static constexpr float Accel = 20, Brake = 16, EndSpeed = 5, WallSoft = 6, AttackFade = 45, JumpAt = 60;
    static constexpr float Gravity = 20, VertAccel = 14, DownSpeed = 7, LandSpeed = 12, ClimbSpeed = 8, MaxClimb = 9, MaxRise = 4;
    void Land() { aloft_ = false; vy_ = 0; climbed_ = 0; climb_ = 0; blocked_ = 0; held_ = 0; }
    mutable std::mutex mutex_;
    FlightDemand d_;
    FlightSample s_;
    game::Vec3 pos_{}, lastOut_{};
    bool have_ = false, aloft_ = false, wasAir_ = false;
    float tx_ = 0, tz_ = 0, rx_ = 0, rz_ = 0, switch_ = 0, unsure_ = 0, vy_ = 0, lastVy_ = 0, held_ = 0, blocked_ = 0, climb_ = 0, climbed_ = 0, aloftFor_ = 0;
    int blockedSteps_ = 0;
};

// A ground move that covers under a quarter of the way it asks for in 2 s is blocked (rock, slope, a clip without travel).
// Asked = the clip's own root motion, at least 1 m/s: a clip that stands still is no approach either.
struct StuckWatch {
    float time = 0, asked = 0, covered = 0;
    std::optional<game::Vec3> from;
    void Restart(const game::Vec3& at) { time = asked = 0; from = at; }
    bool Step(const game::Vec3& at, float speed, float dt) {
        if (!from) Restart(at);
        time += dt; asked += std::max(1.f, speed) * dt;
        if (time < 2) return false;
        covered = std::hypot(at.x - from->x, at.z - from->z);
        return covered < asked * .25f;  // the caller restarts after each verdict (time >= 2)
    }
};

}  // namespace nbl::lab::mhw
