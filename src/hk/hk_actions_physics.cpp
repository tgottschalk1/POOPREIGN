// Rigidbody2D, collider and physics-callback actions.
#include "hk/hk_action_util.hpp"

namespace nbl::hk {
namespace {

Vec2 ClampMagnitude(Vec2 v, float max) {
    const float l = v.Length();
    return l > max && l > 0 ? v * (max / l) : v;
}

// ---------------------------------------------------------------- velocity
class SetVelocity2d : public Action {
    POwner target; PVec2 vector; PFloat x, y; bool everyFrame;
    void Do() {
        Rigidbody2D* rb = Body(fsm->GetOwnerDefaultTarget(target));
        if (!rb) return;
        Vec2 v = !vector.IsNone() ? vector.Value() : rb->velocity;
        if (!x.IsNone()) v.x = x.Value();
        if (!y.IsNone()) v.y = y.Value();
        rb->velocity = v;
    }
public:
    explicit SetVelocity2d(const ParamReader& p) : target(p.Owner("gameObject")), vector(p.Vector2("vector")), x(p.Float("x")), y(p.Float("y")), everyFrame(p.PlainBool("everyFrame")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnFixedUpdate() override { Do(); if (!everyFrame) Finish(); }
};
HK_ACTION(SetVelocity2d);

class SetVelocity : public Action {  // 3D Rigidbody variant: mapped onto Rigidbody2D
    POwner target; PVec3 vector; PFloat x, y, z; bool everyFrame;
    void Do() {
        Rigidbody2D* rb = Body(fsm->GetOwnerDefaultTarget(target));
        if (!rb) return;
        Vec3 v = !vector.IsNone() ? vector.Value() : Vec3{rb->velocity.x, rb->velocity.y, 0};
        if (!x.IsNone()) v.x = x.Value();
        if (!y.IsNone()) v.y = y.Value();
        rb->velocity = {v.x, v.y};
    }
public:
    explicit SetVelocity(const ParamReader& p) : target(p.Owner("gameObject")), vector(p.Vector3("vector")), x(p.Float("x")), y(p.Float("y")), z(p.Float("z")), everyFrame(p.PlainBool("everyFrame")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnFixedUpdate() override { Do(); if (!everyFrame) Finish(); }
};
HK_ACTION(SetVelocity);

class GetVelocity2d : public Action {
    POwner target; PVec2 vector; PFloat x, y; int space; bool everyFrame;
    void Do() {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        Rigidbody2D* rb = Body(g);
        if (!rb) return;
        Vec2 v = rb->velocity;
        if (space == 1) { const Vec3 l = g->Rotation().Inverse().Rotate({v.x, v.y, 0}); v = {l.x, l.y}; }
        vector.Set(v); x.Set(v.x); y.Set(v.y);
    }
public:
    explicit GetVelocity2d(const ParamReader& p) : target(p.Owner("gameObject")), vector(p.Vector2("vector")), x(p.Float("x")), y(p.Float("y")), space(p.PlainInt("space")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(GetVelocity2d);

class GetVelocity : public Action {
    POwner target; PVec3 vector; PFloat x, y, z; bool everyFrame;
    void Do() {
        Rigidbody2D* rb = Body(fsm->GetOwnerDefaultTarget(target));
        if (!rb) return;
        vector.Set({rb->velocity.x, rb->velocity.y, 0}); x.Set(rb->velocity.x); y.Set(rb->velocity.y); z.Set(0);
    }
public:
    explicit GetVelocity(const ParamReader& p) : target(p.Owner("gameObject")), vector(p.Vector3("vector")), x(p.Float("x")), y(p.Float("y")), z(p.Float("z")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(GetVelocity);

class GetSpeed2d : public Action {
    POwner target; PFloat store; bool everyFrame;
    void Do() { if (Rigidbody2D* rb = Body(fsm->GetOwnerDefaultTarget(target)); rb && !store.IsNone()) store.Set(rb->velocity.Length()); }
public:
    explicit GetSpeed2d(const ParamReader& p) : target(p.Owner("gameObject")), store(p.Float("storeResult")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(GetSpeed2d);
static RegisterAction regGetSpeed("GetSpeed", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<GetSpeed2d>(p); });

class SetGravity2dScale : public Action {
    POwner target; PFloat scale;
public:
    explicit SetGravity2dScale(const ParamReader& p) : target(p.Owner("gameObject")), scale(p.Float("gravityScale")) {}
    void OnEnter() override { if (Rigidbody2D* rb = Body(fsm->GetOwnerDefaultTarget(target))) rb->gravityScale = scale.Value(); Finish(); }
};
HK_ACTION(SetGravity2dScale);

class SetIsKinematic2d : public Action {
    POwner target; PBool kinematic;
public:
    explicit SetIsKinematic2d(const ParamReader& p) : target(p.Owner("gameObject")), kinematic(p.Bool("isKinematic")) {}
    void OnEnter() override { if (Rigidbody2D* rb = Body(fsm->GetOwnerDefaultTarget(target))) rb->SetKinematic(kinematic.Value()); Finish(); }
};
HK_ACTION(SetIsKinematic2d);

class DecelerateV2 : public Action {
    POwner target; PFloat decel; Rigidbody2D* rb = nullptr;
    void Do() {
        if (!rb) return;
        Vec2 v = rb->velocity;
        const float d = decel.Value();
        auto damp = [&](float& c) {
            if (c < 0) { c *= d; if (c > 0) c = 0; }
            else if (c > 0) { c *= d; if (c < 0) c = 0; }
        };
        damp(v.x); damp(v.y);
        rb->velocity = v;
    }
public:
    explicit DecelerateV2(const ParamReader& p) : target(p.Owner("gameObject")), decel(p.Float("deceleration")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override { rb = Body(fsm->GetOwnerDefaultTarget(target)); Do(); }
    void OnFixedUpdate() override { Do(); }
};
HK_ACTION(DecelerateV2);

class DecelerateXY : public Action {
    POwner target; PFloat dx, dy; Rigidbody2D* rb = nullptr;
    void Do() {
        if (!rb) return;
        Vec2 v = rb->velocity;
        auto damp = [&](float& c, float d) {
            if (c < 0) { c *= d; if (c > 0) c = 0; }
            else if (c > 0) { c *= d; if (c < 0) c = 0; }
            if (c < .001f && c > -.001f) c = 0;
        };
        if (!dx.IsNone()) damp(v.x, dx.Value());
        if (!dy.IsNone()) damp(v.y, dy.Value());
        rb->velocity = v;
    }
public:
    explicit DecelerateXY(const ParamReader& p) : target(p.Owner("gameObject")), dx(p.Float("decelerationX")), dy(p.Float("decelerationY")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override { rb = Body(fsm->GetOwnerDefaultTarget(target)); Do(); }
    void OnFixedUpdate() override { Do(); }
};
HK_ACTION(DecelerateXY);

class AccelerateVelocity : public Action {
    POwner target; PFloat ax, ay, mx, my; Rigidbody2D* rb = nullptr;
public:
    explicit AccelerateVelocity(const ParamReader& p) : target(p.Owner("gameObject")), ax(p.Float("xAccel")), ay(p.Float("yAccel")), mx(p.Float("xMaxSpeed")), my(p.Float("yMaxSpeed")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override { rb = Body(fsm->GetOwnerDefaultTarget(target)); }
    void OnFixedUpdate() override {
        if (!rb) return;
        Vec2 v = rb->velocity;
        if (!ax.IsNone()) v.x = std::clamp(v.x + ax.Value(), -mx.Value(), mx.Value());
        if (!ay.IsNone()) v.y = std::clamp(v.y + ay.Value(), -my.Value(), my.Value());
        rb->velocity = v;
    }
};
HK_ACTION(AccelerateVelocity);

class SetVelocityAsAngle : public Action {
    POwner target; PFloat angle, speed; bool everyFrame; Rigidbody2D* rb = nullptr;
    void Do() {
        if (!rb) return;
        const float a = angle.Value() * kDeg2Rad;
        rb->velocity = {speed.Value() * std::cos(a), speed.Value() * std::sin(a)};
    }
public:
    explicit SetVelocityAsAngle(const ParamReader& p) : target(p.Owner("gameObject")), angle(p.Float("angle")), speed(p.Float("speed")), everyFrame(p.PlainBool("everyFrame")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override { rb = Body(fsm->GetOwnerDefaultTarget(target)); Do(); if (!everyFrame) Finish(); }
    void OnFixedUpdate() override { Do(); if (!everyFrame) Finish(); }
};
HK_ACTION(SetVelocityAsAngle);

class FaceAngle : public Action {
    POwner target; PFloat offset; PBool worldSpace; bool everyFrame; Rigidbody2D* rb = nullptr; GameObject* g = nullptr;
    void Do() {
        if (!rb || !g) return;
        const float z = std::atan2(rb->velocity.y, rb->velocity.x) * kRad2Deg + offset.Value();
        if (worldSpace.Value()) g->SetEulerAngles({0, 0, z}); else g->SetLocalEulerAngles({0, 0, z});
    }
public:
    explicit FaceAngle(const ParamReader& p) : target(p.Owner("gameObject")), offset(p.Float("angleOffset")), worldSpace(p.Bool("worldSpace")), everyFrame(p.PlainBool("everyFrame")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override { g = fsm->GetOwnerDefaultTarget(target); rb = Body(g); Do(); if (!everyFrame) Finish(); }
    void OnFixedUpdate() override { Do(); }
};
HK_ACTION(FaceAngle);
static RegisterAction regFaceAngleV2("FaceAngleV2", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<FaceAngle>(p); });

class FaceDirection : public Action {
    POwner target; PBool spriteFacesRight; bool playNew; PString newClip; bool everyFrame, pauseBetweenTurns; PFloat pauseTime;
    GameObject* g = nullptr; Rigidbody2D* rb = nullptr; Tk2dAnimator* anim = nullptr; float xScale = 1, pauseTimer = 0;
    void Do() {
        if (!rb) return;
        Vec3 s = g->localScale;
        const float x = rb->velocity.x;
        if (pauseTimer <= 0 || !pauseBetweenTurns) {
            const float want = (x > 0) == spriteFacesRight.Value() ? xScale : -xScale;
            if (s.x != want) {
                pauseTimer = pauseTime.Value();
                s.x = want;
                if (playNew && anim) { anim->Play(newClip.Value()); anim->PlayFromFrame(0); }
            }
        } else pauseTimer -= W().deltaTime;
        g->localScale.x = s.x;
    }
public:
    explicit FaceDirection(const ParamReader& p) : target(p.Owner("gameObject")), spriteFacesRight(p.Bool("spriteFacesRight")), playNew(p.PlainBool("playNewAnimation")), newClip(p.String("newAnimationClip")),
        everyFrame(p.PlainBool("everyFrame")), pauseBetweenTurns(p.PlainBool("pauseBetweenTurns")), pauseTime(p.Float("pauseTime")) {}
    void OnEnter() override {
        g = fsm->GetOwnerDefaultTarget(target);
        rb = Body(g);
        if (!g) { Finish(); return; }
        anim = g->Get<Tk2dAnimator>();
        xScale = std::abs(g->localScale.x);
        Do();
        if (!everyFrame) Finish();
    }
    void OnUpdate() override { Do(); }
};
HK_ACTION(FaceDirection);

class ChaseObject : public Action {
    POwner target; PGo chased; PFloat speedMax, accel, spread, resetMin, resetMax;
    GameObject* self = nullptr; Rigidbody2D* rb = nullptr; float timer = 0, resetTime = 0, sx = 0, sy = 0;
public:
    explicit ChaseObject(const ParamReader& p) : target(p.Owner("gameObject")), chased(p.Go("target")), speedMax(p.Float("speedMax")), accel(p.Float("acceleration")),
        spread(p.Float("targetSpread")), resetMin(p.Float("spreadResetTimeMin")), resetMax(p.Float("spreadResetTimeMax")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override { self = fsm->GetOwnerDefaultTarget(target); rb = Body(self); OnFixedUpdate(); }
    void OnFixedUpdate() override {
        GameObject* t = chased.Value();
        if (!rb || !t) return;
        if (spread.Value() > 0) {
            if (timer >= resetTime) {
                sx = W().RandomRange(-spread.Value(), spread.Value());
                sy = W().RandomRange(-spread.Value(), spread.Value());
                timer = 0;
                resetTime = W().RandomRange(resetMin.Value(), resetMax.Value());
            } else timer += DeltaTime();
        }
        Vec2 v = rb->velocity;
        const Vec3 a = self->Position(), b = t->Position();
        v.x += a.x < b.x + sx ? accel.Value() : -accel.Value();
        v.y += a.y < b.y + sy ? accel.Value() : -accel.Value();
        v.x = std::clamp(v.x, -speedMax.Value(), speedMax.Value());
        v.y = std::clamp(v.y, -speedMax.Value(), speedMax.Value());
        rb->velocity = v;
    }
};
HK_ACTION(ChaseObject);

class ChaseObjectV2 : public Action {
    POwner target; PGo chased; PFloat speedMax, force, offsetX, offsetY; GameObject* self = nullptr; Rigidbody2D* rb = nullptr;
public:
    explicit ChaseObjectV2(const ParamReader& p) : target(p.Owner("gameObject")), chased(p.Go("target")), speedMax(p.Float("speedMax")), force(p.Float("accelerationForce")), offsetX(p.Float("offsetX")), offsetY(p.Float("offsetY")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override { self = fsm->GetOwnerDefaultTarget(target); rb = Body(self); OnFixedUpdate(); }
    void OnFixedUpdate() override {
        GameObject* t = chased.Value();
        if (!rb || !t) return;
        Vec2 d{t->Position().x + offsetX.Value() - self->Position().x, t->Position().y + offsetY.Value() - self->Position().y};
        d = ClampMagnitude(d, 1) * force.Value();
        // AddForce (ForceMode2D.Force) integrates over the physics step.
        rb->velocity += d * (W().fixedDeltaTime / std::max(.0001f, rb->mass));
        rb->velocity = ClampMagnitude(rb->velocity, speedMax.Value());
    }
};
HK_ACTION(ChaseObjectV2);

class ChaseObjectGround : public Action {
    POwner target; PGo chased; PFloat speedMax, accel; bool animate; PString runAnim, turnAnim; PFloat turnRange;
    GameObject* self = nullptr; Rigidbody2D* rb = nullptr; Tk2dAnimator* anim = nullptr; bool turning = false;
public:
    explicit ChaseObjectGround(const ParamReader& p) : target(p.Owner("gameObject")), chased(p.Go("target")), speedMax(p.Float("speedMax")), accel(p.Float("acceleration")),
        animate(p.PlainBool("animateTurnAndRun")), runAnim(p.String("runAnimation")), turnAnim(p.String("turnAnimation")), turnRange(p.Float("turnRange")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override { self = fsm->GetOwnerDefaultTarget(target); rb = Body(self); anim = self ? self->Get<Tk2dAnimator>() : nullptr; OnFixedUpdate(); }
    void OnFixedUpdate() override {
        GameObject* t = chased.Value();
        if (!rb || !t) return;
        Vec2 v = rb->velocity;
        const float sx = self->Position().x, tx = t->Position().x;
        if (!(sx < tx - turnRange.Value()) && !(sx > tx + turnRange.Value())) return;
        if (sx < tx) {
            v.x += accel.Value();
            if (animate && anim) {
                if (v.x < 0 && !turning) { anim->Play(turnAnim.Value()); turning = true; }
                if (v.x > 0 && turning) { anim->Play(runAnim.Value()); turning = false; }
            }
        } else {
            v.x -= accel.Value();
            if (animate && anim) {
                if (v.x > 0 && !turning) { anim->Play(turnAnim.Value()); turning = true; }
                if (v.x < 0 && turning) { anim->Play(runAnim.Value()); turning = false; }
            }
        }
        v.x = std::clamp(v.x, -speedMax.Value(), speedMax.Value());
        rb->velocity = v;
    }
};
HK_ACTION(ChaseObjectGround);

class DistanceFly : public Action {
    POwner target; PGo other; PFloat distance, speedMax, accel; bool targetsHeight; PFloat height; GameObject* self = nullptr; Rigidbody2D* rb = nullptr;
public:
    explicit DistanceFly(const ParamReader& p) : target(p.Owner("gameObject")), other(p.Go("target")), distance(p.Float("distance")), speedMax(p.Float("speedMax")), accel(p.Float("acceleration")),
        targetsHeight(p.PlainBool("targetsHeight")), height(p.Float("height")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override { self = fsm->GetOwnerDefaultTarget(target); rb = Body(self); OnFixedUpdate(); }
    void OnFixedUpdate() override {
        GameObject* t = other.Value();
        if (!rb || !t) return;
        const Vec3 a = self->Position(), b = t->Position();
        const float away = std::sqrt((a.x - b.x) * (a.x - b.x) + (a.y - b.y) * (a.y - b.y));
        Vec2 v = rb->velocity;
        const float acc = accel.Value();
        if (away > distance.Value()) {
            v.x += a.x < b.x ? acc : -acc;
            if (!targetsHeight) v.y += a.y < b.y ? acc : -acc;
        } else {
            v.x += a.x < b.x ? -acc : acc;
            if (!targetsHeight) v.y += a.y < b.y ? -acc : acc;
        }
        if (targetsHeight) {
            if (a.y < b.y + height.Value()) v.y += acc;
            if (a.y > b.y + height.Value()) v.y -= acc;
        }
        v.x = std::clamp(v.x, -speedMax.Value(), speedMax.Value());
        v.y = std::clamp(v.y, -speedMax.Value(), speedMax.Value());
        rb->velocity = v;
    }
};
HK_ACTION(DistanceFly);

class IdleBuzzV3 : public Action {
    POwner target; PFloat waitMin, waitMax, speedMax, accelMin, accelMax, rangeX, rangeY; PVec3 manualStart;
    GameObject* self = nullptr; Rigidbody2D* rb = nullptr; float startX = 0, startY = 0, ax = 0, ay = 0, waitTime = 0;
    void Do() {
        if (!rb) return;
        Vec2 v = rb->velocity;
        const Vec3 p = self->Position();
        if (p.y < startY - rangeY.Value()) {
            if (v.y < 0) { ay = accelMax.Value() / 2000.f; v.y /= 1.125f; waitTime = W().RandomRange(waitMin.Value(), waitMax.Value()); }
        } else if (p.y > startY + rangeY.Value() && v.y > 0) {
            ay = -accelMax.Value() / 2000.f; v.y /= 1.125f; waitTime = W().RandomRange(waitMin.Value(), waitMax.Value());
        }
        if (p.x < startX - rangeX.Value()) {
            if (v.x < 0) { ax = accelMax.Value() / 2000.f; v.x /= 1.125f; waitTime = W().RandomRange(waitMin.Value(), waitMax.Value()); }
        } else if (p.x > startX + rangeX.Value() && v.x > 0) {
            ax = -accelMax.Value() / 2000.f; v.x /= 1.125f; waitTime = W().RandomRange(waitMin.Value(), waitMax.Value());
        }
        if (waitTime <= 1e-6f) {
            if (p.y < startY - rangeY.Value()) ay = W().RandomRange(accelMin.Value(), accelMax.Value());
            else if (p.y > startY + rangeY.Value()) ay = W().RandomRange(-accelMax.Value(), accelMin.Value());
            else ay = W().RandomRange(-accelMax.Value(), accelMax.Value());
            if (p.x < startX - rangeX.Value()) ax = W().RandomRange(accelMin.Value(), accelMax.Value());
            else if (p.x > startX + rangeX.Value()) ax = W().RandomRange(-accelMax.Value(), accelMin.Value());
            else ax = W().RandomRange(-accelMax.Value(), accelMax.Value());
            ay /= 2000.f;
            ax /= 2000.f;
            waitTime = W().RandomRange(waitMin.Value(), waitMax.Value());
        }
        if (waitTime > 1e-6f) waitTime -= DeltaTime();
        v.x = std::clamp(v.x + ax, -speedMax.Value(), speedMax.Value());
        v.y = std::clamp(v.y + ay, -speedMax.Value(), speedMax.Value());
        rb->velocity = v;
    }
public:
    explicit IdleBuzzV3(const ParamReader& p) : target(p.Owner("gameObject")), waitMin(p.Float("waitMin")), waitMax(p.Float("waitMax")), speedMax(p.Float("speedMax")), accelMin(p.Float("accelerationMin")),
        accelMax(p.Float("accelerationMax")), rangeX(p.Float("roamingRangeX")), rangeY(p.Float("roamingRangeY")), manualStart(p.Vector3("manualStartPos")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override {
        self = fsm->GetOwnerDefaultTarget(target);
        rb = Body(self);
        if (!self) return;
        startX = self->Position().x;
        startY = self->Position().y;
        if (!manualStart.IsNone()) { startX = manualStart.Value().x; startY = manualStart.Value().y; }
        Do();
    }
    void OnFixedUpdate() override { Do(); }
};
HK_ACTION(IdleBuzzV3);

class FireAtTarget : public Action {
    POwner target; PGo other; PFloat speed; PVec3 position; PFloat spread; bool everyFrame; GameObject* self = nullptr; Rigidbody2D* rb = nullptr;
    void Do() {
        GameObject* t = other.Value();
        if (!rb || !t) return;
        const Vec3 off = position.Value();
        float a = std::atan2(t->Position().y + off.y - self->Position().y, t->Position().x + off.x - self->Position().x) * kRad2Deg;
        if (!spread.IsNone()) a += W().RandomRange(-spread.Value(), spread.Value());
        rb->velocity = {speed.Value() * std::cos(a * kDeg2Rad), speed.Value() * std::sin(a * kDeg2Rad)};
    }
public:
    explicit FireAtTarget(const ParamReader& p) : target(p.Owner("gameObject")), other(p.Go("target")), speed(p.Float("speed")), position(p.Vector3("position")), spread(p.Float("spread")), everyFrame(p.PlainBool("everyFrame")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override { self = fsm->GetOwnerDefaultTarget(target); rb = Body(self); Do(); if (!everyFrame) Finish(); }
    void OnFixedUpdate() override { Do(); if (!everyFrame) Finish(); }
};
HK_ACTION(FireAtTarget);

class AddForce2d : public Action {
    POwner target; int forceMode; PVec2 atPosition, vector; PFloat x, y; PVec3 vector3; bool everyFrame;
    void Do() {
        Rigidbody2D* rb = Body(fsm->GetOwnerDefaultTarget(target));
        if (!rb) return;
        Vec2 f = vector.IsNone() ? Vec2{x.Value(), y.Value()} : vector.Value();
        if (!vector3.IsNone()) { f.x = vector3.Value().x; f.y = vector3.Value().y; }
        if (!x.IsNone()) f.x = x.Value();
        if (!y.IsNone()) f.y = y.Value();
        const float m = std::max(.0001f, rb->mass);
        rb->velocity += forceMode == 1 ? f * (1 / m) : f * (W().fixedDeltaTime / m);
    }
public:
    explicit AddForce2d(const ParamReader& p) : target(p.Owner("gameObject")), forceMode(p.PlainInt("forceMode")), atPosition(p.Vector2("atPosition")), vector(p.Vector2("vector")), x(p.Float("x")), y(p.Float("y")), vector3(p.Vector3("vector3")), everyFrame(p.PlainBool("everyFrame")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnFixedUpdate() override { Do(); }
};
HK_ACTION(AddForce2d);

class AddTorque2d : public Action {
    POwner target; int forceMode; PFloat torque; bool everyFrame;
    void Do() {
        Rigidbody2D* rb = Body(fsm->GetOwnerDefaultTarget(target));
        if (!rb) return;
        // Approximate inertia of a unit body; HK only spins debris with this.
        rb->angularVelocity += (forceMode == 1 ? torque.Value() : torque.Value() * W().fixedDeltaTime) * kRad2Deg / std::max(.0001f, rb->mass);
    }
public:
    explicit AddTorque2d(const ParamReader& p) : target(p.Owner("gameObject")), forceMode(p.PlainInt("forceMode")), torque(p.Float("torque")), everyFrame(p.PlainBool("everyFrame")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnFixedUpdate() override { Do(); }
};
HK_ACTION(AddTorque2d);

class ProjectileSquash : public Action {
    POwner target; PFloat stretchFactor; float stretchMinX, stretchMaxY; PFloat scaleModifier; bool everyFrame; GameObject* g = nullptr; Rigidbody2D* rb = nullptr;
    void Do() {
        if (!rb) return;
        const float speed = rb->velocity.Length();
        float sy = 1 - speed * stretchFactor.Value() * .01f, sx = 1 + speed * stretchFactor.Value() * .01f;
        if (sx < stretchMinX) sx = stretchMinX;
        if (sy > stretchMaxY) sy = stretchMaxY;
        sy *= scaleModifier.Value();
        sx *= scaleModifier.Value();
        g->localScale = {sx, sy, g->localScale.z};
    }
public:
    explicit ProjectileSquash(const ParamReader& p) : target(p.Owner("gameObject")), stretchFactor(p.Float("stretchFactor", 1.4f)), stretchMinX(p.PlainFloat("stretchMinX", .5f)), stretchMaxY(p.PlainFloat("stretchMaxY", 2)),
        scaleModifier(p.Float("scaleModifier", 1)), everyFrame(p.PlainBool("everyFrame")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override { g = fsm->GetOwnerDefaultTarget(target); rb = Body(g); Do(); if (!everyFrame) Finish(); }
    void OnFixedUpdate() override { Do(); }
};
HK_ACTION(ProjectileSquash);

// ---------------------------------------------------------------- PlayMakerUnity2DProxy listeners
class ProxyAction : public Action {
protected:
    void Listen(ProxyListener::Kind kind, std::function<void(Collider2D*, const Collision2D*)> fn) {
        W().proxies[Owner()].push_back({kind, this, std::move(fn)});
    }
    void Unlisten() {
        auto it = W().proxies.find(Owner());
        if (it != W().proxies.end()) std::erase_if(it->second, [&](const ProxyListener& l) { return l.owner == this; });
    }
public:
    void OnExit() override { Unlisten(); }
};

bool TagMatches(GameObject* g, const PString& tag, bool untaggedMatchesAll) {
    return g->tag == tag.Value() || tag.IsNone() || tag.Value().empty() || (untaggedMatchesAll && tag.Value() == "Untagged");
}

class Trigger2dEvent : public ProxyAction {
    int trigger; PString tag; std::string sendEvent; PGo store;
public:
    explicit Trigger2dEvent(const ParamReader& p) : trigger(p.PlainInt("trigger")), tag(p.String("collideTag")), sendEvent(p.Event("sendEvent")), store(p.Go("storeCollider")) {}
    void OnEnter() override {
        const auto kind = trigger == 0 ? ProxyListener::Kind::TriggerEnter : trigger == 1 ? ProxyListener::Kind::TriggerStay : ProxyListener::Kind::TriggerExit;
        Listen(kind, [this](Collider2D* other, const Collision2D*) {
            if (!other || !TagMatches(other->go, tag, true)) return;
            store.Set(other->go);
            fsm->Event(sendEvent);
        });
    }
};
HK_ACTION(Trigger2dEvent);

class Trigger2dEventLayer : public ProxyAction {
    int trigger; PString tag; PInt layer; std::string sendEvent; PGo store; PEventTarget target; bool byName = false; PString eventName;
public:
    explicit Trigger2dEventLayer(const ParamReader& p) : trigger(p.PlainInt("trigger")), tag(p.String("collideTag")), layer(p.Int("collideLayer")), sendEvent(p.Event("sendEvent")), store(p.Go("storeCollider")) {}
    Trigger2dEventLayer(const ParamReader& p, bool) : Trigger2dEventLayer(p) {
        byName = true;
        target = p.Target("eventTarget");
        eventName = p.String("sendEvent");
    }
    void OnEnter() override {
        const auto kind = trigger == 0 ? ProxyListener::Kind::TriggerEnter : trigger == 1 ? ProxyListener::Kind::TriggerStay : ProxyListener::Kind::TriggerExit;
        Listen(kind, [this](Collider2D* other, const Collision2D*) {
            if (!other || !TagMatches(other->go, tag, false)) return;
            if (!(other->go->layer == layer.Value() || layer.IsNone())) return;
            store.Set(other->go);
            if (byName) fsm->Event(target, eventName.Value());
            else fsm->Event(sendEvent);
        });
    }
};
HK_ACTION(Trigger2dEventLayer);
static RegisterAction regSendTrigger2D("SendTrigger2DEventByName", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<Trigger2dEventLayer>(p, true); });

class Collision2dEventLayer : public ProxyAction {
    int collision; PString tag; PInt layer; std::string sendEvent; PGo store; PFloat storeForce;
public:
    explicit Collision2dEventLayer(const ParamReader& p) : collision(p.PlainInt("collision")), tag(p.String("collideTag")), layer(p.Int("collideLayer")), sendEvent(p.Event("sendEvent")), store(p.Go("storeCollider")), storeForce(p.Float("storeForce")) {}
    void OnEnter() override {
        const auto kind = collision == 0 ? ProxyListener::Kind::CollisionEnter : collision == 1 ? ProxyListener::Kind::CollisionStay : ProxyListener::Kind::CollisionExit;
        Listen(kind, [this](Collider2D*, const Collision2D* c) {
            if (!c || !c->collider || !TagMatches(c->collider->go, tag, false)) return;
            if (!(c->gameObject->layer == layer.Value() || layer.IsNone())) return;
            store.Set(c->gameObject);
            storeForce.Set(c->relativeVelocity.Length());
            fsm->Event(sendEvent);
        });
    }
};
HK_ACTION(Collision2dEventLayer);

// Collision2dEvent is a regular FSM callback action (handleCollision* flags).
class Collision2dEvent : public Action {
    int collision; PString tag; std::string sendEvent; PGo store; PFloat storeForce;
    void Handle(int type, const Collision2D& c) {
        if (collision != type || !c.collider || !TagMatches(c.collider->go, tag, true)) return;
        store.Set(c.gameObject);
        storeForce.Set(c.relativeVelocity.Length());
        fsm->Event(sendEvent);
    }
public:
    explicit Collision2dEvent(const ParamReader& p) : collision(p.PlainInt("collision")), tag(p.String("collideTag")), sendEvent(p.Event("sendEvent")), store(p.Go("storeCollider")), storeForce(p.Float("storeForce")) {}
    void Awake() override {
        if (collision == 0) fsm->handleCollisionEnter2D = true;
        else if (collision == 1) fsm->handleCollisionStay2D = true;
        else if (collision == 2) fsm->handleCollisionExit2D = true;
    }
    void DoCollisionEnter2D(const Collision2D& c) override { Handle(0, c); }
    void DoCollisionStay2D(const Collision2D& c) override { Handle(1, c); }
    void DoCollisionExit2D(const Collision2D& c) override { Handle(2, c); }
};
HK_ACTION(Collision2dEvent);

class ReceivedDamage : public ProxyAction {
    PString tag; std::string sendEvent; PString fsmName; PGo store; PBool ignoreAcid, ignoreWater;
    void Check(GameObject* g) {
        if (!g || !TagMatches(g, tag, false)) return;
        if (ignoreAcid.Value() && g->tag == "Acid") return;
        if (ignoreWater.Value() && g->tag == "Water Surface") return;
        store.Set(g);
        if (Fsm* f = LocateFsm(g, fsmName.Value()))
            if (Var* v = f->FindVar(VarType::Int, "damageDealt", false); v && v->value.i > 0) { store.Set(g); fsm->Event(sendEvent); }
    }
public:
    explicit ReceivedDamage(const ParamReader& p) : tag(p.String("collideTag")), sendEvent(p.Event("sendEvent")), fsmName(p.String("fsmName")), store(p.Go("storeGameObject")), ignoreAcid(p.Bool("ignoreAcid")), ignoreWater(p.Bool("ignoreWater")) {}
    void OnEnter() override {
        Listen(ProxyListener::Kind::CollisionEnter, [this](Collider2D*, const Collision2D* c) { if (c) Check(c->gameObject); });
        Listen(ProxyListener::Kind::TriggerEnter, [this](Collider2D* o, const Collision2D*) { if (o) Check(o->go); });
        Listen(ProxyListener::Kind::TriggerStay, [this](Collider2D* o, const Collision2D*) { if (o) Check(o->go); });
    }
};
HK_ACTION(ReceivedDamage);

// CheckCollisionSide / CheckCollisionSideEnter: short raycasts from the owner's
// collider bounds after a collision with terrain.
class CollisionSideBase : public ProxyAction {
protected:
    PBool top, right, bottom, left; std::string topEvent, rightEvent, bottomEvent, leftEvent; bool otherLayer; int otherLayerNumber; PBool ignoreTriggers;
    Collider2D* col = nullptr;
    bool checkUp = true, checkDown = true, checkLeft = true, checkRight = true;
    void CheckTouching(int layer) {
        if (!col) return;
        const Bounds2 b = col->WorldBounds();
        const uint32_t mask = 1u << (layer & 31);
        auto cast = [&](std::initializer_list<Vec2> origins, Vec2 dir, PBool& flag, const std::string& e) {
            flag.Set(false);
            for (Vec2 o : origins) {
                World::RayHit h;
                if (W().Raycast(o, dir, .08f, mask, h, true) && (!ignoreTriggers.Value() || !h.collider->isTrigger)) {
                    flag.Set(true);
                    fsm->Event(e);
                    break;
                }
            }
        };
        const Vec2 c = b.Center();
        if (checkUp) cast({{b.min.x, b.max.y}, {c.x, b.max.y}, b.max}, {0, 1}, top, topEvent);
        if (checkRight) cast({b.max, {b.max.x, c.y}, {b.max.x, b.min.y}}, {1, 0}, right, rightEvent);
        if (checkDown) cast({{b.max.x, b.min.y}, {c.x, b.min.y}, b.min}, {0, -1}, bottom, bottomEvent);
        if (checkLeft) cast({b.min, {b.min.x, c.y}, {b.min.x, b.max.y}}, {-1, 0}, left, leftEvent);
    }
public:
    explicit CollisionSideBase(const ParamReader& p) : top(p.Bool("topHit")), right(p.Bool("rightHit")), bottom(p.Bool("bottomHit")), left(p.Bool("leftHit")),
        topEvent(p.Event("topHitEvent")), rightEvent(p.Event("rightHitEvent")), bottomEvent(p.Event("bottomHitEvent")), leftEvent(p.Event("leftHitEvent")),
        otherLayer(p.PlainBool("otherLayer")), otherLayerNumber(p.PlainInt("otherLayerNumber")), ignoreTriggers(p.Bool("ignoreTriggers")) {}
};

class CheckCollisionSide : public CollisionSideBase {
public:
    explicit CheckCollisionSide(const ParamReader& p) : CollisionSideBase(p) {}
    void OnEnter() override {
        col = Owner()->Get<Collider2D>();
        Listen(ProxyListener::Kind::CollisionStay, [this](Collider2D*, const Collision2D* c) {
            if (!c) return;
            if (!otherLayer) { if (c->gameObject->layer == 8) CheckTouching(8); }
            else CheckTouching(otherLayerNumber);
        });
        checkUp = !top.IsNone() || !topEvent.empty();
        checkRight = !right.IsNone() || !rightEvent.empty();
        checkDown = !bottom.IsNone() || !bottomEvent.empty();
        checkLeft = !left.IsNone() || !leftEvent.empty();
    }
    void OnUpdate() override {
        if (top.Value() || bottom.Value() || right.Value() || left.Value()) CheckTouching(otherLayer ? otherLayerNumber : 8);
    }
};
HK_ACTION(CheckCollisionSide);

class CheckCollisionSideEnter : public CollisionSideBase {
public:
    explicit CheckCollisionSideEnter(const ParamReader& p) : CollisionSideBase(p) {}
    void OnEnter() override {
        col = Owner()->Get<Collider2D>();
        Listen(ProxyListener::Kind::CollisionEnter, [this](Collider2D*, const Collision2D* c) {
            if (!c) return;
            if (!otherLayer) { if (c->gameObject->layer == 8) CheckTouching(8); }
            else CheckTouching(otherLayerNumber);
        });
    }
};
HK_ACTION(CheckCollisionSideEnter);

class RayCast2d : public Action {
    POwner from; PVec2 fromPosition, direction; int space; PFloat distance; PInt minDepth, maxDepth; std::string hitEvent; PBool storeDidHit; PGo storeHitObject;
    PVec2 storeHitPoint, storeHitNormal; PFloat storeHitDistance, storeHitFraction; PInt repeatInterval; std::vector<PInt> layers; PBool invertMask;
    GameObject* t = nullptr; int repeat = 0;
    void Do() {
        repeat = repeatInterval.Value();
        if (std::abs(distance.Value()) < 1e-6f) return;
        Vec2 o = fromPosition.Value();
        if (t) { o.x += t->Position().x; o.y += t->Position().y; }
        const float d = distance.Value() > 0 ? distance.Value() : 1e6f;
        Vec2 dir = direction.Value().Normalized();
        if (t && space == 1) { const Vec3 v = t->Rotation().Rotate({direction.Value().x, direction.Value().y, 0}); dir = {v.x, v.y}; }
        uint32_t mask = 0;
        for (auto& l : layers) mask |= 1u << (l.Value() & 31);
        if (invertMask.Value()) mask = ~mask;
        World::RayHit h;
        const bool hit = W().Raycast(o, dir, d, mask, h, true);
        fsm->lastRaycastHit2D = {hit, h};
        storeDidHit.Set(hit);
        if (hit) {
            storeHitObject.Set(h.collider->go);
            storeHitPoint.Set(h.point);
            storeHitNormal.Set(h.normal);
            storeHitDistance.Set(h.distance);
            storeHitFraction.Set(h.fraction);
            fsm->Event(hitEvent);
        }
    }
public:
    explicit RayCast2d(const ParamReader& p) : from(p.Owner("fromGameObject")), fromPosition(p.Vector2("fromPosition")), direction(p.Vector2("direction")), space(p.PlainInt("space")), distance(p.Float("distance")),
        minDepth(p.Int("minDepth")), maxDepth(p.Int("maxDepth")), hitEvent(p.Event("hitEvent")), storeDidHit(p.Bool("storeDidHit")), storeHitObject(p.Go("storeHitObject")), storeHitPoint(p.Vector2("storeHitPoint")),
        storeHitNormal(p.Vector2("storeHitNormal")), storeHitDistance(p.Float("storeHitDistance")), storeHitFraction(p.Float("storeHitFraction")), repeatInterval(p.Int("repeatInterval")),
        layers(Ints(p, "layerMask")), invertMask(p.Bool("invertMask")) {}
    void OnEnter() override {
        t = fsm->GetOwnerDefaultTarget(from);
        Do();
        if (repeatInterval.Value() == 0) Finish();
    }
    void OnUpdate() override { if (--repeat == 0) Do(); }
};
HK_ACTION(RayCast2d);

// ---------------------------------------------------------------- collider toggles
template <Collider2D::Kind K>
class SetColliderEnabled : public Action {
    POwner target; PBool active;
public:
    explicit SetColliderEnabled(const ParamReader& p) : target(p.Owner("gameObject")), active(p.Bool("active")) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target))
            for (auto* c : g->GetAll<Collider2D>())
                if (c->kind == K) { c->enabled = active.Value(); break; }
        Finish();
    }
};
static RegisterAction regSetCollider("SetCollider", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<SetColliderEnabled<Collider2D::Kind::Box>>(p); });
static RegisterAction regSetPolygonCollider("SetPolygonCollider", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<SetColliderEnabled<Collider2D::Kind::Polygon>>(p); });
static RegisterAction regSetCircleCollider("SetCircleCollider", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<SetColliderEnabled<Collider2D::Kind::Circle>>(p); });

Collider2D* Box(GameObject* g) {
    if (!g) return nullptr;
    for (auto* c : g->GetAll<Collider2D>()) if (c->kind == Collider2D::Kind::Box) return c;
    return nullptr;
}

class SetBoxColliderTrigger : public Action {
    POwner target; PBool trigger;
public:
    explicit SetBoxColliderTrigger(const ParamReader& p) : target(p.Owner("gameObject")), trigger(p.Bool("trigger")) {}
    void OnEnter() override { if (Collider2D* c = Box(fsm->GetOwnerDefaultTarget(target))) c->isTrigger = trigger.Value(); Finish(); }
};
HK_ACTION(SetBoxColliderTrigger);

class SetBoxCollider2DSizeVector : public Action {
    POwner target; PVec2 size, offset;
public:
    explicit SetBoxCollider2DSizeVector(const ParamReader& p) : target(p.Owner("gameObject1")), size(p.Vector2("size")), offset(p.Vector2("offset")) {}
    void OnEnter() override {
        if (Collider2D* c = Box(fsm->GetOwnerDefaultTarget(target))) {
            if (!size.IsNone()) c->size = size.Value();
            if (!offset.IsNone()) c->offset = offset.Value();
        }
        Finish();
    }
};
HK_ACTION(SetBoxCollider2DSizeVector);

class BoundsBoxCollider : public Action {
    POwner target; PVec2 vec; PFloat x, y; bool everyFrame;
    void Do() {
        if (Collider2D* c = Box(fsm->GetOwnerDefaultTarget(target))) {
            const Bounds2 b = c->WorldBounds();
            const Vec2 s = b.max - b.min;
            vec.Set(s); x.Set(s.x); y.Set(s.y);
        }
    }
public:
    explicit BoundsBoxCollider(const ParamReader& p) : target(p.Owner("gameObject1")), vec(p.Vector2("scaleVector2")), x(p.Float("scaleX")), y(p.Float("scaleY")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(BoundsBoxCollider);

class BoxColliderOffset : public Action {
    POwner target; PVec2 vec; PFloat x, y; bool everyFrame;
    void Do() {
        if (Collider2D* c = Box(fsm->GetOwnerDefaultTarget(target))) { vec.Set(c->offset); x.Set(c->offset.x); y.Set(c->offset.y); }
    }
public:
    explicit BoxColliderOffset(const ParamReader& p) : target(p.Owner("gameObject1")), vec(p.Vector2("offsetVector2")), x(p.Float("offsetX")), y(p.Float("offsetY")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(BoxColliderOffset);

}  // namespace
}  // namespace nbl::hk
