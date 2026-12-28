#include "lab/mc_ai.hpp"

#include <algorithm>
#include <cmath>
#include <format>
#include <fstream>
#include <numbers>
#include <stdexcept>
#include "game/camera.hpp"
#include "game/chr.hpp"
#include "lab/audio.hpp"
#include "lab/mc_fx.hpp"
#include "lab/mc_host.hpp"
#include "lab/mc_path.hpp"
#include "platform/log.hpp"

namespace nbl::lab {

namespace {
constexpr float Pi = std::numbers::pi_v<float>;
constexpr float kTick = 1.f / 20;
float Wrap(float a) { return std::remainder(a, 2 * Pi); }
// Goal.reducedTickDelay: goals that do not update every tick only run on every other tick
int Reduced(int ticks) { return (ticks + 1) / 2; }
const AnimDef* Anim(const BossDef& def, int id) {
    const auto it = std::find_if(def.animations.begin(), def.animations.end(), [id](const AnimDef& a) { return a.id == id; });
    return it == def.animations.end() ? nullptr : &*it;
}
enum Flag : unsigned { kMove = 1, kLook = 2, kJump = 4, kTarget = 8 };
}  // namespace

float McConfig::Num(const char* key, float fallback) const {
    const auto it = game.find(key);
    return it != game.end() && it->is_number() ? it->get<float>() : fallback;
}
int McConfig::Clip(const char* name) const {
    const auto it = clips.find(name);
    return it == clips.end() ? -1 : it->second;
}

std::shared_ptr<const McConfig> LoadMinecraft(const std::string& path) {
    std::ifstream input(path);
    if (!input) throw std::runtime_error("missing " + path);
    const auto j = nlohmann::json::parse(input, nullptr, true, true);
    auto c = std::make_shared<McConfig>();
    c->mob = j.at("mob").get<std::string>();
    for (const auto& [k, v] : j.at("clips").items()) c->clips[k] = v.get<int>();
    // bind each sub-object first: items() on a temporary (j.value(...)) dangles
    const auto speeds = j.value("speeds", nlohmann::json::object()), sounds = j.value("sounds", nlohmann::json::object());
    for (const auto& [k, v] : speeds.items()) c->speeds[k] = v.get<float>();
    c->game = j;
    for (const auto& [role, v] : sounds.items()) {
        McConfig::Sound s;
        s.files = v.value("files", std::vector<std::string>{});
        s.volume = v.value("volume", 1.f);
        const auto pitch = v.value("pitch", std::vector<float>{1, 1});
        if (pitch.size() == 2) { s.pitchMin = pitch[0]; s.pitchMax = pitch[1]; }
        if (!s.files.empty()) c->sounds[role] = std::move(s);
    }
    c->death = c->Clip("Death");
    c->hurt = c->Clip("Hurt");
    return c;
}

// ------------------------------------------------------------------------------------------------ goals
class McGoal {
public:
    explicit McGoal(McController& m, unsigned flags) : mob(&m), flags(flags) {}
    virtual ~McGoal() = default;
    virtual bool CanUse() = 0;
    virtual bool CanContinueToUse() { return CanUse(); }
    virtual void Start() {}
    virtual void Stop() {}
    virtual void Tick() {}
    virtual bool Interruptable() const { return true; }
    virtual bool EveryTick() const { return false; }
    virtual const char* Name() const = 0;
    int AdjustedTickDelay(int t) const { return EveryTick() ? t : Reduced(t); }
    McController* mob;  // re-pointed when the controller moves (lab companions live in a vector)
    unsigned flags;
};

struct McController::Selector {
    struct Wrapped { int priority; McGoal* goal; bool running = false; };
    std::vector<Wrapped> goals;
    std::array<Wrapped*, 4> locked{};
    static int Bit(unsigned f) { return f == kMove ? 0 : f == kLook ? 1 : f == kJump ? 2 : 3; }
    void Add(int priority, McGoal* g) { goals.push_back({priority, g}); }
    // GoalSelector.tick
    void Tick() {
        for (auto& w : goals)
            if (w.running && !w.goal->CanContinueToUse()) Stop(w);
        for (auto& l : locked)
            if (l && !l->running) l = nullptr;
        for (auto& w : goals) {
            if (w.running) continue;
            bool replaceable = true;
            for (unsigned f : {kMove, kLook, kJump, kTarget}) {
                if (!(w.goal->flags & f)) continue;
                const Wrapped* cur = locked[size_t(Bit(f))];
                if (cur && !(cur->goal->Interruptable() && w.priority < cur->priority)) replaceable = false;
            }
            if (!replaceable || !w.goal->CanUse()) continue;
            for (unsigned f : {kMove, kLook, kJump, kTarget}) {
                if (!(w.goal->flags & f)) continue;
                Wrapped*& cur = locked[size_t(Bit(f))];
                if (cur && cur->running) Stop(*cur);
                cur = &w;
            }
            w.running = true;
            w.goal->Start();
        }
        TickRunning(true);
    }
    void TickRunning(bool all) {
        for (auto& w : goals)
            if (w.running && (all || w.goal->EveryTick())) w.goal->Tick();
    }
    void Stop(Wrapped& w) {
        w.running = false;
        w.goal->Stop();
    }
    void StopAll() {
        for (auto& w : goals)
            if (w.running) Stop(w);
        locked.fill(nullptr);
    }
    std::string Running() const {
        std::string out;
        for (const auto& w : goals)
            if (w.running) out += std::string(out.empty() ? "" : ",") + w.goal->Name();
        return out.empty() ? "-" : out;
    }
};

namespace {
// TargetGoal + NearestAttackableTargetGoal<Player>(mustSee = true): checks on 1 of reducedTickDelay(10) full ticks;
// the target is kept while alive, within follow range and seen in the last reducedTickDelay(60) checks.
class NearestPlayerTarget final : public McGoal {
public:
    explicit NearestPlayerTarget(McController& m) : McGoal(m, kTarget) {}
    const char* Name() const override { return "NearestAttackableTarget"; }
    bool CanUse() override {
        if (mob->NextInt(Reduced(10)) != 0) return false;
        const float range = mob->cfg->Num("follow_range", 16);
        return mob->DistSqr(mob->self, mob->target) <= range * range;
    }
    bool CanContinueToUse() override {
        const float range = mob->cfg->Num("follow_range", 16);
        if (mob->DistSqr(mob->self, mob->target) > range * range) return false;
        mob->unseenTicks = 0;  // open arena: line of sight holds (Sensing.hasLineOfSight)
        return mob->unseenTicks <= Reduced(60);
    }
    void Start() override { mob->hasTarget = true; mob->unseenTicks = 0; }
    void Stop() override { mob->hasTarget = false; }
};

// HurtByTargetGoal: the attacker (the player) becomes the target when the mob is hurt.
class HurtByTarget final : public McGoal {
public:
    explicit HurtByTarget(McController& m) : McGoal(m, kTarget) {}
    const char* Name() const override { return "HurtByTarget"; }
    int seen = -1000;
    bool CanUse() override { return mob->lastHurtByTick != seen && mob->lastHurtByTick > mob->tickCount - 100; }
    bool CanContinueToUse() override {
        const float range = mob->cfg->Num("follow_range", 16);
        return mob->DistSqr(mob->self, mob->target) <= range * range;
    }
    void Start() override { seen = mob->lastHurtByTick; mob->hasTarget = true; }
    void Stop() override { mob->hasTarget = false; }
};

// MeleeAttackGoal (+ ZombieAttackGoal arm raise). Constants and order from the 26.3 bytecode.
class MeleeAttack : public McGoal {
public:
    MeleeAttack(McController& m, float speed, bool zombieArms) : McGoal(m, kMove | kLook), speed(speed), zombieArms(zombieArms) {}
    const char* Name() const override { return zombieArms ? "ZombieAttack" : "MeleeAttack"; }
    bool EveryTick() const override { return true; }
    bool CanUse() override {
        if (mob->tickCount - lastCanUseCheck < 20) return false;
        lastCanUseCheck = mob->tickCount;
        return mob->hasTarget;  // a flat arena always has a path to the target
    }
    bool CanContinueToUse() override { return mob->hasTarget; }
    void Start() override {
        mob->path = mob->target;
        mob->pathSpeed = speed;
        mob->aggressive = true;
        recalc = 0;
        untilAttack = 0;
        raiseArmTicks = 0;
        windup = 0;
    }
    void Stop() override {
        mob->aggressive = false;
        mob->path.reset();
    }
    void Tick() override {
        if (!mob->hasTarget) return;
        mob->lookAt = mob->target;
        recalc = std::max(recalc - 1, 0);
        if (recalc <= 0 && ((pathed.x == 0 && pathed.y == 0 && pathed.z == 0) || mob->DistSqr(mob->target, pathed) >= 1 || mob->NextFloat() < .05f)) {
            pathed = mob->target;
            recalc = 4 + mob->NextInt(7);
            const float d2 = mob->DistSqr(mob->self, mob->target);
            if (d2 > 1024) recalc += 10;
            else if (d2 > 256) recalc += 5;
            mob->path = mob->target;
            mob->pathSpeed = speed;
            recalc = AdjustedTickDelay(recalc);
        }
        untilAttack = std::max(untilAttack - 1, 0);
        // owner 2026-12-13 (Iron Golem, Vindicator stun-locked the player): `attack_windup_ticks` in reach before each
        // swing (the count restarts after a swing and whenever the target leaves reach) - 0 = Minecraft's instant swing
        const bool inReach = mob->WithinMeleeRange();
        windup = inReach ? windup + 1 : 0;
        if (untilAttack <= 0 && inReach && windup > int(mob->cfg->Num("attack_windup_ticks", 0))) {
            untilAttack = AdjustedTickDelay(int(mob->cfg->Num("attack_interval_ticks", 20)));
            windup = 0;
            mob->Swing();
        }
        if (zombieArms) {
            ++raiseArmTicks;
            mob->aggressive = raiseArmTicks >= 5 && untilAttack < AdjustedTickDelay(int(mob->cfg->Num("attack_interval_ticks", 20))) / 2;
        }
    }
private:
    float speed;
    bool zombieArms;
    int lastCanUseCheck = -1000, recalc = 0, untilAttack = 0, raiseArmTicks = 0, windup = 0;
    McController::Vec pathed;
};

// WaterAvoidingRandomStrollGoal (RandomStrollGoal interval 120): a land position up to 10 blocks away.
class RandomStroll final : public McGoal {
public:
    RandomStroll(McController& m, float speed) : McGoal(m, kMove), speed(speed) {}
    const char* Name() const override { return "WaterAvoidingRandomStroll"; }
    bool CanUse() override {
        if (mob->noActionTime >= 100) return false;
        if (mob->NextInt(Reduced(int(mob->cfg->Num("stroll_interval", 120)))) != 0) return false;
        const float a = mob->NextFloat() * 2 * Pi, r = 1.f + mob->NextFloat() * 9.f;
        wanted = {mob->self.x + std::cos(a) * r, mob->self.y, mob->self.z + std::sin(a) * r};
        return true;
    }
    bool CanContinueToUse() override { return mob->path.has_value(); }
    void Start() override { mob->path = wanted; mob->pathSpeed = speed; }
    void Stop() override { mob->path.reset(); }
private:
    float speed;
    McController::Vec wanted;
};

// LookAtPlayerGoal(8): 2 % per check, looks for adjustedTickDelay(40 + random 40) ticks while within range.
class LookAtPlayer final : public McGoal {
public:
    LookAtPlayer(McController& m, float range) : McGoal(m, kLook), range(range) {}
    const char* Name() const override { return "LookAtPlayer"; }
    bool EveryTick() const override { return true; }
    bool CanUse() override { return mob->NextFloat() < .02f && mob->DistSqr(mob->self, mob->target) <= range * range; }
    bool CanContinueToUse() override { return mob->DistSqr(mob->self, mob->target) <= range * range && lookTime > 0; }
    void Start() override { lookTime = AdjustedTickDelay(40 + mob->NextInt(40)); }
    void Tick() override { mob->lookAt = mob->target; --lookTime; }
private:
    float range;
    int lookTime = 0;
};

// SwellGoal (Creeper): MOVE; starts within 3 blocks of the target (or while already swelling) and stops the path;
// each tick swells while the target is within 7 blocks and seen, else deflates.
class Swell final : public McGoal {
public:
    explicit Swell(McController& m) : McGoal(m, kMove) {}
    const char* Name() const override { return "Swell"; }
    bool EveryTick() const override { return true; }
    bool CanUse() override {
        return mob->hasTarget && (mob->swellDir > 0 || mob->DistSqr(mob->self, mob->target) < mob->cfg->Num("swell_start_sq", 9));
    }
    void Start() override { mob->path.reset(); }
    void Tick() override {
        if (!mob->hasTarget) mob->swellDir = -1;
        else if (mob->DistSqr(mob->self, mob->target) > mob->cfg->Num("swell_stop_sq", 49)) mob->swellDir = -1;
        else mob->swellDir = 1;  // open arena: Sensing.hasLineOfSight holds
    }
};

// RangedBowAttackGoal(mob, 1.0, attackIntervalMin, 15) (26.3 bytecode): see-time bookkeeping, approach while the
// target is beyond the attack radius or not seen for 20 ticks, else stop and strafe (direction flips 30 % every 20
// ticks, backwards inside a quarter of the radius, forwards beyond three quarters), face the target; draw the bow
// (startUsingItem) when attackTime runs out and the target was seen in the last 60 ticks, release after 20 ticks.
class RangedBowAttack final : public McGoal {
public:
    explicit RangedBowAttack(McController& m) : McGoal(m, kMove | kLook) {}
    const char* Name() const override { return "RangedBowAttack"; }
    bool EveryTick() const override { return true; }
    bool CanUse() override { return mob->hasTarget; }
    bool CanContinueToUse() override { return mob->hasTarget || mob->path.has_value(); }
    void Start() override { mob->aggressive = true; }
    void Stop() override {
        mob->aggressive = false;
        seeTime = 0;
        attackTime = -1;
        mob->usingItem = false;
        mob->strafeDir = -1;
        mob->path.reset();
    }
    void Tick() override {
        if (!mob->hasTarget) return;
        const float d2 = mob->DistSqr(mob->self, mob->target);
        const bool see = true;  // open arena: Sensing.hasLineOfSight
        if (see != (seeTime > 0)) seeTime = 0;
        seeTime += see ? 1 : -1;
        const float radius2 = mob->cfg->Num("attack_radius", 15) * mob->cfg->Num("attack_radius", 15);
        if (d2 <= radius2 && seeTime >= 20) {
            mob->path.reset();
            ++strafingTime;
        } else {
            mob->path = mob->target;
            mob->pathSpeed = 1;
            strafingTime = -1;
        }
        if (strafingTime >= 20) {
            if (mob->NextFloat() < .3f) clockwise = !clockwise;
            if (mob->NextFloat() < .3f) backwards = !backwards;
            strafingTime = 0;
        }
        if (strafingTime > -1) {
            if (d2 > radius2 * .75f) backwards = false;
            else if (d2 < radius2 * .25f) backwards = true;
            // MoveControl.strafe(backwards ? -0.5 : 0.5, clockwise ? 0.5 : -0.5): forward/back x right/left
            mob->strafeDir = (backwards ? 2 : 0) + (clockwise ? 0 : 1);
        } else {
            mob->strafeDir = -1;
        }
        mob->lookAt = mob->target;
        if (mob->usingItem) {
            if (!see && seeTime < -60) mob->usingItem = false;
            else if (see) {
                const int i = ++mob->ticksUsingItem;
                if (i == int(mob->cfg->Num("draw_ticks", 20)) - 1) mob->ShootArrow();  // aim one tick early: the body turns to it
                if (i >= int(mob->cfg->Num("draw_ticks", 20))) {
                    mob->usingItem = false;
                    attackTime = int(mob->cfg->Num("attack_interval_ticks", 40));
                    if (mob->shot) {
                        mob->Play("shoot");
                        mob->releaseArrow = true;
                    }
                }
            }
        } else if (--attackTime <= 0 && seeTime >= -60) {
            mob->usingItem = true;
            mob->ticksUsingItem = 0;
            mob->shot.reset();
        }
    }
private:
    int seeTime = 0, attackTime = -1, strafingTime = -1;
    bool clockwise = false, backwards = false;
};

// LeapAtTargetGoal(yd): JUMP | MOVE; on the ground with the target 2-4 blocks away, 1 in reducedTickDelay(5); jumps
// toward it (0.4 b/t + 0.2 x the current motion, yd up) and runs while airborne - the "Leap" clip carries that arc.
class LeapAtTarget final : public McGoal {
public:
    explicit LeapAtTarget(McController& m) : McGoal(m, kJump | kMove) {}
    const char* Name() const override { return "LeapAtTarget"; }
    bool Interruptable() const override { return false; }
    bool CanUse() override {
        if (!mob->hasTarget || mob->leapTicks > 0) return false;
        const float d2 = mob->DistSqr(mob->self, mob->target);
        if (d2 < mob->cfg->Num("leap_min_sq", 4) || d2 > mob->cfg->Num("leap_max_sq", 16)) return false;
        return mob->NextInt(Reduced(5)) == 0;
    }
    bool CanContinueToUse() override { return mob->leapTicks > 0; }
    void Start() override {
        mob->path.reset();
        mob->leapTicks = int(mob->cfg->Num("leap_ticks", 11));
        mob->leapYaw = std::atan2(-(mob->target.x - mob->self.x), -(mob->target.z - mob->self.z));
    }
};

// Enderman.EndermanFreezeWhenLookedAt: JUMP | MOVE; an angry enderman stands still facing a player who stares at it
// from within 16 blocks.
class EndermanFreeze final : public McGoal {
public:
    explicit EndermanFreeze(McController& m) : McGoal(m, kJump | kMove) {}
    const char* Name() const override { return "EndermanFreezeWhenLookedAt"; }
    bool CanUse() override { return mob->hasTarget && mob->DistSqr(mob->self, mob->target) <= 256 && mob->PlayerStaring(); }
    void Start() override { mob->path.reset(); }
    void Tick() override { mob->lookAt = mob->target; }
};

// Enderman.EndermanLookForPlayerGoal (NearestAttackableTargetGoal, range = follow range 64): a player staring at the
// enderman becomes the pending target; after adjustedTickDelay(5) more ticks of staring it is the target. While angry:
// stared at from inside 4 blocks -> teleport(); beyond 16 blocks -> teleportTowards() every adjustedTickDelay(30).
class EndermanLookForPlayer final : public McGoal {
public:
    explicit EndermanLookForPlayer(McController& m) : McGoal(m, kTarget) {}
    const char* Name() const override { return "EndermanLookForPlayer"; }
    bool CanUse() override {
        if (mob->NextInt(Reduced(10)) != 0) return false;
        const float range = mob->cfg->Num("follow_range", 64);
        return mob->DistSqr(mob->self, mob->target) <= range * range && (mob->PlayerStaring() || mob->PlayerLockingOn());
    }
    bool CanContinueToUse() override {
        if (pending) {
            if (!mob->PlayerStaring() && !mob->PlayerLockingOn()) return false;
            mob->lookAt = mob->target;
            return true;
        }
        const float range = mob->cfg->Num("follow_range", 64);
        return mob->hasTarget && mob->DistSqr(mob->self, mob->target) <= range * range;
    }
    void Start() override {
        pending = true;
        aggroTime = AdjustedTickDelay(5);
        teleportTime = 0;
        mob->StaredAt();
    }
    void Stop() override {
        pending = false;
        mob->SetAngry(false);
    }
    void Tick() override {
        if (!mob->hasTarget) {
            if (pending && --aggroTime <= 0) {
                pending = false;
                mob->SetAngry(true);
            }
            return;
        }
        const float d2 = mob->DistSqr(mob->self, mob->target);
        if (mob->PlayerStaring()) {
            if (d2 < 16) mob->TeleportRandom();
            teleportTime = 0;
        } else if (d2 > 256 && teleportTime++ >= AdjustedTickDelay(30)) {
            mob->TeleportTowards();
            teleportTime = 0;
        }
    }
private:
    bool pending = false;
    int aggroTime = 0, teleportTime = 0;
};

// RangedCrossbowAttackGoal(mob, 1.0, 8) (Pillager, 26.3 bytecode): approach while the target is beyond the attack radius
// or seen for under 5 ticks (path every 20-40 ticks; at half speed unless uncharged), else stand; UNCHARGED -> charge
// (startUsingItem) in range -> CHARGED after the charge duration (25) with attackDelay 20 + random 20 -> READY -> shoot.
class RangedCrossbowAttack final : public McGoal {
public:
    explicit RangedCrossbowAttack(McController& m) : McGoal(m, kMove | kLook) {}
    const char* Name() const override { return "RangedCrossbowAttack"; }
    bool EveryTick() const override { return true; }
    bool CanUse() override { return mob->hasTarget; }
    bool CanContinueToUse() override { return mob->hasTarget || mob->path.has_value(); }
    void Start() override { mob->aggressive = true; }
    void Stop() override {
        mob->aggressive = false;
        seeTime = 0;
        if (mob->usingItem) {
            mob->usingItem = false;
            mob->crossbowState = 0;
        }
        mob->path.reset();
    }
    void Tick() override {
        if (!mob->hasTarget) return;
        const bool see = true;  // open arena: Sensing.hasLineOfSight
        if (see != (seeTime > 0)) seeTime = 0;
        seeTime += see ? 1 : -1;
        const float r = mob->cfg->Num("attack_radius", 8);
        const bool approach = (mob->DistSqr(mob->self, mob->target) > r * r || seeTime < 5) && attackDelay == 0;
        if (approach) {
            if (--updatePathDelay <= 0) {
                mob->path = mob->target;
                mob->pathSpeed = mob->crossbowState == 0 ? 1.f : .5f;  // canRun: uncharged
                updatePathDelay = 20 + mob->NextInt(21);
            }
        } else {
            updatePathDelay = 0;
            mob->path.reset();
        }
        mob->lookAt = mob->target;
        if (mob->crossbowState == 0) {
            if (!approach) {
                mob->usingItem = true;
                mob->ticksUsingItem = 0;
                mob->crossbowState = 1;
            }
        } else if (mob->crossbowState == 1) {
            const int charge = int(mob->cfg->Num("charge_ticks", 25));
            const int i = ++mob->ticksUsingItem;
            // CrossbowItem.onUseTick: loading sounds at 0.2 and 0.5 of the charge
            if (i == int(charge * .2f) + 1) mob->Play("load_start");
            if (i == int(charge * .5f) + 1) mob->Play("load_middle");
            if (i >= charge) {
                mob->usingItem = false;  // releaseUsingItem: loaded
                mob->Play("load_end");
                mob->crossbowState = 2;
                attackDelay = 20 + mob->NextInt(20);
            }
        } else if (mob->crossbowState == 2) {
            if (--attackDelay == 0) mob->crossbowState = 3;
        } else if (mob->crossbowState == 3 && see) {
            mob->ShootArrow();
            mob->releaseArrow = true;
            mob->Play("shoot");
            mob->crossbowState = 0;
        }
    }
private:
    int seeTime = 0, attackDelay = 0, updatePathDelay = 0;
};

// SpellcasterIllager.SpellcasterCastingSpellGoal: MOVE | LOOK while a spell is being cast - stand and face the target.
class CastingSpell final : public McGoal {
public:
    explicit CastingSpell(McController& m) : McGoal(m, kMove | kLook) {}
    const char* Name() const override { return "CastingSpell"; }
    bool CanUse() override { return mob->spellTicks > 0; }
    void Start() override { mob->path.reset(); }
    void Tick() override {
        if (mob->hasTarget) mob->lookAt = mob->target;
    }
};

// SpellcasterIllager.SpellcasterUseSpellGoal (no flags): with a target, not casting and past its own cooldown, cast
// (prepare sound, casting arm pose for castingTime ticks), perform after the warmup. Evoker: fangs (warmup 5,
// casting 40, interval 100), summon vex (warmup 20, casting 100, interval 340, while random(8) + 1 > vexes around).
class UseSpell final : public McGoal {
public:
    UseSpell(McController& m, int spell) : McGoal(m, 0), spell(spell) {}
    const char* Name() const override { return spell == 1 ? "EvokerAttackSpell" : "EvokerSummonSpell"; }
    bool CanUse() override {
        if (!mob->hasTarget || mob->spellTicks > 0 || mob->tickCount < nextAttack) return false;
        return spell == 1 || mob->NextInt(8) + 1 > mob->vexCount;
    }
    bool CanContinueToUse() override { return mob->hasTarget && warmup > 0; }
    void Start() override {
        const char* k = spell == 1 ? "fangs" : "summon";
        warmup = AdjustedTickDelay(int(mob->cfg->Num(std::format("{}_warmup", k).c_str(), spell == 1 ? 5.f : 20.f)));
        mob->spellTicks = int(mob->cfg->Num(std::format("{}_casting", k).c_str(), spell == 1 ? 40.f : 100.f));
        mob->spell = spell;
        nextAttack = mob->tickCount + int(mob->cfg->Num(std::format("{}_interval", k).c_str(), spell == 1 ? 100.f : 340.f));
        mob->Play(spell == 1 ? "prepare_attack" : "prepare_summon");
    }
    void Tick() override {
        if (--warmup == 0) {
            if (spell == 1) mob->CastFangs();
            else mob->SummonVexes();
            mob->Play("cast");
        }
    }
private:
    int spell, warmup = 0, nextAttack = 0;
};

// AvoidEntityGoal(Player, 8, 0.6, 1.0) (Evoker): a player within 8 blocks -> a spot up to 16 blocks away from it
// (DefaultRandomPos.getPosAway, farther from the player than now); sprint (1.0) inside 7 blocks, else walk (0.6).
class AvoidPlayer final : public McGoal {
public:
    explicit AvoidPlayer(McController& m) : McGoal(m, kMove) {}
    const char* Name() const override { return "AvoidEntity"; }
    bool CanUse() override {
        const float range = mob->cfg->Num("avoid_range", 8);
        const float d2 = mob->DistSqr(mob->self, mob->target);
        if (d2 > range * range) return false;
        float ax = mob->self.x - mob->target.x, az = mob->self.z - mob->target.z;
        const float l = std::max(.1f, std::hypot(ax, az));
        for (int tries = 0; tries < 10; ++tries) {  // RandomPos: random spots in the half facing away from the player
            const float a = std::atan2(az / l, ax / l) + (mob->NextFloat() - .5f) * Pi;
            const float r = 1 + mob->NextFloat() * 15;
            const McController::Vec spot{mob->self.x + std::cos(a) * r, mob->self.y, mob->self.z + std::sin(a) * r};
            if (mob->DistSqr(spot, mob->target) > d2) {
                away = spot;
                return true;
            }
        }
        return false;
    }
    bool CanContinueToUse() override { return mob->path.has_value(); }
    void Start() override { mob->path = away; mob->pathSpeed = .6f; }
    void Stop() override { mob->path.reset(); }
    void Tick() override { mob->pathSpeed = mob->DistSqr(mob->self, mob->target) < 49 ? 1.f : .6f; }
private:
    McController::Vec away;
};

// Vex.VexChargeAttackGoal: MOVE; 1 in reducedTickDelay(7) with no wanted position and the target over 2 blocks away:
// charge at its eyes (speed 1.0, charging); touching it -> doHurtTarget and the charge ends; inside 3 blocks re-aim.
class VexChargeAttack final : public McGoal {
public:
    explicit VexChargeAttack(McController& m) : McGoal(m, kMove) {}
    const char* Name() const override { return "VexChargeAttack"; }
    bool EveryTick() const override { return true; }
    bool CanUse() override {
        return mob->hasTarget && !mob->path && mob->NextInt(Reduced(7)) == 0 && mob->DistSqr(mob->self, mob->target) > 4;
    }
    bool CanContinueToUse() override { return mob->path.has_value() && mob->charging && mob->hasTarget; }
    void Start() override {
        mob->path = mob->target;
        mob->pathSpeed = 1;
        mob->charging = true;
        mob->Play("charge");
    }
    void Stop() override { mob->charging = false; }
    void Tick() override {
        // touching: in Minecraft the vex (no physics) flies into the player's box (0.2 + 0.3 apart); here the two
        // capsules stop each other about 0.9 m apart (measured), so contact is within 1.1 m
        if (std::hypot(mob->target.x - mob->self.x, mob->target.z - mob->self.z) < mob->cfg->Num("touch_m", 1.1f)) {
            mob->Swing();
            mob->charging = false;
            mob->path.reset();
        } else if (mob->DistSqr(mob->self, mob->target) < 9) {
            mob->path = mob->target;
        }
    }
};

// Vex.VexRandomMoveGoal: MOVE; 1 in reducedTickDelay(7) with no wanted position: a point within 7 blocks of the
// bound origin (the spawn point here) at speed 0.25.
class VexRandomMove final : public McGoal {
public:
    explicit VexRandomMove(McController& m) : McGoal(m, kMove) {}
    const char* Name() const override { return "VexRandomMove"; }
    bool CanUse() override { return !mob->path && mob->NextInt(Reduced(7)) == 0; }
    bool CanContinueToUse() override { return false; }
    void Start() override {
        const float r = mob->cfg->Num("bound_range", 7);
        const McController::Vec o = mob->boundOrigin.value_or(mob->self);
        mob->path = McController::Vec{o.x + (mob->NextFloat() * 2 - 1) * r, o.y, o.z + (mob->NextFloat() * 2 - 1) * r};
        mob->pathSpeed = .25f;
    }
};

// RandomLookAroundGoal: 2 %, a random direction for 20 + random 20 ticks.
class RandomLookAround final : public McGoal {
public:
    explicit RandomLookAround(McController& m) : McGoal(m, kMove | kLook) {}
    const char* Name() const override { return "RandomLookAround"; }
    bool EveryTick() const override { return true; }
    bool CanUse() override { return mob->NextFloat() < .02f; }
    bool CanContinueToUse() override { return lookTime >= 0; }
    void Start() override {
        const float a = 2 * Pi * mob->NextFloat();
        dir = {std::cos(a), std::sin(a)};
        lookTime = 20 + mob->NextInt(20);
    }
    void Tick() override {
        --lookTime;
        mob->lookAt = McController::Vec{mob->self.x + dir[0], mob->self.y + 1.6f, mob->self.z + dir[1]};
    }
private:
    std::array<float, 2> dir{};
    int lookTime = 0;
};
}  // namespace

// ------------------------------------------------------------------------------------------------ controller
McController::McController() : goals_(std::make_unique<Selector>()), targets_(std::make_unique<Selector>()) {
    static uintptr_t next = 0;
    id_ = ++next;
}
McController::~McController() = default;
McController::McController(McController&&) noexcept = default;
McController& McController::operator=(McController&&) noexcept = default;

void McController::Reset() {
    if (goals_) goals_->StopAll();
    if (targets_) targets_->StopAll();
    goals_ = std::make_unique<Selector>();
    targets_ = std::make_unique<Selector>();
    owned_.clear();
    mob_.clear();
    tickCount = noActionTime = 0;
    lastHurtByTick = -1000;
    hasTarget = aggressive = swinging = false;
    path.reset();
    lookAt.reset();
    swingTicks = 0;
    accumulator_ = 0;
    requested_ = -1;
    deathRequested_ = moving_ = poofed_ = exploded_ = false;
    deathTime_ = explodeTime_ = hurtFlash_ = 0;
    swell = 0;
    swellDir = -1;
    leapTicks = 0;
    leapClip_ = false;
    yawKnown_ = false;
    creepy = false;
    teleportTo.reset();
    crossbowState = spellTicks = spell = vexCount = 0;
    invulTicks = mainAttackTime = -1;
    dragon = Dragon::Hold;
    fountain.reset();
    dragonTarget.reset();
    dragonNode = dragonTimer = dragonFlames = fireballCharge = 0;
    dragonClip_.clear();
    dragonHp_ = -1;
    dragonSitDamage_ = 0;
    dragonPerched_ = 0;
    destroyedTime_ = -1;
    crystalGrounded_ = false;
    crystalAge_ = 0;
    witherPhase = 0;
    powered = false;
    witherMelee = false;
    witherModeTicks = -1;
    witherClip_.clear();
    usingItem = charging = chargeClip_ = false;
    boundOrigin.reset();
    lifeTicks = -1;
    summons_.clear();
    lastStareSound_ = -1000;
    swellPhase_ = 0;
    lastHp_.reset();
}

void McController::BuildGoals() {
    owned_.clear();
    auto add = [&](Selector& s, int priority, McGoal* g) { owned_.emplace_back(g); s.Add(priority, g); };
    const float speed = 1.0f;
    if (cfg->mob == "zombie") {
        // Zombie.registerGoals / addBehaviourGoals (26.3): 3 ZombieAttackGoal(1.0), 7 WaterAvoidingRandomStroll(1.0),
        // 8 LookAtPlayer(Player, 8), 8 RandomLookAround; targets 1 HurtByTarget, 2 NearestAttackableTarget(Player).
        // (Spear use, turtle eggs, villages, villagers / golems / turtles do not exist in the arena.)
        add(*goals_, 3, new MeleeAttack(*this, speed, true));
        add(*goals_, 7, new RandomStroll(*this, speed));
        add(*goals_, 8, new LookAtPlayer(*this, cfg->Num("look_at_player_range", 8)));
        add(*goals_, 8, new RandomLookAround(*this));
        add(*targets_, 1, new HurtByTarget(*this));
        add(*targets_, 2, new NearestPlayerTarget(*this));
    } else if (cfg->mob == "skeleton") {
        // AbstractSkeleton.registerGoals + reassessWeaponGoal (26.3): 4 RangedBowAttackGoal (holding a bow; interval 40
        // on Normal), 5 WaterAvoidingRandomStroll(1.0), 6 LookAtPlayer(8), 6 RandomLookAround; targets 1 HurtByTarget,
        // 2 NearestAttackableTarget(Player). (Sun, wolves, golems and turtles are not in the arena.)
        add(*goals_, 4, new RangedBowAttack(*this));
        add(*goals_, 5, new RandomStroll(*this, speed));
        add(*goals_, 6, new LookAtPlayer(*this, cfg->Num("look_at_player_range", 8)));
        add(*goals_, 6, new RandomLookAround(*this));
        add(*targets_, 1, new HurtByTarget(*this));
        add(*targets_, 2, new NearestPlayerTarget(*this));
    } else if (cfg->mob == "spider") {
        // Spider.registerGoals (26.3): 1 Float, 2 AvoidEntity(Armadillo), 3 LeapAtTarget(0.4), 4 SpiderAttackGoal
        // (MeleeAttackGoal(1.0, true); in the light it may drop the target - the arena counts as dark), 5 stroll(0.8),
        // 6 LookAtPlayer(8), 6 RandomLookAround; targets 1 HurtByTarget, 2 SpiderTargetGoal(Player) (= nearest player
        // while dark). (No water or armadillos in the arena.)
        add(*goals_, 3, new LeapAtTarget(*this));
        add(*goals_, 4, new MeleeAttack(*this, speed, false));
        add(*goals_, 5, new RandomStroll(*this, .8f));
        add(*goals_, 6, new LookAtPlayer(*this, cfg->Num("look_at_player_range", 8)));
        add(*goals_, 6, new RandomLookAround(*this));
        add(*targets_, 1, new HurtByTarget(*this));
        add(*targets_, 2, new NearestPlayerTarget(*this));
    } else if (cfg->mob == "enderman") {
        // Enderman.registerGoals (26.3): 0 Float, 1 EndermanFreezeWhenLookedAt, 2 MeleeAttack(1.0), 7 stroll(1.0),
        // 8 LookAtPlayer(8), 8 RandomLookAround, 10 / 11 leave / take block; targets 1 EndermanLookForPlayer, 2 HurtByTarget,
        // 3 Endermites, 4 ResetUniversalAngerTarget. (No blocks to carry, endermites or water in the arena.)
        add(*goals_, 1, new EndermanFreeze(*this));
        add(*goals_, 2, new MeleeAttack(*this, speed, false));
        add(*goals_, 7, new RandomStroll(*this, speed));
        add(*goals_, 8, new LookAtPlayer(*this, cfg->Num("look_at_player_range", 8)));
        add(*goals_, 8, new RandomLookAround(*this));
        add(*targets_, 1, new EndermanLookForPlayer(*this));
        add(*targets_, 2, new HurtByTarget(*this));
    } else if (cfg->mob == "vindicator") {
        // Vindicator.registerGoals (26.3): 0 Float, 1 / 2 doors, 3 HoldGroundAttack (raids), 4 VindicatorMeleeAttack
        // (MeleeAttackGoal(1.0)), 8 RandomStroll(0.6), 9 LookAtPlayer(3), 10 LookAtPlayer(Mob 8); targets 1 HurtByTarget
        // (Raider, alerting others), 2 NearestAttackableTarget(Player), 3 villagers / golems. (No raid, doors or villagers.)
        add(*goals_, 4, new MeleeAttack(*this, speed, false));
        add(*goals_, 8, new RandomStroll(*this, .6f));
        add(*goals_, 9, new LookAtPlayer(*this, cfg->Num("look_at_player_range", 3)));
        add(*targets_, 1, new HurtByTarget(*this));
        add(*targets_, 2, new NearestPlayerTarget(*this));
    } else if (cfg->mob == "pillager") {
        // Pillager.registerGoals (26.3): 0 Float, 2 HoldGroundAttack (raids), 3 RangedCrossbowAttack(1.0, 8),
        // 8 RandomStroll(0.6), 9 LookAtPlayer(15), 10 LookAtPlayer(Mob 15); targets 1 HurtByTarget (Raider),
        // 2 NearestAttackableTarget(Player), 3 villagers / golems.
        add(*goals_, 3, new RangedCrossbowAttack(*this));
        add(*goals_, 8, new RandomStroll(*this, .6f));
        add(*goals_, 9, new LookAtPlayer(*this, cfg->Num("look_at_player_range", 15)));
        add(*targets_, 1, new HurtByTarget(*this));
        add(*targets_, 2, new NearestPlayerTarget(*this));
    } else if (cfg->mob == "evoker") {
        // Evoker.registerGoals (26.3): 0 Float, 1 EvokerCastingSpell, 2 AvoidEntity(Player, 8, 0.6, 1.0), 4 EvokerSummonSpell,
        // 5 EvokerAttackSpell, 6 Wololo (sheep), 8 RandomStroll(0.6), 9 LookAtPlayer(3), 10 LookAtPlayer(Mob 8); targets
        // 1 HurtByTarget (Raider), 2 NearestAttackableTarget(Player, unseen memory 300), 3 villagers, golems.
        add(*goals_, 1, new CastingSpell(*this));
        add(*goals_, 2, new AvoidPlayer(*this));
        add(*goals_, 4, new UseSpell(*this, 2));
        add(*goals_, 5, new UseSpell(*this, 1));
        add(*goals_, 8, new RandomStroll(*this, .6f));
        add(*goals_, 9, new LookAtPlayer(*this, cfg->Num("look_at_player_range", 3)));
        add(*targets_, 1, new HurtByTarget(*this));
        add(*targets_, 2, new NearestPlayerTarget(*this));
    } else if (cfg->mob == "vex") {
        // Vex.registerGoals (26.3): 0 Float, 4 VexChargeAttack, 8 VexRandomMove, 9 LookAtPlayer(3), 10 LookAtPlayer(Mob 8);
        // targets 1 HurtByTarget (Raider), 2 VexCopyOwnerTarget (the evoker's target: the player), 3 NearestAttackableTarget.
        add(*goals_, 4, new VexChargeAttack(*this));
        add(*goals_, 8, new VexRandomMove(*this));
        add(*goals_, 9, new LookAtPlayer(*this, cfg->Num("look_at_player_range", 3)));
        add(*targets_, 1, new HurtByTarget(*this));
        add(*targets_, 3, new NearestPlayerTarget(*this));
    } else if (cfg->mob == "iron_golem") {
        // IronGolem.registerGoals (26.3): 1 MeleeAttack(1.0, true), 2 MoveTowardsTarget(0.9, 32), 2 MoveBackToVillage,
        // 4 GolemRandomStrollInVillage(0.6), 5 OfferFlower, 7 LookAtPlayer(6), 8 RandomLookAround; targets 1 DefendVillage,
        // 2 HurtByTarget, 3 NearestAttackableTarget(monsters). In Minecraft a player is only fought after hurting it;
        // owner request 2026-10-22: it aggroes like every other import (NearestAttackableTarget extended to players).
        add(*goals_, 1, new MeleeAttack(*this, speed, false));
        add(*goals_, 4, new RandomStroll(*this, .6f));
        add(*goals_, 7, new LookAtPlayer(*this, cfg->Num("look_at_player_range", 6)));
        add(*goals_, 8, new RandomLookAround(*this));
        add(*targets_, 2, new HurtByTarget(*this));
        add(*targets_, 3, new NearestPlayerTarget(*this));
    } else if (cfg->mob == "ravager") {
        // Ravager.registerGoals (26.3): 0 Float, 4 MeleeAttack(1.0, true), 5 WaterAvoidingRandomStroll(0.4),
        // 6 LookAtPlayer(6), 10 LookAtPlayer(Mob 8); targets 2 HurtByTarget (Raider), 3 NearestAttackableTarget(Player),
        // 4 villagers / golems.
        add(*goals_, 4, new MeleeAttack(*this, speed, false));
        add(*goals_, 5, new RandomStroll(*this, .4f));
        add(*goals_, 6, new LookAtPlayer(*this, cfg->Num("look_at_player_range", 6)));
        add(*targets_, 2, new HurtByTarget(*this));
        add(*targets_, 3, new NearestPlayerTarget(*this));
    } else if (cfg->mob == "wither") {
        // WitherBoss.registerGoals (26.3): 0 WitherDoNothing (invulnerable), 2 RangedAttackGoal(1.0, 40, 20), 5 random
        // flying, 6 LookAtPlayer(8), 7 RandomLookAround; targets 1 HurtByTarget, 2 NearestAttackableTarget(living). The
        // flight (aiStep), the heads and the spawn (customServerAiStep) run in WitherTick.
        add(*goals_, 6, new LookAtPlayer(*this, cfg->Num("look_at_player_range", 8)));
        add(*goals_, 7, new RandomLookAround(*this));
        add(*targets_, 1, new HurtByTarget(*this));
        add(*targets_, 2, new NearestPlayerTarget(*this));
    } else if (cfg->mob == "ender_dragon") {
        // EnderDragon (26.3): no goal selector - the phase manager (DragonTick). Targets: the nearest player.
        add(*targets_, 1, new HurtByTarget(*this));
        add(*targets_, 2, new NearestPlayerTarget(*this));
    } else if (cfg->mob == "end_crystal") {
        // EndCrystal: not a mob - it only waits to be hit.
    } else if (cfg->mob == "creeper") {
        // Creeper.registerGoals (26.3): 1 Float, 2 Swell, 3 AvoidEntity(Ocelot / Cat), 4 MeleeAttack(1.0),
        // 5 WaterAvoidingRandomStroll(0.8), 6 LookAtPlayer(8), 6 RandomLookAround; targets 1 NearestAttackableTarget
        // (Player), 2 HurtByTarget. (No water, ocelots or cats in the arena.)
        add(*goals_, 2, new Swell(*this));
        add(*goals_, 4, new MeleeAttack(*this, speed, false));
        add(*goals_, 5, new RandomStroll(*this, .8f));
        add(*goals_, 6, new LookAtPlayer(*this, cfg->Num("look_at_player_range", 8)));
        add(*goals_, 6, new RandomLookAround(*this));
        add(*targets_, 1, new NearestPlayerTarget(*this));
        add(*targets_, 2, new HurtByTarget(*this));
    } else {
        add(*goals_, 2, new MeleeAttack(*this, speed, false));
        add(*goals_, 7, new RandomStroll(*this, speed));
        add(*goals_, 8, new LookAtPlayer(*this, 8));
        add(*targets_, 2, new NearestPlayerTarget(*this));
    }
}

void McController::Play(const char* role) {
    const auto it = cfg->sounds.find(role);
    if (it == cfg->sounds.end()) return;
    const auto& s = it->second;
    audio::PlaySample(s.files[size_t(NextInt(int(s.files.size())))], s.volume, s.pitchMin, s.pitchMax);
}

bool McController::WithinMeleeRange() const {
    // Mob.getAttackBoundingBox: own box inflated horizontally by DEFAULT_ATTACK_REACH (sqrt(2.04) - 0.6), tested
    // against the target's hitbox (player 0.6 x 1.8): an axis-aligned overlap on x and z.
    const float half = cfg->Num("width", .6f) / 2 + cfg->Num("attack_reach", .8283f) + .3f;
    return std::abs(target.x - self.x) <= half && std::abs(target.z - self.z) <= half && std::abs(target.y - self.y) < 2.5f;
}

// AbstractSkeleton.performRangedAttack: from the eyes (- 0.1) at the target's y + height / 3, the vertical aim lifted
// by 0.2 x horizontal distance, speed 1.6 b/t, Projectile.shoot spread gaussian * 0.0075 * (14 - 4 x difficulty 2).
void McController::ShootArrow() {
    const float eye = cfg->Num("eye_height", 1.74f) - .1f;
    const float dx = target.x - self.x, dz = target.z - self.z;
    const float dy = (target.y + 1.8f / 3) - (self.y + eye);
    const float horizontal = std::sqrt(dx * dx + dz * dz);
    float vx = dx, vy = dy + horizontal * .2f, vz = dz;
    const float len = std::max(1e-4f, std::sqrt(vx * vx + vy * vy + vz * vz));
    std::normal_distribution<float> gauss(0, 1);
    const float spread = .0075f * cfg->Num("arrow_inaccuracy", 6);
    const float speed = cfg->Num("arrow_speed", 1.6f);
    vx = (vx / len + gauss(random) * spread) * speed;
    vy = (vy / len + gauss(random) * spread) * speed;
    vz = (vz / len + gauss(random) * spread) * speed;
    shot = Vec{vx, vy, vz};
    shotYaw = std::atan2(-vx, -vz);  // the body faces the shot as it releases
}

// LivingEntity.isLookingAtMe(player, 0.025, ..., eyeY) as Enderman.isBeingStaredBy: the view direction against the
// direction to the enderman's eyes, closer than 1 - 0.025 / distance (line of sight holds in the arena). The view is
// the game camera's (third person: what the screen centre points at).
bool McController::PlayerStaring() const {
    const auto cam = game::MainCamera();
    if (!cam) return false;
    const float dx = self.x - cam->position.x, dy = self.y + cfg->Num("eye_height", 2.55f) - cam->position.y, dz = self.z - cam->position.z;
    const float d = std::sqrt(dx * dx + dy * dy + dz * dz);
    if (d < 1e-3f) return false;
    const float f = std::hypot(std::hypot(cam->forward.x, cam->forward.y), cam->forward.z);
    const float dot = (cam->forward.x * dx + cam->forward.y * dy + cam->forward.z * dz) / (d * std::max(f, 1e-6f));
    return dot > 1 - cfg->Num("stare_threshold", .025f) / d;
}

// Owner 2026-12-13: "aggro when you look them in the eyes, this means locking on to them". Nightreign's lock-on camera
// aims at the target's lock point (the body, not Minecraft's eye height) from behind the player, which the 0.025 /
// distance eye test above rarely matched past a few metres. This test takes the camera ray's closest approach to the
// body's vertical axis (feet + 0.3 m to the top): within `lock_radius_m` (+ `lock_radius_per_m` x distance), in front.
// No engine lock-on target is known to the DLL (docs/DISCOVERIES.md), so a held free-camera aim at the body counts too.
bool McController::PlayerLockingOn() const {
    const auto cam = game::MainCamera();
    if (!cam) return false;
    const float fl = std::hypot(std::hypot(cam->forward.x, cam->forward.y), cam->forward.z);
    if (fl < 1e-6f) return false;
    const float fx = cam->forward.x / fl, fy = cam->forward.y / fl, fz = cam->forward.z / fl;
    const float h = cfg->Num("height", 2.9f);
    float best = 1e9f, bestDist = 0;
    for (int i = 0; i <= 8; ++i) {  // sample the axis: the closest sample to the ray
        const float py = self.y + .3f + (h - .3f) * float(i) / 8.f;
        const float dx = self.x - cam->position.x, dy = py - cam->position.y, dz = self.z - cam->position.z;
        const float along = dx * fx + dy * fy + dz * fz;
        if (along <= 0) continue;
        const float px = dx - fx * along, pyy = dy - fy * along, pz = dz - fz * along;
        const float off = std::sqrt(px * px + pyy * pyy + pz * pz);
        if (off < best) best = off, bestDist = along;
    }
    return best <= cfg->Num("lock_radius_m", .45f) + cfg->Num("lock_radius_per_m", .01f) * bestDist;
}

// Enderman.setBeingStaredAt -> playStareSound (at most once per 400 ticks).
void McController::StaredAt() {
    if (tickCount >= lastStareSound_ + 400) {
        lastStareSound_ = tickCount;
        Play("stare");
    }
}

// Enderman.setTarget from the stare goal (creepy follows the target: McTick).
void McController::SetAngry(bool on) { hasTarget = on; }

// Enderman.teleport(): a random spot +-32 blocks around (the arena keeps it within teleport_arena_m of the player);
// teleportTowards(): 16 blocks toward the target's eyes, +-4 random.
void McController::TeleportRandom() {
    const float r = cfg->Num("teleport_range", 32);
    teleportTo = Vec{self.x + (NextFloat() - .5f) * 2 * r, self.y, self.z + (NextFloat() - .5f) * 2 * r};
}
void McController::TeleportTowards() {
    float dx = self.x - target.x, dy = self.y + .5f - (target.y + 1.62f), dz = self.z - target.z;
    const float l = std::max(1e-4f, std::sqrt(dx * dx + dy * dy + dz * dz));
    dx /= l, dz /= l;
    teleportTo = Vec{self.x + (NextFloat() - .5f) * 8 - dx * 16, self.y, self.z + (NextFloat() - .5f) * 8 - dz * 16};
}

// EvokerAttackSpellGoal.performSpellCasting: inside 3 blocks 5 fangs at 1.5 around it and 8 at 2.5 (delay 3),
// else 16 in a line toward the target 1.25 apart, one tick later each (the line aims where the target is now).
void McController::CastFangs() {
    const float f = std::atan2(target.z - self.z, target.x - self.x);
    const float y = std::min(target.y, self.y);
    auto fang = [&](float x, float z, float yaw, int delay) { mc_fx::Fangs({x, y, z}, yaw, delay, id_); };
    if (DistSqr(self, target) < 9) {
        for (int i = 0; i < 5; ++i) {
            const float g = f + i * Pi * .4f;
            fang(self.x + std::cos(g) * 1.5f, self.z + std::sin(g) * 1.5f, g, 0);
        }
        for (int i = 0; i < 8; ++i) {
            const float g = f + i * Pi * 2 / 8 + 1.2566371f;
            fang(self.x + std::cos(g) * 2.5f, self.z + std::sin(g) * 2.5f, g, 3);
        }
    } else {
        for (int i = 0; i < 16; ++i) {
            const float h = 1.25f * (i + 1);
            fang(self.x + std::cos(f) * h, self.z + std::sin(f) * h, f, i);
        }
    }
    platform::log::Info("ai: {} casts fangs ({})", cfg->mob, DistSqr(self, target) < 9 ? "circle" : "line");
}

// EvokerSummonSpellGoal.performSpellCasting: three vexes beside it (the lab spawns registry summons).
void McController::SummonVexes() {
    const auto summons = cfg->game.value("summons", nlohmann::json::object());
    if (const auto it = summons.find("vex"); it != summons.end()) summons_.push_back({it->get<std::string>(), 3});
    vexCount += 3;
    platform::log::Info("ai: {} summons 3 vexes", cfg->mob);
}

std::vector<std::pair<std::string, int>> McController::TakeSummons() { return std::exchange(summons_, {}); }

void McController::Swing() {
    swingTicks = int(cfg->Num("swing_ticks", 6));
    swinging = true;
    Play("attack");  // IronGolem / Ravager.doHurtTarget
}

bool McController::Request(uintptr_t boss, const BossDef& def, int clip, bool restart) {
    if (clip < 0) return false;
    if (clip == requested_ && !restart) return true;
    const AnimDef* a = Anim(def, clip);
    if (!a || a->request < 0 || !game::RequestAnimation(boss, a->request)) return false;
    requested_ = clip;
    requestedTime_ = 0;
    return true;
}

// Creeper.tick before Monster.tick (the AI): fuse sound when swelling starts, swell += swellDir, explode at maxSwell.
void McController::CreeperTick(uintptr_t boss, const BossDef& def) {
    if (swellDir > 0 && swell == 0) Play("primed");
    swell = std::max(0, swell + swellDir);
    if (swell >= int(cfg->Num("max_swell", 30))) {
        swell = int(cfg->Num("max_swell", 30));
        Explode(boss, def);
    }
}

// Creeper.explodeCreeper: ServerLevel.explode at the feet (radius 3), then discard (no death animation). The damage
// is the native blast of the distance tier the target is in (ExplosionDamageCalculator falls off with distance);
// the sight is Minecraft's: explosion emitter particles and the explosion sound.
void McController::Explode(uintptr_t boss, const BossDef& def) {
    exploded_ = true;
    explodeTime_ = 0;
    const float d = std::sqrt(DistSqr(self, target));
    const auto tiers = cfg->game.value("explode_tiers", std::vector<float>{1.5f, 3.f, 4.5f, 6.f});
    size_t tier = tiers.size() - 1;
    for (size_t i = 0; i < tiers.size(); ++i)
        if (d <= tiers[i]) { tier = i; break; }
    Request(boss, def, cfg->Clip(std::format("Explode{}", tier).c_str()), true);
    Play("explode");
    mc_fx::Explosion({self.x, self.y, self.z}, cfg->Num("explosion_radius", 3));
    platform::log::Info("ai: {} explodes, target {:.2f} m -> tier {}", def.id, d, tier);
}

// WitherBoss.customServerAiStep + aiStep (26.3): after the invulnerable spawn (heal, grow) the power-7 blast and the
// spawn sound, then the rise; airborne it heals 1 a second, the main head fires every 40 ticks (RangedAttackGoal),
// the side heads every 40 + random 20 at a target within 30 blocks; it hovers at its target's y + 5 until powered
// (half health: armour, it comes down - here to hover_low) and flies at it while more than 3 blocks away.
void McController::WitherTick(uintptr_t boss, const BossDef& def) {
    const auto hp = game::Hp(boss);
    if (!hp) return;
    if (invulTicks < 0) {
        invulTicks = int(cfg->Num("invulnerable_ticks", 220));
        witherPhase = 0;
        nextHeadShot = {10 + NextInt(10), 10 + NextInt(10)};
    }
    if (witherPhase == 0) {
        game::SetHp(boss, (*hp)[1]);  // invulnerable (and healing) while it forms
        if (--invulTicks <= 0) {
            const float d = std::sqrt(DistSqr(self, target));
            const auto tiers = cfg->game.value("explode_tiers", std::vector<float>{2, 5, 8, 11, 14});
            if (d <= tiers.back()) {
                size_t tier = tiers.size() - 1;
                for (size_t i = 0; i < tiers.size(); ++i)
                    if (d <= tiers[i]) { tier = i; break; }
                Request(boss, def, cfg->Clip(std::format("Explode{}", tier).c_str()), true);
                platform::log::Info("ai: {} spawn blast, target {:.1f} m -> tier {}", def.id, d, tier);
            }
            mc_fx::Explosion({self.x, self.y + 1.5f, self.z}, 7);
            Play("explode");
            Play("spawn");
            witherPhase = 1;
            invulTicks = 20;  // the rise
        }
        return;
    }
    if (witherPhase == 1 && --invulTicks <= 0) witherPhase = 2;
    if (tickCount % 20 == 0 && (*hp)[0] < (*hp)[1]) game::SetHp(boss, std::min((*hp)[1], (*hp)[0] + 25));  // heal(1.0F)
    const bool nowPowered = (*hp)[0] <= (*hp)[1] / 2;
    if (nowPowered && !powered) platform::log::Info("ai: {} powered (armour)", def.id);
    powered = nowPowered;
    if (witherPhase < 2 || !hasTarget) return;
    // Owner 2026-12-13 ("constantly shoots you with barrages of skulls giving no openings"): the airborne Wither
    // alternates its Minecraft ranged mode (ranged_mode_ticks) with a melee mode (melee_mode_ticks): it comes down to
    // hover_low, closes to melee_approach_m and the side heads stay quiet; the centre head bites (a point-blank skull)
    // every melee_interval ticks within melee_reach_m after melee_first_ticks - the gaps are the player's openings.
    if (witherModeTicks < 0) {  // airborne with a target for the first time: the Minecraft ranged mode first
        witherMelee = false;
        witherModeTicks = int(cfg->Num("ranged_mode_ticks", 160));
    } else if (--witherModeTicks <= 0) {
        witherMelee = !witherMelee;
        witherModeTicks = int(cfg->Num(witherMelee ? "melee_mode_ticks" : "ranged_mode_ticks", witherMelee ? 140.f : 160.f));
        mainAttackTime = witherMelee ? int(cfg->Num("melee_first_ticks", 30)) : int(cfg->Num("main_interval", 40));
        platform::log::Info("ai: {} {} mode for {:.1f} s", def.id, witherMelee ? "melee" : "ranged", witherModeTicks / 20.f);
    }
    // flight: toward the target while more than 3 blocks away horizontally (melee: melee_approach_m)
    const float approach = witherMelee ? cfg->Num("melee_approach_m", 1.6f) : cfg->Num("approach_m", 3);
    if (std::hypot(target.x - self.x, target.z - self.z) > approach) {
        path = target;
        pathSpeed = 1;
    } else {
        path.reset();
    }
    lookAt = target;
    if (witherMelee) {
        if (--mainAttackTime <= 0) {
            if (std::hypot(target.x - self.x, target.z - self.z) <= cfg->Num("melee_reach_m", 3.f)) {
                WitherShoot(0, target, false);
                mainAttackTime = int(cfg->Num("melee_interval", 50));
            } else {
                mainAttackTime = 1;  // bite as soon as it is in reach
            }
        }
        return;
    }
    // RangedAttackGoal: the main head every 40 ticks while it sees the target
    if (mainAttackTime < 0) mainAttackTime = int(cfg->Num("main_interval", 40));
    if (--mainAttackTime == 0) {
        WitherShoot(0, target, NextFloat() < .001f);
        mainAttackTime = int(cfg->Num("main_interval", 40));
    }
    // side heads: their own target (the player) within 30 blocks, every 40 + random 20 after a shot
    for (int i = 0; i < 2; ++i) {
        if (tickCount < nextHeadShot[size_t(i)]) continue;
        nextHeadShot[size_t(i)] = tickCount + 10 + NextInt(10);
        const float range = cfg->Num("side_range", 30);
        if (DistSqr(self, target) <= range * range) {
            WitherShoot(i + 1, target, false);
            nextHeadShot[size_t(i)] = tickCount + int(cfg->Num("side_interval", 40)) + NextInt(int(cfg->Num("side_random", 20)));
        }
    }
}

// WitherBoss.performRangedAttack(head, x, y, z, dangerous): a skull from the head (getHeadX / Y: the centre head at
// y + 3, the side heads 1.3 to either side at y + 2.2, plus the hover height) at the target's mid height.
void McController::WitherShoot(int head, const Vec& at, bool dangerous) {
    const float hover = witherPhase < 2 ? 0 : powered || witherMelee ? cfg->Num("hover_low", 1.5f) : cfg->Num("hover_high", 5);
    // getHeadX: yBodyRot + 180 (i - 1) deg; Nightreign yaw 0 faces -Z: the body's right is (cos yaw, -sin yaw)
    const float side = head == 0 ? 0.f : head == 1 ? 1.3f : -1.3f;
    const Vec from{self.x + std::cos(yaw) * side, self.y + hover + (head == 0 ? 3.f : 2.2f), self.z - std::sin(yaw) * side};
    const Vec to{at.x, at.y + .9f, at.z};
    mc_fx::Hurting({from.x, from.y, from.z}, {to.x - from.x, to.y - from.y, to.z - from.z}, cfg->Num("skull_accel", .1f),
                   dangerous ? cfg->Num("blue_inertia", .73f) : cfg->Num("skull_inertia", .95f), std::min(self.y, target.y),
                   dangerous ? "wither_skull_blue" : "wither_skull", id_, "wither_skull");
    Play("shoot");
}

float McController::DragonHeight() const {
    switch (dragon) {
        case Dragon::Strafe: case Dragon::Charging: case Dragon::LandingApproach: return cfg->Num("fly_low", 5);
        case Dragon::Landing: case Dragon::Scanning: case Dragon::Roar: case Dragon::Flaming: return 0;
        default: return cfg->Num("fly_high", 14);
    }
}

void McController::DragonPhase(Dragon next, const BossDef& def) {
    static const char* kNames[] = {"HoldingPattern", "StrafePlayer", "LandingApproach", "Landing", "SittingScanning",
                                   "SittingAttacking", "SittingFlaming", "Takeoff", "ChargingPlayer"};
    dragon = next;
    dragonTimer = 0;
    fireballCharge = 0;
    if (next == Dragon::Roar) Play("growl");
    if (next == Dragon::Charging) dragonTarget = target;
    platform::log::Info("ai: {} phase {}", def.id, kNames[int(next)]);
}

// EnderDragon.aiStep + the phase manager (26.3), scaled to the arena (MINECRAFT_IMPORT_PROGRESS.md): the holding
// pattern circles the fountain (its spawn point) on hold_nodes nodes at hold_radius; at each node it lands (1 in
// crystals + 3) or strafes the player (1 in player distance^2 / 512 + 2, or 1 in crystals + 2); strafing dives low and
// fires a fireball once within 64 blocks and aimed within 10 deg; on the fountain it scans, roars, breathes (radius-5
// cloud, 200 ticks) up to 4 times and takes off - charging a player within 150 blocks when none was near. Crystals heal
// it 1 every 10 ticks; head contact hurts 10, the wings knock back and hurt 5 while it does not sit.
void McController::DragonTick(uintptr_t boss, const BossDef& def) {
    if (!fountain) {
        fountain = self;
        // the island's end crystals around the fountain (the lab spawns registry summons on a ring)
        const auto summons = cfg->game.value("summons", nlohmann::json::object());
        if (const auto it = summons.find("crystal"); it != summons.end()) summons_.push_back({it->get<std::string>(), int(cfg->Num("crystals", 4))});
        dragonClockwise = NextInt(2) == 0;
        dragonNode = NextInt(int(cfg->Num("hold_nodes", 12)));
    }
    const Vec home = *fountain;
    ++dragonTimer;
    const int alive = int(crystals.size());
    // healing beam from the nearest crystal within 32 blocks (EnderDragon.checkCrystals)
    if (!crystals.empty()) {
        const Vec* best = nullptr;
        for (const auto& c : crystals)
            if (DistSqr(c, self) < 32 * 32 && (!best || DistSqr(c, self) < DistSqr(*best, self))) best = &c;
        if (best && tickCount % 10 == 0)
            if (const auto hp = game::Hp(boss); hp && (*hp)[0] < (*hp)[1]) game::SetHp(boss, std::min((*hp)[1], (*hp)[0] + 25));
    }
    // EnderDragon.hurt: while sitting, damage past a quarter of max health (sittingDamageReceived) -> TAKEOFF (owner
    // 2026-12-13: the long perch read as "loses its AI"; hitting it now sends it back into the air)
    const bool perched = dragon == Dragon::Landing || dragon == Dragon::Scanning || dragon == Dragon::Roar || dragon == Dragon::Flaming;
    if (const auto hp = game::Hp(boss)) {
        if (perched && dragonHp_ >= 0 && (*hp)[0] < dragonHp_) dragonSitDamage_ += dragonHp_ - (*hp)[0];
        if (!perched) dragonSitDamage_ = 0;
        dragonHp_ = (*hp)[0];
        if (perched && dragonSitDamage_ > int(cfg->Num("sit_takeoff_damage", .25f) * float((*hp)[1]))) {
            dragonSitDamage_ = 0;
            dragonChargeAfter = false;
            platform::log::Info("ai: {} hurt enough while perched - takes off", def.id);
            DragonPhase(Dragon::Takeoff, def);
        }
    }
    // perch watchdog: a dragon that has stayed on the ground / hovering over the fountain for perch_max_ticks without a state
    // change that moves it (owner: "loses its AI and just sits there floating") takes off and resumes the holding pattern
    dragonPerched_ = perched ? dragonPerched_ + 1 : 0;
    if (dragonPerched_ > int(cfg->Num("perch_max_ticks", 600))) {
        dragonPerched_ = 0;
        dragonChargeAfter = false;
        platform::log::Info("ai: {} perched too long - takes off", def.id);
        DragonPhase(Dragon::Takeoff, def);
    }
    const float high = cfg->Num("fly_high", 14), r = cfg->Num("hold_radius", 18);
    const int nodes = int(cfg->Num("hold_nodes", 12));
    auto node = [&](int k) {
        const float a = 2 * Pi * float(((k % nodes) + nodes) % nodes) / float(nodes);
        return Vec{home.x + std::cos(a) * r, home.y, home.z + std::sin(a) * r};
    };
    const float toPlayer2 = DistSqr(self, target);
    switch (dragon) {
        case Dragon::Hold: {
            dragonTarget = node(dragonNode);
            if (std::hypot(dragonTarget->x - self.x, dragonTarget->z - self.z) < 4) {  // DragonHoldingPatternPhase.findNewTarget
                if (NextInt(alive + 3) == 0) { DragonPhase(Dragon::LandingApproach, def); break; }
                const float d = hasTarget ? DistSqr(home, target) / 512.f : 64.f;
                if (hasTarget && (NextInt(int(d + 2)) == 0 || NextInt(alive + 2) == 0)) { DragonPhase(Dragon::Strafe, def); break; }
                if (NextInt(8) == 0) dragonClockwise = !dragonClockwise;
                dragonNode += dragonClockwise ? 1 : -1;
            }
            break;
        }
        case Dragon::Strafe: {  // DragonStrafePlayerPhase: at the player, fireball once in range and aimed
            dragonTarget = target;
            const float aim = std::abs(Wrap(std::atan2(-(target.x - self.x), -(target.z - self.z)) - yaw)) * 57.2958f;
            if (toPlayer2 < 64 * 64) ++fireballCharge;
            if (fireballCharge >= 5 && aim < 10) {
                const float h = DragonHeight();
                const Vec head{self.x - std::sin(yaw) * 6, self.y + h + 1, self.z - std::cos(yaw) * 6};
                mc_fx::Hurting({head.x, head.y, head.z}, {target.x - head.x, target.y + .9f - head.y, target.z - head.z}, .1f, .95f,
                               std::min(self.y, target.y), "dragon_fireball", id_, "dragon_fireball");
                Play("shoot");
                DragonPhase(Dragon::Hold, def);
            } else if (dragonTimer > 200 || toPlayer2 < 16) {
                DragonPhase(Dragon::Hold, def);
            }
            break;
        }
        case Dragon::LandingApproach:
            dragonTarget = home;
            if (std::hypot(home.x - self.x, home.z - self.z) < 5) DragonPhase(Dragon::Landing, def);
            break;
        case Dragon::Landing:
            dragonTarget.reset();
            if (dragonTimer >= 40) { dragonFlames = 0; DragonPhase(Dragon::Scanning, def); }
            break;
        case Dragon::Scanning: {  // DragonSittingScanningPhase
            dragonTarget.reset();
            lookAt = target;
            const float scan = cfg->Num("scan_range", 20);
            if (hasTarget && toPlayer2 < scan * scan) {
                if (dragonTimer > 25) DragonPhase(Dragon::Roar, def);
            } else if (dragonTimer >= int(cfg->Num("scan_ticks", 100))) {
                const float charge = cfg->Num("charge_range", 150);
                dragonChargeAfter = hasTarget && toPlayer2 < charge * charge;
                DragonPhase(Dragon::Takeoff, def);
            }
            break;
        }
        case Dragon::Roar:  // DragonSittingAttackingPhase: 40 ticks, then flames
            lookAt = target;
            if (dragonTimer >= int(cfg->Num("roar_ticks", 40))) DragonPhase(Dragon::Flaming, def);
            break;
        case Dragon::Flaming:  // DragonSittingFlamingPhase: the breath cloud in front of the head after 10 ticks
            if (dragonTimer == 10) {
                const Vec head{self.x - std::sin(yaw) * 7, self.y, self.z - std::cos(yaw) * 7};
                mc_fx::Cloud({head.x, head.y, head.z}, cfg->Num("breath_radius", 5), 0, int(cfg->Num("breath_ticks", 200)), "dragon_breath", id_,
                             "dragon_breath");
            }
            // the cloud stays where it was breathed (the body holds still: the head stays over it); a player who left it ends the wait early (scan -> roar -> breathe
            // at the new spot) instead of the dragon sitting out all 200 ticks
            if (dragonTimer >= int(cfg->Num("breath_ticks", 200)) ||
                (dragonTimer >= int(cfg->Num("breath_min_ticks", 60)) &&
                 std::hypot(target.x - (self.x - std::sin(yaw) * 7), target.z - (self.z - std::cos(yaw) * 7)) > cfg->Num("breath_radius", 5) + 2)) {
                if (++dragonFlames >= int(cfg->Num("flames_before_takeoff", 4))) DragonPhase(Dragon::Takeoff, def);
                else DragonPhase(Dragon::Scanning, def);
            }
            break;
        case Dragon::Takeoff:
            dragonTarget = node(dragonNode);
            if (dragonTimer >= 60) DragonPhase(dragonChargeAfter ? Dragon::Charging : Dragon::Hold, def);
            dragonChargeAfter = dragonChargeAfter && dragonTimer < 60;
            break;
        case Dragon::Charging:  // DragonChargePlayerPhase: straight at where the player was, until close or 200 ticks
            if (!dragonTarget || std::hypot(dragonTarget->x - self.x, dragonTarget->z - self.z) < 3 || dragonTimer > 200)
                DragonPhase(Dragon::Hold, def);
            break;
    }
    // Blocked: in Minecraft the dragon flies through blocks; its capsule here can catch on the arena. No progress for
    // 1.5 s -> circle the other way; for 3 s -> one hop of 4 m toward the fountain (a one-shot warp, never per frame).
    const bool flying = dragonTarget.has_value() && dragon != Dragon::Landing && dragon != Dragon::Scanning && dragon != Dragon::Roar &&
                        dragon != Dragon::Flaming;
    if (flying && DistSqr(self, stuckAt_) < .25f) {
        if (++stuckTicks_ == 30) {
            dragonClockwise = !dragonClockwise;
            dragonNode += dragonClockwise ? 2 : -2;
            if (dragon != Dragon::Hold) DragonPhase(Dragon::Hold, def);
        } else if (stuckTicks_ >= 60) {
            const float dx = home.x - self.x, dz = home.z - self.z, l = std::max(.1f, std::hypot(dx, dz));
            teleportTo = Vec{self.x + dx / l * 4, self.y, self.z + dz / l * 4};
            stuckTicks_ = 0;
            platform::log::Info("ai: {} blocked - hops toward the fountain", def.id);
        }
    } else {
        stuckAt_ = self;
        stuckTicks_ = 0;
    }
    // aiStep collisions: the head (10) and, while not sitting, the wings (knock back + 5) - the impact host strikes
    const float h = DragonHeight();
    const bool sitting = dragon == Dragon::Landing || dragon == Dragon::Scanning || dragon == Dragon::Roar || dragon == Dragon::Flaming;
    const Vec head{self.x - std::sin(yaw) * 7, self.y + h + 1, self.z - std::cos(yaw) * 7};
    const float hx = head.x - target.x, hy = head.y - (target.y + .9f), hz = head.z - target.z;
    if (mc_host::Attached()) {
        const auto impacts = cfg->game.value("impacts", nlohmann::json::object());
        if (std::sqrt(hx * hx + hy * hy + hz * hz) < cfg->Num("head_reach", 3))
            mc_host::Strike(impacts.value("dragon_head", std::string()), {target.x, target.y, target.z}, {-std::sin(yaw), 0, -std::cos(yaw)}, boss);
        else if (!sitting && h < 4 && std::sqrt(toPlayer2) < cfg->Num("wing_reach", 6))
            mc_host::Strike(impacts.value("dragon_wing", std::string()), {target.x, target.y, target.z}, {target.x - self.x, 0, target.z - self.z}, boss);
    }
    (void)high;
}

void McController::McTick(uintptr_t boss, const BossDef& def) {
    ++tickCount;
    if (cfg->mob == "ender_dragon") DragonTick(boss, def);
    if (cfg->mob == "wither") {
        WitherTick(boss, def);
        if (witherPhase == 0) return;  // WitherDoNothingGoal while invulnerable
    }
    if (cfg->mob == "creeper" && !exploded_) CreeperTick(boss, def);
    if (exploded_) return;
    ++noActionTime;
    // Mob.baseTick: an ambient sound when random(1000) < ambientSoundTime++, then -getAmbientSoundInterval()
    if (NextInt(1000) < ambientSoundTime++) {
        ambientSoundTime = -80;
        Play(creepy && cfg->sounds.contains("scream") ? "scream" : "ambient");
    }
    if (DistSqr(self, target) < 32 * 32) noActionTime = 0;  // Mob.checkDespawn: a player within 32 blocks
    lookAt.reset();
    // Mob.serverAiStep: full selector ticks on alternate ticks, every-tick goals in between
    if ((tickCount & 1) != 0 && tickCount > 1) {
        targets_->TickRunning(false);
        goals_->TickRunning(false);
    } else {
        targets_->Tick();
        goals_->Tick();
    }
    // PathNavigation: done within the waypoint distance (bbWidth <= 0.75: 0.75 - bbWidth / 2)
    // Chasing the target itself: Minecraft's entity collision stops the mob at body contact, Nightreign's capsules shove
    // the player instead (owner 2026-10-22: "they should stop in front of you") - stop at contact distance (own half
    // width + the player's 0.3 + 0.2 m), still inside WithinMeleeRange so the attacks land.
    if (path) {
        const bool chasing = hasTarget && DistSqr(*path, target) < 1.f;
        const float reach = chasing ? cfg->Num("width", .6f) / 2 + .3f + .2f : std::max(.1f, .75f - cfg->Num("width", .6f) / 2);
        if (std::hypot(path->x - self.x, path->z - self.z) <= reach) path.reset();
    }
    if (swingTicks > 0 && --swingTicks == 0) swinging = false;
    if (leapTicks > 0) --leapTicks;
    if (cfg->mob == "enderman") creepy = hasTarget;  // Enderman.setTarget (any target goal): creepy + angry speed
    if (spellTicks > 0) --spellTicks;  // SpellcasterIllager.customServerAiStep
    if (lifeTicks > 0 && --lifeTicks == 0) platform::log::Info("ai: {} limited life over", cfg->mob);
    if (lifeTicks == 0)  // Vex.tick: past its limited life, 1 damage a tick (25 native HP per Minecraft point)
        if (const auto hp = game::Hp(boss); hp && (*hp)[0] > 0) game::SetHp(boss, std::max(0, (*hp)[0] - 25));
    (void)boss;
    (void)def;
}

void McController::Tick(float dt, uintptr_t boss, uintptr_t player, const BossDef& def, bool paused) {
    if (!def.minecraft) return;
    // Goals point at their controller; one that moved (lab companions live in a vector that reallocates as vexes are
    // summoned - the old pointers crashed the game, 2026-10-18) re-points them before they run
    if (!owned_.empty() && owned_.front()->mob != this)
        for (auto& g : owned_) g->mob = this;
    cfg = def.minecraft.get();
    if (mob_ != cfg->mob) {
        Reset();
        mob_ = cfg->mob;
        BuildGoals();
    }
    dt = std::clamp(dt, 0.f, .1f);
    requestedTime_ += dt;
    const auto hp = game::Hp(boss);
    const auto bp = game::Position(boss), pp = game::Position(player);
    if (!hp || !bp) return;
    if (exploded_) {  // the blast clip fires its attack window, then the creeper is gone (discard, no corpse)
        if ((explodeTime_ += dt) >= .2f && (*hp)[0] > 0) {
            game::SetPosition(boss, {bp->x, bp->y - 200.f, bp->z});
            game::SetHp(boss, 0);
            poofed_ = deathRequested_ = true;
        }
        return;
    }
    // End Crystal killed by one hit (the owner's 2026-12-13 lab: 3 of 4 crystals "death", no blast): it still explodes -
    // back to 1 HP so the blast clip's attack window plays on a living body, gone 0.2 s later (exploded_ above)
    // (not a despawn: that parks the body 300 m down before zeroing its HP)
    if (cfg->mob == "end_crystal" && (*hp)[0] <= 0 && !deathRequested_ && lastHp_ && *lastHp_ > 0 && pp &&
        std::abs(pp->y - bp->y) < 50.f) {
        game::SetHp(boss, 1);
        self = {bp->x, bp->y, bp->z};
        if (pp) target = {pp->x, pp->y, pp->z};
        platform::log::Info("ai: {} destroyed by one hit - explodes", def.id);
        Explode(boss, def);
        return;
    }
    if ((*hp)[0] <= 0) {
        if (!deathRequested_) {
            deathRequested_ = true;
            deathTime_ = 0;
            Request(boss, def, cfg->mob == "wither" && powered ? cfg->Clip("DeathLow") : cfg->death, true);
            Play("death");
            platform::log::Info("ai: {} death", def.id);
        }
        // EnderDragon.tickDeath: 200 ticks rising with explosion particles (emitters in the last 20), then gone
        if (cfg->mob == "ender_dragon" && !poofed_) {
            deathTime_ += dt;
            if (NextFloat() < dt * 20) {
                const float h = cfg->Num("fly_low", 5) + deathTime_ * 2, ex = (NextFloat() - .5f) * 8, ey = (NextFloat() - .5f) * 4, ez = (NextFloat() - .5f) * 8;
                mc_fx::Explosion({bp->x + ex, bp->y + h + 2 + ey, bp->z + ez}, deathTime_ >= 9.f ? 3.f : 1.f);
            }
            if (deathTime_ >= 10.f) {
                poofed_ = true;
                game::SetPosition(boss, {bp->x, bp->y - 200.f, bp->z});
            }
            return;
        }
        // LivingEntity.tickDeath: removed with poof particles at deathTime 20 (1 s); the native corpse goes with it
        if (!poofed_ && (deathTime_ += dt) >= 1.f) {
            poofed_ = true;
            mc_fx::Poof(*bp, cfg->Num("width", .6f), cfg->Num("height", 1.8f));
            game::SetPosition(boss, {bp->x, bp->y - 200.f, bp->z});
        }
        return;
    }
    // End Crystal on the ground (owner 2026-12-13): the lab drops summons from +0.5 m above the dragon's height; for its
    // first 2 s a crystal standing over the navmesh surface is set down onto it (one-shot writes, never per frame)
    if (cfg->mob == "end_crystal" && !crystalGrounded_ && (crystalAge_ += dt) > .3f) {
        if (const auto g = mc_path::Ground({bp->x, bp->y, bp->z}, 2.f)) {
            crystalGrounded_ = true;
            if (bp->y - g->y > .15f || g->y - bp->y > .5f) {
                game::SetPosition(boss, {bp->x, g->y + .05f, bp->z});
                platform::log::Info("ai: {} set down on the ground ({:.2f} m)", def.id, g->y - bp->y);
            }
        } else if (crystalAge_ > 2.f) {
            crystalGrounded_ = true;
            platform::log::Info("ai: {} no navmesh under it - left where it fell", def.id);
        }
    }
    if (cfg->mob == "end_crystal" && lastHp_ && (*hp)[0] < *lastHp_) {  // EndCrystal.hurtServer: any damage destroys it
        self = {bp->x, bp->y, bp->z};
        if (pp) target = {pp->x, pp->y, pp->z};
        Explode(boss, def);
        return;
    }
    if (lastHp_ && (*hp)[0] < *lastHp_) {  // LivingEntity.hurt -> setLastHurtByMob(player), hurt sound
        lastHurtByTick = tickCount;
        ambientSoundTime = -80;  // Mob.playHurtSound resets the ambient timer
        Play("hurt");
        hurtFlash_ = .5f;        // hurtTime 10 ticks: red overlay (the "<clip>Hurt" variants)
        requested_ = -1;
    }
    lastHp_ = (*hp)[0];
    if (paused || !pp) {
        Request(boss, def, cfg->Clip("Idle"));
        return;
    }
    self = {bp->x, bp->y, bp->z};
    target = {pp->x, pp->y, pp->z};
    if (cfg->mob == "vex") {
        if (!boundOrigin) {
            boundOrigin = self;
            lifeTicks = 20 * (30 + NextInt(90));  // Vex.setLimitedLife (summoned by an evoker)
        }
    }
    // the heading is the controller's own (read from the body once): read back every frame, a slow turner (the dragon,
    // 80 deg/s) lost to the engine pulling the body toward its stale native heading and flew straight off the arena
    if (!yawKnown_)
        if (const auto y = game::Yaw(boss)) yaw = *y, yawKnown_ = true;
    const bool startedSwing = swinging;
    accumulator_ += dt;
    int ticks = 0;
    while (accumulator_ >= kTick && ticks < 4) {
        accumulator_ -= kTick;
        ++ticks;
        McTick(boss, def);
    }
    if (teleportTo) {  // a one-shot warp (never a per-frame position write); the arena bounds the destination
        Vec to = *teleportTo;
        teleportTo.reset();
        const float limit = cfg->Num("teleport_arena_m", 40);
        const float ox = to.x - target.x, oz = to.z - target.z, od = std::hypot(ox, oz);
        if (od > limit) to = {target.x + ox / od * limit, to.y, target.z + oz / od * limit};
        if (const auto ground = mc_path::Ground({to.x, to.y, to.z}, cfg->mob == "vex" ? 1.5f : 6.f))
            to = {ground->x, ground->y + .2f, ground->z};  // Enderman.teleport: a spot with ground under it
        else
            to.y = std::max(self.y, target.y) + 1.f;  // dropped onto the ground from just above it
        route_.clear();
        if (cfg->mob == "enderman") {
            Play("teleport");
            mc_fx::Teleport({self.x, self.y, self.z}, {to.x, to.y, to.z}, cfg->Num("width", .6f), cfg->Num("height", 2.9f));
        }
        game::SetPosition(boss, {to.x, to.y, to.z});
        platform::log::Info("ai: {} teleports {:.1f} m (target {:.1f} m away)", def.id, std::hypot(to.x - self.x, to.z - self.z),
                            std::hypot(to.x - target.x, to.z - target.z));
        self = to;
        path.reset();
    }
    if (cfg->mob == "ender_dragon") {  // flight: toward the phase's target; perched: still
        path = dragonTarget;
        pathSpeed = 1;
        if (dragon == Dragon::Landing || dragon == Dragon::Scanning || dragon == Dragon::Roar || dragon == Dragon::Flaming) path.reset();
        // the living crystals' healing beams (EnderDragonRenderer.submitCrystalBeams)
        const float h = DragonHeight();
        for (const auto& c : crystals)
            if (DistSqr(c, self) < 32 * 32) mc_fx::Beam({c.x, c.y + 2.f, c.z}, {self.x, self.y + h + 2, self.z}, .3f);
    }
    if (cfg->mob == "enderman")  // Enderman.aiStep (client): two portal particles a tick around the body
        for (int i = 0; i < ticks * 2; ++i) {
            const float w = cfg->Num("width", .6f), h = cfg->Num("height", 2.9f);
            mc_fx::Emit("portal", {self.x + (2 * NextFloat() - 1) * w * .5f, self.y + h * NextFloat() - .25f, self.z + (2 * NextFloat() - 1) * w * .5f},
                        {(NextFloat() - .5f) * 2, -NextFloat(), (NextFloat() - .5f) * 2});
        }
    shooting_ = std::max(0.f, shooting_ - dt);
    if (releaseArrow && shot) {  // the arrow flies in mc_fx; where it meets the player the impact host strikes (mc_host)
        releaseArrow = false;
        releaseShot_ = true;
        const float eye = cfg->Num("eye_height", 1.74f) - .1f;
        const auto homing = cfg->game.value("projectile_homing", nlohmann::json::object()).value("arrow", std::vector<float>{0, 0});
        const std::string kind = cfg->mob == "pillager" ? "bolt" : "arrow";
        const auto steer = cfg->game.value("projectile_homing", nlohmann::json::object()).value(kind, homing);
        mc_fx::Arrow({self.x, self.y + eye, self.z}, {shot->x, shot->y, shot->z}, self.y, id_, kind, steer.at(0), steer.at(1));
        platform::log::Info("ai: {} shoots an arrow ({:.2f}, {:.2f}, {:.2f}) b/t at {:.1f} m", def.id, shot->x, shot->y, shot->z,
                            std::sqrt(DistSqr(self, target)));
        shot.reset();
    }
    if (spellTicks > 0)  // SpellcasterIllager.tick (client): spell particles from both hands, the spell's colour
        for (int i = 0; i < ticks; ++i) {
            const float f = yaw + std::cos(tickCount * .6662f) * .25f, g = std::cos(f), h = std::sin(f);
            const float c[3] = {spell == 1 ? .4f : .7f, spell == 1 ? .3f : .7f, spell == 1 ? .35f : .8f};
            mc_fx::EmitColored("entity_effect", {self.x + g * .6f, self.y + 1.8f, self.z + h * .6f}, {}, c[0], c[1], c[2]);
            mc_fx::EmitColored("entity_effect", {self.x - g * .6f, self.y + 1.8f, self.z - h * .6f}, {}, c[0], c[1], c[2]);
        }
    for (const auto& hit : mc_fx::TakeImpacts(id_)) {
        if (hit.kind == "fang_bite") {  // EvokerFangs.handleEntityEvent(4): the bite sound
            Play("fangs");
            continue;
        }
        if (hit.kind == "dragon_fireball_burst") {  // DragonFireball.onHit: the dragon breath cloud, radius 3 -> 7 over 600 ticks
            const float r0 = cfg->Num("fireball_cloud_radius", 3);
            const int ticksCloud = int(cfg->Num("fireball_cloud_ticks", 600));
            mc_fx::Cloud({hit.at.x, std::min(hit.at.y, target.y), hit.at.z}, r0, (7 - r0) / float(ticksCloud), ticksCloud, "dragon_breath", id_,
                         "dragon_breath_strong");
            continue;
        }
        if (hit.kind == "dragon_fireball") continue;  // no direct hit: the cloud does the harm
        if (hit.kind.ends_with("_burst")) {  // WitherSkull.onHit: explode(1.0)
            Play("explode");
            continue;
        }
        const auto clip = cfg->game.value("impacts", nlohmann::json::object()).value(hit.kind, std::string());
        // id_ is a projectile ownership token, not an engine character pointer.
        if (!clip.empty() && mc_host::Attached()) mc_host::Strike(clip, hit.at, hit.velocity, boss);
        platform::log::Info("ai: {} {} meets the player (host {})", def.id, hit.kind, mc_host::Attached() ? clip : std::string("missing"));
    }
    // MoveControl: turn toward the next path point (rotlerp 90 deg / tick) and travel on the locomotion clip
    float desired = yaw;
    moving_ = false;
    if (leapTicks > 0) {  // airborne: the leap clip carries the body along its arc in the jump's direction
        desired = leapYaw;
        moving_ = true;
    } else if (strafeDir >= 0) {  // strafing: facing the target, the strafe clip carries the body diagonally
        route_.clear();
        desired = shot ? shotYaw : std::atan2(-(target.x - self.x), -(target.z - self.z));
        moving_ = true;
    } else if (shot) {
        desired = shotYaw;
    } else if (path) {
        // PathNavigation: re-plan when the goal moved 0.75 m or every 2 s (Minecraft recomputes as the goal moves);
        // follow the navmesh route's next waypoint, skipping those within 0.6 m. The Vex flies straight (no physics).
        Vec steer = *path;
        if (cfg->mob != "vex") {
            routeAge_ += dt;
            logRoute_ -= dt;
            const bool fresh = route_.empty() && !routeFailed_;
            if (fresh || DistSqr(*path, routeGoal_) > .5625f || routeAge_ > 2.f) {
                std::vector<game::Vec3> wp;
                const int budget = int(cfg->Num("follow_range", 16) * 16);  // PathNavigation maxVisitedNodes
                routeFailed_ = !mc_path::Find({self.x, self.y, self.z}, {path->x, path->y, path->z}, std::max(budget, 256), wp);
                route_.clear();
                for (const auto& w : wp) route_.push_back({w.x, w.y, w.z});
                if (route_.size() > 1 && logRoute_ <= 0) {
                    logRoute_ = 5;
                    platform::log::Info("ai: {} routes around obstacles: {} waypoints to {:.1f} m", cfg->mob, route_.size(), std::sqrt(DistSqr(self, *path)));
                }
                routeGoal_ = *path;
                routeAge_ = 0;
            }
            while (route_.size() > 1 && std::hypot(route_.front().x - self.x, route_.front().z - self.z) < .6f) route_.erase(route_.begin());
            if (!route_.empty()) steer = route_.front();
        }
        const float dx = steer.x - self.x, dz = steer.z - self.z;
        if (dx * dx + dz * dz > 2.5e-7f) {
            desired = std::atan2(-dx, -dz);
            moving_ = true;
        }
        // Vex: noPhysics - blocked for a quarter of a second, it hops 1.5 m on through the wall
        if (cfg->mob == "vex") {
            if (DistSqr(self, phaseAt_) > .04f) phaseAt_ = self, phaseStuck_ = 0;
            else if ((phaseStuck_ += dt) > .25f) {
                const float l = std::max(.1f, std::hypot(dx, dz));
                teleportTo = Vec{self.x + dx / l * 1.5f, self.y, self.z + dz / l * 1.5f};
                phaseStuck_ = 0;
            }
        }
    } else if (lookAt) {
        // BodyRotationControl: a standing mob's body follows its head toward what it looks at
        desired = std::atan2(-(lookAt->x - self.x), -(lookAt->z - self.z));
    }
    float turn = (moving_ ? 90.f * 20 : 180.f) * Pi / 180 * dt;
    if (cfg->mob == "ender_dragon") turn = cfg->Num("turn_deg_s", 80) * Pi / 180 * dt;  // EnderDragon yRotA: wide turns
    yaw = Wrap(yaw + std::clamp(Wrap(desired - yaw), -turn, turn));
    game::SetYaw(boss, yaw);
    if (exploded_) return;
    hurtFlash_ = std::max(0.f, hurtFlash_ - dt);
    bool restart = false;
    const std::string name = ChooseClip(startedSwing, restart);
    int clip = name.empty() ? requested_ : cfg->Clip(name.c_str());
    // red hurt flash: the clip's "<name>Hurt" variant for hurtTime (it carries the same pose / travel)
    if (hurtFlash_ > 0 && !name.empty())
        if (const int flash = cfg->Clip((name + "Hurt").c_str()); flash >= 0) clip = flash;
    // health skins (Iron Golem crackiness below 75 / 50 / 25 %): the clip's "Crack<k>" copy
    if (const auto below = cfg->game.value("crack_below", std::vector<float>{}); !below.empty() && clip >= 0) {
        int level = 0;
        for (size_t k = 0; k < below.size(); ++k)
            if (float((*hp)[0]) < below[k] * float((*hp)[1])) level = int(k) + 1;
        if (level > 0) {
            std::string current;
            for (const auto& [n, id] : cfg->clips)
                if (id == clip) current = n;
            if (const int cracked = cfg->Clip(std::format("{}Crack{}", current, level).c_str()); cracked >= 0) clip = cracked;
        }
    }
    if (clip < 0) clip = cfg->Clip("Idle");
    // Graph request slots play a clip once: loops are re-requested at their end (as the RoR2 controller), and a body
    // the engine moved to another animation (stagger, native reactions) returns to the wanted one.
    const auto cur = game::CurrentAnimation(boss);
    const AnimDef* a = Anim(def, clip);
    const bool ended = cur && cur->id == clip && cur->length > 0 && cur->time >= cur->length - .05f;
    const bool lost = cur && cur->id != clip && requestedTime_ > .3f;
    restart = restart || (a && a->loop && ended) || (lost && clip != cfg->Clip("Idle") && swellPhase_ == 0);
    Request(boss, def, clip, restart);
    if ((logTimer_ -= dt) <= 0) {
        logTimer_ = 1;
        platform::log::Info("ai: {} goals [{}] targets [{}] target {} aggressive {} path {} swell {} d {:.2f}", def.id, goals_->Running(),
                            targets_->Running(), hasTarget, aggressive, path.has_value(), swell, std::sqrt(DistSqr(self, target)));
    }
}

// Clip name for this frame ("" keeps the current one): swell / deflate for a creeper with a fuse, a swing,
// locomotion (stroll = Walk, chase = Chase; zombies: arms by aggression) or idle.
std::string McController::ChooseClip(bool startedSwing, bool& restart) {
    if (cfg->mob == "skeleton") {
        static const char* kStrafe[] = {"FR", "FL", "BR", "BL"};
        std::string base;
        if (strafeDir >= 0) base = std::string("Strafe") + kStrafe[strafeDir];
        else if (moving_) base = aggressive ? "Chase" : "Walk";
        if (releaseShot_) {  // performRangedAttack: the release clip as the arrow leaves
            releaseShot_ = false;
            shooting_ = .25f;
            drawClip_.clear();
            restart = true;
            return base.empty() ? "Shoot" : base == "Walk" ? "ShootChase" : "Shoot" + base;
        }
        if (shooting_ > 0) return "";
        if (usingItem) {
            const std::string draw = base.empty() ? "Draw" : base == "Walk" ? "DrawChase" : "Draw" + base;
            if (draw != drawClip_) {  // a new draw, or the movement changed while drawing
                restart = drawClip_.empty();
                drawClip_ = draw;
                return draw;
            }
            return "";
        }
        drawClip_.clear();
        if (base.empty()) return aggressive ? "IdleAim" : "Idle";
        return base == "Chase" ? "ChaseAim" : base;
    }
    if (cfg->mob == "creeper" && (swell > 0 || swellDir > 0)) {
        const int dir = swellDir > 0 ? 1 : -1;
        if (dir != swellPhase_) {
            swellPhase_ = dir;
            restart = true;
            return dir > 0 ? std::format("Swell{}", std::clamp(swell / 5 * 5, 0, 25))
                           : std::format("Deflate{}", std::clamp((swell + 4) / 5 * 5, 5, 30));
        }
        return "";
    }
    swellPhase_ = 0;
    if (leapTicks > 0) {
        restart = !leapClip_;
        leapClip_ = true;
        return "Leap";
    }
    leapClip_ = false;
    if (swinging && !startedSwing) {
        restart = true;
        if (cfg->Clip("Attack") < 0 && cfg->Clip("Strike") >= 0) return "Strike";  // Vex: one strike pose
        return moving_ ? "AttackMoving" : "Attack";
    }
    if (swinging) return "";
    if (cfg->mob == "enderman") return moving_ ? (creepy ? "Chase" : "Walk") : creepy ? "IdleCreepy" : "Idle";
    if (cfg->mob == "ender_dragon") {  // heights by phase, with the transition clips between them
        auto once = [&](const char* name, float length) {
            if (dragonClip_ == name && requestedTime_ < length) return std::string();
            restart = dragonClip_ != name;
            dragonClip_ = name;
            return std::string(name);
        };
        switch (dragon) {
            case Dragon::Landing: return once("Land", 99.f);
            case Dragon::Scanning: case Dragon::Flaming:
                if (dragonClip_ == "Perch") return "";
                restart = true;
                dragonClip_ = "Perch";
                return dragonClip_;
            case Dragon::Roar: return once("Roar", 99.f);
            case Dragon::Takeoff: return once("Takeoff", 99.f);
            case Dragon::Strafe: case Dragon::Charging: case Dragon::LandingApproach:
                if (dragonClip_ == "FlyHigh" || dragonClip_ == "Climb" || dragonClip_ == "Takeoff") return once("Dive", 1.5f);
                if (dragonClip_ == "Dive" && requestedTime_ < 1.45f) return "";
                dragonClip_ = "FlyLow";
                return dragonClip_;
            default:
                if (dragonClip_ == "FlyLow" || dragonClip_ == "Dive") return once("Climb", 1.5f);
                if (dragonClip_ == "Climb" && requestedTime_ < 1.45f) return "";
                dragonClip_ = "FlyHigh";
                return dragonClip_;
        }
    }
    if (cfg->mob == "wither") {  // spawn, blast (requested by WitherTick), rise, hover / fly high, descend, low
        auto once = [&](const char* name) {
            restart = witherClip_ != name;
            witherClip_ = name;
            return std::string(name);
        };
        if (witherPhase == 0) return requested_ >= 0 && witherClip_ == "Spawn" ? "" : once("Spawn");
        if (witherPhase == 1) {  // the blast clip fires its attack window first
            if (witherClip_ == "Spawn" && requestedTime_ < .2f) return "";
            return witherClip_ == "Rise" ? "" : once("Rise");
        }
        const bool low = powered || witherMelee;  // melee mode flies low as the powered Wither
        if (low && witherClip_ != "Descend" && witherClip_.find("Low") == std::string::npos) return once("Descend");
        if (witherClip_ == "Descend" && requestedTime_ < 1.9f) return "";
        // back up after a melee mode: the rise clip, then the high hover
        if (!low && (witherClip_ == "Descend" || witherClip_.find("Low") != std::string::npos)) return once("Rise");
        if (witherClip_ == "Rise" && requestedTime_ < .95f) return "";
        witherClip_ = low ? (moving_ ? "FlyLow" : "HoverLow") : (moving_ ? "Fly" : "Hover");
        return witherClip_;
    }
    if (cfg->mob == "pillager") {
        if (usingItem) {  // the charge: CROSSBOW_CHARGE with the pulling stages
            restart = !chargeClip_;
            chargeClip_ = true;
            return "Charge";
        }
        chargeClip_ = false;
        const bool loaded = crossbowState >= 2;
        if (moving_) return loaded ? "ChaseLoaded" : pathSpeed >= .99f ? "Chase" : "Walk";
        return loaded ? "IdleLoaded" : "Idle";
    }
    if (cfg->mob == "evoker") {
        if (spellTicks > 0) return "Cast";
        if (moving_) return pathSpeed >= .99f ? "Flee" : "Walk";
        return "Idle";
    }
    if (cfg->mob == "vex") {
        if (moving_) return charging ? "Charge" : "Walk";
        return charging ? "Charge" : "Idle";
    }
    if (moving_) {
        if (cfg->mob == "zombie") return aggressive ? "Chase" : "Walk";
        return pathSpeed >= .99f ? "Chase" : "Walk";
    }
    return aggressive && cfg->Clip("IdleAggressive") >= 0 ? "IdleAggressive" : "Idle";
}

std::string McController::Describe() const {
    if (!goals_) return {};
    return std::format("goals {} | targets {}", goals_->Running(), targets_->Running());
}

}  // namespace nbl::lab
