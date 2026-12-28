#pragma once
// Edge-detected hotkeys, polled once per game frame. Keys are ignored unless the game is the foreground
// window, so typing in other apps never triggers Boss Lab actions.
#include <cstdint>

namespace nbl::platform::hotkeys {

void Poll();                        // call once per frame (game thread)
bool Pressed(int vk);               // went down this frame
bool Held(int vk);                  // currently down
bool GameIsForeground();

}  // namespace nbl::platform::hotkeys
