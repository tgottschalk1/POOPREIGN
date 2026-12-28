// GameObject, Transform, spawning and iTween actions.
#include "hk/hk_action_util.hpp"

namespace nbl::hk {

float EaseValue(int type, float start, float end, float value);  // hk_actions_basic.cpp (PlayMaker ease set)

namespace {

// ---------------------------------------------------------------- activation / hierarchy
void SetActiveRecursively(GameObject* g, bool state) {
    g->SetActive(state);
    const auto kids = g->children;
    for (GameObject* c : kids) SetActiveRecursively(c, state);
}

class ActivateGameObject : public Action {
    POwner target; PBool activate, recursive; bool resetOnExit, everyFrame; GameObject* activated = nullptr;
    void Do() {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        if (!Alive(g)) return;
        if (recursive.Value()) SetActiveRecursively(g, activate.Value());
        else g->SetActive(activate.Value());
        activated = g;
    }
public:
    explicit ActivateGameObject(const ParamReader& p) : target(p.Owner("gameObject")), activate(p.Bool("activate")), recursive(p.Bool("recursive")), resetOnExit(p.PlainBool("resetOnExit")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
    void OnExit() override {
        if (!Alive(activated) || !resetOnExit) return;
        if (recursive.Value()) SetActiveRecursively(activated, !activate.Value());
        else activated->SetActive(!activate.Value());
    }
};
HK_ACTION(ActivateGameObject);

class ActivateAllChildren : public Action {
    PGo target; bool activate;
public:
    explicit ActivateAllChildren(const ParamReader& p) : target(p.Go("gameObject")), activate(p.PlainBool("activate")) {}
    void OnEnter() override {
        if (GameObject* g = target.Value()) {
            const auto kids = g->children;
            for (GameObject* c : kids) c->SetActive(activate);
        }
        Finish();
    }
};
HK_ACTION(ActivateAllChildren);

class FindChild : public Action {
    POwner target; PString childName; PGo store;
public:
    explicit FindChild(const ParamReader& p) : target(p.Owner("gameObject")), childName(p.String("childName")), store(p.Go("storeResult")) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) store.Set(g->Find(childName.Value()));
        Finish();
    }
};
HK_ACTION(FindChild);

class GetParent : public Action {
    POwner target; PGo store;
public:
    explicit GetParent(const ParamReader& p) : target(p.Owner("gameObject")), store(p.Go("storeResult")) {}
    void OnEnter() override {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        store.Set(Alive(g) ? g->parent : nullptr);
        Finish();
    }
};
HK_ACTION(GetParent);

class GetOwner : public Action {
    PGo store;
public:
    explicit GetOwner(const ParamReader& p) : store(p.Go("storeGameObject")) {}
    void OnEnter() override { store.Set(Owner()); Finish(); }
};
HK_ACTION(GetOwner);

class SetParent : public Action {
    POwner target; PGo parent; PBool resetPos, resetRot;
public:
    explicit SetParent(const ParamReader& p) : target(p.Owner("gameObject")), parent(p.Go("parent")), resetPos(p.Bool("resetLocalPosition")), resetRot(p.Bool("resetLocalRotation")) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) {
            g->SetParent(parent.Value(), true);
            if (resetPos.Value()) g->localPosition = {};
            if (resetRot.Value()) g->localRotation = {};
        }
        Finish();
    }
};
HK_ACTION(SetParent);

class DetachChildren : public Action {
    POwner target;
public:
    explicit DetachChildren(const ParamReader& p) : target(p.Owner("gameObject")) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) {
            const auto kids = g->children;
            for (GameObject* c : kids) c->SetParent(nullptr, true);
        }
        Finish();
    }
};
HK_ACTION(DetachChildren);

class FindGameObject : public Action {
    PString objectName, withTag; PGo store;
public:
    explicit FindGameObject(const ParamReader& p) : objectName(p.String("objectName")), withTag(p.String("withTag")), store(p.Go("store")) {}
    void OnEnter() override {
        const std::string tag = withTag.Value(), n = objectName.Value();
        if (n == "Knight" || n == "HeroController") store.Set(W().hero);
        else if (!tag.empty() && tag != "Untagged") {
            if (!n.empty()) {
                GameObject* found = nullptr;
                for (GameObject* g : W().FindAllWithTag(tag)) if (g->name == n) { found = g; break; }
                store.Set(found);
            } else store.Set(tag == "Player" ? W().hero : W().FindWithTag(tag));
        } else store.Set(W().FindByName(n));
        Finish();
    }
};
HK_ACTION(FindGameObject);

class FindClosest : public Action {
    POwner target; PString withTag; PBool ignoreOwner, mustBeVisible; PGo store; PFloat storeDistance; bool everyFrame;
    void Do() {
        GameObject* self = target.owner ? Owner() : target.go.Value();
        if (!self) return;
        std::vector<GameObject*> list = W().FindAllWithTag(withTag.Value());
        GameObject* best = nullptr;
        float d = 1e30f;
        for (GameObject* g : list) {
            if (ignoreOwner.Value() && g == Owner()) continue;
            const Vec3 v = self->Position() - g->Position();
            const float s = v.x * v.x + v.y * v.y + v.z * v.z;
            if (s < d) { d = s; best = g; }
        }
        store.Set(best);
        if (!storeDistance.IsNone()) storeDistance.Set(std::sqrt(d));
    }
public:
    explicit FindClosest(const ParamReader& p) : target(p.Owner("gameObject")), withTag(p.String("withTag")), ignoreOwner(p.Bool("ignoreOwner")), mustBeVisible(p.Bool("mustBeVisible")), store(p.Go("storeObject")), storeDistance(p.Float("storeDistance")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(FindClosest);

class SetTag : public Action {
    POwner target; PString tag;
public:
    explicit SetTag(const ParamReader& p) : target(p.Owner("gameObject")), tag(p.String("tag")) {}
    void OnEnter() override { if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) g->tag = tag.Value(); Finish(); }
};
HK_ACTION(SetTag);

class GetTag : public Action {
    PGo target; PString store; bool everyFrame;
public:
    explicit GetTag(const ParamReader& p) : target(p.Go("gameObject")), store(p.String("storeResult")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { if (GameObject* g = target.Value()) store.Set(g->tag); if (!everyFrame) Finish(); }
    void OnUpdate() override { if (GameObject* g = target.Value()) store.Set(g->tag); }
};
HK_ACTION(GetTag);

class GetTagCount : public Action {
    PString tag; PInt store;
public:
    explicit GetTagCount(const ParamReader& p) : tag(p.String("tag")), store(p.Int("storeResult")) {}
    void OnEnter() override { store.Set(int(W().FindAllWithTag(tag.Value()).size())); Finish(); }
};
HK_ACTION(GetTagCount);

class SetLayer : public Action {
    POwner target; int layer;
public:
    explicit SetLayer(const ParamReader& p) : target(p.Owner("gameObject")), layer(p.PlainInt("layer")) {}
    void OnEnter() override { if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) g->layer = layer; Finish(); }
};
HK_ACTION(SetLayer);

class HasComponent : public Action {
    POwner target; PString component; std::string trueEvent, falseEvent; PBool store; bool everyFrame;
    void Do() {
        GameObject* g = target.owner ? Owner() : target.go.Value();
        const bool has = g && g->GetByName(component.Value());
        if (!store.IsNone()) store.Set(has);
        fsm->Event(has ? trueEvent : falseEvent);
    }
public:
    explicit HasComponent(const ParamReader& p) : target(p.Owner("gameObject")), component(p.String("component")), trueEvent(p.Event("trueEvent")), falseEvent(p.Event("falseEvent")), store(p.Bool("store")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(HasComponent);

// ---------------------------------------------------------------- transform
class SetPosition : public Action {
    POwner target; PVec3 vector; PFloat x, y, z; int space; bool everyFrame, lateUpdate;
    void Do() {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        if (!g) return;
        Vec3 v = !vector.IsNone() ? vector.Value() : (space == 0 ? g->Position() : g->localPosition);
        if (!x.IsNone()) v.x = x.Value();
        if (!y.IsNone()) v.y = y.Value();
        if (!z.IsNone()) v.z = z.Value();
        if (space == 0) g->SetPosition(v); else g->localPosition = v;
    }
public:
    explicit SetPosition(const ParamReader& p) : target(p.Owner("gameObject")), vector(p.Vector3("vector")), x(p.Float("x")), y(p.Float("y")), z(p.Float("z")),
        space(p.PlainInt("space")), everyFrame(p.PlainBool("everyFrame")), lateUpdate(p.PlainBool("lateUpdate")) {}
    void Awake() override { if (lateUpdate) fsm->handleLateUpdate = true; }
    void OnEnter() override { if (!everyFrame && !lateUpdate) { Do(); Finish(); } }
    void OnUpdate() override { if (!lateUpdate) Do(); }
    void OnLateUpdate() override { if (lateUpdate) Do(); if (!everyFrame) Finish(); }
};
HK_ACTION(SetPosition);

class GetPosition : public Action {
    POwner target; PVec3 vector; PFloat x, y, z; int space; bool everyFrame;
    void Do() {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        if (!g) return;
        const Vec3 v = space == 0 ? g->Position() : g->localPosition;
        vector.Set(v); x.Set(v.x); y.Set(v.y); z.Set(v.z);
    }
public:
    explicit GetPosition(const ParamReader& p) : target(p.Owner("gameObject")), vector(p.Vector3("vector")), x(p.Float("x")), y(p.Float("y")), z(p.Float("z")), space(p.PlainInt("space")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(GetPosition);

class GetPosition2D : public Action {
    POwner target; PVec2 vector; PFloat x, y; int space; bool everyFrame;
    void Do() {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        if (!g) return;
        const Vec3 v = space == 0 ? g->Position() : g->localPosition;
        vector.Set({v.x, v.y}); x.Set(v.x); y.Set(v.y);
    }
public:
    explicit GetPosition2D(const ParamReader& p) : target(p.Owner("gameObject")), vector(p.Vector2("vector")), x(p.Float("x")), y(p.Float("y")), space(p.PlainInt("space")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(GetPosition2D);

class SetScale : public Action {
    POwner target; PVec3 vector; PFloat x, y, z; bool everyFrame, lateUpdate;
    void Do() {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        if (!g) return;
        Vec3 s = vector.IsNone() ? g->localScale : vector.Value();
        if (!x.IsNone()) s.x = x.Value();
        if (!y.IsNone()) s.y = y.Value();
        if (!z.IsNone()) s.z = z.Value();
        g->localScale = s;
    }
public:
    explicit SetScale(const ParamReader& p) : target(p.Owner("gameObject")), vector(p.Vector3("vector")), x(p.Float("x")), y(p.Float("y")), z(p.Float("z")), everyFrame(p.PlainBool("everyFrame")), lateUpdate(p.PlainBool("lateUpdate")) {}
    void Awake() override { if (lateUpdate) fsm->handleLateUpdate = true; }
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { if (!lateUpdate) Do(); }
    void OnLateUpdate() override { if (lateUpdate) Do(); if (!everyFrame) Finish(); }
};
HK_ACTION(SetScale);

class GetScale : public Action {
    POwner target; PVec3 vector; PFloat x, y, z; int space; bool everyFrame;
    void Do() {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        if (!g) return;
        const Vec3 s = space == 0 ? g->LossyScale() : g->localScale;
        vector.Set(s); x.Set(s.x); y.Set(s.y); z.Set(s.z);
    }
public:
    explicit GetScale(const ParamReader& p) : target(p.Owner("gameObject")), vector(p.Vector3("vector")), x(p.Float("xScale")), y(p.Float("yScale")), z(p.Float("zScale")), space(p.PlainInt("space")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(GetScale);

class FlipScale : public Action {
    POwner target; bool horizontal, vertical, everyFrame, lateUpdate;
    void Do() {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        if (!g) return;
        if (horizontal) g->localScale.x = -g->localScale.x;
        if (vertical) g->localScale.y = -g->localScale.y;
    }
public:
    explicit FlipScale(const ParamReader& p) : target(p.Owner("gameObject")), horizontal(p.PlainBool("flipHorizontally")), vertical(p.PlainBool("flipVertically")), everyFrame(p.PlainBool("everyFrame")), lateUpdate(p.PlainBool("lateUpdate")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { if (!lateUpdate) Do(); }
    void OnLateUpdate() override { if (lateUpdate) Do(); if (!everyFrame) Finish(); }
};
HK_ACTION(FlipScale);

class SetRotation : public Action {
    POwner target; PQuat quaternion; PVec3 vector; PFloat x, y, z; int space; bool everyFrame, lateUpdate;
    void Do() {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        if (!g) return;
        Vec3 e = !quaternion.IsNone() ? quaternion.Value().EulerAngles()
                 : (!vector.IsNone() ? vector.Value() : (space == 1 ? g->LocalEulerAngles() : g->EulerAngles()));
        if (!x.IsNone()) e.x = x.Value();
        if (!y.IsNone()) e.y = y.Value();
        if (!z.IsNone()) e.z = z.Value();
        if (space == 1) g->SetLocalEulerAngles(e); else g->SetEulerAngles(e);
    }
public:
    explicit SetRotation(const ParamReader& p) : target(p.Owner("gameObject")), quaternion(p.Quaternion("quaternion")), vector(p.Vector3("vector")), x(p.Float("xAngle")), y(p.Float("yAngle")), z(p.Float("zAngle")),
        space(p.PlainInt("space")), everyFrame(p.PlainBool("everyFrame")), lateUpdate(p.PlainBool("lateUpdate")) {}
    void Awake() override { if (lateUpdate) fsm->handleLateUpdate = true; }
    void OnEnter() override { if (!everyFrame && !lateUpdate) { Do(); Finish(); } }
    void OnUpdate() override { if (!lateUpdate) Do(); }
    void OnLateUpdate() override { if (lateUpdate) Do(); if (!everyFrame) Finish(); }
};
HK_ACTION(SetRotation);

class GetRotation : public Action {
    POwner target; PQuat quaternion; PVec3 vector; PFloat x, y, z; int space; bool everyFrame;
    void Do() {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        if (!g) return;
        const Vec3 e = space == 0 ? g->EulerAngles() : g->LocalEulerAngles();
        quaternion.Set(space == 0 ? g->Rotation() : Quat::Euler(e));
        vector.Set(e); x.Set(e.x); y.Set(e.y); z.Set(e.z);
    }
public:
    explicit GetRotation(const ParamReader& p) : target(p.Owner("gameObject")), quaternion(p.Quaternion("quaternion")), vector(p.Vector3("vector")), x(p.Float("xAngle")), y(p.Float("yAngle")), z(p.Float("zAngle")), space(p.PlainInt("space")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(GetRotation);

class SetRandomRotation : public Action {
    POwner target; PBool x, y, z;
public:
    explicit SetRandomRotation(const ParamReader& p) : target(p.Owner("gameObject")), x(p.Bool("x")), y(p.Bool("y")), z(p.Bool("z")) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) {
            Vec3 e = g->LocalEulerAngles();
            if (x.Value()) e.x = float(W().RandomRange(0, 360));
            if (y.Value()) e.y = float(W().RandomRange(0, 360));
            if (z.Value()) e.z = float(W().RandomRange(0, 360));
            g->SetLocalEulerAngles(e);
        }
        Finish();
    }
};
HK_ACTION(SetRandomRotation);

class Translate : public Action {
    POwner target; PVec3 vector; PFloat x, y, z; int space; bool perSecond, everyFrame, lateUpdate, fixedUpdate;
    void Do() {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        if (!g) return;
        Vec3 v = vector.IsNone() ? Vec3{x.Value(), y.Value(), z.Value()} : vector.Value();
        if (!x.IsNone()) v.x = x.Value();
        if (!y.IsNone()) v.y = y.Value();
        if (!z.IsNone()) v.z = z.Value();
        TranslateObject(g, perSecond ? v * DeltaTime() : v, space);
    }
public:
    explicit Translate(const ParamReader& p) : target(p.Owner("gameObject")), vector(p.Vector3("vector")), x(p.Float("x")), y(p.Float("y")), z(p.Float("z")), space(p.PlainInt("space")),
        perSecond(p.PlainBool("perSecond")), everyFrame(p.PlainBool("everyFrame")), lateUpdate(p.PlainBool("lateUpdate")), fixedUpdate(p.PlainBool("fixedUpdate")) {}
    void Awake() override { if (fixedUpdate) fsm->handleFixedUpdate = true; if (lateUpdate) fsm->handleLateUpdate = true; }
    void OnEnter() override { if (!everyFrame && !lateUpdate && !fixedUpdate) { Do(); Finish(); } }
    void OnUpdate() override { if (!lateUpdate && !fixedUpdate) Do(); }
    void OnLateUpdate() override { if (lateUpdate) Do(); if (!everyFrame) Finish(); }
    void OnFixedUpdate() override { if (fixedUpdate) Do(); if (!everyFrame) Finish(); }
};
HK_ACTION(Translate);

class Rotate : public Action {
    POwner target; PVec3 vector; PFloat x, y, z; int space; bool perSecond, everyFrame, lateUpdate, fixedUpdate;
    void Do() {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        if (!g) return;
        Vec3 v = vector.IsNone() ? Vec3{x.Value(), y.Value(), z.Value()} : vector.Value();
        if (!x.IsNone()) v.x = x.Value();
        if (!y.IsNone()) v.y = y.Value();
        if (!z.IsNone()) v.z = z.Value();
        RotateObject(g, perSecond ? v * DeltaTime() : v, space);
    }
public:
    explicit Rotate(const ParamReader& p) : target(p.Owner("gameObject")), vector(p.Vector3("vector")), x(p.Float("xAngle")), y(p.Float("yAngle")), z(p.Float("zAngle")), space(p.PlainInt("space")),
        perSecond(p.PlainBool("perSecond")), everyFrame(p.PlainBool("everyFrame")), lateUpdate(p.PlainBool("lateUpdate")), fixedUpdate(p.PlainBool("fixedUpdate")) {}
    void Awake() override { if (fixedUpdate) fsm->handleFixedUpdate = true; if (lateUpdate) fsm->handleLateUpdate = true; }
    void OnEnter() override { if (!everyFrame && !lateUpdate && !fixedUpdate) { Do(); Finish(); } }
    void OnUpdate() override { if (!lateUpdate && !fixedUpdate) Do(); }
    void OnLateUpdate() override { if (lateUpdate) Do(); if (!everyFrame) Finish(); }
    void OnFixedUpdate() override { if (fixedUpdate) Do(); if (!everyFrame) Finish(); }
};
HK_ACTION(Rotate);

class ObjectJitter : public Action {
    POwner target; PFloat x, y, z; PBool allowMovement; Vec3 start;
public:
    explicit ObjectJitter(const ParamReader& p) : target(p.Owner("gameObject")), x(p.Float("x")), y(p.Float("y")), z(p.Float("z")), allowMovement(p.Bool("allowMovement")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override { if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) start = g->Position(); }
    void OnFixedUpdate() override {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        if (!g) return;
        const Vec3 d{W().RandomRange(-x.Value(), x.Value()), W().RandomRange(-y.Value(), y.Value()), W().RandomRange(-z.Value(), z.Value())};
        if (allowMovement.Value()) TranslateObject(g, d, 1);
        else g->SetPosition(start + d);
    }
};
HK_ACTION(ObjectJitter);

class FaceObject : public Action {
    PGo a, b; PBool spriteFacesRight; bool playNew; PString newClip; bool resetFrame, everyFrame; float xScale = 1; Tk2dAnimator* anim = nullptr;
    void Do() {
        GameObject* ga = a.Value();
        GameObject* gb = b.Value();
        if (!ga || !gb) { Finish(); return; }
        Vec3 s = ga->localScale;
        auto flipTo = [&](float target) {
            if (!Approximately(s.x, target)) {
                s.x = target;
                if (resetFrame) anim->PlayFromFrame(0);
                if (playNew) anim->Play(newClip.Value());
            }
        };
        if (ga->Position().x < gb->Position().x) flipTo(spriteFacesRight.Value() ? xScale : -xScale);
        else flipTo(spriteFacesRight.Value() ? -xScale : xScale);
        ga->localScale.x = s.x;
    }
public:
    explicit FaceObject(const ParamReader& p) : a(p.Go("objectA")), b(p.Go("objectB")), spriteFacesRight(p.Bool("spriteFacesRight")), playNew(p.PlainBool("playNewAnimation")), newClip(p.String("newAnimationClip")),
        resetFrame(p.PlainBool("resetFrame", true)), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override {
        GameObject* ga = a.Value();
        if (!ga) { Finish(); return; }
        anim = ga->Get<Tk2dAnimator>();
        if (!anim) { Finish(); return; }
        xScale = std::abs(ga->localScale.x);
        Do();
        if (!everyFrame) Finish();
    }
    void OnUpdate() override { Do(); }
};
HK_ACTION(FaceObject);

class CheckTargetDirection : public Action {
    POwner target; PGo other; std::string above, below, right, left; PBool aboveB, belowB, rightB, leftB; bool everyFrame;
    void Do() {
        GameObject* s = fsm->GetOwnerDefaultTarget(target);
        GameObject* t = other.Value();
        if (!s || !t) return;
        const Vec3 a = s->Position(), b = t->Position();
        if (a.x < b.x) { fsm->Event(right); rightB.Set(true); } else rightB.Set(false);
        if (a.x > b.x) { fsm->Event(left); leftB.Set(true); } else leftB.Set(false);
        if (a.y < b.y) { fsm->Event(above); aboveB.Set(true); } else aboveB.Set(false);
        if (a.y > b.y) { fsm->Event(below); belowB.Set(true); } else belowB.Set(false);
    }
public:
    explicit CheckTargetDirection(const ParamReader& p) : target(p.Owner("gameObject")), other(p.Go("target")), above(p.Event("aboveEvent")), below(p.Event("belowEvent")), right(p.Event("rightEvent")), left(p.Event("leftEvent")),
        aboveB(p.Bool("aboveBool")), belowB(p.Bool("belowBool")), rightB(p.Bool("rightBool")), leftB(p.Bool("leftBool")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); if (!everyFrame) Finish(); }
};
HK_ACTION(CheckTargetDirection);

class SendEventByScale : public Action {
    POwner target; PEventTarget eventTarget; bool xScale; std::string positive, negative; int space;
public:
    explicit SendEventByScale(const ParamReader& p) : target(p.Owner("gameObject")), eventTarget(p.Target("eventTarget")), xScale(p.PlainBool("xScale")), positive(p.Event("positiveEvent")), negative(p.Event("negativeEvent")), space(p.PlainInt("space")) {}
    void OnEnter() override {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        if (!g) return;
        const Vec3 s = space == 0 ? g->LossyScale() : g->localScale;
        fsm->Event(eventTarget, (xScale ? s.x : s.y) > 0 ? positive : negative);
        Finish();
    }
};
HK_ACTION(SendEventByScale);

class GetDistance : public Action {
    POwner target; PGo other; PFloat store; bool everyFrame;
    void Do() {
        GameObject* a = fsm->GetOwnerDefaultTarget(target);
        GameObject* b = other.Value();
        if (a && b) store.Set((a->Position() - b->Position()).Length());
    }
public:
    explicit GetDistance(const ParamReader& p) : target(p.Owner("gameObject")), other(p.Go("target")), store(p.Float("storeResult")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(GetDistance);

class GetXDistance : public Action {
    POwner target; PGo other; PFloat store; bool everyFrame;
    void Do() {
        GameObject* a = target.owner ? Owner() : target.go.Value();
        GameObject* b = other.Value();
        if (a && b) store.Set(std::abs(a->Position().x - b->Position().x));
    }
public:
    explicit GetXDistance(const ParamReader& p) : target(p.Owner("gameObject")), other(p.Go("target")), store(p.Float("storeResult")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(GetXDistance);

class GetAngleToTarget2D : public Action {
    POwner target; PGo other; PFloat offsetX, offsetY, store; bool everyFrame;
    void Do() {
        GameObject* s = fsm->GetOwnerDefaultTarget(target);
        GameObject* t = other.Value();
        if (!s || !t) return;
        const float ox = offsetX.IsNone() ? 0 : offsetX.Value(), oy = offsetY.IsNone() ? 0 : offsetY.Value();
        float a = std::atan2(t->Position().y + oy - s->Position().y, t->Position().x + ox - s->Position().x) * kRad2Deg;
        while (a < 0) a += 360;
        store.Set(a);
    }
public:
    explicit GetAngleToTarget2D(const ParamReader& p) : target(p.Owner("gameObject")), other(p.Go("target")), offsetX(p.Float("offsetX")), offsetY(p.Float("offsetY")), store(p.Float("storeAngle")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); if (!everyFrame) Finish(); }
};
HK_ACTION(GetAngleToTarget2D);

// ---------------------------------------------------------------- spawning / destruction
Vec3 SpawnPoint(const PGo& spawnPoint, const PVec3& position, Vec3* euler, const PVec3* rotation, Vec3 defaultEuler) {
    Vec3 v{};
    Vec3 e = defaultEuler;
    if (GameObject* sp = spawnPoint.Value()) {
        v = sp->Position();
        if (!position.IsNone()) v = v + position.Value();
        if (rotation) e = !rotation->IsNone() ? rotation->Value() : sp->EulerAngles();
    } else {
        if (!position.IsNone()) v = position.Value();
        if (rotation && !rotation->IsNone()) e = rotation->Value();
    }
    if (euler) *euler = e;
    return v;
}

class SpawnObjectFromGlobalPool : public Action {
    PGo prefab, spawnPoint; PVec3 position, rotation; PGo store;
public:
    explicit SpawnObjectFromGlobalPool(const ParamReader& p) : prefab(p.Go("gameObject")), spawnPoint(p.Go("spawnPoint")), position(p.Vector3("position")), rotation(p.Vector3("rotation")), store(p.Go("storeObject")) {}
    void OnEnter() override {
        if (GameObject* pf = prefab.Value()) {
            Vec3 e;
            const Vec3 v = SpawnPoint(spawnPoint, position, &e, &rotation, {0, 1, 0});
            store.Set(W().Spawn(pf, v, Quat::Euler(e)));
        }
        Finish();
    }
};
HK_ACTION(SpawnObjectFromGlobalPool);

class SpawnObjectFromGlobalPoolOverTime : public Action {
    PGo prefab, spawnPoint; PVec3 position, rotation; PFloat frequency; float timer = 0;
protected:
    PFloat scaleMin, scaleMax; bool scaled = false;
public:
    explicit SpawnObjectFromGlobalPoolOverTime(const ParamReader& p) : prefab(p.Go("gameObject")), spawnPoint(p.Go("spawnPoint")), position(p.Vector3("position")), rotation(p.Vector3("rotation")), frequency(p.Float("frequency")),
        scaleMin(p.Float("scaleMin", 1)), scaleMax(p.Float("scaleMax", 1)), scaled(p.Has("scaleMin")) {}
    void OnUpdate() override {
        timer += W().deltaTime;
        if (timer < frequency.Value()) return;
        timer = 0;
        GameObject* pf = prefab.Value();
        if (!pf) return;
        Vec3 e;
        const Vec3 v = SpawnPoint(spawnPoint, position, &e, &rotation, {0, 1, 0});
        GameObject* g = W().Spawn(pf, v, Quat::Euler(e));
        if (g && scaled) {
            const float s = W().RandomRange(scaleMin.Value(), scaleMax.Value());
            if (s != 1) g->localScale = {s, s, s};
        }
    }
};
HK_ACTION(SpawnObjectFromGlobalPoolOverTime);
static RegisterAction regSpawnV2("SpawnObjectFromGlobalPoolOverTimeV2", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<SpawnObjectFromGlobalPoolOverTime>(p); });

class CreateObject : public Action {
    PGo prefab, spawnPoint; PVec3 position, rotation; PGo store;
public:
    explicit CreateObject(const ParamReader& p) : prefab(p.Go("gameObject")), spawnPoint(p.Go("spawnPoint")), position(p.Vector3("position")), rotation(p.Vector3("rotation")), store(p.Go("storeObject")) {}
    void OnEnter() override {
        if (GameObject* pf = prefab.Value()) {
            Vec3 e;
            const Vec3 v = SpawnPoint(spawnPoint, position, &e, &rotation, {});
            store.Set(W().Instantiate(pf, v, Quat::Euler(e)));
        }
        Finish();
    }
};
HK_ACTION(CreateObject);

// Fling helpers shared by the global-pool / instantiate variants.
void FlingOne(World& w, GameObject* g, float speedMin, float speedMax, float angleMin, float angleMax) {
    Rigidbody2D* rb = Body(g);
    if (!rb) return;
    const float s = w.RandomRange(speedMin, speedMax), a = w.RandomRange(angleMin, angleMax) * kDeg2Rad;
    rb->velocity = {s * std::cos(a), s * std::sin(a)};
}
void Vary(World& w, GameObject* g, bool hasX, float vx, bool hasY, float vy) {
    if (!hasX && !hasY) return;
    Vec3 p = g->Position();
    if (hasX) p.x += w.RandomRange(-vx, vx);
    if (hasY) p.y += w.RandomRange(-vy, vy);
    g->SetPosition(p);
}

class FlingObjectsFromGlobalPool : public Action {
    PGo prefab, spawnPoint; PVec3 position; PInt spawnMin, spawnMax; PFloat speedMin, speedMax, angleMin, angleMax, varX, varY; PString fsmName, fsmEvent; bool hasVarX, hasVarY;
public:
    explicit FlingObjectsFromGlobalPool(const ParamReader& p) : prefab(p.Go("gameObject")), spawnPoint(p.Go("spawnPoint")), position(p.Vector3("position")), spawnMin(p.Int("spawnMin")), spawnMax(p.Int("spawnMax")),
        speedMin(p.Float("speedMin")), speedMax(p.Float("speedMax")), angleMin(p.Float("angleMin")), angleMax(p.Float("angleMax")), varX(p.Float("originVariationX")), varY(p.Float("originVariationY")),
        fsmName(p.String("FSM")), fsmEvent(p.String("FSMEvent")), hasVarX(p.Has("originVariationX")), hasVarY(p.Has("originVariationY")) {}
    void OnEnter() override {
        if (GameObject* pf = prefab.Value()) {
            const Vec3 v = SpawnPoint(spawnPoint, position, nullptr, nullptr, {});
            const int n = W().RandomRange(spawnMin.Value(), spawnMax.Value() + 1);
            for (int i = 0; i < n; i++) {
                GameObject* g = W().Spawn(pf, v, Quat{});
                if (!g) continue;
                Vary(W(), g, hasVarX, varX.Value(), hasVarY, varY.Value());
                FlingOne(W(), g, speedMin.Value(), speedMax.Value(), angleMin.Value(), angleMax.Value());
                if (!fsmName.IsNone()) if (Fsm* f = LocateFsm(g, fsmName.Value())) f->Event(fsmEvent.Value());
            }
        }
        Finish();
    }
};
HK_ACTION(FlingObjectsFromGlobalPool);

class FlingObjectsFromGlobalPoolTime : public Action {
    PGo prefab, spawnPoint; PVec3 position; PFloat frequency; PInt spawnMin, spawnMax; PFloat speedMin, speedMax, angleMin, angleMax, varX, varY; bool hasVarX, hasVarY; float timer = 0;
public:
    explicit FlingObjectsFromGlobalPoolTime(const ParamReader& p) : prefab(p.Go("gameObject")), spawnPoint(p.Go("spawnPoint")), position(p.Vector3("position")), frequency(p.Float("frequency")), spawnMin(p.Int("spawnMin")), spawnMax(p.Int("spawnMax")),
        speedMin(p.Float("speedMin")), speedMax(p.Float("speedMax")), angleMin(p.Float("angleMin")), angleMax(p.Float("angleMax")), varX(p.Float("originVariationX")), varY(p.Float("originVariationY")),
        hasVarX(p.Has("originVariationX")), hasVarY(p.Has("originVariationY")) {}
    void OnEnter() override { timer = 0; }
    void OnUpdate() override {
        timer += W().deltaTime;
        if (timer < frequency.Value()) return;
        timer = 0;
        GameObject* pf = prefab.Value();
        if (!pf) return;
        const Vec3 v = SpawnPoint(spawnPoint, position, nullptr, nullptr, {});
        const int n = W().RandomRange(spawnMin.Value(), spawnMax.Value() + 1);
        for (int i = 0; i < n; i++) {
            GameObject* g = W().Spawn(pf, v, Quat{});
            if (!g) continue;
            Vary(W(), g, hasVarX, varX.Value(), hasVarY, varY.Value());
            FlingOne(W(), g, speedMin.Value(), speedMax.Value(), angleMin.Value(), angleMax.Value());
        }
    }
};
HK_ACTION(FlingObjectsFromGlobalPoolTime);

class FlingObjectsFromGlobalPoolVel : public Action {
    PGo prefab, spawnPoint; PVec3 position; PInt spawnMin, spawnMax; PFloat sxMin, sxMax, syMin, syMax, varX, varY; bool hasVarX, hasVarY;
public:
    explicit FlingObjectsFromGlobalPoolVel(const ParamReader& p) : prefab(p.Go("gameObject")), spawnPoint(p.Go("spawnPoint")), position(p.Vector3("position")), spawnMin(p.Int("spawnMin")), spawnMax(p.Int("spawnMax")),
        sxMin(p.Float("speedMinX")), sxMax(p.Float("speedMaxX")), syMin(p.Float("speedMinY")), syMax(p.Float("speedMaxY")), varX(p.Float("originVariationX")), varY(p.Float("originVariationY")),
        hasVarX(p.Has("originVariationX")), hasVarY(p.Has("originVariationY")) {}
    void OnEnter() override {
        if (GameObject* pf = prefab.Value()) {
            const Vec3 v = SpawnPoint(spawnPoint, position, nullptr, nullptr, {});
            const int n = W().RandomRange(spawnMin.Value(), spawnMax.Value() + 1);
            for (int i = 0; i < n; i++) {
                GameObject* g = W().Spawn(pf, v, Quat{});
                if (!g) continue;
                Vary(W(), g, hasVarX, varX.Value(), hasVarY, varY.Value());
                if (Rigidbody2D* rb = Body(g)) rb->velocity = {W().RandomRange(sxMin.Value(), sxMax.Value()), W().RandomRange(syMin.Value(), syMax.Value())};
            }
        }
        Finish();
    }
};
HK_ACTION(FlingObjectsFromGlobalPoolVel);

class SpawnRandomObjects : public Action {
protected:
    PGo prefab, spawnPoint; PVec3 position; PInt spawnMin, spawnMax; PFloat speedMin, speedMax, angleMin, angleMax, varX, varY; bool hasVarX, hasVarY;
    void Spawn() {
        GameObject* pf = prefab.Value();
        if (!pf) return;
        const Vec3 v = SpawnPoint(spawnPoint, position, nullptr, nullptr, {});
        const int n = W().RandomRange(spawnMin.Value(), spawnMax.Value() + 1);
        for (int i = 0; i < n; i++) {
            GameObject* g = W().Instantiate(pf, v, Quat{});
            if (!g) continue;
            Vary(W(), g, hasVarX, varX.Value(), hasVarY, varY.Value());
            FlingOne(W(), g, speedMin.Value(), speedMax.Value(), angleMin.Value(), angleMax.Value());
        }
    }
public:
    // SpawnRandomObjects/OverTime use one "originVariation" for both axes; V2 splits X/Y.
    explicit SpawnRandomObjects(const ParamReader& p) : prefab(p.Go("gameObject")), spawnPoint(p.Go("spawnPoint")), position(p.Vector3("position")), spawnMin(p.Int("spawnMin")), spawnMax(p.Int("spawnMax")),
        speedMin(p.Float("speedMin")), speedMax(p.Float("speedMax")), angleMin(p.Float("angleMin")), angleMax(p.Float("angleMax")),
        varX(p.Has("originVariationX") ? p.Float("originVariationX") : p.Float("originVariation")), varY(p.Has("originVariationY") ? p.Float("originVariationY") : p.Float("originVariation")),
        hasVarX(p.Has("originVariationX") || p.Has("originVariation")), hasVarY(p.Has("originVariationY") || p.Has("originVariation")) {}
    void OnEnter() override { Spawn(); Finish(); }
};
HK_ACTION(SpawnRandomObjects);
static RegisterAction regSpawnRandomV2("SpawnRandomObjectsV2", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<SpawnRandomObjects>(p); });

class SpawnRandomObjectsOverTime : public SpawnRandomObjects {
    PFloat frequency; float timer = 0;
public:
    explicit SpawnRandomObjectsOverTime(const ParamReader& p) : SpawnRandomObjects(p), frequency(p.Float("frequency")) {}
    void OnEnter() override {}
    void OnUpdate() override {
        timer += W().deltaTime;
        if (timer < frequency.Value()) return;
        timer = 0;
        Spawn();
    }
};
HK_ACTION(SpawnRandomObjectsOverTime);

class FlingObject : public Action {
    POwner target; PFloat speedMin, speedMax, angleMin, angleMax;
public:
    explicit FlingObject(const ParamReader& p) : target(p.Owner("flungObject")), speedMin(p.Float("speedMin")), speedMax(p.Float("speedMax")), angleMin(p.Float("angleMin")), angleMax(p.Float("angleMax")) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) FlingOne(W(), g, speedMin.Value(), speedMax.Value(), angleMin.Value(), angleMax.Value());
        Finish();
    }
};
HK_ACTION(FlingObject);

class FlingObjects : public Action {
    PGo container; PVec3 adjust; PBool randomise; PFloat speedMin, speedMax, angleMin, angleMax;
public:
    explicit FlingObjects(const ParamReader& p) : container(p.Go("containerObject")), adjust(p.Vector3("adjustPosition")), randomise(p.Bool("randomisePosition")), speedMin(p.Float("speedMin")), speedMax(p.Float("speedMax")), angleMin(p.Float("angleMin")), angleMax(p.Float("angleMax")) {}
    void OnEnter() override {
        if (GameObject* c = container.Value()) {
            const auto kids = c->children;
            for (GameObject* g : kids) {
                if (!Body(g)) continue;
                FlingOne(W(), g, speedMin.Value(), speedMax.Value(), angleMin.Value(), angleMax.Value());
                if (!adjust.IsNone()) {
                    const Vec3 a = adjust.Value();
                    if (randomise.Value()) g->SetPosition(g->Position() + Vec3{W().RandomRange(-a.x, a.x), W().RandomRange(-a.y, a.y), 0});
                    else g->SetPosition(g->Position() + a);
                }
            }
        }
        Finish();
    }
};
HK_ACTION(FlingObjects);

class RecycleSelf : public Action {
public:
    explicit RecycleSelf(const ParamReader&) {}
    void OnEnter() override { W().Recycle(Owner()); Finish(); }
};
HK_ACTION(RecycleSelf);

class DestroySelf : public Action {
    PBool detach;
public:
    explicit DestroySelf(const ParamReader& p) : detach(p.Bool("detachChildren")) {}
    void OnEnter() override {
        GameObject* g = Owner();
        if (detach.Value()) { const auto kids = g->children; for (GameObject* c : kids) c->SetParent(nullptr, true); }
        // Unity destroys at end of frame; finishing first keeps this FSM consistent.
        Finish();
        W().Destroy(g, 1e-6f);
    }
};
HK_ACTION(DestroySelf);

class DestroyObject : public Action {
    PGo target; PFloat delay; PBool detach;
public:
    explicit DestroyObject(const ParamReader& p) : target(p.Go("gameObject")), delay(p.Float("delay")), detach(p.Bool("detachChildren")) {}
    void OnEnter() override {
        if (GameObject* g = target.Value()) {
            W().Destroy(g, std::max(1e-6f, delay.Value()));
            if (detach.Value()) { const auto kids = g->children; for (GameObject* c : kids) c->SetParent(nullptr, true); }
        }
        Finish();
    }
};
HK_ACTION(DestroyObject);

// ---------------------------------------------------------------- iTween
// iTween.EaseType order differs from EaseFsmAction after `spring`.
float ITweenEase(int type, float a, float b, float t) {
    auto outBounce = [](float start, float end, float value) { return EaseValue(23, start, end, value); };
    switch (type) {
        case 23: { const float d = b - a; return d - outBounce(0, d, 1 - t) + a; }               // easeInBounce
        case 24: return outBounce(a, b, t);                                                         // easeOutBounce
        case 25: {                                                                                  // easeInOutBounce
            const float d = b - a;
            if (t < .5f) return (d - outBounce(0, d, 1 - t * 2)) * .5f + a;
            return outBounce(0, d, t * 2 - 1) * .5f + d * .5f + a;
        }
        case 26: return EaseValue(24, a, b, t);
        case 27: return EaseValue(25, a, b, t);
        case 28: return EaseValue(26, a, b, t);
        case 29: case 30: case 31: return EaseValue(27, a, b, t);
        case 32: return a;  // punch is not used by the bosses
        default: return EaseValue(type, a, b, t);
    }
}
// Per-object tween component (iTween.cs subset: move/scale/rotate/color).
class ITweenC : public Component {
public:
    std::string_view TypeName() const override { return "iTween"; }
    std::string type, method, name;
    int easeType = 21, loopType = 0, space = 0;
    float time = 1, delay = 0, runningTime = 0, percentage = 0, delayLeft = 0;
    bool useSpeed = false, isLocal = false, isRunning = false, reverse = false, started = false, loop = false, includeChildren = true, isChild = false;
    float speed = 0;
    Vec3 amount, to;
    std::string colorName = "_Color";
    float alpha = 1;
    Vec3 v0, v1, v2, v3;
    std::vector<std::pair<MaterialInst*, std::array<Color, 2>>> colors;
    std::function<void()> onStart, onComplete;
    void Generate() {
        GameObject* g = go;
        if (type == "move" && method == "to") {
            v0 = v1 = isLocal ? g->localPosition : g->Position();
            v1 = to;
            if (useSpeed) time = (v1 - v0).Length() / speed;
        } else if (type == "move" && method == "by") {
            v0 = v1 = v3 = g->Position();
            v1 = v0 + amount;
            if (useSpeed) time = (v1 - v0).Length() / speed;
        } else if (type == "scale" && method == "to") {
            v0 = g->localScale;
            v1 = to;
            if (useSpeed) time = (v1 - v0).Length() / speed;
        } else if (type == "scale" && method == "by") {
            v0 = g->localScale;
            v1 = {v0.x * amount.x, v0.y * amount.y, v0.z * amount.z};
            if (useSpeed) time = (v1 - v0).Length() / speed;
        } else if (type == "rotate" && method == "by") {
            v0 = v1 = v3 = g->EulerAngles();
            v1 = v0 + amount * 360.f;
            if (useSpeed) time = (v1 - v0).Length() / speed;
        } else if (type == "punch" && method == "position") {
            v1 = amount;
            v2 = v3 = Vec3{};
        } else if (type == "color") {
            colors.clear();
            auto collect = [&](std::vector<MaterialInst>& mats) {
                for (auto& m : mats) {
                    const Color c = m.GetColor(colorName);
                    Color target = c;
                    target.a = alpha;
                    colors.push_back({&m, {c, target}});
                }
            };
            if (auto* r = g->Get<MeshRendererC>()) collect(r->materials);
            else if (auto* s = g->Get<SpriteRendererC>()) collect(s->materials);
        }
    }
    void Apply() {
        GameObject* g = go;
        const float p = percentage;
        auto e = [&](float a, float b) { return ITweenEase(easeType, a, b, p); };
        if (type == "move" && method == "to") {
            Vec3 v{e(v0.x, v1.x), e(v0.y, v1.y), e(v0.z, v1.z)};
            if (p == 1) v = v1;
            if (isLocal) g->localPosition = v; else g->SetPosition(v);
        } else if (type == "move" && method == "by") {
            v2 = {e(v0.x, v1.x), e(v0.y, v1.y), e(v0.z, v1.z)};
            TranslateObject(g, v2 - v3, space);
            v3 = v2;
        } else if (type == "scale") {
            Vec3 v{e(v0.x, v1.x), e(v0.y, v1.y), e(v0.z, v1.z)};
            if (p == 1) v = v1;
            g->localScale = v;
        } else if (type == "rotate") {
            v2 = {e(v0.x, v1.x), e(v0.y, v1.y), e(v0.z, v1.z)};
            RotateObject(g, v2 - v3, space);
            v3 = v2;
        } else if (type == "punch") {
            // iTween.punch: amplitude * 2^(-10 t) * sin(t * 2pi / 0.3), zero at both ends.
            auto punch = [&](float amp) {
                if (p == 0 || p == 1) return 0.f;
                return amp * std::pow(2.f, -10.f * p) * std::sin(p * 6.2831853f / .3f);
            };
            auto axis = [&](float a) { return a > 0 ? punch(a) : a < 0 ? -punch(-a) : 0.f; };
            v2 = {axis(v1.x), axis(v1.y), axis(v1.z)};
            TranslateObject(g, v2 - v3, space);
            v3 = v2;
        } else if (type == "color") {
            for (auto& [m, c] : colors) {
                Color x{e(c[0].r, c[1].r), e(c[0].g, c[1].g), e(c[0].b, c[1].b), e(c[0].a, c[1].a)};
                if (p == 1) x = c[1];
                m->colors[colorName] = x;
            }
        }
    }
    void TweenStart() {
        if (onStart && !isChild) onStart();
        if (!loop) Generate();
        isRunning = true;
    }
    void Start() override {
        delayLeft = delay;
        if (delay <= 0) TweenStart();
    }
    void Update() override {
        if (!isRunning) {
            if (!started && delayLeft > 0) {
                delayLeft -= go->world->deltaTime;
                if (delayLeft <= 0) TweenStart();
            }
            return;
        }
        if (!reverse ? percentage < 1 : percentage > 0) {
            Apply();
            runningTime += go->world->deltaTime;
            percentage = reverse ? 1 - runningTime / time : runningTime / time;
        } else {
            isRunning = false;
            percentage = percentage > .5f ? 1.f : 0.f;
            Apply();
            if (loopType == 0) { Dispose(); if (onComplete && !isChild) onComplete(); return; }
            if (loopType == 1) { percentage = 0; runningTime = 0; Apply(); }
            else { reverse = !reverse; runningTime = 0; }
            loop = true;
            delayLeft = delay;
            if (delay <= 0) TweenStart();
            if (onComplete && !isChild) onComplete();
        }
    }
    void Dispose() { isRunning = false; enabled = false; disposed = true; }
    bool disposed = false;
};

ITweenC* AddTween(GameObject* g, const std::string& type, const std::string& method) {
    // ConflictCheck: a new tween of the same type replaces the running one.
    for (auto& c : g->components)
        if (auto* t = dynamic_cast<ITweenC*>(c.get()); t && !t->disposed && t->type == type) t->Dispose();
    auto t = std::make_unique<ITweenC>();
    t->go = g;
    t->type = type;
    t->method = method;
    ITweenC* raw = t.get();
    g->components.push_back(std::move(t));
    raw->awoken = true;
    raw->enabledActive = true;
    g->world->pendingStart.push_back(raw);
    return raw;
}
void StopTweens(GameObject* g, const std::string& type) {
    if (!Alive(g)) return;
    for (auto& c : g->components)
        if (auto* t = dynamic_cast<ITweenC*>(c.get()); t && !t->disposed && (type.empty() || (t->type + t->method).rfind(type, 0) == 0)) t->Dispose();
}

class ITweenAction : public Action {
protected:
    POwner target; PString id; PFloat time, delay, speed; int easeType, loopType; std::string startEvent, finishEvent; PBool realTime, stopOnExit, loopDontFinish;
    std::string tweenType;
    ITweenC* tween = nullptr;
    void Hook(ITweenC* t) {
        tween = t;
        t->name = id.IsNone() ? "" : id.Value();
        t->easeType = easeType;
        t->loopType = loopType;
        t->delay = delay.IsNone() ? 0.f : delay.Value();
        if (!speed.IsNone()) { t->useSpeed = true; t->speed = speed.Value(); }
        else t->time = time.IsNone() ? 1.f : time.Value();
        const bool looping = loopType != 0;
        const bool dontFinish = !loopDontFinish.IsNone() && loopDontFinish.Value();
        t->onStart = [this] { fsm->Event(startEvent); };
        t->onComplete = [this, looping, dontFinish] {
            if (looping && dontFinish) return;
            fsm->Event(finishEvent);
            Finish();
        };
    }
public:
    explicit ITweenAction(const ParamReader& p) : target(p.Owner("gameObject")), id(p.String("id")), time(p.Float("time")), delay(p.Float("delay")), speed(p.Float("speed")),
        easeType(p.PlainInt("easeType", 21)), loopType(p.PlainInt("loopType")), startEvent(p.Event("startEvent")), finishEvent(p.Event("finishEvent")),
        realTime(p.Bool("realTime")), stopOnExit(p.Bool("stopOnExit", true)), loopDontFinish(p.Bool("loopDontFinish", true)) {}
    void OnExit() override {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        if (tween) { tween->onStart = nullptr; tween->onComplete = nullptr; }
        if (g && (stopOnExit.IsNone() || stopOnExit.Value())) StopTweens(g, tweenType);
        tween = nullptr;
    }
};

class iTweenMoveTo : public ITweenAction {
    PGo transformPosition; PVec3 vectorPosition; int space;
public:
    explicit iTweenMoveTo(const ParamReader& p) : ITweenAction(p), transformPosition(p.Go("transformPosition")), vectorPosition(p.Vector3("vectorPosition")), space(p.PlainInt("space")) { tweenType = "move"; }
    void OnEnter() override {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        if (!g) return;
        Vec3 v = vectorPosition.IsNone() ? Vec3{} : vectorPosition.Value();
        if (GameObject* t = transformPosition.Value())
            v = (space == 0 || !g->parent) ? t->Position() + v : g->parent->LocalToWorld().Inverse().Point(t->Position()) + v;
        ITweenC* tw = AddTween(g, "move", "to");
        tw->to = v;
        tw->isLocal = space == 1;
        Hook(tw);
    }
};
HK_ACTION(iTweenMoveTo);

class iTweenMoveBy : public ITweenAction {
    PVec3 vector; int space;
public:
    explicit iTweenMoveBy(const ParamReader& p) : ITweenAction(p), vector(p.Vector3("vector")), space(p.PlainInt("space")) { tweenType = "move"; }
    void OnEnter() override {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        if (!g) return;
        ITweenC* tw = AddTween(g, "move", "by");
        tw->amount = vector.IsNone() ? Vec3{} : vector.Value();
        tw->space = space;
        Hook(tw);
    }
};
HK_ACTION(iTweenMoveBy);

class iTweenPunchPosition : public ITweenAction {
    PVec3 vector; int space;
public:
    explicit iTweenPunchPosition(const ParamReader& p) : ITweenAction(p), vector(p.Vector3("vector")), space(p.PlainInt("space")) { tweenType = "punch"; }
    void OnEnter() override {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        if (!g) return;
        ITweenC* tw = AddTween(g, "punch", "position");
        tw->amount = vector.IsNone() ? Vec3{} : vector.Value();
        tw->space = space;
        Hook(tw);
    }
};
HK_ACTION(iTweenPunchPosition);

class iTweenScaleTo : public ITweenAction {
    PGo transformScale; PVec3 vectorScale;
public:
    explicit iTweenScaleTo(const ParamReader& p) : ITweenAction(p), transformScale(p.Go("transformScale")), vectorScale(p.Vector3("vectorScale")) { tweenType = "scale"; }
    void OnEnter() override {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        if (!g) return;
        Vec3 v = vectorScale.IsNone() ? Vec3{} : vectorScale.Value();
        if (GameObject* t = transformScale.Value()) v = t->localScale + v;
        ITweenC* tw = AddTween(g, "scale", "to");
        tw->to = v;
        Hook(tw);
    }
};
HK_ACTION(iTweenScaleTo);

class iTweenScaleBy : public ITweenAction {
    PVec3 vector;
public:
    explicit iTweenScaleBy(const ParamReader& p) : ITweenAction(p), vector(p.Vector3("vector")) { tweenType = "scale"; }
    void OnEnter() override {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        if (!g) return;
        ITweenC* tw = AddTween(g, "scale", "by");
        tw->amount = vector.IsNone() ? Vec3{} : vector.Value();
        Hook(tw);
    }
};
HK_ACTION(iTweenScaleBy);

class iTweenRotateBy : public ITweenAction {
    PVec3 vector; int space;
public:
    explicit iTweenRotateBy(const ParamReader& p) : ITweenAction(p), vector(p.Vector3("vector")), space(p.PlainInt("space")) { tweenType = "rotate"; }
    void OnEnter() override {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        if (!g) return;
        ITweenC* tw = AddTween(g, "rotate", "by");
        tw->amount = vector.IsNone() ? Vec3{} : vector.Value();
        tw->space = space;
        Hook(tw);
    }
};
HK_ACTION(iTweenRotateBy);

class iTweenFadeTo : public ITweenAction {
    PFloat alpha; PBool includeChildren; PString namedColor;
    void Add(GameObject* g, bool child) {
        ITweenC* tw = AddTween(g, "color", "to");
        tw->alpha = alpha.Value();
        tw->colorName = namedColor.Value().empty() ? "_Color" : namedColor.Value();
        tw->isChild = child;
        if (!child) Hook(tw);
        else {
            tw->easeType = easeType;
            tw->loopType = loopType;
            tw->delay = delay.IsNone() ? 0.f : delay.Value();
            tw->time = time.Value();
        }
        if (includeChildren.IsNone() || includeChildren.Value())
            for (GameObject* c : g->children) Add(c, true);
    }
public:
    explicit iTweenFadeTo(const ParamReader& p) : ITweenAction(p), alpha(p.Float("alpha")), includeChildren(p.Bool("includeChildren", true)), namedColor(p.String("namedValueColor")) { tweenType = "color"; }
    void OnEnter() override {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        if (!g) return;
        Add(g, false);
    }
};
HK_ACTION(iTweenFadeTo);

}  // namespace

void StopAllTweens(GameObject* g) { StopTweens(g, {}); }
void ITweenMoveBy(GameObject* g, Vec3 amount, float time, int easeType) {
    ITweenC* t = AddTween(g, "move", "by");
    t->amount = amount;
    t->time = time;
    t->easeType = easeType;
}
void ITweenScaleTo(GameObject* g, Vec3 scale, float time, int easeType) {
    ITweenC* t = AddTween(g, "scale", "to");
    t->to = scale;
    t->time = time;
    t->easeType = easeType;
}

}  // namespace nbl::hk
