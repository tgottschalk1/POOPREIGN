#pragma once
// "Is this expedition on the Great Hollow map?" - the one test every feature that must stay on Limveld uses.
// LotResultMapPatternFlag sets event flag 7600-7605 for the layout's map version; 7604 is set by all 80 Great Hollow
// layouts and by none of the 440 others (tools/daybreak/runs_great_hollow.py checks this on every build).
#include "poopreign/great_hollow_rule.hpp"
#include "poopreign/native_bridge.hpp"

namespace nbl::poopreign {

inline std::optional<bool> InGreatHollow() {
    return GreatHollowFrom(native::Flag(6001), native::Flag(6000), native::Flag(kGreatHollowFlag));
}

}  // namespace nbl::poopreign
