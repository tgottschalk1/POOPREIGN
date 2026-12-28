#pragma once
// Hollow Knight runtime: a small Unity-compatible object model that runs the
// original PlayMaker FSMs and HK component logic exported by
// tools/hollow_knight/export_world.py. It has no Nightreign dependencies; the
// DLL bridge (src/lab/hollow_knight.cpp) and the offline simulator
// (tools/hk_sim.cpp) drive it through Host.
#include <array>
#include <cstdint>
#include <functional>
#include <map>
#include <memory>
#include <random>
#include <set>
#include <string>
#include <string_view>
#include <unordered_map>
#include <vector>

#include <nlohmann/json.hpp>

#include "hk/hk_math.hpp"

namespace nbl::hk {

using json = nlohmann::json;

// json::value(key, default) as a reference into the document: value() copies the whole subtree, which made spawning a
// prefab stall the game (2026-12-24). Same result for a missing key, same exception for a non-object.
inline const json& JRefOr(const json& j, const char* key, const json& missing) {
    if (!j.is_object()) (void)j.value(key, 0);  // throws like value()
    const auto it = j.find(key);
    return it == j.end() ? missing : *it;
}
inline const json& JRefNull(const json& j, const char* key) { static const json none; return JRefOr(j, key, none); }
inline const json& JRefArray(const json& j, const char* key) { static const json none = json::array(); return JRefOr(j, key, none); }
inline const json& JRefObject(const json& j, const char* key) { static const json none = json::object(); return JRefOr(j, key, none); }

// dynamic_cast with the answer remembered per dynamic type (its vtable). Component classes have no virtual bases, so
// the offset from the Component to the T inside one dynamic type is always the same.
template <class T, class Base> T* FastCast(Base* c) {
    if (!c) return nullptr;
    struct Slot { const void* type; std::ptrdiff_t offset; bool is; };
    static thread_local Slot slots[128]{};
    const void* type = *reinterpret_cast<const void* const*>(c);
    Slot& slot = slots[(reinterpret_cast<std::uintptr_t>(type) >> 3 ^ reinterpret_cast<std::uintptr_t>(type) >> 10) & 127];
    if (slot.type != type) {
        T* t = dynamic_cast<T*>(c);
        slot = {type, t ? reinterpret_cast<const char*>(t) - reinterpret_cast<const char*>(c) : 0, t != nullptr};
        return t;
    }
    return slot.is ? reinterpret_cast<T*>(const_cast<char*>(reinterpret_cast<const char*>(c)) + slot.offset) : nullptr;
}
class World;
class GameObject;
class Component;
class Collider2D;
class Rigidbody2D;
class FsmComponent;
class Fsm;

// ---------------------------------------------------------------------------
// Assets
struct SpriteDef {
    std::string name;
    int material = 0;
    std::vector<Vec2> positions, uvs;
    std::vector<int> indices;
    // tk2dSpriteDefinition collider (Silksong worlds generate it per sprite):
    // colliderType Unset 0, None 1, Box 2, Mesh 3; box = {centre, half extents}.
    int colliderType = 0;
    bool physics2D = false;
    std::vector<Vec2> colliderVertices;
    std::vector<std::vector<Vec2>> polygonColliders, edgeColliders;
};
struct Collection {
    std::string id, name;
    std::vector<std::string> textures;   // texture asset ids per material slot
    std::vector<std::string> materials;  // material asset ids
    std::vector<SpriteDef> sprites;
};
struct ClipFrame {
    const Collection* collection = nullptr;
    int sprite = 0;
    bool trigger = false;
    std::string info;
    int eventInt = 0;
    float eventFloat = 0;
};
struct Clip {
    std::string name;
    float fps = 15;
    int loopStart = 0;
    int wrap = 0;  // tk2d: Loop, LoopSection, Once, PingPong, RandomFrame, RandomLoop, Single
    std::vector<ClipFrame> frames;
};
struct Library {
    std::string id, name;
    std::vector<Clip> clips;
    const Clip* Find(std::string_view n) const {
        for (const auto& c : clips) if (c.name == n) return &c;
        return nullptr;
    }
    int IndexOf(const Clip* c) const {
        for (size_t i = 0; i < clips.size(); i++) if (&clips[i] == c) return int(i);
        return -1;
    }
};
struct UnitySprite {
    std::string texture;
    float rect[4]{}, textureRect[4]{};
    Vec2 pivot{.5f, .5f};
    float ppu = 100;
};
struct MaterialDef {
    std::string id, name, shader, mainTexture;
    std::map<std::string, Color> colors;
    std::map<std::string, float> floats;
    // Every texture slot with its tiling (Unity _ST): RoR2 Cloud Remap uses _MainTex, _Cloud1Tex, _Cloud2Tex, _RemapTex.
    struct Slot { std::string texture; float scale[2] = {1, 1}, offset[2] = {0, 0}; };
    std::map<std::string, Slot> slots;
};
struct TextureDef {
    std::string file;
    int width = 0, height = 0;
};
struct AudioDef {
    std::string name, file;
    float length = 0;
};

enum class Blend : uint8_t { Alpha, Additive, Premultiplied, Multiply, Screen };
Blend BlendForShader(std::string_view shader);

// A renderer's instantiated material (Unity clones on renderer.material access).
struct MaterialInst {
    const MaterialDef* def = nullptr;
    bool instanced = false;  // renderer.material was written (otherwise shared asset values apply)
    std::map<std::string, Color> colors;
    std::map<std::string, float> floats;
    Color GetColor(const std::string& name, Color fallback = {}) const {
        if (auto it = colors.find(name); it != colors.end()) return it->second;
        return fallback;
    }
};

// ---------------------------------------------------------------------------
// Host services implemented by the Nightreign bridge or the offline simulator.
struct Host {
    virtual ~Host() = default;
    virtual void Log(const std::string& text) = 0;
    // One-shot audio clip at a world position (source units).
    virtual void PlayOneShot(const std::string& audioId, float volume, float pitch, Vec3 at) = 0;
    // Looping/held AudioSource playback; returns a handle (0 = failed).
    virtual int PlaySource(const std::string& audioId, float volume, float pitch, bool loop, Vec3 at) = 0;
    virtual void StopSource(int handle) = 0;
    virtual bool SourcePlaying(int handle) = 0;
    virtual void SetSourceVolume(int handle, float volume) = 0;
    virtual void SetSourcePitch(int handle, float pitch) = 0;
    // Music cue (HK MusicCue asset name) and snapshot transitions.
    virtual void ApplyMusicCue(const std::string& cue, float delay, bool applySnapshot) {}
    virtual void CameraShake(const std::string& kind, float strength, float duration) {}
    virtual void HeroDamaged(GameObject* source, int damage, int hazardType, Vec2 direction) {}
    virtual void BossSceneEnded() {}
};

// ---------------------------------------------------------------------------
// Components
class Component {
public:
    GameObject* go = nullptr;
    bool enabled = true;
    bool awoken = false, started = false, enabledActive = false;
    virtual ~Component() = default;
    virtual std::string_view TypeName() const = 0;
    // Unity lifecycle.
    virtual void Awake() {}
    virtual void OnEnable() {}
    virtual void Start() {}
    virtual void Update() {}
    virtual void FixedUpdate() {}
    virtual void LateUpdate() {}
    virtual void OnDisable() {}
    virtual void OnDestroy() {}
    // Physics messages.
    virtual void OnTriggerEnter2D(Collider2D*) {}
    virtual void OnTriggerStay2D(Collider2D*) {}
    virtual void OnTriggerExit2D(Collider2D*) {}
    virtual void OnCollisionEnter2D(const struct Collision2D&) {}
    virtual void OnCollisionStay2D(const struct Collision2D&) {}
    virtual void OnCollisionExit2D(const struct Collision2D&) {}
    // GameObject.SendMessage; returns true if handled.
    virtual bool Message(std::string_view method, const struct MessageArg&) { return false; }
    // Method call with arguments and a return value (Silksong CallMethodProper);
    // defaults to Message with the first argument.
    virtual bool Invoke(std::string_view method, const std::vector<struct MessageArg>& args, struct MessageArg& result);
    // Does `enabled` gate Update/messages (Behaviour) or only rendering (Renderer/Collider)?
    virtual bool IsBehaviour() const { return true; }
    bool ActiveAndEnabled() const;
};

struct MessageArg {
    enum class Kind { None, Bool, Int, Float, String, Vector2, Vector3, GameObject, Object } kind = Kind::None;
    bool b = false;
    int i = 0;
    float f = 0;
    std::string s;
    Vec3 v;
    GameObject* go = nullptr;
};

class Transformless : public Component {};

// tk2d sprite + its MeshRenderer.
class Tk2dSprite : public Component {
public:
    std::string_view TypeName() const override { return "tk2dSprite"; }
    const Collection* collection = nullptr;
    int spriteId = 0;
    Color color{};
    Vec3 scale{1, 1, 1};
    bool IsBehaviour() const override { return false; }
    void SetSprite(const Collection* c, int id) { if (c) collection = c; spriteId = id; UpdateCollider(); }
    void Start() override { UpdateCollider(); }
    // tk2dBaseSprite.UpdateCollider (Silksong worlds): colliders follow the sprite.
    void UpdateCollider();
    Collider2D* generatedBox = nullptr;
    std::vector<Collider2D*> generatedPolygons, generatedEdges;
};

class Tk2dAnimator : public Component {
public:
    std::string_view TypeName() const override { return "tk2dSpriteAnimator"; }
    const Library* library = nullptr;
    int defaultClipId = 0;
    bool playAutomatically = false, playAutomaticallyOnEnable = false, hasStarted = false;
    const Clip* currentClip = nullptr;
    float clipTime = 0, clipFps = -1;
    int previousFrame = -1;
    bool playing = false, paused = false;
    // PlayMaker actions install these delegates (one each, last writer wins).
    std::function<void(Tk2dAnimator*, const Clip*, int)> eventTriggered;
    std::function<void(Tk2dAnimator*, const Clip*)> completed;
    // Who installed each delegate (Silksong actions remove only their own on exit).
    const void* eventOwner = nullptr;
    const void* completedOwner = nullptr;
    // Watchers registered as events (Tk2dWatchAnimationEvents etc.).
    void Start() override;
    void OnEnable() override;
    void LateUpdate() override;
    void Play(std::string_view name);
    void Play(const Clip* clip, float startTime = 0, float overrideFps = 0);
    void PlayFromFrame(int frame);
    void PlayFromFrame(std::string_view name, int frame);
    void Stop() { playing = false; }
    void Pause() { paused = true; }
    void Resume() { paused = false; }
    bool IsPlaying(std::string_view name) const { return playing && currentClip && currentClip->name == name; }
    bool IsPlaying(const Clip* clip) const { return playing && currentClip == clip; }
    int CurrentFrame() const;
    float ClipTimeSeconds() const { return clipFps > 0 ? clipTime / clipFps : (currentClip ? clipTime / currentClip->fps : 0); }
    void SetFrame(int frame, bool triggerEvent = true);
    void UpdateAnimation(float dt);
    const Clip* DefaultClip() const { return library && defaultClipId >= 0 && defaultClipId < int(library->clips.size()) ? &library->clips[defaultClipId] : nullptr; }
private:
    void WarpClipToLocalTime(const Clip* clip, float time);
    void SetFrameInternal(int frame);
    void ProcessEvents(int start, int last, int direction);
    void OnCompleted();
    void SetSprite(const ClipFrame& f);
};

class MeshRendererC : public Component {
public:
    std::string_view TypeName() const override { return "MeshRenderer"; }
    std::vector<MaterialInst> materials;
    int sortingLayer = 0, sortingOrder = 0;
    // the sibling MeshFilter's mesh (RoR2 projectile ghosts: Clay pot, Titan rock, Grandparent boulder), object space
    std::vector<Vec3> meshVertices, meshNormals;
    std::vector<Vec2> meshUvs;
    std::vector<int> meshIndices;
    bool IsBehaviour() const override { return false; }
};

// Unity LineRenderer (RoR2 lasers / tracers): drawn by lab/ror2_fx as camera-facing ribbons.
class LineRendererC : public Component {
public:
    std::string_view TypeName() const override { return "LineRenderer"; }
    std::vector<MaterialInst> materials;
    std::vector<Vec3> positions;
    bool worldSpace = true, loop = false;
    float width = 1;
    std::vector<std::pair<float, float>> widthCurve;            // (t, value)
    std::vector<std::pair<float, Color>> colorKeys;             // (t, rgb)
    std::vector<std::pair<float, float>> alphaKeys;             // (t, a)
    int textureMode = 0;  // 0 stretch, 1 tile
    bool IsBehaviour() const override { return false; }
    float WidthAt(float t) const {
        if (widthCurve.empty()) return 1;
        if (t <= widthCurve.front().first) return widthCurve.front().second;
        for (size_t i = 1; i < widthCurve.size(); i++)
            if (t <= widthCurve[i].first) {
                const auto& a = widthCurve[i - 1]; const auto& b = widthCurve[i];
                const float f = b.first > a.first ? (t - a.first) / (b.first - a.first) : 0;
                return a.second + (b.second - a.second) * f;
            }
        return widthCurve.back().second;
    }
    Color ColorAt(float t) const {
        Color c{1, 1, 1, 1};
        auto lerpKeys = [&](auto& keys, auto get) {
            if (keys.empty()) return;
            if (t <= keys.front().first) { get(keys.front().second, 1.f, keys.front().second); return; }
            for (size_t i = 1; i < keys.size(); i++)
                if (t <= keys[i].first) {
                    const float f = keys[i].first > keys[i - 1].first ? (t - keys[i - 1].first) / (keys[i].first - keys[i - 1].first) : 0;
                    get(keys[i - 1].second, 1 - f, keys[i].second);
                    return;
                }
            get(keys.back().second, 1.f, keys.back().second);
        };
        lerpKeys(colorKeys, [&](const Color& a, float wa, const Color& b) { c.r = a.r * wa + b.r * (1 - wa); c.g = a.g * wa + b.g * (1 - wa); c.b = a.b * wa + b.b * (1 - wa); });
        lerpKeys(alphaKeys, [&](float a, float wa, float b) { c.a = a * wa + b * (1 - wa); });
        return c;
    }
};

// Unity Light (RoR2 effect point lights): lab/ror2_fx approximates its lighting as a ground glow and a halo.
class LightC : public Component {
public:
    std::string_view TypeName() const override { return "Light"; }
    int lightType = 2;  // UnityEngine.LightType: 0 spot, 1 directional, 2 point
    Color color{1, 1, 1, 1};
    float intensity = 1, range = 10;
    bool IsBehaviour() const override { return false; }
};

// Unity TrailRenderer (RoR2 projectile trails): the object's recent world positions (newest first) drawn by
// lab/ror2_fx as a camera-facing ribbon; width / colour curves run from the head (t 0) to the tail (t 1).
class TrailRendererC : public LineRendererC {
public:
    std::string_view TypeName() const override { return "TrailRenderer"; }
    float time = 1, minVertexDistance = .1f;
    bool emitting = true;
    std::vector<std::pair<Vec3, float>> points;  // (world position, age s), newest first
};

class SpriteRendererC : public Component {
public:
    std::string_view TypeName() const override { return "SpriteRenderer"; }
    const UnitySprite* sprite = nullptr;
    Color color{};
    bool flipX = false, flipY = false;
    std::vector<MaterialInst> materials;
    int sortingLayer = 0, sortingOrder = 0;
    bool IsBehaviour() const override { return false; }
};

struct Bounds2 {
    Vec2 min{1e30f, 1e30f}, max{-1e30f, -1e30f};
    void Add(Vec2 p) { min.x = std::min(min.x, p.x); min.y = std::min(min.y, p.y); max.x = std::max(max.x, p.x); max.y = std::max(max.y, p.y); }
    bool Valid() const { return min.x <= max.x; }
    Vec2 Center() const { return (min + max) * .5f; }
    Vec2 Extents() const { return (max - min) * .5f; }
    bool Overlaps(const Bounds2& o) const { return min.x <= o.max.x && max.x >= o.min.x && min.y <= o.max.y && max.y >= o.min.y; }
};

// World-space collider geometry: polygons (closed loops), chains (open edges) and circles.
struct Shape2 {
    std::vector<std::vector<Vec2>> polygons;
    std::vector<std::vector<Vec2>> chains;
    std::vector<std::pair<Vec2, float>> circles;
    Bounds2 bounds;
};

class Collider2D : public Component {
public:
    enum class Kind { Box, Circle, Polygon, Edge } kind = Kind::Box;
    std::string_view TypeName() const override {
        switch (kind) {
            case Kind::Box: return "BoxCollider2D";
            case Kind::Circle: return "CircleCollider2D";
            case Kind::Polygon: return "PolygonCollider2D";
            default: return "EdgeCollider2D";
        }
    }
    bool isTrigger = false;
    Vec2 offset, size{1, 1};
    float radius = .5f, edgeRadius = 0;
    std::vector<std::vector<Vec2>> paths;
    bool IsBehaviour() const override { return false; }
    void Awake() override;
    Rigidbody2D* AttachedRigidbody() const;
    Shape2 WorldShape() const { Shape2 s; WorldShape(s); return s; }
    void WorldShape(Shape2& s) const;  // reuses the memory of s
    Bounds2 WorldBounds() const { return WorldShape().bounds; }
};

class Rigidbody2D : public Component {
public:
    std::string_view TypeName() const override { return "Rigidbody2D"; }
    int bodyType = 0;  // 0 Dynamic, 1 Kinematic, 2 Static
    bool simulated = true;
    float mass = 1, gravityScale = 1, drag = 0, angularDrag = 0;
    int constraints = 0;  // 1 freeze X, 2 freeze Y, 4 freeze rotation
    Vec2 velocity;
    Vec2 stepMotion;  // displacement integrated this physics step (edge sweep side)
    float angularVelocity = 0;
    bool IsKinematic() const { return bodyType == 1; }
    void SetKinematic(bool k) { bodyType = k ? 1 : 0; }
    bool IsBehaviour() const override { return false; }
    // Per-step contact state for CheckCollisionSide etc.
    struct Contact { Collider2D* self = nullptr; Collider2D* other = nullptr; Vec2 normal, point; };
    std::vector<Contact> contacts;
};

struct ContactPoint2D {
    Vec2 point, normal;
    Collider2D* collider = nullptr;
    Collider2D* otherCollider = nullptr;
};
struct Collision2D {
    GameObject* gameObject = nullptr;  // the other object
    Collider2D* collider = nullptr;     // other collider
    Collider2D* otherCollider = nullptr;  // this object's collider
    Rigidbody2D* rigidbody = nullptr;
    std::vector<ContactPoint2D> contacts;
    Vec2 relativeVelocity;
};

class AudioSourceC : public Component {
public:
    std::string_view TypeName() const override { return "AudioSource"; }
    std::string clip;
    float volume = 1, pitch = 1;
    bool loop = false, playOnAwake = false, mute = false;
    int handle = 0;
    std::vector<int> oneShots;
    void OnEnable() override;
    void OnDisable() override;
    void Play();
    void Stop();
    void PlayOneShot(const std::string& clipId, float volumeScale = 1);
    bool IsPlaying() const;
};

class AnimatorC : public Component {
public:
    std::string_view TypeName() const override { return "Animator"; }
    std::string controller;
    std::string state;
    // Layer-0 Mecanim states exported with their clip timing and AnimationEvents
    // (Silksong CaptureAnimationEvent etc.). Poses are not simulated.
    struct ClipEvent { float time = 0; std::string function, s; float f = 0; int i = 0; };
    struct StateInfo { float speed = 1, length = 0; bool loop = false; std::vector<ClipEvent> events; };
    std::unordered_map<std::string, StateInfo> states;
    std::string defaultState;
    float time = 0;  // seconds into the current state's clip
    bool started = false;
    void Play(const std::string& name, float normalizedTime = 0);
    const StateInfo* Current() const;
    float CurrentLength() const;  // state duration in seconds at its speed (0 = unknown)
    void Start() override;
    void Update() override;
};

// Unknown or data-only MonoBehaviours (kept so GetComponent/HasComponent and
// SendMessage targets behave, and so bridge code can read their fields).
class GenericBehaviour : public Component {
public:
    std::string type;
    json data;
    std::string_view TypeName() const override { return type; }
};

// ---------------------------------------------------------------------------
class GameObject {
public:
    World* world = nullptr;
    int uid = 0;
    std::string defId, name, tag;
    int layer = 0;
    bool activeSelf = true, destroyed = false, prefabAsset = false;
    bool baked = false;  // drawn by the native scenery bake, not the overlay
    GameObject* parent = nullptr;
    std::vector<GameObject*> children;
    Vec3 localPosition;
    Quat localRotation;
    Vec3 localScale{1, 1, 1};
    std::vector<std::unique_ptr<Component>> components;
    GameObject* spawnedFrom = nullptr;  // ObjectPool prefab
    std::shared_ptr<std::unordered_map<std::string, GameObject*>> instanceMap;

    bool ActiveInHierarchy() const;
    bool Alive() const { return !destroyed; }
    Affine LocalToWorld() const;
    Vec3 Position() const;
    void SetPosition(Vec3 p);
    Quat Rotation() const;
    void SetRotation(Quat q);
    Vec3 LossyScale() const;
    Vec3 EulerAngles() const { return Rotation().EulerAngles(); }
    void SetEulerAngles(Vec3 e) { SetRotation(Quat::Euler(e)); }
    Vec3 LocalEulerAngles() const { return localRotation.EulerAngles(); }
    void SetLocalEulerAngles(Vec3 e) { localRotation = Quat::Euler(e); }
    void SetActive(bool value);
    void SetParent(GameObject* p, bool worldPositionStays = true);
    GameObject* Find(std::string_view path) const;  // Transform.Find
    GameObject* Root();
    template <class T> T* Get() const {
        for (const auto& c : components) if (auto* t = FastCast<T>(c.get())) return t;
        return nullptr;
    }
    template <class T> std::vector<T*> GetAll() const {
        std::vector<T*> out;
        for (const auto& c : components) if (auto* t = FastCast<T>(c.get())) out.push_back(t);
        return out;
    }
    Component* GetByName(std::string_view type) const;
    template <class T> T* GetInParent() const {
        for (const GameObject* g = this; g; g = g->parent) if (auto* t = g->Get<T>()) return t;
        return nullptr;
    }
    void SendMessage(std::string_view method, const MessageArg& arg = {}, bool requireReceiver = false);
    void BroadcastMessage(std::string_view method, const MessageArg& arg = {});
    void SendMessageUpwards(std::string_view method, const MessageArg& arg = {});
};

inline bool Alive(const GameObject* g) { return g && !g->destroyed; }

// Proxy registrations (PlayMakerUnity2DProxy delegates and similar).
struct ProxyListener {
    enum class Kind { TriggerEnter, TriggerStay, TriggerExit, CollisionEnter, CollisionStay, CollisionExit } kind;
    void* owner = nullptr;
    std::function<void(Collider2D*, const Collision2D*)> fn;
};

// ---------------------------------------------------------------------------
class World {
public:
    explicit World(Host* host);
    ~World();
    Host* host = nullptr;
    std::string root;  // directory of world.json (textures/audio relative)
    json data;
    bool silksong = false;  // world.json source_game == "silksong"

    // Settings from the HK install.
    Vec2 gravity{0, -60};
    float particleGravity = -9.81f;  // Physics.gravity.y for ParticleSystem gravityModifier (RoR2: -30)
    std::array<uint32_t, 32> collisionMatrix{};
    std::vector<std::string> layerNames, tags;
    std::unordered_map<uint32_t, int> sortingLayerOrder;  // uniqueID -> draw order
    float fixedDeltaTime = .02f, maxDeltaTime = .3333f;

    // Assets.
    std::unordered_map<std::string, Collection> collections;
    std::unordered_map<std::string, Library> libraries;
    std::unordered_map<std::string, UnitySprite> sprites;
    std::unordered_map<std::string, MaterialDef> materials;
    std::unordered_map<std::string, TextureDef> textures;
    std::unordered_map<std::string, AudioDef> audio;

    // Objects (never freed during a session; destroyed objects stay as tombstones).
    std::vector<std::unique_ptr<GameObject>> objects;
    std::unordered_map<std::string, const json*> defs;
    std::shared_ptr<std::unordered_map<std::string, GameObject*>> sceneMap;
    std::unordered_map<std::string, GameObject*> prefabs;  // prefab asset objects (inactive templates)
    std::unordered_map<GameObject*, std::vector<GameObject*>> pool;
    std::vector<FsmComponent*> fsmList;  // PlayMakerFSM.FsmList (enabled components)
    // PlayMakerGlobals: FsmVariables.GlobalVariables, held by an owner-only Fsm.
    std::unique_ptr<Fsm> globalVariables;
    GameObject* gameManager = nullptr;
    GameObject* cameraParent = nullptr;  // CameraParent stand-in; its FSM events become host camera shakes
    void SetGlobalObject(const std::string& name, GameObject* value);
    // HeroBox.CheckForDamage, sampled at the source physics cadence.
    struct HeroHit {
        GameObject* source = nullptr;
        int damage = 0, hazardType = 1;
        int side = -1;
        bool RespawnsHero() const { return hazardType == 2 || hazardType == 3 || hazardType == 5; }
    };
    HeroHit HeroHazard() const;
    HeroHit heroContact;
    // Physics2D.IgnoreCollision pairs (unordered).
    std::set<std::pair<const Collider2D*, const Collider2D*>> ignoredCollisions;
    void IgnoreCollision(const Collider2D* a, const Collider2D* b) { ignoredCollisions.insert(a < b ? std::pair{a, b} : std::pair{b, a}); }
    bool Ignored(const Collider2D* a, const Collider2D* b) const { return ignoredCollisions.contains(a < b ? std::pair{a, b} : std::pair{b, a}); }
    bool CameraEvent(GameObject* target, const std::string& event);
    std::vector<std::vector<ProxyListener>*> proxyLists;
    std::unordered_map<GameObject*, std::vector<ProxyListener>> proxies;
    std::map<std::string, std::map<std::string, Color>> sharedMaterialColors;  // asset material SetColor
    std::map<std::string, GameObject*> staticVariables;
    std::map<std::string, json> playerData;  // PlayerData stand-in
    std::unordered_map<std::string, std::vector<class EventRegisterC*>> eventRegisters;

    // Time.
    float time = 0, deltaTime = 0, realtime = 0, unscaledDeltaTime = 0, timeScale = 1;
    bool inFixedUpdate = false;
    float fixedAccumulator = 0;
    int frame = 0;
    float DeltaTime() const { return inFixedUpdate ? fixedDeltaTime : deltaTime; }
    std::mt19937 rng{1234567u};
    float RandomRange(float a, float b) { return a + (b - a) * std::uniform_real_distribution<float>(0.f, 1.f)(rng); }
    int RandomRange(int a, int b) { return b <= a ? a : std::uniform_int_distribution<int>(a, b - 1)(rng); }
    float Random01() { return std::uniform_real_distribution<float>(0.f, 1.f)(rng); }

    // Hero (the Nightreign player's stand-in).
    GameObject* hero = nullptr;
    GameObject* heroBox = nullptr;
    // The Knight's nail slash ("Nail Attack" tag, Attack layer): a hero-attached
    // trigger enabled over the struck area for one swing.
    GameObject* nailSlash = nullptr;
    float nailSlashTimer = 0;
    void NailSlash(Bounds2 area);
    std::vector<std::string> warnings;
    void Warn(const std::string& message);

    // Silksong (hk_actions_silksong.cpp). Data assets exported by
    // export_world.py DATA_ASSETS, keyed by asset id ("data" holds the fields).
    const json* Asset(const std::string& id) const;
    // RandomAudioClipTable.SelectClip: clip id ("" = nothing plays), volume, pitch.
    std::string SelectClip(const std::string& tableId, float& volume, float& pitch, bool forcePlay = false, bool ignoreProbability = false);
    void PlayClipTable(const std::string& tableId, Vec3 at, float pitchOffset = 0, bool forcePlay = false);
    std::map<std::string, double> clipCooldowns;  // table id -> next play time
    std::map<std::string, std::string> previousClips;
    // HeroController.TakeDamage from FSM code (DamageHeroDirectly etc.); merged into heroContact.
    void DamageHeroDirect(GameObject* source, int damage, int hazardType);
    // HeroController.cState values the host knows (onGround, facingRight, ...).
    std::map<std::string, bool> heroCState;
    bool HeroCState(const std::string& name) const;
    bool heroCanTakeDamage = true;  // host: false during the player's hit invulnerability
    // Silksong rooms start their fights from trigger *enter* events as Hornet walks in.
    // Hosts keep the hero stand-in off-stage this long, then place it at the entry.
    static constexpr float SilksongArrival = .5f;
    static constexpr float OffStage = -10000.f;
    std::set<size_t> startEventsSent;
    // HeroController.CanTakeDamage: host invulnerability and PlayerData.isInvincible.
    bool HeroCanTakeDamage();

    // Reads the document and the shared tables. Uses neither the host nor game state, so a worker thread may run it;
    // Load then only builds the objects. Load calls it when it was not called before.
    bool Prepare(const std::string& worldJsonPath, std::string& error);
    bool Load(const std::string& worldJsonPath, std::string& error);
    bool prepared = false;
    void CreateStandIns(const json& globals);
    // Hero stand-in: body/hurtbox of `size`, centred `offset` from the transform.
    GameObject* CreateHero(Vec2 size, Vec2 offset = {});
    static constexpr float KnightFeetOffset = 1.390625f;
    GameObject* CreateKnight();
    std::optional<Vec3> HeroSpawn() const;
    std::optional<float> GroundedEntryX(float center, float floor, float halfWidth) const;
    GameObject* Instantiate(GameObject* original, Vec3 position, Quat rotation, GameObject* parent = nullptr);
    GameObject* Spawn(GameObject* prefab, Vec3 position, Quat rotation);  // ObjectPool.Spawn
    GameObject* CreateEmpty(const std::string& name);  // new GameObject(name)
    void Recycle(GameObject* go);
    void Destroy(GameObject* go, float delay = 0);
    GameObject* FindByName(std::string_view name, bool includeInactive = false) const;
    GameObject* FindWithTag(std::string_view tag) const;
    std::vector<GameObject*> FindAllWithTag(std::string_view tag) const;
    GameObject* Resolve(const json& ref, const GameObject* context) const;
    GameObject* ResolveId(const std::string& id, const GameObject* context) const;
    std::string ResolveAsset(const json& ref) const;
    int LayerIndex(std::string_view name) const;
    bool LayersCollide(int a, int b) const { return (collisionMatrix[a & 31] >> (b & 31)) & 1u; }

    void Step(float dt);
    std::vector<GameObject*> Roots() const;

    // Physics (hk_physics.cpp).
    void PhysicsStep(float dt);
    struct RayHit { Collider2D* collider = nullptr; Vec2 point, normal; float distance = 0, fraction = 0; };
    bool Raycast(Vec2 origin, Vec2 direction, float distance, uint32_t layerMask, RayHit& hit, bool hitTriggers = false) const;
    std::vector<Collider2D*> OverlapPoint(Vec2 p, uint32_t layerMask) const;
    // Solid terrain (layer 8) within `below` units under a point standing on it.
    bool GroundBelow(Vec2 feet, float below) const;
    bool SupportsSurface(float center, float top, float width) const;
    std::vector<Collider2D*> colliders;  // enabled colliders in active objects

    // Lifecycle bookkeeping (hk_world.cpp).
    void ActivateHierarchy(GameObject* go);
    void DeactivateHierarchy(GameObject* go);
    std::vector<Component*> pendingStart;
    std::vector<std::pair<GameObject*, float>> pendingDestroy;

    // Trigger/collision pair state.
    struct PairKey {
        Collider2D* a; Collider2D* b;
        bool operator==(const PairKey&) const = default;
    };
    struct PairHash { size_t operator()(const PairKey& k) const { return std::hash<void*>()(k.a) * 31 + std::hash<void*>()(k.b); } };
    std::unordered_map<PairKey, int, PairHash> triggerPairs, collisionPairs;  // value = frame last seen
    void ForgetCollider(Collider2D* c);

private:
    GameObject* Build(const std::string& defId, GameObject* parent, bool prefabAsset,
                      std::shared_ptr<std::unordered_map<std::string, GameObject*>> map);
    void BuildComponents(GameObject* go, const json& def);
    // Silksong scene loads create every object before any component, so references to
    // objects later in the scene resolve to them instead of building prefab copies.
    int deferComponents = 0;
    std::vector<std::pair<GameObject*, const json*>> pendingComponents;
    GameObject* PrefabObject(const std::string& defId) const;
    GameObject* Clone(GameObject* source, GameObject* parent, std::shared_ptr<std::unordered_map<std::string, GameObject*>> map,
                      std::unordered_map<GameObject*, GameObject*>& mapping);
    void Awaken(GameObject* go);
    int nextUid = 1;
};

// Behaviour.enabled setter: runs OnEnable/OnDisable like Unity.
void SetComponentEnabled(Component* c, bool value);

// Component factories for HK MonoBehaviours (hk_behaviours.cpp).
using BehaviourFactory = std::function<std::unique_ptr<Component>(GameObject*, const json&)>;
std::unordered_map<std::string, BehaviourFactory>& BehaviourRegistry();

}  // namespace nbl::hk
