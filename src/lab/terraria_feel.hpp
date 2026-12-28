#pragma once
// Pure rules of how a Terraria fight feels for a Nightreign character: jump arc, hits taken, reach, boss life. No game
// dependencies: tests/terraria_test.cpp checks them, and its scripted player uses them against the real worker.
#include <algorithm>
#include <cmath>
#include <utility>
#include "lab/terraria_core.hpp"

namespace nbl::lab::terraria::feel {
// Terraria's own jump: constant rise while the button is held, then gravity (m/s, m/s2, s). A full jump is 4 m (platform rows
// stand 3.36 m apart), a tap 2 m, with the second jump about 7 m.
constexpr float kRise = 10.5f, kHold = .24f, kAirRise = 10.f, kAirHold = .17f, kTap = .05f, kGravity = 36, kTerminal = 17, kDrop = 3;
constexpr float kCoyote = .1f, kBuffer = .12f;
enum class Jump { None, Ground, Air };
struct Jumper {
    bool active = false, held = false, jumped = false, airUsed = false;
    float speed = 0, hold = 0, least = 0, sinceGround = 1, buffer = 0;
    // `falling` = the body's measured vertical speed: once it falls off an edge the arena's gravity takes over.
    Jump Step(float dt, bool pressed, bool grounded, float measured = 0) {
        const bool edge = pressed && !held;
        held = pressed;
        buffer = edge ? kBuffer : std::max(0.f, buffer - dt);
        if (grounded) { active = jumped = airUsed = false; sinceGround = speed = hold = 0; } else sinceGround += dt;
        if (buffer > 0 && !jumped && sinceGround <= kCoyote) { Launch(kRise, kHold); jumped = true; return Jump::Ground; }
        if (edge && !grounded && !airUsed) { Launch(kAirRise, kAirHold); airUsed = true; return Jump::Air; }
        if (!active && sinceGround > kCoyote && measured < -1) { active = true; speed = std::max(measured, -kTerminal); }
        if (!active) return Jump::None;
        if (hold > 0 && !pressed) hold = std::max(0.f, least);
        const float rise = std::min(hold, dt);
        hold -= rise; least = std::max(0.f, least - dt);
        speed = std::max(-kTerminal, speed - kGravity * (dt - rise));
        return Jump::None;
    }
    void Drop() { active = jumped = true; speed = -kDrop; hold = 0; sinceGround = 1; }  // through a platform; the air jump is left
    bool Rising() const { return active && speed > 0; }
private:
    void Launch(float v, float time) { active = true; speed = v; hold = time; least = kTap; buffer = 0; }
};

// Down on the stick only when it is clearly down: a diagonal run or dodge must not drop through a platform.
inline bool StickDown(int x, int y) { return y < -20000 && -y > std::abs(x) * 3 / 2; }

// Hits taken. Terraria gives 40 ticks after a hit; a Nightreign stagger takes about that long, so the player gets it on top.
constexpr float kAfterHit = 1.4f, kGrace = 3, kVolley = 2.4f;
struct HurtGate {
    float pause = kGrace, volley = 0; int shot = 0;
    void Step(float dt) { pause = std::max(0.f, pause - dt); volley = std::max(0.f, volley - dt); }
    // A row of spikes or a volley is one attack: the same kind of projectile does not hit again at once.
    bool Open(const Hurt& h) const { return pause <= 0 && !(h.kind && volley > 0 && h.type == shot); }
    bool Take(const Hurt& h = {}) {
        if (!Open(h)) return false;
        pause = kAfterHit;
        if (h.kind) { volley = kVolley; shot = h.type; }
        return true;
    }
};
// Terraria's ratios between a boss's attacks are kept; nothing takes more than 1.7 usual hits.
inline float NativeHit(int source, float nativePerSource, float usual) { return std::min(float(source) * nativePerSource, usual * 1.7f); }
// Contact counts when the player is in the drawn body: a few px inside its box, and the body is to be seen.
constexpr float kPlayerHalfW = 10, kPlayerHalfH = 21;
inline bool Touches(const Npc& n, float px, float py) {
    if (n.Hidden() || n.alpha > 230) return false;
    const float in = std::min(6.f, float(std::min(n.width, n.height)) * .15f);
    // The strike comes a tick or two after the contact: the way both went since then is allowed.
    const float moved = std::min(48.f, std::hypot(n.vx, n.vy) * 2);
    return std::abs(n.x - px) < float(n.width) / 2 + kPlayerHalfW - in + moved && std::abs(n.y - py) < float(n.height) / 2 + kPlayerHalfH - in + moved;
}

// Where a hurt body of half size rx, ry stands: in the part of the NPC box nearest to the middle of a swing, which is in front of
// the player and not in them. A boss drawn over the player is hit by a swing to either side.
constexpr float kSwing = 1.1f;  // m
inline std::pair<float, float> Aim(float px, float py, int facing, float metres) { return {px + float(facing) * kSwing / metres, py}; }
inline float Distance(const Npc& n, float x, float y) {
    return std::hypot(std::max(0.f, std::abs(n.x - x) - float(n.width) / 2), std::max(0.f, std::abs(n.y - y) - float(n.height) / 2));
}
inline std::pair<float, float> Stand(const Npc& n, float x, float y, float rx, float ry) {
    const float ix = std::max(0.f, float(n.width) / 2 - rx), iy = std::max(0.f, float(n.height) / 2 - ry);
    return {std::clamp(x, n.x - ix, n.x + ix), std::clamp(y, n.y - iy, n.y + iy)};
}

// Where a flying boss believes the player to be. It hovers at a fixed height above them (7.5 m for the Empress), so a jump would never
// bring a sword closer: it follows the ground they stand on, not the jump. Moon Lord keeps 4 m below them, which is under the floor:
// he is given a slow spot above it, and stands in the arena like a wall to climb. As soon as anything harmful is close to either
// place the worker gets the real position, so hits are always judged on the real one.
struct Lure {
    float x = 0, y = 0; bool set = false;
    static bool Flies(int boss) { return boss == 4 || boss == 35 || boss == 125 || boss == 126 || boss == 127 || boss == 222 || boss == 266 || boss == 370 || boss == 398 || boss == 439 || boss == 636; }
    static bool Danger(const Frame& f, float px, float py) {
        const auto close = [&](float cx, float cy, float vx, float vy, int w, int h) {
            for (int tick = 0; tick <= 4; tick++)
                if (std::abs(cx + vx * float(tick) - px) < float(w) / 2 + 58 && std::abs(cy + vy * float(tick) - py) < float(h) / 2 + 69) return true;
            return false;
        };
        for (const auto& n : f.npcs) if (n.damage > 0 && !(n.flags & 8) && close(n.x, n.y, n.vx, n.vy, n.width, n.height)) return true;
        for (const auto& p : f.projectiles)
            if (p.damage > 0 && (p.type == 455 || p.type == 461 || p.type == 923 || close(p.x, p.y, p.vx, p.vy, p.width, p.height))) return true;  // rays: all along them
        return false;
    }
    std::pair<float, float> Step(float dt, int boss, const Frame& f, float px, float py, bool grounded, float floorY, float metres) {
        if (!Flies(boss)) return {px, py};
        const float wantY = boss == 398 ? floorY - 5.4f / metres : grounded || py > y ? py : y;
        if (!set) { x = px; y = boss == 398 ? wantY : py; set = true; }
        const float up = 6 / metres * dt, side = 1.8f / metres * dt;
        y = wantY > y ? wantY : std::max(wantY, y - up);
        x = boss == 398 ? x + std::clamp(px - x, -side, side) : px;
        return Danger(f, px, py) || Danger(f, x, y) ? std::pair{px, py} : std::pair{x, y};
    }
};

// Parts whose life is the fight's life.
inline bool Counts(int boss, const Npc& n) {
    if (n.realLife >= 0 && n.realLife != n.slot) return false;  // the Destroyer's head names itself
    switch (boss) {
        case 13: return n.type >= 13 && n.type <= 15;
        case 125: case 126: return n.type == 125 || n.type == 126;
        case 245: return n.type == 245 || n.type == 246;   // the head goes first
        case 266: return n.type == 266 || n.type == 267;   // so do the creepers
        case 398: return n.type >= 396 && n.type <= 398 && !(n.type != 398 && n.ai[0] == -2);  // a closed eye is full of life again
        default: return n.type == boss;
    }
}
inline int64_t Life(int boss, const Frame& f) {
    int64_t sum = 0;
    for (const auto& n : f.npcs) if (Counts(boss, n)) sum += std::max(0, n.life);
    return sum;
}
// A boss nobody can reach for a while has left, whatever its game says.
struct Leash {
    float away = 0;
    bool Step(float dt, int boss, const Frame& f, float px, float py, float metres) {
        bool close = f.npcs.empty();
        for (const auto& n : f.npcs) close |= Counts(boss, n) && Distance(n, px, py) * metres < 26;
        away = close ? 0 : away + dt;
        return away > 12;
    }
};
// The worker's "won" is any boss part killed and none left. With most of the life left the rest flew away.
inline bool RealWin(int boss, float lastShare) { return boss == 398 || lastShare < .35f; }
}  // namespace nbl::lab::terraria::feel
