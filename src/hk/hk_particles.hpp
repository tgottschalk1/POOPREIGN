#pragma once
// Shuriken ParticleSystem subset used by Hollow Knight boss effects.
#include "hk/hk_core.hpp"

namespace nbl::hk {

struct MinMaxCurve {
    int mode = 0;  // 0 constant, 1 curve, 2 two curves, 3 two constants
    float scalar = 1, minScalar = 0;
    std::vector<std::pair<float, float>> maxKeys, minKeys;  // (time, value)
    float Evaluate(float t, float lerp) const;
};
struct MinMaxGradient {
    int mode = 0;  // 0 color, 1 gradient, 2 two colors, 3 two gradients, 4 random color
    Color minColor, maxColor;
    std::vector<std::pair<float, Color>> maxKeys, minKeys;
    Color Evaluate(float t, float lerp) const;
};

class ParticleSystemC : public Component {
public:
    std::string_view TypeName() const override { return "ParticleSystem"; }
    struct Particle {
        Vec3 position, velocity;
        float age = 0, lifetime = 1, size = 1, rotation = 0, angularVelocity = 0, random = 0;
        float rotX = 0, rotY = 0;  // degrees: Unity 3D start rotation / separate-axes rotation over lifetime (mesh particles)
        float ratioY = 1, ratioZ = 1;  // 3D start size: y / x and z / x (size holds x)
        Color color;
        int frame = 0;
    };
    // main
    float duration = 5, simulationSpeed = 1;
    bool looping = true, prewarm = false, playOnAwake = true, worldSpace = false;
    MinMaxCurve startDelay, startLifetime, startSpeed, startSize, startRotation, gravityModifier;
    MinMaxGradient startColor;
    int maxParticles = 1000;
    int scalingMode = 1;  // ParticleSystemScalingMode: Hierarchy, Local, Shape (size unscaled)
    // emission
    bool emissionEnabled = true;
    MinMaxCurve rateOverTime, rateOverDistance;
    struct Burst { float time; int minCount, maxCount; int cycles; float interval; };
    std::vector<Burst> bursts;
    // shape
    bool shapeEnabled = false;
    int shapeType = 0;
    float shapeRadius = 1, shapeAngle = 25, shapeArc = 360, radiusThickness = 1;
    Vec3 shapeBox{1, 1, 1}, shapePosition, shapeRotation, shapeScale{1, 1, 1};
    bool randomDirection = false;
    std::vector<Vec3> shapeVertices, shapeNormals;
    std::vector<std::array<int,3>> shapeTriangles;
    std::vector<float> shapeAreas;
    // modules
    bool velocityEnabled = false; MinMaxCurve velX, velY, velZ; bool velWorld = false;
    bool limitEnabled = false; MinMaxCurve limitMagnitude; float dampen = 0;
    bool forceEnabled = false; MinMaxCurve forceX, forceY, forceZ;
    // CollisionModule, World type: the host supplies the floor height (simulation space) - RoR2 debris bounces on
    // the ground under the fight. No floor: no collision.
    bool collideWorld = false; MinMaxCurve collisionBounce, collisionDampen, collisionLifetimeLoss;
    bool hasFloor = false; float floorY = 0;
    bool colorEnabled = false; MinMaxGradient colorOverLifetime;
    bool sizeEnabled = false; MinMaxCurve sizeOverLifetime;
    bool rotationEnabled = false; MinMaxCurve rotationOverLifetime;
    bool rotation3D = false, rotationSeparate = false;  // InitialModule.rotation3D, RotationModule.separateAxes
    MinMaxCurve startRotationX, startRotationY, rotationX, rotationY;
    bool sheetEnabled = false; int tilesX = 1, tilesY = 1, sheetAnimation = 0, sheetRow = 0; MinMaxCurve frameOverTime, startFrame; int sheetCycles = 1;
    bool noiseEnabled = false; float noiseStrength = 0, noiseFrequency = .5f;
    // renderer
    bool rendererEnabled = true;
    int renderMode = 0;  // 0 billboard, 1 stretched, 2 horizontal, 3 vertical, 4 mesh
    // renderMode 4: the renderer's mesh (exported world "meshes"), drawn per particle by lab/ror2_fx
    std::vector<Vec3> meshVertices;
    std::vector<Vec2> meshUvs;
    std::vector<int> meshIndices;
    std::vector<MaterialInst> materials;
    int sortingLayer = 0, sortingOrder = 0;
    float lengthScale = 2, velocityScale = 0, maxParticleSize = .5f;
    bool size3D = false; MinMaxCurve startSizeY, startSizeZ;  // InitialModule size3D
    Vec3 pivot{};       // ParticleSystemRenderer.pivot, in particle sizes (quad / mesh offset in the particle's frame)
    int alignment = 0;  // ParticleSystemRenderSpace: View, World, Local, Facing, Velocity

    // runtime
    std::vector<Particle> particles;
    bool playing = false, emitting = false;
    float time = 0, emitAccumulator = 0, delayLeft = 0;
    Vec3 lastPosition;
    std::vector<int> burstFired;
    float rateOverride = -1;  // ParticleSystem.emissionRate setter
    bool isPlaying() const { return playing; }
    void Play();
    void Stop(bool clear = false);
    void Clear() { particles.clear(); }
    void Emit(int count);
    void Simulate(float dt);
    void OnEnable() override;
    void OnDisable() override;
    void Update() override;
    void Load(const json& data, const json* renderer, World& world);
private:
    void EmitOne();
};

}  // namespace nbl::hk
