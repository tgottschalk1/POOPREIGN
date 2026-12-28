#include "lab/hd2_ai.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <format>
#include <fstream>
#include <numbers>
#include <stdexcept>
#include <unordered_map>
#include "game/camera.hpp"
#include "game/chr.hpp"
#include "lab/audio.hpp"
#include "lab/mc_fx.hpp"
#include "lab/mc_host.hpp"
#include "lab/mc_path.hpp"
#include "platform/log.hpp"

namespace nbl::lab {

namespace {
constexpr float Pi = std::numbers::pi_v<float>;
constexpr float Deg = Pi / 180;
constexpr float kGravity = 9.81f;
constexpr float kPlayerRadius = .45f, kPlayerHeight = 1.8f, kPlayerChest = 1.2f;
float Wrap(float a) { return std::remainder(a, 2 * Pi); }
const AnimDef* Anim(const BossDef& def, int id) {
    const auto it = std::find_if(def.animations.begin(), def.animations.end(), [id](const AnimDef& a) { return a.id == id; });
    return it == def.animations.end() ? nullptr : &*it;
}
float Duration(const BossDef& def, int id, float fallback) {
    const AnimDef* a = Anim(def, id);
    return a && a->duration > 0 ? a->duration : fallback;
}
uint32_t Rgba(int r, int g, int b, int a) { return uint32_t(r) | uint32_t(g) << 8 | uint32_t(b) << 16 | uint32_t(a) << 24; }
// one bot drop at a time across every HD2 unit of the session (the flare of each squad's first trooper calls it)
double g_lastDrop = -1e9;
double g_clock = -1;  // tests: simulated seconds (Hd2TestClock)
double Now() { return g_clock >= 0 ? g_clock : std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count(); }
// bot drop points the flares called (where the reinforcements will appear, when): a unit spawning on one arrives by drop
struct DropPoint { float x, z; double at; float height = -1; };  // height: the fall (carrier: its hover height; -1 = the unit's own)
std::vector<DropPoint> g_drops;
// every live HD2 unit's position (AiSquadMember spacing): units keep apart instead of stacking on one spot
struct Member { float x, z; double at; float seenX = 0, seenZ = 0, seenY = 0; double seen = -1e9; bool gun = false, advancing = false; };
std::unordered_map<uintptr_t, Member> g_members;
}  // namespace

void Hd2TestClock(double seconds) { g_clock = seconds; }
void NoteHd2Drop(float x, float z, float height) { g_drops.push_back({x, z, Now() + 14, std::clamp(height, 0.f, 12.f)}); }

// the combat walk clip for moving at `rel` radians off the facing (HD2 blends 16 directions; here the 4 extracted:
// forward within 50 deg, backward beyond 130, else the side); the clip in use is kept until the path leaves its sector
// by 20 deg more, so a path wobbling on a sector boundary does not flip clips
int Hd2Controller::DirClip(float rel) const {
    const float a = std::fabs(rel);
    auto sector = [&](int clip) {
        if (clip < 0) return false;
        if (clip == cfg_->walkF) return a < 50 * Deg;
        if (clip == cfg_->walkB) return a > 130 * Deg;
        if (clip == cfg_->walkR) return rel > 0 && a >= 50 * Deg && a <= 130 * Deg;
        if (clip == cfg_->walkL) return rel < 0 && a >= 50 * Deg && a <= 130 * Deg;
        return false;
    };
    if (dirClip_ >= 0) {  // hysteresis: the current clip holds 20 deg past its sector
        const float m = 20 * Deg;
        if (dirClip_ == cfg_->walkF && a < 50 * Deg + m) return dirClip_;
        if (dirClip_ == cfg_->walkB && a > 130 * Deg - m) return dirClip_;
        if (dirClip_ == cfg_->walkR && rel > 0 && a > 50 * Deg - m && a < 130 * Deg + m) return dirClip_;
        if (dirClip_ == cfg_->walkL && rel < 0 && a > 50 * Deg - m && a < 130 * Deg + m) return dirClip_;
    }
    for (const int c : {cfg_->walkF, cfg_->walkB, cfg_->walkR, cfg_->walkL})
        if (sector(c)) return c;
    return cfg_->walkF;  // a missing side clip (Hulks have no left strafe / back walk): walk forward
}

void Hd2Controller::Reset() {
    const auto keep = cfg_;
    *this = Hd2Controller();
    cfg_ = keep;
}

void Hd2Controller::Play(const std::string& role) {
    const auto it = cfg_->sounds.find(role);
    if (it == cfg_->sounds.end()) return;
    const auto& s = it->second;
    audio::PlaySample(s.files[size_t(std::uniform_int_distribution<int>(0, int(s.files.size()) - 1)(random_))], s.volume, s.pitchMin, s.pitchMax);
}

bool Hd2Controller::Request(uintptr_t boss, const BossDef& def, int clip, bool restart) {
    if (clip < 0) return false;
    if (clip == requested_ && !restart) return true;
    const AnimDef* a = Anim(def, clip);
    if (!a || a->request < 0 || !game::RequestAnimation(boss, a->request)) return false;
    requested_ = clip;
    requestedTime_ = 0;
    return true;
}

// the navmesh route to `wanted` (re-planned as it moves / every second); the steering point this frame; true = there
bool Hd2Controller::MoveTo(const Vec& wanted, float dt) {
    if (std::hypot(wanted.x - self_.x, wanted.z - self_.z) < 1.f) {
        route_.clear();
        return true;
    }
    routeAge_ += dt;
    const float gx = wanted.x - routeGoal_.x, gz = wanted.z - routeGoal_.z;
    if ((route_.empty() && !routeFailed_) || gx * gx + gz * gz > 1.f || routeAge_ > 1.f) {
        std::vector<game::Vec3> wp;
        routeFailed_ = !mc_path::Find({self_.x, self_.y, self_.z}, {wanted.x, wanted.y, wanted.z}, 4096, wp);
        route_.clear();
        for (const auto& w : wp) route_.push_back({w.x, w.y, w.z});
        routeGoal_ = wanted;
        routeAge_ = 0;
    }
    while (route_.size() > 1 && std::hypot(route_.front().x - self_.x, route_.front().z - self_.z) < .8f) route_.erase(route_.begin());
    steer_ = route_.empty() ? wanted : route_.front();
    return false;
}

// ProjectileWeapon: one bolt from the muzzle (feet + muzzle height, forward / right offsets) at the target's chest,
// inside the weapon's spread cone (WeaponData spread in mrad = the cone's full width)
void Hd2Controller::FireBolt(const BossDef& def) {
    const auto& w = cfg_->game.at("weapon");
    const float fx = -std::sin(yaw_), fz = -std::cos(yaw_), rx = -std::cos(yaw_), rz = std::sin(yaw_);
    const float fwd = w.value("muzzle_forward", .7f), right = w.value("muzzle_right", .25f), up = w.value("muzzle_height", 1.35f);
    const Vec from{self_.x + fx * fwd + rx * right, self_.y + up, self_.z + fz * fwd + rz * right};
    const float dx = target_.x - from.x, dy = target_.y + kPlayerChest - from.y, dz = target_.z - from.z;
    const float len = std::max(1e-3f, std::sqrt(dx * dx + dy * dy + dz * dz));
    const float half = w.value("spread_mrad", 150.f) / 2000.f;
    const float yaw = std::atan2(dx, dz) + Rand(-half, half), pitch = std::asin(std::clamp(dy / len, -1.f, 1.f)) + Rand(-half, half);
    const float speed = w.value("speed", 250.f);
    const float baseYaw = std::atan2(dx, dz), basePitch = std::asin(std::clamp(dy / len, -1.f, 1.f));
    for (int i = 0, n = std::max(1, w.value("pellets", 1)); i < n; ++i) {  // a shotgun's pellets each take their own spread
        const float py = i == 0 ? yaw : baseYaw + Rand(-half, half), pp = i == 0 ? pitch : basePitch + Rand(-half, half);
        Bolt b;
        b.pos = from;
        b.vel = {std::sin(py) * std::cos(pp) * speed, std::sin(pp) * speed, std::cos(py) * std::cos(pp) * speed};
        b.life = w.value("lifetime", 6.f);
        bolts_.push_back(b);
    }
    Play("fire");
    (void)def;
}

// Throwable: an arc landing at the player's feet after a flight time growing with the distance (ballistic solve)
void Hd2Controller::ThrowGrenade(const BossDef& def) {
    const auto& g = cfg_->game.at("grenade");
    const float fx = -std::sin(yaw_), fz = -std::cos(yaw_);
    const Vec from{self_.x + fx * .4f, self_.y + 1.6f, self_.z + fz * .4f};
    const float dist = std::hypot(target_.x - from.x, target_.z - from.z);
    const float t = std::clamp(dist / g.value("throw_speed", 12.f), .7f, 1.8f);
    Grenade n;
    n.pos = from;
    n.vel = {(target_.x - from.x) / t, (target_.y - from.y + .5f * kGravity * t * t) / t, (target_.z - from.z) / t};
    n.fuse = g.value("fuse", 5.f);
    n.groundY = target_.y;
    grenades_.push_back(n);
    platform::log::Info("ai: {} throws a grenade at {:.1f} m (fuse {:.1f} s)", def.id, dist, n.fuse);
}

float Hd2Config::AimOffset(float distance) const {
    // Keep the close correction within 30 degrees so the walk still faces forward.
    return std::asin(std::clamp(muzzleRight / std::max(distance, 1.2f), -.5f, .5f));
}

Hd2Config::Face Hd2Config::HullFace(float bearing) {
    // HP deltas lack a contact point. Approximate the struck plate by attacker azimuth.
    if (std::fabs(bearing) <= 45 * Deg) return Face::Front;
    if (std::fabs(bearing) >= 135 * Deg) return Face::Back;
    return bearing > 0 ? Face::Right : Face::Left;
}

// HealthComponent: the hit lands on a zone (weighted by the zones' share of the body); the zone takes it all, main
// health only its share (the rest is given back); a dead fatal zone kills, a dead gun arm leaves the fists
void Hd2Controller::Damaged(uintptr_t boss, const BossDef& def, int delta, int hpNow, int hpMax, bool front, Hd2Config::Face face) {
    if (delta <= 0) return;
    // the held shield (Heavy Devastator): a hit from in front lands on the shield while it holds - its own health and
    // armour (HD2 soldier_shield: 800, AV 4) - and the body takes nothing
    if (front && shieldHealth_ > 0) {
        // HD2: AV 4 shrugs off AP 3; Nightreign fights in melee in front of it, so the shield counts hits as equal
        // armour (65 %) - "player_factor" in hd2.json's shield overrides
        shieldHealth_ -= float(delta) * cfg_->Num("shield", "player_factor", .65f);
        game::SetHp(boss, std::min(hpMax, hpNow + delta));
        lastHp_ = std::min(hpMax, hpNow + delta);
        Play("shield_hit");
        platform::log::Info("ai: {} shield blocks {} (shield {:.0f} left){}", def.id, delta, std::max(0.f, shieldHealth_),
                            shieldHealth_ <= 0 ? " - SHIELD DESTROYED" : "");
        return;
    }
    if (cfg_->zones.empty()) return;
    // where the blow came from, in the body's frame (forward -Z, right -X): the attacker and, for shots, the line of sight
    std::array<float, 3> from{}, eye{}, aim{};
    bool located = false, camera = false;
    if (const auto pp = game::Position(attacker_)) {
        const float s = std::sin(yaw_), c = std::cos(yaw_);
        auto local = [&](float x, float y, float z) { return std::array<float, 3>{x * c - z * s, y, x * s + z * c}; };
        from = local(pp->x - self_.x, pp->y - self_.y, pp->z - self_.z);
        located = true;
        if (const auto cam = game::MainCamera(&*pp)) {
            camera = true;
            eye = local(cam->position.x - self_.x, cam->position.y - self_.y, cam->position.z - self_.z);
            aim = local(cam->forward.x, cam->forward.y, cam->forward.z);
        }
    }
    auto weight = [&](size_t i) {
        const auto& zone = cfg_->zones[i];
        if (zoneHealth_[i] <= 0 || (face != Hd2Config::Face::Any && zone.face != Hd2Config::Face::Any && zone.face != face)) return 0.f;
        if (!located || zone.radius <= 0) return zone.weight;
        return std::max(.03f, zone.weight) * Hd2Config::Contact(zone, from, camera ? &eye : nullptr, camera ? &aim : nullptr);
    };
    float total = 0;
    for (size_t i = 0; i < cfg_->zones.size(); ++i) total += weight(i);
    if (total <= 1e-4f && located) {  // nothing in reach by geometry: the plain body shares
        located = false;
        for (size_t i = 0; i < cfg_->zones.size(); ++i) total += weight(i);
    }
    if (total <= 0) return;
    float pick = Rand(0, total);
    size_t z = 0;
    for (; z < cfg_->zones.size(); ++z) {
        if (weight(z) <= 0) continue;
        if ((pick -= weight(z)) <= 0) break;
    }
    z = std::min(z, cfg_->zones.size() - 1);
    const auto& zone = cfg_->zones[z];
    // armour (HD2: penetration above the zone's armour value = full damage, equal = 65 %, below = it glances; here a
    // 25 % floor - Nightreign weapons carry no penetration, the player's is the config's player_ap)
    const int ap = int(cfg_->Num(nullptr, "player_ap", 3));
    const float armour = zone.armor < ap ? 1.f : zone.armor == ap ? .65f : .25f;
    const float dealt = float(delta) * armour;
    if (!zone.indestructible) zoneHealth_[z] -= dealt;
    const int giveBack = int(std::lround(float(delta) - dealt * zone.mainShare));
    int hp = std::clamp(hpNow + giveBack, 0, hpMax);
    if (zoneHealth_[z] <= 0) {
        if (zone.fatal) hp = 0;
        if (zone.gunArm) noGun_ = true;
        platform::log::Info("ai: {} zone {} destroyed{}{}", def.id, zone.name, zone.fatal ? " (fatal)" : "", zone.gunArm ? " - gun arm, melee only" : "");
        Play("zone_destroyed");
    }
    if (hp != hpNow) game::SetHp(boss, hp);
    lastHp_ = hp;
    const float healthScale = float(hpMax) / std::max(1.f, cfg_->Num("health", "main", float(hpMax)));
    platform::log::Info("ai: {} hit on {} ({} damage x{:.2f} armour, {:.0f}% to main, zone {:.0f}/{:.0f}) hp {}/{}", def.id, zone.name, delta, armour, zone.mainShare * 100,
                        std::max(0.f, zoneHealth_[z]), zone.health * healthScale, hp, hpMax);
}

// Damage states: grey smoke below 60 % health, dark smoke with sparks below 30 %, fire on a fresh wreck. Vehicles and Hulk
// class only; at most ~8 particles a second per body.
void Hd2Controller::Smoke(float dt, float health, bool wreck) {
    if (!cfg_->heavy || (!wreck && health > .6f) || (smokeTimer_ -= dt) > 0) return;
    smokeTimer_ = wreck || health < .3f ? .13f : .3f;
    const float up = wreck ? 1.f : std::max(1.6f, cfg_->Num("weapon", "muzzle_height", 1.8f));
    const game::Vec3 at{self_.x + Rand(-.5f, .5f), self_.y + up + Rand(-.2f, .3f), self_.z + Rand(-.5f, .5f)};
    const float grey = wreck || health < .3f ? .12f : .4f;
    mc_fx::Soft("smoke", at, {Rand(-.3f, .3f), 1.1f, Rand(-.3f, .3f)}, {grey, grey, grey, .6f, wreck ? .5f : .3f, wreck ? 1.5f : 1.f, 1.9f, .4f, .3f});
    if ((wreck && deathTime_ < 10) || (!wreck && health < .3f && Rand(0, 1) < .35f))
        wreck ? mc_fx::Soft("fire", at, {Rand(-.4f, .4f), 1.f, Rand(-.4f, .4f)}, {1, 1, 1, .95f, .45f, .25f, .7f, 1, 1.5f})
              : mc_fx::Soft("spark", at, {Rand(-3, 3), Rand(1, 4), Rand(-3, 3)}, {1, .75f, .35f, 1, .16f, .05f, .5f, 1, -9.8f});
}

void Hd2Controller::Tick(float dt, uintptr_t boss, uintptr_t player, const BossDef& def, bool paused) {
    if (!def.hd2) return;
    if (cfg_ != def.hd2.get() || unit_ != def.hd2->unit) {
        cfg_ = def.hd2.get();
        Reset();
        unit_ = cfg_->unit;
    }
    id_ = boss;
    attacker_ = player;
    dt = std::clamp(dt, 0.f, .1f);
    requestedTime_ += dt;
    const auto hp = game::Hp(boss);
    const auto bp = game::Position(boss), pp = game::Position(player);
    if (!hp || !bp || gone_) return;
    const auto& ai = cfg_->game.at("ai");
    if ((*hp)[1] > 0 && (*hp)[1] != zoneScaleMaxHp_) {
        const float maxHp = float((*hp)[1]);
        if (zoneScaleMaxHp_ == 0) {
            const float scale = maxHp / std::max(1.f, cfg_->Num("health", "main", maxHp));
            for (const auto& z : cfg_->zones) zoneHealth_.push_back(z.health * scale);
            shieldHealth_ = cfg_->Num("shield", "health", 0) * scale;
        } else {
            const float scale = maxHp / float(zoneScaleMaxHp_);
            for (float& remaining : zoneHealth_) remaining *= scale;
            shieldHealth_ *= scale;
        }
        zoneScaleMaxHp_ = (*hp)[1];
    }
    for (auto& [left, role] : timedSounds_)
        if ((left -= dt) <= 0) Play(role);
    std::erase_if(timedSounds_, [](const auto& s) { return s.first <= 0; });
    // bolts and grenades keep flying after the shooter dies
    const auto tracer = cfg_->game.contains("weapon") ? cfg_->game["weapon"].value("tracer", std::vector<float>{255, 70, 30, 235, .07f}) : std::vector<float>{};
    const uint32_t tracerRgba = tracer.size() >= 4 ? Rgba(int(tracer[0]), int(tracer[1]), int(tracer[2]), int(tracer[3])) : Rgba(255, 70, 30, 235);
    const float tracerWidth = tracer.size() >= 5 ? tracer[4] : .07f, drag = cfg_->Num("weapon", "drag", 0);
    for (auto& b : bolts_) {
        const Vec from = b.pos;
        b.vel.y -= kGravity * cfg_->Num("weapon", "gravity", 1) * dt * .05f;  // 250 m/s bolts barely drop over the lab
        if (drag > 0) {  // ProjectileInfo drag: a flame particle (drag 10) stops ~6 m out, a bolt (1.5) barely slows
            const float k = std::exp(-drag * dt);
            b.vel = {b.vel.x * k, b.vel.y * k, b.vel.z * k};
        }
        b.pos = {b.pos.x + b.vel.x * dt, b.pos.y + b.vel.y * dt, b.pos.z + b.vel.z * dt};
        b.life -= dt;
        const float speed = std::max(1e-3f, std::sqrt(b.vel.x * b.vel.x + b.vel.y * b.vel.y + b.vel.z * b.vel.z));
        const float tail = std::min(2.f, speed * .012f);
        mc_fx::Beam({b.pos.x - b.vel.x / speed * tail, b.pos.y - b.vel.y / speed * tail, b.pos.z - b.vel.z / speed * tail},
                    {b.pos.x, b.pos.y, b.pos.z}, tracerWidth, tracerRgba);
        if (pp && b.life > 0) {  // the segment against the player's capsule (feet .. feet + height, radius)
            const float sx = b.pos.x - from.x, sz = b.pos.z - from.z, sl = sx * sx + sz * sz;
            float u = sl > 1e-6f ? ((pp->x - from.x) * sx + (pp->z - from.z) * sz) / sl : 0.f;
            u = std::clamp(u, 0.f, 1.f);
            const float cx = from.x + sx * u, cy = from.y + (b.pos.y - from.y) * u, cz = from.z + sz * u;
            if (std::hypot(cx - pp->x, cz - pp->z) < kPlayerRadius && cy > pp->y && cy < pp->y + kPlayerHeight) {
                const std::string clip = cfg_->game.at("weapon").value("impact", std::string());
                if (!clip.empty() && mc_host::Attached()) mc_host::Strike(clip, {cx, cy, cz}, {b.vel.x, b.vel.y, b.vel.z}, id_);
                platform::log::Info("ai: {} bolt hits the player (host {})", def.id, mc_host::Attached() ? clip : std::string("missing"));
                b.life = 0;
            }
        }
    }
    std::erase_if(bolts_, [](const Bolt& b) { return b.life <= 0; });
    for (auto& g : grenades_) {
        if (!g.landed) {
            g.vel.y -= kGravity * dt;
            g.pos = {g.pos.x + g.vel.x * dt, g.pos.y + g.vel.y * dt, g.pos.z + g.vel.z * dt};
            if (g.vel.y < 0 && g.pos.y <= g.groundY + .1f) {
                g.landed = true;
                g.pos.y = g.groundY + .1f;
                if (const auto gr = mc_path::Ground({g.pos.x, g.pos.y, g.pos.z}, 2.f)) g.pos.y = gr->y + .1f;
            }
        }
        g.fuse -= dt;
        const bool blink = std::fmod(g.fuse, .5f) < .25f;
        mc_fx::Beam({g.pos.x, g.pos.y - .08f, g.pos.z}, {g.pos.x, g.pos.y + .08f, g.pos.z}, .16f, blink ? Rgba(255, 40, 20, 255) : Rgba(70, 70, 70, 255));
        if (g.fuse <= 0) {  // ExplosionInfo: full damage inside the inner radius, falling off to the outer
            const auto& gj = cfg_->game.at("grenade");
            const auto radii = gj.value("radii", std::vector<float>{1.2f, 6.f});
            const auto tiers = gj.value("impacts", std::vector<std::string>{});
            mc_fx::Blast({g.pos.x, g.pos.y + .3f, g.pos.z}, 3.f);
            Play("explode");
            if (pp && !tiers.empty() && radii.size() == 2) {
                const float d = std::hypot(pp->x - g.pos.x, pp->z - g.pos.z) - kPlayerRadius, h = std::fabs(pp->y - g.pos.y);
                if (d < radii[1] && h < radii[1]) {
                    const float f = d <= radii[0] ? 0.f : (d - radii[0]) / std::max(.1f, radii[1] - radii[0]);
                    const size_t tier = std::min(tiers.size() - 1, size_t(f * float(tiers.size())));
                    if (mc_host::Attached())
                        mc_host::Strike(tiers[tier], {pp->x, pp->y + 1.f, pp->z}, {pp->x - g.pos.x, 1.f, pp->z - g.pos.z}, id_);
                    platform::log::Info("ai: {} grenade explodes {:.1f} m from the player (tier {})", def.id, d, tier);
                }
            }
        }
    }
    std::erase_if(grenades_, [](const Grenade& g) { return g.fuse <= 0; });
    if ((*hp)[0] <= 0) {
        if (!deathRequested_) {
            g_members.erase(boss);
            deathRequested_ = true;
            Request(boss, def, cfg_->death, true);
            Play("death");
            if (const float t = cfg_->Num("leap", "death_explode_s", -1); t > 0) timedSounds_.emplace_back(t, "jet_explode");
            platform::log::Info("ai: {} destroyed", def.id);
        }
        self_ = {bp->x, bp->y, bp->z};
        Smoke(dt, 0, true);
        // a wreck stays 20 s (the raid director clears the oldest early when several lie around)
        if ((deathTime_ += dt) >= std::max(cfg_->Num(nullptr, "corpse_s", 8), cfg_->heavy ? 20.f : 0.f)) {
            gone_ = true;
            game::SetPosition(boss, {bp->x, bp->y - 200.f, bp->z});
        }
        return;
    }
    self_ = {bp->x, bp->y, bp->z};
    if (!yawKnown_)
        if (const auto y = game::Yaw(boss)) yaw_ = *y, yawKnown_ = true;
    if (!haveSpawn_) {
        haveSpawn_ = true;
        spawn_ = self_;
        ammo_ = int(cfg_->Num("weapon", "magazine", 30));
        noGun_ = ammo_ <= 0;  // melee units (Berserker): no firearm at all
        grenadeReady_ = Rand(3, cfg_->Num("grenade", "interval", 25));
        // a reinforcement standing on a drop point a flare called in the last seconds arrives by bot drop: set up in
        // the air once (never written again - Havok warps every frame sink bodies) and falls in HD2's falling pose
        std::erase_if(g_drops, [](const DropPoint& d) { return Now() - d.at > 6; });
        // (hulks, tanks and striders have no falling clips: they fall in the pose they stand in, only out of a ship)
        {
            const bool clips = cfg_->dropFalling >= 0 && cfg_->dropLanding >= 0;
            const auto it = std::find_if(g_drops.begin(), g_drops.end(), [&](const DropPoint& d) { return (clips || d.height > 0) && std::hypot(d.x - self_.x, d.z - self_.z) < 2.f; });
            if (it != g_drops.end()) {
                dropping_ = true;
                dropTime_ = 0;
                const float fall = it->height > 0 ? it->height : cfg_->dropHeight;
                g_drops.erase(it);
                dropLastY_ = self_.y + fall;
                game::SetPosition(boss, {self_.x, self_.y + fall, self_.z});
                Request(boss, def, cfg_->dropFalling, true);
                mode_ = Mode::Combat;  // bots dropped in know where the fight is
                sensed_ = true;
                if (pp) lastKnown_ = {pp->x, pp->y, pp->z};
            }
        }
        platform::log::Info("ai: {} spawned (guard, magazine {}){}", def.id, ammo_, dropping_ ? " - bot drop" : "");
    }
    // Invasion ships (roster "flight"): the whole flight is in the clips, the body never leaves the drop point. The clips
    // change at rest poses (hover), a moment early so the graph never falls back to the parked idle pose in between.
    if (const auto flight = cfg_->game.find("flight"); flight != cfg_->game.end()) {
        const float in = flight->value("in_s", 6.5f), hover = flight->value("hover_s", 3.5f), out = flight->value("out_s", 7.f), early = .06f;
        const float before = carrierTime_;
        carrierTime_ += dt;
        const char* clip = carrierTime_ < in - early ? "FlyIn" : carrierTime_ < in + hover - 2 * early ? "Hover" : "FlyOut";
        if (before == 0) platform::log::Info("ai: {} flies in", def.id);
        Request(boss, def, cfg_->Clip(clip));
        if (carrierTime_ >= in + hover + out - 4 * early) {
            platform::log::Info("ai: {} flew off after {:.1f} s", def.id, carrierTime_);
            game::SetPosition(boss, {self_.x, self_.y - 300.f, self_.z});
            game::SetHp(boss, 0);
        }
        return;
    }
    if (dropping_) {
        dropTime_ += dt;
        const bool still = std::fabs(self_.y - dropLastY_) < .02f && dropTime_ > .25f;
        dropLastY_ = self_.y;
        if (still || dropTime_ > 3.f) {
            dropping_ = false;
            act_ = Act::Stagger;  // a one-shot the AI waits out (no turning, no shots) - the landing crouch
            actTime_ = 0;
            actLength_ = Duration(def, cfg_->dropLanding, 1.f);
            Request(boss, def, cfg_->dropLanding, true);
            platform::log::Info("ai: {} landed after {:.2f} s", def.id, dropTime_);
        } else {
            Request(boss, def, cfg_->dropFalling);
            return;
        }
    }
    // the hit: zones, stagger, alert
    int hpNow = (*hp)[0];
    if (lastHp_ && hpNow < *lastHp_) {
        const int delta = *lastHp_ - hpNow;
        sensed_ = true;
        Play("hurt");
        auto face = Hd2Config::Face::Any;
        bool front = false;  // the player in front of the body (within the shield's arc)
        if (pp) {
            const float rel = Wrap(std::atan2(-(pp->x - self_.x), -(pp->z - self_.z)) - yaw_);
            lastKnown_ = {pp->x, pp->y, pp->z};
            face = Hd2Config::HullFace(rel);
            front = std::fabs(rel) < cfg_->Num("shield", "arc_deg", 70) * Deg;
        }
        Damaged(boss, def, delta, hpNow, (*hp)[1], front, face);
        hpNow = *lastHp_;
        if (hpNow <= 0) return;
        if (pp && std::hypot(pp->x - self_.x, pp->z - self_.z) > cfg_->closeRange) suppressed_ = 3;
        const float frac = cfg_->Num("stagger", "fraction", .2f);
        if (pp && float(delta) >= frac * float((*hp)[1]) && act_ != Act::Stagger) {
            // the directional stagger: from the hit's side (the player relative to the body)
            const float rel = Wrap(std::atan2(-(pp->x - self_.x), -(pp->z - self_.z)) - yaw_);
            const int k = std::fabs(rel) < Pi / 4 ? 0 : std::fabs(rel) > 3 * Pi / 4 ? 1 : rel > 0 ? 3 : 2;  // front hit -> knocked back
            if (const int clip = cfg_->staggers[size_t(k)]; clip >= 0) {
                act_ = Act::Stagger;
                actTime_ = 0;
                actLength_ = Duration(def, clip, 1.f);
                Request(boss, def, clip, true);
                platform::log::Info("ai: {} staggered", def.id);
            }
        }
    }
    lastHp_ = hpNow;
    Smoke(dt, float(hpNow) / float(std::max(1, (*hp)[1])), false);
    suppressed_ -= dt;
    if (paused || !pp) {
        act_ = Act::None;
        Request(boss, def, cfg_->idle);
        return;
    }
    target_ = {pp->x, pp->y, pp->z};
    {
        Member& me = g_members[boss];
        me.x = self_.x, me.z = self_.z, me.at = Now(), me.advancing = advancing_;
        me.gun = !noGun_ && cfg_->game.at("weapon").value("magazine", 0) > 0;
    }
    float mateDist = 1e9, mateRel = 0;  // the nearest live squadmate: distance, side (radians off the facing)
    int mates = 0, gunners = 0, advancers = 0;  // live squadmates in the squad's radius (AiSquadMember follow)
    std::optional<Vec> told;                    // where a squadmate sees the player right now
    for (auto it = g_members.begin(); it != g_members.end();) {
        if (Now() - it->second.at > 1.0) { it = g_members.erase(it); continue; }
        if (it->first != boss) {
            const float d = std::hypot(it->second.x - self_.x, it->second.z - self_.z);
            if (d < cfg_->squadRadius) {
                ++mates;
                gunners += it->second.gun, advancers += it->second.advancing;
                if (Now() - it->second.seen < .5) told = Vec{it->second.seenX, it->second.seenY, it->second.seenZ};
            }
            if (d < mateDist) mateDist = d, mateRel = Wrap(std::atan2(-(it->second.x - self_.x), -(it->second.z - self_.z)) - yaw_);
        }
        ++it;
    }
    if (dt > 0) {
        const float s = std::hypot(target_.x - lastPlayer_.x, target_.z - lastPlayer_.z) / dt;
        if (s < 20) playerSpeed_ += (s - playerSpeed_) * std::min(1.f, dt * 4);
    }
    lastPlayer_ = target_;
    const float dist = std::hypot(target_.x - self_.x, target_.z - self_.z);
    const float fx = -std::sin(yaw_), fz = -std::cos(yaw_);
    const float angleTo = std::acos(std::clamp(((target_.x - self_.x) * fx + (target_.z - self_.z) * fz) / std::max(1e-3f, dist), -1.f, 1.f)) / Deg;
    // the barrel-aim turn (see the facing below) and the gun's own angle to the player: the gun checks its facing against
    // the aimed direction - at 1 m a 0.6 m off-centre muzzle turned the body ~40 deg off the player and the "within 20
    // deg" check never let a Devastator fire point-blank (in game 2026-11-07).
    const bool gunHeld = !noGun_ && cfg_->game.at("weapon").value("magazine", 0) > 0;
    const float aimOff = gunHeld && std::fabs(cfg_->muzzleRight) > .02f ? cfg_->AimOffset(dist) : 0.f;
    const float angleGun = dist > .1f ? std::fabs(Wrap(std::atan2(-(target_.x - self_.x), -(target_.z - self_.z)) - aimOff - yaw_)) / Deg : 0.f;
    // SensorEye (sight range, field of view) / SensorEar (hearing range: a moving player is heard)
    const bool canSee = dist <= ai.value("sight", 50.f) && (mode_ == Mode::Combat || angleTo <= ai.value("fov", 120.f) / 2);
    const bool canHear = dist <= ai.value("hearing", 40.f) * std::clamp(playerSpeed_ / 6.f, 0.f, 1.f);
    if (canSee) {
        Member& me = g_members[boss];
        me.seenX = target_.x, me.seenY = target_.y, me.seenZ = target_.z, me.seen = Now();
    }
    if (mode_ == Mode::Guard && (canSee || canHear || sensed_ || told || dist < ai.value("notice", 8.f))) {
        mode_ = Mode::Combat;
        lastKnown_ = told && !canSee ? *told : target_;  // a hit from out of sight still tells it where the shooter is
        combatTime_ = lostTime_ = 0;
        sensed_ = false;
        Play("alert");
        platform::log::Info("ai: {} engages at {:.1f} m ({})", def.id, dist, canSee ? "seen" : canHear ? "heard" : "hit");
    }
    if (mode_ == Mode::Combat) {
        combatTime_ += dt;
        // the flare: only a unit left alone calls for help, a few seconds into the fight (one bot drop at a time across
        // the session). Commissars always do, the other flare carriers by their chance.
        const auto fl = cfg_->game.value("flare", nlohmann::json::object());
        if (!fl.empty() && !flared_ && mates == 0 && combatTime_ > 4 && act_ == Act::None && canSee && Now() - g_lastDrop > fl.value("global_cooldown", 45.f) &&
            (cfg_->unit.find("commissar") != std::string::npos || Rand(0, 1) < fl.value("chance", .5f) || (combatTime_ = -20, false))) {
            flared_ = true;
            g_lastDrop = Now();
            act_ = Act::Flare;
            actTime_ = 0;
            actLength_ = fl.value("aim_s", 1.2f);
            if (cfg_->flareClip >= 0) {
                Request(boss, def, cfg_->flareClip, true);
                actLength_ = std::max(actLength_, Duration(def, cfg_->flareClip, 1.f) * .9f);
            }
            flareTimer_ = fl.value("delay", 4.f);
            platform::log::Info("ai: {} fires a flare - bot drop in {:.0f} s", def.id, flareTimer_);
        }
    }
    if (canSee || canHear) lastKnown_ = target_, lostTime_ = 0;
    else if (told) lastKnown_ = *told, lostTime_ = 0;
    else if (mode_ == Mode::Combat && (lostTime_ += dt) > 2 + cfg_->investigate) {
        mode_ = Mode::Guard;  // it covered the spot, walked there and looked round: back to its post
        weapon_ = Weapon::Ready;
        advancing_ = sensed_ = false;
        platform::log::Info("ai: {} lost the player", def.id);
    }
    const Vec watch = canSee || canHear ? target_ : lastKnown_;  // it cannot track what it does not sense
    const float watchDist = std::hypot(watch.x - self_.x, watch.z - self_.z);
    // Gunship carrier (roster "carrier"): HD2's gunships / dropships deliver troops - fly in at the player, hover and drop
    // a squad (arriving by bot drop), turn away and fly off, then vanish. It never fights (owner 2026-11-08: "their whole
    // purpose is to swoop in and drop in enemies then fly off")
    if (cfg_->game.contains("carrier")) {
        const auto& cc = cfg_->game.at("carrier");
        carrierTime_ += dt;
        const int walk = cfg_->walkF >= 0 ? cfg_->walkF : cfg_->walk;
        const float toPlayer = std::atan2(-(target_.x - self_.x), -(target_.z - self_.z));
        float want = toPlayer;
        int clip = cfg_->idle;
        // flight (2026-12-14, owner 2026-12-13: "fly in from the distance, drop down enemies from inside like in hd2, then
        // fly away into the distance despawning"): its clips have no travel, so it sat where it spawned. It is moved out
        // to `approach_from` metres on its first tick, flown in at `fly_speed` to `hover_dist`, and after the drop flown
        // off along its heading until `leave_dist` (or `leave_s`). Horizontal steps only; Havok keeps it on the ground
        // (the model hovers lift_m above its capsule).
        const float flySpeed = cc.value("fly_speed", 14.f);
        auto fly = [&](float heading, float step) {
            if (step <= 0) return;
            if (const auto at = game::Position(boss))
                game::SetPosition(boss, {at->x - std::sin(heading) * step, at->y, at->z - std::cos(heading) * step});
        };
        if (!carrierPlaced_) {
            carrierPlaced_ = true;
            const float from = cc.value("approach_from", 60.f), dx = self_.x - target_.x, dz = self_.z - target_.z, d = std::hypot(dx, dz);
            if (from > d + 1.f && d > .1f) {
                game::Vec3 at{target_.x + dx / d * from, self_.y, target_.z + dz / d * from};
                if (const auto g = mc_path::Ground(at, 12.f)) {
                    game::SetPosition(boss, {g->x, g->y + .2f, g->z});
                    platform::log::Info("ai: {} carrier flies in from {:.0f} m", def.id, from);
                }
            }
        }
        if (carrierStage_ == 0) {
            clip = walk;
            fly(toPlayer, std::min(flySpeed * dt, std::max(0.f, dist - cc.value("hover_dist", 14.f))));
            if (dist < cc.value("hover_dist", 14.f) + .5f || carrierTime_ > cc.value("approach_s", 10.f)) carrierStage_ = 1, carrierTime_ = 0;
        } else if (carrierStage_ == 1) {
            if (!flareCalled_ && carrierTime_ > cc.value("drop_at", 1.2f)) {
                flareCalled_ = true;
                const auto ids = cc.value("ids", std::vector<std::string>{});
                const auto cn = cc.value("count", std::vector<int>{3, 5});
                const int n = ids.empty() ? 0 : std::uniform_int_distribution<int>(cn.size() == 2 ? cn[0] : 3, cn.size() == 2 ? cn[1] : 5)(random_);
                for (int i = 0; i < n; ++i) {
                    // from inside: out of its belly (a ring under the hull), falling from its hover height
                    const float a = 2 * Pi * (float(i) + Rand(0, .5f)) / float(n), r = Rand(1.f, cc.value("drop_radius", 2.5f));
                    game::Vec3 at{self_.x + std::cos(a) * r, self_.y, self_.z + std::sin(a) * r};
                    if (const auto g = mc_path::Ground(at, 8.f)) at = {g->x, g->y + .2f, g->z};
                    summons_.push_back({ids[size_t(std::uniform_int_distribution<int>(0, int(ids.size()) - 1)(random_))], at});
                    g_drops.push_back({at.x, at.z, Now(), std::clamp(cfg_->Num("carrier", "drop_height", 9.f), 0.f, 12.f)});
                }
                platform::log::Info("ai: {} carrier drops {} units", def.id, n);
            }
            if (carrierTime_ > cc.value("hover_s", 4.5f)) carrierStage_ = 2, carrierTime_ = 0;
        } else if (carrierStage_ == 2) {
            want = Wrap(toPlayer + Pi);
            clip = walk;
            // gathering speed as it turns away
            fly(yaw_, flySpeed * std::min(1.f, carrierTime_ / 2.f) * dt);
            if (carrierTime_ > cc.value("leave_s", 12.f) || (carrierTime_ > 2.f && dist > cc.value("leave_dist", 70.f))) {
                carrierStage_ = 3;
                if (const auto bp = game::Position(boss)) game::SetPosition(boss, {bp->x, bp->y - 300.f, bp->z});
                game::SetHp(boss, 0);
                platform::log::Info("ai: {} carrier flew off", def.id);
            }
        }
        if (carrierStage_ < 3) {
            const float e = Wrap(want - yaw_);
            yaw_ = Wrap(yaw_ + std::clamp(e, -90 * Deg * dt, 90 * Deg * dt));
            game::SetYaw(boss, yaw_);
            Request(boss, def, clip, false);
        }
        return;
    }
    // Factory Strider: its factory bay deploys a squad beside it every interval while it fights (roster "factory")
    if (mode_ == Mode::Combat && cfg_->game.contains("factory")) {
        const auto& fc = cfg_->game.at("factory");
        if (factoryTimer_ < 0) factoryTimer_ = fc.value("first", 8.f);
        if ((factoryTimer_ -= dt) <= 0) {
            const auto iv = fc.value("interval", std::vector<float>{25, 30});
            factoryTimer_ = iv.size() == 2 ? Rand(iv[0], iv[1]) : 25.f;
            const auto ids = fc.value("ids", std::vector<std::string>{});
            const auto cn = fc.value("count", std::vector<int>{2, 3});
            const int n = ids.empty() ? 0 : std::uniform_int_distribution<int>(cn.size() == 2 ? cn[0] : 2, cn.size() == 2 ? cn[1] : 3)(random_);
            for (int i = 0; i < n; ++i) {
                const float a = Rand(0, 2 * Pi), r = Rand(fc.value("radius", 7.f) * .6f, fc.value("radius", 7.f));
                game::Vec3 at{self_.x + std::cos(a) * r, self_.y, self_.z + std::sin(a) * r};
                if (const auto g = mc_path::Ground(at, 6.f)) at = {g->x, g->y + .2f, g->z};
                summons_.push_back({ids[size_t(std::uniform_int_distribution<int>(0, int(ids.size()) - 1)(random_))], at});
            }
            platform::log::Info("ai: {} factory deploys {} units", def.id, n);
        }
    }
    if (flared_ && !flareCalled_ && (flareTimer_ -= dt) <= 0) {  // the bot drop lands round the flare
        flareCalled_ = true;
        const auto& fl = cfg_->game.at("flare");
        const auto s = fl.value("summons", nlohmann::json::object());
        const auto ids = s.value("ids", std::vector<std::string>{});
        const int n = ids.empty() ? 0 : std::uniform_int_distribution<int>(s.value("min", 2), std::max(s.value("min", 2), s.value("max", 4)))(random_);
        for (int i = 0; i < n; ++i) {
            const float a = Rand(0, 2 * Pi), r = Rand(2, s.value("radius", 6.f));
            game::Vec3 at{self_.x + std::cos(a) * r, self_.y, self_.z + std::sin(a) * r};
            if (const auto g = mc_path::Ground(at, 4.f)) at = {g->x, g->y + .2f, g->z};
            summons_.push_back({ids[size_t(std::uniform_int_distribution<int>(0, int(ids.size()) - 1)(random_))], at});
            g_drops.push_back({at.x, at.z, Now()});
        }
        platform::log::Info("ai: {} bot drop: {} reinforcements", def.id, n);
    }
    if (flared_ && !flareCalled_ && act_ == Act::Flare && cfg_->flareClip < 0) {  // the overlay flare rising (no native flare)
        const float h = std::min(40.f, actTime_ * 25.f);
        mc_fx::Beam({self_.x, self_.y + 2.f + h - 2.f, self_.z}, {self_.x, self_.y + 2.f + h, self_.z}, .25f, Rgba(255, 30, 20, 255));
    }
    // AiEnemyVOIdleSettings: the bots' radio chatter now and then (more often in combat)
    if ((voTimer_ -= dt) <= 0) {
        voTimer_ = mode_ == Mode::Combat ? Rand(6, 12) : Rand(10, 20);
        if (act_ != Act::Stagger) Play("idle");
    }
    steer_.reset();
    moveClip_ = -1;
    faceTarget_ = false;
    meleeReady_ -= dt;
    grenadeReady_ -= dt;
    rocketReady_ -= dt;
    leapReady_ -= dt;
    if (reloadLeft_ > 0 && (reloadLeft_ -= dt) <= 0) ammo_ = int(cfg_->Num("weapon", "magazine", 30));
    if (rocketsLeft_ < 0) rocketsLeft_ = cfg_->rocketMagazine;
    if (rocketsLeft_ == 0 && cfg_->rocketReload > 0 && (rocketRefill_ += dt) >= cfg_->rocketReload) {
        rocketsLeft_ = cfg_->rocketMagazine;
        rocketRefill_ = 0;
    }
    const auto& w = cfg_->game.at("weapon");
    const float engageMin = ai.value("engage_min", 5.f), engageMax = std::min(ai.value("engage_max", 20.f), w.value("range_m", 1e9f));
    const float meleeRange = cfg_->Num("melee", "range", 2.4f);
    const bool gun = !noGun_ && w.value("magazine", 0) > 0;
    const float interval = cfg_->nativeFire ? cfg_->shotInterval : 60.f / std::max(1.f, w.value("rpm", 425.f));
    // one-shot actions in progress (reload, grenade throw, melee, stagger) and the flare
    if (act_ != Act::None) {
        actTime_ += dt;
        faceTarget_ = act_ != Act::Stagger;
        if (act_ == Act::Reload && actTime_ >= actLength_) ammo_ = int(w.value("magazine", 30));
        if (act_ == Act::Throw && !thrown_ && actTime_ >= cfg_->Num("grenade", "release", 1.f)) {
            thrown_ = true;
            ThrowGrenade(def);
        }
        if (actTime_ >= actLength_) act_ = Act::None;
    }
    // the weapon runs beside the movement: aim -> burst at the weapon's RPM -> burst delay (HD2 bots fire on the move;
    // the old controller stood in the aim pose for the whole aim / burst / 3 s delay - owner: "really awkward")
    if (weapon_ == Weapon::Firing && act_ != Act::None && act_ != Act::Flare) {  // a stagger / melee / throw cuts the burst
        ammo_ = std::max(0, ammo_ - shotsDone_);
        weapon_ = Weapon::Cooling;
        coolLeft_ = w.value("burst_delay", 3.2f) * .5f;
    }
    weaponTime_ += dt;
    // walking bursts start / end on the loop seam of the walk / fire-walk clip (both are the same motion; switching
    // mid-stride restarted the legs - owner 2026-11-08: "when anything shoots they kind of stop their walking animation
    // for a moment"). A moving fire variant shoots one burst from its start (tools/hd2/build_hd2_enemy.py).
    const auto curAnim = game::CurrentAnimation(boss);
    auto movingClip = [&](int id) {
        for (int w : {cfg_->walkF, cfg_->walkB, cfg_->walkL, cfg_->walkR, cfg_->walk})
            if (w >= 0 && (id == w || cfg_->IsFireOf(w, id))) return true;
        return false;
    };
    const bool onWalk = cfg_->nativeFire && curAnim && movingClip(curAnim->id);
    const bool atSeam = curAnim && curAnim->length > .2f && curAnim->time >= curAnim->length - std::max(.05f, dt * 1.6f);
    switch (weapon_) {
    case Weapon::Aiming:
        if (!canSee || dist > w.value("range_m", 1e9f) || angleGun > 35 || act_ != Act::None) {
            weapon_ = Weapon::Ready;
        } else if (weaponTime_ >= w.value("aim_time", .25f) &&
                   (!onWalk || atSeam || weaponTime_ >= w.value("aim_time", .25f) + (curAnim ? curAnim->length : 1.f) + .1f)) {
            weapon_ = Weapon::Firing;
            weaponTime_ = 0;
            shotsDone_ = 0;
            burstLen_ = std::max(1, std::min(ammo_, int(w.value("burst", 5))));
            // under fire from afar the accuracy drops to the source's share: the spread cone widens by 1 / accuracy
            aimError_ = suppressed_ > 0 ? Rand(-1, 1) * std::min(8 * Deg, w.value("spread_mrad", 100.f) / 2000.f * (1 / cfg_->suppressedAccuracy - 1) + 2 * Deg) : 0.f;
            // A walk burst locks movement until the last shot. The IC scatter rifle
            // covers 10.8 m in that time. Plant at the seam if it would overrun melee.
            if (move_ == Move::Advance && cfg_->nativeFire && cfg_->FireOf(cfg_->aim, cfg_->FireBandOf(dist)) >= 0 &&
                dist <= meleeRange + cfg_->Num("speeds", "FireWalkF", 0.f) * interval * float(burstLen_ - 1)) {
                move_ = Move::Hold;
                moveLeft_ = 0;
            }
            fireBand_ = cfg_->FireBandOf(dist);  // the aim band (tall guns) is fixed for the whole burst
            fireRestart_ = true;
        }
        break;
    case Weapon::Firing: {
        // native: the fire clip's TAE events shoot (one per interval from its start); the controller keeps the count
        const int due = std::min(burstLen_, int(weaponTime_ / interval) + 1);
        for (; shotsDone_ < due; ++shotsDone_) {
            ++shots_;
            if (cfg_->nativeFire) Play("fire");
            else FireBolt(def);
        }
        if (weaponTime_ >= float(burstLen_ - 1) * interval + std::min(.1f, interval * .7f) &&
            (!onWalk || atSeam || weaponTime_ >= float(burstLen_) * interval + (curAnim ? curAnim->length : 1.f) + .1f)) {
            ammo_ = std::max(0, ammo_ - burstLen_);
            weapon_ = Weapon::Cooling;
            weaponTime_ = 0;
            coolLeft_ = w.value("burst_delay", 3.2f) * Rand(.85f, 1.15f);
        }
        break;
    }
    case Weapon::Cooling:
        if ((coolLeft_ -= dt) <= 0) weapon_ = Weapon::Ready;
        break;
    default:
        break;
    }
    if (act_ == Act::None && mode_ == Mode::Combat) {
        faceTarget_ = true;
        const bool busy = weapon_ == Weapon::Aiming || weapon_ == Weapon::Firing;
        if (!busy && dist < meleeRange && meleeReady_ <= 0 && !cfg_->melee.empty() && angleTo < 60) {
            const int clip = cfg_->melee[size_t(std::uniform_int_distribution<int>(0, int(cfg_->melee.size()) - 1)(random_))];
            act_ = Act::Melee;
            actTime_ = 0;
            actLength_ = Duration(def, clip, 1.3f);
            meleeReady_ = actLength_ + std::max(cfg_->Num("melee", "cooldown", 1.f), gun ? Rand(2.5f, 4.5f) : 0.f);  // gunners shoot between punches
            Request(boss, def, clip, true);
            platform::log::Info("ai: {} melee at {:.1f} m", def.id, dist);
        } else if (!busy && gun && ammo_ <= 0 && reloadLeft_ <= 0 && cfg_->reload >= 0 && move_ == Move::Hold) {
            // holding position: the reload clip (HD2 reloads on an upper-body layer; standing is where the full clip fits)
            act_ = Act::Reload;
            actTime_ = 0;
            actLength_ = Duration(def, cfg_->reload, 3.3f);
            weapon_ = Weapon::Ready;
            Request(boss, def, cfg_->reload, true);
        } else if (!busy && gun && ammo_ <= 0 && reloadLeft_ <= 0) {
            // on the move (or no reload clip - Hulks): the magazine refills over the reload time while the unit keeps
            // walking, without firing (the old controller stood for the whole 3-4 s clip: ~30 % of a Devastator's fight)
            reloadLeft_ = cfg_->reload >= 0 ? Duration(def, cfg_->reload, 3.3f) : cfg_->Num("weapon", "reload_s", 2.5f);
        } else if (!busy && cfg_->leapClip >= 0 && (leapReady_ <= 0 || force_ == "leap") && canSee && angleTo < 25 &&
                   ((dist >= cfg_->leapMin && dist <= cfg_->leapMax) || force_ == "leap")) {
            // jetpack leap toward the player (the hop is in HD2's clip, the travel is its root motion)
            leapReady_ = Rand(cfg_->leapCooldownMin, cfg_->leapCooldownMax);
            if (Rand(0, 1) < cfg_->leapChance || std::exchange(force_, {}) == "leap") {
                act_ = Act::Leap;
                actTime_ = 0;
                actLength_ = Duration(def, cfg_->leapClip, 2.75f);
                Request(boss, def, cfg_->leapClip, true);
                platform::log::Info("ai: {} jetpack leap at {:.1f} m", def.id, dist);
            }
        } else if (!busy && cfg_->rocketClip >= 0 && rocketsLeft_ > 0 && (rocketReady_ <= 0 || force_ == "rockets") && canSee && angleTo < 15 &&
                   !running_ && dist >= cfg_->rocketMin && dist <= cfg_->rocketMax) {
            // rocket pods: a salvo when the roll succeeds, re-rolled every couple of seconds otherwise
            if (Rand(0, 1) < cfg_->rocketChance || std::exchange(force_, {}) == "rockets") {
                // lobbed bombs: the distance band's salvo clip (its bullets' speed lands them there)
                int salvoClip = cfg_->rocketClip;
                float lobFlight = -1;
                for (const auto& b : cfg_->rocketBands)
                    if (dist <= b.max || &b == &cfg_->rocketBands.back()) {
                        salvoClip = b.clip, lobFlight = b.flight;
                        break;
                    }
                act_ = Act::Rockets;
                actTime_ = 0;
                actLength_ = Duration(def, salvoClip, 1.5f);
                rocketsLeft_ = std::max(0, rocketsLeft_ - cfg_->rocketSalvo);
                rocketReady_ = cfg_->rocketCooldown * Rand(.8f, 1.2f);
                Request(boss, def, salvoClip, true);
                {
                    const auto rj = cfg_->game.value("rockets", nlohmann::json::object());
                    const float first = rj.value("first", .25f), gap = rj.value("gap", .17f), speed = std::max(1.f, rj.value("speed", 45.f));
                    const float flight = lobFlight > 0 ? lobFlight : dist / speed;
                    for (int k = 0; k < cfg_->rocketSalvo; ++k) {
                        timedSounds_.emplace_back(first + gap * float(k), "rocket_fire");
                        timedSounds_.emplace_back(first + gap * float(k) + flight, "rocket_explode");
                    }
                }
                platform::log::Info("ai: {} rocket salvo at {:.1f} m ({} rockets left, clip {})", def.id, dist, rocketsLeft_, salvoClip);
            } else {
                rocketReady_ = 2.f;
            }
        } else if (weapon_ == Weapon::Ready && gun && ammo_ > 0 && canSee && dist <= w.value("range_m", 1e9f) && (dist >= meleeRange || meleeReady_ > 0 || cfg_->melee.empty()) && angleGun < 20 && !running_) {
            // point-blank too while the melee recovers: HD2 Devastators / Hulks keep firing in your face between punches
            // (the gun only started beyond melee range - inside HD2's own 0-2 m Devastator band it only slapped, 1 s apart)
            const auto gj = cfg_->game.value("grenade", nlohmann::json::object());
            const auto gr = gj.value("range", std::vector<float>{8, 30});
            if (cfg_->grenade >= 0 && !gj.empty() && (grenadeReady_ <= 0 || force_ == "grenade") && gr.size() == 2 && dist >= gr[0] && dist <= gr[1] &&
                (Rand(0, 1) < gj.value("chance", .35f) || std::exchange(force_, {}) == "grenade")) {
                act_ = Act::Throw;
                actTime_ = 0;
                int throwClip = cfg_->grenade;
                if (!cfg_->grenadeBands.empty()) {  // native: the band's clip throws the grenade bullet at that distance
                    throwClip = cfg_->grenadeBands.back().second;
                    for (const auto& [maxDist, bandClip] : cfg_->grenadeBands)
                        if (dist <= maxDist) {
                            throwClip = bandClip;
                            break;
                        }
                }
                thrown_ = !cfg_->grenadeBands.empty();  // the native throw needs no DLL grenade
                if (thrown_) {
                    float flight = 1.f;
                    for (const auto& b : gj.value("bands", nlohmann::json::array()))
                        if (b.value("clip", -1) == throwClip) flight = b.value("flight", 1.f);
                    timedSounds_.emplace_back(cfg_->Num("grenade", "release", 1.f) + flight + gj.value("fuse_left", 2.f), "explode");
                }
                actLength_ = Duration(def, throwClip, 2.f);
                grenadeReady_ = gj.value("interval", 25.f);
                Request(boss, def, throwClip, true);
                platform::log::Info("ai: {} throws a grenade at {:.1f} m{}", def.id, dist, cfg_->grenadeBands.empty() ? "" : " (native)");
            } else {
                if (grenadeReady_ <= 0) grenadeReady_ = 2.f;  // re-rolled every couple of seconds
                weapon_ = Weapon::Aiming;
                weaponTime_ = 0;
            }
        }
    }
    // movement intent (AiEnemyCombatSettings): held for its duration, re-decided only when it runs out or the engage
    // band is broken, and frozen during a burst (a clip change mid-burst would restart the fire clip's shots); every
    // band uses hysteresis so a unit standing on a boundary no longer flips clips each frame (the run / idle flicker
    // of the owner's 2026-11-07 test: Berserker / Claw Trooper 3008 <-> 3001 every 30-100 ms)
    if (cfg_->game.value("stationary", false)) {  // turrets / emplacements: never move
        move_ = Move::Hold;
    } else if (act_ == Act::None && mode_ == Mode::Combat) {
        moveLeft_ -= dt;
        const bool firing = weapon_ == Weapon::Firing || weapon_ == Weapon::Aiming;
        // squads close in by turns: beyond close range at most half of the gunners walk, the others stand and fire
        coverTurn_ -= dt;
        advanceTime_ = advancing_ ? advanceTime_ + dt : 0;
        const bool byTurns = gun && gunners > 0 && canSee && dist > cfg_->closeRange - (coverTurn_ > 0 ? 3.f : 0.f);  // (no flipping at the edge)
        if (byTurns && coverTurn_ <= 0 && (advancing_ ? advanceTime_ > 4 : advancers >= std::max(1, (gunners + 1) / 2))) coverTurn_ = Rand(1.5f, 2.5f);
        const bool cover = byTurns && coverTurn_ > 0;
        if (!gun && cfg_->melee.empty()) {
            const float want = std::max(engageMin + 2.f, cfg_->rocketClip >= 0 ? cfg_->rocketMin + 4.f : 10.f);
            move_ = !canSee && !canHear ? Move::Search : dist > std::max(want + 6.f, engageMax) ? Move::Advance : Move::Hold;
        } else if (!gun) {
            if (chasing_ ? dist < meleeRange * .85f : dist > meleeRange * 1.15f) chasing_ = !chasing_;
            if (running_ ? dist < ai.value("walk_within", 6.f) : dist > ai.value("run_beyond_melee", 9.f)) running_ = !running_;
            if (!cfg_->canRun) running_ = false;
            move_ = !canSee && !canHear ? Move::Search : chasing_ ? Move::Chase : Move::Hold;
        } else if (!firing && cover) {
            running_ = false;
            move_ = Move::Hold;
            moveLeft_ = 0;
        } else if (!firing && !canSee && !canHear && lostTime_ > .5f && lostTime_ < 2.5f) {
            move_ = Move::Hold;  // just lost: keeps its gun on the spot before it goes to look
        } else if (!firing) {
            const float runBeyond = std::max(engageMax, ai.value("run_beyond", 30.f));
            if (running_ ? dist < runBeyond * .75f : dist > runBeyond) running_ = !running_;
            if (!cfg_->canRun) running_ = false;
            if (!canSee && !canHear) {
                move_ = Move::Search;
            } else if (running_) {
                move_ = Move::Run;
            } else if (dist < std::max(engageMin, meleeRange * .55f) && cfg_->walkB >= 0) {  // a melee lunge left it in the player
                move_ = Move::Back;
                moveLeft_ = Rand(1.f, 2.f);
            } else if (dist > std::max(engageMax, meleeRange * .8f)) {  // never into the player (HD2 0-2 m band: it clipped in at 1 m)
                move_ = Move::Advance;
                moveLeft_ = Rand(1.f, 2.f);
            } else if (cfg_->stepMax == 0 || dist > cfg_->repositionRange) {
                move_ = Move::Hold;
            } else if (move_ == Move::Hold && cfg_->canStrafe && mateDist < 2.f) {
                move_ = mateRel > 0 ? Move::StrafeL : Move::StrafeR;
                moveLeft_ = Rand(1.f, 1.8f);
            } else if (moveLeft_ <= 0 || move_ == Move::Run || move_ == Move::Search || (move_ == Move::Back && dist > engageMin + 2)) {
                // HD2 reposition: every 4-8 s a 3-6 m move (strafe, or closing in beyond the preferred range), else hold
                // HD2 AiEnemyCombatSettings: engage (min, max, preferred) and the strafe range (troopers strafe within 10 m)
                const auto src = cfg_->game.value("source_ai", nlohmann::json::object()).value("combat", nlohmann::json::object());
                const auto eng = src.value("engage", std::vector<float>{});
                const float pref = ai.value("engage_preferred", eng.size() >= 3 && eng[2] > 0 ? eng[2] : (engageMin + engageMax) / 2);
                const float strafeMax = src.value("strafe", nlohmann::json::object()).value("max", 1e9f);
                const auto iv = ai.value("strafe_interval", std::vector<float>{4, 8});
                const float speed = std::max(.5f, cfg_->Num("speeds", "WalkL", 2.f));
                if (move_ == Move::Hold && cfg_->canStrafe && mateDist < 6.f) {
                    move_ = mateRel > 0 ? Move::StrafeL : Move::StrafeR;  // step away from the squadmate's side
                    moveLeft_ = Rand(2.f, 4.f) / speed;
                } else if (move_ == Move::Hold) {
                    const float r = Rand(0, 1);
                    // no strafing at arm's length: it attacks there (a Hulk circled the player, owner 2026-11-08)
                    move_ = !cfg_->canStrafe || dist < cfg_->strafeMin || dist > strafeMax || dist < meleeRange * 1.5f ? (dist > pref ? Move::Advance : Move::Hold)
                            : dist > pref && r < .4f ? Move::Advance : r < .7f ? Move::StrafeL : Move::StrafeR;
                    const char* dir = move_ == Move::Advance ? "WalkF" : move_ == Move::StrafeR ? "WalkR" : "WalkL";
                    moveLeft_ = Rand(cfg_->stepMin, cfg_->stepMax) / std::max(.5f, cfg_->Num("speeds", dir, speed));
                } else {
                    move_ = Move::Hold;
                    moveLeft_ = std::max(1.f, (iv.size() == 2 ? Rand(iv[0], iv[1]) : 6.f) - 2.f);
                }
            }
        }
        // strafes / back-steps move by root motion without a route: check the navmesh 1.5 m along the step first (off
        // the mesh = a wall or a drop, > 1.2 m up / down = a ledge) - flip the strafe, else hold (no mesh: no check)
        if ((move_ == Move::StrafeL || move_ == Move::StrafeR || move_ == Move::Back) && (probeTimer_ -= dt) <= 0) {
            probeTimer_ = .25f;
            auto clear = [&](Move m) {
                const float rx = -std::cos(yaw_), rz = std::sin(yaw_), fx2 = -std::sin(yaw_), fz2 = -std::cos(yaw_);
                const float dx = m == Move::StrafeR ? rx : m == Move::StrafeL ? -rx : -fx2, dz = m == Move::StrafeR ? rz : m == Move::StrafeL ? -rz : -fz2;
                const auto g = mc_path::Ground({self_.x + dx * 1.5f, self_.y, self_.z + dz * 1.5f}, .6f);
                return g && std::fabs(g->y - self_.y) < 1.2f;
            };
            if (mc_path::Ground({self_.x, self_.y, self_.z}, 1.f) && !clear(move_)) {
                const Move other = move_ == Move::StrafeL ? Move::StrafeR : move_ == Move::StrafeR ? Move::StrafeL : Move::Hold;
                move_ = other != Move::Hold && clear(other) ? other : Move::Hold;
            }
        }
        // an advance held for its 1-2 s ends at the stand-off (it walked on into the player until the intent ran out)
        if (move_ == Move::Advance && gun && dist < meleeRange * .8f) move_ = Move::Hold;  // (not engageMax: Troopers' 20 m froze them at 18 m)
        if (move_ != lastMove_) dirClip_ = -1;  // a new intent picks its walk clip afresh (no hysteresis from a strafe)
        lastMove_ = move_;
        advancing_ = move_ == Move::Advance || move_ == Move::Run;
        switch (move_) {
        case Move::Hold:
            break;
        case Move::Advance:
        case Move::Chase:
        case Move::Run:
            if (!MoveTo(target_, dt) && steer_) {
                if (move_ == Move::Advance) {  // walks toward the player facing it: the walk clip of the path's direction
                    const float rel = Wrap(std::atan2(-(steer_->x - self_.x), -(steer_->z - self_.z)) - yaw_);
                    moveClip_ = DirClip(rel);
                } else {
                    moveClip_ = (move_ == Move::Run || (move_ == Move::Chase && running_)) ? cfg_->run : cfg_->walkF;
                    faceTarget_ = false;
                }
            }
            break;
        case Move::StrafeL:
            moveClip_ = cfg_->walkL >= 0 ? cfg_->walkL : cfg_->walkR;
            break;
        case Move::StrafeR:
            moveClip_ = cfg_->walkR >= 0 ? cfg_->walkR : cfg_->walkL;
            break;
        case Move::Back:
            moveClip_ = cfg_->walkB;
            break;
        case Move::Search:
            if (!MoveTo(lastKnown_, dt)) moveClip_ = cfg_->walkF, faceTarget_ = false;
            break;
        }
        dirClip_ = moveClip_;
    }
    // turning: toward the target while fighting, along the path while travelling
    float desired = yaw_;
    if (faceTarget_ && watchDist > 1.2f) {  // inside 1.2 m the bearing swings with every shove: hold (Hulks span round, 2026-11-08)
        desired = std::atan2(-(watch.x - self_.x), -(watch.z - self_.z));
        // aim the barrel, not the body: the native bolts leave the muzzle along the body's facing, so a gun carried
        // off-centre (Heavy Devastator: 0.74 m right) shot parallel past the player - 0 hits at 5 m in game
        // (2026-11-07). Turning by asin(offset / distance) puts the muzzle's line through the player.
        if (gun) desired = Wrap(desired - aimOff + (weapon_ == Weapon::Firing ? aimError_ : 0.f));
    }
    else if (steer_) desired = std::atan2(-(steer_->x - self_.x), -(steer_->z - self_.z));
    const float err = Wrap(desired - yaw_);
    // standing still: HD2's turn-in-place clips step the body round (its own turn rate) instead of the body pivoting
    // on the spot in the aim pose; walking / running bodies keep turning smoothly as before
    if (weapon_ == Weapon::Firing && moveClip_ < 0 && act_ == Act::None && faceTarget_ && std::fabs(Wrap(desired - yaw_)) > 35 * Deg &&
        !cfg_->game.value("stationary", false)) {
        ammo_ = std::max(0, ammo_ - shotsDone_);  // the burst breaks off for the turn
        weapon_ = Weapon::Cooling;
        coolLeft_ = .4f;
    }
    const bool standing = moveClip_ < 0 && act_ == Act::None && faceTarget_ && weapon_ != Weapon::Firing;
    // a turn clip plays out whole (cut at < 8 deg it stopped mid-step) at the rate that covers the remaining angle over
    // its length; turns from 20 deg step (owner 2026-11-08: "they just hover ... rather than naturally turning")
    if (turnClip_ >= 0 && ((turnLeft_ -= dt) <= 0 || !standing)) turnClip_ = -1;
    if (turnClip_ < 0 && standing && std::fabs(err) > 20 * Deg) {
        const bool fast = std::fabs(err) > 100 * Deg;
        // a clip's heading change has the controller's yaw sign (both atan2(-fx, -fz)): "R" clips turn yaw up
        const Hd2Config::Turn& slow = err > 0 ? cfg_->turnR : cfg_->turnL;
        const Hd2Config::Turn& quick = err > 0 ? cfg_->turnRFast : cfg_->turnLFast;
        // the stance's other speed when one is missing (Devastators only have HD2's fast ~180 deg/s turns)
        const Hd2Config::Turn& t = (fast ? quick.clip >= 0 : slow.clip < 0) ? quick : slow;
        if (t.clip >= 0) {
            turnClip_ = t.clip;
            turnRate_ = std::clamp(std::fabs(err) / Deg / std::max(.2f, t.length), 25.f, std::fabs(t.rate) * 1.3f);
            turnLeft_ = t.length;
            Request(boss, def, turnClip_, true);
        }
    }
    float turn;
    if (turnClip_ >= 0) turn = turnRate_ * Deg * dt;
    // standing without a turn clip: a slow aim-tracking pivot (60 deg/s; it span on the spot at 180); walking: as before
    else turn = (moveClip_ < 0 && act_ == Act::None ? std::min(60.f, ai.value("turn_deg_s", 240.f)) : ai.value("turn_deg_s", 240.f) * (moveClip_ < 0 ? .75f : 1.f)) * Deg * dt *
                (act_ == Act::Stagger || act_ == Act::Melee ? .2f : 1.f);
    yaw_ = Wrap(yaw_ + std::clamp(err, -turn, turn));
    game::SetYaw(boss, yaw_);
    // clip: the action's own; moving; holding (the aim pose with a gun in combat); the fire variant during a burst
    int clip = requested_;
    const bool oneShot = act_ == Act::Melee || act_ == Act::Stagger || act_ == Act::Reload || act_ == Act::Throw || act_ == Act::Rockets ||
                         act_ == Act::Leap ||
                         (act_ == Act::Flare && cfg_->flareClip >= 0) || turnClip_ >= 0;
    if (!oneShot) {
        if (moveClip_ >= 0 && (faceTarget_ || !steer_ || std::fabs(Wrap(desired - yaw_)) < 60 * Deg)) clip = moveClip_;
        else if (mode_ == Mode::Combat && gun && cfg_->aim >= 0 && (weapon_ != Weapon::Ready || canSee || act_ == Act::Flare)) clip = cfg_->aim;
        else clip = mode_ == Mode::Combat ? cfg_->combatIdle : cfg_->idle;
        if (weapon_ == Weapon::Firing && cfg_->nativeFire) {
            int f = cfg_->FireOf(clip, fireBand_);
            if (f < 0) f = cfg_->FireOf(cfg_->aim, fireBand_);
            if (f >= 0) clip = f;
        }
    }
    const auto cur = game::CurrentAnimation(boss);
    const AnimDef* a = Anim(def, clip);
    const bool ended = cur && cur->id == clip && cur->length > 0 && cur->time >= cur->length - .05f;
    const bool lost = cur && cur->id != clip && requestedTime_ > .3f;
    Request(boss, def, clip, (fireRestart_ && !oneShot) || (!oneShot && ((a && a->loop && ended) || lost)));
    fireRestart_ = false;
    if ((logTimer_ -= dt) <= 0) {
        logTimer_ = 1;
        platform::log::Info("ai: {} {} act {} move {} weapon {} clip {} d {:.1f} angle {:.0f} ammo {} bolts {} grenades {}{} band {}/{}", def.id,
                            mode_ == Mode::Guard ? "guard" : "combat", int(act_), int(move_), int(weapon_), clip, dist, angleTo, ammo_, bolts_.size(),
                            grenades_.size(), noGun_ ? " (no gun)" : "", fireBand_, cfg_->fireBands.size());
    }
}

std::string Hd2Controller::Describe() const {
    return std::format("hd2 {} {} act {} ammo {}{}", unit_, mode_ == Mode::Guard ? "guard" : "combat", int(act_), ammo_, noGun_ ? " no-gun" : "");
}

}  // namespace nbl::lab
