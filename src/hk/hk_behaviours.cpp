// Ports of Hollow Knight MonoBehaviours (Assembly-CSharp) used by the boss scenes.
#include "hk/hk_behaviours.hpp"

#include "hk/hk_fsm.hpp"
#include "hk/hk_particles.hpp"

namespace nbl::hk {

namespace {
float JF(const json& d, const char* k, float def = 0) {
    if (!d.is_object()) return def;
    auto it = d.find(k);
    if (it == d.end()) return def;
    if (it->is_number()) return it->get<float>();
    if (it->is_boolean()) return it->get<bool>() ? 1.f : 0.f;
    return def;
}
bool JB(const json& d, const char* k, bool def = false) { return JF(d, k, def ? 1.f : 0.f) != 0; }
Vec3 JV(const json& d, const char* k) {
    if (!d.is_object() || !d.contains(k) || !d[k].is_object()) return {};
    return {JF(d[k], "x"), JF(d[k], "y"), JF(d[k], "z")};
}
GameObject* JGo(World& w, GameObject* ctx, const json& d, const char* k) {
    if (!d.is_object() || !d.contains(k) || d[k].is_null()) return nullptr;
    return w.Resolve(d[k], ctx);
}
std::string JS(const json& d, const char* k) {
    if (!d.is_object() || !d.contains(k) || !d[k].is_string()) return {};
    return d[k].get<std::string>();
}
template <class T> void Register(const char* name, std::function<std::unique_ptr<Component>(GameObject*, const json&)> f) { BehaviourRegistry()[name] = std::move(f); }
}  // namespace

// ---------------------------------------------------------------------------
AudioEventDef ReadAudioEvent(World& w, const json& j) {
    AudioEventDef e;
    if (!j.is_object()) return e;
    if (j.contains("Clip") && j["Clip"].is_object()) e.clip = w.ResolveAsset(j["Clip"]);
    e.pitchMin = JF(j, "PitchMin", 1);
    e.pitchMax = JF(j, "PitchMax", 1);
    e.volume = JF(j, "Volume", 1);
    return e;
}
void AudioEventDef::Play(World& w, Vec3 at) const {
    if (clip.empty() || volume <= 0) return;
    w.host->PlayOneShot(clip, volume, w.RandomRange(pitchMin, pitchMax), at);
}

int CardinalDirection(float degrees) {
    float a = std::fmod(degrees, 360.f);
    if (a < 0) a += 360;
    if (a >= 45 && a <= 135) return 1;
    if (a > 135 && a < 225) return 2;
    if (a >= 225 && a <= 315) return 3;
    return 0;
}

int BossLevel(World& w) {
    auto it = w.playerData.find("bossLevel");
    return it != w.playerData.end() && it->second.is_number() ? it->second.get<int>() : 0;
}

void FlingPrefab(World& w, GameObject* prefab, GameObject* origin, Vec3 offset, int minCount, int maxCount, float speedMin, float speedMax, float angleMin, float angleMax) {
    if (!prefab || !origin) return;
    const int n = w.RandomRange(minCount, maxCount + 1);
    for (int i = 0; i < n; i++) {
        GameObject* g = w.Spawn(prefab, origin->Position() + offset, Quat{});
        if (!g) continue;
        if (auto* rb = g->Get<Rigidbody2D>()) {
            const float s = w.RandomRange(speedMin, speedMax), a = w.RandomRange(angleMin, angleMax) * kDeg2Rad;
            rb->velocity = {std::cos(a) * s, std::sin(a) * s};
        }
    }
}

// ---------------------------------------------------------------------------
// GameManager stand-in: hit-stop (FreezeMoment) and SendMessage sink.
bool GameManagerC::Message(std::string_view method, const MessageArg& arg) {
    if (method == "FreezeMoment") { FreezeMoment(arg.i); return true; }
    return true;
}
void GameManagerC::FreezeMoment(int type) {
    // GameManager.FreezeMoment(type): (rampDown, wait, rampUp, targetSpeed).
    static const float table[6][4] = {{.01f, .35f, .1f, 0}, {.04f, .03f, .04f, 0}, {.25f, 2.f, .25f, .15f}, {.01f, .25f, .1f, 0}, {.01f, .25f, .1f, 0}, {.01f, .25f, .1f, 0}};
    const auto& t = table[std::clamp(type, 0, 5)];
    Freeze f{t[0], t[1], t[2], t[3]};
    f.start = go->world->timeScale;
    freezes.push_back(f);
}
void GameManagerC::Update() {
    World& w = *go->world;
    if (freezes.empty()) return;
    float scale = 1;
    for (auto& f : freezes) {
        f.timer += w.unscaledDeltaTime;
        float s = 1;
        if (f.phase == 0) {
            s = Lerp(f.start, f.target, Clamp01(f.timer / std::max(1e-4f, f.rampDown)));
            if (f.timer >= f.rampDown) { f.phase = 1; f.timer = 0; }
        } else if (f.phase == 1) {
            s = f.target;
            if (f.timer >= f.wait) { f.phase = 2; f.timer = 0; }
        } else {
            s = Lerp(f.target, 1, Clamp01(f.timer / std::max(1e-4f, f.rampUp)));
            if (f.timer >= f.rampUp) f.phase = 3;
        }
        scale = std::min(scale, s);
    }
    std::erase_if(freezes, [](const Freeze& f) { return f.phase == 3; });
    w.timeScale = scale > .01f ? scale : 0.f;
}
static std::unique_ptr<Component> MakeGameManager(GameObject*, const json&) { return std::make_unique<GameManagerC>(); }

// ---------------------------------------------------------------------------
// HealthManager (HealthManager.cs)
void HealthManager::Awake() {
    World& w = *go->world;
    hp = int(JF(data, "hp", 1));
    enemyType = int(JF(data, "enemyType"));
    isInvincible = JB(data, "invincible");
    invincibleFromDirection = int(JF(data, "invincibleFromDirection"));
    hasSpecialDeath = JB(data, "hasSpecialDeath");
    damageOverride = JB(data, "damageOverride");
    preventInvincibleEffect = JB(data, "preventInvincibleEffect");
    hasAlternateHitAnimation = JB(data, "hasAlternateHitAnimation");
    alternateHitAnimation = JS(data, "alternateHitAnimation");
    effectOrigin = JV(data, "effectOrigin");
    if (data.contains("hpScale")) {
        scale1 = int(JF(data["hpScale"], "level1"));
        scale2 = int(JF(data["hpScale"], "level2"));
        scale3 = int(JF(data["hpScale"], "level3"));
    }
    blockHitPrefab = JGo(w, go, data, "blockHitPrefab");
    strikeNailPrefab = JGo(w, go, data, "strikeNailPrefab");
    slashImpactPrefab = JGo(w, go, data, "slashImpactPrefab");
    sendHitTo = JGo(w, go, data, "sendHitTo");
    sendKilledTo = JGo(w, go, data, "sendKilledToObject");
    if (GameObject* b = JGo(w, go, data, "battleScene")) battleScene = b;  // keep a BattleWave assignment made before a late Awake
    sendKilledToName = JS(data, "sendKilledToName");
    regularInvincibleAudio = ReadAudioEvent(w, JRefNull(data, "regularInvincibleAudio"));
}
void HealthManager::Start() {
    evasionByHitRemaining = -1;
    if (!sendKilledToName.empty()) sendKilledTo = go->world->FindByName(sendKilledToName);
    baseHp = hp;
    const int level = BossLevel(*go->world);
    const int scaled = level == 0 ? scale1 : level == 1 ? scale2 : scale3;
    if (scaled > 0) hp = scaled;
}
void HealthManager::Update() { evasionByHitRemaining -= go->world->deltaTime; }

bool HealthManager::IsBlockingByDirection(int dir, AttackType type) const {
    if ((type == AttackType::Spell || type == AttackType::SharpShadow) && go->tag == "Spell Vulnerable") return false;
    if (!isInvincible) return false;
    if (invincibleFromDirection == 0) return true;
    const int d = invincibleFromDirection;
    switch (dir) {
        case 0: return d == 1 || d == 5 || d == 8 || d == 10;
        case 1: return d == 2 || (d >= 5 && d <= 9);
        case 2: return d == 3 || d == 6 || d == 9 || d == 11;
        case 3: return d == 4 || (d >= 7 && d <= 11);
        default: return false;
    }
}

void HealthManager::Hit(const HitInstance& hit) {
    if (isDead || evasionByHitRemaining > 0 || hit.damage <= 0) return;
    if (hit.source) SendEventToGameObjectFsms(hit.source, "DEALT DAMAGE");
    const int dir = CardinalDirection(hit.direction);
    if (IsBlockingByDirection(dir, hit.attackType)) Invincible(hit);
    else TakeDamage(hit);
}

void HealthManager::Invincible(const HitInstance& hit) {
    World& w = *go->world;
    const int dir = directionOfLastAttack = CardinalDirection(hit.direction);
    SendEventToGameObjectFsms(go, "BLOCKED HIT");
    if (hit.source) SendEventToGameObjectFsms(hit.source, "HIT LANDED");
    SendEventToGameObjectFsms(go, "HIT");
    if (!preventInvincibleEffect) {
        if (GameObject* gm = w.FindWithTag("GameManager")) if (auto* g = gm->Get<GameManagerC>()) g->FreezeMoment(1);
        w.host->CameraShake("EnemyKillShake", 1, .2f);
        Vec3 at = go->Position();
        float rot = 0;
        Collider2D* box = nullptr;
        for (auto* c : go->GetAll<Collider2D>()) if (c->kind == Collider2D::Kind::Box) { box = c; break; }
        const Vec3 src = hit.source ? hit.source->Position() : at;
        if (box) {
            switch (dir) {
                case 0: at = {go->Position().x + box->offset.x - box->size.x * .5f, src.y, at.z}; rot = 0; SendEventToGameObjectFsms(go, "BLOCKED HIT R"); break;
                case 2: at = {go->Position().x + box->offset.x + box->size.x * .5f, src.y, at.z}; rot = 180; SendEventToGameObjectFsms(go, "BLOCKED HIT L"); break;
                case 1: at = {src.x, std::max(src.y, go->Position().y + box->offset.y - box->size.y * .5f), at.z}; rot = 90; SendEventToGameObjectFsms(go, "BLOCKED HIT U"); break;
                case 3: at = {src.x, std::min(src.y, go->Position().y + box->offset.y + box->size.y * .5f), at.z}; rot = 270; SendEventToGameObjectFsms(go, "BLOCKED DOWN"); break;
            }
        }
        if (blockHitPrefab) if (GameObject* fx = w.Spawn(blockHitPrefab, at, Quat::AngleZ(rot))) (void)fx;
        regularInvincibleAudio.Play(w, go->Position());
    }
    evasionByHitRemaining = .15f;
}

void HealthManager::TakeDamage(const HitInstance& hit) {
    World& w = *go->world;
    const int dir = directionOfLastAttack = CardinalDirection(hit.direction);
    SendEventToGameObjectFsms(go, "HIT");
    if (hit.source) SendEventToGameObjectFsms(hit.source, "HIT LANDED");
    SendEventToGameObjectFsms(go, "TOOK DAMAGE");
    if (sendHitTo) SendEventToGameObjectFsms(sendHitTo, "HIT");
    if (auto* r = go->Get<Recoil>()) r->RecoilByDirection(dir, hit.magnitudeMultiplier);
    if (hit.attackType == AttackType::Nail || hit.attackType == AttackType::NailBeam) {
        const Vec3 src = hit.source ? hit.source->Position() : go->Position();
        const Vec3 at = (src + go->Position()) * .5f + effectOrigin;
        if (strikeNailPrefab) w.Spawn(strikeNailPrefab, at, Quat{});
        if (slashImpactPrefab) if (GameObject* fx = w.Spawn(slashImpactPrefab, at, Quat{})) {
            switch (dir) {
                case 2: fx->SetRotation(Quat::AngleZ(float(w.RandomRange(340, 380)))); fx->localScale = {-1.5f, 1.5f, 1}; break;
                case 0: fx->SetRotation(Quat::AngleZ(float(w.RandomRange(340, 380)))); fx->localScale = {1.5f, 1.5f, 1}; break;
                case 1: fx->SetRotation(Quat::AngleZ(float(w.RandomRange(70, 110)))); fx->localScale = {1.5f, 1.5f, 1}; break;
                case 3: fx->SetRotation(Quat::AngleZ(float(w.RandomRange(250, 290)))); fx->localScale = {1.5f, 1.5f, 1}; break;
            }
        }
    } else if (strikeNailPrefab) {
        if (GameObject* fx = w.Spawn(strikeNailPrefab, go->Position() + effectOrigin, Quat{})) { Vec3 p = fx->Position(); p.z = .0031f; fx->SetPosition(p); }
    }
    for (auto& c : go->components)
        if (auto* fx = dynamic_cast<EnemyHitEffects*>(c.get())) { fx->Receive(hit.direction); break; }
    int damage = int(std::round(float(hit.damage) * hit.multiplier));
    if (damageOverride) damage = 1;
    hp = std::max(hp - damage, -50);
    if (hp > 0) {
        if (!hit.ignoreInvulnerable) {
            if (hasAlternateHitAnimation) { if (auto* a = go->Get<Tk2dAnimator>()) a->Play(alternateHitAnimation); }
            else evasionByHitRemaining = .2f;
        }
        for (auto* f : go->GetAll<FsmComponent>())
            if (f->fsm && (f->fsm->name == "Stun Control" || f->fsm->name == "Stun")) {
                if (go->world->silksong) {  // HealthManager.ApplyStunDamage
                    if (hit.stunDamage <= 1e-6f) break;
                    if (Var* v = f->fsm->FindVar(VarType::Float, "Stun Damage", false)) v->value.f = hit.stunDamage;
                }
                f->fsm->Event("STUN DAMAGE");
                break;
            }
    } else {
        Die(hit.direction, hit.attackType, hit.ignoreInvulnerable);
    }
}

void HealthManager::ApplyExtraDamage(int amount) {
    SendEventToGameObjectFsms(go, "EXTRA DAMAGED");
    hp = std::max(hp - (damageOverride ? 1 : amount), -50);
    if (hp <= 0) Die(std::nullopt, AttackType::Generic, true);
}

void HealthManager::Die(std::optional<float> direction, AttackType type, bool ignoreEvasion) {
    if (isDead) return;
    World& w = *go->world;
    if (auto* s = go->Get<Tk2dSprite>()) s->color = {1, 1, 1, 1};
    SendEventToGameObjectFsms(go, "ZERO HP");
    if (hasSpecialDeath) {
        if (!ignoreEvasion) evasionByHitRemaining = .2f;
        deathCount++;
        for (auto& f : onDeath) f();
        return;
    }
    isDead = true;
    if (auto* d = go->Get<DamageHero>()) d->damageDealt = 0;
    if (battleScene && !notifiedBattleScene) {
        if (FsmComponent* f = FindFsm(battleScene, "Battle Control")) {
            if (Var* v = f->fsm->FindVar(VarType::Int, "Battle Enemies", false)) { v->value.i--; notifiedBattleScene = true; }
        } else if (SilksongBattleDecrement(battleScene, data.value("bigEnemyDeath", 0) != 0)) notifiedBattleScene = true;
    }
    if (sendKilledTo) SendEventToGameObjectFsms(sendKilledTo, "KILLED");
    deathCount++;
    for (auto& c : go->components)
        if (auto* de = dynamic_cast<EnemyDeathEffects*>(c.get())) {
            if (type == AttackType::Generic) de->doKillFreeze = false;
            de->ReceiveDeath(direction, false);
            break;
        }
    for (auto& f : onDeath) f();
    (void)w;
}

bool HealthManager::TakesHits() const {
    if (isDead) return false;
    if (hp > 0) return true;
    if (deathCount == 0) return false;
    for (const auto* c : go->GetAll<FsmComponent>()) {
        if (!c->fsm) continue;
        const auto answers = [](const std::vector<Transition>& list) {
            return std::any_of(list.begin(), list.end(), [](const Transition& t) { return t.event == "ZERO HP"; });
        };
        if (answers(c->fsm->globalTransitions)) return false;
        for (const auto& s : c->fsm->states) if (answers(s->transitions)) return false;
    }
    return true;
}

bool HealthManager::HurtBounds(Bounds2& out) const {
    out = {};
    if (!Alive(go) || !go->ActiveInHierarchy()) return false;
    // HitTaker walks the struck object and up to two parents. The exposed
    // Enemies colliders include animation-specific children such as PV's Idle
    // and Dash shapes. Some bosses use Interactive Object on their root.
    std::vector<std::pair<const GameObject*, int>> stack{{go, 0}};
    while (!stack.empty()) {
        const auto [g, depth] = stack.back();
        stack.pop_back();
        if ((g->layer == 11 || (g == go && g->layer == 19)) && go->world->LayersCollide(17, g->layer))
            for (const auto& c : g->components)
                if (auto* col = dynamic_cast<const Collider2D*>(c.get()); col && col->enabled) {
                    if (const auto* rb = col->AttachedRigidbody(); rb && !rb->simulated) continue;
                    const Bounds2 b = col->WorldBounds();
                    if (!b.Valid()) continue;
                    out.Add(b.min);
                    out.Add(b.max);
                }
        if (depth < 2)
            for (const GameObject* child : g->children)
                if (child->activeSelf && !child->destroyed && !child->Get<HealthManager>()) stack.emplace_back(child, depth + 1);
    }
    return out.Valid();
}

bool HealthManager::Message(std::string_view method, const MessageArg& arg) {
    if (method == "ApplyExtraDamage") { ApplyExtraDamage(arg.i); return true; }
    return false;
}
static std::unique_ptr<Component> MakeHealthManager(GameObject*, const json& d) {
    auto h = std::make_unique<HealthManager>();
    h->data = d;
    return h;
}

// ---------------------------------------------------------------------------
// Recoil (Recoil.cs; the sweep is a terrain raycast along the recoil direction)
void Recoil::RecoilByDirection(int dir, float magnitude) {
    if (dir>=0 && dir<4 && directionBlocked[dir]) return;
    if (state != 0) return;
    if (freezeInPlace) {
        state = 1;
        if (auto* rb = go->Get<Rigidbody2D>()) rb->velocity = {};
        timeRemaining = recoilDuration;
        return;
    }
    if (dir == 1 && preventRecoilUp) return;
    state = 2;
    direction = dir;
    recoilSpeed = recoilSpeedBase * magnitude;
    sweeping = true;
    timeRemaining = recoilDuration;
    switch (dir) {
        case 2: SendEventToGameObjectFsms(go, "RECOIL HORIZONTAL"); SendEventToGameObjectFsms(go, "HIT LEFT"); break;
        case 0: SendEventToGameObjectFsms(go, "RECOIL HORIZONTAL"); SendEventToGameObjectFsms(go, "HIT RIGHT"); break;
        case 3: SendEventToGameObjectFsms(go, "HIT DOWN"); break;
        case 1: SendEventToGameObjectFsms(go, "HIT UP"); break;
    }
}
void Recoil::FixedUpdate() {
    const float dt = go->world->fixedDeltaTime;
    if (state == 1) {
        if (auto* rb = go->Get<Rigidbody2D>()) rb->velocity = {};
        timeRemaining -= dt;
        if (timeRemaining <= 0) state = 0;
    } else if (state == 2) {
        if (sweeping) {
            static const Vec2 dirs[] = {{1, 0}, {0, 1}, {-1, 0}, {0, -1}};
            const Vec2 d = dirs[direction & 3];
            float distance = recoilSpeed * dt;
            Collider2D* col = go->Get<Collider2D>();
            if (col) {
                const Bounds2 b = col->WorldBounds();
                World::RayHit h;
                const Vec2 c = b.Center();
                const Vec2 edge = {c.x + d.x * b.Extents().x, c.y + d.y * b.Extents().y};
                if (go->world->Raycast(edge - d * .01f, d, distance + .01f, 1u << 8, h)) {
                    distance = std::max(0.f, h.distance - .02f);
                    sweeping = false;
                }
            }
            if (distance > 1e-6f) go->SetPosition(go->Position() + Vec3{d.x * distance, d.y * distance, 0});
        }
        timeRemaining -= dt;
        if (timeRemaining <= 0) state = 0;
    }
}
static std::unique_ptr<Component> MakeRecoil(GameObject*, const json& d) {
    auto r = std::make_unique<Recoil>();
    r->freezeInPlace = JB(d, "freezeInPlace");
    r->stopVelocityXWhenRecoilingUp = JB(d, "stopVelocityXWhenRecoilingUp", true);
    r->preventRecoilUp = JB(d, "preventRecoilUp");
    r->recoilSpeedBase = JF(d, "recoilSpeedBase", 15);
    r->recoilDuration = JF(d, "recoilDuration", .5f);
    return r;
}

// ---------------------------------------------------------------------------
// SpriteFlash (SpriteFlash.cs): drives the _FlashAmount/_FlashColor material block.
void SpriteFlashC::Flash(Color c, float a, float up, float stay, float down, bool repeatFlash) {
    flashColour = c;
    amount = a;
    timeUp = up;
    stayTime = stay;
    timeDown = down;
    state = 1;
    timer = 0;
    repeat = repeatFlash;
}
void SpriteFlashC::Update() {
    const float dt = go->world->deltaTime;
    if (cancel) { current = 0; state = 0; cancel = false; }
    if (state == 1) {
        if (timer < timeUp) { timer += dt; current = Lerp(0, amount, std::min(1.f, timer / std::max(1e-5f, timeUp))); }
        else { current = amount; timer = 0; state = 2; }
    }
    if (state == 2) {
        if (timer < stayTime) timer += dt;
        else { timer = 0; state = 3; }
    }
    if (state == 3) {
        if (timer < timeDown) { timer += dt; current = Lerp(amount, 0, std::min(1.f, timer / std::max(1e-5f, timeDown))); }
        else { current = 0; timer = 0; state = repeat ? 1 : 0; }
    }
}
bool SpriteFlashC::Message(std::string_view m, const MessageArg&) {
    const Color white{1, 1, 1, 1}, orange{1, .31f, 0, 1};
    if (m == "flashFocusHeal") Flash(white, .85f, .01f, .01f, .35f);
    else if (m == "flashWhiteQuick") Flash(white, 1, .001f, .05f, .001f);
    else if (m == "flashInfected") Flash(orange, .9f, .01f, .01f, .25f);
    else if (m == "flashArmoured") Flash(white, .9f, .01f, .01f, .25f);
    else if (m == "flashDreamImpact") Flash(white, .9f, .01f, .25f, .75f);
    else if (m == "FlashingGhostWounded") Flash(white, .7f, .5f, .01f, .5f, true);
    else if (m == "FlashingSuperDash") Flash(white, .7f, .1f, .01f, .1f, true);
    else if (m == "flashShadeGet") Flash({0, 0, 0, 1}, .9f, .01f, .01f, .35f);
    else if (m == "FlashGrimmflame") Flash({1, .25f, .25f, 1}, .75f, .01f, .01f, .35f);
    else if (m == "FlashGrimmHit") Flash({1, .25f, .25f, 1}, .75f, .01f, .01f, .25f);
    else if (m == "CancelFlash") cancel = true;
    else return false;
    // SpriteFlash forwards most presets to child SpriteFlash components.
    for (GameObject* c : go->children)
        if (auto* f = c->Get<SpriteFlashC>()) f->Message(m, {});
    return true;
}

// ---------------------------------------------------------------------------
// Enemy hit effects (Uninfected / BlackKnight / Ghost / InfectedEnemyEffects)
void EnemyHitEffects::Receive(float direction) {
    if (firedThisFrame) return;
    World& w = *go->world;
    if (sendDamageFlashEvent) BroadcastToGameObject(nullptr, go, "DAMAGE FLASH", true, false);
    damageAudio.Play(w, go->Position());
    if (auto* f = go->Get<SpriteFlashC>()) f->Message(type == "InfectedEnemyEffects" || type == "EnemyHitEffectsBlackKnight" ? "flashInfected" : type == "EnemyHitEffectsArmoured" ? "flashArmoured" : "flashFocusHeal", {});
    const int dir = CardinalDirection(direction);
    if (hitPuff) {
        if (GameObject* p = w.Spawn(hitPuff, go->Position() + effectOrigin, Quat{})) {
            static const float rots[] = {-45, 45, -225, 225};
            p->SetRotation(Quat::AngleZ(rots[dir]));
        }
    }
    static const float mins[] = {-40, 50, 140, 230}, maxs[] = {40, 130, 220, 310};
    FlingPrefab(w, ghost1, go, effectOrigin, 2, 3, 20, 35, mins[dir], maxs[dir]);
    FlingPrefab(w, ghost2, go, effectOrigin, 2, 3, 10, 35, mins[dir], maxs[dir]);
    firedThisFrame = true;
}
static std::unique_ptr<Component> MakeHitEffects(GameObject* g, const json& d, const char* type) {
    auto e = std::make_unique<EnemyHitEffects>();
    World& w = *g->world;
    e->type = type;
    e->effectOrigin = JV(d, "effectOrigin");
    e->damageAudio = ReadAudioEvent(w, d.value("enemyDamage", JRefNull(d, "impactAudio")));
    e->hitPuff = JGo(w, g, d, "uninfectedHitPt");
    if (!e->hitPuff) e->hitPuff = JGo(w, g, d, "hitPuffLarge");
    if (!e->hitPuff) e->hitPuff = JGo(w, g, d, "hitPuffPrefab");
    e->ghost1 = JGo(w, g, d, "slashEffectGhost1");
    e->ghost2 = JGo(w, g, d, "slashEffectGhost2");
    e->sendDamageFlashEvent = JB(d, "sendDamageFlashEvent", true);
    return e;
}

// ---------------------------------------------------------------------------
// Enemy death effects: corpse, puffs, sound, freeze, destroy.
void EnemyDeathEffects::Awake() {
    if (!corpse && !corpseRecyclable && corpsePrefab) {
        corpse = go->world->Instantiate(corpsePrefab, go->Position() + corpseSpawnPoint, Quat{}, go);
        if (corpse) {
            corpse->SetPosition(go->Position() + corpseSpawnPoint);
            corpse->SetActive(false);
        }
    }
}
void EnemyDeathEffects::ReceiveDeath(std::optional<float> direction, bool resetDeathEvent) {
    if (didFire && !corpseRecyclable) return;
    didFire = true;
    World& w = *go->world;
    GameObject* emitted = nullptr;
    if (corpse) {
        corpse->SetParent(nullptr, true);
        Vec3 p = corpse->Position();
        p.z = w.RandomRange(.008f, .009f);
        corpse->SetPosition(p);
        corpse->SetActive(true);
        emitted = corpse;
    } else if (corpseRecyclable && corpsePrefab) {
        Vec3 p = go->LocalToWorld().Point(corpseSpawnPoint);
        p.z = w.RandomRange(.008f, .009f);
        emitted = w.Spawn(corpsePrefab, p, Quat{});
    }
    if (emitted) {
        emitted->SetRotation(Quat::AngleZ(rotateCorpse ? go->EulerAngles().z : 0));
        if (auto* rb = emitted->Get<Rigidbody2D>(); rb && !rb->IsKinematic()) {
            const int dir = CardinalDirection(direction.value_or(0));
            float speed = corpseFlingSpeed, angle = 90;
            const float sign = go->localScale.x < 0 ? -1.f : 1.f;
            switch (dir) {
                case 0: angle = lowCorpseArc ? 10.f : 60.f; emitted->localScale.x = emitted->localScale.x * (corpseFacesRight ? -1.f : 1.f) * sign; break;
                case 2: angle = lowCorpseArc ? 170.f : 120.f; emitted->localScale.x = emitted->localScale.x * (corpseFacesRight ? 1.f : -1.f) * sign; break;
                case 3: angle = 270; break;
                case 1: angle = w.RandomRange(75.f, 105.f); speed *= 1.3f; break;
            }
            const float k = direction ? 1.f : 0.f;
            rb->velocity = Vec2{std::cos(angle * kDeg2Rad), std::sin(angle * kDeg2Rad)} * (speed * k);
        }
        if (auto* f = emitted->Get<SpriteFlashC>()) f->Message("flashFocusHeal", {});
    }
    // EmitEffects (Uninfected/BlackKnight style).
    if (deathPt) w.Spawn(deathPt, go->Position() + effectOrigin, Quat{});
    FlingPrefab(w, ghost1, go, effectOrigin, 8, 8, 2, 35, 0, 360);
    FlingPrefab(w, ghost2, go, effectOrigin, 2, 3, 2, 35, 0, 360);
    if (deathPuffLarge) w.Spawn(deathPuffLarge, go->Position() + effectOrigin, Quat{});
    else if (deathPuffMed) w.Spawn(deathPuffMed, go->Position() + effectOrigin, Quat{});
    swordAudio.Play(w, go->Position());
    damageAudio.Play(w, go->Position());
    w.host->CameraShake("EnemyKillShake", 1, .2f);
    if (whiteWave) w.Instantiate(whiteWave, go->Position() + effectOrigin, Quat{});
    if (doKillFreeze) if (GameObject* gm = w.FindWithTag("GameManager")) if (auto* g = gm->Get<GameManagerC>()) g->FreezeMoment(1);
    if (!resetDeathEvent) {
        if (recycle) { didFire = false; w.Recycle(go); }
        else w.Destroy(go, 1e-6f);
    } else {
        SendEventToGameObjectFsms(go, "CENTIPEDE DEATH");
        didFire = false;
    }
}
static std::unique_ptr<Component> MakeDeathEffects(GameObject* g, const json& d, const char* type) {
    auto e = std::make_unique<EnemyDeathEffects>();
    World& w = *g->world;
    e->type = type;
    e->corpsePrefab = JGo(w, g, d, "corpsePrefab");
    e->corpseRecyclable = JB(d, "isCorpseRecyclable");
    e->corpseFacesRight = JB(d, "corpseFacesRight");
    e->corpseFlingSpeed = JF(d, "corpseFlingSpeed");
    e->corpseSpawnPoint = JV(d, "corpseSpawnPoint");
    e->effectOrigin = JV(d, "effectOrigin");
    e->lowCorpseArc = JB(d, "lowCorpseArc");
    e->rotateCorpse = JB(d, "rotateCorpse");
    e->recycle = JB(d, "recycle");
    e->deathType = int(JF(d, "enemyDeathType"));
    e->swordAudio = ReadAudioEvent(w, JRefNull(d, "enemyDeathSwordAudio"));
    e->damageAudio = ReadAudioEvent(w, JRefNull(d, "enemyDamageAudio"));
    e->deathPt = JGo(w, g, d, "uninfectedDeathPt");
    e->ghost1 = JGo(w, g, d, "slashEffectGhost1");
    e->ghost2 = JGo(w, g, d, "slashEffectGhost2");
    e->whiteWave = JGo(w, g, d, "whiteWave");
    e->deathPuffMed = JGo(w, g, d, "deathPuffMedPrefab");
    e->deathPuffLarge = JGo(w, g, d, "deathPuffLargePrefab");
    return e;
}

// ---------------------------------------------------------------------------
// GrimmballControl (Nightmare King Grimm balloon flames)
void ITweenMoveBy(GameObject* g, Vec3 amount, float time, int easeType);
void ITweenScaleTo(GameObject* g, Vec3 scale, float time, int easeType);
void GrimmballControl::OnEnable() {
    force = 0;
    tweenY = 0;
    if (auto* c = go->Get<Collider2D>()) c->enabled = true;
    hit = false;
    firing = shrinking = false;
    if (flame) if (auto* p = flame->Get<ParticleSystemC>()) p->Play();
    if (smoke) if (auto* p = smoke->Get<ParticleSystemC>()) p->Play();
    go->localScale = {1, 1, 1};
}
void GrimmballControl::OnDisable() { StopAllTweens(go); firing = false; }
void GrimmballControl::OnTriggerEnter2D(Collider2D* c) {
    if (c && c->go->layer == 8 && !shrinking && !hit) DoHit();
}
void GrimmballControl::DoHit() {
    hit = true;
    firing = false;
    shrinking = true;
    shrinkElapsed = 0;
    if (flame) if (auto* p = flame->Get<ParticleSystemC>()) p->Stop();
    if (smoke) if (auto* p = smoke->Get<ParticleSystemC>()) p->Stop();
    if (auto* c = go->Get<Collider2D>()) c->enabled = false;
    ITweenScaleTo(go, {0, 0, 0}, .5f, 21);
}
void GrimmballControl::Fire() {
    if (firing) return;
    firing = true;
    fireElapsed = 0;
    ITweenMoveBy(go, {0, tweenY + go->world->RandomRange(-.2f, .2f), 0}, .7f, 13);
}
void GrimmballControl::FixedUpdate() {
    if (!firing) return;
    if (auto* rb = go->Get<Rigidbody2D>()) rb->velocity.x += force * go->world->fixedDeltaTime / std::max(.0001f, rb->mass);
    fireElapsed += go->world->fixedDeltaTime;
    if (fireElapsed >= maxLifeTime) DoHit();
}
void GrimmballControl::Update() {
    if (!shrinking) return;
    if (auto* rb = go->Get<Rigidbody2D>()) rb->velocity = rb->velocity * .85f;
    shrinkElapsed += go->world->deltaTime;
    if (shrinkElapsed >= .5f) { shrinking = false; go->world->Recycle(go); }
}
static std::unique_ptr<Component> MakeGrimmball(GameObject* g, const json& d) {
    auto c = std::make_unique<GrimmballControl>();
    c->flame = JGo(*g->world, g, d, "ptFlame");
    c->smoke = JGo(*g->world, g, d, "ptSmoke");
    c->maxLifeTime = JF(d, "maxLifeTime", 10);
    return c;
}

// ---------------------------------------------------------------------------
// FakeBat (NKG decorative bats, FakeBat.cs)
class FakeBatC : public Component {
public:
    std::string_view TypeName() const override { return "FakeBat"; }
    GameObject* grimm = nullptr;
    int state = 0;  // WaitingForBossAwake, Dormant, In, Out
    float turnCooldown = 0, phaseTimer = 0, burstTimer = 0;
    int dir = -1, axis = 0;
    Vec2 accel, maxSpeed;
    void Start() override {
        const float s = go->world->RandomRange(.7f, .9f);
        go->localScale.x = s;
        go->localScale.y = s;
        Vec3 p = go->Position();
        p.z = 0;
        go->SetPosition(p);
    }
    void SendOut() {
        if (state != 1 || !grimm) return;
        state = 3;
        go->SetPosition({grimm->Position().x, grimm->Position().y, 0});
        if (auto* r = go->Get<MeshRendererC>()) r->enabled = true;
        if (auto* a = go->Get<Tk2dAnimator>()) a->Play("Bat Fly");
        dir = -1;
        burstTimer = 0;
    }
    void BringIn() {
        if (state != 3) return;
        state = 2;
    }
    void Update() override {
        turnCooldown -= go->world->deltaTime;
        Rigidbody2D* rb = go->Get<Rigidbody2D>();
        if (!rb) return;
        World& w = *go->world;
        if (state == 3) {
            burstTimer -= w.deltaTime;
            if (burstTimer <= 0) {
                const int d = w.RandomRange(0, 4);
                float ax0, ax1, ay0, ay1, damp;
                switch (d) {
                    case 1: ax0 = 1; ax1 = 4; ay0 = 2; ay1 = 3; axis = 1; damp = .3f; break;
                    case 3: ax0 = 1; ax1 = 4; ay0 = -3; ay1 = -2; axis = 1; damp = .3f; break;
                    case 2: ax0 = -5; ax1 = -3; ay0 = .5f; ay1 = 2; axis = 0; damp = .5f; break;
                    default: ax0 = 3; ax1 = 5; ay0 = .5f; ay1 = 2; axis = 0; damp = .5f; break;
                }
                accel = {w.RandomRange(ax0, ax1), w.RandomRange(ay0, ay1)};
                if (axis == 0) rb->velocity.x *= damp; else rb->velocity.y *= damp;
                accel = accel * .5f;
                maxSpeed = {std::abs(accel.x * 10), std::abs(accel.y * 10)};
                burstTimer = .2f;
            }
            rb->velocity.x = std::clamp(rb->velocity.x + accel.x, -15.f, 15.f);
            rb->velocity.y = std::clamp(rb->velocity.y + accel.y, -10.f, 10.f);
            go->localScale.x = std::abs(go->localScale.x) * (rb->velocity.x > 0 ? 1.f : -1.f);
        } else if (state == 2 && grimm) {
            const Vec3 d = grimm->Position() - go->Position();
            const Vec2 v = Vec2{d.x, d.y};
            rb->velocity = v.Length() > .5f ? v.Normalized() * 25.f : Vec2{};
            if (v.Length() <= .5f) {
                state = 1;
                rb->velocity = {};
                if (auto* r = go->Get<MeshRendererC>()) r->enabled = false;
            }
        }
    }
};
void FakeBatStatic(World& w, const std::string& method) {
    for (const auto& o : w.objects) {
        if (o->destroyed || !o->ActiveInHierarchy()) continue;
        auto* bat = o->Get<FakeBatC>();
        if (!bat) continue;
        if (method == "NotifyAllBossAwake") bat->state = 1;
        else if (method == "SendAllOut") bat->SendOut();
        else if (method == "BringAllIn") bat->BringIn();
    }
}
static std::unique_ptr<Component> MakeFakeBat(GameObject* g, const json& d) {
    auto c = std::make_unique<FakeBatC>();
    c->grimm = JGo(*g->world, g, d, "grimm");
    return c;
}

// ---------------------------------------------------------------------------
// FadeGroup
void FadeGroup::SetAlpha(float a) {
    for (GameObject* g : renderers)
        if (Alive(g)) if (auto* r = g->Get<SpriteRendererC>()) r->color.a = a;
}
void FadeGroup::SetEnabled(bool e) {
    for (GameObject* g : renderers)
        if (Alive(g)) if (auto* r = g->Get<SpriteRendererC>()) r->enabled = e;
}
void FadeGroup::FadeUp() { timer = 0; state = 1; SetEnabled(true); SetAlpha(downAlpha); }
void FadeGroup::FadeDown() { timer = fadeOutTime; currentDuration = fadeOutTime; state = 2; }
void FadeGroup::FadeDownFast() { timer = fadeOutTimeFast; currentDuration = fadeOutTimeFast; state = 2; }
void FadeGroup::Update() {
    if (state == 0) return;
    const float dt = go->world->deltaTime;
    float t = 0;
    if (state == 1) {
        timer += dt;
        if (timer > fadeInTime) { timer = fadeInTime; state = 0; SetAlpha(fullAlpha); return; }
        t = timer / fadeInTime;
    } else {
        timer -= dt;
        if (timer < 0) {
            timer = 0;
            state = 0;
            if (downAlpha > 0) SetAlpha(downAlpha);
            else SetEnabled(false);
            return;
        }
        t = timer / currentDuration;
    }
    SetAlpha(Lerp(downAlpha, fullAlpha, t));
}
static std::unique_ptr<Component> MakeFadeGroup(GameObject* g, const json& d) {
    auto f = std::make_unique<FadeGroup>();
    for (const auto& r : JRefArray(d, "spriteRenderers")) if (GameObject* o = g->world->Resolve(r, g)) f->renderers.push_back(o);
    f->fadeInTime = JF(d, "fadeInTime", .2f);
    f->fadeOutTime = JF(d, "fadeOutTime", .2f);
    f->fadeOutTimeFast = JF(d, "fadeOutTimeFast", .2f);
    f->fullAlpha = JF(d, "fullAlpha", 1);
    f->downAlpha = JF(d, "downAlpha", 0);
    f->disableRenderersOnEnable = JB(d, "disableRenderersOnEnable");
    return f;
}

// ---------------------------------------------------------------------------
// EventRegister (static event bus by name)
void EventRegisterC::Awake() { if (!subscribedEvent.empty()) go->world->eventRegisters[subscribedEvent].push_back(this); }
void EventRegisterC::OnDestroy() {
    for (auto& [k, list] : go->world->eventRegisters) std::erase(list, this);
}
void EventRegisterC::Receive() {
    if (subscribedEvent.empty()) return;
    const std::string& name = sendAlias && !aliasEvent.empty() ? aliasEvent : subscribedEvent;
    if (target && target->fsm) {
        if (enableFsmBeforeSend && !target->enabled) SetComponentEnabled(target, true);
        BroadcastToGameObject(nullptr, target->go, name, true, false);
        if (!setFsmBool.empty()) if (Var* v = target->fsm->FindVar(VarType::Bool, setFsmBool, false)) v->value.b = setFsmBoolValue;
    } else SendEventToGameObjectFsms(go, name);
}
void EventRegisterSendExcept(World& w, const std::string& name, GameObject* exclude) {
    auto it = w.eventRegisters.find(name);
    if (it == w.eventRegisters.end()) return;
    auto list = it->second;
    for (EventRegisterC* r : list) if (Alive(r->go) && r->go != exclude) r->Receive();
}
void EventRegisterSend(World& w, const std::string& name) {
    auto it = w.eventRegisters.find(name);
    if (it == w.eventRegisters.end()) return;
    auto list = it->second;
    for (EventRegisterC* r : list) if (Alive(r->go)) r->Receive();
}
void EventRegisterAdd(GameObject* g, const std::string& name) {
    for (auto* r : g->GetAll<EventRegisterC>()) if (r->subscribedEvent == name) return;
    auto r = std::make_unique<EventRegisterC>();
    r->go = g;
    r->subscribedEvent = name;
    EventRegisterC* raw = r.get();
    g->components.push_back(std::move(r));
    raw->awoken = true;
    raw->Awake();
}
static std::unique_ptr<Component> MakeEventRegister(GameObject* g, const json& d) {
    auto r = std::make_unique<EventRegisterC>();
    r->subscribedEvent = JS(d, "subscribedEvent");
    if (GameObject* t = JGo(*g->world, g, d, "targetFsm")) r->target = t->Get<FsmComponent>();
    r->aliasEvent = JS(d, "aliasEvent");
    r->sendAlias = d.value("aliasEventMode", 0) == 1;
    r->setFsmBool = JS(d, "setFsmBool");
    r->setFsmBoolValue = d.value("setFsmBoolValue", 0) != 0;
    r->enableFsmBeforeSend = d.value("enableFsmBeforeSend", 0) != 0;
    return r;
}

// ---------------------------------------------------------------------------
// Detectors
bool AlertRangeObjectHeroInRange(GameObject* range) {
    if (!range || !range->world->hero) return false;
    for (auto* c : range->GetAll<Collider2D>()) {
        if (!c->enabled) continue;
        for (auto* h : range->world->hero->GetAll<Collider2D>())
            if (c->WorldBounds().Overlaps(h->WorldBounds())) return true;
    }
    return false;
}
bool AlertRangeHeroInRange(GameObject* owner, const std::string& childName) {
    if (!owner) return false;
    return AlertRangeObjectHeroInRange(owner->Find(childName));
}
bool LineOfSightCanSeeHero(GameObject* owner) {
    World& w = *owner->world;
    if (!w.hero) return false;
    const Vec3 a = owner->Position(), b = w.hero->Position();
    World::RayHit h;
    const Vec2 d{b.x - a.x, b.y - a.y};
    return !w.Raycast({a.x, a.y}, d, d.Length(), 1u << 8, h);
}

// ---------------------------------------------------------------------------
// Small utility behaviours
class SimpleUpdate : public Component {
public:
    std::string type;
    std::function<void(SimpleUpdate&)> onEnable, onStart, onUpdate, onFixed;
    float a = 0, b = 0, c = 0, t = 0;
    int i = 0;
    bool flag = false;
    json d;
    std::string_view TypeName() const override { return type; }
    void OnEnable() override { if (onEnable) onEnable(*this); }
    void Start() override { if (onStart) onStart(*this); }
    void Update() override { if (onUpdate) onUpdate(*this); }
    void FixedUpdate() override { if (onFixed) onFixed(*this); }
};
std::unique_ptr<SimpleUpdate> Simple(const char* type, const json& d) {
    auto s = std::make_unique<SimpleUpdate>();
    s->type = type;
    s->d = d;
    return s;
}

static void RegisterUtilities() {
    auto& r = BehaviourRegistry();
    r["DeactivateAfter2dtkAnimation"] = [](GameObject*, const json& d) -> std::unique_ptr<Component> {
        auto s = Simple("DeactivateAfter2dtkAnimation", d);
        s->onEnable = [](SimpleUpdate& u) { u.t = 0; if (auto* a = u.go->Get<Tk2dAnimator>()) a->PlayFromFrame(0); };
        s->onUpdate = [](SimpleUpdate& u) {
            if (u.t > .1f) u.t -= u.go->world->deltaTime;
            else if (auto* a = u.go->Get<Tk2dAnimator>(); a && !a->playing) u.go->SetActive(false);
        };
        return s;
    };
    r["RecycleAfter2dtkAnimation"] = [](GameObject*, const json& d) -> std::unique_ptr<Component> {
        auto s = Simple("RecycleAfter2dtkAnimation", d);
        s->flag = JB(d, "randomiseRotation");
        s->onEnable = [](SimpleUpdate& u) {
            u.t = 0;
            if (u.flag) u.go->SetEulerAngles({0, 0, float(u.go->world->RandomRange(0, 360))});
            if (auto* a = u.go->Get<Tk2dAnimator>()) a->PlayFromFrame(0);
        };
        s->onUpdate = [](SimpleUpdate& u) {
            if (u.t > .1f) u.t -= u.go->world->deltaTime;
            else if (auto* a = u.go->Get<Tk2dAnimator>(); a && !a->playing) u.go->world->Recycle(u.go);
        };
        return s;
    };
    r["PlayAudioAndRecycle"] = [](GameObject*, const json& d) -> std::unique_ptr<Component> {
        auto s = Simple("PlayAudioAndRecycle", d);
        s->onEnable = [](SimpleUpdate& u) { if (auto* a = u.go->Get<AudioSourceC>()) a->Play(); u.t = 0; };
        s->onUpdate = [](SimpleUpdate& u) {
            u.t += u.go->world->deltaTime;
            if (u.t > .05f) if (auto* a = u.go->Get<AudioSourceC>(); a && !a->IsPlaying()) u.go->world->Recycle(u.go);
        };
        return s;
    };
    r["AutoRecycleSelf"] = [](GameObject*, const json& d) -> std::unique_ptr<Component> {
        auto s = Simple("AutoRecycleSelf", d);
        s->i = int(JF(d, "afterEvent"));
        s->a = JF(d, "timeToWait");
        s->onEnable = [](SimpleUpdate& u) { u.t = 0; };
        s->onUpdate = [](SimpleUpdate& u) {
            u.t += JB(u.d,"isRealtime") ? u.go->world->unscaledDeltaTime : u.go->world->deltaTime;
            if (u.i == 0 && u.a > 0 && u.t >= u.a) u.go->world->Recycle(u.go);
            // GlobalEnums.AfterEvent: TIME=0, TK2D_ANIM_END=1,
            // LEVEL_UNLOAD=2, AUDIO_CLIP_END=3. A persistent add such as
            // Nosk's balloon uses LEVEL_UNLOAD, not audio completion.
            else if (u.i == 3 && u.go->world->frame % 20 == 0)
                if (auto* a = u.go->Get<AudioSourceC>(); a && !a->IsPlaying()) u.go->world->Recycle(u.go);
        };
        return s;
    };
    auto autoParticle = [](bool destroy) {
        return [destroy](GameObject*, const json& d) -> std::unique_ptr<Component> {
            auto s = Simple(destroy ? "ParticleSystemAutoDestroy" : "ParticleSystemAutoRecycle", d);
            s->onEnable = [](SimpleUpdate& u) { u.flag = false; };
            s->onUpdate = [destroy](SimpleUpdate& u) {
                ParticleSystemC* ps = u.go->Get<ParticleSystemC>();
                if (!ps) for (GameObject* c : u.go->children) if ((ps = c->Get<ParticleSystemC>())) break;
                if (!ps) return;
                const bool alive = ps->isPlaying() || !ps->particles.empty();
                if (alive) u.flag = true;
                if (!alive && u.flag) { if (destroy) u.go->world->Destroy(u.go, 1e-6f); else u.go->world->Recycle(u.go); }
            };
            return s;
        };
    };
    r["ParticleSystemAutoRecycle"] = autoParticle(false);
    r["ParticleSystemAutoDestroy"] = autoParticle(true);
    r["DeactivateAfterDelay"] = [](GameObject*, const json& d) -> std::unique_ptr<Component> {
        auto s = Simple("DeactivateAfterDelay", d);
        s->a = JF(d, "time");
        s->onEnable = [](SimpleUpdate& u) { u.t = u.a; };
        s->onUpdate = [](SimpleUpdate& u) { if (u.t > 0) u.t -= u.go->world->deltaTime; else u.go->SetActive(false); };
        return s;
    };
    r["DisableAfterTime"] = [](GameObject*, const json& d) -> std::unique_ptr<Component> {
        auto s = Simple("DisableAfterTime", d);
        s->a = JF(d, "waitTime", 5);
        s->onEnable = [](SimpleUpdate& u) { u.t = u.go->world->time + u.a; };
        s->onUpdate = [](SimpleUpdate& u) {
            if (u.go->world->time < u.t) return;
            const std::string e = JS(u.d, "sendEvent");
            if (!e.empty()) SendEventToGameObjectFsms(u.go, e); else u.go->SetActive(false);
        };
        return s;
    };
    r["SpinSelf"] = [](GameObject*, const json& d) -> std::unique_ptr<Component> {
        auto s = Simple("SpinSelf", d);
        s->a = JF(d, "spinFactor", -7.5f);
        s->onStart = [](SimpleUpdate& u) { Vec3 e = u.go->LocalEulerAngles(); e.z = float(u.go->world->RandomRange(0, 360)); u.go->SetLocalEulerAngles(e); };
        s->onFixed = [](SimpleUpdate& u) {
            if (u.flag) return;
            if (u.i >= 1) { if (auto* rb = u.go->Get<Rigidbody2D>()) rb->angularVelocity += rb->velocity.x * u.a * kRad2Deg * u.go->world->fixedDeltaTime; u.flag = true; }
            u.i++;
        };
        return s;
    };
    r["SpinSelfSimple"] = [](GameObject*, const json& d) -> std::unique_ptr<Component> {
        auto s = Simple("SpinSelfSimple", d);
        s->a = JF(d, "spinFactor");
        s->onEnable = [](SimpleUpdate& u) {
            if (JB(u.d, "randomStartRotation")) u.go->SetLocalEulerAngles({0, 0, u.go->world->RandomRange(0.f, 360.f)});
            u.flag = true;
            u.t = .01f;
        };
        s->onUpdate = [](SimpleUpdate& u) {
            if (!u.flag || JB(u.d, "waitForCall")) return;
            if (u.t > 0) { u.t -= u.go->world->deltaTime; return; }
            u.flag = false;
            if (auto* rb = u.go->Get<Rigidbody2D>()) rb->angularVelocity += -rb->velocity.x * u.a * kRad2Deg * u.go->world->fixedDeltaTime;
        };
        return s;
    };
    r["KeepWorldScalePositive"] = [](GameObject*, const json& d) -> std::unique_ptr<Component> {
        auto s = Simple("KeepWorldScalePositive", d);
        s->onUpdate = [](SimpleUpdate& u) { if (u.go->LossyScale().x < 0) u.go->localScale.x = -u.go->localScale.x; };
        return s;
    };
    r["SetZ"] = [](GameObject*, const json& d) -> std::unique_ptr<Component> {
        auto s = Simple("SetZ", d);
        s->onEnable = [](SimpleUpdate& u) {
            float z = JF(u.d, "z");
            if (!JB(u.d, "dontRandomize")) z = u.go->world->RandomRange(z, z + .0009999f);
            if (JB(u.d, "randomizeFromStartingValue")) z = u.go->world->RandomRange(u.go->Position().z, u.go->Position().z + .0009999f);
            u.b = z;
            u.t = JF(u.d, "delayBeforeRandomizing", .5f);
            u.flag = true;
        };
        s->onUpdate = [](SimpleUpdate& u) {
            if (!u.flag) return;
            u.t -= u.go->world->deltaTime;
            if (u.t <= 0) { Vec3 p = u.go->Position(); p.z = u.b; u.go->SetPosition(p); u.flag = false; }
        };
        return s;
    };
    r["SetZRandom"] = [](GameObject*, const json& d) -> std::unique_ptr<Component> {
        auto s = Simple("SetZRandom", d);
        s->onEnable = [](SimpleUpdate& u) { Vec3 p = u.go->Position(); p.z = u.go->world->RandomRange(JF(u.d, "zMin"), JF(u.d, "zMax")); u.go->SetPosition(p); };
        return s;
    };
    r["ConstrainPosition"] = [](GameObject*, const json& d) -> std::unique_ptr<Component> {
        auto s = Simple("ConstrainPosition", d);
        s->onUpdate = [](SimpleUpdate& u) {
            Vec3 p = u.go->Position();
            bool changed = false;
            if (JB(u.d, "constrainX")) { const float x = std::clamp(p.x, JF(u.d, "xMin"), JF(u.d, "xMax")); changed |= x != p.x; p.x = x; }
            if (JB(u.d, "constrainY")) { const float y = std::clamp(p.y, JF(u.d, "yMin"), JF(u.d, "yMax")); changed |= y != p.y; p.y = y; }
            if (changed) u.go->SetPosition(p);
        };
        return s;
    };
    r["KeepWorldPosition"] = [](GameObject*, const json& d) -> std::unique_ptr<Component> {
        auto s = Simple("KeepWorldPosition", d);
        s->onUpdate = [](SimpleUpdate& u) {
            Vec3 p = u.go->Position();
            if (JB(u.d, "keepX")) p.x = JF(u.d, "xPosition");
            if (JB(u.d, "keepY")) p.y = JF(u.d, "yPosition");
            u.go->SetPosition(p);
        };
        return s;
    };
    r["SetAngleToVelocity"] = [](GameObject*, const json& d) -> std::unique_ptr<Component> {
        auto s = Simple("SetAngleToVelocity", d);
        s->onUpdate = [](SimpleUpdate& u) {
            GameObject* rbGo = u.go->world->Resolve(JRefNull(u.d, "rb"), u.go);
            Rigidbody2D* rb = rbGo ? rbGo->Get<Rigidbody2D>() : u.go->Get<Rigidbody2D>();
            if (rb) u.go->SetLocalEulerAngles({0, 0, std::atan2(rb->velocity.y, rb->velocity.x) * kRad2Deg + JF(u.d, "angleOffset")});
        };
        return s;
    };
    r["FaceAngleSimple"] = [](GameObject*, const json& d) -> std::unique_ptr<Component> {
        auto s = Simple("FaceAngleSimple", d);
        auto doAngle = [](SimpleUpdate& u) {
            if (auto* rb = u.go->Get<Rigidbody2D>()) u.go->SetLocalEulerAngles({0, 0, std::atan2(rb->velocity.y, rb->velocity.x) * kRad2Deg + JF(u.d, "angleOffset")});
        };
        s->onEnable = doAngle;
        s->onUpdate = [doAngle](SimpleUpdate& u) { if (JB(u.d, "everyFrame")) doAngle(u); };
        return s;
    };
    r["RandomScale"] = [](GameObject*, const json& d) -> std::unique_ptr<Component> {
        auto s = Simple("RandomScale", d);
        auto apply = [](SimpleUpdate& u) { const float k = u.go->world->RandomRange(JF(u.d, "minScale"), JF(u.d, "maxScale")); u.go->localScale = {k, k, k}; u.flag = true; };
        s->onStart = [apply](SimpleUpdate& u) { if (!u.flag) apply(u); };
        s->onEnable = [apply](SimpleUpdate& u) { if (JB(u.d, "scaleOnEnable")) apply(u); };
        return s;
    };
    auto randomRot = [](bool range) {
        return [range](GameObject*, const json& d) -> std::unique_ptr<Component> {
            auto s = Simple(range ? "RandomRotationRange" : "RandomRotation", d);
            auto rot = [range](SimpleUpdate& u) {
                const float z = range ? u.go->world->RandomRange(JF(u.d, "min"), JF(u.d, "max")) : u.go->world->RandomRange(0.f, 360.f);
                u.go->SetLocalEulerAngles({0, 0, z});
            };
            s->onStart = rot;
            s->onEnable = rot;
            return s;
        };
    };
    r["RandomRotation"] = randomRot(false);
    r["RandomRotationRange"] = randomRot(true);
    r["SimpleSpriteFade"] = [](GameObject*, const json& d) -> std::unique_ptr<Component> {
        auto s = Simple("SimpleSpriteFade", d);
        s->onEnable = [](SimpleUpdate& u) {
            if (auto* sr = u.go->Get<SpriteRendererC>()) {
                if (!u.flag) { u.d["_normal"] = {sr->color.r, sr->color.g, sr->color.b, sr->color.a}; u.flag = true; }
                const auto& n = u.d["_normal"];
                sr->color = {n[0].get<float>(), n[1].get<float>(), n[2].get<float>(), n[3].get<float>()};
            }
            u.i = JB(u.d, "fadeInOnStart") ? 1 : 0;
            u.t = 0;
        };
        s->onUpdate = [](SimpleUpdate& u) {
            auto* sr = u.go->Get<SpriteRendererC>();
            if (!sr || u.i == 0) return;
            const float duration = std::max(1e-4f, JF(u.d, "fadeDuration"));
            u.t += u.go->world->deltaTime;
            float k = std::min(1.f, u.t / duration);
            const auto& n = u.d["_normal"];
            const auto& f = JRefObject(u.d, "fadeInColor");
            sr->color = {Lerp(n[0].get<float>(), JF(f, "r"), k), Lerp(n[1].get<float>(), JF(f, "g"), k), Lerp(n[2].get<float>(), JF(f, "b"), k), Lerp(n[3].get<float>(), JF(f, "a"), k)};
            if (u.t >= duration) {
                u.i = 0;
                if (JB(u.d, "recycleOnFadeIn")) u.go->world->Recycle(u.go);
                if (JB(u.d, "deactivateOnFadeIn")) u.go->SetActive(false);
            }
        };
        return s;
    };
}

// ---------------------------------------------------------------------------
// Blood particles (GlobalPrefabDefaults.SpawnBlood stand-in using simple sprites).
void SpawnBloodParticles(World&, Vec3, int, int, float, float, float, float, const Color*) {
    // HK's blood prefab lives in the global defaults bundle; the bosses here
    // only use it for small splashes. Rendering is provided by hit effects.
}

// ---------------------------------------------------------------------------
static const bool registered = [] {
    auto& r = BehaviourRegistry();
    r["HealthManager"] = &MakeHealthManager;
    r["Recoil"] = &MakeRecoil;
    r["DamageHero"] = [](GameObject*, const json& d) -> std::unique_ptr<Component> {
        auto c = std::make_unique<DamageHero>();
        c->damageDealt = int(JF(d, "damageDealt", 1));
        if (const auto asset=d.find("damageAsset"); asset!=d.end() && asset->is_object() && asset->contains("value"))
            c->damageDealt=asset->at("value");
        c->hazardType = int(JF(d, "hazardType", 1));
        c->shadowDashHazard = JB(d, "shadowDashHazard");
        c->resetOnEnable = JB(d, "resetOnEnable");
        return c;
    };
    r["SpriteFlash"] = [](GameObject*, const json&) -> std::unique_ptr<Component> { return std::make_unique<SpriteFlashC>(); };
    for (const char* t : {"EnemyHitEffectsUninfected", "EnemyHitEffectsBlackKnight", "EnemyHitEffectsGhost", "EnemyHitEffectsShade", "InfectedEnemyEffects", "EnemyHitEffectsArmoured"})
        r[t] = [t](GameObject* g, const json& d) { return MakeHitEffects(g, d, t); };
    for (const char* t : {"EnemyDeathEffectsUninfected", "EnemyDeathEffectsBlackKnight", "EnemyDeathEffects", "EnemyDeathEffectsNoEffect"})
        r[t] = [t](GameObject* g, const json& d) { return MakeDeathEffects(g, d, t); };
    r["GrimmballControl"] = &MakeGrimmball;
    r["FakeBat"] = &MakeFakeBat;
    r["FadeGroup"] = &MakeFadeGroup;
    r["EventRegister"] = &MakeEventRegister;
    r["CaptureAnimationEvent"] = [](GameObject*, const json&) -> std::unique_ptr<Component> { return std::make_unique<CaptureAnimationEventC>(); };
    r["GameManager"] = &MakeGameManager;
    r["HeroController"] = [](GameObject*, const json&) -> std::unique_ptr<Component> { return std::make_unique<HeroControllerC>(); };
    RegisterUtilities();
    return true;
}();

}  // namespace nbl::hk
