#include "poopreign/loop_run.hpp"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <filesystem>
#include <format>
#include <fstream>
#include <map>
#include <mutex>
#include <optional>
#include <random>
#include <tuple>
#include <unordered_map>
#include <nlohmann/json.hpp>
#include "game/chars.hpp"
#include "game/params.hpp"
#include "platform/log.hpp"
#include "poopreign/codex.hpp"
#include "poopreign/coop.hpp"
#include "poopreign/loop_carry.hpp"
#include "poopreign/loop_tables.hpp"
#include "poopreign/native_bridge.hpp"
#include "poopreign/run_loop.hpp"
#include "poopreign/items.hpp"
#include "poopreign/run_progress.hpp"

namespace nbl::poopreign::loop {
namespace {
namespace fs = std::filesystem;
namespace params = nbl::game::params;
namespace log = platform::log;

constexpr const char *kMenu = "NightBossMenuParam", *kLayouts = "MapPatternSet";
constexpr const char* kMenuFields[] = {"unlockEventFlag", "expeditionNameId", "bossNameId", "descriptionId", "bossIconId",
                                       "largeBossIconId", "expeditionBackgroundId", "effectiveAffinity1"};

struct Scaled { uintptr_t chr; Boost boost; };
struct Refill { game::Tracked chr; float ratio; float wait; };

struct Game {
    Config config;
    fs::path file;
    bool enabled = false;
    std::recursive_mutex mutex;          // the resets may run on another thread than Tick
    State state;
    bool sawExpedition = false;          // this process was inside the expedition of the current state
    bool lost = false;                   // defeat seen; wait until the game has left this expedition
    bool adopted = false;                // co-op: this run came from another player
    bool dirty = true;                   // menu / layouts must be written again
    bool newRun = false;                 // the clock belongs to a finished run
    float locate = 0, holdTime = 0, scaleTimer = 0, noticeTime = 0;
    int tries = 0;
    bool tables = false;
    std::map<std::pair<int, std::string>, int64_t> menu, layouts;  // Daybreak's own values
    std::optional<LoopTables> rarity;    // rare bosses, camps and items per loop
    struct Cell { int64_t now, own; };
    std::map<std::tuple<std::string, int, std::string>, Cell> written;   // what WriteRarity put there last, and what was there before
    uint64_t off = 0;                    // the codex menu's choice this run plays with
    bool rarityDirty = true;
    int rarityTries = 0;
    float rarityWait = 0;
    std::unordered_map<uint64_t, Scaled> scaled;
    std::unordered_map<uint64_t, int> patience;  // co-op: looks at an enemy before this game strengthens it itself
    std::vector<Refill> refill;
    int scaledCount = 0;
    std::string notice;
};
Game g;
std::atomic<bool> g_end = false;
std::mutex g_viewMutex;
View g_view;

uint64_t Seed() {
    std::random_device rd;
    return (uint64_t(rd()) << 32) ^ rd() ^ uint64_t(std::chrono::steady_clock::now().time_since_epoch().count());
}
bool On(uint32_t flag) { return native::Flag(flag).value_or(false); }
void Say(std::string text, float seconds = 7) {
    log::Info("loop: {}", text);
    g.notice = std::move(text), g.noticeTime = seconds;
}
void Changed() {
    g.dirty = g.rarityDirty = true;
    if (!g.state.Save(g.file)) log::Warn("loop: could not save {}", g.file.string());
}

// called by the game's own reset, before anything is wiped
bool OnReturnToHold() {
    std::lock_guard lock(g.mutex);
    const auto seed = g.state.seed;
    const int loop = g.state.loop;
    const auto stage = g.state.stage;
    const bool keep = ReturnToHold(g.config, g.state, g.sawExpedition, Seed());
    g.sawExpedition = false;
    if (g.state.seed != seed) g.adopted = false;
    if (g.state.seed != seed) g.newRun = true, Say("The run is over. A new one begins.");
    else if (g.state.loop != loop) Say(std::format("LOOP {}  -  the character is kept. Embark when ready.", g.state.loop), 12);
    else if (stage == Stage::Expedition) Say(std::format("Run restored: loop {} starts again.", g.state.loop), 12);
    if (g.state.stage != stage || g.state.seed != seed) Changed();
    return keep;
}
bool OnKeep() {
    std::lock_guard lock(g.mutex);
    return g.state.carry;
}

// Only this loop's Nightlord can be chosen, without name, picture or weakness. Loops 2+ never draw the Great Hollow;
// a first expedition keeps Daybreak's own layout weights.
void WriteTables() {
    if (!g.tables || !g.dirty) return;
    g.dirty = false;
    int failed = 0;
    const auto set = [&](const char* table, int row, const std::string& field, int64_t v) { failed += !params::Set(table, row, field, v); };
    if (g.config.Find(g.state.nightlord)) {
        for (const auto& [key, own] : g.menu) {
            const auto& [row, field] = key;
            int64_t v = own;
            if (row != g.state.nightlord) v = field == "unlockEventFlag" ? g.config.hiddenFlag : own;
            else if (field == "unlockEventFlag" || field == "effectiveAffinity1") v = 0;
            else if (field == "bossIconId") v = g.config.iconId;
            else if (field == "largeBossIconId") v = g.config.largeIconId;
            else if (field == "expeditionBackgroundId") v = g.config.backgroundId;
            else v = g.config.textId;
            set(kMenu, row, field, v);
        }
    }
    const bool limveld = g.state.loop >= g.config.limveldFromLoop;
    for (const auto& [key, own] : g.layouts) set(kLayouts, key.first, key.second, limveld ? 0 : own);
    log::Info("loop: loop {} tables written, {} failed; layouts {}", g.state.loop, failed, limveld ? "Limveld only" : "as Daybreak has them");
}

// Rare things rise with the loop (data/poopreign/loop_tables.json). Never in the middle of an expedition, except after a
// restart: then the same run and loop give the same tables again.
void WriteRarity(float dt, bool expedition) {
    if (!g.rarity || !g.tables || !g.rarityDirty || (expedition && !g.written.empty()) || (g.rarityWait -= dt) > 0) return;
    for (const char* table : {"LotResultPlayAreaParam", "LotResultSmallBaseAndSpot", "ItemLotParam_map", "ItemLotParam_enemy", "ShopLineupParam", "EquipParamCustomWeapon"}) {
        if (params::Ready(table)) continue;
        g.rarityWait = 1;
        if (++g.rarityTries > 30) {
            log::Warn("loop: {} not found, rare things stay as built", table);
            g.rarity.reset();
        } else params::Locate(nullptr);
        return;
    }
    codex::Use(g.off);
    std::map<std::tuple<std::string, int, std::string>, int64_t> want;
    for (const auto& w : g.rarity->For(g.state.seed, g.state.loop, coop::Enabled(), g.off)) want[{w.table, w.row, w.field}] = w.value;
    for (const auto& [key, cell] : g.written) want.try_emplace(key, cell.own);  // no longer in the list: back to what was there
    int changed = 0, failed = 0;
    for (const auto& [key, value] : want) {
        const auto& [table, row, field] = key;
        const auto old = g.written.find(key);
        if (old != g.written.end() && old->second.now == value) continue;
        const auto own = old != g.written.end() ? std::optional(old->second.own) : params::Get(table, row, field);
        if (own && params::Set(table, row, field, value)) g.written[key] = {value, *own}, ++changed;
        else ++failed;
    }
    g.rarityDirty = false;
    log::Info("loop: loop {} rarity written, {} values, {} failed, off mask {:x}", g.state.loop, changed, failed, g.off);
}

void Locate(float dt) {
    if (g.tables || (g.locate -= dt) > 0) return;
    g.locate = ++g.tries < 240 ? .25f : 10.f;
    std::string report;
    params::Locate(&report);
    if (!params::Ready(kMenu) || !params::Ready(kLayouts)) {
        if (g.tries % 40 == 1) log::Info("loop: waiting for the game's tables: {}", report);
        return;
    }
    for (const int row : params::RowIds(kMenu))
        for (const char* f : kMenuFields)
            if (const auto v = params::Get(kMenu, row, f)) g.menu[{row, f}] = *v;
    for (const int row : g.config.greatHollow)
        for (const char* f : {"weight", "chaosMatchWeight"})
            if (const auto v = params::Get(kLayouts, row, f)) g.layouts[{row, f}] = *v;
    g.tables = true;
    g.dirty = true;
}

// Each enemy is strengthened once, when it is first seen; it never changes in the middle of a fight.
void ScaleEnemies(float dt) {
    for (auto& r : g.refill)
        if ((r.wait -= dt) <= 0 && r.chr.valid())  // the new maximum is live a frame after the effect
            if (const auto hp = game::Hp(r.chr.chr); hp && (*hp)[0] > 0)
                game::SetHp(r.chr.chr, std::max(1, int(std::lround((*hp)[1] * r.ratio))));
    std::erase_if(g.refill, [](const Refill& r) { return r.wait <= 0; });
    if ((g.scaleTimer -= dt) > 0) return;
    g.scaleTimer = .5f;
    const auto& p = Progress();
    std::unordered_map<uint64_t, Scaled> now;
    for (const auto& c : game::chars::All()) {
        if (c.player || c.hp <= 0 || c.maxHp <= 1) continue;
        const auto handle = game::Handle(c.chr);
        const auto known = g.scaled.find(handle);
        // Two games that strengthen the same enemy in the same moment would do it twice: the leader's goes first
        if (coop::Linked() && !coop::Leader() && known == g.scaled.end() && coop::Shared(handle) && ++g.patience[handle] <= 5) continue;
        Boost boost = known != g.scaled.end() ? known->second.boost : BoostFor(g.config.scaling, p.loop, p.coefficient, c.maxHp);
        if (known == g.scaled.end()) ++g.scaledCount;
        if (coop::Enabled() && known == g.scaled.end() && boost.hpEffect)   // another player's game may have strengthened it already
            if (const auto active = game::ActiveSpEffects(c.chr))
                for (const int e : *active) {
                    if (e > g.config.scaling.hpBase && e <= g.config.scaling.hpBase + g.config.scaling.hpSteps) boost.hpEffect = 0;
                    if (e > g.config.scaling.damageBase && e <= g.config.scaling.damageBase + g.config.scaling.damageSteps) boost.damageEffect = 0;
                }
        // the effects go with the character: streamed out and back in means applying them again
        if (boost.hpEffect && game::HasSpEffect(c.chr, boost.hpEffect) == false && game::ApplySpEffect(c.chr, boost.hpEffect))
            g.refill.push_back({game::Track(c.chr), float(c.hp) / float(c.maxHp), .1f});
        if (boost.damageEffect && game::HasSpEffect(c.chr, boost.damageEffect) == false) game::ApplySpEffect(c.chr, boost.damageEffect);
        now[handle] = {c.chr, boost};
    }
    for (const auto& [handle, s] : g.scaled) now.try_emplace(handle, s);  // keeps the strength of streamed-out enemies
    g.scaled = std::move(now);
}

// Placed enemies of a game the codex menu switched off: their own map event hides them when it sees this effect
// (native_encounters.py, HIDE_EFFECT). Camps, bosses and raids never get that far, the tables leave them out.
void HideSwitchedOff(float dt) {
    static float wait = 0;
    if (!uint32_t(codex::Off()) || (wait -= dt) > 0) return;
    wait = .4f;
    constexpr int kHide = 99991004;
    static int hidden = 0;
    for (const auto& c : game::chars::All()) {
        if (c.player || c.hp <= 0) continue;
        const auto* b = native::Find(c.npcParam);
        if (!b || !b->slot.starts_with("m60") || codex::Allowed(b->registry)) continue;
        if (game::HasSpEffect(c.chr, kHide) == false && game::ApplySpEffect(c.chr, kHide) && ++hidden % 10 == 1)
            log::Info("codex: {} hidden ({} so far)", b->registry, hidden);
    }
}

void Publish(bool inExpedition) {
    View v;
    v.enabled = true;
    v.inHold = g.state.stage == Stage::Hold;
    v.won = g.state.stage == Stage::Won;
    v.inExpedition = inExpedition;
    v.loop = g.state.loop;
    v.seed = g.state.seed;
    v.seconds = Progress().seconds;
    v.coefficient = Progress().coefficient;
    v.status = std::format("{} | {} | {} enemies strengthened", g.state.carry ? "character carried" : "character normal",
                           g.tables ? "Nightlord chosen (secret)" : "waiting for the game's tables", g.scaledCount);
    if (g.noticeTime > 0) v.notice = g.notice;
    std::lock_guard lock(g_viewMutex);
    g_view = std::move(v);
}
}  // namespace

bool Enabled() { return g.enabled; }
void RequestEnd() { g_end = true; }
View Snapshot() {
    std::lock_guard lock(g_viewMutex);
    return g_view;
}

void Init(const std::wstring& root) {
    nlohmann::json j;
    try {
        std::ifstream in(fs::path(root) / "data/poopreign/roguelike.json", std::ios::binary);
        if (!in) return;
        j = nlohmann::json::parse(in);
        g.config = Config::FromJson(j);
    } catch (const std::exception& e) {
        log::Warn("loop: roguelike.json: {}", e.what());
        return;
    }
    if (!g.config.enabled || !carry::Install({OnReturnToHold, OnKeep})) return;
    std::lock_guard lock(g.mutex);
    coop::Init(root);
    codex::Init(root, NBL_VERSION);
    g.off = codex::Get().off;
    const std::string name = coop::Enabled() ? "coop" : "endless";  // the co-op launcher has a save of its own, too
    g.file = fs::path(root) / ("state/" + name + "_run.json");
    progress::Configure(progress::Constants::FromJson(j), fs::path(root) / ("state/" + name + "_clock.json"));
    if (auto s = State::Load(g.file)) g.state = std::move(*s);
    items::Init(root);
    if (!g.state.seed || !g.config.Find(g.state.nightlord)) {
        g.state = NewRun(g.config, Seed());
        progress::Reset();
        Changed();
    }
    items::Restore(g.state.items);
    try {
        std::ifstream in(fs::path(root) / "data/poopreign/loop_tables.json", std::ios::binary);
        if (in) g.rarity = LoopTables::FromJson(nlohmann::json::parse(in));
        else log::Warn("loop: no loop_tables.json, rare things stay as built");
        const auto same = [](const auto& names, const auto& ours) { return names.size() == ours.size() && std::equal(names.begin(), names.end(), ours.begin()); };
        if (g.rarity && !(same(g.rarity->enemyGroups, codex::kEnemies) && same(g.rarity->weaponGroups, codex::kWeapons)))
            log::Warn("loop: loop_tables.json has other games than this build, the codex switches may do the wrong thing");
    } catch (const std::exception& e) {
        log::Warn("loop: loop_tables.json: {}", e.what());
    }
    g.enabled = true;
    log::Info("loop: endless run on, loop {}, {} s played, character {}", g.state.loop, int(Progress().seconds), g.state.carry ? "carried" : "normal");
}

void Tick(float dt) {
    if (!g.enabled) return;
    std::lock_guard lock(g.mutex);
    if (g.noticeTime > 0) g.noticeTime -= dt;
    Locate(dt);
    const int mode = carry::Mode().value_or(-1);
    const auto player = game::MainPlayer();
    const bool running = player && mode == 2 && (On(7500) || On(7505) || On(7510));
    if (mode != 2) g.lost = false;

    if (g_end.exchange(false)) {
        if (EndRun(g.config, g.state, Seed())) {
            g.newRun = true;
            Changed();
            Say(mode == 2 ? "Run ended. The character is reset in the Hold." : "Run ended. The character is reset when you embark.", 10);
        } else Say("The run can be ended after a win or in the Hold.");
    }
    if (running && !g.lost) {
        const bool won = On(7512) || On(7513);
        if (!won && Embarked(g.state)) {
            if (const auto hp = game::Hp(player)) game::SetHp(player, (*hp)[1]);
            Say(std::format("LOOP {}", g.state.loop));
            Changed();
        }
        if (g.state.stage == Stage::Expedition) g.sawExpedition = true;
        if (won) {
            if (Victory(g.state)) {
                items::NightlordReward();
                g.state.items = items::Snapshot();
                Changed();
                Say(std::format("NIGHTLORD DEFEATED  -  loop {} follows. To end the run instead: the Visual Codex in the Hold.", g.state.loop + 1), 15);
            }
        } else if (On(7516) && Defeat(g.config, g.state, Seed())) {
            g.lost = g.newRun = true;
            g.sawExpedition = false;
            Changed();
            Say("The run is over.");
        }
    }
    static float count = 0;
    static bool solo = true;
    if ((count -= dt) <= 0) {
        count = 1;
        // The game's own answer (common event 1901, from its multiplayer state). Counting bodies was wrong: Limveld keeps a
        // placeholder PlayerIns without NpcParam (100 HP, about 1 km away), so every solo run looked like two players.
        const auto alone = native::Flag(203), others = native::Flag(202);
        if (alone && others) solo = *alone && !*others;   // unreadable: keep the last answer
    }
    game::g_otherPlayers = !solo;
    // Co-op: everybody plays the leader's run. It can only be taken over before an expedition.
    if (coop::Enabled()) {
        if (g.newRun) g.adopted = false;
        const auto stage = g.state.stage == Stage::Hold ? 0 : g.state.stage == Stage::Expedition ? 1 : 2;
        coop::SetRun({g.state.seed, g.state.loop, g.state.nightlord, g.state.previous, stage, g.newRun ? 0. : Progress().seconds, g.adopted, codex::Get().off});
        coop::Tick(dt, !solo);
        if (const auto r = coop::LeaderRun(); r && g.config.Find(r->nightlord)) {
            const bool same = r->seed == g.state.seed && r->loop == g.state.loop && r->nightlord == g.state.nightlord;
            const coop::Run mine{g.state.seed, g.state.loop, g.state.nightlord};
            if (coop::Adopt(mine, *r) && g.state.stage == Stage::Hold && mode == 0) {
                g.state.seed = r->seed, g.state.loop = r->loop, g.state.nightlord = r->nightlord, g.state.previous = r->previous;
                g.adopted = true;
                Changed();
                Say(std::format("CO-OP  -  you joined the other player's run, loop {}", r->loop), 8);
            }
            if (same) progress::Follow(r->seconds);
        }
    }
    // The Hold without its reset (the save was already a Hold save): settle the state here
    if (mode == 0 && player && g.state.stage != Stage::Hold) {
        if ((g.holdTime += dt) > 3) g.holdTime = 0, OnReturnToHold();
    } else g.holdTime = 0;

    if (std::exchange(g.newRun, false)) {
        progress::Reset();
        items::Clear();
    }
    static uint64_t savedItems = 0;
    if (savedItems != items::Revision()) {
        g.state.items = items::Snapshot();
        if (g.state.Save(g.file)) savedItems = items::Revision();
        else log::Warn("loop: item snapshot save failed");
    }
    if (mode == 0) {  // in co-op everybody plays with the leader's games
        const auto lead = coop::Enabled() ? coop::LeaderRun() : std::nullopt;
        if (const auto off = lead ? lead->off : codex::Get().off; off != g.off) g.off = off, g.rarityDirty = true;
    }
    WriteTables();
    WriteRarity(dt, mode == 2);

    if (mode == 2 && player) HideSwitchedOff(dt);
    const bool inExpedition = mode == 2 && g.state.stage == Stage::Expedition;
    progress::Sample s;
    s.inExpedition = inExpedition;
    s.loading = !player;
    s.dead = player && game::Hp(player).value_or(std::array<int32_t, 2>{1, 1})[0] <= 0;
    s.loop = g.state.loop;
    s.day = On(7510) || On(7507) ? 3 : On(7505) || On(7502) ? 2 : 1;
    s.solo = solo;
    progress::Update(s, dt);

    if (running && inExpedition && g.state.loop >= g.config.scaling.fromLoop && (solo || coop::Linked())) ScaleEnemies(dt);
    else if (!inExpedition) g.scaled.clear(), g.patience.clear(), g.refill.clear(), g.scaledCount = 0;
    Publish(inExpedition);
}
}  // namespace nbl::poopreign::loop
