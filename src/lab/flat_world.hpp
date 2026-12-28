#pragma once
// Effects laid out on the screen (Minecraft, Valheim, soft smoke, simple RoR2 sprites) drawn in the world pass: the game's scene
// depth hides them behind the player, walls and the ground, and they go under the HUD. As ImGui quads they lay over everything.
#include <algorithm>
#include <cmath>
#include <utility>

#include "game/camera.hpp"
#include "imgui.h"
#include "platform/d3d12_overlay.hpp"

namespace nbl::lab::flat_world {

class Batch {
public:
    Batch(const game::Camera& cam, float width, float height) : cam_(cam), w_(std::max(1.f, width)), h_(std::max(1.f, height)) {
        const float t = std::tan(cam.fov * .5f), aspect = w_ / h_;
        const float m[16] = {cam.right.x, cam.right.y, cam.right.z, t, cam.up.x, cam.up.y, cam.up.z, aspect,
                             cam.forward.x, cam.forward.y, cam.forward.z, 0, cam.position.x, cam.position.y, cam.position.z, 0};
        std::copy(std::begin(m), std::end(m), frame_.camera);
        frame_.nearZ = std::min(cam.nearZ, cam.farZ);  // the two are stored swapped
        tx_ = t * aspect; ty_ = t;
    }
    // Screen corners (pixels, as game::Project gave them), their distances and texture places.
    void Quad(unsigned long long texture, const ImVec2 (&p)[4], const float (&depth)[4], const ImVec2 (&uv)[4], ImU32 color) {
        if (!texture || !(color >> IM_COL32_A_SHIFT & 255) || frame_.vertices.size() > 60000) return;
        for (int i = 0; i < 4; ++i) if (!std::isfinite(p[i].x) || !std::isfinite(p[i].y) || !std::isfinite(depth[i]) || depth[i] < .05f) return;
        if (frame_.draws.empty() || frame_.draws.back().textures[0] != texture) {
            platform::overlay::WorldDraw d;
            d.textures[0] = texture;
            for (const int i : {0, 1, 2, 3, 4, 6, 7, 8, 16, 17}) d.material[i] = 1;
            d.material[5] = 8192;  // as the 2D layer shows it: texture x colour, no grading
            d.first = unsigned(frame_.indices.size());
            frame_.draws.push_back(d);
        }
        const auto base = unsigned(frame_.vertices.size());
        const auto part = [&](unsigned shift) { return float(color >> shift & 255) / 255.f; };
        for (int i = 0; i < 4; ++i) {
            const float x = (p[i].x / w_ * 2 - 1) * tx_ * depth[i], y = (1 - p[i].y / h_ * 2) * ty_ * depth[i], z = depth[i];
            const auto& r = cam_.right; const auto& u = cam_.up; const auto& f = cam_.forward; const auto& o = cam_.position;
            frame_.vertices.push_back({o.x + r.x * x + u.x * y + f.x * z, o.y + r.y * x + u.y * y + f.y * z, o.z + r.z * x + u.z * y + f.z * z,
                                       uv[i].x, uv[i].y, part(IM_COL32_R_SHIFT), part(IM_COL32_G_SHIFT), part(IM_COL32_B_SHIFT), part(IM_COL32_A_SHIFT)});
        }
        for (const unsigned i : {0u, 1u, 2u, 0u, 2u, 3u}) frame_.indices.push_back(base + i);
        frame_.draws.back().count += 6;
    }
    void Submit() { if (!frame_.draws.empty()) platform::overlay::AppendWorld(std::move(frame_)); }

private:
    game::Camera cam_;
    float w_, h_, tx_ = 1, ty_ = 1;
    platform::overlay::WorldFrame frame_;
};

}  // namespace nbl::lab::flat_world
