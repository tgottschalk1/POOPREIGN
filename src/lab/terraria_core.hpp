#pragma once
// The Terraria worker as the 2D arena sees it: the owner's installed game runs a fight headless
// (tools/terraria/NightreignBridge) and this side reads its state over shared memory. No game dependencies: tested offline.
#include <array>
#include <cstdint>
#include <functional>
#include <map>
#include <optional>
#include <string>
#include <vector>

namespace nbl::lab::terraria {
// Layout of NightreignBridge/Shared.cs, version 3.
#pragma pack(push, 4)
struct Header { uint32_t magic, version, tick, state, latest, hurtWrite, soundWrite, bossType, pid, cmdDone; float floorY, centreX, halfWidth; uint32_t music; };
struct Input { uint32_t seq; float x, y, vx, vy; int32_t facing, hp, hpMax, flags; uint32_t cmdSeq; int32_t cmd, boss, difficulty; uint32_t strikeWrite; int32_t immune; };
struct Strike { int32_t slot, type, damage, direction; };
struct FrameHead { uint32_t seqA, tick; int32_t npcs, projectiles, day; uint32_t seqB; int32_t pad[2]; };
struct Npc {
    int32_t slot, type, width, height, frameX, frameY, direction, alpha; uint32_t color;
    int32_t life, lifeMax, realLife, flags, damage; float x, y, vx, vy, rotation, scale, ai[4], drawY; int32_t frameCount;
    bool Hittable() const { return !(flags & 9) && life > 0; }  // dontTakeDamage, friendly
    // Moon Lord's parts carry the hide flag because the game draws them in a layer of their own.
    bool Hidden() const { return (flags & 4) != 0 && (type < 396 || type > 398); }
    int Pool() const { return realLife >= 0 ? realLife : slot; }
};
struct Projectile { int32_t slot, type, width, height, frame, direction, alpha, damage, identity, timeLeft; float x, y, vx, vy, rotation, scale, ai[2]; int32_t frameCount; };
struct Hurt { int32_t kind, slot, type, damage, direction; uint32_t tick; };
struct SoundOut { float x, y, volume, pitch; char path[112]; };
#pragma pack(pop)
static_assert(sizeof(Npc) == 104 && sizeof(Projectile) == 76 && sizeof(FrameHead) == 32 && sizeof(SoundOut) == 128);

enum class State : uint32_t { Loading, Idle, Running, Won, Gone, Error };
struct Frame { uint32_t tick = 0; bool day = false; std::vector<Npc> npcs; std::vector<Projectile> projectiles; };

class Worker {
public:
    ~Worker() { Stop(); }
    // Starts the owner's tModLoader hidden with our own save folder; it ends with this process.
    struct Setup {
        std::wstring tml, save, content, cache;  // absolute: tModLoader, our save folder, Terraria's Content, unpacked files
        std::wstring world;                      // empty: our own generated world with the flat test arena
        std::wstring arena;                      // exporter snapshot (.arena.json) set into our world
        std::string rect, entry;                 // tiles of `world`: "left,top,width,height" and "x,y" under the feet
        int boss = 0;                            // whose arena the worker builds (NR_BOSS)
    };
    bool Start(const Setup& setup, std::string& why);
    void Stop();
    bool Running() const;
    State GetState() const;
    const Header* Head() const;
    void SetPlayer(float x, float y, float vx, float vy, int facing, int hp, int hpMax, bool paused, bool immune);
    void Begin(int boss, int difficulty);
    void EndFight();
    bool CommandDone() const;
    void Hit(const Npc& target, int damage, int direction);
    bool Read(Frame& out) const;
    std::vector<Hurt> TakeHurts();
    std::vector<SoundOut> TakeSounds();
private:
    void* mapping_ = nullptr; uint8_t* base_ = nullptr; void* process_ = nullptr; void* job_ = nullptr;
    uint32_t hurts_ = 0, sounds_ = 0;
};

struct Size { int width = 0, height = 0; };
using SheetSize = std::function<std::optional<Size>(const std::string& name)>;
// One textured quad in arena pixels (y down): corners top left, top right, bottom right, bottom left.
struct Sprite { std::string sheet; std::array<float, 8> corner{}; float u0 = 0, v0 = 0, u1 = 1, v1 = 1; uint8_t r = 255, g = 255, b = 255, a = 255;
    bool light = false;   // the game adds this one to the picture (glow): do not darken it with the arena's light
    bool behind = false;  // worms: belongs behind solid ground
    bool body = false;    // an NPC: behind the player, as in the game; shots are drawn over the player
};
struct TrailPoint { float x, y, rotation; };
// Afterimages: the last positions (newest first) of the bodies and shots the game keeps them for, by slot and by identity.
struct Trails {
    struct Shot { int type = 0; uint32_t born = 0, seen = 0; std::vector<TrailPoint> points; };
    std::map<int, std::vector<TrailPoint>> points; std::map<int, Shot> shots;
    void Add(const Frame& f);
};
std::vector<Sprite> BuildSprites(const Frame& f, const Trails& trails, const SheetSize& size, std::array<float, 2> player = {});  // player: where eyes look

// Tiles of the fight's surroundings as the worker dumped them (cache/arena.bin), y down.
#pragma pack(push, 1)
struct ArenaTile { uint16_t tile, wall; int16_t frameX, frameY, wallX, wallY; uint8_t solid, shape; };  // solid 1, one-way platform 2; shape: slope | 8 half block
#pragma pack(pop)
static_assert(sizeof(ArenaTile) == 14);
struct ArenaGrid {
    int left = 0, top = 0, width = 0, height = 0;
    std::vector<ArenaTile> tiles;
    bool Load(const std::wstring& file);
    const ArenaTile* At(int x, int y) const;
    // Highest standing surface at or below `y` (px, feet) across the body's width; platforms are open while dropping.
    std::optional<float> Support(float x, float y, float halfBody, bool dropping) const;
};

// A second jump in the air: once per airtime, given back by ground or a platform.
struct AirJump {
    bool used = false, held = false;
    bool Update(bool grounded, bool pressed) {
        const bool edge = pressed && !held;
        held = pressed;
        if (grounded) { used = false; return false; }
        if (!edge || used) return false;
        return used = true;
    }
};
// The body's own flight after an arena jump: replaces the queued vertical speed until it lands (m/s, y up).
struct Flight {
    bool active = false; float speed = 0;
    void Launch(float v) { active = true; speed = v; }
    void Step(float dt, float gravity, float terminal, bool landed) {
        if (!active) return;
        speed = speed - gravity * dt < -terminal ? -terminal : speed - gravity * dt;
        if (landed && speed <= 0) active = false;
    }
};
// Native weapon damage to source damage; fractions carry over so weak hits still add up.
struct DamageScale {
    float nativePerSource = 1; std::map<int, float> rest;
    int Convert(int pool, float native) {
        float& r = rest[pool]; r += native / nativePerSource;
        const int whole = int(r); r -= float(whole);
        return whole;
    }
};
// The fixed strike whose damage is nearest: {damage, request}. -1 without any.
int NearestStrike(const std::vector<std::pair<int, int>>& strikes, float damage);
// One weapon swing may cross many worm segments; each life pool takes it once per window.
struct HitPools {
    std::map<int, float> ready;
    bool Take(int pool, float now, float window = .1f) {
        auto& at = ready[pool];
        if (now < at) return false;
        at = now + window;
        return true;
    }
};
}  // namespace nbl::lab::terraria
