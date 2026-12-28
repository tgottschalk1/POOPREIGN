#include "lab/granny_ai.hpp"

#include <algorithm>
#include <cmath>
#include <format>
#include <numbers>
#include "game/camera.hpp"
#include "game/chr.hpp"
#include "lab/arena2d.hpp"
#include "lab/audio.hpp"
#include "lab/mc_path.hpp"
#include "platform/log.hpp"

namespace nbl::lab {

namespace {
constexpr float Pi = std::numbers::pi_v<float>;
constexpr float Deg = Pi / 180.f;
float Wrap(float a) { return std::remainder(a, 2 * Pi); }
const AnimDef* Anim(const BossDef& def, int id) {
    const auto it = std::find_if(def.animations.begin(), def.animations.end(), [id](const AnimDef& a) { return a.id == id; });
    return it == def.animations.end() ? nullptr : &*it;
}
}  // namespace

void GrannyController::Reset() {
    if (backgroundVoice_ > 0) audio::StopVoice(backgroundVoice_);
    if (huntVoice_ > 0) audio::StopVoice(huntVoice_);
    if (scaring_) arena2d::SetCameraOverride(std::nullopt);
    const auto* cfg = cfg_;
    *this = GrannyController{};
    cfg_ = cfg;
}

bool GrannyController::Request(uintptr_t boss, const BossDef& def, int clip, bool restart) {
    if (clip < 0) return false;
    if (clip == requested_ && !restart) return true;
    const AnimDef* a = Anim(def, clip);
    if (!a || a->request < 0 || !game::RequestAnimation(boss, a->request)) return false;
    requested_ = clip;
    requestedTime_ = 0;
    return true;
}

// NavMeshAgent.SetDestination along the navmesh route (lab::mc_path), re-planned when the goal moves 1 m or every second
bool GrannyController::MoveTo(const Vec& goal, float accept, float dt) {
    if (std::hypot(goal.x - self_.x, goal.z - self_.z) < accept) {
        route_.clear();
        steer_.reset();
        return true;
    }
    routeAge_ += dt;
    const float gx = goal.x - routeGoal_.x, gz = goal.z - routeGoal_.z;
    if ((route_.empty() && !routeFailed_) || gx * gx + gz * gz > 1.f || routeAge_ > 1.f) {
        std::vector<game::Vec3> wp;
        routeFailed_ = !mc_path::Find({self_.x, self_.y, self_.z}, {goal.x, goal.y, goal.z}, 4096, wp);
        route_.clear();
        for (const auto& w : wp) route_.push_back({w.x, w.y, w.z});
        routeGoal_ = goal;
        routeAge_ = 0;
    }
    while (route_.size() > 1 && std::hypot(route_.front().x - self_.x, route_.front().z - self_.z) < .6f) route_.erase(route_.begin());
    steer_ = route_.empty() ? goal : route_.front();
    return false;
}

// EnemyEye: seeRange (200 units) and the off-screen dot (0.2) from Granny's eyes; the sight rays' walls are not known here
bool GrannyController::Sees(const Vec& eye, const Vec& p) const {
    const float k = cfg_->Num(nullptr, "world_scale", .7347f);
    const float dx = p.x - eye.x, dy = p.y + 1.5f - eye.y, dz = p.z - eye.z;
    const float d = std::sqrt(dx * dx + dy * dy + dz * dz);
    if (d > 200.f * k) return false;
    if (d < 1e-3f) return true;
    const float fx = -std::sin(yaw_), fz = -std::cos(yaw_);
    return (fx * dx + fz * dz) / d > cfg_->Num("sight", "off_screen_dot", .2f);
}

void GrannyController::Say(const std::string& role, float volume) {
    const auto files = cfg_->Sounds(role);
    if (!files.empty()) audio::PlayVoice(files[std::uniform_int_distribution<size_t>(0, files.size() - 1)(random_)], volume, 1.f, false);
}

// GrannyFootstep.step: the Walk clip's "step" events (0.433 s, 1.1 s of the source clip) at the clip's playback rate
void GrannyController::Footsteps(uintptr_t boss, const BossDef& def, float dt) {
    const auto cur = game::CurrentAnimation(boss);
    const bool walking = cur && (cur->id == cfg_->patrol || cur->id == cfg_->chase);
    if (!walking) { stepClip_ = -1; return; }
    const float rate = cur->id == cfg_->chase ? cfg_->Num("speeds", "chase_anim", 1.9f) : cfg_->Num("speeds", "patrol_anim", 1.15f);
    const float before = cur->id == stepClip_ ? stepClock_ : cur->time;
    const float now = cur->time;
    stepClip_ = cur->id;
    stepClock_ = now;
    const float len = cur->length > 0 ? cur->length : 1.f;
    for (const float source : {.433f, 1.1f}) {
        const float at = std::fmod(source / rate, len);
        const bool crossed = before <= now ? (before < at && at <= now) : (before < at || at <= now);
        if (crossed) {
            // 3D: full within a few metres, gone at 25 (footsteps are what the player hears of her)
            if (const auto pp = game::Position(game::MainPlayer())) {
                const float d = std::hypot(pp->x - self_.x, pp->z - self_.z);
                const float v = std::clamp(1.f - (d - 3.f) / 22.f, 0.f, 1.f);
                if (v > 0) Say("footstep", v);
            }
        }
    }
    (void)def, (void)dt;
}

// playerCaught.faceGranny: the camera (player's eyes) turns to Granny's eyes at `speed` 6 rad/s, playerCaught.Update narrows
// the field of view to 30 deg at 100 deg/s; GrannyHitJumpscare + hitCamera
void GrannyController::Jumpscare(uintptr_t boss, const Vec& player, float dt) {
    if (!scaring_) {
        scaring_ = true;
        scareTime_ = 0;
        const game::Vec3 pp{player.x, player.y, player.z};
        const auto cam = game::MainCamera(&pp);
        scareEye_ = {player.x, player.y + 1.6f, player.z};
        scareForward_ = cam ? cam->forward : game::Vec3{-std::sin(yaw_), 0, -std::cos(yaw_)};
        scareFov_ = cam ? cam->fov : 50 * Deg;
        for (const auto& f : cfg_->Sounds("jumpscare"))
            if (f.find(L"GrannyHitJumpscare") != std::wstring::npos || f.find(L"hitCamera") != std::wstring::npos) audio::PlayVoice(f, 1.f, 1.f, false);
        std::string why;
        if (!arena2d::InstallHooks(why)) platform::log::Warn("ai: granny jumpscare camera unavailable: {}", why);
        platform::log::Info("ai: granny killed the player - jumpscare");
    }
    scareTime_ += dt;
    const auto eyeDummy = cfg_->rules.value("eye", std::vector<float>{0.f, 3.f, -.1f});
    const float c = std::cos(yaw_), s = std::sin(yaw_);
    // Granny's eye: model (x right, y up, -z forward) rotated by her yaw
    const game::Vec3 eye{self_.x + eyeDummy[0] * c + eyeDummy[2] * s, self_.y + eyeDummy[1], self_.z - eyeDummy[0] * s + eyeDummy[2] * c};
    game::Vec3 want{eye.x - scareEye_.x, eye.y - scareEye_.y, eye.z - scareEye_.z};
    const float wl = std::max(1e-4f, std::sqrt(want.x * want.x + want.y * want.y + want.z * want.z));
    want = {want.x / wl, want.y / wl, want.z / wl};
    // Vector3.RotateTowards(forward, target, speed x deltaTime, 0)
    auto& f = scareForward_;
    const float dot = std::clamp(f.x * want.x + f.y * want.y + f.z * want.z, -1.f, 1.f);
    const float angle = std::acos(dot), step = cfg_->Num("jumpscare", "camera_turn_speed", 6) * dt;
    if (angle <= step || angle < 1e-4f) f = want;
    else {
        const float k = step / angle;
        f = {f.x + (want.x - f.x) * k, f.y + (want.y - f.y) * k, f.z + (want.z - f.z) * k};
        const float l = std::max(1e-4f, std::sqrt(f.x * f.x + f.y * f.y + f.z * f.z));
        f = {f.x / l, f.y / l, f.z / l};
    }
    const float target = cfg_->Num("jumpscare", "fov_target_deg", 30) * Deg;
    scareFov_ = std::max(target, scareFov_ - cfg_->Num("jumpscare", "fov_rate_deg_s", 100) * Deg * dt);
    arena2d::SetCameraOverride(arena2d::CameraOverride{scareEye_, f, 1.57f, scareFov_});
    (void)boss;
}

void GrannyController::Tick(float dt, uintptr_t boss, uintptr_t player, const BossDef& def, bool paused) {
    if (!def.granny) return;
    if (cfg_ != def.granny.get()) {
        cfg_ = def.granny.get();
        Reset();
    }
    dt = std::clamp(dt, 0.f, .1f);
    requestedTime_ += dt;
    const auto hp = game::Hp(boss);
    const auto bp = game::Position(boss), pp = game::Position(player);
    if (!hp || !bp) return;
    self_ = {bp->x, bp->y, bp->z};
    if (!yawKnown_)
        if (const auto y = game::Yaw(boss)) yaw_ = *y, yawKnown_ = true;
    if (!started_) {
        started_ = true;
        const auto bg = cfg_->Sounds("background");
        if (!bg.empty()) backgroundVoice_ = audio::PlayVoice(bg.front(), cfg_->Num("music", "background_volume", .6f), 1.f, true, true);
        const auto hunt = cfg_->Sounds("hunt_music");
        if (!hunt.empty()) huntVoice_ = audio::PlayVoice(hunt.front(), 0.f, 1.f, true, true);
        voiceTimer_ = Rand(4, 10);
        platform::log::Info("ai: {} spawned (Granny patrol / sight / chase / swing)", def.id);
    }
    // the jumpscare plays out over the player's death (the native death screen follows), then the camera is released
    const auto php = game::Hp(player);
    if (php && lastPlayerHp_ && *lastPlayerHp_ > 0 && (*php)[0] <= 0 && attacking_ && !scaring_ && pp && player == game::MainPlayer())
        Jumpscare(boss, {pp->x, pp->y, pp->z}, 0);
    if (php) lastPlayerHp_ = (*php)[0];
    if (scaring_) {
        Jumpscare(boss, {scareEye_.x, scareEye_.y - 1.6f, scareEye_.z}, dt);
        const auto w = cfg_->rules.at("jumpscare").value("waits_s", std::vector<float>{.2f, .75f});
        if (scareTime_ >= w[0] + w[1] + cfg_->Num("jumpscare", "hold_s", 1.5f)) {
            arena2d::SetCameraOverride(std::nullopt);
            scaring_ = false;
            lastPlayerHp_.reset();
        }
    }
    // FadeHuntMusic: full while she follows, fading 0.1 per second after
    huntVolume_ = following_ ? 1.f : std::max(0.f, huntVolume_ - .1f * dt);
    if (huntVoice_ > 0) audio::SetVoiceVolume(huntVoice_, huntVolume_);
    if ((*hp)[0] <= 0) {
        if (!dead_) {
            dead_ = true;
            Request(boss, def, cfg_->death, true);
            if (backgroundVoice_ > 0) audio::StopVoice(backgroundVoice_), backgroundVoice_ = -1;
            following_ = false;
            platform::log::Info("ai: {} killed", def.id);
        }
        return;
    }
    if (paused || !pp) {
        steer_.reset();
        Request(boss, def, cfg_->idle);
        return;
    }
    const bool playerAlive = php && (*php)[0] > 0;
    const Vec target{pp->x, pp->y, pp->z};
    const float c = std::cos(yaw_), s = std::sin(yaw_);
    const auto eyeDummy = cfg_->rules.value("eye", std::vector<float>{0.f, 3.f, -.1f});
    const Vec eye{self_.x + eyeDummy[0] * c + eyeDummy[2] * s, self_.y + eyeDummy[1], self_.z - eyeDummy[0] * s + eyeDummy[2] * c};
    const float dist = std::hypot(target.x - self_.x, target.z - self_.z);

    // sight -> follow (howLongFollow after the player is lost), then search the last seen point. Also: she hears a player
    // close by (Granny hears every noise in her house) and turns on whoever hurts her.
    if (!home_) home_ = self_;
    const bool hurt = lastBossHp_ && (*hp)[0] < *lastBossHp_;
    lastBossHp_ = (*hp)[0];
    const bool hears = std::hypot(dist, target.y - self_.y) <= cfg_->Num(nullptr, "hear_radius_m", 8.f);
    sees_ = playerAlive && (Sees(eye, target) || hears || hurt);
    if (sees_) {
        if (!following_) {
            platform::log::Info("ai: {} {} the player (d {:.1f}) - following", def.id, hurt ? "is hurt by" : hears && !Sees(eye, target) ? "hears" : "sees", dist);
            Say("voice");
            voiceTimer_ = Rand(8, 16);
        }
        following_ = true;
        searching_ = false;
        followLeft_ = cfg_->Num(nullptr, "follow_after_lost_s", 8);
        lastSeen_ = target;
        patrolGoal_.reset();
    } else if (following_ && (followLeft_ -= dt) <= 0) {
        following_ = false;
        searching_ = true;
        platform::log::Info("ai: {} lost the player - searching", def.id);
    }
    if (!playerAlive) following_ = false;
    // GrannySounds: a line now and then (the trigger is not in her code; approximated)
    if ((voiceTimer_ -= dt) <= 0) {
        Say("voice", following_ ? 1.f : .8f);
        voiceTimer_ = following_ ? Rand(8, 16) : Rand(14, 28);
    }

    steer_.reset();
    std::optional<Vec> lookAt;
    attackCooldown_ = std::max(0.f, attackCooldown_ - dt);
    if (attacking_) {  // "Hit" plays out; the strike is its TAE window
        attackTime_ += dt;
        lookAt = target;
        if (attackTime_ >= cfg_->hitLength) attacking_ = false, attackCooldown_ = .3f;
    } else if (following_ || searching_) {
        const Vec goal = following_ ? target : lastSeen_;
        if (following_ && dist <= cfg_->Num(nullptr, "attack_distance_m", 2.57f) && attackCooldown_ <= 0) {
            // GrannyGonnaSmack: facePlayer, then the swing
            const float want = std::atan2(-(target.x - self_.x), -(target.z - self_.z));
            if (std::fabs(Wrap(want - yaw_)) < 25 * Deg) {
                attacking_ = true;
                attackTime_ = 0;
                Request(boss, def, cfg_->hit, true);
                platform::log::Info("ai: {} swings (d {:.2f})", def.id, dist);
            }
            lookAt = target;
        } else if (MoveTo(goal, following_ ? cfg_->Num(nullptr, "stopping_distance_m", 1.47f) : .6f, dt) && searching_) {
            searching_ = false;  // at the last seen point: look round, then patrol
            look_ = Rand(3, 6);
            lookYaw_ = Wrap(yaw_ + Rand(-Pi, Pi));
        }
    } else if (look_ > 0) {
        // "Look": she turns her head and body round the room - the sight cone sweeps (lookYaw_ picked as she stops)
        look_ -= dt;
        const float delta = Wrap(lookYaw_ - yaw_), turn = cfg_->Num(nullptr, "look_turn_deg_s", 70) * Deg * dt;
        if (std::fabs(delta) > 1e-3f) {
            yaw_ = Wrap(yaw_ + std::clamp(delta, -turn, turn));
            game::SetYaw(boss, yaw_);
        }
    } else {
        if (!patrolGoal_) {
            for (int attempt = 0; attempt < 8 && !patrolGoal_; ++attempt) {
                const float a = Rand(0, 2 * Pi), r = Rand(6, 25);
                if (const auto g = mc_path::Ground({self_.x + std::sin(a) * r, self_.y, self_.z + std::cos(a) * r}, 3.f)) {
                    std::vector<game::Vec3> wp;
                    if (mc_path::Find({self_.x, self_.y, self_.z}, *g, 4096, wp)) patrolGoal_ = Vec{g->x, g->y, g->z};
                }
            }
            if (!patrolGoal_) {  // no navmesh here (any map but the Sparring Grounds): a straight walk round her spawn point
                const float a = Rand(0, 2 * Pi), r = Rand(4, cfg_->Num(nullptr, "patrol_radius_m", 14));
                patrolGoal_ = Vec{home_->x + std::sin(a) * r, self_.y, home_->z + std::cos(a) * r};
            }
            patrolCheck_ = self_;
            patrolStuck_ = 0;
        }
        // blocked (a wall, the arena edge): no 0.5 m of progress in 3 s -> look round and pick another point
        if ((patrolStuck_ += dt) > 3.f) {
            const bool stuck = std::hypot(self_.x - patrolCheck_.x, self_.z - patrolCheck_.z) < .5f;
            patrolCheck_ = self_;
            patrolStuck_ = 0;
            if (stuck) patrolGoal_.reset(), look_ = Rand(1.5f, 3), lookYaw_ = Wrap(yaw_ + Rand(-Pi, Pi));
        }
        if (patrolGoal_ && MoveTo(*patrolGoal_, .8f, dt)) {  // a waypoint: she stops and looks round
            patrolGoal_.reset();
            look_ = Rand(2, 5);
            lookYaw_ = Wrap(yaw_ + Rand(-2.4f, 2.4f));
        }
    }

    // NavMeshAgent angular speed toward the path (or the player while swinging)
    const std::optional<Vec> face = steer_ ? steer_ : lookAt;
    if (face) {
        const float dx = face->x - self_.x, dz = face->z - self_.z;
        if (dx * dx + dz * dz > 1e-4f) {
            const float delta = Wrap(std::atan2(-dx, -dz) - yaw_);
            const float turn = cfg_->Num(nullptr, "angular_speed_deg", 300) * Deg * dt;
            yaw_ = Wrap(yaw_ + std::clamp(delta, -turn, turn));
            game::SetYaw(boss, yaw_);
        }
    }
    int clip = cfg_->idle;
    if (attacking_) clip = cfg_->hit;
    else if (steer_) clip = following_ ? cfg_->chase : cfg_->patrol;
    else if (look_ > 0 && !following_) clip = cfg_->look;
    const auto cur = game::CurrentAnimation(boss);
    const AnimDef* a = Anim(def, clip);
    const bool ended = cur && cur->id == clip && cur->length > 0 && cur->time >= cur->length - .05f;
    const bool lost = cur && cur->id != clip && requestedTime_ > .3f;
    Request(boss, def, clip, !attacking_ && ((a && a->loop && ended) || lost));
    Footsteps(boss, def, dt);
    if ((logTimer_ -= dt) <= 0) {
        logTimer_ = 1;
        platform::log::Info("ai: {} sees {} following {} searching {} attacking {} d {:.2f} hunt {:.2f}", def.id, sees_, following_, searching_,
                            attacking_, dist, huntVolume_);
    }
}

std::string GrannyController::Describe() const {
    return std::format("granny sees {} following {} attacking {}", sees_, following_, attacking_);
}

}  // namespace nbl::lab
