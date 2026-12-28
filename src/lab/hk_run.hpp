#pragma once
// Hollow Knight fights inside real expeditions (addon map pieces m48_50.. and new evergaol variations, built by
// tools/daybreak/hk_stream.py). Inert without data/poopreign/hk_manifest.json. Game thread only.
#include <string>
namespace nbl::lab::hk_run {
void Init(const std::wstring& root);
void Tick(float dt, bool menuOpen);
bool IsHost(uintptr_t chr);  // the native night boss that stands in for a 2D fight
bool Busy();   // the player is on the way to, or waiting on, a sky deck (the 2D arena itself reports arena2d::Busy)
}
