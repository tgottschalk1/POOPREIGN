#pragma once
// Guns (docs/GUNS_V2.md, docs/NIGHTWATCH_GUNS.md): while one of them is in the active right hand this controller reads the inputs, moves the
// player (strafe, sprint, dive, prone, side roll), plays the guns' own Event clips, and flies their shots. Rules: gunner_rules.hpp.
// Does nothing at all while data/nightwatch_ids.json or a gun's own data/weapons/<key>.json (nw_*, ar_*) is missing.
// Pad: LT aim, RT fire, B dodge, A jump (gets up), L3 sprint, Y tap reload / hold interact, X use item, D-pad right next weapon.
// Keyboard: RMB aim, LMB fire, Space dodge, C get up, Shift sprint, R reload, F interact, X use item, Shift + wheel up next weapon.
#include <string>

#include "game/chars.hpp"

namespace nbl::lab::gunner {

void Tick(float dt, bool menuOpen, const std::wstring& root);  // game thread, every frame, after mhw_weapon::Tick
void Draw();                                                    // render thread (overlay draw callback)
bool Active();                                                  // a Nightwatch gun is in the active right hand
void SetFoe(bool (*foe)(const game::chars::Info&));              // who may be hurt; without it nobody is (merchants, allies, stand-ins)
// Starts a native bullet at a point (rocket explosions). Set already: callins::native::Spawn; tests put their own in.
void SetSpawn(bool (*spawn)(int32_t bullet, const game::Vec3& at, const game::Vec3& forward));
void Refill();                                                  // every gun full again (Hearth Cache); game thread
std::string Describe();
// Agent tests: hold an input for `seconds`: fire aim reload dodge jump sprint item interact w a s d. Also "switch", "refill",
// "equip:<gun key>" and "combo:<what>@<start s>[:<held s>],...".
void Inject(const std::string& input, float seconds);

}  // namespace nbl::lab::gunner
