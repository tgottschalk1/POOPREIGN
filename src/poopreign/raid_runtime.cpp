#include "poopreign/coop.hpp"
#include "poopreign/raid_runtime.hpp"
#include "poopreign/codex.hpp"

#include <windows.h>
#include <algorithm>
#include <chrono>
#include <cmath>
#include <deque>
#include <filesystem>
#include <fstream>
#include <mutex>
#include <random>
#include <set>
#include "game/chars.hpp"
#include "game/camera.hpp"
#include "game/chr.hpp"
#include "lab/audio.hpp"
#include "lab/ground.hpp"
#include "lab/registry.hpp"
#include "platform/log.hpp"
#include "poopreign/expedition_clock.hpp"
#include "poopreign/great_hollow.hpp"
#include "poopreign/raid_director.hpp"
#include "poopreign/run_progress.hpp"
#if __has_include("poopreign/items.hpp")
#include "poopreign/items.hpp"
#define NBL_INVASION_ITEMS 1
#endif

namespace nbl::poopreign::invasions::endless {
namespace {
namespace fs = std::filesystem;
namespace log = platform::log;
using Json = nlohmann::json;

uint64_t Entropy() {
    std::random_device random;
    return (uint64_t(random()) << 32) ^ random() ^ uint64_t(std::chrono::high_resolution_clock::now().time_since_epoch().count());
}
struct State {
    bool on = false, stateReady = false;
    fs::path root, definitions, file;
    raids::Director director{Entropy()};
    std::set<std::string> spawnable;
    std::set<int> bosses;           // NPC rows of bosses the run itself placed (native manifest + roles)
    std::vector<raids::Body> bodies;
    int others = 0;
    float save = 5, look = 0;
    bool nearBoss = false;
    std::string why;                // why nothing can start right now
    std::vector<std::string> dropped;
    std::deque<raids::Notice> notices;
    float noticeLeft = 0;
} g;
std::mutex viewMutex, commandMutex;
View view;
std::deque<std::pair<Command, std::string>> commands;

Json Read(const fs::path& path) {
    std::ifstream in(path);
    if (!in) throw std::runtime_error("cannot read " + path.string());
    return Json::parse(in);
}
void Save() {
    g.save = 5;
    try {
        fs::create_directories(g.file.parent_path());
        const fs::path temporary = g.file.wstring() + L".tmp";
        { std::ofstream out(temporary); out << g.director.Save().dump(1) << '\n'; if (!out) throw std::runtime_error("write failed"); }
        if (!MoveFileExW(temporary.c_str(), g.file.c_str(), MOVEFILE_REPLACE_EXISTING)) throw std::runtime_error("rename failed");
    } catch (const std::exception& e) {
        static bool told = false;
        if (!std::exchange(told, true)) log::Warn("invasions: state not saved: {}", e.what());
    }
}
void Load() {
    g.director.Configure(Read(g.definitions));
    log::Info("invasions: endless run rules loaded, {} invasions", g.director.Invasions().size());
}
bool NearBoss(const game::Vec3& at) {
    for (const auto& c : game::chars::All())
        if (!c.player && c.hp > 0 && g.bosses.contains(c.npcParam) && std::fabs(c.pos.y - at.y) < 6 && std::hypot(c.pos.x - at.x, c.pos.z - at.z) < 25) return true;
    return false;
}
void Drop(const raids::Reward& r) {
    // the last kill's place, on the ground when it is in view
    const auto y = lab::ground::Height(r.at[0], r.at[1] + 2, r.at[2], 6);
    const game::Vec3 at{r.at[0], y.value_or(r.at[1]), r.at[2]};
    for (int i = 0; i < r.count; ++i) {
        const float a = 6.2831853f * float(i) / float(r.count), d = r.count > 1 ? 1.2f : 0;
        const game::Vec3 p{at.x + std::cos(a) * d, at.y, at.z + std::sin(a) * d};
#ifdef NBL_INVASION_ITEMS
        items::DropReward(p, float(r.quality));
#else
        (void)p;
#endif
    }
#ifdef NBL_INVASION_ITEMS
    log::Info("invasions: {} reward {}x quality {:.2f} at ({:.1f}, {:.1f}, {:.1f})", r.invasion, r.count, r.quality, at.x, at.y, at.z);
#else
    log::Warn("invasions: {} reward {}x quality {:.2f} is due, but this build has no items module", r.invasion, r.count, r.quality);
#endif
}
void Publish() {
    View v;
    v.enabled = g.director.Enabled();
    v.active = g.director.Active() > 0;
    v.available = int(g.director.Invasions().size());
    v.checks = g.director.Checks(), v.started = g.director.Started(), v.completed = g.director.Completed();
    v.nextCheck = g.director.Remaining();
    v.status = g.director.Status() + (g.why.empty() ? "" : " | on hold: " + g.why);
    v.endless = true;
    if (!g.notices.empty()) v.title = g.notices.front().title, v.notice = g.notices.front().text, v.warning = g.notices.front().warning, v.noticeLeft = g.noticeLeft;
    for (const auto& b : g.director.Bars()) v.bars.push_back({b.name, b.alive, b.total});
    std::lock_guard lock(viewMutex);
    view = std::move(v);
}
}  // namespace

bool On() { return g.on; }

bool Init(const std::wstring& root) {
    g.root = root;
    g.definitions = g.root / "data/poopreign/invasions_active.json";
    g.file = g.root / "state/endless_invasions.json";
    if (!fs::exists(g.definitions)) return false;
    g.on = true;
    try {
        Load();
        g.stateReady = true;
        if (fs::exists(g.file)) g.director.Load(Read(g.file));
    } catch (const std::exception& e) { log::Warn("invasions: {}", e.what()); }
    try {  // bosses of the run: an invasion never starts on top of one
        const auto manifest = Read(g.root / "data/poopreign/native_manifest.json");
        for (const auto& e : manifest.at("encounters")) {
            const auto role = e.value("run_role", std::string());
            if (role == "camp" || role == "world") continue;
            for (const auto& m : e.at("members")) g.bosses.insert(m.at("npc").get<int>());
        }
        if (const auto roles = g.root / "data/poopreign/npc_roles.json"; fs::exists(roles)) {
            const auto j = Read(roles);
            for (const char* role : {"field_boss", "night_boss", "nightlord"})
                if (j.contains(role)) for (const auto& [id, name] : j.at(role).items()) g.bosses.insert(std::stoi(id));
        }
    } catch (const std::exception& e) { log::Warn("invasions: boss list: {}", e.what()); }
    log::Info("invasions: {} boss rows known", g.bosses.size());
    Publish();
    return true;
}

void SetRoster(const std::vector<lab::BossDef>& roster) {
    g.spawnable.clear();
    for (const auto& d : roster) if (d.playable()) g.spawnable.insert(d.id);
    for (const auto& v : g.director.Invasions()) {
        std::string missing;
        for (const auto& u : v.units) if (!g.spawnable.contains(u.id)) missing += " " + u.id;
        for (const auto& t : v.transports) if (!g.spawnable.contains(t.id)) missing += " " + t.id;
        if (!missing.empty()) log::Warn("invasions: {} cannot send:{}", v.id, missing);
    }
}

void Tick(float dt, bool suspended) {
    dt = std::clamp(dt, 0.f, .25f);
    if (!g.stateReady) return;
    try {
        std::deque<std::pair<Command, std::string>> pending;
        { std::lock_guard lock(commandMutex); pending.swap(commands); }
        for (const auto& [command, argument] : pending) {
            if (command == Command::Stop) g.director.Stop("stopped by hand");
            else if (command == Command::Reload) g.director.Stop("reload"), Load();
            else g.director.Force(argument);
        }
        const auto& run = Progress();
        const auto player = game::MainPlayer();
        const auto at = game::Position(player);
        const auto hp = game::Hp(player);
        const auto loaded = native::Flag(6001), loading = native::Flag(6000), solo = native::Flag(203), multi = native::Flag(202);
        const auto on = [](uint32_t flag) { return native::Flag(flag).value_or(false); };
        const auto time = clock::Snapshot();
        const auto hollow = InGreatHollow();

        raids::Context c;
        c.running = run.inExpedition;
        c.frozen = suspended || !loaded || !loading || *loading || !at || !hp || (*hp)[0] <= 0;
        if (run.inExpedition && ((loaded && !*loaded) || !time.available || !solo || !multi || !hollow)) c.frozen = true;  // unknown is not "over"
        const bool day = (on(7500) && !on(7502) && !on(7504)) || (on(7505) && !on(7507) && !on(7509));
        const bool daytime = day && !on(7510) && time.available && time.hour < 20 && time.circle < 3;
        const bool alone = (run.solo && solo.value_or(false) && multi && !*multi) || coop::Linked();  // linked: every player meets the same raid in his own game
        c.follow = !coop::Leader();
        c.allowed = daytime && alone && hollow && !*hollow;
        if ((g.look -= dt) <= 0) g.look = 1, g.nearBoss = at && NearBoss(*at);
        // Daybreak's / the game's own raids and invaders
        const bool event = (on(8061) && !on(8062)) || (on(8040) && !on(8021)) || (on(8055) && !on(8024)) || (on(8035) && !on(8020)) || (on(8071) && !on(8027));
        c.blocked = event || g.nearBoss;
        c.seconds = run.seconds, c.coefficient = run.coefficient;
        if (at) c.player = {at->x, at->y, at->z};
        c.yaw = game::Yaw(player).value_or(0);
        if (const auto cam = game::MainCamera(); cam && std::hypot(cam->forward.x, cam->forward.z) > .01f)
            c.yaw = std::atan2(-cam->forward.x, -cam->forward.z);  // the ground is only known where the camera looks
        c.otherBodies = g.others;
#ifdef NBL_INVASION_ITEMS
        const int capacity = int(g.director.Rules().bodyBudget.At(c.coefficient)) - g.others;
        c.otherBodies += items::ReservePages(c.running && c.allowed ? capacity : 0,
            !c.frozen && !c.blocked && !g.director.Committed() && g.bodies.empty());
#endif
        c.usable = [](const std::string& id) { return g.spawnable.contains(id) && codex::Allowed(id); };
        c.ground = [&](float x, float z) -> std::optional<float> {
            const float limit = std::clamp(std::hypot(x - at->x, z - at->z) * .2f, 3.f, 6.f);  // Limveld is hilly
            const auto y = lab::ground::Height(x, at->y + limit + .5f, z, limit * 2 + 1);
            if (!y || !std::isfinite(*y) || std::fabs(*y - at->y) > limit) return std::nullopt;
            return y;
        };
        std::string why = !c.running ? "no expedition" : c.frozen ? "loading, menu or no control" : !alone ? "not alone in the session"
                          : !hollow ? "map not known yet" : *hollow ? "Great Hollow" : !daytime ? "not daytime" : event ? "a special event is running" : g.nearBoss ? "a boss is close" : "";
        if (why != g.why) log::Info("invasions: {}", why.empty() ? "can start" : "on hold: " + why), g.why = why;

        const int before = g.director.Started() * 1000 + g.director.Checks();
        const int started = g.director.Started();
        for (const auto& id : coop::TakeRaids()) if (c.follow) g.director.Force(id);
        g.director.Tick(dt, c, g.bodies);
        if (g.director.Started() != started && !c.follow && coop::Linked()) coop::SendRaid(g.director.Newest());
        for (const auto& m : g.director.TakeMessages()) log::Info("invasions: {}", m);
        for (const auto& r : g.director.TakeRewards()) Drop(r);
        for (auto& n : g.director.TakeNotices()) {
            if (!n.sound.empty()) lab::audio::PlayVoice((g.root / n.sound).wstring(), 1.f, 1.f, false, false);
            g.notices.push_back(std::move(n));
        }
        if (g.noticeLeft > 0 && (g.noticeLeft -= dt) <= 0 && !g.notices.empty()) g.notices.pop_front();
        if (g.noticeLeft <= 0 && !g.notices.empty()) g.noticeLeft = float(g.notices.front().seconds);
        if ((g.save -= dt) <= 0 || before != g.director.Started() * 1000 + g.director.Checks()) Save();
    } catch (const std::exception& e) {
        log::Warn("invasions: {}", e.what());
        g.director.Stop("error");
    }
    Publish();
}

void ReportWorld(const std::vector<NightlordPreview::Body>& bodies, int otherDebugActors) {
    g.others = otherDebugActors;
    g.bodies.clear();
    for (const auto& b : bodies) g.bodies.push_back({b.group, b.id, uint64_t(b.key), b.hp, b.pending, {b.at[0], b.at[1], b.at[2]}});
}
std::vector<SpawnOrder> TakeSpawns() {
    std::vector<SpawnOrder> out;
    for (auto& o : g.director.TakeOrders()) {
        SpawnOrder s;
        s.id = std::move(o.id), s.at = o.at, s.group = std::move(o.group), s.drop = o.drop, s.yaw = o.yaw;
        out.push_back(std::move(s));
    }
    return out;
}
std::vector<std::string> TakeCancellations() { return g.director.TakeCancellations(); }
void SpawnFailed(const std::string& group, const std::string& reason) {
    if (!group.starts_with("invasion#")) return;
    log::Warn("invasions: {} lost: {}", group, reason);
    g.director.SpawnFailed(group);
}
void Recenter(float dx, float dz) {
    g.director.Recenter(dx, dz);
    for (auto& b : g.bodies) b.at[0] += dx, b.at[2] += dz;
}
void Push(Command command, const std::string& argument) { std::lock_guard lock(commandMutex); commands.emplace_back(command, argument); }
View Snapshot() { std::lock_guard lock(viewMutex); return view; }
}  // namespace nbl::poopreign::invasions::endless
