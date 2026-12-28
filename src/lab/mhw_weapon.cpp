// MHW Great Sword "MHW mode" (see mhw_weapon.hpp, docs/MHW_GREATSWORD.md).
//
// Action flow = MONSTER HUNTER: WORLD's Great Sword. The combo graph (what follows what, on which button) is MHW's own
// button guide data (see "state" below); motions and timings from the reference lab (2026-11-28,
// extracted/mhw/hunter/lab_gs_session.jsonl: input -> MHW action class -> motion). Controls = MHW's Xbox defaults
// (Y Triangle, B Circle, RT special, A evade, left stick; D-pad right switches the right-hand weapon as in Nightreign)
// and MHW's PC defaults (LMB Triangle, RMB Circle, Ctrl special, Space evade, WASD).
// MHW mode also draws MHW's top-right button guide, plays MHW's own sounds (mod/audio/mhw_gs) and draws a slash trail
// and the charge-level glints at the sword (mod/mhw_gs) - owner 2026-11-29.
// Owner rule (2026-11-28): the sword is never holstered on the back - equipping it plays MHW's draw and the hunter
// stays drawn (no sheathe / sheathed movement); switching weapons away makes it vanish.
#include "lab/mhw_bowgun.hpp"
#include "lab/mhw_weapon.hpp"

#include <windows.h>

#include <algorithm>
#include <atomic>
#include <thread>
#include <array>
#include <cmath>
#include <filesystem>
#include <format>
#include <fstream>
#include <map>
#include <set>
#include <stdexcept>
#include <vector>
#include <initializer_list>
#include <mutex>
#include <imgui.h>
#include <nlohmann/json.hpp>

#include "game/camera.hpp"
#include "game/chars.hpp"
#include "game/chr.hpp"
#include "game/memory.hpp"
#include "lab/arena2d.hpp"
#include "lab/audio.hpp"
#include "lab/leveling.hpp"
#include "poopreign/items.hpp"
#include "platform/d3d12_overlay.hpp"
#include "platform/log.hpp"

namespace nbl::lab::mhw_weapon {
namespace log = platform::log;
namespace fs = std::filesystem;

namespace {

constexpr float kPi = 3.14159265f;

// Equipment (ELDEN RING ChrAsm layout, verified live 2026-11-28 with memscan / memdump / weapon swaps):
// PlayerIns+0x5A0 -> player game data; +0x278 active right-hand slot (0..2); weapon param ids interleaved
// left/right from +0x30C (left slot k at +0x30C + 8k, right slot k at +0x310 + 8k); 110000 = unarmed.
constexpr size_t kGameData = 0x5A0, kRightIndex = 0x278, kRightWeapon0 = 0x310;
constexpr int32_t kUnarmed = 110000;

struct Config {
    bool loaded = false;
    int32_t weapon = 0;
    // switching away: Event states playing Nightreign's own equip clips (a000_0290xx), by the next weapon's carry
    // position (waist / back / shoulder / spear), chosen by ELDEN RING weapon class = id / 1e6
    std::map<std::string, int32_t> switchAnims;
    std::map<int, std::string> carry;
    std::string carryDefault = "waist";
    std::map<int32_t, int32_t> importedSource;  // imported weapon id -> its ELDEN RING source id
    std::map<int32_t, int32_t> paired;          // imported paired weapons (ELDEN RING isDualBlade) -> arm style
    int32_t trigger = 0;                         // award SpEffect (common.emevd gives the weapon's item lot)
    std::map<std::string, int32_t> anim;  // role -> anim id
    std::set<int32_t> ours;
    std::map<std::string, std::vector<std::pair<float, float>>> attackWindows;  // role -> hit windows (s)
    std::map<std::string, float> attackEnd;  // role -> end of its last hit window (s)
    std::map<std::string, float> freeAt;     // role -> when MHW lets the hunter move again (timeline 0x6FCCD10E, s)
    // MHW's Great Sword graph (data "moves", tools/weapons/mhw_gs_moveset.py: MHW's wp00_action.fsm + lab timings)
    struct Edge { float at = 0; std::string to; };
    struct Node { std::string role, next, guide; std::map<std::string, Edge> edges; };
    std::map<std::string, Node> graph;
    std::array<float, 3> levels{0.55f, 1.6f, 2.35f};
    float overAt = 2.035f, autoAt = 3.0f;
    int autoLevel = 2;
    std::array<std::string, 3> holdRole, overRole, chargeGuide, tackleNode;
    std::array<std::array<std::string, 4>, 3> releaseRole;
    // MHW damage (owner 2026-11-30: "its damage scaled to how its damage is in mhw"): per hit = MHW true raw x motion
    // value / 100 x sharpness x hitzone / 100 x the factor the MHW monsters' HP was scaled by (data/mhw_hp_scale.json),
    // so a hit costs a monster the same share of its HP as in MHW. perMv = everything but the motion value.
    float perMv = 0;
    // Only the addon ships these factors, indexed by reinforcement and level minus one.
    std::vector<std::array<float, 15>> runDamage;
    bool Matches(int32_t id) const {
        return weapon && (id == weapon || (id > weapon && size_t(id - weapon) < runDamage.size()));
    }
    std::map<std::string, std::vector<float>> mv;  // role -> motion value per hit window
    // Generic MHW weapons (data/weapons/mhw_<key>.json "graph", tools/weapons/mhw_weapon_moveset.py): MHW's own action
    // graph played by GraphTick. Edge input tokens: "Y" "B" "YB" "A" "X" "RT" "RT+Y" ... + "@F/@B/@L/@R/@S" stick,
    // "~" held, "^" released; "at" = earliest time in the source clip (MHW's combo point).
    bool generic = false;
    std::string file;
    struct GEdge { std::string in, base, stick; bool hold = false, release = false; float at = 0; std::string to; std::vector<std::string> flags; };
    struct GNode { std::string role, autoNext, name; int action = -1; bool guard = false; std::vector<GEdge> edges; };
    int guardEffect = 0;  // damage cut while the shield is up (weapon_mechanics.json "guard")
    // gauges / modes (data/weapons/weapon_mechanics.json): the Long Sword's Spirit Gauge and aura
    struct Spirit {
        bool on = false;
        std::map<int, float> cost, gain;   // MHW action id -> share of the gauge
        std::set<int> noGain;
        float gainDefault = 0, drain = 0, drainEvery = 4, grace = 0;
        std::array<float, 4> mult{1, 1, 1, 1}, seconds{};
        int raise = -1, foresight = -1;
    } spirit;
    struct Charge {  // Hammer: charge levels by hold time, Power Charge
        bool on = false;
        std::set<int> actions;             // the charging actions: the clock runs through them
        std::array<float, 3> at{};         // hold time of level 1 / 2 / 3
        int buff = -1;                     // Power Charge
        std::string clockRole;             // the clip the hold time counts in (empty: all charging actions)
        float mult = 1;
    } charge;
    struct Demon {  // Dual Blades: Demon Mode on stamina, Archdemon on the Demon Gauge
        bool on = false;
        int enter = -1;
        std::set<int> leave, archActions;
        float stamina = 0, gain = 0, drain = 0, archCost = 0;  // shares per second / per hit / per second / per move
    } demon;
    bool gun = false;         // bowguns: GunTick with the rules of mhw_bowgun.hpp instead of a move graph
    mhw_bowgun::Rules gunRules;
    std::string guidePrefix;  // generic weapons: button guide sets "<data file stem>:a<MHW action id>"
    std::map<std::string, GNode> gnodes;
    std::string gstart;
    float windupHold = 0.534f, windupTap = 0.768f, dodgeEarly = 0.62f, dodgeEarlyAt = 0.633f, dodgeLate = 0.884f,
          dodgeAgain = 1.1f, kickFrom = 0.3f;
};

void LoadSpecial(Config& c, const nlohmann::json& gun, const std::string& key) {
    c.gunRules.special = {};
    if (key.empty()) return;
    const auto& s = gun.at("specials").at(key);
    auto& sp = c.gunRules.special;
    sp.ammo.key = key;
    sp.ammo.label = s.at("label").get<std::string>();
    sp.ammo.mv = s.at("mv").get<float>();
    sp.ammo.hits = s.at("hits").get<int>();
    sp.ammo.speed = s.at("speed").get<float>();
    sp.ammo.range = s.at("range").get<float>();
    sp.rounds = sp.ammo.clip = s.at("rounds").get<int>();
    sp.enterFor = s.at("enter_s").get<float>();
    sp.shotFor = s.at("shot_s").get<float>();
    sp.leaveFor = s.at("leave_s").get<float>();
    sp.recharge = s.at("recharge_s").get<float>();
}

void Load(Config& c, const fs::path& file, const std::wstring& root) {
    c.loaded = true;
    c.file = file.filename().string();
    try {
        const auto j = nlohmann::json::parse(std::ifstream(file));
        c.weapon = j.at("weapon").value("id", 0);
        // MHW weapons with a left-hand piece (shield / second blade): a paired item shown in both hands
        if (const int ps = j.at("weapon").value("paired_style", 0); ps && c.weapon) c.paired[c.weapon] = ps;
        c.trigger = j.at("weapon").value("trigger", 0);
        if (j.contains("switch_away")) {
            const auto& sw = j.at("switch_away");
            for (const auto& [k, v] : sw.at("anims").items()) c.switchAnims[k] = v.at(0).get<int32_t>();
            for (const auto& [k, v] : sw.at("carry").items())
                for (int cls : v) c.carry[cls] = k;
            c.carryDefault = sw.value("default", "waist");
            for (const auto& [k, v] : sw.at("anims").items()) c.ours.insert(v.at(0).get<int32_t>());
        }
        try {
            const auto er = nlohmann::json::parse(std::ifstream(fs::path(root) / "data/weapons/er_weapons.json"));
            for (const auto& w : er.at("weapons")) {
                c.importedSource[w.value("id", 0)] = w.value("source", 0);
                if (w.value("paired", false)) c.paired[w.value("id", 0)] = w.value("paired_style", 3);
            }
        } catch (...) {}
        for (const auto& [role, wins] : j.at("attacks").items()) {
            if (!wins.is_array()) continue;
            for (const auto& w : wins) {
                const float a = w.at(0).get<float>() / 60.f, b = w.at(1).get<float>() / 60.f;  // MHW frames (60 fps)
                c.attackWindows[role].push_back({a, b});
                c.attackEnd[role] = std::max(c.attackEnd[role], b);
            }
        }
        const int base = j.value("anim_base", 700000);
        for (const auto& [role, spec] : j.at("motions").items()) {
            int id = 0;
            if (spec.is_object()) {  // {bank, motion, from, id, free_s}: motions entered part-way have their own id
                id = spec.value("id", base + j.at("bank_offset").value(spec.at("bank").get<std::string>(), 0) + spec.at("motion").get<int>());
                if (spec.contains("free_s")) c.freeAt[role] = spec.at("free_s").get<float>();
            } else {
                id = base + j.at("bank_offset").value(spec.at(0).get<std::string>(), 0) + spec.at(1).get<int>();
            }
            c.anim[role] = id;
            c.ours.insert(id);
        }
        if (j.contains("moves")) {
            const auto& mv = j.at("moves");
            for (const auto& [name, n] : mv.at("graph").items()) {
                Config::Node node;
                node.role = n.value("role", name);
                node.next = n.value("next", std::string());
                node.guide = n.contains("guide") && n.at("guide").is_string() ? n.at("guide").get<std::string>() : std::string();
                for (const auto& [in, e] : n.at("edges").items()) node.edges[in] = {e.value("at", 0.f), e.value("to", std::string())};
                c.graph[name] = std::move(node);
            }
            const auto& ch = mv.at("charge");
            for (int k = 0; k < 3; ++k) {
                c.levels[k] = ch.at("levels_s")[k].get<float>();
                c.holdRole[k] = ch.at("hold")[k].get<std::string>();
                c.overRole[k] = ch.at("over")[k].get<std::string>();
                c.chargeGuide[k] = ch.at("guide")[k].get<std::string>();
                c.tackleNode[k] = ch.at("tackle")[k].get<std::string>();
                for (int l = 0; l < 4; ++l) c.releaseRole[k][l] = ch.at("release")[k][l].get<std::string>();
            }
            c.overAt = ch.value("overcharge_s", 2.035f);
            c.autoAt = ch.value("auto_release_s", 3.0f);
            c.autoLevel = ch.value("auto_release_level", 2);
            const auto& ne = mv.at("neutral");
            c.windupHold = ne.value("windup_hold_s", 0.534f);
            c.windupTap = ne.value("windup_tap_s", 0.768f);
            c.dodgeEarly = ne.at("dodge_y_early")[0].get<float>();
            c.dodgeEarlyAt = ne.at("dodge_y_early")[1].get<float>();
            c.dodgeLate = ne.value("dodge_late_s", 0.884f);
            c.dodgeAgain = ne.value("dodge_again_s", 1.1f);
            c.kickFrom = ne.value("kick_from_s", 0.3f);
        }
        try {  // tools/weapons/mhw_weapon_stats.py + tools/mhw/mhw_hp_scaling.py
            for (const auto& [role, v] : j.at("weapon").at("motion_values").items()) {
                if (v.is_array()) for (const auto& x : v) c.mv[role].push_back(x.get<float>());
                else c.mv[role].push_back(v.get<float>());
            }
            if (!fs::exists(fs::path(root) / "data/weapons/run_damage.json")) {
                const auto st = nlohmann::json::parse(std::ifstream(fs::path(root) / "data/weapons/mhw_weapon_stats.json"));
                const auto sc = nlohmann::json::parse(std::ifstream(fs::path(root) / "data/mhw_hp_scale.json"));
                const auto& w = st.at("weapons").at(j.at("weapon").value("class", std::string("Great Sword")));
                c.perMv = w.at("true_raw").get<float>() / 100.f * w.value("sharpness_mult", 1.f) * st.value("hitzone", 50.f) / 100.f *
                          sc.at("factor").get<float>();
                log::Info("mhw_weapon: MHW damage {:.3f} per motion value point ({} attack roles)", c.perMv, c.mv.size());
            }
        } catch (const std::exception& e) {
            log::Warn("mhw_weapon: no MHW damage data ({}) - Nightreign's own damage", e.what());
        }
        if (j.contains("gun")) {
            const auto& gj = j.at("gun");
            c.generic = c.gun = true;
            c.guidePrefix = file.stem().string();
            for (const auto& a : gj.at("ammo"))
                c.gunRules.ammo.push_back({a.at("key").get<std::string>(), a.at("label").get<std::string>(), a.at("clip").get<int>(), a.at("mv").get<float>(),
                                           a.at("next_shot").get<float>(), a.at("load_at").get<float>(), a.at("reload_free").get<float>(),
                                           a.at("hits").get<int>(), a.at("reload").get<std::string>(), a.value("speed", 110.f), a.value("range", 45.f)});
        }
        if (c.gun) LoadSpecial(c, j.at("gun"), j.at("gun").value("special", std::string()));
        if (j.contains("graph")) {  // a generic MHW weapon
            c.generic = true;
            c.guidePrefix = file.stem().string();
            const auto& gj = j.at("graph");
            c.gstart = gj.value("start", std::string());
            const auto mech = nlohmann::json::parse(std::ifstream(fs::path(root) / "data/weapons/weapon_mechanics.json"));
            if (mech.contains("guard")) c.guardEffect = mech.at("guard").value("effect", 0);
            if (mech.contains(c.guidePrefix) && mech.at(c.guidePrefix).value("kind", "") == "spirit") {
                const auto& m = mech.at(c.guidePrefix);
                auto& sp = c.spirit;
                sp.on = true;
                for (const auto& [k, v] : m.at("cost").items()) sp.cost[std::stoi(k)] = v.get<float>();
                for (const auto& [k, v] : m.at("gain").items()) sp.gain[std::stoi(k)] = v.get<float>();
                for (int a : m.at("no_gain")) sp.noGain.insert(a);
                sp.gainDefault = m.value("gain_default", 0.f);
                sp.drain = m.value("drain_step", 0.f);
                sp.drainEvery = m.value("drain_every_s", 4.f);
                sp.grace = m.value("aura_grace_s", 0.f);
                for (size_t k = 0; k < 4; ++k) { sp.mult[k] = m.at("aura_mult")[k].get<float>(); sp.seconds[k] = m.at("aura_s")[k].get<float>(); }
                sp.raise = m.value("raise", -1);
                sp.foresight = m.value("foresight", -1);
            } else if (mech.contains(c.guidePrefix) && mech.at(c.guidePrefix).value("kind", "") == "charge") {
                const auto& m = mech.at(c.guidePrefix);
                c.charge.on = true;
                for (int a : m.at("charge_actions")) c.charge.actions.insert(a);
                for (size_t k = 0; k < 3; ++k) c.charge.at[k] = m.at("level_s")[k].get<float>();
                c.charge.buff = m.value("power_charge", -1);
                c.charge.clockRole = m.value("clock_role", std::string());  // MHW counts from the hold clip, not the wind-up
                c.charge.mult = m.value("power_mult", 1.f);
            } else if (mech.contains(c.guidePrefix) && mech.at(c.guidePrefix).value("kind", "") == "demon") {
                const auto& m = mech.at(c.guidePrefix);
                c.demon.on = true;
                c.demon.enter = m.value("enter", -1);
                for (int a : m.at("leave")) c.demon.leave.insert(a);
                for (int a : m.at("archdemon_actions")) c.demon.archActions.insert(a);
                c.demon.stamina = m.value("stamina_per_s", 0.f);
                c.demon.gain = m.value("gauge_per_hit", 0.f);
                c.demon.drain = m.value("gauge_drain_per_s", 0.f);
                c.demon.archCost = m.value("gauge_per_archdemon_move", 0.f);
            }
            for (const auto& [name, n] : gj.at("nodes").items()) {
                Config::GNode node;
                node.role = n.value("role", std::string());
                node.autoNext = n.value("auto", std::string());
                node.name = n.value("name", std::string());
                node.action = n.value("action", -1);
                node.guard = n.value("guard", false);
                for (const auto& e : n.at("edges")) {
                    Config::GEdge ge;
                    ge.in = e.value("in", std::string());
                    ge.at = e.value("at", 0.f);
                    ge.to = e.value("to", std::string());
                    if (e.contains("flags")) for (const auto& f : e.at("flags")) ge.flags.push_back(f.get<std::string>());
                    std::string b = ge.in;
                    if (b.ends_with("^")) { ge.release = true; b.pop_back(); }
                    if (b.ends_with("~")) { ge.hold = true; b.pop_back(); }
                    if (const auto at = b.find('@'); at != std::string::npos) { ge.stick = b.substr(at + 1); b = b.substr(0, at); }
                    ge.base = b;
                    node.edges.push_back(std::move(ge));
                }
                c.gnodes[name] = std::move(node);
            }
        }
        log::Info("mhw_weapon: {}: {} motions, {} graph nodes, weapon {}", c.file, c.anim.size(), c.generic ? c.gnodes.size() : c.graph.size(), c.weapon);
    } catch (const std::exception& e) {
        log::Warn("mhw_weapon: {} unreadable: {}", file.string(), e.what());
    }
}

// The Great Sword (data/weapons/mhw_greatsword.json, its own hand-tuned runner) first, then every generic MHW weapon.
std::vector<Config>& Configs(const std::wstring& root) {
    static std::vector<Config> all;
    if (!all.empty()) return all;
    std::vector<fs::path> files;
    std::error_code ec;
    // A package may come without these weapons: an empty first entry matches no weapon, so everything here stays idle,
    // while the shared equip code (guns, strikes) goes on working.
    if (const auto first = fs::path(root) / "data/weapons/mhw_greatsword.json"; fs::exists(first, ec)) files.push_back(first);
    else all.emplace_back();
    const size_t fixed = files.size();
    for (const auto& e : fs::directory_iterator(fs::path(root) / "data/weapons", ec)) {
        const auto n = e.path().filename().string();
        if (n.starts_with("mhw_") && n.ends_with(".json") && n != "mhw_greatsword.json" && n != "mhw_weapon_stats.json")
            files.push_back(e.path());
    }
    std::sort(files.begin() + ptrdiff_t(fixed), files.end());
    all.reserve(files.size() + 1);
    for (const auto& f : files) {
        Config c;
        Load(c, f, root);
        if (all.empty() || (c.generic && c.weapon)) all.push_back(std::move(c));
    }
    // variants: other MHW weapons that play a class's moveset with their own model and damage (data/weapons/variants.json)
    try {
        if (const auto p = fs::path(root) / "data/weapons/variants.json"; fs::exists(p)) {
            const auto doc = nlohmann::json::parse(std::ifstream(p));
            const size_t bases = all.size();
            std::vector<Config> extra;
            for (const auto& v : doc.at("weapons"))
                for (size_t k = 1; k < bases; ++k)
                    if (all[k].guidePrefix == v.value("base", "")) {
                        Config c = all[k];
                        c.weapon = v.at("id").get<int32_t>();
                        c.trigger = v.value("trigger", 0);
                        c.perMv *= v.value("damage", 1.f);
                        if (const int ps = v.value("paired_style", 0)) c.paired[c.weapon] = ps;
                        extra.push_back(std::move(c));
                    }
            for (auto& c : extra) all.push_back(std::move(c));
            log::Info("mhw_weapon: {} weapon variants", all.size() - bases);
        }
    } catch (const std::exception& e) { log::Warn("mhw_weapon: variants.json unreadable: {}", e.what()); }
    {   // bowgun variants live in the gun's own file: their own clip sizes, special and damage
        std::vector<Config> extra;
        for (const auto& c : all) {
            if (!c.gun) continue;
            try {
                const auto j = nlohmann::json::parse(std::ifstream(fs::path(root) / "data/weapons" / c.file));
                if (!j.contains("variants")) continue;
                for (const auto& v : j.at("variants")) {
                    Config n = c;
                    n.weapon = v.at("id").get<int32_t>();
                    n.trigger = v.at("trigger").get<int32_t>();
                    n.perMv *= v.at("damage").get<float>();
                    const auto& clips = v.at("clips");
                    std::erase_if(n.gunRules.ammo, [&](const mhw_bowgun::Ammo& a) { return !clips.contains(a.key); });
                    for (auto& a : n.gunRules.ammo) a.clip = clips.at(a.key).get<int>();
                    LoadSpecial(n, j.at("gun"), v.value("special", std::string()));
                    extra.push_back(std::move(n));
                }
            } catch (const std::exception& e) { log::Warn("mhw_weapon: {} variants unreadable: {}", c.file, e.what()); }
        }
        for (auto& c : extra) all.push_back(std::move(c));
    }
    try {
        const auto path = fs::path(root) / "data/weapons/run_damage.json";
        if (fs::exists(path)) {
            const auto doc = nlohmann::json::parse(std::ifstream(path));
            std::vector<decltype(Config::runDamage)> curves;
            for (const auto& c : all) {
                auto& curve = curves.emplace_back();
                if (!c.weapon) continue;
                if (c.gun && !doc.contains(std::to_string(c.weapon))) {  // a gun that was not staged must not cost the others theirs
                    log::Warn("mhw_weapon: no run damage for {}", c.weapon);
                    continue;
                }
                curve = doc.at(std::to_string(c.weapon)).get<decltype(Config::runDamage)>();
                if (curve.empty() || curve.size() > 4) throw std::runtime_error("invalid upgrade count");
                for (const auto& levels : curve)
                    for (const float x : levels)
                        if (!(x > 0 && std::isfinite(x))) throw std::runtime_error("invalid damage factor");
            }
            for (size_t i = 0; i < all.size(); ++i) all[i].runDamage = std::move(curves[i]);
            log::Info("mhw_weapon: run damage for {} weapons", all.size());
        }
    } catch (const std::exception& e) { log::Warn("mhw_weapon: invalid run damage: {}", e.what()); }
    return all;
}

Config& Cfg(const std::wstring& root) { return Configs(root).front(); }
bool HaveWeapons(const std::wstring& root) {
    static const bool have = [&] {
        const auto& all = Configs(root);
        const bool any = std::any_of(all.begin(), all.end(), [](const Config& c) { return c.weapon != 0; });
        if (!any) log::Info("mhw_weapon: no Monster Hunter weapons in this package, their combat is off");
        return any;
    }();
    return have;
}

// ---- input -------------------------------------------------------------------------------------------------------
struct Input {
    bool lmb = false, rmb = false, ctrl = false, shift = false, space = false, item = false;
    bool fire = false, aim = false, reload = false, ammoNext = false, special = false;  // bowguns: RT / LMB, LT / RMB, Y / R, LT + B / E, LT + X / Q
    float fwd = 0, side = 0;  // WASD
};
struct Injected { std::string what; float left = 0, delay = 0; };
std::vector<Injected> g_injected;

// Mouse wheel up (with Ctrl: the two-hand grip) = Nightreign's right-hand weapon switch. The game cannot switch from inside an Event state
// (its script runs the change only in native idle), so MHW mode performs it: a low-level mouse hook counts the wheel.
std::atomic<int> g_switchRequests{0};
bool GameFocused();
LRESULT CALLBACK WheelHook(int code, WPARAM wp, LPARAM lp) {
    if (code == HC_ACTION && wp == WM_MOUSEWHEEL) {
        const auto* m = reinterpret_cast<const MSLLHOOKSTRUCT*>(lp);
        if (short(HIWORD(m->mouseData)) > 0 && !(GetAsyncKeyState(VK_CONTROL) & 0x8000) && GameFocused()) ++g_switchRequests;
    }
    return CallNextHookEx(nullptr, code, wp, lp);
}
void StartWheelHook() {
    static bool started = false;
    if (std::exchange(started, true)) return;
    std::thread([] {
        if (!SetWindowsHookExW(WH_MOUSE_LL, WheelHook, GetModuleHandleW(nullptr), 0)) {
            log::Warn("mhw_weapon: wheel hook failed ({})", GetLastError());
            return;
        }
        MSG msg;
        while (GetMessageW(&msg, nullptr, 0, 0) > 0) {}
    }).detach();
}

bool GameFocused() {
    DWORD pid = 0;
    GetWindowThreadProcessId(GetForegroundWindow(), &pid);
    return pid == GetCurrentProcessId();
}

bool g_padSeen = true;   // the last input came from the pad (guide glyphs: Xbox, else mouse / keyboard); owner plays on a pad
constexpr uint16_t kPadRight = 0x0008, kPadA = 0x1000, kPadB = 0x2000, kPadY = 0x8000;  // XInput button bits
// Controller (owner plays on an Xbox pad): MHW's default layout. Read like native controller input, focus or not.
bool g_padSwitchHeld = false;
int PadSwitchPresses(bool menuOpen) {
    arena2d::Pad st;
    const bool held = !menuOpen && arena2d::ReadPad(st) && (st.buttons & kPadRight);
    const bool press = held && !g_padSwitchHeld;
    g_padSwitchHeld = held;
    return press ? 1 : 0;
}

Input Read(bool menuOpen) {
    Input in;
    auto down = [](int vk) { return (GetAsyncKeyState(vk) & 0x8000) != 0; };
    arena2d::Pad gp;
    if (!menuOpen && arena2d::ReadPad(gp)) {
        in.lmb = (gp.buttons & kPadY) != 0;
        in.rmb = (gp.buttons & kPadB) != 0;
        in.space = (gp.buttons & kPadA) != 0;
        in.ctrl = gp.rightTrigger > 100;
        in.fire = gp.rightTrigger > 100;
        in.aim = gp.leftTrigger > 100;
        in.reload = in.lmb;
        in.ammoNext = in.aim && in.rmb;
        in.special = in.aim && (gp.buttons & 0x4000) != 0;
        in.item = (gp.buttons & 0x4000) != 0;  // X: Nightreign's use item (the flask)
        const float lx = float(gp.lx) / 32767.f, ly = float(gp.ly) / 32767.f;
        if (std::hypot(lx, ly) > 7849.f / 32767.f) { in.side = lx; in.fwd = ly; }  // XInput left-stick dead zone
        if (gp.buttons || gp.rightTrigger > 100 || in.side != 0 || in.fwd != 0) g_padSeen = true;
    }
    if (!menuOpen && GameFocused()) {
        in.lmb |= down(VK_LBUTTON);
        in.rmb |= down(VK_RBUTTON);
        in.ctrl |= down(VK_CONTROL);
        in.shift |= down(VK_SHIFT);
        in.space |= down(VK_SPACE);
        in.fire |= down(VK_LBUTTON);
        in.aim |= down(VK_RBUTTON);
        in.reload |= down('R');
        in.ammoNext |= down('E');
        in.special |= down('Q');
        in.item |= down('1');  // use flask
        const float kf = float(int(down('W')) - int(down('S'))), ks = float(int(down('D')) - int(down('A')));
        if (kf != 0 || ks != 0) { in.fwd = kf; in.side = ks; }
        if (down(VK_LBUTTON) || down(VK_RBUTTON) || down(VK_SPACE) || kf != 0 || ks != 0) g_padSeen = false;
    }
    for (const auto& i : g_injected) {
        if (i.delay > 0) continue;
        if (i.what == "lmb") in.lmb = true;
        else if (i.what == "rmb") in.rmb = true;
        else if (i.what == "both") in.lmb = in.rmb = true;
        else if (i.what == "ctrl") in.ctrl = true;
        else if (i.what == "shift") in.shift = true;
        else if (i.what == "space") in.space = true;
        else if (i.what == "x") in.item = true;
        else if (i.what == "fire") in.fire = true;
        else if (i.what == "aim") in.aim = true;
        else if (i.what == "reload") in.reload = true;
        else if (i.what == "ammo") in.ammoNext = true;
        else if (i.what == "special") in.special = true;
        else if (i.what == "ys") { in.lmb = true; in.fwd = 1; }
        else if (i.what == "w") in.fwd = 1;
        else if (i.what == "s") in.fwd = -1;
        else if (i.what == "a") in.side = -1;
        else if (i.what == "d") in.side = 1;
    }
    return in;
}

// ---- state -------------------------------------------------------------------------------------------------------
// MONSTER HUNTER: WORLD's Great Sword, 1:1 (owner 2026-11-29). The moves are MHW's own action graph
// (hm/wp/wp00/wp00_action.fsm) with the motions, link motions and combo timings measured in the reference lab with a
// virtual pad, compiled by tools/weapons/mhw_gs_moveset.py into data "moves":
//   graph nodes: a role (clip) + edges {Y, B, YB, A, YS (Y with the stick held)} -> {earliest time, target}; a link
//   node plays its clip and goes on to "next" (another node, or "charge:<stage>");
//   charges: MHW's hold loops (animation-tree neutral child), levels by time from the wind-up / entry link, the Lv3
//   pose at 2.035 s, auto release at 3.0 s as Lv2, B held a few frames = Tackle into the next stage;
//   neutral (idle / walk), the wind-up (Y held 0.534 s -> charge, released -> Overhead Slash entered at frame 11),
//   rolls (early / late follow-ups), guard (RT) with the kick.
// Every input pressed during an action is buffered and runs at its combo point (MHW queues inputs the same way).
enum class Mode { None, Draw, Neutral, Walk, Windup, Charge, Node, Dodge, Guard, Heal };

struct State {
    int serial = 0;            // bumped by every Play (a replayed role is a new attack)
    int32_t weapon = 0;        // the MHW weapon this state belongs to (switching between two MHW weapons resets)
    // generic graph runner (GraphTick)
    std::string gbuf;          // buffered press: base token ("Y", "RT+B" ...)
    std::string gbufStick;     // stick direction at that press (F / B / L / R, "" none)
    float gbufAt = 0;
    std::string gholdBase;     // the buttons held since the last press (hold / release links)
    float gholdT = 0;
    bool active = false;
    bool drawn = false;
    Mode mode = Mode::None;
    std::string node;          // graph node (Mode::Node)
    std::string role;          // playing MHW role ("" = none yet)
    int32_t anim = -1;
    float t = 0;               // time in the current role
    float length = 0;          // engine length of the current clip (0 until known)
    int stage = 0;             // charge stage (0 Charged / 1 Strong / 2 True) being charged
    float chargeT = 0;         // charge clock (from the wind-up / entry link)
    bool chargeClock = false;  // the clock runs (wind-up, entry links, hold)
    bool overShown = false;
    int shownLevel = 0;
    int relLevel = 1;          // level of the last charged slash (Strong Wide Slash variant)
    float bHeld = 0;           // B held during a charge (MHW ignores 1-2 frame taps)
    char buffered = 0;         // input pressed during the action: Y B X(=Y+B) A S(=Y + stick)
    float bufferedAt = 0;
    float turnLeft = 0, turnYaw = 0;
    std::string guide = "neutral";
    char dodgeIn = 0;          // roll follow-up: Y / B, and when it was pressed
    float dodgeInAt = 0;
    int guardPhase = 0;        // 0 start, 1 hold, 2 end
    int healPhase = 0;         // flask: 1 sheathe, 2 native drink, 3 draw
    int healTries = 0;         // presses repeated for the flask
    float healT = 0;
    bool healSeen = false;
    Input prev;
    int32_t externalAnim = -1; // a native animation (hit reaction ...) the controller waits out
    float externalT = 0;
};
State g;
bool g_healing = false;        // the right slot shows "unarmed" while the native flask animation plays

float Wrap(float a) {
    while (a > kPi) a -= 2 * kPi;
    while (a < -kPi) a += 2 * kPi;
    return a;
}

// world yaw of the stick / WASD direction relative to the camera, nullopt without input
std::optional<float> InputYaw(const Input& in, uintptr_t player) {
    if (in.fwd == 0 && in.side == 0) return std::nullopt;
    const auto pos = game::Position(player);
    const auto cam = game::MainCamera(pos ? &*pos : nullptr);
    if (!cam) return std::nullopt;
    float fx = cam->forward.x, fz = cam->forward.z, rx = cam->right.x, rz = cam->right.z;
    const float fl = std::hypot(fx, fz), rl = std::hypot(rx, rz);
    if (fl < 1e-4f || rl < 1e-4f) return std::nullopt;
    fx /= fl; fz /= fl; rx /= rl; rz /= rl;
    const float x = fx * in.fwd + rx * in.side, z = fz * in.fwd + rz * in.side;
    return std::atan2(-x, -z);  // Nightreign characters face -Z (root motion travels along -Z)
}

void TurnToward(uintptr_t player, float target, float maxRate, float dt) {
    const auto yaw = game::Yaw(player);
    if (!yaw) return;
    const float d = Wrap(target - *yaw);
    const float step = maxRate * dt;
    game::SetYaw(player, *yaw + std::clamp(d, -step, step));
}

// ---- sounds (mod/audio/mhw_gs, tools/weapons/mhw_gs_audio.py: MHW's own timeline sounds per motion) ---------------
struct SoundEvent { float t = 0; std::vector<std::wstring> files; float volume = 1; };
struct Sounds {
    bool loaded = false;
    std::map<std::string, std::vector<SoundEvent>> roles;
    std::array<std::vector<std::wstring>, 3> charge;
} g_sounds;
std::map<std::string, std::map<std::string, std::vector<SoundEvent>>> g_packs;  // generic weapons (tools/weapons/mhw_weapon_audio.py)
size_t g_soundNext = 0;   // next event of the current role

void LoadSounds(const std::wstring& root) {
    if (std::exchange(g_sounds.loaded, true)) return;
    const fs::path dir = fs::path(root) / "mod/audio/mhw_gs";
    try {
        const auto j = nlohmann::json::parse(std::ifstream(dir / "audio.json"));
        auto files = [&](const nlohmann::json& list) {
            std::vector<std::wstring> out;
            for (const auto& f : list) out.push_back((dir / f.get<std::string>()).wstring());
            return out;
        };
        for (const auto& [role, evs] : j.at("roles").items())
            for (const auto& e : evs) g_sounds.roles[role].push_back({e.value("t", 0.f), files(e.at("files")), e.value("volume", 1.f)});
        for (size_t k = 0; k < 3 && k < j.at("charge_levels").size(); ++k) g_sounds.charge[k] = files(j.at("charge_levels")[k]);
        log::Info("mhw_weapon: {} roles with MHW sounds", g_sounds.roles.size());
    } catch (const std::exception& e) {
        log::Warn("mhw_weapon: mod/audio/mhw_gs/audio.json unreadable ({}) - no MHW sounds", e.what());
    }
    for (const auto& c : Configs(root)) {
        if (!c.generic) continue;
        const fs::path pack = fs::path(root) / "mod/audio" / c.guidePrefix;
        try {
            const auto j = nlohmann::json::parse(std::ifstream(pack / "audio.json"));
            auto& roles = g_packs[c.guidePrefix];
            for (const auto& [role, evs] : j.at("roles").items())
                for (const auto& e : evs) {
                    SoundEvent se{e.value("t", 0.f), {}, e.value("volume", 1.f)};
                    for (const auto& f : e.at("files")) se.files.push_back((pack / f.get<std::string>()).wstring());
                    roles[role].push_back(std::move(se));
                }
        } catch (const std::exception& e) {
            log::Warn("mhw_weapon: {} has no sound pack ({})", c.guidePrefix, e.what());
        }
    }
    log::Info("mhw_weapon: sound packs for {} more MHW weapons", g_packs.size());
}

void PlayFile(const std::vector<std::wstring>& files, float volume) {
    if (files.empty()) return;
    static uint32_t seed = 12345;
    seed = seed * 1664525u + 1013904223u;
    // MHW's banks are mixed hot (the MHW monster packs play at 0.3); the hunter's own sounds sit a little above them
    constexpr float kMhwGain = 0.45f;
    audio::PlayVoice(files[(seed >> 8) % files.size()], volume * kMhwGain, 1.f, false);
}

// fire the current role's sounds up to clip time `t`
void SoundTick(const Config& c, float t) {
    static float last = 0;
    if (t < last - 0.05f) g_soundNext = 0;  // a looping clip started over
    last = t;
    const auto& roles = c.generic ? g_packs[c.guidePrefix] : g_sounds.roles;
    const auto it = roles.find(g.role);
    if (it == roles.end()) return;
    while (g_soundNext < it->second.size() && it->second[g_soundNext].t <= t) {
        PlayFile(it->second[g_soundNext].files, it->second[g_soundNext].volume);
        ++g_soundNext;
    }
}

// ---- effects: slash trail + charge glints at the sword (mod/mhw_gs/blade.json, tools/weapons/mhw_gs_blade.py) ------
struct Blade { bool loaded = false; float fps = 30; std::map<std::string, std::vector<std::array<float, 6>>> roles; } g_blade;
// generic weapons (tools/weapons/mhw_weapon_blade.py): roles "<data stem>/<role>", the left piece "<data stem>/<role>/L"
std::string BladeKey(const Config& c) { return c.generic ? c.guidePrefix + "/" + g.role : g.role; }
struct TrailPoint { game::Vec3 base, tip; float age = 0; };
std::vector<TrailPoint> g_trail, g_trailLeft;
struct Flash { std::string tex; float size = 1, life = 0.3f, age = 0; float along = 0.7f; ImU32 color = 0; bool ring = false; };
std::vector<Flash> g_flashes;
std::array<game::Vec3, 2> g_bladeNow{};   // last world base / tip
bool g_bladeValid = false;
float g_fxSpeed = 1;      // lab "mhw fxspeed <f>": effect clock (agent screenshots of 0.3 s flashes)
bool g_menuOpen = false;

void LoadBlade(const std::wstring& root) {
    if (std::exchange(g_blade.loaded, true)) return;
    try {
        const auto j = nlohmann::json::parse(std::ifstream(fs::path(root) / "mod/mhw_gs/blade.json"));
        g_blade.fps = j.value("fps", 30.f);
        for (const auto& [role, frames] : j.at("roles").items())
            for (const auto& f : frames) g_blade.roles[role].push_back({f[0], f[1], f[2], f[3], f[4], f[5]});
    } catch (const std::exception& e) {
        log::Warn("mhw_weapon: mod/mhw_gs/blade.json unreadable ({}) - no sword effects", e.what());
    }
    for (const auto& c : Configs(root)) {
        if (!c.generic) continue;
        try {
            const auto j = nlohmann::json::parse(std::ifstream(fs::path(root) / "mod/mhw_gs" / ("blade_" + c.guidePrefix + ".json")));
            for (const auto& [role, frames] : j.at("roles").items())
                for (const auto& f : frames)
                    for (size_t o = 0; o + 6 <= f.size(); o += 6)
                        g_blade.roles[c.guidePrefix + "/" + role + (o ? "/L" : "")].push_back({f[o], f[o + 1], f[o + 2], f[o + 3], f[o + 4], f[o + 5]});
        } catch (const std::exception& e) {
            log::Warn("mhw_weapon: {} has no blade tracks ({})", c.guidePrefix, e.what());
        }
    }
}

// the sword's base / tip in world space at clip time t of the current role
bool BladeAt(uintptr_t player, const std::string& key, float t, game::Vec3& base, game::Vec3& tip) {
    const auto it = g_blade.roles.find(key);
    const auto pos = game::Position(player);
    const auto yaw = game::Yaw(player);
    if (it == g_blade.roles.end() || it->second.empty() || !pos || !yaw) return false;
    const auto& fr = it->second;
    const float f = std::clamp(t * g_blade.fps, 0.f, float(fr.size() - 1));
    const size_t i = size_t(f);
    const size_t j = std::min(i + 1, fr.size() - 1);
    const float w = f - float(i);
    const float c = std::cos(*yaw), s = std::sin(*yaw);
    auto world = [&](int o) {
        const float lx = fr[i][o] + (fr[j][o] - fr[i][o]) * w, ly = fr[i][o + 1] + (fr[j][o + 1] - fr[i][o + 1]) * w,
                    lz = fr[i][o + 2] + (fr[j][o + 2] - fr[i][o + 2]) * w;
        return game::Vec3{pos->x + lx * c + lz * s, pos->y + ly, pos->z - lx * s + lz * c};
    };
    base = world(0);
    tip = world(3);
    return true;
}

// ---- button guide + effect draw list, handed to the render thread -------------------------------------------------
struct GuideButton { std::string pad, kbm, mod; };
struct GuideLine { std::string text; std::string join; std::vector<GuideButton> buttons; };
struct Guide { bool loaded = false; std::string hold = "(Hold)"; std::map<std::string, std::vector<GuideLine>> sets; } g_guide;
struct FxQuad { std::wstring tex; ImVec2 p[4]; ImU32 color; };
struct HudSnap { bool on = false; bool pad = false; std::vector<GuideLine> lines; std::vector<FxQuad> fx; float gauge = -1, auraLeft = 1; int aura = 0; } g_hudSnap;
std::mutex g_hudMutex;
std::atomic<float> g_screenW{1920}, g_screenH{1080};
std::wstring g_hudDir;

void LoadGuide(const std::wstring& root) {
    if (std::exchange(g_guide.loaded, true)) return;
    g_hudDir = (fs::path(root) / "mod/mhw_gs").wstring();
    try {
        const auto j = nlohmann::json::parse(std::ifstream(fs::path(root) / "mod/mhw_gs/guide.json"));
        g_guide.hold = j.value("hold", std::string("(Hold)"));
        for (const auto& [name, lines] : j.at("sets").items())
            for (const auto& l : lines) {
                GuideLine gl{l.value("text", std::string()), l.value("join", std::string("+")), {}};
                for (const auto& b : l.at("buttons")) gl.buttons.push_back({b.value("pad", ""), b.value("kbm", ""), b.value("mod", "")});
                g_guide.sets[name].push_back(std::move(gl));
            }
    } catch (const std::exception& e) {
        log::Warn("mhw_weapon: mod/mhw_gs/guide.json unreadable ({}) - no button guide", e.what());
    }
    // generic MHW weapons (tools/weapons/mhw_weapon_hud.py): sets "<data stem>:a<action id>"
    std::error_code ec;
    for (const auto& f : fs::directory_iterator(fs::path(root) / "mod/mhw_gs", ec)) {
        const auto n = f.path().filename().string();
        if (!n.starts_with("guide_") || !n.ends_with(".json")) continue;
        try {
            const auto j = nlohmann::json::parse(std::ifstream(f.path()));
            for (const auto& [name, lines] : j.at("sets").items())
                for (const auto& l : lines) {
                    GuideLine gl{l.value("text", std::string()), l.value("join", std::string("+")), {}};
                    for (const auto& b : l.at("buttons")) gl.buttons.push_back({b.value("pad", ""), b.value("kbm", ""), b.value("mod", "")});
                    g_guide.sets[name].push_back(std::move(gl));
                }
        } catch (const std::exception& e) {
            log::Warn("mhw_weapon: {} unreadable ({})", n, e.what());
        }
    }
}

std::string GuideSet() { return g.guide; }

bool Play(const Config& c, uintptr_t player, const std::string& role) {
    const auto it = c.anim.find(role);
    if (it == c.anim.end()) {
        log::Warn("mhw_weapon: no motion for role {}", role);
        return false;
    }
    const bool ok = game::RequestAnimation(player, it->second);
    g.role = role;
    g.anim = it->second;
    ++g.serial;
    g.t = 0;
    g.length = 0;
    g.buffered = 0;
    g_soundNext = 0;
    g_trail.clear(); g_trailLeft.clear();
    log::Info("mhw_weapon: {} ({}){}", role, it->second, ok ? "" : " REFUSED");
    return ok;
}

int Level(const Config& c, float t) {
    int lv = 0;
    for (float l : c.levels) if (t >= l) ++lv;
    return lv;
}

void EnterCharge(const Config& c, uintptr_t player, int stage) {
    g.mode = Mode::Charge;
    g.stage = std::clamp(stage, 0, 2);
    g.chargeClock = true;  // keeps running from the wind-up / entry link
    g.overShown = false;
    g.bHeld = 0;
    g.guide = c.chargeGuide[size_t(g.stage)];
    Play(c, player, c.holdRole[size_t(g.stage)]);
    g.drawn = true;
}

void Dodge(const Config& c, uintptr_t player, std::optional<float> dir) {
    // MHW rolls toward the stick with one roll motion (lab: left / right / back all play motion 11 after a turn)
    if (dir) game::SetYaw(player, *dir);
    g.mode = Mode::Dodge;
    g.dodgeIn = 0;
    g.turnLeft = 0;
    g.chargeClock = false;
    g.guide = "dodge";
    Play(c, player, "dodge");
}

void Windup(const Config& c, uintptr_t player, std::optional<float> dir) {
    g.mode = Mode::Windup;
    g.stage = 0;
    g.chargeT = 0;
    g.chargeClock = true;
    g.shownLevel = 0;
    g.guide = "charge";
    if (dir) { g.turnYaw = *dir; g.turnLeft = 0.18f; }
    Play(c, player, "idle_to_charge");
}

// a graph node: its clip; links continue to "next"; "dodge" / "charge:<n>" / "strong_wide" are resolved here
void GoNode(const Config& c, uintptr_t player, const std::string& name, std::optional<float> dir) {
    if (name == "dodge") { Dodge(c, player, dir); return; }
    if (name.starts_with("charge:")) { EnterCharge(c, player, std::stoi(name.substr(7))); return; }
    std::string n = name == "strong_wide" ? std::format("strong_wide_lv{}", std::clamp(g.relLevel, 1, 3)) : name;
    const auto it = c.graph.find(n);
    if (it == c.graph.end()) { log::Warn("mhw_weapon: no graph node {}", n); return; }
    g.mode = Mode::Node;
    g.node = n;
    if (!it->second.guide.empty()) g.guide = it->second.guide;
    if (it->second.next.starts_with("charge:")) {  // an entry link: the charge clock starts with the link
        if (n != "charge_entry") { g.chargeT = 0; g.shownLevel = 0; }  // (the wind-up's clock runs on into 125)
        g.chargeClock = true;
        g.stage = std::stoi(it->second.next.substr(7));
        g.guide = c.chargeGuide[size_t(std::clamp(g.stage, 0, 2))];
    } else if (n != "charge_entry") {
        g.chargeClock = false;
    }
    if (dir && it->second.next.empty()) { g.turnYaw = *dir; g.turnLeft = 0.18f; }  // MHW aims an attack at its start
    Play(c, player, it->second.role);
    g.drawn = true;
}

void Release(const Config& c, uintptr_t player, int level) {
    g.relLevel = std::max(level, 1);
    g.chargeClock = false;
    GoNode(c, player, c.releaseRole[size_t(g.stage)][size_t(std::clamp(level, 0, 3))], std::nullopt);
}

void Neutral(const Config& c, uintptr_t player, std::optional<float> dir);

// ---- generic MHW weapons: MHW's own action graph (tools/weapons/mhw_weapon_moveset.py) ---------------------------
// A press is buffered and taken at the first matching link's combo point ("at"); a link gated by the stick wins over
// a plain one when the stick points that way (MHW's triangle + lever / circle + back); "~" links fire once the buttons
// have been held 0.2 s, "^" links when they are let go; a node with no matching link plays out and hands over to its
// "auto" link (MHW's action-end transitions) or back to neutral, where the pending press starts the next move.
std::string StickDir(uintptr_t player, std::optional<float> dir) {
    if (!dir) return {};
    const auto yaw = game::Yaw(player);
    if (!yaw) return "F";
    const float rel = Wrap(*dir - *yaw);
    const float a = std::abs(rel);
    if (a < 0.785f) return "F";
    if (a > 2.356f) return "B";
    return rel > 0 ? "L" : "R";  // yaw grows counter-clockwise (characters face -Z)
}

// ---- the Long Sword's Spirit Gauge (values: weapon_mechanics.json, read from MHW's own parameters / measured) -------
struct Mech {
    float gauge = 0;          // 0..1
    int aura = 0;             // 0 none, 1 white, 2 yellow, 3 red
    float auraLeft = 1, grace = 0, idle = 0;
    bool foresight = false;   // Foresight Slash connected: its Roundslash needs no gauge
    float chargeT = 0;        // Hammer: how long the charge has been held
    bool charging = false, buff = false;  // buff = Power Charge
    bool demon = false, arch = false;     // Dual Blades: Demon Mode; Demon Gauge once full, until it is empty
    float staminaOwed = 0;
} g_mech;                     // of the weapon in hand
std::map<std::string, Mech> g_mechs;  // gauges of the weapons put away
std::string g_mechOf;

int NodeAction(const Config& c, const std::string& name) {
    const auto it = c.gnodes.find(name);
    return it == c.gnodes.end() ? -1 : it->second.action;
}

int ChargeLevel(const Config& c) {
    return g_mech.chargeT >= c.charge.at[2] ? 3 : g_mech.chargeT >= c.charge.at[1] ? 2 : 1;
}

// may this link be taken? (MHW's own state conditions; unknown ones count as met)
int g_hitSerial = -1;  // the action whose hit window last landed

bool FlagsMet(const Config& c, const Config::GEdge& e) {
    for (const auto& f : e.flags)
        if (f.starts_with("攻撃ヒット") && g_hitSerial != g.serial) return false;  // Big Bang and the like: only after a hit
    if (c.charge.on)
        for (const auto& f : e.flags) {
            if (f.starts_with("溜めLV") && f.back() - '0' != ChargeLevel(c)) return false;
            if (f.starts_with("バフ中") && !g_mech.buff) return false;
        }
    if (c.demon.on)
    {
        const auto has = [&](const char* k) { return std::find(e.flags.begin(), e.flags.end(), k) != e.flags.end(); };
        const bool demon = has("鬼人化"), arch = has("鬼人強化"), archOn = g_mech.arch && !g_mech.demon;
        if (has("非鬼人化") && g_mech.demon) return false;
        if (demon && arch ? !(g_mech.demon || archOn) : (demon && !g_mech.demon) || (arch && !archOn)) return false;  // both named: either will do
    }
    if (!c.spirit.on) return true;
    for (const auto& f : e.flags) {
        if (f.starts_with("見切り回避成功") && !g_mech.foresight) return false;
        if (f.starts_with("オーラレベル白以上") && g_mech.aura < 1) return false;
        if (f.starts_with("オーラレベル赤以上") && g_mech.aura < 3) return false;
        if (f.starts_with("練気ゲージ判定(必殺") && g_mech.aura < 1) return false;
        if (f.starts_with("練気ゲージ判定(気刃") && !g_mech.foresight) {
            const auto cost = c.spirit.cost.find(NodeAction(c, e.to));
            if (cost != c.spirit.cost.end() && g_mech.gauge + 1e-4f < cost->second) return false;
        }
    }
    return true;
}

void MechStart(const Config& c, int action) {  // a graph action begins
    if (c.charge.on) {
        const bool charging = c.charge.actions.contains(action) || action == c.charge.buff;
        if (charging && !g_mech.charging) g_mech.chargeT = 0;
        g_mech.charging = charging;
        if (action == c.charge.buff) { g_mech.buff = true; log::Info("mhw_weapon: power charge on"); }
    }
    if (c.demon.on) {
        if (action == c.demon.enter) { g_mech.demon = true; log::Info("mhw_weapon: demon mode on"); }
        else if (c.demon.leave.contains(action)) { g_mech.demon = false; log::Info("mhw_weapon: demon mode off, gauge {:.2f}", g_mech.gauge); }
        else if (!g_mech.demon && g_mech.arch && c.demon.archActions.contains(action)) g_mech.gauge -= c.demon.archCost;
    }
    if (!c.spirit.on) return;
    g_mech.idle = 0;
    const auto cost = c.spirit.cost.find(action);
    if (action == c.spirit.foresight) g_mech.gauge = 0;
    else if (cost != c.spirit.cost.end() && !(action == c.spirit.raise && g_mech.foresight)) g_mech.gauge = std::max(0.f, g_mech.gauge - cost->second);
    if (action != c.spirit.raise) g_mech.foresight = false;
}

void MechHit(const Config& c) {  // the current action's hit window landed on a target
    g_hitSerial = g.serial;
    if (c.demon.on && g_mech.demon) {
        g_mech.gauge = std::min(1.f, g_mech.gauge + c.demon.gain);
        if (g_mech.gauge >= 1.f && !g_mech.arch) { g_mech.arch = true; log::Info("mhw_weapon: demon gauge full (archdemon)"); }
    }
    if (!c.spirit.on || g.mode != Mode::Node) return;
    const int action = NodeAction(c, g.node);
    static int s_raised = -1;
    if (action == c.spirit.raise) {
        if (s_raised == g.serial) return;  // once per slash, however many targets
        s_raised = g.serial;
        g_mech.gauge = 0;
        g_mech.aura = std::min(3, g_mech.aura + 1);
        g_mech.auraLeft = 1;
        g_mech.grace = c.spirit.grace;
        g_mech.foresight = false;
        log::Info("mhw_weapon: spirit aura {}", g_mech.aura);
    } else if (action == c.spirit.foresight) {
        g_mech.foresight = true;
    } else if (!c.spirit.noGain.contains(action)) {
        const auto it = c.spirit.gain.find(action);
        g_mech.gauge = std::min(1.f, g_mech.gauge + (it != c.spirit.gain.end() ? it->second : c.spirit.gainDefault));
        log::Info("mhw_weapon: spirit gauge {:.3f} (action {})", g_mech.gauge, action);
    }
}

bool g_blocked = false;  // a hit landed on the raised shield (cleared when the shield goes up)

// The shield is up: one damage-cut effect (6 s, renewed after 4) that is taken off when the shield drops. Renewing a
// 0.25 s effect left unprotected moments: an effect that is still running does not restart (full hits, 2026-12-22).
int32_t g_guardOn = 0;    // the effect currently on the player
float g_guardAge = 0;

void GuardDrop(uintptr_t player) {
    if (g_guardOn) game::RemoveSpEffect(player, g_guardOn);
    g_guardOn = 0;
}

void GuardTick(const Config& c, uintptr_t player, float dt) {
    static int s_serial = -1, s_hp = 0;
    static float s_wait = 0, s_rel = 0, s_dist = 0;  // nearest enemy's bearing / distance
    static bool s_front = true;
    g_guardAge += dt;
    s_wait -= dt;
    const auto it = c.guardEffect && g.mode == Mode::Node ? c.gnodes.find(g.node) : c.gnodes.end();
    if (it == c.gnodes.end() || !it->second.guard) { GuardDrop(player); s_wait = 0; return; }
    if (const auto hp = game::Hp(player)) {
        if (s_serial != g.serial) { s_serial = g.serial; g_blocked = false; }
        else if ((*hp)[0] < s_hp) {  // only a hit taken on the shield counts (and may set off a counter)
            if (g_guardOn) g_blocked = true;
            log::Info("mhw_weapon: {} ({} hp, enemy {:.0f} deg off the front at {:.1f} m)", g_guardOn ? "blocked a hit" : "hit past the shield",
                      s_hp - (*hp)[0], s_rel * 180 / kPi, s_dist);
        }
        s_hp = (*hp)[0];
    }
    if (s_wait <= 0) {  // MHW blocks from the front only
        s_wait = 0.1f;
        const auto me = game::Position(player);
        const auto yaw = game::Yaw(player);
        if (!me || !yaw) return;
        auto all = game::chars::All();
        if (all.empty()) { game::chars::Discover(); all = game::chars::All(); }
        float best = 1e9f, rel = 0;
        for (const auto& a : all) {
            if (a.player || a.chr == player || a.hp <= 0) continue;
            const float dx = a.pos.x - me->x, dz = a.pos.z - me->z, d = std::hypot(dx, dz);
            if (d > 0.05f && d < best) { best = d; rel = std::abs(Wrap(std::atan2(-dx, -dz) - *yaw)); }  // characters face -Z; 0 m = the hunter's own helper
        }
        s_rel = rel, s_dist = best;
        // about 100 degrees to either side. Closer than a big monster's own body its middle says nothing about where the
        // hit comes from: guarded.
        s_front = best > 1e8f || best <= 3.5f || rel <= 1.75f;
    }
    if (!s_front) { GuardDrop(player); return; }
    if (g_guardOn && g_guardAge < 4.f) return;
    const bool renew = g_guardOn != 0;
    GuardDrop(player);
    if (game::ApplySpEffect(player, c.guardEffect)) g_guardOn = c.guardEffect, g_guardAge = 0;
    if (!renew) log::Info("mhw_weapon: guard effect {} {}", c.guardEffect, g_guardOn ? "on" : "could not be applied");
}

void MechTick(const Config& c, uintptr_t player, float dt) {
    GuardTick(c, player, dt);
    if (g_mechOf != c.file) {  // each weapon keeps its own gauge; Demon Mode and Power Charge end when it is put away
        if (!g_mechOf.empty()) {
            g_mech.demon = g_mech.buff = g_mech.charging = g_mech.foresight = false;
            g_mechs[g_mechOf] = g_mech;
        }
        g_mech = g_mechs[c.file];
        g_mechOf = c.file;
    }
    if (c.charge.on) {
        if (g.mode != Mode::Node) g_mech.charging = false;
        else if (g_mech.charging && (c.charge.clockRole.empty() || g.role == c.charge.clockRole)) g_mech.chargeT += dt;
    }
    if (c.demon.on) {
        if (g_mech.demon) {
            if (const auto st = game::Stamina(player)) {
                g_mech.staminaOwed += c.demon.stamina * float((*st)[1]) * dt;
                if (const int whole = int(g_mech.staminaOwed); whole > 0) { g_mech.staminaOwed -= float(whole); game::SetStamina(player, std::max(0, (*st)[0] - whole)); }
                if ((*st)[0] <= 0) { g_mech.demon = false; log::Info("mhw_weapon: demon mode off (stamina), gauge {:.2f}", g_mech.gauge); }
            }
        } else if (g_mech.arch) {
            g_mech.gauge -= c.demon.drain * dt;
        }
        if (g_mech.arch && g_mech.gauge <= 0) { g_mech.arch = false; log::Info("mhw_weapon: archdemon ends"); }
        g_mech.gauge = std::max(0.f, g_mech.gauge);
    }
    if (!c.spirit.on) return;
    if (g.mode == Mode::Node) g_mech.idle = 0;
    else if ((g_mech.idle += dt) >= c.spirit.drainEvery) { g_mech.idle = 0; g_mech.gauge = std::max(0.f, g_mech.gauge - c.spirit.drain); }
    if (!g_mech.aura) return;
    if (g_mech.grace > 0) { g_mech.grace -= dt; return; }
    g_mech.auraLeft -= dt / std::max(1.f, c.spirit.seconds[size_t(g_mech.aura)]);
    if (g_mech.auraLeft <= 0) { --g_mech.aura; g_mech.auraLeft = 1; log::Info("mhw_weapon: spirit aura fades to {}", g_mech.aura); }
}

float MechDamage(const Config& c) {
    return (c.spirit.on ? c.spirit.mult[size_t(g_mech.aura)] : 1.f) * (c.charge.on && g_mech.buff ? c.charge.mult : 1.f);
}

const Config::GEdge* MatchEdge(const Config& c, const Config::GNode& node, const std::string& base, const std::string& stick, bool hold,
                               bool release) {
    const Config::GEdge* best = nullptr;
    int bestScore = -1;
    for (const auto& e : node.edges) {
        if (e.base != base || e.hold != hold || e.release != release || !FlagsMet(c, e)) continue;
        int score = 0;
        if (!e.stick.empty()) {
            if (stick.empty()) continue;
            if (e.stick == "S") score = 1;
            else if (e.stick == stick) score = 2;
            else continue;
        }
        if (score > bestScore) { best = &e; bestScore = score; }
    }
    return best;
}

void Dodge(const Config& c, uintptr_t player, std::optional<float> dir);

void GoGraph(const Config& c, uintptr_t player, const std::string& name, std::optional<float> dir) {
    const auto it = c.gnodes.find(name);
    if (it == c.gnodes.end()) { log::Warn("mhw_weapon: no graph node {}", name); g.mode = Mode::Neutral; g.role.clear(); return; }
    if (name == c.gstart) { g.mode = Mode::Neutral; g.node.clear(); Play(c, player, "idle_drawn"); return; }
    g.mode = Mode::Node;
    g.node = name;
    if (dir) { g.turnYaw = *dir; g.turnLeft = 0.18f; }
    MechStart(c, it->second.action);
    log::Info("mhw_weapon: graph {} '{}'", name, it->second.name);
    g.guide = c.guidePrefix + ":a" + std::to_string(it->second.action);
    Play(c, player, it->second.role);
    g.gholdT = 0;
    g.drawn = true;
}

void GraphTick(const Config& c, uintptr_t player, const Input& in, std::optional<float> dir, float dt, bool clipEnded,
               std::optional<uintptr_t> gd) {
    // this frame's press: face buttons (with RT held = "RT+..."), RT alone, A
    const bool yDown = in.lmb && !g.prev.lmb, bDown = in.rmb && !g.prev.rmb, aDown = in.space && !g.prev.space;
    const bool rtDown = in.ctrl && !g.prev.ctrl;
    std::string press;
    if (yDown || bDown) {
        const std::string face = std::string(in.lmb ? "Y" : "") + (in.rmb ? "B" : "");
        press = (in.ctrl ? "RT+" : "") + face;
    } else if (rtDown) {
        press = "RT";
    } else if (aDown) {
        press = "A";
    }
    const std::string stick = StickDir(player, dir);
    // Y and B rarely go down on the same frame: MHW still reads Y+B. When the first of the two already started its own move,
    // go back to where it came from and take the Y+B link there.
    static float s_now = 0;
    static struct { std::string press, source; float at = -1, t = 0; } s_first;
    s_now += dt;
    if (!press.empty()) {
        const std::string rt = press.starts_with("RT+") ? "RT+" : "", face = press.substr(rt.size());
        const std::string first = s_first.press.starts_with("RT+") ? s_first.press.substr(3) : s_first.press;
        const bool pair = s_now - s_first.at < 0.12f && (first == "Y" || first == "B") && (face == "YB" || (face != first && (face == "Y" || face == "B")));
        if (pair) press = rt + "YB";
        if (pair && !s_first.source.empty()) {
            const auto src = c.gnodes.find(s_first.source);
            const auto* e = src == c.gnodes.end() ? nullptr : MatchEdge(c, src->second, press, stick, false, false);
            const float t = s_first.t;
            s_first = {};
            if (e && (src->first == c.gstart || t + 0.12f >= e->at)) { g.gbuf.clear(); GoGraph(c, player, e->to, dir); return; }
        } else {
            s_first = {press, {}, s_now, 0};
        }
        // Y then B within 0.12 s (or the reverse) is MHW's Y+B
        if (g.t - g.gbufAt < 0.12f) {
            if ((press == "B" && g.gbuf == "Y") || (press == "Y" && g.gbuf == "B")) press = "YB";
            if ((press == "RT+B" && g.gbuf == "RT+Y") || (press == "RT+Y" && g.gbuf == "RT+B")) press = "RT+YB";
        }
        g.gbuf = press;
        g.gbufStick = stick;
        g.gbufAt = g.t;
    }
    // held buttons (hold / release links)
    std::string held = in.ctrl ? "RT" : "";
    const std::string hface = std::string(in.lmb ? "Y" : "") + (in.rmb ? "B" : "");
    if (!hface.empty()) held = held.empty() ? hface : held + "+" + hface;
    const bool released = !g.gholdBase.empty() && held != g.gholdBase && g.gholdT > 0.15f;
    const std::string releasedBase = released ? g.gholdBase : std::string();
    if (held == g.gholdBase && !held.empty()) g.gholdT += dt;
    else { g.gholdBase = held; g.gholdT = 0; }

    auto fromNeutral = [&]() -> bool {  // a press in neutral: the start node's links
        if (g.gbuf.empty()) return false;
        const auto st = c.gnodes.find(c.gstart);
        if (st == c.gnodes.end()) return false;
        const std::string b = g.gbuf;
        if (b == s_first.press) { s_first.source = c.gstart; s_first.t = 0; }
        g.gbuf.clear();
        if (b == "A") { Dodge(c, player, dir); return true; }
        if (const auto* e = MatchEdge(c, st->second, b, g.gbufStick, false, false)) { GoGraph(c, player, e->to, dir); return true; }
        return false;
    };

    switch (g.mode) {
    case Mode::Node: {
        const auto it = c.gnodes.find(g.node);
        if (it == c.gnodes.end()) { g.mode = Mode::Neutral; break; }
        const auto& node = it->second;
        if (!g.gbuf.empty() && g.gbuf != "A") {
            const auto* e = MatchEdge(c, node, g.gbuf, g.gbufStick, false, false);
            if (!e && g.gbuf.starts_with("RT+")) e = MatchEdge(c, node, g.gbuf.substr(3), g.gbufStick, false, false);  // MHW's face-button links do not mind RT
            if (e && g.t >= e->at) {
                if (g.gbuf == s_first.press) { s_first.source = g.node; s_first.t = g.t; }
                g.gbuf.clear(); GoGraph(c, player, e->to, dir); break; }
        }
        if (!g.gholdBase.empty() && g.gholdT >= 0.2f)
            if (const auto* e = MatchEdge(c, node, g.gholdBase, stick, true, false); e && g.t >= e->at) { GoGraph(c, player, e->to, dir); break; }
        // a charge is let go whenever RT is up, also when it was released while one charging clip gave way to the next
        if (c.charge.on && g_mech.charging && !in.ctrl)
            if (const auto* e = MatchEdge(c, node, "RT", {}, false, true); e && g.t >= e->at) { GoGraph(c, player, e->to, std::nullopt); break; }
        if (released)
            if (const auto* e = MatchEdge(c, node, releasedBase, {}, false, true); e) { GoGraph(c, player, e->to, std::nullopt); break; }
        const auto free = c.freeAt.find(g.role);
        if (g.gbuf == "A") {  // MHW's roll out of a move: its own A link, else from the move's free point
            const auto* e = MatchEdge(c, node, "A", stick, false, false);
            const float at = e ? e->at : (free != c.freeAt.end() ? free->second : g.length * 0.7f);
            if (g.t >= at && (e || g.length > 0)) {
                g.gbuf.clear();
                if (e) GoGraph(c, player, e->to, dir);
                else Dodge(c, player, dir);
                break;
            }
        }
        // the shield comes down whenever RT is up; a guard thrust finishes first
        if (node.guard && g_blocked) {  // a counter stance answers the hit it blocked
            g_blocked = false;
            if (const auto* e = MatchEdge(c, node, "HIT", {}, false, false)) { GoGraph(c, player, e->to, std::nullopt); break; }
        }
        if (node.guard && !(in.ctrl && in.rmb))
            if (const auto* e = MatchEdge(c, node, "RT+B", {}, false, true); e && g.t >= e->at) { GoGraph(c, player, e->to, std::nullopt); break; }
        if (node.guard && !in.ctrl && !c.attackWindows.contains(g.role)) {
            if (const auto* e = MatchEdge(c, node, "RT", {}, false, true)) GoGraph(c, player, e->to, std::nullopt);
            else { g.role.clear(); g.mode = Mode::Neutral; Neutral(c, player, dir); }
            break;
        }
        const bool moveCancel = dir && !node.guard && g.gbuf.empty() && free != c.freeAt.end() && g.t >= free->second;
        if (clipEnded || moveCancel) {
            if (clipEnded && !node.autoNext.empty() && !moveCancel) { GoGraph(c, player, node.autoNext, node.autoNext == g.node ? dir : std::nullopt); break; }  // a rush can be steered
            g.role.clear();
            g.mode = Mode::Neutral;
            if (!fromNeutral()) Neutral(c, player, dir);
        }
        break;
    }
    case Mode::Dodge:
        if (g.length > 0 && g.t >= g.length * 0.75f && !g.gbuf.empty()) { g.role.clear(); g.mode = Mode::Neutral; fromNeutral(); break; }
        if (clipEnded || (dir && g.length > 0 && g.t >= g.length * 0.8f)) { g.role.clear(); Neutral(c, player, dir); }
        break;
    default:
        if (in.item && !g.prev.item && gd) {  // the flask, as for the Great Sword
            g.mode = Mode::Heal;
            g.healPhase = 1;
            g.healT = 0;
            g.guide.clear();
            Play(c, player, "sheathe");
            break;
        }
        if (fromNeutral()) break;
        if (!g.gholdBase.empty() && g.gholdT >= 0.2f) {  // a hold from neutral (MHW's held-RT guards ...)
            const auto st = c.gnodes.find(c.gstart);
            if (st != c.gnodes.end())
                if (const auto* e = MatchEdge(c, st->second, g.gholdBase, stick, true, false)) { GoGraph(c, player, e->to, dir); break; }
        }
        if (dir) TurnToward(player, *dir, 4.0f, dt);
        Neutral(c, player, dir);
        break;
    }
}

void Neutral(const Config& c, uintptr_t player, std::optional<float> dir) {
    // MHW: walk start (14) -> walk (4) -> walk end (15) -> idle
    g.chargeClock = false;
    g.guide = "neutral";
    if (dir && !c.anim.contains("walk_start")) {  // generic weapons: MHW's walk loop straight away
        if (g.mode != Mode::Walk || g.role != "walk_drawn") { g.mode = Mode::Walk; Play(c, player, "walk_drawn"); }
        return;
    }
    if (dir) {
        if (g.mode != Mode::Walk) { g.mode = Mode::Walk; Play(c, player, "walk_start"); }
        else if (g.role == "walk_start" && g.length > 0 && g.t >= g.length - 0.12f) Play(c, player, "walk_drawn");
        else if (g.role != "walk_start" && g.role != "walk_drawn") Play(c, player, "walk_drawn");
        return;
    }
    if (g.mode == Mode::Walk && (g.role == "walk_drawn" || g.role == "walk_start") && c.anim.contains("walk_end")) {
        g.mode = Mode::Neutral; Play(c, player, "walk_end"); return;
    }
    g.mode = Mode::Neutral;
    if (g.role == "walk_end" && !(g.length > 0 && g.t >= g.length - 0.12f)) return;
    if (g.role != "idle_drawn") Play(c, player, "idle_drawn");
}

// Nightreign's own equip clip (WeaponChangeEnd a000_0290xx behind our Event state) for the weapon in right slot
// `slot`, chosen by where that weapon class is carried; it ends in native idle.
void PlayEquipOf(const Config& c, uintptr_t player, uintptr_t gd, int slot, const char* why) {
    int32_t id = game::Read<int32_t>(gd + kRightWeapon0 + size_t(slot) * 8).value_or(0);
    if (const auto src = c.importedSource.find(id); src != c.importedSource.end()) id = src->second;
    const auto carry = c.carry.find(id / 1000000);
    const std::string where = carry != c.carry.end() ? carry->second : c.carryDefault;
    const auto anim = c.switchAnims.find(where);
    const bool ok = anim != c.switchAnims.end() && game::RequestAnimation(player, anim->second);
    log::Info("mhw_weapon: {} -> right slot {} (weapon {}, {} equip anim{})", why, slot, id, where, ok ? "" : " REFUSED");
}

// Paired weapons (owner 2026-11-29: "weapons that are two weapons just put them together rather than attacking
// separately"). As in ELDEN RING, a paired weapon held in one hand shows both halves glued together in the right hand
// and swings the one-handed moveset; two-handing it (keyboard E + left click, pad Y + RB) puts one half in each hand
// with the paired moveset (verified in game on Death Knight's Twin Axes / Rellana's Twin Blades). Writing the arm style
// ([gd]+0x270) alone does not do it (models split, attacks stop), and input injected from inside the game process is
// ignored, so this runs the game's own style-change command: the script-command case at RVA 0x410D39 (found with a
// hardware write watch on the arm style during a native two-hand): style -> chr vfunc 0x248's slot, 0x66B000 (right
// both hands), 0x3D7780(chr, 0) unless the global at 0x398D308 is set, 0x66F8A0 (applies the new arm layout), then
// chr+0x5F8 = 1. Nightreign 1.3.3 RVAs, checked against their bytes before use.
constexpr size_t kArmStyle = 0x270;
struct PairedJob { int32_t weapon = 0; float t = 0; int tries = 0; } g_paired;

bool CodeMatches(uint32_t rva, std::initializer_list<uint8_t> bytes) {
    std::vector<uint8_t> want(bytes), have(want.size());
    return game::SafeCopy(have.data(), reinterpret_cast<void*>(game::Rva(rva)), have.size()) && have == want;
}

bool SetArmStyle(uintptr_t player, int32_t want) {
    static const bool verified =
        CodeMatches(0x410D5D, {0xFF, 0x90, 0x48, 0x02, 0x00, 0x00, 0x89, 0x18}) &&
        CodeMatches(0x410DB4, {0x80, 0x3D, 0x4D, 0xC5, 0x57, 0x03, 0x00}) &&
        CodeMatches(0x66B030, {0x40, 0x53, 0x48, 0x83, 0xEC, 0x20, 0x48, 0x8B, 0xD9, 0x48, 0x8B, 0x89}) &&
        CodeMatches(0x66B000, {0x40, 0x53, 0x48, 0x83, 0xEC, 0x20, 0x48, 0x8B, 0xD9, 0x48, 0x8B, 0x89}) &&
        CodeMatches(0x66F8A0, {0x40, 0x53, 0x48, 0x83, 0xEC, 0x20, 0x48, 0x8B, 0xD9, 0xE8}) &&
        CodeMatches(0x3D7780, {0x44, 0x0F, 0xB6, 0xCA, 0x84, 0xD2, 0x74, 0x1D});
    if (!verified) { log::Warn("mhw_weapon: two-hand code differs from Nightreign 1.3.3 - paired weapons stay one-handed"); return false; }
    using StyleSlot = int32_t* (*)(uintptr_t);
    using ChrFn = void (*)(uintptr_t);
    using ChrFlagFn = void (*)(uintptr_t, uint8_t);
    const auto vtable = game::Read<uintptr_t>(player);
    const auto slotFn = vtable ? game::Read<uintptr_t>(*vtable + 0x248) : std::nullopt;
    if (!slotFn || !game::IsPlausiblePointer(*slotFn)) return false;
    int32_t* style = reinterpret_cast<StyleSlot>(*slotFn)(player);
    if (!style) return false;
    *style = want;  // 1 one hand, 2 left weapon in both hands, 3 right weapon in both hands
    if (want == 3) reinterpret_cast<ChrFn>(game::Rva(0x66B000))(player);
    if (want == 2) reinterpret_cast<ChrFn>(game::Rva(0x66B030))(player);
    if (!game::Read<uint8_t>(game::Rva(0x398D308)).value_or(1)) reinterpret_cast<ChrFlagFn>(game::Rva(0x3D7780))(player, 0);
    reinterpret_cast<ChrFn>(game::Rva(0x66F8A0))(player);
    const uint8_t one = 1;
    game::SafeCopy(reinterpret_cast<void*>(player + 0x5F8), &one, 1);
    return true;
}

void PairedTick(const Config& c, uintptr_t player, std::optional<uintptr_t> gd, int idx, float dt, bool menuOpen) {
    const int32_t cur = gd ? game::Read<int32_t>(*gd + kRightWeapon0 + size_t(idx) * 8).value_or(0) : 0;
    if (cur != g_paired.weapon) g_paired = {cur, 0, 0};
    const auto want = c.paired.find(c.Matches(cur) ? c.weapon : cur);
    if (want == c.paired.end() || g_paired.tries >= 3) return;
    g_paired.t += dt;
    const int style = game::Read<int32_t>(*gd + kArmStyle).value_or(0);
    if (style == want->second) { g_paired.tries = 3; return; }  // done (the player may change it afterwards)
    // after the equip animation, then once more if the first press did not take
    if (!menuOpen && g_paired.t >= 1.3f + 1.5f * g_paired.tries) {
        log::Info("mhw_weapon: paired weapon {}: arm style {} -> {}", cur, style, want->second);
        if (!SetArmStyle(player, want->second)) g_paired.tries = 2;
        ++g_paired.tries;
    }
}

// Game thread: slash trail during the role's attack windows, charge flashes at the blade, projected for Draw(); the
// guide lines of the current action go with them.
// ---- MHW damage ---------------------------------------------------------------------------------------------------
// The hit itself stays Nightreign's (TAE attack window, AtkParam: hit reaction, poise, hit sound / blood) but its
// AtkParam deals only a token amount; when a target's HP drops inside one of our hit windows, its HP is set to what
// MHW's damage leaves. One hit per target per window (MHW's hitboxes hit each target once per activation too).
struct DamageState {
    int serial = -1, window = -1;
    std::map<uintptr_t, int32_t> hp;  // targets near the hunter when the window opened -> last seen HP
    std::set<uintptr_t> hit;
} g_dmg;

// HP of everyone near the hunter one tick ago. A hit can land on the first frame of a clip (Lance rush, 2026-12-22): the
// HP read when the window opens is then already reduced and Nightreign's own damage would stay on top of MHW's.
struct LastHp {
    std::map<uintptr_t, int32_t> hp;
    ULONGLONG listed = 0;
} g_lastHp;

void TrackHp(uintptr_t player) {
    if (const auto now = GetTickCount64(); now - g_lastHp.listed > 500) {
        g_lastHp.listed = now;
        g_lastHp.hp.clear();
        const auto me = game::Position(player);
        if (!me) return;
        for (const auto& a : game::chars::All())
            if (!a.player && a.chr != player && a.hp > 0 && std::hypot(a.pos.x - me->x, a.pos.z - me->z) < 16.f)
                g_lastHp.hp[a.chr] = a.hp;
        return;
    }
    for (auto& [chr, hp] : g_lastHp.hp)
        if (const auto v = game::Hp(chr)) hp = (*v)[0];
}

float PerMv(const Config& c) {  // damage per motion value: the run's level curve in the addon, else MHW's scale
    if (c.runDamage.empty() || !c.Matches(g.weapon)) return c.perMv;
    const auto data = leveling::PlayerGameData();
    const int level = data ? game::Read<int32_t>(data + 0x68).value_or(1) : 1;
    return c.runDamage[size_t(g.weapon - c.weapon)][size_t(std::clamp(level, 1, 15) - 1)];
}

void DamageTick(const Config& c, uintptr_t player, float t) {
    if (c.gun) return;  // bullets land after the clip's window: GunDamage
    if (c.runDamage.empty() && !(c.perMv > 0)) return;
    const auto w = c.attackWindows.find(g.role);
    const auto mv = c.mv.find(g.role);
    int win = -1;
    if (w != c.attackWindows.end() && mv != c.mv.end())
        for (size_t i = 0; i < w->second.size(); ++i)
            if (t >= w->second[i].first - 0.05f && t <= w->second[i].second + 0.3f) win = int(i);  // hits land late
    if (win < 0) { g_dmg.window = -1; return; }
    if (g_dmg.serial != g.serial || g_dmg.window != win) {
        g_dmg = DamageState{g.serial, win, {}, {}};
        const auto me = game::Position(player);
        if (!me) return;
        auto all = game::chars::All();
        if (all.empty()) { game::chars::Discover(); all = game::chars::All(); }
        for (const auto& a : all)
            if (!a.player && a.chr != player && a.hp > 0 && std::hypot(a.pos.x - me->x, a.pos.z - me->z) < 14.f &&
                std::abs(a.pos.y - me->y) < 10.f)
                g_dmg.hp[a.chr] = a.hp;
        if (!c.generic) return;
        for (auto& [chr, hp] : g_dmg.hp)
            if (const auto it = g_lastHp.hp.find(chr); it != g_lastHp.hp.end() && it->second > hp) hp = it->second;
    }
    const auto& mvs = mv->second;
    const float value = mvs[std::min(size_t(win), mvs.size() - 1)];
    for (auto& [chr, last] : g_dmg.hp) {
        const auto hp = game::Hp(chr);
        if (!hp) continue;
        const int32_t now = (*hp)[0];
        if (now < last && !g_dmg.hit.contains(chr)) {
            g_dmg.hit.insert(chr);
            const int32_t dealt = last - now;
            const float perMv = PerMv(c);
            const int32_t want = std::max(1, int32_t(std::lround(perMv * value * MechDamage(c))));
            int32_t target = now > 0 ? std::max(0, last - want) : 0;  // the native hit already killed it: leave it dead
            if (target != now && game::SetHp(chr, target)) game::DirectHit(chr, now - target);
            MechHit(c);
            log::Info("mhw_weapon: {} hit {:X}: MHW damage {} (mv {:.0f}), native {}, hp {} -> {}", g.role, chr, want, value, dealt, last, target);
            last = target;
        } else if (now < last && now > 0 && g_dmg.hit.contains(chr) && !game::g_sharedSession && !game::g_otherPlayers) {  // with others it may be their hit
            // the same window's hit landing a second time in the engine (2026-11-30: a 455 drop one frame after a 23
            // MHW hit of the Long Sword's Spirit Blade II): MHW hits a target once per window - the extra is undone
            game::SetHp(chr, last);
            log::Info("mhw_weapon: {} extra native damage on {:X} undone ({} -> {})", g.role, chr, last, now);
        } else {
            last = now;
        }
    }
}

constexpr ImU32 kAuraTrail[4] = {IM_COL32(255, 250, 240, 255), IM_COL32(225, 240, 255, 255), IM_COL32(255, 205, 70, 255), IM_COL32(255, 60, 45, 255)};

void EffectsTick(const Config& c, uintptr_t player, float clipT, float dt) {
    dt *= g_fxSpeed;
    game::Vec3 base{}, tip{};
    const std::string bladeKey = BladeKey(c);
    g_bladeValid = BladeAt(player, bladeKey, clipT, base, tip);
    game::Vec3 baseL{}, tipL{};
    const bool leftValid = c.generic && BladeAt(player, bladeKey + "/L", clipT, baseL, tipL);
    if (g_bladeValid) g_bladeNow = {base, tip};
    for (auto* trail : {&g_trail, &g_trailLeft}) {
        for (auto& p : *trail) p.age += dt;
        std::erase_if(*trail, [](const TrailPoint& p) { return p.age > 0.14f; });
    }
    bool swinging = false;
    if (const auto it = c.attackWindows.find(g.role); it != c.attackWindows.end())
        for (const auto& [s, e] : it->second) swinging |= clipT >= s - 0.06f && clipT <= e + 0.04f;
    if (swinging && g_bladeValid) g_trail.push_back({base, tip, 0});
    if (swinging && leftValid) g_trailLeft.push_back({baseL, tipL, 0});
    for (auto& f : g_flashes) f.age += dt;
    std::erase_if(g_flashes, [](const Flash& f) { return f.age > f.life; });

    HudSnap snap;
    snap.on = g.active && !g_menuOpen;
    snap.pad = g_padSeen;
    if (c.spirit.on) { snap.gauge = g_mech.gauge; snap.aura = g_mech.aura; snap.auraLeft = g_mech.auraLeft; }
    if (c.demon.on) { snap.gauge = g_mech.gauge; snap.aura = g_mech.demon ? 3 : g_mech.arch ? 1 : 0; snap.auraLeft = g_mech.arch ? 1.f : 0.f; }
    if (c.gun) {  // guns have no action graph: one fixed guide
        snap.lines = {{"Fire", "+", {{"RT", "LMB", ""}}}, {"Aim", "+", {{"LT", "RMB", ""}}}, {"Reload", "+", {{"Y", "R", ""}}},
                      {"Change Ammo", "+", {{"LT", "", ""}, {"B", "E", ""}}}, {"Evade", "+", {{"A", "Space", ""}}}};
        if (c.gunRules.special.rounds > 0) snap.lines.push_back({c.gunRules.special.ammo.label, "+", {{"LT", "", ""}, {"X", "Q", ""}}});
        if (!snap.pad) for (auto& l : snap.lines) std::erase_if(l.buttons, [](const GuideButton& b) { return b.kbm.empty(); });
    } else if (const auto it = g_guide.sets.find(GuideSet()); it != g_guide.sets.end()) snap.lines = it->second;
    const float W = g_screenW.load(), H = g_screenH.load();
    const auto pos = game::Position(player);
    const auto cam = game::MainCamera(pos ? &*pos : nullptr);
    if (cam && g_bladeValid) {
        const float focal = H * 0.5f / std::tan(cam->fov * 0.5f);
        auto proj = [&](const game::Vec3& v) { return game::Project(*cam, v, W, H); };
        // trail: quads between consecutive blade samples, fading with age
        for (const auto* trail : {&g_trail, &g_trailLeft})
        for (size_t i = 1; i < (*trail).size(); ++i) {
            const auto a0 = proj((*trail)[i - 1].base), a1 = proj((*trail)[i - 1].tip), b0 = proj((*trail)[i].base), b1 = proj((*trail)[i].tip);
            if (!a0 || !a1 || !b0 || !b1) continue;
            const float fade = 1.f - (*trail)[i].age / 0.14f;
            FxQuad q{g_hudDir + L"/fx_glow.etdi", {{a0->x, a0->y}, {a1->x, a1->y}, {b1->x, b1->y}, {b0->x, b0->y}},
                     (kAuraTrail[c.spirit.on ? size_t(g_mech.aura) : 0] & ~IM_COL32_A_MASK) | (ImU32((c.spirit.on && g_mech.aura ? 170 : 110) * std::clamp(fade, 0.f, 1.f)) << IM_COL32_A_SHIFT)};
            snap.fx.push_back(q);
        }
        for (const auto& f : g_flashes) {
            const game::Vec3 at{base.x + (tip.x - base.x) * f.along, base.y + (tip.y - base.y) * f.along, base.z + (tip.z - base.z) * f.along};
            const auto p = proj(at);
            if (!p || p->depth < 0.2f) continue;
            const float k = f.age / f.life;
            const float grow = f.ring ? 0.3f + 1.2f * k : 1.f - 0.35f * k;
            const float r = f.size * grow * 0.5f * focal / p->depth;
            const float rot = f.ring ? 0.f : 0.6f * k;
            const float cs = std::cos(rot) * r, sn = std::sin(rot) * r;
            ImU32 col = f.color;
            const int alpha = int(((col >> IM_COL32_A_SHIFT) & 0xFF) * (1.f - k * k));
            col = (col & ~IM_COL32_A_MASK) | (ImU32(std::clamp(alpha, 0, 255)) << IM_COL32_A_SHIFT);
            snap.fx.push_back({g_hudDir + L"/" + std::wstring(f.tex.begin(), f.tex.end()),
                               {{p->x - cs + sn, p->y - sn - cs}, {p->x + cs + sn, p->y + sn - cs},
                                {p->x + cs - sn, p->y + sn + cs}, {p->x - cs - sn, p->y - sn + cs}}, col});
        }
    }
    std::lock_guard lock(g_hudMutex);
    g_hudSnap = std::move(snap);
}

}  // namespace

namespace {
std::map<std::string, mhw_bowgun::Gun> g_guns;  // clip contents stay with each gun
struct GunShot { float left = 0, mv = 0; std::map<uintptr_t, std::pair<int32_t, int>> hp; };  // enemy -> last HP, hits left
std::vector<GunShot> g_gunShots;                // bullets in flight, oldest first
// Aim method B (lab "mhw aimray 1"): the DLL flies its own shot from the chest to the point under the crosshair. The clip's
// native bullet still leaves and keeps its token damage; B never takes the last HP, so a kill stays the native hit's.
bool g_gunRay = false;
struct RayShot { game::Vec3 at, dir; float speed = 0, left = 0, mv = 0; int hits = 1; std::set<uintptr_t> done; };
std::vector<RayShot> g_rayShots;
constexpr float kBodyHeight = 2.4f, kBodyRadius = 0.9f;  // estimate: one body size for every enemy
struct GunHud { bool on = false, aim = false, reloading = false; int loaded = 0, clip = 0; std::string label; float hit = 0; std::vector<std::array<float, 4>> tracers; std::string special; float recharge = 0; } g_gunHud;
std::mutex g_gunHudMutex;
float g_gunHit = 0;

// The native bullet does the hitting (token damage, hit reaction, credit). A drop in HP while a bullet is in flight is
// raised to the shot's damage, up to the ammo's hits per enemy and shot.
void GunDamage(const Config& c, uintptr_t player, float dt) {
    g_gunHit = std::max(0.f, g_gunHit - dt);
    for (auto& s : g_gunShots) s.left -= dt;
    std::erase_if(g_gunShots, [](const GunShot& s) { return s.left <= 0; });
    if (g_gunShots.empty()) return;
    const float perMv = PerMv(c);
    if (!(perMv > 0)) return;
    for (const auto& a : game::chars::All()) {
        if (a.player || a.chr == player) continue;
        const auto first = std::find_if(g_gunShots.begin(), g_gunShots.end(), [&](const GunShot& s) { return s.hp.contains(a.chr); });
        if (first == g_gunShots.end()) continue;
        const auto hp = game::Hp(a.chr);
        if (!hp) continue;
        const int32_t last = first->hp.at(a.chr).first, now = (*hp)[0];
        if (now >= last) continue;
        const int32_t want = std::max(1, int32_t(std::lround(perMv * first->mv)));
        const int32_t target = now > 0 ? std::max(0, last - want) : 0;
        if (target != now && game::SetHp(a.chr, target)) game::DirectHit(a.chr, now - target);
        if (--first->hp.at(a.chr).second <= 0) first->hp.erase(a.chr);
        for (auto& s : g_gunShots) if (const auto it = s.hp.find(a.chr); it != s.hp.end()) it->second.first = target;
        g_gunHit = 0.15f;
        log::Info("mhw_bowgun: hit {:X}: damage {}, native {}, hp {} -> {}", a.chr, want, last - now, last, target);
    }
}

mhw_bowgun::P3 ToP3(const game::Vec3& v) { return {v.x, v.y, v.z}; }

void RayFire(const mhw_bowgun::Ammo& ammo, uintptr_t player, const game::Vec3& pos, const game::Camera& cam) {
    const game::Vec3 from{pos.x, pos.y + 1.3f, pos.z};
    const float skip = std::hypot(cam.position.x - from.x, cam.position.y - from.y, cam.position.z - from.z);
    auto on = [&](float d) { return game::Vec3{cam.position.x + cam.forward.x * d, cam.position.y + cam.forward.y * d, cam.position.z + cam.forward.z * d}; };
    const game::Vec3 a = on(skip), b = on(skip + ammo.range);  // the camera's line, starting level with the hunter
    float best = 1;
    for (const auto& e : game::chars::All())
        if (!e.player && e.chr != player && e.hp > 0)
            if (const float k = mhw_bowgun::HitBody(ToP3(a), ToP3(b), ToP3(e.pos), kBodyHeight, kBodyRadius); k >= 0) best = std::min(best, k);
    const game::Vec3 to{a.x + (b.x - a.x) * best, a.y + (b.y - a.y) * best, a.z + (b.z - a.z) * best};
    const float len = std::max(0.01f, std::hypot(to.x - from.x, to.y - from.y, to.z - from.z));
    g_rayShots.push_back({from, {(to.x - from.x) / len, (to.y - from.y) / len, (to.z - from.z) / len}, ammo.speed, ammo.range, ammo.mv, std::max(1, ammo.hits), {}});
    log::Info("mhw_bowgun: ray shot, pitch {:.0f} deg, aim point {:.1f} m away", std::asin(std::clamp((to.y - from.y) / len, -1.f, 1.f)) * 57.2958f, len);
}

void RayTick(const Config& c, uintptr_t player, float dt) {
    const float perMv = PerMv(c);
    for (auto& s : g_rayShots) {
        const float step = std::min(s.left, s.speed * dt);
        const game::Vec3 to{s.at.x + s.dir.x * step, s.at.y + s.dir.y * step, s.at.z + s.dir.z * step};
        for (const auto& e : game::chars::All()) {
            if (e.player || e.chr == player || e.hp <= 0 || s.hits <= 0 || s.done.contains(e.chr)) continue;
            if (mhw_bowgun::HitBody(ToP3(s.at), ToP3(to), ToP3(e.pos), kBodyHeight, kBodyRadius) < 0) continue;
            s.done.insert(e.chr);
            --s.hits;
            const int32_t want = std::max(1, int32_t(std::lround(perMv * s.mv))), target = std::max(1, e.hp - want);
            if (perMv > 0 && target < e.hp && game::SetHp(e.chr, target)) game::DirectHit(e.chr, e.hp - target);
            g_gunHit = 0.15f;
            log::Info("mhw_bowgun: ray hit {:X}: damage {}, hp {} -> {}", e.chr, want, e.hp, target);
        }
        s.at = to;
        s.left = s.hits > 0 ? s.left - step : 0;
    }
    std::erase_if(g_rayShots, [](const RayShot& s) { return s.left <= 0.01f; });
}

void GunTick(const Config& c, uintptr_t player, const Input& in, std::optional<float> dir, float dt, bool clipEnded) {
    auto& gun = g_guns.try_emplace(std::to_string(c.weapon), c.gunRules).first->second;
    const auto pos = game::Position(player);
    const auto cam = game::MainCamera(pos ? &*pos : nullptr);
    const bool dodging = g.mode == Mode::Dodge;
    if (in.space && !g.prev.space && (!dodging || clipEnded)) {
        // the gun stays on the aim point: roll clips exist per direction. The Light Bowgun steps instead right after a shot.
        std::string way = StickDir(player, dir);
        if (way != "B" && way != "L" && way != "R") way = "F";
        const bool step = g.role.starts_with("shot_") && c.anim.contains("step_" + way);
        gun.Interrupt();
        g.mode = Mode::Dodge;
        g.turnLeft = 0;
        g.guide = "dodge";
        Play(c, player, (step ? "step_" : "dodge_") + way);
    } else if (!dodging || clipEnded) {
        const auto e = gun.Tick({in.fire, in.reload && !g.prev.reload, in.ammoNext && !g.prev.ammoNext, false, in.special && !g.prev.special}, dt);
        const bool special = e == mhw_bowgun::Event::SpecialShot;
        const std::string& fired_special = c.gunRules.special.ammo.key;
        const auto& fired = special ? c.gunRules.special.ammo : gun.ammo();
        const bool still = !dir;
        if ((in.aim || in.fire) && cam) TurnToward(player, std::atan2(-cam->forward.x, -cam->forward.z), 14.f, dt);
        else if (dir) TurnToward(player, *dir, 4.0f, dt);
        if (e == mhw_bowgun::Event::Shot || special) {
            if (cam) game::SetYaw(player, std::atan2(-cam->forward.x, -cam->forward.z));
            if (g_gunRay && cam && pos) RayFire(fired, player, *pos, *cam);
            GunShot shot{g_gunRay ? 0.f : fired.range / std::max(0.05f, fired.speed) + 0.3f, fired.mv, {}};
            if (game::chars::All().empty()) game::chars::Discover();
            for (const auto& a : game::chars::All()) if (!a.player && a.chr != player && a.hp > 0) shot.hp[a.chr] = {a.hp, std::max(1, fired.hits)};
            g_gunShots.push_back(std::move(shot));
            g.mode = Mode::Node;
            Play(c, player, special ? fired.key + "_shot" : "shot_" + gun.ammo().key + (still ? "" : "_walk"));
            log::Info("mhw_bowgun: shot, {} {}/{}", fired.key, special ? gun.specialRounds() : gun.loaded(), fired.clip);
        } else if (e == mhw_bowgun::Event::Reload) {
            g.mode = Mode::Node;
            Play(c, player, gun.ammo().reload);
        } else if (e == mhw_bowgun::Event::SpecialEnter || e == mhw_bowgun::Event::SpecialReady || e == mhw_bowgun::Event::SpecialLeave) {
            g.mode = Mode::Node;
            Play(c, player, fired_special + (e == mhw_bowgun::Event::SpecialEnter ? "_enter" : e == mhw_bowgun::Event::SpecialReady ? "_loop" : "_leave"));
        } else if (e == mhw_bowgun::Event::Loaded) {
            log::Info("mhw_bowgun: loaded {}/{}", gun.loaded(), gun.ammo().clip);
        }
        if (!gun.busy() && e == mhw_bowgun::Event::None && (g.mode != Mode::Node || clipEnded || dir || in.aim)) {
            const char* role = in.aim ? (dir ? "aim_walk" : "aim") : (dir ? "walk_drawn" : "idle_drawn");
            g.mode = dir ? Mode::Walk : Mode::Neutral;
            if (g.role != role) Play(c, player, role);
        }
    }
    GunDamage(c, player, dt);
    RayTick(c, player, dt);
    std::vector<std::array<float, 4>> lines;
    if (cam)
        for (const auto& s : g_rayShots) {
            const auto p = game::Project(*cam, s.at, g_screenW, g_screenH);
            const auto q = game::Project(*cam, {s.at.x - s.dir.x * 1.5f, s.at.y - s.dir.y * 1.5f, s.at.z - s.dir.z * 1.5f}, g_screenW, g_screenH);
            if (p && q) lines.push_back({p->x, p->y, q->x, q->y});
        }
    std::lock_guard lock(g_gunHudMutex);
    const auto& sp = c.gunRules.special;
    const bool on = gun.inSpecial();  // in the stance the bars count the special's rounds
    g_gunHud = {true, in.aim || on, gun.reloading(), on ? gun.specialRounds() : gun.loaded(), on ? sp.rounds : gun.ammo().clip,
                on ? sp.ammo.label : gun.ammo().label, g_gunHit, std::move(lines), sp.rounds > 0 ? sp.ammo.label : std::string(), gun.recharge()};
}

// Our own plain HUD: four ticks around the aim point (they close in on a hit) and one bar per round in the clip.
void DrawGun(const ImGuiIO& io) {
    GunHud h;
    { std::lock_guard lock(g_gunHudMutex); h = g_gunHud; }
    if (!h.on) return;
    ImDrawList* dl = ImGui::GetBackgroundDrawList();
    const float k = std::min(io.DisplaySize.x / 1920.f, io.DisplaySize.y / 1080.f);
    const ImU32 ink = IM_COL32(235, 240, 245, 230), shade = IM_COL32(0, 0, 0, 150), hot = IM_COL32(255, 150, 60, 255);
    for (const auto& t : h.tracers) dl->AddLine({t[0], t[1]}, {t[2], t[3]}, hot, 3.f * k);
    if (h.aim) {
        const float x = io.DisplaySize.x * 0.5f, y = io.DisplaySize.y * 0.5f, a = (h.hit > 0 ? 5.f : 10.f) * k, b = a + 9.f * k;
        for (const auto& [dx, dy] : {std::pair{1.f, 0.f}, {-1.f, 0.f}, {0.f, 1.f}, {0.f, -1.f}}) {
            dl->AddLine({x + dx * a, y + dy * a}, {x + dx * b, y + dy * b}, shade, 4.f * k);
            dl->AddLine({x + dx * a, y + dy * a}, {x + dx * b, y + dy * b}, h.hit > 0 ? hot : ink, 2.f * k);
        }
    }
    const float x0 = io.DisplaySize.x - 330.f * k, y0 = io.DisplaySize.y - 250.f * k;
    ImFont* font = static_cast<ImFont*>(platform::overlay::BossFont());
    if (!font) font = ImGui::GetFont();
    dl->AddText(font, 26.f * k, {x0, y0 - 32.f * k}, ink, (h.label + (h.reloading ? "  reloading" : "")).c_str());
    if (!h.special.empty()) {  // the special's own line: a bar that fills while it recharges
        const float w = 150.f * k, y = y0 + 34.f * k;
        dl->AddRectFilled({x0, y}, {x0 + w, y + 5.f * k}, shade);
        dl->AddRectFilled({x0, y}, {x0 + w * (1.f - h.recharge), y + 5.f * k}, h.recharge > 0 ? ink : hot);
        dl->AddText(font, 21.f * k, {x0, y + 8.f * k}, ink, h.special.c_str());
    }
    for (int i = 0; i < h.clip; ++i) {
        const ImVec2 p{x0 + float(i) * 14.f * k, y0}, q{p.x + 9.f * k, p.y + 22.f * k};
        dl->AddRectFilled(p, q, i < h.loaded ? ink : shade);
    }
}
}  // namespace

bool Active() { return g.active; }
bool HoldStyle(uintptr_t player, int32_t want) {
    const auto gd = game::Read<uintptr_t>(player + kGameData);
    if (!gd || !game::IsPlausiblePointer(*gd)) return false;
    const int now = game::Read<int32_t>(*gd + kArmStyle).value_or(0);
    if (now == want || (now != 1 && now != 3)) return false;
    log::Info("mhw_weapon: arm style {} -> {}", now, want);
    return SetArmStyle(player, want);
}
void PassiveDamage(uintptr_t chr, int hp) {
    // Same-window duplicate suppression must not undo a passive strike.
    if (g.active && g_dmg.hit.contains(chr)) g_dmg.hp[chr] = hp;
}

void OthersHit(uintptr_t chr, int amount) {
    if (const auto it = g_dmg.hp.find(chr); it != g_dmg.hp.end()) it->second -= amount;
    if (const auto it = g_lastHp.hp.find(chr); it != g_lastHp.hp.end()) it->second -= amount;
    for (auto& s : g_gunShots) if (const auto it = s.hp.find(chr); it != s.hp.end()) it->second.first -= amount;
}

std::string Describe() {
    return std::format("MHW mode {} mode {} node {} role {} t {:.2f} charge {:.2f} stage {} buffered {}", g.active ? "on" : "off",
                       int(g.mode), g.node, g.role, g.t, g.chargeT, g.stage, g.buffered ? g.buffered : '-');
}

namespace { float g_traceLeft = 0; int32_t g_traceAnim = -1; bool EquipSlot(uintptr_t player, int slot, uint32_t handle); }

void Inject(const std::string& input, float seconds) {
    if (input == "aimray") {  // bowgun aim method: 0 = the native bullet alone, 1 = the DLL's own shot to the crosshair
        g_gunRay = seconds > 0.5f;
        log::Info("mhw_bowgun: aim method {}", g_gunRay ? "B (DLL shot)" : "A (native bullet)");
        return;
    }
    if (input == "switch") { ++g_switchRequests; return; }
    if (input == "fxspeed") { g_fxSpeed = std::clamp(seconds, 0.01f, 1.f); return; }
    if (input == "trace") { g_traceLeft = seconds; g_traceAnim = -1; return; }  // log the player's animations
    if (input.starts_with("combo:")) {  // combo:lmb@0,lmb@1.2,ctrl@2.5:1.4 = timed inputs (<what>@<start s>[:<held s>])
        std::stringstream list(input.substr(6));
        for (std::string item; std::getline(list, item, ',');) {
            const auto at = item.find('@'), len = item.find(':');
            if (at == std::string::npos) continue;
            g_injected.push_back({item.substr(0, at), len == std::string::npos ? 0.12f : std::stof(item.substr(len + 1)),
                                  std::stof(item.substr(at + 1)) + 0.001f});
        }
        return;
    }
    if (input.starts_with("equip")) {  // equip<slot index>_<hex handle>: put an item into a layout slot (diagnostics)
        const auto us = input.find('_');
        if (const auto p = game::MainPlayer(); p && us != std::string::npos)
            log::Info("mhw_weapon: equip -> {}", EquipSlot(p, std::stoi(input.substr(5, us - 5)), uint32_t(std::stoul(input.substr(us + 1), nullptr, 16))));
        return;
    }
    if (input.starts_with("style")) {  // style<N>: set the arm style through the game's own command (diagnostics)
        if (const auto p = game::MainPlayer()) log::Info("mhw_weapon: arm style {} -> {}", input, SetArmStyle(p, std::stoi(input.substr(5))));
        return;
    }
    if (input.starts_with("pad")) {  // pad<hex buttons>: press pad buttons for `seconds` (agent test, forced pad)
        arena2d::InjectPad(uint16_t(std::stoul(input.substr(3), nullptr, 16)), int(seconds * 1000), true);
        return;
    }
    g_injected.push_back({input, seconds});
}

namespace {
// Give = a real item, equipped the game's way (owner 2026-11-29: the weapons never showed in the Equipment menu, had
// no icons and no weapon skills).
//  1. The weapon's item lot is awarded (its trigger SpEffect -> common.emevd event -> AwardItemLot): the game creates
//     the item (item table entry + inventory entry, skill, icon); in the Sparring Grounds it only lands in the item
//     list ("<weapon> x1"), no slot takes it.
//  2. The new item's handle is found in the item table (GaItem: class pointer, handle 0x8080xxxx, item id).
//  3. It goes into a right-hand slot: the Equipment menu's own setter (EquipGameData::SetEquip, RVA 0x1F3430, by
//     inventory index - the menu and save read that index table), then the game's slot setter on the master layout
//     ([PlayerIns+0x670]; RVA 0x3821F0 (layout, slot index, &handle): the layout keeps item handles at +0x1C
//     and item ids at +0x9C, 32 slots, right weapon k = slot 1 + 2k), then RVA 0x66F8A0 applies the layout to the
//     player (the copy at [PlayerIns+0x5A0]+0x270 that the HUD / model read). Found 2026-11-29 with a hardware write
//     watch on that copy's arm style; Nightreign 1.3.3 RVAs, checked against their bytes before use.
// The old way (rewriting an existing slot item's id) used the wrong item: a slot's handle is 0x80 before its id, not
// 0x74 - it converted unrelated items (the Executor's sheathed katana, a left-hand slot), so the menu kept "Unarmed".
struct EquipJob {
    int phase = 0;              // 0 idle, 1 waiting for the awarded item
    int slot = -1;              // target right slot
    int32_t weapon = 0;
    int32_t trigger = 0;        // the award's trigger SpEffect
    int resent = 0;             // times the award was sent again (every 2.5 s while nothing arrives)
    std::string name;
    float waited = 0;
    float nextScan = 0;
    std::atomic<int> scan{0};   // 0 none, 1 running, 2 done
    uint32_t found[16] = {};
    std::atomic<int> foundCount{0};
    std::string message;
} g_equip;

int FindItemsRaw(uintptr_t base, size_t size, int32_t id, uint32_t* out, int cap, uintptr_t imageLo, uintptr_t imageHi) {
    int n = 0;
    __try {
        const auto* p = reinterpret_cast<const int32_t*>(base);
        for (size_t i = 3; i < size / 4 && n < cap; ++i) {
            if (p[i] != id) continue;
            const uint32_t h = uint32_t(p[i - 1]);
            if ((h & 0xFFFF0000u) != 0x80800000u || ((i - 1) % 2) != 0) continue;
            const uintptr_t vt = *reinterpret_cast<const uintptr_t*>(p + i - 3);
            if (vt >= imageLo && vt < imageHi) out[n++] = h;
        }
    } __except (EXCEPTION_EXECUTE_HANDLER) {}
    return n;
}

void StartItemScan(int32_t id) {
    g_equip.scan = 1;
    std::thread([id] {
        const uintptr_t lo = game::ModuleBase(), hi = lo + 0x8000000;
        uint32_t out[16];
        int count = 0;
        MEMORY_BASIC_INFORMATION mbi{};
        for (uintptr_t addr = 0x10000; addr < 0x7FFFFFFF0000ull && count < 16;) {
            if (!VirtualQuery(reinterpret_cast<void*>(addr), &mbi, sizeof mbi)) break;
            const uintptr_t base = reinterpret_cast<uintptr_t>(mbi.BaseAddress), size = mbi.RegionSize;
            if (mbi.State == MEM_COMMIT && mbi.Type == MEM_PRIVATE && (mbi.Protect & (PAGE_READWRITE | PAGE_EXECUTE_READWRITE)) &&
                !(mbi.Protect & (PAGE_GUARD | PAGE_NOCACHE | PAGE_WRITECOMBINE)) && size <= (2048ull << 20))
                count += FindItemsRaw(base, size, id, out + count, 16 - count, lo, hi);
            addr = base + size;
        }
        for (int k = 0; k < count; ++k) g_equip.found[k] = out[k];
        g_equip.foundCount = count;
        g_equip.scan = 2;
    }).detach();
}

bool EquipCodeOk() {
    static const bool ok =
        CodeMatches(0x3821F0, {0x48, 0x89, 0x5C, 0x24, 0x08, 0x48, 0x89, 0x6C, 0x24, 0x10, 0x48, 0x89, 0x74, 0x24, 0x18, 0x57}) &&
        CodeMatches(0x382204, {0x49, 0x8B, 0xD8, 0x48, 0x63, 0xEA, 0x48, 0x8B, 0xF1, 0x48, 0x83, 0xC1, 0x1C}) &&
        CodeMatches(0x66F8C8, {0xFF, 0x90, 0x90, 0x01, 0x00, 0x00, 0x48, 0x8B, 0x8B, 0x70, 0x06, 0x00, 0x00}) &&
        CodeMatches(0x66F8A0, {0x40, 0x53, 0x48, 0x83, 0xEC, 0x20, 0x48, 0x8B, 0xD9, 0xE8}) &&
        // EquipGameData::SetEquip (this, slot, inventory index, force, 1) and the layout copy that re-runs it per slot
        CodeMatches(0x1F3430, {0x48, 0x89, 0x5C, 0x24, 0x18, 0x55, 0x56, 0x57, 0x48, 0x83, 0xEC, 0x30, 0x48, 0x63, 0xDA,
                               0x41, 0x0F, 0xB6, 0xE9, 0x41, 0x8B, 0xF0, 0x48, 0x8B, 0xF9, 0x83, 0xFB, 0x1F}) &&
        CodeMatches(0x38232B, {0x48, 0x8D, 0xB2, 0xD8, 0x01, 0x00, 0x00}) &&   // EquipGameData = PlayerGameData + 0x1D8
        CodeMatches(0x382344, {0x4C, 0x8D, 0xBE, 0x98, 0x00, 0x00, 0x00}) &&   // its layout = + 0x98 (PlayerGameData + 0x270)
        CodeMatches(0x1F213A, {0x48, 0x63, 0xC2, 0x8B, 0x44, 0x81, 0x08}) &&   // slot inventory index = EquipGameData + 8 + 4 slot
        // inventory entry by index (EquipInventoryData = EquipGameData + 0x1C8): index < [+0x70] + 1; the first [+0x1C]
        // entries at [+0x40], the rest at [+0x30]; 0x14-byte entries starting with the item handle
        CodeMatches(0x1F6D80, {0x40, 0x53, 0x48, 0x83, 0xEC, 0x20, 0x8B, 0x41, 0x70, 0x33, 0xDB, 0xFF, 0xC0, 0x4C, 0x8B, 0xC1,
                               0x3B, 0xD0, 0x73, 0x3D, 0x8B, 0x41, 0x1C, 0x48});
    return ok;
}

constexpr size_t kEquipGameData = 0x1D8, kInventory = kEquipGameData + 0x1C8;

// the inventory index of an item handle (the index space EquipGameData's per-slot table and RVA 0x1F6D80 use)
int InventoryIndex(uintptr_t gd, uint32_t handle) {
    const uintptr_t inv = gd + kInventory;
    const int last = game::Read<int32_t>(inv + 0x70).value_or(-1);
    const uint32_t first = game::Read<uint32_t>(inv + 0x1C).value_or(0);
    const uintptr_t list1 = game::Read<uintptr_t>(inv + 0x40).value_or(0), list2 = game::Read<uintptr_t>(inv + 0x30).value_or(0);
    for (int i = 0; i <= std::min(last, 0x8000); ++i) {
        const uintptr_t entry = uint32_t(i) < first ? list1 + size_t(i) * 0x14 : list2 + size_t(uint32_t(i) - first) * 0x14;
        if ((uint32_t(i) < first ? list1 : list2) && game::Read<uint32_t>(entry).value_or(0) == handle) return i;
    }
    return -1;
}

// item handle -> layout slot (32 slots: left / right weapons interleaved first, right weapon k = 1 + 2k), the game's way
bool EquipSlot(uintptr_t player, int slot, uint32_t handle) {
    if (!EquipCodeOk()) { log::Warn("mhw_weapon: equip code differs from Nightreign 1.3.3"); return false; }
    // the master layout: RVA 0x66F8A0 copies [PlayerIns+0x670] into PlayerGameData+0x270 (via 0x382310)
    const uintptr_t layout = game::Read<uintptr_t>(player + 0x670).value_or(0);
    if (!game::IsPlausiblePointer(layout)) return false;
    const uint32_t h = handle;
    log::Info("mhw_weapon: layout 0x{:X} (player copy 0x{:X}) slot {} handle 0x{:X}", layout,
              game::Read<uintptr_t>(player + kGameData).value_or(0) + 0x270, slot, h);
    // the Equipment menu reads EquipGameData's per-slot INVENTORY INDEX (PlayerGameData + 0x1E0 + 4 slot), and the layout
    // copy (RVA 0x382310) re-equips every slot from it: set it with the menu's own setter first (RVA 0x1F3430), or the
    // menu keeps showing the slot's old item ("Unarmed") and a reload drops the weapon
    const uintptr_t gd = game::Read<uintptr_t>(player + kGameData).value_or(0);
    const int inv = gd ? InventoryIndex(gd, h) : -1;
    if (inv >= 0)
        reinterpret_cast<void (*)(uintptr_t, int, int, bool, bool)>(game::Rva(0x1F3430))(gd + kEquipGameData, slot, inv, true, true);
    reinterpret_cast<void (*)(uintptr_t, int, const uint32_t*)>(game::Rva(0x3821F0))(layout, slot, &h);
    reinterpret_cast<void (*)(uintptr_t)>(game::Rva(0x66F8A0))(player);
    const int now = gd ? game::Read<int32_t>(gd + kEquipGameData + 8 + size_t(slot) * 4).value_or(-1) : -1;
    log::Info("mhw_weapon: slot {} inventory index {} (menu table now {})", slot, inv, now);
    return inv >= 0 && now == inv;
}
}  // namespace

std::string Equip(const std::wstring& root) {
    const Config& c = Cfg(root);
    return EquipWeapon(c.weapon, "Buster Sword I", c.trigger);
}

std::string EquipWeapon(int32_t weapon, const std::string& name, int32_t trigger) {
    const uintptr_t player = game::MainPlayer();
    const auto gd = player ? game::Read<uintptr_t>(player + kGameData) : std::nullopt;
    if (!gd || !weapon) return name + ": no player / weapon data";
    auto param = [&](int k) { return game::Read<int32_t>(*gd + kRightWeapon0 + size_t(k) * 8).value_or(0); };
    for (int k = 0; k < 3; ++k)
        if (param(k) == weapon) return std::format("{} is already in right-hand slot {}", name, k + 1);
    if (g_equip.phase) return g_equip.name + ": still on its way - try again in a moment";
    if (g_equip.scan == 1) return name + ": busy - try again in a moment";
    const int idx = std::clamp(game::Read<int32_t>(*gd + kRightIndex).value_or(0), 0, 2);
    int target = idx;  // an unarmed right slot (the active one first), else the active weapon
    for (int k = 0; k < 3; ++k)
        if (param((idx + k) % 3) == kUnarmed) { target = (idx + k) % 3; break; }
    if (!trigger || !game::ApplySpEffect(player, trigger))
        return name + ": award FAILED (regulation and common.emevd installed?)";
    g_equip.phase = 1;
    g_equip.weapon = weapon;
    g_equip.trigger = trigger;
    g_equip.resent = 0;
    g_equip.name = name;
    g_equip.slot = target;
    g_equip.waited = 0;
    g_equip.nextScan = 0.4f;
    g_equip.foundCount = 0;
    return name + ": on its way into your right hand";
}

std::string TakeMessage() { return std::exchange(g_equip.message, std::string()); }

namespace {
void EquipTick(const Config& c, uintptr_t player, std::optional<uintptr_t> gd, float dt) {
    if (!g_equip.phase || !gd) return;
    g_equip.waited += dt;
    if (g_equip.scan == 2) {
        g_equip.scan = 0;
        // the newest item of this weapon that no slot holds yet (earlier gives stay in the item list)
        std::set<uint32_t> held;
        for (int i = 0; i < 32; ++i) held.insert(uint32_t(game::Read<int32_t>(*gd + 0x28C + size_t(i) * 4).value_or(0)));
        uint32_t pick = 0;
        for (int k = 0; k < g_equip.foundCount; ++k)
            if (!held.contains(g_equip.found[k])) pick = std::max(pick, g_equip.found[k]);
        if (pick) {
            g_equip.phase = 0;
            const int idx = std::clamp(game::Read<int32_t>(*gd + kRightIndex).value_or(0), 0, 2);
            const bool ok = EquipSlot(player, 1 + 2 * g_equip.slot, pick);
            const bool in = game::Read<int32_t>(*gd + kRightWeapon0 + size_t(g_equip.slot) * 8).value_or(0) == g_equip.weapon;
            log::Info("mhw_weapon: {} item 0x{:X} -> right slot {} (active {}): {}", g_equip.name, pick, g_equip.slot, idx,
                      ok && in ? "equipped" : "FAILED");
            const bool mhw = g_equip.weapon == c.weapon;
            g_equip.message = !(ok && in) ? g_equip.name + ": could not put it in your hand (see bosslab.log)"
                              : g_equip.slot == idx
                                  ? g_equip.name + (mhw ? " equipped - you are playing MONSTER HUNTER now (MHW controls)" : " equipped")
                                  : std::format("{} is in right-hand slot {} - switch weapons (D-pad right / Shift + mouse wheel up) to it",
                                                g_equip.name, g_equip.slot + 1);
            return;
        }
    }
    // an award occasionally never arrives (agent test 2026-11-29: Red Bear's Claw right after another give; the same
    // give a moment later worked): send it once more. A late double award only leaves a spare copy in the item list.
    if (g_equip.resent < 4 && g_equip.waited > 2.5f * float(g_equip.resent + 1)) {
        ++g_equip.resent;
        log::Info("mhw_weapon: {} not in the item table after {:.1f} s - award sent again", g_equip.name, g_equip.waited);
        game::ApplySpEffect(player, g_equip.trigger);
    }
    if (g_equip.waited > 14.f) {
        g_equip.phase = 0;
        log::Warn("mhw_weapon: {} award never appeared in the item table", g_equip.name);
        g_equip.message = g_equip.name + ": the award did not arrive (is the regulation / common.emevd installed?)";
        return;
    }
    if (g_equip.scan == 0 && g_equip.waited >= g_equip.nextScan) {
        g_equip.nextScan = g_equip.waited + 0.7f;
        StartItemScan(g_equip.weapon);
    }
}
}  // namespace

namespace {
struct Yield { float left = 0, t = 0; uint16_t button = 0; std::set<int> held; bool sent = false, menuSeen = false; int idle = -1, tries = 0; } g_yield;

bool YieldTick(const Config& c, uintptr_t player, std::optional<uintptr_t> gd, int idx, const Input& in, float dt, bool menuOpen) {
    // keyboard key / pad button -> the pad button repeated from native idle (0 = the player presses again)
    static constexpr struct { int vk; uint16_t pad, repeat; } kKeys[] = {
        {'M', 0x0020, 0x0020}, {VK_ESCAPE, 0x0010, 0x0010}, {'F', 0, 0x8000}, {'G', 0x0001, 0x0001}, {'H', 0, 0x0001}};  // D-pad up / G / H: use item
    uint16_t want = 0;
    bool press = false;
    arena2d::Pad gp;
    const bool pad = arena2d::ReadPad(gp);
    for (int i = 0; i < int(std::size(kKeys)); ++i) {
        const bool down = !menuOpen && ((GameFocused() && (GetAsyncKeyState(kKeys[i].vk) & 0x8000)) ||
                                        (pad && kKeys[i].pad && (gp.buttons & kKeys[i].pad)));
        if (down && g_yield.held.insert(i).second) { press = true; want = kKeys[i].repeat; }
        else if (!down) g_yield.held.erase(i);
    }
    if (g_yield.left <= 0) {
        if (!press || !gd || (g.mode != Mode::Neutral && g.mode != Mode::Walk)) return false;
        g_yield.left = 5.f;
        g_yield.t = 0;
        g_yield.button = want;
        g_yield.menuSeen = false;
        g_yield.sent = false;
        PlayEquipOf(c, player, *gd, idx, "menu / interact press");
        g.role.clear();
        return true;
    }
    g_yield.t += dt;
    const auto anim = game::CurrentAnimation(player);
    const bool equip = anim && std::any_of(c.switchAnims.begin(), c.switchAnims.end(), [&](const auto& a) { return a.second == anim->id; });
    if (!g_yield.sent) {
        if (g_yield.t > 0.25f && !equip) {
            g_yield.sent = true;
            g_yield.idle = anim ? anim->id : -1;
            g_yield.tries = g_yield.button == 0x0001 ? 0 : 99;
            g_yield.t = 0;
            arena2d::InjectPad(g_yield.button, 120, true);
            log::Info("mhw_weapon: native idle after {:.2f} s, pressing {:04X}", g_yield.t, g_yield.button);
        } else if (g_yield.t > 3.f) g_yield.left = 0;
        g.prev = in;
        return true;
    }
    if (game::NativeMenuOpen()) {  // the map, the menu or a shop: the weapon stays away and clicks belong to it until it closes
        if (!g_yield.menuSeen) log::Info("mhw_weapon: a menu is open - waiting");
        g_yield.menuSeen = true;
        g_yield.left = std::max(g_yield.left, 1.f);
        g.prev = in;
        return true;
    }
    if (g_yield.menuSeen) {
        log::Info("mhw_weapon: the menu is closed");
        g_yield.menuSeen = false;
        g_yield.left = 0;
        g.prev = in;
        g.role.clear();
        g.mode = Mode::Neutral;
        return true;
    }
    g_yield.left -= dt;
    if (g_yield.tries < 99 && anim && anim->id != g_yield.idle) { log::Info("mhw_weapon: {:.2f} s after the press the game plays {}", g_yield.t, anim->id); g_yield.idle = anim->id; }
    const bool item = anim && anim->id >= 50000 && anim->id < 60000;                    // the game's item motions: it is being used
    if (item) g_yield.tries = 100;
    else if (g_yield.tries == 100) g_yield.left = 0;                                    // and over
    if (g_yield.tries < 5 && g_yield.t > 0.45f * float(g_yield.tries + 1)) {            // too early before about 1.2 s
        if (++g_yield.tries % 2) arena2d::PressKey(g_yield.button, 120); else arena2d::InjectPad(g_yield.button, 120, true);
    }
    const bool act = g_yield.t > 1.2f && ((in.lmb && !g.prev.lmb) || (in.rmb && !g.prev.rmb) || (in.ctrl && !g.prev.ctrl) || (in.space && !g.prev.space));
    g.prev = in;
    if (!act && g_yield.left > 0) return true;
    g_yield.left = 0;
    g.role.clear();
    g.mode = Mode::Neutral;
    return false;
}
}  // namespace

namespace {
// Something else moves the player: the hawk of the arrival or of a spirit tree, a spring, a long fall. Any of our Event
// states lets go of the hawk (2026-12-24: 7 of 17 arrivals with an MHW weapon dropped within 4 s, two into the sea, because the hand-back
// timer of a map / interact press ran out in flight). Known by speed: from our stances the hunter only walks.
struct Carried { game::Vec3 at{}; bool seen = false, on = false; float flat = 0, up = 0, fast = 0, still = 0; } g_carried;

bool CarriedTick(uintptr_t player, float dt) {
    auto& s = g_carried;
    const auto p = game::Position(player);
    if (!p || dt <= 0) return s.on;
    const float dx = p->x - s.at.x, dy = p->y - s.at.y, dz = p->z - s.at.z;
    const bool jump = !s.seen || std::hypot(dx, dz) > 20.f || std::abs(dy) > 20.f;  // the world was re-centred, or a warp
    s.at = *p;
    s.seen = true;
    if (jump) return s.on;
    const float k = std::min(1.f, dt / 0.1f);
    s.flat += (std::hypot(dx, dz) / dt - s.flat) * k;
    s.up += (dy / dt - s.up) * k;
    const bool stance = !g_healing && (!g.active || g_yield.left > 0 || g.mode == Mode::Neutral || g.mode == Mode::Walk || g.mode == Mode::Draw);
    s.fast = stance && (s.flat > 9.f || std::abs(s.up) > 6.f) ? s.fast + dt : 0;
    s.still = s.flat < 8.5f && std::abs(s.up) < 1.5f ? s.still + dt : 0;
    if (!s.on && s.fast > 0.12f) {
        s.on = true;
        log::Info("mhw_weapon: carried ({:.0f} m/s, {:.0f} up): hands off", s.flat, s.up);
    } else if (s.on && s.still > 0.6f) {
        s.on = false;
        g_yield = Yield{};
        g.role.clear();
        g.externalAnim = -1;
        if (g.active) g.mode = Mode::Neutral;
        log::Info("mhw_weapon: on the ground again");
    }
    return s.on;
}

// Our stances loop inside an Event state, and from there the game cannot start its death: the hunter hangs at 0 HP with no
// death screen (agent test 2026-12-26). The equip clip ends in native idle, where the death begins. True until they stand again.
bool DeathTick(const Config& c, uintptr_t player, std::optional<uintptr_t> gd, int idx, float dt) {
    static bool died = false;
    static float t = 0, next = 0, idle = 0;
    const auto hp = game::Hp(player);
    const auto anim = game::CurrentAnimation(player);
    if (hp && (*hp)[0] <= 0) {
        if (!std::exchange(died, true)) next = 0;
        t = idle = 0;
        const bool ours = anim && anim->id >= 700000 && anim->id < 860000;  // the hunter weapons' clips (the guns' are 860xxx)
        if ((next -= dt) <= 0 && ours && gd) { next = 0.6f; PlayEquipOf(c, player, *gd, idx, "dead"); }
        return true;
    }
    if (!died) return false;
    const bool stands = anim && !(anim->id >= 17000 && anim->id < 19000) && anim->id / 1000 != 63;  // neither dying nor waking up
    idle = stands ? idle + dt : 0;
    if ((t += dt) > 15 || idle > 0.3f) died = false;
    return died;
}
}  // namespace

void Tick(float dt, bool menuOpen, const std::wstring& root) {
    StartWheelHook();
    g_menuOpen = menuOpen;
    if (HaveWeapons(root)) {
        LoadSounds(root);
        LoadBlade(root);
        LoadGuide(root);
    }
    for (auto& i : g_injected) (i.delay > 0 ? i.delay : i.left) -= dt;
    std::erase_if(g_injected, [](const Injected& i) { return i.left <= 0; });
    { std::lock_guard lock(g_gunHudMutex); g_gunHud.on = false; }  // GunTick switches it on again
    const uintptr_t player = game::MainPlayer();
    if (!player) { g.active = false; g_guardOn = 0; return; }
    if (g_guardOn && (g.mode != Mode::Node || !g.active)) GuardDrop(player);  // weapon switched / flask while guarding
    const auto gd = game::Read<uintptr_t>(player + kGameData);
    const int idx = gd ? std::clamp(game::Read<int32_t>(*gd + kRightIndex).value_or(0), 0, 2) : 0;
    // which MHW weapon (if any) is in the active right slot: its config (the Great Sword's otherwise, for the shared
    // equip / paired-weapon logic); while the flask hides the weapon the current one stays
    auto& all = Configs(root);
    static const Config* s_cur = nullptr;
    const int32_t inHand = gd ? game::Read<int32_t>(*gd + kRightWeapon0 + size_t(idx) * 8).value_or(0) : 0;
    const Config* pick = &all.front();
    for (const auto& x : all) if (x.Matches(inHand)) pick = &x;
    if (g_healing && s_cur) pick = s_cur;
    s_cur = pick;
    const Config& c = *pick;
    EquipTick(c, player, gd, dt);
    PairedTick(c, player, gd, idx, dt, menuOpen);
    if (g_traceLeft > 0) {
        g_traceLeft -= dt;
        if (const auto a = game::CurrentAnimation(player); a && a->id != g_traceAnim) {
            g_traceAnim = a->id;
            log::Info("mhw_weapon: trace anim {} len {:.2f} style {}", a->id, a->length,
                      gd ? game::Read<int32_t>(*gd + kArmStyle).value_or(-1) : -1);
        }
    }
    if (const bool dead = DeathTick(c, player, gd, idx, dt); dead || CarriedTick(player, dt)) {
        if (dead) {
            g_yield = Yield{};
            g.role.clear();
            g.externalAnim = -1;
            if (g.active) g.mode = Mode::Neutral;
        }
        g_switchRequests.exchange(0);
        g.prev = Read(menuOpen);  // a button held through the landing is not a new press
        g.gbuf.clear();
        std::lock_guard lock(g_hudMutex);
        g_hudSnap = HudSnap{};
        return;
    }
    const int32_t equipped = g_healing ? g.weapon : (gd ? game::Read<int32_t>(*gd + kRightWeapon0 + size_t(idx) * 8).value_or(0) : 0);
    const bool wield = g_healing || c.Matches(equipped);
    if (wield && g.active && g.weapon != equipped) {  // straight from one MHW weapon to another
        log::Info("mhw_weapon: {} -> {}", g.weapon, equipped);
        g.active = false;
    }
    if (wield != g.active) {
        log::Info("mhw_weapon: MHW mode {}", wield ? "ON" : "OFF");
        g = State{};
        g.active = wield;
        g.weapon = equipped;
        if (!wield) {
            // the sword left the hand some other way (Give replaced it, a menu change): the player still stands in one
            // of our looping Event states, which never hands back to the game (owner 2026-11-29: stuck in idle until
            // returning to the menu). Nightreign's own equip clip for the new weapon ends in native idle.
            const auto now = game::CurrentAnimation(player);
            const bool ours = now && std::any_of(all.begin(), all.end(), [&](const Config& x) { return x.ours.contains(now->id); });
            if (ours && gd) PlayEquipOf(c, player, *gd, idx, "MHW mode off");
            return;
        }
        // Owner rule: never holstered on the back. Equipping plays MHW's draw (the sword hidden until the hand reaches
        // the hilt, TAE 710), then the hunter stays drawn for as long as the sword is wielded.
        g.drawn = true;
        g.mode = Mode::Draw;
        g.guide = "neutral";
        Play(c, player, "draw");
    }
    const int switches = (g_yield.left > 0 ? g_switchRequests.exchange(0) * 0 : g_switchRequests.exchange(0)) + PadSwitchPresses(menuOpen);  // the wheel zooms an open map
    if (!g.active || menuOpen) {
        std::lock_guard lock(g_hudMutex);
        g_hudSnap = HudSnap{};
        if (!g.active) return;
    }

    // switching away (owner): the sword vanishes at once (active slot written: the model swaps with no animation),
    // then the next weapon's own equip animation plays (Nightreign's WeaponChangeEnd behind an Event state)
    if (switches > 0 && gd) {
        const int next = (idx + 1) % 3;
        const int32_t v = next;
        if (game::SafeCopy(reinterpret_cast<void*>(*gd + kRightIndex), &v, sizeof v))
            PlayEquipOf(c, player, *gd, next, "switch away");
        g = State{};  // MHW mode ends (the next Tick sees the other weapon)
        return;
    }

    const Input in = Read(menuOpen);
    // Our idle is an Event state: from inside one the game refuses the map, the menu and every interact prompt (agent
    // test 2026-12-22: stuck in the Roundtable Hold with an MHW weapon out). Such a press hands the hunter to the game's
    // own idle and is repeated there; the next attack, dodge or 5 s without native activity takes MHW's stance again.
    if (YieldTick(c, player, gd, idx, in, dt, menuOpen)) return;
    const bool lmbDown = in.lmb && !g.prev.lmb, rmbDown = in.rmb && !g.prev.rmb;
    const bool ctrlDown = in.ctrl && !g.prev.ctrl, spaceDown = in.space && !g.prev.space;
    const bool itemDown = in.item && !g.prev.item;
    const auto dir = InputYaw(in, player);
    g.t += dt;
    if (g.chargeClock) g.chargeT += dt;

    // what is the engine playing? a native animation (hit reaction, death, item use ...) is waited out
    const auto anim = game::CurrentAnimation(player);
    float clipT = g.t;
    if (anim) {
        if (g.anim == anim->id && anim->length > 0) { g.length = anim->length; clipT = anim->time; }
        const bool ours = c.ours.contains(anim->id);
        const bool ownEnd = g.length > 0 && g.t >= g.length - 0.25f;
        if (!ours && g.role.size() && g.t > 0.3f && !ownEnd && g.mode != Mode::Heal) {
            if (g.externalAnim < 0) { g.externalAnim = anim->id; g.externalT = 0; }
            g.externalT += dt;
            const bool done = anim->id != g.externalAnim || anim->length <= 0 ||
                              anim->time >= anim->length - 0.05f || g.externalT > 6.f;
            if (!done) { g.prev = in; g_trail.clear(); g_trailLeft.clear(); return; }
            log::Info("mhw_weapon: native anim {} over, back to MHW", g.externalAnim);
            g.externalAnim = -1;
            g.role.clear();
            g.mode = Mode::Neutral;
            g.chargeClock = false;
        }
        if (ours) g.externalAnim = -1;
    }
    SoundTick(c, clipT);
    MechTick(c, player, dt);
    EffectsTick(c, player, clipT, dt);    // (also refreshes the button guide; no blade data for generic roles)
    DamageTick(c, player, clipT);
    if (c.generic) TrackHp(player);

    if (g.turnLeft > 0) {  // quick turn toward the stick at the start of an action (MHW rotates over the first frames)
        g.turnLeft -= dt;
        TurnToward(player, g.turnYaw, 11.f, dt);
    }
    const bool clipEnded = g.length > 0 && g.t >= g.length - 0.12f;  // next clip a little early: the blend covers it
    const bool both = (lmbDown && in.rmb) || (rmbDown && in.lmb);

    if (c.gun && g.mode != Mode::Heal && g.mode != Mode::Draw) {
        if (itemDown && gd && !in.aim && (g.mode == Mode::Neutral || g.mode == Mode::Walk)) {  // the flask: gun away first
            g.mode = Mode::Heal; g.healPhase = 1; g.healT = 0; g.guide.clear();
            Play(c, player, "sheathe");
        } else {
            GunTick(c, player, in, dir, dt, clipEnded);
        }
        g.prev = in;
        return;
    }
    if (c.generic && g.mode != Mode::Heal && g.mode != Mode::Draw) {
        GraphTick(c, player, in, dir, dt, clipEnded, gd);
        if (g.mode == Mode::Neutral || g.mode == Mode::Walk || g.mode == Mode::Dodge) g.guide = c.guidePrefix + ":neutral";
        g.prev = in;
        return;
    }
    switch (g.mode) {
    // ---- flask (owner: "when you try and heal it does the animation to put it away then you heal then it takes it
    // back out"): MHW's sheathe (the sword vanishes at the back: TAE hide), then Nightreign's own item use (the game
    // drinks the flask: heal + charge), then MHW's draw ------------------------------------------------------------
    case Mode::Heal: {
        g.healT += dt;
        if (g.healPhase == 1 && clipEnded && gd) {
            const int32_t unarmed = kUnarmed;
            g_healing = true;  // the right slot shows nothing while drinking (writing the active slot swaps the model)
            game::SafeCopy(reinterpret_cast<void*>(*gd + kRightWeapon0 + size_t(idx) * 8), &unarmed, sizeof unarmed);
            arena2d::InjectPad(0x4000, 150, true);  // X = use item, through the game's own input (also without a pad)
            g.healPhase = 2;
            g.healTries = 0;
            g.healT = 0;
            g.healSeen = false;
            log::Info("mhw_weapon: flask - sword put away, using the item");
        } else if (g.healPhase == 2) {
            const bool native = anim && !c.ours.contains(anim->id) && anim->id != 0;
            if (native && g.healT > 0.2f) g.healSeen = true;
            if (!g.healSeen && g.healTries < 4 && g.healT > 0.45f * float(g.healTries + 1)) {  // the game was not ready for it yet
                if (++g.healTries % 2) arena2d::PressKey(0x4000, 120); else arena2d::InjectPad(0x4000, 120, true);
            }
            const bool over = (g.healSeen && (!native || anim->time >= anim->length - 0.05f)) || g.healT > (g.healSeen ? 6.f : 2.6f);
            if (over && gd) {
                game::SafeCopy(reinterpret_cast<void*>(*gd + kRightWeapon0 + size_t(idx) * 8), &g.weapon, sizeof g.weapon);
                g_healing = false;
                g.healPhase = 3;
                g.mode = Mode::Draw;
                g.guide = "neutral";
                Play(c, player, "draw");
                log::Info("mhw_weapon: flask - {}, drawing again", g.healSeen ? "drank" : "no item use seen");
            }
        }
        break;
    }
    case Mode::Draw:
        if (clipEnded || (dir && g.t > 0.5f)) { g.drawn = true; g.mode = Mode::Neutral; g.role.clear(); }
        break;
    // ---- the wind-up (cIdleToCharge 124): Y still held at 0.534 s -> charge entry 125 -> hold; released -> the
    // plain Overhead Slash (128 entered at frame 11) when the wind-up ends ---------------------------------------------
    case Mode::Windup:
        if (dir) TurnToward(player, *dir, 1.6f, dt);
        if (spaceDown) { Dodge(c, player, dir); break; }
        if (g.t >= c.windupHold && in.lmb) { GoNode(c, player, "charge_entry", std::nullopt); break; }
        if (!in.lmb && g.t >= c.windupTap) { g.relLevel = 1; GoNode(c, player, "vslash_tap", std::nullopt); }
        break;
    // ---- charging ------------------------------------------------------------------------------------------------
    case Mode::Charge: {
        if (dir) TurnToward(player, *dir, 1.6f, dt);  // MHW lets the hunter aim while charging
        if (const int lv = Level(c, g.chargeT); lv > g.shownLevel) {  // MHW's charge-level flash + sound
            g.shownLevel = lv;
            PlayFile(g_sounds.charge[size_t(lv - 1)], 1.f);
            static const ImU32 colors[3] = {IM_COL32(255, 245, 215, 255), IM_COL32(255, 210, 130, 255), IM_COL32(255, 120, 60, 255)};
            g_flashes.push_back({"fx_glint.etdi", 0.9f + 0.45f * float(lv), 0.32f, 0, 0.78f, colors[lv - 1]});
            g_flashes.push_back({"fx_glow.etdi", 0.7f + 0.3f * float(lv), 0.4f, 0, 0.6f, colors[lv - 1]});
            if (lv == 3) g_flashes.push_back({"fx_ring.etdi", 1.6f, 0.35f, 0, 0.6f, colors[2], true});
        }
        if (!g.overShown && g.chargeT >= c.overAt) { g.overShown = true; Play(c, player, c.overRole[size_t(g.stage)]); }
        g.bHeld = in.rmb ? g.bHeld + dt : 0;
        if (spaceDown) Dodge(c, player, dir);
        else if (g.bHeld >= 0.05f) GoNode(c, player, c.tackleNode[size_t(g.stage)], dir);  // B: Tackle -> next stage
        else if (!in.lmb) Release(c, player, Level(c, g.chargeT));
        else if (g.chargeT >= c.autoAt) Release(c, player, c.autoLevel);  // MHW lets go by itself, as Lv2
        break;
    }
    // ---- a graph node: buffer the inputs, run them at their combo points ------------------------------------------
    case Mode::Node: {
        const auto it = c.graph.find(g.node);
        if (it == c.graph.end()) { g.mode = Mode::Neutral; break; }
        const auto& node = it->second;
        if (g.t > 0.1f) {
            char b = 0;
            if (both) b = 'X';
            else if (spaceDown) b = 'A';
            else if (lmbDown) b = dir ? 'S' : 'Y';
            else if (rmbDown) b = 'B';
            if ((b == 'B' && (g.buffered == 'Y' || g.buffered == 'S')) || ((b == 'Y' || b == 'S') && g.buffered == 'B'))
                if (g.t - g.bufferedAt < 0.12f) b = 'X';
            if (b) { g.buffered = b; g.bufferedAt = g.t; }
        }
        if (g.buffered) {
            const char b = g.buffered;
            const char* key = b == 'X' ? "YB" : b == 'A' ? "A" : b == 'B' ? "B" : b == 'S' ? "YS" : "Y";
            auto e = node.edges.find(key);
            if (e == node.edges.end() && b == 'S') e = node.edges.find("Y");
            if (e != node.edges.end() && g.t >= e->second.at) {
                g.buffered = 0;
                GoNode(c, player, e->second.to, dir);
                break;
            }
            if (e == node.edges.end() && node.next.empty() && b != 'A') g.buffered = b;  // kept for neutral below
        }
        if (!node.next.empty()) {  // a link: on to its target
            if (clipEnded) {  // a press made during the link carries into its target
                const char keep = g.buffered;
                GoNode(c, player, node.next, std::nullopt);
                if (g.mode == Mode::Node) { g.buffered = keep; g.bufferedAt = 0; }
            }
            break;
        }
        const auto free = c.freeAt.find(g.role);
        const bool moveCancel = dir && free != c.freeAt.end() && g.t >= free->second;
        if (!clipEnded && !moveCancel) break;
        const char pending = std::exchange(g.buffered, char(0));
        g.role.clear();
        g.mode = Mode::Neutral;
        if (pending == 'Y' || pending == 'S') { Windup(c, player, dir); break; }
        if (pending == 'B') { GoNode(c, player, "wide_slash", dir); break; }
        if (pending == 'X') { GoNode(c, player, "rising_slash", dir); break; }
        if (pending == 'A') { Dodge(c, player, dir); break; }
        Neutral(c, player, dir);
        break;
    }
    // ---- roll: early Y = Tackle / B = Wide Slash (0.633 s), later ones from the roll's end (0.884 s), A rolls again --
    case Mode::Dodge: {
        if (lmbDown || rmbDown) { g.dodgeIn = lmbDown ? 'Y' : 'B'; g.dodgeInAt = g.t; }
        if (spaceDown) g.dodgeIn = 'A';
        if (g.dodgeIn == 'Y' && g.dodgeInAt < c.dodgeEarly && g.t >= c.dodgeEarlyAt) { GoNode(c, player, "tackle_from_roll", dir); break; }
        if (g.dodgeIn == 'B' && g.dodgeInAt < c.dodgeEarly && g.t >= c.dodgeEarlyAt) { GoNode(c, player, "wide_slash", dir); break; }
        if (g.dodgeIn == 'Y' && g.t >= c.dodgeLate) { Windup(c, player, dir); break; }
        if (g.dodgeIn == 'B' && g.t >= c.dodgeLate) { GoNode(c, player, "wide_slash", dir); break; }
        if (g.dodgeIn == 'A' && g.t >= c.dodgeAgain) { Dodge(c, player, dir); break; }
        if (clipEnded || (dir && g.t >= c.dodgeLate + 0.2f)) { g.role.clear(); Neutral(c, player, dir); }
        break;
    }
    // ---- guard (RT held): start 5 -> hold 6 -> end 7 on release; Y = Kick ------------------------------------------
    case Mode::Guard:
        g.guide = "guard";
        if (g.guardPhase == 0 && clipEnded) { g.guardPhase = 1; Play(c, player, "guard"); }
        if (g.guardPhase < 2 && lmbDown && (g.guardPhase == 1 || g.t >= c.kickFrom)) { GoNode(c, player, "kick", dir); break; }
        if (g.guardPhase < 2 && !in.ctrl) { g.guardPhase = 2; Play(c, player, "guard_end"); }
        else if (g.guardPhase == 2 && clipEnded) { g.role.clear(); Neutral(c, player, dir); }
        break;
    // ---- neutral (MHW: combos reset once the hunter is back to neutral) --------------------------------------------
    default:
        if (itemDown && gd) {  // the flask: put the sword away first
            g.mode = Mode::Heal;
            g.healPhase = 1;
            g.healT = 0;
            g.guide.clear();
            Play(c, player, "sheathe");
        } else if (spaceDown) {
            Dodge(c, player, dir);
        } else if (both) {
            GoNode(c, player, "rising_slash", dir);
        } else if (lmbDown) {
            Windup(c, player, dir);
        } else if (rmbDown) {
            GoNode(c, player, "wide_slash", dir);
        } else if (ctrlDown) {
            g.mode = Mode::Guard;
            g.guardPhase = 0;
            Play(c, player, "guard_start");
        } else {
            if (dir) TurnToward(player, *dir, 4.0f, dt);
            Neutral(c, player, dir);
        }
        break;
    }
    g.prev = in;
}

void Draw() {
    const ImGuiIO& io = ImGui::GetIO();
    g_screenW = io.DisplaySize.x;
    g_screenH = io.DisplaySize.y;
    DrawGun(io);
    HudSnap s;
    {
        std::lock_guard lock(g_hudMutex);
        s = g_hudSnap;
    }
    if (!s.on) return;
    ImDrawList* dl = ImGui::GetBackgroundDrawList();
    // sword effects (MHW's own light textures), under the HUD
    for (const auto& q : s.fx) {
        const auto t = platform::overlay::GetTexture(q.tex);
        if (!t.id) continue;
        dl->AddImageQuad(static_cast<ImTextureID>(t.id), q.p[0], q.p[1], q.p[2], q.p[3], {0, 0}, {1, 0}, {1, 1}, {0, 1}, q.color);
    }
    if (s.gauge >= 0) {  // Spirit Gauge: fill in the aura's colour, the thin line under it = time left on the aura
        const float k = std::min(io.DisplaySize.x / 1920.f, io.DisplaySize.y / 1080.f);
        const ImVec2 at{255 * k, 102 * k};  // under the stamina bar, where MHW has it
        const float w = 300 * k, h = 12 * k;
        ImDrawList* fg = ImGui::GetForegroundDrawList();
        fg->AddRectFilled({at.x - 3 * k, at.y - 3 * k}, {at.x + w + 3 * k, at.y + h + 3 * k}, IM_COL32(0, 0, 0, 170), 4 * k);
        fg->AddRectFilled(at, {at.x + w * std::clamp(s.gauge, 0.f, 1.f), at.y + h}, IM_COL32(200, 40, 35, 255), 2 * k);
        fg->AddRect({at.x - 3 * k, at.y - 3 * k}, {at.x + w + 3 * k, at.y + h + 3 * k}, s.aura ? kAuraTrail[size_t(s.aura)] : IM_COL32(120, 115, 105, 255), 4 * k, 0, (s.aura ? 3.f : 1.5f) * k);
        if (s.aura) fg->AddRectFilled({at.x, at.y + h + 6 * k}, {at.x + w * std::clamp(s.auraLeft, 0.f, 1.f), at.y + h + 9 * k}, kAuraTrail[size_t(s.aura)]);
    }
    if (s.lines.empty()) return;
    // MHW's button guide: top right, one line per follow-up, name then button glyphs, right-aligned
    const float scale = std::min(io.DisplaySize.x / 1920.f, io.DisplaySize.y / 1080.f);
    ImFont* font = static_cast<ImFont*>(platform::overlay::BossFont());
    if (!font) font = ImGui::GetFont();
    ImDrawList* fg = ImGui::GetForegroundDrawList();
    const float size = 23 * scale, icon = 34 * scale, line = 40 * scale, small = 16 * scale;
    const float right = io.DisplaySize.x - 36 * scale;
    float y = std::max(150 * scale, poopreign::items::HudBottom() + 14 * scale);
    const float panelH = line * float(s.lines.size()) + 12 * scale;
    fg->AddRectFilledMultiColor({right - 430 * scale, y - 8 * scale}, {right + 20 * scale, y - 8 * scale + panelH},
                                IM_COL32(0, 0, 0, 0), IM_COL32(0, 0, 0, 120), IM_COL32(0, 0, 0, 120), IM_COL32(0, 0, 0, 0));
    for (const auto& l : s.lines) {
        float x = right;
        for (size_t k = l.buttons.size(); k-- > 0;) {
            const auto& b = l.buttons[k];
            const std::string glyph = s.pad ? "pad_" + b.pad : "kbm_" + b.kbm;
            const auto t = platform::overlay::GetTexture(g_hudDir + L"/" + std::wstring(glyph.begin(), glyph.end()) + L".etdi");
            if (b.mod == "hold") {
                const float w = font->CalcTextSizeA(small, 1e4f, 0, g_guide.hold.c_str()).x;
                fg->AddText(font, small, {x - w, y + (icon - small) * 0.5f}, IM_COL32(230, 220, 190, 255), g_guide.hold.c_str());
                x -= w + 4 * scale;
            }
            if (t.id) fg->AddImage(static_cast<ImTextureID>(t.id), {x - icon, y}, {x, y + icon});
            else if (const std::string& key = s.pad ? b.pad : b.kbm; !key.empty()) {  // a key without a picture: a drawn key cap
                fg->AddRectFilled({x - icon + 4 * scale, y + 4 * scale}, {x - 4 * scale, y + icon - 4 * scale}, IM_COL32(225, 222, 212, 235), 4 * scale);
                const auto kw = font->CalcTextSizeA(size, 1e4f, 0, key.c_str());
                fg->AddText(font, size, {x - (icon + kw.x) * 0.5f, y + (icon - kw.y) * 0.5f}, IM_COL32(25, 25, 28, 255), key.c_str());
            }
            if (b.mod == "release") {  // MHW draws a release arrow over the button
                const float cx = x - icon * 0.5f;
                fg->AddTriangleFilled({cx, y - 6 * scale}, {cx - 6 * scale, y + 2 * scale}, {cx + 6 * scale, y + 2 * scale}, IM_COL32(255, 230, 150, 255));
            }
            x -= icon;
            if (k > 0) {
                const char* j = l.join.c_str();
                const float w = font->CalcTextSizeA(size, 1e4f, 0, j).x;
                fg->AddText(font, size, {x - w - 2 * scale, y + (icon - size) * 0.5f}, IM_COL32(240, 235, 220, 255), j);
                x -= w + 4 * scale;
            }
        }
        const float w = font->CalcTextSizeA(size, 1e4f, 0, l.text.c_str()).x;
        const ImVec2 at{x - w - 12 * scale, y + (icon - size) * 0.5f};
        fg->AddText(font, size, {at.x + scale, at.y + scale}, IM_COL32(0, 0, 0, 200), l.text.c_str());
        fg->AddText(font, size, at, IM_COL32(245, 240, 225, 255), l.text.c_str());
        y += line;
    }
}

}  // namespace nbl::lab::mhw_weapon
