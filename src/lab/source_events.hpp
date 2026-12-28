#pragma once
// Source event rules: the small ELDEN RING EMEVD state machines that act on a boss itself (HP- or effect-gated
// AddSpecialEffect / RemoveSpecialEffect / ForceAnimation with waits, optionally restarting). Each rule in boss.json
// "source_events" was checked against the original event by tools/eldenring/phase_handoffs.py; map objects, cutscenes,
// projectiles from map entities and player effects are not part of a rule and stay unimplemented.
#include <cstdint>
#include <vector>

namespace nbl::lab {

struct SourceRule {
    // 'w' wait, '+' add, '-' remove, 'a' animation, 'p' Move(self, destination=PLAYER) (seconds = metres in front of the
    // player; ELDEN RING Starscourge Radahn's meteor, event 1252382820)
    struct Step { char kind = 'w'; int32_t id = 0; float seconds = 0; };
    int32_t event = 0;
    float hpRatioLe = 0;               // > 0: HealthRatio(self) <= value
    std::vector<int32_t> has, any, lacks;  // CharacterHasSpecialEffect (all / any of) / CharacterDoesNotHaveSpecialEffect
    bool restart = false;              // `return RESTART`: re-arms after its steps
    std::vector<Step> steps;
};

class SourceEvents {
public:
    void Reset() { states_.clear(); }
    // engaged: the encounter has started for this actor (lab spawns start at once; world actors when they engage)
    // player: the main player (Move to PLAYER steps); 0 skips those steps with a warning
    void Tick(float dt, uintptr_t chr, const std::vector<SourceRule>& rules, bool engaged, uintptr_t player = 0);

private:
    struct State { bool armed = true; int step = -1; float waited = 0; };
    std::vector<State> states_;
};

}  // namespace nbl::lab
