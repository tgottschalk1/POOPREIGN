// Nightwatch call-ins, engine side (see callins.hpp).
#include "lab/callins.hpp"
#include "lab/callins_native.hpp"
#include "lab/callins_rules.hpp"

#include <array>
#include <chrono>
#include <cmath>
#include <cstdlib>
#include <filesystem>
#include <format>
#include <fstream>
#include <map>
#include <mutex>
#include <set>

#include <imgui.h>
#include <nlohmann/json.hpp>

#include "game/camera.hpp"
#include "game/chars.hpp"
#include "game/chr.hpp"
#include "game/layout.hpp"
#include "game/memory.hpp"
#include "lab/arena2d.hpp"
#include "lab/audio.hpp"
#include "lab/ground.hpp"
#include "lab/nw_fx.hpp"
#include "lab/nw_bodies.hpp"
#include "game/ray.hpp"
#include "lab/hk_run.hpp"
#include "lab/hollow_knight.hpp"
#include "lab/leveling.hpp"
#include "lab/mhw_weapon.hpp"
#include "lab/terraria.hpp"
#include "platform/log.hpp"
#include "poopreign/items.hpp"
#include "poopreign/native_bridge.hpp"

namespace nbl::lab::callins {
namespace {
namespace fs = std::filesystem;
namespace log = platform::log;
using Json = nlohmann::json;

constexpr size_t kKinds = kKeys.size();
// Native bullets of one strike (rows of our own whose effect is one of Nightreign's; docs/GUNS_V2.md, "Native effects").
struct Native {
    int32_t blast = 0;                 // carries the hit: reaction, posture, a little damage
    std::vector<int32_t> with;         // only looks: dust, more fire, at the centre
    int32_t ring = 0, ringCount = 0;   // only looks: around the centre at 0.55 of the radius
    int32_t fire = 0, shell = 0, land = 0;  // burning ground; what falls; a dud's impact
    float shellSpeed = 90;
};
struct Config {
    bool loaded = false, on = false;
    std::array<Spec, kKinds> spec;
    std::array<int32_t, kKinds> marker{};
    std::array<Native, kKinds> native;
    std::array<float, 15> curve = kLevelCurve;
    std::map<std::string, std::wstring> sounds;  // name -> absolute path
    std::array<int32_t, kKinds> award{};            // lab: effect that hands out the item
    std::set<int> enemies, bosses;               // NpcParam ids that may be hurt (the passive items use the same list)
} g_cfg;

CallIn g_call;
Waiting g_wait;
std::array<Marker, kKinds> g_markers;
uint64_t g_player = 0;                 // handle: another one = a load, the old positions mean nothing
std::optional<game::Vec3> g_lastPos;
void (*g_refill)() = nullptr;
float g_refillIn = 0;
int g_loop = 0;                        // hearth / beam loop voice
bool g_probe = false;                  // the landing point still needs its ground height (thrown at no foe)
float g_probeIn = 0;
std::vector<float> g_markY;            // ground height of every blast centre
int g_probeNext = 0;                   // strikes: which centre is measured next
bool g_whistled = false;               // the heavy bomb's long whistle
uint32_t g_seed = 0;                   // another one for every throw
float g_shake = 0, g_shakeT = 0;       // metres, seconds
void (*g_setShake)(float, float) = nullptr;
struct Later { float in; int32_t bullet; P3 at; };
std::vector<Later> g_later;            // native bullets that start a moment later
struct Dying { uint64_t id; float in; };
std::vector<Dying> g_dying;            // left at 1 HP so that the native blast takes the last of it and throws the body

struct Foe { uintptr_t chr = 0; int hp = 0; bool boss = false; };
std::vector<Body> g_bodies;
std::map<uint64_t, Foe> g_foes;

struct Flash { P3 at; float radius = 1, age = 0, life = 0.5f; uint32_t seed = 0; };
struct Shot { P3 from, to; float age = 0; };
struct Mark { P3 at; float left = 0; };
struct Spear { P3 at; float age = 0; };   // the spike's flash
std::vector<Flash> g_flashes;
std::vector<Shot> g_shots;
std::vector<Spear> g_spears;

struct Picture {
    bool on = false;
    std::optional<game::Camera> cam;
    CallIn::Phase phase = CallIn::Phase::Off;
    Spec spec;
    P3 beacon;
    std::vector<Mark> marks;           // blast centres still to come
    bool shells = true;                // draw what falls ourselves: no native one
    P3 beam;
    std::optional<P3> aim;
    std::vector<Rocket> rockets;
    std::vector<Spear> spears;
    float warning = 0, t = 0;
    std::vector<Flash> flashes;
    std::vector<Shot> shots;
} g_picture;
std::mutex g_pictureMutex;

P3 To(const game::Vec3& v) { return {v.x, v.y, v.z}; }
game::Vec3 From(const P3& p) { return {p.x, p.y, p.z}; }

std::optional<Json> ReadJson(const fs::path& p) {
    std::ifstream f(p);
    if (!f) return std::nullopt;
    return Json::parse(f);
}

void Load(const std::wstring& root) {
    if (g_cfg.loaded) return;
    g_cfg.loaded = true;
    try {
        const fs::path dir = fs::path(root) / "data";
        const auto ids = ReadJson(dir / "nightwatch_ids.json"), data = ReadJson(dir / "nightwatch_callins.json");
        if (!ids || !data) { log::Info("callins: no nightwatch data in this package, strikes are off"); return; }
        const Json& table = data->contains("callins") ? data->at("callins") : *data;
        const Json effects = ids->value("effects", Json::object());
        int found = 0;
        for (size_t i = 0; i < kKinds; ++i) {
            const std::string key = kKeys[i];
            Spec s = Default(Kind(i));
            if (table.contains(key)) {
                const Json& j = table.at(key);
                if (const auto k = KindOf(j.value("kind", key))) if (*k != s.kind) s = Default(*k);  // the pattern may be swapped in the data
                if (s.kind == Kind::Marching) { s.rows = j.value("rows", s.rows); s.blasts = s.rows * j.value("shells", std::max(1, s.blasts / std::max(1, s.rows))); }
                else s.blasts = j.value("shells", s.blasts);
                s.width = j.value("width", s.width); s.area = j.value("area", s.area); s.fuse = j.value("fuse", s.fuse);
                s.speed = j.value("speed", s.speed); s.homing = j.value("homing", s.homing);
                s.delay = j.value("delay", s.delay); s.radius = j.value("radius", s.radius); s.blasts = j.value("blasts", s.blasts);
                s.length = j.value("length", s.length); s.interval = j.value("interval", s.interval);
                s.duration = j.value("duration", s.duration); s.range = j.value("range", s.range); s.rate = j.value("rate", s.rate);
                s.damage = j.value("damage", s.damage); s.edge = j.value("edge", s.edge); s.share = j.value("share_hit", s.share); s.heal = j.value("heal", s.heal);
                s.throwRange = j.value("throw_range", s.throwRange); s.throwAhead = j.value("throw_ahead", s.throwAhead);
                s.hitEffect = j.value("hit_effect", s.hitEffect);
                g_cfg.award[i] = j.value("award", 0);
            }
            g_cfg.spec[i] = Sane(s);
            if (effects.contains(key)) {
                const Json& e = effects.at(key);
                g_cfg.marker[i] = e.is_number_integer() ? e.get<int32_t>() : e.is_object() ? e.value("use", 0) : 0;
            }
            found += g_cfg.marker[i] > 0;
        }
        if (data->contains("level_curve")) g_cfg.curve = data->at("level_curve").get<std::array<float, 15>>();
        if (const auto fx = ReadJson(dir / "nightwatch_fx.json"); fx && fx->contains("sounds"))
            for (const auto& [name, file] : fx->at("sounds").items())
                if (file.is_string()) {
                    const std::string f = file.get<std::string>();
                    const fs::path p = fs::path(root) / "mod" / fs::path(std::u8string(f.begin(), f.end()));
                    if (fs::exists(p)) g_cfg.sounds[name] = p.wstring();
                }
        // "native_rows": the regulation holds the strikes' bullets. Without it nothing is started and our own drawings show.
        int native = 0;
        if (const auto fx = ReadJson(dir / "nightwatch_fx.json"); data->value("native_rows", false) && fx && fx->contains("native")) {
            const Json& strikes = fx->at("native").at("strikes");
            for (size_t i = 0; i < kKinds; ++i) {
                if (!strikes.contains(kKeys[i])) continue;
                const Json& j = strikes.at(kKeys[i]);
                Native& n = g_cfg.native[i];
                n.blast = j.value("blast", 0); n.with = j.value("with", n.with); n.ring = j.value("ring", 0); n.ringCount = std::clamp(j.value("ring_count", 0), 0, 12);
                n.fire = j.value("fire", 0); n.shell = j.value("shell", 0); n.land = j.value("land", 0); n.shellSpeed = std::max(1.f, j.value("shell_speed", n.shellSpeed));
                native += n.blast > 0;
            }
        }
        if (const auto src = ReadJson(dir / "poopreign/items_sources.json")) {
            g_cfg.enemies = src->at("enemies").get<std::set<int>>();
            if (src->contains("bosses")) g_cfg.bosses = src->at("bosses").get<std::set<int>>();
        }
        g_cfg.on = found > 0;
        log::Info("callins: {} of {} markers, {} with native effects, {} sounds, {} enemy ids{}", found, kKinds, native, g_cfg.sounds.size(), g_cfg.enemies.size(),
                  g_cfg.enemies.empty() ? " (no items_sources.json: call-ins hurt nobody)" : "");
    } catch (const std::exception& e) {
        g_cfg.on = false;
        log::Warn("callins: disabled: {}", e.what());
    }
}

int Voice(const std::string& name, const P3& at, bool loop = false) {
    const auto it = g_cfg.sounds.find(name);
    if (it == g_cfg.sounds.end()) return 0;
    const float d = g_lastPos ? Flat(To(*g_lastPos), at) : 0;
    const float volume = std::clamp(1.f - (d - 6) / 60, 0.15f, 1.f);
    return audio::PlayVoice(it->second, volume, 1, loop);
}
int Voice(const std::string& name, const char* other, const P3& at, bool loop = false) { return Voice(g_cfg.sounds.contains(name) ? name : std::string(other), at, loop); }
void StopLoop() { if (g_loop) audio::StopVoice(g_loop); g_loop = 0; }

bool Carrier(uintptr_t chr) { return hollow_knight::IsProxy(chr) || terraria::IsProxy(chr) || hk_run::IsHost(chr); }

}  // namespace

bool MayHurt(const game::chars::Info& c) {
    if (c.player || c.maxHp <= 1 || c.hp <= 0 || c.npcParam == poopreign::items::pageNpc || !g_cfg.enemies.contains(c.npcParam) || Carrier(c.chr)) return false;
    if (const auto* b = poopreign::native::Find(c.npcParam))
        if (b->registry.starts_with("tung.") || !poopreign::native::CanDrive(*b, c.chr)) return false;
    if (const auto& layout = game::L(); layout.chrDebugFlagsVerified)
        if (const auto debug = game::DebugFlags(c.chr); !debug || (*debug & (layout.flagNoDamage | layout.flagNoHit))) return false;  // a protected phase
    return true;
}

namespace {
// Everyone near the player or the beacon. A foe needs an NpcParam id of the addon's enemy list: merchants, allies and
// spirits are not on it. Same exclusions as the passive items (dormant bodies, Tung, stand-ins of a 2D fight).
void Collect(const P3& me) {
    g_bodies.clear();
    g_foes.clear();
    auto all = game::chars::All();
    if (all.empty()) { game::chars::Discover(); all = game::chars::All(); }
    for (const auto& c : all) {
        const P3 at = To(c.pos);
        if (Flat(at, me) > 90 && !(g_call.active() && Flat(at, g_call.at()) <= 60)) continue;
        const uint64_t id = game::Handle(c.chr);
        if (!id || id == UINT64_MAX) continue;
        if (c.player) { g_bodies.push_back({id, at, c.hp > 0, true}); g_foes[id] = {c.chr, c.hp}; continue; }
        if (!MayHurt(c)) continue;
        const bool boss = g_cfg.bosses.contains(c.npcParam);
        const auto size = nw_bodies::Of(c.npcParam);
        g_bodies.push_back({id, at, true, false, size.radius, size.height, float(c.maxHp)});
        g_foes[id] = {c.chr, c.hp, boss};
    }
}

// spare: a native blast hits the same foe in a moment; it takes the last hit point, so the body falls as from a real blow.
bool Hurt(uint64_t id, float damage, int effect, bool spare = false) {
    const auto it = g_foes.find(id);
    if (it == g_foes.end()) return false;
    Foe& f = it->second;
    const auto body = std::find_if(g_bodies.begin(), g_bodies.end(), [&](const Body& b) { return b.id == id; });
    if (body == g_bodies.end() || !callins::Foe(*body)) return false;
    const auto hp = game::Hp(f.chr);
    if (!hp || (*hp)[0] <= 0) return false;
    bool keep = f.boss;
    if (const auto& layout = game::L(); layout.chrDebugFlagsVerified) {
        const auto debug = game::DebugFlags(f.chr);
        if (!debug || (*debug & (layout.flagNoDamage | layout.flagNoHit))) return false;  // invulnerable now
        keep |= (*debug & layout.flagNoDead) != 0;
    }
    const int left = After((*hp)[0], damage, keep || spare);
    if (spare && !keep && left == 1 && std::none_of(g_dying.begin(), g_dying.end(), [&](const Dying& d) { return d.id == id; })) g_dying.push_back({id, 0.4f});
    if (left == (*hp)[0] || !game::SetHp(f.chr, left)) return false;
    game::DirectHit(f.chr, (*hp)[0] - left);
    mhw_weapon::PassiveDamage(f.chr, left);  // else the weapon code takes the loss for a second hit and undoes it
    if (left > 0 && effect > 0) game::ApplySpEffect(f.chr, effect);
    f.hp = left;
    body->alive = left > 0;
    return true;
}

float Damage() {
    const auto data = leveling::PlayerGameData();
    const int level = data ? game::Read<int32_t>(data + 0x68).value_or(1) : 1;
    return g_call.spec().damage * AtLevel(g_cfg.curve, level);
}

// The game's own collision first (from 2.5 m up, so a roof or a tree crown above does not count; 9 m when the ground climbs),
// else the picture's depth, which only knows what is on the screen.
float GroundY(const P3& at, float fallback) {
    for (const float up : {2.5f, 9.f})
        if (const auto h = game::ray::Cast({at.x, fallback + up, at.z}, {at.x, fallback - 14, at.z})) return h->at.y;
    return ground::Height(at.x, fallback + 6, at.z, 14).value_or(fallback);
}
// The first probe only starts the depth readback, so heights are asked again while the beacon flies and warns.
void ProbeGround(float dt) {
    const auto phase = g_call.phase();
    if ((g_probeIn -= dt) > 0 || (phase != CallIn::Phase::Flight && phase != CallIn::Phase::Warning)) return;
    g_probeIn = 0.15f;
    if (phase == CallIn::Phase::Flight && g_probe) g_call.SetHeight(GroundY(g_call.at(), g_call.at().y));
    if (!Planned(g_call.spec().kind)) return;
    const int n = g_call.spec().blasts;
    g_markY.resize(size_t(std::max(0, n)), g_call.at().y);
    if (Strike(g_call.spec().kind)) {  // up to 100 centres: a few at a time, round and round
        for (int k = 0; k < std::min(n, 10); ++k, ++g_probeNext) {
            const int i = g_probeNext % n;
            g_markY[size_t(i)] = GroundY(g_call.blast(i), g_call.at().y);
        }
        return;
    }
    for (int i = 0; i < n; ++i) {
        float& y = g_markY[size_t(i)];
        const float before = i ? g_markY[size_t(i) - 1] : g_call.at().y;  // uphill the line climbs step by step
        y = i ? GroundY(g_call.blast(i), before) : before;
    }
}
P3 OnGround(P3 at, int index) {
    if (size_t(index) < g_markY.size()) at.y = g_markY[size_t(index)];
    return at;
}

// --- native effects and the shake ---
const P3 kFrom{0.359f, 0.910f, 0.214f};  // shells come from here, a little off the vertical
const Native& Rows() { return g_cfg.native[size_t(g_call.spec().kind)]; }
bool Fire(int32_t bullet, const P3& at, const P3& way = {0, 0, 1}) { return bullet > 0 && native::Spawn(bullet, From(at), From(way)); }
void Shake(const P3& at, float radius) { if (g_lastPos) g_shake = std::max(g_shake, ShakeAt(Flat(To(*g_lastPos), at), radius)); }
void ShakeTick(float dt) {
    if (g_shake <= 0) return;
    g_shake *= std::exp(-5 * dt);
    g_shakeT += dt;
    if (g_shake < 0.003f) g_shake = 0;
    if (g_setShake) g_setShake(g_shake * std::sin(g_shakeT * 71), g_shake * std::sin(g_shakeT * 97 + 1));
}
// One explosion: damage first, then the native bullet that throws and staggers. Our own fire only where there is none.
void Explode(const P3& at, uint64_t target, int index, const P3& me) {
    const Spec& s = g_call.spec();
    const Native& n = Rows();
    const P3 up{at.x, at.y + 0.15f, at.z};
    const bool native = Fire(n.blast, up);
    int hits = 0;
    const float damage = Damage();
    for (const auto& h : BlastHits(g_bodies, at, s.radius, damage, s.edge, s.share)) if (h.id != target) hits += Hurt(h.id, h.damage, s.hitEffect, native);
    if (target) {
        const auto body = std::find_if(g_bodies.begin(), g_bodies.end(), [&](const Body& b) { return b.id == target; });
        hits += Hurt(target, std::max(damage, body == g_bodies.end() ? 0.f : s.share * body->power), s.hitEffect, native);
    }
    if (native) {
        for (const int32_t b : n.with) Fire(b, up);
        for (int i = 0; i < n.ringCount; ++i) {
            const float a = 6.2831853f * float(i) / float(n.ringCount), r = s.radius * 0.55f;
            P3 p{at.x + std::cos(a) * r, 0, at.z + std::sin(a) * r};
            p.y = GroundY(p, at.y) + 0.15f;
            g_later.push_back({0.04f + 0.03f * float(i % 3), n.ring, p});
        }
        if (n.fire) g_later.push_back({0.1f, n.fire, up});
    } else {
        static uint32_t seed = 0;
        g_flashes.push_back({at, s.radius, 0, nw_fx::Scene::BlastLife(s.radius), ++seed});
        Voice(s.radius > 4 ? "blast_big" : "blast_small", at);
    }
    if (s.kind == Kind::Judgement) { g_spears.push_back({at}); Voice("st_spike", "blast_big", at); }
    if (s.kind == Kind::Widowbell && native) Voice("blast_big", at);  // our own low boom under the native ones
    Shake(at, s.kind == Kind::Judgement ? 8 : s.radius);
    if (!Strike(s.kind) || s.blasts <= 25) log::Info("callins: blast {} at ({:.1f}, {:.1f}, {:.1f}), {} hit, {:.1f} m away{}", index + 1, at.x, at.y, at.z, hits, Flat(at, me), native ? ", native" : "");
}

void Throw(Kind kind, uintptr_t player, const P3& me) {
    const Spec& s = g_cfg.spec[size_t(kind)];
    const game::Vec3 near = From(me);
    if (game::ray::Filters().empty()) game::ray::Calibrate(near);
    const auto cam = game::MainCamera(&near);
    const float yaw = game::Yaw(player).value_or(0);
    P3 dir{-std::sin(yaw), 0, -std::cos(yaw)};
    if (cam) {
        const float n = std::hypot(cam->forward.x, cam->forward.z);
        if (n > 0.05f) dir = {cam->forward.x / n, 0, cam->forward.z / n};
    }
    P3 to{me.x + dir.x * s.throwAhead, me.y, me.z + dir.z * s.throwAhead};
    const Body* foe = cam && kind != Kind::Hearth ? AimedFoe(g_bodies, me, To(cam->position), To(cam->forward), s.throwRange) : nullptr;
    if (foe) to = foe->pos;  // its own height: a ground probe there would find the foe's back
    else to.y = GroundY(to, me.y);
    if (!g_call.Start(s, {me.x, me.y + 1.5f, me.z}, to, ++g_seed ^ uint32_t(std::chrono::steady_clock::now().time_since_epoch().count()))) return;
    g_whistled = false;
    g_probeNext = 0;
    g_probe = !foe;
    g_probeIn = 0;
    g_markY.clear();
    Voice("beacon_throw", me);
    log::Info("callins: {} thrown at ({:.1f}, {:.1f}, {:.1f}), {:.1f} m, {}", kKeys[size_t(kind)], to.x, to.y, to.z, Flat(me, to), foe ? "aimed foe" : "no foe in view");
}

void Handle(const Event& e, uintptr_t player, const P3& me) {
    const Spec& s = g_call.spec();
    switch (e.type) {
    case Event::Type::Landed:
        Voice("beacon_land", e.at);
        if (Strike(s.kind)) Voice("st_rumble", "warning", e.at);
        else if (s.blasts > 0) Voice("warning", e.at);
        break;
    case Event::Type::Ready:
        if (s.kind == Kind::Hearth) { StopLoop(); g_loop = Voice("hearth_loop", e.at, true); g_refillIn = 0; }
        if (s.kind == Kind::Skylance) { StopLoop(); g_loop = Voice("st_beam", "hearth_loop", e.at, true); Voice("st_spike", "blast_small", e.at); Shake(e.at, 5); }
        if (s.kind == Kind::Widowbell) { Fire(Rows().land, e.at); Voice("st_thud", "beacon_land", e.at); Shake(e.at, 3); }
        break;
    case Event::Type::Falling: {
        const P3 at = OnGround(e.at, e.index);
        if (const Native& n = Rows(); n.shell) {
            const float far = n.shellSpeed * e.in;
            Fire(n.shell, {at.x + kFrom.x * far, at.y + kFrom.y * far, at.z + kFrom.z * far}, {-kFrom.x, -kFrom.y, -kFrom.z});
        }
        if (s.kind == Kind::Titan || (s.kind == Kind::Marching && e.index % std::max(1, s.blasts / s.rows) == 0) || (s.kind == Kind::Scatter && e.index % 5 == 0)) Voice("st_whistle", at);
        break;
    }
    case Event::Type::Launch: Voice("st_rocket", "beacon_throw", me); break;
    case Event::Type::Burn: {
        const Native& n = Rows();
        const bool column = e.index % 2 == 0 && Fire(n.blast, {e.at.x, e.at.y + 0.1f, e.at.z});  // a pillar of fire stands for over a second
        if (e.index % 4 == 1) Fire(n.fire, {e.at.x, e.at.y + 0.1f, e.at.z});
        for (const auto& h : BlastHits(g_bodies, e.at, s.radius, Damage(), s.edge, s.share)) Hurt(h.id, h.damage, s.hitEffect, column);
        Shake(e.at, 0.5f);
        break;
    }
    case Event::Type::Blast: Explode(Planned(s.kind) ? OnGround(e.at, e.index) : e.at, e.target, e.index, me); break;
    case Event::Type::Shot:
        if (Hurt(e.target, Damage(), s.hitEffect)) {
            g_shots.push_back({{g_call.at().x, g_call.at().y + 1.9f, g_call.at().z}, {e.at.x, e.at.y + 1, e.at.z}});
            Voice("lantern_shot", g_call.at());
        }
        break;
    case Event::Type::Heal:
        for (const auto& b : g_bodies) {
            if (!Heals(b, e.at, s.radius)) continue;
            const auto it = g_foes.find(b.id);
            const auto hp = it != g_foes.end() ? game::Hp(it->second.chr) : std::nullopt;
            if (!hp) continue;
            if (const int to = Healed((*hp)[0], (*hp)[1], e.heal); to != (*hp)[0]) game::SetHp(it->second.chr, to);
            if (it->second.chr == player && g_refill && g_refillIn <= 0) { g_refill(); g_refillIn = 3; }
        }
        break;
    case Event::Type::Ended:
        StopLoop();
        log::Info("callins: {} over ({:.1f} m from the player)", kKeys[size_t(s.kind)], Flat(e.at, me));
        break;
    }
}

void Reset(const char* why) {
    if (g_call.active() || g_wait.size()) log::Info("callins: stopped ({})", why);
    g_call.Stop();
    g_wait.Clear();
    for (auto& m : g_markers) m.Forget();
    g_flashes.clear();
    g_shots.clear();
    g_spears.clear();
    g_later.clear();
    g_dying.clear();
    if (g_shake > 0 && g_setShake) g_setShake(0, 0);
    g_shake = 0;
    StopLoop();
}

void Publish(const P3* me) {
    Picture p;
    p.on = me && (g_call.active() || !g_flashes.empty() || !g_shots.empty() || !g_spears.empty());
    if (p.on) {
        const game::Vec3 near = From(*me);
        p.cam = game::MainCamera(&near);
        p.phase = g_call.phase();
        p.spec = g_call.spec();
        p.beacon = g_call.beacon();
        p.warning = g_call.warning();
        p.t = g_call.t();
        if (Planned(p.spec.kind) && (p.phase == CallIn::Phase::Warning || p.phase == CallIn::Phase::Running))
            for (int i = g_call.fired(); i < p.spec.blasts; ++i) p.marks.push_back({OnGround(g_call.blast(i), i), g_call.landsIn(i)});
        p.shells = !(Rows().shell && !native::Off());
        p.beam = g_call.beam();
        p.aim = g_call.aim();
        p.rockets = g_call.rockets();
        p.spears = g_spears;
        p.flashes = g_flashes;
        p.shots = g_shots;
    }
    std::lock_guard lock(g_pictureMutex);
    g_picture = std::move(p);
}
}  // namespace

void Tick(float dt, bool menuOpen, const std::wstring& root) {
    Load(root);
    if (!g_cfg.on || !(dt > 0)) return;
    const uintptr_t player = game::MainPlayer();
    const auto pos = game::Position(player);
    if (!player || !pos) { if (g_player) Reset("no player"); g_player = 0; g_lastPos.reset(); Publish(nullptr); return; }
    const uint64_t handle = game::Handle(player);
    if (const auto hp = game::Hp(player); hp && (*hp)[0] <= 0 && (g_call.active() || g_wait.size())) Reset("the player died");
    if (handle != g_player) { Reset("new player body"); g_player = handle; }
    else if (g_lastPos && Flat(To(*pos), To(*g_lastPos)) > 60) Reset("the player was moved far away");
    else if (arena2d::Active()) Reset("2D fight");
    g_lastPos = pos;
    const P3 me = To(*pos);

    const auto effects = game::ActiveSpEffects(player);
    for (size_t i = 0; i < g_markers.size(); ++i) {
        if (g_cfg.marker[i] <= 0) continue;
        const auto present = effects ? std::optional<bool>(std::find(effects->begin(), effects->end(), g_cfg.marker[i]) != effects->end()) : std::nullopt;
        if (!g_markers[i].Update(present)) continue;
        game::RemoveSpEffect(player, g_cfg.marker[i]);
        g_wait.Push(Kind(i));
        log::Info("callins: {} used{}", kKeys[i], g_call.active() ? " (waits for the one that runs)" : "");
    }
    for (auto& f : g_flashes) f.age += dt;
    for (auto& s : g_shots) s.age += dt;
    std::erase_if(g_flashes, [](const Flash& f) { return f.age >= f.life; });
    std::erase_if(g_shots, [](const Shot& s) { return s.age >= 0.12f; });
    for (auto& f : g_spears) f.age += dt;
    std::erase_if(g_spears, [](const Spear& f) { return f.age >= 0.7f; });
    for (auto& l : g_later) if ((l.in -= dt) <= 0) Fire(l.bullet, l.at);
    std::erase_if(g_later, [](const Later& l) { return l.in <= 0; });
    ShakeTick(dt);
    if (g_call.active() || g_wait.size() || !g_dying.empty()) {
        Collect(me);
        for (auto& d : g_dying) if ((d.in -= dt) <= 0) {  // the native blast missed: finish it ourselves
            const auto it = g_foes.find(d.id);
            if (const auto hp = it != g_foes.end() ? game::Hp(it->second.chr) : std::nullopt; hp && (*hp)[0] == 1) Hurt(d.id, 10, 0);
        }
        std::erase_if(g_dying, [](const Dying& d) { return d.in <= 0; });
        if (!menuOpen && !arena2d::Busy())
            if (const auto next = g_wait.Next(g_call.active())) Throw(*next, player, me);
        ProbeGround(dt);
        g_refillIn = std::max(0.f, g_refillIn - dt);
        if (g_call.spec().kind == Kind::Widowbell && g_call.phase() == CallIn::Phase::Warning && !g_whistled && g_call.landsIn(0) <= 1.5f) { g_whistled = true; Voice("st_whistle_big", g_call.at()); }
        for (const auto& e : g_call.Tick(std::min(dt, 0.25f), g_bodies)) Handle(e, player, me);
    }
    Publish(&me);
}

bool Inject(const std::string& key) {
    if (!g_cfg.on) return false;
    if (key == "stop") { Reset("asked"); return true; }
    if (key.starts_with("give:")) {
        const auto k = KindOf(key.substr(5));
        const auto player = game::MainPlayer();
        return k && player && g_cfg.award[size_t(*k)] && game::ApplySpEffect(player, g_cfg.award[size_t(*k)]);
    }
    if (key.starts_with("native:")) {  // one bullet row 8 m ahead, to look at an effect: native:30900001
        const auto player = game::MainPlayer();
        const auto at = game::Position(player);
        if (!player || !at) return false;
        const float yaw = game::Yaw(player).value_or(0);
        const P3 to{at->x - std::sin(yaw) * 8, at->y, at->z - std::cos(yaw) * 8};
        return Fire(std::atoi(key.c_str() + 7), {to.x, GroundY(to, at->y) + 0.15f, to.z});
    }
    const auto kind = KindOf(key);
    if (kind) g_wait.Push(*kind);
    return kind.has_value();
}

void Recenter(float dx, float dz) {
    g_call.Shift(dx, dz);
    if (g_lastPos) g_lastPos->x += dx, g_lastPos->z += dz;
    for (auto& f : g_flashes) f.at.x += dx, f.at.z += dz;
    for (auto& f : g_spears) f.at.x += dx, f.at.z += dz;
    for (auto& l : g_later) l.at.x += dx, l.at.z += dz;
    g_shots.clear();
}

void SetRefill(void (*refill)()) { g_refill = refill; }
void SetShake(void (*shake)(float right, float up)) { g_setShake = shake; }

bool Running() { return g_call.active(); }
std::string Describe() {
    if (!g_cfg.on) return "call-ins off (no data)";
    if (!g_call.active()) return std::format("call-ins idle, {} waiting", g_wait.size());
    const char* phase = g_call.phase() == CallIn::Phase::Flight ? "flying" : g_call.phase() == CallIn::Phase::Warning ? "warning" : "running";
    return std::format("call-in {} {} t {:.2f} at ({:.1f}, {:.1f}, {:.1f}), {} bodies, {} waiting", kKeys[size_t(g_call.spec().kind)], phase,
                       g_call.t(), g_call.at().x, g_call.at().y, g_call.at().z, g_bodies.size(), g_wait.size());
}

// In the overlay's world pass: hidden by what stands in front of it.
void Draw() {
    Picture p;
    {
        std::lock_guard lock(g_pictureMutex);
        p = g_picture;
    }
    if (!p.on || !p.cam) return;
    const ImGuiIO& io = ImGui::GetIO();
    nw_fx::Scene fx(*p.cam, io.DisplaySize.x, io.DisplaySize.y);
    const game::Vec3 at = From(p.beacon);
    const auto phase = p.phase;
    if (phase == CallIn::Phase::Flight || phase == CallIn::Phase::Warning) fx.Beacon(at, p.t, phase == CallIn::Phase::Warning);
    if (phase == CallIn::Phase::Warning && p.spec.blasts == 0 && !Strike(p.spec.kind)) fx.Ring(at, std::max(0.8f, std::min(p.spec.radius, 5.f) * p.warning), {0.03f, 0.42f, 0.36f}, 0.6f);
    const bool warns = phase == CallIn::Phase::Warning, runs = phase == CallIn::Phase::Running;
    const nw_fx::Col red{0.9f, 0.13f, 0.02f}, amber{0.75f, 0.2f, 0.025f};
    if (Strike(p.spec.kind)) {
        const float r = p.spec.radius;
        if ((warns || runs) && p.spec.area > 0) fx.Ring(at, p.spec.area + r * 0.5f, red, (warns ? 0.25f + 0.35f * p.warning : 0.45f) * (0.85f + 0.15f * std::sin(p.t * 8)));
        for (const auto& m : p.marks) {
            const game::Vec3 g = From(m.at);
            const float ahead = p.spec.kind == Kind::Widowbell ? 99.f : p.spec.kind == Kind::IronRain ? 0.f : 1.4f;  // rapid fire: the circle is mark enough
            if (m.left < ahead) {
                fx.Ring(g, r, amber, 0.3f + 0.3f * std::clamp(1 - m.left, 0.f, 1.f));
                if (m.left > 0) fx.Ring(g, r * (1 + 0.6f * std::min(m.left, 1.5f)), red, 0.45f);  // closes in on the moment it lands
            }
            if (p.spec.kind == Kind::Widowbell) fx.Bomb(g, m.left, std::max(0.f, -m.left / std::max(0.05f, p.spec.fuse)));
            else if (p.shells) fx.Meteor(g, m.left, r > 4 ? 1.7f : r > 3 ? 0.8f : 0.45f);
        }
        if (p.spec.kind == Kind::Skylance) {
            if (warns) { fx.Ring(at, r * (2.2f - 1.2f * p.warning), red, 0.6f); fx.Pillar(at, r * 0.08f, p.t, 0.2f + 0.5f * p.warning); }
            if (runs) { fx.Ring(From(p.beam), r, red, 0.4f); fx.Pillar(From(p.beam), r, p.t, std::min({1.f, p.t / 0.25f, (p.spec.duration - p.t) / 0.4f})); }
        }
        if (p.aim && (warns || runs)) {
            const game::Vec3 a = From(*p.aim);
            fx.Ring(a, warns ? 1.6f + 3 * (1 - p.warning) : 1.6f, red, 0.75f);
            if (p.spec.kind == Kind::Judgement) fx.Pillar(a, 0.12f, p.t, 0.7f * p.warning);
        }
        for (const auto& k : p.rockets) fx.Rocket(From(k.pos), From(k.dir), k.age, uint32_t(k.index));
        p.marks.clear();
    }
    for (const auto& s : p.spears) fx.Spear(From(s.at), s.age, 0.7f);
    for (const auto& mark : p.marks) {
        const game::Vec3 m = From(mark.at);
        fx.Ring(m, p.spec.radius, {0.75f, 0.2f, 0.025f}, 0.2f + 0.4f * p.warning);
        if (p.warning < 1) fx.Ring(m, p.spec.radius * (1.02f - p.warning), {0.9f, 0.13f, 0.02f}, 0.5f);  // closes in on the moment of the blast
        fx.Meteor(m, mark.left, p.spec.radius > 4 ? 1.7f : 0.8f);
    }
    if (phase == CallIn::Phase::Running && !Strike(p.spec.kind) && p.spec.duration > 0) {
        const float left = std::clamp((p.spec.duration - p.t) / 2, 0.f, 1.f);  // fades in its last two seconds
        if (p.spec.kind == Kind::Lantern) fx.Lantern(at, p.t, left);
        else { fx.Ring(at, p.spec.radius, {0.75f, 0.2f, 0.025f}, 0.3f * left); fx.Brazier(at, p.t, left); }
    }
    for (const auto& s : p.shots) {
        const float left = 1 - s.age / 0.12f;
        fx.Beam(From(s.from), From(s.to), 0.05f, {2.f, 0.8f, 0.15f}, left);
        fx.Glow(From(s.from), 0.5f, {2.4f, 1.15f, 0.3f}, left);
        fx.Glow(From(s.to), 0.4f, {1.05f, 0.27f, 0.03f}, left);
    }
    for (const auto& f : p.flashes) fx.Blast(From(f.at), f.radius, f.age, f.seed);
    fx.Submit();
}

}  // namespace nbl::lab::callins
