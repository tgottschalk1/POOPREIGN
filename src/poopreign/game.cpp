#include "poopreign/game.hpp"
#include "poopreign/items.hpp"

#include <chrono>
#include <cctype>
#include <utility>
#include <cmath>
#include <array>
#include <deque>
#include <filesystem>
#include <format>
#include <fstream>
#include <map>
#include <mutex>
#include <optional>
#include <random>
#include <set>
#include <unordered_map>
#include <nlohmann/json.hpp>
#include "game/chars.hpp"
#include "game/memory.hpp"
#include "game/params.hpp"
#include "lab/registry.hpp"
#include "platform/log.hpp"
#include "poopreign/content.hpp"
#include "poopreign/curves.hpp"
#include "poopreign/director.hpp"
#include "poopreign/encounter_tracking.hpp"
#include "poopreign/expedition_clock.hpp"
#include "poopreign/loop_run.hpp"
#include "poopreign/native_bridge.hpp"
#include "poopreign/planner.hpp"
#include "poopreign/run_state.hpp"
#include "poopreign/selector.hpp"

namespace nbl::poopreign::game {
namespace {
namespace fs = std::filesystem;
namespace params = nbl::game::params;
constexpr const char* kTables[] = {"NightBossMenuParam", "MapPatternSet", "LotResultSmallBaseAndSpot", "HeroStatusParam",
                                   "SmallBaseMapVariationParam", "PlayAreaCreateCommonParam"};

struct State {
    fs::path root, statePath;
    nlohmann::json config;
    Registry reg;
    Curves curves;
    MapContext map;
    PlanOptions opt;
    RunState run;
    bool haveRun = false, enabled = false, paramsReady = false, applied = false;
    bool nativeTracking = false;
    float locateTimer = 0;
    int locateTries = 0;
    std::unordered_map<int, std::vector<int>> rowsByAttach;  // LotResultSmallBaseAndSpot rows per attach point
    // phase tracking (census of live characters, data/poopreign/npc_roles.json)
    std::unordered_map<int, std::string> roles;  // NpcParam -> nightlord / night_boss / field_boss / roundtable
    std::map<std::string,std::string> actorNames;
    std::set<int> poiHostiles;
    std::map<std::string, int> encounterCosts;
    std::map<std::string, int> reservations;
    std::vector<nbl::game::chars::Info> native;
    std::set<uint64_t> poiSeen;
    std::vector<std::string> cancellations;
    float trackTimer = 0, trackElapsed = 0;
    uintptr_t lastPlayer = 0;
    bool nightlordSeen = false;
    ExpeditionTracker expedition;
    uintptr_t lastDiscoveryPlayer = 0;
    int discoveries = 0;
    std::string where = "unknown";
    // DLL-spawned encounters: requests for the lab, its report of who is alive, anchors = where the game itself put enemies
    std::vector<SpawnRequest> spawnQueue;
    std::vector<WorldActor> world;
    int worldAlive = 0, roamingSpawned = 0;
    Director dir;                        // every DLL encounter of the expedition (night, field, POI, roaming)
    std::vector<std::string> roamingTags, poiTags;
    int nightBosses = 0, nightlords = 0, characters = 0;
    std::vector<std::string> errors, recent;
    std::string status = "loading";
};
State g;
std::mutex g_viewMutex, g_queueMutex;
View g_view;
std::deque<std::pair<Command,std::string>> g_queue;

void Handle(Command c, const std::string& argument = {});

void Note(const std::string& line) {
    platform::log::Info("poopreign: {}", line);
    g.recent.push_back(line);
    if (g.recent.size() > 12) g.recent.erase(g.recent.begin());
}

int Day() { return g.run.phase >= Phase::Day3 ? 3 : g.run.phase >= Phase::Day2 ? 2 : 1; }
bool IsDay() { return g.run.phase == Phase::Day1 || g.run.phase == Phase::Day2 || g.run.phase == Phase::Day3; }
nlohmann::json ReadJson(const fs::path& p) {
    std::ifstream in(p);
    if (!in) return nlohmann::json::object();
    try {
        return nlohmann::json::parse(in, nullptr, true, true);
    } catch (const std::exception& e) {
        g.errors.push_back(p.filename().string() + ": " + e.what());
        return nlohmann::json::object();
    }
}

std::string NameOf(const Pick& p) {
    if (native::CustomNightlord() && p.entry == native::FinalNightlord()) return native::FinalNightlordName();
    if (p.entry.starts_with("universal.")) {
        if (const auto it=g.actorNames.find(p.entry.substr(10));it!=g.actorNames.end()) return it->second;
    }
    const Entry* e = g.reg.Find(p.entry);
    return e ? e->name : (p.entry.empty() ? "-" : p.entry);
}

void Save() {
    std::string err;
    if (!g.run.Save(g.statePath, &err)) g.errors.push_back("run state: " + err);
}

void BindNativePlan() {
    if (!native::Installed()) {
        if (!g.enabled && !fs::exists(g.root / "data/poopreign/pools")) return;   // not part of this package (told by Init)
        const std::string error = "Native encounter package missing: replacements disabled; no additive/proxy fallback. Run tools/poopreign/native_encounters.py --install with the game closed.";
        if (std::find(g.errors.begin(),g.errors.end(),error)==g.errors.end()) { g.errors.push_back(error); Note(error); }
        return;
    }
    g.run.plan.night1.entry = native::Night(1);
    g.run.plan.night2.entry = native::Night(2);
    if (native::CustomNightlord()) g.run.plan.nightlord.entry = native::FinalNightlord();
}

uint64_t NewSeed() {
    const auto seed = g.config.value("run", nlohmann::json::object()).value("seed", nlohmann::json("random"));
    if (seed.is_number_unsigned() || seed.is_number_integer()) return seed.get<uint64_t>();
    std::random_device rd;
    return (uint64_t(rd()) << 32) ^ rd() ^ uint64_t(std::chrono::steady_clock::now().time_since_epoch().count());
}

// the LotResultSmallBaseAndSpot rows of an attach point and of its aliases (the same spot in the other map variants)
std::vector<int> RowsAt(int attach) {
    std::vector<int> out;
    auto add = [&](int id) {
        if (const auto it = g.rowsByAttach.find(id); it != g.rowsByAttach.end()) out.insert(out.end(), it->second.begin(), it->second.end());
    };
    add(attach);
    if (const AttachPoint* p = g.map.Find(attach))
        for (const int a : p->aliases) add(a);
    return out;
}

// ---- the plan -> the expedition's own tables
void Apply() {
    if (!g.paramsReady || !g.enabled) return;
    const LoopPlan& plan = g.run.plan;
    int writes = 0, failed = 0;
    auto set = [&](const char* param, int row, const std::string& field, int64_t v) { (params::Set(param, row, field, v) ? writes : failed)++; };
    const bool customRequired = g.config.value("nightlord", nlohmann::json::object()).value("custom_pool", nlohmann::json::object()).value("enabled", false);
    if (customRequired && !native::CustomNightlord()) {
        // Also fail closed if a launch bypassed the Python preflight. A missing
        // custom package cannot leave a vanilla expedition selectable.
        for (const int row : params::RowIds("NightBossMenuParam")) set("NightBossMenuParam", row, "unlockEventFlag", 999999000);
        g.applied = false;
        g.run.planApplied = false;
        Note("Custom Nightlord package missing: expedition menu locked; no vanilla fallback");
        return;
    }
    // Night 1 / Night 2: every candidate slot of every pattern set names the planned boss
    auto nightMod = [&](const Pick& p) -> int {
        const Entry* e = g.reg.Find(p.entry);
        return e && e->spawnType == "night_boss" ? e->modifier : -1;
    };
    const int n1 = nightMod(plan.night1), n2 = nightMod(plan.night2);
    for (const int row : params::RowIds("MapPatternSet")) {
        if (GreatHollowPattern(row)) {
            set("MapPatternSet", row, "weight", 0);
            set("MapPatternSet", row, "chaosMatchWeight", 0);
        }
        for (int i = 1; i <= 16; ++i) {
            if (n1 > 0) set("MapPatternSet", row, std::format("night1BossModifier{}", i), n1);
            if (n2 > 0) set("MapPatternSet", row, std::format("night2BossModifier{}", i), n2);
        }
    }
    // the secret Nightlord: only the planned Nightlord's expedition stays selectable, anonymous (no name, portrait,
    // description or weakness); every other row - the Deep of Night too - needs an unlock flag that is never set
    const Entry* nl = g.reg.Find(plan.nightlord.entry);
    const int finalMenu = native::CustomNightlord() ? native::FinalMenuRow() : nl && nl->spawnType == "nightlord" ? nl->menuRow : -1;
    if (LimveldNightlordRow(finalMenu)) {
        const auto cfg = g.config.value("nightlord", nlohmann::json::object());
        const bool secret = cfg.value("secret", true);
        const int64_t hiddenFlag = cfg.value("hidden_unlock_flag", 0), text = cfg.value("anonymous_text_id", 0);
        const int64_t icon = cfg.value("anonymous_icon_id", 41812), large = cfg.value("anonymous_large_icon_id", 0);
        const int64_t background = cfg.value("anonymous_background_id", 40427);
        for (const int row : params::RowIds("NightBossMenuParam")) {
            if (row == finalMenu) {
                set("NightBossMenuParam", row, "unlockEventFlag", 0);
                if (!secret) continue;
                for (const char* f : {"expeditionNameId", "bossNameId", "descriptionId"}) set("NightBossMenuParam", row, f, text);
                set("NightBossMenuParam", row, "bossIconId", icon);
                set("NightBossMenuParam", row, "largeBossIconId", large);
                set("NightBossMenuParam", row, "expeditionBackgroundId", background);
                set("NightBossMenuParam", row, "effectiveAffinity1", 0);
            } else if (hiddenFlag > 0) {
                set("NightBossMenuParam", row, "unlockEventFlag", hiddenFlag);
            }
        }
    }
    // Native MSB/event packages retain the game's placement and encounter
    // variation tables. Never add independent actors to these slots.
    g.applied = failed == 0 && native::Installed();
    g.run.planApplied = g.applied;
    Save();
    Note(std::format("loop {}: {} menu/map writes, {} failed; native Night 1={}, Night 2={}; imported map content comes from installed native package",plan.loop,writes,failed,NameOf(plan.night1),NameOf(plan.night2)));
    if (finalMenu >= 0)
        platform::log::Info("poopreign: Limveld expedition menu row {} (secret name withheld)", finalMenu);
}

void Restore() {
    if (native::Installed()) {
        Note("Native map/event replacements cannot be restored during play. Close the game and use native_encounters.py --uninstall.");
        g.enabled = true;
        return;
    }
    const int n = params::RestoreAll();
    g.applied = false;
    Note(std::format("vanilla tables restored ({} fields)", n));
}

void NewRun() {
    g.run = RunState{};
    g.run.seed = NewSeed();
    g.run.runId = std::format("{:016x}", g.run.seed);
    g.run.loop = 1;
    g.run.phase = Phase::Roundtable;
    g.run.plan = PlanLoop(g.reg, g.curves, g.map, g.opt, 1, g.run.seed);
    BindNativePlan();
    g.haveRun = true;
    Note(std::format("new run {} (seed {})", g.run.runId, g.run.seed));
    Save();
    Apply();
}

void NextLoop(const char* result) {
    g.run.history.push_back({g.run.loop, g.run.plan.nightlord.entry, g.run.plan.night1.entry, g.run.plan.night2.entry, result});
    const LoopPlan previous = g.run.plan;
    g.run.loop += 1;
    g.run.plan = PlanLoop(g.reg, g.curves, g.map, g.opt, g.run.loop, g.run.seed, &previous);
    BindNativePlan();
    g.run.phase = Phase::Roundtable;  // the next expedition of the run starts with the next embark
    Note(std::format("CONTINUE -> loop {} (target difficulty {:.1f}, elite chance {:.0f}%)", g.run.loop, g.run.plan.targetDifficulty,
                     g.run.plan.eliteChance * 100));
    Save();
    Apply();
}

// every live character -> logs/poopreign_census.json (NpcParam, HP, position): what the expedition really spawned
void Census() {
    std::string report;
    if (nbl::game::chars::Discover(&report) == 0) {
        Note("census: " + report);
        return;
    }
    auto all = nbl::game::chars::All();
    std::erase_if(all, [](const auto& c) { return c.npcParam == items::pageNpc; });
    nlohmann::json list = nlohmann::json::array();
    std::map<int, int> byNpc;
    for (const auto& c : all) {
        auto raw = nlohmann::json::array();  // dwords 0x58..0x90: which one is the NpcParam id of map-placed enemies
        for (uintptr_t o = 0x58; o < 0x90; o += 4) raw.push_back(nbl::game::Read<int32_t>(c.chr + o).value_or(0));
        nlohmann::json sample = {{"npc", c.npcParam}, {"player", c.player}, {"main_player",c.chr == nbl::game::MainPlayer()}, {"hp", c.hp}, {"max_hp", c.maxHp}, {"pos", {c.pos.x, c.pos.y, c.pos.z}},
                                {"chr", std::format("{:#x}", c.chr)}, {"raw58", raw}};
        if (const auto* b = native::Find(c.npcParam)) {
            sample["handle"] = std::format("{:#x}",nbl::game::Handle(c.chr));
            if(const auto animation=nbl::game::CurrentAnimation(c.chr))
                sample["animation"]={{"id",animation->id},{"time",animation->time},{"length",animation->length}};
            sample["native_slot"] = b->slot;
            sample["native_drive"] = native::CanDrive(*b,c.chr);
            sample["ready_effect"] = b->readyEffect;
            for (const auto& [key,id] : {std::pair{"active",b->active}, {"controller",b->controller}, {"dead",b->dead}}) {
                const auto flag = native::Flag(id);
                sample[key] = {{"id",id},{"value",flag ? nlohmann::json(*flag) : nlohmann::json(nullptr)}};
            }
        }
        list.push_back(std::move(sample));
        if (!c.player) ++byNpc[c.npcParam];
    }
    std::ofstream(g.root / "logs/poopreign_census.json") << nlohmann::json{{"loop", g.run.loop}, {"chars", list}}.dump(1);
    Note(std::format("census: {} characters, {} distinct NpcParams ({}) -> logs/poopreign_census.json", all.size(), byNpc.size(), report));
    std::string flags;
    for (const uint32_t id : {6000u,6001u,7500u,7501u,7502u,7504u,7505u,7506u,7507u,7509u,7510u,7512u}) {
        const auto value = native::Flag(id);
        flags += std::format(" {}={}",id,value ? (*value ? "1" : "0") : "?");
    }
    Note("native flags:" + flags);
}

// Native event flags are the progression authority. Census never creates,
// hides, kills, or completes an original actor.
void Track(float dt) {
    g.trackElapsed += dt;
    if ((g.trackTimer -= dt) > 0) return;
    g.trackTimer = 1;
    const auto player = nbl::game::MainPlayer();
    if (!player) return;
    if (player != g.lastPlayer) {
        g.lastPlayer = player;
        nbl::game::chars::Forget();
        nbl::game::chars::Discover();
    }
    static float discovery = 0;
    if ((discovery -= 1) <= 0) { nbl::game::chars::Discover(); discovery = 30; }
    auto all = nbl::game::chars::All();
    std::erase_if(all, [](const auto& c) { return c.npcParam == items::pageNpc; });
    g.characters = int(all.size());
    bool inHold = false;
    for (const auto& c : all)
        if (const auto i = g.roles.find(c.npcParam); i != g.roles.end() && i->second == "roundtable") inHold = true;
    // Some native arena helpers reuse NPC rows seen in the Hold. Active
    // expedition flags outrank that shared-row census hint.
    auto on = [](uint32_t id) { return native::Flag(id).value_or(false); };
    const bool nativeExpedition = on(7500) || on(7505) || on(7510);
    const Phase before = g.run.phase;
    if (inHold && !nativeExpedition) {
        g.where = "Roundtable Hold";
        g.expedition.Reset();
        if (g.run.phase != Phase::Decision) g.run.phase = Phase::Roundtable;
    } else if (all.size() >= 20) {
        g.where = "expedition";
        g.expedition.Observe(g.trackElapsed, g.run.phase, {}, false, false, false);
        if (on(7512)) g.run.phase = Phase::Decision;
        else if (on(7511)) g.run.phase = Phase::Nightlord;
        else if (on(7510) || on(7507)) g.run.phase = Phase::Day3;
        else if (on(7509)) g.run.phase = Phase::Night2;
        else if (on(7505) || on(7502)) g.run.phase = Phase::Day2;
        else if (on(7504)) g.run.phase = Phase::Night1;
        else if (on(7500)) g.run.phase = Phase::Day1;
        g.nightBosses = (g.run.phase == Phase::Night1 || g.run.phase == Phase::Night2) ? native::ActiveCount() : 0;
    }
    g.trackElapsed = 0;
    if (before != g.run.phase) {
        Note(std::format("native phase {} -> {}; event flags own rewards and transitions", PhaseName(before), PhaseName(g.run.phase)));
        Save();
    }
}

void Handle(Command c, const std::string& argument) {
    if (loop::Enabled() && (c == Command::NewRun || c == Command::Conclude)) return loop::RequestEnd();
    if (loop::Enabled() && c == Command::Continue) return;  // going on is the default: just return to the Hold
    switch (c) {
        case Command::NewRun:
            if (g.where == "expedition") Note("New run rejected during expedition: current boss selections are locked until returning to the Hold");
            else NewRun();
            break;
        case Command::Continue:
            if (g.run.phase == Phase::Decision) NextLoop("continued");
            break;
        case Command::Conclude:
            if (g.run.phase == Phase::Decision) {
                g.run.history.push_back({g.run.loop, g.run.plan.nightlord.entry, g.run.plan.night1.entry, g.run.plan.night2.entry, "concluded"});
                g.run.phase = Phase::Concluded;
                Note(std::format("CONCLUDE after loop {}: the normal victory flow ends the expedition", g.run.loop));
                Save();
            }
            break;
        case Command::NightlordDefeated:
            g.run.phase = Phase::Decision;
            Note(std::format("Nightlord of loop {} defeated: CONTINUE or CONCLUDE", g.run.loop));
            Save();
            break;
        case Command::Reapply: Apply(); break;
        case Command::Census: Census(); break;
        case Command::TimeNormal: clock::SetSpeed(1); break;
        case Command::Time2: clock::SetSpeed(2); break;
        case Command::Time5: clock::SetSpeed(5); break;
        case Command::Time10: clock::SetSpeed(10); break;
        case Command::SkipNight:
            if (!IsDay() || !(g.enabled || g.nativeTracking) || !g.expedition.Ready() || !clock::SkipToNight()) Note("Skip to Night unavailable: requires a settled landing baseline, daytime expedition and resolved native clock");
            break;
        case Command::ForceNight1:
        case Command::ForceNight2:
            Note("Native Night picks are baked before map creation. Set selection.forced_night1/2 in config.json, then run native_encounters.py --install with the game closed. Current native selection retained.");
            break;
        case Command::Restore: g.enabled = false; Restore(); break;
        case Command::Toggle:
            g.enabled = !g.enabled;
            if (g.enabled) Apply();
            else Restore();
            break;
    }
}

void Publish() {
    View v;
    v.enabled = g.enabled;
    v.paramsReady = g.paramsReady;
    v.applied = g.applied;
    v.loop = g.run.loop;
    v.phase = PhaseName(g.run.phase);
    v.decisionPending = g.run.phase == Phase::Decision;
    v.runId = g.run.runId;
    v.status = std::format("{} | {} characters | {}", g.status, g.characters, native::Status());
    v.where = g.where;
    const bool secret = g.config.value("nightlord", nlohmann::json::object()).value("secret", true);
    v.nightlord = secret && g.run.phase != Phase::Nightlord && g.run.phase != Phase::Decision && g.run.phase != Phase::Concluded
                      ? std::string("??? (secret until the final encounter)") : NameOf(g.run.plan.nightlord);
    v.night1 = NameOf(g.run.plan.night1);
    v.night2 = NameOf(g.run.plan.night2);
    v.forcedNight1 = g.opt.forcedNight1; v.forcedNight2 = g.opt.forcedNight2;
    for (const auto& e : g.reg.Entries()) if (e.Spawnable() && e.EligibleInLoop(g.run.loop)) {
        if (e.InPool(Pool::Night1)) v.eligibleNight1.emplace_back(e.id,e.name);
        if (e.InPool(Pool::Night2)) v.eligibleNight2.emplace_back(e.id,e.name);
    }
    v.fieldBosses = int(g.run.plan.fieldBosses.size());
    v.poi = int(g.run.plan.poi.size());
    v.poiExtra = int(g.run.plan.poiExtra.size());
    v.hordes = int(g.run.plan.hordes.size());
    v.roamingMax = g.run.plan.roamingMaxActive;
    v.roamingInterval = g.run.plan.roamingInterval;
    v.targetDifficulty = g.run.plan.targetDifficulty;
    v.eliteChance = g.run.plan.eliteChance;
    const auto cv = clock::Snapshot();
    v.daySpeed = cv.speed; v.clockAvailable = cv.available && g.expedition.Ready(); v.skippingNight = cv.skipping;
    v.clockStatus = std::format("{} | {:02}:{:02}, circle {}", cv.status, cv.hour, cv.minute, cv.circle);
    v.paramsChanged = params::Changed();
    v.errors = g.errors;
    v.recent = g.recent;
    v.nativePackage = native::Installed();
    v.nativeStatus = native::Status();
    v.encountersActive = native::ActiveCount();
    if (const auto l = loop::Snapshot(); l.enabled) {
        v.endless = true;
        v.canEnd = l.inHold || l.won;
        v.loop = l.loop;
        v.decisionPending = false;
        v.notice = l.notice;
        if (l.inExpedition) v.clockLine = std::format("Loop {}   {}:{:02}   x{:.1f}", l.loop, int(l.seconds) / 60, int(l.seconds) % 60, l.coefficient);
        v.status = std::format("{} | {}", l.status, v.status);
    }
    std::lock_guard lock(g_viewMutex);
    g_view = std::move(v);
}
}  // namespace

void Init(const std::wstring& root) {
    g.root = root;
    native::Init(root);
    const fs::path data = g.root / "data/poopreign";
    g.statePath = g.root / "state/poopreign_run.json";
    g.config = ReadJson(data / "config.json");
    g.enabled = g.config.value("enabled", true);
    g.nativeTracking = !g.enabled && g.config.value("native_tracking", false);
    // the older run planner is off and its data is not in this package: say so once, its missing files are no errors
    const bool planner = g.enabled || fs::exists(data / "pools");
    if (!planner) platform::log::Info("poopreign: no planner data in this package, map replacements are off");
    if (planner) g.reg.LoadDir(data / "pools");
    for (const auto& e : g.reg.Errors()) g.errors.push_back("pools: " + e);
    if (planner) g.curves = Curves::LoadFiles(data);
    for (const auto& e : g.curves.errors) g.errors.push_back(e);
    if (planner) g.map = MapContext::Load(data / "map_m60.json", &g.errors);
    g.opt = PlanOptions::FromConfig(g.config);
    clock::SetSpeed(g.config.value("time", nlohmann::json::object()).value("day_speed", 1.f));
    params::Init(root);
    loop::Init(root);
    {
        const auto roles = ReadJson(data / "npc_roles.json");
        for (const char* role : {"nightlord", "night_boss", "field_boss", "roundtable"}) {
            const auto list = roles.value(role, nlohmann::json::object());
            for (const auto& [id, name] : list.items()) g.roles[std::stoi(id)] = role;
        }
        const auto hostiles = roles.value("poi_enemy", nlohmann::json::object());
        for (const auto& [id, name] : hostiles.items()) g.poiHostiles.insert(std::stoi(id));
    }
    std::string err;
    if (auto run = RunState::Load(g.statePath, &err)) {
        g.run = std::move(*run);
        g.haveRun = true;
        // the plan is re-derived from the seed: pool / curve edits since the last session take effect
        g.run.plan = PlanLoop(g.reg, g.curves, g.map, g.opt, g.run.loop, g.run.seed);
    BindNativePlan();
    } else if (!err.empty()) {
        g.errors.push_back("run state: " + err);
    }
    g.status = std::format("{} entries, {} attach points, run {}", g.reg.Entries().size(), g.map.points.size(), g.haveRun ? g.run.runId : "-");
    platform::log::Info("poopreign: init - {} ({} errors)", g.status, g.errors.size());
    for (const auto& e : g.errors) platform::log::Warn("poopreign: {}", e);
    Publish();
}

void Tick(float dt) {
    {
        std::deque<std::pair<Command,std::string>> q;
        {
            std::lock_guard lock(g_queueMutex);
            q.swap(g_queue);
        }
        for (const auto& [c,arg] : q) Handle(c,arg);
    }
    clock::Tick(dt, IsDay() && g.where == "expedition" && g.expedition.Ready(), g.enabled || g.nativeTracking);
    // endless run: the run belongs to the game's tables, only our map-placed actors are followed
    if ((g.paramsReady && g.enabled) || g.nativeTracking) {
        Track(dt);
        native::Tick(dt);
    }
    loop::Tick(dt);
    // the regulation tables: located once the game has loaded them (retried every 2 s, then every 10 s)
    if (!loop::Enabled() && !g.paramsReady && (g.locateTimer -= dt) <= 0) {
        g.locateTimer = ++g.locateTries < 240 ? .25f : 10.f;  // early: write before the game caches tables at boot
        std::string report;
        params::Locate(&report);
        bool all = true;
        for (const char* t : kTables) all &= params::Ready(t);
        g.status = "params: " + report;
        if (all) {
            g.paramsReady = true;
            for (const int row : params::RowIds("LotResultSmallBaseAndSpot"))
                if (const auto a = params::Get("LotResultSmallBaseAndSpot", row, "attachId"); a && *a > 0) g.rowsByAttach[int(*a)].push_back(row);
            Note(std::format("expedition tables verified ({}), {} attach points indexed", report, g.rowsByAttach.size()));
            if (!g.haveRun) NewRun();
            else Apply();
        } else if (g.locateTries == 1 || g.locateTries % 10 == 0) {
            platform::log::Info("poopreign: {}", report);
        }
    }
    Publish();
}

View Snapshot() {
    std::lock_guard lock(g_viewMutex);
    return g_view;
}

void SetRoster(const std::vector<nbl::lab::BossDef>& roster) {
    g.actorNames.clear();
    for (const auto& b:roster) g.actorNames[b.id]=b.displayName;
    if (native::ActiveCount()) { Note("content reload deferred: native encounters are active"); return; }
    const auto usable = [](std::string s) {
        std::transform(s.begin(), s.end(), s.begin(), [](unsigned char c) { return char(std::toupper(c)); });
        return s == "PLAYABLE" || s == "EXISTING" || s == "IMPLEMENTED_PENDING_USER_TEST" || s == "COMPLETE";
    };
    std::map<std::string, const nbl::lab::BossDef*> byId;
    for (const auto& b : roster) byId[b.id] = &b;
    const auto installed = ReadJson(g.root / "data/poopreign/installed_rows.json");
    const auto npcRows = installed.value("npc", std::set<int>{});
    const auto thinkRows = installed.value("think", std::set<int>{});
    std::function<std::string(const std::string&,std::set<std::string>&,int&,bool)> check;
    check = [&](const std::string& id, std::set<std::string>& chain, int& cost, bool dependency) -> std::string {
        const auto it = byId.find(id);
        if (it == byId.end()) return id + " missing from loaded spawn registry";
        const auto& b = *it->second;
        if ((!dependency && !b.playable()) || b.model.empty() || b.npcParam <= 0 || !usable(b.status)) return id + " unavailable [" + b.status + "]";
        if (!chain.insert(id).second) return id + " cyclic phase/companion dependency";
        ++cost;
        if (!npcRows.count(b.npcParam) || !thinkRows.count(b.thinkParam)) return id + " missing installed NPC/think rows";
        if (b.origin != "existing") {
            for (const auto& suffix : {".chrbnd.dcx", ".anibnd.dcx", ".behbnd.dcx", "_h.texbnd.dcx"}) {
                const auto file = g.root / "mod/chr" / (b.model + suffix);
                std::error_code ec;
                if (!fs::exists(file, ec) || fs::file_size(file, ec) == 0) return id + " missing asset " + file.filename().string();
            }
            if (!b.ai && !b.ror2 && !b.minecraft && !b.valheim && !b.hd2) return id + " missing loaded source controller";
        }
        if (!b.successorId.empty()) if (auto why = check(b.successorId,chain,cost,true); !why.empty()) return why;
        for (const auto& c : b.companions) if (auto why = check(c.id,chain,cost,true); !why.empty()) return why;
        chain.erase(id);
        return {};
    };
    g.reg = Registry{};
    g.reg.LoadDir(g.root / "data/poopreign/pools");
    g.encounterCosts.clear();
    const auto rejected = g.reg.Restrict([&](const Entry& e) -> std::string {
        int total = 0;
        if (!g.config.value("selection",nlohmann::json::object()).value("allow_mixed_encounters",false) &&
            e.settings.value("theme",std::string()) == "mixed" && !e.settings.value("authored_mixed",false))
            return "mixed-game composition is not authorized by workbook metadata";
        if (e.flags.end() != std::find(e.flags.begin(),e.flags.end(),"requires_2d_arena")) return "incompatible with 3D expedition adapter";
        for (const auto& s : e.stages) {
            if (!s.roster.empty()) return "roster gauntlet adapter unavailable";
            for (const auto& a : s.actors) {
                std::set<std::string> chain;
                int cost = 0;
                if (auto why = check(a.id,chain,cost,false); !why.empty()) return why;
                total += cost * a.count;
            }
            for (const auto& b : s.branches) for (const auto& a : b.spawn) {
                std::set<std::string> chain; int cost = 0;
                if (auto why = check(a.id,chain,cost,false); !why.empty()) return why;
                total += cost * a.count;
            }
        }
        if (total == 0) return "empty encounter";
        if (total > g.curves.performance.maxDllActors) return "full composition exceeds configured actor budget";
        g.encounterCosts[e.id] = total;
        return {};
    });
    for (const auto& why : rejected) Note("availability excluded " + why);
    int ready = 0;
    for (const auto& e : g.reg.Entries()) if (e.Spawnable() && e.EligibleInLoop(g.run.loop)) ++ready;
    Note(std::format("workbook content: {} eligible installed encounters; {} excluded by runtime dependencies; {} hostile placement rows",
                     ready, rejected.size(), g.poiHostiles.size()));
    if (g.haveRun) {
        g.run.plan = PlanLoop(g.reg,g.curves,g.map,g.opt,g.run.loop,g.run.seed);
    BindNativePlan();
        Save();
        if (g.paramsReady) Apply();
    }
    for (const auto& forced : {g.opt.forcedNight1,g.opt.forcedNight2}) if (!forced.empty()) {
        const auto* e = g.reg.Find(forced);
        if (!e || !e->EligibleInLoop(g.run.loop)) g.errors.push_back("Forced Night encounter unavailable: " + forced + "; no random substitution");
        else Note("forced Night override retained: " + forced);
    }
}

void Recenter(float, float) {
    // Native map parts and their event entities follow the engine's own origin
    // rebasing. Never apply a second translation to them.
}

void SpawnFailed(const std::string& group, const std::string& reason) {
    g.dir.Fail(group,reason);
    Note("spawn FAILED for " + group + ": " + reason + "; no substitute, no encounter victory");
}
std::vector<std::string> TakeCancellations() { return std::exchange(g.cancellations, {}); }

std::vector<SpawnRequest> TakeSpawns() { return std::exchange(g.spawnQueue, {}); }

void ReportWorld(std::vector<WorldActor> actors) {
    g.worldAlive = int(std::count_if(actors.begin(), actors.end(), [](const WorldActor& a) { return a.pending || a.hp > 0; }));
    g.world = std::move(actors);
}

float WorldAcquisitionRange() {
    return std::clamp(g.config.value("encounters", nlohmann::json::object()).value("world_aggro_range_m", 12.f), 1.f, 30.f);
}

void Push(Command c, const std::string& argument) {
    std::lock_guard lock(g_queueMutex);
    g_queue.emplace_back(c,argument);
}

}  // namespace nbl::poopreign::game
