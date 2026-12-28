#include "lab/ror2_fx.hpp"

#include <imgui.h>
#include <nlohmann/json.hpp>

#include <algorithm>
#include <cmath>
#include <filesystem>
#include <functional>
#include <fstream>
#include <map>
#include <memory>
#include <optional>
#include <mutex>
#include <set>
#include <unordered_map>
#include <vector>

#include "game/camera.hpp"
#include "hk/hk_behaviours.hpp"
#include "hk/hk_particles.hpp"
#include "lab/ground.hpp"
#include "platform/d3d12_overlay.hpp"
#include "platform/log.hpp"

namespace nbl::lab::ror2fx {
namespace {
namespace fs = std::filesystem;
using hk::Color;
using hk::GameObject;

constexpr float kDeg = 57.29578f;

class NullHost final : public hk::Host {
public:
    void Log(const std::string& text) override { platform::log::Info("ror2fx: {}", text); }
    void PlayOneShot(const std::string&, float, float, hk::Vec3) override {}
    int PlaySource(const std::string&, float, float, bool, hk::Vec3) override { return 0; }
    void StopSource(int) override {}
    bool SourcePlaying(int) override { return false; }
    void SetSourceVolume(int, float) override {}
    void SetSourcePitch(int, float) override {}
};

struct Character {
    std::string key;
    fs::path dir;
    NullHost host;
    std::unique_ptr<hk::World> world;
    std::unordered_map<std::string, std::string> effects;  // prefab name -> object id
};

struct Instance {
    Character* owner = nullptr;
    GameObject* root = nullptr;
    float age = 0;
    bool stopped = false;
    float scale = 1;
    // SetLine override (lasers)
    bool line = false;
    hk::Vec3 lineFrom, lineTo;
    std::vector<hk::Vec3> linePts;  // SetLinePoints: the whole polyline (empty: lineFrom -> lineTo)
    bool persistent = false;        // body part (Dunestrider leg): no 20 s cap, its controller kills it
    float lineWidth = 0;
    // Tracer
    bool tracer = false, arrived = false;
    hk::Vec3 start, normal;
    float total = 0, traveled = 0, speed = 1, length = 1;
    GameObject *head = nullptr, *tail = nullptr;
    // RoR2 DestroyOnTimer components in the instance: (object, duration); the root's ends the whole effect
    std::vector<std::pair<GameObject*, float>> timers;
};
// Line overrides by effect root (Collect looks them up per LineRenderer).
std::unordered_map<const GameObject*, Instance*> g_lineOwner;
// Body/world size factor per live effect root: applied when quads are built (offsets from the anchor and
// particle sizes), so every Unity scaling mode (Hierarchy / Local / Shape) shrinks with the Nightreign body.
// body: the Nightreign body's size factor (all systems); effect: RoR2's EffectData.scale on the root (applyScale),
// which follows each system's Unity scalingMode.
struct RootScale { float body = 1, effect = 1; };
std::unordered_map<const GameObject*, RootScale> g_rootScale;
std::unordered_map<const GameObject*, float> g_rootAge;  // effect age per live root (LightIntensityCurve clock)
std::optional<float> g_ground;

// Draw snapshot (game thread -> render thread). Textures are resolved to overlay ids on the render thread.
struct SnapDraw {
    std::wstring textures[5];
    float material[32] = {};  // [28..31]: effect light: RGB at the draw (w 0), or RGB x intensity + range (w > 0)
    bool grey = false;        // unset FX shader slots sample Unity's default grey
    float light[4] = {};      // w > 0: that light's position (per-pixel attenuation x N.L)
    int blend = 0;
    unsigned first = 0, count = 0;
};
struct Snapshot {
    float camera[16] = {};
    float nearZ = 0;
    std::vector<platform::overlay::WorldVertex> vertices;
    std::vector<unsigned> indices;
    std::vector<SnapDraw> draws;
};

fs::path g_root;
std::map<std::string, std::unique_ptr<Character>> g_chars;
std::set<std::string> g_missing;
std::unordered_map<int, Instance> g_instances;
int g_next = 1;
float g_time = 0;
struct DemoSpawn { std::string key, effect; game::Vec3 at; float yaw, scale, period, left, next; };
std::vector<DemoSpawn> g_demos;
std::mutex g_snapMutex;
std::shared_ptr<const Snapshot> g_snapshot;

// FromSoft bodies face -Z (facing yaw = atan2(-dx, -dz)); Unity effect prefabs face +Z: turn them half a revolution.
hk::Quat Orientation(float yaw, float pitch) { return hk::Quat::Euler({-pitch * kDeg, yaw * kDeg + 180.f, 0}); }

float F(const hk::MaterialDef& m, const char* name, float fallback) {
    const auto it = m.floats.find(name);
    return it == m.floats.end() ? fallback : it->second;
}

// Unity _SrcBlend/_DstBlend -> world pass blend mode.
int BlendMode(const hk::MaterialDef& m) {
    const int src = int(F(m, "_SrcBlend", 5)), dst = int(F(m, "_DstBlend", 10));
    if (dst == 1) return src == 1 ? 3 : 1;  // One: additive
    if (src == 1) return 2;                  // premultiplied
    return 0;
}

std::wstring TexturePath(const Character& c, const std::string& textureId) {
    if (textureId.empty() || !c.world) return {};
    const auto it = c.world->textures.find(textureId);
    if (it == c.world->textures.end() || it->second.file.empty()) return {};
    return (c.dir / L"textures" / (fs::path(it->second.file).stem().wstring() + L".etdi")).wstring();
}

// Shaders drawn by the world pass (not: Distortion screen refraction, deferred decals, the lit surfaces FillLit owns).
// Cloud Intersection Remap reads the game's scene depth (d3d12_overlay scene-depth capture).
bool Drawable(const hk::MaterialDef& m) {
    const std::string& sh = m.shader;
    if (sh.find("Distortion") != std::string::npos || sh.find("Decal") != std::string::npos ||
        sh.find("Deferred") != std::string::npos || sh == "Standard") return false;
    return true;
}

// RoR2 renders in linear light: particle / line / light colours and non-HDR material colours are sRGB in the data,
// [HDR] tints (_TintColor of the Hopoo FX shaders, _EmissionColor) are linear already.
Color Lin(Color c) {
    const auto f = [](float v) { return v <= .04045f ? v / 12.92f : std::pow((v + .055f) / 1.055f, 2.4f); };
    return {f(c.r), f(c.g), f(c.b), c.a};
}

void FillMaterial(const Character& c, const hk::MaterialDef& m, SnapDraw& d) {
    const auto slot = [&](const char* name) -> const hk::MaterialDef::Slot* {
        const auto it = m.slots.find(name);
        return it == m.slots.end() ? nullptr : &it->second;
    };
    const bool solid = m.shader.find("Solid Parallax") != std::string::npos;
    const auto* main = slot("_MainTex");
    if (solid && (!main || main->texture.empty())) main = slot("_Height1");
    const auto* c1 = slot("_Cloud1Tex");
    const auto* c2 = slot("_Cloud2Tex");
    const auto* remap = slot("_RemapTex");
    d.textures[0] = main ? TexturePath(c, main->texture) : std::wstring();
    const auto* normal = slot("_NormalTex");
    const bool opaqueRemap = m.shader.find("Opaque Cloud Remap") != std::string::npos;
    d.textures[1] = c1 ? TexturePath(c, c1->texture) : std::wstring();
    d.textures[4] = opaqueRemap && normal ? TexturePath(c, normal->texture) : std::wstring();
    d.textures[2] = c2 ? TexturePath(c, c2->texture) : std::wstring();
    d.textures[3] = remap ? TexturePath(c, remap->texture) : std::wstring();
    const bool cloudRemap = m.shader.find("Cloud Remap") != std::string::npos;
    const bool opaque = m.shader.find("Opaque Cloud Remap") != std::string::npos;
    const bool legacyAdditive = m.shader.find("Particles/Additive") != std::string::npos;
    const bool intersection = m.shader.find("Intersection Remap") != std::string::npos;
    Color tint{1, 1, 1, 1};
    if (auto it = m.colors.find("_TintColor"); it != m.colors.end()) tint = it->second;
    else if (auto it2 = m.colors.find("_Color"); it2 != m.colors.end()) tint = Lin(it2->second);
    if (legacyAdditive) tint = Lin(tint);
    d.grey = cloudRemap || intersection;  // unset slots are Unity's default grey, not white
    Color scroll{0, 0, 0, 0};
    if (auto it = m.colors.find("_CutoffScroll"); it != m.colors.end()) scroll = it->second;
    unsigned flags = 0;
    if (intersection) {
        flags = 512 | (remap ? 0 : 2);
    } else if (cloudRemap) {
        if (F(m, "_CloudsOn", 0) > .5f && !opaque) flags |= 1;
        if (F(m, "_DisableRemapOn", 0) > .5f) flags |= 2;
        if (F(m, "_VertexColorOn", 1) > .5f) flags |= 4;
        if (F(m, "_VertexAlphaOn", 0) > .5f) flags |= 8;
        if (opaque) flags |= 32;
        else if (F(m, "_CloudOffsetOn", 0) > .5f) flags |= 4096;
    } else if (legacyAdditive) {
        flags = 16;
    } else {
        flags = 2 | 4;  // other shaders: tinted texture alpha x vertex colour
    }
    float* p = d.material;
    p[0] = tint.r; p[1] = tint.g; p[2] = tint.b; p[3] = tint.a;
    p[4] = F(m, "_ExternalAlpha", 1); p[5] = float(flags); p[6] = F(m, "_Fade", 1); p[7] = F(m, "_Boost", 1);
    p[8] = cloudRemap ? F(m, "_AlphaBoost", 1) : 1.f; p[9] = cloudRemap ? F(m, "_AlphaBias", 0) : 0;
    p[10] = opaque ? F(m, "_Cutoff", F(m, "_AlphaThreshold", 0)) : F(m, "_AlphaThreshold", 0);
    if (flags & 4096) p[10] = F(m, "_DistortionStrength", 0);
    p[11] = opaque && normal ? F(m, "_NormalStrength", 1) : 0;
    if (opaque) {  // the shader's emission output, packed (this branch reads neither _Fade nor _Boost)
        Color e{0, 0, 0, 1};
        if (auto it = m.colors.find("_EmissionColor"); it != m.colors.end()) e = it->second;
        const float k = std::max({e.r, e.g, e.b, 0.f});
        const auto q = [&](float v) { return k > 0 ? std::floor(std::clamp(v / k, 0.f, 1.f) * 255.f + .5f) : 0.f; };
        p[6] = q(e.r) + q(e.g) * 256.f + q(e.b) * 65536.f;
        p[7] = k;
    }
    p[12] = scroll.r; p[13] = scroll.g; p[14] = scroll.b; p[15] = scroll.a;
    if (intersection) {  // p2: _AlphaBoost, _IntersectionStrength, _InvFade, _SoftPower (rim: vertex red, per mesh vertex)
        p[8] = F(m, "_AlphaBoost", 1); p[9] = F(m, "_IntersectionStrength", 1); p[10] = F(m, "_InvFade", 0); p[11] = F(m, "_SoftPower", 1);
    }
    auto st = [&](const hk::MaterialDef::Slot* s, int at) {
        p[at] = s ? s->scale[0] : 1; p[at + 1] = s ? s->scale[1] : 1; p[at + 2] = s ? s->offset[0] : 0; p[at + 3] = s ? s->offset[1] : 0;
    };
    st(main, 16); st(c1, 20); st(c2, 24);
    if (solid) {
        // Flat relief on mesh UVs, linear HDR tint and a narrow alpha ramp for cutouts.
        if (const auto t = m.colors.find("_Color"); t != m.colors.end()) {
            p[0] = t->second.r; p[1] = t->second.g; p[2] = t->second.b;
        }
        if (F(m, "_ClipOn", 0) > .5f) {
            p[8] = 16.f; p[9] = .5f - 16.f * F(m, "_Cutoff", .5f);
        }
    }
    d.blend = opaque ? 0 : legacyAdditive ? 1 : BlendMode(m);
    if (intersection) {  // this shader's blend state reads _SrcBlendFloat / _DstBlendFloat
        const int src = int(F(m, "_SrcBlendFloat", 1)), dst = int(F(m, "_DstBlendFloat", 1));
        d.blend = dst == 1 ? (src == 1 ? 3 : 1) : src == 1 ? 2 : 0;
    }
}

// RoR2's lit surfaces (Hopoo deferred Standard: projectile models, pot shards) drawn unlit-opaque: albedo x tint x the
// vertex colour, which carries a fixed sun's Lambert term (no scene lighting / depth in the world pass).
// Approximate vertex texture displacement with scrolling waves in local space.
struct VertexOffset {
    float amount = 0, phase1 = 0, phase2 = 0;
    explicit VertexOffset(const hk::MaterialDef& mat) {
        if (F(mat, "_VertexOffsetOn", 0) <= .5f) return;
        amount = F(mat, "_OffsetAmount", 0);
        if (auto t = mat.colors.find("_CutoffScroll"); t != mat.colors.end()) {
            phase1 = g_time * (t->second.r + t->second.g) * .31415927f;
            phase2 = g_time * (t->second.b - t->second.a) * .31415927f;
        }
    }
    hk::Vec3 Apply(hk::Vec3 v, hk::Vec3 n) const {
        if (!amount) return v;
        const float len = n.Length();
        if (len < 1e-6f) return v;
        const float ripple = std::sin(7.f * v.x + 5.f * v.y + phase1) *
                             std::sin(6.f * v.z - 4.f * v.y + phase2);
        return v + n * (.5f * amount * ripple / len);
    }
};

bool LitMaterial(const hk::MaterialDef& m) {
    return m.shader.find("Deferred") != std::string::npos || m.shader.find("Standard") != std::string::npos;
}
void FillLit(const Character& c, const hk::MaterialDef& mat, SnapDraw& d) {
    float* p = d.material;
    Color tint{1, 1, 1, 1};
    if (auto t = mat.colors.find("_Color"); t != mat.colors.end()) tint = Lin(t->second);
    auto main = mat.slots.find("_MainTex");
    // Triplanar Terrain Blend (Mithrix's moon rock pillars) has no _MainTex: its side texture on the mesh's own UVs
    for (const char* alt : {"_RedChannelSideTex", "_GreenChannelTex", "_BlueChannelTex"})
        if (main == mat.slots.end()) main = mat.slots.find(alt);
    const bool hasMain = main != mat.slots.end();
    d.textures[0] = hasMain ? TexturePath(c, main->second.texture) : std::wstring();
    p[0] = tint.r; p[1] = tint.g; p[2] = tint.b; p[3] = 1; p[4] = 1; p[5] = float(64 | (d.textures[0].empty() ? 128 : 0)); p[6] = 1; p[7] = 1; p[8] = .25f;
    p[16] = hasMain ? main->second.scale[0] : 1; p[17] = hasMain ? main->second.scale[1] : 1;
    p[18] = hasMain ? main->second.offset[0] : 0; p[19] = hasMain ? main->second.offset[1] : 0;
    p[20] = p[21] = p[24] = p[25] = 1;
    d.blend = 0;
    if (const auto ramp = mat.slots.find("_FresnelRamp"); F(mat, "_FEON", 0) > .5f && ramp != mat.slots.end()) {
        d.textures[3] = TexturePath(c, ramp->second.texture);
        if (!d.textures[3].empty()) {
            p[5] = float(unsigned(p[5]) | 256);
            p[9] = F(mat, "_FresnelBoost", 1); p[10] = F(mat, "_FresnelPower", 1);
        }
    }
}
// Cloud Remap FRESNEL: 1 - N.V (positive _FresnelPower) or N.V (negative), to the power's size; 1 without the switch.
float RemapFresnel(const hk::MaterialDef& m) {
    return m.shader.find("FX/Cloud Remap") != std::string::npos && F(m, "_FresnelOn", 0) > .5f ? F(m, "_FresnelPower", 0) : 0.f;
}
float FresnelFactor(float power, const hk::Vec3& n, const hk::Vec3& toCamera) {
    const float nl = n.Length(), vl = toCamera.Length();
    if (power == 0 || nl < 1e-6f || vl < 1e-6f) return 1.f;
    const float nv = (n.x * toCamera.x + n.y * toCamera.y + n.z * toCamera.z) / (nl * vl);
    return std::pow(std::clamp(power > 0 ? 1.f - nv : nv, 0.f, 1.f), std::abs(power));
}
bool FresnelLit(const SnapDraw& d) { return (unsigned(d.material[5]) & 256) != 0; }
bool IntersectionDraw(const SnapDraw& d) { return (unsigned(d.material[5]) & 512) != 0; }

bool Alive(const Instance& inst) {
    if (!inst.root || inst.root->destroyed) return false;
    if (inst.line || (inst.tracer && !inst.arrived)) return true;
    bool any = false;
    std::function<void(GameObject*)> walk = [&](GameObject* g) {
        if (any || g->destroyed) return;
        if (auto* ps = g->Get<hk::ParticleSystemC>(); ps && g->ActiveInHierarchy() && (ps->isPlaying() || !ps->particles.empty())) any = true;
        // a projectile ghost's model / trail keeps it alive until its controller kills it (the Clay pot ghost was
        // removed 0.1 s after launch: its flames had not started and meshes / trails did not count)
        if (auto* mr = g->Get<hk::MeshRendererC>(); mr && mr->enabled && !mr->meshIndices.empty() && g->ActiveInHierarchy()) any = true;
        if (auto* tr = g->Get<hk::TrailRendererC>(); tr && (!tr->points.empty() || (tr->emitting && g->ActiveInHierarchy()))) any = true;
        for (auto* ch : g->children) walk(ch);
    };
    walk(inst.root);
    return any;
}

// RoR2 LightScaleFromParent.Start: range x the light's lossy scale (EffectComponent.applyScale: the blast radius).
// The effect scale lives outside the transforms here (g_rootScale), so it joins the lossy scale explicitly.
float LightRangeScale(GameObject* g, const RootScale& rk) {
    for (auto& comp : g->components)
        if (auto* gb = dynamic_cast<hk::GenericBehaviour*>(comp.get()); gb && gb->type == "LightScaleFromParent") {
            const hk::Vec3 ls = g->LossyScale();
            return rk.effect * std::max({std::abs(ls.x), std::abs(ls.y), std::abs(ls.z)});
        }
    return 1.f;
}

// A Light's intensity now: its LightIntensityCurve over the effect's age (timeMax, loop).
float LightNow(GameObject* g, const hk::LightC& light, GameObject* root) {
    float intensity = light.intensity;
    for (auto& comp : g->components)
        if (auto* gb = dynamic_cast<hk::GenericBehaviour*>(comp.get()); gb && gb->type == "LightIntensityCurve") {
            const auto ag = g_rootAge.find(root);
            const float timeMax = std::max(1e-3f, gb->data.value("timeMax", 5.f));
            float t = (ag == g_rootAge.end() ? 0.f : ag->second) / timeMax;
            t = gb->data.value("loop", 0) ? t - std::floor(t) : std::min(t, 1.f);
            float v = 1;
            const auto keys = gb->data.value("curve", nlohmann::json::object()).value("m_Curve", nlohmann::json::array());
            if (!keys.empty()) {
                v = keys.back().value("value", 1.f);
                for (size_t i = 0; i < keys.size(); i++)
                    if (t <= keys[i].value("time", 0.f)) {
                        if (i == 0) { v = keys[0].value("value", 1.f); break; }
                        const float t0 = keys[i - 1].value("time", 0.f), t1 = keys[i].value("time", 0.f);
                        const float f = t1 > t0 ? (t - t0) / (t1 - t0) : 0;
                        v = keys[i - 1].value("value", 1.f) + (keys[i].value("value", 1.f) - keys[i - 1].value("value", 1.f)) * f;
                        break;
                    }
            }
            intensity *= std::max(0.f, v);
        }
    return intensity;
}

// Value of an exported AnimationCurve, linear between its keys.
float CurveAt(const nlohmann::json& curve, float t) {
    const auto keys = curve.value("m_Curve", nlohmann::json::array());
    if (keys.empty()) return 1;
    if (t <= keys.front().value("time", 0.f)) return keys.front().value("value", 1.f);
    for (size_t i = 1; i < keys.size(); i++) {
        const float t0 = keys[i - 1].value("time", 0.f), t1 = keys[i].value("time", 0.f);
        if (t > t1) continue;
        const float f = t1 > t0 ? (t - t0) / (t1 - t0) : 1.f;
        return keys[i - 1].value("value", 1.f) * (1 - f) + keys[i].value("value", 1.f) * f;
    }
    return keys.back().value("value", 1.f);
}

// Ground decals (slam cracks, acid pools): the box's footprint as a grid laid on the ground, drawn through the Cloud Remap
// path with the decal's mask as its main texture. The heights are sampled once and again when the decal moves.
constexpr int kDecalCells = 6;
struct DecalGround { hk::Vec3 at; float age = -1; std::vector<float> y; };
std::unordered_map<const GameObject*, DecalGround> g_decalGround;

hk::MaterialDef DecalMaterial(const hk::MaterialDef& m) {
    hk::MaterialDef d = m;
    d.shader = "Cloud Remap (decal)";
    if (const auto it = m.slots.find("_MaskTex"); it != m.slots.end()) d.slots["_MainTex"] = it->second;
    d.floats["_CloudsOn"] = F(m, "_CloudOn", 0);
    d.floats["_VertexColorOn"] = 1;
    d.floats["_SrcBlend"] = F(m, "_DecalSrcBlend", 1);
    d.floats["_DstBlend"] = F(m, "_DecalDstBlend", 10);
    // The HDR colours reach 767 and were made for another light setup: keep the hue, cap the strength (an estimate).
    Color c{1, 1, 1, 1};
    if (const auto it = m.colors.find("_Color"); it != m.colors.end()) c = it->second;
    const float k = std::max({c.r, c.g, c.b, 2.f}) / 2.f;
    d.colors["_TintColor"] = Color{c.r / k, c.g / k, c.b / k, 1};
    return d;
}

// Camera-facing (or velocity-stretched) quads for every live particle of one character world.
void Collect(const Character& c, const game::Camera& cam, Snapshot& snap) {
    const hk::Vec3 right{cam.right.x, cam.right.y, cam.right.z}, up{cam.up.x, cam.up.y, cam.up.z},
        fwd{cam.forward.x, cam.forward.y, cam.forward.z};
    struct Item { float depth; SnapDraw draw; std::vector<platform::overlay::WorldVertex> v; std::vector<unsigned> idx; };  // idx empty: quads
    std::vector<Item> items;
    // The effects' own point lights light RoR2's deferred surfaces (Opaque Cloud Remap smoke, Standard meshes): the
    // Greater Wisp's pink-white explosion smoke reads mint green under its green flash. Unity built-in point light:
    // colour x intensity x 1 / (1 + 25 r^2) (faded to 0 at the range), r = distance / range; evaluated per draw.
    struct FxLight { hk::Vec3 at; float rgb[3]; float range; };
    std::vector<FxLight> lights;
    for (const auto& o : c.world->objects) {
        GameObject* g = o.get();
        if (g->destroyed || g->prefabAsset || !g->ActiveInHierarchy()) continue;
        auto* light = g->Get<hk::LightC>();
        if (!light || !light->enabled || light->lightType == 1 || light->range <= 0) continue;
        GameObject* root = g;
        while (root->parent) root = root->parent;
        const auto rs = g_rootScale.find(root);
        const float k = rs == g_rootScale.end() ? 1.f : rs->second.body;
        const float in = LightNow(g, *light, root);
        const hk::Vec3 a = root->Position(), p = g->Position();  // drawn positions scale around the effect root
        const hk::Vec3 at{a.x + (p.x - a.x) * k, a.y + (p.y - a.y) * k, a.z + (p.z - a.z) * k};
        const Color lc = Lin(light->color);  // GraphicsSettings.lightsUseLinearIntensity
        if (in > .01f) lights.push_back({at, {lc.r * in, lc.g * in, lc.b * in},
                                         light->range * k * LightRangeScale(g, rs == g_rootScale.end() ? RootScale{} : rs->second)});
    }
    // Lit surfaces per vertex: the fixed sun's Lambert term plus each effect light's attenuation x N.L (the Titan's
    // fist is lit red from its glow below, not washed flat red).
    const float sunL = std::sqrt(.35f * .35f + .85f * .85f + .25f * .25f);
    const hk::Vec3 sunDir{.35f / sunL, .85f / sunL, .25f / sunL};
    const auto litVertex = [&](hk::Vec3 at, hk::Vec3 n, float out[3]) {
        const float sh = .15f + .35f * std::max(0.f, n.x * sunDir.x + n.y * sunDir.y + n.z * sunDir.z);
        out[0] = out[1] = out[2] = sh;
        for (const auto& l : lights) {
            hk::Vec3 dv{l.at.x - at.x, l.at.y - at.y, l.at.z - at.z};
            const float d2 = dv.x * dv.x + dv.y * dv.y + dv.z * dv.z, r2 = d2 / (l.range * l.range);
            if (r2 >= 1) continue;
            const float dl = std::sqrt(std::max(d2, 1e-8f));
            const float ndl = std::max(0.f, (n.x * dv.x + n.y * dv.y + n.z * dv.z) / dl);
            const float att = 1.f / (1.f + 25.f * r2) * std::min(1.f, 5.f * (1.f - r2)) * ndl;
            for (int i = 0; i < 3; i++) out[i] += l.rgb[i] * att;
        }
    };
    const auto lightAt = [&](hk::Vec3 at, SnapDraw& d) {
        float sum[3] = {0, 0, 0};
        for (const auto& l : lights) {
            const hk::Vec3 dv{at.x - l.at.x, at.y - l.at.y, at.z - l.at.z};
            const float r2 = (dv.x * dv.x + dv.y * dv.y + dv.z * dv.z) / (l.range * l.range);
            if (r2 >= 1) continue;
            const float att = 1.f / (1.f + 25.f * r2) * std::min(1.f, 5.f * (1.f - r2)) * .5f;  // .5: mean N.L over a billboard
            for (int i = 0; i < 3; i++) sum[i] += l.rgb[i] * att;
        }
        d.material[28] = sum[0]; d.material[29] = sum[1]; d.material[30] = sum[2]; d.material[31] = 0;
        if ((unsigned(d.material[5]) & 64) && !(unsigned(d.material[5]) & 256)) d.material[28] = d.material[29] = d.material[30] = 0;
        // Opaque Cloud Remap smoke: the strongest light at this system, lit per pixel in the shader
        if (unsigned(d.material[5]) & 32) {
            const FxLight* best = nullptr;
            float bestW = 0;
            for (const auto& l : lights) {
                const hk::Vec3 dv{at.x - l.at.x, at.y - l.at.y, at.z - l.at.z};
                const float r2 = (dv.x * dv.x + dv.y * dv.y + dv.z * dv.z) / (l.range * l.range);
                const float w = r2 < 1.5f ? (l.rgb[0] + l.rgb[1] + l.rgb[2]) / (1.f + 25.f * r2) : 0.f;
                if (w > bestW) { bestW = w; best = &l; }
            }
            if (best) {
                d.material[28] = best->rgb[0]; d.material[29] = best->rgb[1]; d.material[30] = best->rgb[2]; d.material[31] = best->range;
                d.light[0] = best->at.x; d.light[1] = best->at.y; d.light[2] = best->at.z; d.light[3] = 1;
            } else d.material[28] = d.material[29] = d.material[30] = 0;
        }
    };
    for (const auto& o : c.world->objects) {
        GameObject* g = o.get();
        if (g->destroyed || g->prefabAsset || !g->ActiveInHierarchy()) continue;
        auto* ps = g->Get<hk::ParticleSystemC>();
        if (!ps || !ps->rendererEnabled || ps->particles.empty() || ps->materials.empty() || !ps->materials[0].def) continue;
        if (ps->renderMode == 4 && ps->meshIndices.empty()) continue;  // mesh particle without an exported mesh
        const hk::MaterialDef& mat = *ps->materials[0].def;
        const VertexOffset offset(mat);
        const bool litMesh = ps->renderMode == 4 && LitMaterial(mat);
        if (!litMesh && !Drawable(mat)) continue;
        const hk::Affine m = g->LocalToWorld();
        GameObject* root = g;
        while (root->parent) root = root->parent;
        const auto rs = g_rootScale.find(root);
        const RootScale rootK = rs == g_rootScale.end() ? RootScale{} : rs->second;
        // Unity ParticleSystem.scalingMode against the effect root's scale (RoR2 EffectComponent.applyScale: the blast
        // radius): Hierarchy (0) scales particle size and emitter shape, Shape (2) only the emitter shape, Local (1)
        // ignores the parents' scale. RoR2 explosions mix "Scaled" and "Unscaled" systems on purpose; scaling all of
        // them by the 6 m Elder Lemurian blast drew its unscaled smoke as screen-filling blobs (2026-11-15).
        const float k = rootK.body * (ps->scalingMode == 1 ? 1.f : rootK.effect);      // positions / shape
        const float kSize = rootK.body * (ps->scalingMode == 0 ? rootK.effect : 1.f);  // particle size
        const hk::Vec3 anchor = root->Position();
        const hk::Vec3 scale = ps->scalingMode == 0 ? g->LossyScale() : ps->scalingMode == 1 ? g->localScale : hk::Vec3{1, 1, 1};
        const float sizeScale = std::max({std::abs(scale.x), std::abs(scale.y), std::abs(scale.z)});
        Item it;
        if (litMesh) FillLit(c, mat, it.draw);
        else FillMaterial(c, mat, it.draw);
        lightAt(g->Position(), it.draw);
        const bool intersect = ps->renderMode == 4 && IntersectionDraw(it.draw);
        const float rimPower = F(mat, "_RimPower", 1), rimStrength = F(mat, "_RimStrength", 0);
        const float remapFresnel = RemapFresnel(mat);
        float depth = 0;
        for (const auto& p : ps->particles) {
            const float life = std::clamp(p.age / std::max(1e-4f, p.lifetime), 0.f, 1.f);
            Color col = p.color;
            if (ps->colorEnabled) col = col * ps->colorOverLifetime.Evaluate(life, p.random);
            if (col.a <= .001f) continue;
            col = Lin(col);
            float size = p.size * (ps->sizeEnabled ? ps->sizeOverLifetime.Evaluate(life, p.random) : 1.f);
            if (!ps->worldSpace) size *= sizeScale;
            hk::Vec3 at = ps->worldSpace ? p.position : m.Point(p.position);
            at = {anchor.x + (at.x - anchor.x) * k, anchor.y + (at.y - anchor.y) * k, anchor.z + (at.z - anchor.z) * k};
            size *= kSize;
            if (ps->renderMode != 4 && ps->maxParticleSize > 0) {
                // ParticleSystemRenderer.maxParticleSize: a billboard never exceeds this fraction of the view height
                // (Unity's own clamp; RoR2's 20 m flashes rely on it when the camera is close).
                const float pd = (at.x - cam.position.x) * fwd.x + (at.y - cam.position.y) * fwd.y + (at.z - cam.position.z) * fwd.z;
                if (pd <= .05f) continue;
                size = std::min(size, ps->maxParticleSize * 2.f * pd * std::tan(cam.fov * .5f));
            }
            const float h = size * .5f;
            float u0 = 0, v0 = 0, u1 = 1, v1 = 1;
            if (ps->sheetEnabled && ps->tilesX * ps->tilesY > 1) {
                const int tiles = ps->tilesX * ps->tilesY;
                int frame;
                if (ps->sheetAnimation == 1) {
                    const int colIdx = int(ps->frameOverTime.Evaluate(life, p.random) * float(ps->tilesX * ps->sheetCycles)) % ps->tilesX;
                    frame = std::clamp(p.frame, 0, ps->tilesY - 1) * ps->tilesX + colIdx;
                } else frame = (p.frame + int(ps->frameOverTime.Evaluate(life, p.random) * float(tiles * ps->sheetCycles))) % std::max(1, tiles);
                const int fx = frame % ps->tilesX, fy = frame / ps->tilesX;
                u0 = float(fx) / float(ps->tilesX); u1 = float(fx + 1) / float(ps->tilesX);
                // Unity sheet rows count from the top; texture v grows downwards here.
                v0 = float(fy) / float(ps->tilesY); v1 = float(fy + 1) / float(ps->tilesY);
            }
            if (ps->renderMode == 4) {  // mesh particle: the mesh in the system's frame, rotated by the particle, sized
                const hk::Quat sys = g->Rotation();
                // Unity: rotation3D particles turn by Euler(x, y, z); 2D ones about Z only
                const hk::Quat prot = ps->rotation3D || ps->rotationSeparate ? hk::Quat::Euler({p.rotX, p.rotY, p.rotation})
                                                                                : hk::Quat::Euler({0, 0, -p.rotation});
                const unsigned base = unsigned(it.v.size());
                for (size_t k = 0; k < ps->meshVertices.size(); k++) {
                    const hk::Vec3 mv = offset.Apply(ps->meshVertices[k], ps->meshVertices[k]);
                    const hk::Vec3 lv{(mv.x + ps->pivot.x) * size, (mv.y + ps->pivot.y) * size * p.ratioY, (mv.z + ps->pivot.z) * size * p.ratioZ};
                    const hk::Vec3 wv = sys.Rotate(prot.Rotate(lv));
                    const hk::Vec2 uv = k < ps->meshUvs.size() ? ps->meshUvs[k] : hk::Vec2{};
                    if (litMesh) {
                        const hk::Vec3 pw{at.x + wv.x, at.y + wv.y, at.z + wv.z};
                        const float nl = wv.Length();
                        const hk::Vec3 n = nl > 1e-6f ? wv * (1.f / nl) : hk::Vec3{0, 1, 0};
                        float lc[3];
                        litVertex(pw, n, lc);
                        if (FresnelLit(it.draw)) {  // fresnel: red = shade, green = N.V (the per-draw light is added in the shader)
                            hk::Vec3 v{cam.position.x - pw.x, cam.position.y - pw.y, cam.position.z - pw.z};
                            const float vl = v.Length();
                            const float ndv = vl > 1e-6f ? std::abs((n.x * v.x + n.y * v.y + n.z * v.z) / vl) : 1.f;
                            const float sh = .15f + .35f * std::max(0.f, n.x * sunDir.x + n.y * sunDir.y + n.z * sunDir.z);
                            it.v.push_back({pw.x, pw.y, pw.z, uv.x, 1.f - uv.y, sh, ndv, sh, 1.f});
                        } else it.v.push_back({pw.x, pw.y, pw.z, uv.x, 1.f - uv.y, col.r * lc[0], col.g * lc[1], col.b * lc[2], 1.f});
                    }
                    else if (intersect) {
                        // Cloud Intersection Remap rim in vertex red: pow(1 - |N.V|, _RimPower) x _RimStrength. Particle meshes
                        // carry no normals: the direction from the particle centre (the Vagrant's Nova Sphere is a sphere).
                        const hk::Vec3 pw{at.x + wv.x, at.y + wv.y, at.z + wv.z};
                        hk::Vec3 v{cam.position.x - pw.x, cam.position.y - pw.y, cam.position.z - pw.z};
                        const float nl = wv.Length(), vl = v.Length();
                        const float ndv = nl > 1e-6f && vl > 1e-6f ? std::abs((wv.x * v.x + wv.y * v.y + wv.z * v.z) / (nl * vl)) : 1.f;
                        const float rim = std::pow(std::max(0.f, 1.f - ndv), rimPower) * rimStrength;
                        it.v.push_back({pw.x, pw.y, pw.z, uv.x, 1.f - uv.y, rim, 1.f, 1.f, col.a});
                    } else {
                        const hk::Vec3 pw{at.x + wv.x, at.y + wv.y, at.z + wv.z};
                        it.v.push_back({pw.x, pw.y, pw.z, uv.x, 1.f - uv.y, col.r, col.g, col.b, col.a,
                                        FresnelFactor(remapFresnel, wv, hk::Vec3{cam.position.x - pw.x, cam.position.y - pw.y, cam.position.z - pw.z})});
                    }
                }
                if (litMesh) {  // Standard (Cull Back): a camera inside the Titan's fist sees out, not its dark inside
                    for (size_t t = 0; t + 2 < ps->meshIndices.size(); t += 3) {
                        const unsigned ia = base + unsigned(ps->meshIndices[t]), ib = base + unsigned(ps->meshIndices[t + 1]),
                                       ic = base + unsigned(ps->meshIndices[t + 2]);
                        if (ic >= it.v.size() || ia >= it.v.size() || ib >= it.v.size()) continue;
                        const auto& A = it.v[ia]; const auto& B = it.v[ib]; const auto& C = it.v[ic];
                        const hk::Vec3 e1{B.x - A.x, B.y - A.y, B.z - A.z}, e2{C.x - A.x, C.y - A.y, C.z - A.z};
                        const hk::Vec3 fn{e1.y * e2.z - e1.z * e2.y, e1.z * e2.x - e1.x * e2.z, e1.x * e2.y - e1.y * e2.x};
                        const hk::Vec3 view{A.x - cam.position.x, A.y - cam.position.y, A.z - cam.position.z};
                        if (fn.x * view.x + fn.y * view.y + fn.z * view.z > 0) continue;
                        it.idx.push_back(ia); it.idx.push_back(ib); it.idx.push_back(ic);
                    }
                } else for (int ix : ps->meshIndices) it.idx.push_back(base + unsigned(ix));
                const hk::Vec3 dd{at.x - cam.position.x, at.y - cam.position.y, at.z - cam.position.z};
                depth = std::max(depth, dd.x * fwd.x + dd.y * fwd.y + dd.z * fwd.z);
                continue;
            }
            hk::Vec3 corners[4];
            bool stretched = false;
            if (ps->renderMode == 1) {  // stretched billboard along velocity
                hk::Vec3 vel = ps->worldSpace ? p.velocity : hk::Vec3{m.m[0][0] * p.velocity.x + m.m[0][1] * p.velocity.y + m.m[0][2] * p.velocity.z,
                                                                     m.m[1][0] * p.velocity.x + m.m[1][1] * p.velocity.y + m.m[1][2] * p.velocity.z,
                                                                     m.m[2][0] * p.velocity.x + m.m[2][1] * p.velocity.y + m.m[2][2] * p.velocity.z};
                const float speed = std::sqrt(vel.x * vel.x + vel.y * vel.y + vel.z * vel.z);
                if (speed < 1e-4f) continue;  // Unity collapses a stretched particle that does not move
                const hk::Vec3 dir{vel.x / speed, vel.y / speed, vel.z / speed};
                stretched = true;
                // side = dir x view, so the quad faces the camera while stretching along the motion
                hk::Vec3 side{dir.y * fwd.z - dir.z * fwd.y, dir.z * fwd.x - dir.x * fwd.z, dir.x * fwd.y - dir.y * fwd.x};
                const float sl = std::sqrt(side.x * side.x + side.y * side.y + side.z * side.z);
                side = sl > 1e-4f ? hk::Vec3{side.x / sl * h, side.y / sl * h, side.z / sl * h} : hk::Vec3{right.x * h, right.y * h, right.z * h};
                const float len = size * ps->lengthScale + speed * ps->velocityScale;
                // Measured with Unity's own BakeMesh (RefLab bakebillboard, 2026-12-22): head on the particle, tail behind
                // it, u = 0 at the HEAD and 1 at the tail; pivot y shifts along the motion in lengths, pivot x sideways in
                // sizes; a negative length mirrors the sides.
                if (len < 0) side = side * -1.f;
                const float along = ps->pivot.y * len, across = ps->pivot.x * 2.f;
                const hk::Vec3 head{at.x + dir.x * along + side.x * across, at.y + dir.y * along + side.y * across, at.z + dir.z * along + side.z * across};
                const hk::Vec3 tail{head.x - dir.x * len, head.y - dir.y * len, head.z - dir.z * len};
                corners[0] = tail - side; corners[1] = head - side; corners[2] = tail + side; corners[3] = head + side;
            } else {
                const float rot = -p.rotation / kDeg, cs = std::cos(rot), sn = std::sin(rot);
                auto corner = [&](float x, float y) {
                    const float rx = x * cs - y * sn, ry = x * sn + y * cs;
                    if (ps->renderMode == 2)  // horizontal billboard: flat on the ground plane
                        return hk::Vec3{at.x + rx, at.y, at.z + ry};
                    return hk::Vec3{at.x + right.x * rx + up.x * ry, at.y + right.y * rx + up.y * ry, at.z + right.z * rx + up.z * ry};
                };
                // 3D start size (x, y) and the renderer pivot (in particle sizes), both in the particle's rotated frame
                const float hy = h * p.ratioY, px = ps->pivot.x * size, py = ps->pivot.y * size * p.ratioY;
                corners[0] = corner(px - h, py - hy); corners[1] = corner(px + h, py - hy);
                corners[2] = corner(px - h, py + hy); corners[3] = corner(px + h, py + hy);
            }
            if (stretched) std::swap(u0, u1);
            const float uvs[4][2] = {{u0, v1}, {u1, v1}, {u0, v0}, {u1, v0}};
            for (int k = 0; k < 4; k++)
                it.v.push_back({corners[k].x, corners[k].y, corners[k].z, uvs[k][0], uvs[k][1], col.r, col.g, col.b, col.a});
            const hk::Vec3 d{at.x - cam.position.x, at.y - cam.position.y, at.z - cam.position.z};
            depth = std::max(depth, d.x * fwd.x + d.y * fwd.y + d.z * fwd.z);
        }
        if (it.v.empty()) continue;
        it.depth = depth;
        items.push_back(std::move(it));
    }
    for (const auto& o : c.world->objects) {
        GameObject* g = o.get();
        if (g->destroyed || g->prefabAsset || !g->ActiveInHierarchy()) continue;
        const hk::GenericBehaviour *decal = nullptr, *fader = nullptr;
        for (auto& comp : g->components)
            if (auto* gb = dynamic_cast<hk::GenericBehaviour*>(comp.get())) {
                if (gb->type == "Decal") decal = gb;
                else if (gb->type == "AnimateShaderAlpha") fader = gb;
            }
        if (!decal || !decal->data.contains("Material") || !decal->data["Material"].is_object()) continue;
        const auto mat = c.world->materials.find(decal->data["Material"].value("asset", std::string()));
        if (mat == c.world->materials.end()) continue;
        GameObject* root = g;
        while (root->parent) root = root->parent;
        const auto rs = g_rootScale.find(root);
        const float k = rs == g_rootScale.end() ? 1.f : rs->second.body * rs->second.effect;
        const auto age = g_rootAge.find(root);
        const float t = age == g_rootAge.end() ? 0.f : age->second;
        float alpha = std::clamp(decal->data.value("Fade", 1.f), 0.f, 1.f);
        if (fader) alpha *= std::clamp(CurveAt(fader->data.value("alphaCurve", nlohmann::json::object()), t / std::max(.01f, fader->data.value("timeMax", 1.f))), 0.f, 1.f);
        if (alpha <= .005f) continue;
        const hk::Vec3 anchor = root->Position();
        const hk::Affine m = g->LocalToWorld();
        const auto world = [&](float x, float z) {
            const hk::Vec3 q = m.Point({x, 0, z});
            return hk::Vec3{anchor.x + (q.x - anchor.x) * k, anchor.y + (q.y - anchor.y) * k, anchor.z + (q.z - anchor.z) * k};
        };
        const hk::Vec3 mid = world(0, 0);
        const float reach = std::max(1.f, std::abs(g->LossyScale().y) * k * .5f);
        auto& floor = g_decalGround[g];
        if (floor.age < 0 || t < floor.age || (mid - floor.at).Length() > .15f) {
            floor.at = mid;
            floor.y.clear();
            const float flat = ground::Height(mid.x, mid.y + reach, mid.z, reach * 2).value_or(g_ground.value_or(mid.y));
            for (int z = 0; z <= kDecalCells; z++)
                for (int x = 0; x <= kDecalCells; x++) {
                    const hk::Vec3 v = world(float(x) / kDecalCells - .5f, float(z) / kDecalCells - .5f);
                    const float y = ground::Height(v.x, flat + reach, v.z, reach * 2).value_or(flat);
                    floor.y.push_back(std::abs(y - flat) > reach ? flat : y);
                }
        }
        floor.age = t;
        Item it;
        FillMaterial(c, DecalMaterial(mat->second), it.draw);
        for (int z = 0; z <= kDecalCells; z++)
            for (int x = 0; x <= kDecalCells; x++) {
                const float u = float(x) / kDecalCells, w = float(z) / kDecalCells;
                hk::Vec3 v = world(u - .5f, w - .5f);
                v.y = floor.y[size_t(z * (kDecalCells + 1) + x)] + .03f;
                // The pass fades whatever is close to the scene behind it. Moving a vertex along the view ray keeps its
                // place on the screen and keeps the decal visible.
                const hk::Vec3 ray{cam.position.x - v.x, cam.position.y - v.y, cam.position.z - v.z};
                const float len = ray.Length();
                if (len > 1.f) v = v + ray * (.35f / len);
                it.v.push_back({v.x, v.y, v.z, u, 1.f - w, 1, 1, 1, alpha});
            }
        for (int z = 0; z < kDecalCells; z++)
            for (int x = 0; x < kDecalCells; x++) {
                const unsigned a = unsigned(z * (kDecalCells + 1) + x), b = a + 1, d = a + kDecalCells + 1, e = d + 1;
                for (unsigned i : {a, b, d, d, b, e}) it.idx.push_back(i);
            }
        const hk::Vec3 d{mid.x - cam.position.x, mid.y - cam.position.y, mid.z - cam.position.z};
        it.depth = d.x * fwd.x + d.y * fwd.y + d.z * fwd.z + 900.f;  // on the floor: under every other effect
        items.push_back(std::move(it));
    }
    // LineRenderers: camera-facing ribbons (RoR2 lasers / tracers).
    for (const auto& o : c.world->objects) {
        GameObject* g = o.get();
        if (g->destroyed || g->prefabAsset || !g->ActiveInHierarchy()) continue;
        auto* lr = g->Get<hk::LineRendererC>();
        if (!lr || !lr->enabled || lr->materials.empty() || !lr->materials[0].def || !Drawable(*lr->materials[0].def)) continue;
        GameObject* root = g;
        while (root->parent) root = root->parent;
        const auto owner = g_lineOwner.find(root);
        const Instance* inst = owner == g_lineOwner.end() ? nullptr : owner->second;
        std::vector<hk::Vec3> pts;
        std::vector<float> ts;  // per-point curve time (TrailRenderer: age / time); empty = run length
        float widthMul = lr->width;
        if (auto* tr = dynamic_cast<hk::TrailRendererC*>(lr)) {
            if (tr->points.size() < 2) continue;
            for (const auto& [p, age] : tr->points) { pts.push_back(p); ts.push_back(std::clamp(age / std::max(1e-3f, tr->time), 0.f, 1.f)); }
            const auto rs = g_rootScale.find(root);
            if (rs != g_rootScale.end()) widthMul *= rs->second.body;
        } else if (inst && inst->line && g == root) {
            if (inst->lineWidth <= 0) continue;
            if (inst->linePts.size() >= 2) pts = inst->linePts;
            else pts = {inst->lineFrom, inst->lineTo};
            widthMul = inst->lineWidth;
        } else if (inst && inst->tracer) {
            if (inst->arrived) continue;
            // BeamPointsFromTransforms: the line follows the head / tail transforms
            for (auto& comp : g->components)
                if (auto* gb = dynamic_cast<hk::GenericBehaviour*>(comp.get()); gb && gb->type == "BeamPointsFromTransforms")
                    for (const auto& ref : gb->data.value("pointTransforms", nlohmann::json::array()))
                        if (GameObject* t = c.world->Resolve(ref, g)) pts.push_back(t->Position());
            if (pts.size() < 2) pts = {inst->tail ? inst->tail->Position() : inst->start, inst->head ? inst->head->Position() : inst->start};
            widthMul *= inst->scale;
        } else {
            const hk::Affine m = g->LocalToWorld();
            for (const auto& q : lr->positions) pts.push_back(lr->worldSpace ? q : m.Point(q));
        }
        if (pts.size() < 2) continue;
        float total = 0;
        for (size_t i = 1; i < pts.size(); i++) total += (pts[i] - pts[i - 1]).Length();
        if (total < 1e-4f) continue;
        Item it;
        FillMaterial(c, *lr->materials[0].def, it.draw);
        float run = 0, depth = 0;
        for (size_t i = 0; i + 1 < pts.size(); i++) {
            const hk::Vec3 a = pts[i], b = pts[i + 1];
            const hk::Vec3 d = b - a;
            const float segLen = d.Length();
            if (segLen < 1e-5f) continue;
            const hk::Vec3 mid{(a.x + b.x) * .5f - cam.position.x, (a.y + b.y) * .5f - cam.position.y, (a.z + b.z) * .5f - cam.position.z};
            hk::Vec3 side{d.y * mid.z - d.z * mid.y, d.z * mid.x - d.x * mid.z, d.x * mid.y - d.y * mid.x};  // dir x view
            const float sl = side.Length();
            if (sl < 1e-6f) continue;
            side = side * (1.f / sl);
            const float t0 = ts.empty() ? run / total : ts[i], t1 = ts.empty() ? (run + segLen) / total : ts[i + 1];
            const float w0 = lr->WidthAt(t0) * widthMul * .5f, w1 = lr->WidthAt(t1) * widthMul * .5f;
            const Color c0 = Lin(lr->ColorAt(t0)), c1 = Lin(lr->ColorAt(t1));
            const float u0 = lr->textureMode == 1 ? run / std::max(.01f, widthMul) : t0, u1 = lr->textureMode == 1 ? (run + segLen) / std::max(.01f, widthMul) : t1;
            const hk::Vec3 q[4] = {a - side * w0, b - side * w1, a + side * w0, b + side * w1};
            const float uv[4][2] = {{u0, 1}, {u1, 1}, {u0, 0}, {u1, 0}};
            const Color cc[4] = {c0, c1, c0, c1};
            for (int k = 0; k < 4; k++) it.v.push_back({q[k].x, q[k].y, q[k].z, uv[k][0], uv[k][1], cc[k].r, cc[k].g, cc[k].b, cc[k].a});
            depth = std::max(depth, mid.x * fwd.x + mid.y * fwd.y + mid.z * fwd.z);
            run += segLen;
        }
        if (it.v.empty()) continue;
        it.depth = depth;
        items.push_back(std::move(it));
    }
    // MeshRenderers (RoR2 projectile ghost models: Clay pot, Titan rock, Grandparent boulder). RoR2's lit materials
    // (Hopoo deferred Standard) draw as albedo x a fixed sun's Lambert term; effect shaders as for particles. No depth
    // buffer: back faces are culled and triangles drawn far to near.
    for (const auto& o : c.world->objects) {
        GameObject* g = o.get();
        if (g->destroyed || g->prefabAsset || !g->ActiveInHierarchy()) continue;
        auto* mr = g->Get<hk::MeshRendererC>();
        if (!mr) continue;
        if (!mr->enabled || mr->meshIndices.empty() || mr->materials.empty() || !mr->materials[0].def) {
            static std::set<std::string> reported;
            if (reported.insert(c.key + "/" + g->name).second)
                platform::log::Warn("ror2fx: {} mesh {} not drawn: enabled {} indices {} materials {} def {}", c.key, g->name, mr->enabled,
                                    mr->meshIndices.size(), mr->materials.size(), !mr->materials.empty() && mr->materials[0].def != nullptr);
            continue;
        }
        const hk::MaterialDef& mat = *mr->materials[0].def;
        const VertexOffset offset(mat);
        const bool lit = LitMaterial(mat);
        if (!lit && !Drawable(mat)) continue;
        GameObject* root = g;
        while (root->parent) root = root->parent;
        const auto rs = g_rootScale.find(root);
        const float k = rs == g_rootScale.end() ? 1.f : rs->second.body * rs->second.effect;
        const hk::Vec3 anchor = root->Position();
        const hk::Affine m = g->LocalToWorld();
        Item it;
        if (lit) {
            FillLit(c, mat, it.draw);
        } else FillMaterial(c, mat, it.draw);
        lightAt(g->Position(), it.draw);
        const float sl = std::sqrt(.35f * .35f + .85f * .85f + .25f * .25f);
        const hk::Vec3 sun{.35f / sl, .85f / sl, .25f / sl};
        std::vector<hk::Vec3> wv(mr->meshVertices.size());
        std::vector<float> shade(mr->meshVertices.size(), 1.f);
        const bool fresnel = lit && FresnelLit(it.draw), rimmed = !lit && IntersectionDraw(it.draw);
        const float remapFresnel = lit ? 0.f : RemapFresnel(mat);
        std::vector<float> scale(mr->meshVertices.size(), 1.f);  // Cloud Remap FRESNEL per vertex
        std::vector<float> ndv(mr->meshVertices.size(), 1.f);  // |N.V| per vertex (fresnel / rim shaders)
        std::vector<hk::Vec3> nrm(mr->meshVertices.size(), hk::Vec3{0, 1, 0});
        const float rimPower = F(mat, "_RimPower", 1), rimStrength = F(mat, "_RimStrength", 0);
        for (size_t i = 0; i < wv.size(); i++) {
            const hk::Vec3 q = m.Point(offset.Apply(mr->meshVertices[i],
                i < mr->meshNormals.size() ? mr->meshNormals[i] : mr->meshVertices[i]));
            wv[i] = {anchor.x + (q.x - anchor.x) * k, anchor.y + (q.y - anchor.y) * k, anchor.z + (q.z - anchor.z) * k};
            if ((lit || rimmed || remapFresnel != 0) && i < mr->meshNormals.size()) {
                const hk::Vec3 n0 = mr->meshNormals[i];
                hk::Vec3 n{m.m[0][0] * n0.x + m.m[0][1] * n0.y + m.m[0][2] * n0.z, m.m[1][0] * n0.x + m.m[1][1] * n0.y + m.m[1][2] * n0.z,
                           m.m[2][0] * n0.x + m.m[2][1] * n0.y + m.m[2][2] * n0.z};
                const float nl = n.Length();
                if (nl > 1e-6f) n = n * (1.f / nl);
                if (lit) shade[i] = .15f + .35f * std::max(0.f, n.x * sun.x + n.y * sun.y + n.z * sun.z);
                hk::Vec3 v{cam.position.x - wv[i].x, cam.position.y - wv[i].y, cam.position.z - wv[i].z};
                const float vl = v.Length();
                if (vl > 1e-6f) v = v * (1.f / vl);
                ndv[i] = std::abs(n.x * v.x + n.y * v.y + n.z * v.z);
                nrm[i] = n;
                scale[i] = FresnelFactor(remapFresnel, n, v);
            }
        }
        struct Tri { float depth; int a, b, c; };
        std::vector<Tri> tris;
        float depth = 0;
        for (size_t t = 0; t + 2 < mr->meshIndices.size(); t += 3) {
            const int a = mr->meshIndices[t], b = mr->meshIndices[t + 1], d = mr->meshIndices[t + 2];
            if (a < 0 || b < 0 || d < 0 || size_t(std::max({a, b, d})) >= wv.size()) continue;
            const hk::Vec3 e1 = wv[size_t(b)] - wv[size_t(a)], e2 = wv[size_t(d)] - wv[size_t(a)];
            const hk::Vec3 fn{e1.y * e2.z - e1.z * e2.y, e1.z * e2.x - e1.x * e2.z, e1.x * e2.y - e1.y * e2.x};
            const hk::Vec3 ctr = (wv[size_t(a)] + wv[size_t(b)] + wv[size_t(d)]) * (1.f / 3.f);
            const hk::Vec3 view{ctr.x - cam.position.x, ctr.y - cam.position.y, ctr.z - cam.position.z};
            const float dd = view.x * fwd.x + view.y * fwd.y + view.z * fwd.z;
            if (lit && fn.x * view.x + fn.y * view.y + fn.z * view.z > 0) continue;  // facing away (closed meshes)
            depth = std::max(depth, dd);
            tris.push_back({dd, a, b, d});
        }
        if (tris.empty()) continue;
        std::sort(tris.begin(), tris.end(), [](const Tri& x, const Tri& y) { return x.depth > y.depth; });
        for (size_t i = 0; i < wv.size(); i++) {
            const hk::Vec2 uv = i < mr->meshUvs.size() ? mr->meshUvs[i] : hk::Vec2{};
            if (fresnel) it.v.push_back({wv[i].x, wv[i].y, wv[i].z, uv.x, 1.f - uv.y, shade[i], ndv[i], shade[i], 1.f});
            else if (rimmed) {
                const float rim = std::pow(std::max(0.f, 1.f - ndv[i]), rimPower) * rimStrength;
                it.v.push_back({wv[i].x, wv[i].y, wv[i].z, uv.x, 1.f - uv.y, rim, 1.f, 1.f, 1.f});
            } else if (lit) {
                float lc[3];
                litVertex(wv[i], nrm[i], lc);
                it.v.push_back({wv[i].x, wv[i].y, wv[i].z, uv.x, 1.f - uv.y, lc[0], lc[1], lc[2], 1.f});
            } else it.v.push_back({wv[i].x, wv[i].y, wv[i].z, uv.x, 1.f - uv.y, shade[i], shade[i], shade[i], 1.f, scale[i]});
        }
        for (const auto& t : tris) { it.idx.push_back(unsigned(t.a)); it.idx.push_back(unsigned(t.b)); it.idx.push_back(unsigned(t.c)); }
        if (static std::set<std::string> told; told.insert(c.key + "/" + mat.name).second) {
            float lo = 1, hi = 0;
            for (float x : ndv) { lo = std::min(lo, x); hi = std::max(hi, x); }
            platform::log::Info("ror2fx: {} mesh {} material {} ({}) flags {} blend {} ramp '{}' normals {} N.V {:.2f}..{:.2f} tint ({:.2f},{:.2f},{:.2f})",
                                c.key, g->name, mat.name, mat.shader, unsigned(it.draw.material[5]), it.draw.blend,
                                fs::path(it.draw.textures[3]).filename().string(), mr->meshNormals.size(), lo, hi,
                                it.draw.material[0], it.draw.material[1], it.draw.material[2]);
        }
        it.depth = depth;
        items.push_back(std::move(it));
    }
    // Point lights (RoR2 explosions / projectiles light the floor and smoke: the Greater Wisp's green splash). No scene
    // lighting here: each light becomes an additive glow on the floor under it (fading with its height in its range)
    // and a soft halo, at the LightIntensityCurve's intensity.
    for (const auto& o : c.world->objects) {
        GameObject* g = o.get();
        if (g->destroyed || g->prefabAsset || !g->ActiveInHierarchy()) continue;
        auto* light = g->Get<hk::LightC>();
        if (!light || !light->enabled || light->lightType == 1 || light->range <= 0) continue;
        GameObject* root = g;
        while (root->parent) root = root->parent;
        const auto rs = g_rootScale.find(root);
        const float k = rs == g_rootScale.end() ? 1.f : rs->second.body;
        const float intensity = LightNow(g, *light, root);
        if (intensity <= .01f) continue;
        const hk::Vec3 at = g->Position();
        const float range = light->range * k * LightRangeScale(g, rs == g_rootScale.end() ? RootScale{} : rs->second);
        const float glow = std::min(1.f, intensity * .12f);
        Item it;
        float* p = it.draw.material;
        p[0] = p[1] = p[2] = p[3] = .5f;  // Particles/Additive: 2 x tint x vertex colour x texture
        p[4] = 1; p[5] = 16; p[6] = 1; p[7] = 1;
        p[16] = p[17] = p[20] = p[21] = p[24] = p[25] = 1;
        it.draw.textures[0] = (c.dir / L"textures" / L"_glow.etdi").wstring();
        it.draw.blend = 1;
        const float floorY = g_ground.value_or(at.y - 1.f);
        const float height = at.y - floorY;
        auto quad = [&](hk::Vec3 ctr, hk::Vec3 ax, hk::Vec3 ay, float r, float strength) {
            const Color col = Lin(light->color);
            const float a = strength;
            const hk::Vec3 cs[4] = {ctr - ax * r - ay * r, ctr + ax * r - ay * r, ctr - ax * r + ay * r, ctr + ax * r + ay * r};
            const float uv[4][2] = {{0, 1}, {1, 1}, {0, 0}, {1, 0}};
            for (int q = 0; q < 4; q++) it.v.push_back({cs[q].x, cs[q].y, cs[q].z, uv[q][0], uv[q][1], col.r * a, col.g * a, col.b * a, a});
        };
        if (height > -.5f && height < range) {  // the floor inside the light's reach
            const float r = std::sqrt(std::max(0.f, range * range - height * height)) * .7f;
            quad({at.x, floorY + .05f, at.z}, {1, 0, 0}, {0, 0, 1}, r, glow * (1.f - std::max(0.f, height) / range));
        }
        const hk::Vec3 right{cam.right.x, cam.right.y, cam.right.z}, up{cam.up.x, cam.up.y, cam.up.z};
        quad(at, right, up, range * .18f, glow * .6f);
        if (it.v.empty()) continue;
        const hk::Vec3 d{at.x - cam.position.x, at.y - cam.position.y, at.z - cam.position.z};
        it.depth = d.x * fwd.x + d.y * fwd.y + d.z * fwd.z + 1000.f;  // drawn first: light under the particles
        items.push_back(std::move(it));
    }
    // Far emitters first (no depth buffer: painter's order between systems).
    std::sort(items.begin(), items.end(), [](const Item& a, const Item& b) { return a.depth > b.depth; });
    for (auto& it : items) {
        const unsigned base = unsigned(snap.vertices.size());
        it.draw.first = unsigned(snap.indices.size());
        if (!it.idx.empty()) {
            for (unsigned ix : it.idx) snap.indices.push_back(base + ix);
        } else
            for (unsigned q = 0; q < it.v.size() / 4; q++) {
                const unsigned b = base + q * 4;
                for (unsigned k : {0u, 1u, 2u, 2u, 1u, 3u}) snap.indices.push_back(b + k);
            }
        it.draw.count = unsigned(snap.indices.size()) - it.draw.first;
        snap.vertices.insert(snap.vertices.end(), it.v.begin(), it.v.end());
        snap.draws.push_back(std::move(it.draw));
    }
}

}  // namespace

void Init(const std::wstring& root) { g_root = root; }
void SetGround(float y) { g_ground = y; }

bool Load(const std::string& key) {
    if (g_chars.contains(key)) return true;
    if (g_missing.contains(key)) return false;
    const fs::path dir = g_root / L"mod/ror2fx" / fs::path(key);
    if (!fs::exists(dir / L"world.json")) {
        g_missing.insert(key);
        platform::log::Info("ror2fx: {} has no installed effect world (tools/ror2/export_effects.py + install_effects.py)", key);
        return false;
    }
    auto c = std::make_unique<Character>();
    c->key = key;
    c->dir = dir;
    c->world = std::make_unique<hk::World>(&c->host);
    c->world->particleGravity = -30.f;  // RoR2 Physics.gravity (globalgamemanagers): particle gravityModifier x 30
    std::string error;
    if (!c->world->Load((dir / L"world.json").string(), error)) {
        g_missing.insert(key);
        platform::log::Warn("ror2fx: {} effect world failed: {}", key, error);
        return false;
    }
    try {
        std::ifstream in(dir / L"world.json");
        const auto j = nlohmann::json::parse(in);
        const nlohmann::json effects = j.value("effects", nlohmann::json::object());  // items() must not outlive the copy
        for (const auto& [name, id] : effects.items())
            if (id.is_string()) c->effects[name] = id.get<std::string>();
    } catch (const std::exception& e) {
        platform::log::Warn("ror2fx: {} effect list: {}", key, e.what());
    }
    platform::log::Info("ror2fx: {} loaded ({} effects, {} objects)", key, c->effects.size(), c->world->objects.size());
    g_chars[key] = std::move(c);
    return true;
}

bool Has(const std::string& key, const std::string& effect) {
    if (!Load(key)) return false;
    return g_chars[key]->effects.contains(effect);
}

int Spawn(const std::string& key, const std::string& effect, game::Vec3 at, float yaw, float pitch, float scale, float effectScale) {
    if (!Load(key)) return 0;
    Character& c = *g_chars[key];
    const auto it = c.effects.find(effect);
    if (it == c.effects.end()) return 0;
    GameObject* prefab = c.world->ResolveId(it->second, nullptr);
    GameObject* inst = prefab ? c.world->Spawn(prefab, {at.x, at.y, at.z}, Orientation(yaw, pitch)) : nullptr;
    if (!inst) {
        static std::set<std::string> reported;
        if (reported.insert(key + "/" + effect).second)
            platform::log::Warn("ror2fx: {} {} did not spawn ({})", key, effect, prefab ? "instantiate failed" : "prefab unresolved");
        return 0;
    }
    bool applyScale = false;
    for (auto& comp : inst->components)
        if (auto* gb = dynamic_cast<hk::GenericBehaviour*>(comp.get()); gb && gb->type == "EffectComponent") applyScale = gb->data.value("applyScale", 0) != 0;
    const float rootScale = applyScale ? effectScale : 1.f;  // RoR2 transform.localScale after EffectComponent
    // RoR2 OmniEffect.Start: per group, the first element whose maximumValidRadius covers the effect's radius
    // (its scale: the blast radius for explosions) switches its particle system on / off, may override its material
    // and adds bonus burst particles per extra radius.
    for (auto& comp : inst->components) {
        auto* gb = dynamic_cast<hk::GenericBehaviour*>(comp.get());
        if (!gb || gb->type != "OmniEffect") continue;
        const float radius = rootScale;  // OmniEffect: transform.localScale.x
        for (const auto& group : gb->data.value("omniEffectGroups", nlohmann::json::array())) {
            float minimum = 0;
            for (const auto& el : group.value("omniEffectElements", nlohmann::json::array())) {
                const float maxR = el.value("maximumValidRadius", 3e38f);
                if (maxR < radius) { minimum = maxR; continue; }
                GameObject* target = el.contains("particleSystem") ? c.world->Resolve(el["particleSystem"], inst) : nullptr;
                if (target) {
                    auto* ps = target->Get<hk::ParticleSystemC>();
                    if (ps && el.contains("particleSystemOverrideMaterial") && el["particleSystemOverrideMaterial"].is_object())
                        if (const auto mid = c.world->ResolveAsset(el["particleSystemOverrideMaterial"]); !mid.empty())
                            if (auto mt = c.world->materials.find(mid); mt != c.world->materials.end() && !ps->materials.empty()) {
                                ps->materials[0].def = &mt->second;
                                ps->materials[0].colors = mt->second.colors;
                                ps->materials[0].floats = mt->second.floats;
                            }
                    if (ps && !ps->bursts.empty()) {
                        const int bonus = int((radius - minimum) * el.value("bonusEmissionPerBonusRadius", 0.f));
                        const int n = std::min(ps->bursts[0].maxCount + bonus, ps->maxParticles);
                        ps->bursts[0].minCount = ps->bursts[0].maxCount = n;
                    }
                    target->SetActive(el.value("particleSystemEmitParticles", 0) != 0);
                }
                break;
            }
        }
    }
    const int handle = g_next++;
    g_instances[handle] = {&c, inst, 0, false, scale * rootScale};
    g_instances[handle].persistent = effect.rfind("body:", 0) == 0;  // always-on body systems: no 20 s cap
    {
        std::function<void(GameObject*)> walk = [&](GameObject* g) {
            for (auto& comp : g->components)
                if (auto* gb = dynamic_cast<hk::GenericBehaviour*>(comp.get()); gb && gb->type == "DestroyOnTimer" && gb->enabled)
                    g_instances[handle].timers.push_back({g, gb->data.value("duration", 1.f)});
            for (auto* ch : g->children) walk(ch);
        };
        walk(inst);
    }
    g_rootScale[inst] = {scale, rootScale};
    return handle;
}

void Move(int handle, game::Vec3 at, float yaw, float pitch) {
    const auto it = g_instances.find(handle);
    if (it == g_instances.end() || !it->second.root || it->second.root->destroyed) return;
    it->second.root->SetPosition({at.x, at.y, at.z});
    it->second.root->SetRotation(Orientation(yaw, pitch));
}

void SetLine(int handle, game::Vec3 from, game::Vec3 to, float width) {
    const auto it = g_instances.find(handle);
    if (it == g_instances.end() || !it->second.root || it->second.root->destroyed) return;
    Instance& inst = it->second;
    inst.line = true;
    inst.lineFrom = {from.x, from.y, from.z};
    inst.lineTo = {to.x, to.y, to.z};
    inst.lineWidth = width;
    g_lineOwner[inst.root] = &inst;
}

void SetLinePoints(int handle, const std::vector<game::Vec3>& points, float width) {
    const auto it = g_instances.find(handle);
    if (it == g_instances.end() || !it->second.root || it->second.root->destroyed) return;
    Instance& inst = it->second;
    inst.line = true;
    inst.persistent = true;
    inst.linePts.clear();
    for (const auto& p : points) inst.linePts.push_back({p.x, p.y, p.z});
    if (!points.empty()) { inst.lineFrom = inst.linePts.front(); inst.lineTo = inst.linePts.back(); }
    inst.lineWidth = width;
    g_lineOwner[inst.root] = &inst;
}

int SpawnTracer(const std::string& key, const std::string& effect, game::Vec3 start, game::Vec3 end, float scale) {
    const hk::Vec3 s{start.x, start.y, start.z}, e{end.x, end.y, end.z};
    const hk::Vec3 d = e - s;
    const float total = d.Length();
    const float yaw = std::atan2(-d.x, -d.z), pitch = total > 1e-4f ? std::asin(std::clamp(d.y / total, -1.f, 1.f)) : 0.f;
    const int handle = Spawn(key, effect, start, yaw, pitch, scale);
    const auto it = g_instances.find(handle);
    if (it == g_instances.end()) return handle;
    Instance& inst = it->second;
    hk::World& w = *inst.owner->world;
    for (auto& comp : inst.root->components) {
        auto* gb = dynamic_cast<hk::GenericBehaviour*>(comp.get());
        if (!gb || gb->type != "Tracer") continue;
        const auto& data = gb->data;
        inst.tracer = true;
        inst.start = s;
        inst.total = total;
        inst.normal = total > 1e-4f ? d * (1.f / total) : hk::Vec3{};
        inst.speed = data.value("speed", 1.f);
        inst.length = data.value("length", 1.f) * scale;
        inst.head = data.contains("headTransform") ? w.Resolve(data["headTransform"], inst.root) : nullptr;
        inst.tail = data.contains("tailTransform") ? w.Resolve(data["tailTransform"], inst.root) : nullptr;
        if (data.contains("startTransform")) if (GameObject* st = w.Resolve(data["startTransform"], inst.root)) st->SetPosition(s);
        if (inst.head) inst.head->SetPosition(s);
        if (inst.tail) inst.tail->SetPosition(s);
        // beamObject: centred on the path, its shape radius half the length, beamDensity particles per metre
        if (data.contains("beamObject"))
            if (GameObject* beam = w.Resolve(data["beamObject"], inst.root)) {
                beam->SetPosition(s + d * .5f);
                if (auto* ps = beam->Get<hk::ParticleSystemC>()) {
                    ps->shapeRadius = total * .5f / std::max(.01f, scale);
                    const int n = int(std::floor(total * data.value("beamDensity", 10.f))) - 1;
                    if (n > 0) ps->Emit(std::min(n, 400));
                }
            }
        g_lineOwner[inst.root] = &inst;
        break;
    }
    return handle;
}

void Stop(int handle) {
    const auto it = g_instances.find(handle);
    if (it == g_instances.end() || !it->second.root) return;
    it->second.stopped = true;
    std::function<void(GameObject*)> walk = [&](GameObject* g) {
        if (auto* ps = g->Get<hk::ParticleSystemC>()) ps->Stop(false);
        for (auto* ch : g->children) walk(ch);
    };
    walk(it->second.root);
}

void Kill(int handle) {
    const auto it = g_instances.find(handle);
    if (it == g_instances.end()) return;
    g_rootScale.erase(it->second.root); g_rootAge.erase(it->second.root);
    g_lineOwner.erase(it->second.root);
    if (it->second.root && !it->second.root->destroyed) it->second.owner->world->Destroy(it->second.root);
    g_instances.erase(it);
}

void Clear() {
    for (auto& [h, inst] : g_instances)
        if (inst.root && !inst.root->destroyed) inst.owner->world->Destroy(inst.root);
    g_instances.clear();
    g_rootScale.clear(); g_rootAge.clear();
    g_lineOwner.clear();
}

int Live() { return int(g_instances.size()); }
bool Alive(int handle) { return g_instances.contains(handle); }

void Demo(const std::string& key, const std::string& effect, game::Vec3 at, float yaw, float scale, float period, float seconds) {
    g_demos.push_back({key, effect, at, yaw, scale, std::max(.05f, period), seconds, 0});
}

float g_speed = 1;  // test-only effect clock factor (lab: ror2fxspeed)
void SetSpeed(float f) { g_speed = std::clamp(f, .02f, 4.f); }

void Tick(float dt) {
    dt *= g_speed;
    for (auto it = g_demos.begin(); it != g_demos.end();) {
        it->left -= dt;
        it->next -= dt;
        if (it->next <= 0) { Spawn(it->key, it->effect, it->at, it->yaw, 0, it->scale); it->next = it->period; }
        if (it->left <= 0) it = g_demos.erase(it);
        else ++it;
    }
    if (g_chars.empty() && !platform::overlay::GroundWanted()) return;  // the depth image for ground probes (invasions) also travels with this frame
    g_time += dt;
    for (auto& [key, c] : g_chars) {
        // the floor under the fight in each colliding system's simulation space (draws scale around the effect root)
        for (const auto& o : c->world->objects) {
            auto* ps = o->Get<hk::ParticleSystemC>();
            if (!ps || !ps->collideWorld) continue;
            ps->hasFloor = g_ground.has_value();
            if (!g_ground) continue;
            GameObject* root = o.get();
            while (root->parent) root = root->parent;
            const auto rs = g_rootScale.find(root);
            const RootScale rk = rs == g_rootScale.end() ? RootScale{} : rs->second;
            const float k = std::max(1e-3f, rk.body * (ps->scalingMode == 1 ? 1.f : rk.effect));
            const float ay = root->Position().y;
            ps->floorY = ay + (*g_ground - ay) / k;
        }
        c->world->Step(dt);
        // TrailRenderer: the object's path (newest first); points older than the trail's time drop off
        for (const auto& o : c->world->objects) {
            GameObject* g = o.get();
            if (g->destroyed || g->prefabAsset) continue;
            auto* tr = g->Get<hk::TrailRendererC>();
            if (!tr) continue;
            for (auto& pt : tr->points) pt.second += dt;
            while (!tr->points.empty() && tr->points.back().second > tr->time) tr->points.pop_back();
            if (!tr->emitting || !tr->enabled || !g->ActiveInHierarchy()) continue;
            const hk::Vec3 at = g->Position();
            if (tr->points.empty() || (at - tr->points.front().first).Length() >= tr->minVertexDistance)
                tr->points.insert(tr->points.begin(), {at, 0.f});
            else tr->points.front() = {at, 0.f};
        }
    }
    for (auto& [h, inst] : g_instances) {  // RoR2 Tracer.Update
        if (!inst.tracer || inst.arrived || !inst.root || inst.root->destroyed) continue;
        if (inst.traveled > inst.total) { inst.arrived = true; continue; }
        inst.traveled += inst.speed * dt;
        const float headD = std::clamp(inst.traveled, 0.f, inst.total), tailD = std::clamp(inst.traveled - inst.length, 0.f, inst.total);
        if (inst.head) inst.head->SetPosition(inst.start + inst.normal * headD);
        if (inst.tail) inst.tail->SetPosition(inst.start + inst.normal * tailD);
    }
    for (auto it = g_instances.begin(); it != g_instances.end();) {
        Instance& inst = it->second;
        inst.age += dt;
        g_rootAge[inst.root] = inst.age;
        bool timedOut = false;
        for (auto& [g, duration] : inst.timers) {  // DestroyOnTimer
            if (!g || inst.age < duration) continue;
            if (g == inst.root) timedOut = true;
            else if (!g->destroyed) g->SetActive(false);
            g = nullptr;
        }
        if (timedOut) {
            g_rootScale.erase(inst.root); g_rootAge.erase(inst.root);
            g_lineOwner.erase(inst.root);
            if (inst.root && !inst.root->destroyed) inst.owner->world->Destroy(inst.root);
            it = g_instances.erase(it);
            continue;
        }
        // Effects end when their systems finish (EffectComponent / DestroyOnTimer in RoR2); hard cap 20 s.
        // (The Dunestrider's legs hit that cap: they vanished 20 s after the spawn - owner 2026-11-19.)
        if ((!inst.persistent && inst.age > 20.f) || (inst.age > .1f && !Alive(inst))) {
            g_rootScale.erase(inst.root); g_rootAge.erase(inst.root);
            g_lineOwner.erase(inst.root);
            if (inst.root && !inst.root->destroyed) inst.owner->world->Destroy(inst.root);
            it = g_instances.erase(it);
        } else ++it;
    }
    if (g_instances.empty()) g_decalGround.clear();
    auto snap = std::make_shared<Snapshot>();
    if (!g_instances.empty() || platform::overlay::GroundWanted()) {
        if (const auto cam = game::MainCamera()) {
            const float t = std::tan(cam->fov * .5f);
            float* k = snap->camera;
            k[0] = cam->right.x; k[1] = cam->right.y; k[2] = cam->right.z; k[3] = t;
            k[4] = cam->up.x; k[5] = cam->up.y; k[6] = cam->up.z; k[7] = 0;  // aspect filled on the render thread
            k[8] = cam->forward.x; k[9] = cam->forward.y; k[10] = cam->forward.z; k[11] = g_time;
            k[12] = cam->position.x; k[13] = cam->position.y; k[14] = cam->position.z; k[15] = 0;
            snap->nearZ = std::min(cam->nearZ, cam->farZ);  // the camera struct reads them swapped (near 0.1, far 50000)
            for (auto& [key, c] : g_chars) Collect(*c, *cam, *snap);
        }
    }
    static float logTimer = 0;
    if (!g_instances.empty() && (logTimer += dt) > 1.f) {
        logTimer = 0;
        platform::log::Info("ror2fx: {} live effects, {} draws, {} vertices", g_instances.size(), snap->draws.size(), snap->vertices.size());
    }
    std::lock_guard lock(g_snapMutex);
    g_snapshot = std::move(snap);
}

void Draw() {
    std::shared_ptr<const Snapshot> snap;
    { std::lock_guard lock(g_snapMutex); snap = g_snapshot; }
    if (!snap || (snap->draws.empty() && (snap->nearZ <= 0 || !platform::overlay::GroundWanted()))) return;
    platform::overlay::WorldFrame frame;
    std::copy(std::begin(snap->camera), std::end(snap->camera), frame.camera);
    frame.nearZ = snap->nearZ;
    const ImVec2 size = ImGui::GetIO().DisplaySize;
    frame.camera[7] = size.x / std::max(1.f, size.y);  // aspect of the actual back buffer (as game::Project)
    frame.vertices = snap->vertices;
    frame.indices = snap->indices;
    for (const auto& d : snap->draws) {
        platform::overlay::WorldDraw w;
        bool ready = true;
        for (int i = 0; i < 5; i++) {
            if (d.textures[i].empty()) continue;
            const auto t = platform::overlay::GetTexture(d.textures[i]);
            if (!t.id) { ready = false; continue; }  // still uploading: skip this draw for a frame
            w.textures[i] = t.id;
        }
        if (!ready) continue;
        std::copy(std::begin(d.material), std::end(d.material), w.material);
        std::copy(std::begin(d.light), std::end(d.light), w.light);
        w.blend = d.blend;
        w.greyDefaults = d.grey;
        w.first = d.first;
        w.count = d.count;
        frame.draws.push_back(w);
    }
    if (frame.draws.empty() && platform::overlay::GroundWanted()) {  // nothing to show: one empty triangle carries the depth read-back
        const float* c = frame.camera;
        frame.vertices.assign(3, {c[12] + c[8] * 5, c[13] + c[9] * 5, c[14] + c[10] * 5, 0, 0, 0, 0, 0, 0});
        frame.indices = {0, 1, 2};
        platform::overlay::WorldDraw w;
        w.count = 3;
        frame.draws.push_back(w);
    }
    if (!frame.draws.empty()) platform::overlay::SubmitWorld(std::move(frame));
}

}  // namespace nbl::lab::ror2fx
