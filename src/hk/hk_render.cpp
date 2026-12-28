#include "hk/hk_render.hpp"

#include <algorithm>
#include <cctype>

#include "hk/hk_behaviours.hpp"
#include "hk/hk_particles.hpp"

namespace nbl::hk {

class TextMeshC;  // hk_actions_render.cpp

namespace {
std::string Lower(std::string s) {
    for (char& c : s) c = char(std::tolower(static_cast<unsigned char>(c)));
    return s;
}
bool Contains(const std::string& s, std::initializer_list<const char*> keys) {
    for (const char* k : keys) if (s.find(k) != std::string::npos) return true;
    return false;
}
// Screen/additive mask sprites that extract_arena.py leaves out of the bake.
bool ScreenMask(const std::string& lowerName, const std::string& scene) {
    return Contains(lowerName, {"white_scene_glow", "white_solid", "blanker white", "light solid", "statue death fader", "fader test", "init glow",
                                "col_glow_remasker", "black_fader", "black_solid", "msk_generic", "vignette", "haze2", "gg_beam", "mainglow"}) ||
           (scene.find("Watcher") == std::string::npos && lowerName.find("gg_crowd") != std::string::npos);
}
bool ActorHierarchy(const GameObject* g) {
    // Silksong worlds list their roster actors (data/silksong_roster.json fight.actors).
    const json& extra = g->world->data.contains("actor_names") ? g->world->data["actor_names"] : json::array();
    for (const GameObject* p = g; p; p = p->parent) {
        const std::string n = Lower(p->name);
        for (const auto& a : extra) if (a.is_string() && n.find(a.get<std::string>()) != std::string::npos) return true;
        // Keep in sync with ACTOR_NAMES in tools/hollow_knight/extract_arena.py.
        if (Contains(n, {"hollow knight", "hollow_knight", "hk prime", "battle gate", "boss scene", "godseeker", "glow response", "flash", "nightmare grimm",
                         "grimm_nightmare", "radiance", "hornet", "mantis lord", "black knight", "watcher", "false knight", "mage lord", "lost kin",
                         "white defender", "dung defender", "grey prince", "zote", "nosk", "sly boss", "sheo", "lancer", "lobster", "god tamer"}))
            return true;
    }
    return false;
}

Color MaterialTint(World& w, const MaterialInst& m, Color fallback = {}) {
    Color c = fallback;
    if (!m.def) return c;
    auto pick = [&](const char* name) -> std::optional<Color> {
        if (m.instanced) { if (auto it = m.colors.find(name); it != m.colors.end()) return it->second; }
        if (auto s = w.sharedMaterialColors.find(m.def->id); s != w.sharedMaterialColors.end())
            if (auto it = s->second.find(name); it != s->second.end()) return it->second;
        if (auto it = m.def->colors.find(name); it != m.def->colors.end()) return it->second;
        return std::nullopt;
    };
    const std::string& shader = m.def->shader;
    if (shader.find("Particles") != std::string::npos) {
        if (auto t = pick("_TintColor")) return {t->r * 2, t->g * 2, t->b * 2, t->a * 2};
        return c;
    }
    if (shader.rfind("tk2d", 0) == 0) return c;
    if (auto t = pick("_Color")) return *t;
    return c;
}

int SortLayer(World& w, int id) {
    auto it = w.sortingLayerOrder.find(uint32_t(id));
    return it == w.sortingLayerOrder.end() ? 0 : it->second;
}

void Flash(const GameObject* g, DrawMesh& m) {
    if (auto* f = g->Get<SpriteFlashC>(); f && f->current > 0) {
        m.flashAmount = f->current;
        m.flashColor = f->flashColour;
    }
}
}  // namespace

void MarkBakedScenery(World& w) {
    const std::string scene = w.data.value("scene", std::string());
    for (const auto& o : w.objects) {
        if (Lower(o->name).find("godseeker") != std::string::npos) { o->baked = true; continue; }
        if (o->prefabAsset || o->destroyed || !o->Get<SpriteRendererC>()) continue;
        if (o->instanceMap != w.sceneMap) continue;  // spawned at runtime
        const std::string n = Lower(o->name);
        if (ScreenMask(n, scene)) { o->baked = true; continue; }  // excluded masks stay hidden
        if (ActorHierarchy(o.get())) continue;
        o->baked = true;
    }
}

void CollectDraws(World& w, std::vector<DrawMesh>& meshes, std::vector<DrawText>& texts, Bounds2 view) {
    meshes.clear();
    texts.clear();
    for (const auto& owned : w.objects) {
        GameObject* g = owned.get();
        if (g->destroyed || g->prefabAsset || g->baked || !g->ActiveInHierarchy()) continue;
        const Affine m = [&] { return g->LocalToWorld(); }();
        const Vec3 origin = m.Point({});
        if (origin.x < view.min.x - 30 || origin.x > view.max.x + 30 || origin.y < view.min.y - 30 || origin.y > view.max.y + 30) continue;
        const size_t firstMesh = meshes.size();
        struct FadeApply {  // Silksong NestedFadeGroup alpha on everything this object draws
            std::vector<DrawMesh>& m; size_t first; const GameObject* g;
            ~FadeApply() { if (m.size() > first) { const float a = FadeAlpha(g); if (a < 1) for (size_t i = first; i < m.size(); i++) m[i].color.a *= a; } }
        } fadeApply{meshes, firstMesh, g};

        // tk2d sprite + MeshRenderer.
        if (auto* sprite = g->Get<Tk2dSprite>(); sprite && sprite->collection) {
            auto* mr = g->Get<MeshRendererC>();
            if (mr && mr->enabled && sprite->spriteId >= 0 && sprite->spriteId < int(sprite->collection->sprites.size())) {
                const SpriteDef& def = sprite->collection->sprites[sprite->spriteId];
                DrawMesh d;
                const int matIndex = std::clamp(def.material, 0, std::max(0, int(sprite->collection->textures.size()) - 1));
                d.texture = matIndex < int(sprite->collection->textures.size()) ? sprite->collection->textures[matIndex] : std::string();
                Color tint{};
                if (!mr->materials.empty()) {
                    tint = MaterialTint(w, mr->materials[0]);
                    if (mr->materials[0].def) d.blend = BlendForShader(mr->materials[0].def->shader);
                } else if (matIndex < int(sprite->collection->materials.size())) {
                    if (auto it = w.materials.find(sprite->collection->materials[matIndex]); it != w.materials.end()) d.blend = BlendForShader(it->second.shader);
                }
                d.color = sprite->color * tint;
                for (size_t i = 0; i < def.positions.size(); i++) {
                    const Vec2 p = def.positions[i];
                    d.positions.push_back(m.Point({p.x * sprite->scale.x, p.y * sprite->scale.y, 0}));
                    const Vec2 uv = i < def.uvs.size() ? def.uvs[i] : Vec2{};
                    d.uvs.push_back({uv.x, 1 - uv.y});
                }
                for (int idx : def.indices) d.indices.push_back(uint16_t(idx));
                if (d.indices.empty() && d.positions.size() == 4) d.indices = {0, 1, 2, 2, 1, 3};
                d.sortLayer = SortLayer(w, mr->sortingLayer);
                d.sortOrder = mr->sortingOrder;
                d.z = origin.z;
                d.object = g->uid;
                Flash(g, d);
                if (d.color.a > .001f && !d.positions.empty()) meshes.push_back(std::move(d));
            }
        }
        // SpriteRenderer.
        if (auto* sr = g->Get<SpriteRendererC>(); sr && sr->enabled && sr->sprite) {
            const UnitySprite& s = *sr->sprite;
            const auto tex = w.textures.find(s.texture);
            if (tex != w.textures.end() && tex->second.width > 0) {
                DrawMesh d;
                d.texture = s.texture;
                const float w0 = s.rect[2], h0 = s.rect[3];
                float x0 = -s.pivot.x * w0 / s.ppu, x1 = (1 - s.pivot.x) * w0 / s.ppu;
                float y0 = -s.pivot.y * h0 / s.ppu, y1 = (1 - s.pivot.y) * h0 / s.ppu;
                if (sr->flipX) { std::swap(x0, x1); x0 = -x0; x1 = -x1; }
                if (sr->flipY) { std::swap(y0, y1); y0 = -y0; y1 = -y1; }
                const float tw = float(tex->second.width), th = float(tex->second.height);
                const float u0 = s.textureRect[0] / tw, u1 = (s.textureRect[0] + s.textureRect[2]) / tw;
                const float v0 = 1 - s.textureRect[1] / th, v1 = 1 - (s.textureRect[1] + s.textureRect[3]) / th;
                d.positions = {m.Point({x0, y0, 0}), m.Point({x1, y0, 0}), m.Point({x0, y1, 0}), m.Point({x1, y1, 0})};
                d.uvs = {{u0, v0}, {u1, v0}, {u0, v1}, {u1, v1}};
                d.indices = {0, 1, 2, 2, 1, 3};
                Color tint{};
                if (!sr->materials.empty()) {
                    tint = MaterialTint(w, sr->materials[0]);
                    if (sr->materials[0].def) d.blend = BlendForShader(sr->materials[0].def->shader);
                }
                d.color = sr->color * tint;
                d.sortLayer = SortLayer(w, sr->sortingLayer);
                d.sortOrder = sr->sortingOrder;
                d.z = origin.z;
                d.object = g->uid;
                Flash(g, d);
                if (d.color.a > .001f) meshes.push_back(std::move(d));
            }
        }
        // Particles (billboards in the XY plane).
        if (auto* ps = g->Get<ParticleSystemC>(); ps && ps->rendererEnabled && !ps->particles.empty() && !ps->materials.empty() && ps->materials[0].def) {
            const MaterialInst& mat = ps->materials[0];
            const std::string texture = mat.def->mainTexture;
            if (!texture.empty()) {
                const Color tint = MaterialTint(w, mat);
                const Blend blend = BlendForShader(mat.def->shader);
                // Size follows the transform only in Hierarchy (lossy) or Local
                // scaling mode; Shape mode scales the emitter shape alone.
                const Vec3 scale = ps->scalingMode == 0 ? g->LossyScale() : ps->scalingMode == 1 ? g->localScale : Vec3{1, 1, 1};
                const float sizeScale = std::max(std::abs(scale.x), std::abs(scale.y));
                DrawMesh d;
                d.texture = texture;
                d.blend = blend;
                d.color = {1, 1, 1, 1};
                d.sortLayer = SortLayer(w, ps->sortingLayer);
                d.sortOrder = ps->sortingOrder;
                d.z = origin.z;
                d.object = g->uid;
                for (const auto& p : ps->particles) {
                    if (d.positions.size() > 60000) break;
                    const float life = Clamp01(p.age / p.lifetime);
                    Color c = p.color * tint;
                    if (ps->colorEnabled) c = c * ps->colorOverLifetime.Evaluate(life, p.random);
                    if (c.a <= .001f) continue;
                    float size = p.size * (ps->sizeEnabled ? ps->sizeOverLifetime.Evaluate(life, p.random) : 1.f);
                    if (!ps->worldSpace) size *= sizeScale;
                    const Vec3 at = ps->worldSpace ? p.position : m.Point(p.position);
                    // ParticleSystemRenderer.maxParticleSize: a fraction of the view
                    // height (HK's 38.1-unit camera frames ~16.9 units at the play plane).
                    if (ps->maxParticleSize > 0) {
                        constexpr float kViewHeight = 16.9f, kCameraDistance = 38.1f;
                        const float depth = std::max(.1f, kCameraDistance + at.z);
                        size = std::min(size, ps->maxParticleSize * kViewHeight * depth / kCameraDistance);
                    }
                    const float h = size * .5f, rot = -p.rotation * kDeg2Rad;
                    const float cs = std::cos(rot), sn = std::sin(rot);
                    auto corner = [&](float x, float y) { return Vec3{at.x + x * cs - y * sn, at.y + x * sn + y * cs, at.z}; };
                    float u0 = 0, v0 = 0, u1 = 1, v1 = 1;
                    if (ps->sheetEnabled) {
                        const int tiles = ps->tilesX * ps->tilesY;
                        int frame;
                        if (ps->sheetAnimation == 1) {
                            const int col = int(ps->frameOverTime.Evaluate(life, p.random) * float(ps->tilesX * ps->sheetCycles)) % ps->tilesX;
                            frame = std::clamp(p.frame, 0, ps->tilesY - 1) * ps->tilesX + col;
                        } else frame = (p.frame + int(ps->frameOverTime.Evaluate(life, p.random) * float(tiles * ps->sheetCycles))) % std::max(1, tiles);
                        const int fx = frame % ps->tilesX, fy = frame / ps->tilesX;
                        u0 = float(fx) / float(ps->tilesX);
                        u1 = float(fx + 1) / float(ps->tilesX);
                        v0 = float(fy) / float(ps->tilesY);
                        v1 = float(fy + 1) / float(ps->tilesY);
                    }
                    const uint16_t base = uint16_t(d.positions.size());
                    if (ps->renderMode == 1) {  // stretched along velocity
                        Vec2 v{p.velocity.x, p.velocity.y};
                        const float speed = v.Length();
                        const Vec2 dir = speed > 0 ? v * (1 / speed) : Vec2{1, 0};
                        const float len = size * ps->lengthScale + speed * ps->velocityScale;
                        const Vec2 n{-dir.y, dir.x};
                        const Vec3 tail{at.x - dir.x * len, at.y - dir.y * len, at.z};
                        d.positions.push_back({tail.x + n.x * h, tail.y + n.y * h, at.z});
                        d.positions.push_back({at.x + n.x * h, at.y + n.y * h, at.z});
                        d.positions.push_back({tail.x - n.x * h, tail.y - n.y * h, at.z});
                        d.positions.push_back({at.x - n.x * h, at.y - n.y * h, at.z});
                    } else {
                        d.positions.push_back(corner(-h, -h));
                        d.positions.push_back(corner(h, -h));
                        d.positions.push_back(corner(-h, h));
                        d.positions.push_back(corner(h, h));
                    }
                    d.uvs.push_back({u0, v1});
                    d.uvs.push_back({u1, v1});
                    d.uvs.push_back({u0, v0});
                    d.uvs.push_back({u1, v0});
                    for (uint16_t i : {0, 1, 2, 2, 1, 3}) d.indices.push_back(uint16_t(base + i));
                    // Per-particle colour: emit separate meshes when colours differ.
                    if (d.color == Color{1, 1, 1, 1} && base == 0) d.color = c;
                    else if (!(d.color == c)) {
                        // Flush the previous batch and start a new one for this colour.
                        DrawMesh next = d;
                        next.positions.assign(d.positions.end() - 4, d.positions.end());
                        next.uvs.assign(d.uvs.end() - 4, d.uvs.end());
                        next.indices = {0, 1, 2, 2, 1, 3};
                        next.color = c;
                        d.positions.resize(d.positions.size() - 4);
                        d.uvs.resize(d.uvs.size() - 4);
                        d.indices.resize(d.indices.size() - 6);
                        if (!d.positions.empty()) meshes.push_back(d);
                        d = std::move(next);
                    }
                }
                if (!d.positions.empty()) meshes.push_back(std::move(d));
            }
        }
    }
    // Unity transparent order: sorting layer, order in layer, then far-to-near.
    std::stable_sort(meshes.begin(), meshes.end(), [](const DrawMesh& a, const DrawMesh& b) {
        if (a.sortLayer != b.sortLayer) return a.sortLayer < b.sortLayer;
        if (a.sortOrder != b.sortOrder) return a.sortOrder < b.sortOrder;
        return a.z > b.z;
    });
    (void)texts;
}

}  // namespace nbl::hk
