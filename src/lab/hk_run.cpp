#include "lab/hk_run.hpp"
#include "lab/hk_run_state.hpp"
#include "lab/arena2d.hpp"
#include "lab/hollow_knight.hpp"
#include "lab/terraria.hpp"

#include <algorithm>
#include <filesystem>
#include <fstream>
#include <vector>
#include <nlohmann/json.hpp>
#include "game/chars.hpp"
#include "platform/log.hpp"

namespace nbl::lab::hk_run {
namespace {
using game::Vec3;
namespace fs = std::filesystem;
struct HostDef {
    int npc = 0;
    std::string boss, arena, map;
    float floorY = 500, landX = 0, landY = 500;  // in the map piece's frame
    std::string terraria, fallback;  // Terraria boss key, and the Hollow Knight arena that stands in without tModLoader
    float hp = 0, hit = 0;
};
constexpr float kNaturalDeath = .75f;
// kNear: anywhere in the last circle. The host is invisible, so nobody walks up to it, and the map ends an unclaimed one after 45 s:
// at 45 m a player thrown 56 m away skipped the night boss (2026-12-25).
constexpr float kNear = 100, kPoll = .5f, kDrop = 2.5f, kStray = 1.5f, kBehind = 8;
std::vector<HostDef> defs;
int ready = 0, claim = 0, kill = 0, multiplayer = 0;
Machine machine;
Landing landing;
const HostDef* def = nullptr;
game::Tracked host;
Vec3 base, hostLocal, returnLocal;   // base: the map piece's origin in live space; the locals are relative to it
float yaw = 0, returnYaw = 0, floorWorld = 0, poll = 0;
bool reportedMulti = false;

const char* Name(State s) {
    constexpr const char* names[] = {"idle", "landing", "loading", "fighting", "won", "settling", "ending", "down", "cooldown"};
    return names[int(s)];
}
bool HasEffect(int id) { return host.valid() && game::HasSpEffect(host.chr, id).value_or(false); }

bool warming = false;  // a Terraria host is loaded: its worker starts long before the fight

void FindHost() {
    bool seen = false;
    for (const auto& c : game::chars::All()) {
        if (c.player || c.hp <= 0) continue;
        const auto it = std::find_if(defs.begin(), defs.end(), [&](const HostDef& d) { return d.npc == c.npcParam; });
        if (it != defs.end() && !it->terraria.empty() && terraria::Available()) { seen = warming = true; terraria::Warm(it->terraria); }
        if (it == defs.end() || !game::HasSpEffect(c.chr, ready).value_or(false)) continue;
        const auto at = game::Position(c.chr);
        const auto facing = game::Yaw(c.chr);
        if (!at || !facing) continue;
        host = game::Track(c.chr); def = &*it; base = *at; yaw = *facing; hostLocal = {}; reportedMulti = false;
        platform::log::Info("hk run: {} host of {} is ready at ({:.2f},{:.2f},{:.2f}) yaw {:.3f}", def->boss, def->map, base.x, base.y, base.z, yaw);
        return;
    }
    if (warming && !seen) { warming = false; terraria::Cool(); }
}

// Havok re-centres in 8 m steps and takes every character along; the host never moves by itself, so it shows the shift.
void ServiceHost() {
    const auto at = game::Position(host.chr);
    if (!at) return;
    const Vec3 want = ToWorld(base, yaw, hostLocal);
    const float sx = std::round((at->x - want.x) / 8) * 8, sz = std::round((at->z - want.z) / 8) * 8;
    if ((sx != 0 || sz != 0) && std::hypot(at->x - want.x - sx, at->z - want.z - sz) < .75f) {
        base.x += sx; base.z += sz;
        arena2d::ShiftPending({sx, 0, sz});
        platform::log::Info("hk run: frame shifted ({:.0f},{:.0f})", sx, sz);
    } else if (std::hypot(at->x - want.x, at->y - want.y, at->z - want.z) > .5f && hostLocal.y > 0) game::SetPosition(host.chr, want);
}

void MoveHost(const Vec3& local) {
    hostLocal = local;
    if (host.valid()) game::SetPosition(host.chr, ToWorld(base, yaw, local));
}

void Teleport(const Vec3& at) {
    const uintptr_t player = game::MainPlayer();
    if (player && game::SetPosition(player, at)) arena2d::NoteTeleport();
}

void ToGround() {
    const auto at = game::Position(game::MainPlayer());
    if (at && at->y > base.y + 100) {
        Teleport(ToWorld(base, 0, {returnLocal.x, returnLocal.y + .1f, returnLocal.z}));
        game::SetYaw(game::MainPlayer(), returnYaw);
        platform::log::Info("hk run: player returned to the ground");
    }
    MoveHost({});
}

// Until the 2D constraint takes over, keep the player on the spot: the deck's edge is 500 m high.
void Hold(bool onDeck) {
    const uintptr_t player = game::MainPlayer();
    const auto at = game::Position(player);
    if (!at) return;
    const Vec3 spot = ToWorld(base, yaw, {def->landX, 0, 0});
    if (std::hypot(at->x - spot.x, at->z - spot.z) > kStray || (onDeck && at->y < landing.last - 1))
        Teleport({spot.x, onDeck ? landing.last + .1f : at->y, spot.z});
}

void Do(Act act) {
    const uintptr_t player = game::MainPlayer();
    switch (act) {
    case Act::None: return;
    case Act::Up: {
        const auto at = game::Position(player), live = game::Position(host.chr);
        if (!at || !live) return;
        base = *live; hostLocal = {};
        returnLocal = {at->x - base.x, at->y - base.y, at->z - base.z};
        returnYaw = game::Yaw(player).value_or(0);
        game::ApplySpEffect(host.chr, claim);
        MoveHost({0, def->floorY, kBehind});   // stays inside the player's streaming range and the health bar's range
        landing.Start(base.y + def->landY);
        if (def->terraria.empty()) { if (const auto key = arena2d::BossKey(def->arena); !key.empty()) hollow_knight::Prepare(key); }
        Teleport(ToWorld(base, yaw, {def->landX, def->landY + kDrop, 0}));
        break;
    }
    case Act::Enter: {
        floorWorld = landing.last + def->floorY - def->landY;
        platform::log::Info("hk run: sky deck found at {:.3f}, expected {:.3f}", landing.last, landing.expected);
        MoveHost({0, floorWorld - base.y, kBehind});
        arena2d::DeckFrame deck{ToWorld({base.x, floorWorld, base.z}, yaw, {}), yaw, ToWorld(base, 0, returnLocal), returnYaw};
        std::string message, arena = def->arena;
        if (!def->terraria.empty()) {
            // No tModLoader, or its worker failed: a real Hollow Knight fight on the same deck, never a free win.
            if (terraria::Available()) terraria::SetBudget(def->hp, def->hit);
            else { arena = def->fallback; platform::log::Warn("hk run: no Terraria on this machine, {} takes the place of {}", arena, def->boss); }
        }
        if (!arena2d::Enter(message, arena, &deck)) platform::log::Warn("hk run: 2D fight refused: {}", message);
        break;
    }
    case Act::Release:
        if (arena2d::Busy()) arena2d::Leave(game::Hp(player).value_or(std::array<int32_t, 2>{0, 0})[0] > 0);
        [[fallthrough]];
    case Act::Ground: {
        const auto hp = game::Hp(player);
        if (hp && (*hp)[0] > 0) ToGround();
        else MoveHost({});
        break;
    }
    case Act::Kill:
        MoveHost({});
        if (host.valid()) {
            game::ApplySpEffect(host.chr, kill);   // the map lifts the immortality and ends the host after three seconds
            platform::log::Info("hk run: {} ended ({} failures)", def->boss, machine.failures);
        }
        break;
    }
}
}  // namespace

void Init(const std::wstring& root) {
    defs.clear();
    const auto path = fs::path(root) / L"data/poopreign/hk_manifest.json";
    if (!fs::exists(path)) return;
    try {
        std::ifstream in(path);
        const auto j = nlohmann::json::parse(in);
        const auto& e = j.at("effects");
        ready = e.at("ready"); claim = e.at("claim"); kill = e.at("kill"); multiplayer = e.at("multiplayer");
        for (const auto& h : j.at("hosts"))
            defs.push_back({h.at("npc"), h.at("boss"), h.at("arena"), h.at("map"), h.at("floor_y"), h.at("land_x"), h.at("land_y"),
                            h.value("terraria", std::string()), h.value("fallback", std::string()), h.value("fight_hp", 0.f), h.value("fight_hit", 0.f)});
        platform::log::Info("hk run: {} arenas", defs.size());
    } catch (const std::exception& ex) {
        defs.clear();
        platform::log::Warn("hk run: manifest refused: {}", ex.what());
    }
}

bool IsHost(uintptr_t chr) {
    return (host.valid() && host.chr == chr) || std::any_of(defs.begin(), defs.end(), [npc = game::NpcParam(chr)](const HostDef& d) { return d.npc == npc; });
}
bool Busy() { return machine.state == State::Landing || machine.state == State::Loading; }

void Tick(float dt, bool menuOpen) {
    if (defs.empty() || !std::isfinite(dt) || dt <= 0) return;
    if (!host.valid() && machine.state == State::Idle) {
        if ((poll -= dt) > 0) return;
        poll = kPoll;
        FindHost();
        if (!host.valid()) return;
    }
    const uintptr_t player = game::MainPlayer();
    const auto hp = game::Hp(player);
    const auto at = game::Position(player);
    const auto hostHp = host.valid() ? game::Hp(host.chr) : std::nullopt;
    Input in;
    in.ready = hostHp && (*hostHp)[0] > 0 && HasEffect(ready);
    in.alive = at && hp && (*hp)[0] > 0;
    if (in.ready) ServiceHost();
    in.near = in.alive && !menuOpen && std::hypot(at->x - base.x, at->z - base.z) < kNear;
    in.multi = in.ready && HasEffect(multiplayer);
    if (in.multi && !reportedMulti) {
        reportedMulti = true;
        platform::log::Info("hk run: several players, no 2D fight; the map ends the host by itself");
    }
    if (machine.state == State::Landing && in.alive) {
        landing.Feed(at->y, std::min(dt, .05f));
        in.landed = landing.landed; in.missed = landing.missed;
        if (!in.missed) Hold(false);
    }
    if (machine.state == State::Loading && in.alive && !arena2d::Active()) Hold(true);
    in.busy = arena2d::Busy(); in.active = arena2d::Active();
    auto fight = hollow_knight::GetProgress();
    if (const auto t = terraria::GetProgress()) fight = hollow_knight::FightProgress{t->share, t->ended};
    in.running = fight.has_value(); in.ended = fight && fight->ended;
    if (machine.state == State::Fighting && fight && hostHp) {
        const int want = HostHp(fight->ended ? 0 : fight->share, (*hostHp)[1]);
        if (want != (*hostHp)[0]) game::SetHp(host.chr, want);
    }
    // A script's forced death pays nobody (run test 2026-12-23): once the map has lifted the immortality the host dies of
    // empty health, which pays runes and drops the reward; the map's own kill after three seconds stays as the fallback.
    if (machine.state == State::Ending && machine.time > kNaturalDeath && hostHp && (*hostHp)[0] > 0) game::SetHp(host.chr, 0);
    const State before = machine.state;
    const Act act = machine.Step(in, dt);
    hollow_knight::SetHpGuard(machine.state == State::Fighting || machine.state == State::Won);
    terraria::SetHpGuard(machine.state == State::Fighting || machine.state == State::Won);
    if (before != machine.state) platform::log::Info("hk run: {} -> {}", Name(before), Name(machine.state));
    Do(act);
    if (before != State::Cooldown && machine.state == State::Cooldown && hostHp && host.valid()) game::SetHp(host.chr, (*hostHp)[1]);
    if (machine.state == State::Idle && !in.ready) { host.reset(); def = nullptr; terraria::SetBudget(0, 0); }
}
}  // namespace nbl::lab::hk_run
