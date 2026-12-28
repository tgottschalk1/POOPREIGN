// Silksong versions of PlayMaker actions that Hollow Knight also ships under
// the same name but with different behaviour. They are registered in the
// Silksong-only registry, so Hollow Knight worlds keep the HK ports exactly.
// Differences were found by diffing both games' decompiled actions
// (tools/silksong/audit_runtime.py and the shared-action diff in
// SILKSONG_IMPORT_PROGRESS.md).
#include "hk/hk_action_util.hpp"
#include "hk/hk_behaviours.hpp"
#include "hk/hk_particles.hpp"

namespace nbl::hk {
namespace {

#define SS_ACTION(Name) \
    static RegisterSilksongAction ss_##Name(#Name, [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<Ss##Name>(p); })

void AnimEventData(const Clip* clip, int frame) {
    if (!clip || frame < 0 || frame >= int(clip->frames.size())) return;
    auto& d = CurrentEventData();
    d.intData = clip->frames[frame].eventInt;
    d.stringData = clip->frames[frame].info;
    d.floatData = clip->frames[frame].eventFloat;
}

// tk2d delegate pair installed by an action and removed again on state exit.
struct AnimDelegates {
    Tk2dAnimator* anim = nullptr;
    const void* self = nullptr;
    bool Install(Tk2dAnimator* a, const void* owner, Fsm* f, const std::string& trigger, const std::string& complete) {
        anim = a; self = owner;
        bool any = false;
        if (!trigger.empty()) {
            a->eventTriggered = [f, trigger](Tk2dAnimator*, const Clip* c, int frame) { AnimEventData(c, frame); f->Event(trigger); };
            a->eventOwner = owner;
            any = true;
        }
        if (!complete.empty()) {
            a->completed = [f, complete](Tk2dAnimator* x, const Clip* c) { CurrentEventData().intData = x->library ? x->library->IndexOf(c) : -1; f->Event(complete); };
            a->completedOwner = owner;
            any = true;
        }
        return any;
    }
    void Remove() {
        if (!anim) return;
        if (anim->eventOwner == self) { anim->eventTriggered = nullptr; anim->eventOwner = nullptr; }
        if (anim->completedOwner == self) { anim->completed = nullptr; anim->completedOwner = nullptr; }
    }
};

class SsTk2dPlayAnimationWithEvents : public Action {
    POwner target; PString clip; std::string triggerEvent, completeEvent;
    Tk2dAnimator* anim = nullptr; const Clip* expected = nullptr; AnimDelegates delegates;
public:
    explicit SsTk2dPlayAnimationWithEvents(const ParamReader& p) : target(p.Owner("gameObject")), clip(p.String("clipName")), triggerEvent(p.Event("animationTriggerEvent")), completeEvent(p.Event("animationCompleteEvent")) {}
    void OnEnter() override {
        expected = nullptr;
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        anim = g ? g->Get<Tk2dAnimator>() : nullptr;
        // Hornet's own clips (cutscene poses) do not exist on the hero stand-in:
        // the source's missing-clip rule fires both events and finishes.
        if (!anim && g && g == W().hero) { fsm->Event(triggerEvent); fsm->Event(completeEvent); Finish(); return; }
        if (!anim) return;
        expected = anim->library ? anim->library->Find(clip.Value()) : nullptr;
        if (expected) anim->Play(expected);
        const bool any = delegates.Install(anim, this, fsm, triggerEvent, completeEvent);
        if (!expected && any) { fsm->Event(triggerEvent); fsm->Event(completeEvent); }
        if (!any || !expected) Finish();
    }
    void OnUpdate() override {
        // Another action replaced the clip: the source treats that as completion.
        if (expected && anim && anim->currentClip != expected) { fsm->Event(triggerEvent); fsm->Event(completeEvent); Finish(); }
    }
    void OnExit() override { delegates.Remove(); }
};
SS_ACTION(Tk2dPlayAnimationWithEvents);

class SsTk2dWatchAnimationEvents : public Action {
    POwner target; std::string triggerEvent, completeEvent; Tk2dAnimator* anim = nullptr; AnimDelegates delegates;
public:
    explicit SsTk2dWatchAnimationEvents(const ParamReader& p) : target(p.Owner("gameObject")), triggerEvent(p.Event("animationTriggerEvent")), completeEvent(p.Event("animationCompleteEvent")) {}
    void OnEnter() override {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        anim = g ? g->Get<Tk2dAnimator>() : nullptr;
        if (anim) delegates.Install(anim, this, fsm, triggerEvent, completeEvent);
    }
    void OnUpdate() override { if (anim && !anim->playing) { fsm->Event(completeEvent); Finish(); } }
    void OnExit() override { delegates.Remove(); }
};
SS_ACTION(Tk2dWatchAnimationEvents);

class SsTk2dPlayAnimation : public Action {
    POwner target; PString clip;
public:
    explicit SsTk2dPlayAnimation(const ParamReader& p) : target(p.Owner("gameObject")), clip(p.String("clipName")) {}
    void OnEnter() override {
        const std::string& name = clip.Value();
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target))
            if (auto* a = g->Get<Tk2dAnimator>(); a && name.find_first_not_of(" \t\r\n") != std::string::npos)
                a->Play(a->library ? a->library->Find(name) : nullptr);
        Finish();
    }
};
SS_ACTION(Tk2dPlayAnimation);

class SsNextFrameEvent : public Action {
    std::string sendEvent; int enterFrame = 0;
public:
    explicit SsNextFrameEvent(const ParamReader& p) : sendEvent(p.Event("sendEvent")) {}
    void OnEnter() override { enterFrame = W().frame; }
    void OnUpdate() override { if (W().frame != enterFrame) { Finish(); fsm->Event(sendEvent); } }
};
SS_ACTION(NextFrameEvent);

// PlayAudioEventBase: spawn, play, finish (HK's version never finished).
class SsPlayAudioEvent : public Action {
    PObj clip; PFloat pitchMin, pitchMax, volume; POwner spawnPoint; PVec3 spawnPosition;
public:
    explicit SsPlayAudioEvent(const ParamReader& p) : clip(p.Obj("audioClip")), pitchMin(p.Float("pitchMin", 1)), pitchMax(p.Float("pitchMax", 1)), volume(p.Float("volume", 1)),
        spawnPoint(p.Owner("spawnPoint")), spawnPosition(p.Vector3("spawnPosition")) {}
    void OnEnter() override {
        Vec3 at = spawnPosition.Value();
        if (GameObject* g = fsm->GetOwnerDefaultTarget(spawnPoint)) at = at + g->Position();
        if (!clip.Value().empty()) W().host->PlayOneShot(clip.Value(), volume.Value(), W().RandomRange(pitchMin.Value(), pitchMax.Value()), at);
        Finish();
    }
};
SS_ACTION(PlayAudioEvent);

ParticleSystemC* ParticlesOf(Fsm* fsm, const POwner& o) {
    GameObject* g = fsm->GetOwnerDefaultTarget(o);
    return g ? g->Get<ParticleSystemC>() : nullptr;
}

class SsPlayParticleEmitter : public Action {
    POwner target; PInt emit; bool resetIfPlaying;
public:
    explicit SsPlayParticleEmitter(const ParamReader& p) : target(p.Owner("gameObject")), emit(p.Int("emit")), resetIfPlaying(p.PlainBool("resetIfPlaying")) {}
    void OnEnter() override {
        if (ParticleSystemC* ps = ParticlesOf(fsm, target)) {
            if (emit.Value() <= 0) {
                if (resetIfPlaying && ps->isPlaying()) ps->Stop();
                if (!ps->isPlaying()) ps->Play();
            } else ps->Emit(emit.Value());
        }
        Finish();
    }
};
SS_ACTION(PlayParticleEmitter);

class SsPlayParticleEmitterInState : public Action {
    POwner target;
public:
    explicit SsPlayParticleEmitterInState(const ParamReader& p) : target(p.Owner("gameObject")) {}
    void OnEnter() override { if (ParticleSystemC* ps = ParticlesOf(fsm, target); ps && !ps->isPlaying()) ps->Play(); Finish(); }
    void OnExit() override { if (ParticleSystemC* ps = ParticlesOf(fsm, target); ps && ps->isPlaying()) ps->Stop(); }
};
SS_ACTION(PlayParticleEmitterInState);

// SetCollider enables every Collider2D on the object (HK: the BoxCollider2D only).
template <int Kind>  // -1 = all kinds
class SsSetColliderBase : public Action {
    POwner target; PBool active; bool resetOnExit;
    void Apply(bool v) {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target))
            for (auto* c : g->GetAll<Collider2D>())
                if (Kind < 0 || int(c->kind) == Kind) { c->enabled = v; if (Kind >= 0) break; }
    }
public:
    explicit SsSetColliderBase(const ParamReader& p) : target(p.Owner("gameObject")), active(p.Bool("active")), resetOnExit(p.PlainBool("resetOnExit")) {}
    void OnEnter() override { Apply(active.Value()); Finish(); }
    void OnExit() override { if (resetOnExit) Apply(!active.Value()); }
};
static RegisterSilksongAction ssSetCollider("SetCollider", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<SsSetColliderBase<-1>>(p); });
static RegisterSilksongAction ssSetPolygonCollider("SetPolygonCollider", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<SsSetColliderBase<int(Collider2D::Kind::Polygon)>>(p); });
static RegisterSilksongAction ssSetCircleCollider("SetCircleCollider", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<SsSetColliderBase<int(Collider2D::Kind::Circle)>>(p); });

void Damp(float& c, float d, bool snap) {
    if (c < 0) { c *= d; if (c > 0) c = 0; }
    else if (c > 0) { c *= d; if (c < 0) c = 0; }
    if (snap && c < .001f && c > -.001f) c = 0;
}

class SsDecelerateXY : public Action {
    POwner target; PFloat dx, dy; bool brakeOnExit; Rigidbody2D* rb = nullptr;
    void Do() { if (!rb) return; if (!dx.IsNone()) Damp(rb->velocity.x, dx.Value(), true); if (!dy.IsNone()) Damp(rb->velocity.y, dy.Value(), true); }
public:
    explicit SsDecelerateXY(const ParamReader& p) : target(p.Owner("gameObject")), dx(p.Float("decelerationX")), dy(p.Float("decelerationY")), brakeOnExit(p.PlainBool("brakeOnExit")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override { rb = Body(fsm->GetOwnerDefaultTarget(target)); Do(); }
    void OnFixedUpdate() override { Do(); }
    void OnExit() override { if (brakeOnExit && rb) { if (!dx.IsNone()) rb->velocity.x = 0; if (!dy.IsNone()) rb->velocity.y = 0; } }
};
SS_ACTION(DecelerateXY);

class SsDecelerateV2 : public Action {
    POwner target; PFloat decel; bool brakeOnExit; Rigidbody2D* rb = nullptr;
    void Do() { if (!rb) return; Damp(rb->velocity.x, decel.Value(), false); Damp(rb->velocity.y, decel.Value(), false); }
public:
    explicit SsDecelerateV2(const ParamReader& p) : target(p.Owner("gameObject")), decel(p.Float("deceleration")), brakeOnExit(p.PlainBool("brakeOnExit")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override { rb = Body(fsm->GetOwnerDefaultTarget(target)); Do(); }
    void OnFixedUpdate() override { Do(); }
    void OnExit() override { if (brakeOnExit && rb) rb->velocity = {}; }
};
SS_ACTION(DecelerateV2);

class SsSetInvincible : public Action {
    POwner target; PBool invincible; PInt fromDirection; bool resetOnExit;
public:
    explicit SsSetInvincible(const ParamReader& p) : target(p.Owner("target")), invincible(p.Bool("Invincible")), fromDirection(p.Int("InvincibleFromDirection")), resetOnExit(p.PlainBool("resetOnStateExit")) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) if (auto* h = g->Get<HealthManager>()) {
            if (!invincible.IsNone()) h->isInvincible = invincible.Value();
            if (!fromDirection.IsNone()) h->invincibleFromDirection = fromDirection.Value();
        }
        Finish();
    }
    void OnExit() override {
        if (!resetOnExit) return;
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) if (auto* h = g->Get<HealthManager>()) {
            if (!invincible.IsNone()) h->isInvincible = !invincible.Value();
            if (!fromDirection.IsNone()) h->invincibleFromDirection = 0;
        }
    }
};
SS_ACTION(SetInvincible);

class SsGetVelocity2d : public Action {
    POwner target; PVec2 vector; PFloat x, y; int space; bool every;
    void Do() {
        auto* rb = Body(fsm->GetOwnerDefaultTarget(target));
        if (!rb) return;
        Vec2 v = rb->velocity;
        if (space == 1) { const Vec3 l = rb->go->Rotation().Inverse().Rotate({v.x, v.y, 0}); v = {l.x, l.y}; }
        vector.Set(v); x.Set(v.x); y.Set(v.y);
    }
public:
    explicit SsGetVelocity2d(const ParamReader& p) : target(p.Owner("gameObject")), vector(p.Vector2("vector")), x(p.Float("x")), y(p.Float("y")), space(p.PlainInt("space")), every(p.PlainBool("everyFrame")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override { Do(); if (!every) Finish(); }
    void OnFixedUpdate() override { Do(); if (!every) Finish(); }
};
SS_ACTION(GetVelocity2d);

class SsAudioStop : public Action {
    POwner target; PFloat fadeTime;
public:
    explicit SsAudioStop(const ParamReader& p) : target(p.Owner("gameObject")), fadeTime(p.Float("fadeTime")) {}
    void OnEnter() override {
        // The volume fade is a coroutine the host's one-shot audio cannot follow; stop at its end.
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) if (auto* a = g->Get<AudioSourceC>()) a->Stop();
        Finish();
    }
};
SS_ACTION(AudioStop);

// Silksong Trigger2dEvent / Collision2dEvent listen on their `gameObject`
// parameter (a PlayMakerTrigger*/Collision* proxy on another object, e.g. a
// boss's "Start Range"); Hollow Knight's versions only watch the FSM owner.
class SsPhysicsEventBase : public Action {
protected:
    GameObject* listened = nullptr;
    void Listen(GameObject* target, ProxyListener::Kind kind, std::function<void(Collider2D*, const Collision2D*)> fn) {
        if (!target) return;
        listened = target;
        W().proxies[target].push_back({kind, this, std::move(fn)});
    }
    void Unlisten() {
        if (!listened) return;
        if (auto it = W().proxies.find(listened); it != W().proxies.end()) std::erase_if(it->second, [&](const ProxyListener& l) { return l.owner == this; });
        listened = nullptr;
    }
    static bool Tag(GameObject* g, const PString& tag) { return tag.IsNone() || tag.Value().empty() || g->tag == tag.Value() || tag.Value() == "Untagged"; }
public:
    void OnExit() override { Unlisten(); }
};

class SsTrigger2dEvent : public SsPhysicsEventBase {
    POwner target; int trigger; PString tag; std::string sendEvent; PGo store;
public:
    explicit SsTrigger2dEvent(const ParamReader& p) : target(p.Owner("gameObject")), trigger(p.PlainInt("trigger")), tag(p.String("collideTag")), sendEvent(p.Event("sendEvent")), store(p.Go("storeCollider")) {}
    void OnEnter() override {
        const auto kind = trigger == 0 ? ProxyListener::Kind::TriggerEnter : trigger == 1 ? ProxyListener::Kind::TriggerStay : ProxyListener::Kind::TriggerExit;
        Listen(fsm->GetOwnerDefaultTarget(target), kind, [this](Collider2D* other, const Collision2D*) {
            if (!other || !Tag(other->go, tag)) return;
            store.Set(other->go);
            fsm->Event(sendEvent);
        });
    }
};
SS_ACTION(Trigger2dEvent);

class SsCollision2dEvent : public SsPhysicsEventBase {
    POwner target; int collision; PString tag; std::string sendEvent; PGo store; PFloat storeForce;
public:
    explicit SsCollision2dEvent(const ParamReader& p) : target(p.Owner("gameObject")), collision(p.PlainInt("collision")), tag(p.String("collideTag")), sendEvent(p.Event("sendEvent")),
        store(p.Go("storeCollider")), storeForce(p.Float("storeForce")) {}
    void OnEnter() override {
        if (collision < 0 || collision > 2) return;  // particle collisions are not simulated
        const auto kind = collision == 0 ? ProxyListener::Kind::CollisionEnter : collision == 1 ? ProxyListener::Kind::CollisionStay : ProxyListener::Kind::CollisionExit;
        Listen(fsm->GetOwnerDefaultTarget(target), kind, [this](Collider2D* other, const Collision2D* c) {
            GameObject* g = c && c->collider ? c->collider->go : other ? other->go : nullptr;
            if (!g || !Tag(g, tag)) return;
            store.Set(c && c->gameObject ? c->gameObject : g);
            if (c) storeForce.Set(c->relativeVelocity.Length());
            fsm->Event(sendEvent);
        });
    }
};
SS_ACTION(Collision2dEvent);

// Silksong CheckAlertRangeByName: alertRangeName, string events sent through an
// event target, optional store; HK's version only stores the result.
class SsCheckAlertRangeByName : public Action {
    PEventTarget target; std::string rangeName; PBool store; PString inEvent, outEvent; bool every; GameObject* range = nullptr;
    void Apply() {
        if (range && range->activeSelf) {
            const bool in = AlertRangeHeroInRange(Owner(), range->name);
            if (!store.IsNone()) store.Set(in);
            if (!inEvent.IsNone() && in) fsm->Event(target, inEvent.Value());
            if (!outEvent.IsNone() && !in) fsm->Event(target, outEvent.Value());
        } else if (!store.IsNone()) store.Set(false);
    }
public:
    explicit SsCheckAlertRangeByName(const ParamReader& p) : target(p.Target("eventTarget")), rangeName(p.PlainString("alertRangeName")), store(p.Bool("storeResult")),
        inEvent(p.String("sendEvent")), outEvent(p.String("outOfRangeEvent")), every(p.PlainBool("everyFrame")) {}
    void OnEnter() override {
        range = nullptr;
        for (auto* c : Owner()->children)  // AlertRange.Find: first direct child with an AlertRange (by name when given)
            if (c->GetByName("AlertRange") && (rangeName.empty() || c->name == rangeName)) { range = c; break; }
        Apply();
        if (!every) Finish();
    }
    void OnUpdate() override { Apply(); }
};
SS_ACTION(CheckAlertRangeByName);

class Tk2dPlayAnimationWithEventsV3 : public Action {
    POwner target; PString clip; std::string triggerEvent, completeEvent, interruptedEvent; PBool replay;
    Tk2dAnimator* anim = nullptr; const Clip* expected = nullptr; AnimDelegates delegates;
public:
    explicit Tk2dPlayAnimationWithEventsV3(const ParamReader& p) : target(p.Owner("gameObject")), clip(p.String("clipName")), triggerEvent(p.Event("animationTriggerEvent")),
        completeEvent(p.Event("animationCompleteEvent")), interruptedEvent(p.Event("animationInterruptedEvent")), replay(p.Bool("replayOnChanged")) {}
    void OnEnter() override {
        expected = nullptr;
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        anim = g ? g->Get<Tk2dAnimator>() : nullptr;
        if (!anim && g && g == W().hero) { fsm->Event(triggerEvent); fsm->Event(completeEvent); Finish(); return; }
        if (!anim) { Finish(); return; }
        expected = anim->library ? anim->library->Find(clip.Value()) : nullptr;
        if (expected) anim->Play(expected);
        const bool any = delegates.Install(anim, this, fsm, triggerEvent, completeEvent);
        if (!any && !(replay.Value())) Finish();
    }
    void OnUpdate() override {
        if (expected && anim && anim->currentClip != expected) {
            fsm->Event(interruptedEvent); fsm->Event(triggerEvent); fsm->Event(completeEvent);
            if (replay.Value()) anim->Play(expected); else Finish();
        }
    }
    void OnExit() override { delegates.Remove(); }
};
HK_ACTION(Tk2dPlayAnimationWithEventsV3);

class Tk2dWatchAnimationEventsV3 : public Action {
    POwner target; PString eventInfo; std::string triggerEvent, completeEvent, interruptedEvent; PBool triggerIfChanged, completeIfChanged;
    Tk2dAnimator* anim = nullptr; const Clip* current = nullptr; bool checkChange = false; AnimDelegates delegates;
public:
    explicit Tk2dWatchAnimationEventsV3(const ParamReader& p) : target(p.Owner("gameObject")), eventInfo(p.String("eventInfo")), triggerEvent(p.Event("animationTriggerEvent")),
        completeEvent(p.Event("animationCompleteEvent")), interruptedEvent(p.Event("animationInterruptedEvent")),
        triggerIfChanged(p.Bool("sendTriggerEventIfAnimationChanged")), completeIfChanged(p.Bool("sendCompleteEventIfAnimationChanged")) {}
    void OnEnter() override {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        anim = g ? g->Get<Tk2dAnimator>() : nullptr;
        if (!anim) return;
        delegates.Install(anim, this, fsm, std::string(), completeEvent);
        if (!triggerEvent.empty()) {
            const std::string info = eventInfo.IsNone() ? std::string() : eventInfo.Value();
            Fsm* f = fsm; const std::string ev = triggerEvent;
            anim->eventTriggered = [f, ev, info](Tk2dAnimator*, const Clip* c, int frame) {
                if (!info.empty() && (!c || frame < 0 || frame >= int(c->frames.size()) || c->frames[size_t(frame)].info != info)) return;
                AnimEventData(c, frame);
                f->Event(ev);
            };
            anim->eventOwner = this;
            delegates.anim = anim; delegates.self = this;
        }
        checkChange = !completeEvent.empty() || triggerIfChanged.Value() || completeIfChanged.Value();
        current = anim->currentClip;
    }
    void OnUpdate() override {
        if (!anim) return;
        if (!anim->playing) { fsm->Event(completeEvent); Finish(); }
        else if (checkChange && anim->currentClip != current) {
            fsm->Event(interruptedEvent);
            if (triggerIfChanged.Value()) fsm->Event(triggerEvent);
            if (completeIfChanged.Value()) fsm->Event(completeEvent);
            Finish();
        }
    }
    void OnExit() override { delegates.Remove(); }
};
HK_ACTION(Tk2dWatchAnimationEventsV3);

}  // namespace
}  // namespace nbl::hk
