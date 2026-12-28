// PlayMaker action ports first needed by the second Godhome batch (Failed
// Champion, Grey Prince Zote, Sly, Sheo, God Tamer, Lost Kin, White Defender).
#include <algorithm>
#include <cmath>

#include "hk/hk_action_util.hpp"
#include "hk/hk_behaviours.hpp"

namespace nbl::hk {
namespace {

class Comment : public Action {
public:
    explicit Comment(const ParamReader&) {}
    void OnEnter() override { Finish(); }
};
HK_ACTION(Comment);

class SetRigidbodySimulated2D : public Action {
    POwner target; PBool simulated;
public:
    explicit SetRigidbodySimulated2D(const ParamReader& p) : target(p.Owner("gameObject")), simulated(p.Bool("isSimulated", true)) {}
    void OnEnter() override { if (Rigidbody2D* rb = Body(fsm->GetOwnerDefaultTarget(target))) rb->simulated = simulated.Value(); Finish(); }
};
HK_ACTION(SetRigidbodySimulated2D);

class SetPositionToObject : public Action {
    POwner target; PGo object; PFloat x, y, z;
public:
    explicit SetPositionToObject(const ParamReader& p) : target(p.Owner("gameObject")), object(p.Go("targetObject")), x(p.Float("xOffset")), y(p.Float("yOffset")), z(p.Float("zOffset")) {}
    void OnEnter() override {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        GameObject* to = object.Value();
        if (Alive(g) && !object.IsNone() && Alive(to)) {
            Vec3 at = to->Position();
            if (!x.IsNone()) at.x += x.Value();
            if (!y.IsNone()) at.y += y.Value();
            if (!z.IsNone()) at.z += z.Value();
            g->SetPosition(at);
        }
        Finish();
    }
};
HK_ACTION(SetPositionToObject);

class SetIsDead : public Action {
    POwner target; PBool value;
public:
    explicit SetIsDead(const ParamReader& p) : target(p.Owner("target")), value(p.Bool("setValue")) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) if (auto* h = g->Get<HealthManager>()) h->isDead = value.Value();
        Finish();
    }
};
HK_ACTION(SetIsDead);

class SetCollider2dIsTrigger : public Action {
    POwner target; PBool trigger; bool all;
public:
    explicit SetCollider2dIsTrigger(const ParamReader& p) : target(p.Owner("gameObject")), trigger(p.Bool("isTrigger")), all(p.PlainBool("setAllColliders")) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target); Alive(g)) {
            for (auto* c : g->GetAll<Collider2D>()) {
                c->isTrigger = trigger.Value();
                if (!all) break;
            }
        }
        Finish();
    }
};
HK_ACTION(SetCollider2dIsTrigger);

class SetAudioVolume : public Action {
    POwner target; PFloat volume; bool everyFrame;
    void Do() {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target); Alive(g) && !volume.IsNone())
            if (auto* a = g->Get<AudioSourceC>()) {
                a->volume = volume.Value();
                if (a->handle) W().host->SetSourceVolume(a->handle, a->volume);
            }
    }
public:
    explicit SetAudioVolume(const ParamReader& p) : target(p.Owner("gameObject")), volume(p.Float("volume", 1)), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(SetAudioVolume);

class SetAngularVelocity2d : public Action {
    POwner target; PFloat velocity; bool everyFrame; Rigidbody2D* rb = nullptr;
    void Do() { if (rb && !velocity.IsNone()) rb->angularVelocity = velocity.Value(); }
public:
    explicit SetAngularVelocity2d(const ParamReader& p) : target(p.Owner("gameObject")), velocity(p.Float("angularVelocity")), everyFrame(p.PlainBool("everyFrame")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override { rb = Body(fsm->GetOwnerDefaultTarget(target)); Do(); if (!everyFrame) Finish(); }
    void OnFixedUpdate() override { Do(); if (!everyFrame) Finish(); }
};
HK_ACTION(SetAngularVelocity2d);

class GetVector3XYZ : public Action {
    PVec3 vector; PFloat x, y, z; bool everyFrame;
    void Do() {
        const Vec3 v = vector.Value();
        if (!x.IsNone()) x.Set(v.x);
        if (!y.IsNone()) y.Set(v.y);
        if (!z.IsNone()) z.Set(v.z);
    }
public:
    explicit GetVector3XYZ(const ParamReader& p) : vector(p.Vector3("vector3Variable")), x(p.Float("storeX")), y(p.Float("storeY")), z(p.Float("storeZ")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(GetVector3XYZ);

class GetHPEveryFrame : public Action {
    POwner target; PInt store; HealthManager* health = nullptr;
public:
    explicit GetHPEveryFrame(const ParamReader& p) : target(p.Owner("target")), store(p.Int("storeValue")) {}
    void OnEnter() override { GameObject* g = fsm->GetOwnerDefaultTarget(target); health = Alive(g) ? g->Get<HealthManager>() : nullptr; }
    void OnUpdate() override { if (health && Alive(health->go) && !store.IsNone()) store.Set(health->hp); }
};
HK_ACTION(GetHPEveryFrame);

class GetCollision2dInfo : public Action {
    PGo hit; PVec3 relativeVelocity, contactPoint, contactNormal; PFloat relativeSpeed; PInt shapeCount; PString material;
public:
    explicit GetCollision2dInfo(const ParamReader& p) : hit(p.Go("gameObjectHit")), relativeVelocity(p.Vector3("relativeVelocity")), contactPoint(p.Vector3("contactPoint")),
        contactNormal(p.Vector3("contactNormal")), relativeSpeed(p.Float("relativeSpeed")), shapeCount(p.Int("shapeCount")), material(p.String("physics2dMaterialName")) {}
    void OnEnter() override {
        const Collision2D& c = fsm->collision2DInfo;
        if (c.collider) {
            hit.Set(c.gameObject);
            relativeSpeed.Set(c.relativeVelocity.Length());
            relativeVelocity.Set({c.relativeVelocity.x, c.relativeVelocity.y, 0});
            material.Set(std::string());
            shapeCount.Set(1);
            if (!c.contacts.empty()) {
                contactPoint.Set({c.contacts[0].point.x, c.contacts[0].point.y, 0});
                contactNormal.Set({c.contacts[0].normal.x, c.contacts[0].normal.y, 0});
            }
        }
        Finish();
    }
};
HK_ACTION(GetCollision2dInfo);

class FloatAddV2 : public Action {
    PFloat var, add; PBool activeBool; bool everyFrame, perSecond, fixedUpdate;
    void Do() {
        if (!activeBool.IsNone() && !activeBool.Value()) return;
        var.Set(var.Value() + (perSecond ? add.Value() * DeltaTime() : add.Value()));
    }
public:
    explicit FloatAddV2(const ParamReader& p) : var(p.Float("floatVariable")), add(p.Float("add")), activeBool(p.Bool("activeBool")),
        everyFrame(p.PlainBool("everyFrame")), perSecond(p.PlainBool("perSecond")), fixedUpdate(p.PlainBool("fixedUpdate")) {}
    void Awake() override { if (fixedUpdate) fsm->handleFixedUpdate = true; }
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { if (!fixedUpdate) Do(); }
    void OnFixedUpdate() override { if (fixedUpdate) Do(); }
};
HK_ACTION(FloatAddV2);

// Physics2D.IgnoreCollision between the target and the other object's EnemyPusher.
class EnemyPusherIgnore : public Action {
    POwner target; PGo other;
public:
    explicit EnemyPusherIgnore(const ParamReader& p) : target(p.Owner("target")), other(p.Go("other")) {}
    void OnEnter() override {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        GameObject* o = other.Value();
        if (Alive(g) && Alive(o)) {
            std::vector<GameObject*> stack{o};
            Collider2D* pusher = nullptr;
            while (!stack.empty() && !pusher) {
                GameObject* q = stack.back();
                stack.pop_back();
                if (q->GetByName("EnemyPusher")) pusher = q->Get<Collider2D>();
                for (GameObject* child : q->children) stack.push_back(child);
            }
            if (Collider2D* mine = g->Get<Collider2D>(); mine && pusher) W().IgnoreCollision(mine, pusher);
        }
        Finish();
    }
};
HK_ACTION(EnemyPusherIgnore);

class CreatePoolObjects : public Action {
    PGo prefab, pool; PVec3 position; PInt amount; PFloat varX, varY; bool hasVarX, hasVarY, deactivate;
public:
    explicit CreatePoolObjects(const ParamReader& p) : prefab(p.Go("gameObject")), pool(p.Go("pool")), position(p.Vector3("position")), amount(p.Int("amount")),
        varX(p.Float("originVariationX")), varY(p.Float("originVariationY")), hasVarX(p.Has("originVariationX")), hasVarY(p.Has("originVariationY")), deactivate(p.PlainBool("deactivate")) {}
    void OnEnter() override {
        GameObject* pf = prefab.Value();
        GameObject* parent = pool.Value();
        if (pf && Alive(parent)) {
            Vec3 at = parent->Position();
            if (!position.IsNone()) at = position.Value() + at;
            for (int i = 0; i < amount.Value(); i++) {
                GameObject* g = W().Instantiate(pf, at, Quat{});
                if (!g) continue;
                Vec3 p = g->Position();
                if (hasVarX) p.x += W().RandomRange(-varX.Value(), varX.Value());
                if (hasVarY) p.y += W().RandomRange(-varY.Value(), varY.Value());
                g->SetPosition(p);
                g->SetParent(parent, true);
                if (deactivate) g->SetActive(false);
            }
        }
        Finish();
    }
};
HK_ACTION(CreatePoolObjects);

class SpawnFromPool : public Action {
    PGo pool; PVec3 adjust; PInt spawnMin, spawnMax; PFloat speedMin, speedMax, angleMin, angleMax;
public:
    explicit SpawnFromPool(const ParamReader& p) : pool(p.Go("pool")), adjust(p.Vector3("adjustPosition")), spawnMin(p.Int("spawnMin")), spawnMax(p.Int("spawnMax")),
        speedMin(p.Float("speedMin")), speedMax(p.Float("speedMax")), angleMin(p.Float("angleMin")), angleMax(p.Float("angleMax")) {}
    void OnEnter() override {
        if (GameObject* parent = pool.Value(); Alive(parent)) {
            const int n = W().RandomRange(spawnMin.Value(), spawnMax.Value() + 1);
            for (int i = 0; i < n; i++) {
                if (parent->children.empty()) break;
                GameObject* g = parent->children[size_t(W().RandomRange(0, int(parent->children.size())))];
                g->SetActive(true);
                if (Rigidbody2D* rb = Body(g)) {
                    const float s = W().RandomRange(speedMin.Value(), speedMax.Value()), a = W().RandomRange(angleMin.Value(), angleMax.Value()) * kDeg2Rad;
                    rb->velocity = {s * std::cos(a), s * std::sin(a)};
                }
                if (!adjust.IsNone()) g->SetPosition(g->Position() + adjust.Value());
                g->SetParent(nullptr, true);
            }
        }
        Finish();
    }
};
HK_ACTION(SpawnFromPool);

class ConvertIntToString : public Action {
    PInt value; PString store; PString format; bool everyFrame;
    void Do() { store.Set(std::to_string(value.Value())); }
public:
    explicit ConvertIntToString(const ParamReader& p) : value(p.Int("intVariable")), store(p.String("stringVariable")), format(p.String("format")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(ConvertIntToString);

class ConvertIntToFloat : public Action {
    PInt value; PFloat store; bool everyFrame;
public:
    explicit ConvertIntToFloat(const ParamReader& p) : value(p.Int("intVariable")), store(p.Float("floatVariable")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { store.Set(float(value.Value())); if (!everyFrame) Finish(); }
    void OnUpdate() override { store.Set(float(value.Value())); }
};
HK_ACTION(ConvertIntToFloat);

class ConvertFloatToInt : public Action {
    PFloat value; PInt store; int rounding; bool everyFrame;  // RoundDown, RoundUp, Nearest
    void Do() {
        const float v = value.Value();
        store.Set(rounding == 0 ? int(std::floor(v)) : rounding == 1 ? int(std::ceil(v)) : int(std::nearbyint(v)));
    }
public:
    explicit ConvertFloatToInt(const ParamReader& p) : value(p.Float("floatVariable")), store(p.Int("intVariable")), rounding(p.PlainInt("rounding", 2)), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(ConvertFloatToInt);

// GameManager.GetCurrentMapZone: every Godhome boss scene is GODS_GLORY.
class CheckCurrentMapZone : public Action {
    PString zone; std::string equal, notEqual;
public:
    explicit CheckCurrentMapZone(const ParamReader& p) : zone(p.String("mapZone")), equal(p.Event("equalEvent")), notEqual(p.Event("notEqualEvent")) {}
    void OnEnter() override { fsm->Event(zone.Value() == "GODS_GLORY" ? equal : notEqual); Finish(); }
};
HK_ACTION(CheckCurrentMapZone);

// HealthManager.SendDeathEvent: OnDeath listeners (BossSceneController) without dying.
class SendHealthManagerDeathEvent : public Action {
    POwner target;
public:
    explicit SendHealthManagerDeathEvent(const ParamReader& p) : target(p.Owner("target")) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target); Alive(g))
            if (auto* h = g->Get<HealthManager>()) for (auto& f : std::vector(h->onDeath)) f();
        Finish();
    }
};
HK_ACTION(SendHealthManagerDeathEvent);

class EnableFSM : public Action {
    POwner target; PString fsmName; PBool enable, resetOnExit; FsmComponent* component = nullptr;
public:
    explicit EnableFSM(const ParamReader& p) : target(p.Owner("gameObject")), fsmName(p.String("fsmName")), enable(p.Bool("enable", true)), resetOnExit(p.Bool("resetOnExit", true)) {}
    void OnEnter() override {
        component = nullptr;
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target); Alive(g)) {
            for (auto* c : g->GetAll<FsmComponent>())
                if (fsmName.Value().empty() || (c->fsm && c->fsm->name == fsmName.Value())) { component = c; break; }
            if (component) SetComponentEnabled(component, enable.Value());
        }
        Finish();
    }
    void OnExit() override { if (component && Alive(component->go) && resetOnExit.Value()) SetComponentEnabled(component, !enable.Value()); }
};
HK_ACTION(EnableFSM);

class GetLayer : public Action {
    PGo object; PInt store; bool everyFrame;
    void Do() { if (GameObject* g = object.Value(); Alive(g)) store.Set(g->layer); }
public:
    explicit GetLayer(const ParamReader& p) : object(p.Go("gameObject")), store(p.Int("storeResult")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(GetLayer);

class GetName : public Action {
    PGo object; PString store; bool everyFrame;
    void Do() { GameObject* g = object.Value(); store.Set(Alive(g) ? g->name : std::string()); }
public:
    explicit GetName(const ParamReader& p) : object(p.Go("gameObject")), store(p.String("storeName")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(GetName);

class CompareNames : public Action {
    PString name; PArray strings; PEventTarget target; std::string trueEvent, falseEvent;
public:
    explicit CompareNames(const ParamReader& p) : name(p.String("name")), strings(p.Array("strings")), target(p.Target("target")), trueEvent(p.Event("trueEvent")), falseEvent(p.Event("falseEvent")) {}
    void OnEnter() override {
        const std::string n = name.Value();
        if (!name.IsNone() && !n.empty()) {
            bool found = false;
            for (const auto& v : strings.Ref().arr) if (n.find(v.s) != std::string::npos) { found = true; break; }
            fsm->Event(target, found ? trueEvent : falseEvent);
        }
        Finish();
    }
};
HK_ACTION(CompareNames);

// LimitSendEvents is not ported: every object passes the limit.
class CheckSendEventLimit : public Action {
    PGo object; PEventTarget target; std::string trueEvent;
public:
    explicit CheckSendEventLimit(const ParamReader& p) : object(p.Go("gameObject")), target(p.Target("target")), trueEvent(p.Event("trueEvent")) {}
    void OnEnter() override { if (Alive(object.Value())) fsm->Event(target, trueEvent); Finish(); }
};
HK_ACTION(CheckSendEventLimit);

// HitTaker.Hit: the target or up to three parents' HealthManager.
class TakeDamage : public Action {
    PGo target; PInt attackType, damage; PFloat direction, magnitude, multiplier; PBool ignoreInvulnerable;
public:
    explicit TakeDamage(const ParamReader& p) : target(p.Go("Target")), attackType(p.Int("AttackType")), damage(p.Int("DamageDealt")), direction(p.Float("Direction")),
        magnitude(p.Float("MagnitudeMultiplier", 1)), multiplier(p.Float("Multiplier", 1)), ignoreInvulnerable(p.Bool("IgnoreInvulnerable")) {}
    void OnEnter() override {
        GameObject* g = target.Value();
        for (int depth = 0; depth < 4 && Alive(g); depth++, g = g->parent) {
            if (auto* h = g->Get<HealthManager>()) {
                HitInstance hit;
                hit.source = fsm->owner;
                hit.attackType = AttackType(std::clamp(attackType.Value(), 0, 7));
                hit.damage = damage.Value();
                hit.direction = direction.Value();
                hit.magnitudeMultiplier = magnitude.IsNone() ? 1.f : magnitude.Value();
                hit.multiplier = multiplier.IsNone() ? 1.f : multiplier.Value();
                hit.ignoreInvulnerable = ignoreInvulnerable.Value();
                h->Hit(hit);
                break;
            }
        }
        Finish();
    }
};
HK_ACTION(TakeDamage);

// BossSceneController: ends the Godhome scene bossesDeadWaitTime after every
// listed HealthManager has sent OnDeath (scenes that list none end elsewhere,
// through EndGGBossScene). Stays a GenericBehaviour so data (heroSpawn) is kept.
class BossSceneControllerC : public GenericBehaviour {
    int bossesLeft = 0;
    float endTimer = -1;
    bool ended = false;
public:
    void Start() override {
        for (const auto& ref : JRefArray(data, "bosses"))
            if (GameObject* g = go->world->Resolve(ref, go))
                if (auto* h = g->Get<HealthManager>()) {
                    bossesLeft++;
                    h->onDeath.push_back([this] { if (--bossesLeft <= 0 && endTimer < 0 && !ended) endTimer = 0; });
                }
    }
    void Update() override {
        if (endTimer < 0 || ended) return;
        endTimer += go->world->deltaTime;
        if (endTimer < data.value("bossesDeadWaitTime", 5.f)) return;
        ended = true;
        go->world->host->BossSceneEnded();
    }
};

// DialogueBox: the overlay has no dialogue UI, so a started conversation
// finishes after a short beat (CONVO_FINISH to every FSM, as DialogueBox's
// end-of-conversation event reaches the waiting scene FSM).
class DialogueBoxC : public Component {
    float finishIn = -1;
public:
    std::string_view TypeName() const override { return "DialogueBox"; }
    bool Message(std::string_view method, const MessageArg&) override {
        if (method == "StartConversation") finishIn = 1.5f;
        return true;
    }
    void Update() override {
        if (finishIn < 0 || (finishIn -= go->world->deltaTime) > 0) return;
        finishIn = -1;
        for (FsmComponent* f : std::vector(go->world->fsmList))
            if (f->fsm) f->fsm->Event("CONVO_FINISH");
    }
};

const bool kBossSceneControllerRegistered = [] {
    BehaviourRegistry()["BossSceneController"] = [](GameObject*, const json& d) -> std::unique_ptr<Component> {
        auto c = std::make_unique<BossSceneControllerC>();
        c->type = "BossSceneController";
        c->data = d;
        return c;
    };
    BehaviourRegistry()["DialogueBox"] = [](GameObject*, const json&) -> std::unique_ptr<Component> { return std::make_unique<DialogueBoxC>(); };
    return true;
}();

}  // namespace
}  // namespace nbl::hk
