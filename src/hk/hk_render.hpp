#pragma once
// Draw-list extraction for the Hollow Knight runtime. Coordinates stay in HK
// source units; the Nightreign bridge projects them onto the arena plane.
#include "hk/hk_core.hpp"

namespace nbl::hk {

struct DrawMesh {
    std::string texture;  // texture asset id ("" = untextured)
    std::vector<Vec3> positions;
    std::vector<Vec2> uvs;  // top-left origin
    std::vector<uint16_t> indices;
    Color color;
    Blend blend = Blend::Alpha;
    float flashAmount = 0;
    Color flashColor{1, 1, 1, 1};
    int sortLayer = 0, sortOrder = 0;
    float z = 0;
    int object = 0;
};
struct DrawText {
    std::string text;
    Vec3 at;
    Color color;
    float size = 1;
};

// Scene SpriteRenderers already present in the static scenery bake.
void MarkBakedScenery(World& w);
void CollectDraws(World& w, std::vector<DrawMesh>& meshes, std::vector<DrawText>& texts, Bounds2 view);

}  // namespace nbl::hk
