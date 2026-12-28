#pragma once
// Native damage for Minecraft projectiles (2026-10-18). A DLL-driven NPC's native bullets leave along a launch
// direction the controller cannot steer and never take a homing target, so Minecraft projectiles fly in lab::mc_fx
// with the game's own physics and their hit is delivered natively where they meet the player: the invisible impact
// host (registry "minecraft.impact", c8519, tools/minecraft/mc_impact_host.py) is set down there and plays the
// projectile's strike clip, whose TAE attack window carries its AtkParam (rolls, guards and i-frames still apply;
// no HP writes). One host serves the encounter; strikes queue while one is in progress.
#include <cstdint>
#include <string>
#include "game/chr.hpp"
#include "lab/registry.hpp"

namespace nbl::lab::mc_host {

// The spawned host (0 = none) and its registry definition; `park` = where it waits between strikes, relative to the
// encounter's main actor (Havok re-centres move every absolute position).
// Several hosts may be attached (one per strike set: minecraft.impact, minecraft.impact_ror2); a strike goes to the
// host whose clips carry it. Detach(id) / Attached(id): one host by registry id, empty = all / any.
void Attach(uintptr_t chr, const BossDef* def, const game::Vec3& park);
void Detach(const std::string& id = {});
bool Attached(const std::string& id = {});
// Queue a strike: `clip` is the host clip (StrikeArrow, ...), `at` where the projectile met the player, `velocity` its
// flight direction (the host stands back along it, so the knockback pushes along the flight).
// `spacing`: the least time since the previous strike (Minecraft LivingEntity.invulnerableTime 0.5 s; RoR2 has no
// hurt immunity - its ticking attacks (flame breath 8/s) pass 0.1 s).
void Strike(const std::string& clip, const game::Vec3& at, const game::Vec3& velocity, uintptr_t source = 0, float spacing = .5f);
// Game thread, every frame; `anchor` = the main actor's position.
void Tick(float dt, const game::Vec3& anchor);

}  // namespace nbl::lab::mc_host
