#pragma once
// Pathfinding for the Minecraft controller: Minecraft's PathFinder (A* over nodes, the same visited-node budget
// followRange x 16, PathNavigation following a node list) run over the game's own navigation mesh of the Sparring
// Grounds (m10_00_00_00.nvmhktbnd -> tools/minecraft/mc_navmesh.py -> mod/minecraft/navmesh_m10.json, polygons in the
// warp frame) instead of a block grid, then string-pulled through the polygon portals. Live positions convert through
// arena2d's warp-frame shift (Havok re-centres); without a known frame or off the mesh the callers walk straight.
#include <optional>
#include <string>
#include <vector>
#include "game/chr.hpp"

namespace nbl::lab::mc_path {

void Init(const std::wstring& root);
// A route from `from` to `to` (live Havok positions): waypoints after `from`, the last one at `to` (or the mesh point
// nearest it). False when the mesh, the frame or a node on it is not available, or the budget runs out.
bool Find(const game::Vec3& from, const game::Vec3& to, int maxVisited, std::vector<game::Vec3>& out);
// The walkable surface under / near (x, z) within `radius` metres (live): for teleport destinations.
std::optional<game::Vec3> Ground(const game::Vec3& near, float radius);

}  // namespace nbl::lab::mc_path
