// Ports of further Hollow Knight MonoBehaviours (Assembly-CSharp) used across
// the fifteen Godhome scenes: wave/fade effects, bullets, bounces, tinks.
#include <cmath>

#include "hk/hk_behaviours.hpp"
#include "hk/hk_fsm.hpp"
#include "hk/hk_particles.hpp"

namespace nbl::hk {
namespace {

float F(const json& d, const char* k, float def = 0) {
    const auto it = d.find(k);
    return it != d.end() && it->is_number() ? it->get<float>() : def;
}
bool B(const json& d, const char* k, bool def = false) {
    const auto it = d.find(k);
    if (it == d.end()) return def;
    return it->is_boolean() ? it->get<bool>() : it->is_number() ? it->get<double>() != 0 : def;
}

// WaveEffectControl: an expanding ring that fades out over ~1 / accel seconds.
class WaveEffectControl : public Component {
public:
    std::string_view TypeName() const override { return "WaveEffectControl"; }
    json d;
    Color colour;
    float accel = 0, timer = 0;
    void OnEnable() override {
        timer = 0;
        colour = B(d, "blackWave") ? Color{0, 0, 0, 1} : B(d, "otherColour") ? colour : Color{1, 1, 1, 1};
        if (B(d, "otherColour") && d.contains("colour")) {
            const auto& c = d["colour"];
            colour = {F(c, "r", 1), F(c, "g", 1), F(c, "b", 1), F(c, "a", 1)};
        }
        accel = F(d, "accelStart", 5);
        if (!B(d, "doNotPositionZ")) { Vec3 p = go->Position(); p.z = .1f; go->SetPosition(p); }
    }
    void Update() override {
        World& w = *go->world;
        timer += (B(d, "isRealtime") ? w.unscaledDeltaTime : w.deltaTime) * accel;
        const float s = (1 + timer * 4) * F(d, "scaleMultiplier", 1);
        go->localScale = {s, s, s};
        if (auto* r = go->Get<SpriteRendererC>()) r->color.a = 1 - timer;
        if (timer > 1) {
            if (B(d, "doNotRecycle")) go->SetActive(false);
            else w.Recycle(go);
        }
    }
    void FixedUpdate() override { accel = std::max(.5f, accel * .95f); }
};

class SimpleFadeOut : public Component {
public:
    std::string_view TypeName() const override { return "SimpleFadeOut"; }
    json d;
    Color start, end;
    float t = 0;
    bool waitForCall = false;
    void Awake() override {
        waitForCall = B(d, "waitForCall");
        if (auto* r = go->Get<SpriteRendererC>()) { start = r->color; end = {start.r, start.g, start.b, 0}; }
    }
    void OnEnable() override { t = 0; }
    void Update() override {
        if (waitForCall) return;
        const float duration = std::max(1e-4f, F(d, "fadeDuration", 1));
        t += go->world->deltaTime;
        if (t > duration) { t = duration; go->SetActive(false); }
        const float k = t / duration;
        if (auto* r = go->Get<SpriteRendererC>())
            r->color = {Lerp(start.r, end.r, k), Lerp(start.g, end.g, k), Lerp(start.b, end.b, k), Lerp(start.a, end.a, k)};
    }
    bool Message(std::string_view method, const MessageArg&) override {
        if (method == "FadeOut") { waitForCall = false; return true; }
        return false;
    }
};

class KeepRotation : public Component {
public:
    std::string_view TypeName() const override { return "KeepRotation"; }
    float angle = 0;
    void Update() override { go->SetLocalEulerAngles({0, 0, angle}); }
};

// EndBossSceneTimer: ends the boss scene 10 s after it is enabled.
class EndBossSceneTimer : public Component {
public:
    std::string_view TypeName() const override { return "EndBossSceneTimer"; }
    float t = -1;
    void OnEnable() override { t = 10; }
    void OnDisable() override { t = -1; }
    void Update() override {
        if (t < 0 || (t -= go->world->deltaTime) > 0) return;
        t = -1;
        go->world->host->BossSceneEnded();
    }
};

// SetParticleScale: keeps a child's X scale sign matching its (grand)parent.
class SetParticleScale : public Component {
public:
    std::string_view TypeName() const override { return "SetParticleScale"; }
    json d;
    GameObject* parent = nullptr;
    bool unparented = false;
    void Start() override {
        GameObject* p = go->parent;
        if (B(d, "grandParent")) p = p && p->parent ? p->parent : nullptr;
        else if (B(d, "greatGrandParent")) p = p && p->parent && p->parent->parent ? p->parent->parent : nullptr;
        parent = p;
    }
    void Update() override {
        if (parent && Alive(parent) && !unparented && go->parent) {
            const float px = parent->localScale.x, sx = go->localScale.x;
            if ((px < 0 && sx > 0) || (px > 0 && sx < 0)) go->localScale.x = -sx;
        } else {
            unparented = true;
            if (go->localScale.x < 0) go->localScale.x = -go->localScale.x;
        }
    }
};

// EnemyBullet: stretches along its velocity, plays Impact and recycles on contact.
class EnemyBullet : public Component {
public:
    std::string_view TypeName() const override { return "EnemyBullet"; }
    json d;
    AudioEventDef impact;
    float scale = 1, impactTimer = -1;
    bool active = false;
    void Awake() override { impact = ReadAudioEvent(*go->world, JRefNull(d, "impactSound")); }
    void OnEnable() override {
        active = true;
        impactTimer = -1;
        scale = go->world->RandomRange(F(d, "scaleMin", 1.15f), F(d, "scaleMax", 1.45f));
        if (auto* c = go->Get<Collider2D>()) c->enabled = true;
        if (auto* rb = go->Get<Rigidbody2D>()) { rb->SetKinematic(false); rb->velocity = {}; rb->angularVelocity = 0; }
        if (auto* a = go->Get<Tk2dAnimator>()) a->Play("Idle");
    }
    void Update() override {
        if (impactTimer >= 0) {
            if ((impactTimer -= go->world->deltaTime) < 0) go->world->Recycle(go);
            return;
        }
        if (!active) return;
        auto* rb = go->Get<Rigidbody2D>();
        if (!rb) return;
        go->SetEulerAngles({0, 0, std::atan2(rb->velocity.y, rb->velocity.x) * kRad2Deg});
        const float speed = rb->velocity.Length(), stretch = F(d, "stretchFactor", 1.2f);
        float y = 1 - speed * stretch * .01f, x = 1 + speed * stretch * .01f;
        x = std::max(x, F(d, "stretchMinX", .75f));
        y = std::min(y, F(d, "stretchMaxY", 1.75f));
        go->localScale = {x * scale, y * scale, go->localScale.z};
    }
    void Hit(Vec2 normal, bool rotate) {
        active = false;
        go->localScale = {scale, scale, go->localScale.z};
        if (auto* rb = go->Get<Rigidbody2D>()) { rb->SetKinematic(true); rb->velocity = {}; rb->angularVelocity = 0; }
        float angle = 0;
        if (rotate) {
            if (normal.y >= .75f && std::abs(normal.x) < .5f) angle = 0;
            else if (normal.y <= .75f && std::abs(normal.x) < .5f) angle = 180;
            else if (normal.x >= .75f && std::abs(normal.y) < .5f) angle = 270;
            else if (normal.x <= .75f && std::abs(normal.y) < .5f) angle = 90;
        }
        go->SetEulerAngles({0, 0, angle});
        float length = .1f;
        if (auto* a = go->Get<Tk2dAnimator>()) {
            a->Play("Impact");
            if (a->currentClip && a->currentClip->fps > 0) length = float(a->currentClip->frames.size() - 1) / a->currentClip->fps;
        }
        impact.Play(*go->world, go->Position());
        if (auto* c = go->Get<Collider2D>()) c->enabled = false;
        impactTimer = length;
    }
    void OnCollisionEnter2D(const Collision2D& c) override {
        if (active) Hit(c.contacts.empty() ? Vec2{0, 1} : c.contacts[0].normal, true);
    }
    void OnTriggerEnter2D(Collider2D* other) override {
        if (active && other && other->go && other->go->tag == "HeroBox") Hit({}, false);
    }
};

// ObjectBounce: reflects the measured velocity off whatever it hits.
class ObjectBounce : public Component {
public:
    std::string_view TypeName() const override { return "ObjectBounce"; }
    json d;
    Vec2 velocity, lastPos;
    float speed = 0, animTimer = 0;
    int step = 0;
    bool bouncing = true;
    void FixedUpdate() override {
        if (!bouncing) return;
        if (step >= 3) {
            const Vec3 p = go->Position();
            velocity = Vec2{p.x, p.y} - lastPos;
            lastPos = {p.x, p.y};
            auto* rb = go->Get<Rigidbody2D>();
            speed = rb ? rb->velocity.Length() : 0;
            step = 0;
        } else step++;
    }
    void Update() override { if (animTimer > 0) animTimer -= go->world->deltaTime; }
    void OnCollisionEnter2D(const Collision2D& c) override {
        auto* rb = go->Get<Rigidbody2D>();
        if (!rb || rb->IsKinematic() || !bouncing || !(speed > F(d, "speedThreshold", 1))) return;
        const Vec2 n = c.contacts.empty() ? Vec2{0, 1} : c.contacts[0].normal;
        const Vec2 v = velocity.Normalized();
        const Vec2 r = (v - n * (2 * v.Dot(n))).Normalized();
        rb->velocity = r * (speed * F(d, "bounceFactor") * go->world->RandomRange(.8f, 1.2f));
        if (B(d, "playAnimationOnBounce") && animTimer <= 0)
            if (auto* a = go->Get<Tk2dAnimator>()) { a->Play(d.value("animationName", std::string())); a->PlayFromFrame(0); animTimer = F(d, "animPause", .5f); }
        if (B(d, "sendFSMEvent")) if (auto* f = go->Get<FsmComponent>(); f && f->fsm) f->fsm->Event("BOUNCE");
    }
    bool Message(std::string_view method, const MessageArg& arg) override {
        if (method == "StopBounce") bouncing = false;
        else if (method == "StartBounce") bouncing = true;
        else if (method == "SetBounceFactor") d["bounceFactor"] = arg.f;
        else return false;
        return true;
    }
};

// TinkEffect: a nail striking an armoured surface sparks and notifies the FSM.
class TinkEffect : public Component {
public:
    std::string_view TypeName() const override { return "TinkEffect"; }
    json d;
    float next = 0;
    void OnTriggerEnter2D(Collider2D* other) override {
        World& w = *go->world;
        if (!other || !other->go || other->go->tag != "Nail Attack" || w.time < next || !w.hero) return;
        next = w.time + .25f;
        w.host->CameraShake("EnemyKillShake", 1, .2f);
        const Vec3 hero = w.hero->Position(), self = go->Position();
        const int direction = hero.x < self.x ? 0 : 2;  // nail travels right / left
        FsmComponent* fsm = nullptr;
        if (d.contains("fsm")) if (GameObject* g = w.Resolve(d["fsm"], go)) fsm = g->Get<FsmComponent>();
        Vec3 at{hero.x + (direction == 0 ? 2.f : -2.f), hero.y, .002f};
        if (auto* box = go->Get<Collider2D>(); box && !B(d, "useNailPosition") && box->kind == Collider2D::Kind::Box) {
            const Bounds2 b = box->WorldBounds();
            at = {direction == 0 ? b.min.x : b.max.x, other->go->Position().y, .002f};
        }
        if (B(d, "sendDirectionalFSMEvents") && fsm && fsm->fsm) fsm->fsm->Event(direction == 0 ? "TINK RIGHT" : "TINK LEFT");
        if (GameObject* effect = d.contains("blockEffect") ? w.Resolve(d["blockEffect"], go) : nullptr)
            if (GameObject* spawned = w.Spawn(effect, at, Quat::AngleZ(direction == 0 ? 0.f : 180.f)))
                if (auto* a = spawned->Get<AudioSourceC>()) a->pitch = w.RandomRange(.85f, 1.15f);
        if (B(d, "sendFSMEvent") && fsm && fsm->fsm) fsm->fsm->Event(d.value("FSMEvent", std::string()));
    }
};

Color JColour(const json& d, const char* k, Color def = {1, 1, 1, 1}) {
    const auto it = d.find(k);
    if (it == d.end() || !it->is_object()) return def;
    return {F(*it, "r", def.r), F(*it, "g", def.g), F(*it, "b", def.b), F(*it, "a", def.a)};
}
GameObject* Ref(GameObject* go, const json& d, const char* k) { return d.contains(k) ? go->world->Resolve(d[k], go) : nullptr; }
void SetStartColour(GameObject* g, Color c) {
    if (!Alive(g)) return;
    if (auto* ps = g->Get<ParticleSystemC>()) { ps->startColor.mode = 0; ps->startColor.minColor = ps->startColor.maxColor = c; }
}

// Sheo's paint shot: EnemyBullet behaviour plus colour and floor splats
// (the "Extra Tag" sprites it passed over take its colour).
class PaintBullet : public Component {
public:
    std::string_view TypeName() const override { return "PaintBullet"; }
    json d;
    std::vector<GameObject*> splats;
    float scale = 1, recycleIn = -1;
    bool active = false, disableNext = false;
    int colour = 0;
    void Awake() override { colour = int(F(d, "colour")); }
    void ApplyColour() {
        const Color c = colour == 0 ? JColour(d, "colourBlue") : colour == 1 ? JColour(d, "colourRed") : JColour(d, "colourPink");
        if (auto* r = go->Get<SpriteRendererC>()) r->color = c;
        if (GameObject* s = Ref(go, d, "splatEffectSprite")) if (auto* t = s->Get<Tk2dSprite>()) t->color = c;
        SetStartColour(Ref(go, d, "impactParticle"), c);
        SetStartColour(Ref(go, d, "trailParticle"), c);
    }
    void OnEnable() override {
        active = true;
        recycleIn = -1;
        disableNext = false;
        scale = go->world->RandomRange(F(d, "scaleMin", 1.15f), F(d, "scaleMax", 1.45f));
        if (auto* r = go->Get<SpriteRendererC>()) r->enabled = true;
        if (auto* c = go->Get<Collider2D>()) c->enabled = true;
        if (GameObject* t = Ref(go, d, "trailParticle")) if (auto* ps = t->Get<ParticleSystemC>()) ps->Play();
        if (auto* rb = go->Get<Rigidbody2D>()) { rb->SetKinematic(false); rb->velocity = {}; rb->angularVelocity = 0; }
        splats.clear();
        ApplyColour();
    }
    void Update() override {
        World& w = *go->world;
        if (disableNext) { disableNext = false; if (auto* c = go->Get<Collider2D>()) c->enabled = false; }
        if (recycleIn >= 0) { if ((recycleIn -= w.deltaTime) < 0) w.Recycle(go); return; }
        auto* rb = go->Get<Rigidbody2D>();
        if (!active || !rb) return;
        go->SetEulerAngles({0, 0, std::atan2(rb->velocity.y, rb->velocity.x) * kRad2Deg});
        const float speed = rb->velocity.Length(), stretch = F(d, "stretchFactor", 1.2f);
        const float x = std::max(1 + speed * stretch * .01f, F(d, "stretchMinX", .75f));
        const float y = std::min(1 - speed * stretch * .01f, F(d, "stretchMaxY", 1.75f));
        go->localScale = {x * scale, y * scale, go->localScale.z};
    }
    void Splat(Vec2 normal, bool rotate) {
        World& w = *go->world;
        active = false;
        go->localScale = {scale, scale, go->localScale.z};
        if (auto* rb = go->Get<Rigidbody2D>()) { rb->SetKinematic(true); rb->velocity = {}; rb->angularVelocity = 0; }
        if (auto* r = go->Get<SpriteRendererC>()) r->enabled = false;
        if (GameObject* p = Ref(go, d, "impactParticle")) if (auto* ps = p->Get<ParticleSystemC>()) ps->Play();
        if (GameObject* p = Ref(go, d, "trailParticle")) if (auto* ps = p->Get<ParticleSystemC>()) ps->Stop();
        if (GameObject* splat = Ref(go, d, "splatEffect")) splat->SetActive(true);
        float angle = 0;
        if (rotate && !(normal.y >= .75f && std::abs(normal.x) < .5f)) {
            if (normal.y <= .75f && std::abs(normal.x) < .5f) angle = 180;
            else if (normal.x >= .75f && std::abs(normal.y) < .5f) angle = 270;
            else if (normal.x <= .75f && std::abs(normal.y) < .5f) angle = 90;
        }
        go->SetEulerAngles({0, 0, angle});
        const json clips = JRefArray(d, "splatClips");
        if (clips.size() > 1)
            if (GameObject* audio = Ref(go, d, "audioSourcePrefab"))
                if (auto* a = audio->Get<AudioSourceC>()) a->PlayOneShot(w.ResolveAsset(clips[size_t(w.RandomRange(0, int(clips.size()) - 1))]));
        int chance = 100;
        const auto* self = go->Get<SpriteRendererC>();
        const Color c = self ? self->color : Color{};
        for (GameObject* s : splats) {
            if (w.RandomRange(1, 100) > chance) break;
            if (auto* r = s->Get<SpriteRendererC>()) r->color = c;
            chance /= 2;
        }
        disableNext = true;
        recycleIn = 1;
    }
    void OnTriggerEnter2D(Collider2D* other) override {
        if (!other || !other->go) return;
        if (active && other->go->tag == "HeroBox") Splat({}, false);
        if (active && other->go->tag == "Extra Tag") splats.push_back(other->go);
    }
    void OnTriggerExit2D(Collider2D* other) override {
        if (active && other && other->go && other->go->tag == "Extra Tag") std::erase(splats, other->go);
    }
    void OnCollisionEnter2D(const Collision2D& c) override {
        if (active) Splat(c.contacts.empty() ? Vec2{0, 1} : c.contacts[0].normal, true);
    }
    bool Message(std::string_view method, const MessageArg&) override {
        if (method == "SetColourBlue" || method == "SetBlue") colour = 0;
        else if (method == "SetColourRed" || method == "SetRed") colour = 1;
        else if (method == "SetPink") colour = 2;
        else return false;
        ApplyColour();
        return true;
    }
};

// ColourPainter: after `delay`, recolours every floor splat inside its box.
class ColourPainter : public Component {
public:
    std::string_view TypeName() const override { return "ColourPainter"; }
    json d;
    std::vector<GameObject*> splats;
    float timer = 0;
    bool active = false;
    void Update() override {
        if (!active) return;
        if (timer < F(d, "delay")) { timer += go->world->deltaTime; return; }
        const Color c = JColour(d, "colour");
        for (GameObject* s : splats) if (Alive(s)) if (auto* r = s->Get<SpriteRendererC>()) r->color = c;
        if (auto* box = go->Get<Collider2D>()) box->enabled = false;
        active = false;
    }
    void OnTriggerEnter2D(Collider2D* other) override {
        if (other && other->go && other->go->tag == "Extra Tag") splats.push_back(other->go);
    }
    bool Message(std::string_view method, const MessageArg&) override {
        if (method != "DoPaint") return false;
        splats.clear();
        timer = 0;
        active = true;
        if (auto* box = go->Get<Collider2D>()) box->enabled = true;
        return true;
    }
};

// Lost Kin's infection glob: floats up against gravity, squashed along its velocity.
class BrokenVesselGlob : public Component {
public:
    std::string_view TypeName() const override { return "BrokenVesselGlob"; }
    json d;
    float timer = 0;
    void OnEnable() override {
        go->localScale = {2, 2, 2};
        if (GameObject* gas = Ref(go, d, "gasParticle")) if (auto* ps = gas->Get<ParticleSystemC>()) ps->Play();
        if (auto* rb = go->Get<Rigidbody2D>()) rb->velocity.y = -17.5f;
        timer = 5;
    }
    void Update() override {
        auto* rb = go->Get<Rigidbody2D>();
        if (!rb) return;
        go->SetLocalEulerAngles({0, 0, std::atan2(rb->velocity.y, rb->velocity.x) * kRad2Deg});
        const float speed = rb->velocity.Length();
        const float x = std::max(1 + speed * 2 * .01f, 1.f), y = std::min(1 - speed * 2 * .01f, 2.f);
        go->localScale = {x * 2, y * 2, go->localScale.z};
        if (timer >= 0) timer -= go->world->deltaTime;
        else go->world->Recycle(go);
    }
    void FixedUpdate() override {
        // Rigidbody2D.AddForce(0, 25) over one fixed step.
        if (auto* rb = go->Get<Rigidbody2D>()) rb->velocity.y += 25.f / std::max(.0001f, rb->mass) * go->world->fixedDeltaTime;
    }
};

// GlobControl: an infection glob that lands, wobbles when touched and bursts on a nail hit.
class GlobControl : public Component {
public:
    std::string_view TypeName() const override { return "GlobControl"; }
    json d;
    AudioEventDef breakSound;
    bool landed = false, broken = false;
    float hideIn = -1;
    void Awake() override { breakSound = ReadAudioEvent(*go->world, JRefNull(d, "breakSound")); }
    void OnEnable() override {
        const float s = go->world->RandomRange(F(d, "minScale", .6f), F(d, "maxScale", 1.6f));
        go->localScale = {s, s, 1};
        if (GameObject* splat = Ref(go, d, "splatChild")) splat->SetActive(false);
        landed = broken = false;
        hideIn = -1;
    }
    void Update() override {
        if (hideIn >= 0 && (hideIn -= go->world->deltaTime) < 0)
            if (GameObject* r = Ref(go, d, "rend")) if (auto* mr = r->Get<MeshRendererC>()) mr->enabled = false;
        if (landed) return;
        // CollisionEnterEvent bottom contact: the glob has come to rest on terrain.
        if (auto* rb = go->Get<Rigidbody2D>())
            for (const auto& c : rb->contacts)
                if (c.normal.y > .5f) {
                    landed = true;
                    if (auto* a = go->Get<Tk2dAnimator>()) a->Play(d.value("landAnim", std::string("Glob Land")));
                    break;
                }
    }
    void Break() {
        World& w = *go->world;
        broken = true;
        breakSound.Play(w, go->Position());
        if (GameObject* splat = Ref(go, d, "splatChild")) splat->SetActive(true);
        float length = .3f;
        if (auto* a = go->Get<Tk2dAnimator>()) {
            a->Play(d.value("breakAnim", std::string("Glob Break")));
            if (a->currentClip && a->currentClip->fps > 0) length = float(a->currentClip->frames.size()) / a->currentClip->fps;
        }
        hideIn = length;
    }
    void OnTriggerEnter2D(Collider2D* other) override {
        if (!landed || broken || !other || !other->go) return;
        if (other->go->tag == "Nail Attack") Break();
        else if (other->go->tag == "HeroBox")
            if (auto* a = go->Get<Tk2dAnimator>()) a->Play(d.value("wobbleAnim", std::string("Glob Wobble")));
    }
};

// CycloneDust: plays its dust while the parent is below dustY.
class CycloneDust : public Component {
public:
    std::string_view TypeName() const override { return "CycloneDust"; }
    json d;
    bool playing = false;
    void OnEnable() override {
        playing = false;
        if (GameObject* p = Ref(go, d, "particle")) if (auto* ps = p->Get<ParticleSystemC>()) ps->Stop();
    }
    void Update() override {
        if (!go->parent) return;
        GameObject* p = Ref(go, d, "particle");
        auto* ps = p ? p->Get<ParticleSystemC>() : nullptr;
        if (!ps) return;
        const bool below = go->parent->Position().y < F(d, "dustY");
        if (below && !playing) { ps->Play(); playing = true; }
        else if (!below && playing) { ps->Stop(); playing = false; }
    }
};

// HazardRespawnTrigger: when the Knight's body enters the trigger, its
// respawnMarker becomes HeroController's hazard respawn (spikes, acid, pits).
class HazardRespawnTrigger : public Component {
public:
    std::string_view TypeName() const override { return "HazardRespawnTrigger"; }
    json d;
    GameObject* marker = nullptr;
    bool resolved = false, inside = false, spent = false;
    void Update() override {
        World& w = *go->world;
        if (spent || !w.hero) return;
        if (!resolved) {
            resolved = true;
            if (d.contains("respawnMarker")) marker = w.Resolve(d["respawnMarker"], go);
        }
        const auto* box = go->Get<Collider2D>();
        const auto* body = w.hero->Get<Collider2D>();
        if (!box || !box->enabled || !body) return;
        const bool now = box->WorldBounds().Overlaps(body->WorldBounds());
        if (now && !inside) {
            if (auto* hc = w.hero->Get<HeroControllerC>()) {
                hc->hazardRespawn = marker ? marker->Position() : go->Position();
                hc->hasHazardRespawn = true;
            }
            spent = d.value("fireOnce", 0) != 0;
        }
        inside = now;
    }
};

// HazardRespawnMarker only carries the respawn transform (and facing).
class HazardRespawnMarker : public Component {
public:
    std::string_view TypeName() const override { return "HazardRespawnMarker"; }
};

template <class T> std::unique_ptr<Component> MakeWithData(GameObject*, const json& d) {
    auto c = std::make_unique<T>();
    c->d = d;
    return c;
}

const bool kRegistered = [] {
    auto& r = BehaviourRegistry();
    r["WaveEffectControl"] = &MakeWithData<WaveEffectControl>;
    r["SimpleFadeOut"] = &MakeWithData<SimpleFadeOut>;
    r["SetParticleScale"] = &MakeWithData<SetParticleScale>;
    r["EnemyBullet"] = &MakeWithData<EnemyBullet>;
    r["ObjectBounce"] = &MakeWithData<ObjectBounce>;
    r["TinkEffect"] = &MakeWithData<TinkEffect>;
    r["PaintBullet"] = &MakeWithData<PaintBullet>;
    r["ColourPainter"] = &MakeWithData<ColourPainter>;
    r["BrokenVesselGlob"] = &MakeWithData<BrokenVesselGlob>;
    r["GlobControl"] = &MakeWithData<GlobControl>;
    r["CycloneDust"] = &MakeWithData<CycloneDust>;
    r["HazardRespawnTrigger"] = &MakeWithData<HazardRespawnTrigger>;
    r["HazardRespawnMarker"] = [](GameObject*, const json&) -> std::unique_ptr<Component> { return std::make_unique<HazardRespawnMarker>(); };
    r["KeepRotation"] = [](GameObject*, const json& d) -> std::unique_ptr<Component> {
        auto c = std::make_unique<KeepRotation>();
        c->angle = F(d, "angle");
        return c;
    };
    r["EndBossSceneTimer"] = [](GameObject*, const json&) -> std::unique_ptr<Component> { return std::make_unique<EndBossSceneTimer>(); };
    return true;
}();

}  // namespace
}  // namespace nbl::hk
