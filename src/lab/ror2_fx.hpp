#pragma once
// RoR2 effects on RoR2's own particle system (docs/ROR2_SOURCE_RUNTIME_PLAN.md).
// Each RoR2 character's effect prefabs (tools/ror2/export_effects.py -> install_effects.py,
// mod/ror2fx/<key>/) load into a Unity source world (src/hk) that simulates the original
// ParticleSystem modules; the overlay's world pass draws them with Hopoo's Cloud Remap shader.
// The world uses Nightreign world coordinates directly (Unity-style left-handed, Y up; a
// Nightreign yaw is a Unity Y rotation).
#include <string>
#include <vector>
#include "game/chr.hpp"

namespace nbl::lab::ror2fx {

void Init(const std::wstring& root);
// The floor height under the action this frame (the player's feet): effect lights glow on it.
void SetGround(float y);
// Load mod/ror2fx/<key>/world.json once; false (logged once) if not installed.
bool Load(const std::string& key);
bool Has(const std::string& key, const std::string& effect);
// Instantiate an effect prefab. yaw/pitch in radians (Nightreign yaw convention), scale multiplies the
// root transform (Unity ParticleSystem scaling modes then apply). Returns a handle (0 = failed).
// effectScale: RoR2 EffectData.scale (e.g. the blast radius, RoR2 units): scales the effect only where its
// EffectComponent.applyScale is set, and is OmniEffect's radius; `scale` is the Nightreign size factor.
int Spawn(const std::string& key, const std::string& effect, game::Vec3 at, float yaw, float pitch = 0, float scale = 1, float effectScale = 1);
// Attached effects follow their anchor; world-space particles stay where they were emitted.
void Move(int handle, game::Vec3 at, float yaw, float pitch = 0);
// RoR2 laser (LineRenderer on the effect root, e.g. LaserGolem): both ends in world space and the width multiplier
// (EntityStates ChargeLaser drives them every frame). width <= 0 hides the line.
void SetLine(int handle, game::Vec3 from, game::Vec3 to, float width);
// A LineRenderer driven point by point (RoR2 MultiPointBezierCurveLine: the Clay Dunestrider's legs), width in metres.
void SetLinePoints(int handle, const std::vector<game::Vec3>& points, float width);
// RoR2 Tracer effect (TracerGolem ...): head runs start -> end at Tracer.speed, tail `length` behind, its beam object
// bursts particles along the path; the line hides when the tail arrives.
int SpawnTracer(const std::string& key, const std::string& effect, game::Vec3 start, game::Vec3 end, float scale = 1);
// Stop emitting (live particles finish) / remove at once.
void Stop(int handle);
void Kill(int handle);
void Clear();             // every instance (encounter end)
int Live();
bool Alive(int handle);  // the instance still exists               // live instances (debug)
// Lab test: respawn an effect every `period` seconds for `seconds` (short effects stay visible for screenshots).
void Demo(const std::string& key, const std::string& effect, game::Vec3 at, float yaw, float scale, float period, float seconds);
// Game thread: simulate and build the next snapshot with the current camera.
void Tick(float dt);
// Test only: run the effect clock at this factor (slow motion for screenshots of 0.1 s flashes; the attacks are not slowed).
void SetSpeed(float factor);
// Render thread (overlay draw callback): resolve textures and submit the world pass.
void Draw();

}  // namespace nbl::lab::ror2fx
