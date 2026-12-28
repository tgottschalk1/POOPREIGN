#include "lab/boss_ai.hpp"

#include <filesystem>
#include <algorithm>
#include <cmath>
#include <format>
#include <fstream>
#include <numbers>
#include <stdexcept>
#include <nlohmann/json.hpp>
#include "game/chr.hpp"
#include "game/layout.hpp"
#include "platform/log.hpp"

namespace nbl::lab {
namespace {
constexpr float Pi = std::numbers::pi_v<float>;
constexpr float LoopLead = .06f;  // s before a walk loop's end that its next cycle is requested (request -> play: 1 frame)
float Wrap(float angle) { return std::remainder(angle, 2 * Pi); }
const AnimDef* Animation(const BossDef& def, int id) {
    const auto it = std::find_if(def.animations.begin(), def.animations.end(), [id](const auto& a) { return a.id == id; });
    return it == def.animations.end() ? nullptr : &*it;
}
bool SoulsTable(const BossDef& def) {
    // The original DS1 catalog says "Dark Souls 1": without it those imports never got the source-table paths
    // (walk loops requested before their end, clip-clock attack windows) and paused every walk cycle (owner 2026-12-08).
    return def.sourceGame == "Dark Souls 1" || def.sourceGame == "Dark Souls Remastered" || def.sourceGame == "Dark Souls" ||
           def.sourceGame == "Dark Souls II" || def.sourceGame == "Dark Souls III";
}
bool Critical(const BossDef& def, int id) {
    if (std::find(def.ai->criticalReactions.begin(), def.ai->criticalReactions.end(), id) != def.ai->criticalReactions.end())
        return true;
    // These are Nightreign graph state IDs, not source clip IDs. The native graph can report them even when the
    // imported animation list only names the source motion. DS3 tables currently omit these receiver families.
    if (!SoulsTable(def)) return false;
    switch (id) {
    case 11000: case 11001: case 11002: case 11010: case 11011: case 11012:
    case 11050: case 11051: case 11060: case 11061: case 11062: case 11070: case 11071:
        return true;
    default: return false;
    }
}
}
std::shared_ptr<const AiConfig> LoadAi(const std::string& path, const std::vector<AnimDef>& animations) {
    std::ifstream input(path);
    const auto j = nlohmann::json::parse(input, nullptr, true, true);
    auto c = std::make_shared<AiConfig>();
    c->idle = j.value("idle", 0);
    c->death = j.at("death");
    c->walk = j.at("walk"); c->run = j.at("run");
    c->runDistance = j.value("run_distance", 9.f); c->turnSpeed = j.value("turn_speed_deg", 90.f);
    c->distanceOffset = j.value("distance_offset_m", 0.f);
    if (!std::isfinite(c->distanceOffset) || c->distanceOffset < 0)
        throw std::runtime_error("AI distance offset must be finite and nonnegative");
    const auto& t = j.at("turn");
    c->turnLeft = t.at("left90"); c->turnRight = t.at("right90");
    c->turnLeft180 = t.at("left180"); c->turnRight180 = t.at("right180");
    for (const auto& [id, a] : j.at("attacks").items()) {
        AiAttack attack{a.at("min"), a.at("max"), a.value("combo", -1), a.value("combo_chance", 0), a.value("combo_require_range", true), {}};
        attack.animation = a.value("animation", std::stoi(id));
        attack.aimTolerance = a.value("aim_tolerance_deg", 180.f);
        attack.trackUntil = a.value("track_until", 0.f);
        for (const auto& w : a.value("turn_schedule", nlohmann::json::array())) {
            const std::array<float, 3> win{w.at(0).get<float>(), w.at(1).get<float>(), w.at(2).get<float>()};
            if (!std::isfinite(win[0]) || !std::isfinite(win[1]) || !std::isfinite(win[2]) || win[1] < win[0] || win[2] < 0 || win[2] > 2000)
                throw std::runtime_error("invalid AI attack turn_schedule window");
            attack.turnSchedule.push_back(win);
        }
        attack.cancelAt = a.value("cancel_at", 0.f);
        if (!std::isfinite(attack.cancelAt) || attack.cancelAt < 0) throw std::runtime_error("invalid AI attack cancel_at");
        attack.closeOk = a.value("close_ok", false);
        attack.ranged = a.value("ranged", false);
        attack.dashTo = a.value("dash_to", 0.f);
        if (!std::isfinite(attack.dashTo) || attack.dashTo < 0) throw std::runtime_error("invalid AI attack dash_to");
        attack.passBy = a.value("pass_by_m", 0.f);
        attack.wallClips = a.value("wall_clips", std::vector<int>{});
        for (const auto& v : a.value("range_variants", nlohmann::json::array())) {
            AiAttack::RangeVariant rv{v.at("animation").get<int>(), v.at("min").get<float>(), v.at("max").get<float>()};
            if (!std::isfinite(rv.min) || !std::isfinite(rv.max) || rv.max <= rv.min) throw std::runtime_error("invalid AI range variant");
            attack.rangeVariants.push_back(rv);
        }
        if (!std::isfinite(attack.passBy) || attack.passBy < 0) throw std::runtime_error("invalid AI attack pass_by_m");
        for (const auto& v : a.value("variants", nlohmann::json::array())) {
            const float deg = v.at("turn_deg").get<float>();
            if (!std::isfinite(deg) || std::abs(deg) > 360) throw std::runtime_error("invalid AI attack variant turn");
            attack.variants.push_back({v.at("animation").get<int>(), deg * Pi / 180, std::nullopt});
            if (v.contains("clips")) attack.variants.back().clips = v.at("clips").get<std::vector<int>>();
        }
        if (!std::isfinite(attack.trackUntil) || attack.trackUntil < 0) throw std::runtime_error("invalid AI attack track_until");
        if (a.contains("combo_branches"))
            for (const auto& branch : a.at("combo_branches"))
                attack.comboBranches.push_back({branch.at("chance"), branch.at("clips").get<std::vector<int>>(), branch.value("full", false)});
        if (a.contains("effects"))
            for (const auto& e : a.at("effects")) {
                AiAttack::Effect fx{e.at("kind").get<std::string>(), e.value("id", std::string()), e.value("at", 0.f), e.value("until", 0.f),
                                    e.value("distance", 3.f), e.value("strength", 6.f), e.value("count", 1), e.value("max", 4),
                                    e.value("random", false), e.value("front", false), {}};
                for (const auto& o : e.value("options", nlohmann::json::array())) {
                    AiAttack::Option option{o.value("weight", 1), o.value("distance", 3.f), o.value("random", false), o.value("front", false),
                                            o.value("follow", std::vector<int>{})};
                    if (option.weight <= 0 || !std::isfinite(option.distance) || option.distance < 0) throw std::runtime_error("invalid AI teleport option");
                    fx.options.push_back(std::move(option));
                }
                fx.ids = e.value("ids", std::vector<std::string>{});
                if (fx.kind != "teleport" && fx.kind != "summon" && fx.kind != "pull" && fx.kind != "speffect") throw std::runtime_error("unknown AI attack effect " + fx.kind);
                if (fx.kind == "speffect" && (fx.id.empty() || fx.id.find_first_not_of("0123456789") != std::string::npos))
                    throw std::runtime_error("AI speffect effect needs a numeric SpEffect id");
                if (fx.kind == "summon" && fx.id.empty() && fx.ids.empty()) throw std::runtime_error("AI summon effect needs a registry id");
                attack.effects.push_back(std::move(fx));
            }
        c->attacks.emplace(std::stoi(id), std::move(attack));
    }
    for (const auto& b : j.at("bands")) {
        AiBand band; band.min = b.at("min_dist");
        for (const auto& [id, weight] : b.at("weights").items()) {
            if (!weight.is_number_integer()) throw std::runtime_error("AI selection weights must be integers");
            band.weights.emplace(std::stoi(id), weight.get<int>());
        }
        c->bands.push_back(std::move(band));
    }
    std::sort(c->bands.begin(), c->bands.end(), [](const auto& a, const auto& b) { return a.min > b.min; });
    const auto& r = j.at("reposition");
    c->stepBack = r.at("step_back"); c->left = r.at("strafe_left"); c->right = r.at("strafe_right"); c->leave = r.at("leave");
    c->stepWeight = r.value("step_back_weight", 30); c->strafeWeight = r.value("strafe_weight", 55); c->leaveWeight = r.value("leave_weight", 15);
    c->strafeTime = r.value("strafe_time", 2.5f); c->leaveTime = r.value("leave_time", 2.f);
    for (const auto& [id, odds] : j.at("reposition_odds").items()) c->repositionOdds.emplace(std::stoi(id), odds.get<int>());
    const auto cooldowns = j.value("source_cooldowns", nlohmann::json::object());  // a named copy: iterating the temporary dangles
    for (const auto& [id, seconds] : cooldowns.items()) {
        const float s = seconds.get<float>();
        if (!std::isfinite(s) || s < 0 || s > 600) throw std::runtime_error("invalid AI source cooldown");
        if (s > 0) c->cooldowns.emplace(std::stoi(id), s);
    }
    const auto cooldownWeights = j.value("source_cooldown_weights", nlohmann::json::object());
    for (const auto& [id, value] : cooldownWeights.items()) {
        const float weight = value.get<float>();
        if (!std::isfinite(weight) || weight < 0 || weight > 100) throw std::runtime_error("invalid AI cooled weight");
        c->cooldownWeights.emplace(std::stoi(id), weight);
    }
    c->trackTime = j.value("track_time", .5f);
    c->recoverMin = j.at("recover_time")[0]; c->recoverMax = j.at("recover_time")[1];
    c->reactions = j.at("reactions").get<std::vector<int>>();
    c->criticalReactions = j.value("critical_reactions", std::vector<int>{});
    c->repositionFromRoot = j.value("reposition_from_root", false);
    c->trackOutsideTurnWindows = j.value("track_outside_turn_windows", false);
    if (j.contains("rear_attacks")) {
        const auto& ra = j.at("rear_attacks");
        for (const auto& [id, weight] : ra.at("weights").items()) {
            if (!weight.is_number_integer() || weight.get<int>() < 0) throw std::runtime_error("AI rear weights must be nonnegative integers");
            if (!c->attacks.contains(std::stoi(id))) throw std::runtime_error("AI rear weight references unknown attack " + id);
            c->rearWeights.emplace(std::stoi(id), weight.get<int>());
        }
        c->rearAngleDeg = ra.value("min_angle_deg", 120.f);
        c->rearHoldFacing = ra.value("hold_facing", false);
        if (!(c->rearAngleDeg > 0 && c->rearAngleDeg <= 180) ||
            !std::any_of(c->rearWeights.begin(), c->rearWeights.end(), [](const auto& entry){ return entry.second > 0; }))
            throw std::runtime_error("invalid rear cone or empty attack pool");
        c->rearMaxDist = ra.at("max_dist"); c->rearChance = ra.value("chance", 60);
        if (!std::isfinite(c->rearMaxDist) || c->rearMaxDist <= 0 || c->rearChance < 0 || c->rearChance > 100)
            throw std::runtime_error("invalid AI rear attacks");
    }
    if (j.contains("low_hp_variant")) {
        c->variantBelowHp = j.at("low_hp_variant").at("below_hp"); c->variantOffset = j.at("low_hp_variant").at("offset");
        if (c->variantBelowHp <= 0 || c->variantBelowHp >= 1 || c->variantOffset <= 0) throw std::runtime_error("invalid AI low-HP variant");
    }
    if (j.contains("hit_escape")) {
        const auto& ej = j.at("hit_escape");
        AiConfig::HitEscape escape{ej.at("clip").get<int>(), ej.value("chance", 100), ej.value("cooldown", 5.f),
                                   ej.value("within_m", 0.f), ej.value("enter_m", 0.f)};
        if (!c->attacks.contains(escape.clip) || escape.chance <= 0 || escape.chance > 100 || !std::isfinite(escape.cooldown) || escape.cooldown < 0 ||
            !std::isfinite(escape.withinM) || escape.withinM < 0 || !std::isfinite(escape.enterM) || escape.enterM < 0)
            throw std::runtime_error("invalid AI hit_escape");
        c->hitEscape = escape;
    }
    if (j.contains("heal")) {
        const auto& hj = j.at("heal");
        AiHeal heal{hj.at("clip"), hj.value("chance", 100), hj.value("below_hp", .4f), hj.value("amount", .5f), hj.value("cooldown", 30.f), hj.value("at", .5f)};
        if (!c->attacks.contains(heal.clip) || heal.chance < 0 || heal.chance > 100 || heal.belowHp <= 0 || heal.belowHp > 1 ||
            heal.amount <= 0 || heal.amount > 1 || heal.cooldown < 0 || heal.at < 0)
            throw std::runtime_error("invalid AI heal");
        c->heal = heal;
    }
    if (j.contains("stagger")) {
        const auto& st = j.at("stagger");
        AiStagger stagger{st.at("threshold"), st.value("reset_time", 3.f), st.at("clips").get<std::vector<int>>(), st.value("hp_fraction", -1.f)};
        if (!std::isfinite(stagger.threshold) || stagger.threshold < 0 || stagger.resetTime <= 0 ||
            (stagger.clips.size() != 1 && stagger.clips.size() != 4))
            throw std::runtime_error("invalid AI stagger");
        for (int id : stagger.clips)
            if (std::find(c->reactions.begin(), c->reactions.end(), id) == c->reactions.end())
                throw std::runtime_error("AI stagger clip must be a listed reaction");
        c->stagger = std::move(stagger);
    }
    if (j.contains("leap")) { c->leap = j["leap"].at("id"); c->leapChance = j["leap"].value("chance", 0); }
    if (j.contains("mounted")) {
        c->mounted = true;
        c->passChance = j["mounted"].value("pass_chance", 60);
        c->passTime = j["mounted"].value("pass_time", 2.0f);
        if (c->passChance < 0 || c->passChance > 100 || !std::isfinite(c->passTime) || c->passTime <= 0)
            throw std::runtime_error("invalid AI mounted settings");
    }
    c->moveSpeed = j.value("controller_move_speed", 0.f);
    if (!std::isfinite(c->moveSpeed) || c->moveSpeed < 0 || c->moveSpeed > 60) throw std::runtime_error("invalid AI controller_move_speed");
    c->rotateInPlace = c->turnLeft == c->idle && c->turnRight == c->idle && c->turnLeft180 == c->idle && c->turnRight180 == c->idle;
    if (j.contains("exit")) {
        const auto& ex = j.at("exit");
        c->exitAttack = ex.at("attack");
        c->exitAfterMin = ex.at("after_s")[0]; c->exitAfterMax = ex.at("after_s")[1];
        if (!(c->exitAfterMin > 0) || c->exitAfterMax < c->exitAfterMin) throw std::runtime_error("invalid AI table exit");
    }
    if (const auto turning = j.value("turning", std::string()); !turning.empty()) {
        if (turning != "clip") throw std::runtime_error("unknown AI turning mode " + turning);
        c->clipTurns = true;
        c->turnAccel = j.value("turn_accel_deg", 0.f);
        if (!std::isfinite(c->turnAccel) || c->turnAccel < 0) throw std::runtime_error("invalid AI turn_accel_deg");
        c->turnThreshold = j.value("turn_threshold_deg", 30.f) * Pi / 180;
        c->turnBig = j.value("turn_big_deg", 120.f) * Pi / 180;
        if (!(c->turnThreshold > 0) || !(c->turnBig > c->turnThreshold) || c->turnBig > Pi)
            throw std::runtime_error("invalid AI clip turning thresholds");
    }
    // Locomotion poses are never reactions: an idle fallback listed as a (critical) reaction would hand the boss to
    // the native engine every time it idles, and the controller would never act again (Magma Worm, Mithrix).
    for (auto* list : {&c->reactions, &c->criticalReactions})
        std::erase_if(*list, [&](int id) { return id == c->idle || id == c->walk || id == c->run; });
    if (c->stagger && std::any_of(c->stagger->clips.begin(), c->stagger->clips.end(), [&](int id) {
            return std::find(c->reactions.begin(), c->reactions.end(), id) == c->reactions.end(); }))
        c->stagger.reset();
    if (j.contains("phases")) {
        const auto folder = std::filesystem::path(path).parent_path();
        float previous = 1.f;
        for (const auto& pj : j.at("phases")) {
            AiPhase phase{pj.at("below_hp"), pj.value("transition", std::vector<int>{}), nullptr, {}};
            for (const auto& sj : pj.value("summons", nlohmann::json::array())) {
                const auto id = sj.at("id").get<std::string>();
                const int count = sj.value("count", 1);
                if (id.empty() || count < 1 || count > 8) throw std::runtime_error("invalid AI phase summon");
                phase.summons.push_back({id, count});
            }
            if (!std::isfinite(phase.belowHp) || phase.belowHp <= 0 || phase.belowHp >= previous)
                throw std::runtime_error("AI phases need descending thresholds in (0, 1)");
            previous = phase.belowHp;
            phase.ai = LoadAi((folder / pj.at("config").get<std::string>()).string(), animations);
            if (!phase.ai->phases.empty()) throw std::runtime_error("AI phase tables cannot nest phases");
            for (int id : phase.transition)
                if (std::none_of(animations.begin(), animations.end(), [id](const auto& a) { return a.id == id && a.duration > 0 && a.request >= 0; }))
                    throw std::runtime_error("AI phase transition references absent animation " + std::to_string(id));
            c->phases.push_back(std::move(phase));
        }
    }
    auto check = [&](int id) {
        if (std::none_of(animations.begin(), animations.end(), [id](const auto& a) { return a.id == id && a.duration > 0 && a.request >= 0; }))
            throw std::runtime_error("AI references absent animation " + std::to_string(id));
    };
    if (j.contains("styles")) {
        if (!c->phases.empty()) throw std::runtime_error("AI styles and phases cannot be combined");
        const auto folder = std::filesystem::path(path).parent_path();
        for (const auto& sj : j.at("styles")) {
            const int clip = sj.at("clip");
            check(clip);
            const auto config = sj.value("config", std::string());
            auto style = config.empty() ? nullptr : LoadAi((folder / config).string(), animations);
            if (style && (!style->phases.empty() || !style->styles.empty())) throw std::runtime_error("AI style tables cannot nest");
            c->styles.push_back({clip, std::move(style)});
        }
    }
    for (int id : {c->idle, c->death, c->walk, c->run, c->turnLeft, c->turnRight, c->turnLeft180, c->turnRight180, c->stepBack, c->left, c->right, c->leave}) check(id);
    for (const auto& [id, a] : c->attacks) {
        check(a.animation);
        for (const auto& v : a.variants) {
            check(v.animation);
            if (v.clips) for (int clip : *v.clips) {
                if (!c->attacks.contains(clip)) throw std::runtime_error("AI variant follow-up has no attack definition");
                check(c->attacks.at(clip).animation);
            }
        }
        for (const auto& v : a.rangeVariants) check(v.animation);
        for (int clip : a.wallClips) {
            if (!c->attacks.contains(clip)) throw std::runtime_error("AI wall follow-up has no attack definition");
            check(c->attacks.at(clip).animation);
        }
        if (a.combo >= 0) {
            if (!c->attacks.contains(a.combo)) throw std::runtime_error("AI combo has no attack definition");
            check(c->attacks.at(a.combo).animation);
        }
        if (a.min < 0 || a.max < a.min || a.comboChance < 0 || a.comboChance > 100) throw std::runtime_error("invalid AI attack range/chance");
        if (!std::isfinite(a.aimTolerance) || a.aimTolerance <= 0 || a.aimTolerance > 180)
            throw std::runtime_error("invalid AI attack aim tolerance");
        int64_t branchTotal = 0;
        if (a.combo >= 0 && !a.comboBranches.empty()) throw std::runtime_error("AI attack mixes combo and combo branches");
        for (const auto& branch : a.comboBranches) {
            if (branch.chance <= 0 || branch.clips.empty()) throw std::runtime_error("invalid AI combo branch");
            branchTotal += branch.chance;
            for (int clip : branch.clips) {
                if (!c->attacks.contains(clip)) throw std::runtime_error("AI combo branch has no attack definition");
                check(c->attacks.at(clip).animation);
            }
        }
        if (branchTotal > 100) throw std::runtime_error("AI combo branch chance exceeds 100");
        for (const auto& fx : a.effects)
            for (const auto& option : fx.options)
                for (int follow : option.follow) {
                    if (!c->attacks.contains(follow)) throw std::runtime_error("AI teleport follow-up has no attack definition");
                    check(c->attacks.at(follow).animation);
                }
    }
    for (const auto& band : c->bands) {
        int64_t total = 0;
        for (const auto& [id, weight] : band.weights) {
            if (!c->attacks.contains(id) || weight < 0) throw std::runtime_error("invalid AI distance band");
            total += weight;
        }
        if (!std::isfinite(band.min) || band.min < 0 || total <= 0 || total > INT_MAX)
            throw std::runtime_error("invalid AI distance band total/range");
    }
    if (c->bands.empty() || c->turnSpeed <= 0 || c->recoverMin < 0 || c->recoverMax < c->recoverMin)
        throw std::runtime_error("invalid AI timings/bands");
    if (c->leap >= 0 && !c->attacks.contains(c->leap)) throw std::runtime_error("AI leap has no attack definition");
    if (j.contains("mhw")) {  // MHW think mode (docs/MHW_MONSTER_AI.md)
        const auto& mj = j.at("mhw");
        const auto folder = std::filesystem::path(path).parent_path();
        auto m = std::make_shared<MhwConfig>();
        m->tables = mhw::LoadTables((folder / mj.at("think").get<std::string>()).string());
        if (mj.contains("air_table")) {  // flying monsters: the flight locomotion table (ground-only monsters have none)
            m->air = LoadAi((folder / mj.at("air_table").get<std::string>()).string(), animations);
            if (m->air->mhw) throw std::runtime_error("MHW flight table cannot nest think tables");
        }
        if (mj.contains("stances")) {
            m->stanceFn = mj.at("stances").at("fn");
            const auto tables = mj.at("stances").at("tables");
            for (const auto& [k, file] : tables.items()) {
                auto table = LoadAi((folder / file.get<std::string>()).string(), animations);
                if (table->mhw) throw std::runtime_error("MHW stance table cannot nest think tables");
                m->stances[std::stoi(k)] = std::move(table);
            }
        }
        for (const auto& g : mj.value("gates", nlohmann::json::array())) {
            MhwConfig::Gate gate; gate.below = g.at("below");
            if (!(gate.below > 0) || gate.below >= 1 || (!m->gates.empty() && gate.below >= m->gates.back().below)) throw std::runtime_error("invalid MHW HP gate");
            const auto acts = g.at("actions");
            for (const auto& [k, v] : acts.items()) gate.actions[std::stoi(k)] = v.get<int>();
            m->gates.push_back(std::move(gate));
        }
        m->rank = mj.value("rank", 1); m->startContext = mj.value("start_context", 3); m->thenContext = mj.value("then_context", 1); m->toppleClip = mj.value("topple_clip", -1);
        m->landAction = mj.value("land_action", -1); m->maxFlight = mj.value("max_flight_s", 0.f);
        m->flyHeight = mj.value("fly_height_m", 4.f); m->arenaWall = mj.value("arena_wall_m", 0.f); m->hpBase = mj.value("hp_base", 3250.f); m->partHpMult = mj.value("part_hp_mult", 1.f); m->moveCap = mj.value("move_cap_s", 12.f);
        if (mj.contains("areas") && mj.at("areas").is_object()) { m->areaFn = mj.at("areas").at("fn"); m->areas = mj.at("areas").at("ids").get<std::vector<int>>(); }
        if (mj.contains("phases") && mj.at("phases").is_object()) { m->phaseFn = mj.at("phases").at("fn"); m->earlyFn = mj.at("phases").value("early", 0); m->phaseBelow = mj.at("phases").at("below").get<std::vector<float>>(); }
        if (mj.contains("timer") && mj.at("timer").is_object()) { m->timerTest = mj.at("timer").at("test"); m->timerSet = mj.at("timer").at("set"); }
        if (mj.contains("arrive_m")) { m->arriveGround = mj.at("arrive_m")[0]; m->arriveAir = mj.at("arrive_m")[1]; }
        for (int ctx : mj.value("transient_contexts", std::vector<int>{})) m->transient.insert(ctx);
        if (mj.contains("conditions"))
            for (const auto& [k, v] : mj.at("conditions").items()) m->fixedConditions[std::stoi(k)] = v.get<bool>();
        if (mj.contains("states"))
            for (const auto& [k, v] : mj.at("states").items()) m->fixedStates[std::stoi(k)] = v.get<int>();
        if (mj.contains("chances"))
            for (const auto& [k, v] : mj.at("chances").items()) {
                m->conditionChance[std::stoi(k)] = v.get<int>();
                if (v.get<int>() < 0 || v.get<int>() > 100) throw std::runtime_error("invalid MHW condition chance");
            }
        for (const auto& mo : mj.value("modes", nlohmann::json::array())) {
            MhwConfig::Mode mode;
            mode.fn = mo.at("fn"); mode.initial = mo.value("initial", 0); mode.timeout = mo.value("timeout_s", 0.f);
            mode.timeoutValue = mo.value("timeout_value", mode.initial); mode.enter = mo.value("enter", -1);
            if (mo.contains("enter_every_s")) mode.enterEvery = {mo.at("enter_every_s")[0].get<float>(), mo.at("enter_every_s")[1].get<float>()};
            mode.setValue = mo.value("set_value", -1);
            mode.setAttack = mo.value("set_attack", -1); mode.enterAt = mo.value("enter_at", -1);
            if (mo.contains("set_every_s")) mode.setEvery = {mo.at("set_every_s")[0].get<float>(), mo.at("set_every_s")[1].get<float>()};
            mode.hpBelow = mo.value("hp_below", -1.f); mode.hpValue = mo.value("hp_value", mode.initial);
            mode.pair = mo.value("pair", false);
            if (mode.pair) m->pairModes.insert(mode.fn);
            const auto onAction = mo.value("on_action", nlohmann::json::object());  // a named copy: .items() of a temporary dangles
            for (const auto& [k, v] : onAction.items()) mode.onAction[std::stoi(k)] = v.get<int>();
            m->modes.push_back(std::move(mode));
        }
        const auto reach = mj.value("reach", nlohmann::json::object());  // named: iterating a temporary's items() read freed memory
        for (const auto& [k, v] : reach.items())
            if (v.is_number()) m->reach[std::stoi(k)] = v.get<float>();
        m->reachSlack = mj.value("reach_slack_m", 4.f);
        m->preTurnDeg = mj.value("pre_turn_deg", 70.f); m->aimWindow = mj.value("aim_window_s", .5f); m->aimRate = mj.value("aim_rate_deg", 200.f);
        if (m->preTurnDeg < 0 || m->aimWindow < 0 || m->aimRate < 0) throw std::runtime_error("invalid MHW aim settings");
        const auto lunges = mj.value("lunges", nlohmann::json::object());
        for (const auto& [k, v] : lunges.items())
            if (v.is_array() && v.size() == 3 && v[0].is_number() && v[1].is_number() && v[2].is_number())
                m->lunges[std::stoi(k)] = {v[0].get<float>(), v[1].get<float>(), v[2].get<float>()};
        const auto acts = mj.at("actions");
        for (const auto& [k, a] : acts.items()) {
            MhwConfig::Action act{a.at("name").get<std::string>(), a.at("kind").get<std::string>(), a.value("attack", -1), a.value("air", false)};
            if (act.kind != "chain" && act.kind != "walk" && act.kind != "run" && act.kind != "turn" && act.kind != "skip" && act.kind != "wait")
                throw std::runtime_error("unknown MHW action kind " + act.kind);
            if (act.kind == "chain" && (!c->attacks.contains(act.attack) || (m->air && !m->air->attacks.contains(act.attack))))
                throw std::runtime_error("MHW action " + act.name + " has no attack chain in both tables");
            if (act.air && !m->air) throw std::runtime_error("MHW action " + act.name + " flies but the monster has no air_table");
            m->actions.emplace(std::stoi(k), std::move(act));
        }
        const auto reactions = mj.value("reactions", nlohmann::json::object());
        for (const auto& [k, v] : reactions.items()) {
            if (!m->actions.contains(v.get<int>()) || m->actions.at(v.get<int>()).kind != "chain") throw std::runtime_error("MHW reaction " + k + " is not a chain");
            m->reactions.emplace(k, v.get<int>());
        }
        const auto parts = mj.value("parts", nlohmann::json::array());
        for (const auto& pj : parts) {
            MhwConfig::Part part{pj.at("name").get<std::string>(), pj.at("zone").get<std::string>(), pj.value("reaction", std::string()),
                                 pj.at("flinch").get<float>(), pj.value("break", 0.f), pj.value("thk_part", -1), pj.value("break_speffect", -1)};
            part.toppleEvery = pj.value("topple_every", 0);
            if (!(part.flinch > 0) || part.breakAt < 0) throw std::runtime_error("invalid MHW part " + part.name);
            const auto breaks = pj.value("break_attack", nlohmann::json::object());
            for (const auto& [k, v] : breaks.items()) part.breakAttacks[std::stoi(k)] = v.get<int>();
            m->parts.push_back(std::move(part));
        }
        if (mj.contains("rage")) {
            const auto& rg = mj.at("rage");
            m->rages = true;
            m->rageTrigger = rg.at("trigger"); m->rageDuration = rg.at("duration_s");
            m->rageHpMult = rg.value("hp_mult", std::vector<float>{});
            m->rageSpeed = rg.value("speed", 1.f);
            m->ragePhaseHp = rg.value("phase_hp", 0.f); m->rageSpEffect = rg.value("speffect", -1);
            if (m->ragePhaseHp < 0 || m->ragePhaseHp >= 1) throw std::runtime_error("invalid MHW rage phase_hp");
        }
        if (mj.contains("stamina")) {
            const auto& st = mj.at("stamina");
            m->tires = true;
            m->staminaMin = st.at("max")[0]; m->staminaMax = st.at("max")[1]; m->tiredDuration = st.at("tired_s");
            m->staminaRefill = st.value("refill", m->staminaMin); m->staminaDrain = st.value("drain_per_s", 1.f);
            m->exhaustPerTopple = st.value("exhaust_per_topple", 0.f); m->tiredSpeed = st.value("tired_speed", 1.f);
            if (!(m->staminaMax >= m->staminaMin) || !(m->staminaMin > 0) || !(m->tiredDuration > 0)) throw std::runtime_error("invalid MHW stamina");
        }
        if (mj.contains("mines")) {
            const auto& mn = mj.at("mines");
            m->mineRules.blast = mn.at("blast"); m->mineRules.chain = mn.at("chain"); m->mineRules.touch = mn.at("touch");
            m->mineStrike = mn.at("strike");
            for (const auto& [k, v] : mn.at("clips").items()) {
                auto& mc = m->mineClips[std::stoi(k)];
                for (const auto& d : v.at("drops"))
                    mc.drops.push_back({d.at("t").get<float>(), {d.at("at")[0].get<float>(), d.at("at")[1].get<float>(), d.at("at")[2].get<float>()},
                                        d.at("speed").get<float>(), d.at("spread").get<float>(), d.at("fuse").get<float>(), d.at("count").get<int>()});
                for (const auto& b : v.at("bodies"))
                    mc.bodies.push_back({b[0].get<float>(), b[1].get<float>(), {{b[2].get<float>(), b[3].get<float>(), b[4].get<float>()}, b[5].get<float>()}});
                for (const auto& b : v.value("bursts", nlohmann::json::array())) {
                    mhw_signature::Burst u;
                    u.t = b.at("t"); u.tell = b.value("tell", u.t); u.delay = b.value("delay", 0.f); u.radius = b.at("radius");
                    const auto at = b.value("at", std::array<float, 3>{0, 0, 0}), ring = b.value("ring", std::array<float, 3>{0, 0, 1});
                    u.at = {at[0], at[1], at[2]}; u.ringMin = ring[0]; u.ringMax = ring[1]; u.count = int(ring[2]);
                    u.onPlayer = b.value("on_player", 0.f); u.strike = b.at("strike");
                    if (!(u.radius > 0 && u.radius <= 30) || u.tell > u.t || u.delay < 0 || u.delay > 10 || u.count < 1 || u.count > 12) throw std::runtime_error("invalid MHW burst");
                    mc.bursts.push_back(std::move(u));
                }
                for (const auto& u : v.value("under", nlohmann::json::array())) mc.under.push_back({u[0].get<float>(), u[1].get<float>()});
            }
        }
        const auto rates = mj.value("rates", nlohmann::json::object());
        for (const auto& [k, v] : rates.items()) m->rates[std::stoi(k)] = v.get<float>();
        for (const auto& [k, v] : m->rates)
            if (!(v >= .4f && v <= 2.5f)) throw std::runtime_error("invalid MHW clip rate");
        if (!(m->rageSpeed >= .5f && m->rageSpeed <= 1.5f) || !(m->tiredSpeed >= .5f && m->tiredSpeed <= 1.f)) throw std::runtime_error("invalid MHW body speed");
        if (!(m->hpBase > 0) || (m->rages && (!(m->rageTrigger > 0) || !(m->rageDuration > 0))) || !(m->moveCap > 0)) throw std::runtime_error("invalid MHW monster data");
        c->mhw = std::move(m);
    }
    auto checkNative = [&](int id) {
        if (std::none_of(animations.begin(), animations.end(), [id](const auto& a) { return a.id == id && a.duration > 0; }))
            throw std::runtime_error("Native reaction references absent animation " + std::to_string(id));
    };
    for (int id : c->reactions) checkNative(id);
    for (int id : c->criticalReactions) checkNative(id);
    for (const auto& [id, odds] : c->repositionOdds)
        if (!c->attacks.contains(id) || odds < 0 || odds > 100) throw std::runtime_error("invalid AI reposition odds");
    if (c->stepWeight < 0 || c->strafeWeight < 0 || c->leaveWeight < 0 ||
        int64_t(c->stepWeight) + c->strafeWeight + c->leaveWeight <= 0 ||
        int64_t(c->stepWeight) + c->strafeWeight + c->leaveWeight > INT_MAX ||
        c->strafeTime <= 0 || c->leaveTime <= 0 || c->trackTime < 0 || c->runDistance <= 0 ||
        c->leapChance < 0 || c->leapChance > 100 || c->bands.back().min != 0)
        throw std::runtime_error("invalid AI reposition/timing/coverage");
    return c;
}
void BossController::Reset() { phase_ = Phase::Decide; clip_ = attack_ = actionRoot_ = -1; elapsed_ = duration_ = remaining_ = 0; seen_ = wasPaused_ = deathRequested_ = false; restartTime_ = -1; facing_.reset(); queuedCombo_.clear(); lastHp_.reset(); poiseDamage_ = sinceHit_ = healCooldown_ = 0; healApplied_ = false; releasedReaction_ = -1; reactionTime_ = 0; }
int BossController::Roll(int max) { return std::uniform_int_distribution<int>(1, std::max(1, max))(random_); }
// Clip-driven turning (MHW, AiConfig::clipTurns): the playing clip's turn curve sets the heading, so the body turns
// with the legs' steps instead of sliding at a constant rate. Fixed: the clip's own root turn from the heading it started
// with (rolling tail spins). Aim: that share of the target's bearing - MHW's angle-correction window (QUICK_TURN, bites,
// kick wind-ups) - followed until the window ends, then held. Clip poses carry no root yaw (tools/mhw/mhw_clips.py), so
// clips blend into each other without a heading hand-over.
bool BossController::ClipTurn(uintptr_t boss, const BossDef& def, const std::optional<game::AnimState>& cur, float dt) {
    const AnimDef* a = cur && cur->id >= 0 ? Animation(def, cur->id) : nullptr;
    if (!a || a->turn == AnimDef::Turn::None || a->yawCurve.empty()) { clipTurn_.clip = -1; return false; }
    if (!facing_) facing_ = game::Yaw(boss);
    if (!facing_) return false;
    if (clipTurn_.clip != cur->id || cur->time + 1e-3f < clipTurn_.time) {  // started, or restarted from its first frame
        clipTurn_.clip = cur->id; clipTurn_.start = *facing_; clipTurn_.angle = 0; clipTurn_.locked = false;
        platform::log::Info("ai: {} clip {} turns ({}){}", def.id, cur->id, a->turn == AnimDef::Turn::Fixed ? "fixed" : "aim",
                            a->turn == AnimDef::Turn::Aim && bearing_ ? std::format(", target at {:.0f} deg", Wrap(*bearing_ - *facing_) * 180 / Pi) : "");
    }
    clipTurn_.time = cur->time;
    const float x = std::clamp(cur->time / a->yawStep, 0.f, float(a->yawCurve.size() - 1));
    const size_t i = std::min(size_t(x), a->yawCurve.size() - 1), j = std::min(i + 1, a->yawCurve.size() - 1);
    const float k = a->yawCurve[i] + (a->yawCurve[j] - a->yawCurve[i]) * (x - float(i));
    float desired = clipTurn_.start + k;
    if (a->turn == AnimDef::Turn::Aim) {
        // Once the clip has turned a fair part of the way, a target that ended up behind (a charge ran past it) is no
        // longer chased: the run keeps its line instead of U-turning.
        if (!clipTurn_.locked && bearing_ && k > .3f && std::abs(Wrap(*bearing_ - *facing_)) > 1.75f) clipTurn_.locked = true;
        if (!clipTurn_.locked && bearing_) clipTurn_.angle = std::clamp(Wrap(*bearing_ - clipTurn_.start), -a->aimMax, a->aimMax);
        if (cur->time >= a->aimEnd) clipTurn_.locked = true;
        desired = clipTurn_.start + clipTurn_.angle * k;
    }
    // Shortest arc toward the curve; the limit only catches a bearing flip (a target crossing behind a charge).
    const float limit = (a->turn == AnimDef::Turn::Fixed ? 1440.f : 540.f) * Pi / 180 * std::max(dt, 1.f / 60);
    *facing_ = Wrap(*facing_ + std::clamp(Wrap(desired - *facing_), -limit, limit));
    game::SetYaw(boss, *facing_);
    return true;
}
// MHW angle-variant family: the member whose root turn is nearest the target's bearing. Ties go to the smaller turn
// (a one-sided triple [0, -90, -180] answers a target at +90 with its 0-degree member, not the -180 one); between the
// two 0-degree members (one per side triple) the later one serves targets on the right.
int BossController::PickVariant(const BossDef& def, const AiAttack& attack) const {
    if (def.ai && def.ai->clipTurns && targetDistance_)
        for (const auto& v : attack.rangeVariants)
            if (*targetDistance_ >= v.min && *targetDistance_ < v.max) return v.animation;
    if (!def.ai || !def.ai->clipTurns || attack.variants.empty() || !bearing_ || !facing_) return attack.animation;
    const float angle = Wrap(*bearing_ - *facing_);
    const AiAttack::Variant* best = nullptr;
    float error = 0;
    for (const auto& v : attack.variants) {
        const float e = std::abs(Wrap(angle - v.turn));
        const bool tie = best && std::abs(e - error) <= 1e-3f;
        if (!best || e < error - 1e-3f || (tie && std::abs(v.turn) < std::abs(best->turn) - 1e-3f) ||
            (tie && std::abs(std::abs(v.turn) - std::abs(best->turn)) <= 1e-3f && angle > 0)) { best = &v; error = e; }
    }
    return best ? best->animation : attack.animation;
}
void BossController::Face(uintptr_t boss, float desired, float dt, float speed) {
    if (!facing_) facing_ = game::Yaw(boss);
    if (facing_) {
        const float err = Wrap(desired - *facing_);
        if (mhwCfg_ && mhw_.motor && flying_ && dt > 0) {  // in the air a turn builds up and runs out (no snap to full rate and back)
            constexpr float Build = 500 * Pi / 180;
            const float top = std::min(speed * Pi / 180, std::sqrt(2 * Build * std::abs(err)));
            mhw_.yawRate += std::clamp(std::copysign(top, err) - mhw_.yawRate, -Build * dt, Build * dt);
            const float step = mhw_.yawRate * dt;
            *facing_ = Wrap(*facing_ + (std::abs(step) > std::abs(err) && step * err > 0 ? err : step));
        } else {
            mhw_.yawRate = 0;
            const float limit = speed * Pi / 180 * dt;
            *facing_ = Wrap(*facing_ + std::clamp(err, -limit, limit));
        }
        game::SetYaw(boss, *facing_);
    }
}
int BossController::Variant(const BossDef& def, int id) const {
    if (!variant_ || !def.ai || def.ai->variantOffset <= 0) return id;
    const auto* v = Animation(def, id + def.ai->variantOffset);
    return v && v->request > 0 ? id + def.ai->variantOffset : id;
}
bool BossController::Play(uintptr_t boss, const BossDef& def, int id, Phase phase, float limit) {
    if (variant_ && def.ai && id == def.ai->run) id = def.ai->walk;  // the variant (limp) does not run
    id = Variant(def, id);
    const auto* a = Animation(def, id);
    // Keep a running locomotion cycle across re-decisions. DS1's exported walk/run metadata often says loop=false;
    // these configured locomotion clips still repeat, through forced single-play slots just like DS2/DS3.
    const auto now = game::CurrentAnimation(boss);
    // Only while the clip is still running: a forced request slot plays a clip once and holds its last frame (DS2 walk /
    // jog: the Ogre and the Last Giant stood still "walking" after one cycle, agent test 2026-10-27), so an ended loop is
    // requested again.
    // Near its end the loop is requested again (Tick ends an approach cycle LoopLead before the clip does): waiting
    // for the end held the last frame ~0.1 s every cycle (owner 2026-10-28: "they pause after a walk cycle").
    const bool running = now && now->length > 0 && now->time < now->length - 2 * LoopLead;
    const bool cycle = a && ((SoulsTable(def) && def.ai && (id == Variant(def, def.ai->walk) || id == Variant(def, def.ai->run))) ||
                            (a->loop && def.ai && def.ai->clipTurns));
    const bool keep = phase == Phase::Approach && cycle && now && now->id == id && running;
    if (!a || (!keep && !game::RequestAnimation(boss, a->request))) { Reset(); return false; }
    phase_ = phase; clip_ = id; elapsed_ = 0; seen_ = keep;
    restartTime_ = !keep && now && now->id == id ? now->time : -1.f;
    if (keep) { duration_ = now->length - now->time; if (limit > 0) duration_ = std::min(limit, duration_); return true; }
    duration_ = limit > 0 ? std::min(limit, a->duration) : a->duration;
    // Controller-moved bosses keep approaching across single-frame locomotion poses (Clay Dunestrider, Voidling).
    if (phase == Phase::Approach && def.ai && def.ai->moveSpeed > 0) duration_ = std::max(duration_, 1.f);
    if (phase == Phase::Reaction) { releasedReaction_ = -1; reactionTime_ = 0; }
    platform::log::Info("ai: {} {} clip {} request {}", def.id, phase == Phase::Reaction ? "reaction" : phase == Phase::Attack ? "attack" : phase == Phase::Approach ? "approach" : phase == Phase::Turn ? "turn" : "reposition", id, a->request);
    return true;
}
void BossController::TickEffects(float dt, float time, uintptr_t boss, uintptr_t player, const AiAttack& attack) {
    if (effectDone_.size() != attack.effects.size()) effectDone_.assign(attack.effects.size(), false);
    const auto bp = game::Position(boss), pp = game::Position(player);
    if (!bp || !pp) return;
    for (size_t i = 0; i < attack.effects.size(); ++i) {
        const auto& fx = attack.effects[i];
        if (fx.kind == "pull") {  // continuous between at and until: drag the target toward the attacker
            if (time < fx.at || time > std::max(fx.until, fx.at)) continue;
            const float dx = bp->x - pp->x, dz = bp->z - pp->z, d = std::hypot(dx, dz);
            if (d > fx.distance && d < 60) {
                const float step = std::min(d - fx.distance, fx.strength * std::clamp(dt, 0.f, .1f));
                game::SetPosition(player, {pp->x + dx / d * step, pp->y, pp->z + dz / d * step});
            }
            continue;
        }
        if (effectDone_[i] || time < fx.at) continue;
        effectDone_[i] = true;
        if (fx.kind == "teleport") {  // reappear `distance` beyond the target (behind it, seen from the attacker)
            float distance = fx.distance;
            bool random = fx.random, front = fx.front;
            if (!fx.options.empty()) {
                int total = 0; for (const auto& o : fx.options) total += o.weight;
                int fate = Roll(total);
                for (const auto& o : fx.options) {
                    if ((fate -= o.weight) > 0) continue;
                    distance = o.distance; random = o.random; front = o.front;
                    queuedCombo_.clear();
                    if (!o.follow.empty()) queuedCombo_.push_back(o.follow[size_t(Roll(int(o.follow.size())) - 1)]);
                    break;
                }
            }
            float dx = pp->x - bp->x, dz = pp->z - bp->z, d = std::hypot(dx, dz);
            if (d < .01f) { dx = 0; dz = 1; d = 1; }
            if (random) {
                const float a = std::uniform_real_distribution<float>(0.f, 6.2831853f)(random_);
                dx = std::cos(a); dz = std::sin(a); d = 1;
            } else if (const auto py = front ? game::Yaw(player) : std::nullopt) {  // forward = (-sin yaw, -cos yaw)
                dx = -std::sin(*py); dz = -std::cos(*py); d = 1;
            }
            const game::Vec3 to{pp->x + dx / d * distance, pp->y, pp->z + dz / d * distance};
            game::SetPosition(boss, to);
            facing_ = std::atan2(-(pp->x - to.x), -(pp->z - to.z));
            game::SetYaw(boss, *facing_);
            platform::log::Info("ai: teleport to ({:.1f}, {:.1f}, {:.1f})", to.x, to.y, to.z);
        } else if (fx.kind == "speffect") {  // source TAE SpEffect the import could not carry (Friede's camouflage 13210)
            const int effect = std::stoi(fx.id);
            const bool ok = game::ApplySpEffect(boss, effect);
            platform::log::Info("ai: speffect {} on boss {}", effect, ok ? "applied" : "FAILED");
        } else if (fx.kind == "summon") {
            const auto& id = fx.ids.empty() ? fx.id : fx.ids[size_t(Roll(int(fx.ids.size())) - 1)];
            summons_.push_back({id, std::max(1, fx.count)});
            platform::log::Info("ai: summon {} x{}", id, fx.count);
        }
    }
}
bool BossController::PlayAttack(uintptr_t boss, const BossDef& def, int action) {
    effectDone_.clear();
    const auto& attack = def.ai->attacks.at(action);
    const int animation = attack.animation;
    if (const auto cd = def.ai->cooldowns.find(animation); cd != def.ai->cooldowns.end()) cooldownLeft_[animation] = cd->second;
    const int clip = PickVariant(def, attack);
    sideClips_.reset();
    for (const auto& v : attack.variants)
        if (v.animation == clip && v.clips) sideClips_ = v.clips;
    if (action != clip) platform::log::Info("ai: {} action {} uses animation {}", def.id, action, clip);
    return Play(boss, def, clip, Phase::Attack);
}
void BossController::Tick(float dt, uintptr_t boss, uintptr_t player, const BossDef& def, bool paused) {
    if (!def.ai) return;
    mhwCfg_ = def.ai->mhw; rootAi_ = def.ai.get(); mhwPlayer_ = player;
    if (mhwCfg_) MhwMotor(boss, player, def, dt, paused);
    if (mhwCfg_ && mhw_.wantAir >= 0) {  // an MHW action ended in the other flight state: its locomotion table takes over
        const bool air = mhw_.wantAir == 1;
        mhw_.wantAir = -1;
        if (air != flying_ && (!air || mhwCfg_->air)) {
            flying_ = air;
            if (air) { phaseDef_ = def; phaseDef_->ai = mhwCfg_->air; } else phaseDef_.reset();
            mhw_.stance = -1;
            phase_ = Phase::Decide; attack_ = actionRoot_ = -1;
            platform::log::Info("ai: {} mhw {} table", def.id, air ? "flight" : "ground");
        }
    }
    if (mhwCfg_ && !flying_ && !mhwCfg_->stances.empty())  // two / four legs: idle, walk and turns of the stance stood in
        if (const auto v = mhw_.mode.find(mhwCfg_->stanceFn); v != mhw_.mode.end() && v->second != mhw_.stance)
            if (const auto t = mhwCfg_->stances.find(v->second); t != mhwCfg_->stances.end()) {
                mhw_.stance = v->second;
                phaseDef_ = def; phaseDef_->ai = t->second;
                platform::log::Info("ai: {} mhw stance {}", def.id, v->second);
            }
    if (def.weakRear) {  // armoured except the rear: refund the share of a hit taken from any other side
        const auto hp = game::Hp(boss);
        if (hp && (*hp)[0] > 0) {
            if (weakHp_ && (*hp)[0] < *weakHp_) {
                const auto bp = game::Position(boss), pp = game::Position(player);
                const auto yaw = game::Yaw(boss);
                const float rel = bp && pp && yaw ? Wrap(std::atan2(-(pp->x - bp->x), -(pp->z - bp->z)) - *yaw) : 0.f;
                const bool rear = std::abs(rel) >= std::numbers::pi_v<float> - def.weakRear->arcDeg * std::numbers::pi_v<float> / 360;
                if (!rear) {
                    const int32_t taken = *weakHp_ - (*hp)[0];
                    const int32_t kept = std::max(1, int32_t(std::lround(taken * def.weakRear->otherRate)));
                    game::SetHp(boss, std::min((*hp)[1], *weakHp_ - kept));
                    platform::log::Info("ai: {} armour: hit from {:.0f} deg took {} of {}", def.id, rel * 57.2958f, kept, taken);
                }
            }
            if (const auto now = game::Hp(boss)) weakHp_ = (*now)[0];
        } else weakHp_.reset();
    }
    if (def.dormant && !dormantDone_) {  // source dormant state: hold the disguise until approached or hit
        const auto hp = game::Hp(boss);
        if (hp && !dormantHp_) dormantHp_ = (*hp)[0];
        const auto bp = game::Position(boss), pp = game::Position(player);
        const float dist = bp && pp ? std::hypot(bp->x - pp->x, bp->z - pp->z) : 1e9f;
        const bool hit = hp && dormantHp_ && (*hp)[0] < *dormantHp_;
        if (dist <= def.dormant->wakeDistance || hit) {
            dormantDone_ = true;
            const int clip = hit ? def.dormant->hitClip : def.dormant->wakeClip;
            platform::log::Info("ai: {} wakes ({}), clip {}", def.id, hit ? "hit" : std::format("player at {:.1f} m", dist), clip);
            if (clip >= 0 && Play(boss, def, clip, hit ? Phase::Reaction : Phase::Attack)) return;
        } else {
            const auto cur = game::CurrentAnimation(boss);
            if (!cur || cur->id != def.dormant->clip || (cur->length > 0 && cur->time >= cur->length - .05f))
                for (const auto& a : def.animations)
                    if (a.id == def.dormant->clip && a.request > 0) game::RequestAnimation(boss, a.request);
            return;
        }
    }
    if (introPending_) {  // successor intro (e.g. headless revival): owned reactions, then normal AI
        introPending_ = false;
        const int clip = transition_.front(); transition_.pop_front();
        platform::log::Info("ai: {} intro clip {}", def.id, clip);
        if (Play(boss, def, clip, Phase::Reaction)) return;
        transition_.clear();
    }
    if (phaseIndex_ < def.ai->phases.size()) {
        const auto& next = def.ai->phases[phaseIndex_];
        const auto hp = game::Hp(boss);
        const auto cur = game::CurrentAnimation(boss);
        const BossDef& active = phaseDef_ ? *phaseDef_ : def;
        const bool critical = cur && Critical(active, cur->id);
        if (hp && (*hp)[0] > 0 && (*hp)[0] < next.belowHp * (*hp)[1] && !critical) {
            phaseDef_ = def;
            phaseDef_->ai = next.ai;
            ++phaseIndex_;
            Reset();
            transition_.assign(next.transition.begin(), next.transition.end());
            platform::log::Info("ai: {} enters phase {} at HP {} / {}", def.id, phaseIndex_ + 1, (*hp)[0], (*hp)[1]);
            for (const auto& [id, count] : next.summons) {
                summons_.push_back({id, count});
                platform::log::Info("ai: phase summon {} x{}", id, count);
            }
            if (!transition_.empty()) {
                const int clip = transition_.front(); transition_.pop_front();
                Play(boss, *phaseDef_, clip, Phase::Reaction);
                return;
            }
        }
    }
    if (!def.ai->styles.empty()) {
        const auto cur = game::CurrentAnimation(boss);
        const int id = cur ? cur->id : -1;
        // switch once the style-change clip has finished, so the attack that played it completes on its own table
        const auto playing = std::find_if(def.ai->styles.begin(), def.ai->styles.end(), [id](const auto& s) { return s.first == id; });
        if (playing != def.ai->styles.end()) styleClip_ = id;
        // Forced slots hold the last pose until another request. Waiting for the
        // clip id to change let Corvians choose their transformation a second time.
        const bool finished = cur && cur->length > 0 && cur->time >= cur->length - .02f;
        if (!paused && styleClip_ >= 0 && (playing == def.ai->styles.end() || finished)) {
            const int clip = styleClip_;
            styleClip_ = -1;
            const auto style = std::find_if(def.ai->styles.begin(), def.ai->styles.end(), [clip](const auto& s) { return s.first == clip; });
            phaseDef_ = def;
            if (style->second) phaseDef_->ai = style->second;
            else phaseDef_.reset();
            Reset();
            tableTime_ = 0; tableExitAt_ = -1;
            platform::log::Info("ai: {} style clip {} done -> {}", def.id, clip, style->second ? "style table" : "root table");
        }
    }
    // MHW take-off / landing: the state-change clip plays to its end before the other table decides anything (a request
    // from the old table would cut the take-off before the monster is up).
    // Every style change, not only MHW's: the Corvian's 6.33 s transformation (1600) ends exactly at its action's cancel
    // time, so the root table chose 1600 again in the same frame and the switch never saw the clip finish (owner
    // 2026-12-08 "transforms over and over again"; log: three 1600s in a row before "style clip 1600 done").
    if (styleClip_ >= 0 && !paused) return;
    TickActive(dt, boss, player, phaseDef_ ? *phaseDef_ : def, paused);
}
void BossController::TickActive(float dt, uintptr_t boss, uintptr_t player, const BossDef& def, bool paused) {
    if (!paused) for (auto& [anim, left] : cooldownLeft_) left -= dt;
    if (!paused) tableTime_ += std::clamp(dt, 0.f, .1f);
    const auto cur = game::CurrentAnimation(boss);
    dt = std::clamp(dt, 0.f, .1f);
    const auto hp = game::Hp(boss), php = game::Hp(player);
    // Paired native criticals own both actors' alignment. Do not restore a
    // controller heading or request any movement while the receiver is active.
    if (cur && Critical(def, cur->id)) {
        queuedCombo_.clear(); attack_ = -1; actionRoot_ = -1;
        // Hits taken during a reaction do not build toward the next poise break.
        if (const auto h = game::Hp(boss)) lastHp_ = float((*h)[0]);
        phase_ = Phase::Reaction; clip_ = -1; elapsed_ = 0;
        releasedReaction_ = -1; poiseDamage_ = sinceHit_ = 0;
        facing_ = game::Yaw(boss); return;
    }
    bearing_.reset(); targetDistance_.reset();
    if (const auto b0 = game::Position(boss), p0 = game::Position(player); b0 && p0) {
        bearing_ = std::atan2(-(p0->x - b0->x), -(p0->z - b0->z));
        targetDistance_ = std::hypot(p0->x - b0->x, p0->z - b0->z);
    }
    // The body's playback rate: every timer below that follows a clip (cancel points, turn windows, lunges) runs in clip seconds.
    const float realDt = dt;
    if (mhwCfg_) dt *= MhwRate(boss, def, cur, dt, paused);
    if (mhwCfg_ && !mhwCfg_->mineClips.empty()) MhwMines(boss, player, def, cur, realDt, paused);
    const bool clipTurning = def.ai->clipTurns && ClipTurn(boss, def, cur, dt);
    // Scripted Event locomotion/idle can retain priority over native death roles.
    // Request the imported death once, even with F9 off or the player dead.
    if (hp && (*hp)[0] <= 0) {
        if (def.successorSkipDeath) return;  // the next phase takes over immediately
        if (!deathRequested_) {
            deathRequested_ = (cur && cur->id == def.ai->death) || Play(boss, def, def.ai->death, Phase::Reaction);
        }
        return;
    }
    if (mhwCfg_ && MhwDamage(boss, player, def, cur, realDt, paused)) return;
    if (!cur || cur->id != releasedReaction_ || cur->time + .01f < reactionTime_)
        releasedReaction_ = -1;
    // Adopt ordinary native interruptions once. Scripted Event reactions have
    // no automatic graph transition; they need the same finite completion path.
    // Critical receivers above remain entirely owned by the native engine.
    const bool ordinaryReaction = cur && cur->id != releasedReaction_ &&
        std::find(def.ai->reactions.begin(), def.ai->reactions.end(), cur->id) != def.ai->reactions.end();
    if (ordinaryReaction && (phase_ != Phase::Reaction || clip_ != cur->id)) {
        queuedCombo_.clear(); attack_ = actionRoot_ = -1;
        phase_ = Phase::Reaction; clip_ = cur->id; seen_ = true; elapsed_ = 0;
        const auto* animation = Animation(def, cur->id);
        duration_ = cur->length > 0 ? cur->length : animation->duration;
        facing_ = game::Yaw(boss);
    }
    if (phase_ == Phase::Reaction && clip_ >= 0) {
        if (hp) lastHp_ = float((*hp)[0]);
        poiseDamage_ = sinceHit_ = 0;
        elapsed_ += dt;
        const bool active = cur && cur->id == clip_;
        if (active) { seen_ = true; reactionTime_ = cur->time; }
        const bool completed = active && cur->time >= (cur->length > 0 ? cur->length : duration_) - .01f;
        const bool interrupted = seen_ && cur && !active;
        // Duration fallback also recovers a rejected or unreadable graph request.
        if (!completed && !interrupted && elapsed_ < duration_ + .1f) return;
        if (!transition_.empty() && hp && (*hp)[0] > 0) {  // multi-clip phase transition
            const int next = transition_.front(); transition_.pop_front();
            if (Play(boss, def, next, Phase::Reaction)) return;
        }
        if (!interrupted) {
            const auto* idle = Animation(def, def.ai->idle);
            if (!idle || !game::RequestAnimation(boss, idle->request)) return;
            releasedReaction_ = clip_;
        }
        platform::log::Info("ai: {} reaction {} recovered{}", def.id, clip_, interrupted ? " (interrupted)" : "");
        phase_ = Phase::Recover; remaining_ = .3f;
        clip_ = attack_ = actionRoot_ = -1; queuedCombo_.clear();
        facing_ = game::Yaw(boss);
        return;
    }
    const auto bp = game::Position(boss), pp = game::Position(player);
    if (!hp || !php || (*hp)[0] <= 0 || (*php)[0] <= 0 || !bp || !pp) return;
    variant_ = def.ai->variantOffset > 0 && (*hp)[0] < def.ai->variantBelowHp * (*hp)[1];
    if (const auto& st = def.ai->stagger) {
        // Accumulate non-lethal damage; a break plays the source reaction facing the hit.
        const float now = float((*hp)[0]);
        sinceHit_ += std::clamp(dt, 0.f, .1f);
        if (sinceHit_ > st->resetTime) poiseDamage_ = 0;
        const bool hit = lastHp_ && now < *lastHp_;
        if (hit) { poiseDamage_ += *lastHp_ - now; sinceHit_ = 0; }
        lastHp_ = now;
        const float fraction = st->hpFraction >= 0 ? st->hpFraction
            : def.kind == "boss" ? .2f : def.kind == "miniboss" ? .15f : 0.f;
        const float threshold = std::max(st->threshold, fraction * float((*hp)[1]));
        if (hit && poiseDamage_ >= threshold) {
            poiseDamage_ = 0;
            int clip = st->clips[0];
            if (st->clips.size() == 4) {
                const auto yaw = game::Yaw(boss);
                const float rel = yaw ? Wrap(std::atan2(-(pp->x - bp->x), -(pp->z - bp->z)) - *yaw) : 0.f;
                clip = std::abs(rel) <= Pi / 4 ? st->clips[0] : std::abs(rel) >= 3 * Pi / 4 ? st->clips[1] : rel > 0 ? st->clips[2] : st->clips[3];
            }
            queuedCombo_.clear(); attack_ = -1; actionRoot_ = -1;
            platform::log::Info("ai: {} poise break clip {}", def.id, clip);
            if (Play(boss, def, clip, Phase::Reaction)) { facing_ = game::Yaw(boss); return; }
        }
    }
    if (const auto& escape = def.ai->hitEscape; escape && !paused) {
        escapeCooldown_ = std::max(0.f, escapeCooldown_ - std::clamp(dt, 0.f, .1f));
        const int32_t now = (*hp)[0];
        const float gap = bp && pp ? std::hypot(pp->x - bp->x, pp->z - bp->z) : 1e9f;
        const bool hurt = escapeHp_ && now < *escapeHp_ && (escape->withinM <= 0 || gap <= escape->withinM);
        const bool inside = escape->enterM > 0 && gap <= escape->enterM, entered = inside && !escapeInside_;
        escapeInside_ = inside;
        if ((hurt || entered) && escapeCooldown_ <= 0 && attack_ != escape->clip) {
            if (Roll(100) <= escape->chance) {  // source: SetTimer only when the escape is taken
                escapeCooldown_ = escape->cooldown;
                commandedClip_ = def.ai->attacks.at(escape->clip).animation;
                platform::log::Info("ai: {} {} escape {} at {:.1f} m", def.id, hurt ? "hit" : "approach", escape->clip, gap);
            }
        }
        escapeHp_ = now;
    }
    if (paused) { wasPaused_ = true; heldEnd_ = 0; return; }
    if (wasPaused_) { Reset(); }
    // Watchdog: a finished clip that stands on its last frame (Black Knight after a turn, Engorged Zombie after a step back, 2026-12-27) - start over from idle.
    if (const auto held = game::CurrentAnimation(boss); SoulsTable(def) && held && held->length > 0 && held->time >= held->length - .02f) {
        if ((heldEnd_ += std::clamp(dt, 0.f, .1f)) > 1.5f) {
            platform::log::Warn("ai: {} stands on the last frame of {} (clip {}, phase {}, attack {}, seen {}, elapsed {:.2f}/{:.2f}, {:.1f} m) - starts over", def.id,
                                held->id, clip_, int(phase_), attack_, seen_, elapsed_, duration_, std::hypot(pp->x - bp->x, pp->z - bp->z));
            heldEnd_ = 0;
            const float heal = healCooldown_; Reset(); healCooldown_ = heal;
            if (const auto* idle = Animation(def, def.ai->idle)) game::RequestAnimation(boss, idle->request);
            return;
        }
    } else heldEnd_ = 0;
    dt = std::clamp(dt, 0.f, .1f);
    const auto& c = *def.ai;
    const bool souls = SoulsTable(def);
    // Sekiro tables get the souls reach rules (in-reach first, too-close penalty, follow-up range / facing checks) but
    // not the rest of the souls path. SoulsTable() never named Sekiro, so the 12-08 / 12-13 "standing still should not
    // miss" fixes skipped every Sekiro import (owner 2026-12-14: Genichiro, Isshin, Owl, apes, Taro, Monk "miss a lot").
    const bool sekiroReach = !souls && def.sourceGame == "Sekiro";
    const bool reachRules = souls || sekiroReach;
    const float dx = pp->x - bp->x, dz = pp->z - bp->z;
    const float centerDistance = std::hypot(dx, dz), facing = std::atan2(-dx, -dz);
    const float distance = std::max(0.f, centerDistance - c.distanceOffset);
    if (centerDistance > 100 || std::abs(pp->y - bp->y) > 15) return;
    if (commandedClip_ >= 0) {
        const int requested = commandedClip_; commandedClip_ = -1;
        const auto action = std::find_if(c.attacks.begin(), c.attacks.end(), [requested](const auto& a) { return a.second.animation == requested; });
        if (action != c.attacks.end()) {
            queuedCombo_.clear(); attack_ = actionRoot_ = action->first;
            Face(boss, facing, dt, 1800);
            PlayAttack(boss, def, action->first);
            return;
        }
    }
    // Native think/graph updates restore the physics quaternion between frame
    // callbacks. Retain the controller's heading and apply it throughout the clip,
    // including recovery and the attack's locked-facing portion.
    if (!facing_) facing_ = game::Yaw(boss);
    if (facing_) game::SetYaw(boss, *facing_);
    if (phase_ == Phase::Reaction) { phase_ = Phase::Recover; remaining_ = .3f; }
    if (phase_ == Phase::Recover) {
        remaining_ -= dt;
        // Only small corrections while recovering; larger ones use the source turn clips (no idle sliding).
        if (!c.clipTurns && facing_ && std::abs(Wrap(facing - *facing_)) < Pi / 6) Face(boss, facing, dt, c.turnSpeed);
        if (remaining_ > 0) return;
        phase_ = Phase::Decide;
        attack_ = -1;
    }
    healCooldown_ = std::max(0.f, healCooldown_ - dt);
    if (phase_ != Phase::Decide) {
        elapsed_ += dt;
        if (cur && cur->id == clip_ && (restartTime_ < 0 || cur->time + .001f < restartTime_ || restartTime_ < LoopLead)) {
            seen_ = true; restartTime_ = -1;
        }
        // A request takes time to enter the graph (Giant Slave: ~0.3 s at spawn). Source TAE turn/cancel windows
        // follow the playing clip's clock, never the request's age. A repeated slot must first acknowledge its restart.
        const bool playing = seen_ && cur && cur->id == clip_;
        const float actionTime = souls ? (playing ? cur->time : 0.f) : elapsed_;
        if (phase_ == Phase::Attack && (!souls || playing) && c.attacks.contains(attack_) && !c.attacks.at(attack_).effects.empty())
            TickEffects(dt, actionTime, boss, player, c.attacks.at(attack_));
        if (c.heal && phase_ == Phase::Attack && (!souls || playing) && attack_ == c.heal->clip && !healApplied_ && actionTime >= c.heal->at) {
            healApplied_ = true;
            const int32_t healed = std::min((*hp)[1], (*hp)[0] + int32_t(c.heal->amount * (*hp)[1]));
            game::SetHp(boss, healed);
            lastHp_ = float(healed);
            platform::log::Info("ai: {} heal {} -> {}", def.id, (*hp)[0], healed);
        }
        const AiAttack* scheduled = phase_ == Phase::Attack && c.attacks.contains(attack_) && !c.attacks.at(attack_).turnSchedule.empty()
                                        ? &c.attacks.at(attack_) : nullptr;
        if (clipTurning) {}  // the playing clip turns the body (MHW)
        else if (mhwCfg_ && phase_ == Phase::Attack && !mhw_.reacting && actionTime < mhwCfg_->aimWindow && MhwAimless(def, mhw_.action, false))
            Face(boss, facing, dt, mhwCfg_->aimRate);  // MHW's angle correction at an attack clip's start (MhwConfig::aimRate)
        else if (phase_ == Phase::Turn)
            Face(boss, facing, dt, turnRate_);  // rotation synchronized with the source turn clip
        else if (phase_ == Phase::Attack && c.rearHoldFacing && c.rearWeights.contains(attack_)) {
            // A tail sweep must keep its back to the target through wind-up.
        }
        else if (scheduled) {  // the source clip's own turn windows (rate 0 = committed)
            bool inWindow = false;
            for (const auto& w : scheduled->turnSchedule)
                if (actionTime >= w[0] && actionTime < w[1]) { inWindow = true; if (w[2] > 0) Face(boss, facing, dt, w[2]); break; }
            // Outside every window the attack is not committed; it simply has no source turn data there, so the
            // table's own tracking applies - but only where the table opted in (track_outside_turn_windows). A
            // turn_schedule otherwise silences track_until completely, which is what left 279 of 334 DS2 attacks
            // locking their facing a third of the way into a 2-3 s windup, and stopped the DS2 attack dash homing
            // when the clip's last TAE 224 window ended (the Ogre's 65111011 at 0.333 s of a 1.0 s lunge).
            if (c.trackOutsideTurnWindows && !inWindow && !c.rearWeights.contains(attack_) &&
                actionTime < std::max(c.trackTime, c.attacks.contains(attack_) ? c.attacks.at(attack_).trackUntil : 0.f))
                Face(boss, facing, dt, c.turnSpeed);
        }
        else if (phase_ == Phase::Approach || (phase_ == Phase::Reposition && !c.mounted) ||
                 (phase_ == Phase::Attack && !c.rearWeights.contains(attack_) &&
                  actionTime < std::max(c.trackTime, c.attacks.contains(attack_) ? c.attacks.at(attack_).trackUntil : 0.f)))
        {   // MHW also moves away from the target (STEP / GLIDE "until at least N m away")
            const float want = phase_ == Phase::Approach && mhwCfg_ && mhw_.move.active && mhw_.move.away ? Wrap(facing + Pi) : facing;
            if (mhwCfg_ && c.turnAccel > 0 && facing_) {  // curved path: the turn builds up and settles instead of snapping on
                const float target = std::clamp(Wrap(want - *facing_) * 180 / Pi * 2.5f, -c.turnSpeed, c.turnSpeed);
                steer_ += std::clamp(target - steer_, -c.turnAccel * dt, c.turnAccel * dt);
                Face(boss, want, dt, std::abs(steer_));
            } else Face(boss, want, dt, c.turnSpeed);
        }
        // MHW leap / lunge scaling: the travel before the first hit is stretched or shortened by up to 85 % / +60 %
        // so the hit volume lands on the target (decided on the clip's first frame, applied along the heading)
        if (mhwCfg_ && phase_ == Phase::Attack && facing_) {
            if (mhw_.lungeClip != clip_) {
                mhw_.lungeClip = clip_; mhw_.lungeRate = 0; mhw_.lungeUntil = 0;
                if (const auto lg = mhwCfg_->lunges.find(clip_); lg != mhwCfg_->lunges.end() && lg->second.hitAt > .1f &&
                    std::abs(Wrap(facing - *facing_)) < Pi / 3) {
                    const auto& L = lg->second;
                    const float coast = mhw_.motor && flying_ ? mhw_.motor->Coast() : 0.f;  // speed left from the glide
                    const float want = std::clamp(centerDistance - coast - (L.reach - .8f), -.85f * L.travel, .6f * L.travel + 2.f);
                    if (std::abs(want) > .75f) {
                        mhw_.lungeRate = want / L.hitAt; mhw_.lungeUntil = L.hitAt;
                        platform::log::Info("ai: {} clip {} lunge {:+.1f} m (target {:.1f} m, reach {:.1f} m)", def.id, clip_, want, centerDistance, L.reach);
                    }
                }
            }
            if (mhw_.lungeRate != 0 && elapsed_ < mhw_.lungeUntil) {
                const float step = mhw_.lungeRate * dt;
                if (mhw_.motor) mhw_.lungeNow = mhw_.lungeRate * mhw_.rate;  // through the body motor: one owner of the position
                else game::SetPosition(boss, {bp->x - std::sin(*facing_) * step, bp->y, bp->z - std::cos(*facing_) * step});
            }
        } else if (phase_ != Phase::Attack) mhw_.lungeClip = -1;
        if (phase_ == Phase::Approach && c.moveSpeed > 0 && facing_) {
            // Source character motor: travel along the heading; never into the target's capsule.
            const float step = std::min(c.moveSpeed * dt, std::max(0.f, centerDistance - c.distanceOffset - .5f));
            if (step > 0) game::SetPosition(boss, {bp->x - std::sin(*facing_) * step, bp->y, bp->z - std::cos(*facing_) * step});
        }
        // MHW attack loop held past one cycle (Radobaan's roll 8:64, ~1 s per cycle, rolls for its cancel_at): the
        // forced slot plays a clip once, so the cycle is requested again near its end until the cut point
        const auto* loopAnim = phase_ == Phase::Attack && c.clipTurns && c.attacks.contains(attack_) ? Animation(def, clip_) : nullptr;
        const bool holdLoop = loopAnim && loopAnim->loop && c.attacks.at(attack_).cancelAt > elapsed_ + LoopLead;
        if (holdLoop && cur && cur->id == clip_ && cur->length > 0 && cur->time >= cur->length - LoopLead)
            game::RequestAnimation(boss, loopAnim->request);
        const bool clocked = souls && playing && cur->length > 0;
        bool done = ((!clocked || phase_ == Phase::Approach) && elapsed_ >= duration_ + .1f && !holdLoop) ||
                    (seen_ && cur && cur->id != clip_ && elapsed_ > .2f);
        if (souls && phase_ == Phase::Approach && seen_ && cur && cur->id != clip_) {
            // A replaced locomotion slot is no longer moving. Re-evaluate
            // from the actual pose instead of waiting out the old timer.
            done = true;
        }
        // MHW glides steer at 14-47 deg/s: a target that ended up behind gets the turn in the air now, not an orbit around it.
        if (mhwCfg_ && mhw_.motor && flying_ && phase_ == Phase::Approach && mhw_.move.active && seen_ && elapsed_ > .4f && !mhw_.move.away &&
            mhw_.move.turns < 3 && facing_ && distance < 25 && std::abs(Wrap(facing - *facing_)) > 100 * Pi / 180) done = true;
        // Request the next cycle before the last frame; do not mistake the old end frame for the NEW cycle ending.
        if (phase_ == Phase::Approach && (souls || c.clipTurns) && seen_ && cur &&
            cur->id == clip_ && cur->length > 0 && cur->time >= cur->length - LoopLead) {
            if (const auto* a = Animation(def, clip_); a && (a->loop || (souls && (clip_ == Variant(def, c.walk) || clip_ == Variant(def, c.run))))) done = true;
        }
        // Finite source clips hand over directly, before the graph falls back to native idle. Explicit reposition
        // limits still end a long strafe early; authored attack cancel times below remain binding.
        if (clocked && phase_ != Phase::Approach &&
            (cur->time >= cur->length - std::min(LoopLead, cur->length * .1f) ||
             (phase_ == Phase::Reposition && actionTime >= duration_))) done = true;
        // MHW: never let a requested clip run out (the graph slips its native idle in for a frame - the ground idle
        // mid-flight); the next decision happens just before the last frame.
        // seen_: the same clip requested again (TAIL_ATTACK_L twice = two 180 deg spins) still shows its old end frame
        // for a frame; without it the repeat ended at once, leaving the monster facing away (owner 2026-12-13 log: 23
        // MHW actions lasted one frame; Deviljho then bit the air behind it).
        if (c.clipTurns && seen_ && cur && cur->id == clip_ && cur->length > 0 && cur->time >= cur->length - LoopLead && phase_ != Phase::Approach &&
            !holdLoop)
            done = true;
        // Chain into the next action at the source AI-cancel point instead of idling through the recovery tail.
        if (phase_ == Phase::Attack && c.attacks.contains(attack_) && c.attacks.at(attack_).cancelAt > 0 &&
            (!souls || playing) && actionTime >= c.attacks.at(attack_).cancelAt) done = true;
        // MHW charge: the run loop ends once the target is behind it and pass_by_m away (it ran through them)
        if (phase_ == Phase::Attack && c.attacks.contains(attack_) && c.attacks.at(attack_).passBy > 0 && actionTime > .3f &&
            facing_ && std::abs(Wrap(facing - *facing_)) > 1.9f && distance > c.attacks.at(attack_).passBy) done = true;
        // a charge that no longer gets anywhere ran into a wall: its wall follow-ups (MHW: Radobaan's failed roll)
        if (phase_ == Phase::Attack && c.attacks.contains(attack_) && !c.attacks.at(attack_).wallClips.empty() && bp) {
            if (actionTime < .15f || !seen_) { wallAt_ = *bp; wallTime_ = actionTime; }
            else if (actionTime - wallTime_ >= .3f) {
                const float moved = std::hypot(bp->x - wallAt_.x, bp->z - wallAt_.z);
                wallAt_ = *bp; wallTime_ = actionTime;
                if (moved < 1.f) {
                    platform::log::Info("ai: {} charge stopped by a wall ({:.1f} m in 0.3 s)", def.id, moved);
                    sideClips_.reset();
                    queuedCombo_.assign(c.attacks.at(attack_).wallClips.begin(), c.attacks.at(attack_).wallClips.end());
                    done = true;
                }
            }
        }
        // DS2 attack dash: the lunge stops once the target is in reach and its combo starts from there.
        if (phase_ == Phase::Attack && c.attacks.contains(attack_) && c.attacks.at(attack_).dashTo > 0 && actionTime > .15f &&
            distance <= c.attacks.at(attack_).dashTo) done = true;
        if (phase_ == Phase::Approach && c.attacks.contains(attack_) && distance <= c.attacks.at(attack_).max &&
            (!c.mounted || (facing_ && std::abs(Wrap(facing - *facing_)) < Pi / 4))) done = true;
        if (phase_ == Phase::Turn && !c.clipTurns && facing_ && std::abs(Wrap(facing - *facing_)) < .05f && actionTime > duration_ * .5f) done = true;
        if (phase_ == Phase::Approach && mhwCfg_ && mhw_.move.active) {  // an MHW move ends on its own conditions
            mhw_.move.t += realDt;  // the tables' own time limit
            if (MhwMoveDone(distance) || mhw_.move.t >= mhwCfg_->moveCap) done = true;
            else if (MhwStuck(def, *bp, realDt)) { mhw_.move.active = false; ++mhw_.stuckNow; done = true; }
        }
        if (phase_ == Phase::Turn && c.clipTurns)  // MHW leaves a turn once it has settled (QUICK_TURN: ~35 of 94 frames)
            if (const auto* ta = Animation(def, clip_); ta && ta->turnCut > 0 && elapsed_ >= ta->turnCut) done = true;
        if (!done) return;
        if (phase_ == Phase::Attack) {
            const auto& attack = c.attacks.at(attack_);
            if (sideClips_) {  // the angle variant that played has its own follow-ups
                queuedCombo_.assign(sideClips_->begin(), sideClips_->end());
                sideClips_.reset();
            } else if (queuedCombo_.empty() && !attack.comboBranches.empty()) {
                int fate = Roll(100);
                for (const auto& branch : attack.comboBranches) {
                    fate -= branch.chance;
                    if (fate <= 0) {
                        queuedCombo_.assign(branch.clips.begin(), branch.clips.end());
                        // Imported Sekiro chains list every follow-up of the source string (up to 9 clips):
                        // end them at random after the second so one opener does not always replay the same string.
                        // (a branch marked "full" is a signature string, e.g. Genichiro's 8-hit Act01: played whole)
                        if (def.sourceGame == "Sekiro" && queuedCombo_.size() > 2 && !branch.full) {
                            size_t keep = 2;
                            while (keep < queuedCombo_.size() && Roll(100) <= 60) ++keep;
                            queuedCombo_.resize(keep);
                        }
                        break;
                    }
                }
            }
            // DS3: a follow-up never starts with the target behind unless it can come round itself (a rear attack); it
            // swung into empty air (owner 2026-10-27, Pontiff). Recover -> Decide plays the turn clip first.
            const float comboAngle = facing_ ? std::abs(Wrap(facing - *facing_)) : 0.f;
            auto facesFor = [&](int next) {
                // Sekiro follow-ups carry the opener's 5-10 deg start gate; their own track_until turns the rest, so a
                // string continues while the target stays within 75 deg (beyond that the swing goes into empty air).
                return !reachRules || c.rearWeights.contains(next) ||
                       comboAngle <= (sekiroReach ? 75.f : std::min(120.f, c.attacks.at(next).aimTolerance)) * Pi / 180;
            };
            // Souls follow-ups also need range (owner 2026-12-13: "if im standing completely still attacks should not
            // miss"): a follow-up started outside its measured reach whiffs a target that does not move.
            auto inRange = [&](int next) {
                const auto& n = c.attacks.at(next);
                if (!attack.comboRequireRange && !reachRules) return true;
                const float floor = !reachRules ? -1.f : n.closeOk ? std::max(n.min * .55f, n.min - 1.8f) : n.min;
                if (souls) return distance >= floor && distance <= n.max;
                return distance <= n.max + 1 && distance + .3f >= floor;
            };
            if (!queuedCombo_.empty()) {
                const int next = queuedCombo_.front();
                if (inRange(next) && facesFor(next)) {
                    queuedCombo_.pop_front(); attack_ = next;
                    PlayAttack(boss, def, next); return;
                }
                queuedCombo_.clear();
            }
            if (attack.combo >= 0 && c.attacks.contains(attack.combo) && facesFor(attack.combo) &&
                inRange(attack.combo) && Roll(100) <= attack.comboChance) {
                attack_ = attack.combo; PlayAttack(boss, def, attack_); return;
            }
            // A source cancel window permits a transition. If the chain
            // missed its range, facing or chance gate, finish the current
            // animation instead of skipping straight into the next opener.
            if (souls && clocked && attack.cancelAt > 0 && actionTime >= attack.cancelAt &&
                actionTime < cur->length - LoopLead && attack.dashTo <= 0) {
                phase_ = Phase::Recover;
                remaining_ = cur->length - actionTime - LoopLead;
                return;
            }
            if (c.mounted && Roll(100) <= c.passChance) {  // charge on past the target, then wheel around
                Play(boss, def, c.run, Phase::Reposition, c.passTime); return;
            }
            const int spacingAction = c.repositionFromRoot ? actionRoot_ : attack_;
            if (Roll(100) <= (c.repositionOdds.contains(spacingAction) ? c.repositionOdds.at(spacingAction) : 0)) {
                const int fate = Roll(c.stepWeight + c.strafeWeight + c.leaveWeight);
                const int side = Roll(2) == 1 ? c.left : c.right;
                const int clip = fate <= c.stepWeight ? c.stepBack : fate <= c.stepWeight + c.strafeWeight ? side : c.leave;
                // Rigs without back/strafe clips (apes, mounted) alias them to the forward walk: no "spacing" walk-in.
                // (MHW tables configure their repositions explicitly: Rathalos' flight glides are its "run")
                if (c.clipTurns || (clip != c.walk && clip != c.run)) {
                    Play(boss, def, clip, Phase::Reposition, clip == c.stepBack ? 0.f : clip == c.leave ? c.leaveTime : c.strafeTime);
                    return;
                }
            }
            if (c.clipTurns) {
                // MHW picks its next action the moment one ends (the attack's own recovery tail is the pause); the
                // next request blends from this pose instead of passing through the idle stance (owner 2026-11-02:
                // "goes back into its default pose between each one").
                attack_ = -1;
            } else {
                phase_ = Phase::Recover;
                remaining_ = std::uniform_real_distribution<float>(c.recoverMin, c.recoverMax)(random_);
                return;
            }
        }
        if (phase_ == Phase::Reposition && !c.clipTurns) { phase_ = Phase::Recover; remaining_ = .3f; return; }
        // Reconsider after a movement clip instead of chasing one attack forever.
        // Capsule collision can prevent reaching a short attack's centre-distance
        // limit (Taurus 3006), and the player may move through its minimum range.
        if (phase_ == Phase::Approach && c.attacks.contains(attack_) && distance > c.attacks.at(attack_).max)
            attack_ = -1;
        phase_ = Phase::Decide;
    }
    if (mhwCfg_ && !attackLeader_) {  // MHW: the monster's own think tables decide
        MhwDecide(boss, def, distance, facing_ ? Wrap(facing - *facing_) : 0.f, dt);
        return;
    }
    // A forced slot holds a finished clip's last frame: when nothing else gets requested this frame, MHW's idle does.
    if (c.clipTurns && cur && cur->id != c.idle && cur->length > 0 && cur->time >= cur->length - .05f)
        if (const auto* idle = Animation(def, c.idle)) game::RequestAnimation(boss, idle->request);
    const auto yaw = facing_;
    const float angle = yaw ? Wrap(facing - *yaw) : 0;
    if (attackLeader_) {
        // Source event-directed combat (Pontiff follows his phantom). Approach
        // with ordinary root motion while waiting for the partner's next cue.
        Face(boss, facing, dt, c.turnSpeed);
        if (distance > 3) Play(boss, def, c.walk, Phase::Approach, .5f);
        else { Play(boss, def, c.idle, Phase::Approach, .5f); }
        attack_ = -1;
        return;
    }
    if (attack_ < 0 && std::abs(angle) >= c.rearAngleDeg * Pi / 180 && distance <= c.rearMaxDist && !c.rearWeights.empty() && Roll(100) <= c.rearChance) {
        int total = 0; for (const auto& [id, weight] : c.rearWeights) total += weight;
        int fate = Roll(total);
        for (const auto& [id, weight] : c.rearWeights) {
            fate -= weight;
            if (fate <= 0) { attack_ = actionRoot_ = id; PlayAttack(boss, def, id); return; }
        }
    }
    if (c.mounted && std::abs(angle) > Pi / 4) {  // wheel around at a gallop instead of turning in place
        Play(boss, def, c.run, Phase::Approach); return;
    }
    if (!c.mounted && !c.rotateInPlace && std::abs(angle) > (c.clipTurns ? c.turnThreshold : Pi / 6)) {
        const bool big = std::abs(angle) > (c.clipTurns ? c.turnBig : Pi * .75f);
        const int id = angle < 0 ? (big ? c.turnLeft180 : c.turnLeft) : (big ? c.turnRight180 : c.turnRight);
        if (souls && id == c.idle) {
            // Some rigs alias just one turn direction to a long idle clip.
            // Steer each tick without locking decisions for its full duration.
            Face(boss, facing, dt, c.turnSpeed);
            if (cur && cur->id != c.idle && clip_ != c.idle)
                if (const auto* idle = Animation(def, c.idle); idle && game::RequestAnimation(boss, idle->request))
                    clip_ = c.idle;
            return;
        }
        if (Play(boss, def, id, Phase::Turn))  // finish the rotation within the first 60% of the source turn clip
            turnRate_ = std::max(c.turnSpeed, std::abs(angle) * 180 / Pi / std::max(.25f, duration_ * .6f));
        return;
    }
    // Table exit (MHW flight): after its rolled time on this table the next action is the exit (landing)
    if (c.exitAttack >= 0 && c.attacks.contains(c.exitAttack)) {
        if (tableExitAt_ < 0) tableExitAt_ = std::uniform_real_distribution<float>(c.exitAfterMin, c.exitAfterMax)(random_);
        if (attack_ < 0 && tableTime_ >= tableExitAt_) {
            attack_ = actionRoot_ = c.exitAttack;
            platform::log::Info("ai: {} leaves this table after {:.0f} s", def.id, tableTime_);
        }
    }
    if (attack_ < 0 && c.heal && healCooldown_ <= 0 && (*hp)[0] < c.heal->belowHp * (*hp)[1]) {
        healCooldown_ = c.heal->cooldown;  // one roll per cooldown window
        if (Roll(100) <= c.heal->chance) { attack_ = actionRoot_ = c.heal->clip; healApplied_ = false; }
    }
    if (attack_ < 0 || !c.attacks.contains(attack_)) {
        const auto band = std::find_if(c.bands.begin(), c.bands.end(), [distance](const auto& b) { return distance >= b.min; });
        if (band == c.bands.end()) return;
        // In the low-HP variant only attacks with a variant clip are eligible (fallback: all).
        auto eligible = [&](int id) {
            const int anim = c.attacks.at(id).animation;
            if (const auto cd = cooldownLeft_.find(anim); cd != cooldownLeft_.end() && cd->second > 0 &&
                (!c.cooldownWeights.contains(anim) || c.cooldownWeights.at(anim) == 0)) return false;
            return !variant_ || Variant(def, anim) != anim;
        };
        // Recently used actions are much less likely (source cooldowns), so the whole moveset comes through.
        // Imported Sekiro weights keep the maximum over conditional source branches (5000 vs 100): compress them,
        // remember more actions and avoid openers that need more room than the boss has.
        const bool sekiro = def.sourceGame == "Sekiro";
        // DS2 / DS3: an attack that needs more room than the target leaves made the boss walk backwards first (Gael stepped
        // back once or twice after almost every attack, owner 2026-10-28: "way easier than in DS3"); the source AI picks
        // what fits the current distance, so those are kept for when nothing else fits.
        // 'close_ok' (measured: the swing still connects when the attacker stops at contact) only down to 55 % of the
        // attack's minimum: in Nightreign the lunge does not stop at contact, it shoves the target away. Agent hit-rate
        // test 2026-12-08: Worker Hollow 3005 (3.8-4.9 m) hit at 2.2 m (58 %) and up, missed every start at 0.6-1.9 m;
        // Giant Slave 900010 (5.1-7.9 m) started at 3.0 m and missed (the owner's "misses its attacks").
        // ... and never more than 1.8 m inside it: 55 % of a long lunge is metres of overshoot (owner 2026-12-13 "if im
        // standing completely still attacks should not miss"; Sister Friede started her 14.5-16.4 m lunge 3012 at 9.3 m).
        auto tooClose = [&](const AiAttack& a) {
            return distance + .3f < a.min && !(a.closeOk && distance >= std::max(a.min * .55f, a.min - 1.8f));
        };
        auto weightOf = [&](int id, int weight) {
            if (weight <= 0 && !sekiro) return 0;
            const int anim = c.attacks.at(id).animation;
            if (const auto cd = cooldownLeft_.find(anim); cd != cooldownLeft_.end() && cd->second > 0 && c.cooldownWeights.contains(anim))
                weight = std::max(1, int(std::round(weight * c.cooldownWeights.at(anim))));
            const auto r = std::find(recent_.begin(), recent_.end(), id);
            if (reachRules && tooClose(c.attacks.at(id))) weight = std::max(1, weight / 25);
            if (!sekiro) return r == recent_.end() ? weight : std::max(1, weight / (r == recent_.begin() ? 8 : 3));
            static constexpr float penalty[] = {12, 6, 4, 3, 2, 2};
            float w = std::sqrt(float(std::max(weight, 1))) * 10.f;
            if (r != recent_.end()) w /= penalty[std::min<size_t>(r - recent_.begin(), 5)];
            if (distance + .5f < c.attacks.at(id).min) w *= .1f;
            return std::max(1, int(w));
        };
        // Choose an attack that can connect now before choosing one that needs an
        // approach or a retreat. A broad source band contains both kinds of acts.
        auto reaches = [&](const AiAttack& a) { return !tooClose(a) && distance <= a.max; };
        // When one attack alone reaches from where the target stands, that filter repeated it forever (owner 2026-12-08:
        // Jailer Handmaid 3012 five times in a row in the agent test, Yhorm's slam, Boreal breath, mace-knight blessing):
        // after two uses in a row the attacks that need an approach or a step become eligible again.
        const bool repeating = recent_.size() >= 2 && recent_[0] == recent_[1];
        const bool inReach = reachRules && !repeating && std::any_of(band->weights.begin(), band->weights.end(), [&](const auto& item) {
            // weight 0 = never in this band: counted as "in reach" it shut out every other attack and the boss stood still for good
            // (Black Knight at 4.0 m: 3007 weight 0; Engorged Zombie at 2.7 m: 3005 weight 0; filmed 2026-12-27)
            return item.second > 0 && eligible(item.first) && reaches(c.attacks.at(item.first)) && !c.attacks.at(item.first).ranged;
        });
        auto available = [&](int id) {
            return eligible(id) && (!inReach || reaches(c.attacks.at(id)));
        };
        int total = 0; for (const auto& [id, weight] : band->weights) total += available(id) ? weightOf(id, weight) : 0;
        const bool filter = total > 0;
        if (!filter && souls) {
            // All source cooldowns still running: do not bypass them (mace
            // knights repeatedly selected their weapon blessing this way).
            phase_ = Phase::Recover; remaining_ = .15f;
            return;
        }
        if (!filter) for (const auto& [id, weight] : band->weights) total += weightOf(id, weight);
        int fate = Roll(total);
        for (const auto& [id, weight] : band->weights) {
            if (filter && !available(id)) continue;
            fate -= weightOf(id, weight); if (fate <= 0) { attack_ = id; break; }
        }
        if (attack_ >= 0) { recent_.push_front(attack_); if (recent_.size() > (sekiro ? 6u : 3u)) recent_.pop_back(); }
        if (c.leap >= 0 && distance >= c.attacks.at(c.leap).min && distance <= c.attacks.at(c.leap).max && Roll(100) <= c.leapChance) attack_ = c.leap;
        actionRoot_ = attack_;
    }
    if (attack_ < 0) return;
    const auto& attack = c.attacks.at(attack_);
    if (!c.clipTurns) Face(boss, facing, dt, c.turnSpeed);  // MHW: the attack's own aim window turns it
    if (distance > attack.max || (c.mounted && facing_ && std::abs(Wrap(facing - *facing_)) > Pi / 4)) {
        Play(boss, def, c.mounted || distance > c.runDistance ? c.run : c.walk, Phase::Approach); return;
    }
    // close_ok still connects only down to the floor of tooClose() above (55 % / 1.8 m); below it the swing misses a
    // target standing still, so make room first like a plain attack.
    const float closeFloor = attack.closeOk ? std::max(attack.min * .55f, attack.min - 1.8f) : attack.min;
    if (distance < closeFloor && c.leave != c.walk && c.leave != c.run) { Play(boss, def, c.leave, Phase::Reposition, .8f); attack_ = -1; return; }
    // Finish the ordinary turn before a narrow projectile windup locks facing.
    // Keep this selected action instead of rolling another attack each frame.
    if (facing_ && (std::abs(Wrap(facing - *facing_)) > attack.aimTolerance * Pi / 180 ||
                   (c.rotateInPlace && std::abs(Wrap(facing - *facing_)) > Pi / 6))) {
        // Reaching the attack's distance ends translation even while a narrow aim gate still needs a little turn.
        // Otherwise the old locomotion slot keeps pushing the target during that wait. Request idle only once.
        if (souls && cur && (cur->id == Variant(def, c.walk) || cur->id == Variant(def, c.run)) && clip_ != c.idle)
            if (const auto* idle = Animation(def, c.idle); idle && game::RequestAnimation(boss, idle->request)) clip_ = c.idle;
        return;
    }
    platform::log::Info("ai: {} starts {} at {:.1f} m (range {:.1f}-{:.1f}, facing error {:.0f} deg)", def.id, attack.animation, distance,
                        attack.min, attack.max, facing_ ? std::abs(Wrap(facing - *facing_)) * 180 / Pi : 0.f);
    PlayAttack(boss, def, attack_);
}

// ---------------------------------------------------------------------------------------------------------------
// MONSTER HUNTER: WORLD monster runtime (AiConfig::mhw). MHW's think tables pick the actions; this side plays them and
// runs what MHW's engine does outside the tables: part flinches / breaks, topple, rage and stamina.

// The think tables' condition functions (Leviathon default.fexty names) against the Nightreign world. Distances are
// centimetres, angles degrees clockwise from the monster's facing; checks for things Nightreign lacks (other monsters,
// maps, quests, mounting, hunter status) answer false.
bool BossController::MhwCondition(int fn, int p1, int p2, uintptr_t boss, uintptr_t player, float distance, float angle) const {
    const auto& m = *mhwCfg_;
    const auto bp = game::Position(boss), pp = game::Position(player);
    const float vert = bp && pp ? std::abs(bp->y + (flying_ ? m.flyHeight : 0.f) - pp->y) : 0.f;
    const float d2 = distance * 100, d3 = std::hypot(distance, vert) * 100, v = vert * 100;
    auto between = [](float a, int lo, int hi) {
        lo = ((lo % 360) + 360) % 360; hi = ((hi % 360) + 360) % 360;
        return lo <= hi ? (a >= lo && a <= hi) : (a >= lo || a <= hi);
    };
    const float cw = std::fmod(angle * 180 / Pi + 360.f, 360.f);  // + = the target is to the right (clockwise)
    if (const auto mode = mhw_.mode.find(fn); mode != mhw_.mode.end())
        return m.pairModes.contains(fn) ? p1 * 100 + p2 == mode->second : p1 == mode->second;
    if (const auto fixed = m.fixedConditions.find(fn); fixed != m.fixedConditions.end()) return fixed->second;
    if (const auto state = m.fixedStates.find(fn); state != m.fixedStates.end()) return p1 == state->second;
    if (const auto chance = m.conditionChance.find(fn); chance != m.conditionChance.end())
        return std::uniform_int_distribution<int>(0, 99)(random_) < chance->second;
    if (m.phaseFn && (fn == m.phaseFn || (m.earlyFn && fn == m.earlyFn))) {
        const auto hp = game::Hp(boss);
        const float left = hp && (*hp)[1] > 0 ? float((*hp)[0]) / float((*hp)[1]) : 1.f;
        const int phase = int(std::count_if(m.phaseBelow.begin(), m.phaseBelow.end(), [&](float b) { return left <= b; }));
        return fn == m.phaseFn ? p1 == phase : p1 == 0 && phase < int(m.phaseBelow.size());
    }
    if (m.areaFn && fn == m.areaFn && !m.areas.empty()) {
        const auto hp = game::Hp(boss);
        const float gone = hp && (*hp)[1] > 0 ? 1 - float((*hp)[0]) / float((*hp)[1]) : 0.f;
        return p2 == m.areas[std::min(m.areas.size() - 1, size_t(std::clamp(gone, 0.f, 1.f) * float(m.areas.size())))];
    }
    switch (fn) {
        case 0x6: case 0xA: return d3 <= p1;
        case 0x7: case 0xB: return d3 > p1;
        case 0x8: case 0xC: return d2 <= p1;
        case 0x9: case 0xD: return d2 > p1;
        case 0xE: return v <= p1;
        case 0xF: return v > p1;
        // 0: the target is ABOVE the monster, 1: below it. The tables answer 0 with JUMP_ATTACK_WALL_UP / SHORT_UP_STEP_FLY (6 monsters), and
        // the lab's Rathalos hovering 4 m over the hunter never took that branch (2026-12-24); it was read the other way round before.
        case 0x10: {
            if (!bp || !pp) return p1 != 0 && flying_;
            const float up = pp->y - (bp->y + (flying_ ? m.flyHeight : 0.f));
            return p1 == 0 ? up > 1.5f : up < -1.5f;
        }
        case 0x13: return p1 == 0 && flying_;
        case 0x14: return between(std::fmod(360.f - cw, 360.f), p1, p2);
        case 0x16: return between(cw, p1, p2);
        case 0x1C: return true;                 // in combat
        case 0x1E: return mhw_.rageLeft > 0;    // enraged
        case 0x1F: return mhw_.tiredLeft > 0;   // fatigued
        case 0x2B: return p1 == 0 ? !mhw_.ragePhase && mhw_.rageLeft * 100 <= p2 : mhw_.tiredLeft * 100 <= p2;
        case 0x2C: { const auto hp = game::Hp(boss);
                     const float pct = hp && (*hp)[1] > 0 ? 100.f * (*hp)[0] / (*hp)[1] : 100.f;
                     return p1 == 2 ? pct <= p2 : pct > p2; }
        // the target's own state. 5 = thrown to the ground or getting up again: in the recorded Nergigante fight 22 of 23 PUNCH2 (guarded by
        // it) came in the hunter's knock-back / rise actions 263-266, 429-447. Here: the player's knockdown clips (c0000 TAE: thrown, then
        // invincible on the ground). The other values (climbing, on a ledge, mudded ...) have no counterpart in Limveld.
        case 0x2E: {
            if (p1 != 5 && p1 != 6) return false;  // 6: all 7 LARGE_BITEs of the recorded Deviljho came in the same hunter actions
            const auto a = game::CurrentAnimation(player);
            const int id = a ? a->id : -1;
            return (id >= 5400 && id < 5500) || (id >= 5600 && id < 5720);
        }
        case 0x2D: return p1 == 0;            // the target is a hunter (1: another monster)
        case 0xAD: return true;               // unknown; (0, 0) was answered true so far
        case 0xAF: return true;               // ground to come down on within p1: false sent every flyer gliding off to a landing place and kept
                                              // Bazelgeuse from FALL_PRESS / KAMIKAZE_ATTACK, Rathalos from VERTICAL_KICK_FLY
        case 0x70: return flying_;
        case 0x76: for (size_t i = 0; i < m.parts.size(); ++i)
                       if (m.parts[i].thkPart == p1) return i < mhw_.broken.size() && mhw_.broken[i];
                   return false;
        case 0xB8: return p1 == m.rank;
        case 0x3: return p1 == 1 || p1 == 2 || p1 == 13 || p1 == 49 || p1 == 50 || p1 == 66;  // target: a hunter (not a monster)
        case 0x4: case 0x5: return true;      // target unknown / an area point: the hunter stays the target
        default: return false;
    }
}

// Movement actions carry their end conditions in the action parameters: (kind a, kind b, flag; value a, value b).
// kind 1: approach until within value cm, 2: time limit (1/100 s), 6: move away until at least value cm; distance
// conditions apply in order. Read from the tables: Global #324 "farther than 4 m -> DASH_NO_HIT(1, 2; 300, 1500)" (run
// in to 3 m, 15 s at most); STEP_BACK_FLY(6; 1500) backs off to 15 m. A move with only a time limit ends on arrival
// (the hunter as its target point): within MhwConfig::arrive (ground / flight), an estimate.
bool BossController::MhwMoveDone(float distance) {
    auto& mv = mhw_.move;
    bool spatial = false;
    for (const auto& [kind, value] : mv.conds) {
        if (kind == 2 && value > 0 && mv.t * 100 >= value) return true;
        if ((kind == 1 || kind == 6) && value > 0) spatial = true;
    }
    mhw_.moveLeft = -1;
    if (!spatial) { mv.away = false; mhw_.moveLeft = distance - (flying_ ? mhwCfg_->arriveAir : mhwCfg_->arriveGround); return distance <= (flying_ ? mhwCfg_->arriveAir : mhwCfg_->arriveGround); }
    for (; mv.stage < 2; ++mv.stage) {
        const auto [kind, value] = mv.conds[size_t(mv.stage)];
        // 50 cm inside the target: the tables then check it with the 3D distance (Anjanath Combat_Enter #24 walked to
        // exactly 8.0 m, distance_3d <= 800 failed by the height difference and it repeated FOX_WALK forever, 2026-11-06)
        // Flying, the tables then test the 3D distance from the flight altitude: approach until the 3D distance is
        // inside (at least to 1 m, overhead). Barioth's GLIDE(..;3000,500) + "repeat while 3D > 6 m" stopped at 4.5 m
        // flat, 7.4 m 3D at its 5.9 m altitude, and re-issued GLIDE 16x per think: it hung in the air doing nothing
        // (owner 2026-12-13 "starts floating in the air and does nothing"; sim: 5 stalls in 150 s).
        float reach = (value - 50) / 100.f;
        if (flying_ && kind == 1) reach = std::max(1.f, std::sqrt(std::max(0.f, reach * reach - mhwCfg_->flyHeight * mhwCfg_->flyHeight)));
        // In contact the bodies keep the centres apart, so a low flyer never came within 1 m and flapped on the spot until the
        // time limit (Rathalos: 4 of 9 min; the original's GLIDE_COMBAT lasts 1.6 s, free fight 2026-12-24): arrived once
        // it is near and has come no closer for a while.
        if (kind == 1 && value > 0 && distance > reach) {
            if (distance < mv.nearest - .15f) { mv.nearest = distance; mv.nearestAt = mv.t; }
            else if (distance < std::max(5.f, value / 100.f + 1) && mv.t - mv.nearestAt > .5f) continue;
        }
        if (kind == 1 && value > 0 && distance > reach) { mv.away = false; mhw_.moveLeft = distance - reach; return false; }
        if (kind == 6 && value > 0 && distance * 100 < value) { mv.away = true; mhw_.moveLeft = value / 100.f - distance; return false; }
    }
    mv.away = false;
    return true;
}

// A chain MHW aims at the target (MhwConfig::preTurnDeg / aimRate). Not aimed: moves meant for a side or the back (BACK_KICK,
// SIDE_BITE, TAIL_*, spins, rolls, steps), roars and other non-attacks, take-offs / landings - by MHW's action names. With
// firstClip, only when the chain's first clip has no turn data of its own (Aim / Fixed clips turn themselves).
bool BossController::MhwAimless(const BossDef& def, int action, bool firstClip) const {
    if (!mhwCfg_ || !def.ai) return false;
    const auto it = mhwCfg_->actions.find(action);
    if (it == mhwCfg_->actions.end() || it->second.kind != "chain") return false;
    static constexpr std::string_view Free[] = {"BACK", "TAIL", "SIDE", "TURN", "ROTATE", "STEP_L", "STEP_R", "THREAT",
        "INTIMIDATION", "ROAR", "VOICE", "DISCOVER", "TIRED", "IDLE", "WAIT", "TAKE_OFF", "LANDING", "SEARCH", "REFRESH",
        "DAMAGE", "SMELL", "SLEEP", "LIFE", "TRANS", "NOVA", "HEAL", "MUD_COVER", "FALL", "DOWN", "ESCAPE", "AVOID"};
    const std::string& name = it->second.name;
    for (const auto f : Free)
        if (name.find(f) != std::string::npos) return false;
    if (!firstClip) return true;
    if (name.find("SWIM") != std::string::npos) return false;  // in the mud (Jyuratodus): no land turn clip, it aims only
    const auto at = def.ai->attacks.find(it->second.attack);
    if (at == def.ai->attacks.end() || !at->second.variants.empty()) return false;
    const auto* a = Animation(def, at->second.animation);
    return a && (a->turn == AnimDef::Turn::None || a->yawCurve.empty());
}

namespace {
MhwFlightHooks g_flight;
bool g_flightOn = true;
std::ofstream g_flightTrace;
}
void SetMhwFlightHooks(const MhwFlightHooks& hooks) { g_flight = hooks; }
static MhwMineHooks g_mines;
void SetMhwMineHooks(const MhwMineHooks& hooks) { g_mines = hooks; }

// Explosives shed by the playing clip: released at the pose's own points, then owned here until they blast.
void BossController::MhwMines(uintptr_t boss, uintptr_t player, const BossDef& def, const std::optional<game::AnimState>& cur, float dt, bool paused) {
    const auto bp = game::Position(boss), pp = game::Position(player);
    const auto hp = game::Hp(boss);
    const auto clip = cur ? mhwCfg_->mineClips.find(cur->id) : mhwCfg_->mineClips.end();
    const bool alive = bp && hp && (*hp)[0] > 0;
    // the whole body below the ground: weapons pass over it
    if (const int under = alive && clip != mhwCfg_->mineClips.end() && mhw_signature::Within(clip->second.under, cur->time); under != under_) {
        const bool ok = game::SetDebugFlags(boss, under ? game::L().flagNoHit : 0, under ? 0 : game::L().flagNoHit);
        if (under_ >= 0 || under) platform::log::Info("ai: {} {} at {} {:.2f} s{}", def.id, under ? "buried, no hits" : "out of the ground", cur ? cur->id : -1, cur ? cur->time : 0.f, ok ? "" : " (flag not written)");
        under_ = under;
    }
    if (!alive) { mines_.Clear(); bursts_.Clear(); return; }
    if (paused || dt <= 0) return;
    mines_.rules = mhwCfg_->mineRules;
    const float yaw = facing_ ? *facing_ : game::Yaw(boss).value_or(0), c = std::cos(yaw), s = std::sin(yaw);
    const auto world = [&](const game::Vec3& p) { return game::Vec3{bp->x + p.x * c + p.z * s, bp->y + p.y, bp->z - p.x * s + p.z * c}; };  // model forward = -Z
    const bool enraged = mhw_.rageLeft > 0 || mhw_.ragePhase;
    std::vector<mhw_signature::Body> bodies;
    std::vector<std::pair<game::Vec3, float>> warn;  // circles to show this frame
    if (cur) {
        const float before = cur->id == mineClip_ && cur->time >= mineTime_ ? mineTime_ : -1.f;
        if (clip != mhwCfg_->mineClips.end()) {
            int released = 0;
            for (const auto& d : clip->second.drops) {
                if (!(d.t > before && d.t <= cur->time)) continue;
                for (int i = 0; i < d.count; ++i, ++released) {
                    std::uniform_real_distribution<float> turn(-d.spread * Pi / 180, d.spread * Pi / 180), pace(.6f, 1.2f);
                    const float a = yaw + turn(random_), v = d.speed * pace(random_);
                    mines_.Release(world(d.at), {-std::sin(a) * v, 0, -std::cos(a) * v}, enraged, d.fuse);
                }
            }
            if (released) platform::log::Info("ai: {} mines: {} released by {} ({} live{})", def.id, released, cur->id, mines_.mines().size(), enraged ? ", hot" : "");
            for (const auto& b : clip->second.bodies)
                if (cur->time >= b.from && cur->time <= b.to) bodies.push_back({world(b.body.at), b.body.radius});
            for (const auto& u : clip->second.bursts) {
                const bool fixed = u.onPlayer <= 0 && u.ringMax <= 0;
                if (fixed && cur->time >= u.tell && cur->time < u.t) warn.push_back({world(u.at), u.radius});
                if (!(u.t > before && u.t <= cur->time)) continue;
                for (int i = 0; i < u.count; ++i) {
                    auto at = world(u.at);
                    if (u.onPlayer > 0) {
                        if (!pp) break;
                        const float dx = pp->x - bp->x, dz = pp->z - bp->z, far = std::max(.01f, std::hypot(dx, dz)), k = std::min(1.f, u.onPlayer / far);
                        at = {bp->x + dx * k, pp->y, bp->z + dz * k};
                    } else if (u.ringMax > 0) {
                        std::uniform_real_distribution<float> turn(-Pi, Pi), out(u.ringMin, u.ringMax);
                        const float a = turn(random_), r = out(random_);
                        at = {bp->x + std::sin(a) * r, bp->y, bp->z + std::cos(a) * r};
                    }
                    if (u.at.y <= 0 && g_mines.ground) at.y = g_mines.ground(at.x, at.y + 3, at.z, 12.f).value_or(at.y);
                    bursts_.Add(at, u.radius, u.delay + .12f * i, u.strike);
                }
                platform::log::Info("ai: {} burst r {:.1f} m x{} by {} at {:.2f} s", def.id, u.radius, u.count, cur->id, cur->time);
            }
        }
        mineClip_ = cur->id; mineTime_ = cur->time;
    }
    const auto ground = [](const game::Vec3& at) { return g_mines.ground ? g_mines.ground(at.x, at.y + .5f, at.z, 12.f) : std::optional<float>(); };
    const char* causes[] = {"fuse", "body", "chain", "contact", "cap"};
    for (const auto& b : mines_.Tick(dt, *bp, pp, enraged, bodies, bp->y, ground)) {
        if (g_mines.blast) g_mines.blast(b.at, mines_.rules.blast);
        if (b.hurts && pp && g_mines.strike) g_mines.strike(mhwCfg_->mineStrike, {pp->x, pp->y + .9f, pp->z}, {pp->x - b.at.x, .5f, pp->z - b.at.z}, boss);
        platform::log::Info("ai: {} mine blast ({}){}", def.id, causes[int(b.cause)], b.hurts ? " reaches the player" : "");
    }
    for (const auto& h : bursts_.Tick(dt, pp)) {
        if (h.hurts && g_mines.strike) g_mines.strike(h.strike, {pp->x, pp->y + .9f, pp->z}, {pp->x - h.at.x, .5f, pp->z - h.at.z}, boss);
        platform::log::Info("ai: {} burst blast r {:.1f} m{}", def.id, h.radius, h.hurts ? " reaches the player" : "");
    }
    const auto look = def.id == "mhw.nergigante" && g_mines.shards ? g_mines.shards : g_mines.blast;  // his bursts are spikes
    for (const auto& l : bursts_.TakeLooks()) if (look) look(l.at, l.radius);
    if ((mineGlow_ -= dt) <= 0) {
        mineGlow_ = .1f;
        for (const auto& p : bursts_.pending()) warn.push_back({p.at, p.radius});
        if (g_mines.glow) for (const auto& [at, radius] : warn) {  // embers: the rim of the coming blast and sparks inside it
            const int rim = radius > 8 ? 12 : warn.size() > 6 ? 2 : 4;
            std::uniform_real_distribution<float> turn(-Pi, Pi), out(.1f, .9f);
            for (int i = 0; i < rim; ++i) {
                const float a = turn(random_);
                g_mines.glow({at.x + std::sin(a) * radius, at.y, at.z + std::cos(a) * radius}, false);
            }
            const float a = turn(random_), r = radius * out(random_);
            g_mines.glow({at.x + std::sin(a) * r, at.y, at.z + std::cos(a) * r}, true);
        }
        if (g_mines.glow) for (const auto& m : mines_.mines()) g_mines.glow(m.at, m.hot || m.lying > m.fuse - .8f);
    }
}
void SetMhwFlightMotor(bool on) { g_flightOn = on; }
void SetMhwFlightTrace(const std::string& path) {
    if (g_flightTrace.is_open()) g_flightTrace.close();
    if (path.empty()) return;
    g_flightTrace.open(path);
    g_flightTrace << "t,id,flying,phase,clip,clip_t,x,y,z,ground,ahead,yaw,yaw_rate,in_x,in_y,in_z,out_x,out_y,out_z,owner,steps,lunge,left,dist\n";
}

// The body motor (mhw_flight.hpp) of this monster: tells it what the controller wants and keeps it in the proxy's velocity queue.
bool BossController::MhwMotor(uintptr_t boss, uintptr_t player, const BossDef& def, float dt, bool paused) {
    static int state = 0;
    const float lunge = std::exchange(mhw_.lungeNow, 0.f);
    if (!g_flight.install || !g_flight.attach || !g_flightOn || state < 0) { mhw_.motor.reset(); return false; }
    if (state == 0) {
        std::string why;
        state = g_flight.install(why) ? 1 : -1;
        if (state < 0) { platform::log::Warn("ai: MHW body motor unavailable ({}); root motion only", why); return false; }
    }
    const auto bp = game::Position(boss), pp = game::Position(player);
    if (!bp || !pp) return false;
    if (!mhw_.motor) mhw_.motor = std::make_shared<mhw::FlightMotor>();
    const auto cur = game::CurrentAnimation(boss);
    const auto hp = game::Hp(boss);
    const auto last = mhw_.motor->Sample();
    mhw::FlightDemand d;
    d.falling = (hp && (*hp)[0] <= 0) || phase_ == Phase::Reaction || (mhw_.reacting && mhw_.airAfter == 0);
    d.air = !d.falling && (mhw_.airAfter >= 0 ? mhw_.airAfter == 1 : flying_);
    d.loco = phase_ == Phase::Approach || phase_ == Phase::Recover || phase_ == Phase::Decide;
    d.clip = cur ? cur->id : -1;
    d.heading = facing_ ? *facing_ : game::Yaw(boss).value_or(0.f);
    d.lunge = paused ? 0 : lunge;
    d.targetGap = std::hypot(pp->x - bp->x, pp->z - bp->z);
    d.wall = mhwCfg_->arenaWall;
    if (d.targetGap > .1f) { d.awayX = (bp->x - pp->x) / d.targetGap; d.awayZ = (bp->z - pp->z) / d.targetGap; }
    if (phase_ == Phase::Approach && mhw_.move.active && mhw_.moveLeft >= 0) {
        mhw_.moveLeft = std::max(0.f, mhw_.moveLeft - std::hypot(last.out.x, last.out.z) * dt);
        d.stopIn = mhw_.moveLeft;
    }
    if (d.air && g_flight.ground) {  // the scene-depth probe: two agreeing samples, 15 a second; unknown spots stay unknown
        if ((mhw_.groundIn -= dt) <= 0) {
            mhw_.groundIn = 1.f / 15;
            const float lead = mhw::FlightMotor::Lead;
            const std::array<std::optional<float>, 2> now{g_flight.ground(bp->x, bp->y + 2, bp->z, 14),
                                                          g_flight.ground(bp->x + last.out.x * lead, bp->y + 3, bp->z + last.out.z * lead, 15)};
            for (size_t i = 0; i < 2; ++i) {
                auto& kept = i ? d.ahead : d.below;
                if (now[i] && mhw_.ground[i] && std::abs(*now[i] - *mhw_.ground[i]) < .8f) kept = now[i];
                mhw_.ground[i] = now[i];
            }
            mhw_.groundUse = {d.below, d.ahead};
        } else { d.below = mhw_.groundUse[0]; d.ahead = mhw_.groundUse[1]; }
    } else { mhw_.ground = {}; mhw_.groundUse = {}; }
    mhw_.motor->Demand(d);
    g_flight.attach(boss, mhw_.motor);
    if (g_flightTrace.is_open()) {
        static float t = 0;
        t += dt;
        const auto num = [](const std::optional<float>& v) { return v ? std::format("{:.2f}", *v) : std::string(); };
        g_flightTrace << std::format("{:.3f},{},{},{},{},{:.3f},{:.3f},{:.3f},{:.3f},{},{},{:.1f},{:.1f},{:.2f},{:.2f},{:.2f},{:.2f},{:.2f},{:.2f},{},{},{:.2f},{:.1f},{:.1f}\n",
            t, def.id, flying_ ? 1 : 0, int(phase_), d.clip, cur ? cur->time : 0.f, bp->x, bp->y, bp->z, num(d.below), num(d.ahead), d.heading * 180 / Pi,
            mhw_.yawRate * 180 / Pi, last.in.x, last.in.y, last.in.z, last.out.x, last.out.y, last.out.z, last.owner, last.steps, d.lunge, d.stopIn.value_or(-1.f), d.targetGap);
        g_flightTrace.flush();
    }
    return true;
}

bool BossController::MhwReact(uintptr_t boss, const BossDef& def, const std::string& reaction, const char* why) {
    const auto& m = *mhwCfg_;
    mhw_.pending = -1;
    // flying: a flinch keeps it airborne; a topple drops it; the ground-only reactions fall back to the air flinch
    const std::string r = flying_ && reaction != "topple_air" && reaction != "flinch_air" ? "flinch_air" : reaction;
    auto it = m.reactions.end();
    if (const auto v = mhw_.mode.find(m.stanceFn); !flying_ && v != mhw_.mode.end()) it = m.reactions.find(std::format("{}@{}", r, v->second));
    if (it == m.reactions.end()) it = m.reactions.find(r);
    if (it == m.reactions.end()) return false;
    const auto& act = m.actions.at(it->second);
    if (!def.ai->attacks.contains(act.attack)) return false;
    queuedCombo_.clear(); mhw_.move.active = false; mhw_.reacting = true;
    mhw_.think.Enter(0);  // MHW: an interrupt lands at the first node of Combat_Main
    mhw_.airAfter = act.air ? 1 : 0;
    attack_ = actionRoot_ = act.attack;
    for (const auto& mo : m.modes)  // a reaction can end a mode too (Paolumu's balloon: a topple deflates it)
        if (const auto set = mo.onAction.find(it->second); set != mo.onAction.end() && mhw_.mode[mo.fn] != set->second) {
            platform::log::Info("ai: {} mhw mode {:#x} {} -> {} ({})", def.id, mo.fn, mhw_.mode[mo.fn], set->second, act.name);
            mhw_.mode[mo.fn] = set->second; mhw_.modeSince[mo.fn] = mhw_.now;
        }
    platform::log::Info("ai: {} mhw {} ({}) -> {}", def.id, r, why, act.name);
    return PlayAttack(boss, def, act.attack);
}

// Playback rate of the body: enraged x tired x the playing clip's own rate; hit reactions, death and a paused controller
// run at 1. The field is only predicted (game/layout.hpp), so the clip clock has to prove it: over 1.5 s at another rate
// than 1 it must run at that rate, or the rate goes back to 1 for good and the timers with it. Returns the rate in effect.
float BossController::MhwRate(uintptr_t boss, const BossDef& def, const std::optional<game::AnimState>& cur, float dt, bool paused) {
    const auto& m = *mhwCfg_;
    if (mhw_.rateState < 0) return 1;
    if (mhw_.rateState == 0 && cur && mhw_.rate != 1 && !paused) {
        const float step = cur->time - mhw_.lastClipTime;
        if (cur->id == mhw_.rateClip && mhw_.lastClipTime >= 0 && step > 0 && step < .3f && cur->time < cur->length - .1f) {
            mhw_.rateReal += dt * mhw_.rate; mhw_.rateClock += step;
        }
        if (mhw_.rateReal >= 1.5f) {
            const float seen = mhw_.rate * mhw_.rateClock / mhw_.rateReal;
            // an even split between "followed" and "ran on at 1"
            const bool follows = mhw_.rate > 1 ? seen > (1 + mhw_.rate) / 2 : seen < (1 + mhw_.rate) / 2;
            mhw_.rateState = follows ? 1 : -1;
            platform::log::Info("ai: {} mhw playback rate {:.2f}: the clip clock ran at {:.2f} -> {}", def.id, mhw_.rate, seen, follows ? "works" : "no effect, switched off");
            if (!follows) { game::SetAnimationSpeed(boss, 1, mhw_.rate); mhw_.rate = 1; return 1; }
        }
    }
    const auto hp = game::Hp(boss);
    float want = 1;
    if (!paused && !mhw_.reacting && hp && (*hp)[0] > 0) {
        if (mhw_.rageLeft > 0) want *= m.rageSpeed;
        if (mhw_.tiredLeft > 0) want *= m.tiredSpeed;
        if (cur)
            if (const auto r = m.rates.find(cur->id); r != m.rates.end()) want *= r->second;
    }
    want = std::clamp(want, .4f, 2.5f);
    if (std::abs(want - mhw_.rate) > 1e-4f) { mhw_.rateReal = mhw_.rateClock = 0; }
    if (want != 1 || mhw_.rate != 1) {
        if (!game::SetAnimationSpeed(boss, want, mhw_.rate)) {
            platform::log::Info("ai: {} mhw playback rate {:.2f} refused (unknown field value): switched off", def.id, want);
            mhw_.rateState = -1; mhw_.rate = 1;
            return 1;
        }
        mhw_.rate = want;
    }
    mhw_.rateClip = cur ? cur->id : -1; mhw_.lastClipTime = cur ? cur->time : -1;
    return mhw_.rate;
}

// Engine-side monster systems, every frame before the reaction handling. True when a reaction took over this frame.
bool BossController::MhwDamage(uintptr_t boss, uintptr_t player, const BossDef& def, const std::optional<game::AnimState>& cur, float dt, bool paused) {
    const auto& m = *mhwCfg_;
    const auto hp = game::Hp(boss);
    if (!hp || (*hp)[1] <= 0) return false;
    // hp_base = the MHW quest HP the Nightreign HP was scaled from: scale turns Nightreign damage back into MHW damage
    const float maxHp = float((*hp)[1]), now = float((*hp)[0]), scale = maxHp / m.hpBase;
    const float before = mhw_.lastHp.value_or(now);
    mhw_.lastHp = now;
    if (paused || now <= 0) return false;
    mhw_.now += dt;
    if (mhw_.partDamage.size() != m.parts.size()) { mhw_.partDamage.assign(m.parts.size(), 0); mhw_.partTotal.assign(m.parts.size(), 0); mhw_.broken.assign(m.parts.size(), false); mhw_.flinches.assign(m.parts.size(), 0); }
    if (!flying_) mhw_.airFlinches = 0;
    mhw_.legTopple = std::max(0.f, mhw_.legTopple - dt);
    if (!mhw_.reacting) mhw_.flinchGuard = std::max(0.f, mhw_.flinchGuard - dt);
    if (mhw_.stamina < 0 && m.tires) mhw_.stamina = std::uniform_real_distribution<float>(m.staminaMin, m.staminaMax)(random_);
    // rage and stamina timers (MHW: enraged for duration_s; stamina drains in combat, then tired for tired_s)
    if (!mhw_.ragePhase && mhw_.rageLeft > 0 && (mhw_.rageLeft -= dt) <= 0) {
        mhw_.rageLeft = 0; mhw_.anger = 0;
        platform::log::Info("ai: {} mhw rage ends", def.id);
    }
    if (mhw_.tiredLeft > 0) {
        if ((mhw_.tiredLeft -= dt) <= 0) {
            mhw_.tiredLeft = 0; mhw_.stamina = m.staminaRefill; mhw_.contexts.push_back(10);
            platform::log::Info("ai: {} mhw exhaustion ends (stamina {:.0f})", def.id, mhw_.stamina);
        }
    } else if (m.tires && (mhw_.stamina -= m.staminaDrain * dt) <= 0) {
        mhw_.stamina = 0; mhw_.tiredLeft = m.tiredDuration; mhw_.contexts.push_back(9);
        platform::log::Info("ai: {} mhw exhausted for {:.0f} s", def.id, m.tiredDuration);
    }
    if ((mhw_.statusIn -= dt) <= 0) { mhw_.statusIn = 10; platform::log::Info("ai: {} mhw status {}", def.id, MhwStatus()); }
    mhw_.toppleGuard = std::max(0.f, mhw_.toppleGuard - dt);
    // Nightreign poise break: the native damage roles play the topple's first clip without a controller request
    if (cur && cur->id == m.toppleClip && !(phase_ == Phase::Attack && clip_ == m.toppleClip) && mhw_.toppleGuard <= 0) {
        mhw_.toppleGuard = 1.f;
        if (m.tires && m.exhaustPerTopple > 0 && mhw_.tiredLeft <= 0) mhw_.stamina = std::max(1.f, mhw_.stamina - m.exhaustPerTopple);
        if (MhwReact(boss, def, flying_ ? "topple_air" : "topple", "Nightreign poise break")) return true;
    }
    const float dmg = before - now;
    if (dmg <= 0) return false;
    if (m.rages && m.ragePhaseHp > 0) {  // rage as a second phase: once, at the HP threshold, for the rest of the fight
        if (!mhw_.ragePhase && now <= maxHp * m.ragePhaseHp) {
            mhw_.ragePhase = true; mhw_.rageLeft = m.rageDuration; mhw_.contexts.push_back(7);
            const bool fx = m.rageSpEffect > 0 && game::ApplySpEffect(boss, m.rageSpEffect);
            platform::log::Info("ai: {} mhw enraged: second phase at {:.0f}% HP (speffect {} {})", def.id, 100 * now / maxHp,
                                m.rageSpEffect, fx ? "applied" : "none");
        }
    } else if (m.rages && mhw_.rageLeft <= 0) {  // anger builds with damage, faster at the HP tenths MHW weights higher
        const size_t band = m.rageHpMult.empty() ? 0 : std::min(m.rageHpMult.size() - 1, size_t(std::clamp((1 - now / maxHp) * 10, 0.f, 9.f)));
        mhw_.anger += dmg * (m.rageHpMult.empty() ? 1.f : m.rageHpMult[band]);
        if (mhw_.anger >= m.rageTrigger * scale) {
            mhw_.anger = 0; mhw_.rageLeft = m.rageDuration; mhw_.contexts.push_back(7);
            platform::log::Info("ai: {} mhw enraged for {:.0f} s", def.id, m.rageDuration);
        }
    }
    if (m.parts.empty() || mhw_.reacting) return false;
    // the part that took the hit: the hunter's position in the monster's frame (head in front, tail behind, wings to
    // the sides, legs underneath, body otherwise)
    const auto bp = game::Position(boss), pp = game::Position(player);
    const auto yaw = facing_ ? facing_ : game::Yaw(boss);
    if (!bp || !pp || !yaw) return false;
    const float dx = pp->x - bp->x, dz = pp->z - bp->z, d = std::hypot(dx, dz);
    const float rel = Wrap(std::atan2(-dx, -dz) - *yaw), fwd = d * std::cos(rel), side = d * std::sin(rel);
    const char* zone = fwd > 3.5f ? "front" : fwd < -4.f ? "back" : side < -3.f ? "left" : side > 3.f ? "right" : d < 3.f ? "under" : "body";
    const auto part = std::find_if(m.parts.begin(), m.parts.end(), [zone](const auto& p) { return p.zone == zone; });
    if (part == m.parts.end()) return false;
    const size_t i = size_t(part - m.parts.begin());
    mhw_.partDamage[i] += dmg; mhw_.partTotal[i] += dmg;
    std::string reaction;
    if (!mhw_.broken[i] && part->breakAt > 0 && mhw_.partTotal[i] >= part->breakAt * scale * m.partHpMult &&
        (part->breakAttacks.empty() || (!flying_ && (part->breakAttacks.contains(-1) || part->breakAttacks.contains(m.stanceFn && mhw_.mode.contains(m.stanceFn) ? mhw_.mode.at(m.stanceFn) : -1))))) {  // the mesh swap is in a ground clip: a break in flight waits for the landing
        mhw_.broken[i] = true; reaction = part->reaction;
        if (part->breakSpEffect > 0 && !game::ApplySpEffect(boss, part->breakSpEffect))
            platform::log::Info("ai: {} mhw break speffect {} not applied", def.id, part->breakSpEffect);
        const auto stance = mhw_.mode.find(m.stanceFn);
        auto clip = part->breakAttacks.find(stance == mhw_.mode.end() ? -1 : stance->second);
        if (clip == part->breakAttacks.end()) clip = part->breakAttacks.find(-1);
        if (clip != part->breakAttacks.end() && def.ai->attacks.contains(clip->second)) {
            mhw_.partDamage[i] = 0; mhw_.pending = -1; mhw_.move.active = false; mhw_.reacting = true; mhw_.airAfter = 0;
            mhw_.think.Enter(0); queuedCombo_.clear(); attack_ = actionRoot_ = clip->second;
            platform::log::Info("ai: {} mhw part {} broken ({:.0f} damage) -> mesh swap", def.id, part->name, mhw_.partTotal[i]);
            return PlayAttack(boss, def, clip->second);
        }
        platform::log::Info("ai: {} mhw part {} broken ({:.0f} damage)", def.id, part->name, mhw_.partTotal[i]);
    }
    // Never a stunlock: a fast weapon under the body kept monsters in hit reactions for up to 74 % of a fight (sim). The damage
    // stays counted, so the next flinch comes as soon as the guard has run out (8 s flinch, 60 s trip: estimates).
    if (mhw_.flinchGuard <= 0 && mhw_.partDamage[i] >= part->flinch * scale * m.partHpMult) {  // the quest's PartHP multiplier (tools/mhw/mhw_hp_scaling.py)
        mhw_.partDamage[i] = 0;
        ++mhw_.flinches[i]; mhw_.flinchGuard = 8;
        if (flying_) {  // a second flinch in one flight, or a part breaking in it, brings the monster down (count: estimate)
            const bool drop = m.reactions.contains("topple_air") && (++mhw_.airFlinches >= 2 || !reaction.empty()) && mhw_.legTopple <= 0;
            if (drop) { mhw_.airFlinches = 0; mhw_.legTopple = 60; reaction = "topple_air"; }
            else if (reaction.empty()) reaction = "flinch_air";
        } else if (reaction.empty()) {  // legs trip the monster every toppleEvery-th flinch, 60 s apart at least (estimate)
            const bool trip = part->toppleEvery > 0 && mhw_.flinches[i] % part->toppleEvery == 0 && mhw_.legTopple <= 0 && m.reactions.contains("topple");
            if (trip) mhw_.legTopple = 60;
            reaction = trip ? "topple" : "flinch";
        }
    }
    return !reaction.empty() && MhwReact(boss, def, reaction, part->name.c_str());
}

bool BossController::MhwDecide(uintptr_t boss, const BossDef& def, float distance, float angle, float dt) {
    const auto& m = *mhwCfg_;
    const auto& c = *def.ai;
    (void)dt;
    if (!mhw_.started) {
        mhw_.started = true;
        mhw_.think.Bind(m.tables, [this] { return std::uniform_real_distribution<double>(0, 100)(random_); }, m.transient);
        mhw_.think.Enter(m.startContext);
        mhw_.afterStart = m.thenContext;  // queued once the first action (the discovery roar) is under way
        platform::log::Info("ai: {} mhw think starts in context {}", def.id, mhw_.think.Context());
    }
    // the action that just ended changed the flight state: Tick swaps the locomotion table next frame
    if (mhw_.airAfter >= 0) {
        const bool air = mhw_.airAfter == 1;
        mhw_.airAfter = -1;
        if (air != flying_ && (!air || m.air)) {
            mhw_.wantAir = air ? 1 : 0;
            const auto stance = mhw_.mode.find(m.stanceFn);
            const auto table = stance == mhw_.mode.end() ? m.stances.end() : m.stances.find(stance->second);
            const AiConfig& next = air ? *m.air : table != m.stances.end() ? *table->second : *rootAi_;
            if (const auto* idle = Animation(def, next.idle)) game::RequestAnimation(boss, idle->request);
            return true;
        }
    }
    mhw_.reacting = false;
    if (!mhw_.contexts.empty()) {  // rage / exhaustion: the context's own think runs once the current action ended
        const int ctx = mhw_.contexts.front(); mhw_.contexts.pop_front();
        mhw_.think.Enter(ctx); mhw_.move.active = false; mhw_.pending = -1;
        platform::log::Info("ai: {} mhw context {}", def.id, mhw_.think.Context());
    }
    if (mhw_.pending >= 0) {  // the chain picked before the pre-turn (the think already stands past it)
        const int id = std::exchange(mhw_.pending, -1);
        if (const auto it = m.actions.find(id); it != m.actions.end() && c.attacks.contains(it->second.attack)) {
            const auto& act = it->second;
            platform::log::Info("ai: {} mhw {} after the turn at {:.1f} m, {:.0f} deg", def.id, act.name, distance, angle * 180 / Pi);
            mhw_.action = id; queuedCombo_.clear(); attack_ = actionRoot_ = act.attack; mhw_.airAfter = act.air ? 1 : 0;
            if (PlayAttack(boss, def, act.attack)) return true;
        }
    }
    if (!mhw_.script.empty() && mhw_.move.active && (MhwMoveDone(distance) || mhw_.move.t >= m.moveCap)) mhw_.move.active = false;
    while (!mhw_.script.empty() && !mhw_.move.active) {  // lab: the flight tour
        const int id = mhw_.script.front(); mhw_.script.erase(mhw_.script.begin());
        if (id >= 0) { if (MhwIssue(boss, def, id, "(lab)")) return true; }
        else {
            mhw_.move = {}; mhw_.move.active = true; mhw_.move.conds = {{{1, 600}, {0, 0}}};
            mhw_.move.t = std::max(0.f, m.moveCap - 5);  // five seconds at most
            if (MhwMoveDone(distance)) mhw_.move.active = false;
        }
    }
    if (std::exchange(mhw_.stuckNow, 0) && MhwUnstick(boss, def, distance, angle)) return true;
    if (mhw_.move.active) {  // a move continues until its conditions (loop clips are requested again near their end)
        if (!MhwMoveDone(distance) && mhw_.move.t < m.moveCap) {
            if (MhwTurnFirst(boss, def, angle)) return true;
            Play(boss, def, mhw_.move.run || (m.actions.contains(mhw_.action) && m.actions.at(mhw_.action).kind == "run") ? c.run : c.walk, Phase::Approach);
            return true;
        }
        mhw_.move.active = false;
    }
    // engine-side modes: start values, timeouts, and the entry action MHW's engine issues itself
    std::uniform_real_distribution<double> uni(0, 1);
    for (const auto& mo : m.modes) {
        if (!mhw_.mode.contains(mo.fn)) {
            mhw_.mode[mo.fn] = mo.initial; mhw_.modeSince[mo.fn] = mhw_.now;
            mhw_.modeEnterAt[mo.fn] = mhw_.now + mo.enterEvery[0] + uni(random_) * (mo.enterEvery[1] - mo.enterEvery[0]);
        }
        int& value = mhw_.mode[mo.fn];
        // passive build-up: back at the initial value for a random set_every_s, the state sets itself
        if (mo.setValue >= 0) {
            if (!mhw_.modeSetDelay.contains(mo.fn)) mhw_.modeSetDelay[mo.fn] = mo.setEvery[0] + uni(random_) * (mo.setEvery[1] - mo.setEvery[0]);
            const bool plays = c.attacks.contains(mo.setAttack);
            if (value == mo.initial && mhw_.now - mhw_.modeSince[mo.fn] >= mhw_.modeSetDelay[mo.fn] && !(plays && flying_)) {
                platform::log::Info("ai: {} mhw mode {:#x} {} -> {} (built up)", def.id, mo.fn, value, mo.setValue);
                value = mo.setValue; mhw_.modeSince[mo.fn] = mhw_.now;
                mhw_.modeSetDelay[mo.fn] = mo.setEvery[0] + uni(random_) * (mo.setEvery[1] - mo.setEvery[0]);
                if (plays) {  // the change is seen: Nergigante's spikes harden
                    queuedCombo_.clear(); attack_ = actionRoot_ = mo.setAttack; mhw_.airAfter = 0;
                    if (PlayAttack(boss, def, mo.setAttack)) return true;
                }
            }
        }
        if (mo.hpBelow > 0 && !mhw_.modeHpDone[mo.fn])
            if (const auto hp = game::Hp(boss); hp && (*hp)[1] > 0 && float((*hp)[0]) < mo.hpBelow * float((*hp)[1])) {
                mhw_.modeHpDone[mo.fn] = true;
                platform::log::Info("ai: {} mhw mode {:#x} {} -> {} (below {:.0f} % HP)", def.id, mo.fn, value, mo.hpValue, mo.hpBelow * 100);
                value = mo.hpValue; mhw_.modeSince[mo.fn] = mhw_.now;
            }
        // timeouts run only away from the initial value (a staged build-up: Teostra's nova (0,1) -> (0,2))
        if (mo.timeout > 0 && value != mo.timeoutValue && value != mo.initial && mhw_.now - mhw_.modeSince[mo.fn] >= mo.timeout) {
            platform::log::Info("ai: {} mhw mode {:#x} {} -> {} (timeout)", def.id, mo.fn, value, mo.timeoutValue);
            value = mo.timeoutValue; mhw_.modeSince[mo.fn] = mhw_.now;
        }
        if (mo.enter >= 0 && !flying_ && (mo.enterAt < 0 ? value == mo.initial && mhw_.now >= mhw_.modeEnterAt[mo.fn]
                                                        : value == mo.enterAt && mhw_.now - mhw_.modeSince[mo.fn] >= mo.enterEvery[0]) && m.actions.contains(mo.enter) &&
            m.actions.at(mo.enter).kind == "chain" && c.attacks.contains(m.actions.at(mo.enter).attack)) {
            const auto& act = m.actions.at(mo.enter);
            mhw_.modeEnterAt[mo.fn] = mhw_.now + mo.enterEvery[0] + uni(random_) * (mo.enterEvery[1] - mo.enterEvery[0]);
            for (const auto& other : m.modes)  // every mode the entry action sets (Jyuratodus: 0x101 and 0x104)
                if (const auto set = other.onAction.find(mo.enter); set != other.onAction.end()) {
                    mhw_.mode[other.fn] = set->second; mhw_.modeSince[other.fn] = mhw_.now;
                }
            platform::log::Info("ai: {} mhw engine issues {} (mode {:#x} -> {}) at {:.1f} m", def.id, act.name, mo.fn, value, distance);
            mhw_.action = mo.enter; queuedCombo_.clear(); attack_ = actionRoot_ = act.attack; mhw_.airAfter = act.air ? 1 : 0;
            if (PlayAttack(boss, def, act.attack)) return true;
        }
    }
    // HP gates: MHW's engine issues the stage action of the stance stood in, once per threshold
    if (!flying_ && mhw_.gatesDone < m.gates.size())
        if (const auto hp = game::Hp(boss); hp && (*hp)[1] > 0 && float((*hp)[0]) <= m.gates[mhw_.gatesDone].below * float((*hp)[1])) {
            const auto& gate = m.gates[mhw_.gatesDone];
            const auto v = mhw_.mode.find(m.stanceFn);
            auto it = gate.actions.find(v == mhw_.mode.end() ? 0 : v->second);
            if (it == gate.actions.end()) it = gate.actions.begin();
            while (mhw_.gatesDone < m.gates.size() && float((*hp)[0]) <= m.gates[mhw_.gatesDone].below * float((*hp)[1])) ++mhw_.gatesDone;
            if (it != gate.actions.end() && m.actions.contains(it->second) && c.attacks.contains(m.actions.at(it->second).attack)) {
                const auto& act = m.actions.at(it->second);
                for (const auto& mo : m.modes)
                    if (const auto set = mo.onAction.find(it->second); set != mo.onAction.end()) { mhw_.mode[mo.fn] = set->second; mhw_.modeSince[mo.fn] = mhw_.now; }
                platform::log::Info("ai: {} mhw engine issues {} (HP gate {:.0f} %)", def.id, act.name, gate.below * 100);
                mhw_.action = it->second; queuedCombo_.clear(); attack_ = actionRoot_ = act.attack; mhw_.airAfter = act.air ? 1 : 0;
                if (PlayAttack(boss, def, act.attack)) return true;
            }
        }
    // flight safety: MHW's engine brings a flyer down too; after max_flight_s in the air the controller lands it
    if (!flying_) mhw_.flightSince = -1;
    else if (mhw_.flightSince < 0) mhw_.flightSince = mhw_.now;
    else if (m.maxFlight > 0 && m.landAction >= 0 && mhw_.now - mhw_.flightSince >= m.maxFlight && m.actions.contains(m.landAction)) {
        const auto& act = m.actions.at(m.landAction);
        if (act.kind == "chain" && c.attacks.contains(act.attack)) {
            platform::log::Info("ai: {} mhw lands after {:.0f} s in the air ({})", def.id, mhw_.now - mhw_.flightSince, act.name);
            mhw_.flightSince = -1;
            mhw_.action = m.landAction; queuedCombo_.clear(); attack_ = actionRoot_ = act.attack; mhw_.airAfter = act.air ? 1 : 0;
            if (PlayAttack(boss, def, act.attack)) return true;
        }
    }
    const auto condition = [&](int fn, int p1, int p2) {
        if (m.timerSet && fn == m.timerSet) { mhw_.timerFrom = mhw_.now - p1; return true; }
        if (m.timerTest && fn == m.timerTest) return mhw_.now - mhw_.timerFrom >= p2;
        return MhwCondition(fn, p1, p2, boss, mhwPlayer_, distance, angle);
    };
    for (int tries = 0; tries < 16; ++tries) {
        std::optional<mhw::Think::Action> a;
        try { a = mhw_.think.Next(condition, mhw_.now); }
        catch (const std::exception& e) { platform::log::Info("ai: {} mhw think error: {}", def.id, e.what()); mhw_.think.Enter(0); }
        if (!a) break;
        const auto it = m.actions.find(a->id);
        const std::string name = it != m.actions.end() ? it->second.name : std::format("action {}", a->id);
        if (it == m.actions.end() || it->second.kind == "skip") {
            if (mhw_.lastLogged != a->id) platform::log::Info("ai: {} mhw skips {} ({})", def.id, name, mhw_.think.Where());
            mhw_.lastLogged = a->id;
            continue;
        }
        mhw_.lastLogged = -1;
        if (mhw_.afterStart >= 0) { mhw_.contexts.push_back(mhw_.afterStart); mhw_.afterStart = -1; }
        const auto& act = it->second;
        for (const auto& mo : m.modes)
            if (const auto set = mo.onAction.find(a->id); set != mo.onAction.end() && mhw_.mode[mo.fn] != set->second) {
                platform::log::Info("ai: {} mhw mode {:#x} {} -> {} ({})", def.id, mo.fn, mhw_.mode[mo.fn], set->second, act.name);
                mhw_.mode[mo.fn] = set->second; mhw_.modeSince[mo.fn] = mhw_.now;
            }
        // a melee chain the target is far outside of (a mode / terrain condition the world answers differently, or the
        // hunter ran off): the second such pick in a row runs in to the chain's reach first, then the tables go on
        if (act.kind == "chain") {
            const auto r = m.reach.find(a->id);
            if (r != m.reach.end() && distance > r->second + m.reachSlack) {
                if (++mhw_.outOfReach >= 2) {
                    mhw_.outOfReach = 0;
                    platform::log::Info("ai: {} mhw {} out of reach ({:.1f} m > {:.1f} m): runs in first", def.id, name, distance, r->second);
                    mhw_.move = {};
                    mhw_.move.active = true;
                    mhw_.move.conds = {{{1, int(std::max(150.f, (r->second - .5f) * 100))}, {2, 800}}};
                    mhw_.move.t = 0; mhw_.move.run = true; mhw_.action = -1;
                    Play(boss, def, c.run, Phase::Approach);
                    return true;
                }
            } else mhw_.outOfReach = 0;
        }
        mhw_.action = a->id;
        platform::log::Info("ai: {} mhw {} -> {} [{}] at {:.1f} m, {:.0f} deg{}{}{}", def.id, mhw_.think.Where(), name, act.kind, distance,
                            angle * 180 / Pi, flying_ ? ", flying" : "", mhw_.rageLeft > 0 ? ", enraged" : "", mhw_.tiredLeft > 0 ? ", tired" : "");
        if (act.kind == "chain") {
            if (!c.attacks.contains(act.attack)) continue;
            // facing away from the target with an attack that cannot turn itself: MHW's turn first, then the attack
            if (m.preTurnDeg > 0 && std::abs(angle) > m.preTurnDeg * Pi / 180 && MhwAimless(def, a->id, true)) {
                const bool big = std::abs(angle) > c.turnBig;
                const int turn = angle < 0 ? (big ? c.turnLeft180 : c.turnLeft) : (big ? c.turnRight180 : c.turnRight);
                if (Animation(def, turn) && Play(boss, def, turn, Phase::Turn)) {
                    platform::log::Info("ai: {} mhw turns first ({:.0f} deg) for {}", def.id, angle * 180 / Pi, name);
                    mhw_.pending = a->id;
                    return true;
                }
            }
            queuedCombo_.clear(); attack_ = actionRoot_ = act.attack;
            mhw_.airAfter = act.air ? 1 : 0;
            if (PlayAttack(boss, def, act.attack)) return true;
            continue;
        }
        if (act.kind == "walk" || act.kind == "run") {
            mhw_.move = {};
            mhw_.move.active = true;
            mhw_.move.conds = {{{a->params[0], a->params[3]}, {a->params[1], a->params[4]}}};
            if (MhwMoveDone(distance)) { mhw_.move.active = false; continue; }  // already there: the next action
            mhw_.move.t = 0;
            if (MhwTurnFirst(boss, def, angle)) return true;
            Play(boss, def, act.kind == "run" ? c.run : c.walk, Phase::Approach);
            return true;
        }
        if (act.kind == "wait") {  // IDLE / WAIT: MHW stands in its idle for a loop, then thinks again
            const auto* idle = Animation(def, c.idle);
            if (idle) game::RequestAnimation(boss, idle->request);
            phase_ = Phase::Recover; remaining_ = std::clamp(idle ? idle->duration : 1.f, .6f, 2.f);
            return true;
        }
        if (act.kind == "turn") {
            const bool big = std::abs(angle) > c.turnBig;
            Play(boss, def, angle < 0 ? (big ? c.turnLeft180 : c.turnLeft) : (big ? c.turnRight180 : c.turnRight), Phase::Turn);
            return true;
        }
    }
    // the pass issued nothing playable: MHW's idle for a moment (no sliding turn), then think again. Logged once per
    // stall (Tobi-Kadachi stood in its idle for a minute with no log line, owner test 2026-11-06)
    if (mhw_.lastLogged != -2) platform::log::Info("ai: {} mhw think issued nothing playable ({}) at {:.1f} m, {:.0f} deg",
                                                   def.id, mhw_.think.Where(), distance, angle * 180 / Pi);
    mhw_.lastLogged = -2;
    if (const auto* idle = Animation(def, c.idle)) game::RequestAnimation(boss, idle->request);
    phase_ = Phase::Recover; remaining_ = .4f;
    return true;
}

// Blocked on the ground: mhw::StuckWatch.
bool BossController::MhwStuck(const BossDef& def, const game::Vec3& at, float dt) {
    if (!mhw_.stuck) mhw_.stuck = std::make_shared<mhw::StuckWatch>();
    auto& w = *mhw_.stuck;
    if (flying_ || mhw_.move.t <= dt * 1.5f) { w.Restart(at); return false; }
    const auto out = mhw_.motor ? mhw_.motor->Sample().out : game::Vec3{};
    const bool stuck = w.Step(at, std::hypot(out.x, out.z), dt);
    if (stuck) platform::log::Info("ai: {} mhw move blocked: {:.1f} of {:.1f} m in {:.1f} s (clip {})", def.id, w.covered, w.asked, w.time, clip_);
    if (w.time >= 2) w.Restart(at);
    return stuck;
}

bool BossController::MhwIssue(uintptr_t boss, const BossDef& def, int action, const char* why) {
    const auto it = mhwCfg_->actions.find(action);
    if (it == mhwCfg_->actions.end() || !def.ai->attacks.contains(it->second.attack)) return false;
    const auto& act = it->second;
    platform::log::Info("ai: {} mhw {} {}", def.id, act.name, why);
    mhw_.move.active = false; mhw_.pending = -1; mhw_.action = action;
    queuedCombo_.clear(); attack_ = actionRoot_ = act.attack; mhw_.airAfter = act.air ? 1 : 0;
    return PlayAttack(boss, def, act.attack);
}

// Blocked on the ground: a flyer takes off, the others leap / shoot with something that reaches, or turn aside.
bool BossController::MhwUnstick(uintptr_t boss, const BossDef& def, float distance, float angle) {
    const auto& m = *mhwCfg_;
    if (flying_) return false;
    std::vector<int> reach;
    for (const auto& [id, act] : m.actions) {
        if (act.kind != "chain" || !def.ai->attacks.contains(act.attack)) continue;
        if (m.air && act.air && act.name == "TAKE_OFF") return MhwIssue(boss, def, id, "(blocked)");
        const bool wide = act.name.find("JUMP") != std::string::npos || act.name.find("LEAP") != std::string::npos ||
                          act.name.find("BREATH") != std::string::npos || act.name.find("SHOT") != std::string::npos || act.name.find("THROW") != std::string::npos;
        if (wide && !act.air && act.name.find("BACK") == std::string::npos && act.name.find("FLY") == std::string::npos &&
            def.ai->attacks.at(act.attack).max >= distance) reach.push_back(id);
    }
    if (!reach.empty() && std::abs(angle) < Pi / 3) return MhwIssue(boss, def, reach[size_t(Roll(int(reach.size())) - 1) % reach.size()], "(blocked)");
    const auto& c = *def.ai;
    const int turn = Roll(2) == 1 ? c.turnLeft : c.turnRight;
    return Animation(def, turn) && Play(boss, def, turn, Phase::Turn);
}

std::string BossController::QueueMhwActions(const BossDef& def, std::vector<std::string> names) {
    if (!def.ai || !def.ai->mhw) return {};
    const auto& acts = def.ai->mhw->actions;
    if (names.empty()) {
        static const std::map<std::string, std::vector<std::string>> tours{
            {"mhw.rathalos", {"TAKE_OFF", "GLIDE", "VERTICAL_KICK_FLY", "TAKE_OFF", "GLIDE", "LANDING"}},
            {"mhw.paolumu", {"TAKE_OFF", "GLIDE", "SMALL_AIR_SUCTION_FLY", "GLIDE", "LANDING"}},
            {"mhw.bazelgeuse", {"TAKE_OFF", "GLIDE", "GLIDING_DASH_FLY_START", "GLIDE", "LANDING", "KAMIKAZE_ATTACK_START"}},
            {"mhw.barioth", {"JUMP_TURN_ATTACK", "TAKE_OFF", "GLIDE", "TURN_ATTACK_FLY_TO_FLY", "GLIDE", "LANDING"}}};
        const auto it = tours.find(def.id);
        names = it != tours.end() ? it->second : std::vector<std::string>{"TAKE_OFF", "GLIDE", "LANDING"};
    }
    std::string done;
    mhw_.script.clear();
    for (const auto& n : names) {
        int id = n == "GLIDE" ? -1 : -2;
        for (const auto& [k, act] : acts) if (id == -2 && act.name == n && act.kind == "chain") id = k;
        if (id == -2) { done += " (no " + n + ")"; continue; }
        mhw_.script.push_back(id); done += " " + n;
    }
    mhw_.move.active = false; mhw_.pending = -1;
    return done;
}

// Steered moves (AiConfig::turnAccel) run in curves MHW's own width: a target behind gets MHW's turn clip first, or a fast
// glide would circle it forever.
bool BossController::MhwTurnFirst(uintptr_t boss, const BossDef& def, float angle) {
    const auto& c = *def.ai;
    if (c.turnAccel <= 0 || mhw_.move.turns >= 3) return false;
    if (mhw_.move.away) angle = Wrap(angle + Pi);
    if (std::abs(angle) < 70 * Pi / 180) return false;
    const bool big = std::abs(angle) > c.turnBig;
    const int clip = angle < 0 ? (big ? c.turnLeft180 : c.turnLeft) : (big ? c.turnRight180 : c.turnRight);
    if (clip == c.idle || !Animation(def, clip)) return false;
    ++mhw_.move.turns;
    steer_ = 0;
    return Play(boss, def, clip, Phase::Turn);
}

std::string BossController::MhwStatus() const {
    if (!mhwCfg_) return {};
    std::string parts;
    for (size_t i = 0; i < mhwCfg_->parts.size() && i < mhw_.broken.size(); ++i)
        if (mhw_.broken[i]) parts += (parts.empty() ? "" : ",") + mhwCfg_->parts[i].name;
    return std::format("ctx {} {}{} stamina {:.0f}{} anger {:.0f}{} broken [{}] r0 {} r1 {}", mhw_.think.Context(), flying_ ? "flying" : "ground",
                       mhw_.ragePhase ? std::string(" enraged (phase 2)") : mhw_.rageLeft > 0 ? std::format(" enraged {:.0f}s", mhw_.rageLeft) : std::string(), mhw_.stamina,
                       mhw_.tiredLeft > 0 ? std::format(" tired {:.0f}s", mhw_.tiredLeft) : std::string(), mhw_.anger,
                       mhw_.reacting ? " reacting" : "", parts, mhw_.think.Register(0), mhw_.think.Register(1));
}
}
