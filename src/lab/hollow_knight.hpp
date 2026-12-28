#pragma once
#include <optional>
#include <string>
#include "game/camera.hpp"
namespace nbl::lab::hollow_knight {
void Init(const std::wstring& root);
bool Start(const std::string& bossKey = "pure_vessel");
// Reads a fight's world, sounds and textures on worker threads. Ready: nothing is being read for this key, Start will not stall.
void Prepare(const std::string& bossKey);
bool Ready(const std::string& bossKey);
std::optional<float> SourceEntryX();
std::optional<float> SupportHeight(const game::Vec3& feet);
void Stop();
// The running source fight: share of its whole health left, and whether the source scene has ended.
struct FightProgress { float share = 1; bool ended = false; };
std::optional<FightProgress> GetProgress();
bool IsProxy(uintptr_t chr);  // a native body that only takes hits for the 2D fight
// In an expedition: give back health the player loses to anything but this fight (night rain).
void SetHpGuard(bool on);
// Drain cancelled native creator requests even after leaving the arena.
void Pump();
void Tick(float dt, const game::Vec3& origin, const game::Vec3& right, float scale, float entryHeight, const game::Camera& camera);
void Draw();
void DrawControls();
// Called only from the native NPC movement-commit hook. This replaces the
// pending candidate before native position/proxy bookkeeping, never SetPosition.
bool CommitMotion(uintptr_t physics, const game::Vec3& origin, const game::Vec3& right, float halfWidth, game::Vec3& candidate);
// Normal NPCs use Havok's velocity queue, bypassing the conditional commit path.
bool ProxyVelocity(uintptr_t proxy,const game::Vec3& origin,const game::Vec3& right,float halfWidth,float dt,game::Vec3& velocity);
game::Vec3 CameraImpulse();
// Test hook (lab command "hkhit"): native damage on every exposed hurt proxy.
void DebugHit(int damage);
// One line describing every live proxy (role, owner, state, native position, target, HP).
std::string ProxyReport();
// Encounter diagnostics: status lines plus hurtbox (red) / native proxy (green) outlines.
void SetDiagnostics(bool on);
}
