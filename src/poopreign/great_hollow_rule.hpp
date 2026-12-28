#pragma once
// The pure part of poopreign::InGreatHollow (great_hollow.hpp), without engine code so the tests can use it.
#include <optional>

namespace nbl::poopreign {

inline constexpr unsigned kGreatHollowFlag = 7604;

// true / false once the expedition is loaded, nullopt while nobody can know (loading, hold, unreadable flags).
// Callers that would add something treat nullopt as "not now".
inline std::optional<bool> GreatHollowFrom(std::optional<bool> loaded, std::optional<bool> loading, std::optional<bool> flag) {
    if (!loaded || !loading || !*loaded || *loading) return std::nullopt;
    return flag;
}

}  // namespace nbl::poopreign
