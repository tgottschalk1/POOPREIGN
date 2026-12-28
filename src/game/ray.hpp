#pragma once
// First hit of a segment on the game's collision, through the game's own CSPhysWorld ray cast (Nightreign 1.3.3 only).
// Found offline and unproven in the game: every step is checked, and nullopt covers all failures ("no wall found").
#include <cstdint>
#include <optional>
#include <string>
#include <vector>
#include "game/chr.hpp"

namespace nbl::game::ray {

struct Hit { Vec3 at; float distance = 0; uint32_t surface = 0; };  // surface: the engine's shape id, meaning not decoded

// Looks for a collision filter that meets the ground at the player's feet and not the player's own body. Must succeed once before
// Cast works. The calling thread becomes the only one allowed to cast: call it from the game tick. `all`: also try the small filters
// when the game's own one fits (to compare them).
bool Calibrate(const Vec3& feet, bool all = false);
std::optional<Hit> Cast(const Vec3& from, const Vec3& to);                       // calibrated filter
std::optional<Hit> CastWith(uint32_t filter, const Vec3& from, const Vec3& to);  // any filter (lab)
const std::vector<uint32_t>& Filters();  // the filters that met the ground, best first
std::string State();                     // one line for the log, with the reason of the last refusal

}  // namespace nbl::game::ray
