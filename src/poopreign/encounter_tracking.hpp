#pragma once
// Census/awareness rules shared by the live adapter and offline regression checks.
// A missing census entry is an unload, not evidence of a boss's death.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <set>
#include <optional>
#include <vector>
#include "poopreign/run_state.hpp"

namespace nbl::poopreign {

inline bool LimveldNightlordRow(int row) { return (row >= 0 && row <= 7) || (row >= 10 && row <= 16); }
// Native MapPatternSet row names identify these ten Great Hollow variants.
// Ordinary weight is already zero for the base bosses; chaosMatchWeight is not.
inline bool GreatHollowPattern(int row) { return row >= 1004 && row <= 1094 && row % 10 == 4; }

struct NightActorSample { uint64_t instance = 0; int hp = 0; bool nearArena = false; };

class ExpeditionTracker {
public:
    static constexpr float kLandingGrace = 90.f;
    void Reset() { age_ = -1; landing_.clear(); active_.clear(); dead_.clear(); }
    float SinceLanding() const { return age_; }
    bool Ready() const { return age_ >= kLandingGrace; }
    bool Active(uint64_t instance) const { return active_.count(instance) != 0; }
    bool LandingActor(uint64_t instance) const { return landing_.count(instance) != 0; }

    Phase Observe(float elapsed, Phase phase, const std::vector<NightActorSample>& actors,
                  bool takeover = false, bool takeoverWon = false, std::optional<bool> nativeNight = std::nullopt) {
        const bool landing = age_ < 0;
        age_ = landing ? 0.f : age_ + std::max(0.f, elapsed);
        // Seed the baseline BEFORE counting, including the very first landing
        // census. Track instances, not NPC rows: the same enemy type may appear
        // later as the real night boss.
        if (!Ready())
            for (const auto& a : actors) if (a.hp > 0) landing_.insert(a.instance);
        if (phase == Phase::Roundtable) return Phase::Day1;
        if (!Ready()) return phase;
        if ((phase == Phase::Day1 || phase == Phase::Day2) && nativeNight.value_or(true)) {
            active_.clear(); dead_.clear();
            for (const auto& a : actors)
                if (a.hp > 0 && a.nearArena && (!LandingActor(a.instance) || nativeNight.value_or(false))) active_.insert(a.instance);
            if (!active_.empty()) return phase == Phase::Day1 ? Phase::Night1 : Phase::Night2;
        } else if (phase == Phase::Night1 || phase == Phase::Night2) {
            for (const auto& a : actors) {
                if (Active(a.instance) && a.hp <= 0) dead_.insert(a.instance);
                // Paired bosses/additional night phases can arrive together or
                // in a later census. Once a takeover owns the fight it ends
                // only on director victory, even if the held actor unloads.
                if (!takeover && a.hp > 0 && a.nearArena && !LandingActor(a.instance)) active_.insert(a.instance);
            }
            const bool defeated = takeover ? takeoverWon : !active_.empty() && dead_.size() == active_.size();
            if (defeated) {
                landing_.insert(active_.begin(), active_.end());
                active_.clear(); dead_.clear();
                return phase == Phase::Night1 ? Phase::Day2 : Phase::Day3;
            }
        }
        return phase;
    }
private:
    float age_ = -1;
    std::set<uint64_t> landing_, active_, dead_;
};

// World actors acquire nearby players or retaliate when damaged. Retain their
// target while nearby, then forget after a sustained escape; no 100 m pursuit
// at birth. Controllers still own attacks, reactions and source-specific AI.
class WorldAwareness {
public:
    bool Update(float dt, float distance, float height, int hp, float range, bool arenaFight = false,
                float facingDot = 1.f, bool worldBoss = false) {
        const bool hit = lastHp_ >= 0 && hp < lastHp_;
        lastHp_ = hp;
        if (hp <= 0) return false;
        range = std::clamp(range, 1.f, 30.f);
        // A short front-facing sight window avoids instantly pulling whole
        // buildings, upper floors and enemies behind the player. Close contact
        // and damage still alert immediately; arena fights keep their contract.
        const float contactRange = worldBoss ? 8.f : 4.f;
        const float contactHeight = worldBoss ? 5.f : 3.f;
        const bool contact = distance <= std::min(contactRange, range) && std::fabs(height) <= contactHeight;
        const bool sight = distance <= range && std::fabs(height) <= 5.f && facingDot >= .5f;
        noticedFor_ = sight ? noticedFor_ + std::max(0.f, dt) : 0.f;
        if (arenaFight || hit || contact || noticedFor_ >= .25f) {
            engaged_ = true; lostFor_ = 0;
        } else if (engaged_) {
            if (distance > std::max(20.f, range * 1.7f) || std::fabs(height) > 10.f) lostFor_ += std::max(0.f, dt);
            else lostFor_ = 0;
            if (lostFor_ >= 4.f) engaged_ = false;
        }
        return engaged_;
    }
private:
    int lastHp_ = -1;
    bool engaged_ = false;
    float lostFor_ = 0;
    float noticedFor_ = 0;
};

}  // namespace nbl::poopreign
