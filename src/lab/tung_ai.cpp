#include "lab/tung_ai.hpp"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <filesystem>
#include <format>
#include <fstream>
#include <mutex>
#include <numbers>
#include <imgui.h>
#include "game/camera.hpp"
#include "game/chr.hpp"
#include "lab/arena2d.hpp"
#include "lab/audio.hpp"
#include "lab/mc_path.hpp"
#include "platform/d3d12_overlay.hpp"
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

void TungController::Reset() {
    if (loopVoice_ > 0) audio::StopVoice(loopVoice_);
    if (jumpscared_ && !tung_screen::Active()) arena2d::SetCameraOverride(std::nullopt);
    const auto* cfg = cfg_;
    *this = TungController{};
    cfg_ = cfg;
}

bool TungController::Request(uintptr_t boss, const BossDef& def, int clip, bool restart) {
    if (clip < 0) return false;
    if (clip == requested_ && !restart) return true;
    const AnimDef* a = Anim(def, clip);
    if (!a || a->request < 0 || !game::RequestAnimation(boss, a->request)) return false;
    requested_ = clip;
    requestedTime_ = 0;
    return true;
}

// AIPerception sight (UAISense_Sight with AISenseConfig_Sight's defaults): within SightRadius - LoseSightRadius while
// already seen - and inside PeripheralVisionAngleDegrees of the pawn's forward (eye height ignored)
bool TungController::Sensed(const Vec& p) const {
    const float dx = p.x - self_.x, dz = p.z - self_.z, dy = p.y - self_.y;
    const float d = std::sqrt(dx * dx + dy * dy + dz * dz);
    const float range = sensed_ ? cfg_->Num("sight", "lose_radius_m", 35) : cfg_->Num("sight", "radius_m", 30);
    if (d > range) return false;
    if (d < 1e-3f) return true;
    const float off = std::fabs(Wrap(std::atan2(-dx, -dz) - yaw_)) / Deg;
    return off <= cfg_->Num("sight", "half_angle_deg", 90);
}

// AIController MoveTo / PathFollowingComponent: the navmesh route (lab::mc_path), re-planned when the goal moves 1 m or
// every second; there within the acceptance radius (the capsule counts, as bReachTestIncludesAgentRadius)
bool TungController::MoveTo(const Vec& goal, float accept, float dt) {
    const float there = accept + cfg_->Num(nullptr, "radius", .34f);
    if (std::hypot(goal.x - self_.x, goal.z - self_.z) < there) {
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

void TungController::StartJumpscare(uintptr_t boss, const BossDef& def, const Vec& player) {
    jumpscared_ = true;
    jumpscareTime_ = 0;
    if (loopVoice_ > 0) audio::StopVoice(loopVoice_), loopVoice_ = -1;
    // BP_Player.jumpscare: the player turns to Tung, the camera is levelled at FOV 125 and "tuffy" stands 1.5 m ahead of
    // it, 0.1 m right and 1.2 m below it, facing it. TUNG's view is first person; here the camera sits just in front
    // of the player's chest (the body behind it) and Tung is set that far ahead of it - one warp, under a metre
    float fx = self_.x - player.x, fz = self_.z - player.z;
    const float l = std::hypot(fx, fz);
    if (l > 1e-3f) fx /= l, fz /= l;
    else fx = -std::sin(yaw_), fz = -std::cos(yaw_);
    const auto off = cfg_->rules.at("jumpscare").value("camera_offset_m", std::vector<float>{1.5f, .1f, -1.2f});
    const float ahead = cfg_->Num("jumpscare", "camera_ahead_of_player_m", .3f);
    const float rx = fz, rz = -fx;  // horizontal right of the levelled camera
    const game::Vec3 cam{player.x + fx * ahead, player.y - off[2], player.z + fz * ahead};
    const game::Vec3 at{cam.x + fx * off[0] + rx * off[1], player.y, cam.z + fz * off[0] + rz * off[1]};
    game::SetPosition(boss, at);
    yaw_ = std::atan2(-(cam.x - at.x), -(cam.z - at.z));  // facing the camera
    game::SetYaw(boss, yaw_);
    std::string why;
    if (arena2d::InstallHooks(why))
        arena2d::SetCameraOverride(arena2d::CameraOverride{cam, {fx, 0, fz}, cfg_->Num("jumpscare", "fov_deg", 125) * Deg});
    else platform::log::Warn("ai: {} jumpscare camera unavailable: {}", def.id, why);
    platform::log::Info("ai: {} jumpscare: camera ({:.2f}, {:.2f}, {:.2f}), Tung at ({:.2f}, {:.2f}, {:.2f})", def.id, cam.x, cam.y, cam.z,
                        at.x, at.y, at.z);
    Request(boss, def, cfg_->jumpscare, true);
    tung_screen::Start(*cfg_);
}

void TungController::Tick(float dt, uintptr_t boss, uintptr_t player, const BossDef& def, bool paused) {
    if (!def.tung) return;
    if (cfg_ != def.tung.get()) {
        cfg_ = def.tung.get();
        Reset();
    }
    dt = std::clamp(dt, 0.f, .1f);
    requestedTime_ += dt;
    const auto hp = game::Hp(boss);
    const auto bp = game::Position(boss), pp = game::Position(player);
    if (!hp || !bp || gone_) return;
    self_ = {bp->x, bp->y, bp->z};
    if (!yawKnown_)
        if (const auto y = game::Yaw(boss)) yaw_ = *y, yawKnown_ = true;
    if (!started_) {
        started_ = true;
        wait_ = 0;
        // BP_TUNG's AudioComponent "TUNG": the looping chant, auto-activated at volume 0 (TungTimeline raises it)
        loopVoice_ = audio::PlayVoice(cfg_->Sound("chase_loop"), 0.f, 1.f, true);
        platform::log::Info("ai: {} spawned (TUNG roam / chase / jumpscare)", def.id);
    }
    // the jumpscare: Tung stays where it was staged for the clip, then leaves (TUNG: K2_DestroyActor)
    if (jumpscared_) {
        jumpscareTime_ += dt;
        if (jumpscareTime_ >= std::max(cfg_->Num("jumpscare", "death_screen_at_s", 1.25f), cfg_->jumpscareLength)) {
            gone_ = true;
            game::SetPosition(boss, {bp->x, bp->y - 300.f, bp->z});
            game::SetHp(boss, 0);
        }
        return;
    }
    // the owner's rule: a hit on Tung before he gets you (a killing one too) swaps him for a random boss
    if (def.tungReplaceOnHit && lastHp_ && (*hp)[0] < *lastHp_ && !replace_) {
        replace_ = std::make_pair(game::Vec3{self_.x, self_.y, self_.z}, yaw_);
        if (loopVoice_ > 0) audio::StopVoice(loopVoice_), loopVoice_ = -1;
        platform::log::Info("ai: {} hit ({} -> {}) - replaced by a random boss", def.id, *lastHp_, (*hp)[0]);
        lastHp_ = (*hp)[0];
        return;
    }
    lastHp_ = (*hp)[0];
    if ((*hp)[0] <= 0) {  // killed some other way (the lab's despawn): no swap, the death clip
        if (requested_ != cfg_->death) Request(boss, def, cfg_->death, true);
        if (loopVoice_ > 0) audio::StopVoice(loopVoice_), loopVoice_ = -1;
        return;
    }
    if (paused || !pp) {
        steer_.reset();
        Request(boss, def, cfg_->idle);
        return;
    }
    const auto php = game::Hp(player);
    const bool playerAlive = php && (*php)[0] > 0;
    const Vec target{pp->x, pp->y, pp->z};

    // perception: OnTargetPerceptionUpdated fires on a change of the sight stimulus
    const bool sensed = playerAlive && Sensed(target);
    if (sensed != sensed_) {
        sensed_ = sensed;
        if (sensed) {  // stop timer cleared, Target = player, canRoam? false, MaxWalkSpeed 500, TungTimeline.Play
            stopTimer_.reset();
            if (!target_) platform::log::Info("ai: {} Start Chasing", def.id);
            target_ = true;
            chasing_ = true;
            roamGoal_.reset();
        } else {
            stopTimer_ = cfg_->Num(nullptr, "stop_chasing_after_s", 2.5f);
        }
    }
    if (stopTimer_ && (*stopTimer_ -= dt) <= 0) {  // Stop Chasing: Target none, canRoam? true, speed 333, timeline reverse
        stopTimer_.reset();
        target_ = false;
        chasing_ = false;
        wait_ = 0;
        platform::log::Info("ai: {} Stop Chasing", def.id);
    }
    if (!playerAlive) target_ = chasing_ = false, stopTimer_.reset();
    // TungTimeline (0.5 s, linear 0 -> 1): Play while chasing, Reverse after Stop Chasing
    const float fade = std::max(.01f, cfg_->Num("chase_sound", "fade_s", .5f));
    timeline_ = std::clamp(timeline_ + (chasing_ ? dt : -dt) / fade, 0.f, 1.f);
    if (loopVoice_ > 0) {  // FootstepsAttenuation: full within 1 m, linear to silence 10 m further
        const float d = std::hypot(target.x - self_.x, target.y - self_.y, target.z - self_.z);
        const float inner = cfg_->Num("chase_sound", "inner_radius_m", 1), falloff = std::max(.1f, cfg_->Num("chase_sound", "falloff_m", 10));
        audio::SetVoiceVolume(loopVoice_, timeline_ * std::clamp(1.f - (d - inner) / falloff, 0.f, 1.f));
    }

    // jumpscaros (r 50 cm, half height 125) overlapping the player's capsule
    {
        const float dx = target.x - self_.x, dz = target.z - self_.z;
        const auto& j = cfg_->rules.at("jumpscare_trigger");
        const float reach = j.value("trigger_m", j.value("tung_radius_m", .5f) + j.value("player_radius_m", .2f));
        const float tall = j.value("tung_half_height_m", 1.25f) + j.value("player_half_height_m", .96f);
        // co-op: Tung may chase the friend; that catch (camera, death) belongs to the friend's own game
        if (playerAlive && player == game::MainPlayer() && std::hypot(dx, dz) <= reach && std::fabs(target.y - self_.y) <= tall) {
            platform::log::Info("ai: {} reached the player (d {:.2f}) - jumpscare", def.id, std::hypot(dx, dz));
            StartJumpscare(boss, def, target);
            return;
        }
    }

    // BT_RandomRoam
    steer_.reset();
    if (target_) {
        MoveTo(target, cfg_->Num("chase", "accept_m", .05f), dt);
    } else if (wait_ > 0) {
        wait_ -= dt;
    } else {
        if (!roamGoal_) {  // K2_GetRandomReachablePointInRadius(location, 25 m)
            for (int attempt = 0; attempt < 8 && !roamGoal_; ++attempt) {
                const float a = Rand(0, 2 * Pi), r = cfg_->Num("roam", "radius_m", 25) * std::sqrt(Rand(0, 1));
                if (const auto g = mc_path::Ground({self_.x + std::sin(a) * r, self_.y, self_.z + std::cos(a) * r}, 3.f)) {
                    std::vector<game::Vec3> wp;
                    if (mc_path::Find({self_.x, self_.y, self_.z}, *g, 4096, wp)) roamGoal_ = Vec{g->x, g->y, g->z};
                }
            }
            if (!roamGoal_) wait_ = 1.f;
        }
        if (roamGoal_ && MoveTo(*roamGoal_, cfg_->Num("roam", "accept_m", .05f), dt)) {  // BTTask_Wait 3 +- 2 s
            roamGoal_.reset();
            const float w = cfg_->Num("roam", "wait_s", 3), dev = cfg_->Num("roam", "wait_deviation_s", 2);
            wait_ = std::max(0.f, Rand(w - dev, w + dev));
        }
    }

    // bOrientRotationToMovement at RotationRate 360 deg/s; the BlendSpace clip of the speed in force
    if (steer_) {
        const float dx = steer_->x - self_.x, dz = steer_->z - self_.z;
        if (dx * dx + dz * dz > 1e-4f) {
            const float delta = Wrap(std::atan2(-dx, -dz) - yaw_);
            const float turn = cfg_->Num(nullptr, "turn_rate_deg", 360) * Deg * dt;
            yaw_ = Wrap(yaw_ + std::clamp(delta, -turn, turn));
            game::SetYaw(boss, yaw_);
        }
    }
    const int clip = steer_ ? (chasing_ ? cfg_->chase : cfg_->roam) : cfg_->idle;
    const auto cur = game::CurrentAnimation(boss);
    const AnimDef* a = Anim(def, clip);
    const bool ended = cur && cur->id == clip && cur->length > 0 && cur->time >= cur->length - .05f;
    const bool lost = cur && cur->id != clip && requestedTime_ > .3f;
    Request(boss, def, clip, (a && a->loop && ended) || lost);
    if ((logTimer_ -= dt) <= 0) {
        logTimer_ = 1;
        platform::log::Info("ai: {} sensed {} target {} chasing {} volume {:.2f} d {:.2f}{}", def.id, sensed_, target_, chasing_, timeline_,
                            std::hypot(target.x - self_.x, target.z - self_.z), stopTimer_ ? std::format(" stop in {:.1f}", *stopTimer_) : "");
    }
}

std::string TungController::Describe() const {
    return std::format("tung sensed {} target {} chasing {}{}", sensed_, target_, chasing_, jumpscared_ ? " jumpscare" : "");
}

// ------------------------------------------------------------------------------------------------ jumpscare / WB_DEAD

namespace tung_screen {
namespace {
struct Key { float t = 0, v = 0; };
using Curve = std::vector<Key>;
struct Widget {
    std::wstring texture;
    float anchors[4] = {0, 0, 0, 0}, offsets[4] = {0, 0, 0, 0}, color[4] = {1, 1, 1, 1};
    float opacity = 1, scale = 1, textW = 0, textH = 0;
    bool image = false, autoSize = false, centre = false;
    Curve r, g, b, alpha;  // FadeIn ColorAndOpacity (image) / RenderOpacity (alpha, texts)
};
struct Screen {
    std::vector<Widget> widgets;
    float length = 10;
};
std::mutex g_mutex;
std::wstring g_specPath;
std::optional<Screen> g_screen;  // render thread
std::atomic<double> g_started{-1};  // steady seconds of the death screen's start; < 0 off
std::atomic<double> g_fadeAt{-1};   // steady seconds when FadeIn starts
std::atomic<double> g_closing{-1};  // steady seconds when the player was back (the screen fades out)
// game thread sequence
struct Sequence {
    float t = 0;
    bool impact = false, screen = false, music = false, fade = false, died = false;
    float back = 0;  // seconds the player has been alive again after the death
    std::wstring tackle, mud, punch, heaven;
    float impactAt = 1.2f, screenAt = 1.25f, musicAt = 2.f, fadeAt = 4.f;
};
std::optional<Sequence> g_seq;

constexpr double kCloseFade = .6;  // the angel fades out once the player is back
constexpr float kMaxScreen = 120.f;  // safety: never more than two minutes

double Now() { return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count(); }

Curve ReadCurve(const nlohmann::json& j) {
    Curve c;
    for (const auto& k : j) c.push_back({k.at(0).get<float>(), k.at(1).get<float>()});
    return c;
}

// FMovieSceneFloatChannel with cubic keys and flat (zero) tangents: Hermite = smoothstep between keys, constant outside
float Eval(const Curve& c, float t, float fallback) {
    if (c.empty()) return fallback;
    if (t <= c.front().t) return c.front().v;
    if (t >= c.back().t) return c.back().v;
    for (size_t i = 1; i < c.size(); ++i)
        if (t <= c[i].t) {
            const float s = (t - c[i - 1].t) / std::max(1e-6f, c[i].t - c[i - 1].t);
            return c[i - 1].v + (c[i].v - c[i - 1].v) * s * s * (3 - 2 * s);
        }
    return c.back().v;
}

float LinearToSrgb(float v) {
    v = std::clamp(v, 0.f, 1.f);
    return v <= .0031308f ? v * 12.92f : 1.055f * std::pow(v, 1 / 2.4f) - .055f;
}

std::optional<Screen> LoadScreen(const std::wstring& path, const std::wstring& modRoot) {
    std::ifstream in{std::filesystem::path(path)};
    if (!in) return std::nullopt;
    const auto j = nlohmann::json::parse(in, nullptr, true, true);
    Screen s;
    s.length = j.value("fade_in_length", 10.f);
    const auto& fade = j.at("fade_in");
    for (const auto& w : j.at("widgets")) {
        Widget x;
        const std::string name = w.at("name");
        x.texture = (std::filesystem::path(modRoot) / w.at("texture").get<std::string>()).wstring();
        x.image = !w.contains("text_size");
        for (int i = 0; i < 4; ++i) {
            x.anchors[i] = w.at("anchors").at(i).get<float>();
            x.offsets[i] = w.at("offsets").at(i).get<float>();
            x.color[i] = w.at("color").at(i).get<float>();
        }
        x.opacity = w.value("opacity", 1.f);
        x.scale = w.value("scale", 1.f);
        x.autoSize = w.value("auto_size", false);
        x.centre = w.value("justify", std::string("Left")) == "Center";
        if (!x.image) x.textW = w.at("text_size").at(0).get<float>(), x.textH = w.at("text_size").at(1).get<float>();
        if (fade.contains(name)) {
            const auto& t = fade.at(name);
            if (t.contains("keys")) x.alpha = ReadCurve(t.at("keys"));
            if (t.contains("r")) x.r = ReadCurve(t.at("r")), x.g = ReadCurve(t.at("g")), x.b = ReadCurve(t.at("b"));
        }
        s.widgets.push_back(std::move(x));
    }
    return s;
}
}  // namespace

void Start(const TungConfig& cfg) {
    Sequence q;
    const auto& j = cfg.rules.at("jumpscare");
    const auto& d = cfg.rules.at("death_screen");
    q.impactAt = j.value("impact_at_s", 1.2f);
    q.screenAt = j.value("death_screen_at_s", 1.25f);
    q.musicAt = q.screenAt + d.value("music_at_s", 2.f);
    q.fadeAt = q.screenAt + d.value("fade_in_at_s", 4.f);
    q.tackle = cfg.Sound("tackle"), q.mud = cfg.Sound("mud"), q.punch = cfg.Sound("punch"), q.heaven = cfg.Sound("heaven");
    // t = 0: PlaySound2D body-drop, tungjump (volume 3, from 1.0 s - the WAV starts there)
    audio::PlayVoice(cfg.Sound("body_drop"), 1.f, 1.f, false);
    audio::PlayVoice(cfg.Sound("tungjump"), j.value("tungjump_volume", 3.f), 1.f, false);
    {
        std::lock_guard lock(g_mutex);
        g_specPath = (std::filesystem::path(cfg.modRoot) / cfg.rules.value("death_screen_spec", std::string("tung/death/death_screen.json"))).wstring();
        g_screen.reset();
    }
    g_started = -1;
    g_fadeAt = -1;
    g_seq = std::move(q);
    platform::log::Info("tung: jumpscare");
}

void Tick(float dt) {
    if (!g_seq) return;
    auto& q = *g_seq;
    q.t += std::clamp(dt, 0.f, .1f);
    if (!q.impact && q.t >= q.impactAt) {  // Delay 1.2: tackle, ragdoll, mud splatter, punch - the player dies
        q.impact = true;
        audio::PlayVoice(q.tackle, 1.f, 1.f, false);
        audio::PlayVoice(q.mud, 1.f, 1.f, false);
        audio::PlayVoice(q.punch, 1.f, 1.f, false);
        if (const auto player = game::MainPlayer()) game::SetHp(player, 0);
        platform::log::Info("tung: the player dies");
    }
    if (!q.screen && q.t >= q.screenAt) {  // Delay 0.05: WB_DEAD - the angel covers the screen; the camera is released
        q.screen = true;
        g_started = Now();
        arena2d::SetCameraOverride(std::nullopt);
    }
    if (!q.music && q.t >= q.musicAt) q.music = true, audio::PlayVoice(q.heaven, 1.f, 1.f, false, true);
    if (!q.fade && q.t >= q.fadeAt) q.fade = true, g_fadeAt = Now();
    // the owner's rule: the angel stays over the screen while the player respawns, fading once they are back
    const auto player = game::MainPlayer();
    const auto php = player ? game::Hp(player) : std::nullopt;
    if (q.impact && (!php || (*php)[0] <= 0)) q.died = true, q.back = 0;
    else if (q.died && php && (*php)[0] > 0 && (q.back += std::clamp(dt, 0.f, .1f)) >= .5f && g_closing < 0) g_closing = Now();
    if ((g_closing >= 0 && Now() - g_closing >= kCloseFade) || q.t >= kMaxScreen) Stop();
}

bool Active() { return g_seq.has_value(); }

void Stop() {
    g_seq.reset();
    g_started = -1;
    g_fadeAt = -1;
    g_closing = -1;
    arena2d::SetCameraOverride(std::nullopt);
}

void Draw() {
    const double started = g_started;
    if (started < 0) return;
    std::wstring spec;
    {
        std::lock_guard lock(g_mutex);
        if (!g_screen) {
            const auto mod = std::filesystem::path(g_specPath).parent_path().parent_path().parent_path();
            g_screen = LoadScreen(g_specPath, mod.wstring());
            if (!g_screen) {
                platform::log::Warn("tung: death screen spec missing");
                g_screen = Screen{};
            }
        }
    }
    const Screen& s = *g_screen;
    ImGuiIO& io = ImGui::GetIO();
    ImDrawList* dl = ImGui::GetForegroundDrawList();
    // UMG: the canvas is 1080 units tall at the reference DPI scale (the short side), as wide as the aspect needs
    const float scale = io.DisplaySize.y / 1080.f;
    const float cw = io.DisplaySize.x / scale, ch = 1080.f;
    const double fadeAt = g_fadeAt, closedAt = g_closing;
    const float closing = closedAt < 0 ? 1.f : std::clamp(1.f - float((Now() - closedAt) / kCloseFade), 0.f, 1.f);
    const float t = fadeAt < 0 ? -1.f : float(Now() - fadeAt);  // FadeIn time; before it the widgets' own values
    for (const auto& w : s.widgets) {
        const auto tex = platform::overlay::GetTexture(w.texture);
        if (!tex.id) continue;
        // the angel: full colour over the whole screen from the death on (owner's rule; WB_DEAD starts it black)
        float r = w.image ? 1.f : w.color[0], g = w.image ? 1.f : w.color[1], b = w.image ? 1.f : w.color[2], a = w.color[3], op = w.opacity;
        if (t >= 0) {
            const float tt = std::min(t, s.length);  // PlayAnimation(..., bRestoreState false): the last values hold
            if (!w.image && !w.r.empty()) r = Eval(w.r, tt, r), g = Eval(w.g, tt, g), b = Eval(w.b, tt, b);
            if (!w.alpha.empty()) op = Eval(w.alpha, tt, op);
        }
        float x0, y0, x1, y1;
        if (w.image) {  // stretched over its slot (the whole canvas), render scale about the centre
            x0 = w.anchors[0] * cw + w.offsets[0], y0 = w.anchors[1] * ch + w.offsets[1];
            x1 = w.anchors[2] * cw - w.offsets[2], y1 = w.anchors[3] * ch - w.offsets[3];
            const float mx = (x0 + x1) / 2, my = (y0 + y1) / 2;
            x0 = mx + (x0 - mx) * w.scale, x1 = mx + (x1 - mx) * w.scale, y0 = my + (y0 - my) * w.scale, y1 = my + (y1 - my) * w.scale;
        } else {
            const float px = w.anchors[0] * cw + w.offsets[0], py = w.anchors[1] * ch + w.offsets[1];
            const float boxW = w.autoSize ? w.textW : w.offsets[2];
            x0 = px + (w.centre ? (boxW - w.textW) / 2 : 0.f);
            y0 = py;
            x1 = x0 + w.textW, y1 = y0 + w.textH;
        }
        const ImU32 col = ImGui::ColorConvertFloat4ToU32({LinearToSrgb(r), LinearToSrgb(g), LinearToSrgb(b), std::clamp(a * op * closing, 0.f, 1.f)});
        dl->AddImage(static_cast<ImTextureID>(tex.id), {x0 * scale, y0 * scale}, {x1 * scale, y1 * scale}, {0, 0}, {1, 1}, col);
    }
}
}  // namespace tung_screen

}  // namespace nbl::lab
