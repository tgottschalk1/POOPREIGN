#pragma once
// Hollow Knight MonoBehaviours used by the boss scenes (ports of Assembly-CSharp).
#include "hk/hk_core.hpp"

namespace nbl::hk {

struct AudioEventDef {
    std::string clip;
    float pitchMin = 1, pitchMax = 1, volume = 1;
    void Play(World& w, Vec3 at) const;
};
AudioEventDef ReadAudioEvent(World& w, const json& j);

enum class AttackType { Nail = 0, Generic, Spell, Acid, Splatter, RuinsWater, SharpShadow, NailBeam };
struct HitInstance {
    GameObject* source = nullptr;
    AttackType attackType = AttackType::Nail;
    float direction = 0;  // degrees, 0 = right, 90 = up
    int damage = 0;
    float multiplier = 1, magnitudeMultiplier = 1;
    bool ignoreInvulnerable = false;
    float stunDamage = 1;  // Silksong DamageEnemies.stunDamage default
};
int CardinalDirection(float degrees);

class HealthManager : public Component {
public:
    std::string_view TypeName() const override { return "HealthManager"; }
    int hp = 1, baseHp = 1, enemyType = 0, invincibleFromDirection = 0, directionOfLastAttack = 0;
    bool isInvincible = false, isDead = false, hasSpecialDeath = false, damageOverride = false, preventInvincibleEffect = false, hasAlternateHitAnimation = false;
    std::string alternateHitAnimation;
    Vec3 effectOrigin;
    int scale1 = 0, scale2 = 0, scale3 = 0;
    float evasionByHitRemaining = -1;
    GameObject* blockHitPrefab = nullptr, *strikeNailPrefab = nullptr, *slashImpactPrefab = nullptr, *sendHitTo = nullptr, *sendKilledTo = nullptr, *battleScene = nullptr;
    std::string sendKilledToName;
    AudioEventDef regularInvincibleAudio;
    bool notifiedBattleScene = false;
    int deathCount = 0;
    std::vector<std::function<void()>> onDeath;
    json data;
    void Awake() override;
    void Start() override;
    void Update() override;
    void Hit(const HitInstance& hit);
    void TakeDamage(const HitInstance& hit);
    void Invincible(const HitInstance& hit);
    void Die(std::optional<float> direction, AttackType type, bool ignoreEvasion);
    void ApplyExtraDamage(int amount);
    bool IsBlockingByDirection(int direction, AttackType type) const;
    bool Message(std::string_view method, const MessageArg& arg) override;
    // The nail can only reach this enemy through an enabled, active collider on
    // the Enemies layer (11) owned by it: its own object or descendants that do
    // not carry their own HealthManager (HitTaker search). Bounds are the union.
    bool HurtBounds(Bounds2& out) const;
    // Still takes hits? Above zero, or at zero with a special death that none of
    // its own FSMs answer ("ZERO HP"): Absolute Radiance and Grand Mother Silk only
    // move on when hit again. The others (Grimm, Sly) play their death by themselves
    // and a further hit would restart it.
    bool TakesHits() const;
};

class DamageHero : public Component {
public:
    std::string_view TypeName() const override { return "DamageHero"; }
    int damageDealt = 1, hazardType = 1, initialValue = -1;
    bool shadowDashHazard = false, resetOnEnable = false;
    void OnEnable() override {
        if (resetOnEnable) {
            if (initialValue < 0) initialValue = damageDealt;
            else damageDealt = initialValue;
        }
    }
};

class Recoil : public Component {
public:
    std::string_view TypeName() const override { return "Recoil"; }
    bool freezeInPlace = false, stopVelocityXWhenRecoilingUp = true, preventRecoilUp = false;
    std::array<bool,4> directionBlocked{};
    float recoilSpeedBase = 15, recoilDuration = .5f, recoilSpeed = 0, timeRemaining = 0;
    int state = 0, direction = 0;  // 0 ready, 1 frozen, 2 recoiling
    bool sweeping = false;
    void OnEnable() override { state = 0; }
    void FixedUpdate() override;
    void RecoilByDirection(int dir, float magnitude);
};

class SpriteFlashC : public Component {
public:
    std::string_view TypeName() const override { return "SpriteFlash"; }
    Color flashColour{1, 1, 1, 1};
    float amount = 0, timeUp = 0, stayTime = 0, timeDown = 0, timer = 0, current = 0;
    int state = 0;
    bool repeat = false, cancel = false;
    void Flash(Color c, float a, float up, float stay, float down, bool repeatFlash = false);
    void Update() override;
    void OnDisable() override { current = 0; state = 0; repeat = false; }
    bool Message(std::string_view method, const MessageArg&) override;
};

class EnemyHitEffects : public Component {
public:
    std::string type;
    std::string_view TypeName() const override { return type; }
    Vec3 effectOrigin;
    AudioEventDef damageAudio;
    GameObject* hitPuff = nullptr, *ghost1 = nullptr, *ghost2 = nullptr;
    bool sendDamageFlashEvent = true, firedThisFrame = false;
    void Receive(float direction);
    void Update() override { firedThisFrame = false; }
};

class EnemyDeathEffects : public Component {
public:
    std::string type;
    std::string_view TypeName() const override { return type; }
    GameObject* corpsePrefab = nullptr, *corpse = nullptr, *deathPt = nullptr, *ghost1 = nullptr, *ghost2 = nullptr, *whiteWave = nullptr, *deathPuffMed = nullptr, *deathPuffLarge = nullptr;
    bool corpseRecyclable = false, corpseFacesRight = false, lowCorpseArc = false, rotateCorpse = false, recycle = false, doKillFreeze = true, didFire = false;
    float corpseFlingSpeed = 0;
    Vec3 corpseSpawnPoint, effectOrigin;
    int deathType = 0;
    AudioEventDef swordAudio, damageAudio;
    void Awake() override;
    void ReceiveDeath(std::optional<float> direction, bool resetDeathEvent);
};

class GrimmballControl : public Component {
public:
    std::string_view TypeName() const override { return "GrimmballControl"; }
    GameObject* flame = nullptr, *smoke = nullptr;
    float maxLifeTime = 10, force = 0, tweenY = 0, fireElapsed = 0, shrinkElapsed = 0;
    bool hit = false, firing = false, shrinking = false;
    void OnEnable() override;
    void OnDisable() override;
    void OnTriggerEnter2D(Collider2D* c) override;
    void FixedUpdate() override;
    void Update() override;
    void Fire();
    void DoHit();
};

class FadeGroup : public Component {
public:
    std::string_view TypeName() const override { return "FadeGroup"; }
    std::vector<GameObject*> renderers, texts;
    float fadeInTime = .2f, fadeOutTime = .2f, fadeOutTimeFast = .2f, fullAlpha = 1, downAlpha = 0, timer = 0, currentDuration = .2f;
    int state = 0;
    bool disableRenderersOnEnable = false, activateTexts = false;
    void OnEnable() override { if (disableRenderersOnEnable) SetEnabled(false); }
    void Update() override;
    void FadeUp();
    void FadeDown();
    void FadeDownFast();
    void SetAlpha(float a);
    void SetEnabled(bool e);
};

// Silksong CaptureAnimationEvent: an Animator clip event "FireEvent" notifies subscribers.
class CaptureAnimationEventC : public Component {
public:
    std::string_view TypeName() const override { return "CaptureAnimationEvent"; }
    std::vector<std::pair<int, std::function<void()>>> listeners;
    int nextToken = 1;
    bool muted = false;
    int Add(std::function<void()> f) { listeners.push_back({nextToken, std::move(f)}); return nextToken++; }
    void Remove(int token) { std::erase_if(listeners, [token](const auto& l) { return l.first == token; }); }
    bool Message(std::string_view method, const MessageArg&) override {
        if (method != "FireEvent") return false;
        if (muted) return true;
        auto copy = listeners;  // listeners unsubscribe while firing
        for (auto& entry : copy) if (entry.second) entry.second();
        return true;
    }
};

class EventRegisterC : public Component {
public:
    std::string_view TypeName() const override { return "EventRegister"; }
    std::string subscribedEvent;
    FsmComponent* target = nullptr;
    // Silksong EventRegister extras (absent in Hollow Knight data).
    std::string aliasEvent, setFsmBool;
    bool sendAlias = false, enableFsmBeforeSend = false, setFsmBoolValue = false;
    void Awake() override;
    void OnDestroy() override;
    void Receive();
};

class GameManagerC : public Component {
public:
    std::string_view TypeName() const override { return "GameManager"; }
    struct Freeze { float rampDown, wait, rampUp, target, timer = 0; int phase = 0; float start = 1; };
    std::vector<Freeze> freezes;
    bool Message(std::string_view method, const MessageArg& arg) override;
    void FreezeMoment(int type);
    void Update() override;
};

class HeroControllerC : public Component {
public:
    std::string_view TypeName() const override { return "HeroController"; }
    // HeroController.SetHazardRespawn: where spikes/acid/pits return the hero.
    bool hasHazardRespawn = false;
    Vec3 hazardRespawn;
    bool Message(std::string_view method, const MessageArg& arg) override {
        if (method == "SetHazardRespawn" && arg.kind == MessageArg::Kind::Vector3) { hazardRespawn = arg.v; hasHazardRespawn = true; }
        return true;
    }
    // Silksong HeroController methods called from boss and hero FSMs (hk_actions_silksong.cpp).
    bool Invoke(std::string_view method, const std::vector<MessageArg>& args, MessageArg& result) override;
};

// Product of Silksong NestedFadeGroup alphas on this object and its ancestors (hk_behaviours_silksong.cpp).
float FadeAlpha(const GameObject* g);
// Silksong BattleScene.DecrementEnemy / DecrementBigEnemy; false if `scene` has no BattleScene.
bool SilksongBattleDecrement(GameObject* scene, bool bigEnemy);

// Free helpers used by actions.
int BossLevel(World& w);
void FakeBatStatic(World& w, const std::string& method);
void SpawnBloodParticles(World& w, Vec3 at, int minCount, int maxCount, float speedMin, float speedMax, float angleMin, float angleMax, const Color* color);
void EventRegisterSend(World& w, const std::string& name);
void EventRegisterSendExcept(World& w, const std::string& name, GameObject* exclude);
void EventRegisterAdd(GameObject* g, const std::string& name);
bool AlertRangeHeroInRange(GameObject* owner, const std::string& childName);
bool AlertRangeObjectHeroInRange(GameObject* range);  // the range object itself (may be detached)
bool LineOfSightCanSeeHero(GameObject* owner);
void FlingPrefab(World& w, GameObject* prefab, GameObject* origin, Vec3 offset, int minCount, int maxCount, float speedMin, float speedMax, float angleMin, float angleMax);
void StopAllTweens(GameObject* g);

}  // namespace nbl::hk
