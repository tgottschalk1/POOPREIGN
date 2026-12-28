#include "lab/ground.hpp"
#include <cmath>
#include "lab/mc_path.hpp"
#include "platform/d3d12_overlay.hpp"

namespace nbl::lab::ground {

std::optional<float> Height(float x, float top, float z, float drop) {
    if (const auto y = platform::overlay::GroundProbe(x, top, z, drop)) return y;
    if (const auto g = mc_path::Ground(game::Vec3{x, top - drop * .5f, z}, 1.5f))
        if (g->y <= top + .1f && g->y >= top - drop - .1f && std::hypot(g->x - x, g->z - z) < 1.5f) return g->y;
    return std::nullopt;
}

}  // namespace nbl::lab::ground
