#pragma once
// Explosives a monster sheds, owned by the controller (fid24 round 3): they fall, lie on their fuse and blast. No game access
// here (unit-tested by tests/mhw_signature_test.cpp); boss_ai.cpp supplies releases, floor, body windows and the player.
#include <algorithm>
#include <cmath>
#include <functional>
#include <optional>
#include <string>
#include <utility>
#include <vector>
#include "game/chr.hpp"

namespace nbl::lab::mhw_signature {

struct Rules {
    float fuse = 3, blast = 2.25f, chain = 4, touch = .8f;  // s, m; blast / chain / touch radii from the source volumes
    float gravity = 9.8f, maxAge = 12, farAway = 70;        // estimates
    size_t cap = 30;
};
enum class Cause { Fuse, Body, Chain, Contact, Cap };
struct Mine { game::Vec3 at, velocity; float age = 0, lying = -1; bool hot = false; float fuse = 3; };  // lying: seconds on the ground, -1 falling
struct Blast { game::Vec3 at; Cause cause = Cause::Fuse; bool hurts = false; };
struct Body { game::Vec3 at; float radius = 0; };  // a slam / tail / tackle volume that is live this frame

inline float Distance(const game::Vec3& a, const game::Vec3& b) { return std::hypot(a.x - b.x, a.y - b.y, a.z - b.z); }

// Timed blasts of a clip's own shells (Teostra's novas, Xeno'jiiva's eruptions, Nergigante's spikes): a warning on the
// ground while the clip runs up to `t`, then `delay` seconds later one blast that can hurt once.
struct Burst {
    float t = 0, tell = 0, delay = 0;   // clip seconds of the release and of the first warning; real seconds until the blast
    game::Vec3 at;                      // character frame, y = height above the floor
    float radius = 3;
    float onPlayer = 0;                 // > 0: at the player's feet, at most this far from the monster
    float ringMin = 0, ringMax = 0;     // > 0: a random spot in this ring around the monster
    int count = 1;
    std::string strike;                 // impact host clip
};
struct Look { game::Vec3 at; float radius = 1, wait = 0; };
struct Hit { game::Vec3 at; float radius = 0; std::string strike; bool hurts = false; };

// The player as an upright 1.8 m capsule around the chest.
inline bool Reaches(const game::Vec3& at, const game::Vec3& chest, float radius) {
    const float dy = std::max(0.f, std::abs(at.y - chest.y) - .9f);
    return std::hypot(at.x - chest.x, dy, at.z - chest.z) <= radius;
}

class Bursts {
public:
    struct Pending { game::Vec3 at; float radius = 0, left = 0; std::string strike; };
    const std::vector<Pending>& pending() const { return pending_; }
    void Clear() { pending_.clear(); looks_.clear(); guard_ = 0; }
    void Add(const game::Vec3& at, float radius, float delay, const std::string& strike) {
        if (pending_.size() < 40) pending_.push_back({at, radius, delay, strike});
    }
    // One frame: the blasts due now. A volley hurts at most once per half second (one get-hit per source blast group).
    std::vector<Hit> Tick(float dt, const std::optional<game::Vec3>& player) {
        std::vector<Hit> out;
        guard_ = std::max(0.f, guard_ - dt);
        for (auto& l : looks_) l.wait -= dt;
        std::erase_if(pending_, [&](Pending& p) {
            if ((p.left -= dt) > 0) return false;
            Hit h{p.at, p.radius, p.strike};
            if (guard_ <= 0 && player && Reaches(p.at, {player->x, player->y + .9f, player->z}, p.radius)) h.hurts = true, guard_ = .5f;
            const auto l = Looks(p.at, p.radius);
            looks_.insert(looks_.end(), l.begin(), l.end());
            out.push_back(std::move(h));
            return true;
        });
        return out;
    }
    // Explosions to draw this frame.
    std::vector<Look> TakeLooks() {
        std::vector<Look> out;
        std::erase_if(looks_, [&](const Look& l) { if (l.wait > 0) return false; out.push_back(l); return true; });
        return out;
    }
    // One explosion fills up to 6 m; a larger volume is a centre and a ring that follows it (particle budget: 500).
    static std::vector<Look> Looks(const game::Vec3& at, float radius) {
        if (radius <= 6) return {{at, radius, 0}};
        std::vector<Look> out{{at, radius * .45f, 0}};
        const float r = radius * .32f, ring = radius - r;
        for (int i = 0; i < 6; ++i) out.push_back({{at.x + std::cos(i * 1.0472f) * ring, at.y, at.z + std::sin(i * 1.0472f) * ring}, r, .1f + .03f * i});
        return out;
    }

private:
    std::vector<Pending> pending_;
    std::vector<Look> looks_;
    float guard_ = 0;
};

inline bool Within(const std::vector<std::pair<float, float>>& spans, float t) {
    return std::any_of(spans.begin(), spans.end(), [&](const auto& s) { return t >= s.first && t <= s.second; });
}

class Field {
public:
    using Ground = std::function<std::optional<float>(const game::Vec3&)>;
    explicit Field(Rules r = {}) : rules(r) {}
    Rules rules;
    const std::vector<Mine>& mines() const { return mines_; }
    void Clear() { mines_.clear(); }

    // At the cap the oldest one goes off at the next Tick, so nothing vanishes silently.
    void Release(const game::Vec3& at, const game::Vec3& velocity, bool hot, std::optional<float> fuse = {}) {
        if (mines_.size() >= rules.cap) {
            overflow_.push_back(mines_.front().at);
            mines_.erase(mines_.begin());
        }
        mines_.push_back({at, velocity, 0, -1, hot, fuse.value_or(rules.fuse)});
    }

    // One frame. `floorY`: used where the ground is unknown. `player`: feet position.
    std::vector<Blast> Tick(float dt, const game::Vec3& boss, const std::optional<game::Vec3>& player, bool enraged,
                            const std::vector<Body>& bodies, float floorY, const Ground& ground) {
        std::vector<Blast> out;
        for (const auto& at : overflow_) out.push_back({at, Cause::Cap});
        overflow_.clear();
        const auto chest = player ? std::optional<game::Vec3>({player->x, player->y + .9f, player->z}) : std::nullopt;
        std::erase_if(mines_, [&](const Mine& m) { return m.age > rules.maxAge || std::hypot(m.at.x - boss.x, m.at.z - boss.z) > rules.farAway; });
        std::erase_if(mines_, [&](Mine& m) {
            m.age += dt;
            m.hot = m.hot || enraged;
            if (m.lying < 0) {
                const auto before = m.at;
                m.velocity.y -= rules.gravity * dt;
                m.at = {m.at.x + m.velocity.x * dt, m.at.y + m.velocity.y * dt, m.at.z + m.velocity.z * dt};
                const float y = (ground ? ground(before) : std::nullopt).value_or(floorY);
                if (m.at.y <= y) { m.at.y = y; m.velocity = {}; m.lying = 0; }
            } else {
                m.lying += dt;
            }
            std::optional<Cause> cause;
            if (m.lying >= m.fuse) cause = Cause::Fuse;
            if (m.lying >= 0 && std::any_of(bodies.begin(), bodies.end(), [&](const Body& b) { return Distance(b.at, m.at) <= b.radius; })) cause = Cause::Body;
            if (m.hot && chest && Touches(m.at, *chest)) cause = Cause::Contact;
            if (cause) out.push_back({m.at, *cause});
            return cause.has_value();
        });
        for (size_t i = 0; i < out.size(); ++i)  // grows while a blast sets off its neighbours
            std::erase_if(mines_, [&](const Mine& m) {
                if (m.lying < 0 || Distance(m.at, out[i].at) > rules.chain) return false;
                out.push_back({m.at, Cause::Chain});
                return true;
            });
        for (auto& b : out) b.hurts = chest && Reaches(b.at, *chest, rules.blast);
        return out;
    }

private:
    bool Touches(const game::Vec3& at, const game::Vec3& chest) const { return Reaches(at, chest, rules.touch); }
    std::vector<Mine> mines_;
    std::vector<game::Vec3> overflow_;
};

}  // namespace nbl::lab::mhw_signature
