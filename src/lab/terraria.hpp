#pragma once
// Terraria fights in the 2D arena: the owner's installed game runs the fight in a hidden worker (terraria_core.hpp); this
// backend feeds it the Nightreign player, draws its state on the arena plane and routes hits both ways. Game thread unless noted.
#include <optional>
#include <string>
#include "game/camera.hpp"
namespace nbl::lab::terraria {
void Init(const std::wstring& root);
bool Start(const std::string& bossKey);  // data/arenas/terraria_<key>.json; loads in the background
void Stop();                             // ends the worker too
bool Active();                           // any thread
void Pump();                             // drains cancelled spawns after a fight
void Tick(float dt, const game::Vec3& origin, const game::Vec3& right, float scale, const game::Camera& camera);
void Draw();                             // render thread
std::optional<float> SupportHeight(const game::Vec3& feet);  // world height of the surface below, platforms closed while dropping
std::optional<float> JumpVelocity();     // hook threads: the arena jump's vertical speed while it runs
bool CommitMotion(uintptr_t physics, game::Vec3& candidate);
bool ProxyVelocity(uintptr_t proxy, float dt, game::Vec3& velocity);
bool IsProxy(uintptr_t chr);
// Expeditions (hk_run): the fight's progress; empty when there is none or its worker failed.
struct FightProgress { float share = 1; bool ended = false; };
std::optional<FightProgress> GetProgress();
bool Available();                        // tModLoader, Terraria and our bridge are there, and no worker failed in this session
void Warm(const std::string& bossKey);   // start the worker ahead of the fight
void Cool();                             // end a warm worker nobody used
void SetBudget(float hp, float hit);     // native health and usual hit of the next fight; 0, 0 = the arena file's own
void SetHpGuard(bool on);
std::string Report();
void DebugHit(int damage);               // lab command "terrahit"
}  // namespace nbl::lab::terraria
