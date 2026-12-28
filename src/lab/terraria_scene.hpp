#pragma once
// The scenery of a Terraria fight (docs/TERRARIA_SCENE.md): sky, far pictures, walls, tiles, props, liquid, light, particles.
// Built once per arena, then composed for a camera into plain triangles. No game or D3D dependencies: tested offline
// (TerrariaTests --scene draws a picture from the same triangles). Lengths are source pixels, y down.
#include <array>
#include <cstdint>
#include <functional>
#include <memory>
#include <string>
#include <vector>
#include "lab/terraria_core.hpp"

namespace nbl::lab::terraria::scene {
using Rgb = std::array<float, 3>;   // 0..1 as shown on the screen (sRGB)
using Rgba = std::array<float, 4>;
struct Src { float x = 0, y = 0, w = 0, h = 0; };  // w 0: the whole sheet

struct Body { std::string sheet; Src src; float x = .7f, y = .2f, scale = 1; };
struct Glow { float x = 0, y = 0, radius = 100, flicker = 0; Rgb color{1, .8f, .5f}; };
struct Background { std::string sheet; Src src; float parallax = .2f, baseY = 0, scale = 1; bool repeat = true; Rgba color{1, 1, 1, 1}; };
struct Prop { std::string sheet; Src src; float x = 0, y = 0, sway = 0; bool front = false; Rgba color{1, 1, 1, 1}; };  // sway: px at the top edge
struct Liquid { float x = 0, y = 0, w = 0, h = 0; int kind = 0; };  // 0 water, 1 lava, 2 honey
struct Ambient { int kind = 0; float rate = 1; };                    // index into kAmbient
inline constexpr std::array<const char*, 8> kAmbient{"leaves", "snow", "embers", "spores", "bubbles", "dust", "rain", "petals"};

struct Desc {
    bool given = false;             // false: no usable scene.json, the plain sky below
    int boss = 0; std::string theme; bool day = false;
    float floorY = 0, centreX = 0, halfWidth = 0;
    Rgb top{.06f, .08f, .23f}, bottom{.41f, .46f, .74f}; bool stars = true; Body body;
    Rgb ambient{1, 1, 1}; std::vector<Glow> glow;
    std::vector<Background> backgrounds; std::vector<Prop> props; std::vector<Liquid> liquid; std::vector<Ambient> particles;
};
// Never throws. A broken text gives {given = false} and the reason; single bad entries are left out.
Desc Parse(const std::string& text, int boss, std::string& why);
Desc Load(const std::wstring& file, int boss, std::string& why);
Desc Plain(bool day);

// Where the camera stands: middle of the picture and half its size, in source pixels.
struct Camera { float x = 0, y = 0, halfW = 0, halfH = 0; };
struct Vertex { float x, y, depth, u, v, r, g, b, a; };  // depth: metres behind the fight's plane; r g b linear light for the world pass
struct Batch { int sheet = -1; bool add = false; unsigned first = 0, count = 0; };  // sheet -1: no texture
struct Mesh { std::vector<Vertex> vertices; std::vector<unsigned> indices; std::vector<Batch> batches; int waiting = 0; size_t ground = 0; };  // ground: the first batch of the solid tiles
// waiting: quads in view drawn as plain colour

class Scene {
public:
    // `grid` may be empty (still loading): then a plain floor at desc.floorY.
    Scene(const ArenaGrid& grid, Desc desc);
    const std::vector<std::string>& Sheets() const { return sheets_; }
    const Desc& Description() const { return desc_; }
    size_t Tiles() const { return tiles_; }
    // `sizes[i]` belongs to Sheets()[i]; width 0 = not there yet, its quads become plain coloured ones. Reuses `out`'s memory.
    void Compose(const Camera& camera, float time, const std::vector<Size>& sizes, Mesh& out) const;
private:
    struct Quad { float x[4], y[4], u[4], v[4]; Rgb light[4]; Rgb plain; float a; };  // uv in texels
    struct Layer { int sheet; float depth; std::vector<Quad> quads; };                // quads sorted by their top edge
    int Sheet(const std::string& name);
    Rgb LightAt(float x, float y, float shade) const;
    void Compose(const Layer& layer, const Camera& camera, const std::vector<Size>& sizes, Mesh& out) const;
    Desc desc_; std::vector<std::string> sheets_; std::vector<Layer> walls_, solid_;
    std::vector<int> backgrounds_, props_; int body_ = -1; size_t tiles_ = 0;
};
// The world pass brightens and compresses what it draws (ACES); these give the vertex colour that shows as wanted.
float ShownAs(float srgb);          // plain colour
float LitBy(float level);           // factor for a texture: a middle tone comes out `level` times as bright
float Tone(float linear);           // what the pass does to a grey
}  // namespace nbl::lab::terraria::scene
