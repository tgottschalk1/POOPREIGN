// Silksong (Team Cherry) MonoBehaviours and the actions that drive them.
// Sources: extracted/silksong/decompiled/TeamCherry.* (never committed).
#include <cmath>
#include <cstdio>
#include <cstdlib>

#include "hk/hk_action_util.hpp"
#include "hk/hk_behaviours.hpp"

namespace nbl::hk {

// TeamCherry.NestedFadeGroup.NestedFadeGroupBase: an alpha that multiplies
// down the hierarchy (every subclass shares the serialized `alpha`). FadeTo
// runs as a timer coroutine, linear or along an AnimationCurve.
class NestedFadeGroupC : public Component {
public:
    std::string type;
    float alpha = 1;
    bool fading = false, curved = false;
    float fadeFrom = 1, fadeTo = 1, fadeTime = 0, fadeElapsed = 0;
    PCurve curve;
    std::string_view TypeName() const override { return type; }
    void FadeTo(float to, float time, const PCurve* c = nullptr) {
        fading = false;
        if (go->ActiveInHierarchy() && time > 0 && (c || std::abs(alpha - to) > 1e-6f)) {
            fadeFrom = alpha; fadeTo = to; fadeTime = time; fadeElapsed = 0; fading = true;
            curved = c && !c->keys.empty();
            if (curved) curve = *c;
            return;
        }
        alpha = to;
    }
    void Update() override {
        if (!fading) return;
        fadeElapsed += go->world->deltaTime;
        const float t = std::clamp(fadeElapsed / fadeTime, 0.f, 1.f);
        alpha = fadeFrom + (fadeTo - fadeFrom) * (curved ? curve.Evaluate(t) : t);
        if (t >= 1) fading = false;
    }
};

float FadeAlpha(const GameObject* g) {
    float a = 1;
    for (const GameObject* p = g; p; p = p->parent)
        for (const auto& c : p->components)
            if (auto* f = dynamic_cast<const NestedFadeGroupC*>(c.get())) a *= f->alpha;
    return a;
}

namespace {
// BattleScene / BattleWave / BattleSceneEnemy (Silksong). Coroutines become
// timers driven from Update. Waves start in order; an enemy's HealthManager
// death decrements the count, and the last wave's end sends BATTLE END to the
// endScene FSM object (the boss) after the source pauses.
class BattleWaveC : public Component {
public:
    json data;
    std::string_view TypeName() const override { return "BattleWave"; }
    float startDelay = 0; int remainingToEnd = 0; bool activateOnStart = false;
    // BattleSceneEnemy.SetActive: enable/disable the FSMs under each enemy.
    void SetEnemiesActive(bool value) {
        std::function<void(GameObject*, bool)> walk = [&](GameObject* g, bool inEnemy) {
            const bool enemy = inEnemy || g->GetByName("BattleSceneEnemy");
            if (enemy) for (auto* f : g->GetAll<FsmComponent>()) SetComponentEnabled(f, value);
            for (auto* c : g->children) walk(c, enemy);
        };
        walk(go, false);
    }
    int AliveEnemies() const {
        int n = 0;
        for (auto* c : go->children) {
            if (!Alive(c)) continue;
            auto* hm = c->Get<HealthManager>();
            if (!hm || !hm->isDead) n++;
        }
        return n;
    }
};

class BattleSceneC : public Component {
public:
    json data;
    std::string_view TypeName() const override { return "BattleScene"; }
    std::vector<BattleWaveC*> waves;
    bool started = false, completed = false, starting = false;
    int currentWave = 0, currentEnemies = 0, enemiesToNext = 0;
    float startTimer = -1, waveTimer = -1, checkTimer = -1, endTimer = -1;
    int pendingWave = -1;
    World& Wd() { return *go->world; }
    GameObject* Ref(const char* key) { return Wd().Resolve(data.value(key, json()), go); }
    void Gates(const std::string& e) { if (GameObject* g = Ref("gates")) for (auto* c : g->children) SendEventToGameObjectFsms(c, e); }
    void Awake() override {
        for (const auto& w : JRefArray(data, "waves"))
            if (GameObject* g = Wd().Resolve(w, go))
                if (auto* bw = g->Get<BattleWaveC>()) {
                    waves.push_back(bw);
                    if (data.value("toggleWavesAwake", 0)) bw->SetEnemiesActive(true);
                }
    }
    void Start() override {
        // BattleWave.ChildInfo: HealthManager.SetBattleScene (after the HMs' own Awake).
        for (auto* w : waves) for (auto* c : w->go->children) if (auto* hm = c->Get<HealthManager>()) hm->battleScene = go;
        if (std::getenv("HKSIM_BATTLE")) std::fprintf(stderr, "battle: Start linked %zu waves\n", waves.size());
        if (data.value("toggleWavesAwake", 0)) for (auto* w : waves) w->SetEnemiesActive(false);
        if (GameObject* a = Ref("activeDuringBattle")) a->SetActive(false);
    }
    bool Message(std::string_view method, const MessageArg&) override {
        if (method == "StartBattle") { StartBattle(); return true; }
        if (method == "DecrementEnemy") { Decrement(); return true; }
        return false;
    }
    void OnTriggerEnter2D(Collider2D* other) override {
        if (other && other->go == Wd().hero && currentWave == 0 && !completed) StartBattle();
    }
    void StartBattle() {
        if (std::getenv("HKSIM_BATTLE")) std::fprintf(stderr, "battle: StartBattle (%zu waves)\n", waves.size());
        if (started || starting) return;
        starting = true;
        for (auto* c : go->GetAll<Collider2D>()) c->enabled = false;
        if (GameObject* cl = Ref("camLocks")) cl->SetActive(true);
        Gates("BG CLOSE");
        startTimer = data.value("battleStartPause", 0.f);
    }
    void StartWave(int n) {
        if (std::getenv("HKSIM_BATTLE")) std::fprintf(stderr, "battle: start wave %d of %zu\n", n, waves.size());
        if (n >= int(waves.size())) return;
        BattleWaveC* w = waves[size_t(n)];
        w->SetEnemiesActive(true);
        SendEventToGameObjectFsms(w->go, "WAVE QUEUED");
        pendingWave = n;
        waveTimer = w->startDelay;
    }
    void WaveStarted(int n) {
        BattleWaveC* w = waves[size_t(n)];
        SendEventToGameObjectFsms(w->go, "WAVE START");
        auto kids = w->go->children;
        for (auto* c : kids) {
            if (c->Get<HealthManager>()) currentEnemies++;
            if (w->activateOnStart) c->SetActive(true);
            if (c->Get<FsmComponent>()) SendEventToGameObjectFsms(c, "BATTLE START");
        }
        enemiesToNext = w->remainingToEnd;
        currentWave = n;
        checkTimer = 1;
    }
    void WaveEnd() {
        if (!started) return;
        if (currentWave >= int(waves.size()) - 1) { if (!completed) { completed = true; started = false; endTimer = 1 + data.value("battleEndPause", 3.f); } }
        else StartWave(currentWave + 1);
    }
    void Decrement() {
        currentEnemies--;
        if (std::getenv("HKSIM_BATTLE")) std::fprintf(stderr, "battle: decrement -> %d (to next %d, wave %d)\n", currentEnemies, enemiesToNext, currentWave);
        if (currentEnemies <= enemiesToNext) WaveEnd(); else CheckEnemies();
    }
    void CheckEnemies() {
        int n = 0;
        for (int i = 0; i <= currentWave && i < int(waves.size()); i++) n += waves[size_t(i)]->AliveEnemies();
        if (n <= enemiesToNext) { currentEnemies = n; WaveEnd(); }
    }
    void Update() override {
        const float dt = Wd().deltaTime;
        if (startTimer >= 0 && (startTimer -= dt) < 0) {
            if (GameObject* a = Ref("activeDuringBattle")) a->SetActive(true);
            started = true; starting = false;
            StartWave(0);
        }
        if (waveTimer >= 0 && (waveTimer -= dt) < 0 && pendingWave >= 0) { const int n = pendingWave; pendingWave = -1; WaveStarted(n); }
        if (checkTimer >= 0 && (checkTimer -= dt) < 0 && started) CheckEnemies();
        if (endTimer >= 0 && (endTimer -= dt) < 0) {
            if (GameObject* cl = Ref("camLocks"); cl && !data.value("dontDisableCamlocksOnEnd", 0)) cl->SetActive(false);
            if (data.value("openGatesOnEnd", 0)) Gates("BG OPEN");
            if (GameObject* e = Ref("endScene")) SendEventToGameObjectFsms(e, "BATTLE END");
            if (GameObject* a = Ref("activeDuringBattle")) a->SetActive(false);
            const std::string reg = data.value("battleEndEventRegister", std::string());
            if (!reg.empty()) EventRegisterSend(Wd(), reg);
        }
    }
};

}  // namespace (battle)

bool SilksongBattleDecrement(GameObject* scene, bool) {
    for (auto& c : scene->components) if (auto* b = dynamic_cast<BattleSceneC*>(c.get())) { b->Decrement(); return true; }
    return false;
}

namespace {

// PlayerDataTest (Silksong): any test group passes when all its tests pass;
// no groups = pass. PlayerData defaults are false / 0 / "".
bool PlayerDataTestFulfilled(World& w, const json& test) {
    const auto& groups = JRefArray(test, "TestGroups");
    if (groups.empty()) return true;
    for (const auto& group : groups) {
        bool all = true;
        for (const auto& t : JRefArray(group, "Tests")) {
            const json& v = w.playerData["pd:" + t.value("FieldName", std::string())];
            const int type = t.value("Type", 0);
            bool ok = false;
            if (type == 0) ok = (v.is_boolean() && v.get<bool>()) == (t.value("BoolValue", 0) != 0);
            else if (type == 4) {
                const std::string text = v.is_string() ? v.get<std::string>() : std::string(), want = t.value("StringValue", std::string());
                const int st = t.value("StringType", 0);
                ok = st == 0 ? text == want : st == 1 ? text != want : st == 2 ? text.find(want) != std::string::npos : text.find(want) == std::string::npos;
            } else {
                const float have = v.is_number() ? v.get<float>() : 0.f;
                const float want = type == 2 ? t.value("FloatValue", 0.f) : float(t.value("IntValue", 0));
                const int nt = t.value("NumType", 0);
                ok = nt == 0 ? have == want : nt == 1 ? have != want : nt == 2 ? have < want : have > want;
            }
            if (!ok) { all = false; break; }
        }
        if (all) return true;
    }
    return false;
}

// TestGameObjectActivator: activates one object and deactivates the other
// from PlayerData/quest/tool/entry-gate tests. Quests are not tracked (no
// quest is available/accepted) and no Hornet tool is equipped, so a listed
// quest or tool test fails, as for a save that has neither.
class TestGameObjectActivatorC : public Component {
public:
    json data;
    bool hasStarted = false;
    std::string_view TypeName() const override { return "TestGameObjectActivator"; }
    void Evaluate() {
        World& w = *go->world;
        bool flag = PlayerDataTestFulfilled(w, JRefObject(data, "playerDataTest"));
        if (flag && !JRefArray(data, "questTests").empty()) flag = false;
        if (flag && !JRefArray(data, "equipTests").empty()) flag = false;
        if (flag && !JRefArray(data, "entryGateWhitelist").empty()) flag = false;  // entry gate is "" (Lab entry)
        if (flag && !JRefNull(data, "checkActive").is_null())
            if (GameObject* c = w.Resolve(data["checkActive"], go)) flag = c->ActiveInHierarchy() == (data.value("expectedActive", 0) != 0);
        if (GameObject* a = w.Resolve(JRefNull(data, "activateGameObject"), go)) a->SetActive(flag);
        if (GameObject* d = w.Resolve(JRefNull(data, "deactivateGameObject"), go)) d->SetActive(!flag);
        const std::string reg = data.value(flag ? "activateEventRegister" : "deactivateEventRegister", std::string());
        if (!reg.empty()) EventRegisterSend(w, reg);
    }
    void Start() override { Evaluate(); hasStarted = true; }
    void OnEnable() override { if (hasStarted) Evaluate(); }
};

const bool kRegistered = [] {
    auto& r = BehaviourRegistry();
    r["BattleScene"] = [](GameObject*, const json& d) -> std::unique_ptr<Component> { auto c = std::make_unique<BattleSceneC>(); c->data = d; return c; };
    r["BattleWave"] = [](GameObject*, const json& d) -> std::unique_ptr<Component> {
        auto c = std::make_unique<BattleWaveC>();
        c->data = d;
        c->startDelay = d.value("startDelay", 0.f);
        c->remainingToEnd = d.value("remainingEnemyToEnd", 0);
        c->activateOnStart = d.value("activateEnemiesOnStart", 0) != 0;
        return c;
    };
    r["TestGameObjectActivator"] = [](GameObject*, const json& d) -> std::unique_ptr<Component> {
        auto c = std::make_unique<TestGameObjectActivatorC>();
        c->data = d;
        return c;
    };
    for (const char* name : {"NestedFadeGroup", "NestedFadeGroupSpriteRenderer", "NestedFadeGroupTK2DSprite", "NestedFadeGroupParticleSystem",
                             "NestedFadeGroupTextMesh", "NestedFadeGroupTintRendererGroup", "NestedFadeGroupSetMaterialPropertyBlocks",
                             "NestedFadeGroupMaterialFloatProperty", "NestedFadeGroupCanvasGroup", "NestedFadeGroupBlurPlane"})
        r[name] = [n = std::string(name)](GameObject*, const json& d) -> std::unique_ptr<Component> {
            auto c = std::make_unique<NestedFadeGroupC>();
            c->type = n;
            c->alpha = d.value("alpha", 1.f);
            return c;
        };
    return true;
}();

NestedFadeGroupC* FadeGroup(GameObject* g) {
    if (!g) return nullptr;
    NestedFadeGroupC* any = nullptr;
    for (auto& c : g->components)
        if (auto* f = dynamic_cast<NestedFadeGroupC*>(c.get())) { if (f->type == "NestedFadeGroup") return f; if (!any) any = f; }
    return any;
}

class FadeNestedFadeGroupAction : public Action {
    POwner target; PFloat toAlpha, fadeTime; PCurve curve; bool hasCurve;
public:
    explicit FadeNestedFadeGroupAction(const ParamReader& p) : target(p.Owner("Target")), toAlpha(p.Float("ToAlpha")), fadeTime(p.Float("FadeTime")),
        curve(p.Has("Curve") ? p.Curve("Curve") : PCurve{}), hasCurve(p.Has("Curve")) {}
    void OnEnter() override {
        if (auto* f = FadeGroup(fsm->GetOwnerDefaultTarget(target))) f->FadeTo(toAlpha.Value(), fadeTime.Value(), hasCurve ? &curve : nullptr);
        Finish();
    }
};
static RegisterAction regFade1("FadeNestedFadeGroup", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<FadeNestedFadeGroupAction>(p); });
static RegisterAction regFade2("FadeNestedFadeGroupV2", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<FadeNestedFadeGroupAction>(p); });
static RegisterAction regFade3("FadeNestedFadeGroupV3", [](const ParamReader& p) -> std::unique_ptr<Action> { return std::make_unique<FadeNestedFadeGroupAction>(p); });

// GameManager.GetEntryGateName: the arena is entered from the Lab, not through
// a scene gate, which the source treats as starting inside the scene.
class GetEntryGateName : public Action {
    PString store;
public:
    explicit GetEntryGateName(const ParamReader& p) : store(p.String("StoreValue")) {}
    void OnEnter() override { store.Set(std::string()); Finish(); }
};
HK_ACTION(GetEntryGateName);

// DarknessRegion levels change Hornet's light radius; the native player has none.
class SetDarknessLevel : public Action {
    PInt store;
public:
    explicit SetDarknessLevel(const ParamReader& p) : store(p.Int("StoreCurrentLevel")) {}
    void OnEnter() override { if (Owner()->ActiveInHierarchy()) { store.Set(0); Finish(); } }
};
HK_ACTION(SetDarknessLevel);

class SetGameObjectSelf : public Action {
    PGo variable; POwner target; bool every;
    void Do() { if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) variable.Set(g); }
public:
    explicit SetGameObjectSelf(const ParamReader& p) : variable(p.Go("variable")), target(p.Owner("gameObject")), every(p.PlainBool("everyFrame")) {}
    void OnEnter() override { Do(); if (!every) Finish(); }
    void OnUpdate() override { Do(); }
};
HK_ACTION(SetGameObjectSelf);

class SetTransformParent : public Action {
    POwner target; PGo parent; PBool worldStays;
public:
    explicit SetTransformParent(const ParamReader& p) : target(p.Owner("gameObject")), parent(p.Go("parent")), worldStays(p.Bool("worldPositionStays")) {}
    void OnEnter() override { if (GameObject* g = fsm->GetOwnerDefaultTarget(target)) g->SetParent(parent.Value(), worldStays.Value()); Finish(); }
};
HK_ACTION(SetTransformParent);

// Stereo pan is not reproduced by the host's positional one-shots; the source
// timing (finishes once the pan reaches its target) is kept.
class PanAudio : public Action {
    PFloat target, overTime; float elapsed = 0;
public:
    explicit PanAudio(const ParamReader& p) : target(p.Float("targetPan")), overTime(p.Float("overTime")) {}
    void OnEnter() override { elapsed = 0; }
    void OnUpdate() override { if ((elapsed += W().deltaTime) >= overTime.Value()) Finish(); }
};
HK_ACTION(PanAudio);

}  // namespace
}  // namespace nbl::hk
