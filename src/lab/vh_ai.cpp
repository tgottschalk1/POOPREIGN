#include "lab/vh_ai.hpp"

#include <algorithm>
#include <cmath>
#include <format>
#include <fstream>
#include <numbers>
#include <stdexcept>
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
float Wrap(float a) { return std::remainder(a, 2 * Pi); }
const AnimDef* Anim(const BossDef& def, int id) {
    const auto it = std::find_if(def.animations.begin(), def.animations.end(), [id](const AnimDef& a) { return a.id == id; });
    return it == def.animations.end() ? nullptr : &*it;
}
float Duration(const std::vector<AnimDef>& animations, int id, float fallback) {
    for (const auto& a : animations)
        if (a.id == id) return a.duration;
    return fallback;
}
// The player's noise (Character.AddNoise, decaying 4 m/s in UpdateNoise): moving 15 m, running 30 m (UpdateWalking),
// jumping 30 m (ForceJump), an attack hit 30 m (Attack.m_attackHitNoise). Nightreign's own player state is not readable:
// running = faster than a jog over the ground, a jump = rising faster than walking up a slope.
constexpr float kJogNoise = 15.f, kRunNoise = 30.f, kHitNoise = 30.f, kNoiseDecay = 4.f;
constexpr float kRunSpeed = 5.5f, kJumpRise = 3.f;
constexpr float kPlayerRadius = .4f;   // Valheim player capsule
constexpr float kPlayerCentre = .9f;   // Character.GetCenterPoint (collider centre) above the feet
}  // namespace

float VhConfig::Num(const char* section, const char* key, float fallback) const {
    const nlohmann::json* j = &game;
    if (section) {
        const auto s = game.find(section);
        if (s == game.end() || !s->is_object()) return fallback;
        j = &*s;
    }
    const auto it = j->find(key);
    return it != j->end() && it->is_number() ? it->get<float>() : fallback;
}

int VhConfig::Clip(const std::string& name) const {
    const auto it = clips.find(name);
    return it == clips.end() ? -1 : it->second;
}

std::shared_ptr<const VhConfig> LoadValheim(const std::string& path, const std::vector<AnimDef>& animations) {
    std::ifstream input(path);
    if (!input) throw std::runtime_error("missing " + path);
    const auto j = nlohmann::json::parse(input, nullptr, true, true);
    auto c = std::make_shared<VhConfig>();
    c->mob = j.at("mob").get<std::string>();
    for (const auto& [k, v] : j.at("clips").items()) c->clips[k] = v.get<int>();
    const auto speeds = j.value("speeds", nlohmann::json::object());
    for (const auto& [k, v] : speeds.items()) c->speeds[k] = v.get<float>();
    c->game = j;
    const auto loco = j.value("loco", nlohmann::json::object());
    c->idle = c->Clip(loco.value("idle", std::string("Idle")));
    c->walk = c->Clip(loco.value("walk", std::string("Walk")));
    c->run = c->Clip(loco.value("run", loco.value("walk", std::string("Walk"))));
    if (c->run < 0) c->run = c->walk;
    c->stagger = j.contains("stagger") && j["stagger"].is_string() ? c->Clip(j["stagger"].get<std::string>()) : -1;
    c->death = c->Clip("Death");
    if (c->idle < 0 || c->walk < 0) throw std::runtime_error("valheim.json: idle / walk clips missing");
    if (const auto f = j.value("flight", nlohmann::json::object()); !f.empty()) {
        c->flyLift = f.value("lift", 0.f);
        c->flyIdle = c->Clip(f.value("idle", std::string()));
        c->flyWalk = c->Clip(f.value("walk", std::string()));
        c->flyRun = c->Clip(f.value("run", std::string()));
        c->takeoff = c->Clip(f.value("takeoff", std::string()));
        c->land = c->Clip(f.value("land", std::string()));
        if (c->flyIdle < 0 || c->flyWalk < 0) c->flyLift = 0;  // no usable flight clips: stays a walker
        if (c->flyRun < 0) c->flyRun = c->flyWalk;
    }
    if (const auto m = j.value("moves", nlohmann::json::object()); !m.empty()) {
        c->moves.on = true;
        c->moves.turnLeft = c->Clip(m.value("turn_left", std::string()));
        c->moves.turnRight = c->Clip(m.value("turn_right", std::string()));
        c->moves.left = c->Clip(m.value("left", std::string()));
        c->moves.right = c->Clip(m.value("right", std::string()));
        c->moves.back = c->Clip(m.value("back", std::string()));
        c->moves.close = m.value("close", 1.2f);
        c->moves.light = m.value("light", 0.f);
        for (const auto& s : m.value("staggers", nlohmann::json::array()))
            if (const int clip = c->Clip(s.at(0).get<std::string>()); clip >= 0)
                c->moves.staggers.push_back({clip, s.at(1).get<float>(), s.at(2).get<float>()});
        const auto curves = m.value("yaw", nlohmann::json::object());
        for (const auto& [name, points] : curves.items())
            if (const int anim = c->Clip(name); anim >= 0)
                for (const auto& p : points) c->yawCurves[anim].emplace_back(p.at(0).get<float>(), p.at(1).get<float>());
    }
    for (const auto& a : j.at("attacks")) {
        VhConfig::Attack at;
        const std::string kind = a.value("kind", std::string());
        at.name = a.at("name").get<std::string>();
        at.clip = a.at("clip").get<std::string>();
        if (at.name == "dragon_coldbreath") at.vfx = "breath";
        else if (at.name == "blob_attack_aoe") at.vfx = "fart";
        else if (at.name == "Eikthyr_antler") at.vfx = "bolt_antler";
        else if (at.name == "Eikthyr_charge") at.vfx = "bolt_charge";
        else if (at.name == "Eikthyr_stomp") at.vfx = "bolt_stomp";
        at.anim = c->Clip(at.clip);
        if (at.anim < 0) throw std::runtime_error("valheim.json: attack clip " + at.clip + " missing");
        at.flyAnim = c->Clip(a.value("fly_clip", std::string()));
        at.projectile = kind == "projectile" || kind == "aoe";
        at.none = kind == "none";
        at.aoe = kind == "aoe";
        at.spawner = kind == "spawn";
        at.heal = kind == "heal";
        const nlohmann::json* sp = a.contains("spawn") ? &a["spawn"] : (a.contains("projectile") && a["projectile"].contains("spawn") ? &a["projectile"]["spawn"] : nullptr);
        if (sp) {
            VhConfig::Spawn s;
            s.ids = sp->value("ids", std::vector<std::string>{});
            s.min = sp->value("min", 1);
            s.max = std::max(s.min, sp->value("max", 1));
            s.maxSpawned = sp->value("max_spawned", 8);
            s.radius = sp->value("radius", 2.f);
            s.atTarget = sp->value("at_target", true);
            if (!s.ids.empty()) at.spawn = std::move(s);
        }
        if (at.aoe) {  // an Aoe the attack spawns (bonemass_aoe): fired like a projectile, it stays where it is set down
            const auto& p = a.at("projectile");
            at.aoeRadius = p.value("aoe_radius", 3.f);
            at.aoeTtl = p.value("aoe_ttl", 10.f);
            at.aoeInterval = p.value("aoe_interval", 1.f);
            if (const auto col = p.value("color", std::vector<float>{}); col.size() == 3) std::copy(col.begin(), col.end(), at.aoeColor);
        }
        if (at.heal) {
            const auto h = a.value("heal", nlohmann::json::object());
            at.healAmount = h.value("amount", 0.f);
            at.healDuration = std::max(.1f, h.value("duration", 4.f));
            at.healInterval = std::max(.05f, h.value("interval", .5f));
            at.healRadius = h.value("radius", 4.f);
        }
        at.prioritized = a.value("prioritized", false);
        at.range = a.value("range", 2.f);
        at.rangeMin = a.value("range_min", 0.f);
        at.interval = a.value("interval", 2.f);
        at.maxAngle = a.value("max_angle", 15.f);
        at.hitTime = a.value("hit_time", 0.f);
        at.stopTime = a.value("stop_time", -1.f);
        at.speedFactorRotation = a.value("speed_factor_rotation", .2f);
        at.whenFlying = a.value("when_flying", true);
        at.whenWalking = a.value("when_walking", true);
        at.maxHealth = a.value("max_health", 1.f);
        at.minHealth = a.value("min_health", 0.f);
        at.invertAngle = a.value("invert_angle", false);
        at.prioritizedIfAngle = a.value("prioritized_if_angle", false);
        at.toggleFlying = a.value("toggle_flying", false);
        at.comboOnly = a.value("combo_only", false);
        at.comboAt = a.value("combo_at", -1.f);
        for (const auto& f : a.value("follow_ups", nlohmann::json::array()))
            at.followUps.push_back({f.at("name").get<std::string>(), -1, f.value("chance", 1.f), f.value("range", 5.f)});
        for (const auto& w : a.value("weights", nlohmann::json::array())) at.weights.emplace_back(w.at(0).get<float>(), w.at(1).get<float>());
        if (const auto alt = a.value("fly_altitude", std::vector<float>{}); alt.size() == 2) at.flyAltMin = alt[0], at.flyAltMax = alt[1];
        at.duration = Duration(animations, at.anim, 1.f);
        at.variants.push_back({at.anim, at.hitTime, at.duration, at.stopTime});
        for (const auto& v : a.value("variants", nlohmann::json::array())) {
            const int anim = c->Clip(v.value("clip", std::string()));
            if (anim >= 0) at.variants.push_back({anim, v.value("hit_time", 0.f), Duration(animations, anim, 1.f), v.value("stop_time", -1.f)});
        }
        if (at.projectile) {
            const auto& p = a.at("projectile");
            at.shot.model = p.value("model", std::string());
            at.shot.impact = p.value("impact", std::string());
            at.shot.vel = p.value("vel", 10.f);
            at.shot.velMin = p.value("vel_min", 0.f);
            at.shot.randomVelocity = p.value("random_velocity", false);
            at.shot.accuracy = p.value("accuracy", 0.f);
            at.shot.gravity = p.value("gravity", 0.f);
            at.shot.drag = p.value("drag", 0.f);
            at.shot.radius = p.value("radius", .1f);
            at.shot.ttl = p.value("ttl", 4.f);
            at.shot.height = p.value("height", 1.f);
            at.shot.forward = p.value("forward", 0.f);
            at.shot.offset = p.value("offset", 0.f);
            at.shot.launchAngle = p.value("launch_angle", 0.f);
            at.shot.spin = p.value("spin_deg_s", 360.f);
            at.shot.count = std::max(1, p.value("projectiles", 1));
            at.shot.bursts = std::max(1, p.value("bursts", 1));
            at.shot.burstInterval = p.value("burst_interval", 0.f);
            if (const auto o = p.value("origin", std::vector<float>{}); o.size() == 3) std::copy(o.begin(), o.end(), at.shot.origin);
        }
        c->attacks.push_back(std::move(at));
    }
    if (c->attacks.empty()) throw std::runtime_error("valheim.json: no attacks");
    for (auto& a : c->attacks)
        for (auto& f : a.followUps) {
            for (size_t i = 0; i < c->attacks.size(); ++i)
                if (c->attacks[i].name == f.name) f.attack = int(i);
            if (f.attack < 0) throw std::runtime_error("valheim.json: " + a.name + " flows into the unknown attack " + f.name);
        }
    // bind the sub-object first: items() on a temporary (j.value(...)) dangles
    const auto sounds = j.value("sounds", nlohmann::json::object());
    for (const auto& [role, v] : sounds.items()) {
        VhConfig::Sound s;
        s.files = v.value("files", std::vector<std::string>{});
        s.volume = v.value("volume", 1.f);
        const auto pitch = v.value("pitch", std::vector<float>{1, 1});
        if (pitch.size() == 2) s.pitchMin = pitch[0], s.pitchMax = std::max(pitch[0], pitch[1]);
        if (!s.files.empty()) c->sounds[role] = std::move(s);
    }
    return c;
}

void VhController::Reset() {
    const auto keep = cfg_;
    *this = VhController();
    cfg_ = keep;
}

// SpawnAbility.Spawn: min..max creatures (a random prefab each) within the radius round the target / the landing point,
// up to maxSpawned alive (here: issued) per encounter
void VhController::Summon(const VhConfig::Spawn& s, const Vec& centre, const BossDef& def) {
    const int n = std::uniform_int_distribution<int>(s.min, s.max)(random_);
    int issued = 0;
    for (int i = 0; i < n && summoned_ < s.maxSpawned; ++i, ++summoned_, ++issued) {
        const float a = Rand(0, 2 * Pi), r = std::sqrt(Rand(0, 1)) * s.radius;
        game::Vec3 at{centre.x + std::cos(a) * r, centre.y, centre.z + std::sin(a) * r};
        if (const auto g = mc_path::Ground(at, 3.f)) at = {g->x, g->y + .2f, g->z};  // SpawnAbility snapToTerrain
        summons_.push_back({s.ids[size_t(std::uniform_int_distribution<int>(0, int(s.ids.size()) - 1)(random_))], at});
    }
    platform::log::Info("ai: {} summons {} ({} issued so far)", def.id, issued, summoned_);
}

void VhController::Play(const std::string& role) {
    const auto it = cfg_->sounds.find(role);
    if (it == cfg_->sounds.end()) return;
    const auto& s = it->second;
    audio::PlaySample(s.files[size_t(std::uniform_int_distribution<int>(0, int(s.files.size()) - 1)(random_))], s.volume, s.pitchMin, s.pitchMax);
}

// MonsterAI.SetAlerted: alerting (again) resets the time since the target was sensed; BaseAI.SetAlerted plays the
// alerted effects when it changes
void VhController::SetAlerted(bool alert) {
    if (alert) timeSinceSensed_ = 0;
    if (alerted_ == alert || !cfg_->Num("ai", "canBeAlerted", 1)) return;
    alerted_ = alert;
    if (alert) Play("alert");
}

bool VhController::Request(uintptr_t boss, const BossDef& def, int clip, bool restart) {
    if (clip < 0) return false;
    if (clip == requested_ && !restart) return true;
    const AnimDef* a = Anim(def, clip);
    if (!a || a->request < 0 || !game::RequestAnimation(boss, a->request)) return false;
    requested_ = clip;
    requestedTime_ = 0;
    return true;
}

// BaseAI.MoveTo: there when within max(dist, 1 m running / 0.5 m walking) on the ground plane (flyers: at least 1 m);
// otherwise follow the path's next corner (Pathfinding -> the navmesh route, re-planned as the goal moves or every 2 s;
// off the mesh straight at it)
bool VhController::MoveTo(const Vec& wanted, float dist, bool run, float dt) {
    // the body stays on its ground capsule (flyers too): a goal off the walkable mesh - Moder circling 35 m out past the
    // arena's edge - is pulled to the nearest walkable point (cached while the goal holds still)
    if (std::hypot(wanted.x - clampIn_.x, wanted.z - clampIn_.z) > .5f || std::fabs(wanted.y - clampIn_.y) > .5f) {
        clampIn_ = clampOut_ = wanted;
        if (!mc_path::Ground({wanted.x, wanted.y, wanted.z}, 2.f))
            if (const auto g = mc_path::Ground({wanted.x, wanted.y, wanted.z}, 40.f)) clampOut_ = {g->x, g->y, g->z};
    }
    const Vec point = clampOut_;
    // a flyer glides straight at the point (no navmesh route over the ground below) and counts as there within 6 m: at
    // 10-20 m/s a tighter radius made it overshoot and swing back round the goal
    const float arrive = flying_ ? std::max(dist, 6.f) : std::max(dist, run ? 1.f : .5f);
    if (std::hypot(point.x - self_.x, point.z - self_.z) < arrive) {
        route_.clear();
        return true;
    }
    if (flying_) {
        route_.clear();
        steer_ = point;
        run_ = run;
        return false;
    }
    routeAge_ += dt;
    const float gx = point.x - routeGoal_.x, gz = point.z - routeGoal_.z;
    if ((route_.empty() && !routeFailed_) || gx * gx + gz * gz > 1.f || routeAge_ > 1.f) {  // BaseAI.FindPath: 1 s / 1 m
        std::vector<game::Vec3> wp;
        routeFailed_ = !mc_path::Find({self_.x, self_.y, self_.z}, {point.x, point.y, point.z}, 4096, wp);
        route_.clear();
        for (const auto& w : wp) route_.push_back({w.x, w.y, w.z});
        routeGoal_ = point;
        routeAge_ = 0;
    }
    const float corner = run ? 1.f : .5f;
    while (route_.size() > 1 && std::hypot(route_.front().x - self_.x, route_.front().z - self_.z) < std::max(corner, .6f)) route_.erase(route_.begin());
    steer_ = route_.empty() ? point : route_.front();
    run_ = run;  // BaseAI.MoveTowards -> Character.SetRun (it stays set while standing)
    return false;
}

// BaseAI.RandomMovement: a new point every randomMoveInterval..x1.5 s, randomMoveRange x 0.7..1 round the centre (or
// toward it from beyond twice the range); run there when alerted or far from the centre - then pick the next at once
void VhController::RandomMovement(const Vec& centre, float dt) {
    const float range = cfg_->Num("ai", "randomMoveRange", 4), interval = cfg_->Num("ai", "randomMoveInterval", 5);
    if (randomTimer_ <= 0) {
        Vec t;
        if (std::hypot(centre.x - self_.x, centre.z - self_.z) > range * 2) {
            const float a = std::atan2(centre.x - self_.x, centre.z - self_.z) + Rand(-30, 30) * Deg;
            t = {self_.x + std::sin(a) * range * 2, self_.y, self_.z + std::cos(a) * range * 2};
        } else {
            const float a = Rand(0, 360) * Deg, r = Rand(range * .7f, range);
            t = {centre.x + std::sin(a) * r, centre.y, centre.z + std::cos(a) * r};
        }
        if (!flying_) {  // IsValidRandomMovePoint: walkable ground
            const auto ground = mc_path::Ground({t.x, t.y, t.z}, 2.f);
            if (!ground) return;
            t = {ground->x, ground->y, ground->z};
        }
        randomTarget_ = t;
        reachedRandom_ = false;
        randomTimer_ = Rand(interval, interval * 1.5f);
    }
    if (reachedRandom_) return;  // StopMoving
    const bool run = alerted_ || std::hypot(self_.x - centre.x, self_.z - centre.z) > range * 2;
    if (MoveTo(randomTarget_, 0, run, dt)) {
        reachedRandom_ = true;
        if (run) randomTimer_ = 0;
    }
}

// BaseAI.RandomMovementArroundPoint: every randomCircleInterval a point `distance` from `point`, 40 deg round from where
// the creature is (90 deg when inside half the distance), the side ahead of it; walking there it then looks at `point`
void VhController::RandomMovementAroundPoint(const Vec& point, float distance, bool run, float dt) {
    if (time_ - aroundPointUpdate_ > cfg_->Num("ai", "randomCircleInterval", 2)) {
        aroundPointUpdate_ = time_;
        float vx = self_.x - point.x, vz = self_.z - point.z;
        const float l = std::max(1e-3f, std::hypot(vx, vz));
        vx /= l, vz /= l;
        const float d3 = std::sqrt(l * l + (self_.y - point.y) * (self_.y - point.y));
        const float ang = (d3 < distance / 2 ? 90.f : 40.f) * (Rand(0, 1) > .5f ? 1.f : -1.f) * Deg;
        auto around = [&](float a) { return Vec{point.x + (vx * std::cos(a) + vz * std::sin(a)) * distance, point.y,
                                                point.z + (-vx * std::sin(a) + vz * std::cos(a)) * distance}; };
        aroundTarget_ = around(ang);
        const float fx = -std::sin(yaw_), fz = -std::cos(yaw_);
        if ((aroundTarget_.x - self_.x) * fx + (aroundTarget_.z - self_.z) * fz < 0) aroundTarget_ = around(-ang);
    }
    if (MoveTo(aroundTarget_, 0, run, dt)) {
        if (run) aroundPointUpdate_ = -100;
        else lookAt_ = point;
    }
}

// BaseAI.Flee: every fleeInterval a point fleeRange away from `from` within +-fleeAngle that has a path (here: ground on
// the navmesh), else any direction; move there (run when alerted)
bool VhController::Flee(const Vec& from, float dt) {
    if (time_ - fleeUpdate_ > cfg_->Num("ai", "fleeInterval", 2)) {
        fleeUpdate_ = time_;
        float vx = self_.x - from.x, vz = self_.z - from.z;
        const float l = std::max(1e-3f, std::hypot(vx, vz));
        vx /= l, vz /= l;
        const float range = cfg_->Num("ai", "fleeRange", 25), spread = cfg_->Num("ai", "fleeAngle", 45);
        bool found = false;
        for (int i = 0; i < 10 && !found; ++i) {
            const float a = Rand(-spread, spread) * Deg;
            fleeTarget_ = {self_.x + (vx * std::cos(a) + vz * std::sin(a)) * range, self_.y, self_.z + (-vx * std::sin(a) + vz * std::cos(a)) * range};
            found = mc_path::Ground({fleeTarget_.x, fleeTarget_.y, fleeTarget_.z}, 1.f).has_value();
        }
        if (!found) {
            const float a = Rand(0, 2 * Pi);
            fleeTarget_ = {self_.x + std::sin(a) * range, self_.y, self_.z + std::cos(a) * range};
        }
    }
    return MoveTo(fleeTarget_, 1, alerted_, dt);
}

// piecewise linear, constant beyond the ends
float VhConfig::Attack::WeightAt(float dist) const {
    if (weights.empty()) return 0;
    if (dist <= weights.front().first) return weights.front().second;
    for (size_t i = 1; i < weights.size(); ++i)
        if (dist <= weights[i].first) {
            const auto [x0, y0] = weights[i - 1];
            const auto [x1, y1] = weights[i];
            return y0 + (y1 - y0) * (dist - x0) / std::max(1e-3f, x1 - x0);
        }
    return weights.back().second;
}

// degrees the clip has turned the body by at `time`
float VhConfig::YawAt(int anim, float time) const {
    const auto it = yawCurves.find(anim);
    if (it == yawCurves.end() || it->second.empty()) return 0;
    const auto& c = it->second;
    if (time <= c.front().first) return c.front().second;
    for (size_t i = 1; i < c.size(); ++i)
        if (time <= c[i].first) return c[i - 1].second + (c[i].second - c[i - 1].second) * (time - c[i - 1].first) / std::max(1e-3f, c[i].first - c[i - 1].first);
    return c.back().second;
}

// While its attacks recharge the creature keeps moving, facing the target: a step back when crowded, else round it to either side or a
// short stand. The clips' own root motion carries it, only over walkable ground.
void VhController::Pace(float dist, float dt) {
    const auto& m = cfg_->moves;
    const auto free = [&](int clip) {
        if (clip < 0) return false;
        const float s = std::sin(yaw_), c = std::cos(yaw_);   // the body faces (-s, -c); its left is (c, -s)
        const Vec to = clip == m.back ? Vec{s, 0, c} : clip == m.left ? Vec{c, 0, -s} : Vec{-c, 0, s};
        return mc_path::Ground({self_.x + to.x * 1.5f, self_.y, self_.z + to.z * 1.5f}, 1.5f).has_value();
    };
    paceLeft_ -= dt;
    if (paceLeft_ > 0 && (paceClip_ < 0 || free(paceClip_))) return;
    paceLeft_ = Rand(1.1f, 2.6f);
    int side = Rand(0, 1) < .5f ? m.left : m.right;
    if (!free(side)) side = side == m.left ? m.right : m.left;
    if (!free(side)) side = -1;
    if (dist < m.close && free(m.back)) paceClip_ = m.back;
    else paceClip_ = Rand(0, 1) < .8f ? side : -1;
}

// Turning by the clips: a clip that turns the body turns it here too (the controller owns the facing). A turning clip is stretched to end at
// the target, so is an attack at somebody behind; any other attack turns as far as it was made to.
bool VhController::TickMoves(uintptr_t boss, const BossDef& def, float dt, float delta) {
    if (!cfg_->moves.on || flying_) return false;
    int clip = -1;
    float time = 0;
    if (attacking_ >= 0) {
        turnClip_ = -1;
        const auto& a = cfg_->attacks[size_t(attacking_)];
        clip = a.variants[size_t(std::clamp(variant_, 0, int(a.variants.size()) - 1))].anim;
        time = attackTime_;
        if (!cfg_->yawCurves.contains(clip)) { curveClip_ = -1; return false; }
        if (curveClip_ != clip || time < curveAt_) {   // begins
            curveClip_ = clip, curveAt_ = 0, curveScale_ = 1;
            if (const float total = cfg_->yawCurves.at(clip).back().second * Deg; a.invertAngle && std::fabs(total) > 60 * Deg) {
                float want = delta;
                if (want * total < 0 && std::fabs(want) > Pi / 2) want += std::copysign(2 * Pi, total);
                curveScale_ = std::clamp(want / total, .6f, 1.3f);
            }
        }
    } else if (staggering_ > 0 || sleeping_) {
        turnClip_ = curveClip_ = -1;
        return false;
    } else {
        if (turnClip_ < 0) {
            curveClip_ = -1;
            const int wanted = delta < 0 ? cfg_->moves.turnLeft : cfg_->moves.turnRight;
            if (std::fabs(delta) < 50 * Deg || wanted < 0 || !cfg_->yawCurves.contains(wanted)) return false;
            turnClip_ = curveClip_ = wanted, turnTime_ = curveAt_ = 0, paceClip_ = -1, paceLeft_ = 0;
            curveScale_ = std::clamp(delta / (cfg_->yawCurves.at(wanted).back().second * Deg), .55f, 1.6f);
            Request(boss, def, wanted, true);
        }
        clip = turnClip_, time = turnTime_ += dt;
    }
    yaw_ = Wrap(yaw_ + (cfg_->YawAt(clip, time) - cfg_->YawAt(clip, curveAt_)) * Deg * curveScale_);
    curveAt_ = time;
    if (turnClip_ >= 0) {
        const float total = cfg_->yawCurves.at(clip).back().second;
        if (time >= Duration(def.animations, clip, 1.f) - .1f || (time > .4f && std::fabs(total - cfg_->YawAt(clip, time)) < 2)) turnClip_ = -1;
    }
    return true;
}

// BaseAI.CanUseAttack: the health window, then flying (within the item's altitude band) or walking
bool VhController::CanUseAttack(const VhConfig::Attack& a, float healthPct) const {
    if (a.maxHealth < 1 && healthPct > a.maxHealth) return false;
    if (a.minHealth > 0 && healthPct < a.minHealth) return false;
    if (a.whenFlying && flying_) {
        const float altitude = cfg_->flyLift > 0 ? cfg_->flyLift : cfg_->Num(nullptr, "hover_m", 0);
        return altitude > a.flyAltMin && altitude < a.flyAltMax;
    }
    return a.whenWalking && !flying_;
}

// BaseAI.IsLookingAt: the ground-plane angle from the facing to the point within maxAngle (inverted: outside it)
bool VhController::IsLookingAt(const Vec& p, float maxAngle, bool inverted) const {
    const float dx = p.x - self_.x, dz = p.z - self_.z, l = std::max(1e-3f, std::hypot(dx, dz));
    const float c = std::clamp((dx * -std::sin(yaw_) + dz * -std::cos(yaw_)) / l, -1.f, 1.f);
    return (std::acos(c) / Deg < maxAngle) != inverted;
}

// Humanoid.EquipBestWeapon: in-range ready items first (prioritized - or prioritized when already aimed - wins), then
// ready out-of-range ones, then any in reach of their minimum range; none -> unequipped. Friend-hurt items (the shaman
// heal) are ready when a friend - the caster counts - is hurt.
void VhController::EquipBestWeapon(float dist, float healthPct, bool hurtFriend) {
    if (attacking_ >= 0) return;
    std::vector<int> optimal, outOfRange, all, drawn;
    std::vector<float> odds;
    for (int i = 0; i < int(cfg_->attacks.size()); ++i) {
        const auto& a = cfg_->attacks[size_t(i)];
        if (a.comboOnly || !CanUseAttack(a, healthPct)) continue;
        const bool recharging = time_ - lastAttackTime_[size_t(i)] < a.interval;
        if (a.heal) {
            if (!hurtFriend || recharging) continue;
            if (a.prioritized) { weapon_ = i; return; }
            optimal.push_back(i);
            continue;
        }
        if (hasTarget_ && !recharging && !a.prioritizedIfAngle)
            if (const float weight = a.WeightAt(dist); weight > 0) drawn.push_back(i), odds.push_back(weight);
        if (dist < a.rangeMin) continue;
        all.push_back(i);
        if (!hasTarget_ || recharging) continue;
        if (dist > a.range) { outOfRange.push_back(i); continue; }
        if (a.prioritizedIfAngle && IsLookingAt(target_, a.maxAngle, a.invertAngle)) { weapon_ = i; return; }
        if (a.prioritized) { weapon_ = i; return; }
        optimal.push_back(i);
    }
    if (!drawn.empty()) {
        weapon_ = drawn[size_t(std::discrete_distribution<int>(odds.begin(), odds.end())(random_))];
        return;
    }
    for (const auto* list : {&optimal, &outOfRange, &all}) {
        if (list->empty()) continue;
        for (int i : *list)
            if (cfg_->attacks[size_t(i)].prioritized) { weapon_ = i; return; }
        weapon_ = (*list)[size_t(std::uniform_int_distribution<int>(0, int(list->size()) - 1)(random_))];
        return;
    }
    weapon_ = -1;
}

// Humanoid.StartAttack -> Attack.Start: refused while attacking, staggering or taking off / landing; one of the item's
// random animations; the item's last attack time
void VhController::StartAttack(uintptr_t boss, const BossDef& def, int weapon, float dist) {
    if (attacking_ >= 0 || staggering_ > 0 || flyTransition_ > 0 || weapon < 0) return;
    const auto& w = cfg_->attacks[size_t(weapon)];
    attacking_ = weapon;
    attackTime_ = 0;
    fired_ = landed_ = followed_ = false;
    burstsLeft_ = 0;
    lastAttackTime_[size_t(weapon)] = time_;
    timeSinceAttacking_ = 0;
    steer_.reset();
    route_.clear();
    variant_ = flying_ && w.flyAnim >= 0 ? 0 : std::uniform_int_distribution<int>(0, int(w.variants.size()) - 1)(random_);
    Request(boss, def, flying_ && w.flyAnim >= 0 ? w.flyAnim : w.variants[size_t(variant_)].anim, true);
    platform::log::Info("ai: {} attacks: {} at {:.1f} m{}", def.id, w.name, dist, flying_ ? " (flying)" : "");
}

// Character.TakeOff / Land (fly_takeoff / fly_land): the transition clip plays in place, rising to / falling from the
// flight altitude baked into it
void VhController::TakeOff(uintptr_t boss, const BossDef& def) {
    flying_ = true;
    flyClip_ = -1;
    route_.clear();
    if (Request(boss, def, cfg_->takeoff, true)) flyTransition_ = Duration(def.animations, cfg_->takeoff, 1.f);
    platform::log::Info("ai: {} takes off", def.id);
}

void VhController::Land(uintptr_t boss, const BossDef& def) {
    flying_ = false;
    flyClip_ = -1;
    route_.clear();
    if (Request(boss, def, cfg_->land, true)) flyTransition_ = Duration(def.animations, cfg_->land, 1.f);
    platform::log::Info("ai: {} lands", def.id);
}

// Attack.FireProjectileBurst for an AI: spawn at feet + up x attackHeight + forward x attackRange + right x offset,
// aimed at the target's centre (RotateTowards from forward, at most 90 deg), launch angle, then the spread: a random
// pitch and yaw within +-projectileAccuracy degrees; speed projectileVel (random down to the minimum when set)
void VhController::FireProjectile(const VhConfig::Attack& a, const BossDef& def) {
    const auto& s = a.shot;
    const float fx = -std::sin(yaw_), fz = -std::cos(yaw_), rx = -std::cos(yaw_), rz = std::sin(yaw_);
    const float fwd = s.origin[2] + s.forward, right = s.origin[0] + s.offset;
    const float lift = flying_ ? cfg_->flyLift : 0.f;  // the flying clip is drawn this high
    const Vec spawn{self_.x + fx * fwd + rx * right, self_.y + lift + s.origin[1] + s.height, self_.z + fz * fwd + rz * right};
    // Aim: the target's centre, led by its motion over the flight time (the owner's rule: a player standing still is hit -
    // and a moving one is not missed by a throw that left where he was), and for a lobbed projectile (gravity) the launch
    // angle that lands on it
    const float v0 = std::max(1.f, s.randomVelocity ? (s.vel + s.velMin) * .5f : s.vel);
    float dx = target_.x - spawn.x, dy = target_.y + kPlayerCentre - spawn.y, dz = target_.z - spawn.z;
    for (int it = 0; it < 3; ++it) {
        const float t = std::sqrt(dx * dx + dy * dy + dz * dz) / v0;
        dx = target_.x + targetVel_.x * t * .8f - spawn.x;
        dz = target_.z + targetVel_.z * t * .8f - spawn.z;
    }
    float aimYaw = std::atan2(dx, dz);
    float aimPitch = std::atan2(dy, std::hypot(dx, dz));
    if (s.gravity > 0) {
        const float d = std::max(.5f, std::hypot(dx, dz)), g = s.gravity;
        const float disc = v0 * v0 * v0 * v0 - g * (g * d * d + 2 * dy * v0 * v0);
        aimPitch = disc >= 0 ? std::atan2(v0 * v0 - std::sqrt(disc), g * d) : Pi / 4;  // the low arc; out of reach -> 45 deg
    }
    const float off = Wrap(aimYaw - std::atan2(fx, fz));
    if (std::fabs(off) > Pi / 2) aimYaw = std::atan2(fx, fz) + std::copysign(Pi / 2, off);
    if (a.aoe) {  // Attack.FireProjectileBurst instantiates the Aoe at the spawn point, on the ground
        mc_fx::Area({spawn.x, std::min(spawn.y, self_.y + 1.f), spawn.z}, a.aoeRadius, a.aoeTtl, a.aoeInterval, a.aoeColor[0], a.aoeColor[1],
                    a.aoeColor[2], id_, s.impact);
        platform::log::Info("ai: {} {} sets down an area (radius {:.1f} m, {:.0f} s)", def.id, a.name, a.aoeRadius, a.aoeTtl);
        return;
    }
    for (int i = 0; i < s.count; ++i) {
        float pitch = aimPitch - s.launchAngle * Deg;  // Quaternion.AngleAxis(launchAngle, Cross(up, aim)): positive tips it down
        const float acc = s.gravity > 0 ? s.accuracy * .3f : s.accuracy;  // a lobbed rock is aimed, not sprayed
        pitch += Rand(-acc, acc) * Deg;
        const float yaw = aimYaw + Rand(-acc, acc) * Deg;
        const float speed = s.randomVelocity ? Rand(s.velMin, s.vel) : s.vel;
        const game::Vec3 v{std::sin(yaw) * std::cos(pitch) * speed, std::sin(pitch) * speed, std::cos(yaw) * std::cos(pitch) * speed};
        mc_fx::Ballistic({spawn.x, spawn.y, spawn.z}, v, s.gravity, s.drag, s.radius, s.ttl, std::min(self_.y, target_.y), s.model, s.gravity > 0 ? s.spin : 0.f, id_, s.impact);
    }
    platform::log::Info("ai: {} {} x{} at {:.1f} m ({:.1f} m/s, aim pitch {:.0f} deg)", def.id, a.name, s.count,
                        std::hypot(target_.x - self_.x, target_.z - self_.z), s.vel, aimPitch / Deg);
}

namespace {
uint32_t Col(int r, int g, int b, int a) { return (uint32_t(a) << 24) | (uint32_t(b) << 16) | (uint32_t(g) << 8) | uint32_t(r); }
// A jagged bolt from a to b, drawn this frame (fresh jitter every frame = flicker): a blue glow and a white core
void Bolt(const game::Vec3& a, const game::Vec3& b, float width, std::mt19937& rng) {
    std::uniform_real_distribution<float> u(-1.f, 1.f);
    const float len = std::sqrt((b.x - a.x) * (b.x - a.x) + (b.y - a.y) * (b.y - a.y) + (b.z - a.z) * (b.z - a.z));
    const int n = std::clamp(int(len / 1.2f), 3, 14);
    const float jitter = std::min(1.6f, len * .12f);
    game::Vec3 prev = a;
    for (int i = 1; i <= n; ++i) {
        const float f = float(i) / float(n);
        game::Vec3 p{a.x + (b.x - a.x) * f, a.y + (b.y - a.y) * f, a.z + (b.z - a.z) * f};
        if (i < n) p = {p.x + u(rng) * jitter, p.y + u(rng) * jitter * .5f, p.z + u(rng) * jitter};
        mc_fx::Beam(prev, p, width * 3.f, Col(110, 160, 255, 140));
        mc_fx::Beam(prev, p, width, Col(255, 255, 255, 255));
        prev = p;
    }
}
}  // namespace

// The attack's visual at its hit (Valheim: the effects its prefabs spawn): Moder's frost breath, the Blob's poison puff,
// Eikthyr's lightning (antler sparks, the charge's crackle, the thunderclap strikes)
void VhController::StartVfx(const VhConfig::Attack& a) {
    Vfx v;
    v.kind = a.vfx;
    v.yaw = yaw_;
    v.at = self_;
    const float fx = -std::sin(yaw_), fz = -std::cos(yaw_);
    v.goal = target_;
    if (a.vfx == "breath") {
        v.left = 2.2f;  // dragon_coldbreath: the cone while the clip breathes out
        v.at = {self_.x + fx * 4.3f, self_.y + 5.5f, self_.z + fz * 4.3f};  // the jaw
        const float dx = target_.x - v.at.x, dz = target_.z - v.at.z, d = std::max(1.f, std::hypot(dx, dz));
        v.aimPitch = std::clamp(std::atan2(target_.y + 1.f - v.at.y, d), -.9f, .1f);
    } else if (a.vfx == "fart") {
        v.left = .7f;
        v.at = {self_.x, self_.y + .5f, self_.z};
    } else if (a.vfx == "bolt_antler") {
        v.left = .4f;
    } else if (a.vfx == "bolt_charge") {
        v.left = 1.4f;
    } else if (a.vfx == "bolt_stomp") {
        v.left = 1.1f;
    }
    platform::log::Info("vh vfx: {} {:.1f} s at {:.1f},{:.1f},{:.1f}", v.kind, v.left, v.at.x, v.at.y, v.at.z);
    if (v.left > 0) vfx_.push_back(std::move(v));
}

void VhController::TickVfx(float dt) {
    for (auto& v : vfx_) {
        v.age += dt;
        v.left -= dt;
        const float fx = -std::sin(v.yaw), fz = -std::cos(v.yaw);
        const int n = std::max(1, int(dt * 60.f));
        if (v.kind == "breath") {
            // a cold cone out of the jaw along the aim: pale blue-white billows widening and slowing with distance
            const float range = 21.f, cp = std::cos(v.aimPitch), sp = std::sin(v.aimPitch);
            // the breath's damage: the native judge hits once (0.1 s window at the start); the player standing in the visible
            // cone afterwards without having been hurt for a second gets frosted (at most 2 more times), so the cone itself hurts
            v.sinceStrike += dt;
            if (v.age > .9f && v.strikes < 2 && v.sinceStrike >= 1.f && !(landed_ && v.age < 1.7f) && mc_host::Attached()) {
                const float dx = target_.x - v.at.x, dz = target_.z - v.at.z, along = dx * fx + dz * fz, lateral = std::fabs(dx * fz - dz * fx);
                const float t = std::clamp(along / range, 0.f, 1.f), reach = (.4f + t * 3.2f) * .6f + .6f;
                const float coneY = v.at.y + sp * std::max(0.f, along) / std::max(.2f, cp);
                if (along > 0 && along < range && lateral < reach && target_.y - 1.f < coneY + reach && target_.y + 2.f > coneY - reach) {
                    const auto clip = cfg_->game.value("impacts", nlohmann::json::object()).value("vh_dragon_ice_projectile", std::string());
                    if (!clip.empty()) {
                        mc_host::Strike(clip, {target_.x, target_.y + kPlayerCentre, target_.z}, {fx * 8.f, 0, fz * 8.f}, id_);
                        platform::log::Info("ai: breath cone frosts the player ({:.1f} m along, {:.1f} m off)", along, lateral);
                    }
                    v.sinceStrike = 0;
                    ++v.strikes;
                }
            }
            const float fade = std::clamp(std::min(v.age * 3.f, v.left * 2.f), 0.f, 1.f);
            for (int i = 0; i < int(18 * n * fade); ++i) {
                const float t = Rand(0, 1), d = t * range, spread = .4f + t * 3.2f;
                const float lx = Rand(-1, 1) * spread, ly = Rand(-1, 1) * spread * .8f;
                const game::Vec3 at{v.at.x + fx * cp * d - fz * lx, std::max(self_.y + .2f, v.at.y + sp * d + ly), v.at.z + fz * cp * d + fx * lx};
                const float w = Rand(.8f, 1.f);
                if (Rand(0, 1) < .3f) mc_fx::EmitSized("snowflake", at, {fx * .12f, 0, fz * .12f}, .72f * w, .9f * w, 1.f, .7f, .1f + t * .1f, 14 + int(Rand(0, 14)));
                else if (Rand(0, 1) < .35f) mc_fx::Soft("smoke", at, {fx * 3.f, 0, fz * 3.f}, {.68f * w, .84f * w, .95f, .2f, .3f + t * .5f, .7f + t * 1.1f, Rand(.7f, 1.2f), 1.f, 0});
            }
        } else if (v.kind == "fart") {
            const float fade = std::clamp(v.left * 2.f, 0.f, 1.f);
            for (int i = 0; i < int(std::ceil(1.5f * n * fade)); ++i) {
                const float a = Rand(0, 2 * Pi), r = std::sqrt(Rand(0, 1)) * 2.4f;
                mc_fx::Soft("smoke", {self_.x + std::cos(a) * r, v.at.y + Rand(0, 1.f), self_.z + std::sin(a) * r}, {std::cos(a) * .4f, .1f, std::sin(a) * .4f},
                            {.3f, .43f, .13f, .2f, .5f, 1.2f, Rand(1.f, 1.7f), .8f, .1f});
            }
        } else if (v.kind == "bolt_antler") {
            // sparks leaping off the antlers toward the target
            for (int i = 0; i < 3; ++i) {
                const game::Vec3 head{self_.x + fx * 1.6f, self_.y + 2.1f, self_.z + fz * 1.6f};
                Bolt(head, {head.x + fx * Rand(1.5f, 3.5f) + Rand(-1.2f, 1.2f), head.y + Rand(-1.8f, .4f), head.z + fz * Rand(1.5f, 3.5f) + Rand(-1.2f, 1.2f)}, .06f, random_);
            }
            mc_fx::EmitColored("electric_spark", {self_.x + fx * 2.f, self_.y + 1.8f, self_.z + fz * 2.f}, {}, .7f, .85f, 1.f);
        } else if (v.kind == "bolt_charge") {
            // Eikthyr's charge: lightning crackling round his body (and trailing)
            for (int i = 0; i < 3; ++i) {
                const float a = Rand(0, 2 * Pi), b = Rand(0, 2 * Pi), h = Rand(.4f, 2.6f);
                const game::Vec3 p{self_.x + std::cos(a) * 1.2f, self_.y + h, self_.z + std::sin(a) * 1.2f};
                Bolt(p, {p.x + std::cos(b) * Rand(1.5f, 3.2f), p.y + Rand(-1.f, 1.f), p.z + std::sin(b) * Rand(1.5f, 3.2f)}, .05f, random_);
            }
            mc_fx::EmitColored("electric_spark", {self_.x + Rand(-1.5f, 1.5f), self_.y + Rand(.2f, 2.5f), self_.z + Rand(-1.5f, 1.5f)}, {}, .7f, .85f, 1.f);
        } else if (v.kind == "bolt_stomp") {
            // Thunderclap: bolts strike down from the sky round him (re-rolled a few times a second) and spark along the ground
            if (std::fmod(v.age, .12f) < dt || v.age < dt) {
                v.goal = {};
                for (int i = 0; i < 4; ++i) {
                    const float a = Rand(0, 2 * Pi), r = Rand(1.5f, 6.5f);
                    const game::Vec3 g{self_.x + std::cos(a) * r, self_.y, self_.z + std::sin(a) * r};
                    strikes_.push_back(g);
                }
                while (strikes_.size() > 4) strikes_.erase(strikes_.begin());
            }
            for (const auto& g : strikes_) {
                Bolt({g.x + Rand(-1.f, 1.f), g.y + 28.f, g.z + Rand(-1.f, 1.f)}, g, .09f, random_);
                mc_fx::EmitColored("electric_spark", {g.x, g.y + .3f, g.z}, {}, .7f, .85f, 1.f);
            }
        }
    }
    std::erase_if(vfx_, [this](const Vfx& v) { return v.left <= 0; });
    if (vfx_.empty()) strikes_.clear();
}

void VhController::Tick(float dt, uintptr_t boss, uintptr_t player, const BossDef& def, bool paused,
                        const std::vector<std::pair<uintptr_t, VhController*>>& allies) {
    if (!def.valheim) return;
    if (cfg_ != def.valheim.get() || mob_ != def.valheim->mob) {
        cfg_ = def.valheim.get();
        Reset();
        mob_ = cfg_->mob;
    }
    id_ = boss;
    if (lastAttackTime_.size() != cfg_->attacks.size()) lastAttackTime_.assign(cfg_->attacks.size(), -1000.f);
    dt = std::clamp(dt, 0.f, .1f);
    requestedTime_ += dt;
    const auto hp = game::Hp(boss);
    const auto bp = game::Position(boss), pp = game::Position(player);
    if (!hp || !bp || gone_) return;
    if ((*hp)[0] <= 0) {
        // Character.OnDeath: the ragdoll falls and is removed after its time to live (the body here: the death clip,
        // then it sinks out of sight)
        if (!deathRequested_) {
            deathRequested_ = true;
            Request(boss, def, cfg_->death, true);
            Play("death");
            platform::log::Info("ai: {} death", def.id);
        }
        if ((deathTime_ += dt) >= cfg_->Num(nullptr, "corpse_s", 4)) {
            gone_ = true;
            game::SetPosition(boss, {bp->x, bp->y - 200.f, bp->z});
        }
        return;
    }
    self_ = {bp->x, bp->y, bp->z};
    if (!yawKnown_)
        if (const auto y = game::Yaw(boss)) yaw_ = *y, yawKnown_ = true;
    if (!haveSpawn_) {  // BaseAI / MonsterAI.Awake
        spawn_ = self_, haveSpawn_ = true;
        if (const auto life = cfg_->game.value("life_s", std::vector<float>{}); life.size() == 2 && life[1] > 0) life_ = Rand(life[0], life[1]);
        interceptTime_ = Rand(cfg_->Num("ai", "interceptTimeMin", 0), std::max(cfg_->Num("ai", "interceptTimeMin", 0), cfg_->Num("ai", "interceptTimeMax", 0)));
        pauseTimer_ = Rand(0, cfg_->Num("ai", "circleTargetInterval", 0));
        updateTargetTimer_ = Rand(0, 2);
        randomTimer_ = Rand(0, cfg_->Num("ai", "randomMoveInterval", 5));
        hunt_ = cfg_->Num("ai", "enableHuntPlayer", 0) > 0;
        // Root (Tentaroot): speed 0 - it never walks (the baked Loco clips are placeholders), it only turns and attacks
        rooted_ = cfg_->Num("character", "speed", 1) <= 0 && cfg_->Num("character", "walkSpeed", 1) <= 0 &&
                  cfg_->Num("character", "runSpeed", 1) <= 0 && cfg_->Num("character", "flying", 0) <= 0;
        sleeping_ = cfg_->Num("ai", "sleeping", 0) > 0;
        if (const float lo = cfg_->Num("ai", "wakeUpDelayMin", 0), hi = cfg_->Num("ai", "wakeUpDelayMax", 0); lo > 0 || hi > 0) sleepDelay_ = Rand(lo, std::max(lo, hi));
        // Character.m_flying at spawn: a flyer with flight clips rises into the air first
        flying_ = cfg_->Num("character", "flying", 0) > 0;
        if (flying_ && cfg_->flyLift > 0 && cfg_->takeoff >= 0) TakeOff(boss, def);
        platform::log::Info("ai: {} spawned{}{}{}", def.id, hunt_ ? " (hunts the player)" : "", sleeping_ ? " (asleep)" : "", flying_ ? " (flying)" : "");
    }
    // off the arena (fell past an edge): one warp back onto the ground near the spawn point, never per frame
    if (pp && self_.y < pp->y - 15 && !mc_path::Ground({self_.x, self_.y, self_.z}, 3.f)) {
        if ((fallTimer_ += dt) > 1) {
            fallTimer_ = 0;
            if (const auto g = mc_path::Ground({spawn_.x, pp->y, spawn_.z}, 15.f)) {
                game::SetPosition(boss, {g->x, g->y + .5f, g->z});
                route_.clear();
                platform::log::Warn("ai: {} fell off the arena - put back at ({:.1f}, {:.1f}, {:.1f})", def.id, g->x, g->y, g->z);
            }
        }
    } else {
        fallTimer_ = 0;
    }
    // CharacterTimedDestruction: the creature dies when its time is up (the Elder's roots)
    if (life_ > 0 && (life_ -= dt) <= 0) {
        game::SetHp(boss, 0);
        return;
    }
    time_ += dt;
    timeSinceHurt_ += dt;
    randomTimer_ -= dt;
    timeSinceLastAttack_ = attacking_ >= 0 ? 0 : timeSinceLastAttack_ + dt;  // Humanoid.UpdateAttack
    // BaseAI.DoIdleSound: every idleSoundInterval seconds, with idleSoundChance, not asleep
    if ((idleSoundTimer_ += dt) >= cfg_->Num("ai", "idleSoundInterval", 5)) {
        idleSoundTimer_ = 0;
        if (!sleeping_ && Rand(0, 1) <= cfg_->Num("ai", "idleSoundChance", .5f)) Play("idle");
    }
    // Character.RPC_Damage -> ApplyDamage: a staggered creature takes double; MonsterAI.OnDamaged wakes, alerts and
    // targets the attacker; AddStaggerDamage
    const float threshold = float((*hp)[1]) * cfg_->Num("character", "staggerDamageFactor", 0);
    int hpNow = (*hp)[0];
    if (lastHp_ && hpNow < *lastHp_) {
        int delta = *lastHp_ - hpNow;
        if (staggering_ > 0 && !lightStagger_) {
            hpNow = std::max(0, hpNow - delta);
            game::SetHp(boss, hpNow);
            delta *= 2;
        }
        timeSinceHurt_ = 0;
        noise_ = std::max(noise_, kHitNoise);  // the player's hit (Attack.m_attackHitNoise)
        Play("hurt");  // Character.m_hitEffects
        sleeping_ = false;
        SetAlerted(true);
        if (!hasTarget_ && pp) hasTarget_ = true, lastKnown_ = {pp->x, pp->y, pp->z}, beenAtLastPos_ = false;
        if (threshold > 0 && cfg_->stagger >= 0) {
            staggerDamage_ += float(delta);
            if (staggerDamage_ >= threshold && (staggering_ <= 0 || lightStagger_) && flyTransition_ <= 0) {
                staggerDamage_ = threshold;
                staggering_ = Duration(def.animations, cfg_->stagger, 1.f);
                attacking_ = -1;  // Attack.Update: a stagger aborts the attack
                lightDamage_ = 0; lightPause_ = staggering_ + 4; lightStagger_ = false;
                if (pp && !cfg_->moves.on) yaw_ = std::atan2(-(pp->x - self_.x), -(pp->z - self_.z));  // RPC_Stagger: faces the hit
                Request(boss, def, cfg_->stagger, true);
                platform::log::Info("ai: {} staggered", def.id);
            }
        }
        if (const auto& m = cfg_->moves; m.on && m.light > 0 && !m.staggers.empty() && staggering_ <= 0 && flyTransition_ <= 0 && lightPause_ <= 0 && hpNow > 0 && pp) {
            if ((lightDamage_ += float(delta)) >= m.light * float((*hp)[1])) {
                // thrown away from the hit by the clip that goes that way: no snap round to face it
                const float ax = self_.x - pp->x, az = self_.z - pp->z, c = std::cos(yaw_), s = std::sin(yaw_);
                const float lx = ax * c - az * s, lz = ax * s + az * c;
                int clip = -1; float best = -1e9f;
                for (const auto& g : m.staggers)
                    if (const float d = lx * g.x + lz * g.z; d > best) best = d, clip = g.clip;
                staggering_ = Duration(def.animations, clip, 1.f);
                attacking_ = -1; lightDamage_ = 0; lightPause_ = staggering_ + 4; lightStagger_ = true;   // no stun lock
                Request(boss, def, clip, true);
                platform::log::Info("ai: {} knocked back", def.id);
            }
        }
        if (hpNow <= 0) {
            lastHp_ = hpNow;
            return;
        }
    }
    lastHp_ = hpNow;
    lightPause_ = std::max(0.f, lightPause_ - dt);
    lightDamage_ = std::max(0.f, lightDamage_ - cfg_->moves.light * float((*hp)[1]) / 5 * dt);
    if (threshold > 0) staggerDamage_ = std::max(0.f, staggerDamage_ - threshold / 5 * dt);  // Character.UpdateStagger
    const float healthPct = (*hp)[1] > 0 ? float(hpNow) / float((*hp)[1]) : 1.f;
    // Each recipient owns its timer after the cast, even if it leaves the area.
    auto healTargets = [&](const VhConfig::Attack& a, bool apply) {
        int count = 0;
        auto add = [&](VhController& target) {
            ++count;
            if (apply) target.heal_ = {std::max(1, int(std::lround(a.healDuration / a.healInterval))),
                                       0, a.healAmount, a.healInterval, a.healInterval};
        };
        if (hpNow < (*hp)[1]) add(*this);
        for (auto [actor, target] : allies) {
            if (!target || target == this || target->id_ != actor || target->gone_) continue;
            auto life = game::Hp(actor);
            if (!life || (*life)[0] <= 0 || (*life)[0] >= (*life)[1]) continue;
            if (auto pos = game::Position(actor)) {
                const float x = pos->x - self_.x, y = pos->y - self_.y, z = pos->z - self_.z;
                if (x*x + y*y + z*z <= a.healRadius*a.healRadius) add(*target);
            }
        }
        return count;
    };
    if (int gain = heal_.Advance(dt); gain > 0 && hpNow < (*hp)[1]) {
        const int healed = std::min((*hp)[1], hpNow + gain);
        if (game::SetHp(boss, healed)) {
            lastHp_ = hpNow = healed;
            mc_fx::EmitColored("entity_effect", {self_.x + Rand(-.5f, .5f), self_.y + Rand(.5f, 1.5f), self_.z + Rand(-.5f, .5f)}, {0, .05f, 0}, .4f, 1.f, .3f);
        }
    }
    if (paused || !pp) {
        attacking_ = -1;
        Request(boss, def, flying_ && cfg_->flyIdle >= 0 ? cfg_->flyIdle : cfg_->idle);
        return;
    }
    target_ = {pp->x, pp->y, pp->z};
    if (dt > 0) {  // Character.GetVelocity of the target (intercept), smoothed
        const float k = std::min(1.f, dt * 5);
        targetVel_ = {targetVel_.x + ((target_.x - lastTarget_.x) / dt - targetVel_.x) * k, 0,
                      targetVel_.z + ((target_.z - lastTarget_.z) / dt - targetVel_.z) * k};
        if (std::hypot(targetVel_.x, targetVel_.z) > 15) targetVel_ = {};  // a warp, not a run
    }
    lastTarget_ = target_;
    // the player's noise: moving / running / jumping (Character.UpdateWalking, ForceJump), decaying (UpdateNoise)
    if (lastPlayerPos_ && dt > 0) {
        const float speed = std::hypot(target_.x - lastPlayerPos_->x, target_.z - lastPlayerPos_->z) / dt, rise = (target_.y - lastPlayerPos_->y) / dt;
        if (speed < 15) {
            if (speed > kRunSpeed || rise > kJumpRise) noise_ = std::max(noise_, kRunNoise);
            else if (speed > .1f) noise_ = std::max(noise_, kJogNoise);
        }
    }
    lastPlayerPos_ = target_;
    noise_ = std::max(0.f, noise_ - kNoiseDecay * dt);
    const float altitude = flying_ ? (cfg_->flyLift > 0 ? cfg_->flyLift : cfg_->Num(nullptr, "hover_m", 0)) : 0.f;
    const float dist = std::hypot(target_.x - self_.x, target_.z - self_.z), dy = target_.y - (self_.y + altitude);
    const float dist3 = std::sqrt(dist * dist + dy * dy);
    const float fx = -std::sin(yaw_), fz = -std::cos(yaw_);
    const float angleTo = std::acos(std::clamp(((target_.x - self_.x) * fx + (target_.z - self_.z) * fz) / std::max(1e-3f, dist), -1.f, 1.f)) / Deg;
    // BaseAI.CanSeeTarget (view range x stealth 1, view angle unless alerted; no line-of-sight test here) /
    // CanHearTarget (within hearRange and the player's noise range)
    const bool canSee = dist3 <= cfg_->Num("ai", "viewRange", 50) && (alerted_ || angleTo <= cfg_->Num("ai", "viewAngle", 90));
    const bool canHear = dist3 <= cfg_->Num("ai", "hearRange", 9999) && dist3 < noise_;
    steer_.reset();
    lookAt_.reset();
    const bool randomFly = cfg_->Num("ai", "randomFly", 0) > 0 && cfg_->flyLift > 0;
    // MonsterAI.UpdateSleep: asleep until the delay passes and it hunts the player / one comes within wakeupRange
    if (sleeping_) {
        if ((sleepTimer_ += dt) >= sleepDelay_ && (hunt_ || dist3 < cfg_->Num("ai", "wakeupRange", 5))) {
            sleeping_ = false;
            platform::log::Info("ai: {} wakes up", def.id);
        }
    } else {
        // BaseAI.UpdateTakeoffLanding
        if (randomFly) {
            randomFlyTimer_ += dt;
            if (attacking_ < 0 && staggering_ <= 0 && flyTransition_ <= 0) {
                if (flying_) {
                    if (randomFlyTimer_ > cfg_->Num("ai", "airDuration", 10) && altitude < cfg_->Num("ai", "maxLandAltitude", 5)) {
                        randomFlyTimer_ = 0;
                        if (Rand(0, 1) <= cfg_->Num("ai", "chanceToLand", 1)) Land(boss, def);
                    }
                } else if (randomFlyTimer_ > cfg_->Num("ai", "groundDuration", 10)) {
                    randomFlyTimer_ = 0;
                    if (Rand(0, 1) <= cfg_->Num("ai", "chanceToTakeoff", 1)) TakeOff(boss, def);
                }
            }
        }
        if (hunt_) SetAlerted(true);
        // MonsterAI.UpdateTarget: FindEnemy every 2 s (6 s beyond 50 m) outside an attack; hunters take the player
        if ((updateTargetTimer_ -= dt) <= 0 && attacking_ < 0) {
            updateTargetTimer_ = dist3 < 50 ? 2.f : 6.f;
            if (canSee || canHear || (hunt_ && dist3 < 200)) hasTarget_ = true;
        }
        if (hasTarget_ && (canSee || canHear)) timeSinceSensed_ = 0;
        timeSinceSensed_ += dt;
        if (alerted_ || hasTarget_) {
            timeSinceAttacking_ += dt;
            const float fromSpawn = std::hypot(spawn_.x - self_.x, spawn_.z - self_.z), maxChase = cfg_->Num("ai", "maxChaseDistance", 0);
            const bool hunting = hunt_ && hasTarget_;
            if (timeSinceSensed_ > 30 || (!hunting && (timeSinceAttacking_ > 60 || (maxChase > 0 && timeSinceSensed_ > 1 && fromSpawn > maxChase)))) {
                SetAlerted(false);
                hasTarget_ = false;
                timeSinceAttacking_ = 0;
                updateTargetTimer_ = 5;
                platform::log::Info("ai: {} gives up the chase", def.id);
            }
        }
    }
    bool pacing = false;
    const bool takingOff = randomFly && flying_ && randomFlyTimer_ < cfg_->Num("ai", "takeoffTime", 5);
    if (flyTransition_ > 0) {
        flyTransition_ -= dt;  // the takeoff / landing clip plays in place
    } else if (attacking_ >= 0) {
        // the attack in progress: the clip plays to its end; its OnAttackTrigger fires projectiles, summons, heals
        const auto& a = cfg_->attacks[size_t(attacking_)];
        const auto& var = a.variants[size_t(std::clamp(variant_, 0, int(a.variants.size()) - 1))];
        attackTime_ += dt;
        if (!fired_ && attackTime_ >= var.hitTime) {
            if (a.spawner && a.spawn) Summon(*a.spawn, a.spawn->atTarget ? target_ : self_, def);
            if (a.heal) {
                const int recipients = healTargets(a, true);
                platform::log::Info("ai: {} heals {} targets ({:.0f} over {:.1f} s)", def.id, recipients, a.healAmount, a.healDuration);
            }
            if (!a.vfx.empty()) StartVfx(a);
            if (a.projectile) {
                FireProjectile(a, def);
                burstsLeft_ = a.shot.bursts - 1;
                burstTimer_ = a.shot.burstInterval;
            }
            if (a.toggleFlying && cfg_->flyLift > 0) flying_ ? Land(boss, def) : TakeOff(boss, def);
            fired_ = true;
        }
        // Attack.UpdateProjectile: the remaining bursts, burstInterval apart, re-aimed each time
        if (a.projectile && burstsLeft_ > 0 && (burstTimer_ -= dt) <= 0) {
            --burstsLeft_;
            burstTimer_ += a.shot.burstInterval;
            FireProjectile(a, def);
        }
        // the weapon's hit effect when the swing lands (the player lost health inside its attack window)
        if (!a.projectile && !a.none && !a.heal && !landed_ && attackTime_ >= var.hitTime && attackTime_ <= var.hitTime + .4f)
            if (const auto php = game::Hp(player); php && lastPlayerHp_ && (*php)[0] < *lastPlayerHp_) {
                landed_ = true;
                Play(a.name + "_hit");
            }
        if (!a.heal) lookAt_ = target_;  // MonsterAI keeps looking at the target (turning at the attack's rotation factor)
        const float duration = flying_ && a.flyAnim >= 0 ? Duration(def.animations, a.flyAnim, var.duration) : var.duration;
        if (!followed_ && !a.followUps.empty() && a.comboAt >= 0 && attackTime_ >= a.comboAt) {
            followed_ = true;  // one draw per swing: the chances that are left over end the combo here
            float roll = Rand(0, 1);
            for (const auto& f : a.followUps) {
                if ((roll -= f.chance) >= 0) continue;
                if (f.attack >= 0 && hasTarget_ && dist3 - kPlayerRadius <= f.range) {
                    attacking_ = -1;
                    StartAttack(boss, def, f.attack, dist);
                }
                break;
            }
        }
        if (attackTime_ >= duration && flyTransition_ <= 0) attacking_ = -1;
        if (flyTransition_ > 0) attacking_ = -1;  // toggleFlying started the transition clip
    } else if (staggering_ > 0) {
        staggering_ -= dt;
    } else if (!sleeping_) {
        if (cfg_->Num("ai", "fleeIfHurtWhenTargetCantBeReached", 1) > 0 && hasTarget_ && timeSinceAttacking_ > 30 && timeSinceHurt_ < 20) {
            Flee(target_, dt);  // MonsterAI: hurt by a target it cannot reach
            lastKnown_ = self_;
            updateTargetTimer_ = 1;
        } else if (const float low = cfg_->Num("ai", "fleeIfLowHealth", 0); low > 0 && timeSinceHurt_ < cfg_->Num("ai", "fleeTimeSinceHurt", 20) && hasTarget_ && healthPct < low) {
            Flee(target_, dt);
        } else if (const float circle = cfg_->Num("ai", "circleTargetInterval", 0); circle > 0 && hasTarget_ && (pauseTimer_ += dt) > circle) {
            // MonsterAI: every circleTargetInterval it circles the target for circleTargetDuration
            if (pauseTimer_ > circle + cfg_->Num("ai", "circleTargetDuration", 5)) pauseTimer_ = Rand(0, circle / 10);
            RandomMovementAroundPoint(target_, cfg_->Num("ai", "circleTargetDistance", 10), alerted_, dt);
        } else {
            // MonsterAI.SelectBestAttack: EquipBestWeapon every second outside an attack
            if (hasTarget_ && (updateWeaponTimer_ -= dt) <= 0) {
                updateWeaponTimer_ = 1;
                const bool hurtFriend = std::any_of(cfg_->attacks.begin(), cfg_->attacks.end(),
                    [&](const auto& a) { return a.heal && healTargets(a, false); });
                EquipBestWeapon(std::max(0.f, dist3 - kPlayerRadius), healthPct, hurtFriend);  // standing inside a big body is 0 m, not less
            }
            const auto* w = weapon_ >= 0 ? &cfg_->attacks[size_t(weapon_)] : nullptr;
            const bool ready = w && time_ - lastAttackTime_[size_t(weapon_)] > w->interval &&
                               timeSinceLastAttack_ >= cfg_->Num("ai", "minAttackInterval", 0) && !takingOff;
            const bool circulate = cfg_->Num("ai", flying_ ? "circulateWhileChargingFlying" : "circulateWhileCharging", 0) > 0;
            if (circulate && hasTarget_ && w && !ready) {
                RandomMovementAroundPoint(target_, cfg_->Num("ai", "randomMoveRange", 4), alerted_, dt);  // while it recharges
            } else if (!hasTarget_ || !w) {
                RandomMovement(hunt_ ? self_ : spawn_, dt);  // BaseAI.IdleMovement
            } else if (w->heal) {
                if (ready && healTargets(*w, false)) StartAttack(boss, def, weapon_, 0);
                else RandomMovement(self_, dt);
            } else if (canHear || canSee || hunt_) {
                beenAtLastPos_ = false;
                lastKnown_ = target_;
                const float d = std::max(0.f, dist3 - kPlayerRadius);
                if (canSee && d < cfg_->Num("ai", "alertRange", 9999)) SetAlerted(true);
                const bool inRange = d < w->range;
                const bool pace = cfg_->moves.on && !ready && canSee && alerted_ && d < std::max(w->range, 2.f) + 2.f;
                if (pace) {
                    lookAt_ = target_;
                    if (turnClip_ < 0) Pace(d, dt);
                    pacing = true;
                } else if (!inRange || !canSee || w->rangeMin < 0 || !alerted_) {
                    Vec chase = lastKnown_;
                    const float lead = std::hypot(targetVel_.x, targetVel_.z) * interceptTime_;
                    if (d > lead / 4) chase = {chase.x + targetVel_.x * interceptTime_, chase.y, chase.z + targetVel_.z * interceptTime_};
                    // runs only when it is far: near the target it walks up
                    const bool run = !cfg_->moves.on ? alerted_ : d - w->range > (run_ ? 1.5f : 4.f);
                    MoveTo(chase, 0, run, dt);
                }
                if (inRange && canSee && alerted_ && turnClip_ < 0) {
                    lookAt_ = target_;
                    if (ready && IsLookingAt(lastKnown_, w->maxAngle, w->invertAngle) && CanUseAttack(*w, healthPct)) StartAttack(boss, def, weapon_, dist);
                }
            } else if (beenAtLastPos_) {
                RandomMovement(lastKnown_, dt);
            } else if (MoveTo(lastKnown_, 0, alerted_, dt)) {
                beenAtLastPos_ = true;
            }
        }
    }
    // impacts of this creature's projectiles: the host strikes where they met the player
    for (const auto& hit : mc_fx::TakeImpacts(id_)) {
        const bool burst = hit.kind.ends_with("_burst");
        // Projectile.m_spawnOnHit (bonemass_throw_projectile -> bonemass_spawn): the summons where it landed
        for (const auto& at : cfg_->attacks)
            if (at.projectile && at.spawn && at.shot.impact == (burst ? hit.kind.substr(0, hit.kind.size() - 6) : hit.kind))
                Summon(*at.spawn, {hit.at.x, hit.at.y, hit.at.z}, def);
        Play((burst ? hit.kind.substr(0, hit.kind.size() - 6) : hit.kind) + "_hit");  // Projectile.m_hitEffects
        if (burst) continue;
        const auto clip = cfg_->game.value("impacts", nlohmann::json::object()).value(hit.kind, std::string());
        if (!clip.empty() && mc_host::Attached()) mc_host::Strike(clip, hit.at, hit.velocity, id_);
        platform::log::Info("ai: {} {} meets the player (host {})", def.id, hit.kind, mc_host::Attached() ? clip : std::string("missing"));
    }
    if (rooted_) steer_.reset();  // it keeps looking at the target (lookAt_), never walks
    TickVfx(dt);
    // BaseAI.MoveAndAvoid's way out of a corner (Valheim: flyers; here every mover, as a charge can end off the navmesh
    // against scenery): no 0.2 m of progress in 1.5 s of moving -> head away from the goal, +-20 deg, for a while
    if (unstuck_ > 0 && steer_ && attacking_ < 0) {
        unstuck_ -= dt;
        steer_ = Vec{self_.x + std::sin(unstuckYaw_) * 3, self_.y, self_.z + std::cos(unstuckYaw_) * 3};
    } else if (steer_ && !flying_ && attacking_ < 0 && staggering_ <= 0 && flyTransition_ <= 0 &&
               std::fabs(Wrap(std::atan2(-(steer_->x - self_.x), -(steer_->z - self_.z)) - yaw_)) / Deg < cfg_->Num("ai", "moveMinAngle", 10) / 2) {
        if ((stuckTimer_ += dt) > 1.5f) {
            if (std::hypot(self_.x - stuckAt_.x, self_.z - stuckAt_.z) < .2f) {
                unstuck_ = 2.f;
                unstuckYaw_ = std::atan2(self_.x - steer_->x, self_.z - steer_->z) + Rand(-20, 20) * Deg;
                route_.clear();
                platform::log::Info("ai: {} stuck - backing out of the corner", def.id);
                // backing out did not free it either: wedged in the ground or in scenery, so it is set down on open ground next to it
                wedged_ = std::hypot(self_.x - wedgedAt_.x, self_.z - wedgedAt_.z) < .5f ? wedged_ + 1 : 1;
                wedgedAt_ = self_;
                for (int i = 0; wedged_ >= 2 && i < 16; ++i) {
                    const float a = std::atan2(steer_->x - self_.x, steer_->z - self_.z) + float((i % 8 + 1) / 2) * (i % 2 ? 45.f : -45.f) * Deg, r = i < 8 ? 2.5f : 5.f;
                    const Vec to{self_.x + std::sin(a) * r, self_.y, self_.z + std::cos(a) * r};
                    const auto g = mc_path::Ground({to.x, to.y, to.z}, 1.5f);
                    if (!g || std::fabs(g->y - self_.y) > 2.5f || std::hypot(g->x - self_.x, g->z - self_.z) < 1.5f) continue;
                    game::SetPosition(boss, {g->x, g->y + .5f, g->z});
                    unstuck_ = 0, wedged_ = 0;
                    platform::log::Info("ai: {} was wedged, set down {:.1f} m away", def.id, std::hypot(g->x - self_.x, g->z - self_.z));
                    break;
                }
            }
            stuckTimer_ = 0;
            stuckAt_ = self_;
        }
    } else {
        stuckTimer_ = 0;
        stuckAt_ = self_;
    }
    // Character.UpdateRotation: toward the look direction (the move direction while moving) at turnSpeed / runTurnSpeed
    // (flyTurnSpeed in the air), x sqrt(|delta| / 90 deg) for creatures (eased in the air), x the attack's
    // speedFactorRotation (none after its Stop event); nothing while staggering or taking off / landing
    float desired = yaw_;
    if (steer_) {
        const float dx = steer_->x - self_.x, dz = steer_->z - self_.z;
        if (dx * dx + dz * dz > 1e-4f) desired = std::atan2(-dx, -dz);
    } else if (lookAt_) {
        const float dx = lookAt_->x - self_.x, dz = lookAt_->z - self_.z;
        if (dx * dx + dz * dz > 1e-4f) desired = std::atan2(-dx, -dz);
    }
    const float delta = Wrap(desired - yaw_);
    const float f = std::sqrt(std::clamp(std::fabs(delta) / (90 * Deg), 0.f, 1.f));
    rotFactor_ = flying_ ? rotFactor_ + std::clamp(f - rotFactor_, -dt, dt) : f;
    float turn = (flying_ ? cfg_->Num("character", "flyTurnSpeed", 12) : run_ ? cfg_->Num("character", "runTurnSpeed", 300)
                                                                              : cfg_->Num("character", "turnSpeed", 300)) * Deg * dt * rotFactor_;
    if (attacking_ >= 0) {
        const auto& a = cfg_->attacks[size_t(attacking_)];
        const auto& var = a.variants[size_t(std::clamp(variant_, 0, int(a.variants.size()) - 1))];
        turn *= var.stopTime >= 0 && attackTime_ >= var.stopTime ? 0.f : a.speedFactorRotation;
    }
    if (staggering_ > 0 || flyTransition_ > 0 || sleeping_) turn = 0;
    if (!pacing) paceClip_ = -1, paceLeft_ = 0;
    if (cfg_->moves.on && attacking_ < 0 && !steer_ && paceClip_ < 0) turn = std::min(turn, 60 * Deg * dt);   // standing: no swivelling, the clips turn it
    if (!TickMoves(boss, def, dt, delta)) yaw_ = Wrap(yaw_ + std::clamp(delta, -turn, turn));
    game::SetYaw(boss, yaw_);
    // BaseAI.MoveTowards (smooth movement): forward speed x (1 - angle to the path / moveMinAngle) - the root-motion
    // clip plays while that is at least a half, else the creature turns on the spot
    bool moving = false;
    if (steer_) {
        const float dx = steer_->x - self_.x, dz = steer_->z - self_.z;
        const float off = std::fabs(Wrap(std::atan2(-dx, -dz) - yaw_)) / Deg;
        moving = 1 - std::clamp(off / std::max(1.f, cfg_->Num("ai", "moveMinAngle", 10)), 0.f, 1.f) >= .5f;
        if (flying_) moving = true;  // a flyer never stops to turn: it banks while it flies on (the 90 deg gate made it flap Hover / Fly)
    }
    // clip: attack / stagger / flight transitions keep theirs; otherwise run / walk while moving, idle standing
    int clip = requested_;
    if (attacking_ < 0 && staggering_ <= 0 && flyTransition_ <= 0) {
        if (flying_ && cfg_->flyIdle >= 0) {
            // Fly Idle / Walk (10 m/s) / Run (20 m/s): the run clip only for a long way to go, and a change of clip at most every
            // 1.2 s - the clips are baked at one altitude, so the body stays at the same height whichever plays
            const float far = steer_ ? std::hypot(steer_->x - self_.x, steer_->z - self_.z) : 0.f;
            const int wanted = !moving ? cfg_->flyIdle : (run_ && far > 30.f ? cfg_->flyRun : cfg_->flyWalk);
            flyClipHold_ -= dt;
            if (flyClip_ < 0 || (wanted != flyClip_ && flyClipHold_ <= 0)) {
                flyClip_ = wanted;
                flyClipHold_ = 1.2f;
            }
            clip = flyClip_;
        } else clip = turnClip_ >= 0 ? turnClip_ : moving ? (run_ ? cfg_->run : cfg_->walk) : paceClip_ >= 0 ? paceClip_ : cfg_->idle;
    }
    const auto cur = game::CurrentAnimation(boss);
    const AnimDef* a = Anim(def, clip);
    const bool ended = cur && cur->id == clip && cur->length > 0 && cur->time >= cur->length - .05f;
    const bool lost = cur && cur->id != clip && requestedTime_ > .3f;
    const bool oneShot = attacking_ >= 0 || staggering_ > 0 || flyTransition_ > 0 || turnClip_ >= 0;
    Request(boss, def, clip, !oneShot && ((a && a->loop && ended) || lost));
    if (const auto php = game::Hp(player)) lastPlayerHp_ = (*php)[0];
    if ((logTimer_ -= dt) <= 0) {
        logTimer_ = 1;
        platform::log::Info("ai: {} target {} alerted {} weapon {} attacking {} moving {} d {:.2f} noise {:.0f} stagger {:.0f}/{:.0f}{}{}", def.id,
                            hasTarget_, alerted_, weapon_ >= 0 ? cfg_->attacks[size_t(weapon_)].name : std::string("-"), attacking_ >= 0, moving,
                            dist, noise_, staggerDamage_, threshold, flying_ ? " flying" : "", sleeping_ ? " asleep" : "");
    }
}

std::string VhController::Describe() const {
    return std::format("valheim {} target {} alerted {} weapon {}{}", mob_, hasTarget_, alerted_, weapon_, flying_ ? " flying" : "");
}

}  // namespace nbl::lab
