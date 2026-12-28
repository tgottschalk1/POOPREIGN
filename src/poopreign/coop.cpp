#include "poopreign/coop.hpp"

#include <algorithm>
#include <array>
#include <cstring>
#include <filesystem>
#include <format>
#include <fstream>
#include <map>
#include <set>
#include <windows.h>
#include "game/chars.hpp"
#include "game/chr.hpp"
#include "game/layout.hpp"
#include "lab/mhw_weapon.hpp"
#include "platform/log.hpp"
#include "poopreign/items.hpp"

namespace nbl::poopreign::coop {
namespace {
namespace fs = std::filesystem;
namespace log = platform::log;

constexpr int kChannel = 7717, kFriends = 4;             // k_EFriendFlagImmediate
constexpr int kReliable = 8, kRestart = 32;              // k_nSteamNetworkingSend_*
constexpr uint32_t kApp = 2622380;
constexpr const char* kKey = "poopreign";
constexpr float kAlive = 20;  // a stutter or a loading screen of the other PC is no goodbye

// Steam's flat interface, as exported by the steam_api64.dll the game itself ships and has initialised
struct Identity { int32_t type = 0, size = 0; uint8_t data[128]{}; };
struct MessageHead { void* data; int32_t size; uint32_t connection; Identity peer; };
static_assert(sizeof(Identity) == 136 && offsetof(MessageHead, peer) == 16);
struct Steam {
    void *friends = nullptr, *user = nullptr, *messages = nullptr, *utils = nullptr;
    int (*friendCount)(void*, int) = nullptr;
    uint64_t (*friendAt)(void*, int, int) = nullptr;
    const char* (*friendName)(void*, uint64_t) = nullptr;
    const char* (*presence)(void*, uint64_t, const char*) = nullptr;
    void (*askPresence)(void*, uint64_t) = nullptr;
    bool (*setPresence)(void*, const char*, const char*) = nullptr;
    bool (*playing)(void*, uint64_t, void*) = nullptr;
    uint64_t (*id)(void*) = nullptr;
    int (*send)(void*, const Identity&, const void*, uint32_t, int, int) = nullptr;
    bool (*accept)(void*, const Identity&) = nullptr;
    int (*receive)(void*, int, void**, int) = nullptr;
    void (*setIdentity)(Identity*, uint64_t) = nullptr;
    uint64_t (*getIdentity)(const Identity*) = nullptr;
    void (*release)(void*) = nullptr;
    void (*relay)(void*) = nullptr;
    bool Ready() const { return friends && user && messages; }
};
struct Peer {
    std::string name;
    bool same = false;            // same build
    float heard = 1e9f;
    Run run;
    bool known = false;
    bool playing = false;         // Steam says they are in this game now
    int result = 1;               // last answer of Steam to a send
    uint32_t raid = 0;
};
struct State {
    bool enabled = false;
    Steam steam;
    uint64_t me = 0, build = 0;
    std::map<uint64_t, Peer> peers;
    float look = 0, sendIn = 0, retry = 0;
    int tries = 0;
    Run run;
    std::set<uint64_t> friends;   // seen in this game by Look
    bool haveRun = false, others = false;
    Health health;
    std::vector<Puppet> puppets;
    std::vector<Hit> out;
    std::vector<std::string> raids;
    uint32_t raid = 0;
    std::string raidId;
};
State g;

template <class F> bool Get(HMODULE dll, F& f, const char* name) {
    f = reinterpret_cast<F>(reinterpret_cast<void*>(GetProcAddress(dll, name)));
    if (!f) log::Warn("coop: steam_api64.dll has no {}", name);
    return f != nullptr;
}
void Connect() {
    const HMODULE dll = GetModuleHandleW(L"steam_api64.dll");
    if (!dll) return;
    auto& s = g.steam;
    void *(*friends)() = nullptr, *(*user)() = nullptr, *(*messages)() = nullptr, *(*utils)() = nullptr;
    if (!Get(dll, friends, "SteamAPI_SteamFriends_v017") || !Get(dll, user, "SteamAPI_SteamUser_v021") ||
        !Get(dll, messages, "SteamAPI_SteamNetworkingMessages_SteamAPI_v002") || !Get(dll, utils, "SteamAPI_SteamNetworkingUtils_SteamAPI_v004") ||
        !Get(dll, s.friendCount, "SteamAPI_ISteamFriends_GetFriendCount") || !Get(dll, s.friendAt, "SteamAPI_ISteamFriends_GetFriendByIndex") ||
        !Get(dll, s.friendName, "SteamAPI_ISteamFriends_GetFriendPersonaName") || !Get(dll, s.presence, "SteamAPI_ISteamFriends_GetFriendRichPresence") ||
        !Get(dll, s.askPresence, "SteamAPI_ISteamFriends_RequestFriendRichPresence") || !Get(dll, s.setPresence, "SteamAPI_ISteamFriends_SetRichPresence") ||
        !Get(dll, s.playing, "SteamAPI_ISteamFriends_GetFriendGamePlayed") || !Get(dll, s.id, "SteamAPI_ISteamUser_GetSteamID") ||
        !Get(dll, s.send, "SteamAPI_ISteamNetworkingMessages_SendMessageToUser") || !Get(dll, s.accept, "SteamAPI_ISteamNetworkingMessages_AcceptSessionWithUser") || !Get(dll, s.receive, "SteamAPI_ISteamNetworkingMessages_ReceiveMessagesOnChannel") ||
        !Get(dll, s.setIdentity, "SteamAPI_SteamNetworkingIdentity_SetSteamID64") || !Get(dll, s.getIdentity, "SteamAPI_SteamNetworkingIdentity_GetSteamID64") ||
        !Get(dll, s.release, "SteamAPI_SteamNetworkingMessage_t_Release") || !Get(dll, s.relay, "SteamAPI_ISteamNetworkingUtils_InitRelayNetworkAccess")) {
        g.enabled = false;
        return;
    }
    s.friends = friends(), s.user = user(), s.messages = messages(), s.utils = utils();
    if (!s.Ready()) return;
    g.me = s.id(s.user);
    if (s.utils) s.relay(s.utils);
    log::Info("coop: Steam link ready, build {:016x}", g.build);
}
// Friends who play this game right now and announce this mod
void Look() {
    auto& s = g.steam;
    s.setPresence(s.friends, kKey, std::format("{:016x}", g.build).c_str());  // again and again: the game clears its own
    for (auto& [_, p] : g.peers) p.playing = false;
    for (int i = 0, n = s.friendCount(s.friends, kFriends); i < n; ++i) {
        const uint64_t id = s.friendAt(s.friends, i, kFriends);
        alignas(8) std::array<uint64_t, 8> game{};  // FriendGameInfo_t, the game id comes first
        if (!s.playing(s.friends, id, game.data()) || uint32_t(game[0] & 0xFFFFFF) != kApp) continue;
        // Steam holds messages back until this side has sent or accepted: needed when only the other one sees a rich presence
        Identity who;
        s.setIdentity(&who, id);
        s.accept(s.messages, who);
        g.friends.insert(id);
        if (const auto known = g.peers.find(id); known != g.peers.end()) known->second.playing = true;
        const char* v = s.presence(s.friends, id, kKey);
        if (!v || !*v) { s.askPresence(s.friends, id); continue; }
        auto& p = g.peers[id];
        p.playing = true;
        const bool fresh = p.name.empty();
        if (const char* name = s.friendName(s.friends, id)) p.name = name;
        p.same = std::string(v) == std::format("{:016x}", g.build);
        if (fresh) log::Info("coop: another player with this mod found, {}", p.same ? "same build" : "OTHER BUILD");
    }
}
void Send() {
    auto& s = g.steam;
    Packet p{g.build, g.run, g.raid, g.raidId, {}};
    bool first = true;
    do {
        const size_t n = std::min<size_t>(g.out.size(), 60);
        p.hits.assign(g.out.begin(), g.out.begin() + n);
        g.out.erase(g.out.begin(), g.out.begin() + n);
        const auto raw = Encode(p);
        p.hits.clear();
        const auto bare = Encode(p);  // for a player who does not answer (yet): no hits that would arrive much later
        for (auto& [id, peer] : g.peers) {
            const bool live = peer.heard < kAlive;
            if (!peer.same || (!live && (!peer.playing || !first))) continue;
            Identity to;
            s.setIdentity(&to, id);
            const auto& data = live ? raw : bare;
            const int result = s.send(s.messages, to, data.data(), uint32_t(data.size()), kReliable | kRestart, kChannel);
            if (result != std::exchange(peer.result, result)) log::Info("coop: Steam's answer to sending is now {}", result);  // EResult, 1 = fine
        }
        first = false;
    } while (!g.out.empty());
}
// Health changed for another player: this game's items and weapons must not take it for a hit of their own (item effects
// would answer it, that damage would be sent back, and so on without end).
void Lower(uintptr_t chr, int hp, int left) {
    if (left == hp || !game::SetHp(chr, left)) return;
    items::OthersHit(game::Handle(chr), hp - left);
    lab::mhw_weapon::OthersHit(chr, hp - left);
}
void Strike(const Hit& h) {
    for (const auto& c : game::chars::All()) {
        if (c.player || c.hp <= 0 || game::Handle(c.chr) != h.key) continue;
        if (c.npcParam != h.npc) return;  // another body under the same handle
        int floor = c.maxHp < 3000 ? 0 : 1;  // a boss dies in the game that dealt the blow: its phases and rewards hang on that
        if (const auto& l = game::L(); l.chrDebugFlagsVerified)
            if (const auto flags = game::DebugFlags(c.chr)) {
                if (*flags & (l.flagNoDamage | l.flagNoHit)) return;
                if (*flags & l.flagNoDead) floor = 1;
            }
        Lower(c.chr, c.hp, std::clamp(c.hp - h.amount, floor, std::max(1, c.maxHp)));
        return;
    }
}
void Receive() {
    auto& s = g.steam;
    std::array<void*, 32> in{};
    for (int n; (n = s.receive(s.messages, kChannel, in.data(), int(in.size()))) > 0;) {
        for (int i = 0; i < n; ++i) {
            const auto* m = static_cast<const MessageHead*>(in[size_t(i)]);
            const uint64_t id = s.getIdentity(&m->peer);  // only friends in this game count, see below
            const auto p = id && m->size > 0 ? Decode(static_cast<const uint8_t*>(m->data), size_t(m->size)) : std::nullopt;
            s.release(in[size_t(i)]);
            if (!p || !g.friends.contains(id)) continue;
            auto& peer = g.peers[id];  // may be new: their rich presence is not always visible here
            if (peer.name.empty()) if (const char* name = s.friendName(s.friends, id)) peer.name = name;
            peer.same = p->build == g.build;
            if (!peer.same) continue;
            if (peer.heard > kAlive) log::Info("coop: linked (their run: loop {}, stage {})", p->run.loop, p->run.stage);
            const bool first = !peer.known;
            peer.heard = 0, peer.run = p->run, peer.known = true;
            if (p->raid != peer.raid && !first && !p->raidId.empty()) g.raids.push_back(p->raidId);
            peer.raid = p->raid;
            if (!SameWorld(p->run, g.run) && !(g.others && p->run.stage && g.run.stage)) continue;  // friends, but each in an expedition of his own
            for (const auto& h : p->hits) h.puppet ? g.health.Receive(h) : Strike(h);
        }
        if (n < int(in.size())) break;
    }
}
}  // namespace

void Init(const std::wstring& root) {
    g.enabled = GetModuleHandleW(L"cl_server_redirector.dll") != nullptr;
    if (!g.enabled) return;
    uint64_t h = 1469598103934665603ull;
    for (const char* f : {"bin/NightreignBossLab.dll", "mod/regulation.bin", "data/enemies.json", "data/poopreign/finales.json", "data/poopreign/loop_tables.json", "data/poopreign/roguelike.json"}) {
        std::ifstream in(fs::path(root) / f, std::ios::binary);  // the contents: a regulation often keeps its size
        std::vector<char> part(1 << 16);
        uint64_t size = 0;
        while (in) {
            in.read(part.data(), std::streamsize(part.size()));
            size += uint64_t(in.gcount());
            for (std::streamsize i = 0; i < in.gcount(); ++i) h = (h ^ uint8_t(part[size_t(i)])) * 1099511628211ull;
        }
        h = (h ^ size) * 1099511628211ull;
    }
    g.build = h;
    game::g_onDirectHit = [](uintptr_t chr, int amount) {
        if (!amount || !Linked() || std::any_of(g.puppets.begin(), g.puppets.end(), [&](const Puppet& p) { return p.chr == chr; })) return;
        if (const auto handle = game::Handle(chr); Shared(handle)) g.out.push_back({handle, amount, 0, game::NpcParam(chr)});
    };
    log::Info("coop: co-op launcher, build {:016x}", g.build);
}
bool Enabled() { return g.enabled; }
bool Linked() {
    return g.enabled && std::any_of(g.peers.begin(), g.peers.end(), [](const auto& p) { return p.second.same && p.second.heard < kAlive; });
}
bool Leader() {
    if (!g.haveRun) return true;
    for (const auto& [id, p] : g.peers)
        if (p.same && p.known && p.heard < kAlive && Leads(p.run, id, g.run, g.me)) return false;
    return true;
}
void SetRun(const Run& r) { g.run = r, g.haveRun = true; }
std::optional<Run> LeaderRun() {
    if (!g.haveRun) return {};
    const Run* best = nullptr;
    uint64_t bestId = 0;
    for (const auto& [id, p] : g.peers) {
        if (!p.same || !p.known || p.heard >= kAlive || !Leads(p.run, id, g.run, g.me)) continue;
        if (!best || Leads(p.run, id, *best, bestId)) best = &p.run, bestId = id;
    }
    return best ? std::optional<Run>(*best) : std::nullopt;
}
void Tick(float dt, bool others) {
    if (!g.enabled) return;
    g.others = others;
    if (!g.run.stage) g.health.Clear();  // in the Hold: nothing of an old fight may wait for the next one
    if (!g.steam.Ready()) {
        if ((g.retry -= dt) > 0) return;
        g.retry = 2;
        Connect();
        return;
    }
    for (auto& [_, p] : g.peers) p.heard = std::min(p.heard + dt, 1e9f);
    if ((g.look -= dt) <= 0) g.look = 3, Look();
    game::g_sharedSession = Linked();
    Receive();
    std::erase_if(g.puppets, [](Puppet& p) {  // the list is from the last frame: bodies may be gone, health may have moved
        const auto hp = game::Handle(p.chr) == p.handle ? game::Hp(p.chr) : std::nullopt;
        if (hp) p.hp = (*hp)[0];
        return !hp;
    });
    auto lost = g.health.Report(g.puppets);
    if (Linked()) g.out.insert(g.out.end(), lost.begin(), lost.end());
    else g.out.clear();
    for (const auto& [chr, left] : g.health.Apply(g.puppets))
        if (const auto hp = game::Hp(chr)) Lower(chr, (*hp)[0], left);
    g.sendIn -= dt;
    if (g.haveRun && (g.sendIn <= 0 || !g.out.empty()) && g.sendIn <= .45f) g.sendIn = .5f, Send();  // at most 20 a second
}
void SetPuppets(std::vector<Puppet> now) {
    for (auto& p : now) p.handle = game::Handle(p.chr);
    g.puppets = std::move(now);
}
void SendRaid(const std::string& id) { g.raidId = id, ++g.raid, g.sendIn = 0; }
std::vector<std::string> TakeRaids() { return std::exchange(g.raids, {}); }
std::string Status() {
    if (!g.enabled) return {};
    if (!g.steam.Ready()) return "CO-OP: waiting for Steam";
    for (const auto& [id, p] : g.peers)
        if (p.same && p.heard < kAlive && (p.run.seed != g.run.seed || p.run.loop != g.run.loop))
            return std::format("CO-OP: linked with {}  -  NOT the same run yet, wait in the Hold", p.name);
    for (const auto& [id, p] : g.peers)
        if (p.same && p.heard < kAlive) return std::format("CO-OP: linked with {}  -  loop {}, {}", p.name, g.run.loop, Leader() ? "your run" : "their run");
    for (const auto& [id, p] : g.peers)
        if (!p.same) return std::format("CO-OP: {} has a different version of the mod", p.name);
    return "CO-OP: no friend with the co-op launcher found yet";
}
}  // namespace nbl::poopreign::coop
