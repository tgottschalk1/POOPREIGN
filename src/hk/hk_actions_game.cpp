// Hollow Knight game-specific actions: health/damage hooks, PlayerData and
// Godhome checks, messaging, event registers and scene-flow stubs.
#include "hk/hk_action_util.hpp"
#include "hk/hk_behaviours.hpp"

namespace nbl::hk {
namespace {

MessageArg ArgOf(const PFunctionCall& c) {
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

class SendMessageA : public Action {
    POwner target; int delivery; PFunctionCall call;
public:
    explicit SendMessageA(const ParamReader& p) : target(p.Owner("gameObject")), delivery(p.PlainInt("delivery")), call(p.Call("functionCall")) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) {
            const MessageArg a = ArgOf(call);
            if (delivery == 0) g->SendMessage(call.functionName, a);
            else if (delivery == 1) g->SendMessageUpwards(call.functionName, a);
            else g->BroadcastMessage(call.functionName, a);
        }
        Finish();
    }
};
static RegisterAction regSendMessage("SendMessage", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<SendMessageA>(p); });

class CallMethodProper : public Action {
    POwner target; PString behaviour, method; std::vector<PFsmVar> parameters; PFsmVar storeResult;
public:
    explicit CallMethodProper(const ParamReader& p) : target(p.Owner("gameObject")), behaviour(p.String("behaviour")), method(p.String("methodName")), parameters(p.FsmVarArray("parameters")), storeResult(p.FsmVarP("storeResult")) {}
    void OnEnter() override {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        if (g) {
            if (Component* c = g->GetByName(behaviour.Value())) {
                MessageArg a;
                if (!parameters.empty()) {
                    const Value v = parameters[0].Get();
                    switch (parameters[0].type) {
                        case VarType::Bool: a.kind = MessageArg::Kind::Bool; a.b = v.b; break;
                        case VarType::Int: a.kind = MessageArg::Kind::Int; a.i = v.i; break;
                        case VarType::Float: a.kind = MessageArg::Kind::Float; a.f = v.f; break;
                        case VarType::String: a.kind = MessageArg::Kind::String; a.s = v.s; break;
                        case VarType::GameObject: a.kind = MessageArg::Kind::GameObject; a.go = v.go; break;
                        case VarType::Vector2: a.kind = MessageArg::Kind::Vector2; a.v = v.v; break;
                        case VarType::Vector3: a.kind = MessageArg::Kind::Vector3; a.v = v.v; break;
                        default: break;
                    }
                }
                c->Message(method.Value(), a);
            }
        }
        Finish();
    }
};
HK_ACTION(CallMethodProper);

class CallStaticMethod : public Action {
    PString className, method; bool everyFrame;
public:
    explicit CallStaticMethod(const ParamReader& p) : className(p.String("className")), method(p.String("methodName")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override {
        if (className.Value() == "FakeBat") FakeBatStatic(W(), method.Value());
        if (!everyFrame) Finish();
    }
};
HK_ACTION(CallStaticMethod);

class SetProperty : public Action {
public:
    explicit SetProperty(const ParamReader&) {}
    void OnEnter() override { Finish(); }
};
HK_ACTION(SetProperty);

// ---------------------------------------------------------------- hero / game manager
class GetHero : public Action {
    PGo store;
public:
    explicit GetHero(const ParamReader& p) : store(p.Go("storeResult")) {}
    void OnEnter() override { store.Set(W().hero); Finish(); }
};
HK_ACTION(GetHero);

json& PD(World& w, const std::string& key) { return w.playerData["pd:" + key]; }

class SetPlayerDataBool : public Action {
    PString name; PBool value;
public:
    explicit SetPlayerDataBool(const ParamReader& p) : name(p.String("boolName")), value(p.Bool("value")) {}
    void OnEnter() override { PD(W(), name.Value()) = value.Value(); Finish(); }
};
HK_ACTION(SetPlayerDataBool);

class SetPlayerDataInt : public Action {
    PString name; PInt value;
public:
    explicit SetPlayerDataInt(const ParamReader& p) : name(p.String("intName")), value(p.Int("value")) {}
    void OnEnter() override { PD(W(), name.Value()) = value.Value(); Finish(); }
};
HK_ACTION(SetPlayerDataInt);

class SetPlayerDataFloat : public Action {
    PString name; PFloat value;
public:
    explicit SetPlayerDataFloat(const ParamReader& p) : name(p.String("floatName")), value(p.Float("value")) {}
    void OnEnter() override { PD(W(), name.Value()) = value.Value(); Finish(); }
};
HK_ACTION(SetPlayerDataFloat);

class SetPlayerDataString : public Action {
    PString name, value;
public:
    explicit SetPlayerDataString(const ParamReader& p) : name(p.String("stringName")), value(p.String("value")) {}
    void OnEnter() override { PD(W(), name.Value()) = value.Value(); Finish(); }
};
HK_ACTION(SetPlayerDataString);

class GetPlayerDataInt : public Action {
    PString name; PInt store;
public:
    explicit GetPlayerDataInt(const ParamReader& p) : name(p.String("intName")), store(p.Int("storeValue")) {}
    void OnEnter() override {
        const json& v = PD(W(), name.Value());
        store.Set(v.is_number() ? v.get<int>() : 0);
        Finish();
    }
};
HK_ACTION(GetPlayerDataInt);

class GetPlayerDataString : public Action {
    PString name, store;
public:
    explicit GetPlayerDataString(const ParamReader& p) : name(p.String("stringName")), store(p.String("storeValue")) {}
    void OnEnter() override {
        const json& v = PD(W(), name.Value());
        store.Set(v.is_string() ? v.get<std::string>() : std::string());
        Finish();
    }
};
HK_ACTION(GetPlayerDataString);

class PlayerDataBoolTest : public Action {
    PString name; std::string isTrue, isFalse;
public:
    explicit PlayerDataBoolTest(const ParamReader& p) : name(p.String("boolName")), isTrue(p.Event("isTrue")), isFalse(p.Event("isFalse")) {}
    void OnEnter() override {
        const json& v = PD(W(), name.Value());
        fsm->Event(v.is_boolean() && v.get<bool>() ? isTrue : isFalse);
        Finish();
    }
};
HK_ACTION(PlayerDataBoolTest);

class PlayerDataIntAdd : public Action {
    PString name; PInt amount;
public:
    explicit PlayerDataIntAdd(const ParamReader& p) : name(p.String("intName")), amount(p.Int("amount")) {}
    void OnEnter() override {
        json& v = PD(W(), name.Value());
        v = (v.is_number() ? v.get<int>() : 0) + amount.Value();
        Finish();
    }
};
HK_ACTION(PlayerDataIntAdd);

// ---------------------------------------------------------------- Godhome / boss scene checks
class CheckFlag : public Action {
    std::string trueEvent, falseEvent; bool value;
public:
    CheckFlag(const ParamReader& p, bool v) : trueEvent(p.Event("trueEvent")), falseEvent(p.Event("falseEvent")), value(v) {}
    void OnEnter() override { fsm->Event(value ? trueEvent : falseEvent); Finish(); }
};
static RegisterAction regGGSeq("GGCheckIfBossSequence", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<CheckFlag>(p, false); });
static RegisterAction regGGFirst("GGCheckIfFirstBossScene", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<CheckFlag>(p, true); });
static RegisterAction regGGRush("GGCheckIsBossRushMode", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<CheckFlag>(p, false); });
static RegisterAction regGGList("GGCheckBossSequenceList", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<CheckFlag>(p, false); });

class GGCheckIfBossScene : public Action {
    std::string bossEvent, regularEvent;
public:
    explicit GGCheckIfBossScene(const ParamReader& p) : bossEvent(p.Event("bossSceneEvent")), regularEvent(p.Event("regularSceneEvent")) {}
    void OnEnter() override { fsm->Event(bossEvent); Finish(); }
};
HK_ACTION(GGCheckIfBossScene);

class CheckGGBossLevel : public Action {
    std::string notGG, level1, level2, level3;
public:
    explicit CheckGGBossLevel(const ParamReader& p) : notGG(p.Event("notGG")), level1(p.Event("level1")), level2(p.Event("level2")), level3(p.Event("level3")) {}
    void OnEnter() override {
        const int level = BossLevel(W());
        fsm->Event(level == 0 ? level1 : level == 1 ? level2 : level3);
        Finish();
    }
};
HK_ACTION(CheckGGBossLevel);

class GGWaitForBossSceneTransitionIn : public Action {
    std::string finishEvent;
public:
    explicit GGWaitForBossSceneTransitionIn(const ParamReader& p) : finishEvent(p.Event("finishEvent")) {}
    void OnEnter() override { fsm->Event(finishEvent); }
    void OnUpdate() override { fsm->Event(finishEvent); }
};
HK_ACTION(GGWaitForBossSceneTransitionIn);

class EndGGBossScene : public Action {
public:
    explicit EndGGBossScene(const ParamReader&) {}
    void OnEnter() override { W().host->BossSceneEnded(); Finish(); }
};
HK_ACTION(EndGGBossScene);

class WaitForHeroInPosition : public Action {
    std::string sendEvent;
public:
    explicit WaitForHeroInPosition(const ParamReader& p) : sendEvent(p.Event("sendEvent")) {}
    void OnEnter() override { Finish(); }
};
HK_ACTION(WaitForHeroInPosition);

class CheckSceneName : public Action {
    PString name; std::string equal, notEqual;
public:
    explicit CheckSceneName(const ParamReader& p) : name(p.String("sceneName")), equal(p.Event("equalEvent")), notEqual(p.Event("notEqualEvent")) {}
    void OnEnter() override {
        std::string scene = W().data.value("scene", std::string());
        if (scene.size() > 6 && scene.ends_with(".unity")) scene.resize(scene.size() - 6);
        fsm->Event(name.Value() == scene ? equal : notEqual);
        Finish();
    }
};
HK_ACTION(CheckSceneName);

#define HK_NOOP(Name)                                                   \
    class Name : public Action {                                        \
    public:                                                             \
        explicit Name(const ParamReader&) {}                            \
        void OnEnter() override { Finish(); }                           \
    };                                                                  \
    HK_ACTION(Name)
HK_NOOP(BeginSceneTransition);
HK_NOOP(VibrationPlayerPlay);
HK_NOOP(ShowGodfinderIcon);
HK_NOOP(HidePromptMarker);
HK_NOOP(ShowPromptMarker);
HK_NOOP(SendEnemyMessage);
#undef HK_NOOP

// Input listeners never see knight input here (the Nightreign player acts instead).
class ListenForInput : public Action {
    std::string isNotPressed; PBool isPressedBool; bool entryOnly;
public:
    explicit ListenForInput(const ParamReader& p) : isNotPressed(p.Event("isNotPressed")), isPressedBool(p.Bool("isPressedBool")), entryOnly(p.PlainBool("stateEntryOnly")) {}
    void OnEnter() override { Check(); if (entryOnly) Finish(); }
    void OnUpdate() override { Check(); }
    void Check() { fsm->Event(isNotPressed); if (!isPressedBool.IsNone()) isPressedBool.Set(false); }
};
static RegisterAction regListenAttack("ListenForAttack", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<ListenForInput>(p); });
static RegisterAction regListenUp("ListenForUp", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<ListenForInput>(p); });
static RegisterAction regListenDown("ListenForDown", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<ListenForInput>(p); });

// ---------------------------------------------------------------- health / damage components
class SetInvincible : public Action {
    POwner target; PBool invincible; PInt fromDirection;
public:
    explicit SetInvincible(const ParamReader& p) : target(p.Owner("target")), invincible(p.Bool("Invincible")), fromDirection(p.Int("InvincibleFromDirection")) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) if (auto* h = g->Get<HealthManager>()) {
            if (!invincible.IsNone()) h->isInvincible = invincible.Value();
            if (!fromDirection.IsNone()) h->invincibleFromDirection = fromDirection.Value();
        }
        Finish();
    }
};
HK_ACTION(SetInvincible);

class SetDamageHeroAmount : public Action {
    POwner target; PInt damage;
public:
    explicit SetDamageHeroAmount(const ParamReader& p) : target(p.Owner("target")), damage(p.Int("damageDealt")) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) if (auto* d = g->Get<DamageHero>(); d && !damage.IsNone()) d->damageDealt = damage.Value();
        Finish();
    }
};
HK_ACTION(SetDamageHeroAmount);

class SetHP : public Action {
    POwner target; PInt hp;
public:
    explicit SetHP(const ParamReader& p) : target(p.Owner("target")), hp(p.Int("hp")) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) if (auto* h = g->Get<HealthManager>(); h && !hp.IsNone()) h->hp = hp.Value();
        Finish();
    }
};
HK_ACTION(SetHP);

class GetHP : public Action {
    POwner target; PInt store;
public:
    explicit GetHP(const ParamReader& p) : target(p.Owner("target")), store(p.Int("storeValue")) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) if (auto* h = g->Get<HealthManager>(); h && !store.IsNone()) store.Set(h->hp);
        Finish();
    }
};
HK_ACTION(GetHP);

class SetRecoilSpeed : public Action {
    POwner target; PFloat speed;
public:
    explicit SetRecoilSpeed(const ParamReader& p) : target(p.Owner("target")), speed(p.Float("newRecoilSpeed")) {}
    void OnEnter() override {
        GameObject* g = target.owner ? Owner() : target.go.Value();
        if (g) if (auto* r = g->Get<Recoil>()) r->recoilSpeedBase = speed.Value();
        Finish();
    }
};
HK_ACTION(SetRecoilSpeed);

class FireGrimmBall : public Action {
    PGo stored; PFloat tweenY, force;
public:
    explicit FireGrimmBall(const ParamReader& p) : stored(p.Go("storedObject")), tweenY(p.Float("tweenY")), force(p.Float("force")) {}
    void OnEnter() override {
        if (GameObject* g = stored.Value()) if (auto* c = g->Get<GrimmballControl>()) {
            c->tweenY = tweenY.Value();
            c->force = force.Value();
            c->Fire();
        }
        Finish();
    }
};
HK_ACTION(FireGrimmBall);

class SpawnBlood : public Action {
protected:
    PGo spawnPoint; PVec3 position; PInt spawnMin, spawnMax; PFloat speedMin, speedMax, angleMin, angleMax; PColor colorOverride;
    void Spawn() {
        Vec3 at = position.Value();
        if (GameObject* sp = spawnPoint.Value()) at = at + sp->Position();
        SpawnBloodParticles(W(), at, spawnMin.Value(), spawnMax.Value(), speedMin.Value(), speedMax.Value(), angleMin.Value(), angleMax.Value(),
                            colorOverride.IsNone() ? nullptr : &colorOverride.c);
    }
public:
    explicit SpawnBlood(const ParamReader& p) : spawnPoint(p.Go("spawnPoint")), position(p.Vector3("position")), spawnMin(p.Int("spawnMin")), spawnMax(p.Int("spawnMax")),
        speedMin(p.Float("speedMin")), speedMax(p.Float("speedMax")), angleMin(p.Float("angleMin")), angleMax(p.Float("angleMax")), colorOverride(p.ColorP("colorOverride")) {
        if (!colorOverride.var) colorOverride.c = p.ColorP("colorOverride").Value();
    }
    void OnEnter() override { Spawn(); Finish(); }
};
HK_ACTION(SpawnBlood);

class SpawnBloodTime : public SpawnBlood {
    PFloat delay; float next = 0;
public:
    explicit SpawnBloodTime(const ParamReader& p) : SpawnBlood(p), delay(p.Float("delay", .1f)) {}
    void OnEnter() override {}
    void OnUpdate() override {
        if (W().time > next) { next = W().time + delay.Value(); Spawn(); }
    }
};
HK_ACTION(SpawnBloodTime);

// ---------------------------------------------------------------- EventRegister / FadeGroup / detectors
class SendEventToRegister : public Action {
    PString name;
public:
    explicit SendEventToRegister(const ParamReader& p) : name(p.String("eventName")) {}
    void OnEnter() override { EventRegisterSend(W(), name.Value()); Finish(); }
};
HK_ACTION(SendEventToRegister);

class AddEventRegister : public Action {
    POwner target; PString name;
public:
    explicit AddEventRegister(const ParamReader& p) : target(p.Owner("target")), name(p.String("eventName")) {}
    void OnEnter() override {
        if (!name.Value().empty()) if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) EventRegisterAdd(g, name.Value());
        Finish();
    }
};
HK_ACTION(AddEventRegister);

class FadeGroupUp : public Action {
    POwner target;
public:
    explicit FadeGroupUp(const ParamReader& p) : target(p.Owner("target")) {}
    void OnEnter() override {
        GameObject* g = target.owner ? Owner() : target.go.Value();
        if (g) if (auto* f = g->Get<FadeGroup>()) f->FadeUp();
        Finish();
    }
};
HK_ACTION(FadeGroupUp);

class FadeGroupDown : public Action {
    POwner target; PBool fast;
public:
    explicit FadeGroupDown(const ParamReader& p) : target(p.Owner("target")), fast(p.Bool("fast")) {}
    void OnEnter() override {
        GameObject* g = target.owner ? Owner() : target.go.Value();
        if (g) if (auto* f = g->Get<FadeGroup>()) { if (fast.Value()) f->FadeDownFast(); else f->FadeDown(); }
        Finish();
    }
};
HK_ACTION(FadeGroupDown);

class CheckAlertRangeByName : public Action {
    PBool store; std::string childName; bool everyFrame, silk; PString inEvent, outEvent; PEventTarget target;
    void Do() {
        const bool inside=AlertRangeHeroInRange(Owner(),childName);
        store.Set(inside);
        if(silk) {
            auto* child=Owner()->Find(childName);
            if(child && child->activeSelf) fsm->Event(target,inside?inEvent.Value():outEvent.Value());
        }
    }
public:
    explicit CheckAlertRangeByName(const ParamReader& p) : store(p.Bool("storeResult")), childName(p.PlainString(p.Has("alertRangeName")?"alertRangeName":"childName")), everyFrame(p.PlainBool("everyFrame")), silk(p.Has("alertRangeName")), inEvent(p.String("sendEvent")), outEvent(p.String("outOfRangeEvent")), target(p.Target("eventTarget")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(CheckAlertRangeByName);

class CheckCanSeeHero : public Action {
    PBool store; bool everyFrame;
    void Do() { store.Set(LineOfSightCanSeeHero(Owner())); }
public:
    explicit CheckCanSeeHero(const ParamReader& p) : store(p.Bool("storeResult")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(CheckCanSeeHero);

}  // namespace
}  // namespace nbl::hk
