#pragma once
// Minecraft particles for the imported Minecraft mobs, drawn into the game's view by the Boss Lab overlay.
// Ports of the game's own particle classes (26.3 bytecode: Particle / SingleQuadParticle defaults, ExplodeParticle
// "poof", HugeExplosionParticle "explosion", HugeExplosionSeedParticle "explosion_emitter", ...): spawn velocity,
// gravity, friction, lifetime, size, colour and the age-driven sprite frames, simulated at 20 ticks per second and
// interpolated per frame. Sprites are the game's particle textures (tools/minecraft/mc_particles.py ->
// mod/vfx/minecraft/*.etdi + particles.json). Camera-facing quads, alpha blended, no depth test (as lab::vfx).
#include <cstdint>
#include <string>
#include <vector>
#include "game/chr.hpp"

namespace nbl::lab::mc_fx {

void Init(const std::wstring& root);
// ClientLevel.addParticle(type, x, y, z, xa, ya, za) at a world position (metres = blocks).
void Emit(const std::string& type, const game::Vec3& at, const game::Vec3& velocity = {});
// The same with a colour (ColorParticleOption: spell / entity_effect particles).
void EmitColored(const std::string& type, const game::Vec3& at, const game::Vec3& velocity, float r, float g, float b);
// LivingEntity.makePoofParticles: 20 poof particles over the body's box (feet position, width, height).
// A tinted, sized particle of `type` (sprites of mod/vfx/minecraft/particles.json): colour r,g,b, alpha, quad size (m),
// lifetime in ticks, drifting `velocity` (per tick) + `rise`. For Valheim clouds / breath.
void EmitSized(const std::string& type, const game::Vec3& at, const game::Vec3& velocity, float r, float g, float b, float alpha, float size, int life, float rise = 0);
void Poof(const game::Vec3& feet, float width, float height);
// LivingEntity.handleEntityEvent(46) after a teleport (Enderman, chorus): 128 portal particles from `from` to `to`.
void Teleport(const game::Vec3& from, const game::Vec3& to, float width, float height);
// Explosion effect (ServerExplosion -> client): emitter for radius >= 2, a single explosion otherwise.
void Explosion(const game::Vec3& centre, float radius);
// Soft (not Minecraft) particles, pictures of tools/daybreak/soft_fx.py. kind: smoke | fire | glow | spark. Velocity in m/s,
// size = half width in metres from birth to end; r g b tint; drag per second; rise = upward pull in m/s2.
struct SoftLook { float r = 1, g = 1, b = 1, alpha = 1, from = .3f, to = .6f, seconds = 1, drag = 1.5f, rise = 0; };
void Soft(const std::string& kind, const game::Vec3& at, const game::Vec3& velocity, const SoftLook& look);
void Shards(const game::Vec3& centre, float radius);  // spikes bursting: pale splinters and light dust, no fire
void Blast(const game::Vec3& centre, float radius);  // flash, fireball, smoke, sparks and dust of a real explosion
// AbstractArrow (26.3): a Minecraft arrow from `at` with `velocity` in blocks per tick, drawn with the game's arrow
// model. Each tick it moves, then drag 0.99 and gravity 0.05; it sticks where it meets `groundY` (stays 1200 ticks, as
// an arrow in a block). With `homingDegS` it turns toward the player's body until `homingStop` metres away. When it
// reaches the player's body it vanishes and an Impact for `owner` is recorded (the native hit: lab::mc_host).
void Arrow(const game::Vec3& at, const game::Vec3& velocity, float groundY, uintptr_t owner, const std::string& kind,
           float homingDegS = 0, float homingStop = 0);
// EvokerFangs at `at` (yaw in radians, Nightreign convention) after `warmup` ticks: the bite records an Impact
// "fang_bite" (sound) and, 8 ticks later, "fang" when the player stands in the fangs' box (the native hit: mc_host).
void Fangs(const game::Vec3& at, float yaw, int warmup, uintptr_t owner);
// AbstractHurtingProjectile (WitherSkull): from `at` along `direction`, +`accel` b/t along its flight each tick, then
// x `inertia`; drawn with the baked `model`. Meeting the player records an Impact `kind`; meeting the ground
// (`groundY`) it bursts (explosion particle) without one. Each burst also reports "<kind>_burst" for the sound.
void Hurting(const game::Vec3& at, const game::Vec3& direction, float accel, float inertia, float groundY, const std::string& model,
             uintptr_t owner, const std::string& kind);
// AreaEffectCloud (dragon breath): a disc at `at` of `radius` growing by `radiusPerTick` for `duration` ticks; its
// particles (`particle`, at most 30 a tick) fill it; every 20 ticks a player standing in it records an Impact `kind`.
void Cloud(const game::Vec3& at, float radius, float radiusPerTick, int duration, const std::string& particle, uintptr_t owner,
           const std::string& kind);
// A Valheim Projectile (Projectile.FixedUpdate at 50 Hz): from `at` with `velocity` (m/s), v.y -= gravity * dt, drag
// |v|^2 * drag * dt against the flight, drawn with the baked mesh `model` (tools/valheim/vh_fx.py) tumbling `spinDegS`.
// Meeting the player's body (within `radius`, the projectile's rayRadius) records an Impact `kind`; meeting the ground
// (`groundY`) or living `ttl` seconds it is gone ("<kind>_burst" at the ground, for the sound).
void Ballistic(const game::Vec3& at, const game::Vec3& velocity, float gravity, float drag, float radius, float ttl, float groundY,
               const std::string& model, float spinDegS, uintptr_t owner, const std::string& kind);
// A Valheim Aoe (bonemass_aoe): a sphere of `radius` at `at` for `ttl` seconds; every `hitInterval` seconds a player
// inside records an Impact `kind`; drawn as tinted mist (entity_effect particles in r, g, b) through the sphere.
void Area(const game::Vec3& at, float radius, float ttl, float hitInterval, float r, float g, float b, uintptr_t owner, const std::string& kind);
// A beam drawn this frame only (End Crystal healing the dragon): from `a` to `b`, `width` metres wide.
void Beam(const game::Vec3& a, const game::Vec3& b, float width, uint32_t rgba = 0);  // rgba: ImGui IM_COL32 order (0 = the default lilac)
// The baked `model` (mod/vfx/minecraft/models/<name>.json, x forward) at `at` along `forward`, this frame only (the thrown trident).
// shimmer 0 .. 1: strength of the violet bands that wander over an enchanted item (our own, no picture of any game).
void Posed(const std::string& model, const game::Vec3& at, const game::Vec3& forward, float shimmer = 0);
struct Impact { std::string kind; game::Vec3 at, velocity; };
// The projectiles of `owner` that met the player since the last call.
std::vector<Impact> TakeImpacts(uintptr_t owner);
void Clear();
// Game thread: simulate and project into the next draw list.
void Tick(float dt);
// Render thread (overlay draw callback).
void Draw();

}  // namespace nbl::lab::mc_fx
