#include "lab/ror2_ai.hpp"

#include <algorithm>
#include <climits>
#include <filesystem>
#include <cmath>
#include <format>
#include <map>
#include <fstream>
#include <numbers>
#include <stdexcept>
#include <nlohmann/json.hpp>
#include "game/chr.hpp"
#include "platform/log.hpp"

namespace nbl::lab {
// Brake before contact. A forward attack clip can only travel along its heading, so
// discard the part of the requested speed that would carry it around or past the target.
float GroundChaseSpeed(float speed, float acceleration, float gap, float alignment) {
    const float brakingLimit = std::sqrt(2.f * acceleration * std::max(0.f, gap - .1f));
    return std::min(speed, brakingLimit) * std::clamp(alignment, 0.f, 1.f);
}

namespace {
std::string gTraceDir;
std::map<std::string, std::shared_ptr<std::ofstream>> gTraceFiles;  // one stream per file: controllers never clobber
int gTraceSpawns = 0;
constexpr float Pi = std::numbers::pi_v<float>;
constexpr float kMaxPullStep = .08f;  // metres per frame a pull may move the player (small steps; never a long warp)
float Wrap(float a) { return std::remainder(a, 2 * Pi); }
using V3 = game::Vec3;
V3 Sub(V3 a, V3 b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
V3 Add(V3 a, V3 b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
V3 Mul(V3 a, float k) { return {a.x * k, a.y * k, a.z * k}; }
float Dot(V3 a, V3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
float Len(V3 a) { return std::sqrt(Dot(a, a)); }
V3 Norm(V3 a) { const float l = Len(a); return l > 1e-6f ? Mul(a, 1.f / l) : V3{0, 0, -1}; }
// closest distance between segments p1-q1 and p2-q2 (Ericson, Real-Time Collision Detection 5.1.9)
float SegSegDist(V3 p1, V3 q1, V3 p2, V3 q2) {
    const V3 d1 = Sub(q1, p1), d2 = Sub(q2, p2), r = Sub(p1, p2);
    const float a = Dot(d1, d1), e = Dot(d2, d2), f = Dot(d2, r);
    float s = 0, t = 0;
    if (a <= 1e-8f && e <= 1e-8f) return Len(r);
    if (a <= 1e-8f) t = std::clamp(f / e, 0.f, 1.f);
    else {
        const float c = Dot(d1, r);
        if (e <= 1e-8f) s = std::clamp(-c / a, 0.f, 1.f);
        else {
            const float b = Dot(d1, d2), den = a * e - b * b;
            s = den > 1e-8f ? std::clamp((b * f - c * e) / den, 0.f, 1.f) : 0.f;
            t = (b * s + f) / e;
            if (t < 0) { t = 0; s = std::clamp(-c / a, 0.f, 1.f); }
            else if (t > 1) { t = 1; s = std::clamp((b - c) / a, 0.f, 1.f); }
        }
    }
    return Len(Sub(Add(p1, Mul(d1, s)), Add(p2, Mul(d2, t))));
}
// The player's hurt capsule (Nightreign player: ~0.4 m radius, ~1.75 m tall) as a segment between its sphere centres.
constexpr float kPlayerRadius = .4f, kPlayerHeight = 1.75f;
std::pair<V3, V3> PlayerSegment(V3 feet) { return {{feet.x, feet.y + kPlayerRadius, feet.z}, {feet.x, feet.y + kPlayerHeight - kPlayerRadius, feet.z}}; }
// UnityEngine.Mathf.SmoothDamp (BaseAI aim: Util.SmoothDampQuaternion)
float SmoothDamp(float current, float target, float& velocity, float smoothTime, float maxSpeed, float dt) {
    smoothTime = std::max(.0001f, smoothTime);
    const float omega = 2.f / smoothTime, x = omega * dt, ex = 1.f / (1.f + x + .48f * x * x + .235f * x * x * x);
    float change = current - target;
    const float original = target, maxChange = maxSpeed * smoothTime;
    change = std::clamp(change, -maxChange, maxChange);
    target = current - change;
    const float temp = (velocity + omega * change) * dt;
    velocity = (velocity - omega * temp) * ex;
    float out = target + (change + temp) * ex;
    if ((original - current > 0) == (out > original)) { out = original; velocity = dt > 0 ? (out - original) / dt : 0; }
    return out;
}
// a unit vector turned from a toward b by at most `angle` radians
V3 RotateToward(V3 a, V3 b, float angle) {
    const float c = std::clamp(Dot(a, b), -1.f, 1.f), full = std::acos(c);
    if (full <= angle || full < 1e-5f) return b;
    const V3 ortho = Norm(Sub(b, Mul(a, c)));
    return Norm(Add(Mul(a, std::cos(angle)), Mul(ortho, std::sin(angle))));
}
const AnimDef* Anim(const BossDef& def, int id) {
    const auto it = std::find_if(def.animations.begin(), def.animations.end(), [id](const AnimDef& a) { return a.id == id; });
    return it == def.animations.end() ? nullptr : &*it;
}
Ror2Move ParseMove(const std::string& m) {
    if (m == "stop") return Ror2Move::Stop;
    if (m == "strafe") return Ror2Move::Strafe;
    if (m == "flee") return Ror2Move::Flee;
    return Ror2Move::Chase;
}
vfx::Event ParseVfx(const nlohmann::json& j) {
    vfx::Event e;
    e.t = j.value("t", 0.f);
    e.type = j.at("type").get<std::string>();
    e.fx = j.value("fx", std::string());
    e.ghost = j.value("ghost", std::string());
    e.impact = j.value("impact", std::string());
    e.dummy = j.value("dummy", -1);
    e.duration = j.value("duration", 0.f);
    e.width = j.value("width", 0.f);
    e.speed = j.value("speed", 0.f);
    e.life = j.value("life", 0.f);
    e.spread = j.value("spread", 0.f);
    e.count = j.value("count", 1);
    e.homing = j.value("homing", false);
    e.grow = j.value("grow", false);
    e.aim = j.value("aim", false);
    e.atTarget = j.value("at_target", false);
    e.world = j.value("world", false);
    if (const auto m = j.find("motion"); m != j.end() && m->is_object()) {
        e.motion.set = true;
        e.motion.speed = m->value("speed", 0.f); e.motion.life = m->value("life", 0.f);
        e.motion.homing = m->value("homing", 0.f); e.motion.homingX = m->value("homing_x", 0.f);
        e.motion.stop = m->value("stop", 0.f); e.motion.count = m->value("count", 1); e.motion.spread = m->value("spread", 0.f);
        e.motion.blast = m->value("blast", 0.f);
        e.motion.ground = m->value("ground", false); e.motion.atTarget = m->value("at_target", false); e.motion.still = m->value("still", false);
    }
    return e;
}
}  // namespace

namespace {
Ror2FxHooks g_fx;
// The scene probe can confirm intervening terrain, not unseen walls. Missing samples are open.
bool TerrainCover(V3 from, V3 to) {
    if (!g_fx.ground) return false;
    const V3 delta = Sub(to, from);
    const int samples = std::clamp(int(Len(delta)), 2, 16);
    for (int i = 1; i < samples; ++i) {
        const auto p = Add(from, Mul(delta, float(i) / samples));
        if (auto y = g_fx.ground(p.x, p.y + 6.f, p.z, 6.f); y && *y > p.y + .15f) return true;
    }
    return false;
}
// RoR2 EffectManager: an effect prefab's own sounds (EffectComponent.soundName / AkEvents) play where it spawns.
// fx key -> effect -> Wwise events (ror2.json fx_sounds), played through every spawn of that effect.
std::map<std::string, std::map<std::string, std::vector<std::string>>> g_fxSounds;
int (*g_spawnRaw)(const std::string&, const std::string&, game::Vec3, float, float, float, float) = nullptr;
int SpawnWithSound(const std::string& key, const std::string& effect, game::Vec3 at, float yaw, float pitch, float scale, float effectScale) {
    const int h = g_spawnRaw ? g_spawnRaw(key, effect, at, yaw, pitch, scale, effectScale) : 0;
    if (h && g_fx.sound)
        if (const auto k = g_fxSounds.find(key); k != g_fxSounds.end())
            if (const auto e = k->second.find(effect); e != k->second.end())
                for (const auto& ev : e->second) g_fx.sound(ev);
    return h;
}
Ror2MotorHooks g_motor;
// The source motor feeds the verified Havok proxy hook (arena2d, pass-through for every other body).
bool MotorHooks() {
    static int state = 0;
    if (!g_motor.install || !g_motor.setVelocity) return false;
    if (state == 0) {
        std::string why;
        state = g_motor.install(why) ? 1 : -1;
        if (state < 0) platform::log::Warn("ai: RoR2 character motor unavailable ({}); bodies keep root-motion locomotion", why);
    }
    return state > 0;
}
}  // namespace

std::shared_ptr<const Ror2Config> LoadRor2(const std::string& path, const std::vector<AnimDef>& animations, const std::string& fxKey) {
    std::ifstream input(path);
    if (!input) throw std::runtime_error("missing " + path);
    const auto j = nlohmann::json::parse(input, nullptr, true, true);
    auto c = std::make_shared<Ror2Config>();
    c->raid = j.value("daybreak_raid", false);
    c->phaseHealth = j.value("phase_health", false);
    c->sweepEnd = j.value("sweep_end", -1);
    c->stealItems = j.value("steal_items", false);
    {
        std::string folder = std::filesystem::path(path).parent_path().filename().string();
        for (auto& ch : folder) ch = char(std::tolower(static_cast<unsigned char>(ch)));
        c->fxKey = fxKey.empty() ? folder : fxKey;
        const auto fxSounds = j.value("fx_sounds", nlohmann::json::object());  // named: items() of a temporary dangles
        for (const auto& [fx, evs] : fxSounds.items())
            if (evs.is_array()) g_fxSounds[c->fxKey][fx] = evs.get<std::vector<std::string>>();
        if (const auto it = j.find("scale"); it != j.end() && it->is_object()) {
            c->fxScale = it->value("body", 1.f);
            c->fxWorldScale = it->value("world", 1.f);
        }
    }
    auto clip = [&](const nlohmann::json& v) {
        const int id = v.is_number_integer() ? v.get<int>() : -1;
        if (id >= 0 && std::none_of(animations.begin(), animations.end(), [id](const AnimDef& a) { return a.id == id && a.request >= 0; }))
            throw std::runtime_error("RoR2 controller references unrequestable animation " + std::to_string(id));
        return id;
    };
    if (std::ifstream vin(std::filesystem::path(path).parent_path() / "vfx.json"); vin) {
        try {
            const auto vj = nlohmann::json::parse(vin);
            auto tr = std::make_shared<Ror2Tracks>();
            const auto dummies = vj.value("dummies", nlohmann::json::object());
            for (const auto& [clipId, ds] : dummies.items())
                for (const auto& [d, t] : ds.items()) {
                    Ror2Tracks::Track track;
                    track.dt = std::max(1e-3f, t.value("dt", .1f));
                    for (const auto& q : t.at("p")) {
                        // NaN samples (degenerate bone scale) serialize as null: hold the previous point
                        if (q.size() < 3 || !q[0].is_number() || !q[1].is_number() || !q[2].is_number()) {
                            track.p.push_back(track.p.empty() ? game::Vec3{0, 1, 0} : track.p.back());
                            continue;
                        }
                        track.p.push_back({q[0].get<float>(), q[1].get<float>(), q[2].get<float>()});
                    }
                    tr->clips[std::stoi(clipId)][std::stoi(d)] = std::move(track);
                }
            const auto rest = vj.value("rest", nlohmann::json::object());  // a named copy: items() of a temporary dangles
            for (const auto& [d, q] : rest.items())
                if (q.size() >= 3 && q[0].is_number() && q[1].is_number() && q[2].is_number())
                    tr->rest[std::stoi(d)] = {q[0].get<float>(), q[1].get<float>(), q[2].get<float>()};
            c->tracks = std::move(tr);
        } catch (const std::exception& e) {
            platform::log::Warn("ai: {} vfx.json dummy tracks unreadable: {}", path, e.what());
        }
    }
    if (!j.value("root_motion", false))
        throw std::runtime_error("ror2.json predates root-motion locomotion: rebuild with tools/ror2/build_ror2_enemy.py");
    c->moveSpeed = j.at("move_speed"); c->sprint = j.value("sprint", 1.45f); c->turnSpeed = std::max(0.f, j.value("turn_speed", 360.f));
    for (const auto& tj : j.value("turns", nlohmann::json::array())) {
        Ror2Turn t{clip(tj.value("clip", nlohmann::json(-1))), tj.value("angle", 0.f) * Pi / 180, tj.value("duration", 0.f), tj.value("dt", 1.f / 30), {}};
        for (const auto& y : tj.value("yaw", nlohmann::json::array())) t.yaw.push_back(y.get<float>());
        if (t.clip >= 0 && t.yaw.size() >= 2 && t.duration > .05f) c->turns.push_back(std::move(t));
    }
    if (c->turns.empty() && c->turnSpeed <= 0) c->turnSpeed = 360;
    c->stop = clip(j.value("stop", nlohmann::json(-1)));
    c->radius = j.value("radius", .5f); c->hurtFraction = j.value("hurt_fraction", .15f); c->targetRadius = j.value("target_radius", .4f);
    c->alwaysMove = j.value("always_move", false);
    c->flyer = j.value("flyer", false);
    c->swimmer = j.value("swimmer", false);
    c->aimFullYaw = j.value("aim_full_yaw", false);
    for (const auto& b : j.value("body_fx", nlohmann::json::array()))
        if (b.is_object() && !b.value("fx", std::string()).empty()) c->bodyFx.push_back({b.value("fx", std::string()), b.value("dummy", -1)});
    if (const auto it = j.find("strider_legs"); it != j.end() && it->is_object()) {
        const auto v3 = [](const nlohmann::json& a) { return a.is_array() && a.size() == 3 ? V3{a[0].get<float>(), a[1].get<float>(), a[2].get<float>()} : V3{}; };
        const auto arr = [&](const nlohmann::json& o, const char* k) { return v3(o.value(k, nlohmann::json::array())); };
        Ror2StriderLegs L;
        L.socket = it->value("socket", -1);
        L.socketVel = arr(*it, "socket_vel");
        for (const auto& f : it->value("feet", nlohmann::json::array()))
            L.feet.push_back({f.value("reference", -1), arr(f, "mid"), arr(f, "mid_vel"), arr(f, "end"), arr(f, "end_vel")});
        if (const auto ln = it->find("line"); ln != it->end() && ln->is_object()) {
            L.positions = std::clamp(ln->value("positions", 16), 2, 64);
            L.width = ln->value("width", 1.f);
        }
        L.stability = std::max(.05f, it->value("stability_radius", 3.f));
        L.replantDuration = std::max(.01f, it->value("replant_duration", .5f));
        L.replantHeight = it->value("replant_height", 1.f);
        L.overstep = it->value("overstep", 1.5f);
        L.footDamp = std::max(.0001f, it->value("foot_damp", .1f));
        L.raycastFrequency = std::max(.01f, it->value("raycast_frequency", 2.f));
        L.maxReplanting = it->value("max_replanting", 9999);
        for (const auto& k : it->value("lerp", nlohmann::json::array())) L.lerp.push_back(k.get<float>());
        if (L.socket >= 0 && !L.feet.empty()) c->legs = std::move(L);
    }
    c->motor = j.value("motor", false) && !c->alwaysMove;
    c->acceleration = std::max(.1f, j.value("acceleration", c->moveSpeed * 30.f / 7.f));
    if (const auto it = j.find("aim"); it != j.end() && it->is_object()) {
        c->aimDamp = std::max(.001f, it->value("damp", .2f));
        c->aimMaxSpeed = std::max(1.f, it->value("max_speed", 360.f));
    }
    c->reach = std::max(c->radius, j.value("reach", c->radius));
    c->idle = clip(j.at("idle")); c->death = clip(j.value("death", nlohmann::json(-1)));
    c->spawn = clip(j.value("spawn", nlohmann::json(-1))); c->hurt = clip(j.value("hurt", nlohmann::json(-1)));
    auto locoSet = [&](const nlohmann::json& l) {
        Ror2LocoSet set{l.value("scale", 1.f), l.value("sprint", false)};
        set.forward = clip(l.value("forward", nlohmann::json(-1)));
        set.back = clip(l.value("back", nlohmann::json(-1)));
        set.left = clip(l.value("left", nlohmann::json(-1)));
        set.right = clip(l.value("right", nlohmann::json(-1)));
        return set;
    };
    c->loco = locoSet(j.at("loco"));
    for (const auto& l : j.value("loco_sets", nlohmann::json::array())) c->locoSets.push_back(locoSet(l));
    std::map<std::string, int> skillIndex;
    for (const auto& [name, sj] : j.at("skills").items()) {
        Ror2Skill skill{name, sj.value("cooldown", 0.f), std::max(1, sj.value("stock", 1)), {}};
        skill.rechargeOnExit = sj.value("recharge_on_exit", false);
        for (const auto& st : sj.at("steps")) {
            Ror2Step step;
            step.state = st.value("state", std::string());
            step.clip = clip(st.value("clip", nlohmann::json(-1)));
            if (st.contains("move_clips"))
                for (size_t k = 0; k < 4 && k < st["move_clips"].size(); ++k) step.moveClips[k] = clip(st["move_clips"][k]);
            else
                step.moveClips[0] = clip(st.value("move_clip", nlohmann::json(-1)));  // gesture over the run: forward only
            step.interruptAfter = st.value("interrupt_after", 1e9f);
            step.duration = std::max(0.05f, st.at("duration").get<float>());
            step.root = st.value("root", false);
            step.track = st.value("track", step.duration);
            for (const auto& e : st.value("effects", nlohmann::json::array())) {
                Ror2Effect fx{e.at("kind").get<std::string>(), e.value("id", std::string()), e.value("at", 0.f), e.value("until", 0.f),
                              e.value("distance", 3.f), e.value("strength", 6.f), e.value("amount", 0.f), e.value("count", 1),
                              e.value("range", 60.f), e.value("radius", 0.f)};
                if (fx.kind != "teleport" && fx.kind != "summon" && fx.kind != "pull" && fx.kind != "heal" && fx.kind != "spin" && fx.kind != "return_home" && fx.kind != "tether")
                    throw std::runtime_error("unknown RoR2 step effect " + fx.kind);
                step.effects.push_back(std::move(fx));
            }
            for (const auto& hj : st.value("hits", nlohmann::json::array())) {
                Ror2Hit h;
                const std::string kind = hj.value("kind", std::string("melee"));
                h.kind = kind == "blast" ? Ror2Hit::Kind::Blast : kind == "beam" ? Ror2Hit::Kind::Beam : kind == "hitscan" ? Ror2Hit::Kind::Hitscan
                       : kind == "projectile" ? Ror2Hit::Kind::Projectile : Ror2Hit::Kind::Melee;
                h.t = hj.value("t", 0.f);
                h.end = std::max(h.t + .02f, hj.value("end", h.t + .05f));
                h.strike = hj.value("strike", std::string());
                for (const auto& b : hj.value("boxes", nlohmann::json::array())) h.boxes.push_back({b.value("a", -1), b.value("b", -1), b.value("r", .5f)});
                h.dummy = hj.value("dummy", -1); h.dummy2 = hj.value("dummy2", -1);
                const float r = hj.value("radius", 0.f);
                if (h.kind == Ror2Hit::Kind::Projectile || h.kind == Ror2Hit::Kind::Hitscan) h.projRadius = r; else h.radius = r > 0 ? r : 1.f;
                h.atTarget = hj.value("at_target", false);
                h.covered = hj.value("terrain_cover", false);
                h.tethered = hj.value("tethered", false);
                h.speedStep = hj.value("speed_step", 0.f);
                h.poolLife = hj.value("pool_life", 0.f); h.poolRadius = hj.value("pool_radius", 3.f);
                h.poolInterval = std::max(.05f, hj.value("pool_interval", 2.5f)); h.poolGhost = hj.value("pool_ghost", std::string());
                h.poolStrike = hj.value("pool_strike", std::string());
                h.safeRadius = hj.value("safe_radius", 0.f);
                h.radial = hj.value("radial", false);
                h.yawOffset = hj.value("yaw_offset", 0.f);
                h.pitchOffset = hj.value("pitch_offset", 0.f);
                h.sweepDegrees = hj.value("sweep_degrees", 0.f);
                h.dropRadius = hj.value("drop_radius", 0.f);
                h.dropAngle = hj.value("drop_angle", 0.f);
                h.cone = hj.value("cone", 0.f);
                h.speed = hj.value("speed", 40.f); h.life = hj.value("life", 5.f); h.homing = hj.value("homing", 0.f);
                h.blast = hj.value("blast", 0.f); h.spread = hj.value("spread", 0.f); h.range = hj.value("range", 80.f);
                h.gravity = hj.value("gravity", 0.f); h.count = std::max(1, hj.value("count", 1)); h.falloff = hj.value("falloff", 0);
                h.interval = hj.value("interval", 0.f);
                h.ground = hj.value("ground", false); h.fuse = hj.value("fuse", 0.f); h.lob = hj.value("lob", 0.f);
                h.sunLife = hj.value("sun_life", 0.f); h.sunRadius = hj.value("sun_radius", 0.f); h.sunInterval = std::max(.05f, hj.value("sun_interval", 1.f));
                h.single = hj.value("single", false);
                h.ghost = hj.value("ghost", std::string()); h.impact = hj.value("impact", std::string());
                h.hitFx = hj.value("hit_fx", std::string()); h.fx = hj.value("fx", std::string());
                h.sound = hj.value("sound", std::string());
                step.hits.push_back(std::move(h));
            }
            if (!step.hits.empty()) c->sourceAttacks = true;
            for (const auto& v : st.value("vfx", nlohmann::json::array())) {
                if (!v.value("native", false)) step.vfx.push_back(ParseVfx(v));  // native: a TAE / bullet FXR draws it in the scene
                step.sourceFx.push_back(ParseVfx(v));
            }
            skill.steps.push_back(std::move(step));
        }
        if (skill.steps.empty()) throw std::runtime_error("RoR2 skill " + name + " has no steps");
        skillIndex[name] = static_cast<int>(c->skills.size());
        c->skills.push_back(std::move(skill));
    }
    std::vector<std::string> nextNames;
    for (const auto& dj : j.at("drivers")) {
        Ror2Driver d;
        d.name = dj.value("name", std::string());
        d.firstPhase = std::max(1, dj.value("first_phase", 1));
        const std::string skill = dj.value("skill", std::string());
        if (!skill.empty()) {
            if (!skillIndex.contains(skill)) continue;  // the skill was dropped (no requestable clip): RoR2 skips such drivers too
            d.skill = skillIndex.at(skill);
        }
        d.minDistance = dj.value("min_gap", dj.value("min", 0.f)); d.maxDistance = dj.value("max_gap", dj.value("max", 1e9f));
        d.abstain = dj.value("abstain", false); d.aimConfirm = dj.value("aim_confirm", false);
        d.needsSight = dj.value("los", false); d.fireNeedsSight = dj.value("fire_los", false);
        d.minHp = dj.value("min_hp", -1.f); d.maxHp = dj.value("max_hp", 2.f);
        d.requireReady = dj.value("ready", true); d.sprint = dj.value("sprint", false); d.noRepeat = dj.value("no_repeat", false);
        d.move = ParseMove(dj.value("move", std::string("chase")));
        d.moveScale = dj.value("move_scale", 1.f); d.hold = dj.value("hold", -1.f); d.maxTimes = dj.value("max_times", -1);
        c->drivers.push_back(d);
        nextNames.push_back(dj.value("next", std::string()));
    }
    for (const auto& d : c->drivers)
        if (d.skill >= 0 && d.move == Ror2Move::Chase && d.maxDistance < 1e8f) c->closeBand = std::min(c->closeBand, d.maxDistance);
    for (size_t i = 0; i < c->drivers.size(); ++i)
        if (!nextNames[i].empty())
            for (size_t k = 0; k < c->drivers.size(); ++k)
                if (c->drivers[k].name == nextNames[i]) c->drivers[i].next = int(k);
    for (const auto& tj : j.value("transitions", nlohmann::json::array())) {
        Ror2Config::Transition t{tj.at("below_hp"), {}};
        for (const auto& id : tj.at("clips")) if (const int k = clip(id); k >= 0) t.clips.push_back(k);
        c->transitions.push_back(std::move(t));
    }
    std::sort(c->transitions.begin(), c->transitions.end(), [](const auto& a, const auto& b) { return a.belowHp > b.belowHp; });
    if (c->drivers.empty()) throw std::runtime_error("RoR2 controller has no drivers");
    if (!std::isfinite(c->moveSpeed) || c->moveSpeed < 0 || c->moveSpeed > 30) throw std::runtime_error("invalid RoR2 move speed");
    return c;
}

void Ror2Controller::Release() {
    if (motorOn_ && motorChr_ && g_motor.setVelocity) g_motor.setVelocity(motorChr_, std::nullopt);
    motorOn_ = false;
    velX_ = velZ_ = 0;
    motorPos_.reset();
}

void Ror2Controller::Reset() {
    Release();
    stolen_.reset();
    home_.reset();
    attemptedSteal_ = false;
    forced_.clear();
    // RoR2 effects / shots of the previous body: left running they kept flying and striking under the next spawn's
    // name and attached effects followed the new body's dummy ids (owner 2026-11-19 log: the False Son's lunar spikes
    // "hit" as the Grandparent; particles in the wrong place)
    if (g_fx.kill) {
        for (const auto& a : attached_) if (a.handle) g_fx.kill(a.handle);
        for (const auto& b : beams_) if (b.handle) g_fx.kill(b.handle);
        for (const auto& s : shots_) if (s.handle) g_fx.kill(s.handle);
        for (const auto& f : legFeet_) if (f.handle) g_fx.kill(f.handle);
        for (int h : bodyFxHandles_) if (h) g_fx.kill(h);
        if (tetherLine_) g_fx.kill(tetherLine_);
    }
    tetherLine_ = 0; tetherHeld_ = false; tetherHeal_ = 0;
    legFeet_.clear();
    bodyFxHandles_.clear();
    attached_.clear(); beams_.clear(); shots_.clear(); summons_.clear();
    aimDir_.reset(); aimVel_ = 0; currentConfig_ = nullptr;
    motorChr_ = 0; aimTimer_ = 0; obstructed_ = 0; locoDir_ = 0; yawVel_ = 0; stepDir_ = -1; stepLocksMotor_ = false;
    turn_ = nullptr; turnTime_ = turnBase_ = 0; movingFor_ = stopLeft_ = 0;
    strafeSign_ = -1;  // EntityStates.AI.Walker.Combat: Random.Range(0, 1) is always 0 -> strafeDirection -1
    driver_ = lastDriver_ = -1; driverTimer_ = 0; timesSelected_.clear();
    sight_ = true; sightTimer_ = blockedFor_ = 0;
    stock_.clear(); recharge_.clear(); skill_ = step_ = -1; stepTime_ = 0;
    requested_ = -1; requestedTime_ = 0; facing_.reset(); lastHp_.reset(); chaseHold_ = false; tracePos_.reset();
    traceSpawn_ = 0;  // the next tick starts a new numbered spawn in the trace
    hurtWindow_ = hurtDamage_ = reactionLeft_ = 0; queue_.clear(); transition_ = 0;
    deathRequested_ = started_ = dissolved_ = shuffle_ = false; firstStrike_ = 1e9f; last_.clear();
}

void Ror2Controller::Intro(const std::vector<int>& clips) { queue_.assign(clips.begin(), clips.end()); }

// RoR2 effects on RoR2's own particle system (lab/ror2_fx): flashes at their muzzle/child locator,
// attached effects follow it, projectile ghosts fly the projectile's speed and life and burst into
// their impact effect. Characters without an installed effect world keep the FXR path.
void SetRor2FxHooks(const Ror2FxHooks& hooks) {
    g_fx = hooks;
    g_spawnRaw = hooks.spawn;
    if (hooks.spawn) g_fx.spawn = &SpawnWithSound;
}
void SetRor2MotorHooks(const Ror2MotorHooks& hooks) { g_motor = hooks; }
// One-shot effects (muzzle flashes, impacts, blasts): RoR2's states / EffectManager end them (EntityState.Destroy of the
// muzzle VFX, DestroyOnTimer). Looping flash prefabs (ClayMinigunVFX, loop=true) otherwise float for the 20 s cap
// (owner 2026-12-14: Clay Templar "particles don't disappear"): stop their emitters after kTimedFxLife, live particles finish.
namespace { constexpr float kTimedFxLife = 1.0f; std::vector<std::pair<int, float>> g_timedFx; }
static int SpawnTimed(const std::string& key, const std::string& effect, game::Vec3 at, float yaw, float pitch, float scale, float effectScale) {
    const int h = g_fx.spawn ? g_fx.spawn(key, effect, at, yaw, pitch, scale, effectScale) : 0;
    if (h) g_timedFx.push_back({h, kTimedFxLife});
    return h;
}


void Ror2Controller::SpawnSourceFx(const vfx::Event& e, uintptr_t boss, uintptr_t player, const Ror2Config& c) {
    if (!g_fx.dummy || !g_fx.has || !g_fx.spawn || !g_fx.move || !g_fx.stop || !g_fx.kill) return;
    const auto at = Dummy(boss, e.dummy);
    const auto yaw = game::Yaw(boss);
    if (!at || !yaw) return;
    const float scale = e.world || e.type == "projectile" ? c.fxWorldScale : c.fxScale;  // ror2.json scale.world / .body
    if (e.type == "projectile") {
        const std::string& ghost = !e.ghost.empty() ? e.ghost : e.fx;
        const auto pp = game::Position(player);
        const auto& mo = e.motion;
        const float speed = mo.set ? mo.speed : (e.speed > 0 ? e.speed : 40.f);
        const float life = mo.set && mo.life > 0 ? mo.life : (e.life > 0 ? e.life : 5.f);
        const int count = std::max(1, mo.set ? mo.count : e.count);
        const float spread = mo.set ? mo.spread : e.spread;
        game::Vec3 origin = *at;
        if (mo.atTarget && pp) origin = {pp->x, pp->y, pp->z};  // born at the target's feet (fused eruption)
        game::Vec3 dir{-std::sin(*yaw), 0, -std::cos(*yaw)};
        if (pp && !mo.atTarget) {  // the native bullet's target search aims it at the player (chest height)
            const game::Vec3 d{pp->x - at->x, mo.ground ? 0.f : pp->y + 1.1f - at->y, pp->z - at->z};
            const float l = std::sqrt(d.x * d.x + d.y * d.y + d.z * d.z);
            if (l > .01f) dir = {d.x / l, d.y / l, d.z / l};
        }
        if (mo.ground && pp) origin.y = std::min(origin.y, pp->y + .1f);  // ground waves run along the floor
        for (int k = 0; k < count; ++k) {
            game::Vec3 d = dir;
            if (spread > 0 && count > 1) {  // fan: shootAngleInterval steps of yaw around the aim
                const float a = (float(k) / float(count - 1) - .5f) * spread * Pi / 180.f;
                d = {dir.x * std::cos(a) - dir.z * std::sin(a), dir.y, dir.x * std::sin(a) + dir.z * std::cos(a)};
            }
            const float yawD = std::atan2(-d.x, -d.z), pitch = std::asin(std::clamp(d.y, -1.f, 1.f));
            const int h = g_fx.has(c.fxKey, ghost) ? g_fx.spawn(c.fxKey, ghost, origin, yawD, pitch, scale, 1.f) : 0;
            const float v = mo.still ? 0.f : speed;
            shots_.push_back({h, origin, {d.x * v, d.y * v, d.z * v}, life, e.impact, mo.set ? mo.homing : (e.homing ? 360.f : 0.f),
                              mo.set ? mo.homingX : 0.f, mo.set ? mo.stop : 0.f, mo.ground, mo.set ? mo.blast : 0.f});
        }
        return;
    }
    if (e.fx.empty() || !g_fx.has(c.fxKey, e.fx)) return;
    const auto pp = game::Position(player);
    const game::Vec3 chest = pp ? game::Vec3{pp->x, pp->y + 1.1f, pp->z} : game::Vec3{at->x - std::sin(*yaw) * 30, at->y, at->z - std::cos(*yaw) * 30};
    if (e.type == "tracer" && g_fx.spawnTracer) {  // BulletAttack tracer: muzzle -> the aim's hit point, impact there
        g_fx.spawnTracer(c.fxKey, e.fx, *at, chest, scale);
        if (!e.impact.empty() && g_fx.has(c.fxKey, e.impact)) SpawnTimed(c.fxKey, e.impact, chest, *yaw, 0, scale, 1.f);
        return;
    }
    if (e.type == "beam" && g_fx.setLine) {  // charge laser: the LineRenderer from the muzzle along the aim (ChargeLaser.Update)
        const int h = g_fx.spawn(c.fxKey, e.fx, *at, *yaw, 0, scale, 1.f);
        if (h) {
            g_fx.setLine(h, *at, chest, 0);
            beams_.push_back({h, e.dummy, 0, e.duration > 0 ? e.duration : 1.f, e.grow});
        }
        return;
    }
    game::Vec3 where = *at;
    if (e.type == "blast" && e.atTarget && pp) where = *pp;
    const int h = e.type == "attach" ? g_fx.spawn(c.fxKey, e.fx, where, *yaw, 0, scale, 1.f) : SpawnTimed(c.fxKey, e.fx, where, *yaw, 0, scale, 1.f);
    if (h && e.type == "attach") attached_.push_back({h, e.dummy, e.duration > 0 ? e.duration : 1.f, e.aim,
        e.fx == "VoidRaidCrabSpinBeamVFX" ? c.sweepEnd : -1,
        // The source states destroy these in OnExit. Stopping only ends the particles: solid meshes (Voidling's beam,
        // warning areas) stood in the arena for up to 20 s more. One-shot flashes and blasts still run out by themselves.
        e.fx.find("Charge") != std::string::npos || e.fx.find("SpinBeam") != std::string::npos || e.fx.find("Indicator") != std::string::npos || e.fx.find("Stream") != std::string::npos || e.fx == "FlamebreathEffect"});
}

static V3 AimPoint(const std::optional<V3>& aimDir, V3 bodyPos, V3 chest);

// A hazard left on the ground by an impact. Without a lasting effect of its own it shows the impact effect at every tick,
// so it is never invisible.
void Ror2Controller::LeavePool(const Ror2Hit& h, V3 at, float yaw, float floor, std::vector<SourceShot>& out, const Ror2Config& c) {
    SourceShot pool;
    pool.pos = {at.x, floor, at.z};
    if (g_fx.ground)
        if (const auto y = g_fx.ground(at.x, floor + 2.f, at.z, 4.f)) pool.pos.y = *y;
    pool.left = h.poolLife;
    pool.strike = h.strike;
    pool.hit = h;
    if (!h.poolStrike.empty()) pool.strike = pool.hit.strike = h.poolStrike;
    pool.blast = h.poolRadius;
    pool.repeat = pool.nextHit = h.poolInterval;
    if (!h.poolGhost.empty() && g_fx.has && g_fx.spawn && g_fx.has(c.fxKey, h.poolGhost))
        pool.handle = g_fx.spawn(c.fxKey, h.poolGhost, pool.pos, yaw, 0, c.fxWorldScale, 1.f);
    else
        pool.impact = h.impact;
    out.push_back(std::move(pool));
}

// The tar rope hangs a little between the pot and the held target, drawn with the body's own leg line.
void Ror2Controller::UpdateTetherLine(uintptr_t boss, uintptr_t player, const Ror2Config& c) {
    static const std::string kLine = "StriderLeg";
    const auto bp = game::Position(boss), pp = game::Position(player);
    if (!tetherHeld_ || !bp || !pp || !g_fx.setLinePoints || !g_fx.has || !g_fx.spawn || !g_fx.has(c.fxKey, kLine)) {
        if (tetherLine_ && g_fx.kill) g_fx.kill(tetherLine_);
        tetherLine_ = 0;
        return;
    }
    const V3 from = Dummy(boss, 105).value_or(V3{bp->x, bp->y + 2.f, bp->z}), to{pp->x, pp->y + 1.1f, pp->z};
    if (!tetherLine_) tetherLine_ = g_fx.spawn(c.fxKey, kLine, from, 0, 0, 1.f, 1.f);
    constexpr int kPoints = 12;
    const float sag = std::min(1.2f, Len(Sub(to, from)) * .08f);
    std::vector<V3> points;
    for (int i = 0; i <= kPoints; ++i) {
        const float u = float(i) / kPoints;
        V3 p = Add(from, Mul(Sub(to, from), u));
        p.y -= sag * 4.f * u * (1.f - u);
        points.push_back(p);
    }
    if (tetherLine_) g_fx.setLinePoints(tetherLine_, points, .22f);
}

void Ror2Controller::UpdateSourceFx(float dt, uintptr_t boss, uintptr_t player, const Ror2Config& c) {
    if (!g_fx.dummy || !g_fx.move || !g_fx.stop || !g_fx.kill) return;
    for (auto it = g_timedFx.begin(); it != g_timedFx.end();) {
        if ((it->second -= dt) <= 0) { if (g_fx.stop) g_fx.stop(it->first); it = g_timedFx.erase(it); } else ++it;
    }
    for (auto it = attached_.begin(); it != attached_.end();) {
        it->left -= dt;
        const auto at = Dummy(boss, it->dummy);
        const auto yaw = game::Yaw(boss);
        if (at && yaw) {
            float y = *yaw, pitch = 0;
            if (it->aim) {  // Flamebreath.UpdateFlamethrowerEffect: forward = aimRay.direction (muzzle -> the aim point)
                const auto bp = game::Position(boss), pq = game::Position(player);
                const V3 d = bp && pq ? Sub(AimPoint(aimDir_, {bp->x, bp->y, bp->z}, {pq->x, pq->y + 1.1f, pq->z}), *at) : V3{};
                const float l = std::sqrt(Dot(d, d));
                if (l > .05f) { y = std::atan2(-d.x, -d.z); pitch = std::asin(std::clamp(d.y / l, -1.f, 1.f)); }
            }
            if (it->end >= 0) {
                if (const auto end = Dummy(boss, it->end)) {
                    const V3 d = Norm(Sub(*end, *at));
                    y = std::atan2(-d.x, -d.z);
                    pitch = std::asin(std::clamp(d.y, -1.f, 1.f));
                    if (g_fx.setLine) g_fx.setLine(it->handle, *at, *end, 16.f * c.fxScale);
                }
            }
            g_fx.move(it->handle, *at, y, pitch);
        }
        if (it->left <= 0) { it->destroy ? g_fx.kill(it->handle) : g_fx.stop(it->handle); it = attached_.erase(it); }
        else ++it;
    }
    const auto pp = game::Position(player);
    for (auto it = beams_.begin(); it != beams_.end();) {  // EntityStates.GolemMonster.ChargeLaser.Update
        it->age += dt;
        const auto at = Dummy(boss, it->dummy);
        if (at && pp && g_fx.setLine) {
            const float laserMaxWidth = .2f * c.fxWorldScale;
            float w;
            if (!it->grow) w = laserMaxWidth;
            else if (it->duration - it->age > .5f) w = it->age / it->duration * laserMaxWidth;
            else {  // last half second: flicker at 30 Hz
                it->flash -= dt;
                if (it->flash <= 0) { it->on = !it->on; it->flash = 1.f / 30.f; }
                w = it->on ? laserMaxWidth : 0.f;
            }
            const game::Vec3 chest{pp->x, pp->y + 1.1f, pp->z};
            const game::Vec3 d{chest.x - at->x, chest.y - at->y, chest.z - at->z};
            const float l = std::max(.01f, std::sqrt(d.x * d.x + d.y * d.y + d.z * d.z));
            const float reach = l;  // ChargeLaser ends the line at the aim ray's hit: the target
            g_fx.setLine(it->handle, *at, {at->x + d.x / l * reach, at->y + d.y / l * reach, at->z + d.z / l * reach}, std::max(0.f, w));
        }
        if (it->age >= it->duration) { g_fx.kill(it->handle); it = beams_.erase(it); }
        else ++it;
    }
    std::vector<SourceShot> pools;  // hazards left by this frame's impacts
    for (auto it = shots_.begin(); it != shots_.end();) {
        it->left -= dt;
        if (it->sweep != 0) {
            // BrotherUltLineProjectile has zero forward speed. Rotate its warning about
            // the original landing point and resolve the whole spoke at detonation.
            const float u = std::clamp(1.f - it->left / it->hit.life, 0.f, 1.f);
            const float yaw = it->startYaw + it->sweep * u;
            const V3 dir{-std::sin(yaw), 0, -std::cos(yaw)};
            if (it->handle) g_fx.move(it->handle, it->pos, yaw, 0);
            if (it->left > 0) { ++it; continue; }
            if (pp) {
                const auto [a, b] = PlayerSegment(*pp);
                if (SegSegDist(it->pos, Add(it->pos, Mul(dir, it->hit.range)), a, b) < it->radius + kPlayerRadius)
                    Strike(it->hit, Add(*pp, {0, 1.f, 0}), dir, boss);
            }
            if (it->handle) g_fx.kill(it->handle);
            it = shots_.erase(it);
            continue;
        }
        // native Bullet homing: turn up to homingAngle (yaw) / homingAngleX (pitch) deg/s toward the target until
        // hormingStopRange from it (released: still dodgeable)
        if (pp && (it->homing > 0 || it->homingX > 0)) {
            const float tx = pp->x - it->pos.x, ty = (it->ground ? 0.f : pp->y + 1.1f - it->pos.y), tz = pp->z - it->pos.z;
            const float dist = std::sqrt(tx * tx + ty * ty + tz * tz);
            const float sp = std::sqrt(it->vel.x * it->vel.x + it->vel.y * it->vel.y + it->vel.z * it->vel.z);
            if (sp > 1e-3f && dist > it->stop && dist > .01f) {
                float yawV = std::atan2(it->vel.x, it->vel.z), pitchV = std::asin(std::clamp(it->vel.y / sp, -1.f, 1.f));
                const float yawT = std::atan2(tx, tz), pitchT = std::asin(std::clamp(ty / dist, -1.f, 1.f));
                const float yawStep = (it->homing > 0 ? it->homing : it->homingX) * Pi / 180.f * dt;
                const float pitchStep = (it->homingX > 0 ? it->homingX : it->homing) * Pi / 180.f * dt;
                yawV += std::clamp(Wrap(yawT - yawV), -yawStep, yawStep);
                pitchV += std::clamp(pitchT - pitchV, -pitchStep, pitchStep);
                if (it->ground) pitchV = 0;
                it->vel = {std::sin(yawV) * std::cos(pitchV) * sp, std::sin(pitchV) * sp, std::cos(yawV) * std::cos(pitchV) * sp};
            }
        }
        if (it->gravity > 0) it->vel.y -= it->gravity * dt;  // Rigidbody.useGravity (RoR2 Physics.gravity)
        const V3 from = it->pos;
        it->pos = {it->pos.x + it->vel.x * dt, it->pos.y + it->vel.y * dt, it->pos.z + it->vel.z * dt};
        const float yawD = std::atan2(-it->vel.x, -it->vel.z);
        const float sp = std::sqrt(it->vel.x * it->vel.x + it->vel.y * it->vel.y + it->vel.z * it->vel.z);
        const float pitch = sp > 0 ? std::asin(std::clamp(it->vel.y / sp, -1.f, 1.f)) : 0;
        if (it->handle) g_fx.move(it->handle, it->pos, yawD, pitch);
        if (!it->strike.empty() && it->repeat > 0) {  // stationary hazard (Grandparent's sun)
            if (pp && (it->nextHit -= dt) <= 0) {
                it->nextHit = it->repeat;
                if (!it->handle && !it->impact.empty() && g_fx.has && g_fx.has(c.fxKey, it->impact))
                    SpawnTimed(c.fxKey, it->impact, it->pos, 0, 0, c.fxWorldScale, it->blast / std::max(.01f, c.fxWorldScale));
                const auto [pa, pb] = PlayerSegment({pp->x, pp->y, pp->z});
                if (SegSegDist(it->pos, it->pos, pa, pb) < it->blast + kPlayerRadius &&
                    (!it->hit.covered || !TerrainCover(it->pos, {pp->x, pp->y + 1.1f, pp->z})))
                    Strike(it->hit, {pp->x, pp->y + 1.1f, pp->z}, Sub(V3{pp->x, pp->y + 1.1f, pp->z}, it->pos), boss);
            }
            if (it->left <= 0) { if (it->handle) g_fx.kill(it->handle); it = shots_.erase(it); }
            else ++it;
            continue;
        }
        if (!it->strike.empty() && it->ground && pp) { it->pos.y = pp->y + .1f; it->vel.y = 0; }  // along the floor
        if (!it->strike.empty()) {  // a RoR2 projectile of the hit runtime: its collider meets the player's capsule
            bool contact = false, ended = it->left <= 0, ground = false;
            V3 chest{};
            if (pp) {
                const auto [pa, pb] = PlayerSegment({pp->x, pp->y, pp->z});
                chest = {pp->x, pp->y + 1.1f, pp->z};
                // swept over this frame's travel: a fast projectile never tunnels through the body
                contact = it->hit.dropRadius <= 0 && SegSegDist(from, it->pos, pa, pb) < it->radius + kPlayerRadius;
                ground = it->pos.y < pp->y - .1f && it->vel.y < 0;  // the floor under the flight (no world query)
            }
            if (contact && it->capture) captureConnected_ = true;
            if (contact || ground || ended) {
                const bool explode = it->blast > 0 && (contact || ground || it->explodeAtEnd);
                if (it->handle) g_fx.kill(it->handle);
                if ((contact || ground || explode) && !it->impact.empty() && g_fx.has(c.fxKey, it->impact))
                    SpawnTimed(c.fxKey, it->impact, it->pos, yawD, 0, c.fxWorldScale, it->blast > 0 ? it->blast / std::max(.01f, c.fxWorldScale) : 1.f);
                if (pp) {
                    const auto [pa, pb] = PlayerSegment({pp->x, pp->y, pp->z});
                    const float miss = explode ? SegSegDist(it->pos, it->pos, pa, pb) - it->blast - kPlayerRadius : contact ? 0.f : 1e9f;
                    if (miss < 0 || (!explode && contact)) Strike(it->hit, chest, it->vel, boss);
                    else if (explode || ground) platform::log::Info("ai: {} {} lands {:.1f} m from the player", id_, it->hit.strike,
                                                                    std::max(0.f, SegSegDist(it->pos, it->pos, pa, pb) - kPlayerRadius));
                }
                if (it->hit.poolLife > 0 && (contact || ground)) LeavePool(it->hit, it->pos, yawD, pp ? pp->y : it->pos.y, pools, c);
                it = shots_.erase(it);
            } else ++it;
            continue;
        }
        bool hit = it->left <= 0;
        if (pp) {  // impact: the target's body or the ground under the flight path
            const float dx = it->pos.x - pp->x, dy = it->pos.y - (pp->y + 1.f), dz = it->pos.z - pp->z;
            if (dx * dx + dy * dy + dz * dz < .8f * .8f) hit = true;
            if (it->pos.y < pp->y - .2f && it->vel.y < 0) hit = true;
        }
        if (hit) {
            if (it->handle) g_fx.kill(it->handle);
            if (!it->impact.empty() && g_fx.has(c.fxKey, it->impact)) SpawnTimed(c.fxKey, it->impact, it->pos, yawD, 0, c.fxWorldScale, it->blast > 0 ? it->blast / std::max(.01f, c.fxWorldScale) : 1.f);
            it = shots_.erase(it);
        } else ++it;
    }
    for (auto& p : pools) shots_.push_back(std::move(p));
}

std::string Ror2Controller::Describe() const { return last_; }

void SetRor2TraceDir(const std::string& dir) { gTraceDir = dir; }

void Ror2Controller::Trace(float dt, uintptr_t boss, uintptr_t player, const BossDef& def, int moveDir, float gap) {
    if (gTraceDir.empty()) return;
    if (!trace_ || traceId_ != def.id || traceSpawn_ == 0) {
        traceId_ = def.id;
        std::string name = def.id;
        std::replace(name.begin(), name.end(), '.', '_');
        auto& file = gTraceFiles[name];
        if (!file) file = std::make_shared<std::ofstream>(gTraceDir + "/ror2_trace_" + name + ".jsonl", std::ios::trunc);
        trace_ = file;
        traceSpawn_ = ++gTraceSpawns;
        traceT_ = 0; traceTick_ = 0;
    }
    traceT_ += dt;
    if ((traceTick_ -= dt) > 0) return;
    traceTick_ = 1.f / 30.f;
    const auto bp = game::Position(boss), pp = game::Position(player);
    const auto yaw = game::Yaw(boss);
    const auto cur = game::CurrentAnimation(boss);
    if (!bp || !pp) return;
    const Ror2Config& c = *def.ror2;
    *trace_ << std::format(
        R"({{"spawn":{},"t":{:.4f},"pos":[{:.3f},{:.3f},{:.3f}],"player":[{:.3f},{:.3f},{:.3f}],"yaw":{:.4f},"facing":{:.4f},"anim":{},"animT":{:.3f},"animLen":{:.3f},"requested":{},"driver":{},"skill":"{}","step":"{}","stepT":{:.3f},"moveDir":{},"gap":{:.3f}}})",
        traceSpawn_, traceT_, bp->x, bp->y, bp->z, pp->x, pp->y, pp->z, yaw.value_or(0.f), facing_.value_or(0.f), cur ? cur->id : -1,
        cur ? cur->time : 0.f, cur ? cur->length : 0.f, requested_, driver_,
        skill_ >= 0 ? c.skills[size_t(skill_)].name : std::string(), skill_ >= 0 ? c.skills[size_t(skill_)].steps[size_t(step_)].state : std::string(),
        stepTime_, moveDir, gap) << '\n';
    trace_->flush();
}

bool Ror2Controller::Request(uintptr_t boss, const BossDef& def, int clip, bool restart) {
    if (clip < 0) return false;
    if (clip == requested_ && !restart) return true;
    const AnimDef* a = Anim(def, clip);
    if (!a || a->request < 0 || !game::RequestAnimation(boss, a->request)) return false;
    requested_ = clip;
    requestedTime_ = 0;
    return true;
}

// RoR2 CharacterDirection.Simulate: yaw = Mathf.SmoothDampAngle(yaw, target, ref yRotationVelocity,
// 360 / turnSpeed x 0.25, inf, dt) - an eased turn, not a constant rate (the constant-rate turn read as robotic,
// owner 2026-11-19). Unity's SmoothDamp, in radians.
void Ror2Controller::Face(uintptr_t boss, float desired, float dt, float speed) {
    if (!facing_) facing_ = game::Yaw(boss);
    if (!facing_) return;
    // Voidling: its eye aims (AimAnimator full yaw), the body only drifts toward where it travels (owner 2026-11-20:
    // "you cannot attack voidling without attacking its front ... it is always turned to face you")
    if (currentConfig_ && currentConfig_->aimFullYaw) {
        if (!travelYaw_) { game::SetYaw(boss, *facing_); return; }
        desired = *travelYaw_;
        speed = std::min(speed, 40.f);
    }
    if (speed <= 0 || dt <= 0) { game::SetYaw(boss, *facing_); return; }
    const float smoothTime = std::max(1e-4f, 360.f / speed * .25f);
    const float current = *facing_, target = current + Wrap(desired - current);
    const float omega = 2 / smoothTime, x = omega * dt, e = 1 / (1 + x + .48f * x * x + .235f * x * x * x);
    const float change = current - target;
    const float temp = (yawVel_ + omega * change) * dt;
    yawVel_ = (yawVel_ - omega * temp) * e;
    float out = target + (change + temp) * e;
    if ((target - current > 0) == (out > target)) { out = target; yawVel_ = 0; }
    *facing_ = Wrap(out);
    game::SetYaw(boss, *facing_);
}

// Standing turn hysteresis: start walking around past 40 deg off the target, stop within 10 deg.
bool Ror2Controller::UpdateShuffle(float desired) {
    if (!facing_) return false;
    const float off = std::abs(Wrap(desired - *facing_));
    if (shuffle_ && off < 10.f * Pi / 180) shuffle_ = false;
    else if (!shuffle_ && off > 40.f * Pi / 180) shuffle_ = true;
    return shuffle_;
}

// Flyers (wisps, Vagrant, Jellyfish, Voidling) have no feet to show a turn: they drift around slowly toward a target
// more than 25 deg off, at a quarter of their turn speed (at most 60 deg/s).
void Ror2Controller::FlyerFace(uintptr_t boss, float desired, float dt, float speed) {
    if (!facing_) facing_ = game::Yaw(boss);
    if (!facing_) return;
    const float off = std::abs(Wrap(desired - *facing_));
    if (off > 25.f * Pi / 180 || (shuffle_ && off > 5.f * Pi / 180)) { shuffle_ = true; Face(boss, desired, dt, std::min(speed * .25f, 60.f)); }
    else { shuffle_ = false; game::SetYaw(boss, *facing_); }
}

// CharacterDirection.driveFromRootRotation (Beetle Queen, Grandparent): past 22.5 deg from the move vector the animator
// plays TurnLeft / Right 45 / 90 / 135 (PickIndex buckets) and the clip's root rotation turns the body. Returns true
// while a turn clip owns the heading and the animation.
bool Ror2Controller::UpdateTurn(float dt, uintptr_t boss, const BossDef& def, float desired) {
    const Ror2Config& c = *def.ror2;
    if (c.turns.empty()) return false;
    if (!facing_) facing_ = game::Yaw(boss);
    if (!facing_) return false;
    if (turn_) {
        turnTime_ += dt;
        const auto& y = turn_->yaw;
        const float x = std::clamp(turnTime_ / std::max(1e-3f, turn_->dt), 0.f, float(y.size() - 1));
        const size_t i = std::min(y.size() - 1, size_t(x)), k = std::min(y.size() - 1, i + 1);
        facing_ = Wrap(turnBase_ + y[i] + (y[k] - y[i]) * (x - float(i)));
        game::SetYaw(boss, *facing_);
        if (turnTime_ < turn_->duration) return true;
        turn_ = nullptr;
        requested_ = -1;  // the locomotion request below picks idle again
        return false;
    }
    const float diff = Wrap(desired - *facing_);
    if (std::abs(diff) <= 22.5f * Pi / 180) return false;
    const float bucket = std::min(135.f, std::ceil((std::abs(diff) * 180 / Pi - 22.5f) / 45.f) * 45.f) * Pi / 180;
    const Ror2Turn* best = nullptr;
    for (const auto& t : c.turns)  // the clip turning the same way whose angle is nearest the bucket
        if ((t.angle > 0) == (diff > 0) && (!best || std::abs(std::abs(t.angle) - bucket) < std::abs(std::abs(best->angle) - bucket))) best = &t;
    if (!best || !Request(boss, def, best->clip, true)) return false;
    turn_ = best;
    turnTime_ = 0;
    turnBase_ = *facing_;
    yawVel_ = 0;
    platform::log::Info("ai: {} turns {:.0f} deg (clip {}, {:.0f} deg away)", def.id, best->angle * 180 / Pi, best->clip, diff * 180 / Pi);
    return true;
}

void Ror2Controller::StartStep(uintptr_t boss, const BossDef& def, bool moving, int dir) {
    const auto& step = def.ror2->skills[static_cast<size_t>(skill_)].steps[static_cast<size_t>(step_)];
    stepTime_ = 0;
    // Only the current Capture2 projectile can latch the Void Jailer tether.
    // An interrupted cast can leave a projectile in flight into the next step.
    captureConnected_ = false;
    for (auto& shot : shots_) shot.capture = false;
    effectDone_.assign(step.effects.size(), false);
    spinBase_.reset();
    vfxDone_.assign(step.vfx.size(), false);
    sourceDone_.assign(step.sourceFx.size(), false);
    hitDone_.assign(step.hits.size(), false);
    hitShots_.assign(step.hits.size(), 0);
    int clip = step.clip;
    stepDir_ = -1;
    if (moving) {
        if (step.moveClips[size_t(dir)] >= 0) { clip = step.moveClips[size_t(dir)]; stepDir_ = dir; }
        // a forward-only gesture over the run: motor bodies strafing / backing off keep the gesture's standing pose
        // (the legs would run forward while the body slides sideways)
        else if (!step.root && step.moveClips[0] >= 0 && (dir == 0 || !def.ror2->motor)) { clip = step.moveClips[0]; stepDir_ = 0; }
    }
    movingGesture_ = clip != step.clip && !step.root;
    // the step's first strike (hit window, projectile, beam, bullet, blast): a standing attack tracks the target only
    // until then - after it the heading is committed and a dodge to the side works (owner 2026-11-20: bodies snapped to
    // face the player through whole attacks, "you can dodge stuff without i frames")
    firstStrike_ = 1e9f;
    for (const auto& h : step.hits) firstStrike_ = std::min(firstStrike_, h.t);
    for (const auto& e : step.vfx)
        if (e.type == "projectile" || e.type == "beam" || e.type == "tracer" || e.type == "blast") firstStrike_ = std::min(firstStrike_, e.t);
    // RoR2 plays attacks over the walking legs; here one clip carries both, so the motor travels the way that clip's
    // legs go for the step (standing copy: the body stops). Without this lock bodies slid 2-5 m/s in standing attack
    // poses (owner 2026-11-19 traces: Beetle Queen eggs / wards, Imp slashes, Elder Lemurian at contact).
    stepLocksMotor_ = def.ror2->motor && !def.ror2->flyer && !step.root && step.clip >= 0;
    movingFor_ = stopLeft_ = 0;
    if (turn_) { turn_ = nullptr; yawVel_ = 0; }
    if (clip >= 0) Request(boss, def, clip, true);
    platform::log::Info("ai: {} skill {} step {} ({}) clip {}", def.id, def.ror2->skills[static_cast<size_t>(skill_)].name, step_, step.state, clip);
}

void Ror2Controller::RunEffects(float dt, uintptr_t boss, uintptr_t player, const Ror2Step& step) {
    const auto bp = game::Position(boss), pp = game::Position(player);
    if (!bp || !pp) return;
    for (size_t i = 0; i < step.vfx.size(); ++i)
        if (!vfxDone_[i] && stepTime_ >= step.vfx[i].t) {
            vfxDone_[i] = true;
            // RoR2's own particle system draws this effect when the character's effect world is installed.
            const auto& e = step.vfx[i];
            const std::string& name = e.type == "projectile" && !e.ghost.empty() ? e.ghost : e.fx;
            if (!(currentConfig_ && g_fx.has && !name.empty() && g_fx.has(currentConfig_->fxKey, name))) vfx::Spawn(e, boss, player);
        }
    if (sourceDone_.size() == step.sourceFx.size() && currentConfig_)
        for (size_t i = 0; i < step.sourceFx.size(); ++i)
            if (!sourceDone_[i] && stepTime_ >= step.sourceFx[i].t) { sourceDone_[i] = true; SpawnSourceFx(step.sourceFx[i], boss, player, *currentConfig_); }
    for (size_t i = 0; i < step.effects.size(); ++i) {
        const auto& fx = step.effects[i];
        if (fx.kind == "spin") {  // Voidling spin beam: the body turns `amount` revolutions between at and until (RoR2
                                  // spins the head by revolutionsCurve; the beam and its hit capsule ride the body here)
            if (stepTime_ < fx.at || stepTime_ > std::max(fx.until, fx.at)) continue;
            if (!spinBase_) spinBase_ = facing_ ? *facing_ : game::Yaw(boss).value_or(0.f);
            const float k = std::clamp((stepTime_ - fx.at) / std::max(.01f, fx.until - fx.at), 0.f, 1.f);
            facing_ = Wrap(*spinBase_ + 2 * Pi * fx.amount * k);
            game::SetYaw(boss, *facing_);
            spinning_ = true;
            continue;
        }
        if (fx.kind == "pull") {  // Void Jailer tether / Voidling vacuum: small steps toward the body
            if (step.state == "Capture2" && !captureConnected_) continue;
            if (stepTime_ < fx.at || stepTime_ > std::max(fx.until, fx.at)) continue;
            const float dx = bp->x - pp->x, dz = bp->z - pp->z, d = std::hypot(dx, dz);
            if (d > fx.distance && d < 60) {
                float strength = fx.strength;
                if (currentConfig_->raid && step.state == "VacuumAttack") {
                    const auto origin = Dummy(boss, 118).value_or(*bp);
                    if (TerrainCover(origin, Add(*pp, {0, 1.f, 0}))) continue;
                    strength *= std::clamp(stepTime_ / step.duration, 0.f, 1.f);
                }
                const float s = std::min({d - fx.distance, strength * dt, kMaxPullStep});
                game::SetPosition(player, {pp->x + dx / d * s, pp->y, pp->z + dz / d * s});
            }
            continue;
        }
        if (fx.kind == "tether") {
            if (stepTime_ < fx.at || stepTime_ > std::max(fx.until, fx.at)) { tetherHeld_ = false; continue; }
            const float dx = bp->x - pp->x, dz = bp->z - pp->z, d = std::hypot(dx, dz);
            if (!effectDone_[i]) {
                effectDone_[i] = true;
                tetherHeld_ = d <= fx.range && sight_;
                tetherHeal_ = 0;
                platform::log::Info("ai: {} tether {} at {:.1f} m", id_, tetherHeld_ ? "catches the target" : "finds nobody", d);
            } else if (tetherHeld_ && d > fx.range) {
                tetherHeld_ = false;
                platform::log::Info("ai: {} tether snaps at {:.1f} m", id_, d);
            }
            if (!tetherHeld_) { stepTime_ = std::max(stepTime_, step.duration); continue; }
            if (d > fx.distance) {
                const float s = std::min({d - fx.distance, fx.strength * dt, kMaxPullStep});
                game::SetPosition(player, {pp->x + dx / d * s, pp->y, pp->z + dz / d * s});
            }
            if (d <= fx.radius && fx.amount > 0)
                if (const auto hp = game::Hp(boss); hp && (*hp)[0] > 0) {
                    tetherHeal_ += fx.amount * dt * float((*hp)[1]);
                    const int32_t whole = int32_t(tetherHeal_);
                    tetherHeal_ -= float(whole);
                    if (whole > 0) game::SetHp(boss, std::min((*hp)[1], (*hp)[0] + whole));
                }
            continue;
        }
        if (effectDone_[i] || stepTime_ < fx.at) continue;
        effectDone_[i] = true;
        if (fx.kind == "teleport") {  // blink (Imp Overlord, Parent): one warp beside the target, on its ground height;
                                      // a negative distance lands on the body's own side (Magma Worm: the lock-on view does not swing)
            float dx = pp->x - bp->x, dz = pp->z - bp->z, d = std::hypot(dx, dz);
            if (d < .01f) { dx = 0; dz = 1; d = 1; }
            const game::Vec3 to{pp->x + dx / d * fx.distance, pp->y, pp->z + dz / d * fx.distance};
            game::SetPosition(boss, to);
            facing_ = std::atan2(-(pp->x - to.x), -(pp->z - to.z));
            game::SetYaw(boss, *facing_);
        } else if (fx.kind == "return_home") {
            // Limveld has no CenterOfArena locator. A spawn is already on navigable ground.
            if (home_ && Len(Sub(*home_, *bp)) < 80.f && Len(Sub(*home_, *pp)) < 80.f)
                game::SetPosition(boss, *home_);
        } else if (fx.kind == "summon") {
            summons_.push_back({fx.id, std::max(1, fx.count)});
        } else if (fx.kind == "heal") {
            if (const auto hp = game::Hp(boss)) game::SetHp(boss, std::min((*hp)[1], (*hp)[0] + int32_t(fx.amount * (*hp)[1])));
        }
    }
}

// The body's always-on particle systems on RoR2's particle runtime, following their dummies (death included: the
// fire burns until the body is removed). Respawned if the effect world dropped them.
void Ror2Controller::UpdateBodyFx(uintptr_t boss, const Ror2Config& c) {
    if (c.bodyFx.empty() || !g_fx.spawn || !g_fx.has || !g_fx.move) return;
    const auto yaw = game::Yaw(boss);
    if (!yaw) return;
    if (bodyFxHandles_.size() != c.bodyFx.size()) bodyFxHandles_.assign(c.bodyFx.size(), 0);
    for (size_t i = 0; i < c.bodyFx.size(); i++) {
        const auto at = Dummy(boss, c.bodyFx[i].dummy);
        if (!at) continue;
        int& h = bodyFxHandles_[i];
        if (h && g_fx.alive && !g_fx.alive(h)) h = 0;  // dropped by the effect world (Clear): spawn it again
        if (!h) {
            if (!g_fx.has(c.fxKey, c.bodyFx[i].fx)) continue;
            h = g_fx.spawn(c.fxKey, c.bodyFx[i].fx, *at, *yaw, 0, c.fxScale, 1);
            continue;
        }
        g_fx.move(h, *at, *yaw, 0);
    }
}

// UnityEngine.Vector3.SmoothDamp (no speed limit): StriderLegController's trailing foot position.
static V3 SmoothDamp3(V3 current, V3 target, V3& velocity, float smoothTime, float dt) {
    smoothTime = std::max(.0001f, smoothTime);
    const float omega = 2.f / smoothTime, x = omega * dt, ex = 1.f / (1.f + x + .48f * x * x + .235f * x * x * x);
    const V3 change = Sub(current, target);
    const V3 temp = Mul(Add(velocity, Mul(change, omega)), dt);
    velocity = Mul(Sub(velocity, Mul(temp, omega)), ex);
    V3 out = Add(target, Mul(Add(change, temp), ex));
    if (Dot(Sub(target, current), Sub(out, target)) > 0) { out = target; velocity = {0, 0, 0}; }
    return out;
}

// RoR2 StriderLegController.Update + MultiPointBezierCurveLine.LateUpdate (Clay Dunestrider). The ground under a foot
// is the body's floor height (no world raycast here); RoR2 samples it footRaycastFrequency times a second per foot and
// blends between the last two samples, as here. The legs keep standing through the death clip (Reset removes them).
void Ror2Controller::UpdateLegs(float dt, uintptr_t boss, const Ror2Config& c) {
    if (!c.legs || !g_fx.spawn || !g_fx.has || !g_fx.setLinePoints || !g_fx.has(c.fxKey, "StriderLeg")) return;
    const Ror2StriderLegs& L = *c.legs;
    const auto bp = game::Position(boss);
    const auto yaw = game::Yaw(boss);
    if (!bp || !yaw) return;
    const float cs = std::cos(*yaw), sn = std::sin(*yaw);
    const auto rot = [&](V3 m) { return V3{cs * m.x + sn * m.z, m.y, -sn * m.x + cs * m.z}; };  // model -> world (as Dummy)
    const float ground = bp->y, period = 1.f / L.raycastFrequency;
    for (auto& f : legFeet_)  // a leg line dropped by the effect world (Clear) comes back
        if (f.handle && g_fx.alive && !g_fx.alive(f.handle)) f.handle = g_fx.spawn(c.fxKey, "StriderLeg", *bp, *yaw, 0, 1, 1);
    if (legFeet_.size() != L.feet.size()) {  // Awake: each foot planted at its reference
        for (const auto& f : legFeet_) if (f.handle && g_fx.kill) g_fx.kill(f.handle);
        legFeet_.assign(L.feet.size(), {});
        for (size_t i = 0; i < L.feet.size(); i++) {
            LegFoot& f = legFeet_[i];
            const V3 ref = Dummy(boss, L.feet[i].reference).value_or(*bp);
            f.plant = f.trailing = ref;
            f.curOff = f.lastOff = ground - ref.y;
            f.rayTimer = Uniform(0.f, period);
            f.handle = g_fx.spawn(c.fxKey, "StriderLeg", *bp, *yaw, 0, 1, 1);
        }
        platform::log::Info("ai: {} strider legs: {} feet", id_, legFeet_.size());
    }
    const auto lerpCurve = [&](float t) {
        t = std::clamp(t, 0.f, 1.f);
        if (L.lerp.size() < 2) return t;
        const float x = t * float(L.lerp.size() - 1);
        const size_t i = std::min(L.lerp.size() - 2, size_t(x));
        return L.lerp[i] + (L.lerp[i + 1] - L.lerp[i]) * (x - float(i));
    };
    int replanting = 0;
    for (const auto& f : legFeet_) replanting += f.replanting ? 1 : 0;
    const V3 socket = Dummy(boss, L.socket).value_or(V3{bp->x, bp->y + 2, bp->z});
    const V3 socketVel = rot(L.socketVel);
    std::vector<V3> pts(size_t(L.positions));
    for (size_t j = 0; j < legFeet_.size(); j++) {
        LegFoot& f = legFeet_[j];
        f.rayTimer -= dt;
        const V3 ref = Dummy(boss, L.feet[j].reference).value_or(f.plant);
        V3 v = f.plant;
        float arc = 0;
        if (!f.replanting) {
            const V3 d = Sub(ref, v);
            if (Dot(d, d) > L.stability * L.stability && replanting < L.maxReplanting) {
                f.replanting = true;
                ++replanting;
            }
        } else {
            f.stopwatch += dt;
            V3 flat = Sub(ref, f.plant);
            flat.y = 0;
            const float fl = Len(flat);
            const V3 target = fl > 1e-5f ? Add(ref, Mul(flat, L.overstep / fl)) : ref;
            const float k = lerpCurve(f.stopwatch / L.replantDuration);
            v = Add(f.plant, Mul(Sub(target, f.plant), k));
            arc = std::sin(k * Pi) * L.replantHeight;
            if (f.stopwatch >= L.replantDuration) {
                f.plant = target;
                f.stopwatch = 0;
                f.replanting = false;
            }
        }
        if (f.rayTimer <= 0) {  // RoR2: Physics.Raycast from above the foot's target, maxRaycastDistance below
            f.rayTimer = period;
            f.lastOff = f.curOff;
            float y = ground;
            if (g_fx.ground)
                if (const auto g = g_fx.ground(v.x, std::max(v.y, ground) + L.stability, v.z, L.stability * 3.f)) y = *g;
            f.curOff = y - v.y;
        }
        const float off = f.curOff + (f.lastOff - f.curOff) * std::clamp(f.rayTimer / period, 0.f, 1.f);
        v.y += arc + off;
        f.trailing = SmoothDamp3(f.trailing, v, f.vel, L.footDamp, std::max(dt, 1e-4f));
        // MultiPointBezierCurveLine: socket -> Midpoint -> FootEnd; each segment blends from its first vertex along
        // that vertex's velocity toward the second approached along its own (Remap01 of the global t)
        const auto& foot = L.feet[j];
        const V3 verts[3] = {socket, Add(f.trailing, rot(foot.mid)), Add(f.trailing, rot(foot.end))};
        const V3 vels[3] = {socketVel, rot(foot.midVel), rot(foot.endVel)};
        for (int i = 0; i < L.positions; i++) {
            const float g = float(i) / float(L.positions - 1);
            const int a = std::min(int(std::floor(2.f * g)), 2), b = std::min(a + 1, 2);
            if (a == b) { pts[size_t(i)] = verts[a]; continue; }
            const float t = g * 2.f - float(a);
            const V3 p = Add(verts[a], Mul(vels[a], t));
            const V3 q = Add(verts[b], Mul(vels[b], 1.f - t));
            pts[size_t(i)] = Add(p, Mul(Sub(q, p), t));
        }
        if (f.handle) {
            if (g_fx.move) g_fx.move(f.handle, *bp, *yaw, 0);
            g_fx.setLinePoints(f.handle, pts, L.width);
        }
    }
}

std::optional<game::Vec3> Ror2Controller::Dummy(uintptr_t boss, int dummy) const {
    if (dummy < 0) return std::nullopt;
    const Ror2Config* c = currentConfig_;
    if (!c || !c->tracks) return g_fx.dummy ? g_fx.dummy(boss, dummy) : std::nullopt;
    const auto bp = game::Position(boss);
    const auto yaw = game::Yaw(boss);
    if (!bp || !yaw) return std::nullopt;
    std::optional<V3> m;
    if (const auto cur = game::CurrentAnimation(boss)) {
        // The engine reports a requested clip a frame or two late: an effect spawned as its step starts (charges,
        // muzzle flashes at t = 0) was placed by the previous clip's pose - wrong mouth / hand position "sometimes".
        // Until the engine plays the request, sample the requested clip at its own clock.
        int id = cur->id;
        float time = cur->time;
        if (requested_ >= 0 && cur->id != requested_ && requestedTime_ < .3f && c->tracks->clips.contains(requested_)) {
            id = requested_;
            time = requestedTime_;
        }
        if (const auto clip = c->tracks->clips.find(id); clip != c->tracks->clips.end())
            if (const auto t = clip->second.find(dummy); t != clip->second.end() && !t->second.p.empty()) {
                const float x = std::max(0.f, time) / t->second.dt;
                const size_t i = std::min(t->second.p.size() - 1, size_t(x)), k = std::min(t->second.p.size() - 1, i + 1);
                const float f = std::clamp(x - float(i), 0.f, 1.f);
                m = Add(Mul(t->second.p[i], 1 - f), Mul(t->second.p[k], f));
            }
    }
    if (!m) {
        const auto r = c->tracks->rest.find(dummy);
        if (r == c->tracks->rest.end()) return std::nullopt;
        m = r->second;
    }
    const float cs = std::cos(*yaw), sn = std::sin(*yaw);  // model space (forward -Z) -> world, as vfx::DummyWorld
    return V3{bp->x + cs * m->x + sn * m->z, bp->y + m->y, bp->z - sn * m->x + cs * m->z};
}

// BaseAI.UpdateBodyAim: InputBankTest.aimDirection smooth-damps (aimVectorDampTime, aimVectorMaxSpeed) toward the
// target's bullseye (its main hurt box: the chest). Projectiles and bullets leave along it.
void Ror2Controller::UpdateSight(float dt, const V3& from, const V3& to, const Ror2Config& c) {
    constexpr float kSightInterval = .17f, kSightLossDelay = .4f;
    if ((sightTimer_ -= dt) > 0) return;
    sightTimer_ = kSightInterval;
    // The probe reads the visible surface, which includes the two bodies: sample only the space between them.
    const V3 delta = Sub(to, from);
    const float length = Len(delta), skipFrom = c.reach + 1.f, skipTo = c.targetRadius + 1.f;
    bool blocked = false;
    if (length > skipFrom + skipTo + 1.f) {
        const V3 dir = Mul(delta, 1.f / length);
        blocked = TerrainCover(Add(from, Mul(dir, skipFrom)), Sub(to, Mul(dir, skipTo)));
    }
    blockedFor_ = blocked ? blockedFor_ + kSightInterval : 0.f;
    const bool sight = blockedFor_ < kSightLossDelay;
    if (sight != sight_) platform::log::Info("ai: {} {} sight of the target", id_, sight ? "regains" : "loses");
    sight_ = sight;
}

void Ror2Controller::UpdateAim(float dt, uintptr_t boss, uintptr_t player, const Ror2Config& c) {
    const auto bp = game::Position(boss), pp = game::Position(player);
    if (!bp || !pp) return;
    const V3 origin{bp->x, bp->y + 1.f, bp->z};
    const V3 desired = Norm(Sub(V3{pp->x, pp->y + 1.1f, pp->z}, origin));
    if (!aimDir_) {
        const float yaw = facing_.value_or(game::Yaw(boss).value_or(0.f));
        aimDir_ = V3{-std::sin(yaw), 0, -std::cos(yaw)};
    }
    const float angle = std::acos(std::clamp(Dot(*aimDir_, desired), -1.f, 1.f)) * 180.f / Pi;
    const float step = SmoothDamp(0.f, angle, aimVel_, c.aimDamp, c.aimMaxSpeed, std::max(dt, 1e-4f));
    aimDir_ = RotateToward(*aimDir_, desired, std::max(0.f, step) * Pi / 180.f);
}

// The point the AI's aim ray looks at, at the target's distance (from the aim origin). Shots leave from their muzzle
// toward it: aiming the muzzle along the aim vector itself put a 9 m-high Dunestrider muzzle's lob 9 m over the player.
static V3 AimPoint(const std::optional<V3>& aimDir, V3 bodyPos, V3 chest) {
    const V3 origin{bodyPos.x, bodyPos.y + 1.f, bodyPos.z};
    const float reach = Len(Sub(chest, origin));
    return Add(origin, Mul(aimDir.value_or(Norm(Sub(chest, origin))), reach));
}

void Ror2Controller::Strike(const Ror2Hit& h, V3 at, V3 dir, uintptr_t boss) {
    const char* kinds[] = {"melee", "blast", "beam", "hitscan", "projectile"};
    platform::log::Info("ai: {} {} hit {} at ({:.2f},{:.2f},{:.2f})", id_, kinds[int(h.kind)], h.strike, at.x, at.y, at.z);
    if (!h.strike.empty() && g_motor.strike) g_motor.strike(h.strike, at, dir, boss);
    if (!h.sound.empty() && g_fx.sound) g_fx.sound(h.sound);
    if (!h.hitFx.empty() && currentConfig_ && g_fx.has && g_fx.spawn && g_fx.has(currentConfig_->fxKey, h.hitFx)) {
        // RoR2 hit effects sit on the struck collider's surface (the raycast / overlap point), not inside the body:
        // step back toward the attacker by the player's radius, else the scene depth hides them in the player
        const float l = std::sqrt(Dot(dir, dir));
        const V3 surface = l > 1e-3f ? Sub(at, Mul(dir, kPlayerRadius / l)) : at;
        SpawnTimed(currentConfig_->fxKey, h.hitFx, surface, std::atan2(-dir.x, -dir.z), 0, currentConfig_->fxScale, 1.f);
    }
}

// RoR2's attack classes on the step's clock (source_attacks). OverlapAttack / beams hit at most once per window,
// BlastAttack and bullets fire once at their time; projectiles fly in UpdateSourceFx and hit there.
void Ror2Controller::RunHits(uintptr_t boss, uintptr_t player, const Ror2Step& step, const Ror2Config& c) {
    if (hitDone_.size() != step.hits.size()) hitDone_.assign(step.hits.size(), false);
    if (hitShots_.size() != step.hits.size()) hitShots_.assign(step.hits.size(), 0);
    const auto bp = game::Position(boss), pp = game::Position(player);
    if (!bp || !pp) return;
    const V3 feet{pp->x, pp->y, pp->z};
    const auto [pa, pb] = PlayerSegment(feet);
    const V3 chest{pp->x, pp->y + 1.1f, pp->z};
    auto at = [&](int dummy) -> std::optional<V3> { return Dummy(boss, dummy); };
    for (size_t i = 0; i < step.hits.size(); ++i) {
        if (hitDone_[i]) continue;
        const Ror2Hit& h = step.hits[i];
        if (stepTime_ < h.t) continue;
        switch (h.kind) {
        case Ror2Hit::Kind::Melee:
        case Ror2Hit::Kind::Beam: {
            if (stepTime_ > h.end) { hitDone_[i] = true; break; }
            bool hit = false;
            if (h.kind == Ror2Hit::Kind::Beam) {
                const auto a = at(h.dummy), b = at(h.dummy2);
                hit = a && b && SegSegDist(*a, *b, pa, pb) < h.radius + kPlayerRadius;
            } else
                for (const auto& box : h.boxes) {
                    const auto a = at(box.a);
                    const auto b = box.b >= 0 ? at(box.b) : a;
                    if (a && b && SegSegDist(*a, *b, pa, pb) < box.r + kPlayerRadius) { hit = true; break; }
                }
            if (hit) {  // OverlapAttack: each hurt box once per attack
                hitDone_[i] = true;
                Strike(h, chest, Sub(chest, V3{bp->x, bp->y + 1.f, bp->z}), boss);
            }
            break;
        }
        case Ror2Hit::Kind::Blast: {
            hitDone_[i] = true;
            if (h.tethered && !tetherHeld_) break;
            const auto centre = h.atTarget ? std::optional<V3>(feet) : at(h.dummy);
            if (centre && !h.fx.empty() && g_fx.has && g_fx.spawn && g_fx.has(c.fxKey, h.fx))
                SpawnTimed(c.fxKey, h.fx, *centre, game::Yaw(boss).value_or(0.f), 0, c.fxWorldScale, h.radius / std::max(.01f, c.fxWorldScale));
            if (centre && SegSegDist(*centre, *centre, pa, pb) < h.radius + kPlayerRadius &&
                (h.safeRadius <= 0 || Len(Sub(feet, *centre)) > h.safeRadius) &&
                (!h.covered || !TerrainCover(*centre, chest)))
                Strike(h, chest, Sub(chest, *centre), boss);
            break;
        }
        case Ror2Hit::Kind::Hitscan: {
            hitDone_[i] = true;
            const auto origin = at(h.dummy);
            if (!origin) break;
            if (h.covered && TerrainCover(*origin, chest)) break;
            const V3 aim = Norm(Sub(AimPoint(aimDir_, {bp->x, bp->y, bp->z}, chest), *origin));
            bool hit = false;
            for (int k = 0; k < h.count && !hit; ++k) {  // BulletAttack pellets within the spread cone
                V3 d = aim;
                if (h.spread > 0) {
                    // the angle off the aim is even between 0 and half the spread, so shots gather around the middle
                    const float off = Uniform(0.f, .5f) * h.spread * Pi / 180.f, roll = Uniform(-Pi, Pi);
                    const float yawOff = off * std::cos(roll), pitchOff = off * std::sin(roll);
                    d = Norm(V3{d.x * std::cos(yawOff) - d.z * std::sin(yawOff), d.y + std::sin(pitchOff), d.x * std::sin(yawOff) + d.z * std::cos(yawOff)});
                }
                hit = SegSegDist(*origin, Add(*origin, Mul(d, h.range)), pa, pb) < h.projRadius + kPlayerRadius;
            }
            if (!hit && h.blast > 0) {
                // a hitscan with an explosion where the ray stops (Golem FireLaser: BlastAttack at the aim ray's hit point):
                // the ray's point at the target's distance stands in for the ground / wall it meets there
                const V3 end = Add(*origin, Mul(aim, std::min(h.range, Len(Sub(chest, *origin)))));
                hit = SegSegDist(end, end, pa, pb) < h.blast + kPlayerRadius;
            }
            if (hit) Strike(h, chest, aim, boss);
            if (h.poolLife > 0) {  // Voidling's last beam leaves its zone where the beam ends
                const V3 end = Add(*origin, Mul(aim, std::min(h.range, Len(Sub(chest, *origin)))));
                LeavePool(h, end, 0.f, pp->y, shots_, c);
            }
            break;
        }
        case Ror2Hit::Kind::Projectile: {
            auto origin = h.atTarget ? std::optional<V3>(feet) : at(h.dummy);
            if (!origin) { hitDone_[i] = true; break; }
            if (h.dropRadius > 0) {
                const float angle = h.dropAngle * Pi / 180.f;
                origin = Add(*bp, V3{std::sin(angle) * h.dropRadius, 0, std::cos(angle) * h.dropRadius});
                if (g_fx.ground)
                    origin->y = g_fx.ground(origin->x, bp->y + 4.f, origin->z, 8.f).value_or(bp->y);
            }
            const V3 aim = h.atTarget ? V3{0, -1, 0} : Norm(Sub(AimPoint(aimDir_, {bp->x, bp->y, bp->z}, chest), *origin));
            // a volley leaves shot by shot (each along the aim at that moment) or all at once (fan)
            const int due = h.interval > 0 ? std::min(h.count, 1 + int((stepTime_ - h.t) / h.interval)) : h.count;
            const int first = hitShots_[i];
            hitShots_[i] = due;
            if (due >= h.count) hitDone_[i] = true;
            const float sweep = h.sweepDegrees == 0 ? 0.f : h.sweepDegrees * Pi / 180.f * (Uniform(0, 1) < .5f ? -1.f : 1.f);
            for (int k = first; k < due; ++k) {
                V3 d = aim;
                if (h.ground) d = Norm(V3{aim.x, 0, aim.z});  // a ground wave travels level along the floor
                if (h.cone > 0) {
                    // FireMissiles.GetRandomRollPitch samples pitch around the aim ray.
                    const float roll = Uniform(0, 2 * Pi), pitch = Uniform(0, h.cone) * Pi / 180.f;
                    const float yaw = std::atan2(-aim.x, -aim.z);
                    const V3 right{std::cos(yaw), 0, -std::sin(yaw)};
                    const V3 up{std::sin(yaw) * aim.y, std::hypot(aim.x, aim.z), std::cos(yaw) * aim.y};
                    const V3 offset = Add(Mul(right, std::cos(roll)), Mul(up, std::sin(roll)));
                    d = Norm(Add(Mul(aim, std::cos(pitch)), Mul(offset, std::sin(pitch))));
                } else if (h.radial || h.yawOffset || h.pitchOffset) {
                    const float yaw = (h.radial ? game::Yaw(boss).value_or(0.f) + 2 * Pi * k / h.count : std::atan2(-d.x, -d.z))
                                      + h.yawOffset * Pi / 180.f;
                    const float pitch = h.radial ? 0.f : std::asin(std::clamp(d.y, -1.f, 1.f)) + h.pitchOffset * Pi / 180.f;
                    d = {-std::sin(yaw) * std::cos(pitch), std::sin(pitch), -std::cos(yaw) * std::cos(pitch)};
                } else if (h.spread > 0 && h.count > 1) {  // fan: yaw steps across the spread around the aim
                    const float a = (float(k) / float(h.count - 1) - .5f) * h.spread * Pi / 180.f;
                    d = Norm(V3{aim.x * std::cos(a) - aim.z * std::sin(a), aim.y, aim.x * std::sin(a) + aim.z * std::cos(a)});
                }
                const float yawD = std::atan2(-d.x, -d.z), pitch = std::asin(std::clamp(d.y, -1.f, 1.f));
                const int handle = !h.ghost.empty() && g_fx.has && g_fx.spawn && g_fx.has(c.fxKey, h.ghost)
                    ? g_fx.spawn(c.fxKey, h.ghost, *origin, yawD, pitch, c.fxWorldScale, 1.f) : 0;
                const bool still = h.atTarget || h.sunLife > 0;
                V3 from = *origin;
                if (h.ground) from.y = (h.radial ? bp->y : feet.y) + .1f;
                V3 vel = Mul(d, still ? 0.f : std::max(1.f, h.speed - h.speedStep * float(k)));
                if (h.lob > 0 && h.gravity > 0) {
                    // Trajectory.CalculateInitialYSpeed: the aim ray's point at the target's distance, reached at the
                    // horizontal speed: vy = (dy + g t^2 / 2) / t
                    const float reach = Len(Sub(AimPoint(aimDir_, {bp->x, bp->y, bp->z}, chest), from));
                    const V3 goal = Add(from, Mul(d, reach));
                    const float hx = goal.x - from.x, hz = goal.z - from.z, hd = std::max(.1f, std::hypot(hx, hz));
                    const float t = hd / h.lob;
                    vel = {hx / hd * h.lob, (goal.y - from.y + .5f * h.gravity * t * t) / t, hz / hd * h.lob};
                }
                SourceShot shot{handle, from, vel, h.atTarget && h.fuse > 0 ? h.fuse : h.life, h.impact,
                                h.homing, h.homing, 0.f, h.ground, h.blast};
                shot.strike = h.strike;
                shot.capture = step.state == "Capture2";
                shot.radius = h.projRadius;
                shot.gravity = h.gravity;
                shot.explodeAtEnd = h.blast > 0;
                if (h.sunLife > 0) {  // the hazard lives sunLife, striking every sunInterval inside sunRadius
                    shot.left = h.sunLife;
                    shot.blast = h.sunRadius;
                    shot.repeat = h.sunInterval;
                    shot.nextHit = h.sunInterval;
                    shot.explodeAtEnd = false;
                }
                shot.hit = h;
                shot.startYaw = yawD;
                shot.sweep = sweep;
                if (k == first)
                    platform::log::Info("ai: {} launches {} x{} ({}) from ({:.1f},{:.1f},{:.1f}) v ({:.1f},{:.1f},{:.1f})", id_, h.strike,
                                        due - first, h.ghost.empty() ? "no ghost" : h.ghost, from.x, from.y, from.z, vel.x, vel.y, vel.z);
                shots_.push_back(std::move(shot));
            }
            break;
        }
        }
    }
}

void Ror2Controller::Tick(float dt, uintptr_t boss, uintptr_t player, const BossDef& def, bool paused) {
    if (!def.ror2) return;
    const Ror2Config& c = *def.ror2;
    dt = std::clamp(dt, 0.f, .1f);
    requestedTime_ += dt;
    const auto hp = game::Hp(boss), php = game::Hp(player);
    const auto bp = game::Position(boss), pp = game::Position(player);
    if (!hp || !bp) return;
    currentConfig_ = &c;
    id_ = def.id;
    if (c.raid && !home_) home_ = *bp;
    if (c.stealItems) {
        if ((*hp)[0] <= 0 || (php && (*php)[0] <= 0)) stolen_.reset();
        else if (!attemptedSteal_ && !paused && php && pp && g_fx.steal && g_fx.returnStolen) {
            attemptedSteal_ = true;
            const int stacks = g_fx.steal(INT_MAX);
            platform::log::Info("ai: {} stole {} passive stacks", id_, stacks);
            if (stacks) stolen_ = std::shared_ptr<void>(nullptr, [restore = g_fx.returnStolen](void*) {
                restore();
                platform::log::Info("ai: returned stolen passive stacks");
            });
        }
    }
    // Death mist (tools/death_mist.py): the death clip fades the body out over its last FADE s; the body's own effects
    // (wisp fire, Dunestrider legs, attached charge effects) go with it instead of hanging where it died.
    if ((*hp)[0] <= 0 && deathRequested_ && !dissolved_) {
        const auto cur = game::CurrentAnimation(boss);
        if (cur && cur->id == c.death && cur->length > 0) {
            const float fade = std::min(1.6f, cur->length * 0.45f);
            if (cur->time >= cur->length - 0.04f - fade * 0.5f) {
                dissolved_ = true;
                if (g_fx.kill) {
                    for (const auto& f : legFeet_) if (f.handle) g_fx.kill(f.handle);
                    for (int h : bodyFxHandles_) if (h) g_fx.kill(h);
                    for (const auto& x : attached_) if (x.handle) g_fx.kill(x.handle);
                    for (const auto& x : beams_) if (x.handle) g_fx.kill(x.handle);
                }
                legFeet_.clear(); bodyFxHandles_.clear(); attached_.clear(); beams_.clear();
                platform::log::Info("ai: {} dissolved: body effects removed", def.id);
            }
        }
    }
    UpdateSourceFx(dt, boss, player, c);
    if (skill_ < 0 || (*hp)[0] <= 0) tetherHeld_ = false;
    UpdateTetherLine(boss, player, c);
    if (!dissolved_) {
        UpdateLegs(dt, boss, c);
        UpdateBodyFx(boss, c);
    }
    if (motorChr_ != boss) { Release(); motorChr_ = boss; }
    // clips that move the body themselves (spawn, transitions, hurt, death, Body-layer dashes) get root motion back
    auto motorRelease = [&] { Release(); };
    aimTimer_ = std::max(0.f, aimTimer_ - dt);
    if (stock_.size() != c.skills.size()) {
        stock_.clear(); recharge_.assign(c.skills.size(), 0);
        for (const auto& s : c.skills) stock_.push_back(s.stock);
    }
    if ((*hp)[0] <= 0) {  // death state
        motorRelease();
        if (!deathRequested_ && !def.successorSkipDeath) {
            deathRequested_ = true;
            Request(boss, def, c.death >= 0 ? c.death : c.hurt, true);
        }
        return;
    }
    const auto cur = game::CurrentAnimation(boss);
    // uninterruptible queue: spawn / successor intro / HP phase transitions
    if (!started_) {
        started_ = true;
        if (queue_.empty() && c.spawn >= 0) queue_.push_back(c.spawn);
    }
    while (transition_ < c.transitions.size() && (*hp)[0] < c.transitions[transition_].belowHp * (*hp)[1]) {
        for (int id : c.transitions[transition_].clips) queue_.push_back(id);
        ++transition_;
        skill_ = step_ = -1;
        if (c.raid) {
            driver_ = -1;
            driverTimer_ = 0;
            if (c.phaseHealth) {
                for (size_t i = 0; i < c.skills.size(); ++i) stock_[i] = c.skills[i].stock;
                std::fill(recharge_.begin(), recharge_.end(), 0.f);
            }
            if (g_fx.kill) {
                for (auto& a : attached_) g_fx.kill(a.handle);
                for (auto& b : beams_) g_fx.kill(b.handle);
            }
            attached_.clear();
            beams_.clear();
            platform::log::Info("ai: {} raid phase {}", def.id, transition_ + 1);
        }
    }
    if (reactionLeft_ > 0) {
        motorRelease();
        reactionLeft_ -= dt;
        if (reactionLeft_ > 0) return;
        requested_ = -1;
    }
    if (!queue_.empty()) {
        const int id = queue_.front();
        queue_.erase(queue_.begin());
        if (Request(boss, def, id, true)) {
            const AnimDef* a = Anim(def, id);
            reactionLeft_ = a ? a->duration : 1.f;
            skill_ = step_ = -1;
            platform::log::Info("ai: {} plays {} (intro / transition)", def.id, id);
            return;
        }
    }
    // hurt (SetStateOnHurt): a heavy hit interrupts whatever the body was doing
    if (lastHp_ && (*hp)[0] < *lastHp_) { hurtDamage_ += float(*lastHp_ - (*hp)[0]); hurtWindow_ = .3f; }
    lastHp_ = (*hp)[0];
    if ((hurtWindow_ -= dt) <= 0) hurtDamage_ = 0;
    if (c.hurt >= 0 && hurtDamage_ >= c.hurtFraction * float((*hp)[1]) && !(skill_ >= 0 && c.skills[size_t(skill_)].steps[size_t(step_)].root)) {
        hurtDamage_ = 0;
        if (Request(boss, def, c.hurt, true)) {
            const AnimDef* a = Anim(def, c.hurt);
            reactionLeft_ = a ? a->duration : .6f;
            skill_ = step_ = -1;
            platform::log::Info("ai: {} hurt", def.id);
            return;
        }
    }
    if (paused || !pp || !php || (*php)[0] <= 0) { motorRelease(); return; }
    // skill recharge (one stock per cooldown, as RoR2 GenericSkill)
    for (size_t i = 0; i < c.skills.size(); ++i)
        if ((!c.skills[i].rechargeOnExit || skill_ != int(i)) && stock_[i] < c.skills[i].stock && (recharge_[i] += dt) >= c.skills[i].cooldown) { ++stock_[i]; recharge_[i] = 0; }
    const float dx = pp->x - bp->x, dz = pp->z - bp->z, distance = std::hypot(dx, dz);
    const float gap = std::max(0.f, distance - c.radius - c.targetRadius);  // surface distance between the bodies
    const float toTarget = std::atan2(-dx, -dz);
    // Root-motion drivers need a heading before choosing their first movement clip.
    // Otherwise Face() is only reached after an attack and a distant Beetle idles forever.
    if (!c.motor && !facing_) facing_ = game::Yaw(boss).value_or(toTarget);
    float hpFraction = float((*hp)[0]) / float(std::max(1, (*hp)[1]));
    if (c.phaseHealth) {
        const float upper = transition_ ? c.transitions[transition_ - 1].belowHp : 1.f;
        const float lower = transition_ < c.transitions.size() ? c.transitions[transition_].belowHp : 0.f;
        hpFraction = std::clamp((hpFraction - lower) / std::max(.001f, upper - lower), 0.f, 1.f);
    }
    UpdateAim(dt, boss, player, c);
    UpdateSight(dt, V3{bp->x, bp->y + std::max(1.f, 2.f * c.radius), bp->z}, V3{pp->x, pp->y + 1.1f, pp->z}, c);
    // BaseAI.EvaluateSkillDrivers
    if ((driverTimer_ -= dt) <= 0) {
        int chosen = -1;
        auto eligible = [&](size_t i) {
            const auto& d = c.drivers[i];
            if (int(transition_) + 1 < d.firstPhase) return false;
            if (d.noRepeat && int(i) == driver_) return false;  // RoR2: a no-repeat driver is never selected twice in a row
            if (d.needsSight && !sight_) return false;
            if (d.maxTimes >= 0 && timesSelected_[int(i)] >= d.maxTimes) return false;
            if (d.skill >= 0 && d.requireReady && (stock_[size_t(d.skill)] <= 0 || skill_ == d.skill)) return false;
            if (hpFraction < d.minHp || hpFraction > d.maxHp) return false;
            return gap >= d.minDistance && gap <= d.maxDistance;
        };
        if (driver_ >= 0 && c.drivers[size_t(driver_)].next >= 0 && eligible(size_t(c.drivers[size_t(driver_)].next)))
            chosen = c.drivers[size_t(driver_)].next;  // nextHighPriorityOverride
        for (size_t i = 0; chosen < 0 && i < c.drivers.size(); ++i)
            if (eligible(i)) chosen = int(i);
        // Every movement driver of a few bodies wants sight (Void Jailer): walk out of cover instead of standing in it.
        for (size_t i = 0; chosen < 0 && !sight_ && i < c.drivers.size(); ++i)
            if (c.drivers[i].skill < 0 && c.drivers[i].move == Ror2Move::Chase) chosen = int(i);
        if (chosen != driver_) {
            if (driver_ >= 0) lastDriver_ = driver_;
            driver_ = chosen;
            if (chosen >= 0) {
                ++timesSelected_[chosen];
                if (!c.motor) strafeSign_ = Uniform(0, 1) < .5f ? -1.f : 1.f;
                last_ = c.drivers[size_t(chosen)].name;
                platform::log::Info("ai: {} driver {}", def.id, last_.empty() ? std::to_string(chosen) : last_);
            }
        }
        driverTimer_ = driver_ >= 0 && c.drivers[size_t(driver_)].hold > 0 ? c.drivers[size_t(driver_)].hold : Uniform(.16f, .2f);
    }
    const Ror2Driver* d = driver_ >= 0 ? &c.drivers[size_t(driver_)] : nullptr;
    // movement intent of the driver (unit direction in world space)
    float mx = 0, mz = 0;
    if (d && distance > 1e-3f) {
        const float nx = dx / distance, nz = dz / distance;
        // Reached the target: hold until it gets away again. The body's limbs (hit capsules) touch the target at its
        // reach, and root motion keeps carrying it through the clip's blend-out, so stop there - but never short of the
        // closest chasing attack's band (the Beetle headbutts from 0.35 m).
        const float stopGap = std::min(c.reach - c.radius + .15f + c.moveSpeed * d->moveScale * .15f, c.closeBand * .8f);
        // The hold releases before the target leaves the closest attack's band: a knockback that leaves the body just
        // outside it must not strand it there (Beetle stood 0.58 m away after a headbutt, band 0.35 m, forever).
        if (c.motor) {
            // RoR2's local navigator keeps steering into the target until the bodies touch (the Lemurian bites from
            // contact); the motor decelerates over a few centimetres instead of shoving the player
            if (gap < .1f) chaseHold_ = true;
            else if (gap > .35f) chaseHold_ = false;
        } else if (gap < stopGap) chaseHold_ = true;
        else if (gap > std::min(stopGap + .65f, std::max(stopGap + .05f, c.closeBand))) chaseHold_ = false;
        if (c.swimmer) chaseHold_ = false;  // a swimmer never parks over the target: it overshoots and swims back
        if (d->move == Ror2Move::Chase && !chaseHold_) { mx = nx; mz = nz; }
        else if (d->move == Ror2Move::Flee) { mx = -nx; mz = -nz; }
        else if (d->move == Ror2Move::Strafe) {
            // EntityStates.AI.Walker.Combat.UpdateAI: the move target is 10 m to the side of the line to the target
            // (Cross(up, toTarget) x strafeDirection); the direction only flips when the local navigator is obstructed.
            if (!c.motor && (strafeTimer_ -= dt) <= 0) { strafeTimer_ = Uniform(1.f, 3.f); if (Uniform(0, 1) < .35f) strafeSign_ = -strafeSign_; }
            mx = -nz * strafeSign_; mz = nx * strafeSign_;
        }
    }
    if (c.alwaysMove && facing_) {  // worm: forward along its heading; the heading steers toward the target
        mx = -std::sin(*facing_); mz = -std::cos(*facing_);
    }
    const bool wantsMove = (mx != 0 || mz != 0);
    // A step that keeps moving (gesture over the run) carries the body its clip's whole travel: chasing into a target
    // closer than that ran the body through the player, shoving it, then back (2026-10-12: Lemurian bites at 1.2 m with
    // 4.5 m of run under them). Such steps play in place; strafing / fleeing steps keep their travel.
    auto stepMoves = [&](int skill, int step) {
        if (!wantsMove || !d || d->move != Ror2Move::Chase) return wantsMove;
        const auto& st = c.skills[size_t(skill)].steps[size_t(step)];
        // out of reach it keeps closing in (Imp slashes from 3.8 m and must arrive), within reach it plants; the attack
        // only starts from one of those two bands (connects())
        (void)st;
        return gap > c.reach + .3f;
    };
    // travel direction relative to the facing: 0 forward, 1 back, 2 left, 3 right (locomotion / step variants)
    int moveDir = 0;
    if (wantsMove && facing_) {
        // motor bodies aim at the target during a skill (CharacterBody aim timer): the step's travel direction is
        // relative to that aim
        const float rel = Wrap(std::atan2(-mx, -mz) - (c.motor ? toTarget : *facing_));
        moveDir = std::abs(rel) <= Pi / 4 ? 0 : std::abs(rel) >= 3 * Pi / 4 ? 1 : rel > 0 ? 2 : 3;
    }
    // skill activation (the driver holds the skill button); past a step's priority window (RoR2 InterruptPriority)
    // another ready skill cuts the running one short, as RoR2's state machine lets it
    // BaseAI.hasAimConfirmation: the AI's aim vector (not the body's facing - a strafing Void Jailer faces its travel)
    // within acos(0.95) of the direction to the target's bullseye
    bool aimed = !d || !d->aimConfirm;
    if (!aimed && aimDir_) {
        const V3 desired = Norm(V3{pp->x - bp->x, pp->y + 1.1f - (bp->y + 1.f), pp->z - bp->z});
        aimed = Dot(*aimDir_, desired) >= .95f;
    }
    const bool interruptible = skill_ >= 0 && stepTime_ >= c.skills[size_t(skill_)].steps[size_t(step_)].interruptAfter;
    // A chasing melee gesture over the run (Imp DoubleSlash, Lemurian bite) starts only from a gap where it connects:
    // within reach (it plants and hits) or far enough that the run up to the strike arrives (stepMoves). In between it
    // planted 1-2 m short and swung at the air ("attacks don't land unless I walk up into him", owner 2026-10-22).
    auto connects = [&](int skill) {
        const auto& st = c.skills[size_t(skill)].steps[0];
        if (st.root || st.moveClips[0] < 0 || !d || d->move != Ror2Move::Chase) return true;
        const float runToStrike = c.moveSpeed * std::max(.4f, d->moveScale) * st.track;
        return gap <= c.reach + .3f || gap >= runToStrike * .8f;
    };
    // A standing ground body attacks only once it roughly faces the target (bodies no longer snap around in the
    // wind-up): the walking turn (UpdateShuffle) brings it round first. Moving bodies turn with their legs.
    // A blast around the body reaches every side, so it needs no facing (Imp Overlord's ground pound never started while
    // the player circled it: the standing turn stayed more than 45 degrees behind).
    const auto allRound = [&](int skill) {
        bool any = false;
        for (const auto& st : c.skills[size_t(skill)].steps)
            for (const auto& h : st.hits) {
                if (h.kind != Ror2Hit::Kind::Blast) return false;
                any = true;
            }
        return any;
    };
    const bool faced = c.flyer || wantsMove || (d && d->skill >= 0 && allRound(d->skill)) || !facing_ || std::abs(Wrap(toTarget - *facing_)) < 45.f * Pi / 180;
    if (forced_.empty() && (skill_ < 0 || (interruptible && d && d->skill != skill_)) && d && d->skill >= 0 && !d->abstain && aimed && faced && (sight_ || !d->fireNeedsSight) &&
        stock_[size_t(d->skill)] > 0 && connects(d->skill)) {
        if (skill_ >= 0) platform::log::Info("ai: {} {} interrupted by {}", def.id, c.skills[size_t(skill_)].name, c.skills[size_t(d->skill)].name);
        skill_ = d->skill; step_ = 0;
        --stock_[size_t(skill_)];
        aimTimer_ = 2.f;  // BaseState.StartAimMode / CharacterBody.SetAimTimer(2): the body faces its aim
        StartStep(boss, def, stepMoves(skill_, 0), moveDir);
    }
    if (!forced_.empty() && skill_ < 0) {
        for (size_t i = 0; i < c.skills.size(); ++i)
            if (c.skills[i].name == forced_) {
                platform::log::Info("ai: {} forced skill {}", def.id, forced_);
                skill_ = int(i); step_ = 0;
                StartStep(boss, def, false, moveDir);
            }
        forced_.clear();
    }
    // the locomotion variant of the driver (move input scale / sprint) and the clip for a travel direction
    const Ror2LocoSet* set = &c.loco;
    if (d && (d->moveScale < .99f || d->sprint))
        for (const auto& s : c.locoSets)
            if (s.sprint == d->sprint && std::abs(s.scale - d->moveScale) < .01f) set = &s;
    auto dirClip = [&](const Ror2LocoSet& s, int k) { return k == 0 ? s.forward : k == 1 ? s.back : k == 2 ? s.left : s.right; };
    bool moving = wantsMove;
    if (skill_ >= 0) {
        const auto& skill = c.skills[size_t(skill_)];
        const auto& step = skill.steps[size_t(step_)];
        stepTime_ += dt;
        spinning_ = false;
        RunEffects(dt, boss, player, step);
        if (!step.hits.empty()) RunHits(boss, player, step, c);
        if (step.root) moving = false;  // Body-layer state: its clip (root motion: lunges, slides, dashes) moves the body
        // A gesture whose legs walk under it (moving copy) steers like walking; a standing attack turns only in its
        // wind-up (until the first strike, at most 240 deg/s), then keeps its heading.
        const bool walkingGesture = movingGesture_ && moving && !step.root;
        if (spinning_) {}  // the spin effect owns the heading
        else if (walkingGesture) Face(boss, toTarget, dt, c.turnSpeed);
        else if (stepTime_ < std::min(step.track, firstStrike_)) Face(boss, toTarget, dt, std::min(c.turnSpeed, 240.f));
        // Past the tracking window the body keeps its heading. Without this write the engine turned attacking bodies
        // back toward a stale native heading at ~180 deg/s (2026-10-12 traces: Mithrix slams / sprint bashes and Beetle
        // Guard slams swung 90-160 deg away from the player mid-attack, hitting nothing).
        else if (facing_) game::SetYaw(boss, *facing_);
        // A blink is baked as a long root-motion dash (RoR2 Imp BlinkState: 25 m along the move input in 0.3 s): toward a
        // player 7-24 m away it ran through them and Nightreign's collision flung the player (owner 2026-10-22). RoR2
        // bodies barely collide - the blink ends at body contact instead.
        if (step.root && step.state.starts_with("Blink") && gap < 1.0f && stepTime_ > .05f) stepTime_ = step.duration;
        // A gesture over the run keeps carrying the body through its recovery: past the strike and at contact it ran
        // into the player and Nightreign's collision bounced it back ("rubber bands back and forth", Lemurian bite) -
        // the step ends there and the locomotion / chase hold takes over.
        if (movingGesture_ && stepTime_ > step.track + .1f && gap < c.reach + .1f) stepTime_ = step.duration;
        if (stepTime_ >= step.duration) {
            if (++step_ < int(skill.steps.size())) StartStep(boss, def, moving && stepMoves(skill_, step_), moveDir);
            else { skill_ = step_ = -1; requested_ = -1; }
        }
    }
    // RoR2 CharacterMotor: the velocity follows the move vector (x walk speed) with the body's acceleration and
    // moves the Havok proxy (native collision / ground). Body-layer steps keep their clip's root motion (dashes).
    int want = c.idle;
    if (c.motor) {
        const bool rootStep = skill_ >= 0 && c.skills[size_t(skill_)].steps[size_t(step_)].root;
        const float scaleIn = d ? d->moveScale : 1.f;
        // turn in place by a turn clip (driveFromRootRotation bodies): CharacterDirection's target is the aim while the
        // aim timer runs, else the move vector
        bool turning = false;
        if (skill_ < 0 && !c.turns.empty())
            turning = UpdateTurn(dt, boss, def, aimTimer_ > 0 || !wantsMove ? toTarget : std::atan2(-mx, -mz));
        else if (turn_) { turn_ = nullptr; requested_ = -1; }
        // Standing (no skill, no move input): no turning in place without feet moving. A small offset is ignored; a
        // larger one walks the body around toward the target (a slow forward step while it turns), RoR2's ground bodies
        // having no turn-in-place clips. Flyers drift-turn slowly instead.
        const bool standing = skill_ < 0 && !wantsMove && !turning && !rootStep;
        const bool shuffle = standing && !c.flyer && UpdateShuffle(toTarget);
        if (rootStep) {
            motorRelease();
        } else {
            float lmx = turning ? 0.f : mx, lmz = turning ? 0.f : mz;
            if (shuffle && facing_) { lmx = -std::sin(*facing_) * .45f; lmz = -std::cos(*facing_) * .45f; }
            if (c.swimmer && facing_ && wantsMove && skill_ < 0) { lmx = -std::sin(*facing_); lmz = -std::cos(*facing_); }  // swim along the heading (momentum)
            if (skill_ >= 0 && stepLocksMotor_) {  // the step's clip decides the travel (see StartStep)
                if (stepDir_ < 0 || !facing_) lmx = lmz = 0;
                else {
                    const float off = stepDir_ == 0 ? 0.f : stepDir_ == 1 ? Pi : stepDir_ == 2 ? Pi / 2 : -Pi / 2;
                    const float travel = *facing_ + off;
                    lmx = -std::sin(travel); lmz = -std::cos(travel);
                }
            }
            float walk = c.moveSpeed * (d && d->sprint ? c.sprint : 1.f) * scaleIn;
            if (!c.flyer && !c.alwaysMove && !shuffle && d && d->move == Ror2Move::Chase &&
                (skill_ < 0 || !stepLocksMotor_ || stepDir_ == 0)) {
                const float alignment = distance > .001f ? (lmx * dx + lmz * dz) / distance : 0.f;
                walk = GroundChaseSpeed(walk, c.acceleration, gap, alignment);
            }
            const float tx = lmx * walk, tz = lmz * walk;
            const float ex = tx - velX_, ez = tz - velZ_, el = std::hypot(ex, ez), a = c.acceleration * dt;
            if (el <= a) { velX_ = tx; velZ_ = tz; }
            else { velX_ += ex / el * a; velZ_ += ez / el * a; }
            // LocalNavigator.wasObstructedLastUpdate: the body is not getting anywhere (a wall, the player) -> strafe flips
            // progress over half-second windows (the physics position does not move every frame): commanded travel that
            // the body did not make means the navigator is obstructed
            obstructed_ += dt;
            expected_ += std::hypot(velX_, velZ_) * dt;
            if (!motorPos_) motorPos_ = std::array<float, 2>{bp->x, bp->z};
            if (obstructed_ >= .5f) {
                const float moved = std::hypot(bp->x - (*motorPos_)[0], bp->z - (*motorPos_)[1]);
                if (expected_ > .8f && moved < .25f * expected_ && moved < 10.f && d && d->move == Ror2Move::Strafe) strafeSign_ = -strafeSign_;
                obstructed_ = 0;
                expected_ = 0;
                motorPos_ = std::array<float, 2>{bp->x, bp->z};
            }
            if (MotorHooks()) {
                g_motor.setVelocity(boss, game::Vec3{velX_, 0, velZ_});
                motorOn_ = true;
            }
            if (std::hypot(velX_, velZ_) > .5f) travelYaw_ = std::atan2(-velX_, -velZ_);
            else travelYaw_.reset();
        }
        // CharacterDirection: toward the aim while the aim timer runs (attacks), else toward the move vector
        if (turning) {
            want = turn_ ? turn_->clip : c.idle;
        } else if (skill_ < 0) {
            if (wantsMove) Face(boss, aimTimer_ > 0 ? toTarget : std::atan2(-mx, -mz), dt, c.swimmer ? 120.f : c.turnSpeed);
            else if (shuffle) Face(boss, toTarget, dt, c.turnSpeed * .5f);
            else if (c.flyer) FlyerFace(boss, toTarget, dt, c.turnSpeed);
            else if (facing_) game::SetYaw(boss, *facing_);
        }
        // the walk cycle for the velocity relative to the facing (RoR2's forwardSpeed / rightSpeed blend tree), the
        // locomotion set whose move scale matches the speed
        const float speed = std::hypot(velX_, velZ_);
        moving = !rootStep && !turning && speed > std::max(.25f, .15f * c.moveSpeed * scaleIn);
        if (moving && facing_) {
            const float rel = Wrap(std::atan2(-velX_, -velZ_) - *facing_);
            const float centre = locoDir_ == 0 ? 0 : locoDir_ == 1 ? Pi : locoDir_ == 2 ? Pi / 2 : -Pi / 2;
            if (std::abs(Wrap(rel - centre)) > Pi / 4 + .17f)  // ~10 deg hysteresis around each 90 deg sector
                locoDir_ = std::abs(rel) <= Pi / 4 ? 0 : std::abs(rel) >= 3 * Pi / 4 ? 1 : rel > 0 ? 2 : 3;
            const float ratio = speed / std::max(.01f, c.moveSpeed);
            const Ror2LocoSet* best = &c.loco;
            float bestErr = std::abs(ratio - 1.f);
            for (const auto& s : c.locoSets) {
                const float target = s.scale * (s.sprint ? c.sprint : 1.f);
                if (std::abs(ratio - target) < bestErr - .05f) { best = &s; bestErr = std::abs(ratio - target); }
            }
            want = dirClip(*best, locoDir_);
            if (want < 0) want = dirClip(c.loco, locoDir_);
            if (want < 0) want = best->forward >= 0 ? best->forward : c.loco.forward;
            if (want < 0) want = c.idle;
        }
    } else if (moving && facing_) {
        const float travel = std::atan2(-mx, -mz), rel = Wrap(travel - *facing_);
        const int k = std::abs(rel) <= Pi / 4 ? 0 : std::abs(rel) >= 3 * Pi / 4 ? 1 : rel > 0 ? 2 : 3;
        // The worm steers hard only at a target it sees within 60 degrees of its heading. Past that it swings wide and
        // comes round again. (90 deg/s stands for the source's 90 to 180: this body turns as one piece. The wide 40 is an
        // estimate.)
        const float wormTurn = sight_ && std::abs(Wrap(toTarget - *facing_)) <= Pi / 3 ? 90.f : 40.f;
        const bool faceTravel = c.alwaysMove || (d && d->move == Ror2Move::Chase) || dirClip(*set, k) < 0;
        if (skill_ < 0) Face(boss, faceTravel ? (c.alwaysMove ? toTarget : travel) : toTarget, dt,
                             c.alwaysMove ? std::min(c.turnSpeed, wormTurn) : c.turnSpeed);
        want = faceTravel ? set->forward : dirClip(*set, k);
        if (want < 0) want = c.loco.forward;
        if (want < 0) want = c.idle;
    } else if (skill_ < 0) {
        // standing: as for motor bodies, a larger turn walks (root-motion walk clip) instead of rotating in place
        if (!c.flyer && UpdateShuffle(toTarget)) {
            Face(boss, toTarget, dt, c.turnSpeed * .5f);
            if (set->forward >= 0) want = set->forward;
        } else if (c.flyer) FlyerFace(boss, toTarget, dt, c.turnSpeed);
        else if (facing_) game::SetYaw(boss, *facing_);
    }
    Trace(dt, boss, player, def, moveDir, gap);
    if ((traceTimer_ -= dt) <= 0) {  // once a second: state + measured travel (root motion check)
        const float travelled = tracePos_ ? std::hypot(bp->x - (*tracePos_)[0], bp->z - (*tracePos_)[1]) / (1.f - traceTimer_) : 0.f;
        traceTimer_ = 1.f;
        tracePos_ = std::array<float, 2>{bp->x, bp->z};
        platform::log::Info("ai: {} trace boss ({:.2f},{:.2f}) player ({:.2f},{:.2f}) gap {:.2f} driver {} skill {} travel {:.2f} m/s dy {:.2f} anim {}",
                            def.id, bp->x, bp->z, pp->x, pp->z, gap,
                            d ? (d->name.empty() ? std::to_string(driver_) : d->name) : std::string("-"),
                            skill_ >= 0 ? c.skills[size_t(skill_)].steps[size_t(step_)].state : std::string("-"),
                            travelled, bp->y - pp->y, cur ? cur->id : -1);
    }
    if (skill_ >= 0 && c.skills[size_t(skill_)].steps[size_t(step_)].clip >= 0) return;  // the step owns the animation
    // locomotion animation
    locoHold_ -= dt;
    if (turn_) {}  // the turn clip plays out
    else if (moving) { locoHold_ = .3f; movingFor_ += dt; stopLeft_ = 0; }
    else if (c.motor && c.stop >= 0 && (movingFor_ >= .4f || stopLeft_ > 0)) {
        // the run ends through RoR2's stop transition (after real travel only: a brief shuffle goes straight to idle)
        if (movingFor_ > 0) {
            const AnimDef* sa = Anim(def, c.stop);
            stopLeft_ = sa ? sa->duration : 0.f;
            movingFor_ = 0;
        }
        if ((stopLeft_ -= dt) > 0) want = c.stop;
    }
    else if (locoHold_ > 0 && requested_ >= 0 && requested_ != c.idle) { want = requested_; movingFor_ = 0; }  // no walk / idle flicker
    else movingFor_ = 0;
    const AnimDef* a = Anim(def, want);
    const bool ended = cur && cur->id == want && cur->length > 0 && cur->time >= cur->length - .05f;
    const bool lost = cur && cur->id != want && requestedTime_ > .3f;
    if (want != requested_ || (a && a->loop && ended && want != c.idle) || (lost && want != c.idle)) Request(boss, def, want, true);
}

}  // namespace nbl::lab
