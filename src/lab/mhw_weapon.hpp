#pragma once
// MHW Great Sword "MHW mode" (docs/MHW_GREATSWORD.md): while the player wields the imported MHW Great Sword
// (data/weapons/mhw_greatsword.json "weapon".id in the active right-hand slot), the DLL reads MHW's PC controls and
// runs MHW's Great Sword action flow, playing the retargeted hunter motions (a000_7xxxxx Event states) on the player.
// Nightreign's own action input is not used: the MHW Event states carry no input-cancel TAE events, so the native
// action script never leaves them while this controller keeps the player inside them.
#include <cstdint>
#include <string>

namespace nbl::lab::mhw_weapon {

// Every frame on the game thread. menuOpen: the Boss Lab menu has the mouse (inputs ignored).
void Tick(float dt, bool menuOpen, const std::wstring& root);
// Render thread (overlay draw callback): MHW's button guide (top right) and the sword effects of MHW mode.
void Draw();
// Gives the MHW Great Sword (award item lot) and puts that item into a right-hand slot (the active slot when it holds
// no weapon, else another empty one, else the slot after the active one). Asynchronous: returns at once, the result
// arrives through TakeMessage().
std::string Equip(const std::wstring& root);
// The same for any imported weapon (ELDEN RING imports too): Nightreign's item-lot award drops a weapon when no free
// unlocked slot takes it, so the weapon replaces the item of an unarmed right slot (else the active weapon).
std::string EquipWeapon(int32_t weapon, const std::string& name, int32_t trigger);
// Result of an Equip that finished (empty while none); the lab shows it to the player.
std::string TakeMessage();
// True while MHW mode drives the player.
bool Active();
void PassiveDamage(uintptr_t chr, int hp);
void OthersHit(uintptr_t chr, int amount);  // co-op: health taken for another player
// The game's own one hand / both hands command (1 one hand, 3 right weapon in both hands: the left weapon goes away). False: nothing done.
bool HoldStyle(uintptr_t player, int32_t want);
// One-line state for logs / the lab status.
std::string Describe();
// Agent tests: press MHW inputs without a keyboard ("lmb", "rmb", "both", "ctrl", "space", "shift", "w", "a", ...;
// held for `seconds`).
void Inject(const std::string& input, float seconds);

}  // namespace nbl::lab::mhw_weapon
