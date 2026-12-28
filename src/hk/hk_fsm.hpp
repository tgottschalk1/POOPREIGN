#pragma once
// PlayMaker FSM interpreter. Semantics follow PlayMaker.dll as shipped with
// Hollow Knight (Fsm.cs / FsmState.cs): actions run in order on state entry,
// a transition requested by an action stops the remaining actions, events sent
// by an FSM to itself switch after the current action, FINISHED fires when all
// active actions finish, delayed events die on state exit, and so on.
#include "hk/hk_core.hpp"

namespace nbl::hk {

enum class VarType : uint8_t { Float, Int, Bool, String, Vector2, Vector3, Color, Rect, Quaternion,
                               GameObject, Object, Material, Texture, Array, Enum, Unknown };

struct Value {
    VarType type = VarType::Unknown;
    float f = 0;
    int i = 0;
    bool b = false;
    std::string s;     // String; Object/Material/Texture asset id
    Vec3 v;            // Vector2/Vector3
    Color c;
    Quat q;            // Quaternion; Rect stored as x,y,z(w),w(h)
    GameObject* go = nullptr;
    std::vector<Value> arr;
    VarType arrayType = VarType::Unknown;
};

struct Var {
    std::string name;
    bool inspector = false;
    Value value;
    // Silksong PlayMaker: a typed parameter bound to a same-named variable of another
    // type reads that variable converted (NamedVariable.CastVariable); writes stay local.
    Var* cast = nullptr;
};

struct EventData {
    Fsm* sentByFsm = nullptr;
    struct State* sentByState = nullptr;
    class Action* sentByAction = nullptr;
    GameObject* sentByGameObject = nullptr;
    bool boolData = false;
    int intData = 0;
    float floatData = 0;
    std::string stringData;
    Vec3 vectorData;
    GameObject* gameObjectData = nullptr;
};
EventData& CurrentEventData();
std::vector<Fsm*>& ExecutionStack();
Fsm* ExecutingFsm();

// --- Typed action parameters -------------------------------------------------
class Fsm;
struct ParamBase {
    Var* var = nullptr;
    bool none = false;
    bool IsNone() const { return none; }
};
struct PFloat : ParamBase { float c = 0; float Value() const; void Set(float x); };
struct PInt : ParamBase { int c = 0; int Value() const; void Set(int x); };
struct PBool : ParamBase { bool c = false; bool Value() const; void Set(bool x); };
struct PString : ParamBase { std::string c; const std::string& Value() const; void Set(const std::string& x); };
struct PVec2 : ParamBase { Vec2 c; Vec2 Value() const; void Set(Vec2 x); };
struct PVec3 : ParamBase { Vec3 c; Vec3 Value() const; void Set(Vec3 x); };
struct PColor : ParamBase { Color c; Color Value() const; void Set(Color x); };
struct PQuat : ParamBase { Quat c; Quat Value() const; void Set(Quat x); };
struct PRect : ParamBase { float c[4]{}; std::array<float, 4> Value() const; };
struct PGo : ParamBase { GameObject* c = nullptr; GameObject* Value() const; void Set(GameObject* g); };
struct PObj : ParamBase { std::string c; std::string typeName; const std::string& Value() const; void Set(const std::string& id); };
struct PEnum : ParamBase { int c = 0; int Value() const; void Set(int x); };
struct PArray : ParamBase { Value c; Value& Ref(); };
struct POwner { bool owner = true; PGo go; };
struct PEventTarget {
    int target = 0;  // Self, GameObject, GameObjectFSM, FSMComponent, BroadcastAll, HostFSM, SubFSMs
    PBool excludeSelf;
    POwner gameObject;
    PString fsmName;
    PBool sendToChildren;
    FsmComponent* fsmComponent = nullptr;
};
struct PFsmVar {
    VarType type = VarType::Unknown;
    std::string variableName;
    Var* var = nullptr;
    Value constant;
    Value Get() const { return var ? var->value : constant; }
    void Set(const Value& v) { if (var) var->value = v; else constant = v; }
};
struct PFunctionCall {
    std::string functionName, parameterType;
    PBool boolParameter; PInt intParameter; PFloat floatParameter; PString stringParameter;
    PVec2 vector2Parameter; PVec3 vector3Parameter; PGo gameObjectParameter; PObj objectParameter;
    PColor colorParameter; PEnum enumParameter;
};
struct PCurve {
    struct Key { float time, value, inTangent, outTangent; };
    std::vector<Key> keys;
    int preWrap = 2, postWrap = 2;
    float Evaluate(float t) const;
};

// Reads params from an action's exported JSON.
struct ParamReader {
    Fsm* fsm;
    const json& params;
    bool Has(const char* name) const { return params.contains(name); }
    const json& Raw(const char* name) const;
    PFloat Float(const char* name, float def = 0) const;
    PInt Int(const char* name, int def = 0) const;
    PBool Bool(const char* name, bool def = false) const;
    PString String(const char* name) const;
    PVec2 Vector2(const char* name) const;
    PVec3 Vector3(const char* name) const;
    PColor ColorP(const char* name) const;
    PQuat Quaternion(const char* name) const;
    PRect RectP(const char* name) const;
    PGo Go(const char* name) const;
    PObj Obj(const char* name) const;
    PEnum Enum(const char* name) const;
    PArray Array(const char* name) const;
    POwner Owner(const char* name) const;
    PEventTarget Target(const char* name) const;
    std::string Event(const char* name) const;  // "" = null event
    PFsmVar FsmVarP(const char* name) const;
    std::vector<PFsmVar> FsmVarArray(const char* name) const;
    PFunctionCall Call(const char* name) const;
    PCurve Curve(const char* name) const;
    // Plain (non-FSM) fields.
    bool PlainBool(const char* name, bool def = false) const;
    int PlainInt(const char* name, int def = 0) const;
    float PlainFloat(const char* name, float def = 0) const;
    std::string PlainString(const char* name) const;
    Vec3 PlainVec3(const char* name) const;
    Color PlainColor(const char* name) const;
    template <class T> std::vector<T> ArrayOf(const char* name, T (ParamReader::*one)(const json&) const) const;
    // Elements of a decoded array param (each element is a param object).
    std::vector<const json*> Elements(const char* name) const;
    PFloat FloatOf(const json& j) const;
    PInt IntOf(const json& j) const;
    PBool BoolOf(const json& j) const;
    PString StringOf(const json& j) const;
    PGo GoOf(const json& j) const;
    PObj ObjOf(const json& j) const;
    PVec3 Vector3Of(const json& j) const;
    std::string EventOf(const json& j) const;
};

// --- Actions -----------------------------------------------------------------
struct State;
class Action {
public:
    Fsm* fsm = nullptr;
    State* state = nullptr;
    std::string type;
    bool enabled = true, finished = false, active = false, entered = false;
    virtual ~Action() = default;
    virtual void Awake() {}
    virtual void OnEnter() {}
    virtual void OnUpdate() {}
    virtual void OnFixedUpdate() {}
    virtual void OnLateUpdate() {}
    virtual void OnExit() {}
    virtual bool Event(const std::string&) { return false; }
    virtual void DoTriggerEnter2D(Collider2D*) {}
    virtual void DoTriggerStay2D(Collider2D*) {}
    virtual void DoTriggerExit2D(Collider2D*) {}
    virtual void DoCollisionEnter2D(const Collision2D&) {}
    virtual void DoCollisionStay2D(const Collision2D&) {}
    virtual void DoCollisionExit2D(const Collision2D&) {}
    void Finish();
    GameObject* Owner() const;
    World& W() const;
    float DeltaTime() const;
};
using ActionFactory = std::function<std::unique_ptr<Action>(const ParamReader&)>;
std::unordered_map<std::string, ActionFactory>& ActionRegistry();
struct RegisterAction {
    RegisterAction(const char* name, ActionFactory f) { ActionRegistry()[name] = std::move(f); }
};
// Same-named Silksong actions whose source behaviour differs from Hollow Knight's.
std::unordered_map<std::string, ActionFactory>& SilksongActionRegistry();
struct RegisterSilksongAction {
    RegisterSilksongAction(const char* name, ActionFactory f) { SilksongActionRegistry()[name] = std::move(f); }
};
#define HK_ACTION(Name) \
    static ::nbl::hk::RegisterAction reg_##Name(#Name, [](const ::nbl::hk::ParamReader& p) -> std::unique_ptr<::nbl::hk::Action> { return std::make_unique<Name>(p); })

struct Transition {
    std::string event, to;
    State* toState = nullptr;
};

struct State {
    Fsm* fsm = nullptr;
    std::string name;
    bool sequence = false;
    std::vector<Transition> transitions;
    std::vector<std::unique_ptr<Action>> actions;
    std::vector<Action*> activeActions, finishedActions;
    bool active = false, finished = false;
    int loopCount = 0, activeActionIndex = 0;
    float stateTime = 0;
    void OnEnter();
    bool ActivateActions(int start);
    bool OnEvent(const std::string& e);
    void OnUpdate();
    void OnFixedUpdate();
    void OnLateUpdate();
    void OnExit();
    void FinishAction(Action* a) { finishedActions.push_back(a); }
    void RemoveFinishedActions();
    void CheckAllActionsFinished();
};

struct DelayedEvent {
    PEventTarget target;
    bool hasTarget = false;
    std::string event;
    float timer = 0, delay = 0;
    bool finished = false;
    int id = 0;
};

class Fsm {
public:
    FsmComponent* component = nullptr;
    GameObject* owner = nullptr;
    std::string name, startState;
    std::vector<std::unique_ptr<State>> states;
    std::unordered_map<std::string, State*> byName;
    std::vector<Transition> globalTransitions;
    std::unordered_map<std::string, std::unique_ptr<Var>> vars;  // key: type char + name
    State* activeState = nullptr;
    State* switchToState = nullptr;
    State* previousActiveState = nullptr;
    Transition* lastTransition = nullptr;
    bool activeStateEntered = false, started = false, finished = false, initialized = false;
    Fsm* hostFsm = nullptr;
    std::vector<Fsm*> subFsms;
    bool restartOnEnable = true, keepDelayedEvents = false, manualUpdate = false;
    bool handleFixedUpdate = false, handleLateUpdate = false;
    bool handleTriggerEnter2D = false, handleTriggerStay2D = false, handleTriggerExit2D = false;
    bool handleCollisionEnter2D = false, handleCollisionStay2D = false, handleCollisionExit2D = false;
    int maxLoopCount = 1000;
    std::vector<DelayedEvent> delayedEvents;
    int nextDelayedId = 1;
    std::vector<std::string> eventNames;
    // Physics info for actions.
    Collider2D* triggerCollider2D = nullptr;
    std::string trigger2dName, collision2dName;
    Collision2D collision2DInfo;
    struct RayInfo { bool hit = false; World::RayHit h; } lastRaycastHit2D;

    // Parameters naming a variable this FSM does not declare resolve to a
    // PlayMaker global of that name and type (FsmVariables.GetVariable).
    Var* FindVar(VarType type, const std::string& name, bool create = true, bool global = true);
    Var* FindAnyVar(const std::string& name);
    State* GetState(const std::string& n) const { auto it = byName.find(n); return it == byName.end() ? nullptr : it->second; }
    GameObject* GetOwnerDefaultTarget(const POwner& o) const { return o.owner ? owner : o.go.Value(); }
    bool IsSwitchingState() const { return switchToState != nullptr; }
    World& W() const;

    void Load(const json& def);
    void Init();
    void Start();
    void Update();
    void FixedUpdate();
    void LateUpdate();
    void OnEnable();
    void OnDisable();
    void Stop();
    void ProcessEvent(const std::string& e, const EventData* data = nullptr);
    void Event(const std::string& e);
    void Event(const PEventTarget& target, const std::string& e);
    int SendDelayed(const PEventTarget* target, const std::string& e, float delay);
    bool DelayedEventSent(int id) const;
    void UpdateDelayedEvents();
    void KillDelayedEvents() { delayedEvents.clear(); }
    void UpdateStateChanges();
    bool DoTransition(Transition& t, bool global);
    void SwitchState(State* to);
    void SetState(const std::string& n) { SwitchState(GetState(n)); }
    void GotoPreviousState() { if (previousActiveState) SwitchState(previousActiveState); }
    void EnterState(State* s);
    void ExitState(State* s);
    // Physics callbacks (PlayMaker proxy components).
    void OnTriggerEnter2D(Collider2D* other);
    void OnTriggerStay2D(Collider2D* other);
    void OnTriggerExit2D(Collider2D* other);
    void OnCollisionEnter2D(const Collision2D& c);
    void OnCollisionStay2D(const Collision2D& c);
    void OnCollisionExit2D(const Collision2D& c);
    std::string ActiveStateName() const { return activeState ? activeState->name : std::string(); }
    void LoadVariables(const json& vars, bool overrideOnly);  // also loads PlayMakerGlobals
};

// PlayMakerFSM component.
class FsmComponent : public Component {
public:
    std::string_view TypeName() const override { return "PlayMakerFSM"; }
    std::unique_ptr<Fsm> fsm;
    const json* def = nullptr;
    void Awake() override;
    void OnEnable() override;
    void Start() override;
    void Update() override;
    void FixedUpdate() override;
    void LateUpdate() override;
    void OnDisable() override;
    void OnDestroy() override;
    void OnTriggerEnter2D(Collider2D* c) override;
    void OnTriggerStay2D(Collider2D* c) override;
    void OnTriggerExit2D(Collider2D* c) override;
    void OnCollisionEnter2D(const Collision2D& c) override;
    void OnCollisionStay2D(const Collision2D& c) override;
    void OnCollisionExit2D(const Collision2D& c) override;
};

// Helpers shared by action files.
FsmComponent* FindFsm(GameObject* go, const std::string& fsmName);
void BroadcastToGameObject(Fsm* sender, GameObject* go, const std::string& e, bool children, bool excludeSelf);
void SendEventToGameObjectFsms(GameObject* go, const std::string& e);  // FSMUtility.SendEventToGameObject

}  // namespace nbl::hk
