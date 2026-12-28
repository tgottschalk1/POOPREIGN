#include "lab/lab.hpp"

#include <random>
#include <windows.h>
#include <tlhelp32.h>

#include <algorithm>
#include <chrono>
#include <array>
#include <atomic>
#include <thread>
#include <cmath>
#include <cctype>
#include <deque>
#include <filesystem>
#include <fstream>
#include <sstream>
#include <format>
#include <mutex>
#include <map>
#include <optional>
#include <vector>
#include <set>

#include <imgui.h>

#include "game/camera.hpp"
#include "lab/arena2d.hpp"
#include "lab/hk_run.hpp"
#include "lab/arena2d_math.hpp"
#include "lab/hollow_knight.hpp"
#include "lab/terraria.hpp"
#include "game/chr.hpp"
#include "game/chars.hpp"
#include "game/discovery.hpp"
#include "game/layout.hpp"
#include "game/memory.hpp"
#include "game/ray.hpp"
#include "game/spawner.hpp"
#include "lab/registry.hpp"
#include "lab/source_events.hpp"
#include "lab/boss_ai.hpp"
#include "lab/boss_hud.hpp"
#include "poopreign/items.hpp"
#include "lab/audio.hpp"
#include "lab/ror2_ai.hpp"
#include "lab/mc_ai.hpp"
#include "lab/mc_fx.hpp"
#include "lab/mc_host.hpp"
#include "lab/ground.hpp"
#include "lab/mc_path.hpp"
#include "lab/vh_ai.hpp"
#include "lab/hd2_ai.hpp"
#include "lab/tung_ai.hpp"
#include "lab/granny_ai.hpp"
#include "lab/scaling_survey.hpp"
#include "lab/leveling.hpp"
#include "lab/scaling.hpp"
#include "lab/vfx.hpp"
#include "lab/ror2_fx.hpp"
#include "lab/mhw_weapon.hpp"
#include "lab/callins.hpp"
#include "lab/nw_fx.hpp"
#include "lab/nw_bodies.hpp"
#include "lab/gunner.hpp"
#include "lab/codex_menu.hpp"
#include "lab/title_logo.hpp"
#include "poopreign/codex.hpp"
#include "poopreign/loop_carry.hpp"
#include "poopreign/game.hpp"
#include "poopreign/encounter_tracking.hpp"
#include "poopreign/native_bridge.hpp"
#include "poopreign/nightlord_preview.hpp"
#include "poopreign/finale.hpp"
#include "poopreign/coop.hpp"
#include "poopreign/loop_run.hpp"
#include "poopreign/run_progress.hpp"
#include "poopreign/invasion_runtime.hpp"
#include "platform/d3d12_overlay.hpp"
#include "platform/input_block.hpp"
#include "platform/hotkeys.hpp"
#include "platform/log.hpp"

namespace nbl::lab {

namespace log = platform::log;
namespace fs = std::filesystem;
using game::Vec3;

namespace {

// memfind: one committed region, SEH-guarded (pages can vanish while scanning); logs a-then-b pairs
// watchwrite: hardware data breakpoint (DR0, 4-byte write) on every game thread; the handler logs the writing
// instruction (RVA) and return-address candidates from the stack. Diagnostics only (agent-owned game).
std::atomic<uintptr_t> g_watchAddr{0};
std::atomic<int> g_watchHits{0};
std::atomic<bool> g_watchReads{false};
LONG CALLBACK WatchHandler(EXCEPTION_POINTERS* e) {
    if (e->ExceptionRecord->ExceptionCode != EXCEPTION_SINGLE_STEP || !(e->ContextRecord->Dr6 & 1)) return EXCEPTION_CONTINUE_SEARCH;
    e->ContextRecord->Dr6 = 0;
    static int32_t last = INT32_MIN;
    static std::set<uintptr_t> seen;
    const int32_t now = *reinterpret_cast<volatile const int32_t*>(g_watchAddr.load());
    if (g_watchReads) {  // reads: log each reading instruction once
        if (!seen.insert(e->ContextRecord->Rip).second) return EXCEPTION_CONTINUE_EXECUTION;
    } else {
        if (now == last) return EXCEPTION_CONTINUE_EXECUTION;  // the per-frame rewrites of the same value
        last = now;
    }
    if (g_watchHits.fetch_add(1) < 40) {
        const uintptr_t base = game::ModuleBase();
        std::string stack;
        const auto* sp = reinterpret_cast<const uintptr_t*>(e->ContextRecord->Rsp);
        int found = 0;
        for (int k = 0; k < 96 && found < 8; ++k) {
            uintptr_t v = 0;
            if (!game::SafeCopy(&v, sp + k, sizeof v)) break;
            if (v > base + 0x1000 && v < base + 0x8000000) { stack += std::format(" +{:X}", v - base); ++found; }
        }
        log::Info("watchwrite hit: rip +{:X} value {} stack{}", e->ContextRecord->Rip - base, now, stack);
    }
    return EXCEPTION_CONTINUE_EXECUTION;
}
void ArmWatch(uintptr_t addr, bool reads = false) {
    static PVOID handler = nullptr;
    if (!handler) handler = AddVectoredExceptionHandler(1, WatchHandler);
    g_watchAddr = addr;
    g_watchHits = 0;
    g_watchReads = reads;
    std::thread([addr, reads] {
        const DWORD self = GetCurrentThreadId(), pid = GetCurrentProcessId();
        HANDLE snap = CreateToolhelp32Snapshot(TH32CS_SNAPTHREAD, 0);
        THREADENTRY32 te{sizeof te};
        int armed = 0;
        for (BOOL ok = Thread32First(snap, &te); ok; ok = Thread32Next(snap, &te)) {
            if (te.th32OwnerProcessID != pid || te.th32ThreadID == self) continue;
            HANDLE t = OpenThread(THREAD_GET_CONTEXT | THREAD_SET_CONTEXT | THREAD_SUSPEND_RESUME, FALSE, te.th32ThreadID);
            if (!t) continue;
            if (SuspendThread(t) != DWORD(-1)) {
                CONTEXT c{};
                c.ContextFlags = CONTEXT_DEBUG_REGISTERS;
                if (GetThreadContext(t, &c)) {
                    c.Dr0 = addr;
                    c.Dr7 = addr ? ((c.Dr7 & ~0xF0003ull) | 1ull | ((reads ? 3ull : 1ull) << 16) | (3ull << 18)) : (c.Dr7 & ~0xF0003ull);
                    if (SetThreadContext(t, &c)) ++armed;
                }
                ResumeThread(t);
            }
            CloseHandle(t);
        }
        CloseHandle(snap);
        log::Info("watchwrite 0x{:X}: {} threads", addr, armed);
    }).detach();
}

int MemFindRegionRaw(uintptr_t base, size_t size, int32_t a, int32_t b, uintptr_t* found, int cap) {
    int n = 0;
    __try {
        const auto* p = reinterpret_cast<const int32_t*>(base);
        const size_t count = size / 4;
        for (size_t i = 0; i + 4 < count && n < cap; ++i)
            if (p[i] == a)
                for (size_t k = 1; k <= 4; ++k)
                    if (p[i + k] == b) { found[n++] = base + i * 4; break; }
    } __except (EXCEPTION_EXECUTE_HANDLER) {}
    return n;
}
int MemFindRegion(uintptr_t base, size_t size, int32_t a, int32_t b, int hits) {
    uintptr_t found[40];
    const int n = MemFindRegionRaw(base, size, a, b, found, 40 - hits);
    for (int i = 0; i < n; ++i) log::Info("memfind {} {}: 0x{:X}", a, b, found[i]);
    return hits + n;
}

constexpr std::array<const char*,15> kHollowKnightArenas={"hollow_knight_pure_vessel","hollow_knight_nightmare_king_grimm",
    "hollow_knight_absolute_radiance","hollow_knight_hornet_sentinel","hollow_knight_sisters_of_battle","hollow_knight_watcher_knights",
    "hollow_knight_failed_champion","hollow_knight_soul_tyrant","hollow_knight_lost_kin","hollow_knight_white_defender",
    "hollow_knight_grey_prince_zote","hollow_knight_winged_nosk","hollow_knight_great_nailsage_sly","hollow_knight_paintmaster_sheo",
    "hollow_knight_god_tamer"};
constexpr std::array<const char*,15> kHollowKnightNames={"Pure Vessel","Nightmare King Grimm","Absolute Radiance","Hornet (Sentinel)",
    "Sisters of Battle","Watcher Knights","Failed Champion","Soul Tyrant","Lost Kin","White Defender","Grey Prince Zote",
    "Winged Nosk","Great Nailsage Sly","Paintmaster Sheo","God Tamer"};
// 2D arenas offered by the Lab: the fixed Hollow Knight rooms, then every
// installed Silksong room (data/arenas/hollow_knight_silksong_*.json, written by
// tools/silksong/arena_configs.py), so new Silksong fights need no DLL change.
struct Arena2DEntry { std::string id, name; };
// Everything the Weapons page can give, read from the data files: Nightwatch guns (data/weapons/nw_*.json), call-ins
// (data/nightwatch_callins.json), Minecraft (mc_*), Valheim (vh_*), MHW (mhw_* and variants.json), the ELDEN RING imports
// (er_weapons.json) and any other file with a "weapon" entry. "Give" applies the item's trigger SpEffect; its award event in
// common.emevd (standalone: tools/lab/install_lab_warps.py, addon: tools/streams/encounters_stream.py) hands over the
// item lot. The addon lists its award triggers in data/weapons/awards.json: what this build cannot give is not offered.
enum class GiveGroup { Nightwatch, CallIns, Minecraft, Valheim, MonsterHunter, EldenRing, Other };
constexpr std::array<const char*, 7> kGiveGroups{"Guns", "Strikes (single use)", "Minecraft", "Valheim", "Monster Hunter", "Elden Ring",
                                                 "Other weapons"};
struct ImportedWeapon { std::string key, name; int32_t id = 0, trigger = 0; GiveGroup group = GiveGroup::Other; std::string about; };
constexpr int32_t kWeaponTriggerBase = 66990500;

// A few plain words from the item's own values; a "plain" text in the data goes first.
std::string PlainWords(const nlohmann::json& j, const nlohmann::json& w, GiveGroup group) {
    for (const auto* from : {&j, &w})
        if (const auto text = from->value("plain", std::string()); !text.empty()) return text;
    if (group == GiveGroup::Nightwatch) {
        const auto charge = j.find("charge");
        const std::string kind = j.value("automatic", false) ? "auto rifle" : j.value("pellets", 1) > 1 ? "shotgun"
                               : j.value("gravity", 0.0) > 0 ? "grenade launcher"
                               : charge != j.end() && charge->is_object() ? "sniper rifle, hold to charge" : j.value("role", "gun");
        return std::format("{}, {} rounds", kind, j.value("clip", 0));
    }
    if (group == GiveGroup::CallIns) {
        if (j.contains("heal")) return std::format("heals you and refills your gun for {:.0f} s", j.value("duration", 0.0));
        if (j.contains("rate")) return std::format("a turret lamp, shoots enemies for {:.0f} s", j.value("duration", 0.0));
        if (j.value("blasts", 1) > 1) return std::format("airstrike: {} blasts in a line", j.value("blasts", 1));
        return std::format("one huge blast after {:.1f} s", j.value("delay", 0.0));
    }
    if (const auto kind = w.value("class", std::string()); !kind.empty()) return kind;
    // item text: the first line is flavour, the rest says what it does
    const auto caption = w.value("caption", std::string());
    const auto line = caption.find('\n');
    return line == std::string::npos ? caption : caption.substr(line + 1);
}

const std::vector<ImportedWeapon>& ImportedWeapons(const std::wstring& root) {
    static std::vector<ImportedWeapon> list;
    static std::once_flag once;  // asked by the game thread and the menu
    std::call_once(once, [&] {
        const fs::path data = fs::path(root) / "data", dir = data / "weapons";
        const auto read = [](const fs::path& f, auto&& use) {
            if (!fs::exists(f)) return;
            try { use(nlohmann::json::parse(std::ifstream(f))); }
            catch (const std::exception& e) { log::Warn("lab: give list: {} unreadable: {}", f.filename().string(), e.what()); }
        };
        const auto add = [&](std::string key, const nlohmann::json& j, const nlohmann::json& w, GiveGroup group) {
            const int32_t id = w.value("id", 0), trigger = w.value("trigger", 0);
            if (id && trigger) list.push_back({std::move(key), w.value("name", std::string("(no name)")), id, trigger, group, PlainWords(j, w, group)});
        };
        read(dir / "er_weapons.json", [&](const nlohmann::json& doc) {
            int i = 0;
            for (const auto& w : doc.at("weapons"))
                list.push_back({w.value("key", ""), w.value("name", ""), w.value("id", 0), kWeaponTriggerBase + i++, GiveGroup::EldenRing, ""});
        });
        std::vector<fs::path> files;
        std::error_code ec;
        for (const auto& e : fs::directory_iterator(dir, ec))
            if (e.path().extension() == ".json") files.push_back(e.path());
        std::sort(files.begin(), files.end());
        for (const auto& f : files) {
            const auto key = f.stem().string();
            const auto group = key.starts_with("nw_") || key.starts_with("ar_") ? GiveGroup::Nightwatch : key.starts_with("mc_vh_") ? GiveGroup::Valheim : key.starts_with("mc_") ? GiveGroup::Minecraft
                             : key.starts_with("vh_") ? GiveGroup::Valheim : key.starts_with("mhw_") ? GiveGroup::MonsterHunter : GiveGroup::Other;
            read(f, [&](const nlohmann::json& j) {
                if (!j.is_object() || !j.contains("weapon") || !j.at("weapon").is_object()) return;
                add(key, j, j.at("weapon"), group);
                if (j.contains("variants"))  // bowguns
                    for (auto v : j.at("variants")) {
                        if (!v.contains("class")) v["class"] = j.at("weapon").value("class", "");
                        add(v.value("key", ""), v, v, group);
                    }
            });
        }
        read(dir / "variants.json", [&](const nlohmann::json& doc) {  // more MHW weapons on the same movesets (tools/weapons/mhw_variants.py)
            for (const auto& v : doc.at("weapons")) add(v.value("key", ""), v, v, GiveGroup::MonsterHunter);
        });
        read(data / "nightwatch_callins.json", [&](const nlohmann::json& doc) {
            for (const auto& [key, c] : doc.at("callins").items())
                if (c.value("award", 0)) list.push_back({key, c.value("name", key), c.value("goods", 0), c.value("award", 0), GiveGroup::CallIns,
                                                         PlainWords(c, c, GiveGroup::CallIns)});
        });
        read(dir / "awards.json", [&](const nlohmann::json& doc) {
            const auto have = doc.at("triggers").get<std::set<int32_t>>();
            std::erase_if(list, [&](const ImportedWeapon& w) { return !have.contains(w.trigger); });
        });
        std::stable_sort(list.begin(), list.end(), [](const auto& a, const auto& b) { return a.group < b.group; });
        std::array<int, kGiveGroups.size()> count{};
        for (const auto& w : list) ++count[size_t(w.group)];
        for (size_t k = 0; k < count.size(); ++k)
            if (count[k]) log::Info("lab: give list: {} {}", count[k], kGiveGroups[k]);
    });
    return list;
}

// Call-ins are goods: nothing to equip, the award event alone does it. It takes one trigger every 5 s.
std::string GiveCallIn(const ImportedWeapon& item) {
    static std::map<int32_t, std::chrono::steady_clock::time_point> last;
    const auto now = std::chrono::steady_clock::now();
    if (const auto it = last.find(item.trigger); it != last.end() && now - it->second < std::chrono::milliseconds(6500))
        return item.name + ": wait a few seconds before taking another one";
    if (!game::ApplySpEffect(game::MainPlayer(), item.trigger)) return item.name + ": could not be given (no player, or its rows are not installed)";
    last[item.trigger] = now;
    return item.name + ": on its way into your items - put it in a quick slot and use it like a flask";
}
const std::vector<Arena2DEntry>& Arenas2D(const std::wstring& root) {
    static std::vector<Arena2DEntry> list;
    static bool read = false;
    if (std::exchange(read, true)) return list;
    std::error_code ec;
    for (size_t i = 0; i < kHollowKnightArenas.size(); ++i)  // a package may come without them
        if (fs::exists(fs::path(root) / "data/arenas" / (std::string(kHollowKnightArenas[i]) + ".json"), ec)) list.push_back({kHollowKnightArenas[i], kHollowKnightNames[i]});
    std::vector<Arena2DEntry> silk;
    for (const auto& f : fs::directory_iterator(fs::path(root) / "data/arenas", ec)) {
        const std::string stem = f.path().stem().string();
        if (f.path().extension() != ".json" || !stem.starts_with("hollow_knight_silksong_")) continue;
        std::string name = stem;
        try { name = nlohmann::json::parse(std::ifstream(f.path())).value("name", stem) + " (Silksong)"; } catch (...) {}
        if (fs::exists(fs::path(root) / "mod/hollow_knight" / stem.substr(std::string("hollow_knight_").size()) / "world/world.json")) silk.push_back({stem, name});
    }
    std::sort(silk.begin(), silk.end(), [](const auto& a, const auto& b) { return a.name < b.name; });
    list.insert(list.end(), silk.begin(), silk.end());
    // Terraria fights (data/arenas/terraria_*.json, tools/terraria/arena_configs.py)
    std::vector<Arena2DEntry> terra;
    for (const auto& f : fs::directory_iterator(fs::path(root) / "data/arenas", ec)) {
        const std::string stem = f.path().stem().string();
        if (f.path().extension() != ".json" || !stem.starts_with("terraria_")) continue;
        try { terra.push_back({stem, nlohmann::json::parse(std::ifstream(f.path())).value("name", stem) + " (Terraria)"}); } catch (...) {}
    }
    std::sort(terra.begin(), terra.end(), [](const auto& a, const auto& b) { return a.name < b.name; });
    list.insert(list.end(), terra.begin(), terra.end());
    if (list.empty()) log::Info("arena2d: no 2D fights in this package");
    return list;
}

enum class Cmd {
    ToggleMenu, Select, Spawn, Despawn, Reset, Respawn, HealBoss, KillBoss, ResetPlayer, ToggleInvincible, ToggleAi,
    SetArena, Reload, Dump, Back, AnimPrev, AnimNext, AnimPlay, AnimLoop, Enter2D, Leave2D, WarpArena, NextPhase,
    SelectNightlord, SpawnNightlord, StopNightlord, GiveWeapon, SpawnDuo
};
// Boss Lab test arenas (owner 2026-10-26: the Sparring Grounds are too small). The Lab applies the arena's trigger
// SpEffect to the player; its common.emevd event (tools/lab/install_lab_warps.py WARPS, also used by the addon) runs WarpToMap. Rows:
// data/lab_regulation_rows.json.
struct LabArena { const char* key; const char* label; int32_t speffect; };
std::atomic<bool> g_photo{false};  // lab command "photo 1": no developer line in screenshots
struct PhotoCam { float distance = 9, angle = 35, height = 2, aim = 1.5f, fov = 50; };  // dev: pictures of an enemy from the side
std::optional<PhotoCam> g_photoCam;
constexpr std::array<LabArena, 5> kLabArenas{{
    {"large", "Large open field (m16)", 66990110},  // recommended: no live native enemies, fight music off
    {"heolstor", "Heolstor's arena (m18)", 66990120},  // the native Nightlord is live there
    {"straghess", "Straghess's arena (m16_10)", 66990130},  // the native boss is live and hostile
    {"chapel", "Chapel area (m13)", 66990100},
    {"roundtable", "Back to the Roundtable", 66990190},
}};
struct Command {
    Cmd cmd;
    int arg = 0;
};
struct NightlordItem { std::string id,name,description,reason,placement; bool ready=false; };

struct Snapshot {  // game thread -> render thread
    bool menuOpen = false, testMode = false, discovered = false, invincible = false, aiOff = false;
    std::vector<BossDef> bosses;
    int selected = 0;
    std::string bossName, bossState = "none", status, discovery, layout;
    bool arena2dBusy = false;
    std::string arena2dStatus;
    int bossHp = 0, bossMaxHp = 0;
    bool nightreignBossBar = false;
    uint64_t bossEncounter = 0;
    bool bossAlive = false, arenaSet = false;
    Vec3 arena, player;
    std::deque<std::string> lines;
    // animation test mode
    std::string animLine;
    int animIndex = -1, animCount = 0;
    bool animLoop = false;
    std::vector<NightlordItem> nightlords;
    int selectedNightlord=0;
    bool nightlordRunning=false;
    bool nightlordSelected=false;
    std::string nightlordStatus;
    std::optional<poopreign::NightlordPreview::Bar> nightlordBar;
    bool finale = false;                       // the crowd of a real Nightlord fight: its bar shows without the lab
    std::string finaleTitle, finaleNotice, coopLine;
    bool coopLinked = false;
    float finaleLeft = 0;
};

std::mutex g_cmdMutex, g_snapMutex;
std::vector<Command> g_cmds;
Snapshot g_snap;

// BossDef::Downed (ELDEN RING Scadutree Avatar): the body collapses into its critical window instead of dying.
struct DownState { bool active = false, finished = false, critical = false; float t = 0, critAt = 0, biggestHit = 0;
                   int32_t floor = 1; std::optional<int32_t> lastHp; };

// Same NR animation id across behaviour-variation offsets (the engine plays 1020002 for a requested 20002).
bool SameClip(int32_t a, int32_t b) { return a >= 0 && b >= 0 && a % 1000000 == b % 1000000; }

// Returns true while the downed window holds the death hand-off back. Source: events 2050482811/12 (tracker HP 0 ->
// ForceAnimation 20004), 2050482815 (immortal until the critical receiver's 20011445), anim 20004 (Death State 9.1 s).
bool TickDowned(float dt, uintptr_t chr, const BossDef& def, DownState& s, bool* killRequested) {
    if (!def.successorDowned || s.finished || !chr) return false;
    const auto& d = *def.successorDowned;
    const auto hp = game::Hp(chr);
    if (!hp || (*hp)[1] <= 0) return false;
    if (!s.active) {
        if ((*hp)[0] <= 0) { s.finished = true; return false; }  // overkill before the window: plain death hand-off
        if (s.lastHp && (*hp)[0] < *s.lastHp) s.biggestHit = std::max(s.biggestHit, float(*s.lastHp - (*hp)[0]));
        s.lastHp = (*hp)[0];
        const float margin = std::max(1.5f * s.biggestHit, d.margin * float((*hp)[1]));
        if (float((*hp)[0]) > margin) return false;
        s.active = true; s.t = 0; s.floor = std::max(1, (*hp)[0]);
        const bool played = game::RequestAnimation(chr, d.clip);
        log::Info("lab: {} down at {}/{} HP: critical window {} s (clip {} {})", def.id, (*hp)[0], (*hp)[1], d.window, d.clip,
                  played ? "played" : "NOT played");
        return true;
    }
    s.t += dt;
    if (!s.critical && d.criticalEffect > 0 && game::HasSpEffect(chr, d.criticalEffect).value_or(false)) {
        s.critical = true; s.critAt = s.t;
        log::Info("lab: {} receives a critical in its down window ({:.1f} s)", def.id, s.t);
    }
    if ((*hp)[0] <= 0) { s.finished = true; return false; }
    if (!s.critical && (*hp)[0] < s.floor) game::SetHp(chr, s.floor);  // immortal until a critical lands
    if (s.t >= d.window && (!s.critical || s.t >= s.critAt + 3.5f)) {
        s.finished = true;
        if (killRequested) *killRequested = true;
        game::SetHp(chr, 0);  // the source clip's own Death State (20004 at 9.1 s); never left standing at the floor
        log::Info("lab: {} down window over (critical: {})", def.id, s.critical ? "yes" : "no");
    }
    return !s.finished;
}

// The source carry effect (Scadutree 4403: changeHpRate 30) on the next body; HP-rate fallback if the engine call fails.
void ApplyCarry(uintptr_t created, int32_t effect, float rate, const std::string& id) {
    if (effect <= 0 && rate <= 0) return;
    if (effect > 0 && game::ApplySpEffect(created, effect)) {
        log::Info("lab: {} starts with the critical carried over (effect {})", id, effect);
        return;
    }
    if (rate > 0)
        if (const auto hp = game::Hp(created)) {
            game::SetHp(created, std::max(1, static_cast<int32_t>(std::lround(float((*hp)[1]) * (1.f - rate)))));
            log::Info("lab: {} starts with the critical carried over (-{:.0f} % HP)", id, rate * 100);
        }
}

struct State {
    std::wstring root;
    std::vector<BossDef> bosses;
    int selected = 0;
    bool menuOpen = false, testMode = false, invincible = false, aiOff = false;
    std::optional<Vec3> arena;        // havok space of the CURRENT load only (havok re-centres on every load)
    uintptr_t arenaPlayer = 0;        // player object the anchor was taken with
    std::optional<Vec3> lastPlayerPos;
    bool teleporting = false;         // our own Reset Player move (not a load)
    int lastPlayerHp = -1, lastBossHp = -1;
    bool killRequested = false;       // F6: the instant-kill guard lets it through
    game::Spawner spawner;
    std::optional<BossDef> pending;   // spawn requested, waiting for the creator
    game::Tracked boss;
    std::optional<BossDef> bossDef;
    uint64_t bossEncounter = 0;
    BossController controller;
    Ror2Controller ror2;              // RoR2 imports (controller type "ror2")
    struct DummyProbe { int dummy = -1; std::string effect; float left = 0, next = 0; } dummyProbe;  // lab cmd ror2dummy
    McController mc;                  // Minecraft imports (controller type "minecraft")
    VhController vh;                  // Valheim imports (controller type "valheim")
    Hd2Controller hd2;                // HELLDIVERS 2 imports (controller type "hd2")
    TungController tung;              // TUNG import (controller type "tung")
    GrannyController granny;          // Granny import (controller type "granny")
    std::optional<std::pair<Vec3, float>> tungSwap;  // Tung was hit: a random spawnable boss takes his place
    SourceEvents events;              // original EMEVD self-effect rules (ER imports)
    bool animationTesting = false;
    // Applying an arena trigger SpEffect only succeeds as far as the SpEffect: the WarpToMap itself lives in
    // mod/event/common.emevd.dcx (standalone: tools/lab/install_lab_warps.py, addon: tools/streams/encounters_stream.py). With that file absent the Lab still reported
    // "trigger applied" and every test silently ran where the player already stood - the 2026-11-02 DS2 projectile
    // batch spent an hour in the Roundtable Hold believing it was in m16. Re-check the position and say so instead.
    float warpCheck = -1;
    float playerAnimProbe = -1;       // seconds left to log the player's playing animation after a playeranim request             // seconds left before the post-warp position check (< 0 = idle)
    Vec3 warpFrom{};
    uintptr_t warpPlayer = 0;         // player object the warp started with; a load drops it
    bool warpLoaded = false;
    std::string warpLabel;
    std::vector<game::Tracked> graveyard;  // despawned bosses (kept dead, out of sight)
    struct Companion { BossDef def; game::Tracked chr; BossController controller; int maxHp = 0; Ror2Controller ror2{}; McController mc{}; VhController vh{}; Hd2Controller hd2{};
                       int mirrorSeen = -1; std::deque<std::pair<float, int>> mirrorQueue;
                       int echoClip = -1; float echoTime = -1; std::vector<size_t> echoDone;  // original partner attack cues
                       // source helper (BossDef::EffectHelper index of the leader's rule; -1 = ordinary companion)
                       int helperRule = -1; float helperAge = 0, helperRemoveIn = -1, helperHoldWait = 0; bool helperReturned = false;
                       std::optional<int32_t> helperLastHp; };
    std::vector<Companion> companions;      // extra actors of a multi-enemy encounter (e.g. Headless Ape duo)
    // linked companion (BossDef::Linked, DS3 Twin Princes): revive / death sequence in progress (< 0 = none)
    struct LinkState { float revive = -1, death = -1, biggestHit = 0; bool healed = false, partnerSeen = false; std::optional<int32_t> lastHp; } link;
    bool linkBusy = false;                  // the linked sequence plays: both controllers wait
    // source duo (BossDef::Duo): partners seen alive, survivors empowered (heal pending: seconds left)
    int reinforceLeft = 0; float reinforceTimer = 0; int reinforceMaxHp = 0; int reinforceClip = -1;  // BossDef::Reinforcements
    struct DuoState { std::vector<std::string> partnerSeen; std::vector<std::pair<std::string, float>> empowered; } duo;
    int goneCompanionMaxHp = 0;             // unloaded companions still count (dead) toward the shared health bar
    std::deque<std::pair<BossDef, Vec3>> companionQueue;  // waiting for the spawner
    // source helper events (BossDef::EffectHelper): spawned through the companion slot after the ordinary queue
    struct HelperSpawn { BossDef def; Vec3 at; int rule = -1; int32_t clip = -1; std::optional<float> yaw; };
    std::deque<HelperSpawn> helperQueue;
    std::vector<bool> helperHad;                          // per effect_helpers rule: the trigger effect was present last tick
    int helperPendingRule = -1; int32_t helperPendingClip = -1; std::optional<float> helperPendingYaw;
    float helperHoldTimer = 0;                            // rate limit for re-requesting the leader's held clip
    // companions that join later (boss.json companions[].join_after_s / join_below_hp, DS2 Ruin Sentinels drop in)
    struct DelayedCompanion { BossDef def; Vec3 at; float wait = 0, belowHp = 0; };
    std::vector<DelayedCompanion> companionDelayed;
    std::optional<BossDef> companionPending;
    // POOPREIGN world actors (roaming groups, extra field bosses / POI groups): not part of a Boss Lab encounter
    // they keep the registry's own behaviour: a phase successor rises where one falls, companions come along, controller
    // summons join - all in the same group, so the gamemode's encounter director sees one fight
    struct WorldActor { BossDef def; game::Tracked chr; std::string group; BossController controller; Ror2Controller ror2{}; McController mc{}; VhController vh{}; Hd2Controller hd2{};
                        TungController tung{}; GrannyController granny{};
                        int maxHp = 0; float deadFor = 0; bool handedOff = false; Vec3 lastPos{};
                        poopreign::WorldAwareness awareness; std::optional<bool> awarenessReceipt; bool idleIssued = false; uint32_t ownedPauseFlags = 0; bool sawDeath = false;
                        bool nativeOwned = false; bool engaged = false;
                        uint32_t assemblyFlags=0;
                        bool nativeAnimationSeen = false, nativeAnimationWarned = false; float nativeAnimationWait = 0;
                        SourceEvents events{}; DownState down{}; };
    struct WorldSpawn { BossDef def; Vec3 at; std::string group; bool successor = false; std::optional<float> yaw;
                        float hpFraction = 1.0f; int32_t animation = -1; bool phaseHandoff=false;
                        int32_t carryEffect = -1; float carryRate = 0; };  // source phase hand-off (shared HP, ForceAnimation)
    // Temporary spell actors are owned by one caster, never encounter members or reward gates.
    struct SpellGroup {
        game::Tracked boss;
        std::vector<Companion> companions;
        std::deque<HelperSpawn> helperQueue;
        std::vector<bool> helperHad;
        int helperPendingRule = -1;
        float helperHoldTimer = 0;
        bool active = false;
    };
    std::map<uint64_t, SpellGroup> spells;
    struct SpellRequest { game::Tracked caster; HelperSpawn spawn; };
    std::optional<SpellRequest> spellPending;
    std::vector<WorldActor> world;
    std::deque<WorldSpawn> worldQueue;
    std::optional<WorldSpawn> worldPending;
    std::vector<NightlordItem> nightlords;
    std::map<std::string,nlohmann::json> nightlordGraphs;
    int selectedNightlord=0;
    bool nightlordSelected=false,nightlordCancelPending=false;
    poopreign::NightlordPreview nightlordPreview;
    // Pile-up Nightlord fights (poopreign/finale.hpp)
    struct Finale {
        enum class Stage { Watch, Hold, Crowd, Release, Off } stage = Stage::Watch;
        std::vector<poopreign::finale::Entry> all;
        int pick = -1;
        std::string force;                 // lab command: this one, in any loop
        float seen = 0, noticeLeft = 0, check = 0;
        std::map<uint64_t, uint32_t> frozen;  // Nightlord body -> the flags this fight set
        std::vector<uint64_t> weakened;
        std::string title, notice;
        // Nothing may block the run: bodies that cannot die or cannot be reached are brought back once, then removed.
        struct Watch { int hp = 0; float atOne = 0, killed = 0, away = 0, high = 0; bool moved = false; };
        std::map<uint64_t, Watch> watch;   // by body handle
        std::vector<uint64_t> dropped;
        std::string guarded;               // the crowd these belong to
        float quiet = 0, total = 0, empty = 0; bool gathered = false;
    } finale;
    // impact hosts (lab::mc_host) by registry id - minecraft.impact (Minecraft / Valheim / HD2), minecraft.impact_ror2
    // (RoR2 hit runtime); std::map keeps each definition's address stable for mc_host
    struct Sorcery {
        float clipTime = -1;
        struct Bolt { Vec3 at, velocity; float life = 5.f; };
        std::vector<Bolt> bolts;
    };
    std::map<uintptr_t, Sorcery> sorcery;
    std::map<std::string, BossDef> hostDefs;
    std::string hostPendingId;
    bool hostPending = false;
    Vec3 hostPark;
    // successor chain (phase actors)
    std::optional<float> successorTimer;
    std::optional<Vec3> successorAt;
    std::optional<float> successorYaw;
    bool successorSpawning = false;
    float successorWait = 0;
    float successorHpFraction = 1.0f;  // shared HP pool carried into the next phase (1 = full)
    int32_t successorAnimation = -1;   // source ForceAnimation for the next phase
    DownState down;                    // BossDef::Downed critical window of the current boss
    int32_t successorCarryEffect = -1; // a critical landed in that window: the source carry effect for the next phase
    float successorCarryRate = 0;      // ... and its HP-rate fallback
    std::string status = "POOPREIGN ready - the menu is at the Visual Codex in the Roundtable Hold";
    std::string discovery = "not run yet";
    float discoveryTimer = 0;
    std::deque<std::string> lines;
    // animation test mode (Home/End select, Insert play, Delete loop)
    int animIndex = 0;
    bool animLoop = false;
    int32_t animRequested = -1;       // last animation id we asked for (-1 = none)
    int32_t animRequestId = -1;       // the NR id actually requested for it
    int32_t animSeen = -1;            // last id the time-act module reported (for change logging)
    int animRestarts = 0;
    std::string animBossId;           // boss the selection belongs to
} g;

void Say(std::string s) {
    log::Info("lab: {}", s);
    g.status = s;
    g.lines.push_front(std::move(s));
    while (g.lines.size() > 8) g.lines.pop_back();
}

void Push(Cmd c, int arg = 0) {
    std::lock_guard lock(g_cmdMutex);
    g_cmds.push_back({c, arg});
}

const BossDef* Selected() {
    return g.selected >= 0 && g.selected < static_cast<int>(g.bosses.size()) ? &g.bosses[static_cast<size_t>(g.selected)] : nullptr;
}

void StopNightlordTest();

// ---- pile-up Nightlord fights -----------------------------------------------------------------------------------
using FinaleStage = State::Finale::Stage;
void LoadFinales() {
    std::string error;
    g.finale.all = poopreign::finale::Load(fs::path(g.root) / "data/poopreign/finales.json", &error);
    if (!error.empty()) { log::Info("finale: {}", error); return; }
    // a crowd with a body this build cannot spawn is left out, never half spawned
    std::erase_if(g.finale.all, [](const poopreign::finale::Entry& e) {
        for (const auto& segment : e.graph.at("segments"))
            for (const auto& a : segment.at("actors")) {
                const auto id = a.at("id").get<std::string>();
                const auto it = std::find_if(g.bosses.begin(), g.bosses.end(), [&](const BossDef& b) { return b.id == id; });
                if (it == g.bosses.end() || !it->playable()) { log::Warn("finale: {} left out, {} cannot spawn", e.id, id); return true; }
            }
        return false;
    });
    log::Info("finale: {} pile-up Nightlord fights ready", g.finale.all.size());
}
void FinaleNotice(std::string title, std::string text, float seconds) {
    log::Info("finale: {} | {}", title, text);
    g.finale.title = std::move(title), g.finale.notice = std::move(text), g.finale.noticeLeft = seconds;
}
void ReleaseNightlord() {
    for (const auto& c : game::chars::All())
        if (const auto it = g.finale.frozen.find(game::Handle(c.chr)); it != g.finale.frozen.end() && game::SetDebugFlags(c.chr, 0, it->second)) g.finale.frozen.erase(it);
    // one that is not to be found in this frame stays listed: TickFinale asks again, it must never stay frozen
}
bool StartFinale(const Vec3& centre) {
    const auto& e = g.finale.all[size_t(g.finale.pick)];
    std::string error;
    if (!g.nightlordPreview.Start(e.graph, {centre.x, centre.y, centre.z}, &error)) { log::Warn("finale: {} did not start: {}", e.id, error); return false; }
    FinaleNotice(e.name, e.tagline, 7);
    g.finale.stage = FinaleStage::Crowd;
    return true;
}
void ForceFinale(const std::string& id, bool here) {
    const auto it = std::find_if(g.finale.all.begin(), g.finale.all.end(), [&](const poopreign::finale::Entry& e) { return e.id == id || e.id == "finale." + id; });
    if (it == g.finale.all.end()) { log::Warn("finale: unknown fight {}", id); return; }
    g.finale.force = it->id;
    log::Info("finale: {} {}", it->id, here ? "now" : "with the next Nightlord");
    if (!here) return;
    if (const auto p = game::Position(game::MainPlayer())) {
        g.finale.pick = int(it - g.finale.all.begin());
        g.finale.force.clear();
        StopNightlordTest();
        StartFinale({p->x, p->y + .5f, p->z + 14.f});
    }
}
void TickFinaleGuard(float dt) {
    auto& f = g.finale;
    if (f.stage != FinaleStage::Crowd || !g.nightlordPreview.Running()) { f.guarded.clear(); return; }
    if (f.guarded != g.nightlordPreview.Tag()) f.guarded = g.nightlordPreview.Tag(), f.watch.clear(), f.dropped.clear(), f.quiet = f.total = f.empty = 0, f.gathered = false;
    const auto player = game::MainPlayer();
    const auto at = game::Position(player);
    if (!at || game::Hp(player).value_or(std::array<int32_t, 2>{0, 0})[0] <= 0) return;  // a dead player is no reason to hurry
    const float yaw = game::Yaw(player).value_or(0.f);
    int placed = 0;
    const auto bring = [&](State::WorldActor& w) {  // a fan in front of the player
        const float a = yaw + (placed++ - 1) * .5f;
        game::SetPosition(w.chr.chr, {at->x + std::sin(a) * 9, at->y + .3f, at->z + std::cos(a) * 9});
    };
    const auto drop = [&](State::WorldActor& w, const char* why) {
        const auto hp = game::Hp(w.chr.chr).value_or(std::array<int32_t, 2>{0, 0});
        const auto p = game::Position(w.chr.chr).value_or(w.lastPos);
        log::Warn("finale: {} removed ({}) at {}/{} HP, ({:.1f}, {:.1f}, {:.1f})", w.def.id, why, hp[0], hp[1], p.x, p.y, p.z);
        w.handedOff = true;  // no later phase of it
        game::SetHp(w.chr.chr, 0);
        game::SetPosition(w.chr.chr, {p.x, p.y - 60.f, p.z});
        f.dropped.push_back(game::Handle(w.chr.chr));
    };
    bool hurt = false;
    std::vector<State::WorldActor*> living;
    for (auto& w : g.world) {
        if (!w.group.starts_with(f.guarded + ".") || !w.chr.valid() || g.nightlordPreview.Assembling(w.group)) continue;
        const auto handle = game::Handle(w.chr.chr);
        if (std::find(f.dropped.begin(), f.dropped.end(), handle) != f.dropped.end()) continue;
        const auto hp = game::Hp(w.chr.chr);
        const auto p = game::Position(w.chr.chr);
        if (!hp || !p || (*hp)[0] <= 0) continue;
        auto [it, fresh] = f.watch.try_emplace(handle);
        auto& k = it->second;
        const bool same = !fresh && k.hp == (*hp)[0];
        hurt |= fresh || (*hp)[0] < k.hp;
        k.hp = (*hp)[0];
        if (k.killed > 0) { if ((k.killed += dt) > 2) { drop(w, "cannot die"); continue; } }
        else if (same && !w.down.active && (*hp)[0] <= std::max(1, (*hp)[1] / 100)) {
            if ((k.atOne += dt) > 20) k.killed = dt, game::SetHp(w.chr.chr, 0), log::Info("finale: {} stayed at {} HP, finished off", w.def.id, (*hp)[0]);
        } else k.atOne = 0;
        const float up = p->y - at->y, flat = std::hypot(p->x - at->x, p->z - at->z);
        k.away = up < -15 || flat > 60 ? k.away + dt : 0;
        k.high = up > 15 ? k.high + dt : 0;
        if (k.away > 5 || k.high > 20) {
            if (k.moved) { drop(w, "out of reach"); continue; }
            log::Info("finale: {} was out of reach ({:.0f} m up, {:.0f} m away), brought back", w.def.id, up, flat);
            k.moved = true, k.away = k.high = 0;
            bring(w);
        }
        living.push_back(&w);
    }
    f.total += dt;
    f.quiet = hurt || living.empty() ? 0 : f.quiet + dt;
    if (hurt) f.gathered = false;
    if (f.quiet > 60 && !f.gathered) {
        f.gathered = true;
        log::Info("finale: nothing was hurt for a minute, {} bodies gathered", living.size());
        for (auto* w : living) bring(*w);
    } else if (f.quiet > 180) for (auto* w : living) drop(*w, "nobody could hurt it");
    // Bodies the game took away before they fell count as alive for ever: with nobody left and nobody to come, the crowd is over.
    f.empty = living.empty() && !g.nightlordPreview.Assembling() && !g.worldPending && g.worldQueue.empty() ? f.empty + dt : 0;
    if (f.total > 1500 || f.empty > 60) {
        log::Warn("finale: {}, the crowd leaves", f.empty > 60 ? "nobody of it is left" : "25 minutes are over");
        StopNightlordTest();
        if (!f.frozen.empty()) { ReleaseNightlord(); f.stage = FinaleStage::Release; FinaleNotice("THE CROWD IS GONE", "The Nightlord is weakened. Finish it.", 6); }
    }
}
void TickFinale(float dt) {
    auto& f = g.finale;
    if (f.noticeLeft > 0) f.noticeLeft -= dt;
    if (f.all.empty()) return;
    const auto player = game::MainPlayer();
    const auto loop = poopreign::loop::Snapshot();
    const auto flag = [](uint32_t id) { return poopreign::native::Flag(id).value_or(false); };
    if (f.stage == FinaleStage::Crowd && f.frozen.empty() && !f.weakened.size() && !flag(7510)) {  // lab: no Nightlord here
        if (!g.nightlordPreview.Running()) f.stage = FinaleStage::Watch, FinaleNotice("CROWD GONE", g.nightlordPreview.Completed() ? "" : g.nightlordPreview.Status(), 5);
        return;
    }
    // Only inside the Nightlord's own stage, alone, and never after its victory or a defeat.
    const bool stage = loop.enabled && loop.inExpedition && flag(7510) && !flag(7512) && !flag(7513) && !flag(7516);
    if (!stage) {
        if (f.stage == FinaleStage::Crowd) StopNightlordTest();
        if (f.stage != FinaleStage::Watch || !f.frozen.empty()) ReleaseNightlord(), f.frozen.clear();
        f.stage = FinaleStage::Watch, f.seen = 0, f.pick = -1, f.weakened.clear();
        return;
    }
    if ((f.stage == FinaleStage::Release || f.stage == FinaleStage::Off) && !f.frozen.empty()) ReleaseNightlord();
    if (!player || f.stage == FinaleStage::Off) return;
    const auto at = game::Position(player);
    if (!at) return;
    std::vector<game::chars::Info> lords;
    for (const auto& c : game::chars::All()) {
        if (c.player || c.hp <= 0 || !poopreign::finale::NightlordRow(c.npcParam)) continue;
        if (std::any_of(g.world.begin(), g.world.end(), [&](const auto& w) { return !w.nativeOwned && w.chr.chr == c.chr; })) continue;  // one of the crowd
        if (std::hypot(c.pos.x - at->x, c.pos.z - at->z) < 160) lords.push_back(c);
    }
    if (f.stage == FinaleStage::Watch) {
        if (lords.empty()) { f.seen = 0; return; }
        if (f.pick < 0) {
            if (!f.force.empty()) {
                for (size_t i = 0; i < f.all.size(); ++i) if (f.all[i].id == f.force) f.pick = int(i);
                f.force.clear();
            } else if (poopreign::Progress().solo || poopreign::coop::Linked()) {
                // crowds with a game that is switched off stay away
                auto open = f.all;
                for (auto& e : open)
                    for (const auto& part : e.graph.value("segments", nlohmann::json::array()))
                        for (const auto& a : part.value("actors", nlohmann::json::array()))
                            if (!poopreign::codex::Allowed(a.value("id", std::string()))) e.weight = 0;
                if (std::any_of(open.begin(), open.end(), [&](const auto& e) { return e.weight > 0 && e.minLoop <= loop.loop; }))
                    f.pick = poopreign::finale::Pick(open, loop.seed, loop.loop);
            }
            log::Info("finale: loop {}, Nightlord {} arrives {}", loop.loop, lords.front().npcParam, f.pick < 0 ? "alone" : "with " + f.all[size_t(f.pick)].id);
            if (f.pick < 0) { f.stage = FinaleStage::Off; return; }
        }
        f.stage = FinaleStage::Hold;
    }
    if (f.stage == FinaleStage::Hold || f.stage == FinaleStage::Crowd) {
        const auto& l = game::L();
        for (const auto& c : lords)
            if (const auto flags = game::DebugFlags(c.chr)) {
                const uint32_t missing = (l.flagNoActions | l.flagNoMovement | l.flagNoDamage) & ~*flags;
                if (missing && game::SetDebugFlags(c.chr, missing, 0)) f.frozen[game::Handle(c.chr)] |= missing;
            }
    }
    if (f.stage == FinaleStage::Hold) {
        if ((f.seen += dt) > 120) { log::Warn("finale: the crowd could not start for two minutes, the Nightlord fights alone"); ReleaseNightlord(), f.stage = FinaleStage::Off; return; }
        if (f.seen < 5 || game::Hp(player).value_or(std::array<int32_t, 2>{0, 0})[0] <= 0) return;  // its entrance first
        if (g.boss.valid() || g.pending || g.worldPending) return;
        Vec3 centre{at->x, at->y + .5f, at->z + 14};
        if (!lords.empty()) {
            const float dx = lords.front().pos.x - at->x, dz = lords.front().pos.z - at->z, d = std::hypot(dx, dz);
            if (d > 1) centre = {at->x + dx / d * 16, at->y + .5f, at->z + dz / d * 16};
        }
        if (!StartFinale(centre)) ReleaseNightlord(), f.stage = FinaleStage::Off;
        return;
    }
    if (f.stage == FinaleStage::Crowd) {
        if (g.nightlordPreview.Running() || g.nightlordCancelPending) return;
        ReleaseNightlord();
        if (!g.nightlordPreview.Completed()) {
            log::Warn("finale: the crowd broke off ({}), the Nightlord fights alone", g.nightlordPreview.Status());
            f.stage = FinaleStage::Off;
            return;
        }
        f.stage = FinaleStage::Release;
        FinaleNotice("THE CROWD IS GONE", "The Nightlord is weakened. Finish it.", 6);
    }
    // Every Nightlord body (later phases too) starts its part with a third of its health.
    for (const auto& c : lords) {
        const auto handle = game::Handle(c.chr);
        if (std::find(f.weakened.begin(), f.weakened.end(), handle) != f.weakened.end()) continue;
        f.weakened.push_back(handle);
        if (c.maxHp > 3000 && c.hp > c.maxHp / 3) game::SetHp(c.chr, c.maxHp / 3);
        log::Info("finale: Nightlord {} released with {} of {} HP", c.npcParam, game::Hp(c.chr).value_or(std::array<int32_t, 2>{0, 0})[0], c.maxHp);
    }
}

void LoadNightlordTests() {
    g.nightlords.clear();g.nightlordGraphs.clear();
    try {
        const auto path=fs::path(g.root)/"data/poopreign";
        if(!fs::exists(path/"custom_nightlords.json"))return;   // developer list, not in every package
        const auto designs=nlohmann::json::parse(std::ifstream(path/"custom_nightlords.json"));
        nlohmann::json cached=nlohmann::json::object();
        if(std::ifstream file(path/"nightlord_lab.json");file)cached=nlohmann::json::parse(file);
        for(const auto& d:designs.at("entries")) {
            NightlordItem item;
            item.id=d.at("id").get<std::string>();item.name=d.at("name").get<std::string>();item.description=d.value("description",std::string());
            item.placement=d.value("placement",std::string("custom_nightlord"));
            item.reason="Prepare test data with tools/poopreign/nightlord_lab.py, then Reload data (F12).";
            for(const auto& c:cached.value("entries",nlohmann::json::array()))if(c.at("id")==d.at("id")) {
                if(c.at("source_design")!=d) {item.reason="Design changed: refresh Nightlord test data, then F12.";break;}
                item.ready=c.value("ready",false);item.reason=c.value("reason",std::string());
                if(item.ready && !item.reason.empty())item.description+="\n"+item.reason;
                if(item.ready) {
                    for(const auto& segment:c.at("graph").at("segments"))for(const auto& a:segment.at("actors")) {
                        const auto found=std::find_if(g.bosses.begin(),g.bosses.end(),[&](const BossDef& b){return b.id==a.at("id").get<std::string>();});
                        if(found==g.bosses.end() || !found->playable()) {item.ready=false;item.reason="Actor unavailable in loaded spawn registry: "+a.at("id").get<std::string>();}
                        else if(found->linked || found->attackLeader || found->mirrorDelay>0) {item.ready=false;item.reason="This linked/mirrored source encounter needs its dedicated test adapter: "+found->displayName;}
                    }
                    if(item.ready)g.nightlordGraphs[item.id]=c.at("graph");
                }
                break;
            }
            g.nightlords.push_back(std::move(item));
        }
        g.selectedNightlord=std::clamp(g.selectedNightlord,0,std::max(0,int(g.nightlords.size())-1));
    } catch(const std::exception& e) {Say(std::string("Nightlord test list: ")+e.what());}
}

void LoadRegistry() {
    const std::string selectedId = Selected() ? Selected()->id : std::string();
    std::vector<std::string> errors;
    g.bosses = LoadBosses((fs::path(g.root) / "bosses").wstring(), &errors);
    for (const auto& e : errors) log::Warn("lab: boss definition error: {}", e);
    std::string list;
    for (const auto& b : g.bosses) if (b.playable()) list += std::format("{} [{}] ", b.displayName, b.status);
    log::Info("lab: {} catalog entries; spawnable: {}", g.bosses.size(), list);
    poopreign::game::SetRoster(g.bosses);
    poopreign::invasions::SetRoster(g.bosses);
    LoadNightlordTests();
    LoadFinales();
    g.selected = std::clamp(g.selected, 0, std::max(0, static_cast<int>(g.bosses.size()) - 1));
    if (!selectedId.empty())
        for (size_t i = 0; i < g.bosses.size(); ++i)
            if (g.bosses[i].id == selectedId) { g.selected = static_cast<int>(i); break; }
}

void ReloadLayout() {
    std::string rep;
    if (game::LoadLayoutOverrides((fs::path(g.root) / "data" / "layout.json").wstring(), &rep))
        log::Info("lab: layout overrides: {}", rep.empty() ? "(none)" : rep);
}

// The boss stands spawnDistance in front of the arena anchor along +Z (havok space): always the same spot.
void Anchor(const Vec3& p, const char* why) {
    g.arena = p;
    g.arenaPlayer = game::MainPlayer();
    Say(std::format("arena anchor {} ({:.1f}, {:.1f}, {:.1f})", why, p.x, p.y, p.z));
}

// A load (death, warp, quitout) re-centres havok space: positions from before are meaningless afterwards.
void WatchLoads() {
    const uintptr_t player = game::MainPlayer();
    const auto pos = game::Position(player);
    bool reload = player != g.arenaPlayer && g.arena.has_value();
    if (pos && g.lastPlayerPos && !g.teleporting) {
        const float dx = pos->x - g.lastPlayerPos->x, dy = pos->y - g.lastPlayerPos->y, dz = pos->z - g.lastPlayerPos->z;
        const float d2 = dx * dx + dy * dy + dz * dz;
        // Havok re-centres on loads and also while the map streams: every coordinate shifts at once. Walking,
        // rolling or being launched never moves the player 10 m in one frame, so a jump like that invalidates the anchor.
        if (d2 > 5.0f * 5.0f)
            log::Info("lab: player position jumped {:.1f} m in one frame ({:.1f}, {:.1f}, {:.1f}) -> ({:.1f}, {:.1f}, {:.1f})", std::sqrt(d2),
                      g.lastPlayerPos->x, g.lastPlayerPos->y, g.lastPlayerPos->z, pos->x, pos->y, pos->z);
          if (d2 > 4.0f * 4.0f) {
              const bool arenaRecenter = arena2d::Recenter(*g.lastPlayerPos,*pos);
              const auto expeditionShift = !arena2d::Active() && poopreign::game::Snapshot().where == "expedition" ?
                  arena2d::PhysicsShift(*g.lastPlayerPos,*pos) : std::nullopt;
              if (arenaRecenter || expeditionShift) {
                  const float shiftX = expeditionShift ? expeditionShift->x : std::round(dx/8)*8;
                  const float shiftZ = expeditionShift ? expeditionShift->z : std::round(dz/8)*8;
                  poopreign::game::Recenter(shiftX, shiftZ);
                  g.nightlordPreview.Recenter(shiftX,shiftZ);
                  poopreign::invasions::Recenter(shiftX,shiftZ);
                  poopreign::items::Recenter(shiftX,shiftZ);
                  callins::Recenter(shiftX,shiftZ);
                  for (auto& [_, group] : g.spells)
                      for (auto& q : group.helperQueue) { q.at.x += shiftX; q.at.z += shiftZ; }
                  for (auto& queued : g.worldQueue) { queued.at.x += shiftX; queued.at.z += shiftZ; }
                  if (g.worldPending) { g.worldPending->at.x += shiftX; g.worldPending->at.z += shiftZ; }
                  for (auto& actor : g.world) { actor.lastPos.x += shiftX; actor.lastPos.z += shiftZ; }
                  if (g.arena) { g.arena->x += shiftX; g.arena->z += shiftZ; }
              } else if (d2 > 10.0f * 10.0f && !arena2d::HandlesSkyDisplacement(*pos)) reload = true;
          }
    }
    g.teleporting = false;
    g.lastPlayerPos = pos;
    if (reload) {arena2d::Interrupted();StopNightlordTest();g.warpLoaded = true;}
    if (reload && g.arena) {
        g.arena.reset();
        Say("world reloaded / player moved far: arena anchor cleared (the next spawn re-anchors at your position)");
    }
}

// Source HP-threshold phase (successorAtRatio): the living actor has reached the original EMEVD HealthRatio value.
bool PhaseThresholdReached(const BossDef& b, const std::array<int32_t, 2>& hp) {
    return b.successorAtRatio > 0 && hp[1] > 0 && hp[0] > 0 && float(hp[0]) <= b.successorAtRatio * float(hp[1]);
}

// Where a summon appears: the source's own spot behind its summoner (BossDef::Arrival), else the summon ring.
// Both drop from 0.5 m above the summoner's floor (a ring point on rising ground spawned inside it).
Vec3 SummonPoint(const BossDef& summon, uintptr_t summoner, const Vec3& at, float ring, float angle) {
    if (summon.arrival && summon.arrival->behind >= 0)
        if (const auto yaw = game::Yaw(summoner))  // facing -Z at yaw 0: behind is +sin / +cos
            return {at.x + summon.arrival->behind * std::sin(*yaw), at.y + .5f, at.z + summon.arrival->behind * std::cos(*yaw)};
    return {at.x + ring * std::cos(angle), at.y + .5f, at.z + ring * std::sin(angle)};
}

Vec3 SpawnPoint(const BossDef& b) {
    const Vec3 a = *g.arena;
    return {a.x, a.y + 0.5f, a.z + b.spawnDistanceM};
}

void Despawn(const char* why) {
    StopNightlordTest();
    if (g.boss.valid()) {
        if (const auto p = game::Position(g.boss.chr)) game::SetPosition(g.boss.chr, {p->x, p->y - 300.0f, p->z});  // out of sight first
        game::SetHp(g.boss.chr, 0);
        g.graveyard.push_back(g.boss);
        Say(std::format("{} despawned ({})", g.bossDef ? g.bossDef->displayName : "boss", why));
    }
    for (auto& c : g.companions)
        if (c.chr.valid()) {
            if (const auto p = game::Position(c.chr.chr)) game::SetPosition(c.chr.chr, {p->x, p->y - 300.0f, p->z});
            game::SetHp(c.chr.chr, 0);
            g.graveyard.push_back(c.chr);
        }
    g.companions.clear();
    g.companionQueue.clear();
    g.companionDelayed.clear();
    g.helperQueue.clear();
    g.helperHad.clear();
    g.goneCompanionMaxHp = 0;
    g.link = {};
    g.duo = {};
    g.reinforceLeft = 0; g.reinforceClip = -1;
    g.linkBusy = false;
    mc_host::Detach();
    g.sorcery.clear();
    g.successorTimer.reset();
    g.successorWait = 0;
    g.boss.reset();
    g.bossDef.reset();
    g.controller.ResetAll();
    g.ror2.Reset();
    g.mc.Reset();
    g.vh.Reset();
    g.hd2.Reset();
    g.tung.Reset();
    g.granny.Reset();
    g.events.Reset();
    audio::Unload();
    vfx::Unload();
    std::erase_if(g.graveyard,[](const game::Tracked& actor){return !actor.valid() || game::chars::ReleaseDebugActor(actor);});
}

void StopNightlordTest() {
    g.nightlordCancelPending=false;
    const auto tag=g.nightlordPreview.Tag();
    g.nightlordPreview.Stop();
    if(tag.empty())return;
    const auto mine=[&](const std::string& group){return group.starts_with(tag+".");};
    std::erase_if(g.worldQueue,[&](const State::WorldSpawn& s){return mine(s.group);});
    for(auto& w:g.world)if(mine(w.group) && w.chr.valid()) {
        if(const auto p=game::Position(w.chr.chr))game::SetPosition(w.chr.chr,{p->x,p->y-60.f,p->z});
        game::SetHp(w.chr.chr,0);w.tung.Reset();w.granny.Reset();
        if(!game::chars::ReleaseDebugActor(w.chr))g.graveyard.push_back(w.chr);
    }
    std::erase_if(g.world,[&](const State::WorldActor& w){return mine(w.group);});
    if(g.worldPending && mine(g.worldPending->group))g.worldPending->group="cancelled."+g.worldPending->group;
}

void WorldSpawnFailed(const std::string& group,const std::string& reason) {
    poopreign::invasions::SpawnFailed(group,reason);
    g.nightlordPreview.Fail(group,reason);
    if(group.starts_with(g.nightlordPreview.Tag()+"."))g.nightlordCancelPending=true;
    poopreign::game::SpawnFailed(group,reason);
}

// Linked companion (BossDef::Linked): DS3 Lorian cannot fall while Lothric lives (revive, m34_01 event 13415843) and
// falls when Lothric dies (event 13410832: 20001, then the boss is defeated).
// Source duo (BossDef::Duo, DS1 m15_01 event 11515396): when one partner falls, the other becomes its super variant.
// DS1 swaps in a second entity (Super Smough = NpcParam 236001: 1950 HP instead of 1260, lightning) after a cutscene;
// here the survivor gets the variant's rates as a SpEffect and is healed to the new max HP.
float g_animTrace = 0;   // agent tests: seconds left of logging the player's animations and the enemy's HP
void TickAnimTrace(float dt) {
    static int32_t last = -1, hp = -1;
    static float at = 0;
    if (g_animTrace <= 0) { last = hp = -1; at = 0; return; }
    g_animTrace -= dt;
    at += dt;
    const auto p = game::MainPlayer();
    if (const auto a = p ? game::CurrentAnimation(p) : std::nullopt; a && a->id != last) { log::Info("trace: {:.2f} player anim {}", at, a->id); last = a->id; }
    if (const auto h = g.boss.valid() ? game::Hp(g.boss.chr) : std::nullopt; h && (*h)[0] != hp) { log::Info("trace: {:.2f} enemy hp {}", at, (*h)[0]); hp = (*h)[0]; }
}

void TickDuo(float dt) {
    struct Actor { const BossDef* def; uintptr_t chr; };
    std::vector<Actor> actors;
    if (g.boss.valid() && g.bossDef) actors.push_back({&*g.bossDef, g.boss.chr});
    for (const auto& c : g.companions) if (c.chr.valid()) actors.push_back({&c.def, c.chr.chr});
    auto alive = [](uintptr_t chr) { const auto hp = game::Hp(chr); return hp && (*hp)[0] > 0; };
    for (const auto& a : actors) {
        if (!a.def->duo || !alive(a.chr)) continue;
        const auto& d = *a.def->duo;
        auto& seen = g.duo.partnerSeen;
        auto& done = g.duo.empowered;
        const auto partner = std::find_if(actors.begin(), actors.end(), [&](const Actor& p) { return p.def->id == d.partner; });
        const bool partnerAlive = partner != actors.end() && alive(partner->chr);
        const bool wasSeen = std::find(seen.begin(), seen.end(), a.def->id) != seen.end();
        if (partnerAlive) { if (!wasSeen) seen.push_back(a.def->id); continue; }
        auto it = std::find_if(done.begin(), done.end(), [&](const auto& e) { return e.first == a.def->id; });
        if (it == done.end()) {
            if (!wasSeen) continue;
            const bool fx = d.speffect > 0 && game::ApplySpEffect(a.chr, d.speffect);
            bool clip = false;
            if (d.clip >= 0)
                for (const auto& an : a.def->animations)
                    if (an.id == d.clip && an.request > 0) clip = game::RequestAnimation(a.chr, an.request);
            done.push_back({a.def->id, .3f});
            log::Info("lab: duo partner {} fell: {} empowered (speffect {} {}, clip {} {})", d.partner, a.def->id, d.speffect,
                      fx ? "applied" : "none", d.clip, clip ? "played" : "none");
            Say(std::format("{} absorbs {}'s power", a.def->displayName, d.partner));
        } else if (it->second > 0 && (it->second -= dt) <= 0) {  // the max HP rate is live a frame after the effect
            if (const auto hp = game::Hp(a.chr)) {
                game::SetHp(a.chr, (*hp)[1]);
                log::Info("lab: duo survivor {} healed to {} / {}", a.def->id, (*hp)[1], (*hp)[1]);
            }
        }
    }
}

void TickLinked(float dt) {
    g.linkBusy = false;
    if (!g.boss.valid() || !g.bossDef || !g.bossDef->linked) return;
    const auto& L = *g.bossDef->linked;
    const auto hp = game::Hp(g.boss.chr);
    if (!hp || (*hp)[1] <= 0) return;
    auto play = [](uintptr_t chr, const BossDef& def, int clip) {
        for (const auto& a : def.animations)
            if (a.id == clip && a.request > 0) return game::RequestAnimation(chr, a.request);
        return false;
    };
    auto& s = g.link;
    if (s.lastHp && (*hp)[0] < *s.lastHp) s.biggestHit = std::max(s.biggestHit, float(*s.lastHp - (*hp)[0]));
    s.lastHp = (*hp)[0];
    const auto partner = std::find_if(g.companions.begin(), g.companions.end(), [&](const auto& c) { return c.def.id == L.id; });
    const auto partnerHp = partner != g.companions.end() && partner->chr.valid() ? game::Hp(partner->chr.chr) : std::nullopt;
    const bool partnerAlive = partnerHp && (*partnerHp)[0] > 0;
    if (partnerAlive) s.partnerSeen = true;
    if (s.death >= 0) {  // partner fell: the death sequence, then this actor dies too
        g.linkBusy = true;
        if ((s.death += dt) >= L.deathAfter && (*hp)[0] > 0) {
            // A scripted defeat can remove a full health bar. Mark it as owned
            // so the lab's instant-kill guard does not restore Lorian next tick.
            g.killRequested = true;
            game::SetHp(g.boss.chr, 0);
            Say(std::format("{} falls with {}", g.bossDef->displayName, L.id));
        }
        return;
    }
    if (s.partnerSeen && !partnerAlive && (*hp)[0] > 0 && L.deathClip >= 0) {
        s.death = 0; s.revive = -1;
        play(g.boss.chr, *g.bossDef, L.deathClip);
        g.linkBusy = true;
        log::Info("lab: linked partner {} fell: {} plays {}", L.id, g.bossDef->id, L.deathClip);
        return;
    }
    if (s.revive >= 0) {
        g.linkBusy = true;
        s.revive += dt;
        if ((*hp)[0] > 0 && (*hp)[0] < (*hp)[1] / 100) game::SetHp(g.boss.chr, (*hp)[1] / 100);  // stays down, alive
        if (!s.healed && s.revive >= L.healAt) {
            s.healed = true;
            const int32_t healed = std::min((*hp)[1], (*hp)[0] + int32_t(L.heal * (*hp)[1]));
            game::SetHp(g.boss.chr, healed);
            s.lastHp = healed;
            log::Info("lab: {} revived by {}: {} -> {}", g.bossDef->id, L.id, (*hp)[0], healed);
        }
        float length = 0;
        for (const auto& a : g.bossDef->animations) if (a.id == L.reviveClip) length = a.duration;
        if (s.revive >= std::max(length, L.healAt + .5f)) s.revive = -1;
        return;
    }
    // Trigger margin: the source threshold, widened to 1.5 x the largest hit so far (no verified immortality flag).
    const float margin = std::max({L.reviveBelow * (*hp)[1], 1.5f * s.biggestHit, .05f * (*hp)[1]});
    if (partnerAlive && L.reviveClip >= 0 && (*hp)[0] > 0 && float((*hp)[0]) <= margin) {
        s.revive = 0; s.healed = false;
        play(g.boss.chr, *g.bossDef, L.reviveClip);
        if (L.partnerReviveClip >= 0) play(partner->chr.chr, partner->def, L.partnerReviveClip);
        g.linkBusy = true;
        log::Info("lab: {} down at {}/{} HP: {} revives it ({} / {})", g.bossDef->id, (*hp)[0], (*hp)[1], L.id, L.reviveClip, L.partnerReviveClip);
    }
}

// Source helper events (BossDef::EffectHelper; ELDEN RING Rennala's spirit summons, Messmer's serpents): the leader
// gains the rule's effect during an attack -> the helper appears next to it (or at the player) and plays its source
// clip; it is removed when it carries its vanish effect / runs out of lifetime / dies. Shared by Lab and world encounters.
void RemoveHelper(State::Companion& c, const char* why) {
    if (!c.chr.valid()) return;
    if (const auto p = game::Position(c.chr.chr)) game::SetPosition(c.chr.chr, {p->x, p->y - 300.0f, p->z});
    game::SetHp(c.chr.chr, 0);
    log::Info("lab: source helper {} removed ({})", c.def.id, why);
    if (!game::chars::ReleaseDebugActor(c.chr)) g.graveyard.push_back(c.chr);
    c.chr.reset();
}

template<class Group>
void TickEffectHelpers(float dt, Group& group, const BossDef& leader, bool allowCast = true) {
    if (!group.boss.valid() || leader.effectHelpers.empty()) return;
    const auto& rules = leader.effectHelpers;
    const auto bossHp = game::Hp(group.boss.chr);
    if (!bossHp || (*bossHp)[0] <= 0) {  // the leader fell: its helpers go with it (source events end on the boss flag)
        for (auto& c : group.companions) if (c.helperRule >= 0) RemoveHelper(c, "leader fell");
        group.helperQueue.clear();
        return;
    }
    group.helperHad.resize(rules.size(), false);
    // 1. per-helper upkeep: shared damage, return, vanish, lifetime
    int holdClip = -1;
    for (auto& c : group.companions) {
        if (c.helperRule < 0 || c.helperRule >= static_cast<int>(rules.size()) || !c.chr.valid()) continue;
        const auto& r = rules[static_cast<size_t>(c.helperRule)];
        c.helperAge += dt;
        const auto hp = game::Hp(c.chr.chr);
        if (r.referDamage && hp) {  // ReferDamageToEntity(helper, leader): the helper's hits land on the leader's bar
            if (c.helperLastHp && (*hp)[0] < *c.helperLastHp) {
                const int32_t taken = *c.helperLastHp - (*hp)[0];
                game::SetHp(group.boss.chr, std::max(1, (*bossHp)[0] - taken));
                game::SetHp(c.chr.chr, *c.helperLastHp);
            } else c.helperLastHp = (*hp)[0];
        }
        if (c.helperRemoveIn >= 0) {
            if ((c.helperRemoveIn -= dt) <= 0) RemoveHelper(c, "returned");
            continue;
        }
        if (!c.helperReturned)
            for (const auto& [effect, clip] : r.returns)
                if (game::HasSpEffect(c.chr.chr, effect).value_or(false)) {  // Messmer 21012825: back out of the serpent
                    c.helperReturned = true;
                    c.helperRemoveIn = 1.0f;
                    if (const auto at = game::Position(c.chr.chr)) game::SetPosition(group.boss.chr, *at);
                    if (clip >= 0) game::RequestAnimation(group.boss.chr, clip);
                    log::Info("lab: source helper {} returns its leader (effect {}, clip {})", c.def.id, effect, clip);
                    break;
                }
        if (c.helperReturned) continue;
        if (r.vanishEffect > 0 && game::HasSpEffect(c.chr.chr, r.vanishEffect).value_or(false) &&
            !(r.vanishEffect == 14573 && game::HasSpEffect(c.chr.chr, 14574).value_or(false))) { RemoveHelper(c, "vanish effect"); continue; }
        if (r.lifetime > 0 && c.helperAge >= r.lifetime) {
            if (!r.returns.empty()) {  // never strand the leader in its hold clip (Messmer 30010 is invisible)
                if (const auto at = game::Position(c.chr.chr)) game::SetPosition(group.boss.chr, *at);
                if (r.returns.front().second >= 0) game::RequestAnimation(group.boss.chr, r.returns.front().second);
            }
            RemoveHelper(c, "lifetime");
            continue;
        }
        if (hp && (*hp)[0] <= 0 && c.helperAge > 6.f) { RemoveHelper(c, "defeated"); continue; }
        if (r.ownerClip >= 0) holdClip = r.ownerClip;
    }
    // 2. the leader stays in its source hold clip while such a helper acts (Messmer 30010 loop, AI disabled)
    if (holdClip >= 0 && (group.helperHoldTimer -= dt) <= 0) {
        group.helperHoldTimer = .25f;
        const auto cur = game::CurrentAnimation(group.boss.chr);
        if (!cur || !SameClip(cur->id, holdClip)) game::RequestAnimation(group.boss.chr, holdClip);
    }
    if (!allowCast) return;
    // 3. triggers: rising edge of the rule's effect, one live set per rule (the source flag gate)
    const auto at = game::Position(group.boss.chr);
    if (!at) return;
    const Vec3 bossAt = *at;
    const float yaw = game::Yaw(group.boss.chr).value_or(0.f);
    for (size_t i = 0; i < rules.size(); ++i) {
        const auto& r = rules[i];
        const auto marker = game::HasSpEffect(group.boss.chr, r.effect);
        if (!marker) continue;  // a failed read is not a falling edge
        const bool has = *marker;
        const bool rising = has && !group.helperHad[i];
        group.helperHad[i] = has;
        if (!rising) continue;
        const int rule = static_cast<int>(i);
        const bool live = group.helperPendingRule == rule ||
            std::any_of(group.companions.begin(), group.companions.end(), [&](const auto& c) { return c.helperRule == rule && c.chr.valid(); }) ||
            std::any_of(group.helperQueue.begin(), group.helperQueue.end(), [&](const auto& h) { return h.rule == rule; });
        if (live) continue;
        if (r.ownerClip >= 0) {
            // Only one serpent may take control of Messmer at once.
            auto holds = [&](int index) { return index >= 0 && size_t(index) < rules.size() && rules[size_t(index)].ownerClip >= 0; };
            if (holds(group.helperPendingRule) ||
                std::any_of(group.companions.begin(), group.companions.end(), [&](const auto& c) { return c.chr.valid() && holds(c.helperRule); }) ||
                std::any_of(group.helperQueue.begin(), group.helperQueue.end(), [&](const auto& h) { return holds(h.rule); })) continue;
        }
        const auto def = std::find_if(g.bosses.begin(), g.bosses.end(), [&](const BossDef& d) { return d.id == r.id; });
        if (def == g.bosses.end() || !def->playable()) { log::Warn("lab: source helper {} is not spawnable", r.id); continue; }
        Vec3 origin = bossAt;
        float facing = yaw;
        if (r.atPlayer)
            if (const uintptr_t player = game::MainPlayer())
                if (const auto pp = game::Position(player)) { origin = *pp; facing = game::Yaw(player).value_or(yaw); }
        const float fx = -std::sin(facing), fz = -std::cos(facing), rx = std::cos(facing), rz = -std::sin(facing);
        for (int k = 0; k < r.count; ++k) {
            const float side = r.side + 2.0f * (float(k) - float(r.count - 1) / 2.f);
            group.helperQueue.push_back({*def, Vec3{origin.x + fx * r.forward + rx * side, origin.y + .5f, origin.z + fz * r.forward + rz * side},
                                     rule, r.clip, facing});
        }
        log::Info("lab: source helper event {}: {} has effect {} -> {} x {}", r.event, leader.id, r.effect, r.count, r.id);
    }
}

// Use the existing serialized debug spawner. Handle identity survives vector growth,
 // cancellation and a late spawn result after a phase transition.
void FinishSpellSpawn(game::Spawner::State state, uintptr_t created, const std::string& why) {
    if (!g.spellPending || (state != game::Spawner::State::Done && state != game::Spawner::State::Failed)) return;
    auto request = std::move(*g.spellPending);
    g.spellPending.reset();
    g.spawner = game::Spawner{};
    auto it = g.spells.find(request.caster.handle);
    const bool found = it != g.spells.end() && it->second.boss.chr == request.caster.chr;
    if (found) it->second.helperPendingRule = -1;
    if (state == game::Spawner::State::Failed) {
        log::Warn("world helper {} failed: {}", request.spawn.def.id, why);
        return;
    }
    auto& h = request.spawn;
    State::Companion c{std::move(h.def), game::Track(created), {}};
    c.helperRule = h.rule;
    const auto hp = request.caster.valid() ? game::Hp(request.caster.chr) : std::nullopt;
    if (!found || !hp || (*hp)[0] <= 0) { RemoveHelper(c, "caster gone"); return; }
    if (h.yaw) game::SetYaw(created, *h.yaw);
    if (h.clip >= 0 && !game::RequestAnimation(created, h.clip))
        log::Warn("world helper {} entry clip {} rejected", c.def.id, h.clip);
    if (const auto life = game::Hp(created)) c.helperLastHp = (*life)[0];
    log::Info("world helper {} joined caster {:#x}", c.def.id, request.caster.handle);
    it->second.companions.push_back(std::move(c));
}

void DispatchSpellSpawns() {
    std::erase_if(g.spells, [](auto& entry) {
        auto& group = entry.second;
        if (group.active && group.boss.valid()) return false;
        for (auto& c : group.companions) RemoveHelper(c, "caster left encounter");
        return true;
    });
    if (g.spellPending || g.worldPending || g.pending || g.companionPending || g.hostPending ||
        !g.worldQueue.empty() || g.spawner.state() == game::Spawner::State::Waiting) return;
    for (auto& [_, group] : g.spells) {
        if (group.helperQueue.empty()) continue;
        auto h = std::move(group.helperQueue.front());
        group.helperQueue.pop_front();
        std::string reason;
        if (g.spawner.request({h.def.model, h.def.npcParam, h.def.thinkParam, h.def.charaInitParam, h.at}, &reason)) {
            group.helperPendingRule = h.rule;
            g.spellPending = State::SpellRequest{group.boss, std::move(h)};
        } else log::Warn("world helper {} spawn request failed: {}", h.def.id, reason);
        break;
    }
}

bool Spawn(const BossDef& b) {
    if (arena2d::Busy()) { Say("Return to 3D before spawning a boss."); return false; }
    if (!game::discovery::Complete()) {
        Say("cannot spawn yet: structure discovery is not complete (see the Discovery line)");
        return false;
    }
    if (!b.playable()) {
        Say(std::format("{} is not playable yet ({})", b.displayName, b.status));
        return false;
    }
    if (!g.arena) {
        if (const auto p = game::Position(game::MainPlayer())) Anchor(*p, "set at your position");
    }
    if (!g.arena) {
        Say("cannot spawn: player position unknown");
        return false;
    }
    if (g.spawner.state() == game::Spawner::State::Waiting) {
        Say("a spawn is already in progress");
        return false;
    }
    Despawn("replaced");
    g.successorSpawning = false;
    g.successorCarryEffect = -1; g.successorCarryRate = 0;
    game::SpawnRequest r{b.model, b.npcParam, b.thinkParam, b.charaInitParam, SpawnPoint(b)};
    std::string why;
    if (!g.spawner.request(r, &why)) {
        Say("spawn failed: " + why);
        return false;
    }
    g.pending = b;
    Say(std::format("spawning {} ({} / NpcParam {})...", b.displayName, b.model, b.npcParam));
    return true;
}

void ResetPlayer() {
    if (arena2d::Busy()) { arena2d::Leave(true); g.teleporting = true; return; }
    const uintptr_t p = game::MainPlayer();
    if (!p) return;
    if (const auto hp = game::Hp(p)) game::SetHp(p, (*hp)[1]);
    const auto cur = game::Position(p);
    const bool anchorNear = cur && g.arena && std::hypot(cur->x - g.arena->x, cur->z - g.arena->z) < 150.0f;
    if (g.arena && g.arenaPlayer == p && !anchorNear) {
        Say("player reset: full HP, NOT moved - the arena anchor is over 150 m away (stale after a havok re-centre?); F10 sets a new one");
        return;
    }
    if (g.arena && g.arenaPlayer == p) {
        game::SetPosition(p, *g.arena);
        g.teleporting = true;
        Say("player reset: full HP, back at the arena anchor");
    } else {
        Say("player reset: full HP (no arena anchor in this load - not moved)");
    }
}

void SetBossAi(bool on) {
    if (!g.boss.valid()) return;
    if (g.bossDef && (g.bossDef->ror2 || g.bossDef->minecraft || g.bossDef->valheim || g.bossDef->hd2 || g.bossDef->granny)) {
        if (on) g.animationTesting = false;
        g.ror2.Reset();
        g.mc.Reset();
        g.vh.Reset();
        g.hd2.Reset();
        g.tung.Reset();
        g.granny.Reset();
        Say(std::format("boss controller {}", on ? "ON" : "OFF"));
        return;
    }
    if (g.bossDef && g.bossDef->ai) {
        if (on) g.animationTesting = false;
        else if (const auto hp = game::Hp(g.boss.chr); hp && (*hp)[0] > 0) {
            const int idleId = g.bossDef->ai ? g.bossDef->ai->idle : 0;
            const auto idle = std::find_if(g.bossDef->animations.begin(), g.bossDef->animations.end(), [idleId](const auto& a) { return a.id == idleId; });
            if (idle != g.bossDef->animations.end()) game::RequestAnimation(g.boss.chr, idle->request);
        }
        g.controller.Reset();
        Say(std::format("boss controller {} (native combat goals disabled by imported think param)", on ? "ON" : "OFF"));
        return;
    }
    const auto& l = game::L();
    const bool ok = game::SetDebugFlags(g.boss.chr, on ? 0 : (l.flagNoActions | l.flagNoMovement), on ? (l.flagNoActions | l.flagNoMovement) : 0);
    Say(std::format("boss AI {} {}", on ? "on" : "off", ok ? "" : "- NOT APPLIED: ChrIns debug-flags offset not verified yet (docs/DISCOVERIES.md)"));
}

const std::vector<AnimDef>* Anims() { return g.bossDef && !g.bossDef->animations.empty() ? &g.bossDef->animations : nullptr; }

void PlaySelectedAnim(const char* why) {
    const auto* a = Anims();
    if (!g.boss.valid() || !a) {
        Say(g.boss.valid() ? "this boss has no animations.json (animation test mode needs its animation list)" : "no boss spawned");
        return;
    }
    const AnimDef& d = (*a)[static_cast<size_t>(g.animIndex)];
    if (d.request < 0) {
        Say("animation converted but has no graph request slot: " + std::to_string(d.id));
        return;
    }
    g.animationTesting = true;
    const bool ok = game::RequestAnimation(g.boss.chr, d.request);
    g.animRequested = d.id;
    g.animRequestId = d.request;
    Say(std::format("anim {} {} '{}' ({:.2f}s) via request {}{}", why, d.id, d.name, d.duration, d.request,
                    ok ? "" : " - REQUEST FAILED (event module not found)"));
}

// log every animation change of the boss (what the time-act module says is playing) and re-request looped tests
void WatchAnimation() {
    if (!g.boss.valid()) {
        g.animSeen = -1;
        return;
    }
    const auto cur = game::CurrentAnimation(g.boss.chr);
    if (!cur) return;
    if (cur->id != g.animSeen) {
        log::Info("anim: {} now playing {} (length {:.2f}s){}", g.bossDef ? g.bossDef->displayName : "boss", cur->id, cur->length,
                  g.animRequested >= 0 ? std::format(" | requested {}", g.animRequested) : "");
        g.animSeen = cur->id;
    }
    if (g.animLoop && g.animRequested >= 0) {
        // restart when the requested clip finished or the graph moved on to something else
        const bool ended = cur->id == g.animRequested && cur->length > 0 && cur->time >= cur->length - 0.05f;
        const bool replaced = cur->id != g.animRequested;
        if ((ended || replaced) && game::RequestAnimation(g.boss.chr, g.animRequestId)) {
            ++g.animRestarts;
            log::Info("anim: loop restart #{} of {} ({})", g.animRestarts, g.animRequested, ended ? "clip ended" : std::format("graph moved to {}", cur->id));
        }
    }
}

void Process(const Command& c) {
    switch (c.cmd) {
        case Cmd::SelectNightlord: g.selectedNightlord=c.arg;g.nightlordSelected=true;break;
        case Cmd::StopNightlord: StopNightlordTest();Say("Nightlord test stopped");break;
        case Cmd::SpawnNightlord: {
            g.nightlordSelected=true;
            if(g.selectedNightlord<0 || size_t(g.selectedNightlord)>=g.nightlords.size())break;
            const auto item=g.nightlords[size_t(g.selectedNightlord)];
            if(!item.ready) {Say("Nightlord unavailable: "+item.reason);break;}
            if(arena2d::Busy() || g.pending || g.worldPending || g.spawner.state()==game::Spawner::State::Waiting) {Say("Finish the current spawn or return to 3D before starting a Nightlord test");break;}
            const auto pos=game::Position(game::MainPlayer());
            if(!pos) {Say("Nightlord test: player is not loaded");break;}
            Despawn("Nightlord test");
            Anchor(*pos,"Nightlord test");
            g.testMode=true;
            std::string error;
            if(!g.nightlordPreview.Start(g.nightlordGraphs.at(item.id),{pos->x,pos->y+.5f,pos->z+14.f},&error))Say(error);
            else Say("Nightlord test: "+item.name);
            break;
        }
        case Cmd::Enter2D: {
            if (g.pending || g.companionPending || g.spawner.state() == game::Spawner::State::Waiting) { Say("Wait for the current spawn to finish."); break; }
            Despawn("entering empty 2D arena");
            std::string message;
            const auto& arenas=Arenas2D(g.root);
            if (arenas.empty()) { Say("This package has no 2D fights"); break; }
            const int index=std::clamp(c.arg,0,int(arenas.size())-1);
            if (arena2d::Enter(message,arenas[size_t(index)].id.c_str())) { g.menuOpen = false; platform::overlay::SetMouseInput(false); }
            Say(message);
            break;
        }
        case Cmd::Leave2D:
            arena2d::Leave(true); g.teleporting = true; Say(arena2d::Status()); break;
        case Cmd::ToggleMenu:
            g.menuOpen = !g.menuOpen;
            if (g.menuOpen && !g.testMode) {
                g.testMode = true;
                Say("test mode ON");
                if (const auto p = game::Position(game::MainPlayer())) Anchor(*p, "set at your position");
            }
            platform::overlay::SetMouseInput(g.menuOpen);
            break;
        case Cmd::Select: g.selected = c.arg;g.nightlordSelected=false; break;
        case Cmd::Spawn:
        case Cmd::Respawn:
            if(g.nightlordSelected) {Process({Cmd::SpawnNightlord,0});break;}
            if (const BossDef* b = Selected()) Spawn(*b);
            break;
        case Cmd::SpawnDuo:  // the selected actor plus its source duo partner as a companion (Reset keeps the pair)
            if (const BossDef* b = Selected(); b && b->duo) {
                BossDef pair = *b;
                pair.companions.push_back({b->duo->partner, b->duo->dx, b->duo->dz});
                Spawn(pair);
            }
            break;
        case Cmd::Reset:
            ResetPlayer();
            if(g.nightlordSelected) {Process({Cmd::SpawnNightlord,0});break;}
            if (const BossDef* b = g.bossDef ? &*g.bossDef : Selected()) Spawn(BossDef(*b));
            break;
        case Cmd::Despawn: Despawn("command"); break;
        case Cmd::HealBoss:
            if(g.nightlordPreview.Running()) {
                for(const auto& w:g.world)if(w.group.starts_with(g.nightlordPreview.Tag()+".") && w.chr.valid())
                    if(const auto hp=game::Hp(w.chr.chr);hp && (*hp)[0]>0)game::SetHp(w.chr.chr,(*hp)[1]);
                Say("Nightlord test: active actors healed");break;
            }
            if (g.boss.valid())
                if (const auto hp = game::Hp(g.boss.chr)) {
                    game::SetHp(g.boss.chr, (*hp)[1]);
                    for (const auto& m : g.companions)
                        if (const auto chp = m.chr.valid() ? game::Hp(m.chr.chr) : std::nullopt; chp && (*chp)[0] > 0) game::SetHp(m.chr.chr, (*chp)[1]);
                    Say("boss healed");
                }
            break;
        case Cmd::NextPhase: {  // owner 2026-10-26: skip to the next phase of whatever boss is alive
            if (!g.boss.valid() || !g.bossDef) { Say("next phase: no boss"); break; }
            const auto hp = game::Hp(g.boss.chr);
            if (!hp || (*hp)[1] <= 0) break;
            const float below = g.controller.NextPhaseBelow(*g.bossDef);
            const float ratio = below > 0 ? below : g.bossDef->successorAtRatio;
            if (ratio > 0) {  // controller phase or a source HP-ratio hand-off: just under the threshold
                const int32_t target = std::max(1, int32_t(float((*hp)[1]) * ratio) - 1);
                game::SetHp(g.boss.chr, std::min(target, (*hp)[0]));
                Say(std::format("next phase: HP {} -> {} (below {:.0f} %)", (*hp)[0], target, ratio * 100));
            } else if (!g.bossDef->successorId.empty()) {  // successor on death: the next phase rises after the death clip
                // Intentional full-health defeat, just like F6. Leave companions to the phase handoff.
                if (!game::SetHp(g.boss.chr, 0)) { Say("next phase: could not set boss HP"); break; }
                g.killRequested = true;
                Say("next phase: killed, " + g.bossDef->successorId + " follows");
            } else Say("next phase: " + g.bossDef->displayName + " has no further phase");
            break;
        }
        case Cmd::KillBoss:
            if(g.nightlordPreview.Running()) {
                if(g.nightlordPreview.Assembling()) {Say("Wait for the full Nightlord wave to finish spawning");break;}
                for(const auto& w:g.world)if(w.group.starts_with(g.nightlordPreview.Tag()+".") && w.chr.valid())game::SetHp(w.chr.chr,0);
                Say("Nightlord test: active phase killed; normal encounter transitions continue");break;
            }
            g.killRequested = true;
            if (g.boss.valid()) {
                game::SetHp(g.boss.chr, 0);
                for (const auto& m : g.companions)
                    if (m.chr.valid()) game::SetHp(m.chr.chr, 0);
                Say("boss killed");
            }
            break;
        case Cmd::ResetPlayer: ResetPlayer(); break;
        case Cmd::ToggleInvincible:
            g.invincible = !g.invincible;
            Say(std::format("player invincibility {}", g.invincible ? "ON (HP refilled every frame)" : "OFF"));
            break;
        case Cmd::ToggleAi:
            g.aiOff = !g.aiOff;
            SetBossAi(!g.aiOff);
            break;
        case Cmd::WarpArena: {
            if (c.arg < 0 || c.arg >= int(kLabArenas.size())) break;
            StopNightlordTest();
            if (g.boss.valid()) Despawn("arena warp");  // a load invalidates every live actor
            const LabArena& arena = kLabArenas[size_t(c.arg)];
            const bool applied = game::ApplySpEffect(game::MainPlayer(), arena.speffect);
            Say(std::format("warping to {}: {}", arena.label,
                            applied ? "trigger applied" : "trigger FAILED (regulation installed?)"));
            // The SpEffect is only half the warp; confirm the load actually moved the player before anyone tests here.
            g.warpCheck = applied ? 12.0f : -1.0f;
            g.warpLabel = arena.label;
            g.warpPlayer = game::MainPlayer();
            g.warpLoaded = false;
            if (applied)
                if (const auto p = game::Position(game::MainPlayer())) g.warpFrom = *p;
            break;
        }
        case Cmd::GiveWeapon: {
            const auto& weapons = ImportedWeapons(g.root);
            if (c.arg < 0 || c.arg >= int(weapons.size())) break;
            const auto& w = weapons[size_t(c.arg)];
            // the item-lot award drops weapons when no free unlocked slot takes them: put the weapon straight into the
            // right hand instead (converts an unarmed right slot's item, else the active weapon)
            Say(w.group == GiveGroup::CallIns ? GiveCallIn(w) : w.key == "mhw_greatsword" ? mhw_weapon::Equip(g.root) : mhw_weapon::EquipWeapon(w.id, w.name, w.trigger));
            break;
        }
        case Cmd::SetArena:
            if (arena2d::Busy()) { Say("Return to 3D before moving the lab anchor."); break; }
            if (const auto p = game::Position(game::MainPlayer())) Anchor(*p, "moved here");
            break;
        case Cmd::Reload:
            if (arena2d::Busy()) { Say("Return to 3D before reloading layouts."); break; }
            StopNightlordTest();
            ReloadLayout();
            LoadRegistry();
            Say(std::format("reloaded: {} bosses, layout {}", g.bosses.size(), game::L().summary()));
            if (g.boss.valid()) Say("spawned boss retains its configuration; respawn to apply updated AI");
            break;
        case Cmd::Dump:
            game::discovery::DumpCreator();
            if (g.boss.valid()) {
                game::discovery::DumpObject("boss ChrIns", g.boss.chr, 0x700);
                if (const uintptr_t ev = game::EventModule(g.boss.chr)) game::discovery::DumpObject("boss CSChrEventModule", ev, 0x80);
                if (const uintptr_t ta = game::TimeActModule(g.boss.chr)) game::discovery::DumpObject("boss CSChrTimeActModule", ta, 0xE0);
            }
            if (const uintptr_t p = game::MainPlayer()) game::discovery::DumpObject("player ChrIns", p, 0x700);
            break;
        case Cmd::AnimPrev:
        case Cmd::AnimNext:
            if (const auto* a = Anims()) {
                const int n = static_cast<int>(a->size());
                g.animIndex = (g.animIndex + (c.cmd == Cmd::AnimNext ? 1 : n - 1)) % n;
                const AnimDef& d = (*a)[static_cast<size_t>(g.animIndex)];
                Say(std::format("anim selected [{}/{}] {} '{}' ({:.2f}s) - Insert plays it", g.animIndex + 1, n, d.id, d.name, d.duration));
            } else {
                Say(g.boss.valid() ? "this boss has no animations.json (animation test mode needs its animation list)" : "no boss spawned");
            }
            break;
        case Cmd::AnimPlay: PlaySelectedAnim("play"); break;
        case Cmd::AnimLoop:
            g.animLoop = !g.animLoop;
            Say(std::format("animation loop {}", g.animLoop ? "ON (the selected animation restarts when it ends)" : "OFF"));
            if (!g.animLoop) g.animRequested = -1;
            g.animRestarts = 0;
            break;
        case Cmd::Back:
            if (arena2d::Busy()) { arena2d::Leave(true); g.teleporting = true; }
            Despawn("back to selection");
            g.menuOpen = true;
            platform::overlay::SetMouseInput(true);
            break;
    }
}

// headingscan <deg>: diagnostic search of the boss ChrIns, the blocks it points to and its modules for encodings of a
// yaw (radians, degrees, quaternion y / w, direction or matrix row) - finds engine headings that SetYaw does not move.
void HeadingScan(uintptr_t chr, float yaw) {
    const float s = std::sin(yaw), c = std::cos(yaw), hs = std::sin(yaw / 2), hc = std::cos(yaw / 2);
    auto same = [](float a, float b) { return std::abs(a - b) < .01f; };
    std::vector<std::pair<std::string, uintptr_t>> blocks{{"chr", chr}};
    std::vector<uintptr_t> seen{chr};
    auto add = [&](const std::string& name, uintptr_t p) {
        if (!game::IsPlausiblePointer(p) || std::find(seen.begin(), seen.end(), p) != seen.end()) return;
        if (!game::Read<uintptr_t>(p)) return;
        seen.push_back(p);
        blocks.push_back({name, p});
    };
    for (size_t o = 0; o < 0x1000; o += 8)
        if (const auto p = game::Read<uintptr_t>(chr + o)) add(std::format("chr+{:X}", o), *p);
    if (const auto container = game::ReadPtr(chr + static_cast<size_t>(game::L().chrModules)))
        for (size_t o = 0; o < 0x200; o += 8)
            if (const auto m = game::Read<uintptr_t>(*container + o)) add(std::format("mod+{:X}", o), *m);
    for (size_t b = 1, n = blocks.size(); b < n; ++b)  // one level deeper: what the chr's blocks and modules point to
        for (size_t o = 0; o < 0x400; o += 8)
            if (const auto p = game::Read<uintptr_t>(blocks[b].second + o)) add(std::format("{}>{:X}", blocks[b].first, o), *p);
    int hits = 0;
    for (const auto& [name, base] : blocks) {
        const size_t size = name == "chr" ? 0x2000 : name.starts_with("mod") ? 0x1000 : 0x600;
        std::vector<float> f(size / 4);
        if (!game::SafeCopy(f.data(), reinterpret_cast<const void*>(base), size)) {
            f.resize(0x100 / 4);
            if (!game::SafeCopy(f.data(), reinterpret_cast<const void*>(base), 0x100)) continue;
        }
        for (size_t i = 0; i + 3 < f.size(); ++i) {
            std::string what;
            if (same(f[i], yaw) && std::abs(yaw) > .05f) what = "rad";
            else if (std::abs(f[i] - yaw * 57.2958f) < .3f && std::abs(yaw) > .05f) what = "deg";
            else if (i % 2 == 0 && same(std::abs(f[i + 1]), std::abs(hs)) && same(std::abs(f[i + 3]), std::abs(hc)) && std::abs(f[i]) < .01f && std::abs(f[i + 2]) < .01f && std::abs(hs) > .05f) what = "quat";
            else if (same(f[i], -s) && same(f[i + 2], -c) && std::abs(f[i + 1]) < .2f && std::abs(s) > .05f) what = "fwd(-s,-c)";
            else if (same(f[i], s) && same(f[i + 2], c) && std::abs(f[i + 1]) < .2f && std::abs(s) > .05f) what = "dir(s,c)";
            else if (same(f[i], c) && std::abs(f[i + 1]) < .01f && same(std::abs(f[i + 2]), std::abs(s)) && std::abs(s) > .05f && std::abs(c) > .05f) what = "row(c,0,s)";
            if (what.empty()) continue;
            if (++hits <= 300) log::Info("headingscan: {} +0x{:X} {} [{:.4f} {:.4f} {:.4f} {:.4f}]", name, i * 4, what, f[i], f[i + 1], f[i + 2], f[i + 3]);
        }
    }
    log::Info("headingscan: yaw {:.4f} - {} blocks, {} matches", yaw, blocks.size(), hits);
}

// logs/lab_cmd.txt (agent test automation): one command per line, consumed once:
//   spawn <registry id> | despawn | invincible | ai | arena | test | menu | cameras
void CommandFile() {
    static float timer = 0;
    if ((timer -= 0.016f) > 0) return;
    timer = 0.5f;
    const fs::path path = fs::path(g.root) / "logs" / "lab_cmd.txt";
    std::error_code ec;
    if (!fs::exists(path, ec)) return;
    std::ifstream in(path);
    std::string line;
    std::vector<std::string> lines;
    while (std::getline(in, line)) if (!line.empty()) lines.push_back(line);
    in.close();
    fs::remove(path, ec);
    for (const auto& l : lines) {
        std::istringstream words(l);
        std::string verb, arg;
        words >> verb >> arg;
        log::Info("lab: command file: {}", l);
        if (verb == "test" && !g.testMode) Push(Cmd::ToggleMenu), Push(Cmd::ToggleMenu);
        else if (verb == "menu") Push(Cmd::ToggleMenu);
        else if (verb == "despawn") Push(Cmd::Despawn);
        else if (verb == "nightlord" && !arg.empty()) {
            for(size_t i=0;i<g.nightlords.size();++i)if(g.nightlords[i].id==arg) {Push(Cmd::SelectNightlord,int(i));Push(Cmd::SpawnNightlord);break;}
        }
        else if (verb == "stopnightlord") Push(Cmd::StopNightlord);
        else if (verb == "finale") {  // finale <id>: the next Nightlord brings this crowd; finale here <id>: the crowd now, without a Nightlord; finale kill: this wave falls
            std::string which;
            words >> which;
            if (arg == "kill") {
                for (const auto& w : g.world) if (w.group.starts_with(g.nightlordPreview.Tag() + ".") && w.chr.valid()) game::SetHp(w.chr.chr, 0);
            } else if (arg == "here") ForceFinale(which, true);
            else ForceFinale(arg, false);
        }
        else if (verb == "kill") Push(Cmd::KillBoss);
        else if (verb == "spawnduo") {  // spawnduo <id>: the Lab's "Spawn duo" button (BossDef::Duo)
            const auto it = std::find_if(g.bosses.begin(), g.bosses.end(), [&](const BossDef& b) { return b.id == arg; });
            if (it == g.bosses.end()) { Say("command file: unknown boss " + arg); continue; }
            Push(Cmd::Select, static_cast<int>(it - g.bosses.begin()));
            Push(Cmd::SpawnDuo);
        }
        else if (verb == "killcompanion") {  // killcompanion [index]: duo / linked partner death tests
            const size_t i = arg.empty() ? 0 : static_cast<size_t>(std::stoi(arg));
            if (i < g.companions.size() && g.companions[i].chr.valid()) game::SetHp(g.companions[i].chr.chr, 0);
        }
        else if (verb == "playerhp" && !arg.empty() && g.testMode) {  // agent tests: near death or dead
            if (const auto p = game::MainPlayer()) log::Info("lab: player hp {} {}", arg, game::SetHp(p, std::stoi(arg)) ? "set" : "refused");
        }
        else if (verb == "animtrace") g_animTrace = arg.empty() ? 5.f : std::stof(arg);
        else if (verb == "hurtboss") {  // damage the spawned enemy (hurt reactions without the player's weapon)
            if (g.boss.valid())
                if (const auto hp = game::Hp(g.boss.chr)) game::SetHp(g.boss.chr, std::max(1, (*hp)[0] - (arg.empty() ? 100 : std::stoi(arg))));
        }
        else if (verb == "nativekill" && g.testMode && !arg.empty()) {
            int killed = 0;
            for (auto& actor : g.world) {
                if (!actor.nativeOwned || !actor.chr.valid() || actor.def.id != arg) continue;
                const auto* binding = poopreign::native::Find(actor.def.npcParam);
                const auto hp = game::Hp(actor.chr.chr);
                if (binding && poopreign::native::CanDrive(*binding,actor.chr.chr) && hp && (*hp)[0] > 0 && game::SetHp(actor.chr.chr,0)) ++killed;
            }
            log::Info("poopreign: test damage killed {} active native {} actors; native events still own phase/reward flags",killed,arg);
        }
        else if (verb == "nativehurt" && g.testMode && !arg.empty()) {  // nativehurt <registry> <hp fraction>: phase threshold tests
            float fraction = .5f;
            words >> fraction;
            int hurt = 0;
            for (auto& actor : g.world) {
                if (!actor.nativeOwned || !actor.chr.valid() || actor.def.id != arg) continue;
                const auto hp = game::Hp(actor.chr.chr);
                if (hp && (*hp)[0] > 0 && game::SetHp(actor.chr.chr, std::max(1, static_cast<int32_t>((*hp)[1] * std::clamp(fraction, 0.f, 1.f))))) ++hurt;
            }
            log::Info("poopreign: test damage set {} active native {} actors to {:.2f} HP; native events own the phase", hurt, arg, fraction);
        }
        else if (verb == "mcfx") {  // Minecraft particle test: mcfx <type> spawns it 3 m in front of the player
            if (const auto pp = game::Position(game::MainPlayer())) {
                const float yaw = game::Yaw(game::MainPlayer()).value_or(0);
                const game::Vec3 at{pp->x - std::sin(yaw) * 3, pp->y + 1, pp->z - std::cos(yaw) * 3};
                if (arg == "poof") mc_fx::Poof(at, .6f, 1.95f);
                else if (arg == "blast") mc_fx::Blast({at.x, at.y + .4f, at.z}, 2.25f);
                else if (arg == "explosion") mc_fx::Explosion(at, 3);
                else if (arg == "arrow") {  // across the view, 6 m ahead: it drops and sticks in the ground
                    const game::Vec3 right{std::cos(yaw), 0, -std::sin(yaw)};
                    const game::Vec3 from{pp->x - std::sin(yaw) * 6 - right.x * 4, pp->y + 1.6f, pp->z - std::cos(yaw) * 6 - right.z * 4};
                    mc_fx::Arrow(from, {right.x * .9f, .15f, right.z * .9f}, pp->y, 0, "arrow");
                }
                else mc_fx::Emit(arg, at);
            }
        }
        else if (verb == "poopreign") {  // gamemode controls for agent tests: newrun continue conclude defeated reapply restore toggle
            using PC = poopreign::game::Command;
            static const std::pair<const char*, PC> kVerbs[] = {{"newrun", PC::NewRun}, {"continue", PC::Continue}, {"conclude", PC::Conclude},
                {"defeated", PC::NightlordDefeated}, {"reapply", PC::Reapply}, {"restore", PC::Restore}, {"toggle", PC::Toggle},
                {"census", PC::Census}, {"normal",PC::TimeNormal}, {"2x",PC::Time2}, {"5x",PC::Time5},
                {"10x",PC::Time10}, {"skipnight",PC::SkipNight}};
            for (const auto& [name, c] : kVerbs)
                if (arg == name) poopreign::game::Push(c);
            if (arg == "force1" || arg == "force2") {
                std::string id; words >> id;
                poopreign::game::Push(arg == "force1" ? PC::ForceNight1 : PC::ForceNight2,id == "random" ? "" : id);
            }
        }
        else if (verb == "invasions") {
            const std::string& action=arg;  // the verb and its first word are already read
            using IC=poopreign::invasions::Command;
            if(action=="reload")poopreign::invasions::Push(IC::Reload);
            else if(action=="check" || action=="force"){std::string which;words>>which;poopreign::invasions::Push(IC::Check,which);}
            else if(action=="stop")poopreign::invasions::Push(IC::Stop);
            else if(action=="kill"){  // agent tests: the wave falls, the raid pays out
                int n=0;
                for(auto& w:g.world)if(w.group.starts_with("invasion#") && w.chr.valid())
                    if(const auto hp=game::Hp(w.chr.chr);hp && (*hp)[0]>0 && game::SetHp(w.chr.chr,0))++n;
                log::Info("invasions: test killed {} bodies",n);
            }
            else Say(poopreign::invasions::Snapshot().status);
        }
        else if (verb == "playanim") {  // playanim <anim id | name part>: face the player, controller paused, the clip's TAE events play
            std::string rest;
            std::getline(words, rest);
            const std::string want = rest.empty() ? arg : arg + rest;
            const auto* a = Anims();
            if (!g.boss.valid() || !a) { Say("command file: playanim needs a spawned boss with animations.json"); continue; }
            auto lower = [](std::string s) { for (auto& ch : s) ch = static_cast<char>(std::tolower(static_cast<unsigned char>(ch))); return s; };
            int found = -1;
            for (int i = 0; i < int(a->size()) && found < 0; ++i)
                if (std::to_string((*a)[i].id) == want || (*a)[i].name == want) found = i;
            for (int i = 0; i < int(a->size()) && found < 0; ++i)
                if (lower((*a)[i].name).find(lower(want)) != std::string::npos) found = i;
            if (found < 0) { Say("command file: playanim found no animation " + want); continue; }
            const auto bp = game::Position(g.boss.chr), pp = game::Position(game::MainPlayer());
            if (bp && pp) game::SetYaw(g.boss.chr, std::atan2(-(pp->x - bp->x), -(pp->z - bp->z)));
            g.animIndex = found;
            PlaySelectedAnim("command file");
        }
        else if (verb == "hd2" && g.boss.valid() && !arg.empty()) {  // hd2 grenade|rockets|leap: the HD2 unit's next chance takes it
            g.hd2.Force(arg);
            log::Info("lab: hd2 force {}", arg);
        }
        else if (verb == "attack" && g.boss.valid() && !arg.empty()) {  // attack <clip id>: the AI plays that attack next
            try { g.controller.QueueAttackClip(std::stoi(arg)); log::Info("lab: attack {} queued", arg); } catch (...) {}
        }
        else if (verb == "placeplayer" && g.boss.valid()) {  // placeplayer <m> [deg]: the player that far in front of the
            // boss (deg turns the spot about the boss, + = its left), facing it - attack reach / aim calibration
            float dist = 8, deg = 0;
            try { dist = std::stof(arg); std::string d; if (words >> d) deg = std::stof(d); } catch (...) {}
            const auto bp = game::Position(g.boss.chr);
            const auto by = game::Yaw(g.boss.chr);
            if (bp && by) {
                const float a = *by + deg * 3.14159265f / 180.f;
                const Vec3 to{bp->x - std::sin(a) * dist, bp->y, bp->z - std::cos(a) * dist};
                game::SetPosition(game::MainPlayer(), to);
                game::SetYaw(game::MainPlayer(), std::atan2(-(bp->x - to.x), -(bp->z - to.z)));
                log::Info("lab: player placed {:.1f} m at {:.0f} deg from the boss", dist, deg);
            }
        }
        else if (verb == "ror2skill" && g.testMode && g.boss.valid()) g.ror2.Force(arg);
        else if (verb == "ror2depth") {  // ror2depth on|off|view|noview|last|<pass index>
            if (arg == "view" || arg == "noview") platform::overlay::SetSceneDepthView(arg == "view");
            else if (arg == "hud" || arg == "nohud") platform::overlay::SetHudMask(arg == "hud");
            else if (arg == "preui" || arg == "nopreui") platform::overlay::SetPreUiView(arg == "preui");
            else if (arg == "last") platform::overlay::SetSceneDepthPass(-1);
            else if (!arg.empty() && std::isdigit(static_cast<unsigned char>(arg[0]))) platform::overlay::SetSceneDepthPass(std::stoi(arg));
            else platform::overlay::SetSceneDepth(arg != "off");
        }
        else if (verb == "items" && arg == "give") {  // items give <id> [count]: agent tests
            std::string id; int n = 1;
            words >> id >> n;
            if (!poopreign::items::Give(id, std::max(1, n))) log::Info("items: cannot give {}", id);
        }
        else if (verb == "items" && arg == "drop") {  // items drop [n]: rewards on the ground in front of the player
            int n = 1;
            words >> n;
            const auto me = game::MainPlayer();
            const auto at = game::Position(me), cam = at ? std::optional<Vec3>(game::MainCamera(&*at).value_or(game::Camera{}).forward) : std::nullopt;
            if (at && cam) for (int k = 0; k < n; ++k) poopreign::items::DropReward({at->x + cam->x * (2.4f + .2f * float(k)) + cam->z * (float(k) - float(n - 1) / 2) * 1.2f, at->y, at->z + cam->z * (2.4f + .2f * float(k)) - cam->x * (float(k) - float(n - 1) / 2) * 1.2f}, .68f);
        }
        else if (verb == "killnear" && g.testMode && !arg.empty()) {  // killnear <NpcParam> [HP left]: a stock boss, for run and loop tests
            int left = 0, n = 0;
            words >> left;
            for (const auto& c : game::chars::All())
                if (!c.player && c.npcParam == std::stoi(arg) && c.hp > left && game::SetHp(c.chr, left)) ++n;
            log::Info("lab: {} bodies of {} set to {} HP", n, arg, left);
        }
        else if (verb == "ray") {  // ray [all]: log-only test of the game's own ray cast: down at the feet, then along the camera
            const auto at = game::Position(game::MainPlayer());
            const auto cam = game::MainCamera();
            if (!at || !cam) { log::Info("ray: no player or camera"); continue; }
            if (!game::ray::Calibrate(*at, arg == "all")) continue;  // it logs why
            const Vec3 chest{at->x, at->y + 1.35f, at->z}, f = cam->forward;
            const auto show = [&](const char* what, uint32_t filter, const Vec3& from, const Vec3& to) {
                const auto t0 = std::chrono::steady_clock::now();
                const auto h = game::ray::CastWith(filter, from, to);
                const float us = std::chrono::duration<float, std::micro>(std::chrono::steady_clock::now() - t0).count();
                if (h) log::Info("ray: {} filter 0x{:X}: hit ({:.2f}, {:.2f}, {:.2f}) at {:.2f} m, surface 0x{:X}, {:.0f} us", what, filter, h->at.x, h->at.y, h->at.z, h->distance, h->surface, us);
                else log::Info("ray: {} filter 0x{:X}: no hit, {:.0f} us", what, filter, us);
            };
            for (const uint32_t filter : game::ray::Filters()) {
                show("down", filter, chest, {at->x, at->y - 3, at->z});
                show("forward", filter, chest, {chest.x + f.x * 60, chest.y + f.y * 60, chest.z + f.z * 60});
            }
            log::Info("ray: {}", game::ray::State());
        }
        else if (verb == "ground") {  // ground: why the ground probe answers what it does, on a ring in front of the player
            const auto at = game::Position(game::MainPlayer());
            const auto cam = game::MainCamera();
            if (!at || !cam) { log::Info("ground: no player or camera"); continue; }
            log::Info("ground: player ({:.1f}, {:.1f}, {:.1f}) camera ({:.1f}, {:.1f}, {:.1f}) forward ({:.2f}, {:.2f}, {:.2f}) near {:.3f}", at->x, at->y, at->z,
                      cam->position.x, cam->position.y, cam->position.z, cam->forward.x, cam->forward.y, cam->forward.z, cam->nearZ);
            const float yaw = std::atan2(cam->forward.x, cam->forward.z);
            for (const float r : {3.f, 6.f, 10.f, 15.f, 20.f, 24.f})
                for (const float a : {-.35f, 0.f, .35f}) {
                    const float x = at->x + std::sin(yaw + a) * r, z = at->z + std::cos(yaw + a) * r;
                    int why = -1;
                    const auto y = platform::overlay::GroundProbe(x, at->y + 6.5f, z, 13, &why);
                    const auto n = mc_path::Ground(game::Vec3{x, at->y, z}, 1.5f);
                    log::Info("ground: {:.0f} m at {:+.2f}: depth {} (why {}), navmesh {}", r, a, y ? std::format("{:+.2f}", *y - at->y) : "-", why,
                              n ? std::format("{:+.2f}", n->y - at->y) : "-");
                }
        }
        else if (verb == "ror2fxspeed" && !arg.empty()) ror2fx::SetSpeed(std::stof(arg));  // ror2fxspeed 0.1: slow-motion effects  // ror2depth on|off: effect occlusion A/B  // ror2skill <skill name>: start it next
        else if (verb == "ror2dummy" && g.testMode && g.boss.valid() && !arg.empty()) {
            // ror2dummy <dummy id> [effect] [seconds]: a RoR2 flash at the boss's dummy (its clip-baked track) every 0.2 s,
            // to compare effect anchors with the model in screenshots
            std::string effect = "MuzzleflashFire";
            float seconds = 10;
            words >> effect >> seconds;
            g.dummyProbe = {std::stoi(arg), effect, seconds, 0};
        }
        else if (verb == "ror2fx" && g.testMode && !arg.empty()) {  // ror2fx <key> <effect> [distance] [scale]: RoR2 effect in front of the camera
            std::string effect;
            float dist = 4, scale = 1, period = 0;
            words >> effect >> dist >> scale >> period;
            if (const auto cam = game::MainCamera()) {
                const game::Vec3 at{cam->position.x + cam->forward.x * dist, cam->position.y + cam->forward.y * dist, cam->position.z + cam->forward.z * dist};
                const float yaw = std::atan2(cam->forward.x, cam->forward.z);  // the effect's +Z faces the camera
                if (period > 0) ror2fx::Demo(arg, effect, at, yaw, scale, period, 8.f);
                const int h = period > 0 ? -1 : ror2fx::Spawn(arg, effect, at, yaw, 0, scale);
                log::Info("lab: ror2fx {} {} at {:.1f} m -> handle {}", arg, effect, dist, h);
            }
        }
        else if (verb == "speffect" && g.testMode && !arg.empty()) {  // speffect <id> [boss]: effect / vfx render tests
            std::string who;
            words >> who;
            const uintptr_t target = who == "boss" && g.boss.valid() ? g.boss.chr : game::MainPlayer();
            log::Info("lab: speffect {} on {}: {}", arg, who == "boss" ? "boss" : "player", game::ApplySpEffect(target, std::stoi(arg)));
        }
        else if (verb == "callin" && g.testMode && !arg.empty()) {  // callin <key> | callin stop | callin state
            const bool ok = arg == "state" || callins::Inject(arg);
            log::Info("lab: callin {} {} | {}", arg, ok ? "ok" : "refused", callins::Describe());
        }
        else if (verb == "gun" && !arg.empty()) {  // gun state | gun equip:nw_cinderhail | gun <input> <seconds>
            float s = 0.15f;
            words >> s;
            if (arg == "state") log::Info("lab: {}", gunner::Describe());
            else gunner::Inject(arg, s);
        }
        else if (verb == "mhw" && !arg.empty()) {  // mhw equip | mhw state | mhw <input> <seconds> (MHW mode tests)
            std::string rest;
            std::getline(words >> std::ws, rest);
            if (arg == "equip") Say(mhw_weapon::Equip(g.root));
            else if (arg == "state") {
                const auto hp = g.boss.valid() ? game::Hp(g.boss.chr) : std::nullopt;
                const uintptr_t plc = game::MainPlayer();
                const auto pl = plc ? std::optional<uintptr_t>(plc) : std::nullopt;
                const auto pp = pl ? game::Position(*pl) : std::nullopt;
                const auto py = pl ? game::Yaw(*pl) : std::nullopt;
                const auto bp = g.boss.valid() ? game::Position(g.boss.chr) : std::nullopt;
                // lock-on checks: the player's facing vs the direction to the boss (characters face -Z)
                const float toBoss = pp && bp ? std::atan2(-(bp->x - pp->x), -(bp->z - pp->z)) : 0.f;
                log::Info("lab: {} | boss hp {} | player ({:.2f}, {:.2f}) yaw {:.0f} deg, boss at {:.0f} deg", mhw_weapon::Describe(),
                          hp ? std::to_string((*hp)[0]) : std::string("-"), pp ? pp->x : 0.f, pp ? pp->z : 0.f,
                          py ? *py * 57.2958f : 0.f, toBoss * 57.2958f);
            }
            else mhw_weapon::Inject(arg, rest.empty() ? 0.15f : std::stof(rest));
        }
        else if (verb == "pad" && (arg == "connect" || arg == "disconnect")) arena2d::PretendPad(arg == "connect");
        else if (verb == "pad" && !arg.empty()) {  // pad <hex XInput buttons> [ms]: the game's own pad input (0x0080 R3 = lock-on)
            int ms = 150;
            words >> ms;
            arena2d::InjectPad(uint16_t(std::stoul(arg, nullptr, 16)), ms, true);
        }
        else if (verb == "memdump" && !arg.empty()) {  // memdump <ptr off hex> <start hex> <count>: i32s of [PlayerIns+ptr]+start
            std::string rest;
            std::getline(words >> std::ws, rest);
            std::istringstream a(arg + " " + rest);
            std::string po, st;
            int count = 32;
            a >> po >> st >> count;
            const auto q = game::Read<uintptr_t>(game::MainPlayer() + std::stoull(po, nullptr, 16));
            const size_t start = std::stoull(st, nullptr, 16);
            std::string line;
            for (int i = 0; q && i < count; ++i) {
                line += std::format("{:X}:{} ", start + size_t(i) * 4, game::Read<int32_t>(*q + start + size_t(i) * 4).value_or(-999));
                if (i % 8 == 7) { log::Info("memdump {}", line); line.clear(); }
            }
            if (!line.empty()) log::Info("memdump {}", line);
        }
        else if (verb == "memfind" && !arg.empty()) {  // memfind <i32 a> <i32 b>: process-wide, b within 16 bytes after a
            std::string rest;
            std::getline(words >> std::ws, rest);
            const int32_t a = std::stoi(arg), b = std::stoi(rest);
            int hits = 0;
            MEMORY_BASIC_INFORMATION mbi{};
            for (uintptr_t addr = 0x10000; addr < 0x7FFFFFFF0000ull && hits < 40;) {
                if (!VirtualQuery(reinterpret_cast<void*>(addr), &mbi, sizeof mbi)) break;
                const uintptr_t base = reinterpret_cast<uintptr_t>(mbi.BaseAddress), size = mbi.RegionSize;
                if (mbi.State == MEM_COMMIT && mbi.Type == MEM_PRIVATE && (mbi.Protect & (PAGE_READWRITE | PAGE_EXECUTE_READWRITE)) &&
                    !(mbi.Protect & (PAGE_GUARD | PAGE_NOCACHE | PAGE_WRITECOMBINE)) && size <= (2048ull << 20)) {
                    hits = MemFindRegion(base, size, a, b, hits);
                }
                addr = base + size;
            }
            log::Info("memfind {} {}: {} hits", a, b, hits);
        }
        else if (verb == "watchreadabs" && !arg.empty()) {  // watchreadabs <hex address>: DR0 read/write watch
            ArmWatch(std::stoull(arg, nullptr, 16), true);
        }
        else if (verb == "watchwrite" && !arg.empty()) {  // watchwrite <ptr off hex> <offset hex> | off: DR0 write watch
            std::string rest;
            std::getline(words >> std::ws, rest);
            if (arg == "off") ArmWatch(0);
            else {
                const auto q = game::Read<uintptr_t>(game::MainPlayer() + std::stoull(arg, nullptr, 16));
                if (q) ArmWatch(*q + std::stoull(rest, nullptr, 16));
            }
        }
        else if (verb == "memdumpabs" && !arg.empty()) {  // memdumpabs <hex address> <count>: i32s from an absolute address
            std::string rest;
            std::getline(words >> std::ws, rest);
            const uintptr_t at = std::stoull(arg, nullptr, 16);
            const int count = rest.empty() ? 32 : std::stoi(rest);
            std::string line;
            for (int i = 0; i < count; ++i) {
                line += std::format("{:X}:{:X} ", i * 4, uint32_t(game::Read<int32_t>(at + size_t(i) * 4).value_or(-999)));
                if (i % 8 == 7) { log::Info("memdumpabs {:X} {}", at, line); line.clear(); }
            }
            if (!line.empty()) log::Info("memdumpabs {:X} {}", at, line);
        }
        else if (verb == "memwriteabs" && !arg.empty()) {  // memwriteabs <hex address> <i32>
            std::string rest;
            std::getline(words >> std::ws, rest);
            const uintptr_t addr = std::stoull(arg, nullptr, 16);
            const int32_t v = std::stoi(rest);
            const bool ok = game::SafeCopy(reinterpret_cast<void*>(addr), &v, sizeof v);
            log::Info("memwriteabs 0x{:X} = {} {}", addr, v, ok ? "ok" : "FAILED");
        }
        else if (verb == "memdump2" && !arg.empty()) {  // memdump2 <ptr off> <ptr off 2> <start> <count>: i32s of [[PlayerIns+a]+b]+start
            std::string rest;
            std::getline(words >> std::ws, rest);
            std::istringstream a(arg + " " + rest);
            std::string p1, p2, st;
            int count = 16;
            a >> p1 >> p2 >> st >> count;
            const auto q1 = game::Read<uintptr_t>(game::MainPlayer() + std::stoull(p1, nullptr, 16));
            const auto q = q1 ? game::Read<uintptr_t>(*q1 + std::stoull(p2, nullptr, 16)) : std::nullopt;
            const size_t start = std::stoull(st, nullptr, 16);
            log::Info("memdump2 base 0x{:X}", q.value_or(0));
            std::string line;
            for (int i = 0; q && i < count; ++i) {
                line += std::format("{:X}:{} ", start + size_t(i) * 4, game::Read<int32_t>(*q + start + size_t(i) * 4).value_or(-999));
                if (i % 8 == 7) { log::Info("memdump2 {}", line); line.clear(); }
            }
            if (!line.empty()) log::Info("memdump2 {}", line);
        }
        else if (verb == "memwrite" && !arg.empty()) {  // memwrite <ptr off hex> <offset hex> <i32>
            std::string rest;
            std::getline(words >> std::ws, rest);
            std::istringstream a(arg + " " + rest);
            std::string po, st;
            int32_t v = 0;
            a >> po >> st >> v;
            const auto q = game::Read<uintptr_t>(game::MainPlayer() + std::stoull(po, nullptr, 16));
            if (q) *reinterpret_cast<int32_t*>(*q + std::stoull(st, nullptr, 16)) = v;
            log::Info("memwrite [{}]+{} = {}", po, st, v);
        }
        else if (verb == "memscan" && !arg.empty()) {  // memscan <i32>: where the player object (1 pointer deep) holds a value
            const int32_t want = std::stoi(arg);
            const uintptr_t p = game::MainPlayer();
            int hits = 0;
            auto scan = [&](uintptr_t base, size_t size, const std::string& path) {
                for (size_t o = 0; o + 4 <= size && hits < 64; o += 4)
                    if (const auto v = game::Read<int32_t>(base + o); v && *v == want) {
                        log::Info("memscan {}: {}+0x{:X}", want, path, o);
                        ++hits;
                    }
            };
            scan(p, 0x2000, "PlayerIns");
            for (size_t o = 0; o + 8 <= 0x2000; o += 8) {
                const auto q = game::Read<uintptr_t>(p + o);
                if (!q || *q < 0x10000 || (*q & 7) || *q == p) continue;
                if (!game::Read<int32_t>(*q)) continue;
                scan(*q, 0x1000, std::format("[PlayerIns+0x{:X}]", o));
                for (size_t o2 = 0; o2 + 8 <= 0x800 && hits < 64; o2 += 8) {  // two pointers deep (inventory, ChrAsm)
                    const auto r = game::Read<uintptr_t>(*q + o2);
                    if (!r || *r < 0x10000 || (*r & 7) || *r == p || *r == *q) continue;
                    if (!game::Read<int32_t>(*r)) continue;
                    scan(*r, 0x800, std::format("[[PlayerIns+0x{:X}]+0x{:X}]", o, o2));
                }
            }
            log::Info("memscan {}: {} hits", want, hits);
        }
        else if (verb == "playeranim" && !arg.empty()) {  // playeranim <id>: request an animation on the player (event module)
            const auto before = game::CurrentAnimation(game::MainPlayer());
            log::Info("lab: playeranim {} -> {} (was playing {})", arg, game::RequestAnimation(game::MainPlayer(), std::stoi(arg)),
                      before ? before->id : -1);
            g.playerAnimProbe = 1.0f;
        }
        else if (verb == "giveweapon" && !arg.empty()) {  // giveweapon <key>: the Weapons tab's Give button
            const auto& weapons = ImportedWeapons(g.root);
            for (int i = 0; i < int(weapons.size()); ++i)
                if (weapons[size_t(i)].key == arg) Push(Cmd::GiveWeapon, i);
            if (std::none_of(weapons.begin(), weapons.end(), [&](const auto& w) { return w.key == arg; })) log::Warn("lab: giveweapon: no weapon '{}'", arg);
        }
        else if (verb == "levelinfo") log::Info("leveling: {}", leveling::Describe());
        else if (verb == "runes" && !arg.empty())  // runes <n>: set the player's rune count (level-cap tests)
            log::Info("leveling: runes {} -> {} | {}", arg, leveling::SetRunes(std::stoi(arg)), leveling::Describe());
        else if (verb == "setlevel" && !arg.empty())  // setlevel <n>: the game's own level-change sequence
            log::Info("leveling: setlevel {} -> {} | {}", arg, leveling::SetLevel(std::stoi(arg)), leveling::Describe());
        else if (verb == "scalingsurvey") {
            std::string label;
            std::getline(words >> std::ws,label);
            scaling_survey::Command(arg,label);
        }
        else if (verb == "invincible") Push(Cmd::ToggleInvincible);
        else if (verb == "ai") Push(Cmd::ToggleAi);
        else if (verb == "arena") Push(Cmd::SetArena);
        else if (verb == "nextphase") Push(Cmd::NextPhase);
        // mhwflight takeoff: the monster's flight tour now; mhwflight <ACTION>[,GLIDE,<ACTION>...]: those MHW actions
        else if (verb == "mhwflight" && g.boss.valid() && g.bossDef && !arg.empty() && (arg == "takeoff" || std::isupper(static_cast<unsigned char>(arg[0])))) {
            std::vector<std::string> names;
            if (arg != "takeoff") for (size_t a = 0, b; a <= arg.size(); a = b + 1) { b = std::min(arg.find(',', a), arg.size()); if (b > a) names.push_back(arg.substr(a, b - a)); }
            log::Info("lab: mhwflight queued{}", g.controller.QueueMhwActions(*g.bossDef, names));
        }
        else if (verb == "mhwflight") {  // mhwflight on|off|trace|stop: the MHW body motor; per-frame trace logs/mhw_flight.csv
            if (arg == "trace") SetMhwFlightTrace((fs::path(g.root) / "logs" / "mhw_flight.csv").string());
            else if (arg == "stop") SetMhwFlightTrace({});
            else SetMhwFlightMotor(arg != "off");
            log::Info("lab: mhwflight {}", arg);
        }
        else if (verb == "warp") {  // warp large | heolstor | straghess | chapel | roundtable
            for (int i = 0; i < int(kLabArenas.size()); ++i)
                if (arg == kLabArenas[size_t(i)].key) Push(Cmd::WarpArena, i);
        }
        else if (verb == "arena2d") {
            int index=0;
            const auto& arenas=Arenas2D(g.root);
            for(int i=0;i<int(arenas.size());++i)if(arg==arenas[size_t(i)].id)index=i;
            Push(Cmd::Enter2D,index);
        }
        else if (verb == "return2d") Push(Cmd::Leave2D);
        else if (verb == "terrahit") terraria::DebugHit(arg.empty() ? 300 : std::stoi(arg));
        else if (verb == "terraria") platform::log::Info("terraria: {}", terraria::Report());
        else if (verb == "hkhit") hollow_knight::DebugHit(arg.empty() ? 240 : std::stoi(arg));
        else if (verb == "hkdebug") hollow_knight::SetDiagnostics(arg != "off");
        else if (verb == "hkproxies") {
            const auto at = game::Position(game::MainPlayer());
            platform::log::Info("hk: player ({:.2f},{:.2f},{:.2f}) {}", at ? at->x : 0.f, at ? at->y : 0.f, at ? at->z : 0.f, hollow_knight::ProxyReport());
        }
        else if (verb == "teleport" && !arg.empty()) {  // teleport <x> <y> <z> [facing x z]
            float x = 0, y = 0, z = 0, fx = 0, fz = 0;
            std::istringstream(arg) >> x; words >> y >> z;
            const bool faces = bool(words >> fx >> fz);
            if (const auto me = game::MainPlayer()) {
                game::SetPosition(me, {x, y, z});
                if (faces) game::SetYaw(me, std::atan2(-(fx - x), -(fz - z)));
            }
        }
        else if (verb == "photo") g_photo = arg != "0";
        else if (verb == "flatspot") {  // dev pictures: to the flattest open ground within 60 m
            if (const auto me = game::MainPlayer()) if (const auto at = game::Position(me)) {
                float best = 1e9f; game::Vec3 to = *at;
                for (int r = 0; r <= 60; r += 6) for (int k = 0; k < (r ? 16 : 1); ++k) {
                    const float x = at->x + r * std::sin(k * .3927f), z = at->z + r * std::cos(k * .3927f);
                    float lo = 1e9f, hi = -1e9f; bool all = true;
                    for (int j = 0; j < 17 && all; ++j) {
                        const float d = j ? (j > 8 ? 12.f : 6.f) : 0.f;
                        const auto h = ground::Height(x + d * std::sin(j * .7854f), at->y + 14, z + d * std::cos(j * .7854f), 30.f);
                        all = h.has_value();
                        if (h) { lo = std::min(lo, *h); hi = std::max(hi, *h); }
                    }
                    if (const float score = hi - lo + r * .01f; all && score < best) { best = score; to = {x, hi + .4f, z}; }
                }
                if (best < 1e8f) game::SetPosition(me, to);
                log::Info("lab: flat spot {:.1f} {:.1f} {:.1f} uneven by {:.1f} m", to.x, to.y, to.z, best);
            }
        }
        else if (verb == "photocam") {  // photocam <distance> <angle> <height> [aim height] [fov]: frames the spawned enemy; photocam off
            g_photoCam.reset();
            arena2d::SetCameraOverride(std::nullopt);
            if (!arg.empty() && arg != "off") {
                PhotoCam c;
                std::istringstream(arg) >> c.distance;
                words >> c.angle >> c.height >> c.aim >> c.fov;
                g_photoCam = c;
            }
        }
        else if (verb == "lockscan") {  // where the player holds an enemy's handle (locked on / off compared), and the enemies' lock points
            const auto me = game::MainPlayer();
            std::string line;
            for (const auto& c : game::chars::All()) {
                if (c.player || !me) continue;
                const auto h = game::Handle(c.chr);
                for (int at = 0x100; at < 0x1000; at += 4) if (game::Read<uint64_t>(me + size_t(at)) == h) line += std::format(" player+0x{:X}=npc{}", at, c.npcParam);
                if (!g.boss.valid() || c.chr != g.boss.chr) continue;
                std::string points, bytes;
                for (int at = 0x80; at < 0x200; at += 4) if (const auto p = game::Read<Vec3>(c.chr + size_t(at)))
                    if (std::abs(p->x - c.pos.x) < 3 && std::abs(p->z - c.pos.z) < 3 && p->y > c.pos.y - 1 && p->y < c.pos.y + 12) points += std::format(" 0x{:X}:{:.2f},{:.2f},{:.2f}", at, p->x - c.pos.x, p->y - c.pos.y, p->z - c.pos.z);
                for (int at = 0xC8; at < 0xE0; ++at) bytes += std::format("{:02X} ", game::Read<uint8_t>(c.chr + size_t(at)).value_or(0));
                log::Info("lockscan: boss {:X} npc {} handle {:X} bytes C8.. {} points{}", c.chr, c.npcParam, h, bytes, points);
            }
            log::Info("lockscan:{}", line.empty() ? " no handle in the player" : line);
        }
        else if (verb == "cameras") log::Info("camera: {}", game::DescribeCameras());
        else if (verb == "headingdump" && g.boss.valid()) {  // the [[chr+0x50]+0x100] block, 0x1C0..0x2C0, as floats
            const auto a = game::ReadPtr(g.boss.chr + 0x50);
            const auto b = a ? game::ReadPtr(*a + 0x100) : std::nullopt;
            std::array<float, 64> f{};
            if (b && game::SafeCopy(f.data(), reinterpret_cast<const void*>(*b + 0x1C0), sizeof(f))) {
                std::string line;
                for (size_t i = 0; i < f.size(); ++i) line += std::format("{}{:X}:{:.3f}", i ? " " : "", 0x1C0 + i * 4, f[i]);
                log::Info("headingdump: yaw {:.3f} | {}", game::Yaw(g.boss.chr).value_or(0), line);
            }
        }
        else if (verb == "headingscan" && g.boss.valid()) {  // headingscan [deg]: without a value, the body's current yaw
            float yaw = game::Yaw(g.boss.chr).value_or(0);
            try { if (!arg.empty()) yaw = std::stof(arg) / 57.2958f; } catch (...) {}
            HeadingScan(g.boss.chr, yaw);
        }
        else if ((verb == "tp" || verb == "tprel") && g.testMode && !arg.empty()) {  // tp <x> <y> <z> | tprel <dx> <dy> <dz>: expedition travel tests
            Vec3 to{std::stof(arg), 0, 0};
            const uintptr_t p = game::MainPlayer();
            const auto at = game::Position(p);
            if (at && words >> to.y >> to.z) {
                if (verb == "tprel") to = {at->x + to.x, at->y + to.y, at->z + to.z};
                game::SetPosition(p, to);
                g.teleporting = true;
                log::Info("lab: test travel ({:.1f}, {:.1f}, {:.1f}) -> ({:.1f}, {:.1f}, {:.1f})", at->x, at->y, at->z, to.x, to.y, to.z);
            }
        }
        else if (verb == "home") {  // first call remembers the player's spot; later calls bring the player back there
            static std::optional<Vec3> home;
            const uintptr_t p = game::MainPlayer();
            if (const auto pos = game::Position(p); pos && !home) home = *pos;
            else if (home && p) { game::SetPosition(p, *home); g.teleporting = true; }
        }
        else if (verb == "spawnfront" || verb == "spawnangle") {
            // arena anchor so that the enemy stands in front of the camera; spawnangle <deg> <id> turns the spot by deg
            // about the player (beams / projectiles toward the player then cross the view instead of running end-on)
            float angle = 0;
            if (verb == "spawnangle") {
                try { angle = std::stof(arg) * 3.14159265f / 180.f; } catch (...) { angle = 0; }
                words >> arg;
            }
            const auto pp = game::Position(game::MainPlayer());
            const auto cam = game::MainCamera(pp ? &*pp : nullptr);
            const auto it = std::find_if(g.bosses.begin(), g.bosses.end(), [&](const BossDef& b) { return b.id == arg; });
            if (!pp || !cam || it == g.bosses.end()) {
                Say(std::format("command file: spawnfront failed (player {}, camera {}, id {})", pp.has_value(), cam.has_value(), it != g.bosses.end()));
                continue;
            }
            if (int npc = 0; words >> npc) it->npcParam = npc;  // spawnfront <id> <NpcParam>: with the health and rewards of a placed one
            const float cx = cam->forward.x, cz = cam->forward.z;
            const float fx = cx * std::cos(angle) - cz * std::sin(angle), fz = cx * std::sin(angle) + cz * std::cos(angle);
            const float length = std::max(1e-3f, std::hypot(fx, fz));
            const float d = it->spawnDistanceM;
            Vec3 point{pp->x + fx / length * d, pp->y, pp->z + fz / length * d};
            // The Sparring Grounds wall can be closer than the requested distance.
            // Only adjust automatic placements when the player has a known walkable surface.
            if (verb == "spawnfront" && pp->y > 8 && pp->y < 12 && mc_path::Ground(*pp, .5f)) {
                bool found = false;
                for (int step : {0, 1, -1, 2, -2, 3, -3, 4}) {
                    const float radians = float(step) * .7853981634f;
                    const float x = (fx * std::cos(radians) - fz * std::sin(radians)) / length;
                    const float z = (fx * std::sin(radians) + fz * std::cos(radians)) / length;
                    auto floor = mc_path::Ground({pp->x + x * d, pp->y, pp->z + z * d}, 0);
                    if (!floor || std::abs(floor->y - pp->y) > 1.5f) continue;
                    std::vector<Vec3> route;
                    if (!mc_path::Find(*pp, *floor, 512, route)) continue;
                    point = *floor;
                    found = true;
                    if (step) log::Info("lab: moved spawn {} degrees to keep it on reachable ground", step * 45);
                    break;
                }
                if (!found) {
                    Say("No reachable spawn at that distance. Move toward the centre or use the large arena.");
                    continue;
                }
            }
            point.z -= d;  // SpawnPoint adds the configured distance along +Z.
            Anchor(point, "camera-relative spawn");
            Push(Cmd::Select, static_cast<int>(it - g.bosses.begin()));
            Push(Cmd::Spawn);
        }
        else if (verb == "spawn") {
            const auto it = std::find_if(g.bosses.begin(), g.bosses.end(), [&](const BossDef& b) { return b.id == arg; });
            if (it == g.bosses.end()) { Say("command file: unknown boss " + arg); continue; }
            Push(Cmd::Select, static_cast<int>(it - g.bosses.begin()));
            Push(Cmd::Spawn);
        }
    }
}

void Hotkeys() {
    using platform::hotkeys::Pressed;
    // F1 is for the developer only: without the file developer.on beside the .bat (never part of a copy for others) it does nothing.
    static const bool developer = std::filesystem::exists(std::filesystem::path(g.root) / "developer.on");
    if (Pressed(VK_F1) && developer) {
        codex_menu::SetOpen(false);
        Push(Cmd::ToggleMenu);
    }
    if (codex_menu::IsOpen()) return;
    if (!g.testMode) return;
    if (Pressed(VK_F2)) Push(Cmd::Spawn);
    if (Pressed(VK_F3)) Push(Cmd::Despawn);
    if (Pressed(VK_F4)) Push(Cmd::Reset);
    if (Pressed(VK_F5)) Push(Cmd::HealBoss);
    if (Pressed(VK_F6)) Push(Cmd::KillBoss);
    if (Pressed(VK_F7)) Push(Cmd::ResetPlayer);
    if (Pressed(VK_F8)) Push(Cmd::ToggleInvincible);
    if (Pressed(VK_F9)) Push(Cmd::ToggleAi);
    if (Pressed(VK_F10)) Push(Cmd::SetArena);
    if (Pressed(VK_F11)) Push(Cmd::Dump);
    if (Pressed(VK_F12)) Push(Cmd::Reload);
    if (Pressed(VK_HOME)) Push(Cmd::AnimPrev);     // animation test mode
    if (Pressed(VK_END)) Push(Cmd::AnimNext);
    if (Pressed(VK_INSERT)) Push(Cmd::AnimPlay);
    if (Pressed(VK_DELETE)) Push(Cmd::AnimLoop);
    if (Pressed(VK_PRIOR)) Push(Cmd::Select, std::max(0, g.selected - 1));  // Page Up / Down: choose the boss
    if (Pressed(VK_NEXT)) Push(Cmd::Select, std::min(static_cast<int>(g.bosses.size()) - 1, g.selected + 1));
}

void Publish() {
    Snapshot s;
    s.arena2dBusy = arena2d::Busy();
    s.arena2dStatus = arena2d::Status();
    s.menuOpen = g.menuOpen;
    s.testMode = g.testMode;
    s.discovered = game::discovery::Complete();
    s.invincible = g.invincible;
    s.aiOff = g.aiOff;
    s.bosses = g.bosses;
    s.selected = g.selected;
    s.nightlords=g.nightlords;s.selectedNightlord=g.selectedNightlord;
    s.nightlordRunning=g.nightlordPreview.Running();s.nightlordStatus=g.nightlordPreview.Status();
    s.nightlordSelected=g.nightlordSelected;
    s.nightlordBar=g.nightlordPreview.CurrentBar();
    s.finale=g.finale.stage==State::Finale::Stage::Crowd;
    s.coopLine=poopreign::coop::Status();s.coopLinked=poopreign::coop::Linked();
    s.finaleTitle=g.finale.title;s.finaleNotice=g.finale.notice;s.finaleLeft=g.finale.noticeLeft;
    s.status = g.status;
    s.discovery = g.discovery;
    s.layout = game::L().summary();
    s.lines = g.lines;
    s.arenaSet = g.arena.has_value();
    if (g.arena) s.arena = *g.arena;
    if (const auto p = game::Position(game::MainPlayer())) s.player = *p;
    if (g.bossDef) {
        s.bossName = g.bossDef->healthBarName;
        s.nightreignBossBar = g.bossDef->id.starts_with("ds2.");
        s.bossEncounter = g.bossEncounter;
    }
    s.animLoop = g.animLoop;
    if (const auto* a = Anims(); a && g.boss.valid()) {
        s.animCount = static_cast<int>(a->size());
        s.animIndex = g.animIndex;
        const AnimDef& d = (*a)[static_cast<size_t>(g.animIndex)];
        std::string playing = "?";
        if (const auto cur = game::CurrentAnimation(g.boss.chr)) {
            const auto it = std::find_if(a->begin(), a->end(), [&](const AnimDef& x) { return x.id == cur->id; });
            playing = std::format("{} {} {:.2f}/{:.2f}s", cur->id, it != a->end() ? it->name : std::string("(not in list)"), cur->time, cur->length);
        }
        s.animLine = std::format("Anim [{}/{}] selected {} '{}' {:.2f}s{} | playing {}{}", g.animIndex + 1, a->size(), d.id, d.name, d.duration,
                                 d.loop ? " (loops)" : "", playing, g.animLoop ? " | LOOP" : "");
    }
    if (g.spawner.state() == game::Spawner::State::Waiting) s.bossState = "spawning";
    if (g.boss.valid()) {
        if (const auto hp = game::Hp(g.boss.chr)) {
            // One shared bar for a multi-enemy encounter: it empties only when every actor is down.
            s.bossHp = std::max(0, (*hp)[0]);
            s.bossMaxHp = (*hp)[1] + g.goneCompanionMaxHp + g.reinforceLeft * g.reinforceMaxHp;
            s.bossHp += g.reinforceLeft * g.reinforceMaxHp;  // not yet arrived: still full on the shared bar
            for (const auto& c : g.companions) {
                if (c.def.healthBarName.empty()) continue;  // not part of the encounter's bar (End Crystals)
                const auto chp = c.chr.valid() ? game::Hp(c.chr.chr) : std::nullopt;
                s.bossHp += chp ? std::max(0, (*chp)[0]) : 0;
                s.bossMaxHp += chp ? (*chp)[1] : c.maxHp;
            }
            s.bossAlive = s.bossHp > 0;
            s.bossState = s.bossAlive ? "fighting" : "dead";
        }
    }
    std::lock_guard lock(g_snapMutex);
    g_snap = std::move(s);
}

}  // namespace

void Init(const std::wstring& rootDir) {
    nw_fx::Init(rootDir);
    nw_bodies::Load(rootDir);
    g.root = rootDir;
    scaling_survey::Init(rootDir);
    scaling::Init(rootDir);
    leveling::Init(rootDir);
    boss_hud::Init((fs::path(rootDir) / "mod" / "menu" / "bosslab").wstring());
    arena2d::Init(rootDir);
    codex_menu::Init(rootDir);
    ror2fx::Init(rootDir);
    SetRor2FxHooks({&vfx::DummyPosition, &ror2fx::Has, &ror2fx::Spawn, &ror2fx::Move, &ror2fx::Stop, &ror2fx::Kill, &ror2fx::SetLine, &ror2fx::SpawnTracer, &ror2fx::SetLinePoints, &ror2fx::Alive, &ground::Height,
                     [](const std::string& event) { audio::PlayEvent(event); },
                     &poopreign::items::Steal, &poopreign::items::ReturnStolen});
    // RoR2 hits have no hurt immunity (ticking flame breath / minigun): strikes may follow each other after 0.1 s
    SetRor2MotorHooks({&arena2d::InstallHooks, &arena2d::SetNpcVelocity,
                       [](const std::string& clip, const Vec3& at, const Vec3& velocity, uintptr_t source) { mc_host::Strike(clip, at, velocity, source, .1f); }});
    SetRor2TraceDir((fs::path(g.root) / "logs").string());
    // An ember glow of our own for dropped explosives (hot: orange, about to blast or enraged), and a soft-particle blast
    SetMhwMineHooks({&ground::Height,
                     [](const Vec3& at, bool hot) {
                         mc_fx::Soft("glow", {at.x, at.y + .15f, at.z}, {}, {1.f, hot ? .35f : .6f, hot ? .08f : .25f, hot ? .9f : .55f, hot ? .55f : .35f, hot ? .55f : .35f, .2f, 0, 0});
                         mc_fx::Soft("fire", {at.x, at.y + .2f, at.z}, {0, .5f, 0}, {1, 1, 1, hot ? .9f : .5f, hot ? .26f : .16f, .08f, .4f, 1, .6f});
                         if (hot) mc_fx::Soft("smoke", {at.x, at.y + .4f, at.z}, {0, .7f, 0}, {.25f, .22f, .2f, .4f, .15f, .5f, .8f, .5f, .3f});
                     },
                     [](const Vec3& at, float radius) { mc_fx::Blast({at.x, at.y + .4f, at.z}, radius); },
                     [](const std::string& clip, const Vec3& at, const Vec3& velocity, uintptr_t source) { mc_host::Strike(clip, at, velocity, source, .1f); },
                     [](const Vec3& at, float radius) { mc_fx::Shards({at.x, at.y + .4f, at.z}, radius); }});
    SetMhwFlightHooks({&arena2d::InstallHooks, &arena2d::SetNpcMotor, &ground::Height});
    audio::Init(rootDir);
    vfx::Init(rootDir);
    mc_fx::Init(rootDir);
    mc_path::Init(rootDir);
    poopreign::game::Init(rootDir);
    // A restored save has no surviving Mithrix controller to release its inventory.
    poopreign::items::ReturnStolen();
    poopreign::invasions::Init(rootDir);
    ReloadLayout();
    LoadRegistry();
}

// Lab companions share one encounter. World groups must never heal across encounters.
static auto ValheimAllies(const BossDef& def, const std::string* group = nullptr) {
    std::vector<std::pair<uintptr_t, VhController*>> allies;
    if (!std::any_of(def.valheim->attacks.begin(), def.valheim->attacks.end(),
                     [](const auto& a) { return a.heal; })) return allies;
    if (group) {
        if (!group->empty()) for (auto& actor : g.world)
            if (actor.group == *group && actor.def.valheim && actor.chr.valid())
                allies.emplace_back(actor.chr.chr, &actor.vh);
    } else {
        if (g.bossDef && g.bossDef->valheim && g.boss.valid()) allies.emplace_back(g.boss.chr, &g.vh);
        for (auto& actor : g.companions)
            if (actor.def.valheim && actor.chr.valid()) allies.emplace_back(actor.chr.chr, &actor.vh);
    }
    return allies;
}

void Tick(float dt) {
    // Frame times of the 2D fights in the log, every 10 s (and in the test copies always): stutter reports need numbers.
    static float perfIn = 0;
    if ((perfIn -= dt) <= 0) {
        perfIn = 10;
        const auto text = platform::overlay::TakePerformance();
        if (g.testMode || arena2d::Busy()) log::Info("perf: {}", text);
    }
    struct TickTimer {
        std::chrono::steady_clock::time_point start = std::chrono::steady_clock::now();
        ~TickTimer() { platform::overlay::AddTickTime(std::chrono::duration<float, std::milli>(std::chrono::steady_clock::now() - start).count()); }
    } tickTimer;
    platform::hotkeys::Poll();
    Hotkeys();
    CommandFile();
    // Did the arena trigger actually load a map? A real warp moves the player far; staying put means the event that
    // runs WarpToMap is not installed, and anything tested afterwards is happening in the old map.
    if (g.playerAnimProbe > 0) {
        static float tick = 0;
        g.playerAnimProbe -= dt;
        if ((tick += dt) >= 0.25f) {
            tick = 0;
            if (const auto a = game::CurrentAnimation(game::MainPlayer()))
                log::Info("lab: player anim {} t {:.2f}/{:.2f}", a->id, a->time, a->length);
        }
    }
    if (g.warpCheck > 0) {
        // Only a load counts: walking 18 m while waiting once passed for a warp (owner's session 2026-12-26).
        g.warpCheck -= dt;
        const uintptr_t me = game::MainPlayer();
        if (me != g.warpPlayer) g.warpLoaded = true;
        const auto now = game::Position(me);
        if (g.warpLoaded && me && now) {
            g.warpCheck = -1;
            const float moved = std::hypot(std::hypot(now->x - g.warpFrom.x, now->y - g.warpFrom.y), now->z - g.warpFrom.z);
            log::Info("lab: warp to {} confirmed, player moved {:.1f} m", g.warpLabel, moved);
        } else if (g.warpCheck <= 0) {
            g.warpCheck = -1;
            Say(std::format("WARP DID NOT HAPPEN: no load after {}. The trigger effect works, but this build's common.emevd has no "
                            "warp event for it. You are still in the OLD map.", g.warpLabel));
        }
    }
    // discovery: once a second until complete (and again after loads, when the player changes)
    g.discoveryTimer -= dt;
    static uintptr_t lastPlayer = 0;
    const uintptr_t player = game::MainPlayer();
    if (player != lastPlayer && player) {
        lastPlayer = player;
        g.discoveryTimer = 0;
    }
    if (!game::discovery::Complete() && g.discoveryTimer <= 0) {
        g.discoveryTimer = 1.0f;
        std::string rep;
        const bool done = game::discovery::Run(&rep);
        if (rep != g.discovery) log::Info("discovery: {}{}", done ? "COMPLETE - " : "", rep);
        g.discovery = rep;
        if (done) log::Info("discovery: layout {}", game::L().summary());
    }
    poopreign::game::Tick(dt);
    scaling_survey::Tick(dt);
    leveling::Tick(dt);
    WatchLoads();
    tung_screen::Tick(dt);  // TUNG jumpscare: timed sounds, the player's death, WB_DEAD
    if (const auto swap = std::exchange(g.tungSwap, std::nullopt); swap && g.boss.valid() && !g.pending) {
        // the owner's rule for Tung: hit him before he gets you and a random spawnable boss takes his place
        std::vector<const BossDef*> pool;
        for (const auto& b : g.bosses)
            if (b.kind == "boss" && b.playable() && !b.tung) pool.push_back(&b);
        if (pool.empty()) Say("Tung was hit, but no spawnable boss is registered");
        else {
            static std::mt19937 rng{std::random_device{}()};
            const BossDef next = *pool[std::uniform_int_distribution<size_t>(0, pool.size() - 1)(rng)];
            Despawn("hit");
            game::SpawnRequest r{next.model, next.npcParam, next.thinkParam, next.charaInitParam, swap->first};
            std::string why;
            if (g.spawner.request(r, &why)) {
                g.pending = next;
                g.successorSpawning = true;
                g.successorYaw = swap->second;
                Say(std::format("Tung Tung Tung Sahur becomes {}!", next.displayName));
                log::Info("lab: Tung hit - replaced by {} ({} candidates)", next.id, pool.size());
            } else Say("swap spawn failed: " + why);
        }
    }
    WatchAnimation();
    static float posLogTimer = 0;  // position trace in test mode (diagnoses anchor / re-centre problems)
    if (g.testMode && (posLogTimer -= dt) <= 0) {
        posLogTimer = 10.0f;
        const auto pp = game::Position(game::MainPlayer());
        const auto bp = g.boss.valid() ? game::Position(g.boss.chr) : std::nullopt;
        if (pp)
            log::Info("pos: player ({:.1f}, {:.1f}, {:.1f}){}{}", pp->x, pp->y, pp->z,
                      bp ? std::format(" boss ({:.1f}, {:.1f}, {:.1f})", bp->x, bp->y, bp->z) : std::string(),
                      g.arena ? std::format(" anchor ({:.1f}, {:.1f}, {:.1f})", g.arena->x, g.arena->y, g.arena->z) : std::string());
    }
    std::vector<Command> cmds;
    {
        std::lock_guard lock(g_cmdMutex);
        cmds.swap(g_cmds);
    }
    for (const auto& c : cmds) Process(c);
    const bool was2dBusy = arena2d::Busy();
    const bool wasOnDeck = hk_run::Busy();
    const bool was2dActive = arena2d::Active();
    hollow_knight::Pump();
    title_logo::Tick(dt);
    codex_menu::Tick(poopreign::loop::Enabled() && poopreign::loop::carry::Mode().value_or(-1) == 0 && game::MainPlayer(), poopreign::loop::Snapshot().loop);
    const bool menu = g.menuOpen || codex_menu::IsOpen();
    if (static bool shown = false; std::exchange(shown, menu) != menu) platform::overlay::SetMouseInput(menu);
    const bool held = menu || platform::input_block::On();  // the key that closed the menu is no input for the weapons
    mhw_weapon::Tick(dt, held, g.root);
    gunner::Tick(dt, held, g.root);    // Nightwatch guns: before the items, they yield to healing and to the MHW weapons
    if (g_photoCam && g.boss.valid()) {
        const auto me = game::MainPlayer();
        const auto a = me ? game::Position(me) : std::nullopt, b = game::Position(g.boss.chr);
        if (a && b) {
            const auto& c = *g_photoCam;
            const float dx = b->x - a->x, dz = b->z - a->z;
            const float t = std::atan2(dx, dz) + c.angle * 3.14159265f / 180;
            game::Vec3 eye{b->x - std::sin(t) * c.distance, b->y + c.height, b->z - std::cos(t) * c.distance};
            if (const auto h = ground::Height(eye.x, eye.y + 6, eye.z, 12.f)) eye.y = std::max(eye.y, *h + 1.1f);  // not inside a slope
            const float fx = b->x - dx * .05f - eye.x, fy = b->y + c.aim - eye.y, fz = b->z - dz * .05f - eye.z;
            const float fl = std::max(.1f, std::sqrt(fx * fx + fy * fy + fz * fz));
            arena2d::SetCameraOverride(arena2d::CameraOverride{eye, {fx / fl, fy / fl, fz / fl}, 1.57f, c.fov * 3.14159265f / 180});
        }
    }
    callins::SetRefill(&gunner::Refill);
    gunner::SetFoe(&callins::MayHurt);
    callins::SetShake(&arena2d::SetCameraShake);
    callins::Tick(dt, menu, g.root);
    poopreign::items::SetCarrier([](uintptr_t chr) { return hollow_knight::IsProxy(chr) || terraria::IsProxy(chr) || hk_run::IsHost(chr); });
    poopreign::items::SetInteract([](bool near_) {  // F / Y takes a reward; the game does not see that press
        const bool can = near_ && !platform::input_block::On() && !game::NativeMenuOpen();
        static bool was = false, down = true;
        if (can && !was) arena2d::InjectPad(0, 0, false);  // the pad is read through our hook
        was = can;
        platform::input_block::HoldInteract(can, 2);
        DWORD pid = 0;
        GetWindowThreadProcessId(GetForegroundWindow(), &pid);
        arena2d::Pad pad{};
        const bool press = (pid == GetCurrentProcessId() && (GetAsyncKeyState('F') & 0x8000)) || (arena2d::ReadPad(pad) && (pad.buttons & 0x8000));
        static ULONGLONG next = 0;  // one press, one item
        const bool take = !std::exchange(down, press) && press && can && GetTickCount64() >= next;
        if (take) next = GetTickCount64() + 600;
        return take;
    });
    poopreign::items::Tick(dt);
    if (const std::string m = mhw_weapon::TakeMessage(); !m.empty()) Say(m);
    arena2d::Tick(dt, menu);
    // Opening F1 permanently enables the lab's presentation flag testMode.
    // Suspend for actual developer activity, so closing F1 resumes checks.
    poopreign::invasions::Tick(dt,g.menuOpen || g.boss.valid() || g.pending.has_value() || g.nightlordPreview.Running() || arena2d::Busy());
    if (was2dBusy != arena2d::Busy() || was2dActive != arena2d::Active() || wasOnDeck != hk_run::Busy()) g.teleporting = true;

    // spawn in progress
    uintptr_t created = 0;
    std::string why;
    const auto st = g.spawner.poll(created, &why);
    // A Page uses the same single creator, but never joins a world or encounter group.
    const bool pageBlocked = arena2d::Busy() || hk_run::Busy() || g.teleporting || g.boss.valid() ||
        g.pending || g.nightlordPreview.Running() || std::any_of(g.world.begin(),g.world.end(),
            [](const auto& w) { return w.engaged && (w.def.kind=="boss" || w.def.tung); });
    poopreign::items::Pages(dt,g.spawner,created,pageBlocked,
        !g.menuOpen && !g.worldPending && !g.hostPending && !g.companionPending && !g.spellPending &&
        g.worldQueue.empty() && g.companionQueue.empty() && g.helperQueue.empty());
    FinishSpellSpawn(st, created, why);
    if (g.pending && st == game::Spawner::State::Done) {
        g.boss = game::Track(created);
        g.bossDef = g.pending;
        ++g.bossEncounter;
        g.pending.reset();
        if (const auto hp = game::Hp(created)) game::SetHp(created, (*hp)[1]);  // full health
        // A Lab guard can otherwise stare away forever at the 45 m test distance.
        // Orient the primary actor once, leaving world patrols and drops alone.
        if (g.bossDef->hd2) {
            const auto bp = game::Position(created), pp = game::Position(game::MainPlayer());
            if (bp && pp) game::SetYaw(created, std::atan2(bp->x - pp->x, bp->z - pp->z));
        }
        if (g.aiOff) SetBossAi(false);
        if (const int o = game::discovery::FindNpcParamOffset(created, g.bossDef->npcParam); o >= 0 && o != game::L().chrNpcParam) {
            log::Info("discovery: ChrIns NpcParam id found at +0x{:X} (was 0x{:X})", o, game::L().chrNpcParam);
            game::L().chrNpcParam = o;
        }
        g.lastBossHp = -1;
        if (!g.bossDef || g.animBossId != g.bossDef->id) g.animIndex = 0;  // keep the selection across fight resets
        if (g.bossDef) g.animBossId = g.bossDef->id;
        g.animRequested = -1;
        g.animSeen = -1;
        g.animationTesting = false;
        g.controller.ResetAll();
        g.ror2.Reset();
        g.mc.Reset();
        g.vh.Reset();
        g.hd2.Reset();
        g.tung.Reset();
        g.granny.Reset();
        g.events.Reset();
        g.down = {};
        g.helperHad.clear();
        if (g.successorSpawning) {
            g.successorSpawning = false;
            if (g.successorYaw) game::SetYaw(created, *g.successorYaw);
            ApplyCarry(created, g.successorCarryEffect, g.successorCarryRate, g.bossDef->id);
            g.successorCarryEffect = -1; g.successorCarryRate = 0;
            if (const auto full = game::Hp(created); full && g.successorHpFraction < 1.0f)
                game::SetHp(created, std::max(1, static_cast<int32_t>(std::lround((*full)[1] * g.successorHpFraction))));
            if (g.successorAnimation >= 0 && !game::RequestAnimation(created, g.successorAnimation))
                log::Warn("lab: source phase animation {} could not be requested", g.successorAnimation);
            g.successorHpFraction = 1.0f;
            g.successorAnimation = -1;
            g.controller.Intro(g.bossDef->intro);
            g.ror2.Intro(g.bossDef->intro);
            Say(std::format("{} rises", g.bossDef->displayName));
        }
        audio::Load(g.bossDef->model, g.bossDef->audioStates, g.bossDef->sourceGame);
        if (g.bossDef->ror2) { vfx::Load(g.bossDef->model, g.bossDef->folder); vfx::Start(created, game::MainPlayer()); }
        const Vec3 origin = SpawnPoint(*g.bossDef);
        for (const auto& c : g.bossDef->companions) {
            const auto it = std::find_if(g.bosses.begin(), g.bosses.end(), [&](const BossDef& d) { return d.id == c.id; });
            if (it == g.bosses.end()) { Say("companion " + c.id + " is not in the registry"); continue; }
            const Vec3 at{origin.x + c.dx, origin.y, origin.z + c.dz};
            if (c.joinAfter > 0 || c.joinBelowHp > 0) g.companionDelayed.push_back({*it, at, c.joinAfter > 0 ? c.joinAfter : -1e9f, c.joinBelowHp});  // -1e9: HP trigger only
            else g.companionQueue.push_back({*it, at});
        }
        if (g.bossDef->reinforcements && g.bossDef->reinforcements->count > 0) {
            g.reinforceLeft = g.bossDef->reinforcements->count;
            g.reinforceTimer = g.bossDef->reinforcements->every;
            if (const auto full = game::Hp(created)) g.reinforceMaxHp = (*full)[1];
        }
        const auto hp = game::Hp(created);
        log::Info("camera: {}", game::DescribeCameras());
        if (const auto yaw = game::Yaw(created)) log::Info("lab: spawn yaw {:.4f} rad ({:.1f} deg)", *yaw, *yaw * 57.2958f);
        Say(std::format("{} spawned: NpcParam {} | HP {} / {}", g.bossDef->displayName, game::NpcParam(created), hp ? (*hp)[0] : -1,
                        hp ? (*hp)[1] : -1));
        g.spawner = game::Spawner{};
    } else if (g.pending && st == game::Spawner::State::Failed) {
        Say(std::format("{} did not spawn: {}", g.pending->displayName, why));
        g.pending.reset();
        g.spawner = game::Spawner{};
    }
    // a companion still being created when its boss was despawned (an HD2 bot drop mid-flight): it was never tracked
    // and stood AI-less through every later despawn (agent test 2026-11-07) - remove it as soon as it exists
    if (g.companionPending && !g.boss.valid() && !g.pending && st != game::Spawner::State::Waiting) {
        if (st == game::Spawner::State::Done && created) {
            if (const auto p = game::Position(created)) game::SetPosition(created, {p->x, p->y - 300.0f, p->z});
            game::SetHp(created, 0);
            g.graveyard.push_back(game::Track(created));
        }
        g.companionPending.reset();
        g.helperPendingRule = -1;
        g.spawner = game::Spawner{};
    }
    // companions spawn one at a time once the main actor exists
    if (!g.pending && g.boss.valid()) {
        if (!g.companionDelayed.empty()) {
            const auto hp = game::Hp(g.boss.chr);
            const float frac = hp && (*hp)[1] > 0 ? float((*hp)[0]) / float((*hp)[1]) : 1.f;
            std::erase_if(g.companionDelayed, [&](State::DelayedCompanion& d) {
                if (d.wait > 0) d.wait -= dt;
                const bool timeUp = d.wait <= 0 && (d.wait > -1e8f);
                const bool hurt = d.belowHp > 0 && frac <= d.belowHp;
                if (!timeUp && !hurt) return false;
                Say(std::format("{} joins the fight", d.def.displayName));
                g.companionQueue.push_back({d.def, d.at});
                return true;
            });
        }
        if (g.companionPending && st == game::Spawner::State::Done) {
            g.companions.push_back({std::move(*g.companionPending), game::Track(created), {}});
            if (const auto hp = game::Hp(created)) { game::SetHp(created, (*hp)[1]); g.companions.back().maxHp = (*hp)[1]; }
            Say(std::format("companion {} spawned: NpcParam {}", g.companions.back().def.displayName, game::NpcParam(created)));
            // arrival / emerge clips play as the controller's owned intro: its AI would otherwise cut them on its first tick
            auto& joined = g.companions.back();
            if (g.helperPendingRule >= 0) {  // source helper: its own source clip (ForceAnimation), facing the leader's way
                joined.helperRule = g.helperPendingRule;
                if (g.helperPendingYaw) game::SetYaw(created, *g.helperPendingYaw);
                if (g.helperPendingClip >= 0 && !game::RequestAnimation(created, g.helperPendingClip))
                    log::Warn("lab: source helper clip {} could not be requested", g.helperPendingClip);
                g.helperPendingRule = -1; g.helperPendingClip = -1; g.helperPendingYaw.reset();
            } else if (g.reinforceClip >= 0) { joined.controller.Intro({g.reinforceClip}); g.reinforceClip = -1; }
            else if (joined.def.arrival && joined.def.arrival->clip >= 0) joined.controller.Intro({joined.def.arrival->clip});
            g.companionPending.reset();
            g.spawner = game::Spawner{};
        } else if (g.companionPending && st == game::Spawner::State::Failed) {
            Say(std::format("companion {} did not spawn: {}", g.companionPending->displayName, why));
            g.companionPending.reset();
            g.helperPendingRule = -1; g.helperPendingClip = -1; g.helperPendingYaw.reset();
            g.spawner = game::Spawner{};
        } else if (!g.companionPending && !g.companionQueue.empty() && g.spawner.state() != game::Spawner::State::Waiting) {
            auto [def, at] = g.companionQueue.front();
            g.companionQueue.pop_front();
            game::SpawnRequest r{def.model, def.npcParam, def.thinkParam, def.charaInitParam, at};
            std::string reason;
            if (g.spawner.request(r, &reason)) g.companionPending = def;
            else Say("companion spawn failed: " + reason);
        } else if (!g.companionPending && g.companionQueue.empty() && !g.helperQueue.empty() &&
                   g.spawner.state() != game::Spawner::State::Waiting) {
            auto h = std::move(g.helperQueue.front());
            g.helperQueue.pop_front();
            game::SpawnRequest r{h.def.model, h.def.npcParam, h.def.thinkParam, h.def.charaInitParam, h.at};
            std::string reason;
            if (g.spawner.request(r, &reason)) {
                g.companionPending = h.def;
                g.helperPendingRule = h.rule; g.helperPendingClip = h.clip; g.helperPendingYaw = h.yaw;
            } else log::Warn("lab: source helper {} spawn failed: {}", h.def.id, reason);
        }
    }
    // Adopt already-created native map actors. Their native EMEVD owns the
    // whole encounter, including phase actors, HUD, rewards and grace flags.
    // Do not issue a DebugCreator request, heal, teleport or queue companions.
    static float nativeScan = 0;
    if (poopreign::native::Installed() && (nativeScan -= dt) <= 0) {
        nativeScan = .5f;
        const auto nativeActors=game::chars::All();
        std::erase_if(g.world,[&](State::WorldActor& w) {
            if(!w.nativeOwned)return false;
            const bool remove = !w.chr.valid() || std::none_of(nativeActors.begin(),nativeActors.end(),[&](const auto& a) {
                return a.chr==w.chr.chr && a.npcParam==w.def.npcParam;
            });
            if (remove) {
                if (w.ownedPauseFlags && w.chr.valid() && game::NpcParam(w.chr.chr)==w.def.npcParam)
                    game::SetDebugFlags(w.chr.chr, 0, w.ownedPauseFlags);
                w.tung.Reset(); w.granny.Reset();
            }
            return remove;
        });
        for (const auto& actor : nativeActors) {
            const auto* binding = poopreign::native::Find(actor.npcParam);
            if (!binding || !poopreign::native::CanDrive(*binding,actor.chr)) continue;
            if (std::any_of(g.world.begin(),g.world.end(),[&](const State::WorldActor& w){return w.chr.chr == actor.chr && w.chr.valid() && w.def.npcParam==actor.npcParam;})) continue;
            const auto def = std::find_if(g.bosses.begin(),g.bosses.end(),[&](const BossDef& b){return b.id==binding->registry && !b.model.empty() && b.npcParam>0 && (b.ai || b.ror2 || b.minecraft || b.valheim || b.hd2 || b.tung || b.granny || b.nativeAi);});
            if (def==g.bosses.end()) { log::Warn("poopreign: native slot {} missing loaded controller {}; completion remains gated",binding->slot,binding->registry); continue; }
            State::WorldActor w;
            w.def=*def;w.def.npcParam=actor.npcParam;
            w.def.successorId.clear(); // reserved native successor, never a duplicate debug spawn
            w.chr=game::Track(actor.chr);w.group="native:"+binding->slot;
            w.maxHp=actor.maxHp;w.lastPos=actor.pos;w.nativeOwned=true;
            if(binding->phase){w.controller.Intro(w.def.intro);w.ror2.Intro(w.def.intro);}
            log::Info("poopreign: native ADOPT slot={} selected={} registry={} model={} npc={} handle={:#x} required={}; engine-created actor, no extra spawn",binding->slot,binding->encounter,binding->registry,def->model,actor.npcParam,w.chr.handle,binding->required);
            g.world.push_back(std::move(w));
        }
    }
    // Only source-controller summons use the debug helper queue. Native
    // required encounter members never enter this creation path.
    if (g.worldPending && st == game::Spawner::State::Done) {
        g.world.push_back({g.worldPending->def, game::Track(created), g.worldPending->group, {}});
        if (const auto hp = game::Hp(created))
            game::SetHp(created, std::max(1, static_cast<int32_t>(std::lround((*hp)[1] * g.worldPending->hpFraction)))), g.world.back().maxHp = (*hp)[1];
        if (g.worldPending->yaw) game::SetYaw(created, *g.worldPending->yaw);
        ApplyCarry(created, g.worldPending->carryEffect, g.worldPending->carryRate, g.worldPending->def.id);
        if (g.worldPending->animation >= 0) game::RequestAnimation(created, g.worldPending->animation);
        else if (g.worldPending->def.arrival && g.worldPending->def.arrival->clip >= 0) g.world.back().controller.Intro({g.worldPending->def.arrival->clip});
        if ((!g.worldPending->successor || (g.worldPending->phaseHandoff && (g.worldPending->group.starts_with("nightlord_lab#") || g.worldPending->group.starts_with("invasion#")))) && !g.worldPending->group.starts_with("cancelled."))  // registry companions (e.g. the Headless Ape's Brown Ape) join its group
            for (const auto& c : g.worldPending->def.companions) {
                const auto it = std::find_if(g.bosses.begin(), g.bosses.end(), [&](const BossDef& d) { return d.id == c.id; });
                const Vec3 at = g.worldPending->at;
                if (it != g.bosses.end()) g.worldQueue.push_back({*it, Vec3{at.x + c.dx, at.y, at.z + c.dz}, g.worldPending->group, true});
            }
        log::Info("poopreign: ACTUAL spawned {} model={} requestedNpc={} actualNpc={} think={} group={} ({} world actors)",
                  g.worldPending->def.id, g.worldPending->def.model, g.worldPending->def.npcParam,
                  game::NpcParam(created), g.worldPending->def.thinkParam, g.worldPending->group, g.world.size());
        if (game::NpcParam(created) != g.worldPending->def.npcParam)
            WorldSpawnFailed(g.worldPending->group,"created NPC row differs from requested registry row");
        g.worldPending.reset();
        g.spawner = game::Spawner{};
    } else if (g.worldPending && st == game::Spawner::State::Failed) {
        log::Warn("poopreign: {} did not spawn: {}", g.worldPending->def.id, why);
        WorldSpawnFailed(g.worldPending->group, g.worldPending->def.id + ": " + why);
        g.worldPending.reset();
        g.spawner = game::Spawner{};
    } else if (!g.worldPending && !g.pending && !g.companionPending && !g.hostPending && !g.worldQueue.empty() &&
               g.spawner.state() != game::Spawner::State::Waiting) {
        auto w = g.worldQueue.front();
        g.worldQueue.pop_front();
        w.def.npcParam=poopreign::native::SummonNpc(w.def.id,w.def.npcParam,w.group);
        game::SpawnRequest r{w.def.model, w.def.npcParam, w.def.thinkParam, w.def.charaInitParam, w.at};
        std::string reason;
        if (g.spawner.request(r, &reason)) g.worldPending = std::move(w);
        else { log::Warn("poopreign: spawn request failed: {}", reason); WorldSpawnFailed(w.group, w.def.id + ": " + reason); }
    }
    // Projectile / hit-runtime imports: invisible impact hosts deliver their hits natively (lab::mc_host), spawned after
    // the actors, parked 8 m behind the main one - minecraft.impact for Minecraft / Valheim / HD2, minecraft.impact_ror2
    // for the RoR2 hit runtime (one host's animation graph holds ~110 strike clips)
    // The imported staff does not reproduce DS3's dummy twist at release.
    // Keep its measured release position and track the player in world space.
    // The native attack host handles guard, dodge, scaling and damage.
    std::set<uintptr_t> casters;
    auto spell = [&](const BossDef& def, uintptr_t chr) {
        if (def.id != "ds3.man_grub_caster" || !casters.insert(chr).second) return;
        const auto player = game::Position(game::MainPlayer()), boss = game::Position(chr);
        const auto anim = game::CurrentAnimation(chr);
        if (!player || !boss) return;
        auto& cast = g.sorcery[chr];
        if (anim) {
            const float t = anim->id == 2003000 ? anim->time : -1.f;
            if (t >= 2.5f && cast.clipTime < 2.5f && t < 2.85f) {
                const float yaw = game::Yaw(chr).value_or(0);
                const float fx = -std::sin(yaw), fz = -std::cos(yaw);
                const float ahead = std::min(1.676f, .55f*std::hypot(player->x-boss->x,player->z-boss->z));
                cast.bolts.push_back({{boss->x+fx*ahead-.063f*fz,boss->y+2.478f,boss->z+fz*ahead+.063f*fx},
                                      {fx*9.f,0,fz*9.f}});
                log::Info("ai: Man-Grub spell released at {:.2f}s", t);
            }
            cast.clipTime = t;
        }
        for (auto& b : cast.bolts) {
            const Vec3 start=b.at;
            float left=std::clamp(dt,0.f,.15f);
            b.life-=left;
            while (left>0 && b.life>0) {
                const float h=std::min(left,.01f);
                left-=h;
                const Vec3 d{player->x-b.at.x,player->y+.95f-b.at.y,player->z-b.at.z};
                const float r=std::hypot(d.x,d.y,d.z);
                if (r>.8f) {
                    const float f=std::min(1.f,h*9.f);
                    auto& v=b.velocity;
                    v={v.x*(1-f)+9*f*d.x/r,v.y*(1-f)+9*f*d.y/r,v.z*(1-f)+9*f*d.z/r};
                    const float speed=std::max(.001f,std::hypot(v.x,v.y,v.z));
                    v={9*v.x/speed,9*v.y/speed,9*v.z/speed};
                }
                b.at={b.at.x+h*b.velocity.x,b.at.y+h*b.velocity.y,b.at.z+h*b.velocity.z};
                if (std::hypot(d.x,std::max(0.f,std::abs(d.y)-.5f),d.z)<.8f) {
                    mc_host::Strike("StrikeBolt",b.at,b.velocity,chr);
                    b.life=0;
                }
            }
            mc_fx::Beam(start,b.at,.18f,0xffffbc77);
            mc_fx::EmitColored("entity_effect",b.at,{},.55f,.8f,1.f);
        }
        std::erase_if(cast.bolts,[](const auto& b){return b.life<=0;});
    };
    if (g.boss.valid() && g.bossDef) spell(*g.bossDef,g.boss.chr);
    for (const auto& c : g.companions) if (c.chr.valid()) spell(c.def,c.chr.chr);
    for (const auto& w : g.world) if (w.chr.valid() && !w.sawDeath && !w.group.starts_with("cancelled.")) spell(w.def,w.chr.chr);
    std::erase_if(g.sorcery,[&](const auto& pair){return !casters.contains(pair.first);});
    auto wantsMc = [](const BossDef& d) {
        return d.id == "ds3.man_grub_caster" || (d.minecraft && d.minecraft->game.contains("impacts")) || (d.valheim && d.valheim->game.contains("impacts")) || d.hd2;
    };
    auto wantsRor2 = [](const BossDef& d) { return (d.ror2 && d.ror2->sourceAttacks) || (d.ai && d.ai->mhw && !d.ai->mhw->mineClips.empty()); };
    bool wantMc = false, wantRor2 = false;
    if (g.boss.valid() && g.bossDef) { wantMc |= wantsMc(*g.bossDef); wantRor2 |= wantsRor2(*g.bossDef); }
    for (const auto& c : g.companions)
        if (c.chr.valid()) { wantMc |= wantsMc(c.def); wantRor2 |= wantsRor2(c.def); }
    auto impactAnchor = g.boss.valid() ? game::Position(g.boss.chr) : std::nullopt;
    for (const auto& w : g.world)
        if (w.chr.valid() && !w.sawDeath && !w.group.starts_with("cancelled.") && (wantsMc(w.def) || wantsRor2(w.def))) {
            wantMc |= wantsMc(w.def);
            wantRor2 |= wantsRor2(w.def);
            if (!impactAnchor) impactAnchor = game::Position(w.chr.chr);
        }
    const std::pair<const char*, bool> wanted[] = {{"minecraft.impact", wantMc}, {"minecraft.impact_ror2", wantRor2}};
    if (g.hostPending && st == game::Spawner::State::Done) {
        g.hostPending = false;
        const auto bp = impactAnchor;
        const auto& park = g.hostPark;
        mc_host::Attach(created, &g.hostDefs.at(g.hostPendingId), bp ? Vec3{park.x - bp->x, park.y - bp->y, park.z - bp->z} : Vec3{0, 0, 8});
    } else if (g.hostPending && st == game::Spawner::State::Failed) {
        g.hostPending = false;
        Say("impact host did not spawn: " + why);
    } else if (!g.hostPending && !g.pending && !g.companionPending && g.companionQueue.empty() &&
               g.spawner.state() != game::Spawner::State::Waiting) {
        for (const auto& [id, want] : wanted) {
            if (!want || mc_host::Attached(id)) continue;
            const auto it = std::find_if(g.bosses.begin(), g.bosses.end(), [&](const BossDef& d) { return d.id == id; });
            const auto bp = impactAnchor, pp = game::Position(game::MainPlayer());
            if (it == g.bosses.end() || !bp || !pp) continue;
            const float dx = bp->x - pp->x, dz = bp->z - pp->z, d = std::max(.1f, std::hypot(dx, dz));
            g.hostDefs[id] = *it;
            g.hostPendingId = id;
            g.hostPark = {bp->x + dx / d * 8, bp->y, bp->z + dz / d * 8};
            const game::SpawnRequest r{it->model, it->npcParam, it->thinkParam, -1, g.hostPark};
            std::string reason;
            if (g.spawner.request(r, &reason)) g.hostPending = true;
            else Say("impact host spawn failed: " + reason);
            break;  // one spawn at a time
        }
    }
    for (const auto& [id, want] : wanted)
        if (!want && mc_host::Attached(id)) mc_host::Detach(id);
    if (const auto bp = impactAnchor) mc_host::Tick(dt, *bp);
    else mc_host::Tick(dt, {});
    g.controller.SetAttackLeader(false);
    for (auto& c : g.companions) {
        if (c.chr.valid() && g.bossDef && g.bossDef->attackLeader && g.bossDef->attackLeader->id == c.def.id) {
            const auto hp = game::Hp(c.chr.chr);
            const auto animation = game::CurrentAnimation(c.chr.chr);
            if (hp && (*hp)[0] > 0) {
                g.controller.SetAttackLeader(true);
                if (animation && !(g.aiOff || g.animationTesting || g.linkBusy)) {
                    if (animation->id != c.echoClip || animation->time + .01f < c.echoTime) c.echoDone.clear();
                    c.echoClip = animation->id; c.echoTime = animation->time;
                    const auto& cues = g.bossDef->attackLeader->cues;
                    for (size_t i = 0; i < cues.size(); ++i)
                        if (cues[i].clip == animation->id && animation->time >= cues[i].at && std::find(c.echoDone.begin(), c.echoDone.end(), i) == c.echoDone.end()) {
                            g.controller.QueueAttackClip(cues[i].follow); c.echoDone.push_back(i);
                            log::Info("lab: {} follows {} clip {} at {:.3f} with {}", g.bossDef->id, c.def.id, animation->id, animation->time, cues[i].follow);
                        }
                }
            }
        }
        if(c.chr.valid())audio::SetActor(c.chr.chr,game::MainPlayer(),c.def.model,c.def.audioStates,c.def.sourceGame);
        if (c.chr.valid() && c.def.ror2) c.ror2.Tick(dt, c.chr.chr, game::MainPlayer(), c.def, g.aiOff || g.animationTesting);
        else if (c.chr.valid() && c.def.minecraft) c.mc.Tick(dt, c.chr.chr, game::MainPlayer(), c.def, g.aiOff || g.animationTesting);
        else if (c.chr.valid() && c.def.valheim) c.vh.Tick(dt, c.chr.chr, game::MainPlayer(), c.def, g.aiOff || g.animationTesting, ValheimAllies(c.def));
        else if (c.chr.valid() && c.def.hd2) c.hd2.Tick(dt, c.chr.chr, game::MainPlayer(), c.def, g.aiOff || g.animationTesting);
        else if (c.chr.valid() && c.def.ai && c.def.mirrorDelay > 0 && g.boss.valid() && g.bossDef && g.bossDef->ai) {
            // mirror: replay each attack clip the leader starts, mirrorDelay seconds later, facing the player
            const auto lead = game::CurrentAnimation(g.boss.chr);
            const int id = lead ? lead->id : -1;
            const bool attack = std::any_of(g.bossDef->ai->attacks.begin(), g.bossDef->ai->attacks.end(), [id](const auto& a) { return a.second.animation == id; });
            if (id != c.mirrorSeen && attack) c.mirrorQueue.push_back({c.def.mirrorDelay, id});
            c.mirrorSeen = id;
            if (!c.mirrorQueue.empty() && !(g.aiOff || g.animationTesting) && (c.mirrorQueue.front().first -= dt) <= 0) {
                const int clip = c.mirrorQueue.front().second;
                c.mirrorQueue.pop_front();
                const auto it = std::find_if(c.def.animations.begin(), c.def.animations.end(), [clip](const auto& a) { return a.id == clip; });
                const auto pp = game::Position(game::MainPlayer()), cp = game::Position(c.chr.chr);
                if (pp && cp) game::SetYaw(c.chr.chr, std::atan2(-(pp->x - cp->x), -(pp->z - cp->z)));
                if (it != c.def.animations.end() && it->request >= 0) game::RequestAnimation(c.chr.chr, it->request);
            }
        }
        else if (c.chr.valid() && c.def.ai) c.controller.Tick(dt, c.chr.chr, game::MainPlayer(), c.def, g.aiOff || g.animationTesting || g.linkBusy);
        if (c.chr.valid() && c.def.invulnerable)
            if (const auto hp = game::Hp(c.chr.chr); hp && (*hp)[0] > 0 && (*hp)[0] < (*hp)[1]) game::SetHp(c.chr.chr, (*hp)[1]);
        if(c.chr.valid())audio::Tick(c.chr.chr,game::MainPlayer());
    }
    // POOPREIGN: world actors acquire a player locally instead of inheriting the
    // developer arena's unconditional target. Boss Lab itself stays unchanged.
    auto worldCancellations=poopreign::game::TakeCancellations();
    for(auto& tag:poopreign::invasions::TakeCancellations())worldCancellations.push_back(std::move(tag));
    for (const auto& tag : worldCancellations) {
        const auto matches = [&](const std::string& group) { return group == tag || group.starts_with(tag + ".") || group.starts_with(tag + "/"); };
        std::erase_if(g.worldQueue, [&](const State::WorldSpawn& s) { return matches(s.group); });
        for (auto& w : g.world) if (matches(w.group) && w.chr.valid()) {
            if (const auto at = game::Position(w.chr.chr)) game::SetPosition(w.chr.chr, {at->x,at->y-60.f,at->z});
            game::SetHp(w.chr.chr,0); w.sawDeath = true; w.handedOff = true; w.group = "cancelled." + w.group;
        }
        // An already-issued native creation cannot be recalled. Mark its group
        // so it is retired on completion, before its controller receives a tick.
        if (g.worldPending && matches(g.worldPending->group)) g.worldPending->group = "cancelled." + g.worldPending->group;
        if(tag.starts_with("invasion#"))std::erase_if(g.world,[&](State::WorldActor& w){
            if(!w.group.starts_with("cancelled.") || !matches(w.group.substr(10)))return false;
            w.tung.Reset();w.granny.Reset();
            if(w.chr.valid() && !game::chars::ReleaseDebugActor(w.chr))g.graveyard.push_back(w.chr);
            return true;
        });
    }
    for(const auto& order:poopreign::invasions::TakeSpawns()) {
        const auto it=std::find_if(g.bosses.begin(),g.bosses.end(),[&](const BossDef& d){return d.id==order.id;});
        if(it==g.bosses.end() || !it->playable()) {WorldSpawnFailed(order.group,"invasion actor is unavailable: "+order.id);continue;}
        g.worldQueue.push_back({*it,Vec3{order.at[0],order.at[1],order.at[2]},order.group,false,order.yaw});
        if(order.drop>0 && it->hd2)NoteHd2Drop(order.at[0],order.at[2],order.drop);
    }
    for (const auto& r : poopreign::game::TakeSpawns()) {
        const auto it = std::find_if(g.bosses.begin(), g.bosses.end(), [&](const BossDef& d) { return d.id == r.id; });
        if (it == g.bosses.end() || !it->playable()) {
            log::Warn("poopreign: {} is not a spawnable registry entry", r.id);
            WorldSpawnFailed(r.group,r.id + " is unavailable in the spawn registry"); continue;
        }
        g.worldQueue.push_back({*it, Vec3{r.x, r.y, r.z}, r.group});
    }
    for (auto& [_, group] : g.spells) group.active = false;
    const size_t worldCount = g.world.size();
    const auto localPlayer = game::MainPlayer();
    const auto localPlayerPos = game::Position(localPlayer);
    const auto localPlayerHp = game::Hp(localPlayer);
    // Co-op: every game steers the map's imported enemies itself, so all of them must aim at the same player: the nearest
    // one alive. (100 HP: the empty placeholder player of Limveld.) Bodies a game made for itself keep to its own player.
    std::vector<game::chars::Info> sessionPlayers;
    if (game::g_sharedSession || game::g_otherPlayers)
        for (const auto& c : game::chars::All()) if (c.player && c.hp > 0 && c.maxHp > 100) sessionPlayers.push_back(c);
    for (size_t i = 0; i < worldCount; ++i) {
        auto& w = g.world[i];
        if (!w.chr.valid()) {
            if (!w.nativeOwned && (!w.sawDeath || (!w.def.successorId.empty() && !w.handedOff)))
                WorldSpawnFailed(w.group,"actor unloaded without a completed death/phase handoff: " + w.def.id);
            continue;
        }
        if (w.nativeOwned) {
            if(game::NpcParam(w.chr.chr)!=w.def.npcParam)continue;
            const auto* binding=poopreign::native::Find(w.def.npcParam);
            if (!binding || !poopreign::native::CanDrive(*binding,w.chr.chr)) continue;
        }
        if (w.group.starts_with("cancelled.")) {
            if (!w.sawDeath) if (const auto at = game::Position(w.chr.chr)) game::SetPosition(w.chr.chr,{at->x,at->y-60.f,at->z});
            game::SetHp(w.chr.chr,0); w.sawDeath = true; continue;
        }
        const auto beforeHp = game::Hp(w.chr.chr);
        const auto beforePos = game::Position(w.chr.chr);
        auto worldPlayer = localPlayer;
        auto worldPlayerPos = localPlayerPos;
        auto worldPlayerHp = localPlayerHp;
        if (w.nativeOwned && beforePos && !sessionPlayers.empty()) {
            const auto away = [&](const game::chars::Info& c) { return std::hypot(c.pos.x - beforePos->x, c.pos.z - beforePos->z); };
            const auto& nearest = *std::min_element(sessionPlayers.begin(), sessionPlayers.end(), [&](const auto& x, const auto& y) { return away(x) < away(y); });
            worldPlayer = nearest.chr, worldPlayerPos = nearest.pos, worldPlayerHp = std::array<int32_t, 2>{nearest.hp, nearest.maxHp};
        }
        float range = poopreign::game::WorldAcquisitionRange();
        if (w.def.minecraft) range = std::min(range, w.def.minecraft->Num("follow_range", range));
        if (w.def.valheim) range = std::min(range, w.def.valheim->Num("ai", "viewRange", range));
        if (w.def.hd2) range = std::min(range, w.def.hd2->Num("ai", "sight", range));
        const float distance = beforePos && worldPlayerPos ?
            std::hypot(beforePos->x - worldPlayerPos->x, beforePos->z - worldPlayerPos->z) : 1e6f;
        const float height = beforePos && worldPlayerPos ? beforePos->y - worldPlayerPos->y : 1e6f;
        const auto* nativeBinding = w.nativeOwned ? poopreign::native::Find(w.def.npcParam) : nullptr;
        if(nativeBinding)range=std::min(range,nativeBinding->acquisitionRange);
        float facingDot=1.f;
        if(beforePos && worldPlayerPos && distance>.01f)
            if(const auto yaw=game::Yaw(w.chr.chr))
                facingDot=(-std::sin(*yaw)*(worldPlayerPos->x-beforePos->x)-std::cos(*yaw)*(worldPlayerPos->z-beforePos->z))/distance;
        const bool engaged = w.awareness.Update(dt, distance, height, beforeHp ? (*beforeHp)[0] : 0,
                                               range, w.group.starts_with("night#") || w.group.starts_with("nightlord_lab#") || w.group.starts_with("invasion#") || (nativeBinding && nativeBinding->night),
                                               facingDot, nativeBinding && nativeBinding->worldBoss);
        if(nativeBinding && (!w.awarenessReceipt || *w.awarenessReceipt!=engaged)) {
            const bool applied=engaged ? game::ApplySpEffect(w.chr.chr,poopreign::native::kWorldEngagedEffect) :
                                        game::RemoveSpEffect(w.chr.chr,poopreign::native::kWorldEngagedEffect);
            if(applied)w.awarenessReceipt=engaged;
        }
        if(w.engaged!=engaged)
            log::Info("poopreign: AI {} {} group={} distance={:.1f} height={:.1f} hp={} native={}",w.def.id,
                      engaged?"ENGAGED":"DISENGAGED",w.group,distance,height,beforeHp?(*beforeHp)[0]:-1,w.nativeOwned);
        w.engaged=engaged;
        if(w.nativeOwned && !w.nativeAnimationSeen && beforeHp && (*beforeHp)[0]>0) {
            const auto animation=game::CurrentAnimation(w.chr.chr);
            if(animation && animation->id>=0) {
                w.nativeAnimationSeen=true;
                log::Info("poopreign: native animation initialized registry={} group={} npc={} handle={:#x} animation={}; controller requests alone are not combat verification",
                          w.def.id,w.group,w.def.npcParam,w.chr.handle,animation->id);
            } else if(engaged && (w.nativeAnimationWait+=dt)>5.f && !w.nativeAnimationWarned) {
                w.nativeAnimationWarned=true;
                log::Warn("poopreign: native animation NOT initialized after 5 engaged seconds registry={} group={} npc={} handle={:#x}; inspect native spawn/backread lifecycle",
                          w.def.id,w.group,w.def.npcParam,w.chr.handle);
            }
        }
        const bool assembling=g.nightlordPreview.Assembling(w.group) || poopreign::invasions::Assembling(w.group);
        if(assembling && beforeHp && (*beforeHp)[0]>0) {
            const auto& layout=game::L();
            if(const auto flags=game::DebugFlags(w.chr.chr)) {
                const auto missing=(layout.flagNoActions|layout.flagNoMovement|layout.flagNoDamage)&~*flags;
                if(game::SetDebugFlags(w.chr.chr,missing,0))w.assemblyFlags|=missing;
            }
        } else if(w.assemblyFlags && game::SetDebugFlags(w.chr.chr,0,w.assemblyFlags))w.assemblyFlags=0;
        const bool paused = assembling || g.aiOff || !engaged || !worldPlayerHp || (*worldPlayerHp)[0]<=0;
        if (paused && !w.idleIssued && beforeHp && (*beforeHp)[0] > 0) {
            const int idle = w.def.ai ? w.def.ai->idle : w.def.ror2 ? w.def.ror2->idle :
                             w.def.minecraft ? w.def.minecraft->Clip("Idle") : w.def.valheim ? w.def.valheim->idle : w.def.hd2 ? w.def.hd2->idle :
                             w.def.tung ? w.def.tung->idle : w.def.granny ? w.def.granny->idle : -1;
            const auto animation = std::find_if(w.def.animations.begin(), w.def.animations.end(), [&](const AnimDef& a) { return a.id == idle; });
            if (animation != w.def.animations.end()) game::RequestAnimation(w.chr.chr, animation->request);
            w.idleIssued = true;
        }
        if (!paused) w.idleIssued = false;
        // Native-AI world actors need an engine pause as well. Clear only the
        // bits this gate set; never undo pre-existing flags or block a death.
        if (w.def.nativeAi) {
            const auto& layout = game::L();
            if (paused && beforeHp && (*beforeHp)[0] > 0) {
                if (const auto flags = game::DebugFlags(w.chr.chr)) {
                    const uint32_t missing = (layout.flagNoActions | layout.flagNoMovement) & ~*flags;
                    if (game::SetDebugFlags(w.chr.chr, missing, 0)) w.ownedPauseFlags |= missing;
                }
            } else if (w.ownedPauseFlags && game::SetDebugFlags(w.chr.chr, 0, w.ownedPauseFlags)) w.ownedPauseFlags = 0;
        }
        audio::SetActor(w.chr.chr,localPlayer,w.def.model,w.def.audioStates,w.def.sourceGame);
        if (w.def.ror2) w.ror2.Tick(dt, w.chr.chr, worldPlayer, w.def, paused);
        else if (w.def.minecraft) w.mc.Tick(dt, w.chr.chr, worldPlayer, w.def, paused);
        else if (w.def.valheim) w.vh.Tick(dt, w.chr.chr, worldPlayer, w.def, paused, ValheimAllies(w.def, &w.group));
        else if (w.def.hd2) w.hd2.Tick(dt, w.chr.chr, worldPlayer, w.def, paused);
        else if (w.def.tung) w.tung.Tick(dt, w.chr.chr, worldPlayer, w.def, paused);
        else if (w.def.granny) w.granny.Tick(dt, w.chr.chr, worldPlayer, w.def, paused);
        else if (w.def.ai) w.controller.Tick(dt, w.chr.chr, worldPlayer, w.def, paused);
        if (w.nativeOwned && w.def.tung && w.tung.TakeReplace()) {
            const bool marked = game::ApplySpEffect(w.chr.chr,poopreign::native::kTungHitEffect);
            log::Info("poopreign: Tung hit receipt {}; native events own the boss replacement",marked ? "applied" : "FAILED");
        }
        w.events.Tick(dt, w.chr.chr, w.def.sourceEvents, !paused, worldPlayer);
        if (!w.def.effectHelpers.empty() && beforeHp && (*beforeHp)[0] > 0 && !w.handedOff) {
            auto& group = g.spells[w.chr.handle];
            group.active = true;
            group.boss = w.chr;
            TickEffectHelpers(dt, group, w.def, !paused);
            std::erase_if(group.companions, [](const auto& c) { return !c.chr.valid(); });
            if (paused) group.helperQueue.clear();
        }
        audio::Tick(w.chr.chr,localPlayer);
        if (!w.nativeOwned && !w.handedOff && !w.def.successorId.empty()) TickDowned(dt, w.chr.chr, w.def, w.down, nullptr);
        const auto hp = game::Hp(w.chr.chr);
        if (hp && (*hp)[0] <= 0) w.sawDeath = true;
        if(w.nativeOwned && hp && (*hp)[0]<=0)w.deadFor+=dt;
        const auto pos = game::Position(w.chr.chr);
        if (pos && hp && (*hp)[0] > 0) w.lastPos = *pos;
        auto find = [&](const std::string& id) { return std::find_if(g.bosses.begin(), g.bosses.end(), [&](const BossDef& d) { return d.id == id; }); };
        // controller summons (Beetle Queen guards, Evoker vexes, Valheim SpawnAbility): same group, as Boss Lab caps them
        const size_t cap = w.def.minecraft ? 8 : 4;
        size_t mine = 0;
        for (const auto& o : g.world) mine += o.group == w.group && o.chr.valid() && &o != &w;
        if (w.def.valheim)
            for (const auto& [id, at] : w.vh.TakeSummons())
                if (const auto it = find(id); it != g.bosses.end() && mine++ < 16) g.worldQueue.push_back({*it, at, w.group, true});
        if (w.def.hd2)  // the bot drop a flare called in
            for (const auto& [id, at] : w.hd2.TakeSummons())
                if (const auto it = find(id); it != g.bosses.end() && mine++ < 16) g.worldQueue.push_back({*it, at, w.group, true});
        auto summons = w.def.ror2 ? w.ror2.TakeSummons() : w.def.minecraft ? w.mc.TakeSummons() : w.def.valheim || w.def.hd2 ? decltype(w.mc.TakeSummons()){} : w.controller.TakeSummons();
        for (const auto& [id, count] : summons)
            if (const auto it = find(id); it != g.bosses.end())
                for (int k = 0; k < count && mine < cap; ++k, ++mine) {
                    const float a = 6.2831853f * float(k + mine) / 5.0f, ring = w.def.minecraft ? w.def.minecraft->Num("summon_ring", 2) : 4.f;
                    g.worldQueue.push_back({*it, SummonPoint(*it, w.chr.chr, w.lastPos, ring, a), w.group, true});
                }
        // phase successor: after the death clip (+ the registry's delay) the next phase rises where this one fell;
        // a source HP-threshold phase replaces the living actor at once (it is retired out of sight)
        const bool phaseThreshold = hp && (*hp)[0] > 0 && PhaseThresholdReached(w.def, *hp);
        if (hp && ((*hp)[0] <= 0 || phaseThreshold) && !w.def.successorId.empty() && !w.handedOff &&
            (phaseThreshold || (w.deadFor += dt) >= (w.def.successorSkipDeath ? 0.f : 4.f) + w.def.successorDelay)) {
            w.handedOff = true;
            const float fraction = w.def.successorCarryHp && (*hp)[1] > 0 ? std::clamp(float((*hp)[0]) / float((*hp)[1]), .01f, 1.f) : 1.f;
            if (const auto it = find(w.def.successorId); it != g.bosses.end()) {
                g.worldQueue.push_front({*it, w.lastPos, w.group, true, game::Yaw(w.chr.chr), fraction, w.def.successorAnimation});
                g.worldQueue.front().phaseHandoff=true;
                if (w.down.critical && w.def.successorDowned) {
                    g.worldQueue.front().carryEffect = w.def.successorDowned->carryEffect;
                    g.worldQueue.front().carryRate = w.def.successorDowned->carryHpRate;
                }
            } else {log::Warn("poopreign: successor {} of {} is not in the registry", w.def.successorId, w.def.id);WorldSpawnFailed(w.group,"source successor missing: "+w.def.successorId);}
            if (phaseThreshold) {
                log::Info("poopreign: source phase hand-off {} -> {} at {}/{} HP", w.def.id, w.def.successorId, (*hp)[0], (*hp)[1]);
                if (const auto at = game::Position(w.chr.chr)) game::SetPosition(w.chr.chr, {at->x, at->y - 60.f, at->z});
                game::SetHp(w.chr.chr, 0);
                w.sawDeath = true;
            }
        }
    }
    DispatchSpellSpawns();
    std::erase_if(g.world, [](State::WorldActor& w) {
        if(w.group.starts_with("cancelled.invasion#")) {
            w.tung.Reset();w.granny.Reset();
            if(w.chr.valid()){game::SetHp(w.chr.chr,0);if(!game::chars::ReleaseDebugActor(w.chr))g.graveyard.push_back(w.chr);}
            return true;
        }
        const bool remove = !w.chr.valid() || (w.nativeOwned && game::NpcParam(w.chr.chr)!=w.def.npcParam);
        if (remove) { w.tung.Reset(); w.granny.Reset(); }
        return remove;
    });
    {
        // per actor for the encounter director: queued spawns and fallen phases with a successor still to come count as alive
        std::vector<poopreign::WorldActor> report;
        for (const auto& w : g.world) {
            poopreign::WorldActor a;
            a.group = w.group, a.id = w.def.id, a.maxHp = w.maxHp;
            if (const auto hp = game::Hp(w.chr.chr)) a.hp = std::max(0, (*hp)[0]), a.maxHp = (*hp)[1];
            a.pending = a.hp <= 0 && !w.def.successorId.empty() && !w.handedOff;
            a.pos[0] = w.lastPos.x, a.pos[1] = w.lastPos.y, a.pos[2] = w.lastPos.z;
            report.push_back(std::move(a));
        }
        auto queued = [&](const State::WorldSpawn& s) {
            poopreign::WorldActor a;
            a.group = s.group, a.id = s.def.id, a.pending = true;
            a.pos[0] = s.at.x, a.pos[1] = s.at.y, a.pos[2] = s.at.z;
            report.push_back(std::move(a));
        };
        for (const auto& s : g.worldQueue) queued(s);
        if (g.worldPending) queued(*g.worldPending);
        poopreign::game::ReportWorld(std::move(report));
        std::vector<poopreign::NightlordPreview::Body> invasionBodies;
        for(const auto& w:g.world)if(w.group.starts_with("invasion#"))
            if(const auto hp=game::Hp(w.chr.chr))invasionBodies.push_back({w.group,w.def.id,w.chr.chr,(*hp)[0],(*hp)[1],(*hp)[0]<=0 && !w.def.successorId.empty() && !w.handedOff,{w.lastPos.x,w.lastPos.y,w.lastPos.z}});
        const auto invasionQueued=[&](const State::WorldSpawn& s){
            if(s.group.starts_with("invasion#"))invasionBodies.push_back({s.group,s.def.id,0,0,0,true,{s.at.x,s.at.y,s.at.z}});
        };
        for(const auto& s:g.worldQueue)invasionQueued(s);
        if(g.worldPending)invasionQueued(*g.worldPending);
        int otherDebugActors=0;
        for(const auto& w:g.world)if(!w.nativeOwned && !w.group.starts_with("invasion#"))
            if(const auto hp=game::Hp(w.chr.chr);hp && (*hp)[0]>0)++otherDebugActors;
        for(const auto& q:g.worldQueue)if(!q.group.starts_with("invasion#"))++otherDebugActors;
        if(g.worldPending && !g.worldPending->group.starts_with("invasion#"))++otherDebugActors;
        poopreign::invasions::ReportWorld(std::move(invasionBodies),otherDebugActors);
    }
    TickFinaleGuard(dt);
    TickFinale(dt);
    if(g.nightlordCancelPending) {
        g.nightlordCancelPending=false;
        const auto reason=g.nightlordPreview.Status();StopNightlordTest();Say(reason);
    }
    if(!g.nightlordPreview.Running())poopreign::coop::SetPuppets({});
    if(g.nightlordPreview.Running()) {
        std::vector<poopreign::NightlordPreview::Body> bodies;
        const auto dropped=[&](const State::WorldActor& w){const auto& d=g.finale.dropped;return !d.empty() && std::find(d.begin(),d.end(),game::Handle(w.chr.chr))!=d.end();};
        for(const auto& w:g.world)if(w.group.starts_with(g.nightlordPreview.Tag()+".")) {
            if(dropped(w)){bodies.push_back({w.group,w.def.id,w.chr.chr,0,std::max(1,w.maxHp),false,{w.lastPos.x,w.lastPos.y,w.lastPos.z}});continue;}
            if(const auto hp=game::Hp(w.chr.chr))bodies.push_back({w.group,w.def.id,w.chr.chr,(*hp)[0],(*hp)[1],(*hp)[0]<=0 && !w.def.successorId.empty() && !w.handedOff,{w.lastPos.x,w.lastPos.y,w.lastPos.z}});
        }
        const auto queued=[&](const State::WorldSpawn& s){bodies.push_back({s.group,s.def.id,0,0,0,true,{s.at.x,s.at.y,s.at.z}});};
        for(const auto& s:g.worldQueue)queued(s);
        if(g.worldPending)queued(*g.worldPending);
        if(poopreign::coop::Enabled()) {
            std::vector<poopreign::coop::Puppet> puppets;
            // the n-th body of its kind stays the n-th when an earlier one leaves; seed and loop: a late hit never reaches the next fight
            static std::map<std::pair<std::string,std::string>,std::vector<uint64_t>> order;
            static std::string fight;
            if(fight!=g.nightlordPreview.Tag())order.clear(),fight=g.nightlordPreview.Tag();
            const auto run=poopreign::loop::Snapshot();
            for(const auto& b:bodies)if(b.key) {
                auto& seen=order[{b.group,b.id}];
                const auto handle=game::Handle(b.key);
                auto at=std::find(seen.begin(),seen.end(),handle);
                if(at==seen.end())at=seen.insert(seen.end(),handle);
                puppets.push_back({b.key,poopreign::coop::PuppetKey(b.group,b.id,int(at-seen.begin()),run.seed+uint64_t(run.loop)),b.hp});
            }
            poopreign::coop::SetPuppets(std::move(puppets));
        }
        g.nightlordPreview.Tick(dt,bodies);
        for(const auto& group:g.nightlordPreview.TakeRetirements()) {
            std::erase_if(g.world,[&](State::WorldActor& w){
                if(w.group!=group)return false;
                w.tung.Reset();w.granny.Reset();
                // Optional source helpers (e.g. End Crystals) leave with the
                // completed family. ReleaseDebugActor only accepts dead actors.
                if(w.chr.valid())game::SetHp(w.chr.chr,0);
                if(!w.chr.valid() || game::chars::ReleaseDebugActor(w.chr))return true;
                if(dropped(w) || g.finale.stage==FinaleStage::Crowd){g.graveyard.push_back(w.chr);return true;}
                WorldSpawnFailed(group,"completed actor could not release its debug slot");return false;
            });
        }
        for(const auto& order:g.nightlordPreview.TakeSpawns()) {
            const auto def=std::find_if(g.bosses.begin(),g.bosses.end(),[&](const BossDef& b){return b.id==order.id;});
            if(def==g.bosses.end() || !def->playable()) {WorldSpawnFailed(order.group,"Nightlord test actor unavailable: "+order.id);break;}
            g.worldQueue.push_back({*def,{order.at[0],order.at[1],order.at[2]},order.group});
        }
    }
    std::erase_if(g.companions, [](const State::Companion& c) {
        if (c.chr.valid()) return false;
        if (!c.def.healthBarName.empty()) g.goneCompanionMaxHp += c.maxHp;  // End Crystals are not on the bar
        return true;
    });
    if (g.boss.chr && !g.boss.valid()) {  // unloaded / freed by the game
        Say("boss character is gone (unloaded)");
        g.boss.reset();
    }
    // keep despawned bosses dead and out of sight
    std::erase_if(g.graveyard, [](const game::Tracked& t) {
        if (!t.valid()) return true;
        game::SetHp(t.chr, 0);
        return game::chars::ReleaseDebugActor(t);
    });
    if (const uintptr_t p = game::MainPlayer())
        if (const auto hp = game::Hp(p)) {
            if (g.lastPlayerHp >= 0 && (*hp)[0] < g.lastPlayerHp && g.boss.valid())
                log::Info("combat: player took {} damage ({} -> {})", g.lastPlayerHp - (*hp)[0], g.lastPlayerHp, (*hp)[0]);
            g.lastPlayerHp = (*hp)[0];
        }
    if (g.boss.valid())
        if (const auto hp = game::Hp(g.boss.chr)) {
            // Instant-kill guard: a big imported boss losing (nearly) all of its HP in one frame was never the player
            // (Vagrant / Mithrix were killed by the engine the moment their first attack started). F6 is exempt.
            if (g.lastBossHp > 0 && (*hp)[0] <= 0 && (*hp)[1] >= 3000 && g.lastBossHp >= (*hp)[1] * 9 / 10 && !g.killRequested && !callins::Running()) {
                log::Warn("lab: {} lost {} HP in one frame - not a player hit; restored", g.bossDef ? g.bossDef->displayName : "boss", g.lastBossHp);
                game::SetHp(g.boss.chr, g.lastBossHp);
            } else if (g.lastBossHp >= 0 && (*hp)[0] < g.lastBossHp)
                log::Info("combat: {} took {} damage ({} -> {}){}", g.bossDef ? g.bossDef->displayName : "boss", g.lastBossHp - (*hp)[0],
                          g.lastBossHp, (*hp)[0], (*hp)[0] <= 0 ? " - DEFEATED" : "");
            if (const auto now = game::Hp(g.boss.chr)) g.lastBossHp = (*now)[0];
            g.killRequested = false;
        }
    // Source critical window (BossDef::Downed): hold the death hand-off while the collapsed body can be critted.
    if (g.boss.valid() && g.bossDef && !g.bossDef->successorId.empty() && !g.pending && !g.successorTimer) {
        const bool wasFinished = g.down.finished;
        TickDowned(dt, g.boss.chr, *g.bossDef, g.down, &g.killRequested);
        if (g.down.finished && !wasFinished && g.down.critical && g.bossDef->successorDowned) {
            g.successorCarryEffect = g.bossDef->successorDowned->carryEffect;
            g.successorCarryRate = g.bossDef->successorDowned->carryHpRate;
        }
    }
    // Phase successor: wait for the death clip (+delay), then replace the fallen actor where it lies. A source
    // HP-threshold phase (ER EMEVD) replaces the living actor as soon as its HP ratio reaches the source value.
    if (g.boss.valid() && g.bossDef && !g.bossDef->successorId.empty() && !g.pending)
        if (const auto hp = game::Hp(g.boss.chr); hp && ((*hp)[0] <= 0 || g.successorTimer || PhaseThresholdReached(*g.bossDef, *hp))) {
            if (!g.successorTimer && (*hp)[0] > 0) {
                g.successorTimer = g.bossDef->successorDelay;
                g.successorAt = game::Position(g.boss.chr);
                g.successorYaw = game::Yaw(g.boss.chr);
                g.successorHpFraction = g.bossDef->successorCarryHp ? std::clamp(float((*hp)[0]) / float((*hp)[1]), .01f, 1.f) : 1.f;
                g.successorAnimation = g.bossDef->successorAnimation;
                log::Info("lab: source phase hand-off {} -> {} at {}/{} HP", g.bossDef->id, g.bossDef->successorId, (*hp)[0], (*hp)[1]);
                Say(std::format("{}: next phase", g.bossDef->displayName));
            }
            // Count from the start of the death clip: a lethal paired critical receiver plays first.
            const auto cur = game::CurrentAnimation(g.boss.chr);
            const int deathClip = g.bossDef->ror2 ? g.bossDef->ror2->death : g.bossDef->minecraft ? g.bossDef->minecraft->death : g.bossDef->valheim ? g.bossDef->valheim->death : g.bossDef->hd2 ? g.bossDef->hd2->death : g.bossDef->ai ? g.bossDef->ai->death : -1;
            const bool dying = g.bossDef->successorSkipDeath || (cur && cur->id == deathClip);
            if (!g.successorTimer && (dying || (g.successorWait += dt) > 12.0f)) {
                float death = 3.0f;
                for (const auto& a : g.bossDef->animations) if (a.id == deathClip) death = a.duration;
                g.successorWait = 0;
                g.successorTimer = (g.bossDef->successorSkipDeath ? 0.f : death) + g.bossDef->successorDelay;
                g.successorAt = game::Position(g.boss.chr);
                g.successorYaw = game::Yaw(g.boss.chr);
                g.successorHpFraction = 1.0f;  // a death hand-off never shares a depleted pool
                g.successorAnimation = g.bossDef->successorAnimation;
                Say(std::format("{} falls...", g.bossDef->displayName));
            } else if (g.successorTimer && (*g.successorTimer -= dt) <= 0) {
                const auto it = std::find_if(g.bosses.begin(), g.bosses.end(), [&](const BossDef& d) { return d.id == g.bossDef->successorId; });
                const Vec3 at = g.successorAt.value_or(SpawnPoint(*g.bossDef));
                if (it == g.bosses.end()) {
                    Say("successor " + g.bossDef->successorId + " is not in the registry");
                    g.successorTimer.reset();
    g.successorWait = 0;
                    g.bossDef->successorId.clear();
                } else {
                    BossDef next = *it;
                    Despawn("next phase");
                    game::SpawnRequest r{next.model, next.npcParam, next.thinkParam, next.charaInitParam, at};
                    std::string why2;
                    if (g.spawner.request(r, &why2)) { g.pending = next; g.successorSpawning = true; }
                    else Say("successor spawn failed: " + why2);
                }
            }
        }
    TickAnimTrace(dt);
    TickDuo(dt);
    if (g.reinforceLeft > 0 && g.bossDef && g.bossDef->reinforcements && !g.aiOff &&
        (g.reinforceTimer -= dt) <= 0 && !g.companionPending && g.companionQueue.empty()) {
        const auto& r = *g.bossDef->reinforcements;
        BossDef copy = *g.bossDef;
        copy.reinforcements.reset();
        copy.companions.clear();
        const Vec3 origin = SpawnPoint(*g.bossDef);
        const float angle = 2.399963f * float(r.count - g.reinforceLeft + 1);  // golden-angle spread: never the same spot
        g.companionQueue.push_back({copy, Vec3{origin.x + r.radius * std::cos(angle), origin.y, origin.z + r.radius * std::sin(angle)}});
        g.reinforceClip = r.clip;
        g.reinforceTimer = r.every;
        --g.reinforceLeft;
        log::Info("lab: reinforcement {} of {}: another {} arrives", r.count - g.reinforceLeft, r.count, copy.id);
    }
    if (g.boss.valid() && g.bossDef) {
        audio::SetActor(g.boss.chr,game::MainPlayer(),g.bossDef->model,g.bossDef->audioStates,g.bossDef->sourceGame);
        audio::Tick(g.boss.chr,game::MainPlayer());
        TickLinked(dt);
        const bool paused = g.aiOff || g.animationTesting || g.linkBusy;
        g.events.Tick(dt, g.boss.chr, g.bossDef->sourceEvents, !paused, game::MainPlayer());
        if (!paused && g.bossDef) TickEffectHelpers(dt, g, *g.bossDef);
        if (g.bossDef->ror2) g.ror2.Tick(dt, g.boss.chr, game::MainPlayer(), *g.bossDef, paused);
        else if (g.bossDef->minecraft) {
            std::vector<McController::Vec> crystals;  // the Ender Dragon's living end crystals (healing, landing odds)
            for (const auto& c : g.companions)
                if (c.chr.valid() && c.def.minecraft && c.def.minecraft->mob == "end_crystal")
                    if (const auto hp = game::Hp(c.chr.chr); hp && (*hp)[0] > 0)
                        if (const auto p = game::Position(c.chr.chr)) crystals.push_back({p->x, p->y, p->z});
            g.mc.SetCrystals(std::move(crystals));
            g.mc.Tick(dt, g.boss.chr, game::MainPlayer(), *g.bossDef, paused);
        }
        else if (g.bossDef->valheim) g.vh.Tick(dt, g.boss.chr, game::MainPlayer(), *g.bossDef, paused, ValheimAllies(*g.bossDef));
        else if (g.bossDef->hd2) g.hd2.Tick(dt, g.boss.chr, game::MainPlayer(), *g.bossDef, paused);
        else if (g.bossDef->granny) g.granny.Tick(dt, g.boss.chr, game::MainPlayer(), *g.bossDef, paused);
        else if (g.bossDef->tung) {
            g.tung.Tick(dt, g.boss.chr, game::MainPlayer(), *g.bossDef, paused);
            if (const auto r = g.tung.TakeReplace()) g.tungSwap = r;  // handled at the next tick (Despawn resets bossDef)
        }
        else g.controller.Tick(dt, g.boss.chr, game::MainPlayer(), *g.bossDef, paused);
        if (g.bossDef->hd2)  // the bot drop a flare called in: each reinforcement at its own spot
            for (const auto& [id, at] : g.hd2.TakeSummons()) {
                const auto it = std::find_if(g.bosses.begin(), g.bosses.end(), [&](const BossDef& d) { return d.id == id; });
                if (it == g.bosses.end()) { Say("summon " + id + " is not in the registry"); continue; }
                if (g.companions.size() + g.companionQueue.size() < 16) g.companionQueue.push_back({*it, at});
            }
        if (g.bossDef->valheim)  // SpawnAbility: each summon at its own spot (round the player / where a projectile landed)
            for (const auto& [id, at] : g.vh.TakeSummons()) {
                const auto it = std::find_if(g.bosses.begin(), g.bosses.end(), [&](const BossDef& d) { return d.id == id; });
                if (it == g.bosses.end()) { Say("summon " + id + " is not in the registry"); continue; }
                if (g.companions.size() + g.companionQueue.size() < 16) g.companionQueue.push_back({*it, at});
            }
        auto summons = g.bossDef->ror2 ? g.ror2.TakeSummons() : g.bossDef->minecraft ? g.mc.TakeSummons() : g.bossDef->valheim || g.bossDef->hd2 ? decltype(g.mc.TakeSummons()){} : g.controller.TakeSummons();
        // attack-effect summons (Beetle Queen, Evoker vexes): registry companions around the boss, at most 4 alive
        // (Minecraft: 8, the evoker's vex cap; beside it, as EvokerSummonSpellGoal's +-2 blocks)
        const size_t cap = g.bossDef->minecraft ? 8 : 4;
        const float ring = g.bossDef->minecraft ? g.bossDef->minecraft->Num("summon_ring", 2) : 4.f;
        for (const auto& [id, count] : summons) {
            const auto it = std::find_if(g.bosses.begin(), g.bosses.end(), [&](const BossDef& d) { return d.id == id; });
            const auto bp = game::Position(g.boss.chr);
            if (it == g.bosses.end() || !bp) { Say("summon " + id + " is not in the registry"); continue; }
            for (int k = 0; k < count && g.companions.size() + g.companionQueue.size() < cap; ++k) {
                const float a = 6.2831853f * float(k + g.companions.size()) / 5.0f;
                g.companionQueue.push_back({*it, SummonPoint(*it, g.boss.chr, *bp, ring, a)});  // dropped from above, as SpawnPoint: a ring point on rising ground spawned inside it (owner 2026-12-08: Pontiff's phantom in the ground)
            }
        }
    }
    std::vector<audio::MusicCandidate> music;
    const auto musicPlayer=game::MainPlayer();
    const auto musicHp=game::Hp(musicPlayer);
    const auto musicPos=game::Position(musicPlayer);
    if(musicHp && (*musicHp)[0]>0 && musicPos) {
        for(const auto& w:g.world) {
            if(!w.chr.valid() || (w.def.kind!="boss" && w.def.kind!="miniboss"))continue;
            const auto hp=game::Hp(w.chr.chr);
            const auto at=game::Position(w.chr.chr);
            if(!hp || !at)continue;
            const auto* b=w.nativeOwned?poopreign::native::Find(w.def.npcParam):nullptr;
            const bool pending=b && b->nextPhaseDelay>=0 && (*hp)[0]<=0 && w.deadFor<=b->nextPhaseDelay+3;
            const float distance=std::hypot(at->x-musicPos->x,at->y-musicPos->y,at->z-musicPos->z);
            music.push_back({w.def.id,w.group,distance,w.engaged || pending,(*hp)[0]>0,pending,b && b->night?100:10,
                             float((*hp)[0])/float(std::max(1,(*hp)[1])),w.chr.chr});
        }
        if(g.boss.valid() && g.bossDef && (g.bossDef->kind=="boss" || g.bossDef->kind=="miniboss"))
            if(const auto hp=game::Hp(g.boss.chr);hp && (*hp)[0]>0)
                if(const auto at=game::Position(g.boss.chr))
                    music.push_back({g.bossDef->id,"lab",std::hypot(at->x-musicPos->x,at->y-musicPos->y,at->z-musicPos->z),!g.aiOff,true,false,20,
                                     float((*hp)[0])/float(std::max(1,(*hp)[1])),g.boss.chr});
    }
    audio::UpdateEncounterMusic(dt,music);
    vfx::Tick(dt, g.boss.valid() ? g.boss.chr : 0, game::MainPlayer());
    if (g.dummyProbe.left > 0 && g.boss.valid() && g.bossDef && g.bossDef->ror2) {
        g.dummyProbe.left -= dt;
        if ((g.dummyProbe.next -= dt) <= 0) {
            g.dummyProbe.next = .2f;
            if (const auto at = vfx::DummyPosition(g.boss.chr, g.dummyProbe.dummy))
                ror2fx::Spawn(g.bossDef->ror2->fxKey, g.dummyProbe.effect, *at, game::Yaw(g.boss.chr).value_or(0.f), 0, .5f);
        }
    }
    if (const auto pp = game::Position(game::MainPlayer())) ror2fx::SetGround(pp->y);  // effect lights glow on the floor
    ror2fx::Tick(dt);  // RoR2 effects on RoR2's own particle system
    mc_fx::Tick(dt);
    if (g.invincible)
        if (const uintptr_t p = game::MainPlayer())
            if (const auto hp = game::Hp(p); hp && (*hp)[0] < (*hp)[1]) {
                // the damage an attack dealt before the refill: hits stay verifiable in invincible test runs
                log::Info("lab: player took {} (invincible refill)", (*hp)[1] - (*hp)[0]);
                game::SetHp(p, (*hp)[1]);
            }
    Publish();
}

// Invasions of the endless run: a clear warning band when one starts, and under it who is still alive.
static void DrawInvasions(const poopreign::invasions::View& v) {
    const ImVec2 screen = ImGui::GetIO().DisplaySize;
    const float k = screen.y / 1080.f;
    auto* draw = ImGui::GetForegroundDrawList();
    ImFont* font = static_cast<ImFont*>(platform::overlay::BossFont());
    if (!font) font = ImGui::GetFont();
    const auto centred = [&](const std::string& text, float y, float size, ImU32 colour, int alpha) {
        const float w = font->CalcTextSizeA(size, 10000, 0, text.c_str()).x;
        draw->AddText(font, size, {(screen.x - w) * .5f + 2 * k, y + 2 * k}, IM_COL32(0, 0, 0, alpha), text.c_str());
        draw->AddText(font, size, {(screen.x - w) * .5f, y}, colour, text.c_str());
    };
    if (!v.title.empty() && v.noticeLeft > 0) {
        const int a = int(255 * std::clamp(v.noticeLeft / .6f, 0.f, 1.f));
        const float y = screen.y * .2f, h = (v.notice.empty() ? 74 : 112) * k;
        const ImU32 mid = IM_COL32(v.warning ? 60 : 12, 6, 6, a * 7 / 10), edge = IM_COL32(0, 0, 0, 0);
        draw->AddRectFilledMultiColor({0, y}, {screen.x * .5f, y + h}, edge, mid, mid, edge);
        draw->AddRectFilledMultiColor({screen.x * .5f, y}, {screen.x, y + h}, mid, edge, edge, mid);
        const bool blink = v.warning && std::fmod(v.noticeLeft, 1.f) < .35f;
        centred(v.title, y + 14 * k, 46 * k, v.warning ? IM_COL32(blink ? 255 : 226, blink ? 120 : 62, blink ? 96 : 44, a) : IM_COL32(226, 200, 130, a), a);
        if (!v.notice.empty()) centred(v.notice, y + 68 * k, 26 * k, IM_COL32(220, 214, 204, a), a);
    }
    float y = 26 * k;
    for (const auto& b : v.bars) {
        const float w = 300 * k, x = (screen.x - w) * .5f, part = b.total > 0 ? float(b.alive) / float(b.total) : 0;
        centred(std::format("{}   {} / {}", b.name, b.alive, b.total), y, 21 * k, IM_COL32(222, 212, 196, 235), 220);
        draw->AddRectFilled({x, y + 25 * k}, {x + w, y + 30 * k}, IM_COL32(14, 12, 11, 210));
        draw->AddRectFilled({x, y + 25 * k}, {x + w * part, y + 30 * k}, IM_COL32(176, 44, 30, 240));
        y += 40 * k;
    }
}

void Draw() {
    // TUNG's death screen goes over everything, the HUD and the menu included: drawn on every way out of Draw (the
    // menu-closed path returns early)
    struct LastOnTop { ~LastOnTop() { tung_screen::Draw(); } } lastOnTop;
    Snapshot s;
    {
        std::lock_guard lock(g_snapMutex);
        s = g_snap;
    }
    ImGuiIO& io = ImGui::GetIO();
    ror2fx::Draw();  // world pass: Cloud Remap particles (drawn before the ImGui layers)
    vfx::Draw();  // RoR2 effects under the HUD
    mc_fx::Draw();  // Minecraft particles
    gunner::Draw();
    callins::Draw();
    mhw_weapon::Draw();  // MHW Great Sword: button guide + sword effects
    hollow_knight::Draw();
    terraria::Draw();
    // DS2 fights use the native gauge artwork; developer numbers remain in the F1 panel.
    const bool labBar = s.testMode && !g_photo && !s.arena2dBusy && !s.nightlordRunning && !s.bossName.empty() && s.bossMaxHp > 0;
    if (labBar && s.nightreignBossBar)
        boss_hud::Draw({s.bossEncounter, s.bossName, s.bossHp, s.bossMaxHp});
    else boss_hud::Reset();
    {
        std::optional<game::Camera> cam;
        const auto lying = poopreign::items::Lie(cam);
        if (cam && !lying.empty()) {
            constexpr nw_fx::Col tints[]{{.55f, .68f, .75f}, {.12f, .85f, .42f}, {1.1f, .45f, .07f}, {.95f, .16f, .38f}};
            nw_fx::Scene fx(*cam, io.DisplaySize.x, io.DisplaySize.y);
            for (const auto& l : lying) fx.Vial(l.pos, l.age, tints[std::clamp(l.tier, 0, 3)]);
            fx.Submit();
        }
    }
    poopreign::items::Draw(static_cast<ImFont*>(platform::overlay::BossFont()),
        platform::overlay::GetTexture((fs::path(g.root) / "mod/menu/bosslab/items.etdi").wstring()).id);
    // Existing developer preview for the other rosters.
    if (!s.nightreignBossBar && s.testMode && !g_photo && !s.arena2dBusy && !s.nightlordRunning && (s.bossMaxHp > 0 || s.bossState == "spawning")) {
        const float w = io.DisplaySize.x * 0.5f, x = (io.DisplaySize.x - w) * 0.5f, y = io.DisplaySize.y * 0.86f;
        ImDrawList* dl = ImGui::GetForegroundDrawList();
        dl->AddText(ImVec2(x, y - 22), IM_COL32(235, 225, 200, 255), s.bossName.c_str());
        dl->AddRectFilled(ImVec2(x, y), ImVec2(x + w, y + 10), IM_COL32(20, 15, 10, 220));
        const float f = s.bossMaxHp > 0 ? std::clamp(static_cast<float>(s.bossHp) / static_cast<float>(s.bossMaxHp), 0.0f, 1.0f) : 0.0f;
        dl->AddRectFilled(ImVec2(x + 1, y + 1), ImVec2(x + 1 + (w - 2) * f, y + 9), IM_COL32(170, 20, 15, 255));
        dl->AddRect(ImVec2(x, y), ImVec2(x + w, y + 10), IM_COL32(150, 130, 90, 255));
        const std::string t = s.bossState == "spawning" ? "spawning..." : std::format("{} / {}{}", s.bossHp, s.bossMaxHp, s.bossAlive ? "" : "  DEFEATED");
        dl->AddText(ImVec2(x + w - ImGui::CalcTextSize(t.c_str()).x, y - 22), IM_COL32(235, 225, 200, 255), t.c_str());
    }
    if((s.testMode || s.finale) && !s.arena2dBusy && s.nightlordBar) {
        const auto& bar=*s.nightlordBar;
        // a real fight: above the Nightlord's own bar, in the game's boss lettering
        const float w=io.DisplaySize.x*.5f,x=(io.DisplaySize.x-w)*.5f,y=io.DisplaySize.y*(s.finale?.775f:.86f);
        auto* dl=ImGui::GetForegroundDrawList();
        if(s.finale) {
            ImFont* font=static_cast<ImFont*>(platform::overlay::BossFont());
            if(!font)font=ImGui::GetFont();
            const float size=26*io.DisplaySize.y/1080;
            dl->AddText(font,size,{x+2,y-size*1.25f+2},IM_COL32(0,0,0,220),bar.name.c_str());
            dl->AddText(font,size,{x,y-size*1.25f},IM_COL32(235,225,200,255),bar.name.c_str());
        } else dl->AddText({x,y-22},IM_COL32(235,225,200,255),bar.name.c_str());
        dl->AddRectFilled({x,y},{x+w,y+10},IM_COL32(20,15,10,220));
        const float fraction=bar.maxHp>0?std::clamp(float(bar.hp)/float(bar.maxHp),0.f,1.f):0.f;
        dl->AddRectFilled({x+1,y+1},{x+1+(w-2)*fraction,y+9},IM_COL32(170,20,15,255));
        dl->AddRect({x,y},{x+w,y+10},IM_COL32(150,130,90,255));
    }
    if (s.testMode && !g_photo && !s.arena2dBusy && !s.animLine.empty())
        ImGui::GetForegroundDrawList()->AddText(ImVec2(16, 36), IM_COL32(140, 220, 240, 230),
                                                (s.animLine + "   [Home/End select  Insert play  Delete loop]").c_str());
    title_logo::Draw(g.root);
    if (codex_menu::IsOpen()) { codex_menu::Draw(); return; }
    codex_menu::Draw();
    const auto pr = poopreign::game::Snapshot();
    const auto invasion=poopreign::invasions::Snapshot();
    if(!s.coopLine.empty() && !s.arena2dBusy)
        ImGui::GetForegroundDrawList()->AddText({16,16},s.coopLinked?IM_COL32(130,230,140,235):IM_COL32(230,190,110,235),s.coopLine.c_str());
    if(s.finaleLeft>0 && !s.arena2dBusy) {
        poopreign::invasions::View band;
        band.title=s.finaleTitle;band.notice=s.finaleNotice;band.noticeLeft=s.finaleLeft;band.warning=s.finale;
        DrawInvasions(band);
    }
    if(invasion.endless) {if(!s.arena2dBusy)DrawInvasions(invasion);}
    else if(!s.arena2dBusy && !invasion.notice.empty()) {
        const auto size=ImGui::CalcTextSize(invasion.notice.c_str());
        ImGui::GetForegroundDrawList()->AddText({(io.DisplaySize.x-size.x)*.5f,io.DisplaySize.y*.22f},IM_COL32(240,210,120,255),invasion.notice.c_str());
    }
    if(invasion.active && invasion.bar && !s.arena2dBusy) {
        const auto& bar=*invasion.bar;
        const float w=io.DisplaySize.x*.5f,x=(io.DisplaySize.x-w)*.5f,y=io.DisplaySize.y*.86f;
        auto* draw=ImGui::GetForegroundDrawList();
        draw->AddText({x,y-22},IM_COL32(235,225,200,255),bar.name.c_str());
        draw->AddRectFilled({x,y},{x+w,y+10},IM_COL32(20,15,10,220));
        const float fraction=bar.maxHp>0?std::clamp(float(bar.hp)/float(bar.maxHp),0.f,1.f):0;
        draw->AddRectFilled({x+1,y+1},{x+1+(w-2)*fraction,y+9},IM_COL32(170,20,15,255));
        draw->AddRect({x,y},{x+w,y+10},IM_COL32(150,130,90,255));
    }
    // Expedition health bars are native EMEVD HUD registrations. Boss Lab's
    // separate developer preview above is only visible in explicit test mode.
    if (pr.decisionPending) {  // the Nightlord has fallen: the loop decision waits on the host (F1 -> CONTINUE / CONCLUDE)
        const char* line = "POOPREIGN - the Nightlord has fallen.  F1: CONTINUE (next loop, harder) or CONCLUDE (end the run)";
        const ImVec2 size = ImGui::CalcTextSize(line);
        ImGui::GetForegroundDrawList()->AddText(ImVec2((io.DisplaySize.x - size.x) * .5f, io.DisplaySize.y * .2f), IM_COL32(240, 210, 120, 255), line);
    }
    if (pr.endless && !s.arena2dBusy) {  // endless run: loop number and clock, large announcements
        auto* draw = ImGui::GetForegroundDrawList();
        if (!pr.clockLine.empty()) {
            ImFont* serif = static_cast<ImFont*>(platform::overlay::BossFont());
            if (!serif) serif = ImGui::GetFont();
            const float k = io.DisplaySize.y / 1080.f, h = 23 * k;
            const ImVec2 at(io.DisplaySize.x - serif->CalcTextSizeA(h, 10000, 0, pr.clockLine.c_str()).x - 34 * k, 18 * k);
            draw->AddText(serif, h, ImVec2(at.x + k, at.y + k), IM_COL32(0, 0, 0, 210), pr.clockLine.c_str());
            draw->AddText(serif, h, at, IM_COL32(230, 210, 140, 235), pr.clockLine.c_str());
        }
        if (!pr.notice.empty()) {
            ImFont* serif = static_cast<ImFont*>(platform::overlay::BossFont());
            if (!serif) serif = ImGui::GetFont();
            const float k = io.DisplaySize.y / 1080.f, size = 38 * k;
            const ImVec2 at((io.DisplaySize.x - serif->CalcTextSizeA(size, FLT_MAX, 0, pr.notice.c_str()).x) * .5f, io.DisplaySize.y * .16f);
            draw->AddText(serif, size, ImVec2(at.x + 2 * k, at.y + 2 * k), IM_COL32(0, 0, 0, 220), pr.notice.c_str());
            draw->AddText(serif, size, at, IM_COL32(240, 210, 120, 255), pr.notice.c_str());
        }
    }
    if (!s.menuOpen) {
        if (s.testMode && !s.arena2dBusy && !g_photo) {
            ImGui::GetForegroundDrawList()->AddText(ImVec2(16, 16), IM_COL32(230, 210, 140, 220),
                                                    "Boss Lab (dev): F1 menu  F2 spawn  F3 despawn  F4 reset fight  F5 heal  F6 kill  F7 reset player  F8 invincible  F9 AI");
        }
        return;
    }
    ImGui::SetNextWindowPos(ImVec2(30, 60), ImGuiCond_FirstUseEver);
    ImGui::SetNextWindowSize(ImVec2(860, 700), ImGuiCond_FirstUseEver);
    ImGui::Begin("POOPREIGN");
    if (ImGui::CollapsingHeader("POOPREIGN run", ImGuiTreeNodeFlags_DefaultOpen)) {
        using PC = poopreign::game::Command;
        ImGui::TextColored(pr.applied ? ImVec4(0.5f, 1, 0.5f, 1) : ImVec4(1, 0.8f, 0.3f, 1), "Loop %d  |  %s  |  %s", pr.loop, pr.phase.c_str(),
                           pr.applied ? "plan applied to the expedition tables" : pr.paramsReady ? "plan NOT applied" : "waiting for the game's tables");
        ImGui::TextWrapped("%s", pr.status.c_str());
        ImGui::Text("Nightlord: %s", pr.nightlord.c_str());
        ImGui::Text("Night 1: %s   |   Night 2: %s", pr.night1.c_str(), pr.night2.c_str());
        const auto forceMenu = [&](const char* label, const auto& choices, const std::string& selected, PC command) {
            if (ImGui::BeginCombo(label,selected.empty()?"Random (weighted)":selected.c_str())) {
                if (ImGui::Selectable("Random (weighted)",selected.empty())) poopreign::game::Push(command);
                for (const auto& [id,name] : choices)
                    if (ImGui::Selectable(name.c_str(),selected == id)) poopreign::game::Push(command,id);
                ImGui::EndCombo();
            }
        };
        ImGui::BeginDisabled(pr.nativePackage);
        forceMenu("Force Night 1",pr.eligibleNight1,pr.forcedNight1,PC::ForceNight1);
        forceMenu("Force Night 2",pr.eligibleNight2,pr.forcedNight2,PC::ForceNight2);
        ImGui::EndDisabled();
        if (pr.nativePackage) ImGui::TextWrapped("Native encounter picks are installed before map creation. Change forced_night1/2 in config.json and prepare the package with the game closed.");
        ImGui::Text("Native active encounters: %d", pr.encountersActive);
        if (pr.decisionPending) {
            if (ImGui::Button("CONTINUE (next loop)")) poopreign::game::Push(PC::Continue);
            ImGui::SameLine();
            if (ImGui::Button("CONCLUDE RUN")) poopreign::game::Push(PC::Conclude);
        }
        ImGui::BeginDisabled(pr.endless && !pr.canEnd);
        if (ImGui::Button(pr.endless ? "END RUN (after a win or in the Hold)" : "New run")) poopreign::game::Push(PC::NewRun);
        ImGui::EndDisabled();
        ImGui::SameLine();
        ImGui::BeginDisabled(pr.nativePackage);
        if (ImGui::Button(pr.enabled ? "Disable (restore vanilla)" : "Enable")) poopreign::game::Push(PC::Toggle);
        ImGui::EndDisabled();
        ImGui::SameLine();
        if (ImGui::Button("Re-apply plan")) poopreign::game::Push(PC::Reapply);
        ImGui::SameLine();
        if (ImGui::Button("Dev: Nightlord defeated")) poopreign::game::Push(PC::NightlordDefeated);
        ImGui::Text("Run %s  |  %zu table fields changed", pr.runId.c_str(), pr.paramsChanged);
        ImGui::Separator();
        ImGui::TextUnformatted("Expedition Time Controls");
        ImGui::Text("Day speed: %.0fx%s",pr.daySpeed,pr.skippingNight ? " (skipping toward Night)" : "");
        ImGui::TextWrapped("%s",pr.clockStatus.c_str());
        if (ImGui::Button("Normal")) poopreign::game::Push(PC::TimeNormal);
        ImGui::SameLine(); if (ImGui::Button("2x")) poopreign::game::Push(PC::Time2);
        ImGui::SameLine(); if (ImGui::Button("5x")) poopreign::game::Push(PC::Time5);
        ImGui::SameLine(); if (ImGui::Button("10x")) poopreign::game::Push(PC::Time10);
        ImGui::SameLine();
        ImGui::BeginDisabled(!pr.clockAvailable || (pr.phase != "day1" && pr.phase != "day2" && pr.phase != "day3"));
        if (ImGui::Button("Skip to Night")) poopreign::game::Push(PC::SkipNight);
        ImGui::EndDisabled();
        for (const auto& e : pr.errors) ImGui::TextColored(ImVec4(1, 0.4f, 0.4f, 1), "%s", e.c_str());
        for (const auto& r : pr.recent) ImGui::TextDisabled("%s", r.c_str());
    }
    leveling::DrawMenu();
    if (!ImGui::CollapsingHeader("Boss Lab (developer tools)", ImGuiTreeNodeFlags_DefaultOpen)) {
        ImGui::End();
        return;
    }
    ImGui::TextColored(s.discovered ? ImVec4(0.5f, 1, 0.5f, 1) : ImVec4(1, 0.8f, 0.3f, 1), "Discovery: %s",
                       s.discovered ? "complete" : "pending");
    ImGui::TextWrapped("%s", s.discovery.c_str());
    ImGui::Separator();
    if (ImGui::Button("Next phase")) Push(Cmd::NextPhase);
    ImGui::SameLine(); ImGui::TextDisabled("(skips the live boss to its next phase)");
    ImGui::TextUnformatted("Test arena:");
    for (int i = 0; i < int(kLabArenas.size()); ++i) {
        ImGui::SameLine();
        if (ImGui::Button(kLabArenas[size_t(i)].label)) Push(Cmd::WarpArena, i);
    }
    ImGui::Text("Enemy catalog (%d)", static_cast<int>(s.bosses.size()));
    static char search[128] = {};
    static bool availableOnly = false;
    ImGui::InputText("Search", search, sizeof(search));
    ImGui::SameLine(); ImGui::Checkbox("Spawnable only", &availableOnly);
    if (ImGui::BeginTabBar("games")) {
        if(ImGui::BeginTabItem("Invasions")) {
            ImGui::TextWrapped("%s",invasion.status.c_str());
            ImGui::Text("Enabled recipes: %d | checks: %d | started: %d | cleared: %d",invasion.available,invasion.checks,invasion.started,invasion.completed);
            ImGui::Text("Next check in %.0f gameplay seconds",invasion.nextCheck);
            ImGui::TextWrapped("Edit docs/Nightreign_Invasions.xlsx, save and close it, then run Apply Invasions.bat. Custom invasions currently require verified solo gameplay.");
            using IC=poopreign::invasions::Command;
            if(ImGui::Button("Reload invasion definitions"))poopreign::invasions::Push(IC::Reload);
            ImGui::SameLine();if(ImGui::Button("Stop active invasion"))poopreign::invasions::Push(IC::Stop);
            if(!invasion.endless && ImGui::Button("Dev: request a chance check"))poopreign::invasions::Push(IC::Check);
            if(invasion.endless) {
                if(ImGui::Button("Dev: Automaton invasion now"))poopreign::invasions::Push(IC::Check,"automatons");
                ImGui::SameLine();if(ImGui::Button("Dev: Pillager raid now"))poopreign::invasions::Push(IC::Check,"pillagers");
            }
            ImGui::TextWrapped("A requested check still obeys chance, day, cooldown, location and actor limits. It does not force a spawn.");
            ImGui::EndTabItem();
        }
        if(ImGui::BeginTabItem("Nightlords")) {
            ImGui::TextUnformatted("Nightlord encounter tests");
            ImGui::TextWrapped("Use the Large open field arena for these encounters. Each test runs the full available fight and its phase health bars.");
            ImGui::BeginChild("nightlord_encounters",ImVec2(0,230),true);
            for(size_t i=0;i<s.nightlords.size();++i) {
                const auto& item=s.nightlords[i];
                if(availableOnly && !item.ready)continue;
                auto lower=[](std::string t){for(char& c:t)c=char(std::tolower(static_cast<unsigned char>(c)));return t;};
                if(*search && lower(item.name).find(lower(search))==std::string::npos)continue;
                const auto label=std::format("{} | {} | {}##{}",item.name,item.placement,item.ready?"ready":"unavailable",item.id);
                if(ImGui::Selectable(label.c_str(),int(i)==s.selectedNightlord))Push(Cmd::SelectNightlord,int(i));
            }
            ImGui::EndChild();
            if(s.selectedNightlord>=0 && size_t(s.selectedNightlord)<s.nightlords.size()) {
                const auto& item=s.nightlords[size_t(s.selectedNightlord)];
                ImGui::TextWrapped("%s",item.description.c_str());
                if(!item.ready)ImGui::TextWrapped("Unavailable: %s",item.reason.c_str());
                else if(!item.reason.empty())ImGui::TextWrapped("Test notes: %s",item.reason.c_str());
                ImGui::BeginDisabled(!item.ready || s.arena2dBusy);
                if(ImGui::Button("Spawn Nightlord encounter"))Push(Cmd::SpawnNightlord);
                ImGui::EndDisabled();
                ImGui::SameLine();if(ImGui::Button("Stop / clear encounter"))Push(Cmd::StopNightlord);
            }
            ImGui::TextWrapped("%s",s.nightlordStatus.c_str());
            ImGui::EndTabItem();
        }
        if (ImGui::BeginTabItem("Weapons")) {
            ImGui::TextWrapped("Give puts a weapon straight into your right hand (it can take a moment); a call-in goes to your items. "
                               "The Search box above filters this list too.");
            const auto& weapons = ImportedWeapons(g.root);
            if (weapons.empty()) ImGui::TextDisabled("Nothing to give (data/weapons is empty).");
            const auto lower = [](std::string t) { for (char& c : t) c = char(std::tolower(static_cast<unsigned char>(c))); return t; };
            const std::string wanted = lower(search);
            for (size_t k = 0; k < kGiveGroups.size(); ++k) {
                std::vector<int> shown;
                for (int i = 0; i < int(weapons.size()); ++i) {
                    const auto& w = weapons[size_t(i)];
                    if (size_t(w.group) == k && lower(w.name + " " + w.about + " " + kGiveGroups[k]).find(wanted) != std::string::npos) shown.push_back(i);
                }
                if (shown.empty()) continue;
                if (!wanted.empty()) ImGui::SetNextItemOpen(true);
                const bool longList = GiveGroup(k) == GiveGroup::MonsterHunter || GiveGroup(k) == GiveGroup::EldenRing;
                if (!ImGui::CollapsingHeader(std::format("{} ({})###give{}", kGiveGroups[k], shown.size(), k).c_str(),
                                             longList ? ImGuiTreeNodeFlags_None : ImGuiTreeNodeFlags_DefaultOpen)) continue;
                for (const int i : shown) {
                    const auto& w = weapons[size_t(i)];
                    ImGui::PushID(i);
                    if (ImGui::Button("Give")) Push(Cmd::GiveWeapon, i);
                    ImGui::SameLine();
                    ImGui::TextUnformatted(w.name.c_str());
                    if (!w.about.empty()) {
                        ImGui::SameLine();
                        ImGui::PushStyleColor(ImGuiCol_Text, ImGui::GetStyleColorVec4(ImGuiCol_TextDisabled));
                        ImGui::TextWrapped("- %s", w.about.c_str());
                        ImGui::PopStyleColor();
                    }
                    ImGui::PopID();
                }
            }
            ImGui::EndTabItem();
        }
        if (ImGui::BeginTabItem("Hollow Knight")) {
            ImGui::TextUnformatted("Hollow Knight - 2D arenas and encounters");
            ImGui::BeginDisabled(s.arena2dBusy);
            const auto& arenas=Arenas2D(g.root);
            for(int i=0;i<int(arenas.size());++i) {
                if(ImGui::Button(arenas[size_t(i)].name.c_str()))Push(Cmd::Enter2D,i);
                if(i%3!=2 && i+1<int(arenas.size()))ImGui::SameLine();
            }
            ImGui::EndDisabled();
            ImGui::SameLine();
            if (ImGui::Button("Return to 3D")) Push(Cmd::Leave2D);
            ImGui::TextWrapped("%s", s.arena2dStatus.c_str());
            hollow_knight::DrawControls();
            ImGui::TextWrapped("Start above your current position. Contact deals mask damage. Ctrl+Backspace returns without opening the menu.");
            ImGui::EndTabItem();
        }
        std::string game;
        for (const auto& entry : s.bosses) {
            if (entry.sourceGame == game) continue;
            game = entry.sourceGame;
            if (!ImGui::BeginTabItem(game.c_str())) continue;
            ImGui::BeginChild("enemies", ImVec2(0, 230), true);
            for (int i = 0; i < static_cast<int>(s.bosses.size()); ++i) {
                const auto& b = s.bosses[static_cast<size_t>(i)];
                if (b.sourceGame != game || b.labHidden || (availableOnly && !b.playable())) continue;
                auto lower = [](std::string text) {
                    for (char& c : text) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
                    return text;
                };
                const std::string query = lower(search);
                if (*search && lower(b.displayName).find(query) == std::string::npos && lower(b.model).find(query) == std::string::npos) continue;
                const auto label = std::format("{} | {} | {} | {} | {}##{}", b.displayName, b.kind, b.origin, b.status, b.playable() ? "spawnable" : "unavailable", b.id);
                if (ImGui::Selectable(label.c_str(), i == s.selected)) Push(Cmd::Select, i);
            }
            ImGui::EndChild(); ImGui::EndTabItem();
        }
        ImGui::EndTabBar();
    }
    if(s.nightlordSelected && s.selectedNightlord>=0 && size_t(s.selectedNightlord)<s.nightlords.size()) {
        const auto& item=s.nightlords[size_t(s.selectedNightlord)];
        ImGui::TextWrapped("Selected Nightlord: %s",item.name.c_str());
    } else if (s.selected >= 0 && s.selected < static_cast<int>(s.bosses.size())) {
        const BossDef& b = s.bosses[static_cast<size_t>(s.selected)];
        ImGui::Text("%s - %s | %s, NpcParam %d, think %d", b.displayName.c_str(), b.sourceGame.c_str(), b.model.c_str(), b.npcParam, b.thinkParam);
        if (!b.notes.empty()) ImGui::TextWrapped("%s", b.notes.c_str());
    }
    ImGui::Separator();
    auto button = [](const char* label, Cmd c) {
        if (ImGui::Button(label)) Push(c);
        ImGui::SameLine();
    };
    button("Spawn (F2)", Cmd::Spawn);
    button("Despawn (F3)", Cmd::Despawn);
    button("Reset fight (F4)", Cmd::Reset);
    button("Respawn", Cmd::Respawn);
    if (!s.nightlordSelected && s.selected >= 0 && s.selected < static_cast<int>(s.bosses.size()) &&
        s.bosses[static_cast<size_t>(s.selected)].duo)
        button(("Spawn " + s.bosses[static_cast<size_t>(s.selected)].duo->label).c_str(), Cmd::SpawnDuo);
    ImGui::NewLine();
    button("Heal boss (F5)", Cmd::HealBoss);
    button("Kill boss (F6)", Cmd::KillBoss);
    button("Reset player (F7)", Cmd::ResetPlayer);
    ImGui::NewLine();
    button(s.invincible ? "Invincible: ON (F8)" : "Invincible: OFF (F8)", Cmd::ToggleInvincible);
    button(s.aiOff ? "Boss AI: OFF (F9)" : "Boss AI: ON (F9)", Cmd::ToggleAi);
    button("Arena here (F10)", Cmd::SetArena);
    ImGui::NewLine();
    button("Back to selection", Cmd::Back);
    button("Reload data (F12)", Cmd::Reload);
    button("Dump creator (F11)", Cmd::Dump);
    ImGui::NewLine();
    if (s.animCount > 0) {
        ImGui::Separator();
        ImGui::TextWrapped("%s", s.animLine.c_str());
        button("< Prev anim (Home)", Cmd::AnimPrev);
        button("Play (Ins)", Cmd::AnimPlay);
        button("Next anim > (End)", Cmd::AnimNext);
        button(s.animLoop ? "Loop: ON (Del)" : "Loop: OFF (Del)", Cmd::AnimLoop);
        ImGui::NewLine();
    }
    ImGui::Separator();
    ImGui::Text("Boss: %s %s", s.bossName.empty() ? "-" : s.bossName.c_str(), s.bossState.c_str());
    if (s.bossMaxHp > 0) ImGui::Text("HP: %d / %d", s.bossHp, s.bossMaxHp);
    if (s.arenaSet) ImGui::Text("Arena anchor (%.1f, %.1f, %.1f) | player (%.1f, %.1f, %.1f)", s.arena.x, s.arena.y, s.arena.z, s.player.x, s.player.y, s.player.z);
    ImGui::TextWrapped("%s", s.status.c_str());
    for (size_t i = 1; i < s.lines.size(); ++i) ImGui::TextDisabled("%s", s.lines[i].c_str());
    if (ImGui::CollapsingHeader("Layout")) ImGui::TextWrapped("%s", s.layout.c_str());
    ImGui::End();
}

}  // namespace nbl::lab
