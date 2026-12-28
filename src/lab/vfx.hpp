#pragma once
// Risk of Rain 2 visual effects drawn into the game's view (no FromSoftware effects involved). tools/ror2/ror2_vfx.py
// reduces each RoR2 effect prefab (particle systems, line/trail renderers, lights) to sprite/line/glow layers with
// baked RoR2 textures (mod/vfx/<model>/*.etdi); the builder schedules them on the character's skill steps
// (bosses/RiskOfRain2/*/vfx.json + ror2.json). The game thread simulates instances and projects them with the game
// camera; the overlay draws the resulting textured quads (alpha blended, no depth test).
#include <cstdint>
#include <optional>
#include <string>
#include <vector>
#include "game/chr.hpp"

namespace nbl::lab::vfx {

struct Event {
    float t = 0;                    // seconds into the skill step
    std::string type;               // attach | flash | beam | tracer | projectile | blast
    std::string fx, ghost, impact;  // effect names (vfx.json "effects")
    int dummy = -1;                 // model dummy (ChildLocator 100+) the effect starts at / follows
    float duration = 0, width = 0, speed = 0, life = 0, spread = 0;
    int count = 1;
    bool homing = false, grow = false, atTarget = false;
    bool aim = false;  // RoR2 flamethrower: the attached effect points along the aim ray (transform.forward = aimRay.direction)
    bool world = false;             // sized for the world (projectiles, explosions, beams), not for the body
    // Native bullet motion of a projectile (builder BULLET_MOTION): its RoR2 ghost flies exactly this way.
    struct Motion {
        bool set = false, ground = false, atTarget = false, still = false;
        float speed = 0, life = 0, homing = 0, homingX = 0, stop = 0, spread = 0, blast = 0;
        int count = 1;
    } motion;
};

void Init(const std::wstring& root);
// On spawn: <folder>/vfx.json (effects, dummy tracks); textures from <root>/mod/vfx/<model>/. Replaces the previous one.
void Load(const std::string& model, const std::string& folder);
void Unload();
bool Loaded();
// Game thread, right after the boss spawned: its persistent body effects (vfx.json "persistent", e.g. wisp flames).
void Start(uintptr_t boss, uintptr_t player);
// Game thread. Spawns one scheduled effect of `boss` (dummy positions follow the clip it is playing).
void Spawn(const Event& e, uintptr_t boss, uintptr_t player);
// Game thread: advance instances, project them with the game camera into the next draw list.
void Tick(float dt, uintptr_t boss, uintptr_t player);
// Render thread (overlay draw callback): draw the latest list.
void Draw();
// World position of a model dummy (ChildLocator 100+) on the loaded body, following its clip-baked track.
std::optional<game::Vec3> DummyPosition(uintptr_t boss, int dummy);

}  // namespace nbl::lab::vfx
