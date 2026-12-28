// Silksong PlayMaker action ports (second batch, first needed by Lost Lace):
// damage toggles, angle/position clamps, tweens and delayed/on-exit messages.
#include <cmath>

#include "hk/hk_action_util.hpp"
#include "hk/hk_behaviours.hpp"

namespace nbl::hk {
namespace {

class SetDamageHero : public Action {
    POwner target; PBool enabled;
public:
    explicit SetDamageHero(const ParamReader& p) : target(p.Owner("Target")), enabled(p.Bool("Enabled")) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) if (auto* d = g->Get<DamageHero>()) d->enabled = enabled.Value();
        Finish();
    }
};
HK_ACTION(SetDamageHero);

float DeltaAngle(float a, float b) { float d = std::fmod(b - a, 360.f); if (d > 180) d -= 360; if (d < -180) d += 360; return d; }
float ClampAngleValue(float angle, float min, float max) {
    if (min < 0 && max > 0 && (angle > max || angle < min)) {
        angle -= 360;
        if (angle > max || angle < min) return std::abs(DeltaAngle(angle, min)) < std::abs(DeltaAngle(angle, max)) ? min : max;
    } else if (min > 0 && (angle > max || angle < min)) {
        angle += 360;
        if (angle > max || angle < min) return std::abs(DeltaAngle(angle, min)) < std::abs(DeltaAngle(angle, max)) ? min : max;
    }
    return angle < min ? min : angle > max ? max : angle;
}
void Wrap360(PFloat& v) { float a = v.Value(); if (a >= 360) a -= 360; if (a < 0) a += 360; v.Set(a); }

class ClampAngle : public Action {
    PFloat angle, min, max; bool every;
    void Do() { angle.Set(ClampAngleValue(angle.Value(), min.Value(), max.Value())); Wrap360(angle); }
public:
    explicit ClampAngle(const ParamReader& p) : angle(p.Float("angleVariable")), min(p.Float("minValue")), max(p.Float("maxValue")), every(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!every) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(ClampAngle);

class ClampAngleByScale : public Action {
    POwner target; int space; PFloat angle, posMin, posMax, negMin, negMax; bool every; float mn = 0, mx = 0;
    void Do() { angle.Set(ClampAngleValue(angle.Value(), mn, mx)); Wrap360(angle); }
public:
    explicit ClampAngleByScale(const ParamReader& p) : target(p.Owner("gameObject")), space(p.PlainInt("space")), angle(p.Float("angleVariable")),
        posMin(p.Float("positiveMinValue")), posMax(p.Float("positiveMaxValue")), negMin(p.Float("negativeMinValue")), negMax(p.Float("negativeMaxValue")),
        every(p.PlainBool("everyFrame")) {}
    void OnEnter() override {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        if (!g) return;
        const float sx = space == 0 ? g->LossyScale().x : g->localScale.x;
        mn = sx > 0 ? posMin.Value() : negMin.Value();
        mx = sx > 0 ? posMax.Value() : negMax.Value();
        Do();
        if (!every) Finish();
    }
    void OnUpdate() override { Do(); }
};
HK_ACTION(ClampAngleByScale);

class ClampPosition : public Action {
    POwner target; PFloat minX, maxX, minY, maxY, minZ, maxZ; int space; bool every, late;
    void Do() {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        if (!g) return;
        Vec3 v = space == 0 ? g->Position() : g->localPosition;
        if (!minX.IsNone()) v.x = std::max(minX.Value(), v.x);
        if (!maxX.IsNone()) v.x = std::min(maxX.Value(), v.x);
        if (!minY.IsNone()) v.y = std::max(minY.Value(), v.y);
        if (!maxY.IsNone()) v.y = std::min(maxY.Value(), v.y);
        if (!minZ.IsNone()) v.z = std::max(minZ.Value(), v.z);
        if (!maxZ.IsNone()) v.z = std::min(maxZ.Value(), v.z);
        if (space == 0) g->SetPosition(v); else g->localPosition = v;
    }
public:
    explicit ClampPosition(const ParamReader& p) : target(p.Owner("gameObject")), minX(p.Float("minX")), maxX(p.Float("maxX")), minY(p.Float("minY")),
        maxY(p.Float("maxY")), minZ(p.Float("minZ")), maxZ(p.Float("maxZ")), space(p.PlainInt("space")), every(p.PlainBool("everyFrame")), late(p.PlainBool("lateUpdate")) {}
    void Awake() override { if (late) fsm->handleLateUpdate = true; }
    void OnEnter() override { if (!every && !late) { Do(); Finish(); } }
    void OnUpdate() override { if (!late) Do(); }
    void OnLateUpdate() override { Do(); if (late) Do(); if (!every) Finish(); }
};
HK_ACTION(ClampPosition);

class FlipScaleOnExit : public Action {
    POwner target; bool h, v;
public:
    explicit FlipScaleOnExit(const ParamReader& p) : target(p.Owner("gameObject")), h(p.PlainBool("flipHorizontally")), v(p.PlainBool("flipVertically")) {}
    void OnExit() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) { if (h) g->localScale.x = -g->localScale.x; if (v) g->localScale.y = -g->localScale.y; }
    }
};
HK_ACTION(FlipScaleOnExit);

class FaceObjectV5 : public Action {
    POwner a; PGo b; PBool spriteFacesRight; PString newClip; bool resetFrame, every; float pauseBetween, pauseTimer = 0, xScale = 1; PFloat storeDuration;
    std::vector<PObj> turnTables; GameObject* ga = nullptr; Tk2dAnimator* anim = nullptr;
    void Turned() {
        if (resetFrame && anim) anim->PlayFromFrame(0);
        if (!newClip.IsNone() && !newClip.Value().empty() && anim) {
            const Clip* c = anim->library ? anim->library->Find(newClip.Value()) : nullptr;
            anim->Play(c);
            storeDuration.Set(c && c->fps > 0 ? float(c->frames.size()) / c->fps : 0.f);
        }
        for (auto& t : turnTables) W().PlayClipTable(t.Value(), ga->Position());
    }
    void Do() {
        storeDuration.Set(0);
        GameObject* gb = b.Value();
        if (!Alive(gb) || b.IsNone()) { Finish(); return; }
        const bool left = ga->Position().x < gb->Position().x;
        const float target = left == spriteFacesRight.Value() ? xScale : -xScale;
        if (ga->localScale.x != target) { ga->localScale.x = target; Turned(); }
    }
public:
    explicit FaceObjectV5(const ParamReader& p) : a(p.Owner("ObjectA")), b(p.Go("ObjectB")), spriteFacesRight(p.Bool("SpriteFacesRight")), newClip(p.String("NewAnimationClip")),
        resetFrame(p.PlainBool("ResetFrame", true)), every(p.PlainBool("EveryFrame")), pauseBetween(p.PlainFloat("PauseBetweenTurns")), storeDuration(p.Float("StoreDuration")),
        turnTables(Objs(p, "turnAudioClipTables")) {}
    void OnEnter() override {
        ga = fsm->GetOwnerDefaultTarget(a);
        if (!ga) { Finish(); return; }
        anim = ga->Get<Tk2dAnimator>();
        pauseTimer = 0;
        if (!anim) Finish();
        xScale = std::abs(ga->localScale.x);
        Do();
        if (!every) Finish();
    }
    void OnUpdate() override { if (!ga) return; if (pauseTimer <= 0) { Do(); pauseTimer = pauseBetween; } else pauseTimer -= W().deltaTime; }
};
HK_ACTION(FaceObjectV5);

class ConvertDoubleBoolToFloat : public Action {
    PBool b1, b2; PFloat f, none, one, both; bool every;
    void Do() { f.Set(!b1.Value() && !b2.Value() ? none.Value() : b1.Value() && b2.Value() ? both.Value() : one.Value()); }
public:
    explicit ConvertDoubleBoolToFloat(const ParamReader& p) : b1(p.Bool("boolVariable1")), b2(p.Bool("boolVariable2")), f(p.Float("floatVariable")),
        none(p.Float("bothFalseValue")), one(p.Float("oneTrueValue")), both(p.Float("bothTrueValue")), every(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!every) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(ConvertDoubleBoolToFloat);

class CompareHPBool : public Action {
    PGo enemy; PInt value; PBool eq, lt, gt; bool every; HealthManager* h = nullptr; int hp = 0;
    void Do() { if (h) hp = h->hp; eq.Set(hp == value.Value()); lt.Set(hp < value.Value()); gt.Set(hp > value.Value()); }
public:
    explicit CompareHPBool(const ParamReader& p) : enemy(p.Go("enemy")), value(p.Int("compareTo")), eq(p.Bool("equalBool")), lt(p.Bool("lessThanBool")),
        gt(p.Bool("greaterThanBool")), every(p.PlainBool("everyFrame")) {}
    void OnEnter() override { h = enemy.Value() ? enemy.Value()->Get<HealthManager>() : nullptr; Do(); if (!every) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(CompareHPBool);

// EaseFsmAction tweens of a transform's Y or a body's Y (Rigidbody2D.MovePosition).
class AnimateYPositionTo : public EaseBase {
    POwner target; PFloat to; bool local, rigid; bool finishInNextStep = false; GameObject* g = nullptr; float from = 0;
    void Apply(float y) { Vec3 v = local ? g->localPosition : g->Position(); v.y = y; if (local) g->localPosition = v; else g->SetPosition(v); }
public:
    AnimateYPositionTo(const ParamReader& p, bool rigidBody) : EaseBase(p), target(p.Owner("GameObject")), to(p.Float("ToValue")), local(p.PlainBool("localSpace")), rigid(rigidBody) {}
    void OnEnter() override {
        EaseBase::OnEnter();
        g = fsm->GetOwnerDefaultTarget(target);
        if (!g || (rigid && !g->Get<Rigidbody2D>())) { g = nullptr; return; }
        if (rigid) local = false;
        from = local ? g->localPosition.y : g->Position().y;
        fromFloats = {from}; toFloats = {to.Value()}; resultFloats.assign(1, 0);
        finishInNextStep = false;
    }
    void OnUpdate() override {
        if (!g) return;
        EaseBase::OnUpdate();
        if (isRunning) Apply(resultFloats[0]);
        if (finishInNextStep) { Finish(); fsm->Event(finishEvent); }
        if (finishAction && !finishInNextStep) { Apply(!reverse.IsNone() && reverse.Value() ? from : to.Value()); finishInNextStep = true; }
    }
};
static RegisterAction regAnimY("AnimateYPositionTo", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<AnimateYPositionTo>(p, false); });
static RegisterAction regAnimRbY("AnimateRigidBodyYPositionTo", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<AnimateYPositionTo>(p, true); });

// AnimateXPositionTo: as the Y version; the source's local-space write keeps the world Y.
class AnimateXPositionTo : public EaseBase {
    POwner target; PFloat to; bool local; bool finishInNextStep = false; GameObject* g = nullptr; float from = 0;
    void Apply(float x) {
        if (local) g->localPosition = {x, g->Position().y, g->localPosition.z};
        else { Vec3 v = g->Position(); v.x = x; g->SetPosition(v); }
    }
public:
    explicit AnimateXPositionTo(const ParamReader& p) : EaseBase(p), target(p.Owner("GameObject")), to(p.Float("ToValue")), local(p.PlainBool("localSpace")) {}
    void OnEnter() override {
        EaseBase::OnEnter();
        g = fsm->GetOwnerDefaultTarget(target);
        if (!g) return;
        from = local ? g->localPosition.x : g->Position().x;
        fromFloats = {from}; toFloats = {to.Value()}; resultFloats.assign(1, 0);
        finishInNextStep = false;
    }
    void OnUpdate() override {
        if (!g) return;
        EaseBase::OnUpdate();
        if (isRunning) Apply(resultFloats[0]);
        if (finishInNextStep) { Finish(); fsm->Event(finishEvent); }
        if (finishAction && !finishInNextStep) { Apply(!reverse.IsNone() && reverse.Value() ? from : to.Value()); finishInNextStep = true; }
    }
};
HK_ACTION(AnimateXPositionTo);

class AnimateRigidBody2DPositionTo : public EaseBase {
    POwner target; PVec2 to; bool finishInNextStep = false; GameObject* g = nullptr; Vec2 from;
    void Apply(Vec2 v) { g->SetPosition({v.x, v.y, g->Position().z}); }
public:
    explicit AnimateRigidBody2DPositionTo(const ParamReader& p) : EaseBase(p), target(p.Owner("GameObject")), to(p.Vector2("ToValue")) {}
    void OnEnter() override {
        EaseBase::OnEnter();
        g = fsm->GetOwnerDefaultTarget(target);
        if (!g || !g->Get<Rigidbody2D>()) { g = nullptr; return; }
        from = {g->Position().x, g->Position().y};
        fromFloats = {from.x, from.y}; toFloats = {to.Value().x, to.Value().y}; resultFloats.assign(2, 0);
        finishInNextStep = false;
    }
    void OnUpdate() override {
        if (!g) return;
        EaseBase::OnUpdate();
        if (isRunning) Apply({resultFloats[0], resultFloats[1]});
        if (finishInNextStep) { Finish(); fsm->Event(finishEvent); }
        if (finishAction && !finishInNextStep) { Apply(!reverse.IsNone() && reverse.Value() ? from : to.Value()); finishInNextStep = true; }
    }
};
HK_ACTION(AnimateRigidBody2DPositionTo);

MessageArg CallArg(const PFunctionCall& c) {
    MessageArg a;
    const std::string& t = c.parameterType;
    if (t == "bool") { a.kind = MessageArg::Kind::Bool; a.b = c.boolParameter.Value(); }
    else if (t == "int") { a.kind = MessageArg::Kind::Int; a.i = c.intParameter.Value(); }
    else if (t == "float") { a.kind = MessageArg::Kind::Float; a.f = c.floatParameter.Value(); }
    else if (t == "string") { a.kind = MessageArg::Kind::String; a.s = c.stringParameter.Value(); }
    else if (t == "Vector2") { a.kind = MessageArg::Kind::Vector2; const Vec2 v = c.vector2Parameter.Value(); a.v = {v.x, v.y, 0}; }
    else if (t == "Vector3") { a.kind = MessageArg::Kind::Vector3; a.v = c.vector3Parameter.Value(); }
    else if (t == "GameObject") { a.kind = MessageArg::Kind::GameObject; a.go = c.gameObjectParameter.Value(); }
    else if (t == "Object") { a.kind = MessageArg::Kind::Object; a.s = c.objectParameter.Value(); }
    else if (t == "Enum") { a.kind = MessageArg::Kind::Int; a.i = c.enumParameter.Value(); }
    return a;
}
void Deliver(GameObject* g, int delivery, const PFunctionCall& call) {
    if (!g) return;
    const MessageArg a = CallArg(call);
    if (delivery == 0) g->SendMessage(call.functionName, a);
    else if (delivery == 1) g->SendMessageUpwards(call.functionName, a);
    else g->BroadcastMessage(call.functionName, a);
}

class SendMessageOnExit : public Action {
    POwner target; int delivery; PFunctionCall call;
public:
    explicit SendMessageOnExit(const ParamReader& p) : target(p.Owner("gameObject")), delivery(p.PlainInt("delivery")), call(p.Call("functionCall")) {}
    void OnExit() override { Deliver(fsm->GetOwnerDefaultTarget(target), delivery, call); Finish(); }
};
HK_ACTION(SendMessageOnExit);

class SendMessageDelay : public Action {
    POwner target; int delivery; PFunctionCall call; PFloat delay; float timer = 0;
public:
    explicit SendMessageDelay(const ParamReader& p) : target(p.Owner("gameObject")), delivery(p.PlainInt("delivery")), call(p.Call("functionCall")), delay(p.Float("delay")) {}
    void OnEnter() override {
        if (delay.Value() <= 0) { Deliver(fsm->GetOwnerDefaultTarget(target), delivery, call); Finish(); }
        else timer = delay.Value();
    }
    void OnUpdate() override {
        if (timer > 0) { timer -= W().deltaTime; return; }
        Deliver(fsm->GetOwnerDefaultTarget(target), delivery, call);
        Finish();
    }
};
HK_ACTION(SendMessageDelay);

// AnimatePositionBy: ease the world position by shiftBy (from the position when the ease starts).
class AnimatePositionBy : public EaseBase {
    POwner target; PVec3 shift; bool finishInNextStep = false, gotFrom = false; GameObject* g = nullptr; Vec3 from, to;
    void Setup() { from = g->Position(); to = from + shift.Value(); fromFloats = {from.x, from.y, from.z}; toFloats = {to.x, to.y, to.z}; resultFloats.assign(3, 0); }
public:
    explicit AnimatePositionBy(const ParamReader& p) : EaseBase(p), target(p.Owner("gameObject")), shift(p.Vector3("shiftBy")) {}
    void OnEnter() override {
        EaseBase::OnEnter();
        finishInNextStep = false; gotFrom = false;
        g = fsm->GetOwnerDefaultTarget(target);
        if (shift.Value().Length() <= 1e-6f || !g) { g = nullptr; Finish(); return; }
        if (delay.IsNone() || delay.Value() == 0) { Setup(); gotFrom = true; }
    }
    void OnUpdate() override {
        if (!g) return;
        if (isRunning && !gotFrom) { Setup(); gotFrom = true; }
        EaseBase::OnUpdate();
        if (isRunning) g->SetPosition({resultFloats[0], resultFloats[1], resultFloats[2]});
        if (finishInNextStep) { Finish(); fsm->Event(finishEvent); }
        if (finishAction && !finishInNextStep) { g->SetPosition(!reverse.IsNone() && reverse.Value() ? from : to); finishInNextStep = true; }
    }
};
HK_ACTION(AnimatePositionBy);

class AnimateZPositionTo : public EaseBase {
    POwner target; PFloat to; bool local; bool finishInNextStep = false; GameObject* g = nullptr; float from = 0;
    void Apply(float z) { Vec3 v = local ? g->localPosition : g->Position(); v.z = z; if (local) g->localPosition = v; else g->SetPosition(v); }
public:
    explicit AnimateZPositionTo(const ParamReader& p) : EaseBase(p), target(p.Owner("GameObject")), to(p.Float("ToValue")), local(p.PlainBool("localSpace")) {}
    void OnEnter() override {
        EaseBase::OnEnter();
        g = fsm->GetOwnerDefaultTarget(target);
        if (!g) return;
        from = local ? g->localPosition.z : g->Position().z;
        fromFloats = {from}; toFloats = {to.Value()}; resultFloats.assign(1, 0);
        finishInNextStep = false;
    }
    void OnUpdate() override {
        if (!g) return;
        EaseBase::OnUpdate();
        if (isRunning) Apply(resultFloats[0]);
        if (finishInNextStep) { Finish(); fsm->Event(finishEvent); }
        if (finishAction && !finishInNextStep) { Apply(!reverse.IsNone() && reverse.Value() ? from : to.Value()); finishInNextStep = true; }
    }
};
HK_ACTION(AnimateZPositionTo);

class FloatAddRandom : public Action {
    PFloat var, mn, mx;
public:
    explicit FloatAddRandom(const ParamReader& p) : var(p.Float("floatVariable")), mn(p.Float("addMin")), mx(p.Float("addMax")) {}
    void OnEnter() override { var.Set(var.Value() + W().RandomRange(mn.Value(), mx.Value())); Finish(); }
};
HK_ACTION(FloatAddRandom);

class GetDistanceV2 : public Action {
    POwner self; PGo target; PFloat ox, oy, store; bool every;
    void Do() {
        GameObject* a = fsm->GetOwnerDefaultTarget(self); GameObject* b = target.Value();
        if (!a || !Alive(b)) return;
        const Vec3 t = b->Position();
        store.Set((a->Position() - Vec3{t.x + ox.Value(), t.y + oy.Value(), t.z}).Length());
    }
public:
    explicit GetDistanceV2(const ParamReader& p) : self(p.Owner("gameObject")), target(p.Go("target")), ox(p.Float("targetOffsetX")), oy(p.Float("targetOffsetY")),
        store(p.Float("storeResult")), every(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!every) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(GetDistanceV2);

class SetFsmVector2 : public Action {
    POwner target; PString fsmName, variable; PVec2 value; bool every;
    void Do() {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        if (Fsm* f = g ? LocateFsmOrFirst(g, fsmName.Value()) : nullptr)
            if (Var* v = f->FindVar(VarType::Vector2, variable.Value(), false)) { v->value.v = {value.Value().x, value.Value().y, 0}; }
    }
public:
    explicit SetFsmVector2(const ParamReader& p) : target(p.Owner("gameObject")), fsmName(p.String("fsmName")), variable(p.String("variableName")),
        value(p.Vector2("setValue")), every(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!every) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(SetFsmVector2);

// Loops a table clip on an AudioSource (the source picks clip, volume, pitch).
class SetRandomAudioClipFromTable : public Action {
    PObj table; PGo source; PBool autoPlay; PFloat delay; float timer = 0;
    void Set() {
        if (GameObject* g = source.Value())
            if (auto* a = g->Get<AudioSourceC>()) {
                float volume = 1, pitch = 1;
                const std::string clip = W().SelectClip(table.Value(), volume, pitch, true);
                if (!clip.empty()) { a->Stop(); a->clip = clip; a->volume = volume; a->pitch = pitch; a->loop = true; if (autoPlay.Value()) a->Play(); }
            }
        Finish();
    }
public:
    explicit SetRandomAudioClipFromTable(const ParamReader& p) : table(p.Obj("Table")), source(p.Go("AudioSource")), autoPlay(p.Bool("AutoPlay")), delay(p.Float("delay")) {}
    void OnEnter() override { timer = 0; if (delay.Value() == 0) Set(); }
    void OnUpdate() override { if (timer >= delay.Value()) Set(); else timer += W().deltaTime; }
};
HK_ACTION(SetRandomAudioClipFromTable);

class SetSpecialDeath : public Action {
    POwner target; PBool special;
public:
    explicit SetSpecialDeath(const ParamReader& p) : target(p.Owner("target")), special(p.Bool("hasSpecialDeath")) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) if (auto* h = g->Get<HealthManager>(); h && !special.IsNone()) h->hasSpecialDeath = special.Value();
        Finish();
    }
};
HK_ACTION(SetSpecialDeath);

class GetChildCount : public Action {
    POwner target; PInt store;
public:
    explicit GetChildCount(const ParamReader& p) : target(p.Owner("gameObject")), store(p.Int("storeResult")) {}
    void OnEnter() override { if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) store.Set(int(g->children.size())); Finish(); }
};
HK_ACTION(GetChildCount);

class GetDifferenceBetweenFloats : public Action {
    PFloat result, a, b; bool every;
    void Do() { result.Set(std::abs(b.Value() - a.Value())); }
public:
    explicit GetDifferenceBetweenFloats(const ParamReader& p) : result(p.Float("differenceResult")), a(p.Float("float1")), b(p.Float("float2")), every(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!every) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(GetDifferenceBetweenFloats);

// Interaction prompts are inactive for the native player (ActivateInteractible is inert).
class GetIsInteractableActive : public Action {
    PBool store;
public:
    explicit GetIsInteractableActive(const ParamReader& p) : store(p.Bool("StoreIsActive")) {}
    void OnEnter() override { store.Set(false); Finish(); }
};
HK_ACTION(GetIsInteractableActive);

class PlayerDataBoolTrueAndFalse : public Action {
    PString t, f; std::string yes, no;
    bool Get(const std::string& n) { const json& v = W().playerData["pd:" + n]; return v.is_boolean() && v.get<bool>(); }
public:
    explicit PlayerDataBoolTrueAndFalse(const ParamReader& p) : t(p.String("trueBool")), f(p.String("falseBool")), yes(p.Event("isTrue")), no(p.Event("isFalse")) {}
    void OnEnter() override { fsm->Event(Get(t.Value()) && !Get(f.Value()) ? yes : no); Finish(); }
};
HK_ACTION(PlayerDataBoolTrueAndFalse);

// AudioSource.time offsets are not exposed by the host's playback.
class RandomiseAudioPosition : public Action {
public:
    explicit RandomiseAudioPosition(const ParamReader&) {}
    void OnEnter() override { Finish(); }
};
HK_ACTION(RandomiseAudioPosition);

// SceneColorManager ambient intensity: the scenery is a static native bake.
class SetSceneAmbientLight : public Action {
public:
    explicit SetSceneAmbientLight(const ParamReader&) {}
    void OnEnter() override { Finish(); }
};
HK_ACTION(SetSceneAmbientLight);

// AccelerateToX / AccelerateToXByScale / AccelerateToY (fixed update). The
// hero stand-in is never their target in boss FSMs (no conveyor terms).
void Approach(float& v, float target, float step) {
    if (v > target) { v -= step; if (v < target) v = target; }
    if (v < target) { v += step; if (v > target) v = target; }
}
template <int Mode>  // 0 X, 1 X by facing scale, 2 Y
class AccelerateTo : public Action {
    POwner target; PFloat factor, speed; GameObject* g = nullptr; Rigidbody2D* rb = nullptr;
    void Do() {
        if (!rb) return;
        if (Mode == 2) Approach(rb->velocity.y, speed.Value(), factor.Value());
        else Approach(rb->velocity.x, Mode == 1 && !(g->localScale.x > 0) ? -speed.Value() : speed.Value(), factor.Value());
    }
public:
    explicit AccelerateTo(const ParamReader& p) : target(p.Owner("gameObject")), factor(p.Float("accelerationFactor")), speed(p.Float("targetSpeed")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override { g = fsm->GetOwnerDefaultTarget(target); rb = Body(g); Do(); }
    void OnFixedUpdate() override { Do(); }
};
static RegisterAction regAccX("AccelerateToX", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<AccelerateTo<0>>(p); });
static RegisterAction regAccXS("AccelerateToXByScale", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<AccelerateTo<1>>(p); });
static RegisterAction regAccY("AccelerateToY", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<AccelerateTo<2>>(p); });

class ActivateGameObjectDelay : public Action {
    POwner target; PBool activate; bool resetOnExit; PFloat delay; float timer = 0; GameObject* activated = nullptr; bool initial = false;
    void Do() {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) { initial = g->activeSelf; g->SetActive(activate.Value()); activated = g; Finish(); }
    }
public:
    explicit ActivateGameObjectDelay(const ParamReader& p) : target(p.Owner("gameObject")), activate(p.Bool("activate")), resetOnExit(p.PlainBool("resetOnExit")), delay(p.Float("delay")) {}
    void OnEnter() override { activated = nullptr; if (delay.Value() <= 0) Do(); else timer = delay.Value(); }
    void OnUpdate() override { if (timer > 0) timer -= W().deltaTime; else Do(); }
    void OnExit() override { if (activated && resetOnExit) activated->SetActive(initial); }
};
HK_ACTION(ActivateGameObjectDelay);

class AnimateRigidBody2DPositionToV2 : public EaseBase {
    POwner target; PVec2 to; PFloat toX, toY; bool finishInNextStep = false; GameObject* g = nullptr; Vec2 from, dest;
    void Apply(Vec2 v) { g->SetPosition({v.x, v.y, g->Position().z}); }
public:
    explicit AnimateRigidBody2DPositionToV2(const ParamReader& p) : EaseBase(p), target(p.Owner("GameObject")), to(p.Vector2("ToValue")), toX(p.Float("ToX")), toY(p.Float("ToY")) {}
    void OnEnter() override {
        EaseBase::OnEnter();
        g = fsm->GetOwnerDefaultTarget(target);
        if (!g || !g->Get<Rigidbody2D>()) { g = nullptr; return; }
        from = {g->Position().x, g->Position().y};
        dest = !to.IsNone() ? to.Value() : Vec2{toX.Value(), toY.Value()};
        fromFloats = {from.x, from.y}; toFloats = {dest.x, dest.y}; resultFloats.assign(2, 0);
        finishInNextStep = false;
    }
    void OnUpdate() override {
        if (!g) return;
        EaseBase::OnUpdate();
        if (isRunning) Apply({resultFloats[0], resultFloats[1]});
        if (finishInNextStep) { Finish(); fsm->Event(finishEvent); }
        if (finishAction && !finishInNextStep) { Apply(!reverse.IsNone() && reverse.Value() ? from : dest); finishInNextStep = true; }
    }
};
HK_ACTION(AnimateRigidBody2DPositionToV2);

class ConvertBoolToInt : public Action {
    PBool b; PInt i, f, t; bool every;
    void Do() { i.Set(b.Value() ? t.Value() : f.Value()); }
public:
    explicit ConvertBoolToInt(const ParamReader& p) : b(p.Bool("boolVariable")), i(p.Int("intVariable")), f(p.Int("falseValue")), t(p.Int("trueValue", 1)), every(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!every) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(ConvertBoolToInt);

class SetVelocity2dBool : public Action {
    POwner target; PBool active; PVec2 vector; PFloat x, y; bool every;
    void Do() {
        if (!active.Value() && !active.IsNone()) return;
        auto* rb = Body(fsm->GetOwnerDefaultTarget(target));
        if (!rb) return;
        Vec2 v = !vector.IsNone() ? vector.Value() : rb->velocity;
        if (!x.IsNone()) v.x = x.Value();
        if (!y.IsNone()) v.y = y.Value();
        rb->velocity = v;
    }
public:
    explicit SetVelocity2dBool(const ParamReader& p) : target(p.Owner("gameObject")), active(p.Bool("activeBool")), vector(p.Vector2("vector")), x(p.Float("x")), y(p.Float("y")), every(p.PlainBool("everyFrame")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override { Do(); if (!every) Finish(); }
    void OnFixedUpdate() override { Do(); if (!every) Finish(); }
};
HK_ACTION(SetVelocity2dBool);

class SpawnObjectFromGlobalPoolV2 : public Action {
    PGo prefab, spawnPoint; PVec3 position, rotation; PInt amount; PGo store, setParent;
public:
    explicit SpawnObjectFromGlobalPoolV2(const ParamReader& p) : prefab(p.Go("gameObject")), spawnPoint(p.Go("spawnPoint")), position(p.Vector3("position")),
        rotation(p.Vector3("rotation")), amount(p.Int("amount", 1)), store(p.Go("storeObject")), setParent(p.Go("setParent")) {}
    void OnEnter() override {
        if (GameObject* pf = prefab.Value()) {
            Vec3 at{}, euler{};
            if (GameObject* sp = spawnPoint.Value()) {
                at = sp->Position();
                if (!position.IsNone()) at = at + position.Value();
                euler = !rotation.IsNone() ? rotation.Value() : sp->EulerAngles();
            } else {
                if (!position.IsNone()) at = position.Value();
                if (!rotation.IsNone()) euler = rotation.Value();
            }
            for (int i = 1; i <= amount.Value(); i++) {
                GameObject* g = W().Spawn(pf, at, Quat{});
                if (!g) continue;
                g->SetEulerAngles(euler);
                store.Set(g);
                if (!setParent.IsNone()) if (GameObject* parent = setParent.Value()) g->SetParent(parent, true);
            }
        }
        Finish();
    }
};
HK_ACTION(SpawnObjectFromGlobalPoolV2);

// HeroController lock states (Hornet input/physics locks): the native player is never locked.
class HeroLockState : public Action {
public:
    explicit HeroLockState(const ParamReader&) {}
    void OnEnter() override { Finish(); }
};
HK_ACTION(HeroLockState);

class SpawnObjectFromGlobalPoolDelay : public Action {
    PGo prefab, spawnPoint; PVec3 position, rotation; PGo store; PFloat delayMin, delayMax; float timer = 0;
    void Spawn() {
        if (GameObject* pf = prefab.Value()) {
            Vec3 at{}, euler{};
            if (GameObject* sp = spawnPoint.Value()) {
                at = sp->Position();
                if (!position.IsNone()) at = at + position.Value();
                euler = !rotation.IsNone() ? rotation.Value() : sp->EulerAngles();
            } else {
                if (!position.IsNone()) at = position.Value();
                if (!rotation.IsNone()) euler = rotation.Value();
            }
            if (GameObject* g = W().Spawn(pf, at, Quat{})) { g->SetEulerAngles(euler); store.Set(g); }
        }
        Finish();
    }
public:
    explicit SpawnObjectFromGlobalPoolDelay(const ParamReader& p) : prefab(p.Go("gameObject")), spawnPoint(p.Go("spawnPoint")), position(p.Vector3("position")),
        rotation(p.Vector3("rotation")), store(p.Go("storeObject")), delayMin(p.Float("delayMin")), delayMax(p.Float("delayMax")) {}
    void OnEnter() override { timer = W().RandomRange(delayMin.Value(), delayMax.Value()); }
    void OnUpdate() override { if (timer > 0) timer -= W().deltaTime; else Spawn(); }
};
HK_ACTION(SpawnObjectFromGlobalPoolDelay);

// Hornet input listeners for abilities the native player does not have
// (Bind/cast and the like): they listen and never fire.
class ListenForHornetOnlyInput : public Action {
public:
    explicit ListenForHornetOnlyInput(const ParamReader&) {}
};
static RegisterAction regListenCast("ListenForCast", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<ListenForHornetOnlyInput>(p); });

// EnemyHitEffectsRegular origin and EnemyDeathEffectsRegular.SimulateDeath
// (corpse/blood bursts) are Silksong hit/death visuals not reproduced yet; the
// FSM timing they sit in is unaffected (both finish on entry in the source).
class FinishOnly : public Action {
public:
    explicit FinishOnly(const ParamReader&) {}
    void OnEnter() override { Finish(); }
};
static RegisterAction regHitOrigin("SetHitEffectOrigin", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<FinishOnly>(p); });
static RegisterAction regSimDeath("EnemyDeathEffectsRegular+SimulateDeath", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<FinishOnly>(p); });

class SendEventToRegisterV2 : public Action {
    PString name; POwner exclude;
public:
    explicit SendEventToRegisterV2(const ParamReader& p) : name(p.String("EventName")), exclude(p.Owner("ExcludeTarget")) {}
    void OnEnter() override {
        EventRegisterSendExcept(W(), name.Value(), fsm->GetOwnerDefaultTarget(exclude));
        Finish();
    }
};
HK_ACTION(SendEventToRegisterV2);

// PlayerData.GetVariable(name, type).Equals(expected): unset variables are the type's default.
class PlayerDataVariableTest : public Action {
    PString name; PFsmVar expected; std::string yes, no;
public:
    explicit PlayerDataVariableTest(const ParamReader& p) : name(p.String("VariableName")), expected(p.FsmVarP("ExpectedValue")), yes(p.Event("IsExpectedEvent")), no(p.Event("IsNotExpectedEvent")) {}
    void OnEnter() override {
        if (!name.IsNone()) {
            const json& v = W().playerData["pd:" + name.Value()];
            const Value e = expected.Get();
            bool match = false;
            switch (expected.type) {
                case VarType::Bool: match = (v.is_boolean() && v.get<bool>()) == e.b; break;
                case VarType::Int: case VarType::Enum: match = (v.is_number() ? v.get<int>() : 0) == e.i; break;
                case VarType::Float: match = (v.is_number() ? v.get<float>() : 0.f) == e.f; break;
                case VarType::String: match = (v.is_string() ? v.get<std::string>() : std::string()) == e.s; break;
                default: break;
            }
            fsm->Event(match ? yes : no);
        }
        Finish();
    }
};
HK_ACTION(PlayerDataVariableTest);

class ObjectIsNull : public Action {
    PObj target; std::string yes, no; PBool store;
public:
    explicit ObjectIsNull(const ParamReader& p) : target(p.Obj("Target")), yes(p.Event("trueEvent")), no(p.Event("falseEvent")), store(p.Bool("storeValue")) {}
    void OnEnter() override { const bool isNull = target.Value().empty(); store.Set(isNull); fsm->Event(isNull ? yes : no); Finish(); }
};
HK_ACTION(ObjectIsNull);

class EaseSpriteColor : public EaseBase {
    PGo target; PColor from, to; bool disableIfTransparent; bool finishInNextStep = false; SpriteRendererC* sr = nullptr;
public:
    explicit EaseSpriteColor(const ParamReader& p) : EaseBase(p), target(p.Go("target")), from(p.ColorP("fromValue")), to(p.ColorP("toValue")), disableIfTransparent(p.PlainBool("disableSpriteRendererIfTransparent")) {}
    void OnEnter() override {
        if (!target.Value()) return;
        sr = target.Value()->Get<SpriteRendererC>();
        Color c = from.Value();
        if (sr) {
            if (from.IsNone()) { c = sr->color; from.Set(c); } else sr->color = c;
            sr->enabled = true;
        }
        EaseBase::OnEnter();
        const Color t = to.Value();
        fromFloats = {c.r, c.g, c.b, c.a}; toFloats = {t.r, t.g, t.b, t.a}; resultFloats.assign(4, 0);
        finishInNextStep = false;
    }
    void OnUpdate() override {
        if (resultFloats.empty()) return;
        EaseBase::OnUpdate();
        if (isRunning && sr) sr->color = {resultFloats[0], resultFloats[1], resultFloats[2], resultFloats[3]};
        if (finishInNextStep) {
            if (disableIfTransparent && sr && sr->color.a == 0) sr->enabled = false;
            Finish();
            fsm->Event(finishEvent);
        }
        if (finishAction && !finishInNextStep) {
            if (sr) sr->color = !reverse.IsNone() && reverse.Value() ? from.Value() : to.Value();
            finishInNextStep = true;
        }
    }
};
HK_ACTION(EaseSpriteColor);

// Unity component reflection (AddComponent / GetProperty) used by audio
// low-pass rigs: no audio filters in the host; the actions complete.
class ReflectionNoOp : public Action {
public:
    explicit ReflectionNoOp(const ParamReader&) {}
    void OnEnter() override { Finish(); }
};
static RegisterAction regAddComponent("AddComponent", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<ReflectionNoOp>(p); });
static RegisterAction regGetProperty("GetProperty", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<ReflectionNoOp>(p); });

}  // namespace
}  // namespace nbl::hk
