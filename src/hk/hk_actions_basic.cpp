// PlayMaker logic, variable, maths and event actions (ports of the HK/PlayMaker
// sources; see extracted/hollow_knight/decompiled).
#include "hk/hk_action_util.hpp"

namespace nbl::hk {
namespace {

// ---------------------------------------------------------------- time/events
class Wait : public Action {
    PFloat time; std::string finishEvent; float timer = 0;
public:
    explicit Wait(const ParamReader& p) : time(p.Float("time")), finishEvent(p.Event("finishEvent")) {}
    void OnEnter() override {
        if (time.Value() <= 0) { fsm->Event(finishEvent); Finish(); }
        else timer = 0;
    }
    void OnUpdate() override {
        timer += W().deltaTime;
        if (timer >= time.Value()) { Finish(); fsm->Event(finishEvent); }
    }
};
HK_ACTION(Wait);

class WaitRandom : public Action {
    PFloat timeMin, timeMax; std::string finishEvent; float time = 0, timer = 0;
public:
    explicit WaitRandom(const ParamReader& p) : timeMin(p.Float("timeMin")), timeMax(p.Float("timeMax")), finishEvent(p.Event("finishEvent")) {}
    void OnEnter() override {
        time = W().RandomRange(timeMin.Value(), timeMax.Value());
        if (time <= 0) { fsm->Event(finishEvent); Finish(); }
        else timer = 0;
    }
    void OnUpdate() override {
        timer += W().deltaTime;
        if (timer >= time) { Finish(); fsm->Event(finishEvent); }
    }
};
HK_ACTION(WaitRandom);

class NextFrameEvent : public Action {
    std::string sendEvent;
public:
    explicit NextFrameEvent(const ParamReader& p) : sendEvent(p.Event("sendEvent")) {}
    void OnUpdate() override { Finish(); fsm->Event(sendEvent); }
};
HK_ACTION(NextFrameEvent);

class SendEventByName : public Action {
    PEventTarget target; PString sendEvent; PFloat delay; bool everyFrame; int delayed = 0;
public:
    explicit SendEventByName(const ParamReader& p) : target(p.Target("eventTarget")), sendEvent(p.String("sendEvent")), delay(p.Float("delay")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override {
        delayed = 0;
        if (delay.Value() < .001f) {
            fsm->Event(target, sendEvent.Value());
            if (!everyFrame) Finish();
        } else delayed = fsm->SendDelayed(&target, sendEvent.Value(), delay.Value());
    }
    void OnUpdate() override {
        if (!everyFrame) { if (!delayed || fsm->DelayedEventSent(delayed)) Finish(); }
        else fsm->Event(target, sendEvent.Value());
    }
};
HK_ACTION(SendEventByName);

class SendEvent : public Action {
    PEventTarget target; std::string sendEvent; PFloat delay; bool everyFrame; int delayed = 0;
public:
    explicit SendEvent(const ParamReader& p) : target(p.Target("eventTarget")), sendEvent(p.Event("sendEvent")), delay(p.Float("delay")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override {
        delayed = 0;
        if (delay.Value() < .001f) {
            fsm->Event(target, sendEvent);
            if (!everyFrame) Finish();
        } else delayed = fsm->SendDelayed(&target, sendEvent, delay.Value());
    }
    void OnUpdate() override {
        if (!everyFrame) { if (!delayed || fsm->DelayedEventSent(delayed)) Finish(); }
        else fsm->Event(target, sendEvent);
    }
};
HK_ACTION(SendEvent);

class SendRandomEvent : public Action {
    std::vector<std::string> events; std::vector<PFloat> weights; PFloat delay; int delayed = 0;
public:
    explicit SendRandomEvent(const ParamReader& p) : events(Events(p, "events")), weights(Floats(p, "weights")), delay(p.Float("delay")) {}
    void OnEnter() override {
        delayed = 0;
        if (!events.empty()) {
            const int i = RandomWeightedIndex(W(), weights);
            if (i != -1 && i < int(events.size())) {
                if (delay.Value() < .001f) { fsm->Event(events[i]); Finish(); }
                else delayed = fsm->SendDelayed(nullptr, events[i], delay.Value());
                return;
            }
        }
        Finish();
    }
    void OnUpdate() override { if (!delayed || fsm->DelayedEventSent(delayed)) Finish(); }
};
HK_ACTION(SendRandomEvent);

class SendRandomEventV2 : public Action {
    std::vector<std::string> events; std::vector<PFloat> weights; std::vector<PInt> tracking, eventMax;
public:
    explicit SendRandomEventV2(const ParamReader& p) : events(Events(p, "events")), weights(Floats(p, "weights")), tracking(Ints(p, "trackingInts")), eventMax(Ints(p, "eventMax")) {}
    void OnEnter() override {
        for (int guard = 0; guard < 10000; guard++) {
            const int i = RandomWeightedIndex(W(), weights);
            if (i != -1 && i < int(tracking.size()) && i < int(eventMax.size()) && tracking[i].Value() < eventMax[i].Value()) {
                const int value = tracking[i].Value() + 1;
                for (auto& t : tracking) t.Set(0);
                tracking[i].Set(value);
                fsm->Event(events[i]);
                break;
            }
        }
        Finish();
    }
};
HK_ACTION(SendRandomEventV2);

class SendRandomEventV3 : public Action {
    std::vector<std::string> events; std::vector<PFloat> weights; std::vector<PInt> tracking, eventMax, missed, missedMax; int loops = 0;
public:
    explicit SendRandomEventV3(const ParamReader& p) : events(Events(p, "events")), weights(Floats(p, "weights")), tracking(Ints(p, "trackingInts")),
        eventMax(Ints(p, "eventMax")), missed(Ints(p, "trackingIntsMissed")), missedMax(Ints(p, "missedMax")) {}
    void OnEnter() override {
        bool done = false, forced = false;
        int forcedIndex = 0;
        while (!done) {
            const int i = RandomWeightedIndex(W(), weights);
            if (i != -1) {
                for (size_t k = 0; k < missed.size() && k < missedMax.size(); k++)
                    if (missed[k].Value() >= missedMax[k].Value()) { forced = true; forcedIndex = int(k); }
                if (forced) {
                    done = true;
                    for (size_t k = 0; k < tracking.size(); k++) { tracking[k].Set(0); if (k < missed.size()) missed[k].Set(missed[k].Value() + 1); }
                    if (forcedIndex < int(missed.size())) missed[forcedIndex].Set(0);
                    if (forcedIndex < int(tracking.size())) tracking[forcedIndex].Set(1);
                    if (forcedIndex < int(events.size())) fsm->Event(events[forcedIndex]);
                } else if (i < int(tracking.size()) && i < int(eventMax.size()) && tracking[i].Value() < eventMax[i].Value()) {
                    const int value = tracking[i].Value() + 1;
                    for (size_t k = 0; k < tracking.size(); k++) { tracking[k].Set(0); if (k < missed.size()) missed[k].Set(missed[k].Value() + 1); }
                    tracking[i].Set(value);
                    if (i < int(missed.size())) missed[i].Set(0);
                    done = true;
                    fsm->Event(events[i]);
                }
            }
            if (++loops > 100) {
                if (!events.empty()) fsm->Event(events[0]);
                done = true;
                Finish();
            }
        }
        Finish();
    }
};
HK_ACTION(SendRandomEventV3);

class GotoPreviousState : public Action {
public:
    explicit GotoPreviousState(const ParamReader&) {}
    void OnEnter() override { fsm->GotoPreviousState(); Finish(); }
};
HK_ACTION(GotoPreviousState);

class GetEventSender : public Action {
    PGo sentBy;
public:
    explicit GetEventSender(const ParamReader& p) : sentBy(p.Go("sentByGameObject")) {}
    void OnEnter() override {
        Fsm* s = CurrentEventData().sentByFsm;
        sentBy.Set(s ? s->owner : nullptr);
        Finish();
    }
};
HK_ACTION(GetEventSender);

// ---------------------------------------------------------------- bool tests
class BoolTest : public Action {
    PBool b; std::string isTrue, isFalse; bool everyFrame;
public:
    explicit BoolTest(const ParamReader& p) : b(p.Bool("boolVariable")), isTrue(p.Event("isTrue")), isFalse(p.Event("isFalse")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { fsm->Event(b.Value() ? isTrue : isFalse); if (!everyFrame) Finish(); }
    void OnUpdate() override { fsm->Event(b.Value() ? isTrue : isFalse); }
};
HK_ACTION(BoolTest);

class BoolTestMulti : public Action {
    std::vector<PBool> vars, states; std::string trueEvent, falseEvent; PBool store; bool everyFrame;
    void Do() {
        if (vars.empty() || states.empty() || vars.size() != states.size()) return;
        bool flag = true;
        for (size_t i = 0; i < vars.size(); i++) if (vars[i].Value() != states[i].Value()) { flag = false; break; }
        store.Set(flag);
        fsm->Event(flag ? trueEvent : falseEvent);
    }
public:
    explicit BoolTestMulti(const ParamReader& p) : vars(Bools(p, "boolVariables")), states(Bools(p, "boolStates")), trueEvent(p.Event("trueEvent")), falseEvent(p.Event("falseEvent")), store(p.Bool("storeResult")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(BoolTestMulti);

class BoolAllTrue : public Action {
    std::vector<PBool> vars; std::string sendEvent; PBool store; bool everyFrame;
    void Do() {
        if (vars.empty()) return;
        bool flag = true;
        for (auto& v : vars) if (!v.Value()) { flag = false; break; }
        if (flag) fsm->Event(sendEvent);
        store.Set(flag);
    }
public:
    explicit BoolAllTrue(const ParamReader& p) : vars(Bools(p, "boolVariables")), sendEvent(p.Event("sendEvent")), store(p.Bool("storeResult")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(BoolAllTrue);

class BoolNoneTrue : public Action {
    std::vector<PBool> vars; std::string sendEvent; PBool store; bool everyFrame;
    void Do() {
        if (vars.empty()) return;
        bool flag = true;
        for (auto& v : vars) if (v.Value()) { flag = false; break; }
        if (flag) fsm->Event(sendEvent);
        store.Set(flag);
    }
public:
    explicit BoolNoneTrue(const ParamReader& p) : vars(Bools(p, "boolVariables")), sendEvent(p.Event("sendEvent")), store(p.Bool("storeResult")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(BoolNoneTrue);

class BoolFlip : public Action {
    PBool b;
public:
    explicit BoolFlip(const ParamReader& p) : b(p.Bool("boolVariable")) {}
    void OnEnter() override { b.Set(!b.Value()); Finish(); }
};
HK_ACTION(BoolFlip);

class BoolFlipEveryFrame : public Action {
    PBool b; bool everyFrame;
public:
    explicit BoolFlipEveryFrame(const ParamReader& p) : b(p.Bool("boolVariable")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { b.Set(!b.Value()); if (!everyFrame) Finish(); }
    void OnUpdate() override { b.Set(!b.Value()); }
};
HK_ACTION(BoolFlipEveryFrame);

class SetBoolValue : public Action {
    PBool var, value; bool everyFrame;
public:
    explicit SetBoolValue(const ParamReader& p) : var(p.Bool("boolVariable")), value(p.Bool("boolValue")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { var.Set(value.Value()); if (!everyFrame) Finish(); }
    void OnUpdate() override { var.Set(value.Value()); }
};
HK_ACTION(SetBoolValue);

// ---------------------------------------------------------------- compares
class FloatCompare : public Action {
    PFloat a, b, tolerance; std::string equal, less, greater; bool everyFrame;
    void Do() {
        if (std::abs(a.Value() - b.Value()) <= tolerance.Value()) fsm->Event(equal);
        else if (a.Value() < b.Value()) fsm->Event(less);
        else if (a.Value() > b.Value()) fsm->Event(greater);
    }
public:
    explicit FloatCompare(const ParamReader& p) : a(p.Float("float1")), b(p.Float("float2")), tolerance(p.Float("tolerance")), equal(p.Event("equal")), less(p.Event("lessThan")), greater(p.Event("greaterThan")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(FloatCompare);

class IntCompare : public Action {
    PInt a, b; std::string equal, less, greater; bool everyFrame;
    void Do() {
        if (a.Value() == b.Value()) fsm->Event(equal);
        else if (a.Value() < b.Value()) fsm->Event(less);
        else fsm->Event(greater);
    }
public:
    explicit IntCompare(const ParamReader& p) : a(p.Int("integer1")), b(p.Int("integer2")), equal(p.Event("equal")), less(p.Event("lessThan")), greater(p.Event("greaterThan")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(IntCompare);

class FloatInRange : public Action {
    PFloat v, lower, upper; PBool store; std::string trueEvent, falseEvent; bool everyFrame;
    void Do() {
        if (v.IsNone()) return;
        if (v.Value() <= upper.Value() && v.Value() >= lower.Value()) { store.Set(true); fsm->Event(trueEvent); }
        else { store.Set(false); fsm->Event(falseEvent); }
    }
public:
    explicit FloatInRange(const ParamReader& p) : v(p.Float("floatVariable")), lower(p.Float("lowerValue")), upper(p.Float("upperValue")), store(p.Bool("boolVariable")), trueEvent(p.Event("trueEvent")), falseEvent(p.Event("falseEvent")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(FloatInRange);

class FloatSwitch : public Action {
    PFloat v; std::vector<PFloat> lessThan; std::vector<std::string> events; bool everyFrame;
    void Do() {
        if (v.IsNone()) return;
        for (size_t i = 0; i < lessThan.size(); i++)
            if (v.Value() < lessThan[i].Value()) { if (i < events.size()) fsm->Event(events[i]); break; }
    }
public:
    explicit FloatSwitch(const ParamReader& p) : v(p.Float("floatVariable")), lessThan(Floats(p, "lessThan")), events(Events(p, "sendEvent")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(FloatSwitch);

class IntSwitch : public Action {
    PInt v; std::vector<PInt> compareTo; std::vector<std::string> events; bool everyFrame;
    void Do() {
        if (v.IsNone()) return;
        for (size_t i = 0; i < compareTo.size(); i++)
            if (v.Value() == compareTo[i].Value()) { if (i < events.size()) fsm->Event(events[i]); break; }
    }
public:
    explicit IntSwitch(const ParamReader& p) : v(p.Int("intVariable")), compareTo(Ints(p, "compareTo")), events(Events(p, "sendEvent")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(IntSwitch);

class FloatTestToBool : public Action {
    PFloat a, b, tolerance; PBool eq, lt, gt; bool everyFrame;
    void Do() {
        eq.Set(std::abs(a.Value() - b.Value()) <= tolerance.Value());
        lt.Set(a.Value() < b.Value());
        gt.Set(a.Value() > b.Value());
    }
public:
    explicit FloatTestToBool(const ParamReader& p) : a(p.Float("float1")), b(p.Float("float2")), tolerance(p.Float("tolerance")), eq(p.Bool("equalBool")), lt(p.Bool("lessThanBool")), gt(p.Bool("greaterThanBool")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(FloatTestToBool);

class IntTestToBool : public Action {
    PInt a, b; PBool eq, lt, gt; bool everyFrame;
    void Do() { eq.Set(a.Value() == b.Value()); lt.Set(a.Value() < b.Value()); gt.Set(a.Value() > b.Value()); }
public:
    explicit IntTestToBool(const ParamReader& p) : a(p.Int("int1")), b(p.Int("int2")), eq(p.Bool("equalBool")), lt(p.Bool("lessThanBool")), gt(p.Bool("greaterThanBool")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(IntTestToBool);

class StringCompare : public Action {
    PString a, b; std::string equal, notEqual; PBool store; bool everyFrame;
    void Do() {
        const bool flag = a.Value() == b.Value();
        store.Set(flag);
        if (flag && !equal.empty()) fsm->Event(equal);
        else if (!flag && !notEqual.empty()) fsm->Event(notEqual);
    }
public:
    explicit StringCompare(const ParamReader& p) : a(p.String("stringVariable")), b(p.String("compareTo")), equal(p.Event("equalEvent")), notEqual(p.Event("notEqualEvent")), store(p.Bool("storeResult")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(StringCompare);

class GameObjectIsNull : public Action {
    PGo g; std::string isNull, isNotNull; PBool store; bool everyFrame;
    void Do() { const bool flag = g.Value() == nullptr; store.Set(flag); fsm->Event(flag ? isNull : isNotNull); }
public:
    explicit GameObjectIsNull(const ParamReader& p) : g(p.Go("gameObject")), isNull(p.Event("isNull")), isNotNull(p.Event("isNotNull")), store(p.Bool("storeResult")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(GameObjectIsNull);

// ---------------------------------------------------------------- setters
#define HK_SETTER(Name, PType, Get, varName, valName)                                                          \
    class Name : public Action {                                                                                 \
        PType var, value; bool everyFrame;                                                                       \
    public:                                                                                                      \
        explicit Name(const ParamReader& p) : var(p.Get(varName)), value(p.Get(valName)), everyFrame(p.PlainBool("everyFrame")) {} \
        void OnEnter() override { var.Set(value.Value()); if (!everyFrame) Finish(); }                           \
        void OnUpdate() override { var.Set(value.Value()); }                                                     \
    };                                                                                                           \
    HK_ACTION(Name)
HK_SETTER(SetFloatValue, PFloat, Float, "floatVariable", "floatValue");
HK_SETTER(SetIntValue, PInt, Int, "intVariable", "intValue");
HK_SETTER(SetStringValue, PString, String, "stringVariable", "stringValue");
HK_SETTER(SetColorValue, PColor, ColorP, "colorVariable", "color");
HK_SETTER(SetVector3Value, PVec3, Vector3, "vector3Variable", "vector3Value");
HK_SETTER(SetGameObject, PGo, Go, "variable", "gameObject");
#undef HK_SETTER

class SetVector3XYZ : public Action {
    PVec3 var, value; PFloat x, y, z; bool everyFrame;
    void Do() {
        Vec3 v = var.Value();
        if (!value.IsNone()) v = value.Value();
        if (!x.IsNone()) v.x = x.Value();
        if (!y.IsNone()) v.y = y.Value();
        if (!z.IsNone()) v.z = z.Value();
        var.Set(v);
    }
public:
    explicit SetVector3XYZ(const ParamReader& p) : var(p.Vector3("vector3Variable")), value(p.Vector3("vector3Value")), x(p.Float("x")), y(p.Float("y")), z(p.Float("z")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(SetVector3XYZ);

class SetVector2XY : public Action {
    PVec2 var, value; PFloat x, y; bool everyFrame;
    void Do() {
        Vec2 v = var.Value();
        if (!value.IsNone()) v = value.Value();
        if (!x.IsNone()) v.x = x.Value();
        if (!y.IsNone()) v.y = y.Value();
        var.Set(v);
    }
public:
    explicit SetVector2XY(const ParamReader& p) : var(p.Vector2("vector2Variable")), value(p.Vector2("vector2Value")), x(p.Float("x")), y(p.Float("y")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(SetVector2XY);

class GetVector2XY : public Action {
    PVec2 v; PFloat x, y; bool everyFrame;
    void Do() { x.Set(v.Value().x); y.Set(v.Value().y); }
public:
    explicit GetVector2XY(const ParamReader& p) : v(p.Vector2("vector2Variable")), x(p.Float("storeX")), y(p.Float("storeY")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(GetVector2XY);

class Vector3AddXYZ : public Action {
    PVec3 var; PFloat x, y, z; bool everyFrame, perSecond;
    void Do() {
        Vec3 d{x.Value(), y.Value(), z.Value()};
        if (perSecond) d = d * DeltaTime();
        var.Set(var.Value() + d);
    }
public:
    explicit Vector3AddXYZ(const ParamReader& p) : var(p.Vector3("vector3Variable")), x(p.Float("addX")), y(p.Float("addY")), z(p.Float("addZ")), everyFrame(p.PlainBool("everyFrame")), perSecond(p.PlainBool("perSecond")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(Vector3AddXYZ);

class Vector3Lerp : public Action {
    PVec3 from, to, store; PFloat amount; bool everyFrame;
    void Do() {
        const float t = Clamp01(amount.Value());
        store.Set(from.Value() + (to.Value() - from.Value()) * t);
    }
public:
    explicit Vector3Lerp(const ParamReader& p) : from(p.Vector3("fromVector")), to(p.Vector3("toVector")), store(p.Vector3("storeResult")), amount(p.Float("amount")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(Vector3Lerp);

class GetColorRGBA : public Action {
    PColor c; PFloat r, g, b, a; bool everyFrame;
    void Do() { if (c.IsNone()) return; const Color x = c.Value(); r.Set(x.r); g.Set(x.g); b.Set(x.b); a.Set(x.a); }
public:
    explicit GetColorRGBA(const ParamReader& p) : c(p.ColorP("color")), r(p.Float("storeRed")), g(p.Float("storeGreen")), b(p.Float("storeBlue")), a(p.Float("storeAlpha")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(GetColorRGBA);

// ---------------------------------------------------------------- arithmetic
class FloatAdd : public Action {
    PFloat var, add; bool everyFrame, perSecond;
    void Do() { var.Set(var.Value() + (perSecond ? add.Value() * DeltaTime() : add.Value())); }
public:
    explicit FloatAdd(const ParamReader& p) : var(p.Float("floatVariable")), add(p.Float("add")), everyFrame(p.PlainBool("everyFrame")), perSecond(p.PlainBool("perSecond")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(FloatAdd);

class FloatSubtract : public Action {
    PFloat var, sub; bool everyFrame, perSecond;
    void Do() { var.Set(var.Value() - (perSecond ? sub.Value() * DeltaTime() : sub.Value())); }
public:
    explicit FloatSubtract(const ParamReader& p) : var(p.Float("floatVariable")), sub(p.Float("subtract")), everyFrame(p.PlainBool("everyFrame")), perSecond(p.PlainBool("perSecond")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(FloatSubtract);

class FloatMultiply : public Action {
    PFloat var, by; bool everyFrame;
public:
    explicit FloatMultiply(const ParamReader& p) : var(p.Float("floatVariable")), by(p.Float("multiplyBy")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { var.Set(var.Value() * by.Value()); if (!everyFrame) Finish(); }
    void OnUpdate() override { var.Set(var.Value() * by.Value()); }
};
HK_ACTION(FloatMultiply);

class FloatMultiplyV2 : public Action {
    PFloat var, by; bool everyFrame, fixedUpdate;
public:
    explicit FloatMultiplyV2(const ParamReader& p) : var(p.Float("floatVariable")), by(p.Float("multiplyBy")), everyFrame(p.PlainBool("everyFrame")), fixedUpdate(p.PlainBool("fixedUpdate")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override { var.Set(var.Value() * by.Value()); if (!everyFrame) Finish(); }
    void OnUpdate() override { if (!fixedUpdate) var.Set(var.Value() * by.Value()); }
    void OnFixedUpdate() override { if (fixedUpdate) var.Set(var.Value() * by.Value()); }
};
HK_ACTION(FloatMultiplyV2);

class FloatDivide : public Action {
    PFloat var, by; bool everyFrame;
public:
    explicit FloatDivide(const ParamReader& p) : var(p.Float("floatVariable")), by(p.Float("divideBy")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { var.Set(var.Value() / by.Value()); if (!everyFrame) Finish(); }
    void OnUpdate() override { var.Set(var.Value() / by.Value()); }
};
HK_ACTION(FloatDivide);

class FloatClamp : public Action {
    PFloat var, lo, hi; bool everyFrame;
    void Do() { var.Set(std::clamp(var.Value(), lo.Value(), std::max(lo.Value(), hi.Value()))); }
public:
    explicit FloatClamp(const ParamReader& p) : var(p.Float("floatVariable")), lo(p.Float("minValue")), hi(p.Float("maxValue")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(FloatClamp);

class FloatOperator : public Action {
    PFloat a, b, store; int op; bool everyFrame;
    void Do() {
        const float x = a.Value(), y = b.Value();
        switch (op) {
            case 0: store.Set(x + y); break;
            case 1: store.Set(x - y); break;
            case 2: store.Set(x * y); break;
            case 3: store.Set(x / y); break;
            case 4: store.Set(std::min(x, y)); break;
            case 5: store.Set(std::max(x, y)); break;
        }
    }
public:
    explicit FloatOperator(const ParamReader& p) : a(p.Float("float1")), b(p.Float("float2")), store(p.Float("storeResult")), op(p.PlainInt("operation")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(FloatOperator);

class IntAdd : public Action {
    PInt var, add; bool everyFrame;
public:
    explicit IntAdd(const ParamReader& p) : var(p.Int("intVariable")), add(p.Int("add")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { var.Set(var.Value() + add.Value()); if (!everyFrame) Finish(); }
    void OnUpdate() override { var.Set(var.Value() + add.Value()); }
};
HK_ACTION(IntAdd);

class IntAddV2 : public Action {
    PInt var, add; bool everyFrame;
public:
    explicit IntAddV2(const ParamReader& p) : var(p.Int("intVariable")), add(p.Int("add")), everyFrame(p.PlainBool("everyFrame")) {}
    void Awake() override { fsm->handleFixedUpdate = true; }
    void OnEnter() override { var.Set(var.Value() + add.Value()); if (!everyFrame) Finish(); }
    void OnFixedUpdate() override { var.Set(var.Value() + add.Value()); }
};
HK_ACTION(IntAddV2);

class IntOperator : public Action {
    PInt a, b, store; int op; bool everyFrame;
    void Do() {
        const int x = a.Value(), y = b.Value();
        switch (op) {
            case 0: store.Set(x + y); break;
            case 1: store.Set(x - y); break;
            case 2: store.Set(x * y); break;
            case 3: store.Set(y != 0 ? x / y : 0); break;
            case 4: store.Set(std::min(x, y)); break;
            case 5: store.Set(std::max(x, y)); break;
        }
    }
public:
    explicit IntOperator(const ParamReader& p) : a(p.Int("integer1")), b(p.Int("integer2")), store(p.Int("storeResult")), op(p.PlainInt("operation")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(IntOperator);

class IntClamp : public Action {
    PInt var, lo, hi; bool everyFrame;
    void Do() { var.Set(std::clamp(var.Value(), lo.Value(), std::max(lo.Value(), hi.Value()))); }
public:
    explicit IntClamp(const ParamReader& p) : var(p.Int("intVariable")), lo(p.Int("minValue")), hi(p.Int("maxValue")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(IntClamp);

class SetFloatToHighest : public Action {
    PFloat var, a, b; bool everyFrame;
public:
    explicit SetFloatToHighest(const ParamReader& p) : var(p.Float("floatVariable")), a(p.Float("value1")), b(p.Float("value2")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { var.Set(a.Value() > b.Value() ? a.Value() : b.Value()); if (!everyFrame) Finish(); }
    void OnUpdate() override { var.Set(a.Value() > b.Value() ? a.Value() : b.Value()); }
};
HK_ACTION(SetFloatToHighest);

class SetFloatToSmallest : public Action {
    PFloat var, a, b; bool everyFrame;
public:
    explicit SetFloatToSmallest(const ParamReader& p) : var(p.Float("floatVariable")), a(p.Float("value1")), b(p.Float("value2")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { var.Set(a.Value() < b.Value() ? a.Value() : b.Value()); if (!everyFrame) Finish(); }
    void OnUpdate() override { var.Set(a.Value() < b.Value() ? a.Value() : b.Value()); }
};
HK_ACTION(SetFloatToSmallest);

// ---------------------------------------------------------------- random
class RandomFloat : public Action {
    PFloat lo, hi, store;
public:
    explicit RandomFloat(const ParamReader& p) : lo(p.Float("min")), hi(p.Float("max")), store(p.Float("storeResult")) {}
    void OnEnter() override { store.Set(W().RandomRange(lo.Value(), hi.Value())); Finish(); }
};
HK_ACTION(RandomFloat);

class RandomFloatEither : public Action {
    PFloat a, b, store;
public:
    explicit RandomFloatEither(const ParamReader& p) : a(p.Float("value1")), b(p.Float("value2")), store(p.Float("storeResult")) {}
    void OnEnter() override { store.Set(W().RandomRange(0, 100) < 50 ? a.Value() : b.Value()); Finish(); }
};
HK_ACTION(RandomFloatEither);

class RandomlyFlipFloat : public Action {
    PFloat store;
public:
    explicit RandomlyFlipFloat(const ParamReader& p) : store(p.Float("storeResult")) {}
    void OnEnter() override { if (W().Random01() >= .5f) store.Set(-store.Value()); Finish(); }
};
HK_ACTION(RandomlyFlipFloat);

class RandomInt : public Action {
    PInt lo, hi, store; bool inclusive;
public:
    explicit RandomInt(const ParamReader& p) : lo(p.Int("min")), hi(p.Int("max")), store(p.Int("storeResult")), inclusive(p.PlainBool("inclusiveMax")) {}
    void OnEnter() override { store.Set(W().RandomRange(lo.Value(), hi.Value() + (inclusive ? 1 : 0))); Finish(); }
};
HK_ACTION(RandomInt);

class RandomBool : public Action {
    PBool store;
public:
    explicit RandomBool(const ParamReader& p) : store(p.Bool("storeResult")) {}
    void OnEnter() override { store.Set(W().RandomRange(0, 100) < 50); Finish(); }
};
HK_ACTION(RandomBool);

class SelectRandomString : public Action {
    std::vector<PString> strings; std::vector<PFloat> weights; PString store;
public:
    explicit SelectRandomString(const ParamReader& p) : strings(Strings(p, "strings")), weights(Floats(p, "weights")), store(p.String("storeString")) {}
    void OnEnter() override {
        if (!strings.empty()) {
            const int i = RandomWeightedIndex(W(), weights);
            if (i != -1 && i < int(strings.size())) store.Set(strings[i].Value());
        }
        Finish();
    }
};
HK_ACTION(SelectRandomString);

// ---------------------------------------------------------------- easing (EaseFsmAction)
}  // namespace
float EaseValue(int type, float start, float end, float value) {
    const float pi = kPi;
    switch (type) {
        case 0: { end -= start; return end * value * value + start; }
        case 1: { end -= start; return -end * value * (value - 2) + start; }
        case 2: { value /= .5f; end -= start; if (value < 1) return end / 2 * value * value + start; value -= 1; return -end / 2 * (value * (value - 2) - 1) + start; }
        case 3: { end -= start; return end * value * value * value + start; }
        case 4: { value -= 1; end -= start; return end * (value * value * value + 1) + start; }
        case 5: { value /= .5f; end -= start; if (value < 1) return end / 2 * value * value * value + start; value -= 2; return end / 2 * (value * value * value + 2) + start; }
        case 6: { end -= start; return end * value * value * value * value + start; }
        case 7: { value -= 1; end -= start; return -end * (value * value * value * value - 1) + start; }
        case 8: { value /= .5f; end -= start; if (value < 1) return end / 2 * value * value * value * value + start; value -= 2; return -end / 2 * (value * value * value * value - 2) + start; }
        case 9: { end -= start; return end * value * value * value * value * value + start; }
        case 10: { value -= 1; end -= start; return end * (value * value * value * value * value + 1) + start; }
        case 11: { value /= .5f; end -= start; if (value < 1) return end / 2 * value * value * value * value * value + start; value -= 2; return end / 2 * (value * value * value * value * value + 2) + start; }
        case 12: { end -= start; return -end * std::cos(value * (pi / 2)) + end + start; }
        case 13: { end -= start; return end * std::sin(value * (pi / 2)) + start; }
        case 14: { end -= start; return -end / 2 * (std::cos(pi * value) - 1) + start; }
        case 15: { end -= start; return end * std::pow(2.f, 10 * (value - 1)) + start; }
        case 16: { end -= start; return end * (-std::pow(2.f, -10 * value) + 1) + start; }
        case 17: { value /= .5f; end -= start; if (value < 1) return end / 2 * std::pow(2.f, 10 * (value - 1)) + start; value -= 1; return end / 2 * (-std::pow(2.f, -10 * value) + 2) + start; }
        case 18: { end -= start; return -end * (std::sqrt(1 - value * value) - 1) + start; }
        case 19: { value -= 1; end -= start; return end * std::sqrt(1 - value * value) + start; }
        case 20: { value /= .5f; end -= start; if (value < 1) return -end / 2 * (std::sqrt(1 - value * value) - 1) + start; value -= 2; return end / 2 * (std::sqrt(1 - value * value) + 1) + start; }
        case 22: {  // spring
            value = Clamp01(value);
            value = (std::sin(value * pi * (.2f + 2.5f * value * value * value)) * std::pow(1 - value, 2.2f) + value) * (1 + 1.2f * (1 - value));
            return start + (end - start) * value;
        }
        case 23: {  // bounce
            end -= start;
            if (value < .36363637f) return end * (7.5625f * value * value) + start;
            if (value < .72727275f) { value -= .54545456f; return end * (7.5625f * value * value + .75f) + start; }
            if (value < .9090909f) { value -= .8181818f; return end * (7.5625f * value * value + .9375f) + start; }
            value -= 21.f / 22.f;
            return end * (7.5625f * value * value + 63.f / 64.f) + start;
        }
        case 24: { end -= start; const float s = 1.70158f; return end * value * value * ((s + 1) * value - s) + start; }
        case 25: { const float s = 1.70158f; end -= start; value -= 1; return end * (value * value * ((s + 1) * value + s) + 1) + start; }
        case 26: {
            float s = 1.70158f; end -= start; value /= .5f;
            if (value < 1) { s *= 1.525f; return end / 2 * (value * value * ((s + 1) * value - s)) + start; }
            value -= 2; s *= 1.525f; return end / 2 * (value * value * ((s + 1) * value + s) + 2) + start;
        }
        case 27: {  // elastic
            end -= start;
            const float d = 1, p = d * .3f;
            if (value == 0) return start;
            if (value == 1) return start + end;
            const float a = end, s = p / 4;
            return a * std::pow(2.f, -10 * value) * std::sin((value * d - s) * (2 * pi) / p) + end + start;
        }
        default: return Lerp(start, end, Clamp01(value));
    }
}
namespace {

class EaseColor : public EaseBase {
    PColor from, to, var; bool finishInNextStep = false;
public:
    explicit EaseColor(const ParamReader& p) : EaseBase(p), from(p.ColorP("fromValue")), to(p.ColorP("toValue")), var(p.ColorP("colorVariable")) {}
    void OnEnter() override {
        EaseBase::OnEnter();
        const Color a = from.Value(), b = to.Value();
        fromFloats = {a.r, a.g, a.b, a.a};
        toFloats = {b.r, b.g, b.b, b.a};
        resultFloats.assign(4, 0);
        finishInNextStep = false;
        var.Set(a);
    }
    void OnUpdate() override {
        EaseBase::OnUpdate();
        if (!var.IsNone() && isRunning) var.Set({resultFloats[0], resultFloats[1], resultFloats[2], resultFloats[3]});
        if (finishInNextStep) { Finish(); fsm->Event(finishEvent); }
        if (finishAction && !finishInNextStep) {
            if (!var.IsNone()) var.Set((!reverse.IsNone() && reverse.Value()) ? from.Value() : to.Value());
            finishInNextStep = true;
        }
    }
};
HK_ACTION(EaseColor);

class EaseFloat : public EaseBase {
    PFloat from, to, var; bool finishInNextStep = false;
public:
    explicit EaseFloat(const ParamReader& p) : EaseBase(p), from(p.Float("fromValue")), to(p.Float("toValue")), var(p.Float("floatVariable")) {}
    void OnEnter() override {
        EaseBase::OnEnter();
        fromFloats = {from.Value()};
        toFloats = {to.Value()};
        resultFloats.assign(1, 0);
        finishInNextStep = false;
        var.Set(from.Value());
    }
    void OnUpdate() override {
        EaseBase::OnUpdate();
        if (!var.IsNone() && isRunning) var.Set(resultFloats[0]);
        if (finishInNextStep) { Finish(); fsm->Event(finishEvent); }
        if (finishAction && !finishInNextStep) {
            if (!var.IsNone()) var.Set((!reverse.IsNone() && reverse.Value()) ? from.Value() : to.Value());
            finishInNextStep = true;
        }
    }
};
HK_ACTION(EaseFloat);

// ---------------------------------------------------------------- cross-FSM variables
template <VarType T, class P, class Get>
class SetFsmVar : public Action {
    POwner target; PString fsmName, variableName; P setValue; bool everyFrame; Get get;
    void Do() {
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        Fsm* other = LocateFsmOrFirst(g, fsmName.Value());
        if (!other) return;
        if (Var* v = other->FindVar(T, variableName.Value(), T != VarType::GameObject)) get(v->value, setValue);
    }
public:
    SetFsmVar(const ParamReader& p, P value) : target(p.Owner("gameObject")), fsmName(p.String("fsmName")), variableName(p.String("variableName")), setValue(value), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
struct SetF { void operator()(Value& v, const PFloat& p) const { v.f = p.Value(); } };
struct SetI { void operator()(Value& v, const PInt& p) const { v.i = p.Value(); } };
struct SetB { void operator()(Value& v, const PBool& p) const { v.b = p.Value(); } };
struct SetS { void operator()(Value& v, const PString& p) const { v.s = p.Value(); } };
struct SetG { void operator()(Value& v, const PGo& p) const { v.go = p.Value(); } };
struct SetV { void operator()(Value& v, const PVec3& p) const { v.v = p.Value(); } };
static RegisterAction regSetFsmFloat("SetFsmFloat", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<SetFsmVar<VarType::Float, PFloat, SetF>>(p, p.Float("setValue")); });
static RegisterAction regSetFsmInt("SetFsmInt", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<SetFsmVar<VarType::Int, PInt, SetI>>(p, p.Int("setValue")); });
static RegisterAction regSetFsmBool("SetFsmBool", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<SetFsmVar<VarType::Bool, PBool, SetB>>(p, p.Bool("setValue")); });
static RegisterAction regSetFsmString("SetFsmString", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<SetFsmVar<VarType::String, PString, SetS>>(p, p.String("setValue")); });
static RegisterAction regSetFsmGameObject("SetFsmGameObject", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<SetFsmVar<VarType::GameObject, PGo, SetG>>(p, p.Go("setValue")); });
static RegisterAction regSetFsmVector3("SetFsmVector3", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<SetFsmVar<VarType::Vector3, PVec3, SetV>>(p, p.Vector3("setValue")); });

template <VarType T, class P, class Put>
class GetFsmVar : public Action {
    POwner target; PString fsmName, variableName; P store; bool everyFrame; Put put;
    void Do() {
        if (store.IsNone()) return;
        GameObject* g = fsm->GetOwnerDefaultTarget(target);
        Fsm* other = LocateFsmOrFirst(g, fsmName.Value());
        if (!other) return;
        if (Var* v = other->FindVar(T, variableName.Value(), false)) put(store, v->value);
    }
public:
    GetFsmVar(const ParamReader& p, P s) : target(p.Owner("gameObject")), fsmName(p.String("fsmName")), variableName(p.String("variableName")), store(s), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
struct PutF { void operator()(PFloat& p, const Value& v) const { p.Set(v.f); } };
struct PutI { void operator()(PInt& p, const Value& v) const { p.Set(v.i); } };
struct PutB { void operator()(PBool& p, const Value& v) const { p.Set(v.b); } };
struct PutG { void operator()(PGo& p, const Value& v) const { p.Set(v.go); } };
static RegisterAction regGetFsmFloat("GetFsmFloat", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<GetFsmVar<VarType::Float, PFloat, PutF>>(p, p.Float("storeValue")); });
static RegisterAction regGetFsmInt("GetFsmInt", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<GetFsmVar<VarType::Int, PInt, PutI>>(p, p.Int("storeValue")); });
static RegisterAction regGetFsmBool("GetFsmBool", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<GetFsmVar<VarType::Bool, PBool, PutB>>(p, p.Bool("storeValue")); });
static RegisterAction regGetFsmGameObject("GetFsmGameObject", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<GetFsmVar<VarType::GameObject, PGo, PutG>>(p, p.Go("storeValue")); });

// ---------------------------------------------------------------- geometry
class DistanceBetweenPoints : public Action {
    PFloat result; PVec3 a, b; bool ignoreZ, everyFrame;
    void Do() {
        const Vec3 x = a.Value(), y = b.Value();
        result.Set(ignoreZ ? (Vec2{x.x, x.y} - Vec2{y.x, y.y}).Length() : (x - Vec3{y.x, y.y, 0}).Length());
    }
public:
    explicit DistanceBetweenPoints(const ParamReader& p) : result(p.Float("distanceResult")), a(p.Vector3("point1")), b(p.Vector3("point2")), ignoreZ(p.PlainBool("ignoreZ")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(DistanceBetweenPoints);

class DistanceBetweenPoints2D : public Action {
    PFloat result; PVec2 a, b; bool everyFrame;
    void Do() { result.Set((a.Value() - b.Value()).Length()); }
public:
    explicit DistanceBetweenPoints2D(const ParamReader& p) : result(p.Float("distanceResult")), a(p.Vector2("point1")), b(p.Vector2("point2")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(DistanceBetweenPoints2D);

class GetAngleBetweenPoints : public Action {
    PVec3 a, b; PFloat store; bool everyFrame;
    void Do() {
        float angle = std::atan2(a.Value().y - b.Value().y, a.Value().x - b.Value().x) * kRad2Deg;
        while (angle < 0) angle += 360;
        store.Set(angle);
    }
public:
    explicit GetAngleBetweenPoints(const ParamReader& p) : a(p.Vector3("point1")), b(p.Vector3("point2")), store(p.Float("storeAngle")), everyFrame(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!everyFrame) Finish(); }
    void OnUpdate() override { Do(); if (!everyFrame) Finish(); }
};
HK_ACTION(GetAngleBetweenPoints);

// ---------------------------------------------------------------- static variables / constants
class SetStaticVariable : public Action {
    PString name; PFsmVar value;
public:
    explicit SetStaticVariable(const ParamReader& p) : name(p.String("variableName")), value(p.FsmVarP("setValue")) {}
    void OnEnter() override {
        const Value v = value.Get();
        json j;
        switch (value.type) {
            case VarType::Bool: j = v.b; break;
            case VarType::Int: j = v.i; break;
            case VarType::Float: j = v.f; break;
            case VarType::String: j = v.s; break;
            default: break;
        }
        if (!j.is_null()) W().playerData["static:" + name.Value()] = j;
        Finish();
    }
};
HK_ACTION(SetStaticVariable);

class GetStaticVariable : public Action {
    PString name; PFsmVar store;
public:
    explicit GetStaticVariable(const ParamReader& p) : name(p.String("variableName")), store(p.FsmVarP("storeValue")) {}
    void OnEnter() override {
        auto it = W().playerData.find("static:" + name.Value());
        if (it != W().playerData.end()) {
            Value v = store.Get();
            if (it->second.is_boolean()) v.b = it->second.get<bool>();
            else if (it->second.is_number_integer()) v.i = it->second.get<int>();
            else if (it->second.is_number()) v.f = it->second.get<float>();
            else if (it->second.is_string()) v.s = it->second.get<std::string>();
            store.Set(v);
        }
        Finish();
    }
};
HK_ACTION(GetStaticVariable);

class CheckStaticBool : public Action {
    PString name; std::string trueEvent, falseEvent;
public:
    explicit CheckStaticBool(const ParamReader& p) : name(p.String("variableName")), trueEvent(p.Event("trueEvent")), falseEvent(p.Event("falseEvent")) {}
    void OnEnter() override {
        auto it = W().playerData.find("static:" + name.Value());
        if (it != W().playerData.end() && it->second.is_boolean() && it->second.get<bool>()) fsm->Event(trueEvent);
        fsm->Event(falseEvent);
        Finish();
    }
};
HK_ACTION(CheckStaticBool);

class GetConstantsValue : public Action {
    PString name; PFsmVar store;
public:
    explicit GetConstantsValue(const ParamReader& p) : name(p.String("variableName")), store(p.FsmVarP("storeValue")) {}
    void OnEnter() override { Finish(); }  // HK Constants are build-time flags; defaults (0/false) apply.
};
HK_ACTION(GetConstantsValue);

}  // namespace
}  // namespace nbl::hk
