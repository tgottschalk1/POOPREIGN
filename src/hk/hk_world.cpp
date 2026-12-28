#include "hk/hk_core.hpp"

#include <filesystem>
#include <cstdio>
#include <cstdlib>
#include <fstream>

#include "hk/hk_fsm.hpp"
#include "hk/hk_particles.hpp"

namespace nbl::hk {

namespace {
float JF(const json& j, const char* k, float d = 0) {
    if (!j.is_object()) return d;
    auto it = j.find(k);
    return it != j.end() && it->is_number() ? it->get<float>() : d;
}
Color JColor(const json& j, Color d = {}) {
    if (j.is_array() && j.size() >= 4) return {j[0].get<float>(), j[1].get<float>(), j[2].get<float>(), j[3].get<float>()};
    if (j.is_object()) return {JF(j, "r", d.r), JF(j, "g", d.g), JF(j, "b", d.b), JF(j, "a", d.a)};
    return d;
}
Vec3 JVec(const json& j, Vec3 d = {}) {
    if (j.is_array() && j.size() >= 2) return {j[0].get<float>(), j[1].get<float>(), j.size() > 2 ? j[2].get<float>() : 0.f};
    if (j.is_object()) return {JF(j, "x", d.x), JF(j, "y", d.y), JF(j, "z", d.z)};
    return d;
}
std::string RefId(const json& ref) {
    if (!ref.is_object()) return {};
    if (ref.contains("asset") && ref["asset"].is_string()) return ref["asset"].get<std::string>();
    if (ref.contains("go") && ref["go"].is_string()) return ref["go"].get<std::string>();
    return {};
}
}  // namespace

Blend BlendForShader(std::string_view s) {
    const auto has = [&](std::string_view k) { return s.find(k) != std::string_view::npos; };
    if (has("Additive") || has("LinearDodge") || has("Add")) return Blend::Additive;
    if (has("Screen")) return Blend::Screen;
    if (has("Multiply")) return Blend::Multiply;
    if (has("Premultipl")) return Blend::Premultiplied;
    return Blend::Alpha;
}

// ---------------------------------------------------------------------------
bool Component::ActiveAndEnabled() const { return enabled && go && !go->destroyed && go->ActiveInHierarchy(); }
bool Component::Invoke(std::string_view method, const std::vector<MessageArg>& args, MessageArg&) { return Message(method, args.empty() ? MessageArg{} : args[0]); }

void SetComponentEnabled(Component* c, bool value) {
    if (!c || c->enabled == value) return;
    c->enabled = value;
    if (!c->go || c->go->destroyed || !c->go->ActiveInHierarchy()) return;
    if (value && !c->enabledActive) {
        if (!c->awoken) { c->awoken = true; c->Awake(); }
        c->enabledActive = true;
        c->OnEnable();
        if (!c->started) c->go->world->pendingStart.push_back(c);
    } else if (!value && c->enabledActive) {
        c->enabledActive = false;
        c->OnDisable();
    }
}

// ---------------------------------------------------------------------------
// GameObject
bool GameObject::ActiveInHierarchy() const {
    for (const GameObject* g = this; g; g = g->parent)
        if (!g->activeSelf || g->destroyed) return false;
    return !prefabAsset;
}

Affine GameObject::LocalToWorld() const {
    const Affine local = Affine::TRS(localPosition, localRotation, localScale);
    return parent ? parent->LocalToWorld() * local : local;
}
Vec3 GameObject::Position() const { return parent ? parent->LocalToWorld().Point(localPosition) : localPosition; }
void GameObject::SetPosition(Vec3 p) { localPosition = parent ? parent->LocalToWorld().Inverse().Point(p) : p; }
Quat GameObject::Rotation() const { return parent ? parent->Rotation() * localRotation : localRotation; }
void GameObject::SetRotation(Quat q) { localRotation = parent ? parent->Rotation().Inverse() * q : q; }
Vec3 GameObject::LossyScale() const {
    const Vec3 p = parent ? parent->LossyScale() : Vec3{1, 1, 1};
    return {p.x * localScale.x, p.y * localScale.y, p.z * localScale.z};
}

void GameObject::SetActive(bool value) {
    if (activeSelf == value || destroyed || prefabAsset) return;
    const bool wasActive = ActiveInHierarchy();
    activeSelf = value;
    const bool nowActive = ActiveInHierarchy();
    if (!wasActive && nowActive) world->ActivateHierarchy(this);
    else if (wasActive && !nowActive) {
        activeSelf = true;  // OnDisable callbacks still see the object as it was
        world->DeactivateHierarchy(this);
        activeSelf = false;
    }
}

void GameObject::SetParent(GameObject* p, bool worldPositionStays) {
    if (p == this) return;
    const Vec3 wp = Position();
    const Quat wr = Rotation();
    const Vec3 ws = LossyScale();
    if (parent) std::erase(parent->children, this);
    parent = p;
    if (p) p->children.push_back(this);
    if (worldPositionStays) {
        SetPosition(wp);
        SetRotation(wr);
        const Vec3 ps = p ? p->LossyScale() : Vec3{1, 1, 1};
        localScale = {ps.x != 0 ? ws.x / ps.x : ws.x, ps.y != 0 ? ws.y / ps.y : ws.y, ps.z != 0 ? ws.z / ps.z : ws.z};
    }
}

GameObject* GameObject::Find(std::string_view path) const {
    const GameObject* current = this;
    while (!path.empty()) {
        const size_t slash = path.find('/');
        const std::string_view part = path.substr(0, slash);
        const GameObject* next = nullptr;
        for (GameObject* c : current->children)
            if (!c->destroyed && c->name == part) { next = c; break; }
        if (!next) return nullptr;
        current = next;
        if (slash == std::string_view::npos) break;
        path.remove_prefix(slash + 1);
    }
    return const_cast<GameObject*>(current);
}

GameObject* GameObject::Root() {
    GameObject* g = this;
    while (g->parent) g = g->parent;
    return g;
}

Component* GameObject::GetByName(std::string_view type) const {
    for (const auto& c : components)
        if (c->TypeName() == type) return c.get();
    // Unity GetComponent("Renderer") etc. match base classes.
    if (type == "Renderer") {
        for (const auto& c : components)
            if (c->TypeName() == "MeshRenderer" || c->TypeName() == "SpriteRenderer") return c.get();
    }
    if (type == "Collider2D") {
        for (const auto& c : components) if (dynamic_cast<Collider2D*>(c.get())) return c.get();
    }
    return nullptr;
}

void GameObject::SendMessage(std::string_view method, const MessageArg& arg, bool) {
    if (destroyed) return;
    std::vector<Component*> list;
    for (auto& c : components) list.push_back(c.get());
    for (Component* c : list)
        if (c->enabled || !c->IsBehaviour()) c->Message(method, arg);
}
void GameObject::BroadcastMessage(std::string_view method, const MessageArg& arg) {
    SendMessage(method, arg);
    const auto kids = children;
    for (GameObject* c : kids)
        if (c->ActiveInHierarchy()) c->BroadcastMessage(method, arg);
}
void GameObject::SendMessageUpwards(std::string_view method, const MessageArg& arg) {
    for (GameObject* g = this; g; g = g->parent) g->SendMessage(method, arg);
}

// ---------------------------------------------------------------------------
// tk2dSpriteAnimator (TeamCherry.TK2D tk2dSpriteAnimator.cs)
void Tk2dSprite::UpdateCollider() {
    if (!go || !go->world || !go->world->silksong || !collection || spriteId < 0 || spriteId >= int(collection->sprites.size())) return;
    const SpriteDef& def = collection->sprites[spriteId];
    if (!def.physics2D || def.colliderType == 0) return;  // Unset or 3D: no change
    auto make = [&](Collider2D::Kind kind) {
        auto c = std::make_unique<Collider2D>();
        c->kind = kind;
        c->go = go;
        Collider2D* raw = c.get();
        go->components.push_back(std::move(c));
        raw->awoken = raw->started = true;
        raw->Awake();
        return raw;
    };
    auto enable = [](Collider2D* c, bool on) { if (c) c->enabled = on; };
    if (def.colliderType == 2 && def.colliderVertices.size() >= 2) {
        if (!generatedBox) {
            for (auto* c : go->GetAll<Collider2D>()) if (c->kind == Collider2D::Kind::Box) { generatedBox = c; break; }
            if (!generatedBox) generatedBox = make(Collider2D::Kind::Box);
        }
        for (auto* c : generatedPolygons) enable(c, false);
        for (auto* c : generatedEdges) enable(c, false);
        generatedBox->enabled = true;
        generatedBox->offset = {def.colliderVertices[0].x * scale.x, def.colliderVertices[0].y * scale.y};
        generatedBox->size = {std::abs(2 * def.colliderVertices[1].x * scale.x), std::abs(2 * def.colliderVertices[1].y * scale.y)};
    } else if (def.colliderType == 3) {
        enable(generatedBox, false);
        auto apply = [&](std::vector<Collider2D*>& list, const std::vector<std::vector<Vec2>>& shapes, Collider2D::Kind kind) {
            while (list.size() < shapes.size()) list.push_back(make(kind));
            for (size_t i = 0; i < list.size(); i++) {
                list[i]->enabled = i < shapes.size();
                if (i >= shapes.size()) continue;
                std::vector<Vec2> pts;
                for (const Vec2 p : shapes[i]) pts.push_back({p.x * scale.x, p.y * scale.y});
                list[i]->paths = {pts};
            }
        };
        apply(generatedPolygons, def.polygonColliders, Collider2D::Kind::Polygon);
        apply(generatedEdges, def.edgeColliders, Collider2D::Kind::Edge);
    } else if (def.colliderType == 1) {
        enable(generatedBox, false);
        for (auto* c : generatedPolygons) enable(c, false);
        for (auto* c : generatedEdges) enable(c, false);
    }
}

// ---------------------------------------------------------------------------
// Animator (Mecanim): state timing + AnimationEvents delivered like SendMessage.
void AnimatorC::Play(const std::string& name, float normalizedTime) {
    std::string n = name;
    if (!states.contains(n))
        if (const size_t dot = n.rfind('.'); dot != std::string::npos) n = n.substr(dot + 1);  // "Base Layer.X"
    state = n;
    started = true;
    auto it = states.find(n);
    time = normalizedTime * (it != states.end() ? it->second.length : 0.f);
}
const AnimatorC::StateInfo* AnimatorC::Current() const {
    auto it = states.find(state);
    return it == states.end() ? nullptr : &it->second;
}
float AnimatorC::CurrentLength() const {
    const StateInfo* s = Current();
    if (!s || s->length <= 0) return 0;
    return s->speed > 1e-4f ? s->length / s->speed : 0.f;
}
void AnimatorC::Start() {
    if (!started && !defaultState.empty()) Play(defaultState);
}
void AnimatorC::Update() {
    const StateInfo* s = Current();
    if (!started || !s || s->length <= 0) return;
    const float before = time;
    time += go->world->deltaTime * s->speed;
    const std::string playing = state;
    auto deliver = [&](const ClipEvent& e) {
        MessageArg arg;
        if (!e.s.empty()) { arg.kind = MessageArg::Kind::String; arg.s = e.s; }
        else if (e.i != 0) { arg.kind = MessageArg::Kind::Int; arg.i = e.i; }
        else { arg.kind = MessageArg::Kind::Float; arg.f = e.f; }
        for (size_t k = 0; k < go->components.size(); k++) {
            Component* c = go->components[k].get();
            if (c != this && c->ActiveAndEnabled()) c->Message(e.function, arg);
        }
    };
    auto fire = [&](float a, float b) {  // events with time in [a, b)
        const std::vector<ClipEvent> events = s->events;
        for (const auto& e : events) if (e.time >= a && e.time < b && state == playing) deliver(e);
    };
    const float start = before <= 0 ? -1.f : before;
    if (time < s->length || !s->loop) {
        fire(start, std::min(time, s->length + 1e-4f));
        if (!s->loop) time = std::min(time, s->length + 1e-4f);
    } else {
        fire(start, s->length + 1e-4f);
        time = std::fmod(time, s->length);
        fire(-1.f, time);
    }
}

void Tk2dAnimator::SetSprite(const ClipFrame& f) {
    if (auto* sprite = go->Get<Tk2dSprite>()) sprite->SetSprite(f.collection, f.sprite);
}
void Tk2dAnimator::Start() {
    if (!hasStarted) {
        if (playAutomatically) Play(DefaultClip());
        hasStarted = true;
    }
}
void Tk2dAnimator::OnEnable() {
    if (hasStarted && playAutomatically && playAutomaticallyOnEnable) {
        Play(DefaultClip());
        PlayFromFrame(0);
    }
}
void Tk2dAnimator::LateUpdate() {
    if (enabled) UpdateAnimation(go->world->deltaTime);
}
void Tk2dAnimator::Play(std::string_view name) {
    const Clip* clip = library ? library->Find(name) : nullptr;
    if (!clip) go->world->Warn("tk2d: missing clip '" + std::string(name) + "' on " + go->name);
    Play(clip);
}
void Tk2dAnimator::Play(const Clip* clip, float startTime, float overrideFps) {
    if (!clip) {
        OnCompleted();
        playing = false;
        return;
    }
    if (clip->frames.empty()) {
        OnCompleted();
        playing = false;
        return;
    }
    const float fps = overrideFps > 0 ? overrideFps : clip->fps;
    if (startTime == 0 && IsPlaying(clip)) {
        clipFps = fps;
        return;
    }
    playing = true;
    currentClip = clip;
    clipFps = fps;
    hasStarted = true;
    if (clip->wrap == 6) {  // Single
        WarpClipToLocalTime(clip, 0);
        playing = false;
    } else if (clip->wrap == 4 || clip->wrap == 5) {  // RandomFrame / RandomLoop
        const int f = go->world->RandomRange(0, int(clip->frames.size()));
        WarpClipToLocalTime(clip, float(f));
        if (clip->wrap == 4) {
            previousFrame = -1;
            playing = false;
        }
    } else {
        const float t = startTime * clipFps;
        if (clip->wrap == 2 && t >= clipFps * float(clip->frames.size())) {
            WarpClipToLocalTime(clip, float(clip->frames.size() - 1));
            playing = false;
        } else {
            WarpClipToLocalTime(clip, t);
            clipTime = t;
        }
    }
}
void Tk2dAnimator::PlayFromFrame(int frame) {
    if (!currentClip) currentClip = DefaultClip();
    if (currentClip) Play(currentClip, (float(frame) + .001f) / currentClip->fps);
}
void Tk2dAnimator::PlayFromFrame(std::string_view name, int frame) {
    const Clip* clip = library ? library->Find(name) : nullptr;
    if (clip) Play(clip, (float(frame) + .001f) / clip->fps);
}
int Tk2dAnimator::CurrentFrame() const {
    if (!currentClip || currentClip->frames.empty()) return 0;
    const int n = int(currentClip->frames.size());
    switch (currentClip->wrap) {
        case 2: return std::min(int(clipTime), n);
        case 0: case 5: return int(clipTime) % n;
        case 1: {
            const int t = int(clipTime);
            return t >= currentClip->loopStart ? currentClip->loopStart + (t - currentClip->loopStart) % std::max(1, n - currentClip->loopStart) : t;
        }
        case 3: {
            int f = n > 1 ? int(clipTime) % (n + n - 2) : 0;
            if (f >= n) f = 2 * n - 2 - f;
            return f;
        }
        default: return 0;
    }
}
void Tk2dAnimator::SetFrame(int frame, bool triggerEvent) {
    if (!currentClip) currentClip = DefaultClip();
    if (!currentClip || currentClip->frames.empty()) return;
    const int n = frame % int(currentClip->frames.size());
    SetFrameInternal(n);
    if (triggerEvent && frame >= 0) ProcessEvents(n - 1, n, 1);
}
void Tk2dAnimator::UpdateAnimation(float dt) {
    if (!playing || paused || !currentClip || currentClip->frames.empty()) return;
    clipTime += dt * clipFps;
    const int prev = previousFrame;
    const int n = int(currentClip->frames.size());
    switch (currentClip->wrap) {
        case 0: case 5: {
            const int f = int(clipTime) % n;
            SetFrameInternal(f);
            if (f < prev) {
                ProcessEvents(prev, n - 1, 1);
                ProcessEvents(-1, f, 1);
            } else ProcessEvents(prev, f, 1);
            break;
        }
        case 1: {
            int t = int(clipTime);
            const int ls = currentClip->loopStart;
            const int f = ls + (t - ls) % std::max(1, n - ls);
            if (t >= ls) {
                SetFrameInternal(f);
                t = f;
                if (prev < ls) {
                    ProcessEvents(prev, ls - 1, 1);
                    ProcessEvents(ls - 1, t, 1);
                } else if (t < prev) {
                    ProcessEvents(prev, n - 1, 1);
                    ProcessEvents(ls - 1, t, 1);
                } else ProcessEvents(prev, t, 1);
            } else {
                SetFrameInternal(t);
                ProcessEvents(prev, t, 1);
            }
            break;
        }
        case 3: {
            int f = n > 1 ? int(clipTime) % (n + n - 2) : 0;
            int dir = 1;
            if (f >= n) { f = 2 * n - 2 - f; dir = -1; }
            if (f < prev) dir = -1;
            SetFrameInternal(f);
            ProcessEvents(prev, f, dir);
            break;
        }
        case 2: {
            const int t = int(clipTime);
            if (t >= n) {
                SetFrameInternal(n - 1);
                playing = false;
                ProcessEvents(prev, n - 1, 1);
                OnCompleted();
            } else {
                SetFrameInternal(t);
                ProcessEvents(prev, t, 1);
            }
            break;
        }
        default: break;
    }
}
void Tk2dAnimator::WarpClipToLocalTime(const Clip* clip, float t) {
    clipTime = t;
    const int f = int(clipTime) % int(clip->frames.size());
    const ClipFrame& frame = clip->frames[f];
    SetSprite(frame);
    if (frame.trigger && eventTriggered) {
        auto cb = eventTriggered;
        cb(this, clip, f);
    }
    previousFrame = f;
}
void Tk2dAnimator::SetFrameInternal(int f) {
    if (previousFrame != f) {
        SetSprite(currentClip->frames[f]);
        previousFrame = f;
    }
}
void Tk2dAnimator::ProcessEvents(int start, int last, int direction) {
    if (!eventTriggered || start == last || (last - start > 0 ? 1 : -1) != (direction > 0 ? 1 : -1)) return;
    const Clip* clip = currentClip;
    const int end = last + direction;
    for (int i = start + direction; i != end; i += direction) {
        if (i < 0 || i >= int(clip->frames.size())) break;
        if (clip->frames[i].trigger && eventTriggered) {
            auto cb = eventTriggered;
            cb(this, clip, i);
            if (currentClip != clip) break;
        }
    }
}
void Tk2dAnimator::OnCompleted() {
    previousFrame = -1;
    if (completed) {
        auto cb = completed;
        cb(this, currentClip);
    }
}

// ---------------------------------------------------------------------------
// AudioSource
void AudioSourceC::OnEnable() {
    if (playOnAwake && !clip.empty()) Play();
}
void AudioSourceC::OnDisable() { Stop(); }
void AudioSourceC::Play() {
    Stop();
    if (clip.empty() || mute) return;
    handle = go->world->host->PlaySource(clip, volume, pitch, loop, go->Position());
}
void AudioSourceC::Stop() {
    if (handle) go->world->host->StopSource(handle);
    handle = 0;
    for (int h : oneShots) go->world->host->StopSource(h);
    oneShots.clear();
}
void AudioSourceC::PlayOneShot(const std::string& clipId, float volumeScale) {
    if (clipId.empty() || mute) return;
    std::erase_if(oneShots, [&](int h) { return !go->world->host->SourcePlaying(h); });
    if (const int h = go->world->host->PlaySource(clipId, volume * volumeScale, pitch, false, go->Position())) oneShots.push_back(h);
}
bool AudioSourceC::IsPlaying() const {
    if (handle && go->world->host->SourcePlaying(handle)) return true;
    for (int h : oneShots) if (go->world->host->SourcePlaying(h)) return true;
    return false;
}

// ---------------------------------------------------------------------------
// World
World::World(Host* h) : host(h) {}
World::~World() = default;

void World::Warn(const std::string& message) {
    if (warnings.size() < 4096 && std::find(warnings.begin(), warnings.end(), message) == warnings.end()) {
        warnings.push_back(message);
        host->Log("hk: " + message);
    }
}

static bool TraceLoad() { static const bool on = std::getenv("HKSIM_TRACE_LOAD") != nullptr; return on; }

int World::LayerIndex(std::string_view n) const {
    for (size_t i = 0; i < layerNames.size(); i++)
        if (layerNames[i] == n) return int(i);
    return -1;
}

bool World::Prepare(const std::string& path, std::string& error) {
    try {
        std::ifstream in(std::filesystem::path(path), std::ios::binary);
        if (!in) { error = "cannot open " + path; return false; }
        data = json::parse(in);
        silksong = data.value("source_game", std::string()) == "silksong";
        if (TraceLoad()) std::fprintf(stderr, "load: %s\n", "parsed");
        root = std::filesystem::path(path).parent_path().string();
        const json& g = JRefObject(data, "globals");
        if (g.contains("gravity")) gravity = {g["gravity"][0].get<float>(), g["gravity"][1].get<float>()};
        if (g.contains("layer_collision_matrix"))
            for (size_t i = 0; i < 32 && i < g["layer_collision_matrix"].size(); i++) collisionMatrix[i] = g["layer_collision_matrix"][i].get<uint32_t>();
        else collisionMatrix.fill(0xFFFFFFFFu);
        if (g.contains("layers")) layerNames = g["layers"].get<std::vector<std::string>>();
        if (g.contains("tags")) tags = g["tags"].get<std::vector<std::string>>();
        if (g.contains("sorting_layers")) {
            int order = 0;
            for (const auto& l : g["sorting_layers"]) sortingLayerOrder[l.value("id", 0u)] = order++;
        }
        fixedDeltaTime = g.value("fixed_timestep", .02f);
        maxDeltaTime = g.value("max_timestep", .3333f);

        if (TraceLoad()) std::fprintf(stderr, "load: %s\n", "globals");
        for (const auto& [id, t] : data["textures"].items())
            textures[id] = {JRefNull(t, "file").is_string() ? t["file"].get<std::string>() : std::string(), t.value("width", 0), t.value("height", 0)};
        for (const auto& [id, a] : data["audio"].items())
            audio[id] = {a.value("name", std::string()), JRefNull(a, "file").is_string() ? a["file"].get<std::string>() : std::string(), a.value("length", 0.f)};
        for (const auto& [id, m] : data["materials"].items()) {
            MaterialDef def;
            def.id = id;
            def.name = m.value("name", std::string());
            def.shader = JRefNull(m, "shader").is_string() ? m["shader"].get<std::string>() : std::string();
            if (m.contains("textures") && m["textures"].contains("_MainTex") && m["textures"]["_MainTex"]["texture"].is_string())
                def.mainTexture = m["textures"]["_MainTex"]["texture"].get<std::string>();
            if (m.contains("textures") && m["textures"].is_object())
                for (const auto& [slotName, t] : m["textures"].items()) {
                    if (!t.is_object() || !t.contains("texture") || !t["texture"].is_string()) continue;
                    MaterialDef::Slot slot;
                    slot.texture = t["texture"].get<std::string>();
                    if (t.contains("scale") && t["scale"].is_array() && t["scale"].size() >= 2) { slot.scale[0] = t["scale"][0].get<float>(); slot.scale[1] = t["scale"][1].get<float>(); }
                    if (t.contains("offset") && t["offset"].is_array() && t["offset"].size() >= 2) { slot.offset[0] = t["offset"][0].get<float>(); slot.offset[1] = t["offset"][1].get<float>(); }
                    def.slots[slotName] = slot;
                }
            // value() returns a temporary; items() must not outlive it.
            const json colors = JRefObject(m, "colors"), floats = JRefObject(m, "floats");
            for (const auto& [k, c] : colors.items()) def.colors[k] = JColor(c);
            for (const auto& [k, f] : floats.items()) if (f.is_number()) def.floats[k] = f.get<float>();
            materials[id] = def;
        }
        if (TraceLoad()) std::fprintf(stderr, "load: %s\n", "materials");
        for (const auto& [id, s] : data["sprites"].items()) {
            if (!s.is_object() || !s.contains("rect")) continue;
            UnitySprite sp;
            sp.texture = JRefNull(s, "texture").is_string() ? s["texture"].get<std::string>() : std::string();
            for (int i = 0; i < 4; i++) { sp.rect[i] = s["rect"][i].get<float>(); sp.textureRect[i] = s["texture_rect"][i].get<float>(); }
            sp.pivot = {s["pivot"][0].get<float>(), s["pivot"][1].get<float>()};
            sp.ppu = s.value("ppu", 100.f);
            sprites[id] = sp;
        }
        if (TraceLoad()) std::fprintf(stderr, "load: %s\n", "sprites");
        for (const auto& [id, c] : data["collections"].items()) {
            if (!c.is_object() || !c.contains("sprites")) continue;
            Collection col;
            col.id = id;
            col.name = JRefNull(c, "name").is_string() ? c["name"].get<std::string>() : std::string();
            for (const auto& t : c["textures"]) col.textures.push_back(t.is_string() ? t.get<std::string>() : std::string());
            for (const auto& m : JRefArray(c, "materials")) col.materials.push_back(m.is_string() ? m.get<std::string>() : std::string());
            for (const auto& s : c["sprites"]) {
                SpriteDef d;
                d.name = s.value("name", std::string());
                d.material = s.value("material", 0);
                for (const auto& p : s["positions"]) d.positions.push_back({p[0].get<float>(), p[1].get<float>()});
                for (const auto& p : s["uvs"]) d.uvs.push_back({p[0].get<float>(), p[1].get<float>()});
                d.indices = s.value("indices", std::vector<int>{});
                d.colliderType = s.value("collider", 0);
                d.physics2D = s.value("physics2d", false);
                auto points = [](const json& list) { std::vector<Vec2> out; for (const auto& p : list) out.push_back({p[0].get<float>(), p[1].get<float>()}); return out; };
                if (s.contains("collider_vertices")) d.colliderVertices = points(s["collider_vertices"]);
                for (const auto& shape : JRefArray(s, "polygon_colliders")) d.polygonColliders.push_back(points(shape));
                for (const auto& shape : JRefArray(s, "edge_colliders")) d.edgeColliders.push_back(points(shape));
                col.sprites.push_back(std::move(d));
            }
            collections[id] = std::move(col);
        }
        if (TraceLoad()) std::fprintf(stderr, "load: %s\n", "collections");
        for (const auto& [id, l] : data["libraries"].items()) {
            if (!l.is_object() || !l.contains("clips")) continue;
            Library lib;
            lib.id = id;
            lib.name = JRefNull(l, "name").is_string() ? l["name"].get<std::string>() : std::string();
            for (const auto& c : l["clips"]) {
                Clip clip;
                clip.name = c.value("name", std::string());
                clip.fps = c.value("fps", 15.f);
                clip.loopStart = c.value("loop_start", 0);
                clip.wrap = c.value("wrap", 0);
                for (const auto& f : c["frames"]) {
                    ClipFrame frame;
                    if (f["collection"].is_string())
                        if (auto it = collections.find(f["collection"].get<std::string>()); it != collections.end()) frame.collection = &it->second;
                    frame.sprite = f.value("sprite", 0);
                    frame.trigger = f.value("trigger", false);
                    frame.info = f.value("info", std::string());
                    frame.eventInt = f.value("int", 0);
                    frame.eventFloat = f.value("float", 0.f);
                    clip.frames.push_back(frame);
                }
                lib.clips.push_back(std::move(clip));
            }
            libraries[id] = std::move(lib);
        }
        if (TraceLoad()) std::fprintf(stderr, "load: %s\n", "libraries");
        for (const auto& [id, o] : data["objects"].items()) defs[id] = &o;
        prepared = true;
        return true;
    } catch (const std::exception& e) {
        error = std::string("world load failed: ") + e.what();
        return false;
    }
}

bool World::Load(const std::string& path, std::string& error) {
    if (!prepared && !Prepare(path, error)) return false;
    try {
        const json& g = JRefObject(data, "globals");
        sceneMap = std::make_shared<std::unordered_map<std::string, GameObject*>>();
        CreateStandIns(g);
        std::vector<GameObject*> roots;
        if (silksong) deferComponents++;
        for (const auto& r : data["roots"]) {
            const std::string id = r.get<std::string>();
            if (!defs.contains(id) || sceneMap->contains(id)) continue;
            roots.push_back(Build(id, nullptr, false, sceneMap));
        }
        if (silksong) {
            deferComponents--;
            auto pending = std::move(pendingComponents);
            pendingComponents.clear();
            for (auto& [go, def] : pending) BuildComponents(go, *def);
        }
        // Components are created for every object first so cross references
        // (FSM variables pointing at other scene objects) resolve during Awake.
        for (GameObject* r : roots)
            if (r->ActiveInHierarchy()) ActivateHierarchy(r);
        ActivateHierarchy(gameManager);
        ActivateHierarchy(cameraParent);
        return true;
    } catch (const std::exception& e) {
        error = std::string("world load failed: ") + e.what();
        return false;
    }
}

// GameManager (hit-stop, PlayerData) and CameraParent stand-ins, plus the
// PlayMakerGlobals table. HK's own managers assign the scene-object globals.
void World::CreateStandIns(const json& g) {
    auto make = [&](const char* name, const char* tag) {
        auto owned = std::make_unique<GameObject>();
        GameObject* o = owned.get();
        objects.push_back(std::move(owned));
        o->world = this;
        o->uid = nextUid++;
        o->name = name;
        o->tag = tag;
        o->instanceMap = sceneMap;
        return o;
    };
    gameManager = make("GameManager", "GameManager");
    if (auto it = BehaviourRegistry().find("GameManager"); it != BehaviourRegistry().end()) {
        auto c = it->second(gameManager, json::object());
        c->go = gameManager;
        gameManager->components.push_back(std::move(c));
    }
    cameraParent = make("CameraParent", "CameraParent");
    // DialogueBox stand-in: conversations end at once (no dialogue UI).
    GameObject* dialogue = make("DialogueText", "Untagged");
    if (auto it = BehaviourRegistry().find("DialogueBox"); it != BehaviourRegistry().end()) {
        auto c = it->second(dialogue, json::object());
        c->go = dialogue;
        dialogue->components.push_back(std::move(c));
    }
    globalVariables = std::make_unique<Fsm>();
    globalVariables->owner = gameManager;
    globalVariables->name = "PlayMakerGlobals";
    if (g.contains("playmaker_variables")) globalVariables->LoadVariables(g["playmaker_variables"], false);
    SetGlobalObject("GameManager", gameManager);
    SetGlobalObject("CameraParent", cameraParent);
    SetGlobalObject("MainCamera", cameraParent);
    SetGlobalObject("DialogueText", dialogue);
    ActivateHierarchy(dialogue);
}

void World::SetGlobalObject(const std::string& name, GameObject* value) {
    if (!globalVariables) return;
    if (Var* v = globalVariables->FindVar(VarType::GameObject, name, false)) v->value.go = value;
}

bool World::CameraEvent(GameObject* target, const std::string& event) {
    if (!cameraParent || target != cameraParent) return false;
    if (event.find("Shake") != std::string::npos || event.find("SHAKE") != std::string::npos) host->CameraShake(event, 1, 0);
    return true;
}

GameObject* World::Build(const std::string& defId, GameObject* parent, bool prefabAsset,
                         std::shared_ptr<std::unordered_map<std::string, GameObject*>> map) {
    const json& def = *defs.at(defId);
    if (TraceLoad()) std::fprintf(stderr, "build %s %s\n", defId.c_str(), def.value("name", std::string()).c_str());
    auto owned = std::make_unique<GameObject>();
    GameObject* go = owned.get();
    objects.push_back(std::move(owned));
    go->world = this;
    go->uid = nextUid++;
    go->defId = defId;
    go->name = def.value("name", std::string());
    go->tag = JRefNull(def, "tag").is_string() ? def["tag"].get<std::string>() : std::string("Untagged");
    // Silksong exports tags as Unity tag ids: built-ins below 20000, project tags 20000 + index
    // into TagManager's list (globals.tags). HK worlds keep the previous behaviour (owner-tested).
    if (silksong && JRefNull(def, "tag").is_number_integer()) {
        static const char* kBuiltin[] = {"Untagged", "Respawn", "Finish", "EditorOnly", "", "MainCamera", "Player", "GameController"};
        const int id = def["tag"].get<int>();
        if (id >= 20000 && size_t(id - 20000) < tags.size()) go->tag = tags[size_t(id - 20000)];
        else if (id >= 0 && id < 8 && kBuiltin[id][0]) go->tag = kBuiltin[id];
    }
    go->layer = def.value("layer", 0);
    go->activeSelf = def.value("active", true);
    go->prefabAsset = prefabAsset;
    go->instanceMap = map;
    go->localPosition = JVec(def.value("position", json::array({0, 0, 0})));
    if (def.contains("rotation") && def["rotation"].size() == 4)
        go->localRotation = {def["rotation"][0].get<float>(), def["rotation"][1].get<float>(), def["rotation"][2].get<float>(), def["rotation"][3].get<float>()};
    go->localScale = JVec(def.value("scale", json::array({1, 1, 1})), {1, 1, 1});
    go->parent = parent;
    if (parent) parent->children.push_back(go);
    (*map)[defId] = go;
    for (const auto& child : JRefArray(def, "children")) {
        const std::string cid = child.get<std::string>();
        if (defs.contains(cid)) Build(cid, go, prefabAsset, map);
    }
    if (deferComponents > 0 && !prefabAsset) pendingComponents.push_back({go, &def});
    else BuildComponents(go, def);
    return go;
}

void World::BuildComponents(GameObject* go, const json& def) {
    // Components keep pointers into the document (FsmComponent::def), so this
    // must reference it rather than the copy value() returns.
    static const json kNoComponents = json::array();
    const json& comps = def.contains("components") ? def["components"] : kNoComponents;
    // ParticleSystemRenderer settings belong to the ParticleSystem on the same object.
    const json* psRenderer = nullptr;
    for (const auto& c : comps) if (c.value("type", std::string()) == "ParticleSystemRenderer") psRenderer = &c;
    for (const auto& c : comps) {
        const std::string type = c.value("type", std::string());
        if (TraceLoad()) std::fprintf(stderr, "component %s %s\n", go->name.c_str(), type.c_str());
        const bool enabled = c.value("enabled", true);
        std::unique_ptr<Component> comp;
        const json& data = c.contains("data") ? c["data"] : c;
        auto materialsFrom = [&](const json& list) {
            std::vector<MaterialInst> out;
            for (const auto& m : list) {
                MaterialInst inst;
                if (m.is_string()) if (auto it = materials.find(m.get<std::string>()); it != materials.end()) {
                    inst.def = &it->second;
                    inst.colors = it->second.colors;
                    inst.floats = it->second.floats;
                }
                out.push_back(std::move(inst));
            }
            return out;
        };
        if (type == "tk2dSprite") {
            auto s = std::make_unique<Tk2dSprite>();
            const std::string col = RefId(JRefNull(data, "collection"));
            if (auto it = collections.find(col); it != collections.end()) s->collection = &it->second;
            s->color = JColor(JRefNull(data, "_color"));
            s->scale = JVec(JRefNull(data, "_scale"), {1, 1, 1});
            s->spriteId = data.value("_spriteId", 0);
            comp = std::move(s);
        } else if (type == "tk2dSpriteAnimator") {
            auto a = std::make_unique<Tk2dAnimator>();
            const std::string lib = RefId(JRefNull(data, "library"));
            if (auto it = libraries.find(lib); it != libraries.end()) a->library = &it->second;
            a->defaultClipId = data.value("defaultClipId", 0);
            a->playAutomatically = data.value("playAutomatically", 0) != 0;
            a->playAutomaticallyOnEnable = data.value("playAutomaticallyOnEnable", 0) != 0;
            comp = std::move(a);
        } else if (type == "MeshRenderer") {
            auto r = std::make_unique<MeshRendererC>();
            r->materials = materialsFrom(JRefArray(c, "materials"));
            r->sortingLayer = c.value("sorting_layer", 0);
            r->sortingOrder = c.value("sorting_order", 0);
            for (const auto& f : comps)  // the MeshFilter on the same object
                if (f.value("type", std::string()) == "MeshFilter" && JRefNull(f, "mesh_asset").is_string()) {
                    static const json kNoMeshes = json::object();
                    const json& meshes = this->data.contains("meshes") ? this->data["meshes"] : kNoMeshes;
                    if (const auto it = meshes.find(f["mesh_asset"].get<std::string>()); it != meshes.end() && it->is_object()) {
                        for (const auto& v : it->value("vertices", json::array())) r->meshVertices.push_back({v[0].get<float>(), v[1].get<float>(), v[2].get<float>()});
                        for (const auto& v : it->value("normals", json::array())) r->meshNormals.push_back({v[0].get<float>(), v[1].get<float>(), v[2].get<float>()});
                        for (const auto& u : it->value("uvs", json::array())) r->meshUvs.push_back({u[0].get<float>(), u[1].get<float>()});
                        for (const auto& t : it->value("triangles", json::array())) for (int k = 0; k < 3; k++) r->meshIndices.push_back(t[k].get<int>());
                    }
                }
            comp = std::move(r);
        } else if (type == "Light" && c.contains("intensity")) {
            auto l = std::make_unique<LightC>();
            l->lightType = c.value("light_type", 2);
            l->color = JColor(JRefNull(c, "color"));
            l->intensity = c.value("intensity", 1.f);
            l->range = c.value("range", 10.f);
            comp = std::move(l);
        } else if (type == "LineRenderer" || type == "TrailRenderer") {
            std::unique_ptr<LineRendererC> r;
            if (type == "TrailRenderer") {
                auto t = std::make_unique<TrailRendererC>();
                t->time = c.value("time", 1.f);
                t->minVertexDistance = c.value("min_vertex_distance", .1f);
                t->emitting = c.value("emitting", true);
                r = std::move(t);
            } else r = std::make_unique<LineRendererC>();
            r->materials = materialsFrom(JRefArray(c, "materials"));
            if (c.contains("positions") && c["positions"].is_array())
                for (const auto& q : c["positions"]) if (q.is_array() && q.size() >= 3) r->positions.push_back({q[0].get<float>(), q[1].get<float>(), q[2].get<float>()});
            r->worldSpace = c.value("world_space", true);
            r->loop = c.value("loop", false);
            r->width = c.value("width", 1.f);
            r->textureMode = c.value("texture_mode", 0);
            if (c.contains("width_curve") && c["width_curve"].is_array())
                for (const auto& k : c["width_curve"]) if (k.is_array() && k.size() >= 2) r->widthCurve.push_back({k[0].get<float>(), k[1].get<float>()});
            if (c.contains("color_keys") && c["color_keys"].is_array())
                for (const auto& k : c["color_keys"]) if (k.is_array() && k.size() >= 4) r->colorKeys.push_back({k[0].get<float>(), Color{k[1].get<float>(), k[2].get<float>(), k[3].get<float>(), 1}});
            if (c.contains("alpha_keys") && c["alpha_keys"].is_array())
                for (const auto& k : c["alpha_keys"]) if (k.is_array() && k.size() >= 2) r->alphaKeys.push_back({k[0].get<float>(), k[1].get<float>()});
            comp = std::move(r);
        } else if (type == "SpriteRenderer") {
            auto r = std::make_unique<SpriteRendererC>();
            if (JRefNull(c, "sprite").is_string())
                if (auto it = sprites.find(c["sprite"].get<std::string>()); it != sprites.end()) r->sprite = &it->second;
            r->color = JColor(JRefNull(c, "color"));
            r->flipX = c.value("flip_x", false);
            r->flipY = c.value("flip_y", false);
            r->materials = materialsFrom(JRefArray(c, "materials"));
            r->sortingLayer = c.value("sorting_layer", 0);
            r->sortingOrder = c.value("sorting_order", 0);
            comp = std::move(r);
        } else if (type == "BoxCollider2D" || type == "CircleCollider2D" || type == "PolygonCollider2D" || type == "EdgeCollider2D") {
            auto col = std::make_unique<Collider2D>();
            col->kind = type == "BoxCollider2D" ? Collider2D::Kind::Box : type == "CircleCollider2D" ? Collider2D::Kind::Circle
                       : type == "PolygonCollider2D" ? Collider2D::Kind::Polygon : Collider2D::Kind::Edge;
            col->isTrigger = c.value("trigger", false);
            if (c.contains("offset")) col->offset = {c["offset"][0].get<float>(), c["offset"][1].get<float>()};
            if (c.contains("size")) col->size = {c["size"][0].get<float>(), c["size"][1].get<float>()};
            col->radius = c.value("radius", .5f);
            col->edgeRadius = c.value("edge_radius", 0.f);
            for (const auto& path : JRefArray(c, "paths")) {
                std::vector<Vec2> pts;
                for (const auto& p : path) pts.push_back({p[0].get<float>(), p[1].get<float>()});
                col->paths.push_back(std::move(pts));
            }
            comp = std::move(col);
        } else if (type == "Rigidbody2D") {
            auto rb = std::make_unique<Rigidbody2D>();
            rb->bodyType = c.value("body_type", 0);
            rb->simulated = c.value("simulated", true);
            rb->mass = c.value("mass", 1.f);
            rb->gravityScale = c.value("gravity_scale", 1.f);
            rb->drag = c.value("linear_drag", 0.f);
            rb->angularDrag = c.value("angular_drag", 0.f);
            rb->constraints = c.value("constraints", 0);
            comp = std::move(rb);
        } else if (type == "AudioSource") {
            auto a = std::make_unique<AudioSourceC>();
            a->clip = JRefNull(c, "clip").is_string() ? c["clip"].get<std::string>() : std::string();
            a->volume = c.value("volume", 1.f);
            a->pitch = c.value("pitch", 1.f);
            a->loop = c.value("loop", false);
            a->playOnAwake = c.value("play_on_awake", false);
            a->mute = c.value("mute", false);
            comp = std::move(a);
        } else if (type == "PlayMakerFSM") {
            auto f = std::make_unique<FsmComponent>();
            if (c.contains("fsm")) f->def = &c["fsm"];
            comp = std::move(f);
        } else if (type == "ParticleSystem") {
            auto ps = std::make_unique<ParticleSystemC>();
            ps->go = go;
            ps->Load(JRefObject(c, "data"), psRenderer, *this);
            comp = std::move(ps);
        } else if (type == "Animator") {
            auto a = std::make_unique<AnimatorC>();
            a->controller = JRefNull(c, "controller").is_string() ? c["controller"].get<std::string>() : std::string();
            static const json kNoStates = json::object();
            const json& stateDefs = c.contains("states") && c["states"].is_object() ? c["states"] : kNoStates;
            for (const auto& [name, st] : stateDefs.items()) {
                AnimatorC::StateInfo info;
                info.speed = st.value("speed", 1.f);
                info.length = st.value("length", 0.f);
                info.loop = st.value("loop", false);
                if (st.contains("events") && st["events"].is_array()) for (const auto& e : st["events"])
                    if (e.is_array() && e.size() >= 2)
                        info.events.push_back({e[0].get<float>(), e[1].get<std::string>(), e.size() > 2 && e[2].is_string() ? e[2].get<std::string>() : std::string(),
                                               e.size() > 3 ? e[3].get<float>() : 0.f, e.size() > 4 ? e[4].get<int>() : 0});
                a->states[name] = std::move(info);
            }
            if (JRefNull(c, "default_state").is_string()) a->defaultState = c["default_state"].get<std::string>();
            comp = std::move(a);
        } else if (type == "MeshFilter" || type == "ParticleSystemRenderer" || type == "Transform") {
            continue;
        } else if (c.value("mono", false)) {
            if (auto it = BehaviourRegistry().find(type); it != BehaviourRegistry().end()) comp = it->second(go, data);
            if (!comp) {
                auto g = std::make_unique<GenericBehaviour>();
                g->type = type;
                g->data = data;
                comp = std::move(g);
            }
        } else {
            auto g = std::make_unique<GenericBehaviour>();
            g->type = type;
            comp = std::move(g);
        }
        comp->go = go;
        comp->enabled = enabled;
        go->components.push_back(std::move(comp));
    }
}

void World::Awaken(GameObject* go) { ActivateHierarchy(go); }

// Unity logs a MonoBehaviour exception and keeps running every other component;
// one bad component must not abort the scene.
template <class F> static void Guarded(World& w, Component* c, const char* phase, F&& fn) {
    try {
        fn();
    } catch (const std::exception& e) {
        w.Warn(std::string(phase) + " " + std::string(c->TypeName()) + " on " + (c->go ? c->go->name : std::string("?")) + ": " + e.what());
    }
}

void World::ActivateHierarchy(GameObject* go) {
    if (go->destroyed || !go->ActiveInHierarchy()) return;
    if (TraceLoad()) std::fprintf(stderr, "activate %s\n", go->name.c_str());
    // Awake/OnEnable per component, parents before children (Unity order).
    std::vector<Component*> list;
    for (auto& c : go->components) list.push_back(c.get());
    for (Component* c : list) {
        if (!c->awoken) { c->awoken = true; Guarded(*this, c, "Awake", [&] { c->Awake(); }); }
        if (c->enabled && !c->enabledActive && go->ActiveInHierarchy()) {
            c->enabledActive = true;
            Guarded(*this, c, "OnEnable", [&] { c->OnEnable(); });
            if (!c->started) pendingStart.push_back(c);
        }
    }
    const auto kids = go->children;
    for (GameObject* child : kids)
        if (child->activeSelf) ActivateHierarchy(child);
}

void World::DeactivateHierarchy(GameObject* go) {
    const auto kids = go->children;
    for (GameObject* child : kids)
        if (child->activeSelf) DeactivateHierarchy(child);
    std::vector<Component*> list;
    for (auto& c : go->components) list.push_back(c.get());
    for (Component* c : list) {
        if (c->enabledActive) {
            c->enabledActive = false;
            c->OnDisable();
        }
    }
}

GameObject* World::PrefabObject(const std::string& defId) const {
    // Build the prefab's root once as an inactive asset template.
    std::string rootId = defId;
    for (int guard = 0; guard < 64; guard++) {
        const json& d = *defs.at(rootId);
        if (!d.contains("parent") || d["parent"].is_null()) break;
        const std::string p = d["parent"].get<std::string>();
        if (!defs.contains(p)) break;
        rootId = p;
    }
    auto* self = const_cast<World*>(this);
    if (!prefabs.contains(rootId)) {
        auto map = std::make_shared<std::unordered_map<std::string, GameObject*>>();
        GameObject* r = self->Build(rootId, nullptr, true, map);
        for (auto& [id, g] : *map) self->prefabs[id] = g;
        self->prefabs[rootId] = r;
    }
    auto it = prefabs.find(defId);
    return it == prefabs.end() ? nullptr : it->second;
}

GameObject* World::ResolveId(const std::string& id, const GameObject* context) const {
    if (id.empty() || !defs.contains(id)) return nullptr;
    if (context && context->instanceMap)
        if (auto it = context->instanceMap->find(id); it != context->instanceMap->end()) return it->second;
    if (sceneMap)
        if (auto it = sceneMap->find(id); it != sceneMap->end()) return it->second;
    return PrefabObject(id);
}

GameObject* World::Resolve(const json& ref, const GameObject* context) const {
    if (ref.is_string()) return ResolveId(ref.get<std::string>(), context);
    if (!ref.is_object()) return nullptr;
    if (ref.contains("go")) return ResolveId(ref["go"].get<std::string>(), context);
    if (ref.contains("asset") && ref.value("type", std::string()) == "GameObject") return ResolveId(ref["asset"].get<std::string>(), context);
    if (ref.contains("asset") && defs.contains(ref["asset"].get<std::string>())) return ResolveId(ref["asset"].get<std::string>(), context);
    return nullptr;
}

std::string World::ResolveAsset(const json& ref) const {
    if (ref.is_string()) return ref.get<std::string>();
    return RefId(ref);
}

GameObject* World::Instantiate(GameObject* original, Vec3 position, Quat rotation, GameObject* parent) {
    if (!original || original->defId.empty()) return nullptr;
    auto map = std::make_shared<std::unordered_map<std::string, GameObject*>>();
    GameObject* clone = Build(original->defId, nullptr, false, map);
    clone->activeSelf = original->activeSelf;
    if (parent) clone->SetParent(parent, false);
    clone->SetPosition(position);
    clone->SetRotation(rotation);
    if (clone->ActiveInHierarchy()) ActivateHierarchy(clone);
    return clone;
}

GameObject* World::Spawn(GameObject* prefab, Vec3 position, Quat rotation) {
    if (!prefab) return nullptr;
    GameObject* source = prefab;
    auto& list = pool[source];
    const bool activeRecycler = prefab->GetByName("ActiveRecycler") != nullptr;
    while (!list.empty()) {
        GameObject* g = list.front();
        list.erase(list.begin());
        if (!Alive(g)) continue;
        g->SetParent(nullptr, false);
        g->localPosition = position;
        g->localRotation = rotation;
        if (activeRecycler) SendEventToGameObjectFsms(g, "A SPAWN");
        else g->SetActive(true);
        g->spawnedFrom = source;
        return g;
    }
    GameObject* g = Instantiate(prefab, position, rotation);
    if (g) {
        g->spawnedFrom = source;
        if (activeRecycler) SendEventToGameObjectFsms(g, "A SPAWN");
    }
    return g;
}

GameObject* World::CreateEmpty(const std::string& name) {
    auto owned = std::make_unique<GameObject>();
    GameObject* g = owned.get();
    objects.push_back(std::move(owned));
    g->world = this;
    g->uid = nextUid++;
    g->name = name;
    g->instanceMap = sceneMap;
    return g;
}

void World::Recycle(GameObject* g) {
    if (!Alive(g)) return;
    if (!g->spawnedFrom) { Destroy(g); return; }
    pool[g->spawnedFrom].push_back(g);
    g->SetParent(nullptr, true);
    if (g->GetByName("ActiveRecycler")) {
        g->SetPosition({-150, -50, g->Position().z});
        SendEventToGameObjectFsms(g, "A RECYCLE");
    } else {
        g->SetActive(false);
    }
}

void World::Destroy(GameObject* g, float delay) {
    if (!Alive(g)) return;
    if (delay > 0) { pendingDestroy.push_back({g, delay}); return; }
    if (g->ActiveInHierarchy()) {
        g->activeSelf = true;
        DeactivateHierarchy(g);
    }
    std::function<void(GameObject*)> kill = [&](GameObject* o) {
        for (GameObject* c : o->children) kill(c);
        for (auto& c : o->components) {
            c->OnDestroy();
            if (auto* col = dynamic_cast<Collider2D*>(c.get())) ForgetCollider(col);
        }
        o->destroyed = true;
        proxies.erase(o);
    };
    kill(g);
    if (g->parent) std::erase(g->parent->children, g);
    g->parent = nullptr;
}

GameObject* World::FindByName(std::string_view n, bool includeInactive) const {
    for (const auto& o : objects)
        if (!o->destroyed && !o->prefabAsset && o->name == n && (includeInactive || o->ActiveInHierarchy())) return o.get();
    return nullptr;
}
GameObject* World::FindWithTag(std::string_view t) const {
    for (const auto& o : objects)
        if (!o->destroyed && !o->prefabAsset && o->tag == t && o->ActiveInHierarchy()) return o.get();
    return nullptr;
}
std::vector<GameObject*> World::FindAllWithTag(std::string_view t) const {
    std::vector<GameObject*> out;
    for (const auto& o : objects)
        if (!o->destroyed && !o->prefabAsset && o->tag == t && o->ActiveInHierarchy()) out.push_back(o.get());
    return out;
}
std::vector<GameObject*> World::Roots() const {
    std::vector<GameObject*> out;
    for (const auto& o : objects)
        if (!o->destroyed && !o->prefabAsset && !o->parent) out.push_back(o.get());
    return out;
}

GameObject* World::CreateHero(Vec2 size, Vec2 offset) {
    auto build = [&](const std::string& n, GameObject* parent) {
        auto owned = std::make_unique<GameObject>();
        GameObject* g = owned.get();
        objects.push_back(std::move(owned));
        g->world = this;
        g->uid = nextUid++;
        g->name = n;
        g->instanceMap = sceneMap;
        g->parent = parent;
        if (parent) parent->children.push_back(g);
        return g;
    };
    hero = build("Knight", nullptr);
    hero->tag = "Player";
    hero->layer = 9;
    auto rb = std::make_unique<Rigidbody2D>();
    rb->bodyType = 1;
    rb->gravityScale = 0;
    rb->go = hero;
    hero->components.push_back(std::move(rb));
    auto body = std::make_unique<Collider2D>();
    body->kind = Collider2D::Kind::Box;
    body->size = size;
    body->offset = offset;
    body->go = hero;
    hero->components.push_back(std::move(body));
    heroBox = build("HeroBox", hero);
    heroBox->tag = "HeroBox";
    heroBox->layer = 20;
    auto box = std::make_unique<Collider2D>();
    box->kind = Collider2D::Kind::Box;
    box->isTrigger = true;
    box->size = {size.x * .9f, size.y * .95f};
    box->offset = offset;
    box->go = heroBox;
    heroBox->components.push_back(std::move(box));
    if (auto it = BehaviourRegistry().find("HeroController"); it != BehaviourRegistry().end()) {
        auto hc = it->second(hero, json::object());
        hc->go = hero;
        hero->components.push_back(std::move(hc));
    }
    // Silksong: Hornet's own FSMs that boss attacks hand outcomes to
    // (export_scenes.py HERO_FSMS) run on the stand-in.
    if (auto it = data.find("hero_components"); it != data.end() && it->is_array())
        for (auto& c : *it)
            if (c.contains("fsm")) {
                auto f = std::make_unique<FsmComponent>();
                f->def = &c["fsm"];
                f->go = hero;
                hero->components.push_back(std::move(f));
            }
    nailSlash = build("Slash", hero);
    nailSlash->tag = "Nail Attack";
    nailSlash->layer = 17;
    nailSlash->activeSelf = false;
    auto slash = std::make_unique<Collider2D>();
    slash->kind = Collider2D::Kind::Box;
    slash->isTrigger = true;
    slash->go = nailSlash;
    nailSlash->components.push_back(std::move(slash));
    ActivateHierarchy(hero);
    SetGlobalObject("Hero", hero);
    return hero;
}

GameObject* World::CreateKnight() {
    // Knight and HeroBox BoxCollider2D records from resources.assets.
    auto* knight = CreateHero({.5f, 1.28125f}, {0.f, -.75f});
    auto* box = heroBox->Get<Collider2D>();
    box->size = {.45541382f, 1.16978645f};
    box->offset = {.00557327f, -.69426727f};
    return knight;
}

std::optional<Vec3> World::HeroSpawn() const {
    for (const auto& object : objects) {
        const auto* scene = dynamic_cast<GenericBehaviour*>(object->GetByName("BossSceneController"));
        if (!scene || !scene->data.contains("heroSpawn")) continue;
        if (const auto* spawn = Resolve(scene->data.at("heroSpawn"), object.get())) return spawn->Position();
    }
    return std::nullopt;
}

std::optional<float> World::GroundedEntryX(float center, float floor, float halfWidth) const {
    const auto marker = HeroSpawn();
    if (!marker) return std::nullopt;
    constexpr float margin = .5f;
    const float lo = center - halfWidth + margin, hi = center + halfWidth - margin;
    if (lo > hi) return std::nullopt;
    const float x = std::clamp(marker->x, lo, hi);
    for (float distance = 0; distance <= hi - lo; distance += .25f)
        for (float candidate : {x + distance, x - distance})
            if (candidate >= lo && candidate <= hi && GroundBelow({candidate - .3f, floor}, .2f) &&
                GroundBelow({candidate + .3f, floor}, .2f)) return candidate;
    return std::nullopt;
}

void World::NailSlash(Bounds2 area) {
    if (!nailSlash || !area.Valid()) return;
    auto* c = nailSlash->Get<Collider2D>();
    const Vec3 at = hero->Position();
    c->offset = {area.Center().x - at.x, area.Center().y - at.y};
    c->size = area.max - area.min;
    nailSlash->SetActive(false);  // re-enter: every swing is a fresh TriggerEnter
    nailSlash->SetActive(true);
    nailSlashTimer = .1f;
}

void World::Step(float dt) {
    heroContact = {};
    unscaledDeltaTime = std::clamp(dt, 0.f, maxDeltaTime);
    deltaTime = unscaledDeltaTime * timeScale;
    time += deltaTime;
    // Silksong rooms whose fight begins on Hornet's own input (accepting a
    // challenge, an interaction prompt): world.json start_events, written from
    // data/silksong_roster.json fight.start_events, are sent once at `after` s.
    if (auto it = data.find("start_events"); silksong && it != data.end() && it->is_array())
        for (size_t i = 0; i < it->size(); i++) {
            const json& e = (*it)[i];
            if (startEventsSent.contains(i) || time < e.value("after", 1.f)) continue;
            startEventsSent.insert(i);
            const std::string object = e.value("object", std::string()), fsmName = e.value("fsm", std::string()), name = e.value("event", std::string());
            for (const auto& o : objects)
                if (!o->prefabAsset && o->instanceMap == sceneMap && o->name == object)
                    if (FsmComponent* f = FindFsm(o.get(), fsmName); f && f->fsm) f->fsm->Event(name);
        }
    realtime += unscaledDeltaTime;
    auto runStarts = [&] {
        for (size_t guard = 0; !pendingStart.empty() && guard < 64; guard++) {
            auto list = std::move(pendingStart);
            pendingStart.clear();
            for (Component* c : list)
                if (!c->started && c->enabledActive && c->go->ActiveInHierarchy()) {
                    c->started = true;
                    Guarded(*this, c, "Start", [&] { c->Start(); });
                }
        }
    };
    auto each = [&](auto&& fn) {
        const size_t n = objects.size();
        for (size_t i = 0; i < n; i++) {
            GameObject* g = objects[i].get();
            if (g->destroyed || g->prefabAsset || !g->ActiveInHierarchy()) continue;
            for (size_t k = 0; k < g->components.size(); k++) {
                Component* c = g->components[k].get();
                if (!c->enabledActive || !c->started) continue;
                fn(c);
                if (g->destroyed || !g->ActiveInHierarchy()) break;
            }
        }
    };
    runStarts();
    fixedAccumulator += deltaTime;
    int steps = 0;
    while (fixedAccumulator >= fixedDeltaTime && steps < 8) {
        inFixedUpdate = true;
        each([&](Component* c) { Guarded(*this, c, "FixedUpdate", [&] { c->FixedUpdate(); }); });
        PhysicsStep(fixedDeltaTime);
        const auto contact = HeroHazard();
        if (contact.source && (!heroContact.source ||
            (contact.RespawnsHero() && !heroContact.RespawnsHero()))) heroContact = contact;
        inFixedUpdate = false;
        fixedAccumulator -= fixedDeltaTime;
        steps++;
        runStarts();
    }
    if (steps == 8) fixedAccumulator = 0;
    each([&](Component* c) { Guarded(*this, c, "Update", [&] { c->Update(); }); });
    runStarts();
    each([&](Component* c) { Guarded(*this, c, "LateUpdate", [&] { c->LateUpdate(); }); });
    for (auto& [g, t] : pendingDestroy) t -= deltaTime;
    std::vector<GameObject*> due;
    for (auto& [g, t] : pendingDestroy) if (t <= 0) due.push_back(g);
    std::erase_if(pendingDestroy, [](const auto& p) { return p.second <= 0; });
    for (GameObject* g : due) Destroy(g);
    if (nailSlashTimer > 0 && (nailSlashTimer -= deltaTime) <= 0 && nailSlash) nailSlash->SetActive(false);
    frame++;
}

std::unordered_map<std::string, BehaviourFactory>& BehaviourRegistry() {
    static std::unordered_map<std::string, BehaviourFactory> registry;
    return registry;
}

}  // namespace nbl::hk
