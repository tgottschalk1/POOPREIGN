#pragma once
// Ground height under a point for procedural features (RoR2 StriderLegController feet; any import that needs a world
// "raycast"). Nightreign exposes no ray cast to the DLL, so the probe reads the visible scene: the game's scene depth
// (platform::overlay::GroundProbe, a few frames old), then the Sparring Grounds navmesh (lab::mc_path). nullopt when
// neither knows the spot (off screen and off the mesh): callers keep their own fallback (the body's floor).
#include <optional>
#include "game/chr.hpp"

namespace nbl::lab::ground {

// The surface under (x, z) between `top` and `top - drop` (world metres).
std::optional<float> Height(float x, float top, float z, float drop);

}  // namespace nbl::lab::ground
