#include "lab/source_events.hpp"

#include <algorithm>
#include <cmath>

#include "game/chr.hpp"
#include "platform/log.hpp"

namespace nbl::lab {

namespace log = platform::log;

namespace {
bool Has(uintptr_t chr, int32_t effect) { return game::HasSpEffect(chr, effect).value_or(false); }

bool Ready(uintptr_t chr, const SourceRule& r) {
    if (r.hpRatioLe > 0) {
        const auto hp = game::Hp(chr);
        if (!hp || (*hp)[1] <= 0 || (*hp)[0] <= 0 || float((*hp)[0]) > r.hpRatioLe * float((*hp)[1])) return false;
    }
    // An unreadable effect list never satisfies a condition (HasSpEffect returns nullopt on a code mismatch).
    if (!std::all_of(r.has.begin(), r.has.end(), [&](int32_t e) { return Has(chr, e); })) return false;
    if (!r.any.empty() && std::none_of(r.any.begin(), r.any.end(), [&](int32_t e) { return Has(chr, e); })) return false;
    for (const int32_t e : r.lacks)
        if (game::HasSpEffect(chr, e).value_or(true)) return false;
    return true;
}
}  // namespace

void SourceEvents::Tick(float dt, uintptr_t chr, const std::vector<SourceRule>& rules, bool engaged, uintptr_t player) {
    if (!chr || rules.empty()) return;
    if (const auto hp = game::Hp(chr); !hp || (*hp)[0] <= 0) return;
    states_.resize(rules.size());
    for (size_t i = 0; i < rules.size(); ++i) {
        const auto& r = rules[i];
        auto& s = states_[i];
        if (s.step < 0) {
            if (!s.armed || !engaged || !Ready(chr, r)) continue;
            s.step = 0;
            s.waited = 0;
            log::Info("events: source event {} started", r.event);
        }
        while (s.step < static_cast<int>(r.steps.size())) {
            const auto& step = r.steps[static_cast<size_t>(s.step)];
            if (step.kind == 'w') {
                if ((s.waited += dt) < step.seconds) break;
                s.waited = 0;
            } else if (step.kind == '+') {
                if (!game::ApplySpEffect(chr, step.id)) log::Warn("events: event {} could not add effect {}", r.event, step.id);
                else log::Info("events: event {} added effect {} (present: {})", r.event, step.id,
                               game::HasSpEffect(chr, step.id).value_or(false) ? "yes" : "no");
            } else if (step.kind == '-') {
                if (!game::RemoveSpEffect(chr, step.id)) log::Warn("events: event {} could not remove effect {}", r.event, step.id);
            } else if (step.kind == 'a') {
                game::RequestAnimation(chr, step.id);
            } else if (step.kind == 'p') {
                // One-off warp (never every frame): the source Move(self, destination=PLAYER, dummy 235 = the player's root)
                const auto at = player ? game::Position(player) : std::nullopt;
                const auto yaw = player ? game::Yaw(player) : std::nullopt;
                if (!at) log::Warn("events: event {} could not move to the player (no position)", r.event);
                else {
                    const float f = step.seconds, sy = yaw ? std::sin(*yaw) : 0.f, cy = yaw ? std::cos(*yaw) : 1.f;
                    game::SetPosition(chr, {at->x - f * sy, at->y, at->z - f * cy});  // yaw 0 faces -Z
                    log::Info("events: event {} moved the actor to the player", r.event);
                }
            }
            ++s.step;
        }
        if (s.step >= static_cast<int>(r.steps.size())) {
            s.step = -1;
            s.armed = r.restart;
        }
    }
}

}  // namespace nbl::lab
