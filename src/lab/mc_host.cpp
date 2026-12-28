#include "lab/mc_host.hpp"
#include "game/chars.hpp"

#include <algorithm>
#include <cmath>
#include <deque>
#include <vector>

#include "lab/mc_ai.hpp"
#include "lab/scaling.hpp"
#include "platform/log.hpp"

namespace nbl::lab::mc_host {
namespace {
using game::Vec3;
// The strike clip's attack window is 0.0-0.1 s; the host stays on the spot a little longer, then goes back to its park.
constexpr float kStrikeHold = .3f;

struct Pending { std::string clip; Vec3 at, velocity; std::vector<int32_t> effects; float hold = kStrikeHold; };
// One invisible host per strike set: minecraft.impact (Minecraft / Valheim / HELLDIVERS 2) and minecraft.impact_ror2
// (Risk of Rain 2 hit runtime) - one host's animation graph has ~110 request slots.
struct Host {
    game::Tracked chr;
    const BossDef* def = nullptr;
    Vec3 park;
    std::deque<Pending> queue;
    float striking = 0;      // > 0 while the host stands on a strike point
    float sinceStrike = 10;
    int strikes = 0;
    std::vector<int32_t> baselineEffects;
};
std::vector<Host> g_hosts;
Vec3 g_anchor;  // the main actor's position this frame (parks are relative to it: Havok re-centres move everything)

int Request(const Host& h, const std::string& clip) {
    if (!h.def) return -1;
    for (const auto& a : h.def->animations)
        if (a.name == "Minecraft " + clip) return a.request;
    return -1;
}

void Park(Host& h) {
    if (!scaling::Apply(h.chr.chr, h.baselineEffects))
        platform::log::Warn("mc_host: failed to restore baseline stat effects");
    game::SetPosition(h.chr.chr, {g_anchor.x + h.park.x, g_anchor.y + h.park.y, g_anchor.z + h.park.z});
    if (const int idle = Request(h, "Idle"); idle >= 0) game::RequestAnimation(h.chr.chr, idle);
}
}  // namespace

void Attach(uintptr_t chr, const BossDef* def, const Vec3& park) {
    std::erase_if(g_hosts, [&](const Host& h) { return h.def && def && h.def->id == def->id; });
    Host h;
    h.chr = game::Track(chr);
    h.def = def;
    h.park = park;
    h.baselineEffects = scaling::Capture(chr).value_or(std::vector<int32_t>{});
    g_hosts.push_back(std::move(h));
    platform::log::Info("mc_host: impact host {} ready (NpcParam {})", def ? def->id : std::string("?"), game::NpcParam(chr));
}

void Detach(const std::string& id) {
    for (auto it = g_hosts.begin(); it != g_hosts.end();) {
        if (!id.empty() && (!it->def || it->def->id != id)) { ++it; continue; }
        if (it->chr.valid()) { game::SetHp(it->chr.chr, 0); game::chars::ReleaseDebugActor(it->chr); }
        it = g_hosts.erase(it);
    }
}

bool Attached(const std::string& id) {
    return std::any_of(g_hosts.begin(), g_hosts.end(), [&](const Host& h) {
        return h.chr.valid() && (id.empty() || (h.def && h.def->id == id));
    });
}

void Strike(const std::string& clip, const Vec3& at, const Vec3& velocity, uintptr_t source, float spacing) {
    const auto it = std::find_if(g_hosts.begin(), g_hosts.end(), [&](const Host& h) { return h.chr.valid() && Request(h, clip) >= 0; });
    if (it == g_hosts.end()) {
        platform::log::Warn("mc_host: no attached host carries strike {}", clip);
        return;
    }
    Host& h = *it;
    // LivingEntity.invulnerableTime: a hit within 10 ticks of the last one does nothing (a fang line, a volley)
    if (h.sinceStrike < spacing) return;
    h.sinceStrike = 0;
    const auto effects = source ? scaling::Capture(source) : std::optional{h.baselineEffects};
    if (!effects) {
        platform::log::Warn("mc_host: source scaling unreadable; strike skipped");
        return;
    }
    // the host holds the strike spot until its 0.1 s attack window has passed (shorter for fast ticks)
    if (h.queue.size() < 8) h.queue.push_back({clip, at, velocity, *effects, std::clamp(spacing, .12f, kStrikeHold)});
}

void Tick(float dt, const Vec3& anchor) {
    g_anchor = anchor;
    for (Host& h : g_hosts) {
        h.sinceStrike += dt;
        if (!h.chr.valid()) {
            h.queue.clear();
            continue;
        }
        if (h.striking > 0 && (h.striking -= dt) <= 0) Park(h);
        if (h.striking > 0 || h.queue.empty()) continue;
        const Pending p = h.queue.front();
        h.queue.pop_front();
        const int request = Request(h, p.clip);
        const auto player = game::Position(game::MainPlayer());
        if (request < 0 || !player) continue;
        if (!scaling::Apply(h.chr.chr, p.effects)) {
            platform::log::Warn("mc_host: could not inherit source stat effects; strike skipped");
            scaling::Apply(h.chr.chr, h.baselineEffects);
            continue;
        }
        // stand `stand_off_m` back along the flight, facing along it: the strike's attack sphere sits that far in front
        // of the host's chest, on the player, while the host's own capsules stay clear of the player's body
        float len = std::hypot(p.velocity.x, p.velocity.z), dx = p.velocity.x, dz = p.velocity.z;
        if (len < 1e-4f) dx = 0, dz = -1, len = 1;
        const float back = h.def && h.def->minecraft ? h.def->minecraft->Num("stand_off_m", 1.6f) : 1.6f;
        game::SetPosition(h.chr.chr, {player->x - dx / len * back, player->y, player->z - dz / len * back});
        game::SetYaw(h.chr.chr, std::atan2(-dx, -dz));
        game::RequestAnimation(h.chr.chr, request);
        h.striking = p.hold;
        platform::log::Info("mc_host: strike #{} {} at ({:.2f}, {:.2f}, {:.2f})", ++h.strikes, p.clip, p.at.x, p.at.y, p.at.z);
    }
}

}  // namespace nbl::lab::mc_host
