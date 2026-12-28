#pragma once
// World-space effects of the Nightwatch guns and call-ins (our own shapes and textures): flashes, fire, smoke, sparks, beams, the
// lantern and the brazier, drawn in the overlay's depth-tested world pass. Render thread, inside the draw callback.
#include <cstdint>
#include <string>
#include <vector>
#include "game/camera.hpp"
#include "platform/d3d12_overlay.hpp"

namespace nbl::lab::nw_fx {
using game::Vec3;
struct Col { float r, g, b; };  // linear light, may exceed 1

void Init(const std::wstring& root);

class Scene {
public:
    explicit Scene(const game::Camera& cam, float width, float height);
    void Glow(const Vec3& at, float radius, Col c, float a);
    void Puff(const Vec3& at, float radius, float turn, Col c, float a, bool add);
    void Beam(const Vec3& a, const Vec3& b, float width, Col c, float alpha);
    void Ring(const Vec3& at, float radius, Col c, float a);          // flat on the ground
    void Blast(const Vec3& at, float radius, float age, uint32_t seed);
    void Sparks(const Vec3& at, const Vec3& out, float age, float life, int count, float speed, uint32_t seed);
    void Meteor(const Vec3& ground, float left, float size);          // `left` seconds before it lands
    void Pillar(const Vec3& foot, float radius, float t, float a);    // light from the sky onto a point
    void Spear(const Vec3& foot, float age, float life);              // one instant shot from the sky
    void Bomb(const Vec3& ground, float left, float fuse);            // heavy bomb: falls until `left` is 0, then lies there, fuse 0..1
    void Rocket(const Vec3& at, const Vec3& dir, float age, uint32_t seed);
    void Beacon(const Vec3& at, float t, bool landed);
    void Lantern(const Vec3& at, float t, float left);
    void Brazier(const Vec3& at, float t, float left);
    void Vial(const Vec3& at, float t, Col tint);                      // a reward on the ground: a small glowing flask
    void Submit();                                                    // joins what other effects drew in this frame
    static float BlastLife(float radius) { return radius > 4 ? 2.6f : 1.7f; }

private:
    struct Tri { platform::overlay::WorldVertex v[3]; float depth; };
    void Quad(const char* texture, const Vec3 (&p)[4], Col c, float a, int blend);
    void Lathe(const Vec3& at, const std::vector<std::pair<float, float>>& profile, int sides, Col c, const Vec3& lamp, float light, float alpha);
    void Bar(const Vec3& a, const Vec3& b, float r, Col c, const Vec3& lamp, float light, float alpha);
    void Face(const Vec3& a, const Vec3& b, const Vec3& c, const Vec3& n, Col col, const Vec3& lamp, float light, float alpha);
    void Solid();                                                     // sorts and writes the collected faces
    game::Camera cam_;
    platform::overlay::WorldFrame frame_;
    std::vector<Tri> solid_;
    std::string bound_;
    int blend_ = -1;
};
}  // namespace nbl::lab::nw_fx
