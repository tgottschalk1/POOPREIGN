// Source action ports first needed by Silksong's original boss scenes.
#include "hk/hk_action_util.hpp"
#include "hk/hk_behaviours.hpp"

namespace nbl::hk {

// --------------------------------------------------------------- World helpers
const json* World::Asset(const std::string& id) const {
    if (id.empty()) return nullptr;
    const auto it = data.find("assets");
    if (it == data.end() || !it->is_object()) return nullptr;
    const auto a = it->find(id);
    return a == it->end() || !a->is_object() ? nullptr : &(*a)["data"];
}

std::string World::SelectClip(const std::string& tableId, float& volume, float& pitch, bool forcePlay, bool ignoreProbability) {
    const json* t = Asset(tableId);
    if (!t) return {};
    if (!forcePlay && realtime < clipCooldowns[tableId]) return {};
    if (!forcePlay && !ignoreProbability && Random01() > t->value("totalProbability", 1.f)) return {};
    const auto& clips = t->value("clips", json::array());
    std::vector<std::pair<std::string, float>> options;
    const bool noRepeat = t->value("disallowRepeatingPrevious", 0) != 0;
    for (const auto& c : clips) {
        const std::string id = c.contains("Clip") ? ResolveAsset(c["Clip"]) : std::string();
        if (id.empty()) continue;
        if (noRepeat && clips.size() > 1 && id == previousClips[tableId]) continue;
        options.push_back({id, c.value("Probability", 1.f)});
    }
    if (options.empty()) return {};
    float total = 0;
    for (auto& o : options) total += o.second;
    float r = RandomRange(0.f, total);
    std::string chosen = options.back().first;
    for (auto& o : options) { if (r < o.second) { chosen = o.first; break; } r -= o.second; }
    previousClips[tableId] = chosen;
    volume = RandomRange(t->value("volumeMin", 1.f), t->value("volumeMax", 1.f));
    pitch = RandomRange(t->value("pitchMin", 1.f), t->value("pitchMax", 1.f));
    if (const float cd = t->value("cooldownDuration", 0.f); cd > 0) clipCooldowns[tableId] = realtime + cd;
    return chosen;
}

void World::PlayClipTable(const std::string& tableId, Vec3 at, float pitchOffset, bool forcePlay) {
    float volume = 1, pitch = 1;
    const std::string clip = SelectClip(tableId, volume, pitch, forcePlay);
    if (!clip.empty()) host->PlayOneShot(clip, volume, pitch + pitchOffset, at);
}

void World::DamageHeroDirect(GameObject* source, int damage, int hazardType) {
    if (!source || damage <= 0 || !hero) return;
    const HeroHit hit{source, damage, hazardType, source->Position().x > hero->Position().x ? 1 : -1};
    if (!heroContact.source || (hit.RespawnsHero() && !heroContact.RespawnsHero()) || (heroContact.hazardType == 0 && hazardType != 0)) heroContact = hit;
}

bool World::HeroCanTakeDamage() {
    const json& inv = playerData["pd:isInvincible"];
    return heroCanTakeDamage && !(inv.is_boolean() && inv.get<bool>());
}

bool HeroControllerC::Invoke(std::string_view method, const std::vector<MessageArg>& args, MessageArg& result) {
    World& w = *go->world;
    auto intArg = [&](size_t i, int def) { return i < args.size() && args[i].kind == MessageArg::Kind::Int ? args[i].i : def; };
    if (method == "CanTakeDamage" || method == "CanTakeDamageIgnoreInvul") {
        result.kind = MessageArg::Kind::Bool;
        result.b = w.HeroCanTakeDamage();
    } else if (method == "TakeQuickDamage" || method == "TakeQuickDamageSimple") {
        // Damage without knockback or i-frames (multi-hit wounds); the host applies it.
        w.DamageHeroDirect(w.heroContact.source ? w.heroContact.source : go, intArg(0, 1), 1);
    } else if (method == "TakeChompDamage") {
        w.DamageHeroDirect(go, 1, 1);
    } else if (method == "WillDoBellBindHit" || method == "IsParryingActive" || method == "IsParryInvulnerable") {
        result.kind = MessageArg::Kind::Bool;
        result.b = false;
    } else {
        return Message(method, args.empty() ? MessageArg{} : args[0]);
    }
    return true;
}

bool World::HeroCState(const std::string& name) const {
    if (const auto it = heroCState.find(name); it != heroCState.end()) return it->second;
    if (!hero) return false;
    if (name == "onGround") return GroundBelow({hero->Position().x, hero->Position().y - KnightFeetOffset}, .2f);
    if (name == "facingRight") return hero->localScale.x < 0;  // the Knight sprite faces left at +x scale
    return false;
}

namespace {
class FindNamedChild : public Action {
    POwner target; PGo result;
public:
    explicit FindNamedChild(const ParamReader& p):target(p.Owner("gameObject")),result(p.Go("storeResult")) {}
    void OnEnter() override {
        if(auto* g=fsm->GetOwnerDefaultTarget(target); g && result.var) result.Set(g->Find(result.var->name));
        Finish();
    }
};
HK_ACTION(FindNamedChild);

class GetGuidReferenceHolderGameObject : public Action {
    POwner target; PGo result;
public:
    explicit GetGuidReferenceHolderGameObject(const ParamReader& p):target(p.Owner("Target")),result(p.Go("StoreGameObject")) {}
    void OnEnter() override {
        auto* g=fsm->GetOwnerDefaultTarget(target);
        auto* holder=g?dynamic_cast<GenericBehaviour*>(g->GetByName("GuidReferenceHolder")):nullptr;
        GameObject* found=nullptr;
        if(holder) {
            found=W().Resolve(JRefNull(holder->data, "localOverride"),g);
            if(!found) {
                const auto& reference=JRefObject(holder->data, "reference");
                const auto& guid=JRefNull(reference, "serializedGuid");
                if(!guid.is_null()) for(const auto& candidate:W().objects)
                    if(auto* c=dynamic_cast<GenericBehaviour*>(candidate->GetByName("GuidComponent")); c && JRefNull(c->data, "serializedGuid")==guid) {found=candidate.get();break;}
            }
        }
        result.Set(found);
        Finish();
    }
};
HK_ACTION(GetGuidReferenceHolderGameObject);

// The native player has no Needolin/performance input. Preserve the source
// negative branch instead of inventing performance-based boss reactions.
class CheckHeroPerformanceRegionV2 : public Action {
    std::string none; PEnum state; bool every;
    void Check() {state.Set(0);if(!none.empty())fsm->Event(none);}
public:
    explicit CheckHeroPerformanceRegionV2(const ParamReader& p):none(p.Event("None")),state(p.Enum("StoreState")),every(p.PlainBool("EveryFrame",true)) {}
    void OnEnter() override {Check();if(!every)Finish();}
    void OnUpdate() override {if(every)Check();}
};
HK_ACTION(CheckHeroPerformanceRegionV2);
static RegisterAction performanceV1("CheckHeroPerformanceRegion",[](const ParamReader& p){return std::make_unique<CheckHeroPerformanceRegionV2>(p);});

class GetGrandparent : public Action {
    POwner target; PGo result;
public:
    explicit GetGrandparent(const ParamReader& p):target(p.Owner("gameObject")),result(p.Go("storeResult")){}
    void OnEnter() override {auto* g=fsm->GetOwnerDefaultTarget(target);result.Set(g&&g->parent?g->parent->parent:nullptr);Finish();}
};
HK_ACTION(GetGrandparent);
static RegisterAction grandParent("GetGrandParent",[](const ParamReader& p){return std::make_unique<GetGrandparent>(p);});

class MultiplyIntByFloat : public Action {
    PInt number,result;PFloat factor;bool every,ceil;
    void Do(){const float v=number.Value()*factor.Value();result.Set(int(ceil?std::ceil(v):v));}
public:
    explicit MultiplyIntByFloat(const ParamReader& p):number(p.Int("integer")),result(p.Int("storeResult")),factor(p.Float("multiplyFloat")),every(p.PlainBool("everyFrame")),ceil(p.PlainBool("forceRoundUp")){}
    void OnEnter() override{Do();if(!every)Finish();} void OnUpdate() override{Do();}
};
HK_ACTION(MultiplyIntByFloat);

class EnumCompare : public Action {
    PEnum a,b;PBool result;std::string equal,unequal;bool every;
    void Do(){const bool same=a.Value()==b.Value();result.Set(same);fsm->Event(same?equal:unequal);}
public:
    explicit EnumCompare(const ParamReader& p):a(p.Enum("enumVariable")),b(p.Enum("compareTo")),result(p.Bool("storeResult")),equal(p.Event("equalEvent")),unequal(p.Event("notEqualEvent")),every(p.PlainBool("everyFrame")){}
    void OnEnter() override{Do();if(!every)Finish();} void OnUpdate() override{Do();}
};
HK_ACTION(EnumCompare);

class CheckIsBlackThreaded : public Action {
    POwner target;PBool result;std::string yes,no;bool every;
    void Do(){bool threaded=false;for(auto* g=fsm->GetOwnerDefaultTarget(target);g;g=g->parent)if(auto* c=dynamic_cast<GenericBehaviour*>(g->GetByName("BlackThreadState"))) {threaded=c->data.value("isVisiblyThreaded",false);break;}result.Set(threaded);fsm->Event(threaded?yes:no);}
public:
    explicit CheckIsBlackThreaded(const ParamReader& p):target(p.Owner("Target")),result(p.Bool("StoreValue")),yes(p.Event("TrueEvent")),no(p.Event("FalseEvent")),every(p.PlainBool("EveryFrame")){}
    void OnEnter() override{Do();if(!every)Finish();} void OnUpdate() override{Do();}
};
HK_ACTION(CheckIsBlackThreaded);

class FindAlertRange : public Action {
    POwner target;PObj result;std::string child;
public:
    explicit FindAlertRange(const ParamReader& p):target(p.Owner("target")),result(p.Obj("storeResult")),child(p.PlainString("childName")){}
    void OnEnter() override{auto* g=fsm->GetOwnerDefaultTarget(target);GameObject* found=nullptr;if(g)for(auto* c:g->children)if((child.empty()||c->name==child)&&c->GetByName("AlertRange")){found=c;break;}result.Set(found?found->defId:std::string());Finish();}
};
HK_ACTION(FindAlertRange);

class CheckAlertRange : public Action {
    PObj range;PBool result;PFloat inDelay,outDelay;std::string yes,no;bool every,previous=false;float timer=0;
    void Do(bool first){auto* g=W().ResolveId(range.Value(),Owner());if(!g)return;const bool in=AlertRangeObjectHeroInRange(g);/* the range may be detached from its owner */if(first||in!=previous){timer=in?inDelay.Value():outDelay.Value();previous=in;}if(timer<=0||!every){result.Set(in);fsm->Event(in?yes:no);}else timer-=DeltaTime();}
public:
    explicit CheckAlertRange(const ParamReader& p):range(p.Obj("alertRange")),result(p.Bool("storeResult")),inDelay(p.Float("InRangeDelay")),outDelay(p.Float("OutOfRangeDelay")),yes(p.Event("InRangeEvent")),no(p.Event("OutOfRangeEvent")),every(p.PlainBool("everyFrame")){}
    void OnEnter() override{Do(true);if(!every)Finish();}void OnUpdate() override{Do(false);}
};
HK_ACTION(CheckAlertRange);

class CheckFacingTarget : public Action {
    POwner self;PGo target;PBool result,inverse;std::string yes,no;bool every,right;
    void Do(){auto* g=fsm->GetOwnerDefaultTarget(self);auto* t=target.Value();if(!g||!t){Finish();return;}bool facesRight=right?g->LossyScale().x>=0:g->LossyScale().x<0;bool facing=facesRight==(g->Position().x<t->Position().x);result.Set(facing);SendEventToGameObjectFsms(g,facing?yes:no);}
public:
    explicit CheckFacingTarget(const ParamReader& p):self(p.Owner("facingObject")),target(p.Go("target")),result(p.Bool("facingBool")),inverse(p.Bool("notFacingBool")),yes(p.Event("facingEvent")),no(p.Event("notFacingEvent")),every(p.PlainBool("everyFrame")),right(p.PlainBool("spriteFacesRight")){}
    void OnEnter() override{Do();if(!every)Finish();}void OnUpdate() override{Do();}
};
HK_ACTION(CheckFacingTarget);

class SetRecoilBlocked : public Action {
    POwner target;std::array<PBool,4> blocked;
public:
    explicit SetRecoilBlocked(const ParamReader& p):target(p.Owner("Target")),blocked{p.Bool("IsRightBlocked"),p.Bool("IsUpBlocked"),p.Bool("IsLeftBlocked"),p.Bool("IsDownBlocked")}{}
    void OnEnter() override{if(auto* g=fsm->GetOwnerDefaultTarget(target))if(auto* r=g->Get<Recoil>())for(int i=0;i<4;i++)if(!blocked[i].IsNone())r->directionBlocked[i]=blocked[i].Value();Finish();}
};
HK_ACTION(SetRecoilBlocked);

class SetVelocityByScale : public Action {
    POwner target;PFloat speed,y;bool every;
    void Do(){auto* g=fsm->GetOwnerDefaultTarget(target);if(auto* rb=Body(g)){rb->velocity.x=speed.Value()*(g->localScale.x>0?1:-1);if(!y.IsNone())rb->velocity.y=y.Value();}}
public:
    explicit SetVelocityByScale(const ParamReader& p):target(p.Owner("gameObject")),speed(p.Float("speed")),y(p.Float("ySpeed")),every(p.PlainBool("everyFrame")){}
    void OnEnter() override{Do();if(!every)Finish();}void OnUpdate() override{Do();}
};
HK_ACTION(SetVelocityByScale);

class SetPosition2D : public Action {
    POwner target;PVec2 vector;PFloat x,y;bool every,late,upper;int space;
    void Do(){auto* g=fsm->GetOwnerDefaultTarget(target);if(!g)return;Vec3 at=space==0?g->Position():g->localPosition;const auto v=vector.Value();if(!vector.IsNone()){at.x=v.x;at.y=v.y;}if(!upper||vector.IsNone()){if(!x.IsNone())at.x=x.Value();if(!y.IsNone())at.y=y.Value();}if(space==0)g->SetPosition(at);else g->localPosition=at;}
public:
    explicit SetPosition2D(const ParamReader& p):target(p.Owner(p.Has("GameObject")?"GameObject":"gameObject")),vector(p.Vector2(p.Has("GameObject")?"Vector":"vector")),x(p.Float(p.Has("GameObject")?"X":"x")),y(p.Float(p.Has("GameObject")?"Y":"y")),every(p.PlainBool(p.Has("GameObject")?"EveryFrame":"everyFrame")),late(p.PlainBool("lateUpdate")),upper(p.Has("GameObject")),space(p.PlainInt(p.Has("GameObject")?"Space":"space")){}
    void Awake() override{if(late)fsm->handleLateUpdate=true;}
    void OnEnter() override{if(upper||(!every&&!late)){Do();if(!every)Finish();}}
    void OnUpdate() override{if(!late)Do();}void OnLateUpdate() override{if(late){Do();if(!every)Finish();}}
};
HK_ACTION(SetPosition2D);
static RegisterAction pos2d("SetPosition2d",[](const ParamReader& p){return std::make_unique<SetPosition2D>(p);});

class GetPosition2d : public Action {
    POwner target;PVec2 vector;PFloat x,y;int space;bool every;
    void Do(){if(auto* g=fsm->GetOwnerDefaultTarget(target)){auto at=space==0?g->Position():g->localPosition;vector.Set({at.x,at.y});x.Set(at.x);y.Set(at.y);}}
public:
    explicit GetPosition2d(const ParamReader& p):target(p.Owner("gameObject")),vector(p.Vector2("vector")),x(p.Float("x")),y(p.Float("y")),space(p.PlainInt("space")),every(p.PlainBool("everyFrame")){}
    void OnEnter() override{Do();if(!every)Finish();}void OnUpdate() override{Do();}
};
HK_ACTION(GetPosition2d);

class RunFSM : public Action {
    json control;std::unique_ptr<Fsm> child;std::string done;bool every,restart=false;
    void Output(){if(!child)return;for(const auto& out:JRefArray(control, "outputVariables")) {const auto& v=JRefObject(out, "variable");std::string n=v.value("name",std::string());auto* from=child->FindAnyVar(n);const auto f=JRefObject(out, "fsmVar");const auto to=f.value("variableName",std::string());if(from&&!to.empty())if(auto* dest=fsm->FindVar(from->value.type,to))dest->value=from->value;}}
    void Check(){Output();if(child&&child->finished){if(every)restart=true;else{Finish();fsm->Event(done);}}}
public:
    explicit RunFSM(const ParamReader& p):control(JRefObject(p.Raw("fsmTemplateControl"), "template_control")),done(p.Event("finishEvent")),every(p.PlainBool("everyFrame")){}
    void Awake() override {
        const auto& ref=JRefObject(control, "target");const auto id=ref.value("asset",std::string());
        const auto& all=JRefObject(W().data, "templates");if(!all.is_object()||!all.contains(id))return;
        child=std::make_unique<Fsm>();child->owner=Owner();child->hostFsm=fsm;fsm->subFsms.push_back(child.get());child->Load(all.at(id));child->Init();
        fsm->handleFixedUpdate=true;fsm->handleLateUpdate=true;
    }
    void OnEnter() override {
        restart=false;if(!child){W().Warn("Missing nested FSM template in "+Owner()->name+"/"+fsm->name);Finish();return;}
        for(const auto& row:JRefArray(control, "inputVariables")) {
            std::string name=JRefObject(row, "variable").value("name",std::string());auto* dest=child->FindAnyVar(name);if(!dest)continue;
            json wrapped{{"input",{{"fsmvar",JRefObject(row, "fsmVar")}}}};ParamReader reader{fsm,wrapped};dest->value=reader.FsmVarP("input").Get();
        }
        child->OnEnable();if(!child->started)child->Start();Check();
    }
    void OnUpdate() override{if(restart)OnEnter();else if(child&&!child->finished){child->Update();Check();}}
    void OnFixedUpdate() override{if(child&&!child->finished&&child->handleFixedUpdate){child->FixedUpdate();Check();}}
    void OnLateUpdate() override{if(child&&!child->finished&&child->handleLateUpdate){child->LateUpdate();Check();}}
    void OnExit() override{if(child)child->OnDisable();}
};
HK_ACTION(RunFSM);
// Silksong CallMethodProper: all arguments and the return value.
class SsCallMethodProper : public Action {
    POwner target; PString behaviour, method; std::vector<PFsmVar> parameters; PFsmVar storeResult;
    static MessageArg Arg(const PFsmVar& p) {
        MessageArg a; const Value v = p.Get();
        switch (p.type) {
            case VarType::Bool: a.kind = MessageArg::Kind::Bool; a.b = v.b; break;
            case VarType::Int: case VarType::Enum: a.kind = MessageArg::Kind::Int; a.i = v.i; break;
            case VarType::Float: a.kind = MessageArg::Kind::Float; a.f = v.f; break;
            case VarType::String: a.kind = MessageArg::Kind::String; a.s = v.s; break;
            case VarType::GameObject: a.kind = MessageArg::Kind::GameObject; a.go = v.go; break;
            case VarType::Vector2: a.kind = MessageArg::Kind::Vector2; a.v = v.v; break;
            case VarType::Vector3: a.kind = MessageArg::Kind::Vector3; a.v = v.v; break;
            default: break;
        }
        return a;
    }
public:
    explicit SsCallMethodProper(const ParamReader& p) : target(p.Owner("gameObject")), behaviour(p.String("behaviour")), method(p.String("methodName")), parameters(p.FsmVarArray("parameters")), storeResult(p.FsmVarP("storeResult")) {}
    void OnEnter() override {
        if (GameObject* g = fsm->GetOwnerDefaultTarget(target))
            if (Component* c = g->GetByName(behaviour.Value())) {
                std::vector<MessageArg> args;
                for (const auto& p : parameters) args.push_back(Arg(p));
                MessageArg r;
                c->Invoke(method.Value(), args, r);
                if (storeResult.var && r.kind != MessageArg::Kind::None) {
                    Value v = storeResult.Get();
                    if (r.kind == MessageArg::Kind::Bool) v.b = r.b;
                    else if (r.kind == MessageArg::Kind::Int) v.i = r.i;
                    else if (r.kind == MessageArg::Kind::Float) v.f = r.f;
                    else if (r.kind == MessageArg::Kind::String) v.s = r.s;
                    else if (r.kind == MessageArg::Kind::GameObject) v.go = r.go;
                    storeResult.Set(v);
                }
            }
        Finish();
    }
};
static RegisterSilksongAction ssCallMethodProper("CallMethodProper", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<SsCallMethodProper>(p); });

class FinishFSM : public Action {
public:
    explicit FinishFSM(const ParamReader&){}
    void OnEnter() override{fsm->finished=true;Finish();}
};
HK_ACTION(FinishFSM);
}
}
