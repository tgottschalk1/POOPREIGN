#pragma once
// Nightwatch call-ins (docs/NIGHTWATCH_GUNS.md, rules in callins_rules.hpp): a consumable puts its marker SpEffect on the
// player; the DLL sees it, throws a beacon and runs the support effect. Damage and healing are HP writes, the look is
// drawn by the overlay; the explosions of the strikes are Nightreign's own (callins_native.hpp). Without data/nightwatch_ids.json and data/nightwatch_callins.json nothing happens at all.
#include <string>

#include "game/chars.hpp"

namespace nbl::lab::callins {

// Every frame on the game thread. menuOpen: no new call-in starts; one that runs goes on.
void Tick(float dt, bool menuOpen, const std::wstring& root);
// On the addon's enemy list and drivable: not a merchant, ally, spirit, dormant body or 2D stand-in.
bool MayHurt(const game::chars::Info& c);
// Render thread (overlay draw callback).
void Draw();
std::string Describe();
// A strike is on its way or running: a boss may lose everything in one frame.
bool Running();
// Agent tests: as if the item had been used ("ci_fallingstar" or "fallingstar", ...); "stop" ends everything, "give:<key>"
// hands out the item, "native:<bullet id>" starts one bullet row 8 m ahead.
// Game thread. False: unknown key or module off.
bool Inject(const std::string& key);
// The game moved its coordinate origin (lab.cpp WatchLoads).
void Recenter(float dx, float dz);
// Called every few seconds while the player stands at a Hearth Cache: the lead connects gunner::Refill.
void SetRefill(void (*refill)());
// Camera shake of nearby blasts, metres to the right and up, every frame while it lasts, last (0, 0). To be ADDED to the
// gunner's shoulder shift, not to replace it.
void SetShake(void (*shake)(float right, float up));

}  // namespace nbl::lab::callins
