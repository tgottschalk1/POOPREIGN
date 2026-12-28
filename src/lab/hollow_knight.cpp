// Hollow Knight encounters in the 2D arena: the original PlayMaker FSMs, tk2d
// animation, particles, physics and audio run in the hk:: runtime (src/hk)
// against each fight's exported scene; this bridge feeds it the Nightreign
// player as the hero, draws its draw list on the arena plane and routes damage
// in both directions. Native hurt receivers accept weapon hits only.
// Source HeroBox overlaps apply damage directly without a solid attacker.
#include "lab/hollow_knight.hpp"
#include "lab/hk_run_state.hpp"
#include "lab/arena2d.hpp"

#include <imgui.h>
#include <nlohmann/json.hpp>

#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <cmath>
#include <filesystem>
#include <format>
#include <fstream>
#include <memory>
#include <mutex>
#include <random>
#include <thread>
#include <unordered_map>
#include <unordered_set>
#include <vector>

#include "game/chars.hpp"
#include "game/memory.hpp"
#include "game/layout.hpp"
#include "game/spawner.hpp"
#include "hk/hk_behaviours.hpp"
#include "hk/hk_fsm.hpp"
#include "hk/hk_render.hpp"
#include "lab/audio.hpp"
#include "platform/d3d12_overlay.hpp"
#include "platform/log.hpp"
#include "poopreign/items.hpp"

namespace nbl::lab::hollow_knight {
namespace {
namespace fs = std::filesystem;
using game::Vec3;

constexpr float kHeroInvulnerable = 1.3f;     // HeroController.INVUL_TIME
constexpr float kSourceDeathPause = 3.f;    // Silksong rooms: end after the source death sequence plays
constexpr float kTerrainInvulnerable = kHeroInvulnerable * 2;  // HeroController.HazardRespawn
constexpr int kDamagePerMask = 180;  // fixed native HP; health upgrades remain useful
constexpr float kNativePerSourceHp = 10.f;    // c8421 NpcParam hp = source hp x 10 (build_boss.py, native_variants.py)
constexpr int kMaxHurtProxies = 16;
constexpr float kBackgroundDepth = 5.f;  // source units behind the play plane
// Glow layers farther behind the plane than this (White Palace smoke, light shafts) go through the depth-tested world
// pass: under the native HUD and behind the player, who stood inside them before (run test 2026-12-23).
constexpr float kBehindPlayer = 1.f;     // source units
constexpr float kBehindPush = .06f;      // m behind the plane: the backdrop is .5 m behind it and the pass fades over the last .4 m
constexpr float kAnimationRetry = .5f;
constexpr float kFollowSlack = .025f;
constexpr float kPitDelay = .05f, kPitCooldown = .6f;
// Older packages used ordinary boss HP and need their original fall-damage
// filter. Measured profiles use a large query-only HP pool and reject death.
constexpr int kMaxLegacyNativeHit = 3000;

// Source units on the arena plane: x along `right`, y up; the arena config's
// measured source floor centre maps to the plane origin.
struct Frame {
    Vec3 origin, right{1, 0, 0};
    float scale = .45f, centerX = 0, floorY = 0, cameraY = 0;
    // Hollow Knight's perspective camera sits 38.1 units in front of the play
    // plane; sprites at depth z project toward its centre exactly as the
    // scenery bake (extract_arena.py) projected the room around them.
    Vec3 Projected(const hk::Vec3& p) const {
        constexpr float kSourceCameraDistance = 38.1f;
        const float depth = kSourceCameraDistance + p.z;
        const float k = depth > .1f ? kSourceCameraDistance / depth : 1.f;
        return World(centerX + (p.x - centerX) * k, cameraY + (p.y - cameraY) * k);
    }
    Vec3 World(float x, float y) const {
        const float along = (x - centerX) * scale;
        return {origin.x + right.x * along, origin.y + (y - floorY) * scale, origin.z + right.z * along};
    }
    hk::Vec2 Source(const Vec3& p) const {
        const float along = (p.x - origin.x) * right.x + (p.z - origin.z) * right.z;
        return {centerX + along / scale, floorY + (p.y - origin.y) / scale};
    }
    // Behind the plane, outside the player's reach and the camera's view of the arena.
    Vec3 Park() const { return {origin.x - right.z * 40.f, origin.y + 40.f, origin.z + right.x * 40.f}; }
};

struct Proxy {
    game::Tracked body;
    uintptr_t physics = 0;
    hk::HealthManager* health = nullptr;
    int maxHp = 0;
    int npc = 0;
    float radius = .3f, height = 1.8f;
    bool exposed = false;
    float animRetry = 0;
    hk::Bounds2 hurtBounds;
    Vec3 target;
};

struct Motion { uintptr_t physics = 0; Vec3 target; };

struct TextureSet { int normal = -1, glow = -1, mask = -1, multiply = -1; };
struct Mesh {
    int texture = -1;  // index into Snapshot::textures, -1 = untextured
    std::vector<Vec3> world;
    std::vector<ImVec2> uv;
    std::vector<uint16_t> indices;
    ImU32 color = IM_COL32_WHITE;
    bool behind = false;  // drawn by the depth-tested world pass
};
struct Snapshot {
    game::Camera camera;
    std::shared_ptr<const std::vector<std::wstring>> textures;
    std::vector<Mesh> meshes;
    Mesh front;  // foreground scenery quad (HK z < 0), drawn after the meshes
    Vec3 playerFeet, planeRight;
    std::string title;
    float titleAlpha = 0;
    int hp = 0, maxHp = 1;
    // Diagnostics: world-space quads (bottom-left, top-right on the plane) and colours.
    struct DebugBox { Vec3 a, b; ImU32 color; };
    std::vector<DebugBox> debug;
};

class Host final : public hk::Host {
public:
    fs::path dir;
    hk::World* world = nullptr;
    std::string musicCue;
    std::vector<int> music;
    float shakeAge = 0, shakeDuration = 0, shakeAmplitude = 0;
    bool sceneEnded = false, titleCue = false;

    std::wstring Clip(const std::string& id) const {
        if (!world) return {};
        const auto it = world->audio.find(id);
        return it == world->audio.end() || it->second.file.empty() ? std::wstring() : (dir / it->second.file).wstring();
    }
    void Log(const std::string& text) override { platform::log::Info("{}", text); }
    void PlayOneShot(const std::string& id, float volume, float pitch, hk::Vec3) override {
        if (const auto path = Clip(id); !path.empty()) audio::PlayVoice(path, volume, pitch, false);
    }
    int PlaySource(const std::string& id, float volume, float pitch, bool loop, hk::Vec3) override {
        const auto path = Clip(id);
        return path.empty() ? 0 : audio::PlayVoice(path, volume, pitch, loop);
    }
    void StopSource(int handle) override { audio::StopVoice(handle); }
    bool SourcePlaying(int handle) override { return audio::VoicePlaying(handle); }
    void SetSourceVolume(int handle, float volume) override { audio::SetVoiceVolume(handle, volume); }
    void SetSourcePitch(int handle, float pitch) override { audio::SetVoicePitch(handle, pitch); }
    // AudioManager.ApplyMusicCue: the cue's channel clips start together and loop.
    void ApplyMusicCue(const std::string& cue, float, bool) override {
        if (!world || cue == musicCue) return;
        musicCue = cue;
        for (int handle : music) audio::StopVoice(handle);
        music.clear();
        const auto& cues = hk::JRefObject(world->data, "music_cues");
        const auto it = cues.find(cue);
        if (it == cues.end()) return;
        for (const auto& channel : it->value("channels", nlohmann::json::array()))
            if (channel.value("clip", nlohmann::json()).is_string())
                if (const auto path = Clip(channel["clip"].get<std::string>()); !path.empty())
                    if (const int handle = audio::PlayVoice(path, 1, 1, true, true)) music.push_back(handle);
        titleCue = titleCue || !music.empty();
        platform::log::Info("hk: music cue {} ({} channels)", it->value("name", cue), music.size());
    }
    // GameCameras cameraShakeFSM events, in arena metres.
    void CameraShake(const std::string& kind, float, float) override {
        float amplitude = .08f, duration = .3f;
        if (kind.find("Small") != std::string::npos) { amplitude = .04f; duration = .2f; }
        else if (kind.find("EnemyKill") != std::string::npos) { amplitude = .06f; duration = .15f; }
        else if (kind.find("Average") != std::string::npos) { amplitude = .1f; duration = .35f; }
        else if (kind.find("Big") != std::string::npos) { amplitude = .18f; duration = .5f; }
        if (amplitude * (1 - std::min(1.f, shakeAge / std::max(.01f, shakeDuration))) > amplitude) return;
        shakeAge = 0;
        shakeDuration = duration;
        shakeAmplitude = amplitude;
    }
    void BossSceneEnded() override { sceneEnded = true; }
};

struct Encounter {
    std::string key, title;
    Frame frame;
    Host host;
    std::unique_ptr<hk::World> world;
    std::vector<Proxy> proxies;
    std::unordered_map<std::string, TextureSet> textures;
    std::shared_ptr<std::vector<std::wstring>> texturePaths = std::make_shared<std::vector<std::wstring>>();  // shared with every snapshot
    std::vector<std::wstring> decoded;  // voices held by the preparation
    int frontTexture = -1;
    std::array<float, 4> visualBounds{-8, -1.35f, 8, 7.5f};  // metres around the floor centre
    std::string model = "c8421";
    int hurtNpc = 0, hurtThink = 0;
    struct HurtProfile { int npc = 0; float radius = 0, height = 0; std::string model; };
    std::unordered_map<std::string, HurtProfile> hurtProfiles;
    float nativePerSourceHp = kNativePerSourceHp;
    float maskScale = 1;            // the addon's damage balance (scaling_runtime.json with a "daybreak" block)
    float fightHp = 0, dealt = 0;   // source health of the whole fight, and what the player has taken off it
    int guardHp = 0, guardMax = 0;  // player health at the end of the last frame (SetHpGuard)
    int safeAnimation = -1, safeRequest = -1;
    hk::HealthManager* pendingFor = nullptr;
    int pendingNpc = 0;
    float invulnerable = 0, spawnCooldown = 0, titleAge = -1, age = 0, pitCooldown = 0;
    float halfSource = 10;  // arena half width in source units
    float pitDepth = 0;
    float pitTime = 0;
    bool groundSeen = false;
    hk::Vec2 lastHero;
    std::optional<hk::Vec2> safeFeet;
    struct Surface {
        float x = 0, top = 0, width = 0;
        int effect = 0;
        std::optional<bool> enabled;
    };
    std::vector<Surface> surfaces;
    bool disableSkyFloor = false;
    bool heroSeen = false, announcedEnd = false;
    // Silksong rooms have no BossSceneController: the fight ends once every
    // listed source boss is dead (arena config source_bosses), after a pause
    // for the source death sequence. entryX: config spawn_x from source_entry.
    std::vector<std::string> sourceBosses;
    // Alternative completion: an FSM state (object/fsm/state) the source reaches
    // after the defeat (e.g. Cogwork Dancers park their HP for the finale).
    std::string completeObject, completeFsm, completeState;
    float bossesDeadFor = 0;
    std::optional<float> entryX;
};

fs::path root;
std::unique_ptr<Encounter> encounter;
game::Spawner creator;
bool pending = false, cancelPending = false;
std::vector<game::Tracked> corpses;
std::mutex motionMutex;
std::vector<Motion> motions;
std::mutex snapshotMutex;
std::shared_ptr<const Snapshot> snapshot;
int worldPassAsked = 0;  // frames submitted while the world pass was not ready (it is created by its first frame)
std::string status = "Enter a Hollow Knight arena to start its source encounter.";
std::string lastKey = "pure_vessel";

uint64_t NowMs() { return uint64_t(std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now().time_since_epoch()).count()); }

// Everything of a fight that can be read without the game: done on worker threads while the scenery loads.
struct Preparation {
    std::string key, error;
    fs::path dir;
    std::unique_ptr<hk::World> world;
    std::unordered_map<std::string, TextureSet> textures;
    std::vector<std::wstring> texturePaths, clips, decoded;
    std::mutex mutex;                      // decoded
    std::atomic<int> running{0};
    std::atomic<bool> abandoned{false};
    uint64_t began = 0, asked = 0;
    ~Preparation() { for (const auto& clip : decoded) audio::ForgetDecodedVoice(clip); }
};
std::shared_ptr<Preparation> preparation;
fs::path texturesOf;            // the fight whose textures are in memory
uint64_t texturesUnusedAt = 0; // 0: in use
constexpr uint64_t kKeepTextures = 30000, kKeepPreparation = 180000;

// The document is some hundred MB of small nodes: freeing it takes long enough to drop frames.
void DiscardDocument(std::unique_ptr<hk::World>& world) {
    if (world) std::thread([document = std::move(world->data)] {}).detach();
}
void DropPreparation() {
    if (!preparation) return;
    preparation->abandoned = true;
    if (!preparation->running) DiscardDocument(preparation->world);
    preparation.reset();
}

fs::path WorldDir(const std::string& key) { return root / L"mod/hollow_knight" / fs::path(key) / L"world"; }

void ListTextures(const hk::World& world, const fs::path& dir, std::unordered_map<std::string, TextureSet>& sets, std::vector<std::wstring>& paths) {
    std::unordered_set<std::wstring> files;  // one listing instead of four questions per texture
    std::error_code ec;
    for (const auto& f : fs::directory_iterator(dir / L"textures", ec)) files.insert(f.path().filename().wstring());
    for (const auto& [id, t] : world.textures) {
        if (t.file.empty()) continue;
        const auto stem = fs::path(t.file).stem().wstring();
        TextureSet set;
        auto add = [&](const std::wstring& suffix, int& slot) {
            const auto name = stem + suffix + L".etdi";
            if (!files.contains(name)) return;
            slot = int(paths.size());
            paths.push_back((dir / L"textures" / name).wstring());
        };
        add(L"", set.normal);
        add(L"_add", set.glow);
        add(L"_mask", set.mask);
        add(L"_mul", set.multiply);
        if (set.normal >= 0) sets[id] = set;
    }
}

void ReleaseTexturesNow() {
    if (!texturesOf.empty()) platform::overlay::ReleaseTextures(texturesOf.wstring());
    texturesOf.clear();
    texturesUnusedAt = 0;
}
void UseTextures(const fs::path& dir) {
    if (texturesOf != dir) ReleaseTexturesNow();
    texturesOf = dir;
    texturesUnusedAt = 0;
}

void Read(const std::shared_ptr<Preparation>& p) {
    try {
        p->world = std::make_unique<hk::World>(nullptr);
        if (!p->world->Prepare((p->dir / L"world.json").string(), p->error)) { p->world.reset(); return; }
        ListTextures(*p->world, p->dir, p->textures, p->texturePaths);
        // preload.txt (tools/hollow_knight/list_preload.py): the few textures the fight really draws.
        std::ifstream in(p->dir / L"preload.txt");
        std::vector<std::wstring> wanted;
        for (std::string line; std::getline(in, line);) {
            while (!line.empty() && (line.back() == '\r' || line.back() == ' ')) line.pop_back();
            const auto path = (p->dir / L"textures" / fs::path(line)).wstring();
            if (!line.empty() && std::find(p->texturePaths.begin(), p->texturePaths.end(), path) != p->texturePaths.end()) wanted.push_back(path);
        }
        if (!p->abandoned && !wanted.empty()) platform::overlay::PreloadTextures(std::move(wanted));
        for (const auto& [id, clip] : p->world->audio) if (!clip.file.empty()) p->clips.push_back((p->dir / clip.file).wstring());
    } catch (const std::exception& ex) { p->error = ex.what(); p->world.reset(); return; }
    // Decoding the sounds takes longest and splits up well.
    const size_t parts = std::min<size_t>(3, p->clips.size());
    p->running += int(parts);
    for (size_t part = 0; part < parts; part++)
        std::thread([p, part, parts] {
            for (size_t i = part; i < p->clips.size() && !p->abandoned; i += parts)
                if (audio::DecodeVoice(p->clips[i])) { std::lock_guard lock(p->mutex); p->decoded.push_back(p->clips[i]); }
            p->running--;
        }).detach();
}
std::atomic<bool> restart{false}, showBossMeter{false}, showDebug{false};
bool hpGuard = false;
std::atomic<float> impulseX{0}, impulseY{0};
std::mutex statusMutex;
std::string debugLine;

void SetStatus(std::string text) { std::lock_guard lock(statusMutex); status = std::move(text); }

nlohmann::json ReadJson(const fs::path& path) {
    std::ifstream in(path);
    if (!in) throw std::runtime_error("missing " + path.filename().string());
    return nlohmann::json::parse(in);
}

void Release(Proxy& p) {
    if (!p.body.valid()) return;
    game::SetHp(p.body.chr, 0);
    corpses.push_back(p.body);
}

std::vector<hk::HealthManager*> Damageable(hk::World& w) {
    std::vector<hk::HealthManager*> out;
    for (const auto& o : w.objects) {
        if (o->destroyed || o->prefabAsset || !o->ActiveInHierarchy()) continue;
        if (auto* h = o->Get<hk::HealthManager>(); h && h->enabledActive && h->TakesHits()) out.push_back(h);
    }
    return out;
}

void Park(Encounter& e, Proxy& p) {
    p.exposed = false;
    game::SetDebugFlags(p.body.chr, game::L().flagNoHit, 0);
    p.target = e.frame.Park();
    game::SetPosition(p.body.chr, p.target);
    game::RequestAnimation(p.body.chr, e.safeRequest);
}

void Spawn(Encounter& e, hk::HealthManager* health) {
    std::string why;
    const auto profile = health ? e.hurtProfiles.find(health->go->defId) : e.hurtProfiles.end();
    const int npc = profile != e.hurtProfiles.end() ? profile->second.npc : e.hurtNpc;
    const auto model = profile != e.hurtProfiles.end() ? profile->second.model : e.model;
    if (!creator.request({model, npc, e.hurtThink, -1, e.frame.Park()}, &why)) {
        platform::log::Warn("hk: proxy spawn rejected: {}", why);
        e.spawnCooldown = 1;
        return;
    }
    pending = true;
    e.pendingFor = health;
    e.pendingNpc = npc;
}

void ServiceSpawns(Encounter& e, float dt, const std::vector<hk::HealthManager*>& alive) {
    e.spawnCooldown = std::max(0.f, e.spawnCooldown - dt);
    if (pending) {
        uintptr_t created = 0;
        std::string why;
        const auto state = creator.poll(created, &why);
        if (state == game::Spawner::State::Failed) {
            pending = false;
            creator = {};
            e.spawnCooldown = 1;
            platform::log::Warn("hk: proxy spawn failed: {}", why);
        } else if (state == game::Spawner::State::Done) {
            pending = false;
            creator = {};
            Proxy p;
            p.body = game::Track(created);
            p.physics = game::PhysicsModule(created);
            game::SetYaw(created, std::atan2(-e.frame.right.x, -e.frame.right.z));
            p.health = e.pendingFor;
            p.npc = e.pendingNpc;
            if (p.health) {
                const auto profile = e.hurtProfiles.find(p.health->go->defId);
                if (profile != e.hurtProfiles.end()) {
                    p.radius = profile->second.radius;
                    p.height = profile->second.height;
                }
            }
            if (const auto hp = game::Hp(created)) p.maxHp = (*hp)[1];
            if (e.host.sceneEnded) { Release(p); return; }
            Park(e, p);
            e.proxies.push_back(p);
            platform::log::Info("hk: hurt proxy ready for {}", p.health->go->name);
        }
        return;
    }
    if (e.spawnCooldown > 0 || e.host.sceneEnded) return;
    const int hurt = int(e.proxies.size());
    for (hk::HealthManager* h : alive) {
        hk::Bounds2 bounds;
        if (!h->HurtBounds(bounds)) continue;
        if (std::any_of(e.proxies.begin(), e.proxies.end(), [&](const Proxy& p) { return p.health == h; })) continue;
        const auto profile = e.hurtProfiles.find(h->go->defId);
        const int npc = profile != e.hurtProfiles.end() ? profile->second.npc : e.hurtNpc;
        const auto free = std::find_if(e.proxies.begin(), e.proxies.end(), [&](const Proxy& p) {
            return !p.health && p.npc == npc;
        });
        if (free != e.proxies.end()) free->health = h;
        else if (hurt < kMaxHurtProxies) Spawn(e, h);
        else {
            const auto retired = std::find_if(e.proxies.begin(), e.proxies.end(), [](const Proxy& p) {
                return !p.health;
            });
            if (retired != e.proxies.end()) {
                Release(*retired);
                e.proxies.erase(retired);
                Spawn(e, h);
            }
        }
        return;
    }
}

void ReadHurtHit(Encounter& e, Proxy& p) {
    const auto hp = game::Hp(p.body.chr);
    if (hp && (*hp)[1] > 0 && p.maxHp != (*hp)[1]) {
        p.maxHp = (*hp)[1];
        return;
    }
    if (!hp || (*hp)[0] >= p.maxHp) return;
    const int taken = p.maxHp - (*hp)[0];
    game::SetHp(p.body.chr, p.maxHp);
    if (!p.exposed || !p.health || p.health->isDead || e.host.sceneEnded) return;
    const bool measured = e.hurtProfiles.contains(p.health->go->defId);
    if ((*hp)[0] <= 0 || (!measured && taken > kMaxLegacyNativeHit)) {
        platform::log::Warn("hk: ignored {} native damage on {}'s proxy (not a player hit)", taken, p.health->go->name);
        return;
    }
    hk::HitInstance hit;
    hit.source = e.world->hero;
    hit.attackType = hk::AttackType::Nail;
    hit.damage = std::max(1, int(std::lround(float(taken) * poopreign::items::StrikePower() / e.nativePerSourceHp)));
    const bool fromLeft = e.world->hero->Position().x < p.hurtBounds.Center().x;
    hit.direction = fromLeft ? 0.f : 180.f;
    // The native proxy was hit while this source volume was exposed. Send the
    // source slash at its near side for the boss's nail-trigger FSMs.
    auto contact = p.hurtBounds;
    if (fromLeft) contact.max.x = contact.Center().x;
    else contact.min.x = contact.Center().x;
    e.world->NailSlash(contact);
    if (e.sourceBosses.empty() || std::find(e.sourceBosses.begin(), e.sourceBosses.end(), p.health->go->name) != e.sourceBosses.end())
        e.dealt += float(std::min(hit.damage, std::max(0, int(p.health->hp))));
    p.health->Hit(hit);
    platform::log::Info("hk: nail hit {} native {} -> source {} (hp {})", p.health->go->name, taken, hit.damage, p.health->hp);
}

void UpdateHurtTarget(Encounter& e, Proxy& p, float dt, const std::vector<hk::HealthManager*>& alive) {
    if (std::find(alive.begin(), alive.end(), p.health) == alive.end()) p.health = nullptr;
    if (p.health && !e.host.sceneEnded && p.health->HurtBounds(p.hurtBounds)) {
        const bool centered = e.hurtProfiles.contains(p.health->go->defId);
        p.target = e.frame.World(p.hurtBounds.Center().x, centered ? p.hurtBounds.Center().y : p.hurtBounds.min.y);
        if (!p.exposed && game::SetPosition(p.body.chr, p.target)) {
            game::SetDebugFlags(p.body.chr, 0, game::L().flagNoHit);
            p.exposed = true;
        }
    } else if (p.exposed) {
        Park(e, p);
    }
    if ((p.animRetry -= dt) <= 0)
        if (const auto native = game::CurrentAnimation(p.body.chr); native && native->id != e.safeAnimation) {
            game::RequestAnimation(p.body.chr, e.safeRequest);
            p.animRetry = kAnimationRetry;
        }
}


int MaskDamage(const Encounter& e, int masks) {
    return int(std::lround(float(kDamagePerMask * std::clamp(masks, 1, 9)) * e.maskScale));
}

// HeroController.HazardRespawn: the last HazardRespawnTrigger's marker, dropped to
// the ground below it (FindGroundPoint); without one, the nearest source floor
// inward from the Knight, a Knight's step clear of the edge.
std::optional<Vec3> SafeSpot(const Encounter& e) {
    const hk::World& w = *e.world;
    const float lo = e.frame.centerX - e.halfSource + .5f, hi = e.frame.centerX + e.halfSource - .5f;
    if (const auto* hc = w.hero->Get<hk::HeroControllerC>(); hc && hc->hasHazardRespawn) {
        hk::World::RayHit hit;
        const hk::Vec2 marker{hc->hazardRespawn.x, hc->hazardRespawn.y};
        if (marker.x >= lo && marker.x <= hi && w.Raycast(marker, {0, -1}, 8, 1u << 8, hit))
            return e.frame.World(hit.point.x, hit.point.y + .05f / e.frame.scale);
    }
    if (e.safeFeet && w.GroundBelow(*e.safeFeet, .15f))
        return e.frame.World(e.safeFeet->x, e.safeFeet->y + .05f / e.frame.scale);
    const float from = w.hero->Position().x, step = from < e.frame.centerX ? .25f : -.25f;
    for (float x = std::clamp(from, lo, hi); x >= lo && x <= hi; x += step)
        if (w.GroundBelow({x, e.frame.floorY}, .15f)) {
            const float inward = std::clamp(x + step * 2, lo, hi);
            const float safe = w.GroundBelow({inward, e.frame.floorY}, .15f) ? inward : x;
            return e.frame.World(safe, e.frame.floorY + .05f / e.frame.scale);
        }
    return std::nullopt;
}

void HazardRespawn(Encounter& e, const std::string& cause, int masks) {
    const uintptr_t player = game::MainPlayer();
    const auto hp = game::Hp(player);
    if (!hp) return;
    const int damage = MaskDamage(e, masks);
    if ((game::DebugFlags(player).value_or(0) & game::L().flagNoDamage) == 0)
        game::SetHp(player, std::max(0, (*hp)[0] - damage));
    const auto safe = SafeSpot(e);
    if (safe && game::SetPosition(player, *safe)) arena2d::NoteTeleport();
    e.invulnerable = kTerrainInvulnerable;
    e.pitCooldown = kPitCooldown;
    e.pitTime = 0;
    e.heroSeen = false;
    platform::log::Info("hk: hazard respawn ({}): {} of {} HP, {}", cause, damage, (*hp)[1],
                        safe ? std::format("back to ({:.2f},{:.2f},{:.2f})", safe->x, safe->y, safe->z) : std::string("no safe floor found"));
}

// Native floor where the source room has none (pits, recessed spike beds): the
// Knight would have fallen. Platforms above the floor are their own ground.
void ServicePits(Encounter& e, float dt, const Vec3& player) {
    e.pitCooldown = std::max(0.f, e.pitCooldown - dt);
    if (e.host.sceneEnded || e.age < 1 || e.pitCooldown > 0) return;
    const hk::Vec2 feet = e.frame.Source(player);
    const bool onPitFloor = std::abs(player.y - (e.frame.origin.y - e.pitDepth)) < .12f;
    hk::World::RayHit hit;
    const bool belowRoomFloor = e.pitDepth > 0 && player.y < e.frame.origin.y - .12f;
    const bool ground = !belowRoomFloor && e.world->Raycast(feet + hk::Vec2{0, .5f}, {0, -1}, .7f, 1u << 8, hit) && hit.normal.y > .5f;
    if (ground) e.safeFeet = hit.point;
    e.groundSeen = e.groundSeen || ground;
    if (!onPitFloor || ground || !e.groundSeen) { e.pitTime = 0; return; }
    e.pitTime += dt;
    if (e.pitTime >= kPitDelay) HazardRespawn(e, "pit", 1);
}

void ServiceHazards(Encounter& e, float dt) {
    e.invulnerable = std::max(0.f, e.invulnerable - dt);
    const auto hit = e.world->heroContact;
    if (!hit.source || e.host.sceneEnded || hit.damage <= 0) return;
    if (hit.RespawnsHero()) {
        if (e.pitCooldown <= 0) HazardRespawn(e, hit.source->name, hit.damage);
        return;
    }
    // Apply the captured overlap even when a projectile recycled itself
    // during the same source step. No native strike, stagger or body impulse.
    if (e.invulnerable > 0) return;
    const auto chr = game::MainPlayer();
    const auto hp = game::Hp(chr);
    if (!hp || (*hp)[0] <= 0 || (game::DebugFlags(chr).value_or(0) & game::L().flagNoDamage)) return;
    const int damage = MaskDamage(e, hit.damage);
    if (!game::SetHp(chr, std::max(0, (*hp)[0] - damage))) return;
    e.invulnerable = kHeroInvulnerable;
    platform::log::Info("hk: hero hit for {} masks ({} HP, hazard type {})", hit.damage, damage, hit.hazardType);
}

// Idle, logic-free proxies are rarely given native motion, so the velocity hook
// alone leaves the hit volume at its last physics update. Keep the root and
// the published Havok target together, including when the world re-centres.
void FollowTargets(Encounter& e) {
    for (auto& p : e.proxies) {
        if (!p.body.valid()) continue;
        if (!p.exposed) p.target = e.frame.Park();
        const auto at = game::Position(p.body.chr);
        if (!at) continue;
        if (std::hypot(at->x - p.target.x, at->y - p.target.y, at->z - p.target.z) <= kFollowSlack) continue;
        game::SetPosition(p.body.chr, p.target);
    }
}

void PublishMotions(const Encounter& e) {
    std::lock_guard lock(motionMutex);
    motions.clear();
    for (const auto& p : e.proxies)
        if (p.body.valid() && p.physics) motions.push_back({p.physics, p.target});
}

void SyncTerrain(Encounter& e) {
    const auto player = game::MainPlayer();
    for (auto& surface : e.surfaces) {
        const bool enabled = e.world->SupportsSurface(surface.x, surface.top, surface.width);
        if (surface.enabled == enabled) continue;
        const bool changed = enabled ? game::ApplySpEffect(player, surface.effect) : game::RemoveSpEffect(player, surface.effect);
        if (changed) {
            surface.enabled = enabled;
            platform::log::Info("hk: terrain {} at ({:.2f}, {:.2f}) {}", surface.effect, surface.x, surface.top, enabled ? "enabled" : "disabled");
        }
    }
}

ImU32 Pack(const hk::Color& c, float alpha = 1) {
    auto b = [](float v) { return int(std::clamp(v, 0.f, 1.f) * 255.f + .5f); };
    return IM_COL32(b(c.r), b(c.g), b(c.b), b(c.a * alpha));
}

void BuildSnapshot(Encounter& e, const game::Camera& camera, const Vec3& playerFeet) {
    std::vector<hk::DrawMesh> draws;
    std::vector<hk::DrawText> texts;
    hk::Bounds2 view;
    view.Add({e.frame.centerX - 60, e.frame.floorY - 30});
    view.Add({e.frame.centerX + 60, e.frame.floorY + 160});
    hk::CollectDraws(*e.world, draws, texts, view);
    auto next = std::make_shared<Snapshot>();
    next->camera = camera;
    next->playerFeet = playerFeet;
    next->planeRight = e.frame.right;
    next->textures = e.texturePaths;
    next->meshes.reserve(draws.size());
    for (const auto& d : draws) {
        const auto set = e.textures.find(d.texture);
        if (!d.texture.empty() && set == e.textures.end()) continue;
        // Multiply haze deep behind the room is hidden by opaque scenery in HK;
        // the overlay draws over the whole bake, so leave it out.
        if (d.blend == hk::Blend::Multiply && d.z > kBackgroundDepth) continue;
        Mesh m;
        const bool glow = d.blend == hk::Blend::Additive || d.blend == hk::Blend::Screen;
        if (set != e.textures.end()) {
            m.texture = set->second.normal;
            if (glow && set->second.glow >= 0) m.texture = set->second.glow;
            else if (d.blend == hk::Blend::Multiply && set->second.multiply >= 0) m.texture = set->second.multiply;
        }
        m.world.reserve(d.positions.size());
        for (const auto& p : d.positions) m.world.push_back(e.frame.Projected(p));
        for (const auto& uv : d.uvs) m.uv.push_back({uv.x, uv.y});
        m.indices = d.indices;
        m.color = Pack(d.color);
        m.behind = glow && d.z > kBehindPlayer;
        if (d.flashAmount > 0 && set != e.textures.end() && set->second.mask >= 0) {
            // SpriteFlash: the white silhouette over the sprite at the flash amount.
            Mesh flash = m;
            flash.texture = set->second.mask;
            flash.color = Pack(d.flashColor, std::clamp(d.flashAmount, 0.f, 1.f) * d.color.a);
            next->meshes.push_back(std::move(m));
            next->meshes.push_back(std::move(flash));
        } else next->meshes.push_back(std::move(m));
    }
    if (e.frontTexture >= 0) {
        // Legacy foreground packages only. New builds put scenery in the
        // native backdrop so neither the player nor native HUD needs a cutout.
        const auto& b = e.visualBounds;
        auto at = [&](float x, float y) { return Vec3{e.frame.origin.x + e.frame.right.x * x, e.frame.origin.y + y, e.frame.origin.z + e.frame.right.z * x}; };
        next->front.texture = e.frontTexture;
        next->front.world = {at(b[0], b[1]), at(b[2], b[1]), at(b[0], b[3]), at(b[2], b[3])};
        next->front.uv = {{0, 1}, {1, 1}, {0, 0}, {1, 0}};
        next->front.indices = {0, 1, 2, 2, 1, 3};
    }
    next->title = e.title;
    next->titleAlpha = e.titleAge >= 0 ? std::clamp(std::min(e.titleAge, 4.5f - e.titleAge) * 1.5f, 0.f, 1.f) : 0;
    for (hk::HealthManager* h : Damageable(*e.world))
        if (std::any_of(e.proxies.begin(), e.proxies.end(), [&](const Proxy& p) { return p.health == h; })) {
            next->hp += h->hp;
            next->maxHp += std::max(1, h->baseHp);
        }
    if (showDebug)
        for (const auto& p : e.proxies) {
            if (!p.exposed) continue;
            // Red: source hurtbox; green: the real native receiver centered at Master.
            hk::Bounds2 b;
            if (p.health && p.health->HurtBounds(b))
                next->debug.push_back({e.frame.World(b.min.x, b.min.y), e.frame.World(b.max.x, b.max.y), IM_COL32(255, 60, 60, 255)});
            if (const auto at = game::Position(p.body.chr)) {
                const Vec3 r = e.frame.right;
                next->debug.push_back({{at->x - r.x * p.radius, at->y-p.height*.5f, at->z - r.z * p.radius},
                                      {at->x + r.x * p.radius, at->y+p.height*.5f, at->z + r.z * p.radius}, IM_COL32(60, 255, 90, 255)});
            }
        }
    std::lock_guard lock(snapshotMutex);
    snapshot = std::move(next);
}

void Shutdown() {
    if (encounter) {
        for (const auto& surface : encounter->surfaces) game::RemoveSpEffect(game::MainPlayer(), surface.effect);
        if (encounter->disableSkyFloor) game::RemoveSpEffect(game::MainPlayer(), 66990299);
        for (auto& p : encounter->proxies) Release(p);
        DiscardDocument(encounter->world);
        encounter->world.reset();
        for (const auto& clip : encounter->decoded) audio::ForgetDecodedVoice(clip);
        encounter.reset();
    }
    if (pending) cancelPending = true;
    { std::lock_guard lock(motionMutex); motions.clear(); }
    { std::lock_guard lock(snapshotMutex); snapshot.reset(); }
    audio::StopVoices(true);
    audio::UnloadVoices();
    if (!texturesOf.empty() && !texturesUnusedAt) texturesUnusedAt = NowMs();
    impulseX = 0;
    impulseY = 0;
}
}  // namespace

void Init(const std::wstring& dir) { root = dir; }

void Stop() {
    Shutdown();
    restart = false;
}

void Prepare(const std::string& bossKey) {
    if (preparation && preparation->key == bossKey) { preparation->asked = NowMs(); return; }
    if (encounter && encounter->key == bossKey) return;
    DropPreparation();
    if (bossKey.empty() || bossKey.find_first_not_of("abcdefghijklmnopqrstuvwxyz0123456789_") != std::string::npos) return;
    auto p = std::make_shared<Preparation>();
    p->key = bossKey;
    p->dir = WorldDir(bossKey);
    p->began = p->asked = NowMs();
    p->running = 1;
    if (!encounter) UseTextures(p->dir);
    preparation = p;
    std::thread([p] { Read(p); p->running--; }).detach();
}
bool Ready(const std::string& bossKey) {
    if (!preparation || preparation->key != bossKey) return true;
    if (preparation->running) return NowMs() - preparation->began > 20000;
    return true;
}

void Pump() {
    if (preparation && !preparation->running && NowMs() - preparation->asked > kKeepPreparation) { DropPreparation(); if (!encounter && !texturesUnusedAt) texturesUnusedAt = NowMs(); }
    if (texturesUnusedAt && !encounter && !preparation && NowMs() - texturesUnusedAt > kKeepTextures) ReleaseTexturesNow();
    std::erase_if(corpses, [](const game::Tracked& corpse) {
        if (!corpse.valid()) return true;
        game::SetHp(corpse.chr, 0);
        return game::chars::ReleaseDebugActor(corpse);  // the game has room for 76
    });
    if (pending && (!encounter || cancelPending)) {
        uintptr_t created = 0;
        std::string why;
        const auto state = creator.poll(created, &why);
        if (state == game::Spawner::State::Done || state == game::Spawner::State::Failed) {
            pending = false;
            cancelPending = false;
            creator = {};
            if (created) { game::SetHp(created, 0); corpses.push_back(game::Track(created)); }
        }
    }
}

bool Start(const std::string& bossKey) {
    Shutdown();
    lastKey = bossKey;
    try {
        if (bossKey.empty() || bossKey.find_first_not_of("abcdefghijklmnopqrstuvwxyz0123456789_") != std::string::npos)
            throw std::runtime_error("invalid Hollow Knight encounter key");
        auto e = std::make_unique<Encounter>();
        e->key = bossKey;
        const fs::path dir = WorldDir(bossKey);
        if (!fs::exists(dir / L"world.json")) throw std::runtime_error("Run tools/hollow_knight/install_world.py " + bossKey);
        const auto arena = ReadJson(root / L"data/arenas" / fs::path("hollow_knight_" + bossKey + ".json"));
        e->frame.centerX = arena.at("source_center_x");
        e->frame.floorY = arena.at("source_floor_y");
        e->frame.scale = arena.value("source_world_scale", .45f);
        e->halfSource = arena.value("half_width", 4.5f) / e->frame.scale;
        const float floor = arena.at("floor_height");
        e->pitDepth = floor - arena.value("pit_floor_height", floor);
        e->disableSkyFloor = arena.value("disable_sky_floor", false);
        auto surface = [&](const nlohmann::json& source, int effect) {
            e->surfaces.push_back({source.at("source_center_x"), source.at("source_top_y"), source.at("source_width"), effect, {}});
        };
        if (bossKey == "absolute_radiance") {
            int effect = 66990200;
            for (const auto& platform : arena.at("platforms")) surface(platform, effect++);
        }
        for (const auto& platform : arena.value("dynamic_surfaces", nlohmann::json::array())) surface(platform, platform.at("effect"));
        // Bake camera centre: the visual bounds are metres around the floor.
        const auto bounds = arena.value("visual_bounds", std::vector<float>{-8, -1.35f, 8, 7.5f});
        e->frame.cameraY = e->frame.floorY + (bounds.size() == 4 ? (bounds[1] + bounds[3]) * .5f : 3.f) / e->frame.scale;
        e->title = arena.value("name", bossKey);
        // Fights without their own native package use Grimm's body variant: its
        // idle judge is cleared, so the hurt proxy can never damage the player.
        const fs::path ownPath = root / L"mod/hollow_knight" / fs::path(bossKey) / L"combat.json";
        const auto own = ReadJson(fs::exists(ownPath) ? ownPath : root / L"mod/hollow_knight/nightmare_king_grimm/combat.json");
        const auto shared = ReadJson(root / L"mod/hollow_knight/pure_vessel/combat.json");
        e->model = own.value("model", std::string("c8421"));
        e->hurtNpc = own.value("hurt_npc", own.at("npc").get<int>());
        e->hurtThink = own.value("hurt_think", own.at("think").get<int>());
        const auto profilePath = root / L"data/hollow_knight_hurt_profiles.json";
        if (fs::exists(profilePath)) {
            const auto profiles = ReadJson(profilePath);
            if (profiles.contains(bossKey))
                for (const auto& [owner, profile] : profiles.at(bossKey).items())
                    e->hurtProfiles.emplace(owner, Encounter::HurtProfile{profile.at("npc"), profile.at("radius"), profile.at("height"), profile.at("model")});
        }
        const auto scalingPath = root / L"data/scaling_runtime.json";
        if (fs::exists(scalingPath)) {
            const auto scaling = ReadJson(scalingPath);
            const auto matchups = scaling.value("matchups", nlohmann::json::object());
            const auto matchup = matchups.find("hk." + bossKey);
            if (matchup != matchups.end() && matchup->contains("native_per_source_hp")) {
                e->nativePerSourceHp = matchup->at("native_per_source_hp");
                e->fightHp = matchup->value("source_fight_hp", 0.f);
                if (scaling.contains("daybreak")) {
                    const float balance = matchup->value("attack_multiplier", 1.f);
                    if (std::isfinite(balance)) e->maskScale = std::clamp(balance, .25f, 4.f);
                }
            }
        }
        if (!std::isfinite(e->nativePerSourceHp) || e->nativePerSourceHp <= 0)
            throw std::runtime_error("invalid Hollow Knight weapon damage conversion");
        e->safeAnimation = shared.at("projectile_idle").at("animation");
        e->safeRequest = shared.at("projectile_idle").at("request");

        // The part read ahead (Prepare); without it, or while it is unfinished, everything is read here as before.
        std::shared_ptr<Preparation> read;
        if (preparation && preparation->key == bossKey && !preparation->running && preparation->world) read = preparation;
        if (!read) DropPreparation();
        preparation.reset();
        e->world = read ? std::move(read->world) : std::make_unique<hk::World>(nullptr);
        e->world->host = &e->host;
        e->host.world = e->world.get();
        UseTextures(dir);
        e->host.dir = dir;
        e->world->rng.seed(std::random_device{}());
        // Source PlayerData the fight's FSMs read on load (e.g. Seth's refight path).
        const auto presets = arena.value("player_data", nlohmann::json::object());
        for (const auto& [name, value] : presets.items()) e->world->playerData["pd:" + name] = value;
        const auto bossNames = arena.value("source_bosses", nlohmann::json::array());
        for (const auto& name : bossNames) e->sourceBosses.push_back(name.get<std::string>());
        if (const auto done = arena.value("source_complete_state", nlohmann::json()); done.is_object()) {
            e->completeObject = done.value("object", std::string());
            e->completeFsm = done.value("fsm", std::string());
            e->completeState = done.value("state", std::string());
        }
        if (arena.contains("source_entry") && !arena["source_entry"].is_null()) e->entryX = arena.value("spawn_x", 0.f);
        std::string error;
        if (!e->world->Load((dir / L"world.json").string(), error)) throw std::runtime_error(error);
        hk::MarkBakedScenery(*e->world);
        e->world->CreateKnight();
        if (read) { e->textures = std::move(read->textures); *e->texturePaths = std::move(read->texturePaths); e->decoded = std::move(read->decoded); read->decoded.clear(); }
        else ListTextures(*e->world, dir, e->textures, *e->texturePaths);
        if (bounds.size() == 4) e->visualBounds = {bounds[0], bounds[1], bounds[2], bounds[3]};
        audio::Load("hollow_knight_world", {}, "Hollow Knight");
        for (const auto& [id, clip] : e->world->audio)
            if (!clip.file.empty()) audio::PreloadVoice((dir / clip.file).wstring());
        platform::log::Info("hk: {} world loaded{}: {} objects, {} textures, {} clips", bossKey, read ? " ahead" : "", e->world->objects.size(),
                            e->texturePaths->size(), e->world->audio.size());
        encounter = std::move(e);
        SyncTerrain(*encounter);
        if (encounter->disableSkyFloor) game::ApplySpEffect(game::MainPlayer(), 66990299);
        SetStatus(encounter->title + ": source encounter running.");
        return true;
    } catch (const std::exception& ex) {
        Shutdown();
        SetStatus(std::string("Hollow Knight encounter unavailable: ") + ex.what());
        platform::log::Warn("hk: {}", ex.what());
        return false;
    }
}

std::optional<float> SourceEntryX() {
    if (!encounter) return std::nullopt;
    const auto& e = *encounter;
    if (e.entryX) return e.entryX;
    if (e.key == "winged_nosk") {
        const auto arena = ReadJson(root / L"data/arenas/hollow_knight_winged_nosk.json");
        return arena.at("spawn_x").get<float>();
    }
    if (const auto x = e.world->GroundedEntryX(e.frame.centerX, e.frame.floorY, e.halfSource))
        return (*x - e.frame.centerX) * e.frame.scale;
    return std::nullopt;
}

// Query only source terrain (layer 8). Boss bodies and attack triggers
// can never provide a floor or displace the player horizontally.
bool IsProxy(uintptr_t chr) {
    return encounter && std::any_of(encounter->proxies.begin(), encounter->proxies.end(), [&](const Proxy& p) { return p.body.chr == chr; });
}
std::optional<FightProgress> GetProgress() {
    if (!encounter) return {};
    const auto& e = *encounter;
    return FightProgress{e.fightHp > 0 ? std::clamp(1 - e.dealt / e.fightHp, 0.f, 1.f) : 1.f, e.host.sceneEnded};
}
void SetHpGuard(bool on) {
    if (on && !hpGuard && encounter) encounter->guardHp = 0;
    hpGuard = on;
}
std::optional<float> SupportHeight(const game::Vec3& feet) {
    if (!encounter || !encounter->world) return {};
    auto& e = *encounter;
    const auto point = e.frame.Source(feet);
    hk::World::RayHit hit;
    if (!e.world->Raycast(point + hk::Vec2{0, .12f}, {0, -1}, 1000.f, 1u << 8, hit, false)
        || hit.normal.y < .5f) return {};
    return e.frame.World(point.x, hit.point.y).y;
}

void Tick(float dt, const Vec3& origin, const Vec3& right, float scale, float, const game::Camera& camera) {
    if (restart.exchange(false)) Start(lastKey);
    if (!encounter) return;
    Encounter& e = *encounter;
    try {
        dt = std::clamp(std::isfinite(dt) ? dt : 0.f, 0.f, .1f);
        e.frame.origin = origin;
        e.frame.right = right;
        if (std::isfinite(scale) && scale > 0) e.frame.scale = scale;
        e.age += dt;
        const uintptr_t player = game::MainPlayer();
        const auto at = game::Position(player);
        if (!at) return;
        if (const auto hp = game::Hp(player); hpGuard && hp)
            if (const auto kept = hk_run::GuardHp(e.guardHp, e.guardMax, (*hp)[0], (*hp)[1])) {
                game::SetHp(player, *kept);
                static float said = -10;
                if (e.age < said || e.age - said > 2) {
                    said = e.age;
                    platform::log::Info("hk: gave back {} HP lost outside the 2D fight", *kept - (*hp)[0]);
                }
            }
        // Anchor the source Knight's body and HeroBox from the native player's feet.
        const hk::Vec2 feet = e.frame.Source(*at);
        hk::GameObject* hero = e.world->hero;
        const bool arriving = e.world->silksong && e.age < hk::World::SilksongArrival;
        hero->SetPosition(arriving ? hk::Vec3{hk::World::OffStage, hk::World::OffStage, .004f} : hk::Vec3{feet.x, feet.y + hk::World::KnightFeetOffset, .004f});
        if (auto* rb = hero->Get<hk::Rigidbody2D>(); rb && dt > 0)
            rb->velocity = e.heroSeen ? (feet - e.lastHero) * (1 / dt) : hk::Vec2{};
        e.lastHero = feet;
        e.heroSeen = true;

        std::erase_if(e.proxies, [](const Proxy& p) { return !p.body.valid(); });
        for (auto& p : e.proxies)
            ReadHurtHit(e, p);
        // HeroController.CanTakeDamage for the source FSMs (Silksong multi-hit wounds).
        e.world->heroCanTakeDamage = e.invulnerable <= 0;
        e.world->Step(dt);
        SyncTerrain(e);
        if (!e.completeState.empty() && !e.host.sceneEnded) {
            bool reached = false;
            for (const auto& o : e.world->objects) {
                if (o->prefabAsset || o->instanceMap != e.world->sceneMap || o->name != e.completeObject) continue;
                for (auto* f : o->GetAll<hk::FsmComponent>())
                    if (f->fsm && f->fsm->name == e.completeFsm && f->fsm->ActiveStateName() == e.completeState) reached = true;
            }
            e.bossesDeadFor = reached ? e.bossesDeadFor + dt : 0;
            if (e.bossesDeadFor >= kSourceDeathPause) e.host.BossSceneEnded();
        } else if (!e.sourceBosses.empty() && !e.host.sceneEnded) {
            bool dead = true, found = false;
            for (const auto& o : e.world->objects) {
                if (o->prefabAsset || o->instanceMap != e.world->sceneMap) continue;
                if (std::find(e.sourceBosses.begin(), e.sourceBosses.end(), o->name) == e.sourceBosses.end()) continue;
                if (auto* hm = o->Get<hk::HealthManager>()) { found = true; dead = dead && hm->isDead; }
            }
            e.bossesDeadFor = found && dead ? e.bossesDeadFor + dt : 0;
            if (e.bossesDeadFor >= kSourceDeathPause) e.host.BossSceneEnded();
        }
        const auto alive = Damageable(*e.world);
        for (auto& p : e.proxies)
            UpdateHurtTarget(e, p, dt, alive);
        ServiceSpawns(e, dt, alive);
        ServiceHazards(e, dt);
        ServicePits(e, dt, *at);
        FollowTargets(e);
        PublishMotions(e);

        if (e.host.titleCue && e.titleAge < 0) e.titleAge = 0;
        if (e.titleAge >= 0) e.titleAge += dt;
        auto& h = e.host;
        h.shakeAge += dt;
        const float envelope = h.shakeDuration > 0 ? std::max(0.f, 1 - h.shakeAge / h.shakeDuration) : 0;
        impulseX = h.shakeAmplitude * envelope * std::sin(h.shakeAge * 173.f);
        impulseY = h.shakeAmplitude * envelope * std::sin(h.shakeAge * 211.f);
        if (h.sceneEnded && !e.announcedEnd) {
            e.announcedEnd = true;
            for (auto& p : e.proxies) Release(p);
            e.proxies.clear();
            SetStatus(e.title + " defeated.");
            platform::log::Info("hk: {} boss scene ended", e.key);
        }
        if (const auto hp = game::Hp(player)) { e.guardHp = (*hp)[0]; e.guardMax = (*hp)[1]; }
        BuildSnapshot(e, camera, game::Position(player).value_or(*at));
        if (showDebug) {
            std::string line = std::format("{} proxies, hero ({:.2f}, {:.2f}), invulnerable {:.2f}", e.proxies.size(), feet.x, feet.y, e.invulnerable);
            for (hk::HealthManager* hm : Damageable(*e.world))
                for (auto* f : hm->go->GetAll<hk::FsmComponent>())
                    if (f->fsm && (f->fsm->name == "Control" || f->fsm->name == "Mantis" || f->fsm->name == "Black Knight"))
                        line += std::format("\n{} hp {} : {}", hm->go->name, hm->hp, f->fsm->ActiveStateName());
            std::lock_guard lock(statusMutex);
            debugLine = std::move(line);
        }
    } catch (const std::exception& ex) {
        platform::log::Warn("hk: encounter stopped: {}", ex.what());
        Shutdown();
        SetStatus(std::string("Hollow Knight encounter stopped: ") + ex.what());
    }
}

// The layers behind the player, as unlit textured quads of the RoR2 effects' world pass. False: pass unavailable.
bool DrawBehind(const Snapshot& view, float aspect) {
    if (!platform::overlay::WorldPassReady() && worldPassAsked++ > 120) return false;
    platform::overlay::WorldFrame frame;
    const auto& c = view.camera;
    const float camera[16] = {c.right.x, c.right.y, c.right.z, std::tan(c.fov * .5f), c.up.x, c.up.y, c.up.z, aspect,
                              c.forward.x, c.forward.y, c.forward.z, 0, c.position.x, c.position.y, c.position.z, 0};
    std::copy(std::begin(camera), std::end(camera), frame.camera);
    frame.nearZ = std::min(c.nearZ, c.farZ);
    const auto linear = [](unsigned v) { return platform::overlay::Linear(v); };
    for (const auto& m : view.meshes) {
        if (!m.behind || m.indices.empty() || m.world.empty()) continue;
        const auto texture = m.texture >= 0 ? platform::overlay::GetTexture((*view.textures)[size_t(m.texture)]) : platform::overlay::WhiteTexture();
        if (!texture.id) continue;
        platform::overlay::WorldDraw d;
        d.textures[0] = texture.id;
        d.material[0] = d.material[1] = d.material[2] = d.material[3] = 1;  // tint
        d.material[4] = d.material[6] = d.material[7] = d.material[8] = 1;  // external alpha, fade, boost, alpha boost
        d.material[5] = 2;                                                  // the texture's own colour x the vertex colour
        d.material[16] = d.material[17] = 1;                                // main texture scale
        d.first = unsigned(frame.indices.size());
        d.count = unsigned(m.indices.size());
        const auto base = unsigned(frame.vertices.size());
        for (size_t i = 0; i < m.world.size(); i++) {
            const Vec3& p = m.world[i];
            const ImVec2 uv = i < m.uv.size() ? m.uv[i] : ImVec2{};
            const float away = (p.x - c.position.x) * c.forward.x + (p.y - c.position.y) * c.forward.y + (p.z - c.position.z) * c.forward.z;
            const float push = away > 1 ? (away + kBehindPush) / away : 1.f;   // along the view ray: same place on the screen
            frame.vertices.push_back({c.position.x + (p.x - c.position.x) * push, c.position.y + (p.y - c.position.y) * push,
                                      c.position.z + (p.z - c.position.z) * push, uv.x, uv.y,
                                      linear(m.color >> IM_COL32_R_SHIFT), linear(m.color >> IM_COL32_G_SHIFT), linear(m.color >> IM_COL32_B_SHIFT),
                                      float((m.color >> IM_COL32_A_SHIFT) & 255) / 255.f});
        }
        for (const uint16_t index : m.indices) frame.indices.push_back(base + std::min<unsigned>(index, unsigned(m.world.size() - 1)));
        frame.draws.push_back(d);
    }
    if (!frame.draws.empty()) platform::overlay::SubmitWorldBehind(std::move(frame));
    return true;
}

void Draw() {
    std::shared_ptr<const Snapshot> view;
    { std::lock_guard lock(snapshotMutex); view = snapshot; }
    if (!view) return;
    const auto size = ImGui::GetIO().DisplaySize;
    auto* list = ImGui::GetBackgroundDrawList();
    std::vector<ImVec2> screen;
    std::vector<const Mesh*> order;
    order.reserve(view->meshes.size() + 1);
    const bool behind = DrawBehind(*view, size.x / std::max(1.f, size.y));
    for (const auto& m : view->meshes) if (!behind || !m.behind) order.push_back(&m);
    if (view->front.texture >= 0) order.push_back(&view->front);
    for (const Mesh* mesh : order) {
        const Mesh& m = *mesh;
        if (m.indices.empty() || m.world.empty() || m.world.size() > 60000) continue;
        const auto texture = m.texture >= 0 ? platform::overlay::GetTexture((*view->textures)[size_t(m.texture)]) : platform::overlay::WhiteTexture();
        if (!texture.id) continue;
        screen.resize(m.world.size());
        bool visible = true;
        for (size_t i = 0; i < m.world.size() && visible; i++) {
            const auto p = game::Project(view->camera, m.world[i], size.x, size.y);
            if (!p) visible = false;
            else screen[i] = {p->x, p->y};
        }
        if (!visible) continue;
        auto draw = [&] {
            list->PushTexture(ImTextureRef(static_cast<ImTextureID>(texture.id)));
            list->PrimReserve(int(m.indices.size()), int(m.world.size()));
            const auto base = list->_VtxCurrentIdx;
            for (size_t i = 0; i < m.world.size(); i++) list->PrimWriteVtx(screen[i], i < m.uv.size() ? m.uv[i] : ImVec2{}, m.color);
            for (const uint16_t index : m.indices) list->PrimWriteIdx(ImDrawIdx(base + std::min<uint32_t>(index, uint32_t(m.world.size() - 1))));
            list->PopTexture();
        };
        if (mesh != &view->front) { draw(); continue; }
        // This layer is composited after the native scene. Keep the floor lip
        // below the player's feet while preserving foreground elsewhere.
        const Vec3 at = view->playerFeet, right = view->planeRight;
        const auto left = game::Project(view->camera, {at.x - right.x * .55f, at.y, at.z - right.z * .55f}, size.x, size.y);
        const auto edge = game::Project(view->camera, {at.x + right.x * .55f, at.y, at.z + right.z * .55f}, size.x, size.y);
        if (!left || !edge) { draw(); continue; }
        const float lo = std::clamp(std::min(left->x, edge->x), 0.f, size.x);
        const float hi = std::clamp(std::max(left->x, edge->x), 0.f, size.x);
        const float feet = std::clamp(left->y, 0.f, size.y);
        auto clipped = [&](ImVec2 a, ImVec2 b) {
            if (a.x >= b.x || a.y >= b.y) return;
            list->PushClipRect(a, b, true);
            draw();
            list->PopClipRect();
        };
        clipped({0, 0}, {lo, size.y});
        clipped({hi, 0}, size);
        clipped({lo, feet}, {hi, size.y});
    }
    for (const auto& box : view->debug) {
        const Vec3 tl{box.a.x, box.b.y, box.a.z}, br{box.b.x, box.a.y, box.b.z};
        const auto p0 = game::Project(view->camera, tl, size.x, size.y), p1 = game::Project(view->camera, br, size.x, size.y);
        if (p0 && p1) ImGui::GetForegroundDrawList()->AddRect(ImVec2{std::min(p0->x, p1->x), std::min(p0->y, p1->y)},
                                                              ImVec2{std::max(p0->x, p1->x), std::max(p0->y, p1->y)}, box.color, 0.f, 0, 2.f);
    }
    if (view->titleAlpha > 0) {
        auto* draw = ImGui::GetForegroundDrawList();
        const auto titleSize = ImGui::CalcTextSize(view->title.c_str());
        const float scale = 2.2f;
        draw->AddText(nullptr, ImGui::GetFontSize() * scale, {(size.x - titleSize.x * scale) * .5f, size.y * .74f},
                      IM_COL32(238, 237, 228, int(255 * view->titleAlpha)), view->title.c_str());
    }
    if (showBossMeter && view->hp > 0) {
        // Optional testing meter; Hollow Knight itself shows no boss health.
        auto* draw = ImGui::GetForegroundDrawList();
        const float width = 420, x = (size.x - width) * .5f, y = 30;
        draw->AddRectFilled({x - 3, y - 3}, {x + width + 3, y + 13}, IM_COL32(7, 10, 15, 220), 2);
        draw->AddRectFilled({x, y}, {x + width * std::clamp(float(view->hp) / float(std::max(1, view->maxHp)), 0.f, 1.f), y + 10},
                            IM_COL32(231, 230, 218, 255), 1);
    }
}

void DrawControls() {
    std::string text, debug;
    { std::lock_guard lock(statusMutex); text = status; debug = debugLine; }
    ImGui::TextWrapped("%s", text.c_str());
    bool meter = showBossMeter.load();
    if (ImGui::Checkbox("Optional boss health meter", &meter)) showBossMeter = meter;
    bool diagnostics = showDebug.load();
    if (ImGui::Checkbox("Encounter diagnostics", &diagnostics)) showDebug = diagnostics;
    if (diagnostics && !debug.empty()) ImGui::TextUnformatted(debug.c_str());
    if (ImGui::Button("Restart Hollow Knight encounter")) restart = true;
}

bool CommitMotion(uintptr_t physics, const Vec3&, const Vec3&, float, Vec3& candidate) {
    std::lock_guard lock(motionMutex);
    for (const auto& m : motions)
        if (m.physics == physics) { candidate = m.target; return true; }
    return false;
}

bool ProxyVelocity(uintptr_t proxy, const Vec3&, const Vec3&, float, float dt, Vec3& velocity) {
    if (!std::isfinite(dt) || dt <= 0 || dt > .2f) return false;
    std::lock_guard lock(motionMutex);
    for (const auto& m : motions) {
        if (proxy != game::Read<uintptr_t>(m.physics + 0x98).value_or(0) && proxy != game::Read<uintptr_t>(m.physics + 0xA0).value_or(0)) continue;
        const auto at = game::Read<Vec3>(m.physics + 0x70);
        if (!at) return false;
        velocity = {(m.target.x - at->x) / dt, (m.target.y - at->y) / dt, (m.target.z - at->z) / dt};
        return true;
    }
    return false;
}

Vec3 CameraImpulse() { return {impulseX.load(), impulseY.load(), 0}; }

void SetDiagnostics(bool on) { showDebug = on; }

std::string ProxyReport() {
    if (!encounter) return "no encounter";
    std::string out = std::format("{} proxies:", encounter->proxies.size());
    for (const auto& p : encounter->proxies) {
        const auto at = game::Position(p.body.chr);
        const auto hp = game::Hp(p.body.chr);
        out += std::format(" [{} {}{}{} at ({:.2f},{:.2f},{:.2f}) target ({:.2f},{:.2f},{:.2f}) hp {}/{}]",
                           "hurt", p.health ? p.health->go->name : std::string("-"),
                           p.exposed ? " exposed" : "", "", at ? at->x : 0.f, at ? at->y : 0.f,
                           at ? at->z : 0.f, p.target.x, p.target.y, p.target.z, hp ? (*hp)[0] : -1, p.maxHp);
    }
    return out;
}

void DebugHit(int damage) {
    if (!encounter) return;
    for (auto& p : encounter->proxies)
        if (p.exposed && p.body.valid())
            if (const auto hp = game::Hp(p.body.chr)) { game::SetHp(p.body.chr, (*hp)[0] - damage); }
}

}  // namespace nbl::lab::hollow_knight
