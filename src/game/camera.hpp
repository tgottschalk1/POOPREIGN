#pragma once
// The game's active perspective camera (CSCamera singleton -> CSPersCam). Layout as in ELDEN RING (same engine):
// CSCamera +0x10.. four CSPersCam pointers; CSPersCam +0x10 world matrix (rows right, up, forward, position),
// +0x50 vertical fov (radians), +0x54 aspect, +0x58 far, +0x5C near. The active camera is the one near the player.
#include <array>
#include <optional>
#include <string>
#include "game/chr.hpp"

namespace nbl::game {

struct Camera {
    Vec3 right, up, forward, position;
    float fov = 0.8f, aspect = 16.f / 9.f, nearZ = 0.1f, farZ = 1000.f;
    int slot = -1;  // which CSCamera pointer it came from
};

// Active camera, or nullopt (layout not plausible / no camera yet). Call on the game thread.
std::optional<Camera> MainCamera(const Vec3* near = nullptr);
// One-line description of every camera slot (probe log).
std::string DescribeCameras();

// Screen position of a world point for a display of width x height (pixels). nullopt behind the camera.
// depth = distance along the view direction (metres).
struct Projected { float x = 0, y = 0, depth = 0; };
std::optional<Projected> Project(const Camera& c, const Vec3& p, float width, float height);

}  // namespace nbl::game
