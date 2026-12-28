#include "lab/boss_ai.hpp"
#include "lab/ror2_ai.hpp"
#include "lab/vh_ai.hpp"
#include "lab/hd2_ai.hpp"
#include "lab/mc_ai.hpp"
#include "lab/tung_ai.hpp"
#include "lab/granny_ai.hpp"
#include "game/chr.hpp"
#include "game/layout.hpp"
#include "platform/log.hpp"
#include <filesystem>
#include <algorithm>
#include <cmath>
#include <iostream>
#include <fstream>
#include <set>
#include <map>
#include <functional>
#include <nlohmann/json.hpp>
#include <optional>
#include <string>
#include "lab/registry.hpp"
#include "lab/mc_fx.hpp"
#include "game/camera.hpp"
#include "lab/vfx.hpp"
#include <stdexcept>

namespace {
nbl::game::AnimState current{0, 0, 1};
int health = 10000, allyHp = 1000;
std::vector<int> requests;
std::optional<nbl::game::Vec3> moved;
bool impactHostAttached = false;
uintptr_t impactSource = 0;
std::vector<nbl::lab::mc_fx::Impact> pendingImpacts;
// --mhw-sim: a moving hunter, a frame clock and the requested clip playing (other tests keep the fixed mocks)
bool simMode = false, simQuiet = false;
bool spatialMode = false;
size_t yawWrites = 0, positionWrites = 0;
nbl::game::Vec3 simBoss{0, 0, 3}, simPlayer{};
float simYaw = 0;
bool rateField = true;   // the playback-rate field accepts writes
bool rateWorks = true;   // and the clip clock follows it
float rateValue = 1;
std::map<int, std::pair<int, float>> simRequests;  // request id -> (animation id, duration)
void Check(bool condition, const char* reason) { if (!condition) throw std::runtime_error(reason); }
nbl::lab::BossDef Definition() {
    using namespace nbl::lab;
    BossDef d; d.id = "test";
    auto ai = std::make_shared<AiConfig>();
    ai->death = 2200; ai->walk = ai->run = 500;
    ai->turnLeft = ai->turnRight = ai->turnLeft180 = ai->turnRight180 = 600;
    AiAttack attack; attack.animation = 3000; attack.max = 10;
    ai->attacks.emplace(3000, attack);
    ai->bands.push_back({0, {{3000, 100}}});
    ai->reactions = {2004}; ai->criticalReactions = {1500, 2510, 2250};
    ai->stagger = AiStagger{100, 3, {2004}};
    d.ai = ai;
    for (int id : {0, 500, 600, 3000, 2004, 2200, 1500, 2510, 2250}) {
        AnimDef a; a.id = a.request = id; a.duration = id == 2004 ? 2.5f : 1.f;
        d.animations.push_back(a);
    }
    return d;
}
void Tick(nbl::lab::BossController& c, const nbl::lab::BossDef& d, bool paused = false) { c.Tick(.1f, 1, 2, d, paused); }
void Complete(nbl::lab::BossController& c, const nbl::lab::BossDef& d, bool paused = false) {
    for (int i = 0; i <= 25; ++i) { current = {2004, i * .1f, 2.5f}; Tick(c, d, paused); }
}
}
namespace nbl::platform::log { void Write(std::string_view, std::string_view message) { if (simMode && !simQuiet) std::cout << message << '\n'; } }
namespace nbl::lab::vfx { void Spawn(const Event&, uintptr_t, uintptr_t) {} }
namespace nbl::lab::audio { void PlaySample(const std::string&, float, float, float) {} }
namespace nbl::lab::mc_fx { void Soft(const std::string&, const game::Vec3&, const game::Vec3&, const SoftLook&) {} void Poof(const game::Vec3&, float, float) {} void Explosion(const game::Vec3&, float) {} void Teleport(const game::Vec3&, const game::Vec3&, float, float) {}
                                 void Emit(const std::string&, const game::Vec3&, const game::Vec3&) {} void Arrow(const game::Vec3&, const game::Vec3&, float, uintptr_t, const std::string&, float, float) {}
                                 std::vector<Impact> TakeImpacts(uintptr_t) { auto out = pendingImpacts; pendingImpacts.clear(); return out; }
                                 void Fangs(const game::Vec3&, float, int, uintptr_t) {}
                                 void Cloud(const game::Vec3&, float, float, int, const std::string&, uintptr_t, const std::string&) {}
                                 void Beam(const game::Vec3&, const game::Vec3&, float, uint32_t) {}
                                 void EmitSized(const std::string&, const game::Vec3&, const game::Vec3&, float, float, float, float, float, int, float) {}
                                 void Area(const game::Vec3&, float, float, float, float, float, float, uintptr_t, const std::string&) {}
                                 void Ballistic(const game::Vec3&, const game::Vec3&, float, float, float, float, float, const std::string&, float, uintptr_t, const std::string&) {}
                                 void Hurting(const game::Vec3&, const game::Vec3&, float, float, float, const std::string&, uintptr_t, const std::string&) {}
                                 void EmitColored(const std::string&, const game::Vec3&, const game::Vec3&, float, float, float) {} }
namespace nbl::lab::mc_host { bool Attached(const std::string&) { return impactHostAttached; } void Strike(const std::string&, const game::Vec3&, const game::Vec3&, uintptr_t source, float) { impactSource = source; } }
namespace nbl::lab::mc_path { bool Find(const game::Vec3&, const game::Vec3&, int, std::vector<game::Vec3>&) { return false; }
std::optional<game::Vec3> Ground(const game::Vec3& at, float) { return spatialMode ? std::optional<game::Vec3>(at) : std::nullopt; } }
namespace nbl::game {
uint32_t debugFlags = 0;
bool SetDebugFlags(uintptr_t, uint32_t set, uint32_t clear) { debugFlags = (debugFlags | set) & ~clear; return true; }
Layout& L() { static Layout layout; return layout; }
bool simDown = false;  // --mhw-flight with MHW_FAIR: the hunter was thrown to the ground
std::optional<AnimState> CurrentAnimation(uintptr_t chr) { return simDown && chr == 2 ? AnimState{5400, 0, 4.1f} : current; }
std::optional<std::array<int32_t, 2>> Hp(uintptr_t chr) { return std::array<int32_t, 2>{chr == 1 ? health : chr == 3 ? allyHp : 1000, 10000}; }
std::optional<Vec3> Position(uintptr_t chr) { return simMode || spatialMode ? (chr == 1 ? simBoss : simPlayer) : chr == 1 ? Vec3{0, 0, 3} : Vec3{}; }
std::optional<float> Yaw(uintptr_t) { return simMode || spatialMode ? simYaw : 0.f; }
bool SetYaw(uintptr_t, float yaw) { ++yawWrites; if (simMode || spatialMode) simYaw = yaw; return true; }
bool SetPosition(uintptr_t, const Vec3& p) { ++positionWrites; moved = p; return true; }
bool SetHp(uintptr_t chr, int32_t hp) { (chr == 3 ? allyHp : health) = hp; return true; }
bool RequestAnimation(uintptr_t, int32_t id) {
    requests.push_back(id);
    if (simMode) {
        const auto it = simRequests.find(id);
        if (it == simRequests.end()) return false;
        current = {it->second.first, 0, it->second.second};
    }
    return true;
}
std::optional<bool> HasSpEffect(uintptr_t, int32_t) { return false; }
bool ApplySpEffect(uintptr_t, int32_t) { return true; }
bool RemoveSpEffect(uintptr_t, int32_t) { return true; }
bool SetAnimationSpeed(uintptr_t, float speed, float expected) {
    if (!rateField || (std::abs(rateValue - expected) > 1e-4f && std::abs(rateValue - 1) > 1e-4f)) return false;
    rateValue = speed; return true;
}
std::optional<Camera> MainCamera(const Vec3*) { return std::nullopt; }
}
// --registry <bosses dir>: load every boss definition through the DLL's own registry/AI loader (phases, companions)
// and fail on any loader error, controller-BLOCKED entry or unresolved companion. Offline game-free integration check.
int Registry(const char* dir, const char* exportPath = nullptr) {
    std::vector<std::string> errors;
    const auto bosses = nbl::lab::LoadBosses(std::filesystem::path(dir).wstring(), &errors);
    for (auto def : bosses) if (def.id == "valheim.greydwarf_shaman" && def.valheim) {
        using namespace nbl::lab;
        auto cfg = std::make_shared<VhConfig>(*def.valheim);
        std::erase_if(cfg->attacks, [](const auto& a) { return !a.heal; });
        def.valheim = cfg;
        spatialMode = true;
        for (float range : {6.f, 3.f}) {
            VhController caster, ally;
            simBoss = {0, 0, range};
            health = 10000;
            allyHp = 1000;
            // the caster picks its moment at random (10 s were too short in one run of four): in reach it gets a minute,
            // then one more second to show that the heal stops at its amount
            int healedFor = 0;
            for (int i = 0; i < (range < 4 ? 600 : 100) && healedFor < 10; ++i) {
                if (allyHp >= 1090) ++healedFor;
                ally.Tick(.1f, 3, 2, def, true);
                caster.Tick(.1f, 1, 2, def, false, {{3, &ally}});
            }
            if (allyHp != (range < 4 ? 1090 : 1000) || health != 10000)
                errors.push_back("Shaman ally heal at " + std::to_string(range) + " m: HP " + std::to_string(allyHp));
        }
        spatialMode = false;
        simBoss = {0, 0, 3};
    }
    // combos and the weighted choice (Lords of the Fallen imports) on a stand-in melee body: the opener always flows into
    // the finisher at its cut time, the finisher never comes on its own, a curve of 0 at this distance is never drawn
    for (auto def : bosses) if (def.id == "valheim.troll" && def.valheim) {
        using namespace nbl::lab;
        auto cfg = std::make_shared<VhConfig>(*def.valheim);
        VhConfig::Attack base;
        for (const auto& a : cfg->attacks) if (!a.projectile && !a.none && !a.heal && !a.spawner) { base = a; break; }
        const bool melee = base.anim >= 0;
        base.range = 6; base.rangeMin = 0; base.interval = .5f; base.maxAngle = 180; base.prioritized = base.invertAngle = base.prioritizedIfAngle = false;
        base.maxHealth = 1; base.minHealth = 0;
        auto opener = base, finisher = base, far = base;
        opener.name = "opener"; opener.weights = {{0, 1}}; opener.comboAt = .3f; opener.followUps = {{"finisher", 1, 1, 6}};
        finisher.name = "finisher"; finisher.comboOnly = true; finisher.weights = {{0, 100}};
        far.name = "far"; far.weights = {{8, 0}, {10, 50}};
        cfg->attacks = {opener, finisher, far};
        def.valheim = cfg;
        spatialMode = true;
        simBoss = {0, 0, 3};
        health = 10000;
        VhController ai;
        int openers = 0, finishers = 0, fars = 0, wrong = 0; std::string last;
        for (int i = 0; i < 1200; ++i) {
            ai.Tick(.05f, 1, 2, def, false);
            const std::string now = ai.CurrentAttack();
            if (now != last && !now.empty()) {
                if (now == "opener") ++openers;
                if (now == "finisher") { ++finishers; if (last != "opener") ++wrong; }
                if (now == "far") ++fars;
            }
            last = now;
        }
        if (!melee || openers < 3 || wrong || fars || std::abs(openers - finishers) > 1)
            errors.push_back("Combo test: " + std::to_string(openers) + " openers, " + std::to_string(finishers) + " finishers (" + std::to_string(wrong) + " alone), " + std::to_string(fars) + " far attacks");
        // the player inside a big body (closer than the player's own radius) is still attacked
        base.name = "plain"; cfg->attacks = {base};   // a plain range: distance weights are chosen on another path
        simBoss = {0, 0, .33f};
        VhController under; int hits = 0; last.clear();
        for (int i = 0; i < 400; ++i) {
            under.Tick(.05f, 1, 2, def, false);
            const std::string now = under.CurrentAttack();
            if (now != last && !now.empty()) ++hits;
            last = now;
            simBoss = {0, 0, .33f};
        }
        if (hits < 3) errors.push_back("Player inside the body: " + std::to_string(hits) + " attacks in 20 s");
        spatialMode = false;
        simBoss = {0, 0, 3};
    }
    // turning by clips and pacing (Lords of the Fallen imports): a target behind is turned to by the turning clip without a jump, near a
    // target whose attacks recharge the creature circles or steps back instead of standing, and it always ends up facing the target
    for (const auto& def : bosses) if (def.valheim && def.valheim->moves.on) {
        using namespace nbl::lab;
        const auto& m = def.valheim->moves;
        spatialMode = true; health = 10000; simPlayer = {}; simBoss = {0, 0, 4}; simYaw = 3.1f;   // faces away
        VhController ai; requests.clear();
        float biggest = 0, off = 0; int turned = 0, side = 0, attacks = 0, longest = 0, same = 0, quiet = 0, moves = 0; std::string last; float before = simYaw;
        for (int i = 0; i < 1800; ++i) {
            const size_t n = requests.size();
            ai.Tick(1 / 30.f, 1, 2, def, false);
            biggest = std::max(biggest, std::fabs(std::remainder(simYaw - before, 6.2831853f))); before = simYaw;
            for (size_t k = n; k < requests.size(); ++k) { int id = requests[k]; for (const auto& d : def.animations) if (d.request == id) { id = d.id; break; } turned += id == m.turnLeft || id == m.turnRight; side += id == m.left || id == m.right || id == m.back; }
            const std::string now = ai.CurrentAttack();
            attacks += !now.empty() && now != last; last = now;
            const float facing = std::fabs(std::remainder(std::atan2(simBoss.x, simBoss.z) - simYaw, 6.2831853f));
            if (now.empty() && facing > 1.2f) { ++same; longest = std::max(longest, same); } else same = 0;
            off = facing;
            if (++quiet > 240 && now.empty()) { quiet = 0; const float a = simYaw + ((moves++ & 1) ? 1.75f : -1.75f); simBoss = {4 * std::sin(a), 0, 4 * std::cos(a)}; }   // the player gets to its side
        }
        std::cout << def.id << ": " << turned << " turns, " << side << " paces, " << attacks << " attacks, biggest step " << biggest * 57.3f << " deg, turned away at most " << longest / 30.f << " s, off " << off * 57.3f << "\n";
        if ((m.turnLeft >= 0 && !turned) || attacks < 5 || biggest > .5f || longest > 150) errors.push_back(def.id + ": turning / pacing test failed");
        // a big hit from the front, behind and both sides: the stagger clip throws it away from the hit and it does not snap round
        if (!m.staggers.empty() && m.light > 0) for (int k = 0; k < 4; ++k) {
            VhController hurt; requests.clear(); health = 10000; simPlayer = {}; simYaw = .4f;
            const float at = simYaw + float(k) * 1.5707963f; simBoss = {4 * std::sin(at), 0, 4 * std::cos(at)};
            hurt.Tick(1 / 30.f, 1, 2, def, false);
            const size_t n = requests.size(); const float yaw = simYaw; health = 7000;
            hurt.Tick(1 / 30.f, 1, 2, def, false);
            const VhConfig::Moves::Stagger* got = nullptr;
            for (size_t r = n; r < requests.size(); ++r) for (const auto& d : def.animations) if (d.request == requests[r])
                for (const auto& s : m.staggers) if (s.clip == d.id) got = &s;
            if (!got) { errors.push_back(def.id + ": no stagger from side " + std::to_string(k)); continue; }
            const float wx = got->x * std::cos(yaw) + got->z * std::sin(yaw), wz = -got->x * std::sin(yaw) + got->z * std::cos(yaw);   // the throw in the world
            const float away = wx * std::sin(at) + wz * std::cos(at);
            if ((m.staggers.size() == 4 && away < .7f) || std::fabs(std::remainder(simYaw - yaw, 6.2831853f)) > .3f)
                errors.push_back(def.id + ": stagger from side " + std::to_string(k) + " goes " + std::to_string(away) + ", turned " + std::to_string(simYaw - yaw));
        }
        health = 10000;
        spatialMode = false; simBoss = {0, 0, 3}; simYaw = 0;
    }
    int spawnable = 0, phased = 0, companions = 0;
    nlohmann::json eligibility=nlohmann::json::object();
    for (const auto& b : bosses) {
        const bool combat=b.ai ? !b.ai->attacks.empty() && !b.ai->bands.empty() :
                          b.ror2 ? !b.ror2->drivers.empty() && !b.ror2->skills.empty() :
                          b.valheim ? !b.valheim->attacks.empty() : b.minecraft ? true :
                          b.tung ? b.tung->idle >= 0 && b.tung->chase >= 0 && b.tung->jumpscare >= 0 :
                          b.granny ? b.granny->idle >= 0 && b.granny->hit >= 0 :
                          b.hd2 ? b.hd2->idle >= 0 : b.nativeAi && b.npcParam > 0 && b.thinkParam > 0;
        std::set<std::string> dependencies;
        for(const auto& c:b.companions)dependencies.insert(c.id);
        if(!b.successorId.empty())dependencies.insert(b.successorId);
        for(const auto& h:b.effectHelpers)dependencies.insert(h.id);
        std::function<void(const nbl::lab::AiConfig&)> aiDependencies=[&](const auto& ai) {
            for(const auto& [_,attack]:ai.attacks)
                for(const auto& effect:attack.effects)if(effect.kind=="summon") {
                    if(!effect.id.empty()) dependencies.insert(effect.id);
                    dependencies.insert(effect.ids.begin(),effect.ids.end());
                }
            for(const auto& phase:ai.phases) {
                for(const auto& [id,count]:phase.summons)dependencies.insert(id);
                if(phase.ai)aiDependencies(*phase.ai);
            }
        };
        if(b.ai)aiDependencies(*b.ai);
        if(b.ror2)for(const auto& skill:b.ror2->skills)for(const auto& step:skill.steps)
            for(const auto& effect:step.effects)if(effect.kind=="summon")dependencies.insert(effect.id);
        if(b.valheim)for(const auto& attack:b.valheim->attacks)if(attack.spawn)
            dependencies.insert(attack.spawn->ids.begin(),attack.spawn->ids.end());
        if(b.minecraft && b.minecraft->game.contains("summons"))
            for(const auto& id:b.minecraft->game["summons"])if(id.is_string())dependencies.insert(id.get<std::string>());
        std::set<std::string> reinforcements;
        if (b.hd2) {
            const auto empty = nlohmann::json::object();
            const auto& game = b.hd2->game;
            for (const auto& group : {game.value("flare", empty).value("summons", empty),
                                      game.value("carrier", empty), game.value("factory", empty)}) {
                for (const auto& id : group.value("ids", std::vector<std::string>{})) reinforcements.insert(id);
            }
        }
        eligibility[b.id]={{"spawnable",b.playable()},{"controller_loaded",combat},
                           {"independent_combat",combat && b.encounterRole=="combat" && (!b.minecraft || b.minecraft->Num("follow_range",32)>0)},
                           {"model",b.model},{"npc",b.npcParam},{"think",b.thinkParam},{"dependencies",dependencies},
                           {"native_assets",b.nativeAssets}};
        if (!reinforcements.empty()) eligibility[b.id]["reinforcements"] = reinforcements;
        if (b.status == "BLOCKED") errors.push_back(b.id + " BLOCKED: " + b.notes);
        if (b.playable()) ++spawnable;
        if (b.ai && !b.ai->phases.empty()) ++phased;
        if (!b.successorId.empty() && std::none_of(bosses.begin(), bosses.end(), [&](const auto& x) { return x.id == b.successorId && !x.model.empty() && x.npcParam > 0; }))
            errors.push_back(b.id + ": successor " + b.successorId + " missing or without a model / NPC row");
        for (const auto& h : b.effectHelpers)
            if (std::none_of(bosses.begin(), bosses.end(), [&](const auto& x) { return x.id == h.id && x.playable(); }))
                errors.push_back(b.id + ": effect helper " + h.id + " missing or not spawnable");
        for (const auto& c : b.companions) {
            ++companions;
            if (std::none_of(bosses.begin(), bosses.end(), [&](const auto& x) { return x.id == c.id && (x.ai || x.ror2 || x.minecraft || x.valheim || x.tung || x.granny || x.nativeAi); }))
                errors.push_back(b.id + ": companion " + c.id + " missing or without controller");
        }
    }
    for (const auto& e : errors) std::cerr << "registry: " << e << '\n';
    std::cout << bosses.size() << " definitions, " << spawnable << " spawnable, " << phased << " multi-phase, "
              << companions << " companions\n";
    if(exportPath) { std::ofstream output(exportPath); output << eligibility.dump(1); }
    return errors.empty() ? 0 : 1;
}

// MHW chains: an angle variant plays its own side's follow-ups; a charge that stops moving plays its wall follow-ups
void MhwChainChecks() {
    using namespace nbl::lab;
    auto d = Definition();
    auto ai = std::make_shared<AiConfig>(*d.ai); d.ai = ai;
    ai->stagger.reset(); ai->clipTurns = true;
    for (int id : {3001, 3002, 3003, 3004}) {
        AnimDef a; a.id = a.request = id; a.duration = 1; d.animations.push_back(a);
        AiAttack f; f.animation = id; f.max = 99; ai->attacks.emplace(id, f);
    }
    auto& root = ai->attacks.at(3000); root.max = 99;
    root.variants = {{3000, 0.f, std::nullopt}, {3001, -1.57f, std::vector<int>{3003}}, {3001, 1.57f, std::vector<int>{3003}}};
    root.comboBranches = {{100, {3002}, false}};
    spatialMode = true; simBoss = {0, 0, 0}; simYaw = 0; health = 10000;
    for (const auto& [target, opener, follow] : {std::tuple{nbl::game::Vec3{0, 0, -4}, 3000, 3002}, std::tuple{nbl::game::Vec3{4, 0, .1f}, 3001, 3003}}) {
        ai->bands = {{0, {{3000, 100}}}}; ai->turnThreshold = 3; ai->turnBig = 3.1f;
        simPlayer = target; simYaw = 0;
        BossController c; c.ResetAll(); requests.clear(); current = {0, 0, 1}; Tick(c, d);
        Check(!requests.empty() && requests.back() == opener, "angle variant opener not picked");
        current = {opener, .5f, 1}; Tick(c, d);
        current = {opener, .98f, 1}; Tick(c, d);
        Check(requests.back() == follow, "angle variant did not play its own side's follow-up");
    }
    root.variants.clear(); root.wallClips = {3004}; simPlayer = {0, 0, -4}; simYaw = 0;
    for (const bool blocked : {false, true}) {
        d.animations[3].duration = 5; simBoss = {0, 0, 0};
        BossController c; c.ResetAll(); requests.clear(); current = {0, 0, 1}; Tick(c, d);
        for (int i = 1; i <= 12; ++i) { current = {3000, i * .1f, 5}; if (!blocked || i < 4) simBoss.z -= 1; simPlayer.z = simBoss.z - 4; Tick(c, d); }
        Check((requests.back() == 3004) == blocked, blocked ? "charge into a wall kept running" : "a moving charge was taken for a wall hit");
    }
    spatialMode = false; simBoss = {0, 0, 3};
}

// Playback rate (BossController::MhwRate): applied while enraged, proven by the clip clock, switched off when the field
// refuses the write or the clock ignores it.
void MhwRateChecks() {
    using namespace nbl::lab;
    auto d = Definition();
    auto ai = std::make_shared<AiConfig>(*d.ai);
    auto m = std::make_shared<MhwConfig>();
    m->rages = true; m->ragePhaseHp = .7f; m->rageSpeed = 1.2f; m->hpBase = 10000;
    ai->mhw = m; ai->clipTurns = true; ai->stagger.reset(); d.ai = ai;
    d.animations[0].duration = 60;
    const auto run = [&](bool field, bool works) {
        rateField = field; rateWorks = works; rateValue = 1; health = 10000; current = {0, 0, 60};
        BossController c; c.ResetAll();
        const auto step = [&](int n) {
            for (int i = 0; i < n; ++i) { c.Tick(1.f / 30, 1, 2, d, false); current.id = 0; current.length = 60; current.time += (rateWorks ? rateValue : 1.f) / 30; }
        };
        step(5);
        Check(rateValue == 1, "a calm monster changed its playback rate");
        health = 6000; step(10);
        const float raged = rateValue;
        step(120);
        const float later = rateValue;
        health = 0; step(3);
        Check(rateValue == 1, "a dead monster kept its playback rate");
        return std::pair{raged, later};
    };
    Check(run(true, true) == std::pair{1.2f, 1.2f}, "rage did not speed the monster up");
    Check(run(true, false) == std::pair{1.2f, 1.f}, "a playback rate without effect stayed on");
    Check(run(false, true) == std::pair{1.f, 1.f}, "a refused playback rate was written");
    rateField = rateWorks = true; rateValue = 1; health = 10000;
}

// --mhw-sim <bosses dir> <boss id> <seconds>: an MHW think-mode monster fights a hunter circling at 4-24 m that deals
// steady damage; a Nightreign poise break is injected at 90 s. Prints the controller's "ai:" log (offline check).
// meleeDps > 0: the hunter stays 1.5 m from the centre instead and deals that many % of the HP per second, a hit every 0.2 s
// (Dual Blades); HP refills at 35 %. Prints the share of time spent in hit reactions.
int MhwSim(const char* dir, const char* id, float seconds, float meleeDps = 0) {
    std::vector<std::string> errors;
    const auto bosses = nbl::lab::LoadBosses(std::filesystem::path(dir).wstring(), &errors);
    const auto def = std::find_if(bosses.begin(), bosses.end(), [&](const auto& b) { return b.id == id; });
    if (def == bosses.end() || !def->ai || !def->ai->mhw) { std::cerr << "no MHW think-mode boss " << id << '\n'; return 2; }
    simMode = true;
    for (const auto& a : def->animations) if (a.request >= 0) simRequests[a.request] = {a.id, a.duration};
    nbl::lab::BossController c;
    c.ResetAll();
    health = 10000;
    current = {def->ai->idle, 0, 1};
    const float dt = 1.f / 30;
    float locked = 0;
    for (float t = 0; t < seconds; t += dt) {
        const float r = meleeDps > 0 ? 1.5f : 14 + 10 * std::sin(t * .21f), a = t * .35f;
        simPlayer = {simBoss.x + r * std::cos(a), 0, simBoss.z + r * std::sin(a)};
        if (meleeDps > 0) {
            if (int(t / dt) % 6 == 0) health -= int(meleeDps * 20);
            if (health < 3500) health = 10000;
            const auto action = std::find_if(def->ai->mhw->reactions.begin(), def->ai->mhw->reactions.end(), [&](const auto& x) {
                const auto& act = def->ai->mhw->actions.at(x.second);
                std::vector<int> ids{act.attack};
                for (const auto& b : def->ai->attacks.at(act.attack).comboBranches) ids.insert(ids.end(), b.clips.begin(), b.clips.end());
                return std::any_of(ids.begin(), ids.end(), [&](int k) { return def->ai->attacks.contains(k) && def->ai->attacks.at(k).animation == current.id; });
            });
            locked += action != def->ai->mhw->reactions.end() ? dt : 0;
        } else if (int(t / dt) % 15 == 0 && health > 1500) health -= 25;  // 50 damage / s
        if (meleeDps <= 0 && std::abs(t - 90) < dt / 2) { std::cout << "sim: poise break\n"; current = {def->ai->mhw->toppleClip, 0, 2}; }
        c.Tick(dt, 1, 2, *def, false);
        current.time = std::min(current.time + dt * (rateWorks ? rateValue : 1.f), current.length);
    }
    if (meleeDps > 0) std::cout << "sim: in hit reactions " << int(100 * locked / seconds) << " % of the time\n";
    return 0;
}

// --mhw-flight <bosses dir> <boss id> <seconds> <tracks.json> before|after [frames.csv]: the monster on a simulated Havok proxy (its clips'
// root motion and body heights from tools/mhw/mhw_flight_tracks.py) over waves, a slope, ledges and a rock wall, against a hunter
// who runs around in the world. before = root motion and position writes only, after = the body motor. Prints one JSON line.
namespace flightsim {
struct Track { float step = .033f; std::vector<float> x, z, y; };
std::map<int, Track> tracks;
std::shared_ptr<nbl::lab::mhw::FlightMotor> motor;
bool warped = false;
float Sample(const std::vector<float>& v, float u) {
    if (v.empty()) return 0;
    const float c = std::clamp(u, 0.f, float(v.size() - 1));
    const size_t i = std::min(size_t(c), v.size() - 1), j = std::min(i + 1, v.size() - 1);
    return v[i] + (v[j] - v[i]) * (c - float(i));
}
float Ground(float x, float z) {
    static const bool flat = std::getenv("MHW_FAIR") != nullptr;  // tools/mhw/mhw_fight.py: level ground, a hunter who deals no damage
    if (flat) return 0;
    float h = 1.2f * std::sin(x / 9) * std::cos(z / 11) + .35f * std::sin(x / 2.3f + z / 3.1f);
    h += std::clamp((x - 25) * .35f, 0.f, 9.f);                                      // a 19 degree slope up to a plateau
    if (z > 22) h -= 4;                                                              // a 4 m drop
    if (std::abs(x + 18) < 1.5f && std::abs(z) < 25) h += 3;                         // a rock wall
    return h;
}
bool Install(std::string&) { return true; }
void Attach(uintptr_t, const std::shared_ptr<nbl::lab::mhw::FlightMotor>& m) { motor = m; }
std::optional<float> Probe(float x, float top, float z, float drop) {  // seen about two times in three, like the depth probe
    static std::mt19937 rng{7};
    const float g = Ground(x, z);
    return rng() % 3 && g <= top && g >= top - drop ? std::optional(g) : std::nullopt;
}
float Pct(std::vector<float> v, float p) { if (v.empty()) return 0; std::sort(v.begin(), v.end()); return v[size_t(p * float(v.size() - 1))]; }
}
int MhwFlightSim(const char* dir, const char* id, float seconds, const char* trackFile, bool after, const char* csv) {
    namespace fs = flightsim;
    std::vector<std::string> errors;
    const auto bosses = nbl::lab::LoadBosses(std::filesystem::path(dir).wstring(), &errors);
    const auto def = std::find_if(bosses.begin(), bosses.end(), [&](const auto& b) { return b.id == id; });
    if (def == bosses.end() || !def->ai || !def->ai->mhw) { std::cerr << "no MHW think-mode boss " << id << '\n'; return 2; }
    std::ifstream in(trackFile);
    const auto trackJson = nlohmann::json::parse(in);
    for (const auto& [k, v] : trackJson.items()) fs::tracks[std::stoi(k)] = {v.at("step"), v.at("x"), v.at("z"), v.at("y")};
    simMode = true; simQuiet = !csv;
    for (const auto& a : def->animations) if (a.request >= 0) simRequests[a.request] = {a.id, a.duration};
    if (after) nbl::lab::SetMhwFlightHooks({&fs::Install, &fs::Attach, &fs::Probe});
    nbl::lab::BossController c; c.ResetAll();
    health = std::getenv("MHW_HP") ? std::atoi(std::getenv("MHW_HP")) * 100 : 10000; current = {def->ai->idle, 0, 1}; simBoss = {0, fs::Ground(0, 0), 12};
    std::ofstream out; if (csv) { out.open(csv); out << "t,flying,clip,clip_t,x,y,z,ground,body,speed,yaw,dist\n"; }
    const float dt = 1.f / 60;
    float fall = 0, body = 0, blend = 0, from = 0, lastVy = 0, lastSpeed = 0, lastYaw = simYaw, lastYr = 0, air = 0, hung = 0, slide = 0, blockedT = 0, flightT = 0;
    int clip = -1, flights = 0, frames = 0; bool wasFlying = false; float landT = -1, landErr = 0;
    std::vector<float> vyStep, spStep, speed, yr, ya, vys, dist, flightS; int missing = 0;
    const bool tour = std::getenv("MHW_TOUR") != nullptr, pinned = std::getenv("MHW_PIN") != nullptr;  // the lab's flight tour / a body that cannot walk
    if (tour) std::cout << "tour:" << c.QueueMhwActions(*def, {}) << '\n';
    for (float t = 0; t < seconds; t += dt) {
        // the hunter runs at up to 5.5 m/s around a point 9 m wide that wanders through the arena
        simPlayer.x = 22 * std::sin(t * .05f) + 9 * std::cos(t * .55f); simPlayer.z = 18 * std::sin(t * .037f) + 9 * std::sin(t * .55f);
        if (std::getenv("MHW_FAIR")) {  // the recorded hunter: hit most of the time, runs a second or two about a quarter of it
            static nbl::game::Vec3 at{0, 0, 0}; static float until = 0, vx2 = 0, vz2 = 0; static std::mt19937 walk{11};
            if (t >= until) {
                const bool go = walk() % 4 == 0; const float h = float(walk() % 628) / 100, sp2 = go ? 4.5f : 0;
                until = t + .8f + float(walk() % 160) / 100; vx2 = sp2 * std::cos(h); vz2 = sp2 * std::sin(h);
            }
            // thrown down by about every other attack that ends close to him, up again after 2.5 s
            static int seen = -1; static float downT = 0; static std::mt19937 luck{5};
            downT -= dt;
            if (current.id != seen) seen = current.id;
            else if (current.id != def->ai->idle && current.id != def->ai->walk && current.id != def->ai->run && current.time > current.length * .5f && current.time - dt <= current.length * .5f &&
                     std::hypot(simBoss.x - at.x, simBoss.z - at.z) < 7 && luck() % 100 < 45) downT = 2.5f;
            nbl::game::simDown = downT > 0;
            if (nbl::game::simDown) vx2 = vz2 = 0;
            at.x += vx2 * dt; at.z += vz2 * dt; simPlayer = at;
        }
        simPlayer.y = fs::Ground(simPlayer.x, simPlayer.z);
        if (++frames % 30 == 0 && !std::getenv("MHW_FAIR")) health = health > 4000 ? health - 12 : 9000;
        moved.reset();
        c.Tick(dt, 1, 2, *def, false);
        if (moved) { simBoss.x = moved->x; simBoss.z = moved->z; }
        const float rate = rateWorks ? rateValue : 1.f, t0 = current.time, t1 = std::min(t0 + dt * rate, current.length);
        current.time = t1;
        const auto tr = fs::tracks.find(current.id);
        if (tr == fs::tracks.end()) ++missing;
        float vx = 0, vz = 0, by = 0;
        if (tr != fs::tracks.end()) {
            const auto& k = tr->second;
            const float lx = (fs::Sample(k.x, t1 / k.step) - fs::Sample(k.x, t0 / k.step)) / dt, lz = (fs::Sample(k.z, t1 / k.step) - fs::Sample(k.z, t0 / k.step)) / dt;
            vx = lx * std::cos(simYaw) + lz * std::sin(simYaw); vz = -lx * std::sin(simYaw) + lz * std::cos(simYaw);
            by = fs::Sample(k.y, t1 / k.step);
        }
        const float g0 = fs::Ground(simBoss.x, simBoss.z);
        const bool grounded = simBoss.y <= g0 + .02f;
        fall = grounded ? -.16f : fall - 9.8f * dt;
        nbl::game::Vec3 v{vx, fall, vz};
        if (after && fs::motor) v = fs::motor->Step(v, simBoss, dt);
        const float nx = simBoss.x + v.x * dt, nz = simBoss.z + v.z * dt, g1 = fs::Ground(nx, nz);
        const bool wall = g1 > simBoss.y + v.y * dt + .5f || (pinned && c.MhwStatus().find(" flying") == std::string::npos);
        const bool body2 = std::hypot(nx - simPlayer.x, nz - simPlayer.z) < 2.9f && std::hypot(nx - simPlayer.x, nz - simPlayer.z) < std::hypot(simBoss.x - simPlayer.x, simBoss.z - simPlayer.z);
        const auto old = simBoss;
        if (!wall && !body2) { simBoss.x = nx; simBoss.z = nz; }
        const float g = fs::Ground(simBoss.x, simBoss.z);
        simBoss.y = std::max(g, simBoss.y + v.y * dt);
        if (grounded && v.y <= 0 && v.y > -.5f && simBoss.y - g < .25f) simBoss.y = g;  // the proxy sticks to a walkable slope
        if (current.id != clip) { from = body - (old.y + by); blend = .2f; clip = current.id; }  // TAE 16 blend
        blend = std::max(0.f, blend - dt);
        const float now = simBoss.y + by + from * blend / .2f;
        const bool flying = c.MhwStatus().find(" flying") != std::string::npos;
        const float vy = (now - body) / dt, sp = std::hypot(simBoss.x - old.x, simBoss.z - old.z) / dt;
        const float yawRate = std::remainder(simYaw - lastYaw, 6.2831853f) * 57.29578f / dt, d = std::hypot(simBoss.x - simPlayer.x, simBoss.z - simPlayer.z);
        if (flying && wasFlying) {
            air += dt; flightT += dt;
            vys.push_back(std::abs(vy)); vyStep.push_back(std::abs(vy - lastVy)); spStep.push_back(std::abs(sp - lastSpeed)); speed.push_back(sp);
            yr.push_back(std::abs(yawRate)); ya.push_back(std::abs(yawRate - lastYr) / dt); dist.push_back(d);
            if (sp < 1 && d > 12) hung += dt;
            if (sp > 2 && def->ai->mhw->air && clip == def->ai->mhw->air->idle) slide += dt;
            if (wall && std::hypot(v.x, v.z) > 3) blockedT += dt;
        }
        if (flying && !wasFlying) { ++flights; flightT = 0; }
        if (!flying && wasFlying) { flightS.push_back(flightT); landT = t; }
        if (landT >= 0 && t - landT > .3f) { landErr = std::max(landErr, simBoss.y - g); landT = -1; }
        if (csv) out << std::format("{:.3f},{},{},{:.3f},{:.3f},{:.3f},{:.3f},{:.3f},{:.3f},{:.2f},{:.1f},{:.2f}\n", t, int(flying), clip, t1, simBoss.x, simBoss.y, simBoss.z, g, now, sp, simYaw * 57.29578f, d);
        body = now; lastVy = vy; lastSpeed = sp; lastYaw = simYaw; lastYr = yawRate; wasFlying = flying;
    }
    const float a = std::max(air, .01f);
    std::cout << std::format("{{\"id\":\"{}\",\"mode\":\"{}\",\"air_s\":{:.0f},\"flights\":{},\"flight_med_s\":{:.1f},\"flight_max_s\":{:.1f},\"vy_step_p99\":{:.2f},\"vy_step_max\":{:.1f},\"vy_p95\":{:.1f},"
        "\"speed_step_p99\":{:.2f},\"speed_step_max\":{:.1f},\"speed_p50\":{:.1f},\"speed_p90\":{:.1f},\"yaw_p50\":{:.0f},\"yaw_p90\":{:.0f},\"yaw_p99\":{:.0f},\"yaw_acc_p99\":{:.0f},"
        "\"hung_pct\":{:.1f},\"slide_pct\":{:.1f},\"wall_pct\":{:.1f},\"dist_p50\":{:.1f},\"land_err_m\":{:.2f},\"missing\":{}}}\n",
        id, after ? "after" : "before", air, flights, fs::Pct(flightS, .5f), fs::Pct(flightS, 1), fs::Pct(vyStep, .99f), fs::Pct(vyStep, 1), fs::Pct(vys, .95f), fs::Pct(spStep, .99f), fs::Pct(spStep, 1),
        fs::Pct(speed, .5f), fs::Pct(speed, .9f), fs::Pct(yr, .5f), fs::Pct(yr, .9f), fs::Pct(yr, .99f), fs::Pct(ya, .99f), 100 * hung / a, 100 * slide / a, 100 * blockedT / a, fs::Pct(dist, .5f), landErr, missing);
    return 0;
}

void FlightMotorChecks() {
    using namespace nbl::lab::mhw;
    const float dt = 1.f / 60;
    auto run = [&](FlightMotor& m, nbl::game::Vec3& p, nbl::game::Vec3 in, float seconds, auto ground, float* worst = nullptr) {
        nbl::game::Vec3 last = m.Sample().out;
        for (float t = 0; t < seconds; t += dt) {
            const auto v = m.Step(in, p, dt);
            if (worst) *worst = std::max(*worst, std::hypot(v.x - last.x, v.z - last.z));
            last = v;
            const float g = ground(p.x + v.x * dt, p.z + v.z * dt);
            if (g <= p.y + v.y * dt + .5f) { p.x += v.x * dt; p.z += v.z * dt; }
            p.y = std::max(ground(p.x, p.z), p.y + v.y * dt);
        }
    };
    const auto flat = [](float, float) { return 0.f; };
    {   // on the ground the motor passes the engine's velocity through
        FlightMotor m; m.Demand({});
        const auto v = m.Step({1, -.16f, 2}, {}, dt);
        Check(v.x == 1 && v.y == -.16f && v.z == 2, "the body motor changed ground movement");
    }
    {   // a glide that ends in a hover slows down instead of stopping in one frame
        FlightMotor m; nbl::game::Vec3 p; float worst = 0;
        FlightDemand d; d.air = d.loco = true; d.clip = 1; m.Demand(d);
        run(m, p, {0, -.16f, -19.5f}, 2, flat);
        d.clip = 2; m.Demand(d);
        run(m, p, {0, -.16f, 0}, 2, flat, &worst);
        Check(worst < .6f && std::abs(m.Sample().out.z) < .01f, "a glide stopped in one frame, or never");
    }
    {   // over a 4 m drop the body sinks at a limited speed and ends on the ground
        FlightMotor m; nbl::game::Vec3 p; p.y = 4;
        const auto cliff = [](float, float z) { return z < -5 ? 0.f : 4.f; };
        FlightDemand d; d.air = d.loco = true; d.clip = 1; m.Demand(d);
        float lowest = 0;
        for (float t = 0, fall = -.16f; t < 3; t += dt) {
            const bool grounded = p.y <= cliff(p.x, p.z) + .01f;
            fall = grounded ? -.16f : fall - 9.8f * dt;
            const auto v = m.Step({0, fall, -10}, p, dt);
            lowest = std::min(lowest, v.y); p.z += v.z * dt; p.y = std::max(cliff(p.x, p.z), p.y + v.y * dt);
        }
        Check(lowest > -7.5f && p.y < .05f && !m.Sample().aloft, "a flyer dropped off a ledge or stayed above the ground");
    }
    for (float tick : {1.f / 60, 5.f / 60}) {  // the climb is capped and eased, also asked twice a tick and at the far-away step rate
        FlightMotor m; nbl::game::Vec3 p; float last = 0, top = 0, jump = 0; bool same = true, climbed = false;
        FlightDemand d; d.air = d.loco = true; d.clip = 1; m.Demand(d);
        for (float t = 0; t < 3; t += tick) {
            const nbl::game::Vec3 in{0, -.16f, -12};
            const auto v = m.Step(in, p, tick), w = m.Repeat(in);
            same = same && v.x == w.x && v.y == w.y && v.z == w.z;
            climbed = climbed || m.Sample().climbing;
            top = std::max(top, v.y); jump = std::max(jump, v.y - last); last = v.y;
            const auto g = [](float z) { return z < -6 && z > -9 ? 5.f : 0.f; };
            if (g(p.z + v.z * tick) <= p.y + v.y * tick + .5f) p.z += v.z * tick;
            p.y = std::max(g(p.z), p.y + v.y * tick);
        }
        Check(same, "the second query of a physics tick got another velocity");
        Check(climbed && p.z < -9 && top <= 8.01f && jump <= 14 * tick + 2.01f, "a flyer's climb was not capped, not eased or never came");
    }
    {   // the stuck watch: a blocked walk and a walk on the spot end, a normal or half-slowed one goes on
        const auto stuck = [&](float asks, float moves) {
            StuckWatch w; nbl::game::Vec3 p; w.Restart(p); bool any = false;
            for (float t = 0; t < 2.1f && !any; t += dt) { p.z += moves * dt; any = w.Step(p, asks, dt); }
            return any;
        };
        Check(stuck(3.3f, .1f) && stuck(0, .02f) && !stuck(3.3f, 3.3f) && !stuck(3.3f, 1.6f), "the stuck watch misjudged a ground move");
    }
    {   // a wall at ground level is flown over; knocked down it falls
        FlightMotor m; nbl::game::Vec3 p;
        const auto wall = [](float, float z) { return z < -8 && z > -10 ? 3.f : 0.f; };
        FlightDemand d; d.air = d.loco = true; d.clip = 1; m.Demand(d);
        run(m, p, {0, -.16f, -12}, 4, wall);
        Check(p.z < -12, "a flyer stayed behind a rock at ground level");
        p.y = 3; d.air = false; d.falling = true; d.loco = false;
        FlightMotor f; FlightDemand a; a.air = a.loco = true; a.clip = 1; f.Demand(a); f.Step({0, -5, 0}, p, dt); f.Step({0, -5, 0}, p, dt);
        f.Demand(d);
        nbl::game::Vec3 q = p; run(f, q, {0, -5, 0}, 1, flat);
        Check(q.y < .01f, "a flyer knocked out of the air did not come down");
    }
    {   // take-off keeps the proxy where it is; a landing clip played above real ground reaches it within the clip
        FlightMotor m; nbl::game::Vec3 p;
        FlightDemand d; d.air = true; d.clip = 5; m.Demand(d);
        run(m, p, {0, -.16f, 0}, 1, flat);
        Check(p.y < .01f && !m.Sample().aloft, "a take-off lifted the proxy as well as the pose");
        p.y = 2.5f; m.Step({0, -3, -8}, p, dt); m.Step({0, -3, -8}, p, dt);
        d.air = false; d.clip = 6; m.Demand(d);
        run(m, p, {0, -.16f, -4}, .7f, flat);
        Check(p.y < .01f && !m.Sample().aloft, "a landing ended above the ground");
    }
    {   // a dive's leap correction adds its speed along the heading and nothing else
        FlightMotor m; FlightDemand d; d.clip = 7; d.lunge = 6; m.Demand(d);
        const auto v = m.Step({0, -.16f, -10}, {}, dt);
        Check(std::abs(v.z + 16) < .001f && v.x == 0 && v.y == -.16f, "the leap correction is wrong");
    }
}

void TableControllerChecks() {
    using namespace nbl::lab;
    for (const std::string source : {"Dark Souls Remastered", "Dark Souls II", "Dark Souls III"}) {
        auto d = Definition(); d.sourceGame = source;
        auto ai = std::make_shared<AiConfig>(*d.ai); d.ai = ai;
        ai->stagger.reset(); ai->attacks.at(3000).max = 1;
        // DS1's locomotion cycles are usually marked non-looping in animations.json.
        d.animations[1].loop = source != "Dark Souls Remastered";
        BossController c; health = 10000; requests.clear(); current = {0, 0, 1};
        Tick(c, d); Check(requests.back() == 500, "table did not approach an out-of-range target");
        current = {500, .5f, 1}; Tick(c, d);
        Check(requests.size() == 1, "running locomotion cycle was restarted early");
        current = {500, .95f, 1}; Tick(c, d);
        Check(requests.size() == 2, "locomotion held its last frame instead of renewing before the end");
        // The request can take several frames to arrive; stale end samples belong to the OLD cycle.
        for (int i = 0; i < 10; ++i) c.Tick(1.f / 60, 1, 2, d, false);
        Check(requests.size() == 2, "stale walk end frame caused per-frame restart requests");
        current = {500, .02f, 1}; Tick(c, d);
        current = {500, .95f, 1}; Tick(c, d);
        Check(requests.size() == 3, "acknowledged locomotion restart did not allow its next cycle");

        // A 300 ms graph-entry delay must not consume the source wind-up's turning/cancel windows.
        ai->attacks.at(3000).max = 10; ai->attacks.at(3000).cancelAt = .4f;
        ai->attacks.at(3000).turnSchedule = {{0, .4f, 180}};
        ai->attacks.at(3000).combo = 3001; ai->attacks.at(3000).comboChance = 100;
        auto follow = ai->attacks.at(3000); follow.animation = 3001; follow.combo = -1;
        ai->attacks.emplace(3001, follow);
        AnimDef followClip; followClip.id = followClip.request = 3001; followClip.duration = 1;
        d.animations.push_back(followClip);
        c.ResetAll(); requests.clear(); current = {0, 0, 1}; Tick(c, d);
        for (int i = 0; i < 5; ++i) Tick(c, d);
        Check(requests.size() == 1, "source cancel fired before its clip entered the graph");
        spatialMode = true; simBoss = {0, 0, 3}; simPlayer = {-3, 0, 3}; simYaw = 0;
        current = {3000, .1f, 1}; Tick(c, d);
        Check(simYaw > .2f, "request delay consumed source turn window");
        current = {3000, .39f, 1}; Tick(c, d);
        Check(requests.size() == 1, "source cancel followed request age instead of clip time");
        current = {3000, .41f, 1}; Tick(c, d);
        Check(requests.back() == 3001, "source cancel did not chain at its actual animation time");
        spatialMode = false;

        // With no authored cancel, a finite clip still chains before the graph falls back to idle.
        ai->attacks.at(3000).cancelAt = 0;
        c.ResetAll(); requests.clear(); current = {0, 0, 1}; Tick(c, d);
        current = {3000, .95f, 1}; Tick(c, d);
        Check(requests.size() == 2 && requests.back() == 3001, "completed source clip inserted an idle/timeout gap before its combo");

        // The target stands 3 m away. A follow-up never gets an approach step.
        for (const auto& [lo, hi] : {std::pair{0.f, 2.7f}, std::pair{3.2f, 5.f}}) {
            ai->attacks.at(3001).min = lo;
            ai->attacks.at(3001).max = hi;
            ai->attacks.at(3000).comboRequireRange = false;
            c.ResetAll(); requests.clear(); current = {0, 0, 1}; Tick(c, d);
            current = {3000, .95f, 1}; Tick(c, d);
            Check(!requests.empty() && requests.front() == 3000 && requests.back() != 3001,
                  "stationary target outside follow-up reach still triggered a combo");
        }
        ai->attacks.at(3001) = follow;
        ai->attacks.at(3000).comboRequireRange = true;

        // Native paired receivers may be absent from exported source animation lists and AI reaction lists.
        ai->criticalReactions.clear(); ai->stagger = AiStagger{1, 3, {2004}};
        for (int receiver : {11000, 11001, 11010, 11011, 11050, 11051, 11060, 11061, 11070, 11071}) {
            c.ResetAll(); current = {0, 0, 1}; Tick(c, d);
            current = {receiver, .5f, 3}; health -= 10;
            const auto before = requests.size(), beforeYaw = yawWrites, beforePosition = positionWrites;
            for (int i = 0; i < 5; ++i) Tick(c, d);
            Check(requests.size() == before && yawWrites == beforeYaw && positionWrites == beforePosition,
                  "table interfered with native critical alignment or requested a poise break during it");
            current = {0, 0, 1}; for (int i = 0; i < 5; ++i) Tick(c, d);
            Check(requests.back() == 3000, "table did not resume after native critical released");
        }

        // A selected close action wins even when an unreachable short action dominates its source band.
        ai->stagger.reset(); ai->attacks.at(3001).min = 0; ai->attacks.at(3001).max = 1;
        ai->bands[0].weights[3001] = 1000000;
        for (int i = 0; i < 30; ++i) {
            c.ResetAll(); requests.clear(); current = {0, 0, 1}; Tick(c, d);
            Check(requests.back() == 3000, "reachable melee lost to an unreachable short action");
        }
    }
}

int main(int argc, char** argv) {
    if (argc >= 7 && std::string(argv[1]) == "--mhw-flight")
        return MhwFlightSim(argv[2], argv[3], std::stof(argv[4]), argv[5], std::string(argv[6]) == "after", argc > 7 ? argv[7] : nullptr);
    if ((argc == 5 || argc == 6) && std::string(argv[1]) == "--mhw-sim") return MhwSim(argv[2], argv[3], std::stof(argv[4]), argc == 6 ? std::stof(argv[5]) : 0);
    if (argc == 3 && std::string(argv[1]) == "--registry") return Registry(argv[2]);
    if (argc == 4 && std::string(argv[1]) == "--export-eligibility") return Registry(argv[2],argv[3]);
    try {
        using nbl::lab::BossController;
        TableControllerChecks();
        FlightMotorChecks();
        MhwChainChecks();
        MhwRateChecks();
        for (bool worm : {false, true}) {
            auto def = Definition();
            auto root = std::make_shared<nbl::lab::Ror2Config>();
            root->idle = 0;
            root->loco.forward = 500;
            root->alwaysMove = worm;
            root->drivers.emplace_back();
            def.ror2 = root;
            nbl::lab::Ror2Controller controller;
            requests.clear();
            controller.Tick(.016f, 1, 2, def, false);
            Check(!requests.empty() && requests.back() == 500, "first chase stuck waiting for an attack to set facing");
            requests.clear();
        }
        {
            using namespace nbl::lab;
            static int thefts = 0, returns = 0;
            Ror2FxHooks hooks;
            hooks.steal = [](int n) { ++thefts; return std::min(n, 7); };
            hooks.returnStolen = [] { ++returns; };
            SetRor2FxHooks(hooks);
            auto def = Definition();
            auto cfg = std::make_shared<Ror2Config>();
            cfg->idle = 0;
            cfg->stealItems = true;
            def.ror2 = cfg;
            const int saved = health;
            health = 10000;
            Ror2Controller ctrl;
            ctrl.Tick(.016f, 1, 2, def, true);
            Check(!thefts, "paused Mithrix stole inventory");
            for (int i = 0; i < 3; ++i) ctrl.Tick(.016f, 1, 2, def, false);
            Check(thefts == 1 && returns == 0, "Mithrix did not steal exactly once");
            health = 0;
            ctrl.Tick(.016f, 1, 2, def, false);
            ctrl.Reset();
            Check(returns == 1, "death/reset must release inventory once");
            health = 10000;
            ctrl.Tick(.016f, 1, 2, def, false);
            ctrl.Reset();
            Check(thefts == 2 && returns == 2, "despawn stranded stolen items");
            cfg->stealItems = false;
            cfg->raid = cfg->phaseHealth = cfg->flyer = true;
            cfg->transitions = {{.66f, {}}, {.33f, {}}};
            Ror2Step vacuum;
            vacuum.clip = 3000; vacuum.duration = 1;
            cfg->skills.push_back({"vacuum", 2, 1, {vacuum}, true});
            auto& driver = cfg->drivers.emplace_back();
            driver.firstPhase = 2; driver.maxHp = .4f; driver.skill = 0;
            driver.move = Ror2Move::Stop;
            auto casts = [&](int hp, int ticks) {
                health = hp;
                requests.clear();
                for (int i = 0; i < ticks; ++i) ctrl.Tick(.1f, 1, 2, def, false);
                return std::count(requests.begin(), requests.end(), 3000);
            };
            Check(!casts(7000, 5) && !casts(5500, 5), "vacuum outside its phase or local HP band");
            Check(casts(4300, 28) == 1, "vacuum must recharge after exiting its state");
            Check(!casts(3200, 5) && casts(1000, 5) == 1, "phase three must reset the local HP band");
            health = saved;
            SetRor2FxHooks({});
        }
        {   // RoR2 line of sight, tar tether and acid pool
            using namespace nbl::lab;
            using nbl::game::Vec3;
            static bool wall = false;
            static int strikes = 0;
            Ror2FxHooks hooks;
            hooks.dummy = [](uintptr_t, int) -> std::optional<Vec3> { return Vec3{0, 1.5f, 0}; };
            hooks.move = [](int, Vec3, float, float) {};
            hooks.stop = hooks.kill = [](int) {};
            hooks.ground = [](float, float top, float z, float) -> std::optional<float> { return wall && z < -8 && z > -12 ? top : 0.f; };
            SetRor2FxHooks(hooks);
            Ror2MotorHooks motor;
            motor.strike = [](const std::string&, const Vec3&, const Vec3&, uintptr_t) { ++strikes; };
            SetRor2MotorHooks(motor);
            const bool savedSpatial = spatialMode;
            const int saved = health;
            const auto savedBoss = simBoss, savedPlayer = simPlayer;
            spatialMode = true; simBoss = {0, 0, 0}; simYaw = 0;
            auto def = Definition();
            auto cfg = std::make_shared<Ror2Config>();
            cfg->idle = 0; cfg->flyer = true;
            Ror2Step shot; shot.clip = 3000; shot.duration = .5f;
            cfg->skills.push_back({"shot", 1, 1, {shot}});
            auto& driver = cfg->drivers.emplace_back();
            driver.skill = 0; driver.move = Ror2Move::Stop; driver.needsSight = true;
            def.ror2 = cfg;
            const auto casts = [&](bool blocked) {
                wall = blocked; health = 10000; simPlayer = {0, 0, -20};
                Ror2Controller ctrl; ctrl.Reset();
                for (int i = 0; i < 10; ++i) ctrl.Tick(.1f, 1, 2, def, true);
                requests.clear();
                for (int i = 0; i < 60; ++i) ctrl.Tick(.1f, 1, 2, def, false);
                return std::count(requests.begin(), requests.end(), 3000);
            };
            Check(casts(false) >= 3, "clear line of sight must allow the shot");
            Check(casts(true) <= 1, "a shot that needs sight must stop behind terrain");
            driver.needsSight = false; driver.fireNeedsSight = true;
            Check(casts(true) <= 1, "activation sight must hold the shot back");
            driver.fireNeedsSight = false;
            Check(casts(true) >= 3, "an attack without the requirement ignores terrain");

            wall = false;
            Ror2Step channel; channel.clip = 3000; channel.duration = 5; channel.root = true;
            Ror2Effect tether; tether.kind = "tether"; tether.at = .05f; tether.until = 5; tether.range = 50; tether.radius = 10;
            tether.distance = 3; tether.strength = 4; tether.amount = .02f;
            channel.effects = {tether};
            Ror2Hit mulch; mulch.kind = Ror2Hit::Kind::Blast; mulch.t = 1; mulch.end = 1.1f; mulch.radius = 10; mulch.tethered = true; mulch.strike = "mulch"; mulch.dummy = 100;
            channel.hits = {mulch};
            cfg->skills[0] = {"channel", 60, 1, {channel}};
            const auto run = [&](float distance) {
                health = 5000; strikes = 0; positionWrites = 0; simPlayer = {0, 0, -distance};
                Ror2Controller ctrl; ctrl.Reset();
                for (int i = 0; i < 150; ++i) ctrl.Tick(1.f / 30, 1, 2, def, false);
                return health;
            };
            const int healed = run(6);
            Check(healed > 5500 && healed < 6100 && strikes == 1 && positionWrites > 100, "a held target must be reeled in, hurt and heal the pot");
            Check(run(30) == 5000 && !strikes && positionWrites > 100, "a distant held target is only reeled in");
            Check(run(80) == 5000 && !strikes && !positionWrites, "nobody within reach: no pull, no damage, no heal");

            // a body-centred blast starts with the target behind the body; a shot has to turn first
            const auto behindCast = [&](Ror2Hit::Kind kind) {
                Ror2Step slam; slam.clip = 3000; slam.duration = 1; slam.root = true;
                Ror2Hit h; h.kind = kind; h.radius = 5; h.t = .5f; h.end = .6f;
                slam.hits = {h};
                cfg->skills[0] = {"slam", 60, 1, {slam}};
                cfg->flyer = false;
                requests.clear(); simYaw = 0; simPlayer = {0, 0, 3};
                Ror2Controller ctrl; ctrl.Reset();
                for (int i = 0; i < 2; ++i) ctrl.Tick(.01f, 1, 2, def, false);
                cfg->flyer = true; simYaw = 0;
                return std::count(requests.begin(), requests.end(), 3000);
            };
            Check(behindCast(Ror2Hit::Kind::Blast) == 1, "an all-round blast must not wait for the body to turn");
            Check(!behindCast(Ror2Hit::Kind::Projectile), "a shot must wait until the standing body has turned");

            Ror2Step spit; spit.clip = 3000; spit.duration = .5f;
            Ror2Hit glob; glob.kind = Ror2Hit::Kind::Projectile; glob.strike = "spit"; glob.dummy = 100; glob.speed = 40; glob.projRadius = .5f; glob.blast = 2;
            glob.poolLife = 5; glob.poolRadius = 3; glob.poolInterval = 1;
            spit.hits = {glob};
            cfg->skills[0] = {"spit", 60, 1, {spit}};
            run(10);
            Check(strikes >= 4 && strikes <= 6, "a spit that lands must leave a pool that keeps hurting");
            cfg->skills[0].steps[0].hits[0].kind = Ror2Hit::Kind::Hitscan;
            run(10);
            Check(strikes >= 4 && strikes <= 6, "a beam's end must leave a pool as well");
            health = saved; spatialMode = savedSpatial; simBoss = savedBoss; simPlayer = savedPlayer;
            requests.clear();
            SetRor2FxHooks({});
            SetRor2MotorHooks({});
        }
        // Imp Overlord FireVoidspikes. A tangent or retreating heading must not
        // keep driving the run clip at full speed while the body turns.
        using nbl::lab::GroundChaseSpeed;
        Check(GroundChaseSpeed(12.48f, 14.4f, 4.f, 0.f) == 0.f &&
              GroundChaseSpeed(12.48f, 14.4f, 4.f, -.5f) == 0.f, "gesture chased away from target");
        Check(GroundChaseSpeed(12.48f, 14.4f, 15.f, 1.f) == 12.48f, "long chase slowed");
        for (float dt : {1.f/30, 1.f/60, 1.f/120}) {
            float gap = 16.f, speed = 12.48f;
            for (int frame = 0; frame < 3 / dt; ++frame) {
                float target = GroundChaseSpeed(12.48f, 14.4f, gap, 1.f);
                speed += std::clamp(target - speed, -14.4f * dt, 14.4f * dt);
                gap -= speed * dt;
            }
            Check(gap > -.15f && gap <= .11f && speed < .01f, "ground chase missed contact or ran through target");
        }
        const auto d = Definition(); BossController c;
        // The graph deliberately retains the completed source reaction pose.
        // Thirty actual damage-triggered cycles must release it and resume attacks.
        for (int cycle = 0; cycle < 30; ++cycle) {
            current = {0, 0, 1}; Tick(c, d);
            health -= 100; Tick(c, d);
            Check(requests.back() == 2004, "damage did not start stagger");
            Complete(c, d);
            Check(requests.back() == 0, "completed stagger did not release Event pose");
            const auto count = requests.size();
            Tick(c, d);
            Check(requests.size() == count, "retained pose was adopted again");
            current = {0, 0, 1};
            for (int i = 0; i < 5; ++i) Tick(c, d);
            Check(requests.back() == 3000, "AI did not reacquire attack after stagger");
        }
        // Native parry/paired receiver may preempt a scripted stagger. Even an
        // apparently completed receiver must never be overridden by idle.
        c.Reset(); current = {0, 0, 1}; Tick(c, d); health -= 100; Tick(c, d);
        current = {2510, 3, 3}; const auto count = requests.size();
        for (int i = 0; i < 100; ++i) Tick(c, d);
        Check(requests.size() == count, "native critical receiver was overridden");
        current = {0, 0, 1}; for (int i = 0; i < 5; ++i) Tick(c, d);
        Check(requests.back() == 3000, "AI did not resume after native critical");
        // Reaction clocks still finish with AI paused; resume does not resurrect
        // an interrupted combo. Natural death takes priority over ordinary stun.
        c.Reset(); current = {0, 0, 1}; Tick(c, d); health -= 100; Tick(c, d);
        Complete(c, d, true); Check(requests.back() == 0, "paused reaction did not release");
        current = {0, 0, 1}; for (int i = 0; i < 5; ++i) Tick(c, d);
        Check(requests.back() == 3000, "paused AI did not recover");
        current = {2004, .2f, 2.5f}; health = 0; Tick(c, d);
        Check(requests.back() == 2200, "stagger masked natural death");
        const auto deadCount = requests.size(); for (int i = 0; i < 50; ++i) Tick(c, d);
        Check(requests.size() == deadCount, "death was repeatedly requested");
        // Source games may use a different group for the released combat idle.
        // Stagger recovery must not put Ogre back into the restrained group0 pose.
        auto released = Definition();
        auto releasedAi = std::make_shared<nbl::lab::AiConfig>(*released.ai);
        releasedAi->idle = 100000000; released.ai = releasedAi;
        auto sourceIdle = released.animations.front();
        sourceIdle.id = sourceIdle.request = 100000000;
        released.animations.push_back(sourceIdle);
        c.Reset(); health = 10000; current = {100000000, 0, 1}; Tick(c, released);
        health -= 100; Tick(c, released); Complete(c, released);
        Check(requests.back() == 100000000, "source combat idle group was lost during recovery");
        // RoR2 locomotion: in-place run clip, the controller carries the boss toward the target at its move speed
        // (boss at z=3 facing -Z, player at the origin, attack reach 1 m).
        auto mover = Definition();
        auto moverAi = std::make_shared<nbl::lab::AiConfig>(*mover.ai);
        moverAi->moveSpeed = 5; moverAi->attacks.at(3000).max = 1; mover.ai = moverAi;
        c.Reset(); health = 10000; moved.reset(); current = {0, 0, 1};
        Tick(c, mover); Tick(c, mover);
        Check(requests.back() == 500, "far target did not start the approach clip");
        Check(moved && std::abs(moved->z - 2.5f) < 1e-3f && std::abs(moved->x) < 1e-3f, "controller did not move the boss forward");
        // Corvian: a forced transformation slot holds its final frame. The new
        // table must become active without requesting the transformation twice.
        auto corvian = Definition(); corvian.sourceGame = "Dark Souls III";
        auto base = std::make_shared<nbl::lab::AiConfig>(*corvian.ai);
        auto winged = std::make_shared<nbl::lab::AiConfig>(*base);
        winged->attacks.at(3000).animation = 3001;
        base->styles.push_back({3000, winged}); corvian.ai = base;
        auto wingedClip = corvian.animations[3]; wingedClip.id = wingedClip.request = 3001;
        corvian.animations.push_back(wingedClip);
        c.ResetAll(); health = 10000; current = {0, 0, 1}; requests.clear(); Tick(c, corvian);
        current = {3000, 1, 1}; Tick(c, corvian);
        Check(requests.size() == 2 && requests.back() == 3001, "held transformation did not switch styles immediately");
        // A source cooldown is binding even if it covers the only action in the
        // current distance band; falling back to the same action caused buff spam.
        auto cooled = Definition(); cooled.sourceGame = "Dark Souls III";
        auto cooledAi = std::make_shared<nbl::lab::AiConfig>(*cooled.ai);
        cooledAi->cooldowns[3000] = 10; cooled.ai = cooledAi;
        c.ResetAll(); requests.clear(); current = {0, 0, 1}; Tick(c, cooled);
        current = {3000, 1, 1};
        for (int i = 0; i < 40; ++i) Tick(c, cooled);
        // the watchdog may ask for idle meanwhile (standing on a finished clip); the attack itself must not come again
        Check(std::count(requests.begin(), requests.end(), 3000) == 1, "source cooldown was bypassed when every attack cooled down");
        // Weight 0 = never in this band. The one attack in reach has weight 0, the other needs an approach: it must be taken
        // (nine Dark Souls tables stood still for good at such distances, 2026-12-27).
        auto unweighted = Definition(); unweighted.sourceGame = "Dark Souls Remastered";
        auto unweightedAi = std::make_shared<nbl::lab::AiConfig>(*unweighted.ai);
        auto shortAct = unweightedAi->attacks.at(3000); shortAct.animation = 3001; shortAct.min = 0; shortAct.max = 1;
        unweightedAi->attacks[3001] = shortAct;
        for (auto& band : unweightedAi->bands) { band.weights = {{3000, 0}, {3001, 10}}; }
        unweighted.ai = unweightedAi;
        c.ResetAll(); requests.clear(); current = {0, 0, 1};
        for (int i = 0; i < 10; ++i) Tick(c, unweighted);
        Check(!requests.empty() && std::count(requests.begin(), requests.end(), 3000) == 0, "a weight-0 attack in reach left the boss with nothing to do");
        cooledAi->cooldownWeights[3000] = .01f;
        c.ResetAll(); requests.clear(); current = {0, 0, 1}; Tick(c, cooled);
        current = {3000, 1, 1};
        for (int i = 0; i < 40; ++i) Tick(c, cooled);
        Check(std::count(requests.begin(), requests.end(), 3000) > 1, "DS3's nonzero cooled weight was treated as an attack ban");
        // Source partner commands lead the real actor, as Pontiff's phantom does.
        c.ResetAll(); requests.clear(); current = {0, 0, 1}; c.SetAttackLeader(true); Tick(c, cooled);
        Check(requests.back() != 3000, "follower attacked before its partner's cue");
        c.QueueAttackClip(3000); Tick(c, cooled);
        Check(requests.back() == 3000, "source partner cue did not request the matching attack");
        // Close attacks should win over a very high-weight action requiring a
        // retreat, when both are in the same broad source distance band.
        auto close = Definition(); close.sourceGame = "Dark Souls II";
        auto closeAi = std::make_shared<nbl::lab::AiConfig>(*close.ai);
        auto farAttack = closeAi->attacks.at(3000); farAttack.animation = 3001; farAttack.min = 8; farAttack.max = 15;
        closeAi->attacks[3001] = farAttack; closeAi->bands[0].weights[3001] = 1000000; close.ai = closeAi;
        close.animations.push_back(wingedClip);
        for (int i = 0; i < 30; ++i) {
            c.ResetAll(); requests.clear(); current = {0, 0, 1}; Tick(c, close);
            Check(!requests.empty() && requests.back() == 3000, "in-range attack lost to an unnecessary retreat");
        }
        // Sekiro tables share the souls reach rules (owner 2026-12-14 "misses a lot" on most Sekiro bosses).
        close.sourceGame = "Sekiro";
        for (int i = 0; i < 30; ++i) {
            c.ResetAll(); requests.clear(); current = {0, 0, 1}; Tick(c, close);
            Check(!requests.empty() && requests.back() == 3000, "Sekiro in-range attack lost to an out-of-reach one");
        }
        // Projectile owner tokens differ from engine actor pointers. Scaling
        // must follow the actor even when the impact is delivered later.
        nbl::lab::BossDef skeleton; skeleton.id = "test.skeleton";
        auto mc = std::make_shared<nbl::lab::McConfig>(); mc->mob = "skeleton";
        mc->game = {{"impacts", {{"arrow", "StrikeArrow"}}}};
        skeleton.minecraft = mc;
        nbl::lab::mc_fx::Impact arrow{}; arrow.kind = "arrow";
        pendingImpacts.push_back(arrow); impactHostAttached = true;
        nbl::lab::McController mcController;
        mcController.Tick(.05f, 0xABCDEF, 2, skeleton, false);
        Check(impactSource == 0xABCDEF, "Minecraft impact passed a projectile token instead of its actor for scaling");
        impactHostAttached = false;
        std::cout << "Controller recovery, locomotion, held style transition, cooldowns, melee selection and impact owner passed\n";
        return 0;
    } catch (const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}
