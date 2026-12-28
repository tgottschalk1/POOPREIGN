#pragma once
// Boss Lab: the testing mode. Game-thread Tick() runs the lab; render-thread Draw() shows the menu and the boss bar
// from a snapshot and only queues commands (never touches game memory).
#include <string>

namespace nbl::lab {

void Init(const std::wstring& rootDir);
void Tick(float dt);   // game thread (FrameBegin task)
void Draw();           // render thread (overlay)

}  // namespace nbl::lab
