#pragma once
// The codex: a full-screen menu for the Roundtable Hold. Games on the left with a switch each, their enemies or weapons in the middle,
// the model (turn it with the mouse) and where the original is found on the right; flags and notes for the developer. docs/CODEX.md
#include <string>

namespace nbl::lab::codex_menu {
void Init(const std::wstring& root);
void SetOpen(bool open);                 // any thread
bool IsOpen();
void Tick(bool hold, int loop);          // game thread: hold = in the Roundtable Hold (switches work only there); opens at the Visual Codex with the interact key
void Draw();                             // render thread
}  // namespace nbl::lab::codex_menu
