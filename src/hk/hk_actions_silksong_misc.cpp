// Silksong PlayMaker action ports (third batch, first needed by the Cogwork
// Dancers): random selection, delayed transform/animation edits, strings,
// on-exit events and inert progression hooks.
#include <cmath>

#include "hk/hk_action_util.hpp"
#include "hk/hk_behaviours.hpp"
#include "hk/hk_particles.hpp"

namespace nbl::hk {
namespace {

class SelectRandomGameObjectV2 : public Action {
    std::vector<PGo> objects; std::vector<PFloat> weights; PGo store, disallowed;
public:
    explicit SelectRandomGameObjectV2(const ParamReader& p) : objects(Gos(p, "gameObjects")), weights(Floats(p, "weights")), store(p.Go("storeGameObject")), disallowed(p.Go("disallowedGameObject")) {}
    void OnEnter() override {
        if (!objects.empty()) {
            int i = RandomWeightedIndex(W(), weights);
            if (i >= 0 && i < int(objects.size())) {
                GameObject* v = objects[i].Value();
                if (!disallowed.IsNone() && disallowed.Value())
                    for (int n = 0; v == disallowed.Value() && n < 100; n++) {
                        i = RandomWeightedIndex(W(), weights);
                        if (i >= 0 && i < int(objects.size())) v = objects[i].Value();
                    }
                store.Set(v);
            }
        }
        Finish();
    }
};
HK_ACTION(SelectRandomGameObjectV2);

class Tk2dPlayAnimationDelay : public Action {
    POwner target; PString clip; PFloat delay; float timer = 0; Tk2dAnimator* anim = nullptr;
public:
    explicit Tk2dPlayAnimationDelay(const ParamReader& p) : target(p.Owner("gameObject")), clip(p.String("clipName")), delay(p.Float("delay")) {}
    void OnEnter() override { timer = 0; GameObject* g = fsm->GetOwnerDefaultTarget(target); anim = g ? g->Get<Tk2dAnimator>() : nullptr; }
    void OnUpdate() override {
        if (timer < delay.Value()) { timer += W().deltaTime; return; }
        if (anim) anim->Play(clip.Value());
        Finish();
    }
};
HK_ACTION(Tk2dPlayAnimationDelay);

class SendRandomEventV3ActiveBool : public Action {
    std::vector<std::string> events; std::vector<PFloat> weights; std::vector<PInt> tracking, eventMax, missed, missedMax; PBool active;
public:
    explicit SendRandomEventV3ActiveBool(const ParamReader& p) : events(Events(p, "events")), weights(Floats(p, "weights")), tracking(Ints(p, "trackingInts")),
        eventMax(Ints(p, "eventMax")), missed(Ints(p, "trackingIntsMissed")), missedMax(Ints(p, "missedMax")), active(p.Bool("activeBool")) {
        if (!p.Has("activeBool")) active.none = true;
    }
    void OnEnter() override {
        if (active.IsNone() || active.Value()) {
            bool done = false; int loops = 0;
            while (!done) {
                const int i = RandomWeightedIndex(W(), weights);
                if (i != -1) {
                    bool forced = false; int forcedIndex = 0;
                    for (size_t k = 0; k < missed.size() && k < missedMax.size(); k++) if (missed[k].Value() >= missedMax[k].Value()) { forced = true; forcedIndex = int(k); }
                    if (forced) {
                        done = true;
                        for (size_t k = 0; k < tracking.size(); k++) { tracking[k].Set(0); if (k < missed.size()) missed[k].Set(missed[k].Value() + 1); }
                        if (forcedIndex < int(missed.size())) missed[forcedIndex].Set(0);
                        if (forcedIndex < int(tracking.size())) tracking[forcedIndex].Set(1);
                        loops = 0;
                        if (forcedIndex < int(events.size())) fsm->Event(events[forcedIndex]);
                    } else if (i < int(tracking.size()) && i < int(eventMax.size()) && tracking[i].Value() < eventMax[i].Value()) {
                        const int value = tracking[i].Value() + 1;
                        for (size_t k = 0; k < tracking.size(); k++) { tracking[k].Set(0); if (k < missed.size()) missed[k].Set(missed[k].Value() + 1); }
                        tracking[i].Set(value);
                        if (i < int(missed.size())) missed[i].Set(0);
                        done = true; loops = 0;
                        fsm->Event(events[i]);
                    }
                }
                if (++loops > 100) { if (!events.empty()) fsm->Event(events[0]); done = true; }
            }
        }
        Finish();
    }
};
HK_ACTION(SendRandomEventV3ActiveBool);

class BuildString : public Action {
    std::vector<PString> parts; PString separator; PBool addToEnd; PString store; bool every;
    void Do() {
        if (parts.empty()) return;
        const std::string sep = separator.Value();
        std::string out;
        for (size_t i = 0; i + 1 < parts.size(); i++) { out += parts[i].Value(); out += sep; }
        out += parts.back().Value();
        if (!sep.empty() && addToEnd.Value()) out += sep;
        store.Set(out);
    }
public:
    explicit BuildString(const ParamReader& p) : parts(Strings(p, "stringParts")), separator(p.String("separator")), addToEnd(p.Bool("addToEnd")), store(p.String("storeResult")), every(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!every) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(BuildString);

class StringSwitch : public Action {
    PString var; std::vector<PString> compare; std::vector<std::string> send; bool every;
    void Do() {
        if (var.IsNone()) return;
        for (size_t i = 0; i < compare.size() && i < send.size(); i++) if (var.Value() == compare[i].Value()) { fsm->Event(send[i]); break; }
    }
public:
    explicit StringSwitch(const ParamReader& p) : var(p.String("stringVariable")), compare(Strings(p, "compareTo")), send(Events(p, "sendEvent")), every(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!every) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(StringSwitch);

class StopParticleEmitterOnExit : public Action {
    POwner target;
public:
    explicit StopParticleEmitterOnExit(const ParamReader& p) : target(p.Owner("gameObject")) {}
    void OnExit() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) if (auto* ps = g->Get<ParticleSystemC>(); ps && ps->isPlaying()) ps->Stop();
        Finish();
    }
};
HK_ACTION(StopParticleEmitterOnExit);

class SetRotationDelay : public Action {
    POwner target; PQuat quaternion; PVec3 vector; PFloat x, y, z; int space; PFloat delay; float timer = 0;
    void Do() {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        if (!g) return;
        Vec3 e = !quaternion.IsNone() ? quaternion.Value().EulerAngles() : !vector.IsNone() ? vector.Value() : space == 1 ? g->LocalEulerAngles() : g->EulerAngles();
        if (!x.IsNone()) e.x = x.Value();
        if (!y.IsNone()) e.y = y.Value();
        if (!z.IsNone()) e.z = z.Value();
        if (space == 1) g->SetLocalEulerAngles(e); else g->SetEulerAngles(e);
    }
public:
    explicit SetRotationDelay(const ParamReader& p) : target(p.Owner("gameObject")), quaternion(p.Quaternion("quaternion")), vector(p.Vector3("vector")), x(p.Float("xAngle")),
        y(p.Float("yAngle")), z(p.Float("zAngle")), space(p.PlainInt("space")), delay(p.Float("delay")) {}
    void OnEnter() override { timer = 0; }
    void OnUpdate() override { if (timer < delay.Value()) { timer += W().deltaTime; return; } Do(); Finish(); }
};
HK_ACTION(SetRotationDelay);

class FlipScaleDelay : public Action {
    POwner target; bool h, v; PFloat delay; PBool check; float timer = 0;
public:
    explicit FlipScaleDelay(const ParamReader& p) : target(p.Owner("gameObject")), h(p.PlainBool("flipHorizontally")), v(p.PlainBool("flipVertically")), delay(p.Float("delay")), check(p.Bool("checkBool")) {
        if (!p.Has("checkBool")) check.none = true;
    }
    void OnEnter() override { timer = 0; }
    void OnUpdate() override {
        if (timer < delay.Value()) { timer += W().deltaTime; return; }
        if (check.Value() || check.IsNone()) {
            if (check.Value()) check.Set(false);
            if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) { if (h) g->localScale.x = -g->localScale.x; if (v) g->localScale.y = -g->localScale.y; }
        }
        Finish();
    }
};
HK_ACTION(FlipScaleDelay);

class BoolTrigger : public Action {
    PBool var; std::string trigger;
public:
    explicit BoolTrigger(const ParamReader& p) : var(p.Bool("boolVariable")), trigger(p.Event("triggerEvent")) {}
    void OnEnter() override { if (var.Value()) { fsm->Event(trigger); var.Set(false); } Finish(); }
};
HK_ACTION(BoolTrigger);

class SendEventByNameOnExit : public Action {
    PEventTarget target; PString send;
public:
    explicit SendEventByNameOnExit(const ParamReader& p) : target(p.Target("eventTarget")), send(p.String("sendEvent")) {}
    void OnExit() override { fsm->Event(target, send.Value()); }
};
HK_ACTION(SendEventByNameOnExit);

class GetRandomChild : public Action {
    POwner target; PGo store;
public:
    explicit GetRandomChild(const ParamReader& p) : target(p.Owner("gameObject")), store(p.Go("storeResult")) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target); g && !g->children.empty()) store.Set(g->children[size_t(W().RandomRange(0, int(g->children.size())))]);
        Finish();
    }
};
HK_ACTION(GetRandomChild);

class GameObjectCompare : public Action {
    POwner var; PGo compare; std::string equal, notEqual; PBool store; bool every;
    void Do() {
        const bool same = fsm->GetOwnerDefaultTarget(var) == compare.Value();
        store.Set(same);
        if (same && !equal.empty()) fsm->Event(equal);
        else if (!same && !notEqual.empty()) fsm->Event(notEqual);
    }
public:
    explicit GameObjectCompare(const ParamReader& p) : var(p.Owner("gameObjectVariable")), compare(p.Go("compareTo")), equal(p.Event("equalEvent")), notEqual(p.Event("notEqualEvent")),
        store(p.Bool("storeResult")), every(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!every) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(GameObjectCompare);

class SendEventToRegisterDelay : public Action {
    PString name; PFloat delay; POwner exclude; float timer = 0;
public:
    explicit SendEventToRegisterDelay(const ParamReader& p) : name(p.String("EventName")), delay(p.Float("delay")), exclude(p.Owner("ExcludeTarget")) {}
    void OnEnter() override { timer = delay.Value(); }
    void OnUpdate() override {
        if (timer > 0) { timer -= W().deltaTime; return; }
        EventRegisterSendExcept(W(), name.Value(), fsm->GetOwnerDefaultTarget(exclude));
        Finish();
    }
};
HK_ACTION(SendEventToRegisterDelay);

class GetFsmString : public Action {
    POwner target; PString fsmName, variable, store; bool every;
    void Do() {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        if (Fsm* f = g ? LocateFsmOrFirst(g, fsmName.Value()) : nullptr) if (Var* v = f->FindVar(VarType::String, variable.Value(), false)) store.Set(v->value.s);
    }
public:
    explicit GetFsmString(const ParamReader& p) : target(p.Owner("gameObject")), fsmName(p.String("fsmName")), variable(p.String("variableName")), store(p.String("storeValue")), every(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!every) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(GetFsmString);

// Save-file progression (journal, achievements, respawn markers) and
// Needolin text: no effect on the fight; the source actions finish on entry.
class ProgressionNoOp : public Action {
public:
    explicit ProgressionNoOp(const ParamReader&) {}
    void OnEnter() override { Finish(); }
};
#define SS_NOOP(Name) static RegisterAction noop_##Name(#Name, [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<ProgressionNoOp>(p); })
SS_NOOP(RecordJournalKill);
SS_NOOP(AwardAchievementProgress);
SS_NOOP(SetDeathRespawnMarker);
SS_NOOP(SetNeedolinTextCollection);

// PlayMaker array actions (FsmArray values are Value lists).
class ArrayGetNext : public Action {
    PArray array; PInt startIndex, endIndex; std::string loopEvent, finishedEvent; PBool resetFlag; PFsmVar result; PInt currentIndex; int next = 0;
public:
    explicit ArrayGetNext(const ParamReader& p) : array(p.Array("array")), startIndex(p.Int("startIndex")), endIndex(p.Int("endIndex")), loopEvent(p.Event("loopEvent")),
        finishedEvent(p.Event("finishedEvent")), resetFlag(p.Bool("resetFlag")), result(p.FsmVarP("result")), currentIndex(p.Int("currentIndex")) {}
    void OnEnter() override {
        if (next == 0 && startIndex.Value() > 0) next = startIndex.Value();
        if (resetFlag.Value()) { next = startIndex.Value(); resetFlag.Set(false); }
        auto& arr = array.Ref().arr;
        const int length = int(arr.size());
        if (next >= length) { next = 0; currentIndex.Set(length - 1); fsm->Event(finishedEvent); Finish(); return; }
        result.Set(arr[size_t(next)]);
        if (endIndex.Value() > 0 && next >= endIndex.Value()) { next = 0; currentIndex.Set(endIndex.Value()); fsm->Event(finishedEvent); Finish(); return; }
        next++;
        currentIndex.Set(next - 1);
        if (!loopEvent.empty()) fsm->Event(loopEvent);
        Finish();
    }
};
HK_ACTION(ArrayGetNext);

class ArrayShuffle : public Action {
    PArray array; PInt startIndex, range;
public:
    explicit ArrayShuffle(const ParamReader& p) : array(p.Array("array")), startIndex(p.Int("startIndex")), range(p.Int("shufflingRange")) {}
    void OnEnter() override {
        auto& list = array.Ref().arr;
        int lo = 0, hi = int(list.size()) - 1;
        if (startIndex.Value() > 0) lo = std::min(startIndex.Value(), hi);
        if (range.Value() > 0) hi = std::min(int(list.size()) - 1, lo + range.Value());
        for (int i = hi; i > lo; i--) std::swap(list[size_t(i)], list[size_t(W().RandomRange(lo, i + 1))]);
        Finish();
    }
};
HK_ACTION(ArrayShuffle);

class PlayAudioEventRandomBool : public Action {
    PArray clips; PBool doPlay; PFloat pitchMin, pitchMax, volume; POwner spawnPoint; PVec3 spawnPosition;
public:
    explicit PlayAudioEventRandomBool(const ParamReader& p) : clips(p.Array("audioClips")), doPlay(p.Bool("doPlay")), pitchMin(p.Float("pitchMin", 1)), pitchMax(p.Float("pitchMax", 1)),
        volume(p.Float("volume", 1)), spawnPoint(p.Owner("spawnPoint")), spawnPosition(p.Vector3("spawnPosition")) {}
    void OnEnter() override {
        if (doPlay.Value()) {
            Vec3 at = spawnPosition.Value();
            if (GameObject* g = fsm->GetOwnerDefaultTarget(spawnPoint)) at = at + g->Position();
            auto& arr = clips.Ref().arr;
            if (!arr.empty()) {
                const auto& clip = arr[size_t(W().RandomRange(0, int(arr.size())))].s;
                if (!clip.empty()) W().host->PlayOneShot(clip, volume.Value(), W().RandomRange(pitchMin.Value(), pitchMax.Value()), at);
            }
        }
        Finish();
    }
};
HK_ACTION(PlayAudioEventRandomBool);

// Plays the state, waits a frame, then the state's exported clip length (states
// without exported timing finish after that frame, as a zero-length state).
class AnimatorPlayStateWait : public Action {
    POwner target; PString stateName; std::string finishEvent; bool waited = false; float left = -1; AnimatorC* anim = nullptr; std::string playing;
public:
    explicit AnimatorPlayStateWait(const ParamReader& p) : target(p.Owner("target")), stateName(p.String("stateName")), finishEvent(p.Event("finishEvent")) {}
    void OnEnter() override {
        waited = false; left = -1; anim = nullptr;
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target))
            if (auto* a = g->Get<AnimatorC>(); a && !stateName.Value().empty()) { a->Play(stateName.Value()); anim = a; playing = a->state; }
    }
    void OnUpdate() override {
        if (!waited) { waited = true; return; }
        if (left < 0) left = anim ? anim->CurrentLength() : 0.f;
        left -= W().deltaTime;
        if (left <= 0 || (anim && anim->state != playing)) { fsm->Event(finishEvent); Finish(); }
    }
};
HK_ACTION(AnimatorPlayStateWait);

// Subscribes to the target's CaptureAnimationEvent (fired by an Animator clip event).
class ListenForAnimationEvent : public Action {
    POwner target; std::string response; CaptureAnimationEventC* source = nullptr; int token = 0;
    void Unsubscribe() { if (source && Alive(source->go)) source->Remove(token); source = nullptr; }
public:
    explicit ListenForAnimationEvent(const ParamReader& p) : target(p.Owner("Target")), response(p.Event("Response")) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target))
            if ((source = g->Get<CaptureAnimationEventC>()))
                token = source->Add([this] { Unsubscribe(); fsm->Event(response); Finish(); });
    }
    void OnExit() override { Unsubscribe(); }
};
HK_ACTION(ListenForAnimationEvent);

class CheckIsInEditor : public Action {
    std::string yes, no; PBool store;
public:
    explicit CheckIsInEditor(const ParamReader& p) : yes(p.Event("trueEvent")), no(p.Event("falseEvent")), store(p.Bool("storeValue")) {}
    void OnEnter() override { store.Set(false); fsm->Event(no); Finish(); }
};
HK_ACTION(CheckIsInEditor);

class CreateEmptyObject : public Action {
    PGo original, spawnPoint; PVec3 position, rotation; PGo store;
public:
    explicit CreateEmptyObject(const ParamReader& p) : original(p.Go("gameObject")), spawnPoint(p.Go("spawnPoint")), position(p.Vector3("position")), rotation(p.Vector3("rotation")), store(p.Go("storeObject")) {}
    void OnEnter() override {
        Vec3 at{}, euler{};
        if (GameObject* sp = spawnPoint.Value()) {
            at = sp->Position();
            if (!position.IsNone()) at = at + position.Value();
            euler = rotation.IsNone() ? sp->EulerAngles() : rotation.Value();
        } else {
            if (!position.IsNone()) at = position.Value();
            if (!rotation.IsNone()) euler = rotation.Value();
        }
        GameObject* g = original.Value() ? W().Instantiate(original.Value(), at, Quat{}) : W().CreateEmpty("EmptyObjectFromNull");
        store.Set(g);
        if (g) { g->SetPosition(at); g->SetEulerAngles(euler); }
        Finish();
    }
};
HK_ACTION(CreateEmptyObject);

class GetDefaultTk2dClipName : public Action {
    POwner target; PString store;
public:
    explicit GetDefaultTk2dClipName(const ParamReader& p) : target(p.Owner("gameObject")), store(p.String("storeName")) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) if (auto* a = g->Get<Tk2dAnimator>()) if (const Clip* c = a->DefaultClip()) store.Set(c->name);
        Finish();
    }
};
HK_ACTION(GetDefaultTk2dClipName);

class ShoveFromWall : public Action {
    POwner target; PFloat force, rayLength; bool up, down, left, right, every;
    void Do() {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        if (!g) { Finish(); return; }
        auto* rb = Body(g);
        if (!rb) return;
        const Vec2 o{g->Position().x, g->Position().y};
        auto hit = [&](Vec2 d) { World::RayHit h; return W().Raycast(o, d, rayLength.Value(), 1u << 8, h, false); };
        const bool u = up && hit({0, 1}), dn = down && hit({0, -1}), l = left && hit({-1, 0}), r = right && hit({1, 0});
        Vec2 f{};
        if (u != dn) f.y = u ? -force.Value() : force.Value();
        if (l != r) f.x = l ? force.Value() : -force.Value();
        rb->velocity += f * (W().fixedDeltaTime / std::max(.0001f, rb->mass));  // Rigidbody2D.AddForce (Force mode)
    }
public:
    explicit ShoveFromWall(const ParamReader& p) : target(p.Owner("gameObject")), force(p.Float("shoveForce")), rayLength(p.Float("rayLength")), up(p.PlainBool("checkUp")),
        down(p.PlainBool("checkDown")), left(p.PlainBool("checkLeft")), right(p.PlainBool("checkRight")), every(p.PlainBool("everyFrame")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override { Do(); if (!every) Finish(); }
    void OnFixedUpdate() override { Do(); }
};
HK_ACTION(ShoveFromWall);

class ClampSpeed : public Action {
    POwner target; PFloat mn, mx; bool every;
    void Do() {
        auto* rb = Body(fsm->GetOwnerDefaultTarget(target));
        if (!rb) return;
        const float len = rb->velocity.Length();
        if (len <= 0) return;
        if (!mn.IsNone() && len < mn.Value()) rb->velocity = rb->velocity * (mn.Value() / len);
        if (!mx.IsNone() && rb->velocity.Length() > mx.Value()) rb->velocity = rb->velocity * (mx.Value() / rb->velocity.Length());
    }
public:
    explicit ClampSpeed(const ParamReader& p) : target(p.Owner("gameObject")), mn(p.Float("speedMin")), mx(p.Float("speedMax")), every(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!every) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(ClampSpeed);

class ConvertNormalToAngle : public Action {
    PVec3 normal; PFloat store; bool every;
    void Do() { float a = std::atan2(normal.Value().x, -normal.Value().y) * 180.f / 3.14159265f - 90.f; if (a < 0) a += 360; store.Set(a); }
public:
    explicit ConvertNormalToAngle(const ParamReader& p) : normal(p.Vector3("contactNormal")), store(p.Float("storeAngle")), every(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!every) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(ConvertNormalToAngle);

// CurveFsmAction (one curve): the value follows the AnimationCurve over `time`
// combined with from/to by the source Calculation.
class CurveFloat : public Action {
    PFloat var, from, to, time, speed, delay; PCurve curve; int calculation; std::string finishEvent;
    float current = 0, delayLeft = 0, endTime = 1; bool running = false, done = false, finishNext = false;
    float Value(float t) const {
        const float f = from.IsNone() ? 0.f : from.Value(), dist = (to.IsNone() ? 0.f : to.Value()) - f;
        const float lastKey = curve.keys.empty() ? 1.f : curve.keys.back().time;
        const float frac = endTime > 0 ? t / endTime : 1.f;
        const float c = curve.Evaluate(time.IsNone() ? t : frac * lastKey);
        switch (calculation) {
            case 1: return f + dist * frac + c;
            case 2: return f + dist * frac - c;
            case 3: return c - dist * frac + f;
            case 4: return c * dist * frac + f;
            case 5: return c != 0 ? f + dist * frac / c : 3.4e38f;
            case 6: return f != 0 && dist * frac != 0 ? c / (dist * frac) + f : 3.4e38f;
            default: return c;
        }
    }
public:
    explicit CurveFloat(const ParamReader& p) : var(p.Float("floatVariable")), from(p.Float("fromValue")), to(p.Float("toValue")), time(p.Float("time")), speed(p.Float("speed")),
        delay(p.Float("delay")), curve(p.Curve("animCurve")), calculation(p.PlainInt("calculation")), finishEvent(p.Event("finishEvent")) {}
    void OnEnter() override {
        current = 0; running = false; done = false; finishNext = false;
        delayLeft = delay.IsNone() ? 0.f : delay.Value();
        endTime = !time.IsNone() ? time.Value() : (curve.keys.empty() ? 1.f : curve.keys.back().time);
    }
    void OnUpdate() override {
        if (!running && !done) { if (delayLeft >= 0) { delayLeft -= W().deltaTime; return; } running = true; }
        if (finishNext) { Finish(); fsm->Event(finishEvent); return; }
        if (!running) return;
        current += speed.IsNone() ? W().deltaTime : W().deltaTime * speed.Value();
        if (!var.IsNone()) var.Set(Value(std::min(current, endTime)));
        if (current >= endTime) { running = false; done = true; finishNext = true; }
    }
};
HK_ACTION(CurveFloat);

class SetAudioSource : public Action {
    POwner target; PBool active;
public:
    explicit SetAudioSource(const ParamReader& p) : target(p.Owner("gameObject")), active(p.Bool("active")) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) if (auto* a = g->Get<AudioSourceC>()) SetComponentEnabled(a, active.Value());
        Finish();
    }
};
HK_ACTION(SetAudioSource);

// PlayParticleEffects.StopParticleSystems on every child that has the component.
class StopPlayParticleEffectsInChildren : public Action {
    POwner target;
    static void Stop(GameObject* g) {
        if (g->GetByName("PlayParticleEffects")) for (auto* ps : g->GetAll<ParticleSystemC>()) ps->Stop();
        for (auto* c : g->children) if (c->ActiveInHierarchy()) Stop(c);
    }
public:
    explicit StopPlayParticleEffectsInChildren(const ParamReader& p) : target(p.Owner("Target")) {}
    void OnEnter() override { if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) Stop(g); Finish(); }
};
HK_ACTION(StopPlayParticleEffectsInChildren);

class Tk2dSpriteTweenColor : public Action {
    POwner target; PColor color; PFloat duration; float elapsed = 0; Color start; Tk2dSprite* sprite = nullptr;
public:
    explicit Tk2dSpriteTweenColor(const ParamReader& p) : target(p.Owner("gameObject")), color(p.ColorP("color")), duration(p.Float("duration")) {}
    void OnEnter() override {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        sprite = g ? g->Get<Tk2dSprite>() : nullptr;
        if (!sprite) { Finish(); return; }
        elapsed = 0; start = sprite->color;
    }
    void OnUpdate() override {
        if (!sprite) return;
        if (elapsed <= duration.Value() && duration.Value() > 0) {
            const float t = elapsed / duration.Value(); const Color c = color.Value();
            sprite->color = {start.r + (c.r - start.r) * t, start.g + (c.g - start.g) * t, start.b + (c.b - start.b) * t, start.a + (c.a - start.a) * t};
            elapsed += W().deltaTime;
        } else { sprite->color = color.Value(); Finish(); }
    }
    void OnExit() override { if (sprite) sprite->color = color.Value(); }
};
HK_ACTION(Tk2dSpriteTweenColor);

class DistanceFlyV3 : public Action {
    POwner self; PGo target; PFloat distance, speedMax, acceleration, height, minAbove, maxHeight; bool targetsHeight; PBool maxPrecedence, stayLeft, stayRight;
    GameObject* g = nullptr; Rigidbody2D* rb = nullptr;
    void Do() {
        GameObject* t = target.Value();
        if (!rb || !g || !Alive(t)) return;
        const Vec3 a = g->Position(), b = t->Position();
        const float away = std::sqrt((a.x - b.x) * (a.x - b.x) + (a.y - b.y) * (a.y - b.y));
        Vec2 v = rb->velocity;
        const float acc = acceleration.Value();
        const bool far = away > distance.Value();
        if (stayLeft.Value() && !stayRight.Value() && a.x > b.x + 1) v.x -= acc;
        else if (stayRight.Value() && !stayLeft.Value() && a.x < b.x - 1) v.x += acc;
        else if (a.x < b.x) v.x += far ? acc : -acc;
        else v.x += far ? -acc : acc;
        if (!targetsHeight) v.y += (a.y < b.y) == far ? acc : -acc;
        else {
            const float mh = maxHeight.IsNone() ? 0.f : maxHeight.Value();
            if (mh != 0 && maxPrecedence.Value() && a.y > mh) v.y -= acc;
            else if (a.y < b.y + height.Value() || a.y < b.y + minAbove.Value()) v.y += acc;
            else if (mh != 0 && a.y > mh) v.y -= acc;
            else if (a.y > b.y + height.Value()) v.y -= acc;
        }
        const float m = speedMax.Value();
        v.x = std::clamp(v.x, -m, m);
        v.y = std::clamp(v.y, -m, m);
        rb->velocity = v;
    }
public:
    explicit DistanceFlyV3(const ParamReader& p) : self(p.Owner("gameObject")), target(p.Go("target")), distance(p.Float("distance")), speedMax(p.Float("speedMax")),
        acceleration(p.Float("acceleration")), height(p.Float("height")), minAbove(p.Float("minHeightAboveHero")), maxHeight(p.Float("maxHeight")),
        targetsHeight(p.PlainBool("targetsHeight")), maxPrecedence(p.Bool("maxHeightPrecedence")), stayLeft(p.Bool("stayLeft")), stayRight(p.Bool("stayRight")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override { g = fsm->GetOwnerDefaultTarget(self); rb = Body(g); Do(); }
    void OnFixedUpdate() override { Do(); }
};
HK_ACTION(DistanceFlyV3);

class FloatSignToBool : public Action {
    PFloat value; PBool store; bool every;
    void Do() { store.Set(value.Value() >= 0); }  // Mathf.Sign(0) == 1
public:
    explicit FloatSignToBool(const ParamReader& p) : value(p.Float("Value")), store(p.Bool("StoreIsPositive")), every(p.PlainBool("EveryFrame")) {}
    void OnEnter() override { Do(); if (!every) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(FloatSignToBool);

class MatchScaleSign : public Action {
    POwner target; PGo match; bool every; GameObject* g = nullptr;
    void Do() {
        if (!g || !match.Value()) return;
        const Vec3 mine = g->LossyScale(), other = match.Value()->LossyScale();
        if ((mine.x > 0 && other.x < 0) || (mine.x < 0 && other.x > 0)) g->localScale.x = -g->localScale.x;
        if ((mine.y > 0 && other.y < 0) || (mine.y < 0 && other.y > 0)) g->localScale.y = -g->localScale.y;
    }
public:
    explicit MatchScaleSign(const ParamReader& p) : target(p.Owner("Target")), match(p.Go("MatchTo")), every(p.PlainBool("EveryFrame")) {}
    void OnEnter() override { g = fsm->GetOwnerDefaultTarget(target); if (g && match.Value()) Do(); else Finish(); if (!every) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(MatchScaleSign);

class SetInvincibleDelay : public Action {
    POwner target; PBool invincible; PInt fromDirection; PFloat delay; bool resetOnExit; float timer = 0;
    HealthManager* Hm() { GameObject* g = fsm->GetOwnerDefaultTarget(target); return g ? g->Get<HealthManager>() : nullptr; }
public:
    explicit SetInvincibleDelay(const ParamReader& p) : target(p.Owner("target")), invincible(p.Bool("Invincible")), fromDirection(p.Int("InvincibleFromDirection")),
        delay(p.Float("Delay")), resetOnExit(p.PlainBool("resetOnStateExit")) {}
    void OnEnter() override { timer = 0; }
    void OnUpdate() override {
        if (timer < delay.Value()) { timer += W().deltaTime; return; }
        if (auto* h = Hm()) { if (!invincible.IsNone()) h->isInvincible = invincible.Value(); if (!fromDirection.IsNone()) h->invincibleFromDirection = fromDirection.Value(); }
        Finish();
    }
    void OnExit() override {
        if (!resetOnExit) return;
        if (auto* h = Hm()) { if (!invincible.IsNone()) h->isInvincible = !invincible.Value(); if (!fromDirection.IsNone()) h->invincibleFromDirection = 0; }
    }
};
HK_ACTION(SetInvincibleDelay);

// Note: the source never resets its timer on re-entry; kept as authored.
class SetPositionToObjectDelay : public Action {
    POwner target; PGo other; PFloat xo, yo, zo, overrideZ, delay; float timer = 0;
public:
    explicit SetPositionToObjectDelay(const ParamReader& p) : target(p.Owner("gameObject")), other(p.Go("targetObject")), xo(p.Float("xOffset")), yo(p.Float("yOffset")),
        zo(p.Float("zOffset")), overrideZ(p.Float("overrideZ")), delay(p.Float("delay")) {}
    void OnUpdate() override {
        if (timer < delay.Value()) { timer += W().deltaTime; return; }
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        if (g && !other.IsNone() && Alive(other.Value())) {
            Vec3 v = other.Value()->Position();
            if (!xo.IsNone()) v.x += xo.Value();
            if (!yo.IsNone()) v.y += yo.Value();
            if (!zo.IsNone()) v.z += zo.Value();
            if (!overrideZ.IsNone()) v.z = overrideZ.Value();
            g->SetPosition(v);
        }
        Finish();
    }
};
HK_ACTION(SetPositionToObjectDelay);

// tk2d mesh pre-building (a loading optimisation).
SS_NOOP(PreBuildTK2DSprites);

class StopParticleEmittersInChildren : public Action {
    POwner target;
    static void Stop(GameObject* g) { for (auto* ps : g->GetAll<ParticleSystemC>()) if (ps->isPlaying()) ps->Stop(); for (auto* c : g->children) if (c->ActiveInHierarchy()) Stop(c); }
public:
    explicit StopParticleEmittersInChildren(const ParamReader& p) : target(p.Owner("gameObject")) {}
    void OnEnter() override { if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) Stop(g); Finish(); }
};
HK_ACTION(StopParticleEmittersInChildren);

class PlayParticleEmitterChildren : public Action {
    POwner target; bool stopOnExit;
public:
    explicit PlayParticleEmitterChildren(const ParamReader& p) : target(p.Owner("gameObject")), stopOnExit(p.PlainBool("stopOnStateExit")) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) for (auto* c : g->children) if (auto* ps = c->Get<ParticleSystemC>()) ps->Play();
        Finish();
    }
    void OnExit() override {
        if (!stopOnExit) return;
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) for (auto* c : g->children) if (auto* ps = c->Get<ParticleSystemC>()) ps->Stop();
    }
};
HK_ACTION(PlayParticleEmitterChildren);

class RandomlyFlipScale : public Action {
    POwner target;
public:
    explicit RandomlyFlipScale(const ParamReader& p) : target(p.Owner("gameObject")) {}
    void OnEnter() override {
        if (W().Random01() >= .5f) { GameObject* g = fsm->GetOwnerDefaultTarget(target); if (!g) return; g->localScale.x = -g->localScale.x; }
        Finish();
    }
};
HK_ACTION(RandomlyFlipScale);

class RotateTo : public Action {
    POwner target; PFloat angle, speed;
public:
    explicit RotateTo(const ParamReader& p) : target(p.Owner("gameObject")), angle(p.Float("targetAngle")), speed(p.Float("speed")) {}
    void OnUpdate() override {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        if (!g) return;
        if (angle.Value() > 360) angle.Set(angle.Value() - 360);
        Vec3 e = g->LocalEulerAngles();
        const float diff = angle.Value() - e.z;
        const bool positive = diff < 0 ? diff < -180 : !(diff > 180);
        e.z += (positive ? 1.f : -1.f) * speed.Value() * W().deltaTime;
        e.z = std::fmod(e.z + 360.f, 360.f);
        if (positive ? e.z > angle.Value() : e.z < angle.Value()) e.z = angle.Value();
        g->SetLocalEulerAngles(e);
    }
};
HK_ACTION(RotateTo);

class CancelRecoil : public Action {
    POwner target;
public:
    explicit CancelRecoil(const ParamReader& p) : target(p.Owner("target")) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) if (auto* r = g->Get<Recoil>()) r->timeRemaining = 0;
        Finish();
    }
};
HK_ACTION(CancelRecoil);

class ArrayAdd : public Action {
    PArray array; PFsmVar value;
public:
    explicit ArrayAdd(const ParamReader& p) : array(p.Array("array")), value(p.FsmVarP("value")) {}
    void OnEnter() override { array.Ref().arr.push_back(value.Get()); Finish(); }
};
HK_ACTION(ArrayAdd);

// Hornet tools are never unlocked here (FSMUtility.CheckFsmStateAction answer: false).
class ToolUnlockedCheck : public Action {
    std::string yes, no; PBool store;
public:
    explicit ToolUnlockedCheck(const ParamReader& p) : yes(p.Event("trueEvent")), no(p.Event("falseEvent")), store(p.Bool("storeValue")) {}
    void OnEnter() override { store.Set(false); fsm->Event(no); Finish(); }
};
static RegisterAction regToolUnlocked("CheckIfToolUnlocked", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<ToolUnlockedCheck>(p); });

// Camera screen flash (camera rig) and achievement queue: no fight effect.
SS_NOOP(ScreenFlashTrobbio);
SS_NOOP(QueueAchievement);
SS_NOOP(AwardQueuedAchievements);

class ChaseObjectVertical : public Action {
    POwner self; PGo target; PFloat offset, speedMax, acceleration; GameObject* g = nullptr; Rigidbody2D* rb = nullptr; float off = 0;
    void Do() {
        GameObject* t = target.Value();
        if (!rb || !Alive(t)) return;
        const float ty = t->Position().y + off, y = g->Position().y;
        if (y == ty) return;
        rb->velocity.y = std::clamp(rb->velocity.y + (y < ty ? acceleration.Value() : -acceleration.Value()), -speedMax.Value(), speedMax.Value());
    }
public:
    explicit ChaseObjectVertical(const ParamReader& p) : self(p.Owner("gameObject")), target(p.Go("target")), offset(p.Float("offset")), speedMax(p.Float("speedMax")), acceleration(p.Float("acceleration")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override { g = fsm->GetOwnerDefaultTarget(self); rb = Body(g); off = offset.IsNone() ? 0.f : offset.Value(); Do(); }
    void OnFixedUpdate() override { Do(); }
};
HK_ACTION(ChaseObjectVertical);

// GameManager.startedOnThisScene: the Lab entry counts as starting in the scene (no gate).
class CheckStartedOnThisScene : public Action {
    std::string yes, no; PBool store;
public:
    explicit CheckStartedOnThisScene(const ParamReader& p) : yes(p.Event("trueEvent")), no(p.Event("falseEvent")), store(p.Bool("storeValue")) {}
    void OnEnter() override { store.Set(true); fsm->Event(yes); Finish(); }
};
HK_ACTION(CheckStartedOnThisScene);

class GameObjectIsActive : public Action {
    POwner target; int space; std::string yes, no; PBool store;
public:
    explicit GameObjectIsActive(const ParamReader& p) : target(p.Owner("Target")), space(p.PlainInt("ActiveSpace")), yes(p.Event("trueEvent")), no(p.Event("falseEvent")), store(p.Bool("storeValue")) {}
    void OnEnter() override {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        const bool active = g && (space == 1 ? g->activeSelf : g->ActiveInHierarchy());
        store.Set(active); fsm->Event(active ? yes : no); Finish();
    }
};
HK_ACTION(GameObjectIsActive);

// Physics listeners registered on other objects through the world proxy table.
class ProxyListenerAction : public Action {
protected:
    std::vector<GameObject*> listened;
    void Listen(GameObject* target, ProxyListener::Kind kind, std::function<void(Collider2D*, const Collision2D*)> fn) {
        if (!target) return;
        listened.push_back(target);
        W().proxies[target].push_back({kind, this, std::move(fn)});
    }
    void Unlisten() {
        for (GameObject* g : listened) if (auto it = W().proxies.find(g); it != W().proxies.end()) std::erase_if(it->second, [&](const ProxyListener& l) { return l.owner == this; });
        listened.clear();
    }
public:
    void OnExit() override { Unlisten(); }
};

class SendTrigger2DEvent : public ProxyListenerAction {
    PEventTarget target; int trigger; PString tag; PInt layer; std::string sendEvent; PGo store;
public:
    explicit SendTrigger2DEvent(const ParamReader& p) : target(p.Target("eventTarget")), trigger(p.PlainInt("trigger")), tag(p.String("collideTag")), layer(p.Int("collideLayer")),
        sendEvent(p.Event("sendEvent")), store(p.Go("storeCollider")) {}
    void OnEnter() override {
        const auto kind = trigger == 0 ? ProxyListener::Kind::TriggerEnter : trigger == 1 ? ProxyListener::Kind::TriggerStay : ProxyListener::Kind::TriggerExit;
        Listen(Owner(), kind, [this](Collider2D* other, const Collision2D*) {
            if (!other) return;
            if (!(tag.IsNone() || tag.Value().empty() || other->go->tag == tag.Value())) return;
            if (!layer.IsNone() && other->go->layer != layer.Value()) return;
            store.Set(other->go);
            fsm->Event(target, sendEvent);
        });
    }
};
HK_ACTION(SendTrigger2DEvent);

// Owner trigger filtered by tag/layer; the collider is always stored, the event only while activeBool holds.
class Trigger2dEventLayerIfBool : public ProxyListenerAction {
    int trigger; PString tag; PInt layer; std::string sendEvent; PGo store; PBool active;
public:
    explicit Trigger2dEventLayerIfBool(const ParamReader& p) : trigger(p.PlainInt("trigger")), tag(p.String("collideTag")), layer(p.Int("collideLayer")),
        sendEvent(p.Event("sendEvent")), store(p.Go("storeCollider")), active(p.Bool("activeBool")) {}
    void OnEnter() override {
        const auto kind = trigger == 0 ? ProxyListener::Kind::TriggerEnter : trigger == 1 ? ProxyListener::Kind::TriggerStay : ProxyListener::Kind::TriggerExit;
        Listen(Owner(), kind, [this](Collider2D* other, const Collision2D*) {
            if (!other) return;
            if (!(tag.IsNone() || tag.Value().empty() || other->go->tag == tag.Value())) return;
            if (!layer.IsNone() && other->go->layer != layer.Value()) return;
            store.Set(other->go);
            if (active.Value()) fsm->Event(sendEvent);
        });
    }
};
HK_ACTION(Trigger2dEventLayerIfBool);

class CollisionEnter2DChildren : public ProxyListenerAction {
    POwner target; int type; PString tag; PInt layer; PVec2 storeNormal; std::string sendEvent;
public:
    explicit CollisionEnter2DChildren(const ParamReader& p) : target(p.Owner("Target")), type(p.PlainInt("CollisionType")), tag(p.String("CollideTag")), layer(p.Int("CollideLayer")),
        storeNormal(p.Vector2("StoreNormal")), sendEvent(p.Event("SendEvent")) {}
    void OnEnter() override {
        std::function<void(GameObject*)> walk = [&](GameObject* g) {
            if (!g->GetAll<Collider2D>().empty())
                Listen(g, type == 0 ? ProxyListener::Kind::CollisionEnter : ProxyListener::Kind::CollisionExit, [this](Collider2D* other, const Collision2D* c) {
                    GameObject* o = c && c->gameObject ? c->gameObject : other ? other->go : nullptr;
                    if (!o || (!layer.IsNone() && o->layer != layer.Value()) || (!tag.IsNone() && o->tag != tag.Value())) return;
                    if (c && !c->contacts.empty()) storeNormal.Set(c->contacts[0].normal);
                    fsm->Event(sendEvent);
                });
            for (auto* ch : g->children) walk(ch);
        };
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) walk(g);
    }
};
HK_ACTION(CollisionEnter2DChildren);

// TriggerEnterEvent component on another object: its trigger enter/exit/stay become FSM events.
class TriggerEnterEventSubscribe : public ProxyListenerAction {
    PObj trigger; std::string entered, exited, stayed;
public:
    explicit TriggerEnterEventSubscribe(const ParamReader& p) : trigger(p.Obj("trigger")), entered(p.Event("triggerEnteredEvent")), exited(p.Event("triggerExitedEvent")), stayed(p.Event("triggerStayedEvent")) {}
    void OnEnter() override {
        if (GameObject* g = W().ResolveId(trigger.Value(), Owner())) {
            Listen(g, ProxyListener::Kind::TriggerEnter, [this](Collider2D*, const Collision2D*) { fsm->Event(entered); });
            Listen(g, ProxyListener::Kind::TriggerExit, [this](Collider2D*, const Collision2D*) { fsm->Event(exited); });
            if (!stayed.empty()) Listen(g, ProxyListener::Kind::TriggerStay, [this](Collider2D*, const Collision2D*) { fsm->Event(stayed); });
        }
        Finish();
    }
    void OnExit() override { Unlisten(); }
};
HK_ACTION(TriggerEnterEventSubscribe);

class ShoveFromPlayer : public Action {
    POwner target; PFloat force, rayLength; bool up, down, left, right, every; Vec3 offset;
    void Do() {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        if (!g) { Finish(); return; }
        auto* rb = Body(g);
        if (!rb) return;
        const Vec2 o{g->Position().x + offset.x, g->Position().y + offset.y};
        auto hit = [&](Vec2 d) { World::RayHit h; return W().Raycast(o, d, rayLength.Value(), 1u << 9, h, true); };
        const bool u = up && hit({0, 1}), dn = down && hit({0, -1}), l = left && hit({-1, 0}), r = right && hit({1, 0});
        Vec2 f{};
        if (u != dn) f.y = u ? -force.Value() : force.Value();
        if (l != r) f.x = l ? force.Value() : -force.Value();
        rb->velocity += f * (W().fixedDeltaTime / std::max(.0001f, rb->mass));
    }
public:
    explicit ShoveFromPlayer(const ParamReader& p) : target(p.Owner("gameObject")), force(p.Float("shoveForce")), rayLength(p.Float("rayLength")), up(p.PlainBool("checkUp")),
        down(p.PlainBool("checkDown")), left(p.PlainBool("checkLeft")), right(p.PlainBool("checkRight")), every(p.PlainBool("everyFrame")), offset(p.PlainVec3("rayOffset")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override { Do(); if (!every) Finish(); }
    void OnFixedUpdate() override { Do(); }
};
HK_ACTION(ShoveFromPlayer);

// NPC look-at animation helpers (ambient NPCs).
SS_NOOP(ActivateLookAnimNPC);
SS_NOOP(ActivateTalkAnimNPC);

// Boss additive scenes are loaded together with the world, so GameManager.OnLoadedBoss
// never fires later: the action finishes as it does when no boss load is pending.
class WaitForBossLoad : public Action {
public:
    explicit WaitForBossLoad(const ParamReader&) {}
    void OnEnter() override { Finish(); }
};
HK_ACTION(WaitForBossLoad);

class GetBoxCollider2DSizeVector : public Action {
    POwner target; PVec2 size, offset;
public:
    explicit GetBoxCollider2DSizeVector(const ParamReader& p) : target(p.Owner("gameObject1")), size(p.Vector2("size")), offset(p.Vector2("offset")) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target))
            for (auto* c : g->GetAll<Collider2D>())
                if (c->kind == Collider2D::Kind::Box) {
                    if (!size.IsNone()) size.Set(c->size);
                    if (!offset.IsNone()) offset.Set(c->offset);
                    break;
                }
        Finish();
    }
};
HK_ACTION(GetBoxCollider2DSizeVector);

// PersistentBoolItem (save-state bookkeeping) is not modelled; removing it changes nothing here.
SS_NOOP(DestroyPersistentBoolIfPdBool);

// TrackTriggerObjects counts Hornet inside traversal regions (updrafts). Hornet's
// traversal is not carried to the Nightreign player, so the tracked count stays 0.
class CheckTrackTriggerCount : public Action {
    PInt count; PEnum test; bool every; std::string success;
    bool Check() const {
        const int inside = 0, n = count.Value();
        switch (test.Value()) {
            case 0: return inside == n;
            case 1: return inside < n;
            case 2: return inside > n;
            case 3: return inside <= n;
            case 4: return inside >= n;
        }
        return false;
    }
public:
    explicit CheckTrackTriggerCount(const ParamReader& p) : count(p.Int("count")), test(p.Enum("test")), every(p.PlainBool("everyFrame")), success(p.Event("successEvent")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override {
        if (Check()) { fsm->Event(success); Finish(); return; }
        if (!every) Finish();
    }
    void OnFixedUpdate() override { if (every && Check()) fsm->Event(success); }
};
HK_ACTION(CheckTrackTriggerCount);

class DistanceFlyV2 : public Action {
    POwner self; PGo target; PFloat distance, speedMax, acceleration, height, maxHeight; bool targetsHeight; PBool stayLeft, stayRight;
    GameObject* g = nullptr; Rigidbody2D* rb = nullptr;
    void Do() {
        GameObject* t = target.Value();
        if (!rb || !g || !Alive(t)) return;
        const Vec3 a = g->Position(), b = t->Position();
        const float away = std::sqrt((a.x - b.x) * (a.x - b.x) + (a.y - b.y) * (a.y - b.y));
        Vec2 v = rb->velocity;
        const float acc = acceleration.Value();
        const bool far = away > distance.Value();
        if (stayLeft.Value() && !stayRight.Value() && a.x > b.x + 1) v.x -= acc;
        else if (stayRight.Value() && !stayLeft.Value() && a.x < b.x - 1) v.x += acc;
        else if (a.x < b.x) v.x += far ? acc : -acc;
        else v.x += far ? -acc : acc;
        if (!targetsHeight) v.y += (a.y < b.y) == far ? acc : -acc;
        else {
            if (a.y > b.y + height.Value()) v.y -= acc;
            else if (!maxHeight.IsNone() && maxHeight.Value() != 0 && a.y > maxHeight.Value()) v.y -= acc;
            else if (a.y < b.y + height.Value()) v.y += acc;
        }
        const float m = speedMax.Value();
        v.x = std::clamp(v.x, -m, m);
        v.y = std::clamp(v.y, -m, m);
        rb->velocity = v;
    }
public:
    explicit DistanceFlyV2(const ParamReader& p) : self(p.Owner("gameObject")), target(p.Go("target")), distance(p.Float("distance")), speedMax(p.Float("speedMax")),
        acceleration(p.Float("acceleration")), height(p.Float("height")), maxHeight(p.Float("maxHeight")), targetsHeight(p.PlainBool("targetsHeight")),
        stayLeft(p.Bool("stayLeft")), stayRight(p.Bool("stayRight")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override { g = fsm->GetOwnerDefaultTarget(self); rb = Body(g); Do(); }
    void OnFixedUpdate() override { Do(); }
};
HK_ACTION(DistanceFlyV2);

class GetGravity2dScale : public Action {
    POwner target; PFloat store; bool every;
    void Do() { if (auto* rb = Body(fsm->GetOwnerDefaultTarget(target))) store.Set(rb->gravityScale); }
public:
    explicit GetGravity2dScale(const ParamReader& p) : target(p.Owner("gameObject")), store(p.Float("storeGravity")), every(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!every) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(GetGravity2dScale);

// Enemy AI Decelerate: subtracts a fixed amount per fixed step toward zero on each axis.
class Decelerate : public Action {
    POwner target; PFloat decel; Rigidbody2D* rb = nullptr;
    void Do() {
        if (!rb) return;
        const float d = decel.Value();
        auto toward = [d](float v) { return v < 0 ? std::min(0.f, v + d) : v > 0 ? std::max(0.f, v - d) : v; };
        rb->velocity = {toward(rb->velocity.x), toward(rb->velocity.y)};
    }
public:
    explicit Decelerate(const ParamReader& p) : target(p.Owner("gameObject")), decel(p.Float("deceleration")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override { rb = Body(fsm->GetOwnerDefaultTarget(target)); Do(); }
    void OnFixedUpdate() override { Do(); }
};
HK_ACTION(Decelerate);

// Quests are not tracked in the Lab (as for TestGameObjectActivator): a quest is
// neither accepted nor completed, and cannot be ended.
class CheckQuestStateV2 : public Action {
    std::string notTracked;
public:
    explicit CheckQuestStateV2(const ParamReader& p) : notTracked(p.Event("NotTrackedEvent")) {}
    void OnEnter() override { fsm->Event(notTracked); Finish(); }
};
HK_ACTION(CheckQuestStateV2);

class CanEndQuest : public Action {
    std::string cannot; PBool store;
public:
    explicit CanEndQuest(const ParamReader& p) : cannot(p.Event("CannotEndEvent")), store(p.Bool("StoreValue")) {}
    void OnEnter() override { store.Set(false); fsm->Event(cannot); Finish(); }
};
HK_ACTION(CanEndQuest);

class SetFloatValueV2 : public Action {
    PFloat var, value; bool every; PBool active;
    void Do() { if (active.IsNone() || active.Value()) var.Set(value.Value()); }
public:
    explicit SetFloatValueV2(const ParamReader& p) : var(p.Float("floatVariable")), value(p.Float("floatValue")), every(p.PlainBool("everyFrame")), active(p.Bool("activeBool")) {}
    void OnEnter() override { Do(); if (!every) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(SetFloatValueV2);

class AddHP : public Action {
    POwner target; PInt amount; PBool toMax;
public:
    explicit AddHP(const ParamReader& p) : target(p.Owner("target")), amount(p.Int("amount")), toMax(p.Bool("healToMax")) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target))
            if (auto* h = g->Get<HealthManager>()) {
                if (!toMax.IsNone() && toMax.Value()) { h->hp = h->baseHp; h->isDead = false; }  // HealToMax: initHp
                else if (!amount.IsNone()) h->hp += amount.Value();
            }
        Finish();
    }
};
HK_ACTION(AddHP);

class TranslateRandom : public Action {
    POwner target; PVec3 lo, hi; int space;
public:
    explicit TranslateRandom(const ParamReader& p) : target(p.Owner("gameObject")), lo(p.Vector3("translateMin")), hi(p.Vector3("translateMax")), space(p.PlainInt("space", 1)) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) {
            const Vec3 a = lo.Value(), b = hi.Value();
            TranslateObject(g, {W().RandomRange(a.x, b.x), W().RandomRange(a.y, b.y), W().RandomRange(a.z, b.z)}, space);
        }
        Finish();
    }
};
HK_ACTION(TranslateRandom);

class EnableFsmSelf : public Action {
    PBool setEnabled;
public:
    explicit EnableFsmSelf(const ParamReader& p) : setEnabled(p.Bool("SetEnabled")) {}
    void OnEnter() override {
        if (!setEnabled.IsNone() && fsm->component) SetComponentEnabled(fsm->component, setEnabled.Value());
        Finish();
    }
};
HK_ACTION(EnableFsmSelf);

class SetFloatToLowest : public Action {
    PFloat var, a, b; bool every;
    void Do() { var.Set(a.Value() < b.Value() ? a.Value() : b.Value()); }
public:
    explicit SetFloatToLowest(const ParamReader& p) : var(p.Float("floatVariable")), a(p.Float("value1")), b(p.Float("value2")), every(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!every) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(SetFloatToLowest);

class SendEventByNameV2 : public Action {
    PEventTarget target; PString sendEvent; PFloat delay; bool every; float left = -1;
public:
    explicit SendEventByNameV2(const ParamReader& p) : target(p.Target("eventTarget")), sendEvent(p.String("sendEvent")), delay(p.Float("delay")), every(p.PlainBool("everyFrame")) {}
    void OnEnter() override {
        left = -1;
        if (delay.Value() < .001f) { fsm->Event(target, sendEvent.Value()); if (!every) Finish(); }
        else left = delay.Value();
    }
    void OnUpdate() override {
        if (every && left < 0) { fsm->Event(target, sendEvent.Value()); return; }
        if (left >= 0 && (left -= W().deltaTime) <= 0) { left = -1; fsm->Event(target, sendEvent.Value()); if (!every) Finish(); }
    }
};
HK_ACTION(SendEventByNameV2);

class ArrayGet : public Action {
    PArray array; PInt index; PFsmVar store; bool every; std::string outOfRange;
    void Do() {
        if (array.IsNone() || store.type == VarType::Unknown) return;
        auto& arr = array.Ref().arr;
        const int i = index.Value();
        if (i >= 0 && i < int(arr.size())) store.Set(arr[size_t(i)]);
        else fsm->Event(outOfRange);
    }
public:
    explicit ArrayGet(const ParamReader& p) : array(p.Array("array")), index(p.Int("index")), store(p.FsmVarP("storeValue")), every(p.PlainBool("everyFrame")), outOfRange(p.Event("indexOutOfRange")) {}
    void OnEnter() override { Do(); if (!every) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(ArrayGet);

// Keeps the last non-zero velocity components (|v| > 0.1).
class GetVelocity2dNotZero : public Action {
    POwner target; PVec2 vector; PFloat x, y; int space; bool every;
    void Do() {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        auto* rb = Body(g);
        if (!rb) return;
        Vec2 v = rb->velocity;
        if (space == 1) { const Vec3 l = Quat(g->Rotation()).Inverse().Rotate({v.x, v.y, 0}); v = {l.x, l.y}; }
        if (v.x > .1f || (v.x < -.1f && v.y > .1f) || v.y < -.1f) vector.Set(v);
        if (v.x > .1f || v.x < -.1f) x.Set(v.x);
        if (v.y > .1f || v.y < -.1f) y.Set(v.y);
    }
public:
    explicit GetVelocity2dNotZero(const ParamReader& p) : target(p.Owner("gameObject")), vector(p.Vector2("vector")), x(p.Float("x")), y(p.Float("y")), space(p.PlainInt("space")), every(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!every) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(GetVelocity2dNotZero);

class GetPlayerDataBool : public Action {
    PString name; PBool store;
public:
    explicit GetPlayerDataBool(const ParamReader& p) : name(p.String("boolName")), store(p.Bool("storeValue")) {}
    void OnEnter() override {
        const json& v = W().playerData["pd:" + name.Value()];
        store.Set(v.is_boolean() && v.get<bool>());
        Finish();
    }
};
HK_ACTION(GetPlayerDataBool);

class Vector2Add : public Action {
    PVec2 var, add; bool every, perSecond;
    void Do() { const Vec2 a = add.IsNone() ? Vec2{} : add.Value(); const float k = perSecond ? W().deltaTime : 1.f; var.Set(var.Value() + a * k); }
public:
    explicit Vector2Add(const ParamReader& p) : var(p.Vector2("vector2Variable")), add(p.Vector2("addVector")), every(p.PlainBool("everyFrame")), perSecond(p.PlainBool("perSecond")) {}
    void OnEnter() override { Do(); if (!every) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(Vector2Add);

class GetYDistance : public Action {
    POwner self; PGo target; PFloat store; bool every, negatives;
    void Do() {
        GameObject* g = fsm->GetOwnerDefaultTarget(self);
        GameObject* t = target.Value();
        if (!g || !Alive(t)) return;
        float d = g->Position().y - t->Position().y;
        if (!negatives && d < 0) d = -d;
        store.Set(d);
    }
public:
    explicit GetYDistance(const ParamReader& p) : self(p.Owner("gameObject")), target(p.Go("target")), store(p.Float("storeResult")), every(p.PlainBool("everyFrame")), negatives(p.PlainBool("allowNegatives")) {}
    void OnEnter() override { Do(); if (!every) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(GetYDistance);

// Grand Mother Silk's finger blades: vertical bob around targetY within +-targetRange.
class SilkBossIdleBuzz : public Action {
    POwner target; PFloat targetY, targetRange, acceleration, speedMax; bool fuzz; float rangeInit = 0; bool movingDown = false;
    GameObject* g = nullptr; Rigidbody2D* rb = nullptr;
    void Do() {
        if (!g || !rb) return;
        Vec2 v = rb->velocity;
        const float y = g->Position().y, a = acceleration.Value() * W().deltaTime;
        if (y > targetY.Value() + targetRange.Value()) {
            v.y -= a;
            if (!movingDown) { if (fuzz) targetRange.Set(rangeInit * W().RandomRange(.75f, 1.25f)); movingDown = true; }
        } else if (!(y < targetY.Value() - targetRange.Value())) {
            v.y += movingDown ? -a : a;
        } else {
            v.y += a;
            if (movingDown) { if (fuzz) targetRange.Set(rangeInit * W().RandomRange(.75f, 1.25f)); movingDown = false; }
        }
        v.y = std::clamp(v.y, -speedMax.Value(), speedMax.Value());
        rb->velocity = v;
    }
public:
    explicit SilkBossIdleBuzz(const ParamReader& p) : target(p.Owner("gameObject")), targetY(p.Float("targetY")), targetRange(p.Float("targetRange")),
        acceleration(p.Float("acceleration")), speedMax(p.Float("speedMax")), fuzz(p.PlainBool("fuzzTargetRange")) {}
    void OnEnter() override {
        g = fsm->GetOwnerDefaultTarget(target);
        rb = Body(g);
        if (!g) return;
        rangeInit = targetRange.Value();
        Do();
    }
    void OnUpdate() override { Do(); }
};
HK_ACTION(SilkBossIdleBuzz);

class AnimateRotationTo : public EaseBase {
    POwner target; PFloat from, to; bool worldSpace, negativeSpace; bool finishInNextStep = false; GameObject* g = nullptr;
    void Apply(float z) { if (worldSpace) g->SetEulerAngles({0, 0, z}); else g->SetLocalEulerAngles({0, 0, z}); }
public:
    explicit AnimateRotationTo(const ParamReader& p) : EaseBase(p), target(p.Owner("gameObject")), from(p.Float("fromValue")), to(p.Float("toValue")),
        worldSpace(p.PlainBool("worldSpace")), negativeSpace(p.PlainBool("negativeSpace")) {}
    void OnEnter() override {
        EaseBase::OnEnter();
        g = fsm->GetOwnerDefaultTarget(target);
        if (!g) return;
        if (from.IsNone()) {
            float f = g->LocalEulerAngles().z;
            if (negativeSpace) while (f > 0) f -= 360;
            from.Set(f);
        }
        fromFloats = {from.Value()}; toFloats = {to.Value()}; resultFloats.assign(1, 0);
        finishInNextStep = false;
    }
    void OnUpdate() override {
        if (!g) return;
        EaseBase::OnUpdate();
        if (isRunning) Apply(resultFloats[0]);
        if (finishInNextStep) { Finish(); fsm->Event(finishEvent); }
        if (finishAction && !finishInNextStep) { Apply(!reverse.IsNone() && reverse.Value() ? from.Value() : to.Value()); finishInNextStep = true; }
    }
};
HK_ACTION(AnimateRotationTo);

// Quaternion.Lerp toward a Z rotation at LerpSpeed * dt per frame (never finishes).
class SetRotation2DLerp : public Action {
    POwner target; PFloat targetZ, speed; int space; GameObject* g = nullptr;
public:
    explicit SetRotation2DLerp(const ParamReader& p) : target(p.Owner("Target")), targetZ(p.Float("TargetRotationZ")), speed(p.Float("LerpSpeed")), space(p.PlainInt("Space", 1)) {}
    void OnEnter() override { g = fsm->GetOwnerDefaultTarget(target); if (!g) Finish(); }
    void OnUpdate() override {
        if (!Alive(g)) return;
        const Quat a = space == 0 ? g->Rotation() : g->localRotation;
        const Quat b = Quat::Euler({0, 0, targetZ.Value()});
        const float t = std::clamp(speed.Value() * W().deltaTime, 0.f, 1.f);
        const float dot = a.x * b.x + a.y * b.y + a.z * b.z + a.w * b.w, s = dot < 0 ? -1.f : 1.f;
        Quat q{a.x + (b.x * s - a.x) * t, a.y + (b.y * s - a.y) * t, a.z + (b.z * s - a.z) * t, a.w + (b.w * s - a.w) * t};
        const float len = std::sqrt(q.x * q.x + q.y * q.y + q.z * q.z + q.w * q.w);
        if (len > 1e-6f) { q.x /= len; q.y /= len; q.z /= len; q.w /= len; }
        if (space == 0) g->SetRotation(q); else g->localRotation = q;
    }
};
HK_ACTION(SetRotation2DLerp);

// Material float ramp through a curve over Duration (MaterialPropertyBlock on renderers).
class RendererFloatRamp : public Action {
    POwner target; PString prop; PFloat from, to, duration; PCurve curve; PBool children; float elapsed = 0;
    std::vector<std::vector<MaterialInst>*> mats;
    void Values(float t) {
        const float v = from.Value() + (to.Value() - from.Value()) * t;
        for (auto* list : mats) for (auto& m : *list) m.floats[prop.Value()] = v;
    }
public:
    explicit RendererFloatRamp(const ParamReader& p) : target(p.Owner("Target")), prop(p.String("PropertyName")), from(p.Float("From")), to(p.Float("To")),
        duration(p.Float("Duration")), curve(p.Curve("Curve")), children(p.Bool("UseChildren")) {}
    void OnEnter() override {
        mats.clear();
        std::function<void(GameObject*, bool)> collect = [&](GameObject* g, bool recurse) {
            if (auto* r = g->Get<MeshRendererC>()) mats.push_back(&r->materials);
            if (auto* r = g->Get<SpriteRendererC>()) mats.push_back(&r->materials);
            if (recurse) for (auto* c : g->children) collect(c, true);
        };
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) collect(g, !children.IsNone() && children.Value());
        elapsed = 0;
        Values(curve.keys.empty() ? 0.f : curve.Evaluate(0));
    }
    void OnUpdate() override {
        elapsed += W().deltaTime;
        float n = duration.Value() > 0 ? elapsed / duration.Value() : 1.f;
        const bool done = n >= 1;
        if (done) n = 1;
        Values(curve.keys.empty() ? n : curve.Evaluate(n));
        if (done) Finish();
    }
};
HK_ACTION(RendererFloatRamp);

// Animator parameters drive Mecanim transitions, which are not simulated (states play
// only through Animator.Play); the trigger has no further effect here.
SS_NOOP(SetAnimatorTrigger);

class SetRigidbody2DConstraints : public Action {
    POwner target; PBool fx, fy, fr;
public:
    explicit SetRigidbody2DConstraints(const ParamReader& p) : target(p.Owner("gameObject")), fx(p.Bool("freezePositionX")), fy(p.Bool("freezePositionY")), fr(p.Bool("freezeRotation")) {}
    void OnEnter() override {
        if (auto* rb = Body(fsm->GetOwnerDefaultTarget(target))) {
            const bool x = !fx.IsNone() && fx.Value(), y = !fy.IsNone() && fy.Value(), r = !fr.IsNone() && fr.Value();
            // The source only maps these exact combinations; anything else clears all constraints.
            int c = 0;
            if (x && !y && !r) c = 1;
            else if (!x && y && !r) c = 2;
            else if (x && y && !r) c = 3;
            else if (!x && !y && r) c = 4;
            else if (x && y && r) c = 7;
            rb->constraints = c;
        }
        Finish();
    }
};
HK_ACTION(SetRigidbody2DConstraints);

class SetSpriteColor : public Action {
    POwner target; PColor color; PFloat r, g, b, a; PBool resetOnExit; bool every; Color original; SpriteRendererC* sr = nullptr;
    void Do() {
        if (!sr) return;
        Color c = sr->color;
        if (!color.IsNone()) c = color.Value();
        if (!r.IsNone()) c.r = r.Value();
        if (!g.IsNone()) c.g = g.Value();
        if (!b.IsNone()) c.b = b.Value();
        if (!a.IsNone()) c.a = a.Value();
        sr->color = c;
    }
public:
    explicit SetSpriteColor(const ParamReader& p) : target(p.Owner("gameObject")), color(p.ColorP("color")), r(p.Float("red")), g(p.Float("green")), b(p.Float("blue")), a(p.Float("alpha")),
        resetOnExit(p.Bool("resetOnExit")), every(p.PlainBool("everyFrame")) {}
    void OnEnter() override {
        GameObject* o = fsm->GetOwnerDefaultTarget(target);
        sr = o ? o->Get<SpriteRendererC>() : nullptr;
        if (!sr) return;
        original = sr->color;
        Do();
        if (!every) Finish();
    }
    void OnUpdate() override { Do(); }
    void OnExit() override { if (sr && Alive(sr->go) && !resetOnExit.IsNone() && resetOnExit.Value()) sr->color = original; }
};
HK_ACTION(SetSpriteColor);

class RandomlyFlipYScale : public Action {
    POwner target;
public:
    explicit RandomlyFlipYScale(const ParamReader& p) : target(p.Owner("gameObject")) {}
    void OnEnter() override {
        if (W().Random01() >= .5f) { GameObject* g = fsm->GetOwnerDefaultTarget(target); if (!g) return; g->localScale.y = -g->localScale.y; }
        Finish();
    }
};
HK_ACTION(RandomlyFlipYScale);

class DistanceFlyHorizontal : public Action {
    POwner self; PGo target; PFloat distance, startY, floorDistance, yAllowance, speedMax, acceleration; PBool stayLeft, stayRight, dontAffectY;
    GameObject* g = nullptr; Rigidbody2D* rb = nullptr;
    void Do() {
        GameObject* t = target.Value();
        if (!rb || !g || !Alive(t)) return;
        const Vec3 a = g->Position(), b = t->Position();
        const float acc = acceleration.Value();
        Vec2 v = rb->velocity;
        const bool far = std::abs(a.x - b.x) > distance.Value();
        if (stayLeft.Value() && !stayRight.Value() && a.x > b.x + 1) v.x -= acc;
        else if (stayRight.Value() && !stayLeft.Value() && a.x < b.x - 1) v.x += acc;
        else if (a.x < b.x) v.x += far ? acc : -acc;
        else v.x += far ? -acc : acc;
        if (!dontAffectY.Value()) {
            if (floorDistance.Value() == 0) {
                if (a.y < startY.Value() - yAllowance.Value()) v.y += acc;
                else if (a.y > startY.Value() + yAllowance.Value()) v.y -= acc;
            } else {
                World::RayHit h;
                if (!W().Raycast({a.x, a.y}, {0, -1}, floorDistance.Value(), 1u << 8, h)) v.y -= acc;
                else v.y += acc;
            }
        }
        const float m = speedMax.Value();
        v.x = std::clamp(v.x, -m, m);
        if (!dontAffectY.Value()) v.y = std::clamp(v.y, -m, m);
        rb->velocity = v;
    }
public:
    explicit DistanceFlyHorizontal(const ParamReader& p) : self(p.Owner("gameObject")), target(p.Go("target")), distance(p.Float("distance")), startY(p.Float("startY")),
        floorDistance(p.Float("floorDistance")), yAllowance(p.Float("yDistanceAllowance")), speedMax(p.Float("speedMax")), acceleration(p.Float("acceleration")),
        stayLeft(p.Bool("stayLeft")), stayRight(p.Bool("stayRight")), dontAffectY(p.Bool("dontAffectY")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override { g = fsm->GetOwnerDefaultTarget(self); rb = Body(g); Do(); }
    void OnFixedUpdate() override { Do(); }
};
HK_ACTION(DistanceFlyHorizontal);

// No Hornet crest is equipped in the Lab (FSMUtility.CheckFsmStateAction answer: false).
class CheckIfCrestEquipped : public Action {
    std::string yes, no; PBool store;
public:
    explicit CheckIfCrestEquipped(const ParamReader& p) : yes(p.Event("trueEvent")), no(p.Event("falseEvent")), store(p.Bool("storeValue")) {}
    void OnEnter() override { store.Set(false); fsm->Event(no); Finish(); }
};
HK_ACTION(CheckIfCrestEquipped);

// Hornet's bind/needolin input is not mapped to the Nightreign player: never pressed.
class ListenForDreamNail : public Action {
    PEventTarget target; std::string notPressed; PBool active;
public:
    explicit ListenForDreamNail(const ParamReader& p) : target(p.Target("eventTarget")), notPressed(p.Event("isNotPressed")), active(p.Bool("activeBool")) {}
    void OnUpdate() override { if (active.IsNone() || active.Value()) fsm->Event(notPressed); }
};
HK_ACTION(ListenForDreamNail);

// DamageEnemies (Hornet-side enemy damage) is not simulated between enemies here.
SS_NOOP(SetDamageEnemyAmount);
// Environment (footstep/particle) region type and the journal: no fight effect.
SS_NOOP(SetEnviroRegionProperties);
SS_NOOP(RecordJournalKillV2);

}  // namespace
}  // namespace nbl::hk
