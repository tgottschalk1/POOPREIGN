#include "hk/hk_fsm.hpp"

#include <algorithm>

namespace nbl::hk {

namespace {
EventData g_eventData;
std::vector<Fsm*> g_stack;

float J(const json& j, const char* k, float d = 0) {
    if (!j.is_object()) return d;
    auto it = j.find(k);
    return it != j.end() && it->is_number() ? it->get<float>() : d;
}
Vec3 VecFrom(const json& v) {
    if (v.is_array()) return {v.size() > 0 ? v[0].get<float>() : 0, v.size() > 1 ? v[1].get<float>() : 0, v.size() > 2 ? v[2].get<float>() : 0};
    return {J(v, "x"), J(v, "y"), J(v, "z")};
}
Color ColorFrom(const json& v) {
    if (v.is_array()) return {v.size() > 0 ? v[0].get<float>() : 1, v.size() > 1 ? v[1].get<float>() : 1, v.size() > 2 ? v[2].get<float>() : 1, v.size() > 3 ? v[3].get<float>() : 1};
    return {J(v, "r", 1), J(v, "g", 1), J(v, "b", 1), J(v, "a", 1)};
}
Quat QuatFrom(const json& v) {
    if (v.is_array()) return {v.size() > 0 ? v[0].get<float>() : 0, v.size() > 1 ? v[1].get<float>() : 0, v.size() > 2 ? v[2].get<float>() : 0, v.size() > 3 ? v[3].get<float>() : 1};
    return {J(v, "x"), J(v, "y"), J(v, "z"), J(v, "w", 1)};
}
char TypeKey(VarType t) { return char('a' + int(t)); }
const json kNull;
}  // namespace

EventData& CurrentEventData() { return g_eventData; }
std::vector<Fsm*>& ExecutionStack() { return g_stack; }
Fsm* ExecutingFsm() { return g_stack.empty() ? nullptr : g_stack.back(); }

namespace {
struct StackGuard {
    explicit StackGuard(Fsm* f) { g_stack.push_back(f); }
    ~StackGuard() { g_stack.pop_back(); }
};
void SetEventDataSentByInfo() {
    Fsm* f = ExecutingFsm();
    g_eventData.sentByFsm = f;
    g_eventData.sentByState = f ? f->activeState : nullptr;
    g_eventData.sentByAction = nullptr;
}
}  // namespace

// ---------------------------------------------------------------------------
// Params
namespace {
// NamedVariable.ToFloat/ToInt/ToString overrides (FsmInt, FsmFloat, FsmBool, FsmEnum, FsmString).
float CastFloat(const Value& v) {
    switch (v.type) {
        case VarType::Float: return v.f;
        case VarType::Int: case VarType::Enum: return float(v.i);
        case VarType::String: { try { return std::stof(v.s); } catch (...) { return 0.f; } }
        default: return 0.f;
    }
}
int CastInt(const Value& v) {
    switch (v.type) {
        case VarType::Float: return int(v.f);
        case VarType::Int: case VarType::Enum: return v.i;
        case VarType::Bool: return v.b ? 1 : 0;
        case VarType::String: { try { return int(std::stof(v.s)); } catch (...) { return 0; } }
        default: return 0;
    }
}
}  // namespace
float PFloat::Value() const { return var ? (var->cast ? CastFloat(var->cast->value) : var->value.f) : c; }
void PFloat::Set(float x) { if (var) var->value.f = x; else c = x; }
int PInt::Value() const { return var ? (var->cast ? CastInt(var->cast->value) : var->value.i) : c; }
void PInt::Set(int x) { if (var) var->value.i = x; else c = x; }
bool PBool::Value() const { return var ? (var->cast ? CastInt(var->cast->value) > 0 : var->value.b) : c; }
void PBool::Set(bool x) { if (var) var->value.b = x; else c = x; }
const std::string& PString::Value() const { return var ? var->value.s : c; }
void PString::Set(const std::string& x) { if (var) var->value.s = x; else c = x; }
Vec2 PVec2::Value() const { return var ? Vec2{var->value.v.x, var->value.v.y} : c; }
void PVec2::Set(Vec2 x) { if (var) var->value.v = {x.x, x.y, 0}; else c = x; }
Vec3 PVec3::Value() const { return var ? var->value.v : c; }
void PVec3::Set(Vec3 x) { if (var) var->value.v = x; else c = x; }
Color PColor::Value() const { return var ? var->value.c : c; }
void PColor::Set(Color x) { if (var) var->value.c = x; else c = x; }
Quat PQuat::Value() const { return var ? var->value.q : c; }
void PQuat::Set(Quat x) { if (var) var->value.q = x; else c = x; }
std::array<float, 4> PRect::Value() const {
    if (var) return {var->value.q.x, var->value.q.y, var->value.q.z, var->value.q.w};
    return {c[0], c[1], c[2], c[3]};
}
GameObject* PGo::Value() const {
    GameObject* g = var ? var->value.go : c;
    return Alive(g) ? g : nullptr;
}
void PGo::Set(GameObject* g) { if (var) var->value.go = g; else c = g; }
const std::string& PObj::Value() const { return var ? var->value.s : c; }
void PObj::Set(const std::string& id) { if (var) var->value.s = id; else c = id; }
int PEnum::Value() const { return var ? var->value.i : c; }
void PEnum::Set(int x) { if (var) var->value.i = x; else c = x; }
Value& PArray::Ref() { return var ? var->value : c; }

float PCurve::Evaluate(float t) const {
    if (keys.empty()) return 0;
    if (keys.size() == 1 || t <= keys.front().time) return keys.front().value;
    if (t >= keys.back().time) return keys.back().value;
    for (size_t i = 0; i + 1 < keys.size(); i++) {
        const Key& a = keys[i];
        const Key& b = keys[i + 1];
        if (t < a.time || t > b.time) continue;
        const float dt = b.time - a.time;
        if (dt <= 0) return b.value;
        const float s = (t - a.time) / dt, s2 = s * s, s3 = s2 * s;
        const float m0 = std::isinf(a.outTangent) || std::isinf(b.inTangent) ? 0 : a.outTangent * dt;
        const float m1 = std::isinf(a.outTangent) || std::isinf(b.inTangent) ? 0 : b.inTangent * dt;
        if (std::isinf(a.outTangent) || std::isinf(b.inTangent)) return a.value;  // stepped
        return (2 * s3 - 3 * s2 + 1) * a.value + (s3 - 2 * s2 + s) * m0 + (-2 * s3 + 3 * s2) * b.value + (s3 - s2) * m1;
    }
    return keys.back().value;
}

const json& ParamReader::Raw(const char* name) const {
    auto it = params.find(name);
    return it == params.end() ? kNull : *it;
}

namespace {
template <class P> P Named(Fsm* fsm, const json& j, VarType type) {
    P p;
    if (!j.is_object()) return p;
    if (auto it = j.find("var"); it != j.end() && it->is_string()) {
        const std::string& n = it->get<std::string>();
        const bool cast = fsm->owner && fsm->owner->world && fsm->owner->world->silksong && !fsm->FindVar(type, n, false);
        Var* other = cast && (type == VarType::Float || type == VarType::Int || type == VarType::Bool) ? fsm->FindAnyVar(n) : nullptr;
        p.var = fsm->FindVar(type, n);
        if (other && other != p.var) p.var->cast = other;
    } else if (j.value("none", false)) p.none = true;
    return p;
}
}  // namespace

PFloat ParamReader::FloatOf(const json& j) const {
    auto p = Named<PFloat>(fsm, j, VarType::Float);
    if (!p.var && j.is_object() && j.contains("v") && j["v"].is_number()) p.c = j["v"].get<float>();
    return p;
}
PInt ParamReader::IntOf(const json& j) const {
    auto p = Named<PInt>(fsm, j, VarType::Int);
    if (!p.var && j.is_object() && j.contains("v") && j["v"].is_number()) p.c = j["v"].get<int>();
    return p;
}
PBool ParamReader::BoolOf(const json& j) const {
    auto p = Named<PBool>(fsm, j, VarType::Bool);
    if (!p.var && j.is_object() && j.contains("v")) {
        const auto& v = j["v"];
        p.c = v.is_boolean() ? v.get<bool>() : (v.is_number() ? v.get<double>() != 0 : false);
    }
    return p;
}
PString ParamReader::StringOf(const json& j) const {
    auto p = Named<PString>(fsm, j, VarType::String);
    if (!p.var && j.is_object() && j.contains("v") && j["v"].is_string()) p.c = j["v"].get<std::string>();
    return p;
}
PGo ParamReader::GoOf(const json& j) const {
    auto p = Named<PGo>(fsm, j, VarType::GameObject);
    if (!p.var && j.is_object() && j.contains("v") && !j["v"].is_null()) p.c = fsm->W().Resolve(j["v"], fsm->owner);
    return p;
}
PObj ParamReader::ObjOf(const json& j) const {
    auto p = Named<PObj>(fsm, j, VarType::Object);
    if (!p.var && j.is_object() && j.contains("v") && !j["v"].is_null()) p.c = fsm->W().ResolveAsset(j["v"]);
    if (j.is_object() && j.contains("type") && j["type"].is_string()) p.typeName = j["type"].get<std::string>();
    return p;
}
PVec3 ParamReader::Vector3Of(const json& j) const {
    auto p = Named<PVec3>(fsm, j, VarType::Vector3);
    if (!p.var && j.is_object() && j.contains("v") && !j["v"].is_null()) p.c = VecFrom(j["v"]);
    return p;
}
std::string ParamReader::EventOf(const json& j) const {
    if (j.is_object() && j.contains("v") && j["v"].is_string()) return j["v"].get<std::string>();
    return {};
}
PFloat ParamReader::Float(const char* n, float d) const {
    if (!Has(n)) { PFloat p; p.c = d; return p; }
    return FloatOf(Raw(n));
}
PInt ParamReader::Int(const char* n, int d) const {
    if (!Has(n)) { PInt p; p.c = d; return p; }
    return IntOf(Raw(n));
}
PBool ParamReader::Bool(const char* n, bool d) const {
    if (!Has(n)) { PBool p; p.c = d; return p; }
    return BoolOf(Raw(n));
}
PString ParamReader::String(const char* n) const { return StringOf(Raw(n)); }
PVec2 ParamReader::Vector2(const char* n) const {
    const json& j = Raw(n);
    auto p = Named<PVec2>(fsm, j, VarType::Vector2);
    if (!p.var && j.is_object() && j.contains("v") && !j["v"].is_null()) { const Vec3 v = VecFrom(j["v"]); p.c = {v.x, v.y}; }
    return p;
}
PVec3 ParamReader::Vector3(const char* n) const { return Vector3Of(Raw(n)); }
PColor ParamReader::ColorP(const char* n) const {
    const json& j = Raw(n);
    auto p = Named<PColor>(fsm, j, VarType::Color);
    if (!p.var && j.is_object() && j.contains("v") && !j["v"].is_null()) p.c = ColorFrom(j["v"]);
    return p;
}
PQuat ParamReader::Quaternion(const char* n) const {
    const json& j = Raw(n);
    auto p = Named<PQuat>(fsm, j, VarType::Quaternion);
    if (!p.var && j.is_object() && j.contains("v") && !j["v"].is_null()) p.c = QuatFrom(j["v"]);
    return p;
}
PRect ParamReader::RectP(const char* n) const {
    const json& j = Raw(n);
    auto p = Named<PRect>(fsm, j, VarType::Rect);
    if (!p.var && j.is_object() && j.contains("v")) {
        const auto& v = j["v"];
        if (v.is_array() && v.size() == 4) for (int i = 0; i < 4; i++) p.c[i] = v[i].get<float>();
        else if (v.is_object()) { p.c[0] = J(v, "x"); p.c[1] = J(v, "y"); p.c[2] = J(v, "width"); p.c[3] = J(v, "height"); }
    }
    return p;
}
PGo ParamReader::Go(const char* n) const { return GoOf(Raw(n)); }
PObj ParamReader::Obj(const char* n) const { return ObjOf(Raw(n)); }
PEnum ParamReader::Enum(const char* n) const {
    const json& j = Raw(n);
    auto p = Named<PEnum>(fsm, j, VarType::Enum);
    if (!p.var && j.is_object() && j.contains("v") && j["v"].is_number()) p.c = j["v"].get<int>();
    return p;
}
PArray ParamReader::Array(const char* n) const {
    const json& j = Raw(n);
    PArray p;
    if (j.is_object() && j.contains("var")) p.var = fsm->FindVar(VarType::Array, j["var"].get<std::string>());
    else if (j.is_object() && j.contains("array_value")) {
        const json& a = j["array_value"];
        p.c.type = VarType::Array;
        const int t = a.value("type", -1);
        auto add = [&](const char* key, VarType vt) {
            if (!a.contains(key)) return;
            for (const auto& item : a[key]) {
                Value v;
                v.type = vt;
                if (vt == VarType::Float) v.f = item.get<float>();
                else if (vt == VarType::Int || vt == VarType::Enum) v.i = item.get<int>();
                else if (vt == VarType::Bool) v.b = item.get<int>() != 0;
                else if (vt == VarType::String) v.s = item.get<std::string>();
                else if (vt == VarType::GameObject) v.go = fsm->W().Resolve(item, fsm->owner);
                else if (vt == VarType::Object) { if (!item.is_null()) v.s = fsm->W().ResolveAsset(item); }
                else if (vt == VarType::Vector2 || vt == VarType::Vector3) v.v = {item.value("x", 0.f), item.value("y", 0.f), item.value("z", 0.f)};
                p.c.arr.push_back(v);
            }
        };
        // FsmArray stores values in per-type lists; VariableType: Float=0 Int=1 Bool=2 GameObject=3 String=4 ...
        switch (t) {
            case 0: p.c.arrayType = VarType::Float; add("floatValues", VarType::Float); break;
            case 1: p.c.arrayType = VarType::Int; add("intValues", VarType::Int); break;
            case 2: p.c.arrayType = VarType::Bool; add("boolValues", VarType::Bool); break;
            case 3: p.c.arrayType = VarType::GameObject; add("objectReferences", VarType::GameObject); break;
            case 4: p.c.arrayType = VarType::String; add("stringValues", VarType::String); break;
            case 5: p.c.arrayType = VarType::Vector2; add("vector4Values", VarType::Vector2); break;
            case 6: p.c.arrayType = VarType::Vector3; add("vector4Values", VarType::Vector3); break;
            case 9: case 10: case 12: p.c.arrayType = VarType::Object; add("objectReferences", VarType::Object); break;
            default: break;
        }
    }
    return p;
}
POwner ParamReader::Owner(const char* n) const {
    const json& j = Raw(n);
    POwner o;
    if (j.is_object()) {
        o.owner = j.value("owner", true);
        if (!o.owner && j.contains("go")) o.go = GoOf(j["go"]);
    }
    return o;
}
PEventTarget ParamReader::Target(const char* n) const {
    const json& j = Raw(n);
    PEventTarget t;
    if (!j.is_object()) return t;
    t.target = j.value("target", 0);
    if (j.contains("exclude_self")) t.excludeSelf = BoolOf(j["exclude_self"]);
    t.gameObject.owner = j.value("owner", true);
    if (j.contains("go")) t.gameObject.go = GoOf(j["go"]);
    if (j.contains("fsm_name")) t.fsmName = StringOf(j["fsm_name"]);
    if (j.contains("send_to_children")) t.sendToChildren = BoolOf(j["send_to_children"]);
    if (j.contains("fsm_component") && j["fsm_component"].is_object()) {
        if (GameObject* g = fsm->W().Resolve(j["fsm_component"], fsm->owner)) t.fsmComponent = g->Get<FsmComponent>();
    }
    return t;
}
std::string ParamReader::Event(const char* n) const { return EventOf(Raw(n)); }

namespace {
VarType FsmVarType(int t) {
    // PlayMaker VariableType enum.
    switch (t) {
        case 0: return VarType::Float;
        case 1: return VarType::Int;
        case 2: return VarType::Bool;
        case 3: return VarType::GameObject;
        case 4: return VarType::String;
        case 5: return VarType::Vector2;
        case 6: return VarType::Vector3;
        case 7: return VarType::Color;
        case 8: return VarType::Rect;
        case 9: return VarType::Material;
        case 10: return VarType::Texture;
        case 11: return VarType::Quaternion;
        case 12: return VarType::Object;
        case 13: return VarType::Array;
        case 14: return VarType::Enum;
        default: return VarType::Unknown;
    }
}
PFsmVar FsmVarFrom(Fsm* fsm, const json& raw) {
    PFsmVar out;
    if (!raw.is_object()) return out;
    out.type = FsmVarType(raw.value("type", -1));
    out.variableName = raw.value("variableName", std::string());
    if (!out.variableName.empty() && out.type != VarType::Unknown) out.var = fsm->FindVar(out.type, out.variableName);
    Value& v = out.constant;
    v.type = out.type;
    v.f = raw.value("floatValue", 0.f);
    v.i = raw.value("intValue", 0);
    v.b = raw.value("boolValue", 0) != 0;
    v.s = raw.value("stringValue", std::string());
    if (raw.contains("vector4Value")) {
        const auto& q = raw["vector4Value"];
        v.v = {J(q, "x"), J(q, "y"), J(q, "z")};
        v.q = {J(q, "x"), J(q, "y"), J(q, "z"), J(q, "w", 1)};
        v.c = {J(q, "x"), J(q, "y"), J(q, "z"), J(q, "w", 1)};
    }
    if (raw.contains("objectReference") && raw["objectReference"].is_object()) {
        if (out.type == VarType::GameObject) v.go = fsm->W().Resolve(raw["objectReference"], fsm->owner);
        else v.s = fsm->W().ResolveAsset(raw["objectReference"]);
    }
    return out;
}
}  // namespace

PFsmVar ParamReader::FsmVarP(const char* n) const {
    const json& j = Raw(n);
    return j.is_object() && j.contains("fsmvar") ? FsmVarFrom(fsm, j["fsmvar"]) : PFsmVar{};
}
std::vector<PFsmVar> ParamReader::FsmVarArray(const char* n) const {
    std::vector<PFsmVar> out;
    for (const json* e : Elements(n))
        if (e->contains("fsmvar")) out.push_back(FsmVarFrom(fsm, (*e)["fsmvar"]));
    return out;
}
std::vector<const json*> ParamReader::Elements(const char* n) const {
    std::vector<const json*> out;
    const json& j = Raw(n);
    if (j.is_object() && j.contains("array"))
        for (const auto& e : j["array"]) out.push_back(&e);
    return out;
}
PFunctionCall ParamReader::Call(const char* n) const {
    PFunctionCall c;
    const json& j = Raw(n);
    if (!j.is_object() || !j.contains("call") || !j["call"].is_object()) return c;
    const json& call = j["call"];
    c.functionName = call.value("FunctionName", std::string());
    c.parameterType = call.value("parameterType", std::string());
    // Nested FsmX typetrees: {name, useVariable, value}.
    auto nested = [&](const char* key) -> json {
        json out = json::object();
        if (!call.contains(key) || !call[key].is_object()) return out;
        const json& v = call[key];
        const std::string name = v.value("name", std::string());
        if (!name.empty()) out["var"] = name;
        else if (v.value("useVariable", 0)) out["none"] = true;
        else if (v.contains("value")) out["v"] = v["value"];
        return out;
    };
    c.boolParameter = BoolOf(nested("BoolParameter"));
    c.intParameter = IntOf(nested("IntParameter"));
    c.floatParameter = FloatOf(nested("FloatParameter"));
    c.stringParameter = StringOf(nested("StringParameter"));
    {
        json v = nested("Vector2Parameter");
        auto p = Named<PVec2>(fsm, v, VarType::Vector2);
        if (!p.var && v.contains("v")) { const Vec3 x = VecFrom(v["v"]); p.c = {x.x, x.y}; }
        c.vector2Parameter = p;
    }
    c.vector3Parameter = Vector3Of(nested("Vector3Parameter"));
    c.gameObjectParameter = GoOf(nested("GameObjectParameter"));
    c.objectParameter = ObjOf(nested("ObjectParameter"));
    {
        json v = nested("ColorParameter");
        auto p = Named<PColor>(fsm, v, VarType::Color);
        if (!p.var && v.contains("v")) p.c = ColorFrom(v["v"]);
        c.colorParameter = p;
    }
    if (call.contains("EnumParameter") && call["EnumParameter"].is_object()) c.enumParameter.c = call["EnumParameter"].value("intValue", 0);
    return c;
}
PCurve ParamReader::Curve(const char* n) const {
    PCurve c;
    const json& j = Raw(n);
    if (!j.is_object() || !j.contains("curve")) return c;
    const json* curve = &j["curve"];
    if (curve->contains("curve")) curve = &(*curve)["curve"];
    if (!curve->is_object()) return c;
    for (const auto& k : curve->value("m_Curve", json::array()))
        c.keys.push_back({J(k, "time"), J(k, "value"), J(k, "inSlope"), J(k, "outSlope")});
    c.preWrap = curve->value("m_PreInfinity", 2);
    c.postWrap = curve->value("m_PostInfinity", 2);
    return c;
}
bool ParamReader::PlainBool(const char* n, bool d) const {
    const json& j = Raw(n);
    if (j.is_object() && j.contains("v")) return j["v"].is_boolean() ? j["v"].get<bool>() : (j["v"].is_number() ? j["v"].get<double>() != 0 : d);
    return d;
}
int ParamReader::PlainInt(const char* n, int d) const {
    const json& j = Raw(n);
    return j.is_object() && j.contains("v") && j["v"].is_number() ? j["v"].get<int>() : d;
}
float ParamReader::PlainFloat(const char* n, float d) const {
    const json& j = Raw(n);
    return j.is_object() && j.contains("v") && j["v"].is_number() ? j["v"].get<float>() : d;
}
std::string ParamReader::PlainString(const char* n) const {
    const json& j = Raw(n);
    return j.is_object() && j.contains("v") && j["v"].is_string() ? j["v"].get<std::string>() : std::string();
}
Vec3 ParamReader::PlainVec3(const char* n) const {
    const json& j = Raw(n);
    return j.is_object() && j.contains("v") ? VecFrom(j["v"]) : Vec3{};
}
Color ParamReader::PlainColor(const char* n) const {
    const json& j = Raw(n);
    return j.is_object() && j.contains("v") ? ColorFrom(j["v"]) : Color{};
}

// ---------------------------------------------------------------------------
// Action
void Action::Finish() {
    if (!finished) {
        active = false;
        finished = true;
        state->FinishAction(this);
    }
}
GameObject* Action::Owner() const { return fsm->owner; }
World& Action::W() const { return fsm->W(); }
float Action::DeltaTime() const { return fsm->W().DeltaTime(); }

std::unordered_map<std::string, ActionFactory>& ActionRegistry() {
    static std::unordered_map<std::string, ActionFactory> registry;
    return registry;
}
std::unordered_map<std::string, ActionFactory>& SilksongActionRegistry() {
    static std::unordered_map<std::string, ActionFactory> registry;
    return registry;
}

namespace {
class UnsupportedAction : public Action {
public:
    void OnEnter() override {
        fsm->W().Warn("unsupported action " + type + " in " + fsm->owner->name + "/" + fsm->name + "/" + state->name);
        Finish();
    }
};
}  // namespace

// ---------------------------------------------------------------------------
// State
void State::OnEnter() {
    loopCount++;
    active = true;
    finished = false;
    finishedActions.clear();
    stateTime = 0;
    activeActions.clear();
    if (ActivateActions(0)) CheckAllActionsFinished();
}

bool State::ActivateActions(int start) {
    for (int i = start; i < int(actions.size()); i++) {
        activeActionIndex = i;
        Action* a = actions[i].get();
        if (!a->enabled) { a->finished = true; continue; }
        a->active = true;
        a->finished = false;
        a->entered = true;
        a->OnEnter();
        if (!a->finished) activeActions.push_back(a);
        if (fsm->IsSwitchingState()) return false;
        if (!a->finished && sequence) return false;
    }
    return true;
}

bool State::OnEvent(const std::string& e) {
    bool flag = false;
    for (size_t i = 0; i < activeActions.size(); i++) flag = activeActions[i]->Event(e);
    return fsm->IsSwitchingState() || flag;
}

void State::OnUpdate() {
    if (finished) return;
    stateTime += fsm->W().deltaTime;
    for (size_t i = 0; i < activeActions.size(); i++) {
        Action* a = activeActions[i];
        a->OnUpdate();
        // An event fired by a later action could exit this state while iterating.
        if (!active) return;
    }
    CheckAllActionsFinished();
}

void State::OnFixedUpdate() {
    for (size_t i = 0; i < activeActions.size(); i++) {
        activeActions[i]->OnFixedUpdate();
        if (!active) return;
    }
    CheckAllActionsFinished();
}

void State::OnLateUpdate() {
    for (size_t i = 0; i < activeActions.size(); i++) {
        activeActions[i]->OnLateUpdate();
        if (!active) return;
    }
    CheckAllActionsFinished();
}

void State::RemoveFinishedActions() {
    for (Action* a : finishedActions) std::erase(activeActions, a);
    finishedActions.clear();
}

void State::CheckAllActionsFinished() {
    if (!finished && active && !fsm->IsSwitchingState()) {
        RemoveFinishedActions();
        if (activeActions.empty() && (!sequence || ++activeActionIndex >= int(actions.size()) || ActivateActions(activeActionIndex))) {
            finished = true;
            fsm->Event("FINISHED");
        }
    }
}

void State::OnExit() {
    active = false;
    finished = false;
    for (auto& a : actions)
        if (a->entered) a->OnExit();
}

// ---------------------------------------------------------------------------
// Fsm
World& Fsm::W() const { return *owner->world; }

Var* Fsm::FindVar(VarType type, const std::string& n, bool create, bool global) {
    const std::string key = std::string(1, TypeKey(type)) + n;
    if (auto it = vars.find(key); it != vars.end()) return it->second.get();
    if (!create) return nullptr;
    if (global && owner && owner->world) {
        Fsm* g = owner->world->globalVariables.get();
        if (g && g != this)
            if (Var* v = g->FindVar(type, n, false)) return v;
    }
    auto v = std::make_unique<Var>();
    v->name = n;
    v->value.type = type;
    Var* raw = v.get();
    vars.emplace(key, std::move(v));
    return raw;
}

Var* Fsm::FindAnyVar(const std::string& n) {
    for (auto& [k, v] : vars)
        if (v->name == n) return v.get();
    return nullptr;
}

void Fsm::LoadVariables(const json& groups, bool overrideOnly) {
    static const std::pair<const char*, VarType> kinds[] = {
        {"float", VarType::Float}, {"int", VarType::Int}, {"bool", VarType::Bool}, {"string", VarType::String},
        {"vector2", VarType::Vector2}, {"vector3", VarType::Vector3}, {"color", VarType::Color}, {"rect", VarType::Rect},
        {"quaternion", VarType::Quaternion}, {"gameObject", VarType::GameObject}, {"object", VarType::Object},
        {"material", VarType::Material}, {"texture", VarType::Texture}, {"array", VarType::Array}, {"enum", VarType::Enum}};
    for (const auto& [key, type] : kinds) {
        if (!groups.contains(key)) continue;
        for (const auto& row : groups[key]) {
            const std::string n = row.value("name", std::string());
            Var* existing = FindVar(type, n, false);
            if (overrideOnly && (!existing || !existing->inspector)) continue;
            Var* v = existing ? existing : FindVar(type, n, true, false);
            if (!overrideOnly) v->inspector = row.value("inspector", false);
            const json& val = row.contains("v") ? row["v"] : kNull;
            Value& x = v->value;
            x.type = type;
            switch (type) {
                case VarType::Float: x.f = val.is_number() ? val.get<float>() : 0; break;
                case VarType::Int: case VarType::Enum: x.i = val.is_number() ? val.get<int>() : 0; break;
                case VarType::Bool: x.b = val.is_boolean() ? val.get<bool>() : (val.is_number() && val.get<double>() != 0); break;
                case VarType::String: x.s = val.is_string() ? val.get<std::string>() : std::string(); break;
                case VarType::Vector2: case VarType::Vector3: x.v = val.is_null() ? Vec3{} : VecFrom(val); break;
                case VarType::Color: x.c = val.is_null() ? Color{} : ColorFrom(val); break;
                case VarType::Quaternion: x.q = val.is_null() ? Quat{} : QuatFrom(val); break;
                case VarType::Rect:
                    if (val.is_object()) x.q = {J(val, "x"), J(val, "y"), J(val, "width"), J(val, "height")};
                    break;
                case VarType::GameObject: x.go = val.is_null() ? nullptr : W().Resolve(val, owner); break;
                case VarType::Object: case VarType::Material: case VarType::Texture:
                    x.s = val.is_null() ? std::string() : W().ResolveAsset(val); break;
                case VarType::Array: {
                    x.arr.clear();
                    if (val.is_object()) {
                        const int t = val.value("type", -1);
                        auto add = [&](const char* k, VarType vt) {
                            if (!val.contains(k)) return;
                            for (const auto& item : val[k]) {
                                Value e;
                                e.type = vt;
                                if (vt == VarType::Float) e.f = item.get<float>();
                                else if (vt == VarType::Int) e.i = item.get<int>();
                                else if (vt == VarType::Bool) e.b = item.get<int>() != 0;
                                else if (vt == VarType::String) e.s = item.get<std::string>();
                                else if (vt == VarType::GameObject) e.go = W().Resolve(item, owner);
                                x.arr.push_back(e);
                            }
                        };
                        if (t == 0) { x.arrayType = VarType::Float; add("floatValues", VarType::Float); }
                        else if (t == 1) { x.arrayType = VarType::Int; add("intValues", VarType::Int); }
                        else if (t == 2) { x.arrayType = VarType::Bool; add("boolValues", VarType::Bool); }
                        else if (t == 3) { x.arrayType = VarType::GameObject; add("objectReferences", VarType::GameObject); }
                        else if (t == 4) { x.arrayType = VarType::String; add("stringValues", VarType::String); }
                    }
                    break;
                }
                default: break;
            }
        }
    }
}

void Fsm::Load(const json& def) {
    name = def.value("name", std::string("FSM"));
    startState = def.value("start", std::string());
    restartOnEnable = def.value("restart_on_enable", true);
    keepDelayedEvents = def.value("keep_delayed_events", false);
    manualUpdate = def.value("manual_update", false);
    if (const int m = def.value("max_loop", 0); m > 0) maxLoopCount = m;
    if (def.contains("handles")) {
        const auto& h = def["handles"];
        handleFixedUpdate = h.value("FixedUpdate", false);
        handleLateUpdate = h.value("LateUpdate", false);
        handleTriggerEnter2D = h.value("TriggerEnter2D", false);
        handleTriggerStay2D = h.value("TriggerStay2D", false);
        handleTriggerExit2D = h.value("TriggerExit2D", false);
        handleCollisionEnter2D = h.value("CollisionEnter2D", false);
        handleCollisionStay2D = h.value("CollisionStay2D", false);
        handleCollisionExit2D = h.value("CollisionExit2D", false);
    }
    for (const auto& e : JRefArray(def, "events")) eventNames.push_back(e.value("name", std::string()));
    if (def.contains("variables")) LoadVariables(def["variables"], false);
    if (def.contains("instance_variables")) LoadVariables(def["instance_variables"], true);
    for (const auto& s : JRefArray(def, "states")) {
        auto st = std::make_unique<State>();
        st->fsm = this;
        st->name = s.value("name", std::string());
        st->sequence = s.value("sequence", false);
        for (const auto& t : JRefArray(s, "transitions")) st->transitions.push_back({t.value("event", std::string()), t.value("to", std::string()), nullptr});
        byName[st->name] = st.get();
        states.push_back(std::move(st));
    }
    for (const auto& t : JRefArray(def, "global_transitions"))
        globalTransitions.push_back({t.value("event", std::string()), t.value("to", std::string()), nullptr});
    for (auto& st : states) for (auto& t : st->transitions) t.toState = GetState(t.to);
    for (auto& t : globalTransitions) t.toState = GetState(t.to);
    // Actions are built after all states and variables exist.
    const auto& stateDefs = def["states"];
    for (size_t i = 0; i < states.size(); i++) {
        State* st = states[i].get();
        for (const auto& a : JRefArray(stateDefs[i], "actions")) {
            const std::string type = a.value("type", std::string());
            static const json emptyParams = json::object();
            ParamReader reader{this, a.contains("params") ? a["params"] : emptyParams};
            std::unique_ptr<Action> action;
            auto& registry = W().silksong && SilksongActionRegistry().contains(type) ? SilksongActionRegistry() : ActionRegistry();
            if (auto it = registry.find(type); it != registry.end()) {
                try {
                    action = it->second(reader);
                } catch (const std::exception& ex) {
                    W().Warn("action " + type + " failed to load in " + owner->name + "/" + name + "/" + st->name + ": " + ex.what());
                }
            }
            if (!action) action = std::make_unique<UnsupportedAction>();
            action->fsm = this;
            action->state = st;
            action->type = type;
            action->enabled = a.value("enabled", true);
            st->actions.push_back(std::move(action));
        }
    }
}

void Fsm::Init() {
    if (initialized) return;
    initialized = true;
    for (auto& s : states)
        for (auto& a : s->actions) {
            try {
                a->Awake();
            } catch (const std::exception& ex) {
                W().Warn("action " + a->type + " Awake failed in " + owner->name + "/" + name + "/" + s->name + ": " + ex.what());
            }
        }
}

void Fsm::Start() {
    started = true;
    finished = false;
    StackGuard guard(this);
    if (!activeState) {
        activeState = GetState(startState);
        activeStateEntered = false;
    }
    switchToState = activeState;
    UpdateStateChanges();
}

void Fsm::Update() {
    if (!owner) return;
    StackGuard guard(this);
    if (!activeStateEntered && activeState) {
        activeStateEntered = true;
        EnterState(activeState);
    }
    UpdateDelayedEvents();
    if (activeState) {
        activeState->OnUpdate();
        UpdateStateChanges();
    }
}

void Fsm::FixedUpdate() {
    StackGuard guard(this);
    if (activeState && activeStateEntered) {
        activeState->OnFixedUpdate();
        UpdateStateChanges();
    }
}

void Fsm::LateUpdate() {
    StackGuard guard(this);
    if (activeState && activeStateEntered) {
        activeState->OnLateUpdate();
        UpdateStateChanges();
    }
}

void Fsm::OnEnable() {
    finished = false;
    if (!activeState || restartOnEnable) {
        activeState = GetState(startState);
        activeStateEntered = false;
        if (started) Start();
    }
}

void Fsm::Stop() {
    if (restartOnEnable) {
        StackGuard guard(this);
        if (activeState && activeStateEntered) ExitState(activeState);
        activeState = nullptr;
        lastTransition = nullptr;
    }
    finished = true;
}

void Fsm::OnDisable() {
    if (started) Event("DISABLE");
    if (!finished) Stop();
}

void Fsm::ProcessEvent(const std::string& e, const EventData* data) {
    const bool activeFsm = owner && !finished && activeState;
    if (!activeFsm || e.empty()) return;
    if (!started) Start();
    if (!(owner && !finished && activeState)) return;
    if (data) {
        g_eventData.sentByFsm = data->sentByFsm;
        g_eventData.sentByState = data->sentByState;
        g_eventData.sentByAction = data->sentByAction;
    }
    StackGuard guard(this);
    if (activeState->OnEvent(e)) return;
    for (auto& t : globalTransitions)
        if (t.event == e && DoTransition(t, true)) return;
    if (!activeState) return;
    for (auto& t : activeState->transitions)
        if (t.event == e && DoTransition(t, false)) return;
}

void Fsm::Event(const std::string& e) {
    PEventTarget self;
    Event(self, e);
}

void Fsm::Event(const PEventTarget& target, const std::string& e) {
    if (e.empty()) return;
    SetEventDataSentByInfo();
    const EventData sent = g_eventData;
    switch (target.target) {
        case 0: ProcessEvent(e); break;
        case 1: {
            GameObject* g = GetOwnerDefaultTarget(target.gameObject);
            BroadcastToGameObject(this, g, e, target.sendToChildren.Value(), target.excludeSelf.Value());
            break;
        }
        case 2: {
            GameObject* g = GetOwnerDefaultTarget(target.gameObject);
            if (!Alive(g) || W().CameraEvent(g, e)) break;
            const std::string& fn = target.fsmName.Value();
            std::vector<FsmComponent*> list;
            for (auto* c : g->GetAll<FsmComponent>()) list.push_back(c);
            for (auto* c : list) {
                if (!c->fsm || (!fn.empty() && c->fsm->name != fn)) continue;
                c->fsm->ProcessEvent(e);
                if (!fn.empty()) break;
            }
            break;
        }
        case 3:
            if (target.fsmComponent && target.fsmComponent->fsm) target.fsmComponent->fsm->ProcessEvent(e);
            break;
        case 4: {
            std::vector<FsmComponent*> all = W().fsmList;
            for (auto* c : all)
                if (c->fsm && (!target.excludeSelf.Value() || c->fsm.get() != this)) c->fsm->ProcessEvent(e, &sent);
            break;
        }
        case 5: if (hostFsm) hostFsm->ProcessEvent(e, &sent); break;
        case 6: for (auto* child : subFsms) if (child) child->ProcessEvent(e, &sent); break;
        default: break;
    }
    if (ExecutingFsm() != this) {
        StackGuard guard(this);
        UpdateStateChanges();
    }
}

int Fsm::SendDelayed(const PEventTarget* target, const std::string& e, float delay) {
    DelayedEvent d;
    if (target) { d.target = *target; d.hasTarget = true; }
    d.event = e;
    d.timer = delay;
    d.delay = delay;
    d.id = nextDelayedId++;
    delayedEvents.push_back(d);
    return d.id;
}

bool Fsm::DelayedEventSent(int id) const {
    for (const auto& d : delayedEvents)
        if (d.id == id) return d.finished;
    return true;  // removed after firing (or killed on exit)
}

void Fsm::UpdateDelayedEvents() {
    std::vector<DelayedEvent> current = delayedEvents;
    std::vector<int> fired;
    for (auto& d : current) {
        d.timer -= W().deltaTime;
        // Persist timer progress on the live entry.
        for (auto& live : delayedEvents) if (live.id == d.id) live.timer = d.timer;
        if (d.timer < 0) {
            const EventData saved = g_eventData;
            g_eventData = {};
            g_eventData.sentByFsm = this;
            if (d.hasTarget) Event(d.target, d.event);
            else Event(d.event);
            UpdateStateChanges();
            g_eventData = saved;
            fired.push_back(d.id);
        }
    }
    std::erase_if(delayedEvents, [&](const DelayedEvent& d) { return std::find(fired.begin(), fired.end(), d.id) != fired.end(); });
}

void Fsm::UpdateStateChanges() {
    int guard = 0;
    while (IsSwitchingState()) {
        SwitchState(switchToState);
        if (++guard > 4096) { W().Warn("FSM " + owner->name + "/" + name + " exceeded state switch guard"); switchToState = nullptr; break; }
    }
    for (auto& s : states) s->loopCount = 0;
}

bool Fsm::DoTransition(Transition& t, bool) {
    if (!t.toState) return false;
    lastTransition = &t;
    switchToState = t.toState;
    if (g_eventData.sentByFsm != this) UpdateStateChanges();
    return true;
}

void Fsm::SwitchState(State* to) {
    if (!to) { switchToState = nullptr; return; }
    if (activeState && activeStateEntered) ExitState(activeState);
    // Debug: HKSIM_FSMTRACE=<object name> prints every state entry (including same-frame chains).
    static const char* traceName = std::getenv("HKSIM_FSMTRACE");
    if (traceName && owner && owner->name == traceName)
        std::fprintf(stderr, "fsm %s/%s: %s -> %s\n", owner->name.c_str(), name.c_str(), activeState ? activeState->name.c_str() : "-", to->name.c_str());
    activeState = to;
    EnterState(to);
}

void Fsm::EnterState(State* s) {
    activeStateEntered = true;
    switchToState = nullptr;
    if (s->loopCount >= maxLoopCount) {
        W().Warn("FSM loop count exceeded in " + owner->name + "/" + name + "/" + s->name);
        if (component) component->enabled = false;
        finished = true;
        return;
    }
    s->OnEnter();
}

void Fsm::ExitState(State* s) {
    previousActiveState = s;
    activeState = nullptr;
    s->OnExit();
    if (!keepDelayedEvents) KillDelayedEvents();
}

void Fsm::OnTriggerEnter2D(Collider2D* other) {
    StackGuard guard(this);
    triggerCollider2D = other;
    trigger2dName = other && other->go ? other->go->name : std::string();
    if (!activeState) return;
    bool handled = false;
    for (size_t i = 0; i < activeState->activeActions.size(); i++) activeState->activeActions[i]->DoTriggerEnter2D(other);
    handled = IsSwitchingState();
    if (!handled) Event("TRIGGER ENTER 2D");
    UpdateStateChanges();
}
void Fsm::OnTriggerStay2D(Collider2D* other) {
    StackGuard guard(this);
    triggerCollider2D = other;
    trigger2dName = other && other->go ? other->go->name : std::string();
    if (!activeState) return;
    for (size_t i = 0; i < activeState->activeActions.size(); i++) activeState->activeActions[i]->DoTriggerStay2D(other);
    if (!IsSwitchingState()) Event("TRIGGER STAY 2D");
    UpdateStateChanges();
}
void Fsm::OnTriggerExit2D(Collider2D* other) {
    StackGuard guard(this);
    triggerCollider2D = other;
    trigger2dName = other && other->go ? other->go->name : std::string();
    if (!activeState) return;
    for (size_t i = 0; i < activeState->activeActions.size(); i++) activeState->activeActions[i]->DoTriggerExit2D(other);
    if (!IsSwitchingState()) Event("TRIGGER EXIT 2D");
    UpdateStateChanges();
}
void Fsm::OnCollisionEnter2D(const Collision2D& c) {
    StackGuard guard(this);
    collision2DInfo = c;
    collision2dName = c.gameObject ? c.gameObject->name : std::string();
    if (!activeState) return;
    for (size_t i = 0; i < activeState->activeActions.size(); i++) activeState->activeActions[i]->DoCollisionEnter2D(c);
    if (!IsSwitchingState()) Event("COLLISION ENTER 2D");
    UpdateStateChanges();
}
void Fsm::OnCollisionStay2D(const Collision2D& c) {
    StackGuard guard(this);
    collision2DInfo = c;
    collision2dName = c.gameObject ? c.gameObject->name : std::string();
    if (!activeState) return;
    for (size_t i = 0; i < activeState->activeActions.size(); i++) activeState->activeActions[i]->DoCollisionStay2D(c);
    if (!IsSwitchingState()) Event("COLLISION STAY 2D");
    UpdateStateChanges();
}
void Fsm::OnCollisionExit2D(const Collision2D& c) {
    StackGuard guard(this);
    collision2DInfo = c;
    collision2dName = c.gameObject ? c.gameObject->name : std::string();
    if (!activeState) return;
    for (size_t i = 0; i < activeState->activeActions.size(); i++) activeState->activeActions[i]->DoCollisionExit2D(c);
    if (!IsSwitchingState()) Event("COLLISION EXIT 2D");
    UpdateStateChanges();
}

// ---------------------------------------------------------------------------
// PlayMakerFSM component
void FsmComponent::Awake() {
    fsm = std::make_unique<Fsm>();
    fsm->component = this;
    fsm->owner = go;
    if (def) fsm->Load(*def);
    fsm->Init();
}
void FsmComponent::OnEnable() {
    go->world->fsmList.push_back(this);
    if (fsm) fsm->OnEnable();
}
void FsmComponent::Start() {
    if (fsm && !fsm->started) fsm->Start();
}
void FsmComponent::Update() {
    if (fsm && !fsm->finished && !fsm->manualUpdate) fsm->Update();
}
void FsmComponent::FixedUpdate() {
    if (fsm && fsm->handleFixedUpdate && !fsm->finished) fsm->FixedUpdate();
}
void FsmComponent::LateUpdate() {
    if (fsm && fsm->handleLateUpdate && !fsm->finished) fsm->LateUpdate();
}
void FsmComponent::OnDisable() {
    std::erase(go->world->fsmList, this);
    if (fsm && !fsm->finished) fsm->OnDisable();
    else if (fsm && fsm->started) fsm->Event("DISABLE");
}
void FsmComponent::OnDestroy() { std::erase(go->world->fsmList, this); }
void FsmComponent::OnTriggerEnter2D(Collider2D* c) { if (fsm && fsm->handleTriggerEnter2D && fsm->started && !fsm->finished) fsm->OnTriggerEnter2D(c); }
void FsmComponent::OnTriggerStay2D(Collider2D* c) { if (fsm && fsm->handleTriggerStay2D && fsm->started && !fsm->finished) fsm->OnTriggerStay2D(c); }
void FsmComponent::OnTriggerExit2D(Collider2D* c) { if (fsm && fsm->handleTriggerExit2D && fsm->started && !fsm->finished) fsm->OnTriggerExit2D(c); }
void FsmComponent::OnCollisionEnter2D(const Collision2D& c) { if (fsm && fsm->handleCollisionEnter2D && fsm->started && !fsm->finished) fsm->OnCollisionEnter2D(c); }
void FsmComponent::OnCollisionStay2D(const Collision2D& c) { if (fsm && fsm->handleCollisionStay2D && fsm->started && !fsm->finished) fsm->OnCollisionStay2D(c); }
void FsmComponent::OnCollisionExit2D(const Collision2D& c) { if (fsm && fsm->handleCollisionExit2D && fsm->started && !fsm->finished) fsm->OnCollisionExit2D(c); }

FsmComponent* FindFsm(GameObject* g, const std::string& fsmName) {
    if (!Alive(g)) return nullptr;
    for (auto* c : g->GetAll<FsmComponent>())
        if (c->fsm && (fsmName.empty() || c->fsm->name == fsmName)) return c;
    return nullptr;
}

void BroadcastToGameObject(Fsm* sender, GameObject* g, const std::string& e, bool children, bool excludeSelf) {
    if (!Alive(g)) return;
    if (g->world->CameraEvent(g, e)) return;
    const EventData sent = g_eventData;
    std::vector<Fsm*> list;
    for (auto* c : g->GetAll<FsmComponent>())
        if (c->fsm) list.push_back(c->fsm.get());
    for (Fsm* f : list)
        if (!excludeSelf || f != sender) f->ProcessEvent(e, &sent);
    if (children) {
        const auto kids = g->children;
        for (GameObject* child : kids) BroadcastToGameObject(sender, child, e, true, excludeSelf);
    }
}

void SendEventToGameObjectFsms(GameObject* g, const std::string& e) {
    if (!Alive(g)) return;
    if (g->world->CameraEvent(g, e)) return;
    for (auto* c : g->GetAll<FsmComponent>())
        if (c->fsm) c->fsm->Event(e);
}

}  // namespace nbl::hk
