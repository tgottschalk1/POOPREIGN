#pragma once
// While a full-screen menu of ours is open the game must not react to keyboard, mouse or pad: it reads the first two through
// DirectInput, the pad through XInput (arena2d.cpp asks On() there). Our own menus read the keys themselves.
namespace nbl::platform::input_block {
void Set(bool on);   // installs the hooks on first use; switching off waits until the closing key is released
void HoldInteract(bool on, unsigned who = 1);  // who: 1 the codex, 2 the pickups
//  // only the interact key (F / Y): at the Visual Codex it opens our menu instead
bool HoldingInteract();
bool On();
}
