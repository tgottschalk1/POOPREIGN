// Silksong PlayMaker action ports: enemy AI, physics, audio and hero queries.
// Each port follows the decompiled Assembly-CSharp action of the same name
// (extracted/silksong/decompiled, never committed).
#include <cmath>

#include "hk/hk_action_util.hpp"
#include "hk/hk_behaviours.hpp"

namespace nbl::hk {
namespace {

// ------------------------------------------------------------------ facing
class FaceObjectV2 : public Action {
    POwner a; PGo b; PBool spriteFacesRight; bool playNew, resetFrame, everyFrame; PString newClip; float pauseBetween, pauseTimer = 0, xScale = 1;
    GameObject* ga = nullptr; Tk2dAnimator* anim = nullptr;
    void Do() {
        GameObject* gb = b.Value();
        if (!Alive(gb) || b.IsNone()) { Finish(); return; }
        Vec3 s = ga->localScale;
        bool flipped = false;
        auto flipTo = [&](float target) {
            if (s.x == target) return;
            s.x = target;
            if (anim && resetFrame) anim->PlayFromFrame(0);
            if (anim && playNew) anim->Play(newClip.Value());
            flipped = true;
        };
        if (ga->Position().x < gb->Position().x) flipTo(spriteFacesRight.Value() ? xScale : -xScale);
        else flipTo(spriteFacesRight.Value() ? -xScale : xScale);
        if (flipped) pauseTimer = pauseBetween;
        ga->localScale.x = s.x;
    }
public:
    explicit FaceObjectV2(const ParamReader& p) : a(p.Owner("objectA")), b(p.Go("objectB")), spriteFacesRight(p.Bool("spriteFacesRight")), playNew(p.PlainBool("playNewAnimation")),
        resetFrame(p.PlainBool("resetFrame", true)), everyFrame(p.PlainBool("everyFrame")), newClip(p.String("newAnimationClip")), pauseBetween(p.PlainFloat("pauseBetweenTurns", .5f)) {}
    void OnEnter() override {
        ga = fsm->GetOwnerDefaultTarget(a);
        if (!Alive(ga) || !Alive(b.Value())) { Finish(); return; }
        anim = ga->Get<Tk2dAnimator>();
        pauseTimer = 0;
        if (!anim) Finish();  // the source finishes but still faces once below
        xScale = std::abs(ga->localScale.x);
        Do();
        if (!everyFrame) Finish();
    }
    void OnUpdate() override {
        if (!ga) return;
        if (pauseTimer <= 0) Do(); else pauseTimer -= W().deltaTime;
    }
};
HK_ACTION(FaceObjectV2);

class CheckPassedTarget : public Action {
    POwner self; PGo target; PBool isActive, defaultRight, store; PFloat past; std::string passed, notPassed; bool every;
    GameObject* s = nullptr; GameObject* t = nullptr;
    bool Update() { s = fsm->GetOwnerDefaultTarget(self); t = target.Value(); return Alive(s) && Alive(t); }
    void Params(bool& positive, float& selfPos, float& targetPos) const {
        float z = std::fmod(s->EulerAngles().z, 360.f); if (z < 0) z += 360;
        if (z >= 45 && z <= 135) { positive = s->localScale.x > 0; selfPos = s->Position().y; targetPos = t->Position().y; }
        else if (z >= 135 && z <= 225) { positive = s->localScale.x < 0; selfPos = s->Position().x; targetPos = t->Position().x; }
        else if (z >= 225 && z <= 315) { positive = s->localScale.x < 0; selfPos = s->Position().y; targetPos = t->Position().y; }
        else { positive = s->localScale.x > 0; selfPos = s->Position().x; targetPos = t->Position().x; }
        if (!defaultRight.Value()) positive = !positive;
    }
    void Do() {
        if (!isActive.Value()) return;
        bool positive; float sp, tp; Params(positive, sp, tp);
        const float line = tp + past.Value() * (positive ? 1.f : -1.f);
        const bool flag = (positive && sp >= line) || (!positive && sp <= line);
        store.Set(flag);
        fsm->Event(flag ? passed : notPassed);
    }
public:
    explicit CheckPassedTarget(const ParamReader& p) : self(p.Owner("Self")), target(p.Go("Target")), isActive(p.Bool("IsActive", true)), defaultRight(p.Bool("DefaultFacingRight")),
        store(p.Bool("StoreResult")), past(p.Float("DistancePast")), passed(p.Event("PassedEvent")), notPassed(p.Event("NotPassedEvent")), every(p.PlainBool("EveryFrame")) {}
    void OnEnter() override { if (!Update()) { Finish(); return; } Do(); if (!every) Finish(); }
    void OnUpdate() override { if (Update()) Do(); }
};
HK_ACTION(CheckPassedTarget);

// ---------------------------------------------------------------- positions
template <int Axis>
class CheckAxisPosition : public Action {
    POwner target; PFloat compareTo, offset, tolerance; std::string equal, less, greater; PBool equalB, lessB, greaterB, activeB; bool every; int space;
    void Do() {
        if (!activeB.IsNone() && !activeB.Value()) return;
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        if (!g) return;
        const Vec3 at = space == 0 ? g->Position() : g->localPosition;
        const float v = Axis == 0 ? at.x : Axis == 1 ? at.y : at.z;
        const float c = compareTo.Value() + offset.Value();
        if (std::abs(v - c) <= tolerance.Value()) { fsm->Event(equal); equalB.Set(true); greaterB.Set(false); lessB.Set(false); }
        else if (v < c) { fsm->Event(less); equalB.Set(false); greaterB.Set(false); lessB.Set(true); }
        else if (v > c) { fsm->Event(greater); equalB.Set(false); greaterB.Set(true); lessB.Set(false); }
    }
public:
    explicit CheckAxisPosition(const ParamReader& p) : target(p.Owner("gameObject")), compareTo(p.Float("compareTo")), offset(p.Float("compareToOffset")), tolerance(p.Float("tolerance")),
        equal(p.Event("equal")), less(p.Event("lessThan")), greater(p.Event("greaterThan")), equalB(p.Bool("equalBool")), lessB(p.Bool("lessThanBool")), greaterB(p.Bool("greaterThanBool")),
        activeB(p.Has("activeBool") ? p.Bool("activeBool") : PBool{}), every(p.PlainBool("everyFrame")), space(p.PlainInt("space")) {
        if (!p.Has("activeBool")) activeB.none = true;
    }
    void OnEnter() override { Do(); if (!every) Finish(); }
    void OnUpdate() override { Do(); }
};
static RegisterAction regCheckX("CheckXPosition", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<CheckAxisPosition<0>>(p); });
static RegisterAction regCheckY("CheckYPosition", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<CheckAxisPosition<1>>(p); });
static RegisterAction regCheckYV2("CheckYPositionV2", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<CheckAxisPosition<1>>(p); });
static RegisterAction regCheckZ("CheckZPosition", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<CheckAxisPosition<2>>(p); });

class SetPositionToObject2D : public Action {
    POwner target; PGo other; PFloat xOffset, yOffset; bool every;
    void Do() {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        GameObject* o = other.Value();
        if (!g || other.IsNone() || !Alive(o)) return;
        Vec3 v = o->Position();
        if (!xOffset.IsNone()) v.x += xOffset.Value();
        if (!yOffset.IsNone()) v.y += yOffset.Value();
        v.z = g->Position().z;
        g->SetPosition(v);
    }
public:
    explicit SetPositionToObject2D(const ParamReader& p) : target(p.Owner("gameObject")), other(p.Go("targetObject")), xOffset(p.Float("xOffset")), yOffset(p.Float("yOffset")), every(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!every) Finish(); }
    void OnUpdate() override { if (every) Do(); }
};
HK_ACTION(SetPositionToObject2D);

class AnimatePositionTo : public EaseBase {
    POwner target; PVec3 to; bool local; bool finishInNextStep = false; GameObject* g = nullptr; Vec3 from;
    void Apply(Vec3 v) { if (local) g->localPosition = v; else g->SetPosition(v); }
public:
    explicit AnimatePositionTo(const ParamReader& p) : EaseBase(p), target(p.Owner("gameObject")), to(p.Vector3("toValue")), local(p.PlainBool("localSpace")) {}
    void OnEnter() override {
        EaseBase::OnEnter();
        g = fsm->GetOwnerDefaultTarget(target);
        if (!g) { Finish(); return; }
        from = local ? g->localPosition : g->Position();
        const Vec3 t = to.Value();
        fromFloats = {from.x, from.y, from.z};
        toFloats = {t.x, t.y, t.z};
        resultFloats.assign(3, 0);
        finishInNextStep = false;
    }
    void OnUpdate() override {
        if (!g) return;
        EaseBase::OnUpdate();
        if (isRunning) Apply({resultFloats[0], resultFloats[1], resultFloats[2]});
        if (finishInNextStep) { Finish(); fsm->Event(finishEvent); }
        if (finishAction && !finishInNextStep) {
            const bool rev = !reverse.IsNone() && reverse.Value();
            Apply(rev ? from : to.Value());
            finishInNextStep = true;
        }
    }
};
HK_ACTION(AnimatePositionTo);

class MovePosition2dV2 : public Action {
    POwner target; PGo targetPosition; PVec2 vector; PFloat x, y; int space; bool every;
    bool Do() {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        auto* rb = Body(g);
        if (!rb) return false;
        Vec3 v;
        if (!targetPosition.IsNone() && Alive(targetPosition.Value())) v = space == 0 ? targetPosition.Value()->Position() : targetPosition.Value()->localPosition;
        else if (!vector.IsNone()) v = {vector.Value().x, vector.Value().y, 0};
        else v = space == 0 ? Vec3{g->Position().x, g->Position().y, 0} : g->localPosition;
        if (!x.IsNone()) v.x = x.Value();
        if (!y.IsNone()) v.y = y.Value();
        // Rigidbody2D.MovePosition: reach the target by the next physics step.
        if (space == 0) g->SetPosition({v.x, v.y, g->Position().z});
        else g->localPosition = {v.x, v.y, g->localPosition.z};
        return true;
    }
public:
    explicit MovePosition2dV2(const ParamReader& p) : target(p.Owner("gameObject")), targetPosition(p.Go("targetPosition")), vector(p.Vector2("vector")), x(p.Float("x")), y(p.Float("y")),
        space(p.PlainInt("space")), every(p.PlainBool("everyFrame")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnFixedUpdate() override { if (!Do() || !every) Finish(); }
};
HK_ACTION(MovePosition2dV2);

// ----------------------------------------------------------------- physics
class GetVelocityAsAngle : public Action {
    POwner target; PFloat store; bool every;
    void Do() {
        if (auto* rb = Body(fsm->GetOwnerDefaultTarget(target))) {
            float a = std::atan2(rb->velocity.x, -rb->velocity.y) * 180.f / 3.14159265f - 90.f;
            if (a < 0) a += 360;
            store.Set(a);
        }
    }
public:
    explicit GetVelocityAsAngle(const ParamReader& p) : target(p.Owner("gameObject")), store(p.Float("storeAngle")), every(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!every) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(GetVelocityAsAngle);

class DecelerateXYConditional : public Action {
    POwner target; PFloat dx, dy; bool brakeOnExit; PBool condition; Rigidbody2D* rb = nullptr;
    static void Axis(float& v, float d) {
        if (v < 0) { v *= d; if (v > 0) v = 0; }
        else if (v > 0) { v *= d; if (v < 0) v = 0; }
        if (v < .001f && v > -.001f) v = 0;
    }
    void Do() {
        if (!rb || !condition.Value()) return;
        if (!dx.IsNone()) Axis(rb->velocity.x, dx.Value());
        if (!dy.IsNone()) Axis(rb->velocity.y, dy.Value());
    }
public:
    explicit DecelerateXYConditional(const ParamReader& p) : target(p.Owner("gameObject")), dx(p.Float("decelerationX")), dy(p.Float("decelerationY")), brakeOnExit(p.PlainBool("brakeOnExit")), condition(p.Bool("conditionalBool")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override { rb = Body(fsm->GetOwnerDefaultTarget(target)); Do(); }
    void OnFixedUpdate() override { Do(); }
    void OnExit() override {
        if (!brakeOnExit || !rb) return;
        if (!dx.IsNone()) rb->velocity.x = 0;
        if (!dy.IsNone()) rb->velocity.y = 0;
    }
};
HK_ACTION(DecelerateXYConditional);

class ClampVelocity2D : public Action {
    POwner target; PFloat xMin, xMax, yMin, yMax; bool every;
    void Do() {
        auto* rb = Body(fsm->GetOwnerDefaultTarget(target));
        if (!rb) return;
        Vec2& v = rb->velocity;
        if (!xMin.IsNone() && v.x < xMin.Value()) v.x = xMin.Value();
        else if (!xMax.IsNone() && v.x > xMax.Value()) v.x = xMax.Value();
        if (!yMin.IsNone() && v.y < yMin.Value()) v.y = yMin.Value();
        else if (!yMax.IsNone() && v.y > yMax.Value()) v.y = yMax.Value();
    }
public:
    explicit ClampVelocity2D(const ParamReader& p) : target(p.Owner("gameObject")), xMin(p.Float("xMin")), xMax(p.Float("xMax")), yMin(p.Float("yMin")), yMax(p.Float("yMax")), every(p.PlainBool("everyFrame")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override { Do(); if (!every) Finish(); }
    void OnFixedUpdate() override { Do(); if (!every) Finish(); }
};
HK_ACTION(ClampVelocity2D);

class RayCast2dV2 : public Action {
    POwner from; PVec2 fromPosition, direction; int space; PFloat distance; PInt minDepth, maxDepth;
    std::string hitEvent, noHitEvent; PBool storeDidHit; PGo storeHitObject; PVec2 storeHitPoint, storeHitNormal; PFloat storeHitDistance, storeDistance;
    PInt repeatInterval; std::vector<PInt> layers; PBool invertMask, ignoreTriggers; GameObject* t = nullptr; int repeat = 0;
    void Do() {
        repeat = repeatInterval.Value();
        if (distance.Value() == 0) return;
        Vec2 o = fromPosition.IsNone() ? Vec2{} : fromPosition.Value();
        if (t) { o.x += t->Position().x; o.y += t->Position().y; }
        const float d = distance.Value() > 0 ? distance.Value() : 1e6f;
        Vec2 dir = direction.IsNone() ? Vec2{} : direction.Value().Normalized();
        if (t && space == 1) {
            Vec2 raw = direction.IsNone() ? Vec2{} : direction.Value();
            // Silksong fights mirror enemies with a negative X scale and author Self-space rays
            // as "forward" (Trobbio's tornado wall ray bounces off both gates only this way), so
            // the local direction follows the mirrored axes before the rotation is applied.
            const Vec3 s = t->LossyScale();
            if (s.x < 0) raw.x = -raw.x;
            if (s.y < 0) raw.y = -raw.y;
            const Vec3 v = t->Rotation().Rotate({raw.x, raw.y, 0});
            dir = Vec2{v.x, v.y}.Normalized();
        }
        uint32_t mask = 0;
        for (auto& l : layers) mask |= 1u << (l.Value() & 31);
        if (invertMask.Value()) mask = ~mask;
        World::RayHit h;
        const bool hit = W().Raycast(o, dir, d, mask, h, !ignoreTriggers.Value());
        fsm->lastRaycastHit2D = {hit, h};
        storeDidHit.Set(hit);
        if (hit) {
            storeHitObject.Set(h.collider->go);
            storeHitPoint.Set(h.point);
            storeHitNormal.Set(h.normal);
            storeHitDistance.Set(h.fraction);
            storeDistance.Set(h.distance);
            fsm->Event(hitEvent);
        } else fsm->Event(noHitEvent);
    }
public:
    explicit RayCast2dV2(const ParamReader& p) : from(p.Owner("fromGameObject")), fromPosition(p.Vector2("fromPosition")), direction(p.Vector2("direction")), space(p.PlainInt("space", 1)),
        distance(p.Float("distance", 100)), minDepth(p.Int("minDepth")), maxDepth(p.Int("maxDepth")), hitEvent(p.Event("hitEvent")), noHitEvent(p.Event("noHitEvent")),
        storeDidHit(p.Bool("storeDidHit")), storeHitObject(p.Go("storeHitObject")), storeHitPoint(p.Vector2("storeHitPoint")), storeHitNormal(p.Vector2("storeHitNormal")),
        storeHitDistance(p.Float("storeHitDistance")), storeDistance(p.Float("storeDistance")), repeatInterval(p.Int("repeatInterval", 1)), layers(Ints(p, "layerMask")),
        invertMask(p.Bool("invertMask")), ignoreTriggers(p.Bool("ignoreTriggers")) {}
    void OnEnter() override {
        t = fsm->GetOwnerDefaultTarget(from);
        Do();
        if (repeatInterval.Value() == 0) Finish();
    }
    void OnUpdate() override { if (--repeat == 0) Do(); }
};
HK_ACTION(RayCast2dV2);

class CheckIsCharacterGrounded : public Action {
    POwner target; PInt rays; PFloat groundDistance, skinWidth, skinHeight; PBool store; std::string grounded, notGrounded; bool every;
    Collider2D* col = nullptr; Rigidbody2D* rb = nullptr; bool isHero = false;
    bool IsGrounded() {
        if (isHero) return W().HeroCState("onGround");
        if (!col || !col->enabled) return false;
        const float sw = skinWidth.Value(), sh = skinHeight.Value();
        const float length = (rb ? std::max(groundDistance.Value(), -rb->velocity.y * W().DeltaTime()) : groundDistance.Value()) + sh;
        const Bounds2 b = col->WorldBounds();
        const float a = b.min.x + sw, c = b.max.x - sw, y = b.min.y + sh;
        const int n = rays.Value();
        for (int i = 0; i < n; i++) {
            const float fx = n > 1 ? float(i) / float(n - 1) : 0.f;
            World::RayHit h;
            if (W().Raycast({a + (c - a) * fx, y}, {0, -1}, length, 1u << 8, h, false)) return true;
        }
        return false;
    }
    void Do() {
        if (rb && rb->velocity.y > .01f) { store.Set(false); fsm->Event(notGrounded); return; }
        const bool g = IsGrounded();
        store.Set(g);
        fsm->Event(g ? grounded : notGrounded);
    }
public:
    explicit CheckIsCharacterGrounded(const ParamReader& p) : target(p.Owner("Target")), rays(p.Int("RayCount", 3)), groundDistance(p.Float("GroundDistance")), skinWidth(p.Float("SkinWidth")),
        skinHeight(p.Float("SkinHeight")), store(p.Bool("StoreResult")), grounded(p.Event("GroundedEvent")), notGrounded(p.Event("NotGroundedEvent")), every(p.PlainBool("EveryFrame")) {}
    void OnEnter() override {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        if (!g) return;
        col = g->Get<Collider2D>();
        rb = g->Get<Rigidbody2D>();
        if (!rb && col) rb = col->AttachedRigidbody();
        isHero = g == W().hero;
        Do();
        if (!every) Finish();
    }
    void OnUpdate() override { Do(); }
};
HK_ACTION(CheckIsCharacterGrounded);

// ------------------------------------------------------------ state helpers
class WaitBool : public Action {
    PBool test; PFloat time; std::string finishEvent; float timer = 0;
public:
    explicit WaitBool(const ParamReader& p) : test(p.Bool("boolTest")), time(p.Float("time", 1)), finishEvent(p.Event("finishEvent")) {}
    void OnEnter() override {
        if (!test.Value()) Finish();
        if (time.Value() <= 0 && test.Value()) { fsm->Event(finishEvent); Finish(); }
        else timer = 0;
    }
    void OnUpdate() override {
        timer += W().deltaTime;
        if (timer >= time.Value()) { if (!finishEvent.empty()) fsm->Event(finishEvent); Finish(); }
    }
};
HK_ACTION(WaitBool);

class SetBoolValueAtTime : public Action {
    PBool var, value; PFloat time; bool oppositeOnEntry; float timer = 0;
    void Set() { var.Set(value.Value()); Finish(); }
public:
    explicit SetBoolValueAtTime(const ParamReader& p) : var(p.Bool("BoolVariable")), value(p.Bool("BoolValue")), time(p.Float("Time")), oppositeOnEntry(p.PlainBool("SetOppositeOnStateEntry")) {}
    void OnEnter() override { timer = 0; if (oppositeOnEntry) var.Set(!value.Value()); if (time.Value() <= 0) Set(); }
    void OnUpdate() override { if (timer >= time.Value()) Set(); else timer += W().deltaTime; }
};
HK_ACTION(SetBoolValueAtTime);

class ConvertBoolToFloat : public Action {
    PBool b; PFloat f, falseV, trueV; bool every;
    void Do() { if (b.Value() && !trueV.IsNone()) f.Set(trueV.Value()); if (!b.Value() && !falseV.IsNone()) f.Set(falseV.Value()); }
public:
    explicit ConvertBoolToFloat(const ParamReader& p) : b(p.Bool("boolVariable")), f(p.Float("floatVariable")), falseV(p.Float("falseValue")), trueV(p.Float("trueValue", 1)), every(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!every) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(ConvertBoolToFloat);

class ConvertBoolToString : public Action {
    PBool b; PString s, falseS, trueS; bool every;
    void Do() { s.Set(b.Value() ? trueS.Value() : falseS.Value()); }
public:
    explicit ConvertBoolToString(const ParamReader& p) : b(p.Bool("boolVariable")), s(p.String("stringVariable")), falseS(p.String("falseString")), trueS(p.String("trueString")), every(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!every) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(ConvertBoolToString);

class BoolTestV2 : public Action {
    PBool var, expected; std::string yes, no; bool every;
    void Do() { fsm->Event(var.Value() == expected.Value() ? yes : no); }
public:
    explicit BoolTestV2(const ParamReader& p) : var(p.Bool("BoolVariable")), expected(p.Bool("ExpectedValue")), yes(p.Event("IsExpected")), no(p.Event("IsNotExpected")), every(p.PlainBool("EveryFrame")) {}
    void OnEnter() override { Do(); if (!every) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(BoolTestV2);

class SendRandomEventV4 : public Action {
    std::vector<std::string> events; std::vector<PFloat> weights; std::vector<PInt> eventMax, missedMax; PBool activeBool;
    std::vector<int> tracking, missed; bool setup = false;
public:
    explicit SendRandomEventV4(const ParamReader& p) : events(Events(p, "events")), weights(Floats(p, "weights")), eventMax(Ints(p, "eventMax")), missedMax(Ints(p, "missedMax")), activeBool(p.Bool("activeBool")) {
        if (!p.Has("activeBool")) activeBool.none = true;
    }
    void OnEnter() override {
        if (activeBool.IsNone() || activeBool.Value()) {
            if (!setup) { tracking.assign(eventMax.size(), 0); missed.assign(missedMax.size(), 0); setup = true; }
            bool done = false; int loops = 0;
            while (!done) {
                const int i = RandomWeightedIndex(W(), weights);
                if (i != -1) {
                    bool forced = false; int forcedIndex = 0;
                    for (size_t k = 0; k < missed.size(); k++) if (missed[k] >= missedMax[k].Value()) { forced = true; forcedIndex = int(k); }
                    if (forced) {
                        done = true;
                        for (size_t k = 0; k < tracking.size(); k++) { tracking[k] = 0; if (k < missed.size()) missed[k]++; }
                        if (forcedIndex < int(missed.size())) missed[forcedIndex] = 0;
                        if (forcedIndex < int(tracking.size())) tracking[forcedIndex] = 1;
                        loops = 0;
                        if (forcedIndex < int(events.size())) fsm->Event(events[forcedIndex]);
                    } else if (i < int(tracking.size()) && tracking[i] < eventMax[i].Value()) {
                        const int value = ++tracking[i];
                        for (size_t k = 0; k < tracking.size(); k++) { tracking[k] = 0; if (k < missed.size()) missed[k]++; }
                        tracking[i] = value;
                        if (i < int(missed.size())) missed[i] = 0;
                        done = true;
                        loops = 0;
                        fsm->Event(events[i]);
                    }
                }
                if (++loops > 100) { if (!events.empty()) fsm->Event(events[0]); done = true; Finish(); }
            }
        }
        Finish();
    }
};
HK_ACTION(SendRandomEventV4);

class SendEventByNameUpwards : public Action {
    POwner target; PString eventName;
    void Up(GameObject* g) {
        SendEventToGameObjectFsms(g, eventName.Value());
        if (g->parent) Up(g->parent);
        if (auto* f = dynamic_cast<GenericBehaviour*>(g->GetByName("Rb2dFollowWithVelocity")))
            if (GameObject* t = W().Resolve(JRefNull(f->data, "target"), g)) Up(t);
    }
public:
    explicit SendEventByNameUpwards(const ParamReader& p) : target(p.Owner("Target")), eventName(p.String("EventName")) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target); Alive(g) && !eventName.Value().empty()) Up(g);
        Finish();
    }
};
HK_ACTION(SendEventByNameUpwards);

class ActivateAllChildrenV2 : public Action {
    PGo target; bool activate, reverseOnExit;
    void Set(bool v) { if (GameObject* g = target.Value()) { auto kids = g->children; for (auto* c : kids) c->SetActive(v); } }
public:
    explicit ActivateAllChildrenV2(const ParamReader& p) : target(p.Go("gameObject")), activate(p.PlainBool("activate", true)), reverseOnExit(p.PlainBool("reverseOnExit")) {}
    void OnEnter() override { Set(activate); Finish(); }
    void OnExit() override { if (reverseOnExit) Set(!activate); Finish(); }
};
HK_ACTION(ActivateAllChildrenV2);

class Tk2dPlayAnimationWait : public Action {
    POwner target; PString clip; std::string complete; Tk2dAnimator* anim = nullptr;
public:
    explicit Tk2dPlayAnimationWait(const ParamReader& p) : target(p.Owner("Target")), clip(p.String("ClipName")), complete(p.Event("AnimationCompleteEvent")) {}
    void OnEnter() override {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        anim = g ? g->Get<Tk2dAnimator>() : nullptr;
        if (!anim) { if (g && g == W().hero) fsm->Event(complete); Finish(); return; }  // hero stand-in: no Hornet clips
        anim->Play(clip.Value());
        anim->PlayFromFrame(0);
        const std::string name = clip.Value();
        anim->completed = [this, name](Tk2dAnimator*, const Clip* c) {
            if (c && c->name == name) { fsm->Event(complete); Finish(); }
        };
    }
    void OnExit() override { if (anim) anim->completed = nullptr; }
};
HK_ACTION(Tk2dPlayAnimationWait);

class GetCurrentTk2dClipName : public Action {
    POwner target; PString store;
public:
    explicit GetCurrentTk2dClipName(const ParamReader& p) : target(p.Owner("gameObject")), store(p.String("storeName")) {}
    void OnEnter() override {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        if (auto* a = g ? g->Get<Tk2dAnimator>() : nullptr) {
            if (a->currentClip) store.Set(a->currentClip->name);
            else if (const Clip* d = a->DefaultClip()) store.Set(d->name);
        }
        Finish();
    }
};
HK_ACTION(GetCurrentTk2dClipName);

// ----------------------------------------------------------- health manager
class PreventInvincibleEffect : public Action {
    POwner target; PBool prevent;
public:
    explicit PreventInvincibleEffect(const ParamReader& p) : target(p.Owner("target")), prevent(p.Bool("preventEffect")) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) if (auto* h = g->Get<HealthManager>()) h->preventInvincibleEffect = prevent.Value();
        Finish();
    }
};
HK_ACTION(PreventInvincibleEffect);

class DirectionalInvincibility : public Action {
    POwner target; PInt positive, negative; GameObject* g = nullptr; HealthManager* h = nullptr; bool shieldingPositive = false;
public:
    explicit DirectionalInvincibility(const ParamReader& p) : target(p.Owner("target")), positive(p.Int("xPositiveDirection")), negative(p.Int("xNegativeDirection")) {}
    void OnEnter() override {
        g = fsm->GetOwnerDefaultTarget(target);
        h = g ? g->Get<HealthManager>() : nullptr;
        if (!h) return;
        h->isInvincible = true;
        shieldingPositive = g->localScale.x > 0;
        h->invincibleFromDirection = shieldingPositive ? positive.Value() : negative.Value();
    }
    void OnUpdate() override {
        if (!h) return;
        const float x = g->localScale.x;
        if (x > 0 && !shieldingPositive) { h->invincibleFromDirection = positive.Value(); shieldingPositive = true; }
        else if (x < 0 && shieldingPositive) { h->invincibleFromDirection = negative.Value(); shieldingPositive = false; }
    }
    void OnExit() override { if (h) { h->invincibleFromDirection = 0; h->isInvincible = false; } }
};
HK_ACTION(DirectionalInvincibility);

class CompareHP : public Action {
    PGo enemy; PInt value; std::string equal, less, greater; bool every; HealthManager* h = nullptr; int hp = 0;
    void Do() {
        if (h) hp = h->hp;
        if (hp == value.Value()) fsm->Event(equal);
        else if (hp < value.Value()) fsm->Event(less);
        else fsm->Event(greater);
    }
public:
    explicit CompareHP(const ParamReader& p) : enemy(p.Go("enemy")), value(p.Int("integer2")), equal(p.Event("equal")), less(p.Event("lessThan")), greater(p.Event("greaterThan")), every(p.PlainBool("everyFrame")) {}
    void OnEnter() override { h = enemy.Value() ? enemy.Value()->Get<HealthManager>() : nullptr; Do(); if (!every) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(CompareHP);

// ------------------------------------------------------------------- hero
class DamageHeroDirectly : public Action {
    POwner damager; PInt amount; bool spike, sink;
public:
    explicit DamageHeroDirectly(const ParamReader& p) : damager(p.Owner("damager")), amount(p.Int("damageAmount")), spike(p.PlainBool("spikeHazard")), sink(p.PlainBool("sinkHazard")) {}
    void OnEnter() override {
        // HazardType: ENEMY=1, SPIKES=2, SINK (no Knight equivalent) uses the respawning pit rule.
        if (GameObject* g = fsm->GetOwnerDefaultTarget(damager)) W().DamageHeroDirect(g, amount.Value(), spike ? 2 : sink ? 5 : 1);
        Finish();
    }
};
HK_ACTION(DamageHeroDirectly);

class CanHeroTakeDamage : public Action {
    PEventTarget target; std::string can, cannot;
public:
    explicit CanHeroTakeDamage(const ParamReader& p) : target(p.Target("eventTarget")), can(p.Event("canTakeDmgEvent")), cannot(p.Event("cannotTakeDmgEvent")) {}
    void OnEnter() override { fsm->Event(target, W().HeroCanTakeDamage() ? can : cannot); Finish(); }
};
HK_ACTION(CanHeroTakeDamage);

class GetHeroCState : public Action {
    PString name; PBool store; bool every;
    void Do() { if (!name.IsNone() && !store.IsNone()) store.Set(W().HeroCState(name.Value())); }
public:
    explicit GetHeroCState(const ParamReader& p) : name(p.String("VariableName")), store(p.Bool("StoreValue")), every(p.PlainBool("EveryFrame")) {}
    void OnEnter() override { Do(); if (!every) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(GetHeroCState);

// HeroController methods control Hornet's own input/animation. The hero here is
// the Nightreign player, so control hand-offs are inert and queries report the
// neutral answer (not parrying, not hurt, cooldowns ready).
class HeroControllerMethods : public Action {
    int method; PFsmVar store;
public:
    explicit HeroControllerMethods(const ParamReader& p) : method(p.Enum("method").Value()), store(p.FsmVarP("storeValue")) {}
    void OnEnter() override {
        enum { ShouldHardLand = 4, DashCooldownReady = 12, CouldJumpCancel = 14, IsParryInvulnerable = 28, IsParryingActive = 30, IsHurt = 33, ThrowToolCooldownReady = 34, CanTryHarpoonDash = 35 };
        if (store.var) {
            Value v = store.Get();
            v.type = VarType::Bool;
            v.b = method == DashCooldownReady || method == ThrowToolCooldownReady;
            if (method == IsHurt || method == IsParryingActive || method == IsParryInvulnerable) v.b = W().HeroCState(method == IsHurt ? "hazardDeath" : "parrying");
            store.Set(v);
        }
        Finish();
    }
};
HK_ACTION(HeroControllerMethods);

// ------------------------------------------------------------------- audio
class AudioPlayRandomVoiceFromTable : public Action {
    POwner target; PObj table; PFloat pitchOffset; bool stopPrevious, force;
public:
    explicit AudioPlayRandomVoiceFromTable(const ParamReader& p) : target(p.Owner("gameObject")), table(p.Obj("audioClipTable")), pitchOffset(p.Float("pitchOffset")),
        stopPrevious(p.PlainBool("stopPreviousSound")), force(p.PlainBool("forcePlay")) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target))
            if (auto* a = g->Get<AudioSourceC>()) {
                if (stopPrevious) a->Stop();
                W().PlayClipTable(table.Value(), g->Position(), pitchOffset.Value(), force);
            }
        Finish();
    }
};
HK_ACTION(AudioPlayRandomVoiceFromTable);
static RegisterAction regVoiceV2("AudioPlayRandomVoiceFromTableV2", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<AudioPlayRandomVoiceFromTable>(p); });

// Bool variant: plays and finishes only while activeBool is true (otherwise it stays active).
class AudioPlayRandomVoiceFromTableBool : public Action {
    POwner target; PObj table; PFloat pitchOffset; bool stopPrevious, force; PBool active;
public:
    explicit AudioPlayRandomVoiceFromTableBool(const ParamReader& p) : target(p.Owner("gameObject")), table(p.Obj("audioClipTable")), pitchOffset(p.Float("pitchOffset")),
        stopPrevious(p.PlainBool("stopPreviousSound")), force(p.PlainBool("forcePlay")), active(p.Bool("activeBool")) {}
    void OnEnter() override {
        if (!active.Value()) return;
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target))
            if (auto* a = g->Get<AudioSourceC>()) {
                if (stopPrevious) a->Stop();
                W().PlayClipTable(table.Value(), g->Position(), pitchOffset.Value(), force);
            }
        Finish();
    }
};
HK_ACTION(AudioPlayRandomVoiceFromTableBool);

class PlayRandomAudioClipTable : public Action {
    PObj table; POwner spawnPoint; PVec3 spawnPosition;
public:
    explicit PlayRandomAudioClipTable(const ParamReader& p) : table(p.Obj("Table")), spawnPoint(p.Owner("SpawnPoint")), spawnPosition(p.Vector3("SpawnPosition")) {}
    void OnEnter() override {
        Vec3 at = spawnPosition.Value();
        if (GameObject* g = fsm->GetOwnerDefaultTarget(spawnPoint)) at = at + g->Position();
        W().PlayClipTable(table.Value(), at);
        Finish();
    }
};
HK_ACTION(PlayRandomAudioClipTable);
static RegisterAction regClipTableV2("PlayRandomAudioClipTableV2", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<PlayRandomAudioClipTable>(p); });
static RegisterAction regClipTableV3("PlayRandomAudioClipTableV3", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<PlayRandomAudioClipTable>(p); });

class PlayAudioEventRandom : public Action {
    PArray clips; PFloat pitchMin, pitchMax, volume; POwner spawnPoint; PVec3 spawnPosition;
public:
    explicit PlayAudioEventRandom(const ParamReader& p) : clips(p.Array("audioClips")), pitchMin(p.Float("pitchMin", 1)), pitchMax(p.Float("pitchMax", 1)), volume(p.Float("volume", 1)),
        spawnPoint(p.Owner("spawnPoint")), spawnPosition(p.Vector3("spawnPosition")) {}
    void OnEnter() override {
        Vec3 at = spawnPosition.Value();
        if (GameObject* g = fsm->GetOwnerDefaultTarget(spawnPoint)) at = at + g->Position();
        auto& arr = clips.Ref().arr;
        if (!arr.empty()) {
            const auto& clip = arr[size_t(W().RandomRange(0, int(arr.size())))].s;
            if (!clip.empty()) W().host->PlayOneShot(clip, volume.Value(), W().RandomRange(pitchMin.Value(), pitchMax.Value()), at);
        }
        Finish();
    }
};
HK_ACTION(PlayAudioEventRandom);

class AudioStopV2 : public Action {
    POwner target; PFloat fadeTime; bool cancelOnEarlyExit; AudioSourceC* a = nullptr; float volume = 1, left = 0, total = 0; bool stopped = false;
public:
    explicit AudioStopV2(const ParamReader& p) : target(p.Owner("gameObject")), fadeTime(p.Float("fadeTime")), cancelOnEarlyExit(p.PlainBool("cancelOnEarlyExit")) {}
    void OnEnter() override {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        a = g ? g->Get<AudioSourceC>() : nullptr;
        left = 0;
        if (a) {
            volume = a->volume;
            stopped = false;
            if (fadeTime.Value() < .01f || !a->IsPlaying()) { stopped = true; a->Stop(); }
            else { left = total = fadeTime.Value(); }
        }
        Finish();
    }
    // The source fade is a coroutine owned by the FSM; it outlives Finish() but not the state.
    void OnUpdate() override {}
    void OnExit() override {
        if (left > 0 && !cancelOnEarlyExit && a && !stopped) { stopped = true; a->Stop(); a->volume = volume; }
    }
};
HK_ACTION(AudioStopV2);

// ------------------------------------------------------------------ camera
class DoCameraShake : public Action {
    POwner visible; PObj profile; bool cancelOnExit; PFloat delay; float left = 0; bool shook = false;
    void Shake() {
        if (shook) return;
        if (const json* p = W().Asset(profile.Value())) {
            const auto it = W().data["assets"].find(profile.Value());
            const std::string name = it != W().data["assets"].end() ? it->value("name", std::string("shake")) : std::string("shake");
            W().host->CameraShake(name, p->value("magnitude", 1.f), p->value("duration", .3f));
        }
        shook = true;
        Finish();
    }
public:
    explicit DoCameraShake(const ParamReader& p) : visible(p.Owner("VisibleRenderer")), profile(p.Obj("Profile")), cancelOnExit(p.PlainBool("cancelOnExit")), delay(p.Float("Delay")) {}
    void OnEnter() override {
        shook = false;
        if (delay.Value() <= 0) Shake(); else left = delay.Value();
    }
    void OnUpdate() override { if (left > 0 && (left -= W().deltaTime) <= 0) Shake(); }
};
HK_ACTION(DoCameraShake);
static RegisterAction regShakeV4("DoCameraShakeV4", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<DoCameraShake>(p); });
static RegisterAction regShakeV2("DoCameraShakeV2", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<DoCameraShake>(p); });

// Never finishes; shakes after Delay, then every RepeatDelay.
class DoCameraShakeRepeating : public Action {
    PObj profile; PFloat delay, repeat; float delayLeft = 0, repeatLeft = 0;
    void Shake() {
        if (const json* p = W().Asset(profile.Value())) W().host->CameraShake("repeating", p->value("magnitude", 1.f), p->value("duration", .3f));
        repeatLeft = repeat.Value();
    }
public:
    explicit DoCameraShakeRepeating(const ParamReader& p) : profile(p.Obj("Profile")), delay(p.Float("Delay")), repeat(p.Float("RepeatDelay")) {}
    void OnEnter() override { repeatLeft = 0; if (delay.Value() <= 0) Shake(); else delayLeft = delay.Value(); }
    void OnUpdate() override {
        if (delayLeft > 0 && (delayLeft -= W().deltaTime) <= 0) Shake();
        if (repeatLeft > 0 && (repeatLeft -= W().deltaTime) <= 0) Shake();
    }
};
HK_ACTION(DoCameraShakeRepeating);

class CancelCameraShake : public Action {
public:
    explicit CancelCameraShake(const ParamReader&) {}
    void OnEnter() override { Finish(); }
};
HK_ACTION(CancelCameraShake);

// Roar: the emitter's visual burst and Hornet's roar-stun live on the camera
// and hero rigs, which this runtime does not carry. The boss-side timing
// (delay before the action finishes) is kept.
class StartRoarEmitter : public Action {
    PFloat delay; float timer = 0; bool roared = false;
public:
    explicit StartRoarEmitter(const ParamReader& p) : delay(p.Float("delay")) {}
    void OnEnter() override { timer = 0; roared = false; if (delay.Value() < .001f) { roared = true; Finish(); } }
    void OnUpdate() override { if (!roared && (timer += W().deltaTime) >= delay.Value()) { roared = true; Finish(); } }
};
HK_ACTION(StartRoarEmitter);
class StopRoarEmitter : public Action {
public:
    explicit StopRoarEmitter(const ParamReader&) {}
    void OnEnter() override { Finish(); }
};
HK_ACTION(StopRoarEmitter);

}  // namespace
}  // namespace nbl::hk
