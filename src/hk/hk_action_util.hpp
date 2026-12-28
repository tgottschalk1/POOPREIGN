#pragma once
// Helpers shared by the PlayMaker action ports (hk_actions_*.cpp).
#include "hk/hk_fsm.hpp"

namespace nbl::hk {

inline std::vector<PFloat> Floats(const ParamReader& p, const char* name) {
    std::vector<PFloat> out;
    for (const json* e : p.Elements(name)) out.push_back(p.FloatOf(*e));
    return out;
}
inline std::vector<PInt> Ints(const ParamReader& p, const char* name) {
    std::vector<PInt> out;
    for (const json* e : p.Elements(name)) out.push_back(p.IntOf(*e));
    return out;
}
inline std::vector<PBool> Bools(const ParamReader& p, const char* name) {
    std::vector<PBool> out;
    for (const json* e : p.Elements(name)) out.push_back(p.BoolOf(*e));
    return out;
}
inline std::vector<PString> Strings(const ParamReader& p, const char* name) {
    std::vector<PString> out;
    for (const json* e : p.Elements(name)) out.push_back(p.StringOf(*e));
    return out;
}
inline std::vector<std::string> Events(const ParamReader& p, const char* name) {
    std::vector<std::string> out;
    for (const json* e : p.Elements(name)) out.push_back(p.EventOf(*e));
    return out;
}
inline std::vector<PObj> Objs(const ParamReader& p, const char* name) {
    std::vector<PObj> out;
    for (const json* e : p.Elements(name)) out.push_back(p.ObjOf(*e));
    return out;
}
inline std::vector<PGo> Gos(const ParamReader& p, const char* name) {
    std::vector<PGo> out;
    for (const json* e : p.Elements(name)) out.push_back(p.GoOf(*e));
    return out;
}
inline std::vector<PVec3> Vec3s(const ParamReader& p, const char* name) {
    std::vector<PVec3> out;
    for (const json* e : p.Elements(name)) out.push_back(p.Vector3Of(*e));
    return out;
}

// ActionHelpers.GetRandomWeightedIndex.
inline int RandomWeightedIndex(World& w, const std::vector<PFloat>& weights) {
    float total = 0;
    for (const auto& x : weights) total += x.Value();
    float r = w.RandomRange(0.f, total);
    for (size_t i = 0; i < weights.size(); i++) {
        if (r < weights[i].Value()) return int(i);
        r -= weights[i].Value();
    }
    return -1;
}

inline Rigidbody2D* Body(GameObject* g) { return Alive(g) ? g->Get<Rigidbody2D>() : nullptr; }
inline Fsm* LocateFsm(GameObject* g, const std::string& fsmName) {
    FsmComponent* c = FindFsm(g, fsmName);
    return c ? c->fsm.get() : nullptr;
}

// ActionHelpers.GetGameObjectFsm, used by the Get/SetFsm<Type> actions: without a
// match the object's first FSM answers (Grand Mother Silk asks her hands for "Control",
// theirs is "Hand Control").
inline Fsm* LocateFsmOrFirst(GameObject* g, const std::string& fsmName) {
    Fsm* f = LocateFsm(g, fsmName);
    return f ? f : LocateFsm(g, {});
}

// Transform.Translate(v, space).
inline void TranslateObject(GameObject* g, Vec3 v, int space) {
    if (space == 1) {
        const Affine m = g->LocalToWorld();
        const Vec3 local = Quat(g->Rotation()).Rotate(v);  // Self: rotated by the transform's rotation
        g->SetPosition(g->Position() + local);
        (void)m;
    } else {
        g->SetPosition(g->Position() + v);
    }
}
// Transform.Rotate(eulers, space).
inline void RotateObject(GameObject* g, Vec3 eulers, int space) {
    const Quat r = Quat::Euler(eulers);
    if (space == 1) g->localRotation = g->localRotation * r;
    else g->SetRotation(r * g->Rotation());
}

float EaseValue(int type, float start, float end, float value);  // hk_actions_basic.cpp (PlayMaker ease set)

// EaseFsmAction.
class EaseBase : public Action {
protected:
    PFloat time, speed, delay; int easeType; PBool reverse; std::string finishEvent;
    float runningTime = 0, delayTime = 0, percentage = 0;
    std::vector<float> fromFloats, toFloats, resultFloats;
    bool finishAction = false, start = false, done = false, isRunning = false;
    void UpdatePercentage() {
        runningTime += speed.IsNone() ? W().deltaTime : W().deltaTime * speed.Value();
        percentage = (!reverse.IsNone() && reverse.Value()) ? 1 - runningTime / time.Value() : runningTime / time.Value();
    }
public:
    explicit EaseBase(const ParamReader& p) : time(p.Float("time", 1)), speed(p.Float("speed")), delay(p.Float("delay")), easeType(p.PlainInt("easeType", 21)),
        reverse(p.Bool("reverse")), finishEvent(p.Event("finishEvent")) {}
    void OnEnter() override {
        done = false; isRunning = false; runningTime = 0;
        percentage = reverse.IsNone() ? 0.f : (reverse.Value() ? 1.f : 0.f);
        finishAction = false;
        delayTime = delay.IsNone() ? 0.f : delay.Value();
        start = true;
    }
    void OnUpdate() override {
        if (start && !isRunning) {
            if (delayTime >= 0) delayTime -= W().deltaTime;
            else { isRunning = true; start = false; }
        }
        if (!isRunning || done) return;
        UpdatePercentage();
        const bool rev = !reverse.IsNone() && reverse.Value();
        if (!rev ? percentage < 1 : percentage > 0) {
            for (size_t i = 0; i < fromFloats.size(); i++) resultFloats[i] = EaseValue(easeType, fromFloats[i], toFloats[i], percentage);
        } else { finishAction = true; done = true; isRunning = false; }
    }
};

}  // namespace nbl::hk
