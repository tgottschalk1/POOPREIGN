#pragma once
#include <cstdint>
#include <memory>
#include <optional>
#include <string>
#include "game/chr.hpp"
#include "lab/mhw_flight.hpp"

namespace nbl::lab::arena2d {
// A fixed camera for another feature while no 2D arena runs (TUNG's jumpscare close-up), applied in the verified
// CSPersCam compose hook. InstallHooks installs arena2d's native hooks (pass-through while no arena is active).
struct CameraOverride {
    game::Vec3 position, forward;  // forward may pitch (no roll: right stays horizontal)
    float horizontalFov = 1.57f;
    float verticalFov = 0;         // > 0: used as is (Unity Camera.fieldOfView is vertical)
};
bool InstallHooks(std::string& why);
void SetCameraOverride(const std::optional<CameraOverride>& o);
// Moves the game's own camera sideways / up / forward along its own axes (metres) after it was composed, its direction and lens stay:
// a shoulder view. Refresh every frame; it lapses after 0.3 s.
void SetCameraShift(float right, float up, float forward);
void SetCameraShake(float right, float up);  // added to the shift; a strike's explosions
// A source-game character motor for a 3D NPC (RoR2 CharacterMotor): its horizontal velocity (m/s) replaces the
// clip's root-motion velocity on the character's Havok proxy (the native velocity queue, verified ProxyMotion hook),
// so the body moves with native collision and ground response but at the source motor's velocity. The vertical
// component stays native (gravity, slopes, steps). nullopt releases it (root motion again). `chr` = ChrIns*; game
// thread. Requires InstallHooks.
// An NPC body motor that decides the whole proxy velocity itself (MHW monsters, mhw_flight.hpp): in = what the engine queued
// (root motion + gravity), out = what the proxy gets, vertical included. Refresh every frame; it lapses after 0.3 s.
void SetNpcMotor(uintptr_t chr, const std::shared_ptr<mhw::FlightMotor>& motor);
void SetNpcVelocity(uintptr_t chr, const std::optional<game::Vec3>& velocity);
// Last velocity the native queue actually received for that NPC (diagnostics); nullopt when not overridden.
std::optional<game::Vec3> NpcVelocityApplied(uintptr_t chr);
void Init(const std::wstring& root);
// Game thread only. Return false with a useful diagnostic if prerequisites fail.
// A sky deck inside an expedition's own map piece (hk_run): the arena's middle on its measured floor, the piece's yaw,
// and where the player stood on the ground.
struct DeckFrame { game::Vec3 center; float yaw = 0; game::Vec3 returnAt; float returnYaw = 0; };
bool Enter(std::string& message, const std::string& arenaId = "hollow_knight_pure_vessel", const DeckFrame* deck = nullptr);
std::string BossKey(const std::string& arenaId);  // the Hollow Knight fight of an arena, "" when there is none
// The havok frame moved while the arena is still loading (an active arena follows by itself).
void ShiftPending(const game::Vec3& shift);
void Leave(bool returnPlayer = true);
void Tick(float dt, bool menuOpen);
bool Active();
// Skill root motion in the sky is recovered by Tick, not a world-load exit.
bool HandlesSkyDisplacement(const game::Vec3& at);
bool Busy();
std::string Status();
// Called when Boss Lab detects an unrelated world transition.
void Interrupted();
bool Recenter(const game::Vec3& previous, const game::Vec3& current);
// A mod-side player teleport: the next position jump is not a havok re-centre.
void NoteTeleport();
// The accumulated Havok re-centre shift since the Sparring Grounds warp arrival (live = warp frame + shift); empty
// until an arrival was seen.
std::optional<game::Vec3> WarpFrameShift();
// The first connected Xbox controller as the game sees it (the launcher's reader, the game's own XInput calls captured
// by InstallHooks, else a direct XInput poll). Works while the game is unfocused, like native controller input.
struct Pad { uint16_t buttons = 0; uint8_t leftTrigger = 0, rightTrigger = 0; int16_t lx = 0, ly = 0, rx = 0, ry = 0; };  // XINPUT_GAMEPAD
bool ReadPad(Pad& out);
// Hold `buttons` (XInput bits) on the connected pad as the game reads it, for `ms` milliseconds (installs the hooks).
// force: also when no pad is connected (pad slot 0 then reads as connected; agent tests only).
bool PressKey(uint16_t button, int ms);  // the default key of a pad button (item, flask) through SendInput
void PretendPad(bool on);  // lab tests
bool InjectPad(uint16_t buttons, int ms, bool force = false);
}  // namespace nbl::lab::arena2d
